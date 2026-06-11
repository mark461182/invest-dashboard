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
        await hub.disconnect(ws)
