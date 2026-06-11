"""토스증권 Open API 클라이언트 (REST 폴링 전용 — 웹소켓 없음).

공식 스펙 기준 (https://openapi.tossinvest.com/openapi-docs/latest/openapi.json, 2026-06 확인):
- 토큰: POST /oauth2/token (form-urlencoded client_credentials) → Bearer
- 계좌: GET /api/v1/accounts → result[].accountSeq (TOSS_ACCOUNT_SEQ 비우면 자동 선택)
- 잔고: GET /api/v1/holdings, 헤더 X-Tossinvest-Account: {accountSeq}
  응답 result.items[]: symbol/name/marketCountry/currency/quantity/lastPrice/
  averagePurchasePrice/marketValue.amount/profitLoss.{amount,rate} (숫자는 decimal 문자열)
- 스펙 외 응답이 와도 후보 키 폴백 매핑으로 한 번 더 시도한다.
- 토큰 파일캐시 backend/data/toss_token.json (만료 60초 전 갱신), 1초 최소 호출 간격.
"""

import asyncio
import json
import logging
import time
from pathlib import Path
from typing import Any

import httpx

from ...config import DATA_DIR, settings
from ...utils import is_kr_code, to_float

logger = logging.getLogger(__name__)


class TossError(Exception):
    pass


class TossNotConfigured(TossError):
    pass


TOKEN_CACHE_PATH: Path = DATA_DIR / "toss_token.json"
_TOKEN_REFRESH_MARGIN = 60.0  # 만료 60초 전 갱신
_MIN_CALL_INTERVAL = 1.0  # 초

_token_lock = asyncio.Lock()
_fetch_lock = asyncio.Lock()
_last_call_ts: float = 0.0
_last_result: dict | None = None

# ---- 방어적 매핑 후보 키 ------------------------------------------------
_LIST_KEYS = ["positions", "holdings", "stocks", "items", "products", "balances"]
_WRAPPER_KEYS = ["result", "data", "body", "response", "account", "balance"]
_CODE_KEYS = ["symbol", "stockCode", "code", "isin", "ticker", "productCode"]
_NAME_KEYS = ["name", "stockName", "productName", "itemName", "korName", "displayName"]
_QTY_KEYS = ["quantity", "qty", "holdingQuantity", "balanceQuantity", "orderableQuantity"]
_AVG_KEYS = ["averagePrice", "avgPrice", "purchasePrice", "averagePurchasePrice", "avgPurchasePrice"]
_PRICE_KEYS = ["currentPrice", "price", "nowPrice", "presentPrice", "closePrice"]
_VALUE_KEYS = ["evaluationAmount", "evalAmount", "valueAmount", "marketValue", "amount"]
_PNL_KEYS = ["profitLoss", "pnl", "evaluationProfitLoss", "gainLoss", "profitLossAmount"]
_PNL_PCT_KEYS = ["profitLossRate", "pnlRate", "returnRate", "profitRate", "earningsRate"]
_CURRENCY_KEYS = ["currency", "currencyCode"]
_CASH_KEYS = ["cashKrw", "cash", "depositAmount", "deposit", "cashBalance", "dnca", "withdrawableAmount"]


def _body_snippet(resp: httpx.Response) -> str:
    try:
        return resp.text[:200]
    except Exception:
        return ""


# ---- 토큰 ---------------------------------------------------------------
def _load_cached_token() -> str | None:
    try:
        if not TOKEN_CACHE_PATH.exists():
            return None
        cached = json.loads(TOKEN_CACHE_PATH.read_text(encoding="utf-8"))
        token = cached.get("access_token")
        expires_at = float(cached.get("expires_at", 0))
        if token and time.time() < expires_at - _TOKEN_REFRESH_MARGIN:
            return str(token)
    except Exception:
        logger.warning("toss token cache read failed", exc_info=True)
    return None


def _save_token_cache(token: str, expires_at: float) -> None:
    try:
        TOKEN_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
        TOKEN_CACHE_PATH.write_text(
            json.dumps({"access_token": token, "expires_at": expires_at}),
            encoding="utf-8",
        )
    except Exception:
        logger.warning("toss token cache write failed", exc_info=True)


def _invalidate_token_cache() -> None:
    try:
        TOKEN_CACHE_PATH.unlink(missing_ok=True)
    except Exception:
        pass


async def _request_new_token(client: httpx.AsyncClient) -> tuple[str, float]:
    """토큰 발급. form-encoded 우선, 400/415면 json 바디로 1회 재시도."""
    url = f"{settings.toss_base_url}/oauth2/token"
    payload = {
        "grant_type": "client_credentials",
        "client_id": settings.toss_client_id,
        "client_secret": settings.toss_client_secret,
    }
    try:
        resp = await client.post(url, data=payload)
        if resp.status_code in (400, 415):
            logger.info(
                "toss token form-encoded rejected (%s) — json 바디로 재시도",
                resp.status_code,
            )
            resp = await client.post(url, json=payload)
    except httpx.HTTPError as exc:
        raise TossError(f"TOSS_FAILED: token network error {exc}") from exc

    if resp.status_code != 200:
        raise TossError(
            f"TOSS_FAILED: token {resp.status_code} {_body_snippet(resp)}"
        )
    try:
        body = resp.json()
        token = str(body["access_token"])
        expires_in = float(body.get("expires_in", 3600))
    except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        raise TossError(
            f"TOSS_FAILED: token parse error {_body_snippet(resp)}"
        ) from exc
    return token, time.time() + expires_in


async def _get_access_token(client: httpx.AsyncClient) -> str:
    if not settings.has_toss:
        raise TossNotConfigured("TOSS keys not configured")
    async with _token_lock:
        cached = _load_cached_token()
        if cached is not None:
            return cached
        token, expires_at = await _request_new_token(client)
        _save_token_cache(token, expires_at)
        return token


# ---- 방어적 매핑 ---------------------------------------------------------
def _pick(d: dict, keys: list[str]) -> Any:
    for k in keys:
        if k in d and d[k] is not None:
            return d[k]
    # 대소문자/스네이크 변형까지 한 번 더
    lowered = {str(k).lower().replace("_", ""): v for k, v in d.items() if v is not None}
    for k in keys:
        v = lowered.get(k.lower().replace("_", ""))
        if v is not None:
            return v
    return None


def _find_holdings_list(node: Any, depth: int = 0) -> list[dict] | None:
    """후보 키 우선 + dict 래퍼 재귀 탐색으로 종목 목록을 찾는다."""
    if depth > 4:
        return None
    if isinstance(node, list):
        if all(isinstance(x, dict) for x in node):
            return node  # type: ignore[return-value]
        return None
    if not isinstance(node, dict):
        return None
    lowered = {str(k).lower(): v for k, v in node.items()}
    for k in _LIST_KEYS:
        v = node.get(k)
        if v is None:
            v = lowered.get(k.lower())
        if isinstance(v, list) and all(isinstance(x, dict) for x in v):
            return v  # 빈 목록도 유효(보유 없음)
    # 래퍼 키부터 재귀
    for k in _WRAPPER_KEYS:
        if isinstance(node.get(k), (dict, list)):
            found = _find_holdings_list(node[k], depth + 1)
            if found is not None:
                return found
    # 그 외 dict 값들도 재귀
    for v in node.values():
        if isinstance(v, dict):
            found = _find_holdings_list(v, depth + 1)
            if found is not None:
                return found
    return None


def _find_cash(node: Any, depth: int = 0) -> float | None:
    if depth > 4 or not isinstance(node, dict):
        return None
    v = _pick(node, _CASH_KEYS)
    cash = to_float(v)
    if cash is not None:
        return cash
    for k in _WRAPPER_KEYS + ["summary"]:
        if isinstance(node.get(k), dict):
            found = _find_cash(node[k], depth + 1)
            if found is not None:
                return found
    return None


def _map_holding_spec(item: dict) -> dict | None:
    """공식 스펙(HoldingsItem) 정확 매핑. symbol 없으면 None → 폴백 경로로."""
    code = str(item.get("symbol") or "").strip()
    if not code:
        return None
    qty = to_float(item.get("quantity"))
    if qty is None:
        return None
    market = str(item.get("marketCountry") or "").upper()
    if market not in ("KR", "US"):
        market = "KR" if is_kr_code(code) else "US"
    currency = str(item.get("currency") or "").upper()
    if currency not in ("KRW", "USD"):
        currency = "KRW" if market == "KR" else "USD"

    avg_price = to_float(item.get("averagePurchasePrice"))
    current_price = to_float(item.get("lastPrice"))
    market_value = item.get("marketValue") if isinstance(item.get("marketValue"), dict) else {}
    profit_loss = item.get("profitLoss") if isinstance(item.get("profitLoss"), dict) else {}

    value = to_float(market_value.get("amount"))
    if value is None and current_price is not None:
        value = qty * current_price
    pnl = to_float(profit_loss.get("amount"))
    rate = to_float(profit_loss.get("rate"))  # 소수비율 (0.1077 = 10.77%)
    pnl_pct = rate * 100 if rate is not None else None
    if pnl is None and value is not None and avg_price is not None:
        pnl = value - qty * avg_price

    return {
        "code": code,
        "name": str(item.get("name") or code).strip(),
        "market": market,
        "currency": currency,
        "qty": qty,
        "avg_price": avg_price if avg_price is not None else 0.0,
        "current_price": current_price,
        "value": value,
        "pnl": pnl,
        "pnl_pct": pnl_pct,
    }


def _map_holding(item: dict) -> dict | None:
    spec_mapped = _map_holding_spec(item)
    if spec_mapped is not None:
        return spec_mapped
    code_raw = _pick(item, _CODE_KEYS)
    if code_raw is None:
        return None
    code = str(code_raw).strip()
    if not code:
        return None
    qty = to_float(_pick(item, _QTY_KEYS))
    if qty is None:
        return None
    avg_price = to_float(_pick(item, _AVG_KEYS))
    current_price = to_float(_pick(item, _PRICE_KEYS))
    market = "KR" if is_kr_code(code) else "US"
    currency_raw = _pick(item, _CURRENCY_KEYS)
    currency = (
        str(currency_raw).upper()
        if currency_raw
        else ("KRW" if market == "KR" else "USD")
    )
    name_raw = _pick(item, _NAME_KEYS)
    name = str(name_raw).strip() if name_raw else code

    value = to_float(_pick(item, _VALUE_KEYS))
    if value is None and current_price is not None:
        value = qty * current_price
    pnl = to_float(_pick(item, _PNL_KEYS))
    if pnl is None and value is not None and avg_price is not None:
        pnl = value - qty * avg_price
    pnl_pct = to_float(_pick(item, _PNL_PCT_KEYS))
    if pnl_pct is None and pnl is not None and avg_price not in (None, 0) and qty:
        cost = qty * avg_price
        if cost:
            pnl_pct = pnl / cost * 100

    return {
        "code": code,
        "name": name,
        "market": market,
        "currency": currency,
        "qty": qty,
        "avg_price": avg_price if avg_price is not None else 0.0,
        "current_price": current_price,
        "value": value,
        "pnl": pnl,
        "pnl_pct": pnl_pct,
    }


def _map_balance_body(body: Any) -> dict:
    # 공식 스펙: ApiResponse envelope → result(HoldingsOverview).items
    items: list[dict] | None = None
    if isinstance(body, dict):
        result = body.get("result")
        if isinstance(result, dict) and isinstance(result.get("items"), list):
            items = [x for x in result["items"] if isinstance(x, dict)]
    if items is None:
        items = _find_holdings_list(body)  # 스펙 외 응답 폴백
    if items is None:
        raise TossError(
            "TOSS_FAILED: schema mapping failed (holdings list not found) "
            f"{str(body)[:200]}"
        )
    holdings: list[dict] = []
    for item in items:
        mapped = _map_holding(item)
        if mapped is not None:
            holdings.append(mapped)
    if items and not holdings:
        raise TossError(
            "TOSS_FAILED: schema mapping failed (no mappable holdings) "
            f"{str(items[0])[:200]}"
        )
    return {
        "holdings": holdings,
        "summary": {"cash_krw": _find_cash(body)},
    }


# ---- 계좌 식별 -------------------------------------------------------------
_account_seq_cache: str | None = None


async def _resolve_account_seq(client: httpx.AsyncClient, token: str) -> str:
    """X-Tossinvest-Account 값. env 비어 있으면 GET /api/v1/accounts에서 자동 선택."""
    global _account_seq_cache
    if settings.toss_account_seq:
        return settings.toss_account_seq
    if _account_seq_cache is not None:
        return _account_seq_cache

    try:
        resp = await client.get(
            f"{settings.toss_base_url}/api/v1/accounts",
            headers={"Authorization": f"Bearer {token}"},
        )
    except httpx.HTTPError as exc:
        raise TossError(f"TOSS_FAILED: accounts network error {exc}") from exc
    if resp.status_code != 200:
        raise TossError(f"TOSS_FAILED: accounts {resp.status_code} {_body_snippet(resp)}")
    try:
        accounts = resp.json().get("result") or []
    except json.JSONDecodeError as exc:
        raise TossError(f"TOSS_FAILED: accounts invalid json {_body_snippet(resp)}") from exc

    # 현재 토스는 BROKERAGE(종합매매)만 지원 — 있으면 그것, 없으면 첫 계좌
    brokerage = [a for a in accounts if a.get("accountType") == "BROKERAGE"]
    chosen = (brokerage or accounts or [None])[0]
    if not chosen or chosen.get("accountSeq") is None:
        raise TossError("TOSS_FAILED: 사용 가능한 계좌가 없습니다 (GET /api/v1/accounts)")
    _account_seq_cache = str(chosen["accountSeq"])
    logger.info("토스 accountSeq 자동 선택: %s (type=%s)", _account_seq_cache, chosen.get("accountType"))
    return _account_seq_cache


# ---- 잔고 조회 -------------------------------------------------------------
async def _request_balance(client: httpx.AsyncClient) -> dict:
    token = await _get_access_token(client)
    account_seq = await _resolve_account_seq(client, token)
    url = f"{settings.toss_base_url}{settings.toss_balance_path}"
    headers = {
        "Authorization": f"Bearer {token}",
        "X-Tossinvest-Account": account_seq,
    }
    try:
        resp = await client.get(url, headers=headers)
        if resp.status_code == 401:
            # 토큰 만료/무효 — 캐시 비우고 1회 재발급 후 재시도
            logger.info("toss balance 401 — 토큰 재발급 후 재시도")
            _invalidate_token_cache()
            token = await _get_access_token(client)
            headers["Authorization"] = f"Bearer {token}"
            resp = await client.get(url, headers=headers)
    except httpx.HTTPError as exc:
        raise TossError(f"TOSS_FAILED: network error {exc}") from exc

    if resp.status_code != 200:
        raise TossError(
            f"TOSS_FAILED: {resp.status_code} {_body_snippet(resp)}"
        )
    try:
        body = resp.json()
    except json.JSONDecodeError as exc:
        raise TossError(
            f"TOSS_FAILED: invalid json {_body_snippet(resp)}"
        ) from exc
    return _map_balance_body(body)


async def fetch_toss_holdings() -> dict:
    """토스 잔고 조회. CONTRACT §1 portfolio의 holdings/summary 형태(통화 원액 그대로).

    반환: {"holdings":[{code,name,market,currency,qty,avg_price,current_price,
                        value,pnl,pnl_pct}], "summary":{"cash_krw": float|None}}
    키 없으면 TossNotConfigured, 그 외 실패는 TossError.
    """
    global _last_call_ts, _last_result
    if not settings.has_toss:
        raise TossNotConfigured("TOSS keys not configured")

    async with _fetch_lock:
        now = time.monotonic()
        elapsed = now - _last_call_ts
        if _last_call_ts > 0 and elapsed < _MIN_CALL_INTERVAL:
            if _last_result is not None:
                return _last_result
            await asyncio.sleep(_MIN_CALL_INTERVAL - elapsed)

        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                result = await _request_balance(client)
        except TossError:
            _last_call_ts = time.monotonic()
            raise
        except Exception as exc:  # 예상 밖 오류도 TossError로 통일
            _last_call_ts = time.monotonic()
            logger.exception("toss holdings unexpected error")
            raise TossError(f"TOSS_FAILED: {exc}") from exc

        _last_call_ts = time.monotonic()
        _last_result = result
        return result
