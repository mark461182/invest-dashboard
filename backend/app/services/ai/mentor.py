"""AI 금융 멘토 — Claude API 스트리밍 채팅.

- 모델: settings.anthropic_model (기본 claude-opus-4-8), adaptive thinking
- 컨텍스트: 대시보드 DB 스냅샷 + 학습자 프로필(지식 노트/경향) + 최근 대화
- 모든 Q&A는 ai_messages에 저장 → 야간 프로필 합성의 원천 데이터
"""

import asyncio
import logging
from collections.abc import AsyncIterator

from sqlalchemy import select

from ...config import settings
from ...database import SessionLocal
from ...models import AiMessage, KnowledgeNote, ProfileTrait
from .context import build_context

logger = logging.getLogger(__name__)

_HISTORY_TURNS = 6  # 최근 대화 주입 개수 (user/assistant 합산)
_MAX_TOKENS = 64000  # 스트리밍 기본 헤드룸 — 실제 답변 길이는 프롬프트로 제어

SYSTEM_PROMPT = """너는 개인 투자 대시보드에 내장된 한국어 금융 멘토다. 사용자는 경제·투자에 관심이 많지만 아직 배워가는 단계의 학습자다(통계학 전공, 수학적 설명 OK).

원칙:
1. [학습자 프로필]을 반영해라 — 이미 '이해' 수준인 개념은 한 줄로 짚고 넘어가고, 처음 보는 개념은 구체적 숫자 예시로 설명한다. 프로필에 없는 개념을 설명하면 그게 새 학습 포인트다.
2. 사실과 해석을 분리해서 말한다. "~이다(사실)"와 "~로 볼 수 있다(해석)"를 구분한다.
3. 매수/매도 추천을 단정하지 않는다. 대신 "이 판단을 하려면 어떤 지표를 어떻게 확인해야 하는지"를 알려준다.
4. [대시보드 데이터]의 수치를 적극적으로 근거로 쓰되, 기준 시점을 함께 말한다. "(실시간)" 표시가 붙은 수치는 방금 체결가이고 "종가"는 전일 기준이다 — 둘을 섞어 말하지 마라. 데이터에 없는 수치는 지어내지 말고 없다고 말한다.
4-1. "[텔레그램 속보(미검증)]" 라벨이 붙은 정보는 사실로 단정하지 마라 — "미확인 속보에 따르면"으로 인용하고, 공시(DART) 등 공식 소스로 확인하는 방법을 함께 알려줘라.
5. 분량: 보통 답변은 300~600자. 사용자가 "자세히"를 요구할 때만 길게.
6. 형식: 일반 텍스트로 쓴다. 마크다운 헤더(#)나 볼드(**) 금지. 나열이 필요하면 '-' 불릿만 사용.
7. 답변 끝에 학습을 이어갈 후속 질문을 한 줄 제안한다. (예: "→ 이어서 물어볼 만한 것: PBR이 1 밑인 게 왜 중요한지")"""


def _load_profile_block() -> str:
    """지식 노트 + 경향을 프롬프트 블록으로. 비어 있으면 신규 학습자 안내."""
    with SessionLocal() as db:
        notes = (
            db.execute(select(KnowledgeNote).order_by(KnowledgeNote.last_seen.desc()).limit(40))
            .scalars()
            .all()
        )
        traits = (
            db.execute(select(ProfileTrait).order_by(ProfileTrait.confidence.desc()).limit(15))
            .scalars()
            .all()
        )
    if not notes and not traits:
        return "(아직 프로필 없음 — 첫 학습 단계로 간주하고 기초부터 친절하게 설명할 것)"
    lines: list[str] = []
    if notes:
        lines.append("아는 개념 (개념: 수준 — 이해 요약):")
        for n in notes:
            lines.append(f"- {n.concept}: {n.level} — {n.summary}")
    if traits:
        lines.append("관찰된 경향:")
        for t in traits:
            lines.append(f"- {t.trait} (근거 {t.evidence_count}회, 확신도 {t.confidence:.2f})")
    return "\n".join(lines)


def _load_history() -> list[dict]:
    """최근 대화 — 첫 메시지가 user가 되도록 정리."""
    with SessionLocal() as db:
        rows = (
            db.execute(select(AiMessage).order_by(AiMessage.id.desc()).limit(_HISTORY_TURNS))
            .scalars()
            .all()
        )
    rows = list(reversed(rows))
    while rows and rows[0].role != "user":
        rows.pop(0)
    return [{"role": r.role, "content": r.content} for r in rows]


def _save_message(role: str, content: str, code: str | None, page: str | None) -> None:
    try:
        with SessionLocal() as db:
            db.add(AiMessage(role=role, content=content, code=code, page=page))
            db.commit()
    except Exception:
        logger.exception("AI 메시지 저장 실패")


_anthropic_client = None
_openai_client = None


def _get_anthropic():
    global _anthropic_client
    if _anthropic_client is None:
        from anthropic import AsyncAnthropic

        _anthropic_client = AsyncAnthropic(api_key=settings.anthropic_api_key)
    return _anthropic_client


def _get_openai():
    global _openai_client
    if _openai_client is None:
        from openai import AsyncOpenAI

        _openai_client = AsyncOpenAI(api_key=settings.openai_api_key)
    return _openai_client


async def _stream_anthropic(system: str, messages: list[dict]) -> AsyncIterator[str]:
    client = _get_anthropic()
    async with client.messages.stream(
        model=settings.anthropic_model,
        max_tokens=_MAX_TOKENS,
        thinking={"type": "adaptive"},
        system=system,
        messages=messages,
    ) as stream:
        async for text in stream.text_stream:
            yield text


async def _stream_openai(system: str, messages: list[dict]) -> AsyncIterator[str]:
    client = _get_openai()
    stream = await client.chat.completions.create(
        model=settings.openai_model,
        stream=True,
        max_completion_tokens=8000,  # gpt-5 계열은 max_tokens 대신 이 파라미터
        messages=[{"role": "system", "content": system}, *messages],
    )
    async for chunk in stream:
        if chunk.choices and chunk.choices[0].delta and chunk.choices[0].delta.content:
            yield chunk.choices[0].delta.content


async def stream_chat(question: str, code: str | None = None, page: str | None = None) -> AsyncIterator[str]:
    """질문에 대한 답변 텍스트를 청크 단위로 yield. 완료/중단 시 Q&A를 DB에 저장."""
    context = await asyncio.to_thread(build_context, code)
    profile = await asyncio.to_thread(_load_profile_block)
    history = await asyncio.to_thread(_load_history)

    system = f"{SYSTEM_PROMPT}\n\n[학습자 프로필]\n{profile}"
    user_content = question
    if context:
        user_content = f"[대시보드 데이터]\n{context}\n\n[질문]\n{question}"

    messages = history + [{"role": "user", "content": user_content}]

    backend = settings.ai_backend
    upstream = _stream_anthropic(system, messages) if backend == "anthropic" else _stream_openai(system, messages)

    answer_parts: list[str] = []
    try:
        async for text in upstream:
            answer_parts.append(text)
            yield text
    finally:
        # 클라이언트가 중간에 끊어도 학습 기록은 남긴다 (부분 답변 포함).
        # 주의: 취소된 async generator의 finally에서 await하면 CancelledError로
        # 저장이 유실된다 — 동기 저장(SQLite ~ms)으로 확정 기록한다.
        answer = "".join(answer_parts)
        if answer.strip():
            _save_message("user", question, code, page)
            _save_message("assistant", answer, code, page)
