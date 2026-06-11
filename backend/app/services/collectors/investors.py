"""외국인/기관 수급 — KRX(pykrx, 로그인 필요) 우선, 네이버 금융 폴백.

- 네이버: 일별 기관/외국인 순매매량(주) + 외국인 보유율. 금액은 순매매량×종가 추정.
- KRX: 정확한 일별 순매수 금액 + 투자자 유형별(연기금·투신·금융투자 등) 분해.
"""

import io
import logging
import os
import time
from datetime import date, timedelta

import pandas as pd
import requests

from ...config import settings
from ...utils import is_kr_code

logger = logging.getLogger(__name__)

_TTL = 600.0  # 10분 캐시
_cache: dict[str, tuple[float, dict]] = {}

_NAVER_HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}

#: KRX 투자자 분해에서 제외할 집계 행
_AGG_ROWS = {"전체", "기관합계", "외국인합계", "개인", "기타법인"}


def _naver_flows(code: str, pages: int = 3) -> list[dict]:
    """네이버 금융 외국인/기관 일별 (페이지당 ~20거래일)."""
    rows: list[dict] = []
    for page in range(1, pages + 1):
        try:
            r = requests.get(
                f"https://finance.naver.com/item/frgn.naver?code={code}&page={page}",
                headers=_NAVER_HEADERS,
                timeout=10,
            )
            r.encoding = "euc-kr"
            tables = pd.read_html(io.StringIO(r.text))
        except Exception:
            logger.warning("네이버 수급 조회 실패: %s p%d", code, page, exc_info=True)
            break
        target = None
        for t in tables:
            if t.shape[1] == 9 and t.shape[0] > 5:
                target = t
                break
        if target is None:
            break
        target.columns = [
            "date", "close", "diff", "chg", "volume",
            "inst_net", "frgn_net", "frgn_shares", "frgn_ratio",
        ]
        for _, row in target.iterrows():
            d = str(row["date"])
            if "." not in d:
                continue
            try:
                close = float(row["close"])
                inst = float(row["inst_net"])
                frgn = float(row["frgn_net"])
            except (TypeError, ValueError):
                continue
            ratio_raw = str(row["frgn_ratio"]).replace("%", "").strip()
            try:
                ratio = float(ratio_raw)
            except ValueError:
                ratio = None
            rows.append(
                {
                    "date": d.replace(".", "-"),
                    "close": close,
                    "inst_value": round(inst * close / 1e8, 1),  # 억원 추정
                    "frgn_value": round(frgn * close / 1e8, 1),
                    "indi_value": None,
                    "frgn_ratio": ratio,
                }
            )
    # 중복 제거 + 날짜 오름차순
    seen: set[str] = set()
    unique = []
    for r in rows:
        if r["date"] in seen:
            continue
        seen.add(r["date"])
        unique.append(r)
    unique.sort(key=lambda x: x["date"])
    return unique


def _krx_flows(code: str, days: int = 60) -> tuple[list[dict], list[dict]] | None:
    """KRX 정밀 수급 (금액 기준) + 투자자 유형 분해. 로그인 안 되면 None."""
    try:
        if settings.krx_id and not os.environ.get("KRX_ID"):
            os.environ["KRX_ID"] = settings.krx_id
            os.environ["KRX_PW"] = settings.krx_pw
        from pykrx import stock as krx

        end = date.today()
        start = end - timedelta(days=days + 45)
        df = krx.get_market_trading_value_by_date(
            start.strftime("%Y%m%d"), end.strftime("%Y%m%d"), code
        )
        if df is None or df.empty:
            return None
        daily = []
        for idx, row in df.iterrows():
            daily.append(
                {
                    "date": pd.Timestamp(idx).date().isoformat(),
                    "close": None,
                    "inst_value": round(float(row.get("기관합계", 0)) / 1e8, 1),
                    "frgn_value": round(float(row.get("외국인합계", 0)) / 1e8, 1),
                    "indi_value": round(float(row.get("개인", 0)) / 1e8, 1),
                    "frgn_ratio": None,
                }
            )

        bstart = end - timedelta(days=35)
        df2 = krx.get_market_trading_value_by_investor(
            bstart.strftime("%Y%m%d"), end.strftime("%Y%m%d"), code
        )
        breakdown = []
        if df2 is not None and not df2.empty:
            net_col = next((c for c in df2.columns if "순매수" in str(c)), df2.columns[-1])
            for name, row in df2.iterrows():
                if str(name) in _AGG_ROWS:
                    continue
                breakdown.append({"name": str(name), "value": round(float(row[net_col]) / 1e8, 1)})
            breakdown.sort(key=lambda x: abs(x["value"]), reverse=True)
        return daily[-days:], breakdown
    except Exception:
        logger.info("KRX 수급 조회 불가 (로그인 필요 가능성) — 네이버 폴백")
        return None


def get_investor_flows(code: str) -> dict:
    """수급 데이터 (10분 캐시). KR 전용."""
    if not is_kr_code(code):
        return {"available": False, "reason": "KR_ONLY", "source": None, "daily": [], "breakdown": {"available": False}}

    hit = _cache.get(code)
    if hit is not None and hit[0] > time.monotonic():
        return hit[1]

    data: dict
    krx_result = _krx_flows(code)
    if krx_result is not None:
        daily, breakdown = krx_result
        data = {
            "available": True,
            "source": "krx",
            "unit": "억원",
            "daily": daily,
            "breakdown": {"available": True, "window": "최근 1개월 순매수", "items": breakdown},
        }
    else:
        daily = _naver_flows(code)
        data = {
            "available": len(daily) > 0,
            "source": "naver",
            "unit": "억원(추정)",
            "daily": daily,
            "breakdown": {"available": False, "reason": "KRX_LOGIN_REQUIRED"},
        }

    _cache[code] = (time.monotonic() + _TTL, data)
    return data
