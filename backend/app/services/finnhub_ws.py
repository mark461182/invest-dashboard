"""Finnhub 실시간 (미국 종목). trade 스트림 → quote 변환 + 250ms 스로틀.

prev_close는 구독 시점에 Finnhub REST quote로 1회 시드한다.
"""

import asyncio
import contextlib
import json
import logging
import time
from typing import Any

import httpx
import websockets

from ..config import settings
from ..utils import is_kr_code, to_float

logger = logging.getLogger(__name__)

FINNHUB_WS_URL = "wss://ws.finnhub.io"
FINNHUB_QUOTE_URL = "https://finnhub.io/api/v1/quote"

_THROTTLE_SEC = 0.25


class FinnhubRealtime:
    """CONTRACT §2 인터페이스 (start/stop/sync). US 코드(영문 티커)만 처리."""

    def __init__(self, hub, *, api_key: str | None = None, ws_url: str | None = None) -> None:
        self._hub = hub
        self._api_key = api_key if api_key is not None else settings.finnhub_api_key
        self._ws_url = ws_url if ws_url is not None else FINNHUB_WS_URL
        self._symbols: set[str] = set()
        self._prev_close: dict[str, float] = {}
        self._session_vol: dict[str, float] = {}  # 세션 내 거래량 누계
        self._last_emit: dict[str, float] = {}  # 심볼별 마지막 broadcast (monotonic)
        self._ws: Any = None
        self._runner: asyncio.Task | None = None
        self._seed_tasks: set[asyncio.Task] = set()
        self._lock = asyncio.Lock()
        self._connected = asyncio.Event()
        self._closed = True

    # ---- lifecycle --------------------------------------------------
    async def start(self) -> None:
        """연결은 lazy — 구독할 심볼이 생기는 sync 시점에 연결한다."""
        self._closed = False

    async def stop(self) -> None:
        self._closed = True
        for task in list(self._seed_tasks):
            task.cancel()
        self._seed_tasks.clear()
        runner, self._runner = self._runner, None
        ws, self._ws = self._ws, None
        self._connected.clear()
        if ws is not None:
            with contextlib.suppress(Exception):
                await ws.close()
        if runner is not None:
            runner.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await runner

    # ---- sync -------------------------------------------------------
    async def sync(self, desired: list) -> None:
        if not self._api_key:
            logger.debug("Finnhub 키 없음 — US 실시간 비활성")
            return
        async with self._lock:
            want = {d.code for d in desired if d.code and not is_kr_code(d.code)}
            add = want - self._symbols
            remove = self._symbols - want
            self._symbols = want

            if not want:
                if remove and self._connected.is_set() and self._ws is not None:
                    for sym in sorted(remove):
                        await self._send_safe({"type": "unsubscribe", "symbol": sym})
                return

            # 연결 대기로 hub._resync를 블로킹하지 않는다 — 러너만 띄우고 반환.
            # 미연결 상태면 _run()이 연결 직후 self._symbols 전체를 구독한다.
            if self._connected.is_set():
                for sym in sorted(remove):
                    await self._send_safe({"type": "unsubscribe", "symbol": sym})
                for sym in sorted(add):
                    await self._send_safe({"type": "subscribe", "symbol": sym})
            else:
                self._closed = False
                if self._runner is None or self._runner.done():
                    self._runner = asyncio.create_task(self._run(), name="finnhub-ws-runner")

            for sym in sorted(add):
                task = asyncio.create_task(self._seed_quote(sym), name=f"finnhub-seed-{sym}")
                self._seed_tasks.add(task)
                task.add_done_callback(self._seed_tasks.discard)

    # ---- connection ----------------------------------------------------
    async def _ensure_connected(self) -> None:
        self._closed = False
        if self._runner is None or self._runner.done():
            self._runner = asyncio.create_task(self._run(), name="finnhub-ws-runner")
        await asyncio.wait_for(self._connected.wait(), timeout=15.0)

    async def _run(self) -> None:
        backoff = 1.0
        url = f"{self._ws_url}?token={self._api_key}"
        while not self._closed:
            try:
                async with websockets.connect(
                    url, ping_interval=30, ping_timeout=30, close_timeout=5
                ) as ws:
                    self._ws = ws
                    self._connected.set()
                    backoff = 1.0
                    logger.info("Finnhub WS 연결됨 (%d심볼)", len(self._symbols))
                    for sym in sorted(self._symbols):  # (재)연결 시 전체 재구독
                        await ws.send(json.dumps({"type": "subscribe", "symbol": sym}))
                    async for raw in ws:
                        try:
                            await self._handle(raw)
                        except Exception:
                            logger.debug("Finnhub 메시지 처리 실패", exc_info=True)
            except asyncio.CancelledError:
                break
            except Exception as e:
                if not self._closed:
                    logger.warning("Finnhub WS 연결 오류: %s", e)
            finally:
                self._ws = None
                self._connected.clear()
            if self._closed:
                break
            logger.info("Finnhub WS %.0f초 후 재연결 시도", backoff)
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2.0, 60.0)

    async def _send_safe(self, obj: dict) -> None:
        ws = self._ws
        if ws is None:
            return
        try:
            await ws.send(json.dumps(obj))
        except Exception as e:
            logger.warning("Finnhub 전송 실패 %s: %s", obj, e)

    # ---- receive -----------------------------------------------------------
    async def _handle(self, raw: str | bytes) -> None:
        if isinstance(raw, (bytes, bytearray)):
            raw = bytes(raw).decode("utf-8", errors="replace")
        try:
            msg = json.loads(raw)
        except json.JSONDecodeError:
            logger.debug("Finnhub 비JSON 메시지 무시: %.80s", raw)
            return

        mtype = msg.get("type")
        if mtype == "trade":
            await self._handle_trades(msg.get("data") or [])
        elif mtype == "ping":
            pass  # ws 프로토콜 ping은 websockets 라이브러리가 처리
        elif mtype == "error":
            logger.warning("Finnhub WS error: %s", msg.get("msg"))

    async def _handle_trades(self, data: list[dict]) -> None:
        # 심볼별로 거래량 합산 + 마지막 체결만 broadcast 후보로
        agg_vol: dict[str, float] = {}
        last_trade: dict[str, dict] = {}
        for t in data:
            sym = t.get("s")
            price = to_float(t.get("p"))
            if not sym or price is None:
                continue
            agg_vol[sym] = agg_vol.get(sym, 0.0) + (to_float(t.get("v"), 0.0) or 0.0)
            last_trade[sym] = t

        now = time.monotonic()
        for sym, t in last_trade.items():
            self._session_vol[sym] = self._session_vol.get(sym, 0.0) + agg_vol.get(sym, 0.0)
            if now - self._last_emit.get(sym, 0.0) < _THROTTLE_SEC:  # 250ms 스로틀
                continue
            self._last_emit[sym] = now
            price = to_float(t.get("p"))
            if price is None:
                continue
            pc = self._prev_close.get(sym)
            if pc:
                change = price - pc
                change_pct = change / pc * 100.0
            else:
                change, change_pct = 0.0, 0.0
            ts_ms = to_float(t.get("t"))
            ts = int(ts_ms / 1000) if ts_ms else int(time.time())
            await self._hub.broadcast_quote(
                sym,
                {
                    "code": sym,
                    "price": price,
                    "change": round(change, 4),
                    "change_pct": round(change_pct, 4),
                    "volume": self._session_vol.get(sym, 0.0),
                    "ts": ts,
                },
            )

    # ---- prev_close 시드 ------------------------------------------------------
    async def _seed_quote(self, symbol: str) -> None:
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.get(
                    FINNHUB_QUOTE_URL, params={"symbol": symbol, "token": self._api_key}
                )
                resp.raise_for_status()
                data = resp.json()
            pc = to_float(data.get("pc"))
            cur = to_float(data.get("c"))
            if pc:
                self._prev_close[symbol] = pc
            if not cur:
                return
            if pc:
                change = cur - pc
                change_pct = change / pc * 100.0
            else:
                change = to_float(data.get("d"), 0.0) or 0.0
                change_pct = to_float(data.get("dp"), 0.0) or 0.0
            await self._hub.broadcast_quote(
                symbol,
                {
                    "code": symbol,
                    "price": cur,
                    "change": round(change, 4),
                    "change_pct": round(change_pct, 4),
                    "volume": self._session_vol.get(symbol, 0.0),
                    "ts": int(time.time()),
                },
            )
        except asyncio.CancelledError:
            raise
        except Exception as e:
            logger.warning("Finnhub quote 시드 실패(%s): %s", symbol, e)
