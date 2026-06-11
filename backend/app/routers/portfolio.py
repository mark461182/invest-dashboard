"""포트폴리오 잔고 라우터 — 토스 우선, 실패 시 KIS 폴백 (CONTRACT §1 portfolio)."""

import asyncio
import logging
import time

from fastapi import APIRouter

from ..config import settings
from ..database import SessionLocal
from ..schemas import BalanceResponse
from ..utils import is_kr_code, to_float

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/portfolio", tags=["portfolio"])

_CACHE_TTL = 2.0  # 토스 1초 폴링 한도 보호
_cache_lock = asyncio.Lock()
_cached: dict | None = None
_cached_at: float = 0.0


def _get_fx_usdkrw() -> float | None:
    """B1 소유 app.services.fx.get_usdkrw lazy import (sync — to_thread에서 호출)."""
    try:
        from ..services.fx import get_usdkrw

        info = get_usdkrw()
        rate = info.get("usdkrw") if isinstance(info, dict) else None
        rate = to_float(rate)
        return rate if rate and rate > 0 else None
    except Exception:
        logger.warning("usdkrw lookup failed — USD 환산 생략", exc_info=True)
        return None


def _kr_names_from_db(codes: list[str]) -> dict[str, str]:
    if not codes:
        return {}
    try:
        from ..models import Stock

        db = SessionLocal()
        try:
            rows = (
                db.query(Stock.code, Stock.name)
                .filter(Stock.code.in_(codes))
                .all()
            )
            return {code: name for code, name in rows if name}
        finally:
            db.close()
    except Exception:
        logger.warning("stock name lookup failed", exc_info=True)
        return {}


async def _fetch_source() -> tuple[str, dict, str | None]:
    """잔고 소스 결정: 토스 → KIS → none. 반환 (source, data, error)."""
    errors: list[str] = []

    if settings.has_toss:
        try:
            from ..services.toss.client import (
                TossError,
                TossNotConfigured,
                fetch_toss_holdings,
            )

            try:
                data = await fetch_toss_holdings()
                return "toss", data, None
            except TossNotConfigured:
                pass
            except TossError as exc:
                logger.warning("toss holdings failed: %s", exc)
                errors.append(str(exc))
        except Exception as exc:
            logger.exception("toss client unavailable")
            errors.append(f"TOSS_FAILED: {exc}")

    if settings.has_kis:
        try:
            # B2 소유 모듈 — 반드시 함수 내부 lazy import (CONTRACT §3 시그니처)
            from ..services.kis.client import (
                KISError,
                KISNotConfigured,
                fetch_kis_holdings,
            )

            try:
                data = await fetch_kis_holdings()
                return "kis", data, ("; ".join(errors) or None)
            except KISNotConfigured:
                pass
            except KISError as exc:
                logger.warning("kis holdings failed: %s", exc)
                errors.append(str(exc))
        except Exception as exc:
            logger.exception("kis client unavailable")
            errors.append(f"KIS_FAILED: {exc}")

    return "none", {"holdings": [], "summary": {}}, ("; ".join(errors) or None)


def _normalize(source: str, data: dict, error: str | None, fx: float | None) -> dict:
    """소스별 holdings를 CONTRACT §1 응답 형태로 정규화(원화 환산·비중·합계)."""
    raw_holdings = data.get("holdings") or []
    summary_src = data.get("summary") or {}

    holdings: list[dict] = []
    for h in raw_holdings:
        if not isinstance(h, dict):
            continue
        code = str(h.get("code") or "").strip()
        if not code:
            continue
        market = h.get("market")
        if market not in ("KR", "US"):
            market = "KR" if is_kr_code(code) else "US"
        currency = h.get("currency")
        if currency not in ("KRW", "USD"):
            currency = "KRW" if market == "KR" else "USD"

        qty = to_float(h.get("qty"), 0.0)
        avg_price = to_float(h.get("avg_price"), 0.0)
        current_price = to_float(h.get("current_price"))

        value = to_float(h.get("value"))
        if value is None and current_price is not None:
            value = qty * current_price

        pnl = to_float(h.get("pnl"))
        if pnl is None and value is not None:
            pnl = value - qty * avg_price

        pnl_pct = to_float(h.get("pnl_pct"))
        if pnl_pct is None and pnl is not None:
            cost = qty * avg_price
            if cost:
                pnl_pct = pnl / cost * 100

        if currency == "USD":
            value_krw = value * fx if (value is not None and fx) else None
            pnl_krw = pnl * fx if (pnl is not None and fx) else None
        else:
            value_krw = value
            pnl_krw = pnl

        holdings.append(
            {
                "code": code,
                "name": str(h.get("name") or "").strip() or code,
                "market": market,
                "currency": currency,
                "qty": qty,
                "avg_price": avg_price,
                "current_price": current_price,
                "value": round(value, 2) if value is not None else None,
                "pnl": round(pnl, 2) if pnl is not None else None,
                "pnl_pct": round(pnl_pct, 2) if pnl_pct is not None else None,
                "value_krw": round(value_krw, 2) if value_krw is not None else None,
                "weight_pct": None,  # 합계 산출 후 채움
                "_pnl_krw": pnl_krw,
            }
        )

    # KR 종목 이름 보강 (이름이 비거나 코드와 같은 경우 DB stocks에서)
    need_names = [
        h["code"]
        for h in holdings
        if h["market"] == "KR" and h["name"] == h["code"]
    ]
    if need_names:
        names = _kr_names_from_db(need_names)
        for h in holdings:
            if h["code"] in names and h["name"] == h["code"]:
                h["name"] = names[h["code"]]

    # 합계/비중
    total_value_krw: float | None = None
    total_pnl_krw: float | None = None
    total_pnl_pct: float | None = None
    if source != "none":
        values = [h["value_krw"] for h in holdings if h["value_krw"] is not None]
        total_value_krw = round(sum(values), 2) if values else 0.0
        pnls = [h["_pnl_krw"] for h in holdings if h["_pnl_krw"] is not None]
        if pnls:
            total_pnl = sum(pnls)
            total_pnl_krw = round(total_pnl, 2)
            principal = sum(
                h["value_krw"] - h["_pnl_krw"]
                for h in holdings
                if h["value_krw"] is not None and h["_pnl_krw"] is not None
            )
            if principal:
                total_pnl_pct = round(total_pnl / principal * 100, 2)
        if total_value_krw:
            for h in holdings:
                if h["value_krw"] is not None:
                    h["weight_pct"] = round(h["value_krw"] / total_value_krw * 100, 2)

    for h in holdings:
        h.pop("_pnl_krw", None)

    return {
        "source": source,
        "error": error,
        "fx_usdkrw": fx,
        "summary": {
            "total_value_krw": total_value_krw,
            "total_pnl_krw": total_pnl_krw,
            "total_pnl_pct": total_pnl_pct,
            "cash_krw": to_float(summary_src.get("cash_krw")),
        },
        "holdings": holdings,
    }


async def _build_balance() -> dict:
    source, data, error = await _fetch_source()
    fx = await asyncio.to_thread(_get_fx_usdkrw)
    return await asyncio.to_thread(_normalize, source, data, error, fx)


@router.get("/balance", response_model=BalanceResponse)
async def get_balance() -> dict:
    global _cached, _cached_at
    async with _cache_lock:
        if _cached is not None and time.monotonic() - _cached_at < _CACHE_TTL:
            return _cached
        result = await _build_balance()
        _cached, _cached_at = result, time.monotonic()
        return result
