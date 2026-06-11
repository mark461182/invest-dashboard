"""마켓 API: 지수/변동성/환율/장상태/워치리스트 (CONTRACT §1 market)."""

import asyncio
import logging
import math
from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from ..database import SessionLocal, get_db
from ..market_hours import market_status
from ..models import DailyPrice, Stock, WatchlistItem
from ..services.collectors import listings, prices
from ..services.fx import get_usdkrw

logger = logging.getLogger(__name__)

router = APIRouter(tags=["market"])

INDICES = [
    ("KS11", "KOSPI"),
    ("KQ11", "코스닥"),
    ("US500", "S&P 500"),
    ("IXIC", "나스닥"),
    ("USDKRW", "원/달러"),
]

_VOL_HISTORY_DAYS = 92
_RV_WINDOW = 20


# ---------------------------------------------------------------- indices
@router.get("/market/indices")
def market_indices(db: Session = Depends(get_db)):
    out = []
    for code, name in INDICES:
        quote = prices.get_latest_quote(db, code) or {}
        spark_rows = db.execute(
            select(DailyPrice.close)
            .where(DailyPrice.code == code)
            .order_by(DailyPrice.date.desc())
            .limit(30)
        ).all()
        out.append(
            {
                "code": code,
                "name": name,
                "price": quote.get("close"),
                "change": quote.get("change"),
                "change_pct": quote.get("change_pct"),
                "spark": [float(c) for (c,) in reversed(spark_rows)],
            }
        )
    return out


# ---------------------------------------------------------------- volatility
def _history_points(db: Session, code: str, cutoff: date) -> list[dict]:
    rows = db.execute(
        select(DailyPrice.date, DailyPrice.close)
        .where(DailyPrice.code == code, DailyPrice.date >= cutoff)
        .order_by(DailyPrice.date.asc())
    ).all()
    return [{"time": d.isoformat(), "close": round(float(c), 2)} for d, c in rows]


def _vol_card(code: str, name: str, history: list[dict], proxy: bool) -> dict:
    value = history[-1]["close"] if history else None
    change_pct = None
    if len(history) >= 2 and history[-2]["close"]:
        change_pct = (history[-1]["close"] / history[-2]["close"] - 1) * 100
    return {
        "code": code,
        "name": name,
        "value": value,
        "change_pct": round(change_pct, 2) if change_pct is not None else None,
        "proxy": proxy,
        "history": history,
    }


def _realized_vol_history(db: Session, cutoff: date) -> list[dict]:
    """KS11 20일 실현변동성(연율화 %) — V-KOSPI 대체 프록시."""
    fetch_from = cutoff - timedelta(days=60)  # 윈도 확보용 여유분
    rows = db.execute(
        select(DailyPrice.date, DailyPrice.close)
        .where(DailyPrice.code == "KS11", DailyPrice.date >= fetch_from)
        .order_by(DailyPrice.date.asc())
    ).all()
    rets: list[tuple[date, float]] = []
    for i in range(1, len(rows)):
        prev_close = float(rows[i - 1][1])
        cur_close = float(rows[i][1])
        if prev_close > 0 and cur_close > 0:
            rets.append((rows[i][0], math.log(cur_close / prev_close)))
    out: list[dict] = []
    for i in range(_RV_WINDOW, len(rets) + 1):
        window = [r for _, r in rets[i - _RV_WINDOW : i]]
        mean = sum(window) / _RV_WINDOW
        var = sum((x - mean) ** 2 for x in window) / (_RV_WINDOW - 1)
        d = rets[i - 1][0]
        if d >= cutoff:
            out.append({"time": d.isoformat(), "close": round(math.sqrt(var) * math.sqrt(252) * 100, 2)})
    return out


@router.get("/market/volatility")
def market_volatility(db: Session = Depends(get_db)):
    cutoff = date.today() - timedelta(days=_VOL_HISTORY_DAYS)
    cards = [_vol_card("VIX", "VIX", _history_points(db, "VIX", cutoff), proxy=False)]

    vkospi = _history_points(db, "VKOSPI", cutoff)
    if len(vkospi) >= 5:
        cards.append(_vol_card("VKOSPI", "V-KOSPI", vkospi, proxy=False))
    else:
        proxy_history = _realized_vol_history(db, cutoff)
        cards.append(
            _vol_card("VKOSPI", "KOSPI 실현변동성(20D)", proxy_history, proxy=True)
        )
    return cards


# ---------------------------------------------------------------- fx / status
@router.get("/market/fx")
async def market_fx():
    return await asyncio.to_thread(get_usdkrw)


@router.get("/market/status")
def market_status_endpoint():
    return market_status()


# ---------------------------------------------------------------- watchlist
def _watchlist_row(db: Session, item: WatchlistItem) -> dict:
    stock = db.get(Stock, item.code)
    quote = prices.get_latest_quote(db, item.code) or {}
    return {
        "code": item.code,
        "name": stock.name if stock else item.code,
        "market": stock.market if stock else ("KOSPI" if item.code.isdigit() else "US"),
        "currency": stock.currency if stock else ("KRW" if item.code.isdigit() else "USD"),
        "rank": item.rank,
        "close": quote.get("close"),
        "change": quote.get("change"),
        "change_pct": quote.get("change_pct"),
        "volume": quote.get("volume"),
    }


@router.get("/watchlist")
def get_watchlist(db: Session = Depends(get_db)):
    items = (
        db.execute(
            select(WatchlistItem).order_by(WatchlistItem.rank.asc(), WatchlistItem.id.asc())
        )
        .scalars()
        .all()
    )
    return [_watchlist_row(db, it) for it in items]


class WatchlistAdd(BaseModel):
    code: str


@router.post("/watchlist", status_code=201)
async def add_watchlist(body: WatchlistAdd):
    code = body.code.strip()
    if not code:
        raise HTTPException(status_code=422, detail="종목 코드를 입력하세요")
    code = code.zfill(6) if code.isdigit() else code.upper()

    ok = await asyncio.to_thread(listings.ensure_stock, code)
    if not ok:
        raise HTTPException(status_code=404, detail="종목을 찾을 수 없어요")

    def _add() -> tuple[bool, dict]:
        with SessionLocal() as db:
            existing = db.execute(
                select(WatchlistItem).where(WatchlistItem.code == code)
            ).scalar_one_or_none()
            if existing is not None:
                return True, _watchlist_row(db, existing)
            max_rank = db.execute(select(func.max(WatchlistItem.rank))).scalar() or 0
            item = WatchlistItem(code=code, rank=max_rank + 1)
            db.add(item)
            db.commit()
            db.refresh(item)
            return False, _watchlist_row(db, item)

    duplicated, row = await asyncio.to_thread(_add)
    if duplicated:
        return JSONResponse(row, status_code=200)
    return row


@router.delete("/watchlist/{code}", status_code=204)
def delete_watchlist(code: str, db: Session = Depends(get_db)):
    code = code.strip()
    code = code.zfill(6) if code.isdigit() else code.upper()
    db.execute(delete(WatchlistItem).where(WatchlistItem.code == code))
    db.commit()
    return Response(status_code=204)
