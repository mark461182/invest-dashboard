"""Finnhub 캘린더/뉴스 (키 없으면 빈 결과, 5분 in-memory 캐시)."""

import logging
import time
from datetime import datetime, timedelta, timezone

from ...config import settings
from ...market_hours import KST, now_kst
from ...utils import is_kr_code
from .prices import get_watchlist_codes

logger = logging.getLogger(__name__)

_TTL_SECONDS = 300.0
_cache: dict[str, tuple[float, object]] = {}

_client = None  # finnhub.Client lazy 싱글톤


def _get_client():
    global _client
    if _client is None and settings.has_finnhub:
        try:
            import finnhub

            _client = finnhub.Client(api_key=settings.finnhub_api_key)
        except Exception:
            logger.exception("finnhub 클라이언트 초기화 실패")
            _client = None
    return _client


def _cache_get(key: str):
    item = _cache.get(key)
    if item is not None and item[0] > time.monotonic():
        return item[1]
    return None


def _cache_set(key: str, data) -> None:
    _cache[key] = (time.monotonic() + _TTL_SECONDS, data)


def _week_range() -> tuple[str, str]:
    """오늘부터 2주 (KST 기준) — D-day 표시용으로 앞을 넓게 본다."""
    today = now_kst().date()
    return today.isoformat(), (today + timedelta(days=14)).isoformat()


#: 어닝 발표 시점 → 한국시간 힌트
_HOUR_KST = {
    "bmo": "한국시간 당일 저녁 (美 개장 전)",
    "amc": "한국시간 다음날 새벽 (美 마감 후)",
    "dmh": "美 장중",
}


def get_calendar() -> dict:
    """이번 주 어닝/매크로 캘린더. CONTRACT §1 events/calendar 형태."""
    cached = _cache_get("calendar")
    if cached is not None:
        return cached

    result: dict = {
        "earnings": [],
        "economic": [],
        "available": {"earnings": False, "economic": False},
    }
    client = _get_client()
    if client is None:
        return result

    start, end = _week_range()
    us_symbols = {c for c in get_watchlist_codes() if not is_kr_code(c)}

    try:
        resp = client.earnings_calendar(
            _from=start, to=end, symbol="", international=False
        )
        for item in (resp or {}).get("earningsCalendar") or []:
            sym = item.get("symbol")
            if sym not in us_symbols:
                continue
            hour = item.get("hour") or ""
            result["earnings"].append(
                {
                    "symbol": sym,
                    "date": item.get("date") or "",
                    "hour": hour,
                    "kst_label": _HOUR_KST.get(hour, ""),
                    "eps_estimate": item.get("epsEstimate"),
                    "eps_actual": item.get("epsActual"),
                }
            )
        result["earnings"].sort(key=lambda e: (e["date"], e["symbol"]))
        result["available"]["earnings"] = True
    except Exception:
        logger.warning("Finnhub earnings calendar 실패", exc_info=True)

    try:
        # finnhub-python에 economic_calendar 메서드가 없는 버전이 있어 _get 폴백
        if hasattr(client, "economic_calendar"):
            resp = client.economic_calendar(_from=start, to=end)
        else:
            resp = client._get(
                "/calendar/economic", params={"from": start, "to": end}
            )
        for item in (resp or {}).get("economicCalendar") or []:
            raw_time = str(item.get("time") or "").replace("T", " ")
            d, _, t = raw_time.partition(" ")
            # Finnhub 경제 캘린더 시각은 UTC — KST로 변환
            try:
                dt_kst = datetime.strptime(raw_time[:16], "%Y-%m-%d %H:%M").replace(
                    tzinfo=timezone.utc
                ).astimezone(KST)
                d, t = dt_kst.strftime("%Y-%m-%d"), dt_kst.strftime("%H:%M")
            except ValueError:
                pass  # 파싱 실패 시 원본 유지
            result["economic"].append(
                {
                    "event": item.get("event") or "",
                    "country": item.get("country") or "",
                    "date": d,
                    "time": t,
                    "impact": item.get("impact") or "",
                    "actual": item.get("actual"),
                    "estimate": item.get("estimate"),
                    "prev": item.get("prev"),
                }
            )
        result["economic"].sort(key=lambda e: (e["date"], e["time"]))
        result["available"]["economic"] = True
    except Exception as exc:
        # 무료 플랜이면 403 FinnhubAPIException → economic 비활성
        logger.info("Finnhub economic calendar 사용 불가: %s", exc)
        result["economic"] = []
        result["available"]["economic"] = False

    _cache_set("calendar", result)
    return result


def get_company_news(symbol: str, limit: int = 20) -> list[dict]:
    """US 심볼의 최근 30일 뉴스. KR 코드/키 없음 → []."""
    if is_kr_code(symbol):
        return []
    client = _get_client()
    if client is None:
        return []

    key = f"news:{symbol}"
    items = _cache_get(key)
    if items is None:
        today = now_kst().date()
        try:
            raw = (
                client.company_news(
                    symbol,
                    _from=(today - timedelta(days=30)).isoformat(),
                    to=today.isoformat(),
                )
                or []
            )
        except Exception:
            logger.warning("Finnhub company news 실패: %s", symbol, exc_info=True)
            return []
        items = []
        for it in raw:
            ts = it.get("datetime") or 0
            try:
                dt_str = (
                    datetime.fromtimestamp(int(ts), KST).strftime("%Y-%m-%dT%H:%M:%S")
                    if ts
                    else ""
                )
            except (ValueError, OSError, OverflowError):
                dt_str = ""
            items.append(
                {
                    "id": str(it.get("id") or ""),
                    "datetime": dt_str,
                    "headline": it.get("headline") or "",
                    "source": it.get("source") or "",
                    "summary": it.get("summary") or "",
                    "url": it.get("url") or "",
                }
            )
        items.sort(key=lambda x: x["datetime"], reverse=True)
        _cache_set(key, items)
    return items[:limit]


def get_watchlist_news(limit: int = 30) -> list[dict]:
    """워치리스트 US 심볼(최대 8개) 뉴스 합본, 최신순."""
    us_symbols = [c for c in get_watchlist_codes() if not is_kr_code(c)][:8]
    merged: list[dict] = []
    for sym in us_symbols:
        for item in get_company_news(sym, 10):
            merged.append({"symbol": sym, **item})
    merged.sort(key=lambda x: x["datetime"], reverse=True)
    return merged[:limit]
