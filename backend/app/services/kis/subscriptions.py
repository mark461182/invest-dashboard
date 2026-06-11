"""KIS 41슬롯 구독 매니저.

- plan_registrations: 순수 함수 — desired/current로 41슬롯 등록 계획 산출.
- KISRealtime: hub의 DesiredSub 리스트를 받아 KIS 웹소켓 구독을 동기화하고,
  수신 시세를 hub.broadcast_*로 중계한다.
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

_GATE_INTERVAL_SEC = 300.0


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
        self._current: set[Registration] = set()
        self._lock = asyncio.Lock()
        self._gate_task: asyncio.Task | None = None

    # ---- lifecycle --------------------------------------------------
    async def start(self) -> None:
        """게이트 태스크 시작. 연결은 lazy — 등록이 필요해지는 sync 시점에 연결."""
        if self._gate_task is None or self._gate_task.done():
            self._gate_task = asyncio.create_task(self._gate_loop(), name="kis-realtime-gate")

    async def stop(self) -> None:
        if self._gate_task is not None:
            self._gate_task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await self._gate_task
            self._gate_task = None
        with contextlib.suppress(Exception):
            await self._ws.close()

    async def _gate_loop(self) -> None:
        """장외(주말/15:30 이후)면 연결을 닫아둔다. 5분 간격 체크."""
        while True:
            try:
                if not is_krx_open() and getattr(self._ws, "connected", False):
                    logger.info("KRX 장외 — KIS WS 연결 종료")
                    await self._ws.close()
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("KIS 게이트 루프 오류")
            await asyncio.sleep(_GATE_INTERVAL_SEC)

    # ---- sync ----------------------------------------------------------
    async def sync(self, desired: list[DesiredSub]) -> None:
        async with self._lock:  # 직렬화
            kr = [d for d in desired if is_kr_code(d.code)]
            plan = plan_registrations(kr, self._current)

            if not plan:
                # 전부 해지 (연결이 살아 있을 때만 해지 메시지 전송)
                if self._current and getattr(self._ws, "connected", False):
                    for reg in sorted(self._current, key=lambda r: (r.code, r.kind)):
                        try:
                            await self._ws.unsubscribe(KIND_TR_ID[reg.kind], reg.code)
                        except Exception as e:
                            logger.warning("KIS 해지 실패 %s/%s: %s", reg.kind, reg.code, e)
                self._current = set()
                return

            was_connected = bool(getattr(self._ws, "connected", False))
            try:
                await self._ws.ensure_connected()
            except Exception as e:
                logger.warning("KIS WS 연결 실패 — 구독 보류: %s", e)
                return

            # 연결이 끊겼다 새로 붙은 경우 서버측 등록은 사라졌으므로 전체 재구독
            base = self._current if was_connected else set()
            for reg in sorted(base - plan, key=lambda r: (r.code, r.kind)):
                try:
                    await self._ws.unsubscribe(KIND_TR_ID[reg.kind], reg.code)
                except Exception as e:
                    logger.warning("KIS 해지 실패 %s/%s: %s", reg.kind, reg.code, e)
            for reg in sorted(plan - base, key=lambda r: (r.code, r.kind)):
                try:
                    await self._ws.subscribe(KIND_TR_ID[reg.kind], reg.code)
                except Exception as e:
                    logger.warning("KIS 구독 실패 %s/%s: %s", reg.kind, reg.code, e)
            self._current = plan

    async def _on_reconnect(self) -> None:
        """재연결 시 현재 계획 전체 재구독."""
        async with self._lock:
            regs = sorted(self._current, key=lambda r: (r.code, r.kind))
        for reg in regs:
            try:
                await self._ws.subscribe(KIND_TR_ID[reg.kind], reg.code)
            except Exception as e:
                logger.warning("KIS 재구독 실패 %s/%s: %s", reg.kind, reg.code, e)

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
