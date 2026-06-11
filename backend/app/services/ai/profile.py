"""야간 프로필 합성 — Q&A 로그에서 지식 노트/경향을 추출해 DB 갱신.

위키 '개인 금융 AI' 구상의 원칙을 따른다:
- 일회성 질문을 경향으로 단정하지 않는다 (근거 3회 미만 trait 제외)
- 기존 프로필을 입력으로 줘서 '갱신'하게 한다 (덮어쓰기 아닌 누적)
- structured output(messages.parse + Pydantic)으로 스키마를 강제한다
"""

import logging
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy import select, update

from ...config import settings
from ...database import SessionLocal
from ...models import AiMessage, KnowledgeNote, ProfileTrait

logger = logging.getLogger(__name__)

_MIN_NEW_MESSAGES = 6  # 새 Q&A가 이만큼 쌓여야 합성 실행 (user+assistant 합산)
_BATCH_LIMIT = 200  # 한 번에 합성에 넣는 최대 메시지 수


class NoteOut(BaseModel):
    concept: str = Field(description="금융 개념 이름 (예: 'PER 밴드', '드로다운', '유상증자')")
    summary: str = Field(description="사용자가 이 개념을 어디까지 이해했는지 1~2문장")
    level: Literal["입문", "감잡음", "이해", "설명가능"]
    evidence_count: int = Field(description="이 판단의 근거가 된 Q&A 횟수 (기존 근거 포함 누적)")


class TraitOut(BaseModel):
    trait: str = Field(description="투자/학습 경향 한 문장 (예: '밸류에이션보다 모멘텀 질문이 많음')")
    basis: str = Field(description="근거 요약 — 어떤 질문들에서 관찰됐는지")
    evidence_count: int = Field(description="근거 횟수. 3 미만이면 이 trait을 출력하지 말 것")
    confidence: float = Field(description="0~1 확신도")


class ProfileOut(BaseModel):
    notes: list[NoteOut]
    traits: list[TraitOut]


_SYNTH_PROMPT = """아래는 금융 학습자(투자 입문~중급, 통계 전공)가 AI 멘토와 나눈 Q&A 기록과, 이전까지 합성된 기존 프로필이다.

이 기록을 바탕으로 **갱신된 전체 프로필**을 출력하라.

규칙:
1. notes: 사용자가 질문했거나 설명을 들은 금융 개념마다, 현재 이해 수준을 판정한다. 기존 노트가 있으면 새 Q&A를 반영해 수준/요약/근거수를 갱신하고, 변화 없으면 그대로 유지한다. 같은 개념을 반복 질문하면 아직 소화 못 한 것(수준 유지/하향), 더 깊은 후속 질문을 하면 수준 상향의 근거다.
2. traits: 질문 패턴에서 드러나는 투자/학습 경향. **근거 3회 미만이면 출력하지 말 것** — 일회성 질문을 경향으로 단정하는 건 확증편향이다. 기존 trait도 새 기록이 반박하면 제거하라.
3. concept 이름은 짧고 일관되게 (기존 노트와 같은 개념이면 같은 이름 사용).
4. 출력은 갱신된 '전체' 목록이다 — 유지할 기존 항목도 포함해서 출력하라.

[기존 프로필]
{existing}

[새 Q&A 기록]
{transcript}"""


def _existing_block(db) -> str:
    notes = db.execute(select(KnowledgeNote)).scalars().all()
    traits = db.execute(select(ProfileTrait)).scalars().all()
    if not notes and not traits:
        return "(없음 — 첫 합성)"
    lines = []
    for n in notes:
        lines.append(f"노트 | {n.concept} | {n.level} | 근거 {n.evidence_count} | {n.summary}")
    for t in traits:
        lines.append(f"경향 | {t.trait} | 근거 {t.evidence_count} | 확신 {t.confidence:.2f} | {t.basis}")
    return "\n".join(lines)


def _parse_profile(prompt: str) -> ProfileOut | None:
    """프로바이더별 structured output 호출."""
    if settings.ai_backend == "openai":
        from openai import OpenAI

        completion = OpenAI(api_key=settings.openai_api_key).beta.chat.completions.parse(
            model=settings.openai_model,
            messages=[{"role": "user", "content": prompt}],
            response_format=ProfileOut,
        )
        return completion.choices[0].message.parsed

    from anthropic import Anthropic

    response = Anthropic(api_key=settings.anthropic_api_key).messages.parse(
        model=settings.anthropic_model,
        max_tokens=16000,
        messages=[{"role": "user", "content": prompt}],
        output_format=ProfileOut,
    )
    return response.parsed_output


def synthesize_profile() -> dict:
    """미반영 Q&A를 모아 프로필 합성. 반환: {"notes": n, "traits": n, "messages": n}."""
    if not settings.has_ai:
        return {"notes": 0, "traits": 0, "messages": 0, "skipped": "AI 키 없음 (ANTHROPIC 또는 OPENAI)"}

    with SessionLocal() as db:
        rows = (
            db.execute(
                select(AiMessage)
                .where(AiMessage.profiled.is_(False))
                .order_by(AiMessage.id.asc())
                .limit(_BATCH_LIMIT)
            )
            .scalars()
            .all()
        )
        if len(rows) < _MIN_NEW_MESSAGES:
            return {"notes": 0, "traits": 0, "messages": len(rows), "skipped": "새 Q&A 부족"}

        transcript = "\n".join(
            f"[{r.role}{' / 종목 ' + r.code if r.code else ''}] {r.content}" for r in rows
        )
        existing = _existing_block(db)

    result = _parse_profile(_SYNTH_PROMPT.format(existing=existing, transcript=transcript))
    if result is None:
        raise RuntimeError("프로필 합성 응답 파싱 실패")

    now = datetime.utcnow()
    with SessionLocal() as db:
        # notes upsert (concept 기준)
        existing_notes = {n.concept: n for n in db.execute(select(KnowledgeNote)).scalars().all()}
        for note in result.notes:
            obj = existing_notes.get(note.concept)
            if obj is None:
                db.add(
                    KnowledgeNote(
                        concept=note.concept,
                        summary=note.summary,
                        level=note.level,
                        evidence_count=max(note.evidence_count, 1),
                        first_seen=now,
                        last_seen=now,
                    )
                )
            else:
                obj.summary = note.summary
                obj.level = note.level
                obj.evidence_count = max(note.evidence_count, obj.evidence_count)
                obj.last_seen = now

        # traits: 합성 결과가 '갱신된 전체'이므로 교체 (근거<3은 모델이 이미 제외)
        db.query(ProfileTrait).delete()
        for trait in result.traits:
            if trait.evidence_count < 3:
                continue  # 모델이 규칙을 어겨도 한 번 더 거른다
            db.add(
                ProfileTrait(
                    trait=trait.trait,
                    basis=trait.basis,
                    evidence_count=trait.evidence_count,
                    confidence=max(0.0, min(1.0, trait.confidence)),
                    updated_at=now,
                )
            )

        db.execute(
            update(AiMessage).where(AiMessage.id.in_([r.id for r in rows])).values(profiled=True)
        )
        db.commit()

    summary = {"notes": len(result.notes), "traits": len(result.traits), "messages": len(rows)}
    logger.info("프로필 합성 완료: %s", summary)
    return summary


def synthesize_profile_job() -> dict | None:
    """스케줄러용 래퍼 — 키 없거나 데이터 부족이면 조용히 스킵."""
    try:
        return synthesize_profile()
    except Exception:
        logger.exception("야간 프로필 합성 실패")
        return None
