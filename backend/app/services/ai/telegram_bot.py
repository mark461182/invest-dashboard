"""전용 멘토 봇 — TELEGRAM_BOT_TOKEN 설정 시 활성 (BotFather 발급).

Saved Messages 방식의 가독성 문제를 해결한다: 거기선 질문도 답변도 전부
'내 말풍선'(오른쪽·같은 색)이라 대화로 안 보인다. 봇과의 1:1 채팅은
질문=오른쪽, 답변=왼쪽 말풍선 — 진짜 채팅 UI가 된다.

- 보안: 소유자만 응답. 소유자 ID는 속보 리스너(사용자 계정)의 me.id에서
  자동 해석해 KV(telegram_owner_id)에 캐시 — 별도 설정 불필요.
- 스트리밍: placeholder를 먼저 보내고 1.5초마다 edit — 답이 실시간으로 자란다.
- Q&A는 page='telegram'으로 ai_messages에 적재 — 프로필 합성 루프 동일 포함.
"""

import asyncio
import contextlib
import logging

from ...config import DATA_DIR, settings
from ...database import SessionLocal
from ...models import DashboardState
from .telegram_chat import _split

logger = logging.getLogger(__name__)

BOT_SESSION_PATH = DATA_DIR / "telegram_bot"  # telethon이 .session 확장자 자동 추가
_OWNER_KEY = "telegram_owner_id"
_EDIT_INTERVAL = 1.5  # 초 — 텔레그램 edit 레이트리밋 고려


def _load_owner_id() -> int | None:
    with SessionLocal() as db:
        row = db.get(DashboardState, _OWNER_KEY)
        return int(row.value) if row else None


def _save_owner_id(owner_id: int) -> None:
    with SessionLocal() as db:
        row = db.get(DashboardState, _OWNER_KEY)
        if row is None:
            db.add(DashboardState(key=_OWNER_KEY, value=str(owner_id)))
        else:
            row.value = str(owner_id)
        db.commit()


class TelegramMentorBot:
    def __init__(self) -> None:
        self._client = None
        self._task: asyncio.Task | None = None
        self._owner_id: int | None = None
        self._lock = asyncio.Lock()  # 질문 직렬화 — 대화 이력 일관성

    async def start(self) -> None:
        if not settings.has_telegram_bot:
            logger.info("TELEGRAM_BOT_TOKEN 미설정 — 멘토 봇 비활성 (Saved Messages 채팅은 별도)")
            return
        if not settings.has_ai:
            logger.info("AI 키 없음 — 멘토 봇 비활성")
            return
        self._task = asyncio.create_task(self._run(), name="telegram-mentor-bot")

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await self._task
            self._task = None
        if self._client is not None:
            with contextlib.suppress(Exception):
                await self._client.disconnect()
            self._client = None

    async def _resolve_owner(self) -> int | None:
        """소유자 텔레그램 ID — KV 캐시 → 사용자 계정 클라이언트의 me.id."""
        if self._owner_id is not None:
            return self._owner_id
        cached = _load_owner_id()
        if cached is not None:
            self._owner_id = cached
            return cached
        from ..flash.telegram_listener import listener

        user_client = listener._client
        if user_client is not None and user_client.is_connected():
            try:
                me = await user_client.get_me()
                if me is not None:
                    self._owner_id = me.id
                    _save_owner_id(me.id)
                    return me.id
            except Exception:
                logger.exception("소유자 ID 해석 실패")
        return None

    async def _run(self) -> None:
        from telethon import TelegramClient, events

        client = TelegramClient(
            str(BOT_SESSION_PATH), int(settings.telegram_api_id), settings.telegram_api_hash
        )
        self._client = client
        try:
            await client.start(bot_token=settings.telegram_bot_token)

            async def on_message(event):
                try:
                    if not event.is_private:
                        return
                    owner = await self._resolve_owner()
                    if owner is None or event.sender_id != owner:
                        logger.warning("멘토 봇: 비소유자 메시지 무시 (sender=%s)", event.sender_id)
                        return
                    text = (event.raw_text or "").strip()
                    if not text:
                        return
                    if text == "/start":
                        await event.reply("연결됐어. 여기에 질문하면 대시보드 데이터 보고 바로 답할게.")
                        return
                    logger.info("멘토 봇 질문: %.60s", text)
                    await self._answer(event, text)
                except Exception:
                    logger.exception("멘토 봇 메시지 처리 실패")

            client.add_event_handler(on_message, events.NewMessage(incoming=True))
            me = await client.get_me()
            logger.info("텔레그램 멘토 봇 시작: @%s", getattr(me, "username", "?"))
            await client.run_until_disconnected()
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("멘토 봇 오류 — 60초 후 재시작")
            await asyncio.sleep(60)
            self._task = asyncio.create_task(self._run(), name="telegram-mentor-bot")

    async def _answer(self, event, question: str) -> None:
        from .mentor import stream_chat

        async with self._lock:
            loop = asyncio.get_running_loop()
            placeholder = await event.reply("…")
            parts: list[str] = []
            last_edit = loop.time()
            try:
                async for chunk in stream_chat(question, code=None, page="telegram"):
                    parts.append(chunk)
                    now = loop.time()
                    partial = "".join(parts).strip()
                    if now - last_edit >= _EDIT_INTERVAL and partial:
                        last_edit = now
                        with contextlib.suppress(Exception):
                            await placeholder.edit(partial[:3900] + " ▌")
                answer = "".join(parts).strip() or "(빈 응답)"
            except Exception as e:
                logger.exception("멘토 봇 답변 생성 실패")
                answer = f"답변 생성 실패: {e}"
            pieces = _split(answer)
            with contextlib.suppress(Exception):
                await placeholder.edit(pieces[0])
            for extra in pieces[1:]:
                with contextlib.suppress(Exception):
                    await event.respond(extra)


bot = TelegramMentorBot()
