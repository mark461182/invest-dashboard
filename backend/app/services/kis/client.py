"""KIS REST 클라이언트: 예외, 레이트리미터, 공통 요청, 분봉/잔고 조회.

예외 클래스는 이 모듈 상단에 정의한다(auth.py가 import — 순환 방지를 위해
이 모듈은 auth를 함수 내부에서 lazy import 한다).
"""

import asyncio
import logging
import time
from datetime import datetime, timedelta

import httpx

from ...config import settings
from ...market_hours import KST
from ...utils import to_float

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------- exceptions
class KISError(Exception):
    """KIS API 호출 실패."""


class KISNotConfigured(KISError):
    """KIS app key/secret(또는 계좌번호) 미설정."""


# ---------------------------------------------------------------- rate limit
class AsyncRateLimiter:
    """토큰버킷 레이트리미터 (초당 rate건, asyncio.Lock + monotonic)."""

    def __init__(self, rate: float, capacity: float | None = None) -> None:
        self._rate = max(float(rate), 0.1)
        self._capacity = float(capacity) if capacity is not None else max(self._rate, 1.0)
        self._tokens = self._capacity
        self._last = time.monotonic()
        self._lock = asyncio.Lock()

    async def acquire(self) -> None:
        while True:
            async with self._lock:
                now = time.monotonic()
                self._tokens = min(self._capacity, self._tokens + (now - self._last) * self._rate)
                self._last = now
                if self._tokens >= 1.0:
                    self._tokens -= 1.0
                    return
                wait = (1.0 - self._tokens) / self._rate
            await asyncio.sleep(wait)


_limiter: AsyncRateLimiter | None = None


def get_rate_limiter() -> AsyncRateLimiter:
    """모듈 싱글톤 리미터 (settings.kis_rate_per_sec)."""
    global _limiter
    if _limiter is None:
        _limiter = AsyncRateLimiter(settings.kis_rate_per_sec)
    return _limiter


# ---------------------------------------------------------------- request
_BACKOFFS = (0.5, 1.0, 2.0)
_TOKEN_EXPIRED_CODES = {"EGW00121", "EGW00122", "EGW00123"}


async def _request(
    method: str,
    path: str,
    tr_id: str,
    params: dict | None = None,
    retries: int = 3,
) -> dict:
    """KIS REST 공통 요청. 5xx/네트워크 오류는 지수 백오프 재시도,
    토큰 만료(EGW00121류)는 1회 강제 갱신 후 재시도."""
    if not settings.has_kis:
        raise KISNotConfigured("KIS app key/secret 미설정")

    from .auth import get_auth  # lazy import (순환 방지)

    auth = get_auth()
    limiter = get_rate_limiter()
    url = settings.kis_rest_base + path
    refreshed = False
    last_err: Exception | None = None

    for attempt in range(retries + 1):
        if attempt:
            await asyncio.sleep(_BACKOFFS[min(attempt - 1, len(_BACKOFFS) - 1)])
        await limiter.acquire()

        token = await auth.get_access_token()
        headers = {
            "authorization": f"Bearer {token}",
            "appkey": settings.kis_app_key,
            "appsecret": settings.kis_app_secret,
            "tr_id": tr_id,
            "custtype": "P",
        }
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.request(method, url, params=params, headers=headers)
        except httpx.HTTPError as e:
            last_err = e
            logger.warning("KIS 요청 네트워크 오류(%s, %d/%d): %s", path, attempt + 1, retries + 1, e)
            continue

        if resp.status_code >= 500:
            last_err = KISError(f"HTTP {resp.status_code}")
            logger.warning("KIS 서버 오류(%s): HTTP %d", path, resp.status_code)
            continue

        try:
            data = resp.json()
        except ValueError:
            last_err = KISError(f"비JSON 응답 HTTP {resp.status_code}")
            continue

        rt_cd = str(data.get("rt_cd", "0"))
        if rt_cd == "0" and resp.status_code < 400:
            return data

        msg_cd = str(data.get("msg_cd", "") or "")
        msg1 = str(data.get("msg1", "") or "").strip()
        token_expired = (
            msg_cd in _TOKEN_EXPIRED_CODES
            or resp.status_code == 401
            or "token" in msg1.lower()
        )
        if token_expired and not refreshed:
            refreshed = True
            logger.info("KIS 토큰 만료 감지(%s %s) — 강제 갱신 후 재시도", msg_cd, msg1)
            await auth.get_access_token(force=True)
            continue
        raise KISError(f"{msg_cd} {msg1}".strip() or f"HTTP {resp.status_code}")

    raise KISError(f"KIS 요청 실패({path}): {last_err}")


# ---------------------------------------------------------------- intraday
async def fetch_intraday_candles(code: str) -> list[dict]:
    """오늘 1분봉 (최근 ~120개). 과거로 3회 추가 페이징.

    반환: 시간 오름차순 [{"time": epoch초, "open","high","low","close","volume"}]
    """
    if not settings.has_kis:
        raise KISNotConfigured("KIS app key/secret 미설정")

    path = "/uapi/domestic-stock/v1/quotations/inquire-time-itemchartprice"
    hour = datetime.now(KST).strftime("%H%M%S")
    merged: dict[int, dict] = {}

    for page in range(4):  # 최초 1회 + 추가 3회
        params = {
            "FID_ETC_CLS_CODE": "",
            "FID_COND_MRKT_DIV_CODE": "J",
            "FID_INPUT_ISCD": code,
            "FID_INPUT_HOUR_1": hour,
            "FID_PW_DATA_INCU_YN": "Y",
        }
        try:
            data = await _request("GET", path, "FHKST03010200", params=params)
        except KISError:
            if page == 0:
                raise
            logger.warning("분봉 추가 페이징 실패(%s page=%d) — 수집분만 반환", code, page)
            break

        rows = data.get("output2") or []
        if not rows:
            break

        earliest_hour: str | None = None
        for row in rows:
            d = row.get("stck_bsop_date")
            h = row.get("stck_cntg_hour")
            close = to_float(row.get("stck_prpr"))
            if not d or not h or close is None:
                continue
            try:
                dt = datetime.strptime(str(d) + str(h), "%Y%m%d%H%M%S").replace(tzinfo=KST)
            except ValueError:
                continue
            ts = int(dt.timestamp())
            o = to_float(row.get("stck_oprc"))
            hi = to_float(row.get("stck_hgpr"))
            lo = to_float(row.get("stck_lwpr"))
            merged[ts] = {
                "time": ts,
                "open": o if o is not None else close,
                "high": hi if hi is not None else close,
                "low": lo if lo is not None else close,
                "close": close,
                "volume": to_float(row.get("cntg_vol"), 0.0),
            }
            h = str(h)
            if earliest_hour is None or h < earliest_hour:
                earliest_hour = h

        if earliest_hour is None:
            break
        try:
            prev = datetime.strptime(earliest_hour, "%H%M%S") - timedelta(minutes=1)
        except ValueError:
            break
        hour = prev.strftime("%H%M%S")
        if hour < "085900":  # 장 시작 이전까지 내려가면 중단
            break

    candles = [merged[k] for k in sorted(merged)]
    return candles[-120:]


# ---------------------------------------------------------------- holdings
async def fetch_kis_holdings() -> dict:
    """KIS 잔고(국내+해외 합산). 통화 원액 그대로 — 원화환산/비중은 B3가 계산.

    반환: {"holdings": [...], "summary": {"cash_krw": float|None}}
    """
    if not settings.has_kis:
        raise KISNotConfigured("KIS app key/secret 미설정")
    account = settings.kis_account_no.replace("-", "").strip()
    if len(account) < 10:
        raise KISNotConfigured("KIS 계좌번호(kis_account_no) 미설정")
    cano, prdt_cd = account[:8], account[8:10]
    real = settings.kis_env == "real"

    holdings: list[dict] = []
    cash_krw: float | None = None

    # ---- 국내 잔고 -------------------------------------------------
    tr_id = "TTTC8434R" if real else "VTTC8434R"
    params = {
        "CANO": cano,
        "ACNT_PRDT_CD": prdt_cd,
        "AFHR_FLPR_YN": "N",
        "OFL_YN": "",
        "INQR_DVSN": "02",
        "UNPR_DVSN": "01",
        "FUND_STTL_ICLD_YN": "N",
        "FNCG_AMT_AUTO_RDPT_YN": "N",
        "PRCS_DVSN": "00",
        "CTX_AREA_FK100": "",
        "CTX_AREA_NK100": "",
    }
    data = await _request("GET", "/uapi/domestic-stock/v1/trading/inquire-balance", tr_id, params=params)
    for row in data.get("output1") or []:
        qty = to_float(row.get("hldg_qty"), 0.0) or 0.0
        if qty <= 0:
            continue
        holdings.append(
            {
                "code": str(row.get("pdno", "")).strip(),
                "name": str(row.get("prdt_name", "")).strip(),
                "market": "KR",
                "currency": "KRW",
                "qty": qty,
                "avg_price": to_float(row.get("pchs_avg_pric")),
                "current_price": to_float(row.get("prpr")),
                "value": to_float(row.get("evlu_amt")),
                "pnl": to_float(row.get("evlu_pfls_amt")),
                "pnl_pct": to_float(row.get("evlu_pfls_rt")),
            }
        )
    output2 = data.get("output2") or []
    if output2:
        cash_krw = to_float(output2[0].get("dnca_tot_amt"))

    # ---- 해외 잔고 (모의계좌는 미지원일 수 있음 — 실패해도 국내만 반환) ----
    try:
        tr_id_us = "TTTS3012R" if real else "VTTS3012R"
        params_us = {
            "CANO": cano,
            "ACNT_PRDT_CD": prdt_cd,
            "OVRS_EXCG_CD": "NASD",
            "TR_CRCY_CD": "USD",
            "CTX_AREA_FK200": "",
            "CTX_AREA_NK200": "",
        }
        data_us = await _request(
            "GET", "/uapi/overseas-stock/v1/trading/inquire-balance", tr_id_us, params=params_us
        )
        for row in data_us.get("output1") or []:
            qty = to_float(row.get("ovrs_cblc_qty"), 0.0) or 0.0
            if qty <= 0:
                continue
            cur = to_float(row.get("now_pric2"))
            holdings.append(
                {
                    "code": str(row.get("ovrs_pdno", "")).strip(),
                    "name": str(row.get("ovrs_item_name", "")).strip(),
                    "market": "US",
                    "currency": "USD",
                    "qty": qty,
                    "avg_price": to_float(row.get("pchs_avg_pric")),
                    "current_price": cur,
                    "value": round(qty * cur, 4) if cur is not None else None,
                    "pnl": to_float(row.get("frcr_evlu_pfls_amt")),
                    "pnl_pct": to_float(row.get("evlu_pfls_rt")),
                }
            )
    except Exception as e:
        logger.warning("KIS 해외 잔고 조회 실패(모의계좌 미지원 가능) — 국내만 반환: %s", e)

    return {"holdings": holdings, "summary": {"cash_krw": cash_krw}}
