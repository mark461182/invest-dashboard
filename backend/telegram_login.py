"""텔레그램 최초 1회 로그인 — 세션 파일 생성.

사용법 (새 터미널에서, 인터랙티브):
    cd ~/invest-dashboard/backend
    .venv/bin/python telegram_login.py

전화번호(+8210...)와 텔레그램 앱으로 오는 인증코드를 입력하면
backend/data/telegram.session이 생성되고, 이후 서버가 자동으로 사용한다.
"""

import asyncio

from app.config import settings
from app.services.flash.telegram_listener import SESSION_PATH


async def main() -> None:
    if not settings.telegram_api_id or not settings.telegram_api_hash:
        print("❌ .env에 TELEGRAM_API_ID / TELEGRAM_API_HASH를 먼저 설정하세요")
        return

    from telethon import TelegramClient

    client = TelegramClient(str(SESSION_PATH), int(settings.telegram_api_id), settings.telegram_api_hash)
    await client.start()  # 세션 없으면 전화번호/코드 인터랙티브 입력
    me = await client.get_me()
    print(f"✅ 로그인 성공: {me.first_name} (@{me.username})")
    print(f"   세션 저장: {SESSION_PATH.with_suffix('.session')}")

    channels = settings.telegram_channel_list
    if channels:
        print("\n채널 접근 확인:")
        for handle in channels:
            try:
                entity = await client.get_entity(handle)
                print(f"  ✅ {handle} — {getattr(entity, 'title', '?')}")
            except Exception as e:
                print(f"  ❌ {handle} — {e}")
    else:
        print("\n⚠️  TELEGRAM_CHANNELS가 비어 있음 — .env에 채널을 추가하세요")

    await client.disconnect()
    print("\n완료. 백엔드를 재시작하면 속보 수신이 시작됩니다.")


if __name__ == "__main__":
    asyncio.run(main())
