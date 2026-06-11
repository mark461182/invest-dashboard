"""종목 API: 검색/상세/OHLCV/펀더멘탈/Drawdown/공시/뉴스 (CONTRACT §1 stocks)."""

import asyncio
import json
import logging
import math
import re
from datetime import date, timedelta

from fastapi import APIRouter, HTTPException
from sqlalchemy import or_, select

from ..config import settings
from ..database import SessionLocal
from ..models import DailyPrice, Disclosure, FundamentalDaily, QuarterlyFinancial, Stock
from ..services.collectors import disclosures as disclosures_svc
from ..services.collectors import fundamentals as fundamentals_svc
from ..services.collectors import listings, news_calendar, prices
from ..utils import is_kr_code

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/stocks", tags=["stocks"])

_US_TICKER = re.compile(r"^[A-Za-z.\-]{1,6}$")
_VALID_TF = {"m", "D", "W", "M"}


def _norm_code(code: str) -> str:
    code = code.strip()
    if code.isdigit():
        return code.zfill(6)
    return code.upper()


# ---------------------------------------------------------------- helpers
def _search_db(q: str, limit: int) -> list[dict]:
    pattern = f"%{q}%"
    code_prefix = f"{q.upper()}%" if not q.isdigit() else f"{q}%"
    with SessionLocal() as db:
        rows = (
            db.execute(
                select(Stock)
                .where(
                    Stock.market.notin_(("INDEX", "FX")),
                    or_(Stock.name.ilike(pattern), Stock.code.like(code_prefix)),
                )
                .limit(60)
            )
            .scalars()
            .all()
        )

    q_upper = q.upper()

    def rank(s: Stock) -> tuple:
        return (
            s.code != q_upper and s.code != q.zfill(6),  # 코드 정확일치 최우선
            not s.name.startswith(q),
            len(s.name),
        )

    rows.sort(key=rank)
    return [
        {"code": s.code, "name": s.name, "market": s.market, "currency": s.currency}
        for s in rows[:limit]
    ]


def _has_prices(code: str) -> bool:
    with SessionLocal() as db:
        return (
            db.execute(
                select(DailyPrice.id).where(DailyPrice.code == code).limit(1)
            ).first()
            is not None
        )


async def _ensure(code: str) -> None:
    """종목 마스터 + 일봉 존재 보장. 못 찾으면 404."""
    ok = await asyncio.to_thread(listings.ensure_stock, code)
    if not ok:
        raise HTTPException(status_code=404, detail="종목을 찾을 수 없어요")
    if not await asyncio.to_thread(_has_prices, code):
        await asyncio.to_thread(prices.collect_daily_prices, [code])


# ---------------------------------------------------------------- search
@router.get("/search")
async def search_stocks(q: str = "", limit: int = 10):
    q = q.strip()
    if not q:
        return []
    results = await asyncio.to_thread(_search_db, q, limit)
    if not results and _US_TICKER.match(q):
        # 미등록 US 티커 — on-demand 등록 시도
        if await asyncio.to_thread(listings.ensure_stock, q.upper()):
            results = await asyncio.to_thread(_search_db, q, limit)
    return results


# ---------------------------------------------------------------- detail
@router.get("/{code}")
async def stock_detail(code: str):
    code = _norm_code(code)
    await _ensure(code)

    def _build() -> dict:
        with SessionLocal() as db:
            stock = db.get(Stock, code)
            if stock is None:
                raise HTTPException(status_code=404, detail="종목을 찾을 수 없어요")
            quote = prices.get_latest_quote(db, code) or {}
            cutoff = date.today() - timedelta(days=370)
            rows = db.execute(
                select(DailyPrice.high, DailyPrice.low, DailyPrice.close)
                .where(DailyPrice.code == code, DailyPrice.date >= cutoff)
            ).all()
        highs = [h if h is not None else c for h, _l, c in rows]
        lows = [l if l is not None else c for _h, l, c in rows]
        return {
            "code": stock.code,
            "name": stock.name,
            "market": stock.market,
            "currency": stock.currency,
            "close": quote.get("close"),
            "prev_close": quote.get("prev_close"),
            "change": quote.get("change"),
            "change_pct": quote.get("change_pct"),
            "volume": quote.get("volume"),
            "high_52w": max(highs) if highs else None,
            "low_52w": min(lows) if lows else None,
            "updated_date": quote.get("updated_date"),
        }

    return await asyncio.to_thread(_build)


# ---------------------------------------------------------------- ohlcv
def _resample(candles: list[dict], tf: str) -> list[dict]:
    """일봉 → 주봉(ISO주)/월봉. time은 기간 마지막 실제 거래일."""
    out: list[dict] = []
    cur_key = None
    cur: dict | None = None
    for c in candles:
        d = date.fromisoformat(c["time"])
        iso = d.isocalendar()
        key = (iso[0], iso[1]) if tf == "W" else (d.year, d.month)
        if key != cur_key:
            if cur is not None:
                out.append(cur)
            cur_key = key
            cur = dict(c)
        else:
            assert cur is not None
            cur["time"] = c["time"]
            cur["close"] = c["close"]
            cur["high"] = max(cur["high"], c["high"])
            cur["low"] = min(cur["low"], c["low"])
            cur["volume"] = (cur["volume"] or 0) + (c["volume"] or 0)
    if cur is not None:
        out.append(cur)
    return out


def _load_daily_candles(code: str) -> list[dict]:
    with SessionLocal() as db:
        rows = (
            db.execute(
                select(DailyPrice)
                .where(DailyPrice.code == code)
                .order_by(DailyPrice.date.asc())
            )
            .scalars()
            .all()
        )
    candles = []
    for r in rows:
        close = float(r.close)
        candles.append(
            {
                "time": r.date.isoformat(),
                "open": float(r.open) if r.open is not None else close,
                "high": float(r.high) if r.high is not None else close,
                "low": float(r.low) if r.low is not None else close,
                "close": close,
                "volume": float(r.volume) if r.volume is not None else 0.0,
            }
        )
    return candles


@router.get("/{code}/ohlcv")
async def stock_ohlcv(code: str, tf: str = "D", limit: int = 500):
    code = _norm_code(code)
    if tf not in _VALID_TF:
        raise HTTPException(status_code=422, detail=f"tf는 {sorted(_VALID_TF)} 중 하나")
    limit = max(1, min(limit, 2000))

    if tf == "m":
        if not is_kr_code(code):
            return {"code": code, "tf": tf, "available": False, "reason": "KR_ONLY", "candles": []}
        if not settings.has_kis:
            return {"code": code, "tf": tf, "available": False, "reason": "KIS_KEYS_REQUIRED", "candles": []}
        try:
            from ..services.kis.client import fetch_intraday_candles

            candles = await fetch_intraday_candles(code)
            return {"code": code, "tf": tf, "available": True, "reason": None, "candles": candles[-limit:]}
        except Exception as e:
            logger.warning("분봉 조회 실패 %s: %s", code, e)
            return {"code": code, "tf": tf, "available": False, "reason": "KIS_ERROR", "candles": []}

    await _ensure(code)
    candles = await asyncio.to_thread(_load_daily_candles, code)
    if tf in ("W", "M"):
        candles = _resample(candles, tf)
    return {"code": code, "tf": tf, "available": True, "reason": None, "candles": candles[-limit:]}


# ---------------------------------------------------------------- fundamentals
def _percentile_stats(values: list[float]) -> dict | None:
    s = sorted(values)
    n = len(s)
    if n == 0:
        return None

    def pct(p: float) -> float:
        k = (n - 1) * p
        f = math.floor(k)
        c = math.ceil(k)
        if f == c:
            return round(s[int(k)], 2)
        return round(s[f] + (s[c] - s[f]) * (k - f), 2)

    return {"min": round(s[0], 2), "p25": pct(0.25), "median": pct(0.5), "p75": pct(0.75), "max": round(s[-1], 2)}


def _build_kr_band(code: str) -> dict | None:
    with SessionLocal() as db:
        rows = (
            db.execute(
                select(FundamentalDaily)
                .where(FundamentalDaily.code == code)
                .order_by(FundamentalDaily.date.asc())
            )
            .scalars()
            .all()
        )
    if not rows:
        return None
    dates = [r.date.isoformat() for r in rows]
    per = [r.per for r in rows]
    pbr = [r.pbr for r in rows]
    per_vals = [v for v in per if v is not None]
    pbr_vals = [v for v in pbr if v is not None]
    per_now = next((v for v in reversed(per) if v is not None), None)
    pbr_now = next((v for v in reversed(pbr) if v is not None), None)
    return {
        "dates": dates,
        "per": per,
        "pbr": pbr,
        "per_now": per_now,
        "pbr_now": pbr_now,
        "per_stats": _percentile_stats(per_vals),
        "pbr_stats": _percentile_stats(pbr_vals),
    }


def _load_quarterly(code: str) -> list[dict]:
    with SessionLocal() as db:
        rows = (
            db.execute(
                select(QuarterlyFinancial)
                .where(QuarterlyFinancial.code == code)
                .order_by(QuarterlyFinancial.period.asc())
            )
            .scalars()
            .all()
        )
    rows = rows[-8:]  # 최근 8분기
    return [
        {
            "period": r.period,
            "revenue": r.revenue,
            "operating_income": r.operating_income,
            "net_income": r.net_income,
            "roe": r.roe,
            "op_margin": r.op_margin,
        }
        for r in rows
    ]


def _us_now_ratios(code: str) -> tuple[float | None, float | None]:
    try:
        import yfinance as yf

        info = yf.Ticker(code).info or {}
        per = info.get("trailingPE")
        pbr = info.get("priceToBook")
        return (
            float(per) if isinstance(per, (int, float)) else None,
            float(pbr) if isinstance(pbr, (int, float)) else None,
        )
    except Exception:
        logger.warning("yfinance 현재 PER/PBR 조회 실패: %s", code, exc_info=True)
        return None, None


@router.get("/{code}/fundamentals")
async def stock_fundamentals(code: str):
    code = _norm_code(code)
    await _ensure(code)

    def _currency() -> str:
        with SessionLocal() as db:
            stock = db.get(Stock, code)
            return stock.currency if stock else ("KRW" if is_kr_code(code) else "USD")

    currency = await asyncio.to_thread(_currency)

    if is_kr_code(code):
        band = await asyncio.to_thread(_build_kr_band, code)
        if band is None:
            await asyncio.to_thread(fundamentals_svc.collect_fundamentals_daily, [code])
            band = await asyncio.to_thread(_build_kr_band, code)
        quarterly = await asyncio.to_thread(_load_quarterly, code)
        if not quarterly:
            await asyncio.to_thread(fundamentals_svc.collect_quarterly_financials, [code])
            quarterly = await asyncio.to_thread(_load_quarterly, code)
        source = "pykrx+dart" if (band or quarterly) else "none"
        return {"code": code, "currency": currency, "source": source, "band": band, "quarterly": quarterly}

    # US: 밴드 히스토리 없음 → 현재 비율만 (band.dates 빈 배열 → 프론트가 스탯 카드로 렌더)
    per_now, pbr_now = await asyncio.to_thread(_us_now_ratios, code)
    quarterly = await asyncio.to_thread(_load_quarterly, code)
    if not quarterly:
        await asyncio.to_thread(fundamentals_svc.collect_quarterly_financials, [code])
        quarterly = await asyncio.to_thread(_load_quarterly, code)
    band = None
    if per_now is not None or pbr_now is not None:
        band = {
            "dates": [],
            "per": [],
            "pbr": [],
            "per_now": per_now,
            "pbr_now": pbr_now,
            "per_stats": None,
            "pbr_stats": None,
        }
    source = "yfinance" if (band or quarterly) else "none"
    return {"code": code, "currency": currency, "source": source, "band": band, "quarterly": quarterly}


# ---------------------------------------------------------------- drawdown
@router.get("/{code}/drawdown")
async def stock_drawdown(code: str):
    code = _norm_code(code)
    await _ensure(code)

    def _closes() -> list[tuple[str, float]]:
        cutoff = date.today() - timedelta(days=1825)
        with SessionLocal() as db:
            rows = db.execute(
                select(DailyPrice.date, DailyPrice.close)
                .where(DailyPrice.code == code, DailyPrice.date >= cutoff)
                .order_by(DailyPrice.date.asc())
            ).all()
        return [(d.isoformat(), float(c)) for d, c in rows]

    closes = await asyncio.to_thread(_closes)
    from ..services.analytics.drawdown import compute_drawdown

    result = compute_drawdown(closes)
    return {"code": code, **result}


# ---------------------------------------------------------------- disclosures
def _load_disclosures(code: str, limit: int) -> list[dict]:
    with SessionLocal() as db:
        rows = (
            db.execute(
                select(Disclosure)
                .where(Disclosure.code == code)
                .order_by(Disclosure.rcept_dt.desc(), Disclosure.rcept_no.desc())
                .limit(limit)
            )
            .scalars()
            .all()
        )
    out = []
    for r in rows:
        try:
            tags = json.loads(r.tags) if r.tags else []
        except ValueError:
            tags = []
        out.append(
            {
                "rcept_no": r.rcept_no,
                "code": r.code,
                "corp_name": r.corp_name,
                "title": r.title,
                "rcept_dt": r.rcept_dt,
                "url": r.url,
                "is_bad": r.is_bad,
                "tags": tags,
            }
        )
    return out


@router.get("/{code}/disclosures")
async def stock_disclosures(code: str, limit: int = 30):
    code = _norm_code(code)
    if not is_kr_code(code):
        return []
    rows = await asyncio.to_thread(_load_disclosures, code, limit)
    if not rows and settings.has_dart:
        await asyncio.to_thread(disclosures_svc.collect_stock_disclosures, code)
        rows = await asyncio.to_thread(_load_disclosures, code, limit)
    return rows


# ---------------------------------------------------------------- news
@router.get("/{code}/news")
async def stock_news(code: str, limit: int = 20):
    code = _norm_code(code)
    if is_kr_code(code):
        return []
    return await asyncio.to_thread(news_calendar.get_company_news, code, limit)


# ---------------------------------------------------------------- investors
@router.get("/{code}/investors")
async def stock_investors(code: str):
    """외국인/기관 수급 (KR 전용 — KRX 정밀 또는 네이버 추정)."""
    from ..services.collectors.investors import get_investor_flows

    return await asyncio.to_thread(get_investor_flows, _norm_code(code))
