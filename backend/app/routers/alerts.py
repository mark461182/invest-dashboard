"""알림 API — 멘토 도구와 같은 엔진 사용."""

import asyncio

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from ..services.alerts import engine

router = APIRouter(prefix="/alerts", tags=["alerts"])


@router.get("")
async def get_alerts():
    return await asyncio.to_thread(engine.list_alerts)


class AlertCreate(BaseModel):
    code_or_name: str | None = None
    rule: str
    threshold: float | None = None
    memo: str = ""
    repeating: bool | None = None


@router.post("", status_code=201)
async def create_alert(body: AlertCreate):
    result = await asyncio.to_thread(
        engine.create_alert, body.code_or_name, body.rule, body.threshold, body.memo, body.repeating
    )
    if "error" in result:
        raise HTTPException(status_code=422, detail=result["error"])
    return result


@router.delete("/{alert_id}", status_code=204)
async def delete_alert(alert_id: int):
    ok = await asyncio.to_thread(engine.delete_alert, alert_id)
    if not ok:
        raise HTTPException(status_code=404, detail="알림이 없습니다")


@router.post("/{alert_id}/test")
async def test_alert(alert_id: int):
    """알림 전달 경로 테스트 — 조건과 무관하게 즉시 발동 (토스트+텔레그램 확인용)."""
    await engine.trigger(alert_id, "테스트 발동")
    return {"ok": True}
