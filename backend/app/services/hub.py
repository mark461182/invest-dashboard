"""프론트엔드 WS 클라이언트 ↔ 실시간 업스트림(KIS/Finnhub) 브리지 허브."""

import asyncio
import json
import logging
from dataclasses import dataclass
from typing import Protocol

from fastapi import WebSocket

logger = logging.getLogger(__name__)

PRIORITY = {"detail": 0, "watchlist": 1, "portfolio": 2}


@dataclass(frozen=True)
class DesiredSub:
    code: str
    orderbook: bool
    priority: int  # 0=detail, 1=watchlist, 2=portfolio


class Upstream(Protocol):
    async def sync(self, desired: list[DesiredSub]) -> None: ...


class _ClientState:
    def __init__(self, ws: WebSocket):
        self.ws = ws
        # context -> {"codes": set[str], "orderbook": bool}
        self.contexts: dict[str, dict] = {}


class RealtimeHub:
    def __init__(self) -> None:
        self._clients: dict[WebSocket, _ClientState] = {}
        self._upstreams: list[Upstream] = []
        self._last_quote: dict[str, dict] = {}
        self._resync_lock = asyncio.Lock()

    # ---- lifecycle -------------------------------------------------
    def attach_upstream(self, upstream: Upstream) -> None:
        self._upstreams.append(upstream)

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        self._clients[ws] = _ClientState(ws)

    async def disconnect(self, ws: WebSocket) -> None:
        if self._clients.pop(ws, None) is not None:
            await self._resync()

    # ---- client messages -------------------------------------------
    async def handle_message(self, ws: WebSocket, raw: str) -> None:
        try:
            msg = json.loads(raw)
        except json.JSONDecodeError:
            return
        mtype = msg.get("type")
        if mtype == "subscribe":
            state = self._clients.get(ws)
            if state is None:
                return
            context = msg.get("context", "watchlist")
            codes = {str(c) for c in msg.get("codes", []) if c}
            if codes:
                state.contexts[context] = {
                    "codes": codes,
                    "orderbook": bool(msg.get("orderbook")),
                }
            else:
                state.contexts.pop(context, None)
            snapshot = [self._last_quote[c] for c in codes if c in self._last_quote]
            if snapshot:
                await self._send(ws, {"type": "snapshot", "quotes": snapshot})
            await self._resync()
        elif mtype == "ping":
            await self._send(ws, {"type": "pong"})

    # ---- 조회 (AI 멘토 컨텍스트 등에서 사용) --------------------------
    def last_quote(self, code: str) -> dict | None:
        """업스트림에서 마지막으로 수신한 실시간 시세. 없으면 None."""
        return self._last_quote.get(code)

    # ---- desired aggregation ----------------------------------------
    def desired(self) -> list[DesiredSub]:
        agg: dict[str, tuple[int, bool]] = {}
        for state in self._clients.values():
            for context, info in state.contexts.items():
                pr = PRIORITY.get(context, 2)
                for code in info["codes"]:
                    cur = agg.get(code)
                    if cur is None:
                        agg[code] = (pr, info["orderbook"])
                    else:
                        agg[code] = (min(cur[0], pr), cur[1] or info["orderbook"])
        return [DesiredSub(code, ob, pr) for code, (pr, ob) in agg.items()]

    async def _resync(self) -> None:
        async with self._resync_lock:
            desired = self.desired()
            for upstream in self._upstreams:
                try:
                    await upstream.sync(desired)
                except Exception:
                    logger.exception("upstream sync failed")

    # ---- broadcasts (업스트림이 호출) --------------------------------
    async def broadcast_quote(self, code: str, data: dict) -> None:
        self._last_quote[code] = data
        await self._fanout(code, {"type": "quote", "data": data}, orderbook_only=False)
        # 실시간 알림 평가 (활성 알림 없으면 사실상 no-op)
        try:
            from .alerts.engine import on_quote

            await on_quote(code, data)
        except Exception:
            logger.debug("알림 틱 평가 실패", exc_info=True)

    async def broadcast_alert(self, data: dict) -> None:
        """알림 발동 → 모든 클라이언트에 토스트."""
        for ws in list(self._clients):
            try:
                await self._send(ws, {"type": "alert", "data": data})
            except Exception:
                await self.disconnect(ws)

    async def broadcast_orderbook(self, code: str, data: dict) -> None:
        await self._fanout(code, {"type": "orderbook", "data": data}, orderbook_only=True)

    async def broadcast_trade(self, code: str, data: dict) -> None:
        await self._fanout(code, {"type": "trade", "data": data}, orderbook_only=True)

    async def broadcast_status(self, data: dict) -> None:
        for ws in list(self._clients):
            try:
                await self._send(ws, {"type": "status", "data": data})
            except Exception:
                await self.disconnect(ws)

    # ---- internals ---------------------------------------------------
    async def _fanout(self, code: str, payload: dict, orderbook_only: bool) -> None:
        dead: list[WebSocket] = []
        for ws, state in list(self._clients.items()):
            wants = any(
                code in info["codes"] and (not orderbook_only or info["orderbook"])
                for info in state.contexts.values()
            )
            if not wants:
                continue
            try:
                await self._send(ws, payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            await self.disconnect(ws)

    async def _send(self, ws: WebSocket, obj: dict) -> None:
        await ws.send_text(json.dumps(obj, ensure_ascii=False, default=str))


hub = RealtimeHub()
