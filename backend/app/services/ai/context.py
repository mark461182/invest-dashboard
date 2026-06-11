"""AI 멘토에게 주입할 대시보드 컨텍스트 (전부 DB만 조회 — 외부 API 호출 없음, 빠름)."""

import json
import logging
from datetime import date, datetime, timedelta

from sqlalchemy import select

from ...database import SessionLocal
from ...market_hours import market_status
from ...models import DailyPrice, Disclosure, FundamentalDaily, NewsFlash, QuarterlyFinancial, Stock
from ...utils import is_kr_code
from ..hub import hub

logger = logging.getLogger(__name__)

_INDICES = [("KS11", "KOSPI"), ("KQ11", "코스닥"), ("US500", "S&P500"), ("IXIC", "나스닥"), ("USDKRW", "원/달러")]


def _fmt(v: float | None, digits: int = 2) -> str:
    if v is None:
        return "?"
    if abs(v) >= 1000:
        return f"{v:,.0f}"
    return f"{v:.{digits}f}"


def _latest_two(db, code: str) -> tuple[DailyPrice | None, DailyPrice | None]:
    rows = (
        db.execute(
            select(DailyPrice).where(DailyPrice.code == code).order_by(DailyPrice.date.desc()).limit(2)
        )
        .scalars()
        .all()
    )
    return (rows[0] if rows else None, rows[1] if len(rows) > 1 else None)


def _market_block(db) -> list[str]:
    status = market_status()
    lines = [
        f"기준: {status['kst'][:16]} KST / KRX {'장중' if status['krx_open'] else '장마감'} · 미국장 {'장중' if status['us_open'] else '장마감'}",
    ]
    parts = []
    for code, name in _INDICES:
        last, prev = _latest_two(db, code)
        if last is None:
            continue
        chg = ""
        if prev is not None and prev.close:
            chg = f"({(last.close / prev.close - 1) * 100:+.2f}%)"
        parts.append(f"{name} {_fmt(last.close)}{chg}")
    if parts:
        lines.append("지수: " + ", ".join(parts))
    return lines


def _stock_block(db, code: str) -> list[str]:
    stock = db.get(Stock, code)
    if stock is None:
        return []
    lines = [f"사용자가 보고 있는 종목: {stock.name} ({code}, {stock.market})"]
    unit = "원" if stock.currency == "KRW" else "달러"

    # 실시간 현재가 — KIS/Finnhub 웹소켓이 살아 있으면 DB 종가보다 우선
    quote = hub.last_quote(code)
    if quote and quote.get("price") is not None:
        ts = str(quote.get("ts") or "")
        ts_str = f"{ts[:2]}:{ts[2:4]}:{ts[4:6]} 체결" if len(ts) == 6 and ts.isdigit() else "방금 수신"
        chg = f" ({quote['change_pct']:+.2f}%)" if quote.get("change_pct") is not None else ""
        lines.append(f"실시간 현재가: {_fmt(quote['price'])}{unit}{chg} — {ts_str} (실시간)")

    last, prev = _latest_two(db, code)
    if last is not None:
        chg = f" ({(last.close / prev.close - 1) * 100:+.2f}%)" if prev and prev.close else ""
        label = "전일/최근 종가" if quote else "종가"
        lines.append(f"{label}: {_fmt(last.close)}{unit}{chg} (기준일 {last.date.isoformat()})")

    # 52주 고저
    cutoff = date.today() - timedelta(days=370)
    closes = [
        c
        for (c,) in db.execute(
            select(DailyPrice.close).where(DailyPrice.code == code, DailyPrice.date >= cutoff)
        ).all()
    ]
    if closes:
        lines.append(f"52주 범위: {_fmt(min(closes))} ~ {_fmt(max(closes))}")

    # PER/PBR (KR)
    if is_kr_code(code):
        fund = (
            db.execute(
                select(FundamentalDaily)
                .where(FundamentalDaily.code == code)
                .order_by(FundamentalDaily.date.desc())
                .limit(1)
            )
            .scalars()
            .first()
        )
        if fund is not None and (fund.per or fund.pbr):
            lines.append(f"PER {_fmt(fund.per)} / PBR {_fmt(fund.pbr)} (기준일 {fund.date.isoformat()})")

    # 최근 분기 실적 2개
    quarters = (
        db.execute(
            select(QuarterlyFinancial)
            .where(QuarterlyFinancial.code == code)
            .order_by(QuarterlyFinancial.period.desc())
            .limit(2)
        )
        .scalars()
        .all()
    )
    for q in quarters:
        div = 1e8 if stock.currency == "KRW" else 1e6
        unit = "억원" if stock.currency == "KRW" else "M$"
        rev = _fmt(q.revenue / div, 0) if q.revenue else "?"
        op = _fmt(q.operating_income / div, 0) if q.operating_income else "?"
        margin = f", 영업이익률 {q.op_margin:.1f}%" if q.op_margin else ""
        lines.append(f"{q.period}: 매출 {rev}{unit}, 영업이익 {op}{unit}{margin}")

    # 낙폭(전고점 대비) — 이벤트 드리븐 관점
    closes_5y = db.execute(
        select(DailyPrice.date, DailyPrice.close)
        .where(DailyPrice.code == code, DailyPrice.date >= date.today() - timedelta(days=1825))
        .order_by(DailyPrice.date.asc())
    ).all()
    if closes_5y:
        peak = max(c for _, c in closes_5y)
        # 실시간가가 있으면 낙폭도 실시간 기준으로
        cur = quote["price"] if quote and quote.get("price") else closes_5y[-1][1]
        if peak > 0:
            lines.append(f"5년 전고점 대비 현재 낙폭: {(cur / peak - 1) * 100:.1f}%")

    # 최근 공시 3건 (10분 폴링이라 충분히 신선 — 이벤트 드리븐 질문 대응)
    recent = (
        db.execute(
            select(Disclosure)
            .where(Disclosure.code == code)
            .order_by(Disclosure.rcept_dt.desc(), Disclosure.rcept_no.desc())
            .limit(3)
        )
        .scalars()
        .all()
    )
    for d in recent:
        bad = " [악재성]" if d.is_bad else ""
        lines.append(f"공시 {d.rcept_dt}: {d.title}{bad}")
    return lines


def _flash_lines(db, code: str | None) -> list[str]:
    """텔레그램 속보 — 종목 페이지면 해당 종목 관련(72h), 아니면 중요 속보(24h). 항상 미검증 라벨."""
    hours = 72 if code else 24
    cutoff = datetime.utcnow() - timedelta(hours=hours)
    rows = (
        db.execute(
            select(NewsFlash)
            .where(NewsFlash.ts >= cutoff, NewsFlash.screened.is_(True))
            .order_by(NewsFlash.ts.desc())
            .limit(60)
        )
        .scalars()
        .all()
    )
    lines: list[str] = []
    for r in rows:
        try:
            codes = json.loads(r.codes) if r.codes else []
        except ValueError:
            codes = []
        if code:
            if code not in codes:
                continue
        elif (r.importance or 0) < 0.5:
            continue
        body = r.summary or r.text[:60]
        tag = f"/{r.sentiment}" if r.sentiment and r.sentiment != "중립" else ""
        lines.append(f"[텔레그램 속보(미검증){tag}] {r.ts.strftime('%m-%d %H:%M')} {body} ({r.channel})")
        if len(lines) >= 3:
            break
    return lines


def build_context(code: str | None = None) -> str:
    """멘토 프롬프트에 넣을 [대시보드 데이터] 블록. 실패해도 빈 문자열로 degrade."""
    try:
        with SessionLocal() as db:
            lines = _market_block(db)
            if code:
                stock_lines = _stock_block(db, code)
                if stock_lines:
                    lines.append("")
                    lines.extend(stock_lines)
            flashes = _flash_lines(db, code)
            if flashes:
                lines.append("")
                lines.extend(flashes)
        return "\n".join(lines)
    except Exception:
        logger.exception("AI 컨텍스트 빌드 실패")
        return ""
