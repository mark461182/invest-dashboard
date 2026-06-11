"""이벤트 API: 캘린더/공시 피드/뉴스 피드 (CONTRACT §1 events)."""

import asyncio
import json
import logging

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Disclosure
from ..services.collectors import news_calendar

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/events", tags=["events"])


@router.get("/calendar")
async def events_calendar():
    return await asyncio.to_thread(news_calendar.get_calendar)


@router.get("/disclosures")
def events_disclosures(limit: int = 50, db: Session = Depends(get_db)):
    limit = max(1, min(limit, 200))
    rows = (
        db.execute(
            select(Disclosure)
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


@router.get("/news")
async def events_news(limit: int = 30):
    limit = max(1, min(limit, 100))
    return await asyncio.to_thread(news_calendar.get_watchlist_news, limit)
