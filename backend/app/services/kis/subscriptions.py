"""KIS 41슬롯 구독 매니저.

- plan_registrations: 순수 함수 — desired/current로 41슬롯 등록 계획 산출.
- KISRealtime: hub의 DesiredSub 리스트를 받아 KIS 웹소켓 구독을 동기화하고,
  수신 시세를 hub.broadcast_*로 중계한다.

라이프사이클 (CONTRACT §4: 장외엔 연결하지 않고 대기):
- sync()는 계획만 갱신하고 **블로킹 없이** 반환한다. 연결이 살아 있으면 diff만
  즉시 전송하고, 없으면 장중일 때만 백그라운드 연결 태스크를 띄운다.
- _gate_loop(30초 주기)가 장외엔 연결을 닫고, 개장 시 계획이 남아 있으면
  재연결+전체 재구독한다 (밤새 켜둔 대시보드가 09:00에 자동 복구).
"""

import asyncio
import contextlib
import logging
from dataclasses import dataclass

from ...market_hours import is_krx_open
from ...utils import is_kr_code, to_float
from ..hub import DesiredSub
from .ws_client import KISWebSocket

logger = logging.getLogger(__name__)

MAX_SLOTS = 41

KIND_TR_ID = {"price": "H0STCNT0", "orderbook": "H0STASP0"}

_GATE_INTERVAL_SEC = 30.0


@dataclass(frozen=True)
class Registration:
    code: str
    kind: str  # "price" | "orderbook"


def plan_registrations(
    desired: list[DesiredSub],
    current: set[Registration],
    max_slots: int = MAX_SLOTS,
) -> set[Registration]:
    """순수 함수: 등록 계획 산출.

    후보: 모든 desired에 price, orderbook=True인 것엔 orderbook 추가.
    정렬: (priority, kind!="price", current에 없음, code) — 같은 (priority,kind)
    내에선 기존 등록 유지 선호(churn 최소화). 앞에서 max_slots개 자른다.
    """
    best: dict[Registration, int] = {}
    for d in desired:
        kinds = ("price", "orderbook") if d.orderbook else ("price",)
        for kind in kinds:
            reg = Registration(d.code, kind)
            prev = best.get(reg)
            if prev is None or d.priority < prev:
                best[reg] = d.priority

    ordered = sorted(
        best.items(),
        key=lambda item: (item[1], item[0].kind != "price", item[0] not in current, item[0].code),
    )
    return {reg for reg, _ in ordered[:max_slots]}


class KISRealtime:
    """KIS 실시간 업스트림 (CONTRACT §2 인터페이스: start/stop/sync)."""

    def __init__(self, hub, ws: KISWebSocket | None = None) -> None:
        self._hub = hub
        self._ws = (
            ws
            if ws is not None
            else KISWebSocket(
                on_price=self._on_price,
                on_orderbook=self._on_orderbook,
                on_ack=self._on_ack,
                on_reconnect=self._on_reconnect,
            )
        )
        self._target: set[Registration] = set()  # 계획 (wire 상태와 무관)
        self._current: set[Registration] = set()  # wire에 실제 등록된 것
        self._lock = asyncio.Lock()
        self._gate_task: asyncio.Task | None = None
        self._connect_task: asyncio.Task | None = None

    # ---- lifecycle --------------------------------------------------
    async def start(self) -> None:
        """게이트 태스크 시작. 연결은 lazy — 장중 + 계획이 생길 때만."""
        if self._gate_task is None or self._gate_task.done():
            self._gate_task = asyncio.create_task(self._gate_loop(), name="kis-realtime-gate")

    async def stop(self) -> None:
        for task_attr in ("_gate_task", "_connect_task"):
            task = getattr(self, task_attr)
            if task is not None:
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await task
                setattr(self, task_attr, None)
        with contextlib.suppress(Exception):
            await self._ws.close()

    async def _gate_loop(self) -> None:
        """장외엔 연결 종료, 개장 시 계획이 있으면 재연결+재구독 (30초 주기)."""
        while True:
            try:
                if is_krx_open():
                    async with self._lock:
                        need_connect = bool(self._target) and not self._connected()
                    if need_connect:
                        self._spawn_connect()
                elif self._connected():
                    logger.info("KRX 장외 — KIS WS 연결 종료")
                    await self._ws.close()
                    async with self._lock:
                        self._current = set()
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("KIS 게이트 루프 오류")
            await asyncio.sleep(_GATE_INTERVAL_SEC)

    def _connected(self) -> bool:
        return bool(getattr(self._ws, "connected", False))

    def _spawn_connect(self) -> None:
        """백그라운드 연결+적용. hub._resync를 블로킹하지 않기 위해 태스크로 분리."""
        if self._connect_task is None or self._connect_task.done():
            self._connect_task = asyncio.create_task(
                self._connect_and_apply(), name="kis-realtime-connect"
            )

    async def _connect_and_apply(self) -> None:
        try:
            await self._ws.ensure_connected()
        except Exception as e:
            logger.warning("KIS WS 연결 실패 — 게이트가 재시도: %s", e)
            return
        async with self._lock:
            self._current = set()  # 새 연결엔 서버측 등록이 없다
            await self._apply_locked()

    # ---- sync ----------------------------------------------------------
    async def sync(self, desired: list[DesiredSub]) -> None:
        """계획 갱신. 연결돼 있으면 diff 즉시 전송, 아니면 장중에만 백그라운드 연결.

        장외(주말/15:30 이후)엔 연결을 만들지 않는다 — 계획만 보관했다가
        _gate_loop가 개장 시 연결+전체 구독한다.
        """
        kr = [d for d in desired if is_kr_code(d.code)]
        async with self._lock:
            self._target = plan_registrations(kr, self._current)
            if self._connected():
                await self._apply_locked()
                return
            self._current = set()  # 미연결이면 wire 등록도 없다
            if self._target and is_krx_open():
                self._spawn_connect()

    async def _apply_locked(self) -> None:
        """현재 연결 위에서 _current → _target diff 적용. (lock 보유 가정)"""
        for reg in sorted(self._current - self._target, key=lambda r: (r.code, r.kind)):
            try:
                await self._ws.unsubscribe(KIND_TR_ID[reg.kind], reg.code)
            except Exception as e:
                logger.warning("KIS 해지 실패 %s/%s: %s", reg.kind, reg.code, e)
        for reg in sorted(self._target - self._current, key=lambda r: (r.code, r.kind)):
            try:
                await self._ws.subscribe(KIND_TR_ID[reg.kind], reg.code)
            except Exception as e:
                logger.warning("KIS 구독 실패 %s/%s: %s", reg.kind, reg.code, e)
        self._current = set(self._target)

    async def _on_reconnect(self) -> None:
        """ws_client 내부 백오프 재연결 시 — 서버측 등록이 사라졌으므로 전체 재구독."""
        async with self._lock:
            self._current = set()
            await self._apply_locked()

    # ---- 수신 콜백 ------------------------------------------------------
    async def _on_price(self, fields: list[str]) -> None:
        """H0STCNT0 체결: quote + trade broadcast."""
        try:
            code = fields[0]
            ts = fields[1]
            price = to_float(fields[2])
            sign = fields[3]
            change = to_float(fields[4])
            change_pct = to_float(fields[5])
            volume = to_float(fields[13])
            if not code or price is None:
                raise ValueError("필수 필드 누락")
            if sign in ("4", "5"):  # 하한/하락 → 음수
                change = -abs(change) if change is not None else None
                change_pct = -abs(change_pct) if change_pct is not None else None
            await self._hub.broadcast_quote(
                code,
                {
                    "code": code,
                    "price": price,
                    "change": change,
                    "change_pct": change_pct,
                    "volume": volume,
                    "ts": ts,
                },
            )
            qty = to_float(fields[12])
            flag = fields[21] if len(fields) > 21 else ""
            side = "buy" if flag == "1" else "sell" if flag == "5" else None
            await self._hub.broadcast_trade(
                code,
                {"code": code, "ts": ts, "price": price, "qty": qty, "side": side},
            )
        except Exception:
            logger.debug("KIS 체결 레코드 파싱 실패: %s", fields[:6], exc_info=True)

    async def _on_orderbook(self, fields: list[str]) -> None:
        """H0STASP0 호가: 매도/매수 10단계."""
        try:
            code = fields[0]
            ts = fields[1]
            if not code:
                raise ValueError("종목코드 누락")
            asks = [
                {"price": to_float(fields[3 + i], 0.0), "qty": to_float(fields[23 + i], 0.0)}
                for i in range(10)
            ]
            bids = [
                {"price": to_float(fields[13 + i], 0.0), "qty": to_float(fields[33 + i], 0.0)}
                for i in range(10)
            ]
            await self._hub.broadcast_orderbook(
                code, {"code": code, "ts": ts, "asks": asks, "bids": bids}
            )
        except Exception:
            logger.debug("KIS 호가 레코드 파싱 실패: %s", fields[:4], exc_info=True)

    def _on_ack(self, msg: dict) -> None:
        header = msg.get("header") or {}
        body = msg.get("body") or {}
        logger.info(
            "KIS WS ack: tr_id=%s tr_key=%s msg=%s",
            header.get("tr_id"),
            header.get("tr_key"),
            body.get("msg1"),
        )
