"""텔레그램 '나에게 보내기' 양방향 멘토 채팅.

- Saved Messages에 직접 입력한 텍스트 → 멘토 질문 → 같은 채팅에 답장
  (밖에서 폰으로 묻는 용도 — Q&A는 웹 채팅과 동일하게 ai_messages에 쌓여
  프로필 합성 루프에 포함된다)
- 전달(forward)한 메시지는 저장용 메모로 간주하고 무시
- 우리가 보낸 메시지(알림 🔔, 멘토 답장 🤖)는 마커 + 메시지 ID 이중 필터로
  무한 루프를 막는다 (자기 클라이언트가 보낸 메시지도 NewMessage 이벤트가 뜬다)
"""

import asyncio
import logging

from ...config import settings

logger = logging.getLogger(__name__)

REPLY_PREFIX = "🤖 "
#: 우리가 만들어내는 메시지 마커 — 이걸로 시작하면 질문이 아니다
_SKIP_PREFIXES = ("🤖", "🔔")
_MSG_LIMIT = 4000  # 텔레그램 메시지 길이 한도(4096) 아래로 분할

_own_ids: set[int] = set()
_lock = asyncio.Lock()  # 질문 직렬화 — 대화 이력(최근 6턴 주입) 일관성


def should_handle(text: str, is_forward: bool, msg_id: int) -> bool:
    """이 Saved Messages 메시지를 멘토 질문으로 처리할지 — 순수 함수(테스트용)."""
    if not text:
        return False
    if msg_id in _own_ids:
        return False
    if text.startswith(_SKIP_PREFIXES):
        return False
    if is_forward:
        return False
    return True


def _split(text: str) -> list[str]:
    return [text[i : i + _MSG_LIMIT] for i in range(0, len(text), _MSG_LIMIT)]


async def _answer(client, question: str, reply_to: int | None = None) -> None:
    from .mentor import stream_chat

    async with _lock:
        try:
            async with client.action("me", "typing"):
                parts: list[str] = []
                async for chunk in stream_chat(question, code=None, page="telegram"):
                    parts.append(chunk)
            answer = "".join(parts).strip() or "(빈 응답)"
        except Exception as e:
            logger.exception("텔레그램 멘토 답변 생성 실패")
            answer = f"답변 생성 실패: {e}"
        for piece in _split(REPLY_PREFIX + answer):
            # 질문 메시지에 답장으로 연결 — Saved Messages에서 Q→A가 묶여 보인다
            sent = await client.send_message("me", piece, reply_to=reply_to)
            _own_ids.add(sent.id)
        if len(_own_ids) > 500:
            _own_ids.clear()  # 메모리 캡 — 마커 필터가 1차 방어라 비워도 안전


def register(client) -> None:
    """속보 리스너의 텔레그램 클라이언트에 멘토 채팅 핸들러를 단다."""
    if not settings.has_ai:
        logger.info("AI 키 없음 — 텔레그램 멘토 채팅 비활성")
        return

    from telethon import events

    async def on_saved_message(event):
        try:
            text = (event.raw_text or "").strip()
            if not should_handle(text, event.message.fwd_from is not None, event.message.id):
                return
            logger.info("텔레그램 멘토 질문: %.60s", text)
            await _answer(client, text, reply_to=event.message.id)
        except Exception:
            logger.exception("텔레그램 멘토 채팅 처리 실패")

    client.add_event_handler(on_saved_message, events.NewMessage(chats="me", outgoing=True))
    logger.info("텔레그램 양방향 멘토 채팅 활성 — '나에게 보내기'에 질문을 쓰면 답장")
