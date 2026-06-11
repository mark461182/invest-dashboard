"""일봉 수집기 (FDR 우선, US는 yfinance fallback) + 최신 시세 헬퍼."""

import logging
from datetime import date, timedelta

import pandas as pd
from sqlalchemy.orm import Session

from ...database import SessionLocal
from ...models import DailyPrice, Stock, WatchlistItem
from ...utils import is_kr_code

logger = logging.getLogger(__name__)

#: 워치리스트 외에 항상 함께 수집하는 지수/FX 코드
INDEX_FX_CODES: list[str] = ["KS11", "KQ11", "US500", "IXIC", "VIX", "USDKRW"]

#: FDR 티커 매핑 (그 외는 코드 그대로)
_FDR_TICKER: dict[str, str] = {"USDKRW": "USD/KRW"}

#: FDR 실패 시 yfinance fallback 심볼
_YF_FALLBACK: dict[str, str] = {
    "US500": "^GSPC",
    "IXIC": "^IXIC",
    "VIX": "^VIX",
    "USDKRW": "KRW=X",
    "KS11": "^KS11",
    "KQ11": "^KQ11",
}

#: 최근 N일 구간은 기존 행도 값 갱신
_REFRESH_DAYS = 7


def get_watchlist_codes() -> list[str]:
    """워치리스트 코드 목록 (rank 오름차순)."""
    with SessionLocal() as db:
        rows = (
            db.query(WatchlistItem.code)
            .order_by(WatchlistItem.rank.asc(), WatchlistItem.id.asc())
            .all()
        )
    return [r[0] for r in rows]


def _clean(value) -> float | None:
    """NaN/None → None, 그 외 float."""
    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _fetch_df(code: str, start: date) -> pd.DataFrame | None:
    """코드 하나의 일봉 DataFrame. FDR 우선, 실패 시 yfinance fallback."""
    ticker = _FDR_TICKER.get(code, code)
    try:
        import FinanceDataReader as fdr

        df = fdr.DataReader(ticker, start.isoformat())
        if df is not None and not df.empty:
            return df
        logger.warning("FDR 빈 결과: %s", code)
    except Exception:
        logger.warning("FDR 조회 실패: %s", code, exc_info=True)

    yf_symbol = _YF_FALLBACK.get(code)
    if yf_symbol is None and not is_kr_code(code):
        yf_symbol = code
    if yf_symbol is None:
        return None
    try:
        import yfinance as yf

        df = yf.download(
            yf_symbol, start=start.isoformat(), progress=False, auto_adjust=False
        )
        if df is not None and not df.empty:
            if getattr(df.columns, "nlevels", 1) > 1:
                df.columns = df.columns.get_level_values(0)
            return df
    except Exception:
        logger.warning("yfinance fallback 실패: %s (%s)", code, yf_symbol, exc_info=True)
    return None


def _upsert_prices(db: Session, code: str, df: pd.DataFrame) -> int:
    """daily_prices upsert. 신규 date는 insert, 최근 7일은 update. 반환=처리 행수."""
    existing: set[date] = {
        d for (d,) in db.query(DailyPrice.date).filter(DailyPrice.code == code).all()
    }
    refresh_cut = date.today() - timedelta(days=_REFRESH_DAYS)
    new_objs: list[DailyPrice] = []
    updated = 0

    for idx, row in df.iterrows():
        try:
            d = pd.Timestamp(idx).date()
        except (TypeError, ValueError):
            continue
        close = _clean(row.get("Close"))
        if close is None:
            continue
        values = {
            "open": _clean(row.get("Open")),
            "high": _clean(row.get("High")),
            "low": _clean(row.get("Low")),
            "close": close,
            "volume": _clean(row.get("Volume")),
        }
        if d not in existing:
            new_objs.append(DailyPrice(code=code, date=d, **values))
            existing.add(d)
        elif d >= refresh_cut:
            obj = (
                db.query(DailyPrice)
                .filter(DailyPrice.code == code, DailyPrice.date == d)
                .one_or_none()
            )
            if obj is not None:
                obj.open = values["open"]
                obj.high = values["high"]
                obj.low = values["low"]
                obj.close = values["close"]
                obj.volume = values["volume"]
                updated += 1

    if new_objs:
        db.add_all(new_objs)
    db.commit()
    return len(new_objs) + updated


def collect_daily_prices(codes: list[str] | None = None, days: int = 1825) -> int:
    """일봉 수집. codes None이면 워치리스트 + 지수/FX (+VKOSPI 시도)."""
    start = date.today() - timedelta(days=days)
    try_vkospi = False
    if codes is None:
        codes = get_watchlist_codes() + list(INDEX_FX_CODES)
        try_vkospi = True

    seen: set[str] = set()
    codes = [c for c in codes if not (c in seen or seen.add(c))]

    total = 0
    with SessionLocal() as db:
        for code in codes:
            df = _fetch_df(code, start)
            if df is None:
                continue
            try:
                total += _upsert_prices(db, code, df)
            except Exception:
                db.rollback()
                logger.exception("일봉 upsert 실패: %s", code)

        if try_vkospi:
            try:
                import FinanceDataReader as fdr

                df = fdr.DataReader("VKOSPI", start.isoformat())
                if df is not None and not df.empty:
                    db.merge(
                        Stock(
                            code="VKOSPI",
                            name="V-KOSPI",
                            market="INDEX",
                            currency="KRW",
                        )
                    )
                    db.commit()
                    total += _upsert_prices(db, "VKOSPI", df)
            except Exception:
                logger.info("VKOSPI 수집 불가 — 무시 (실현변동성 프록시 사용)")

    logger.info("collect_daily_prices 완료: %d개 코드, %d행", len(codes), total)
    return total


def get_latest_quote(db: Session, code: str) -> dict | None:
    """최근 2행으로 close/prev_close/change/change_pct/volume/updated_date 계산."""
    rows = (
        db.query(DailyPrice)
        .filter(DailyPrice.code == code)
        .order_by(DailyPrice.date.desc())
        .limit(2)
        .all()
    )
    if not rows:
        return None
    last = rows[0]
    prev = rows[1] if len(rows) > 1 else None
    close = float(last.close)
    prev_close = float(prev.close) if prev is not None else None
    change = close - prev_close if prev_close is not None else None
    change_pct = (
        change / prev_close * 100.0
        if change is not None and prev_close not in (None, 0)
        else None
    )
    return {
        "close": close,
        "prev_close": prev_close,
        "change": change,
        "change_pct": change_pct,
        "volume": float(last.volume) if last.volume is not None else None,
        "updated_date": last.date.isoformat(),
    }
