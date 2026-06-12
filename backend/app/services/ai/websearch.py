"""웹 검색 — 멘토 도구용 서브콜.

호스팅 검색을 쓴다: OpenAI Responses API의 web_search 도구 또는
Anthropic의 web_search 서버 도구. 검색 실행·결과 수집은 전부 제공자
서버에서 일어나고, 우리는 질의 한 번에 정리된 텍스트 + 출처 URL을 받는다.
모델은 스크리닝용 경량 모델을 쓴다 (검색·요약에 큰 모델 불필요).
"""

import logging

from ...config import settings

logger = logging.getLogger(__name__)

_INSTRUCTION = (
    "다음 주제를 웹에서 검색해 한국어로 정리하라. 핵심 사실 위주로 간결하게, "
    "각 사실에 출처 매체명과 보도/발표 날짜를 붙여라. 수치는 정확히 옮겨라.\n\n주제: "
)


async def web_search(query: str) -> dict:
    query = (query or "").strip()
    if not query:
        return {"error": "검색어가 비어 있음"}
    try:
        if settings.ai_backend == "openai":
            return await _openai_search(query)
        if settings.ai_backend == "anthropic":
            return await _anthropic_search(query)
    except Exception as e:
        logger.exception("웹 검색 실패: %s", query)
        return {"error": f"웹 검색 실패: {e}"}
    return {"error": "AI 키가 없어 웹 검색을 쓸 수 없음"}


async def _openai_search(query: str) -> dict:
    from openai import AsyncOpenAI

    client = AsyncOpenAI(api_key=settings.openai_api_key)
    resp = await client.responses.create(
        model=settings.openai_screening_model,
        reasoning={"effort": "low"},  # 검색·요약 작업 — 추론 토큰 절감
        tools=[{"type": "web_search"}],
        input=_INSTRUCTION + query,
    )
    sources: list[dict] = []
    for item in resp.output or []:
        if getattr(item, "type", "") != "message":
            continue
        for part in getattr(item, "content", []) or []:
            for ann in getattr(part, "annotations", []) or []:
                if getattr(ann, "type", "") == "url_citation":
                    sources.append({"title": getattr(ann, "title", ""), "url": getattr(ann, "url", "")})
    # 같은 URL 중복 제거
    seen: set[str] = set()
    sources = [s for s in sources if s["url"] and not (s["url"] in seen or seen.add(s["url"]))]
    return {"result": resp.output_text, "sources": sources[:8]}


async def _anthropic_search(query: str) -> dict:
    from anthropic import AsyncAnthropic

    client = AsyncAnthropic(api_key=settings.anthropic_api_key)
    msg = await client.messages.create(
        model=settings.anthropic_screening_model,
        max_tokens=2000,
        tools=[{"type": "web_search_20250305", "name": "web_search", "max_uses": 3}],
        messages=[{"role": "user", "content": _INSTRUCTION + query}],
    )
    text = "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")
    return {"result": text}
