"""app.market_hours 테스트 — KST/NY 타임존을 명시한 datetime으로 검증.

2026-06-10 = 수요일, 2026-06-13 = 토요일, 2026-06-14 = 일요일.
6월의 뉴욕은 EDT(UTC-4) → KST와 13시간 차.
"""

from datetime import datetime

from app.market_hours import KST, NY, is_krx_open, is_us_open, market_status

WED = 10  # 2026-06-10 수요일
SAT = 13
SUN = 14


# ---- KRX -------------------------------------------------------------
def test_krx_open_weekday_midsession():
    assert is_krx_open(datetime(2026, 6, WED, 10, 0, tzinfo=KST)) is True


def test_krx_closed_before_open():
    assert is_krx_open(datetime(2026, 6, WED, 8, 59, tzinfo=KST)) is False


def test_krx_closed_after_close():
    assert is_krx_open(datetime(2026, 6, WED, 15, 31, tzinfo=KST)) is False


def test_krx_closed_weekend():
    assert is_krx_open(datetime(2026, 6, SAT, 10, 0, tzinfo=KST)) is False
    assert is_krx_open(datetime(2026, 6, SUN, 10, 0, tzinfo=KST)) is False


def test_krx_boundary_open_0900_inclusive():
    assert is_krx_open(datetime(2026, 6, WED, 9, 0, tzinfo=KST)) is True


def test_krx_boundary_close_1530_inclusive():
    assert is_krx_open(datetime(2026, 6, WED, 15, 30, tzinfo=KST)) is True


def test_krx_converts_other_timezones():
    # 뉴욕 화요일 21:00 EDT = KST 수요일 10:00 → 장중
    assert is_krx_open(datetime(2026, 6, 9, 21, 0, tzinfo=NY)) is True


# ---- US --------------------------------------------------------------
def test_us_open_weekday_midsession():
    assert is_us_open(datetime(2026, 6, WED, 10, 0, tzinfo=NY)) is True


def test_us_closed_before_open():
    assert is_us_open(datetime(2026, 6, WED, 9, 29, tzinfo=NY)) is False


def test_us_boundary_open_0930_inclusive():
    assert is_us_open(datetime(2026, 6, WED, 9, 30, tzinfo=NY)) is True


def test_us_close_1600_exclusive():
    assert is_us_open(datetime(2026, 6, WED, 16, 0, tzinfo=NY)) is False


def test_us_closed_weekend():
    assert is_us_open(datetime(2026, 6, SAT, 10, 0, tzinfo=NY)) is False
    assert is_us_open(datetime(2026, 6, SUN, 10, 0, tzinfo=NY)) is False


def test_us_converts_other_timezones():
    # KST 수요일 23:00 = 뉴욕 수요일 10:00 EDT → 장중
    assert is_us_open(datetime(2026, 6, WED, 23, 0, tzinfo=KST)) is True
    # 같은 시각 KRX는 장외
    assert is_krx_open(datetime(2026, 6, WED, 23, 0, tzinfo=KST)) is False


# ---- market_status ----------------------------------------------------
def test_market_status_keys_and_values():
    dt = datetime(2026, 6, WED, 10, 0, tzinfo=KST)
    status = market_status(dt)
    assert set(status.keys()) == {"krx_open", "us_open", "kst"}
    assert status["krx_open"] is True
    # KST 수 10:00 = 뉴욕 화 21:00 → 미국 장외
    assert status["us_open"] is False
    assert status["kst"].startswith("2026-06-10T10:00:00")


def test_market_status_default_now():
    status = market_status()
    assert set(status.keys()) == {"krx_open", "us_open", "kst"}
    assert isinstance(status["krx_open"], bool)
    assert isinstance(status["us_open"], bool)
    assert isinstance(status["kst"], str)
