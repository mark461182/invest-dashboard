"""속보 파이프 — 설정 파싱·스크리닝 스키마·미검증 라벨."""

from app.config import Settings
from app.services.flash.screening import FlashScreen, _SCREEN_PROMPT


def _settings(**kwargs) -> Settings:
    return Settings(_env_file=None, **kwargs)  # .env 격리


def test_channel_list_parsing():
    s = _settings(telegram_channels=" @ch1, @ch2 ,, @ch3 ")
    assert s.telegram_channel_list == ["@ch1", "@ch2", "@ch3"]
    assert _settings(telegram_channels="").telegram_channel_list == []


def test_has_telegram_requires_all_three():
    assert not _settings(telegram_api_id="1", telegram_api_hash="h").has_telegram  # 채널 없음
    assert not _settings(telegram_channels="@a").has_telegram  # 키 없음
    assert _settings(
        telegram_api_id="1", telegram_api_hash="h", telegram_channels="@a"
    ).has_telegram


def test_flash_screen_schema_validates():
    ok = FlashScreen(codes=["005930"], sentiment="악재", importance=0.8, summary="요약")
    assert ok.codes == ["005930"]
    try:
        FlashScreen(codes=[], sentiment="모름", importance=0.5, summary="x")  # type: ignore[arg-type]
        raise AssertionError("잘못된 sentiment가 통과됨")
    except Exception:
        pass


def test_screen_prompt_mentions_unverified():
    assert "검증되지 않은" in _SCREEN_PROMPT
