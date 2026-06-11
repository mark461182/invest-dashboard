from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from ..services.hub import hub

router = APIRouter()


@router.websocket("/ws/realtime")
async def ws_realtime(ws: WebSocket):
    await hub.connect(ws)
    try:
        while True:
            raw = await ws.receive_text()
            await hub.handle_message(ws, raw)
    except WebSocketDisconnect:
        pass
    finally:
        # WebSocketDisconnect 외 예외(닫히는 소켓에 send 등)에서도
        # 클라이언트 상태를 반드시 정리 — 유령 구독이 41슬롯을 점유하는 것 방지
        await hub.disconnect(ws)
