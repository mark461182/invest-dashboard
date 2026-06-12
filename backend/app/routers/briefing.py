"""부재중 브리핑 + 예측 기록 API."""

import asyncio

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from ..services import briefing as briefing_svc
from ..services import predictions as pred_svc

router = APIRouter(tags=["briefing"])


@router.get("/briefing")
async def get_briefing():
    return await asyncio.to_thread(briefing_svc.build_briefing)


@router.post("/briefing/seen")
async def mark_briefing_seen():
    await asyncio.to_thread(briefing_svc.mark_seen)
    return {"ok": True}


# ---- 예측 ----------------------------------------------------------------
@router.get("/predictions")
async def get_predictions():
    return await asyncio.to_thread(pred_svc.list_predictions)


class PredictionCreate(BaseModel):
    subject_or_code: str
    direction: str  # up | down | neutral
    statement: str = ""
    horizon_days: int = 30


@router.post("/predictions", status_code=201)
async def create_prediction(body: PredictionCreate):
    result = await asyncio.to_thread(
        pred_svc.record_prediction, body.subject_or_code, body.direction, body.statement, body.horizon_days
    )
    if "error" in result:
        raise HTTPException(status_code=422, detail=result["error"])
    return result


class PredictionStatus(BaseModel):
    status: str  # correct | wrong | unclear | pending
    note: str = ""


@router.patch("/predictions/{pred_id}")
async def update_prediction(pred_id: int, body: PredictionStatus):
    result = await asyncio.to_thread(pred_svc.set_status, pred_id, body.status, body.note)
    if result is None:
        raise HTTPException(status_code=404, detail="예측이 없거나 status가 잘못됨")
    return result


@router.delete("/predictions/{pred_id}")
async def delete_prediction(pred_id: int):
    ok = await asyncio.to_thread(pred_svc.delete_prediction, pred_id)
    if not ok:
        raise HTTPException(status_code=404, detail="예측 없음")
    return {"deleted": True}
