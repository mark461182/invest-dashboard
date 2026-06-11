"""AI 컨텍스트/프로필 블록 빌더 — 키 없이도 안전하게 동작해야 한다."""

from app.services.ai.context import build_context
from app.services.ai.mentor import _load_history, _load_profile_block


def test_build_context_market_only_returns_string():
    result = build_context(None)
    assert isinstance(result, str)


def test_build_context_with_stock_code_returns_string():
    # DB에 있든 없든 예외 없이 문자열
    assert isinstance(build_context("005930"), str)
    assert isinstance(build_context("ZZZZZZ"), str)


def test_profile_block_empty_db_is_guidance_text():
    block = _load_profile_block()
    assert isinstance(block, str)
    assert len(block) > 0


def test_history_starts_with_user_or_empty():
    history = _load_history()
    assert isinstance(history, list)
    if history:
        assert history[0]["role"] == "user"
