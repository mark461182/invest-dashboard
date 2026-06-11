"""알림 엔진 — 생성/평가/발동.

평가 경로 3개:
1. 실시간 틱: hub.broadcast_quote → on_quote() (KIS/Finnhub 키 있을 때 초 단위)
2. 주기 점검: 스케줄러 10분 — DB 최신 종가 기준 (실시간 키 없어도 일봉 단위로 동작)
3. 공시 훅: collect_disclosures 후 악재 공시 매칭

발동 시: DB 기록 → WS 토스트(hub.broadcast_alert) → 텔레그램 '나에게 보내기'.
"""

import asyncio
import logging
from datetime import date, datetime, timedelta

from sqlalchemy import select

from ...database import SessionLocal
from ...models import Alert, DailyPrice, Disclosure, Stock, WatchlistItem
from ...utils import is_kr_code

logger = logging.getLogger(__name__)

VALID_RULES = {
    "price_above": "가격이 {th} 이상",
    "price_below": "가격이 {th} 이하",
    "change_pct_above": "등락률 +{th}% 이상",
    "change_pct_below": "등락률 {th}% 이하",
    "drawdown_below": "전고점 대비 낙폭 {th}% 이하",
    "bad_disclosure": "악재성 공시 발생",
}

#: 활성 알림 인메모리 캐시 (틱 경로 성능용)
_cache: list[dict] | None = None
#: 악재 공시 알림 중복 방지 (rcept_no)
_notified_rcept: set[str] = set()
#: 메인 이벤트 루프 (스케줄러 스레드 → async 알림 전달용, lifespan에서 설정)
_loop: asyncio.AbstractEventLoop | None = None


def set_loop(loop: asyncio.AbstractEventLoop) -> None:
    global _loop
    _loop = loop


def _invalidate() -> None:
    global _cache
    _cache = None


def _load_cache() -> list[dict]:
    global _cache
    if _cache is None:
        with SessionLocal() as db:
            rows = db.execute(select(Alert).where(Alert.active.is_(True))).scalars().all()
            _cache = [
                {
                    "id": a.id,
                    "code": a.code,
                    "name": a.name,
                    "rule": a.rule,
                    "threshold": a.threshold,
                    "memo": a.memo,
                    "repeating": a.repeating,
                }
                for a in rows
            ]
    return _cache


def rule_text(rule: str, threshold: float | None) -> str:
    template = VALID_RULES.get(rule, rule)
    th = f"{threshold:,.0f}" if threshold is not None and abs(threshold) >= 1000 else str(threshold)
    return template.format(th=th)


# ---------------------------------------------------------------- CRUD
def _resolve_code(code_or_name: str) -> tuple[str, str] | None:
    """코드 또는 이름 → (code, name). 못 찾으면 None."""
    q = code_or_name.strip()
    with SessionLocal() as db:
        if q.isdigit():
            stock = db.get(Stock, q.zfill(6))
        else:
            stock = db.get(Stock, q.upper()) or (
                db.execute(
                    select(Stock)
                    .where(Stock.name.ilike(f"%{q}%"), Stock.market.notin_(("INDEX", "FX")))
                    .limit(1)
                )
                .scalars()
                .first()
            )
        return (stock.code, stock.name) if stock else None


def create_alert(
    code_or_name: str | None,
    rule: str,
    threshold: float | None,
    memo: str = "",
    repeating: bool | None = None,
) -> dict:
    """알림 생성. 반환 dict에 error 키가 있으면 실패 사유."""
    if rule not in VALID_RULES:
        return {"error": f"지원하지 않는 rule: {rule}. 가능: {sorted(VALID_RULES)}"}
    if rule != "bad_disclosure" and threshold is None:
        return {"error": f"{rule}에는 threshold가 필요합니다"}

    code, name = None, ""
    if code_or_name:
        resolved = _resolve_code(code_or_name)
        if resolved is None:
            return {"error": f"종목을 찾을 수 없습니다: {code_or_name}"}
        code, name = resolved
    elif rule != "bad_disclosure":
        return {"error": "이 rule에는 종목이 필요합니다"}

    if repeating is None:
        repeating = rule == "bad_disclosure"  # 공시 알림은 기본 반복

    with SessionLocal() as db:
        alert = Alert(
            code=code, name=name, rule=rule, threshold=threshold, memo=memo, repeating=repeating
        )
        db.add(alert)
        db.commit()
        db.refresh(alert)
    _invalidate()
    logger.info("알림 생성 #%d: %s %s %s", alert.id, code or "(워치리스트)", rule, threshold)
    return {
        "id": alert.id,
        "code": code,
        "name": name,
        "rule": rule,
        "rule_text": rule_text(rule, threshold),
        "threshold": threshold,
        "repeating": repeating,
    }


def list_alerts(include_inactive: bool = True) -> list[dict]:
    with SessionLocal() as db:
        query = select(Alert).order_by(Alert.active.desc(), Alert.created_at.desc()).limit(50)
        rows = db.execute(query).scalars().all()
    return [
        {
            "id": a.id,
            "code": a.code,
            "name": a.name,
            "rule": a.rule,
            "rule_text": rule_text(a.rule, a.threshold),
            "threshold": a.threshold,
            "memo": a.memo,
            "repeating": a.repeating,
            "active": a.active,
            "triggered_at": a.triggered_at.isoformat(timespec="seconds") if a.triggered_at else None,
            "created_at": a.created_at.isoformat(timespec="seconds"),
        }
        for a in rows
        if include_inactive or a.active
    ]


def delete_alert(alert_id: int) -> bool:
    with SessionLocal() as db:
        alert = db.get(Alert, alert_id)
        if alert is None:
            return False
        db.delete(alert)
        db.commit()
    _invalidate()
    return True


# ---------------------------------------------------------------- 평가
def check_rule(rule: str, threshold: float | None, price: float | None, change_pct: float | None) -> bool:
    """가격류 룰 충족 여부 (순수 함수 — 테스트 대상)."""
    if rule == "price_above":
        return price is not None and threshold is not None and price >= threshold
    if rule == "price_below":
        return price is not None and threshold is not None and price <= threshold
    if rule == "change_pct_above":
        return change_pct is not None and threshold is not None and change_pct >= threshold
    if rule == "change_pct_below":
        return change_pct is not None and threshold is not None and change_pct <= threshold
    return False


async def on_quote(code: str, quote: dict) -> None:
    """실시간 틱 평가 — hub.broadcast_quote가 호출. 빠르게."""
    alerts = _load_cache()
    if not alerts:
        return
    price = quote.get("price")
    change_pct = quote.get("change_pct")
    for a in alerts:
        if a["code"] != code:
            continue
        if check_rule(a["rule"], a["threshold"], price, change_pct):
            value = f"현재가 {price:,.0f}" if price else ""
            if a["rule"].startswith("change_pct") and change_pct is not None:
                value = f"등락률 {change_pct:+.2f}%"
            await trigger(a["id"], value)


def _latest_quote(db, code: str) -> tuple[float | None, float | None]:
    rows = (
        db.execute(
            select(DailyPrice).where(DailyPrice.code == code).order_by(DailyPrice.date.desc()).limit(2)
        )
        .scalars()
        .all()
    )
    if not rows:
        return None, None
    price = float(rows[0].close)
    change_pct = None
    if len(rows) > 1 and rows[1].close:
        change_pct = (price / float(rows[1].close) - 1) * 100
    return price, change_pct


def periodic_check() -> int:
    """스케줄러 주기 점검 (sync) — 실시간 키 없을 때의 폴백 + drawdown/공시 룰."""
    alerts = _load_cache()
    if not alerts:
        return 0
    fired = 0
    with SessionLocal() as db:
        for a in alerts:
            try:
                if a["rule"] in ("price_above", "price_below", "change_pct_above", "change_pct_below"):
                    if not a["code"]:
                        continue
                    price, change_pct = _latest_quote(db, a["code"])
                    if check_rule(a["rule"], a["threshold"], price, change_pct):
                        value = f"종가 기준 {price:,.0f}" if price else ""
                        _trigger_sync(a["id"], value)
                        fired += 1
                elif a["rule"] == "drawdown_below":
                    if not a["code"] or a["threshold"] is None:
                        continue
                    cutoff = date.today() - timedelta(days=1825)
                    closes = [
                        float(c)
                        for (c,) in db.execute(
                            select(DailyPrice.close)
                            .where(DailyPrice.code == a["code"], DailyPrice.date >= cutoff)
                            .order_by(DailyPrice.date.asc())
                        ).all()
                    ]
                    if len(closes) < 2:
                        continue
                    dd = (closes[-1] / max(closes) - 1) * 100
                    if dd <= a["threshold"]:
                        _trigger_sync(a["id"], f"현재 낙폭 {dd:.1f}%")
                        fired += 1
            except Exception:
                logger.exception("알림 평가 실패 #%s", a["id"])

        # 악재 공시 (최근 1시간, 미통지분)
        bad_alerts = [a for a in alerts if a["rule"] == "bad_disclosure"]
        if bad_alerts:
            watch = {c for (c,) in db.execute(select(WatchlistItem.code)).all()}
            recent = (
                db.execute(
                    select(Disclosure)
                    .where(Disclosure.is_bad.is_(True))
                    .order_by(Disclosure.rcept_no.desc())
                    .limit(50)
                )
                .scalars()
                .all()
            )
            for d in recent:
                if d.rcept_no in _notified_rcept:
                    continue
                for a in bad_alerts:
                    target_ok = (a["code"] and d.code == a["code"]) or (not a["code"] and d.code in watch)
                    if target_ok:
                        _notified_rcept.add(d.rcept_no)
                        _trigger_sync(a["id"], f"{d.corp_name}: {d.title[:50]}")
                        fired += 1
                        break
    return fired


# ---------------------------------------------------------------- 발동
def _mark_triggered(alert_id: int) -> dict | None:
    """DB 기록 + 알림 정보 반환 (이미 비활성이면 None — 중복 발동 방지)."""
    with SessionLocal() as db:
        alert = db.get(Alert, alert_id)
        if alert is None or not alert.active:
            return None
        alert.triggered_at = datetime.utcnow()
        if not alert.repeating:
            alert.active = False
        db.commit()
        info = {
            "id": alert.id,
            "code": alert.code,
            "name": alert.name,
            "rule_text": rule_text(alert.rule, alert.threshold),
            "memo": alert.memo,
        }
    _invalidate()
    return info


def _build_message(info: dict, value: str) -> str:
    target = f"{info['name']}({info['code']})" if info["code"] else "워치리스트"
    msg = f"🔔 {target} — {info['rule_text']} 충족"
    if value:
        msg += f" · {value}"
    if info["memo"]:
        msg += f"\n메모: {info['memo']}"
    return msg


async def trigger(alert_id: int, value: str = "") -> None:
    info = await asyncio.to_thread(_mark_triggered, alert_id)
    if info is None:
        return
    message = _build_message(info, value)
    logger.info("알림 발동: %s", message.replace("\n", " / "))

    # 1) WS 토스트
    try:
        from ..hub import hub

        await hub.broadcast_alert({"id": info["id"], "message": message, "code": info["code"]})
    except Exception:
        logger.exception("알림 WS 브로드캐스트 실패")

    # 2) 텔레그램 '나에게 보내기'
    try:
        from ..flash.telegram_listener import listener

        await listener.send_to_me(message)
    except Exception:
        logger.debug("텔레그램 알림 전송 불가 (세션 없음 등)", exc_info=True)


def _trigger_sync(alert_id: int, value: str = "") -> None:
    """sync 컨텍스트(스케줄러 스레드)용 — 메인 루프로 알림 전달."""
    info = _mark_triggered(alert_id)
    if info is None:
        return
    message = _build_message(info, value)
    logger.info("알림 발동(주기점검): %s", message.replace("\n", " / "))
    if _loop is None or not _loop.is_running():
        return
    try:
        from ..flash.telegram_listener import listener
        from ..hub import hub

        asyncio.run_coroutine_threadsafe(
            hub.broadcast_alert({"id": info["id"], "message": message, "code": info["code"]}), _loop
        )
        asyncio.run_coroutine_threadsafe(listener.send_to_me(message), _loop)
    except Exception:
        logger.debug("주기점검 알림 전송 실패", exc_info=True)
