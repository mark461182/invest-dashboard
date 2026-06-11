"""장 운영시간 판단. 공휴일은 고려하지 않는다(주말+시간만) — MVP 한정."""

from datetime import datetime, time
from zoneinfo import ZoneInfo

KST = ZoneInfo("Asia/Seoul")
NY = ZoneInfo("America/New_York")

KRX_OPEN = time(9, 0)
KRX_CLOSE = time(15, 30)
US_OPEN = time(9, 30)
US_CLOSE = time(16, 0)


def now_kst() -> datetime:
    return datetime.now(KST)


def is_krx_open(dt: datetime | None = None) -> bool:
    dt = (dt or datetime.now(KST)).astimezone(KST)
    if dt.weekday() >= 5:
        return False
    return KRX_OPEN <= dt.time() <= KRX_CLOSE


def is_us_open(dt: datetime | None = None) -> bool:
    dt = (dt or datetime.now(NY)).astimezone(NY)
    if dt.weekday() >= 5:
        return False
    return US_OPEN <= dt.time() < US_CLOSE


def market_status(dt: datetime | None = None) -> dict:
    return {
        "krx_open": is_krx_open(dt),
        "us_open": is_us_open(dt),
        "kst": (dt or now_kst()).astimezone(KST).isoformat(timespec="seconds"),
    }
