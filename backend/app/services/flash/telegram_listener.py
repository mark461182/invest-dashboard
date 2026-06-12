"""텔레그램 속보 리스너 (Telethon, 사용자 계정 API).

- 세션: backend/data/telegram.session — 최초 1회 backend/telegram_login.py로 생성
- 설정된 채널(TELEGRAM_CHANNELS)의 새 메시지만 수신 → 원문 저장 → LLM 스크리닝
- 채널은 설정으로 갈아끼우는 어댑터 — 죽은 채널 감지용으로 채널별 마지막 수신 시각 추적
"""

import asyncio
import contextlib
import json
import logging
from datetime import datetime, timezone

from ...config import DATA_DIR, settings
from ...database import SessionLocal
from ...models import NewsFlash
from .screening import screen_flash

logger = logging.getLogger(__name__)

SESSION_PATH = DATA_DIR / "telegram"  # telethon이 .session 확장자 자동 추가

#: 채널별 마지막 수신 시각 (생존 모니터링용, /api/events/flashes/sources에서 노출)
last_received: dict[str, datetime] = {}


def _channel_label(entity) -> str:
    """채널 표시명: @username → (콜렉터블 유저네임) → 제목 → 숫자 ID."""
    username = getattr(entity, "username", None)
    if not username:
        for u in getattr(entity, "usernames", None) or []:
            if getattr(u, "username", None):
                username = u.username
                break
    if username:
        return f"@{username}"
    title = getattr(entity, "title", None)
    if title:
        return str(title)[:30]
    return str(getattr(entity, "id", "?"))


def _save_flash(channel: str, msg_id: str, ts: datetime, text: str) -> int | None:
    """원문 저장 (중복은 무시). 반환: row id 또는 None."""
    try:
        with SessionLocal() as db:
            flash = NewsFlash(
                source="telegram",
                channel=channel,
                msg_id=msg_id,
                ts=ts.replace(tzinfo=None),
                text=text,
            )
            db.add(flash)
            db.commit()
            return flash.id
    except Exception:
        # UNIQUE 충돌(재수신) 등 — 조용히 무시
        logger.debug("flash 저장 스킵 (%s/%s)", channel, msg_id, exc_info=True)
        return None


def _apply_screen(flash_id: int, text: str) -> None:
    result = screen_flash(text)
    if result is None:
        return
    try:
        with SessionLocal() as db:
            flash = db.get(NewsFlash, flash_id)
            if flash is None:
                return
            flash.screened = True
            flash.codes = json.dumps(result.codes, ensure_ascii=False)
            flash.sentiment = result.sentiment
            flash.importance = max(0.0, min(1.0, result.importance))
            flash.summary = result.summary
            db.commit()
    except Exception:
        logger.exception("flash 스크리닝 결과 저장 실패")


class TelegramFlashListener:
    def __init__(self) -> None:
        self._client = None
        self._task: asyncio.Task | None = None

    @staticmethod
    def session_exists() -> bool:
        return SESSION_PATH.with_suffix(".session").exists()

    async def send_to_me(self, text: str) -> bool:
        """텔레그램 '나에게 보내기'(Saved Messages)로 알림 전송."""
        client = self._client
        if client is None or not client.is_connected():
            return False
        try:
            await client.send_message("me", text)
            return True
        except Exception:
            logger.exception("텔레그램 알림 전송 실패")
            return False

    async def start(self) -> None:
        if not settings.has_telegram:
            logger.info("텔레그램 미설정 (키/채널 없음) — 속보 리스너 비활성")
            return
        if not self.session_exists():
            logger.warning(
                "텔레그램 세션 없음 — backend/telegram_login.py를 먼저 실행하세요 (속보 리스너 비활성)"
            )
            return
        self._task = asyncio.create_task(self._run(), name="telegram-flash-listener")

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

    async def _run(self) -> None:
        from telethon import TelegramClient, events

        client = TelegramClient(str(SESSION_PATH), int(settings.telegram_api_id), settings.telegram_api_hash)
        self._client = client
        try:
            await client.connect()
            if not await client.is_user_authorized():
                logger.warning("텔레그램 세션 만료 — backend/telegram_login.py 재실행 필요")
                return

            entities = []
            for handle in settings.telegram_channel_list:
                try:
                    entities.append(await client.get_entity(handle))
                except Exception:
                    logger.exception("텔레그램 채널 해석 실패: %s (목록에서 제외)", handle)
            if not entities:
                logger.warning("수신 가능한 텔레그램 채널 없음 — 리스너 종료")
                return

            async def on_message(event):
                try:
                    text = (event.raw_text or "").strip()
                    if not text:
                        return  # 미디어 전용 메시지 스킵
                    chat = await event.get_chat()
                    channel = _channel_label(chat)
                    last_received[channel] = datetime.now(timezone.utc)
                    ts = event.message.date or datetime.now(timezone.utc)
                    flash_id = await asyncio.to_thread(
                        _save_flash, channel, str(event.message.id), ts, text
                    )
                    if flash_id is not None:
                        await asyncio.to_thread(_apply_screen, flash_id, text)
                except Exception:
                    logger.exception("텔레그램 메시지 처리 실패")

            client.add_event_handler(on_message, events.NewMessage(chats=entities))
            logger.info("텔레그램 속보 리스너 시작: %d개 채널", len(entities))

            # 같은 클라이언트에 '나에게 보내기' 양방향 멘토 채팅도 단다
            from ..ai.telegram_chat import register as register_mentor_chat

            register_mentor_chat(client)

            # 콜드스타트 백필: 채널당 최근 30개 — 컴퓨터 꺼져 있던 동안 놓친 속보를
            # 재부팅 시 메운다 (중복은 _save_flash가 무시, 이미 스크리닝된 건 재호출 없음)
            for entity in entities:
                try:
                    channel = _channel_label(entity)
                    async for msg in client.iter_messages(entity, limit=30):
                        text = (msg.raw_text or "").strip()
                        if not text:
                            continue
                        flash_id = await asyncio.to_thread(
                            _save_flash, channel, str(msg.id), msg.date, text
                        )
                        if flash_id is not None:
                            await asyncio.to_thread(_apply_screen, flash_id, text)
                    last_received.setdefault(channel, datetime.now(timezone.utc))
                except Exception:
                    logger.exception("백필 실패: %s", getattr(entity, "username", entity))

            await client.run_until_disconnected()
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("텔레그램 리스너 오류 — 60초 후 재시작")
            await asyncio.sleep(60)
            self._task = asyncio.create_task(self._run(), name="telegram-flash-listener")


listener = TelegramFlashListener()
