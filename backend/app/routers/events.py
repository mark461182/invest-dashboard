"""이벤트 API: 캘린더/공시 피드/뉴스 피드 (CONTRACT §1 events)."""

import asyncio
import json
import logging

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings

from ..database import get_db
from ..models import Disclosure, NewsFlash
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


@router.get("/flashes")
def events_flashes(limit: int = 30, min_importance: float = 0.0, db: Session = Depends(get_db)):
    """텔레그램 등 속보 피드 (항상 미검증 등급)."""
    limit = max(1, min(limit, 200))
    rows = (
        db.execute(
            select(NewsFlash).order_by(NewsFlash.ts.desc()).limit(limit * 3)
        )
        .scalars()
        .all()
    )
    out = []
    for r in rows:
        if r.screened and r.importance is not None and r.importance < min_importance:
            continue
        try:
            codes = json.loads(r.codes) if r.codes else []
        except ValueError:
            codes = []
        out.append(
            {
                "id": r.id,
                "source": r.source,
                "channel": r.channel,
                "ts": r.ts.isoformat(timespec="seconds"),
                "text": r.text,
                "summary": r.summary,
                "codes": codes,
                "sentiment": r.sentiment,
                "importance": r.importance,
                "screened": r.screened,
            }
        )
        if len(out) >= limit:
            break
    return out


@router.get("/flashes/sources")
def events_flash_sources():
    """소스 생존 모니터링 — 채널별 마지막 수신 시각."""
    from ..services.flash.telegram_listener import last_received, listener

    return {
        "enabled": settings.has_telegram,
        "session": listener.session_exists(),
        "channels": settings.telegram_channel_list,
        "last_received": {k: v.isoformat(timespec="seconds") for k, v in last_received.items()},
    }
