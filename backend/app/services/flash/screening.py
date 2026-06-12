"""속보 LLM 스크리닝 — 저가 모델로 종목 매핑·악재/호재·중요도 판정.

설계 원칙 (편향 대응):
- 속보는 검증된 뉴스 매체 전재(보도 등급)로 취급 — 단 공시성 사안의 확정은 DART 공시가 우선.
- 워치리스트 종목과의 관련성만 매핑 (무관한 속보는 importance 낮게).
"""

import logging
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy import select

from ...config import settings
from ...database import SessionLocal
from ...models import Stock, WatchlistItem

logger = logging.getLogger(__name__)


class FlashScreen(BaseModel):
    codes: list[str] = Field(description="관련된 워치리스트 종목코드만. 없으면 빈 배열")
    sentiment: Literal["악재", "호재", "중립"]
    importance: float = Field(description="투자 판단 관련 중요도 0~1. 광고/잡담/무관 뉴스는 0.1 이하")
    summary: str = Field(description="한 줄 요약 (40자 이내, 한국어)")


_SCREEN_PROMPT = """다음은 텔레그램 속보 채널에서 방금 수신한 메시지다. 출처가 검증되지 않은 속보임을 전제로 분류만 하라.

[사용자 워치리스트]
{watchlist}

[메시지]
{text}

규칙:
- codes: 메시지가 직접 관련된 워치리스트 종목코드만. 시장 전반 뉴스(금리/환율/지수)는 빈 배열.
- sentiment: 해당 종목(또는 시장)에 악재/호재/중립.
- importance: 투자 판단에 영향 줄 만하면 0.5+, 광고·홍보·리딩방 권유·잡담은 0.1 이하.
- summary: 핵심만 한 줄."""


def _watchlist_block() -> str:
    with SessionLocal() as db:
        rows = db.execute(
            select(WatchlistItem.code, Stock.name)
            .join(Stock, Stock.code == WatchlistItem.code, isouter=True)
            .order_by(WatchlistItem.rank)
        ).all()
    if not rows:
        return "(비어 있음)"
    return "\n".join(f"- {code}: {name or code}" for code, name in rows)


def screen_flash(text: str) -> FlashScreen | None:
    """속보 1건 분류. AI 키 없거나 실패 시 None (원문은 이미 저장돼 있음)."""
    if not settings.has_ai:
        return None
    prompt = _SCREEN_PROMPT.format(watchlist=_watchlist_block(), text=text[:2000])
    try:
        if settings.ai_backend == "openai":
            from openai import OpenAI

            completion = OpenAI(api_key=settings.openai_api_key).beta.chat.completions.parse(
                model=settings.openai_screening_model,
                reasoning_effort="low",  # 태깅 작업 — 추론 토큰 절감
                messages=[{"role": "user", "content": prompt}],
                response_format=FlashScreen,
            )
            return completion.choices[0].message.parsed

        from anthropic import Anthropic

        response = Anthropic(api_key=settings.anthropic_api_key).messages.parse(
            model=settings.anthropic_screening_model,
            max_tokens=2000,
            messages=[{"role": "user", "content": prompt}],
            output_format=FlashScreen,
        )
        return response.parsed_output
    except Exception:
        logger.exception("속보 스크리닝 실패")
        return None
