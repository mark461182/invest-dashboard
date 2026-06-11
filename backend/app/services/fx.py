"""USD/KRW 환율 (DB 우선, 없으면 FDR 즉석 조회, 최후엔 비상 고정값)."""

import logging
from datetime import date, timedelta

from sqlalchemy import select

from ..database import SessionLocal
from ..models import DailyPrice

logger = logging.getLogger(__name__)

_FALLBACK_RATE = 1400.0  # 모든 소스 실패 시 비상값 (date=None으로 표시)
_STALE_DAYS = 3


def _latest_from_db() -> tuple[float, str] | None:
    with SessionLocal() as db:
        row = db.execute(
            select(DailyPrice.close, DailyPrice.date)
            .where(DailyPrice.code == "USDKRW")
            .order_by(DailyPrice.date.desc())
            .limit(1)
        ).first()
    if row is None:
        return None
    return float(row[0]), row[1].isoformat()


def get_usdkrw() -> dict:
    """{"usdkrw": float, "date": "YYYY-MM-DD"|None}. 3일 이상 오래되면 FDR로 갱신 시도."""
    cached = _latest_from_db()
    if cached is not None:
        rate, d = cached
        if date.fromisoformat(d) >= date.today() - timedelta(days=_STALE_DAYS):
            return {"usdkrw": rate, "date": d}

    # DB가 비었거나 오래됨 → FDR 즉석 조회 후 upsert
    try:
        from .collectors.prices import collect_daily_prices

        collect_daily_prices(["USDKRW"], days=14)
        refreshed = _latest_from_db()
        if refreshed is not None:
            return {"usdkrw": refreshed[0], "date": refreshed[1]}
    except Exception:
        logger.warning("USD/KRW 즉석 갱신 실패", exc_info=True)

    if cached is not None:  # 오래됐어도 있는 게 비상값보단 낫다
        return {"usdkrw": cached[0], "date": cached[1]}

    logger.warning("USD/KRW 소스 전멸 — 비상 고정값 %.0f 사용", _FALLBACK_RATE)
    return {"usdkrw": _FALLBACK_RATE, "date": None}
