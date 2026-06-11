"""KIS 실시간 웹소켓 클라이언트.

- 구독/해지 JSON 송신 (CONTRACT §4)
- 수신: "0|"/"1|" 시작 평문(체결/호가) → 콜백, JSON(PINGPONG echo / ack)
- 끊기면 지수 백오프(1,2,4,...,60s) 재연결 후 on_reconnect 콜백
"""

import asyncio
import inspect
import json
import logging
from typing import Any, Callable

import websockets

from ...config import settings
from .client import KISError

logger = logging.getLogger(__name__)

Callback = Callable[..., Any]


async def _call(cb: Callback | None, *args: Any) -> None:
    """sync/async 콜백 모두 지원."""
    if cb is None:
        return
    result = cb(*args)
    if inspect.isawaitable(result):
        await result


class KISWebSocket:
    def __init__(
        self,
        on_price: Callback,
        on_orderbook: Callback,
        on_ack: Callback,
        on_reconnect: Callback | None = None,
        *,
        url: str | None = None,
        auth: Any | None = None,
    ) -> None:
        self._on_price = on_price
        self._on_orderbook = on_orderbook
        self._on_ack = on_ack
        self._on_reconnect = on_reconnect
        self._url = url if url is not None else settings.kis_ws_url
        self._auth = auth  # None이면 get_auth() 싱글톤 사용
        self._ws: Any = None
        self._runner: asyncio.Task | None = None
        self._lock = asyncio.Lock()
        self._connected = asyncio.Event()
        self._closed = True

    # ---- connection ---------------------------------------------------
    @property
    def connected(self) -> bool:
        return self._ws is not None and self._connected.is_set()

    async def ensure_connected(self) -> None:
        async with self._lock:
            if self.connected:
                return
            self._closed = False
            if self._runner is None or self._runner.done():
                self._runner = asyncio.create_task(self._run(), name="kis-ws-runner")
        try:
            await asyncio.wait_for(self._connected.wait(), timeout=15.0)
        except asyncio.TimeoutError:
            raise KISError("KIS 웹소켓 연결 시간 초과") from None

    async def close(self) -> None:
        self._closed = True
        runner, self._runner = self._runner, None
        ws, self._ws = self._ws, None
        self._connected.clear()
        if ws is not None:
            try:
                await ws.close()
            except Exception:
                logger.debug("KIS WS close 실패", exc_info=True)
        if runner is not None:
            runner.cancel()
            try:
                await runner
            except (asyncio.CancelledError, Exception):  # noqa: B014
                pass

    async def _run(self) -> None:
        backoff = 1.0
        first = True
        while not self._closed:
            try:
                async with websockets.connect(
                    self._url, ping_interval=30, ping_timeout=30, close_timeout=5
                ) as ws:
                    self._ws = ws
                    self._connected.set()
                    backoff = 1.0
                    logger.info("KIS WS 연결됨: %s", self._url)
                    if not first:
                        try:
                            await _call(self._on_reconnect)
                        except Exception:
                            logger.exception("KIS WS on_reconnect 콜백 실패")
                    first = False
                    async for raw in ws:
                        try:
                            await self._handle(raw)
                        except Exception:
                            logger.debug("KIS WS 메시지 처리 실패", exc_info=True)
            except asyncio.CancelledError:
                break
            except Exception as e:
                if not self._closed:
                    logger.warning("KIS WS 연결 오류: %s", e)
            finally:
                self._ws = None
                self._connected.clear()
            if self._closed:
                break
            logger.info("KIS WS %.0f초 후 재연결 시도", backoff)
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2.0, 60.0)

    # ---- subscribe ------------------------------------------------------
    async def subscribe(self, tr_id: str, tr_key: str) -> None:
        await self._send_registration(tr_id, tr_key, "1")

    async def unsubscribe(self, tr_id: str, tr_key: str) -> None:
        await self._send_registration(tr_id, tr_key, "2")

    async def _send_registration(self, tr_id: str, tr_key: str, tr_type: str) -> None:
        await self.ensure_connected()
        approval_key = await self._approval_key()
        msg = {
            "header": {
                "approval_key": approval_key,
                "custtype": "P",
                "tr_type": tr_type,
                "content-type": "utf-8",
            },
            "body": {"input": {"tr_id": tr_id, "tr_key": tr_key}},
        }
        ws = self._ws
        if ws is None:
            raise KISError("KIS 웹소켓 미연결")
        await ws.send(json.dumps(msg))

    async def _approval_key(self) -> str:
        auth = self._auth
        if auth is None:
            from .auth import get_auth  # lazy

            auth = get_auth()
        return await auth.get_approval_key()

    # ---- receive ----------------------------------------------------------
    async def _handle(self, raw: str | bytes) -> None:
        if isinstance(raw, (bytes, bytearray)):
            raw = bytes(raw).decode("utf-8", errors="replace")

        if raw.startswith("0|") or raw.startswith("1|"):
            parts = raw.split("|", 3)
            if len(parts) < 4:
                logger.debug("KIS WS 형식 오류 레코드: %.80s", raw)
                return
            _encrypt, tr_id, count_s, body = parts
            try:
                count = max(int(count_s), 1)
            except ValueError:
                count = 1
            fields = body.split("^")
            if count == 1:
                records = [fields]
            else:
                per = len(fields) // count
                if per <= 0:
                    return
                records = [fields[i * per : (i + 1) * per] for i in range(count)]
            for rec in records:
                try:
                    if tr_id == "H0STCNT0":
                        await _call(self._on_price, rec)
                    elif tr_id == "H0STASP0":
                        await _call(self._on_orderbook, rec)
                    else:
                        logger.debug("KIS WS 미지원 tr_id: %s", tr_id)
                except Exception:
                    logger.debug("KIS WS 레코드 콜백 실패 tr_id=%s", tr_id, exc_info=True)
            return

        # JSON (PINGPONG / ack)
        try:
            msg = json.loads(raw)
        except json.JSONDecodeError:
            logger.debug("KIS WS 비JSON 메시지 무시: %.80s", raw)
            return
        header = msg.get("header") or {}
        if header.get("tr_id") == "PINGPONG":
            ws = self._ws
            if ws is not None:
                try:
                    await ws.send(raw)  # 받은 원문 그대로 echo
                except Exception:
                    logger.debug("KIS WS PINGPONG echo 실패", exc_info=True)
            return
        await _call(self._on_ack, msg)
