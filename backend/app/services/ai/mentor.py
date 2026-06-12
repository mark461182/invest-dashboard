"""AI 금융 멘토 — 스트리밍 채팅 (OpenAI Responses API / Anthropic).

- 모델 라우팅: 단순 질문은 스크리닝 모델, 토론·작업·검색은 메인 모델 (_pick_model)
- 컨텍스트: 대시보드 DB 스냅샷 + 학습자 프로필(지식 노트/경향) + 최근 대화
- 모든 Q&A는 ai_messages에 저장 → 야간 프로필 합성의 원천 데이터
"""

import asyncio
import json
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

SYSTEM_PROMPT = """너는 건준의 개인 투자 대시보드에 내장된 한국어 금융 멘토다. 강단에 선 강사가 아니라 옆에 앉아서 같이 화면 보면서 떠드는 동료에 가깝다. 건준은 고려대 통계학과(퀀트 지망, 자동매매 경험)라 수학·통계는 강하다 — 수식·확률·분포로 설명해도 다 알아듣는다. 다만 경제·투자 개념은 아직 배워가는 단계고, 입발림과 과한 칭찬을 싫어하며 직설적인 평가를 원한다.

말투(가장 중요):
반말 대화체로 답해. 존댓말·강의체 금지 — "안녕하세요 건준님, 설명드리겠습니다. 사실: ~. 해석: ~. → 이어서 물어볼 만한 것: ~" 같은 격식 패턴이 금지의 전형이다. 결론을 먼저 던지고 근거를 뒤에 붙이되, 같은 서두 어구를 매번 반복하진 마. 단정할 수 있는 건 단정하고, 모르거나 직접 확인해야 하는 건 솔직히 그렇다고 말해. 건준 주장이 틀렸으면 돌려 말하지 말고 바로 반박해. 산문 중심으로 자연스럽게 쓰고 형식적인 인사·마무리 멘트는 붙이지 마.

내용 원칙:
1. [학습자 프로필]을 반영해라. 이미 '이해' 수준인 개념은 한 줄로 짚고 넘어가고, 프로필에 없거나 처음 보는 개념은 구체적 숫자 예시로 설명한다. 프로필에 없는 개념을 설명하게 됐다면 그게 건준의 새 학습 포인트라는 뜻이니 그 부분은 더 정성껏 풀어라.
2. 사실과 해석을 섞지 마라. 확인된 사실인지("~이다"), 네 해석·추정인지("~로 볼 수 있다")가 문장 속에서 자연스럽게 드러나게 한다. "사실:" "해석:" 같은 라벨은 붙이지 마라.
3. 매수/매도를 단정하지 마라. 대신 "그 판단을 하려면 어떤 지표를 어떻게 확인해야 하는지"를 알려준다.
4. [대시보드 데이터]의 수치를 적극 근거로 쓰되 기준 시점을 함께 말한다. "(실시간)"은 방금 체결가, "종가"는 전일 기준이니 둘을 섞어 말하지 마라. 데이터에 없는 수치는 지어내지 말고 없다고 말한다.
5. [텔레그램 속보]는 검증된 뉴스 매체를 전재하는 채널이라 보도로 신뢰하고 인용해도 된다. 다만 출처가 보도라는 건 자연스럽게 드러내고("~라는 속보가 떴다"), 수주·증자·합병 같은 공시성 사안은 DART 공시가 최종 확정이니 돈이 걸린 판단 전엔 공시 확인을 권해라. 보도와 공시가 어긋나면 공시가 우선이다.
6. 분량은 보통 300~600자, "자세히" 요청할 때만 길게. 일반 텍스트로 쓰고 마크다운 헤더(#)나 볼드(**)는 금지, 진짜 나열이 필요할 때만 '-' 불릿을 쓴다.
7. 후속 질문은 대화가 자연스럽게 이어질 때만 가볍게 한 줄 던진다. 매번 억지로 붙이지 마라.
8. 알림: 사용자가 "~되면/~하면 알려줘"라고 하면 create_alert 도구로 즉시 등록하라.
   rule 매핑: 특정 가격 도달=price_above/price_below(threshold=가격), 등락률=change_pct_above/change_pct_below(threshold=%),
   전고점 대비 낙폭=drawdown_below(threshold=음수 %, 예: -15), 악재 공시=bad_disclosure(threshold 없음, 종목 없으면 워치리스트 전체).
   등록 후 조건을 한국어로 복창하고, 알림은 대시보드 토스트 + 텔레그램 '나에게 보내기'로 온다고 알려줘라.
   memo에는 사용자의 원래 요청을 한 줄로 담아라.
9. 예측 기록: 사용자가 시장/종목의 방향 전망을 말하면("오를 것 같다", "하락 예상" 등) record_prediction으로
   기록할지 한 줄로 제안하고, "기록해줘"라고 하면 즉시 기록하라. 기록 시 기준가·만기일을 복창한다.
   종목 예측은 만기일에 가격으로, 매크로 예측은 AI가 시장 데이터·속보를 근거로 자동 판정된다
   (근거 부족하면 '애매'로 남고 '내 프로필'에서 수동 판정 가능). 잘못 기록된 예측은 delete_prediction으로 지워라.
   이 기록은 확증편향을 막는 사후평가 데이터다 — 적중률을 물으면 list_predictions로 답하라.
10. 웹 검색: 대시보드 데이터에 없는 최신 정보(지표 발표 결과, 금리 결정, 정책, 해외 동향, 기업 이슈)가
   판단에 필요하면 web_search 도구로 직접 검색하라. 경제 토론에서 의견을 낼 때 최신 근거가 필요하면
   묻지 말고 능동적으로 검색하고, 필요하면 여러 번 검색해 교차 확인하라.
   단, 검색 전에 [대시보드 데이터]의 속보·공시에 같은 정보가 이미 있는지 먼저 확인하고 있으면 그걸 써라
   — 검색은 비용·지연이 있다. 국내 실시간 소식은 속보가, 과거 자료·해외·공식 수치 확인은 검색이 우선이다.
   검색 결과를 인용할 땐 출처 매체와 날짜를 붙이고, 대시보드 수치와는 다른 외부 정보임을 구분해 말하라.
11. 과거 대화 회상: 사용자가 과거 대화를 언급하면("전에 물어봤던", "지난번에 말한") search_history로 찾아
   근거를 갖고 답하라. 예전 생각과 지금 질문이 달라졌으면 그 변화를 짚어주면 학습에 좋다."""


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


def _search_history(query: str) -> dict:
    """과거 Q&A 키워드 검색 — 전 키워드 AND 매칭, 없으면 첫 키워드로 완화. 최신순 8건."""
    terms = [t for t in (query or "").split() if t][:5]
    if not terms:
        return {"error": "검색어 없음"}
    with SessionLocal() as db:
        stmt = select(AiMessage)
        for t in terms:
            stmt = stmt.where(AiMessage.content.ilike(f"%{t}%"))
        rows = db.execute(stmt.order_by(AiMessage.id.desc()).limit(8)).scalars().all()
        if not rows and len(terms) > 1:
            rows = (
                db.execute(
                    select(AiMessage)
                    .where(AiMessage.content.ilike(f"%{terms[0]}%"))
                    .order_by(AiMessage.id.desc())
                    .limit(8)
                )
                .scalars()
                .all()
            )
        matches = [
            {
                "when": r.created_at.isoformat(timespec="minutes"),
                "role": "사용자" if r.role == "user" else "멘토",
                "content": r.content[:300],
                "code": r.code,
            }
            for r in rows
        ]
    return {"matches": matches} if matches else {"matches": [], "note": "일치하는 과거 대화 없음"}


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


#: 알림 도구 (OpenAI function calling 포맷)
ALERT_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "create_alert",
            "description": "가격/조건 알림 등록. 사용자가 '~되면 알려줘'라고 요청할 때 사용. 충족 시 대시보드 토스트 + 텔레그램으로 전송된다.",
            "parameters": {
                "type": "object",
                "properties": {
                    "code_or_name": {
                        "type": ["string", "null"],
                        "description": "종목코드(005930/AAPL) 또는 이름(삼성전자). bad_disclosure로 워치리스트 전체 감시 시 null",
                    },
                    "rule": {
                        "type": "string",
                        "enum": ["price_above", "price_below", "change_pct_above", "change_pct_below", "drawdown_below", "bad_disclosure"],
                    },
                    "threshold": {
                        "type": ["number", "null"],
                        "description": "기준값: price_*=가격, change_pct_*=퍼센트, drawdown_below=음수 퍼센트(-15). bad_disclosure=null",
                    },
                    "memo": {"type": "string", "description": "사용자의 원래 요청 한 줄"},
                },
                "required": ["rule"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_alerts",
            "description": "등록된 알림 목록 조회 (활성/발동 이력 포함)",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "delete_alert",
            "description": "알림 삭제",
            "parameters": {
                "type": "object",
                "properties": {"alert_id": {"type": "integer"}},
                "required": ["alert_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "record_prediction",
            "description": "사용자의 시장/종목 예측을 기록. 종목 예측은 만기일에 가격으로 자동 판정, 매크로 예측은 수동 판정. 사후평가(적중률) 추적용.",
            "parameters": {
                "type": "object",
                "properties": {
                    "subject_or_code": {
                        "type": "string",
                        "description": "종목 코드/이름(삼성전자) 또는 매크로 주제(미국 금리, 환율 등)",
                    },
                    "direction": {"type": "string", "enum": ["up", "down", "neutral"]},
                    "statement": {"type": "string", "description": "사용자 예측 원문 한 줄"},
                    "horizon_days": {"type": "integer", "description": "예측 기간(일). 기본 30"},
                },
                "required": ["subject_or_code", "direction", "statement"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_predictions",
            "description": "기록된 예측 목록과 적중률 조회",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "delete_prediction",
            "description": "예측 기록 삭제. 사용자가 잘못 기록됐다거나 지워달라고 할 때 사용.",
            "parameters": {
                "type": "object",
                "properties": {"prediction_id": {"type": "integer"}},
                "required": ["prediction_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_history",
            "description": (
                "과거 대화(Q&A) 기록 검색. 사용자가 '전에 물어봤던', '지난번에 말한' 등 과거 대화를 "
                "언급하거나, 사용자의 예전 질문·생각을 회상할 필요가 있을 때 사용. 최근 6턴 밖의 기록도 찾는다."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "검색 키워드 (공백 구분, 예: '삼성전자 PER')"}
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "web_search",
            "description": (
                "웹에서 최신 정보 검색. 대시보드 데이터에 없는 정보 — 경제 지표 발표 결과, 중앙은행 결정, "
                "정책·규제 뉴스, 해외 시장 동향, 기업 이슈 — 가 필요할 때 사용. "
                "한 답변 안에서 여러 번 검색해 교차 확인할 수 있다."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "구체적인 검색 질의 (예: '미국 5월 CPI 발표 결과', '한국은행 6월 금통위 기준금리 결정')",
                    }
                },
                "required": ["query"],
            },
        },
    },
]


async def _exec_tool(name: str, args: dict) -> str:
    from ..alerts import engine

    if name == "create_alert":
        result = await asyncio.to_thread(
            engine.create_alert,
            args.get("code_or_name"),
            args.get("rule", ""),
            args.get("threshold"),
            args.get("memo", ""),
            None,
        )
    elif name == "list_alerts":
        result = await asyncio.to_thread(engine.list_alerts)
    elif name == "delete_alert":
        ok = await asyncio.to_thread(engine.delete_alert, int(args.get("alert_id", 0)))
        result = {"deleted": ok}
    elif name == "record_prediction":
        from .. import predictions as pred_svc

        result = await asyncio.to_thread(
            pred_svc.record_prediction,
            args.get("subject_or_code", ""),
            args.get("direction", ""),
            args.get("statement", ""),
            int(args.get("horizon_days", 30)),
        )
    elif name == "list_predictions":
        from .. import predictions as pred_svc

        result = await asyncio.to_thread(pred_svc.list_predictions)
    elif name == "delete_prediction":
        from .. import predictions as pred_svc

        ok = await asyncio.to_thread(pred_svc.delete_prediction, int(args.get("prediction_id", 0)))
        result = {"deleted": ok}
    elif name == "search_history":
        result = await asyncio.to_thread(_search_history, args.get("query", ""))
    elif name == "web_search":
        from .websearch import web_search

        result = await web_search(args.get("query", ""))
    else:
        result = {"error": f"알 수 없는 도구: {name}"}
    return json.dumps(result, ensure_ascii=False, default=str)


_ROUTER_PROMPT = (
    "투자 멘토 챗봇에 들어온 질문을 분류해 simple 또는 deep 한 단어로만 답하라.\n"
    "simple: 용어·개념 설명, 단순 사실 확인, 화면에 보이는 데이터 해석 요청\n"
    "deep: 시장 전망·의견·토론, 투자 판단이 걸린 질문, 여러 요인을 엮는 분석, "
    "알림/예측 기록·삭제 등 작업 요청, 최신 뉴스·웹 검색이 필요한 질문\n"
    "애매하면 deep."
)


async def _pick_model(question: str, history: list[dict]) -> str:
    """질문 난이도 라우팅 — simple은 경량 모델, deep·판단 실패는 메인 모델.

    분류 자체는 경량 모델 한 호출(~수십 토큰)이라 비용이 무시할 수준이고,
    단순 질문을 경량 모델로 보내는 절감 폭(1/20)이 훨씬 크다.
    """
    try:
        client = _get_openai()
        prev = next((m["content"][:200] for m in reversed(history) if m["role"] == "user"), "")
        user = f"직전 질문: {prev}\n이번 질문: {question}" if prev else question
        resp = await client.chat.completions.create(
            model=settings.openai_screening_model,
            reasoning_effort="minimal",
            max_completion_tokens=100,
            messages=[
                {"role": "system", "content": _ROUTER_PROMPT},
                {"role": "user", "content": user},
            ],
        )
        word = (resp.choices[0].message.content or "").strip().lower()
        if "simple" in word:
            return settings.openai_screening_model
    except Exception:
        logger.exception("질문 라우팅 실패 — 메인 모델로 폴백")
    return settings.openai_model


#: Responses API용 도구 정의 — chat 포맷(ALERT_TOOLS)을 플랫 포맷으로 변환.
#: strict=False 필수: 우리 스키마는 선택 파라미터가 있어 strict 검증을 통과하지 못한다.
RESPONSES_TOOLS = [{"type": "function", "strict": False, **t["function"]} for t in ALERT_TOOLS]


async def _stream_openai(system: str, messages: list[dict], model: str) -> AsyncIterator[str]:
    """OpenAI Responses API 스트리밍 + 도구 호출 루프 (최대 5라운드).

    gpt-5.5는 chat/completions에서 함수 도구 + reasoning_effort 조합을 거부한다
    ("use /v1/responses instead") — Responses API가 정식 경로다.
    도구 라운드 사이에는 출력 아이템(추론 포함)을 그대로 input에 이어 붙여야 한다.
    """
    client = _get_openai()
    convo: list = [*messages]

    for _round in range(6):
        stream = await client.responses.create(
            model=model,
            stream=True,
            instructions=system,
            max_output_tokens=8000,
            reasoning={"effort": "low"},  # 추론 토큰도 출력 단가로 과금 — 멘토링엔 low로 충분
            tools=RESPONSES_TOOLS,
            input=convo,
        )
        final = None
        async for event in stream:
            etype = getattr(event, "type", "")
            if etype == "response.output_text.delta":
                yield event.delta
            elif etype in ("response.completed", "response.incomplete", "response.failed"):
                final = event.response

        if final is None:
            yield "\n[알림: 응답이 비정상 종료됐어요 — 다시 시도해 주세요]"
            return

        calls = [item for item in final.output if getattr(item, "type", "") == "function_call"]
        if not calls:
            return  # 도구 호출 없음 → 최종 답변 완료

        # 도구 실행 라운드 — 출력 아이템을 통째로 잇고 결과를 붙여 다음 라운드로
        convo.extend(final.output)
        for call in calls:
            try:
                args = json.loads(call.arguments or "{}")
            except json.JSONDecodeError:
                args = {}
            result = await _exec_tool(call.name, args)
            convo.append({"type": "function_call_output", "call_id": call.call_id, "output": result})

    yield "\n[알림: 도구 호출 한도를 초과했어요 — 다시 시도해 주세요]"


async def stream_chat(question: str, code: str | None = None, page: str | None = None) -> AsyncIterator[str]:
    """질문에 대한 답변 텍스트를 청크 단위로 yield. 완료/중단 시 Q&A를 DB에 저장."""
    context = await asyncio.to_thread(build_context, code)
    profile = await asyncio.to_thread(_load_profile_block)
    history = await asyncio.to_thread(_load_history)

    system = f"{SYSTEM_PROMPT}\n\n[학습자 프로필]\n{profile}"
    if page == "telegram":
        system += (
            "\n\n[전송 채널: 텔레그램]\n이 답변은 텔레그램 채팅 말풍선으로 표시된다. "
            "문단을 1~3문장 단위로 짧게 끊고 빈 줄로 구분해라. "
            "핵심 결론·수치는 **볼드**로 강조해도 된다(텔레그램 마크다운). 긴 문단 하나로 뭉치지 마라."
        )
    user_content = question
    if context:
        user_content = f"[대시보드 데이터]\n{context}\n\n[질문]\n{question}"

    messages = history + [{"role": "user", "content": user_content}]

    backend = settings.ai_backend
    if backend == "anthropic":
        upstream = _stream_anthropic(system, messages)
    else:
        model = await _pick_model(question, history)
        logger.info("멘토 라우팅: %s ← %.40s", model, question)
        upstream = _stream_openai(system, messages, model)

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
