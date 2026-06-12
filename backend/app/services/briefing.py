"""부재중 브리핑 — 마지막 접속 이후 놓친 중요 정보를 모아준다.

수집 대상 (last_seen 이후):
- 워치리스트 종목의 악재 공시
- 중요 속보 (importance >= 0.6)
- 발동된 알림
- 워치리스트 종목의 누적 가격 변동 (±5% 이상)
- 판정 완료된 예측
AI 키가 있으면 자연어 한 줄 요약을 붙인다.
"""

import json
import logging
from datetime import date, datetime, timedelta

from sqlalchemy import select

from ..config import settings
from ..database import SessionLocal
from ..models import (
    Alert,
    DailyPrice,
    DashboardState,
    Disclosure,
    NewsFlash,
    Prediction,
    Stock,
    WatchlistItem,
)
from .alerts.engine import rule_text

logger = logging.getLogger(__name__)

_LAST_SEEN_KEY = "last_seen"
_MAX_GAP_DAYS = 7  # 그 이상 부재는 7일치만


def get_last_seen() -> datetime | None:
    with SessionLocal() as db:
        row = db.get(DashboardState, _LAST_SEEN_KEY)
        if row is None:
            return None
        try:
            return datetime.fromisoformat(row.value)
        except ValueError:
            return None


def mark_seen() -> None:
    now = datetime.utcnow()
    with SessionLocal() as db:
        row = db.get(DashboardState, _LAST_SEEN_KEY)
        if row is None:
            db.add(DashboardState(key=_LAST_SEEN_KEY, value=now.isoformat(), updated_at=now))
        else:
            row.value = now.isoformat()
            row.updated_at = now
        db.commit()


def _price_moves(db, since: datetime) -> list[dict]:
    """워치리스트 종목의 last_seen 이후 누적 등락 (±5% 이상만)."""
    moves = []
    since_date = since.date()
    codes = [c for (c,) in db.execute(select(WatchlistItem.code).order_by(WatchlistItem.rank)).all()]
    for code in codes:
        rows = (
            db.execute(
                select(DailyPrice)
                .where(DailyPrice.code == code, DailyPrice.date >= since_date - timedelta(days=7))
                .order_by(DailyPrice.date.asc())
            )
            .scalars()
            .all()
        )
        if len(rows) < 2:
            continue
        # 기준 = last_seen 이전의 '가장 최근' 종가 (없으면 첫 행)
        base = next((r for r in reversed(rows) if r.date <= since_date), rows[0])
        last = rows[-1]
        if base.close and last.date > base.date:
            change = (last.close / base.close - 1) * 100
            if abs(change) >= 5:
                stock = db.get(Stock, code)
                moves.append(
                    {
                        "code": code,
                        "name": stock.name if stock else code,
                        "change_pct": round(change, 1),
                        "from_close": base.close,
                        "to_close": last.close,
                    }
                )
    moves.sort(key=lambda m: abs(m["change_pct"]), reverse=True)
    return moves


def build_briefing() -> dict:
    """마지막 접속 이후의 브리핑. last_seen 없으면 24시간 기준."""
    now = datetime.utcnow()
    last_seen = get_last_seen() or (now - timedelta(hours=24))
    if now - last_seen > timedelta(days=_MAX_GAP_DAYS):
        last_seen = now - timedelta(days=_MAX_GAP_DAYS)
    gap_hours = round((now - last_seen).total_seconds() / 3600, 1)

    with SessionLocal() as db:
        watch = {c for (c,) in db.execute(select(WatchlistItem.code)).all()}

        bad_disclosures = [
            {
                "rcept_dt": d.rcept_dt,
                "corp_name": d.corp_name,
                "code": d.code,
                "title": d.title,
                "tags": json.loads(d.tags) if d.tags else [],
            }
            for d in db.execute(
                select(Disclosure)
                .where(Disclosure.is_bad.is_(True))
                .order_by(Disclosure.rcept_no.desc())
                .limit(200)
            )
            .scalars()
            .all()
            if d.code in watch and d.rcept_dt >= last_seen.date().isoformat()
        ][:10]

        flashes = [
            {
                "ts": f.ts.isoformat(timespec="minutes"),
                "summary": f.summary or f.text[:60],
                "sentiment": f.sentiment,
                "codes": json.loads(f.codes) if f.codes else [],
                "channel": f.channel,
            }
            for f in db.execute(
                select(NewsFlash)
                .where(
                    NewsFlash.ts >= last_seen,
                    NewsFlash.screened.is_(True),
                    NewsFlash.importance >= 0.6,
                )
                .order_by(NewsFlash.ts.desc())
                .limit(10)
            )
            .scalars()
            .all()
        ]

        triggered = [
            {
                "rule_text": rule_text(a.rule, a.threshold),
                "name": a.name or "워치리스트",
                "code": a.code,
                "memo": a.memo,
                "triggered_at": a.triggered_at.isoformat(timespec="minutes"),
            }
            for a in db.execute(
                select(Alert).where(Alert.triggered_at >= last_seen).order_by(Alert.triggered_at.desc())
            )
            .scalars()
            .all()
        ]

        evaluated_preds = [
            {
                "subject": p.subject,
                "direction": p.direction,
                "status": p.status,
                "eval_note": p.eval_note,
            }
            for p in db.execute(
                select(Prediction).where(
                    Prediction.evaluated_at.isnot(None), Prediction.evaluated_at >= last_seen
                )
            )
            .scalars()
            .all()
        ]

        moves = _price_moves(db, last_seen)

    item_count = len(bad_disclosures) + len(flashes) + len(triggered) + len(evaluated_preds) + len(moves)
    briefing = {
        "last_seen": last_seen.isoformat(timespec="minutes"),
        "gap_hours": gap_hours,
        "item_count": item_count,
        "bad_disclosures": bad_disclosures,
        "flashes": flashes,
        "triggered_alerts": triggered,
        "evaluated_predictions": evaluated_preds,
        "price_moves": moves,
        "summary": None,
    }

    # AI 한 줄 요약 (선택 — 실패해도 브리핑은 나간다)
    if item_count > 0 and settings.has_ai:
        try:
            briefing["summary"] = _ai_summary(briefing)
        except Exception:
            logger.exception("브리핑 AI 요약 실패")
    return briefing


def _ai_summary(briefing: dict) -> str:
    parts = []
    for m in briefing["price_moves"][:5]:
        parts.append(f"가격: {m['name']} {m['change_pct']:+.1f}%")
    for d in briefing["bad_disclosures"][:5]:
        parts.append(f"악재공시: {d['corp_name']} {d['title'][:40]}")
    for f in briefing["flashes"][:5]:
        parts.append(f"속보({f['sentiment']}): {f['summary']}")
    for a in briefing["triggered_alerts"][:5]:
        parts.append(f"알림발동: {a['name']} {a['rule_text']}")
    for p in briefing["evaluated_predictions"][:5]:
        parts.append(f"예측판정: {p['subject']} {p['direction']} → {p['status']}")
    prompt = (
        f"사용자가 {briefing['gap_hours']}시간 만에 투자 대시보드에 돌아왔다. "
        "아래 부재중 항목들을 보고 2~3문장의 한국어 브리핑을 써라. "
        "가장 중요한 것부터, 수치 포함, 마크다운 금지.\n\n" + "\n".join(parts)
    )

    if settings.ai_backend == "openai":
        from openai import OpenAI

        completion = OpenAI(api_key=settings.openai_api_key).chat.completions.create(
            model=settings.openai_screening_model,
            max_completion_tokens=2000,
            messages=[{"role": "user", "content": prompt}],
        )
        return (completion.choices[0].message.content or "").strip()

    from anthropic import Anthropic

    response = Anthropic(api_key=settings.anthropic_api_key).messages.create(
        model=settings.anthropic_screening_model,
        max_tokens=1000,
        messages=[{"role": "user", "content": prompt}],
    )
    return next((b.text for b in response.content if b.type == "text"), "").strip()
