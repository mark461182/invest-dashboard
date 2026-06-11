"""AI 멘토 API: 채팅(스트리밍) / 히스토리 / 프로필 / 합성 트리거."""

import asyncio
import logging

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import settings
from ..database import get_db
from ..models import AiMessage, KnowledgeNote, ProfileTrait

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/ai", tags=["ai"])


@router.get("/status")
def ai_status():
    return {
        "available": settings.has_ai,
        "provider": settings.ai_backend,
        "model": settings.ai_model_name,
    }


class ChatRequest(BaseModel):
    question: str
    code: str | None = None
    page: str | None = None


@router.post("/chat")
async def ai_chat(body: ChatRequest):
    if not settings.has_ai:
        raise HTTPException(status_code=503, detail="AI 키가 없습니다 (ANTHROPIC_API_KEY 또는 OPENAI_API_KEY)")
    question = body.question.strip()
    if not question:
        raise HTTPException(status_code=422, detail="질문이 비어 있습니다")
    if len(question) > 4000:
        raise HTTPException(status_code=422, detail="질문이 너무 깁니다 (4000자 제한)")

    from ..services.ai.mentor import stream_chat

    async def generate():
        try:
            async for chunk in stream_chat(question, code=body.code, page=body.page):
                yield chunk
        except Exception as e:
            logger.exception("AI 채팅 스트림 실패")
            yield f"\n\n[오류] 답변 생성에 실패했습니다: {e}"

    return StreamingResponse(
        generate(),
        media_type="text/plain; charset=utf-8",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/history")
def ai_history(limit: int = 30, code: str | None = None, db: Session = Depends(get_db)):
    limit = max(1, min(limit, 200))
    query = select(AiMessage).order_by(AiMessage.id.desc()).limit(limit)
    if code:
        query = select(AiMessage).where(AiMessage.code == code).order_by(AiMessage.id.desc()).limit(limit)
    rows = list(reversed(db.execute(query).scalars().all()))
    return [
        {
            "id": r.id,
            "role": r.role,
            "content": r.content,
            "code": r.code,
            "created_at": r.created_at.isoformat(timespec="seconds"),
        }
        for r in rows
    ]


@router.get("/profile")
def ai_profile(db: Session = Depends(get_db)):
    notes = db.execute(select(KnowledgeNote).order_by(KnowledgeNote.last_seen.desc())).scalars().all()
    traits = db.execute(select(ProfileTrait).order_by(ProfileTrait.confidence.desc())).scalars().all()
    total = db.execute(select(func.count(AiMessage.id))).scalar_one()
    unprofiled = db.execute(
        select(func.count(AiMessage.id)).where(AiMessage.profiled.is_(False))
    ).scalar_one()
    return {
        "available": settings.has_ai,
        "stats": {"total_messages": total, "unprofiled_messages": unprofiled},
        "notes": [
            {
                "concept": n.concept,
                "summary": n.summary,
                "level": n.level,
                "evidence_count": n.evidence_count,
                "last_seen": n.last_seen.isoformat(timespec="seconds"),
            }
            for n in notes
        ],
        "traits": [
            {
                "trait": t.trait,
                "basis": t.basis,
                "evidence_count": t.evidence_count,
                "confidence": t.confidence,
            }
            for t in traits
        ],
    }


@router.post("/profile/refresh")
async def ai_profile_refresh():
    if not settings.has_ai:
        raise HTTPException(status_code=503, detail="AI 키가 없습니다 (ANTHROPIC_API_KEY 또는 OPENAI_API_KEY)")
    from ..services.ai.profile import synthesize_profile

    try:
        result = await asyncio.to_thread(synthesize_profile)
    except Exception as e:
        logger.exception("프로필 합성 실패")
        raise HTTPException(status_code=500, detail=f"프로필 합성 실패: {e}") from e
    return result
