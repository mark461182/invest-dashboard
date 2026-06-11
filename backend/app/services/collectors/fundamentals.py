"""펀더멘탈 수집: pykrx 일별 PER/PBR + DART/yfinance 분기 재무."""

import logging
from datetime import date, timedelta

import pandas as pd
from sqlalchemy.orm import Session

from ...config import settings
from ...database import SessionLocal
from ...models import FundamentalDaily, QuarterlyFinancial, Stock
from ...utils import is_kr_code, to_float
from .disclosures import _get_dart
from .prices import get_watchlist_codes

logger = logging.getLogger(__name__)

#: DART 보고서 코드 (1Q, 반기, 3Q, 사업)
_REPRT_CODES: list[str] = ["11013", "11012", "11014", "11011"]

_REVENUE_NAMES = {"매출액", "수익(매출액)"}
_OP_NAMES = {"영업이익", "영업이익(손실)"}
_NET_NAMES = {
    "당기순이익",
    "당기순이익(손실)",
    "분기순이익",
    "분기순이익(손실)",
    "반기순이익",
    "반기순이익(손실)",
}

_METRIC_KEYS = ("revenue", "operating_income", "net_income")


def _num(value) -> float | None:
    """NaN/None → None, 그 외 float."""
    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _pos_or_none(value) -> float | None:
    """PER/PBR용: 0 이하/결측은 None."""
    v = _num(value)
    if v is None or v <= 0:
        return None
    return v


def collect_fundamentals_daily(codes: list[str] | None = None, days: int = 1825) -> int:
    """pykrx 일별 BPS/PER/PBR/EPS/DIV 수집 (KR 코드만). 반환=insert 행수."""
    if codes is None:
        codes = get_watchlist_codes()
    kr_codes = [c for c in codes if is_kr_code(c)]
    if not kr_codes:
        return 0

    try:
        # pykrx는 import 시점에 os.environ의 KRX_ID/KRX_PW로 로그인한다
        import os

        if settings.krx_id and not os.environ.get("KRX_ID"):
            os.environ["KRX_ID"] = settings.krx_id
            os.environ["KRX_PW"] = settings.krx_pw
        from pykrx import stock as krx
    except Exception:
        logger.exception("pykrx import 실패")
        return 0

    end = date.today()
    start = end - timedelta(days=days)
    total = 0
    with SessionLocal() as db:
        for code in kr_codes:
            try:
                df = krx.get_market_fundamental_by_date(
                    start.strftime("%Y%m%d"), end.strftime("%Y%m%d"), code
                )
            except Exception:
                logger.warning("pykrx 펀더멘탈 조회 실패: %s", code, exc_info=True)
                continue
            if df is None or df.empty:
                continue
            existing: set[date] = {
                d
                for (d,) in db.query(FundamentalDaily.date)
                .filter(FundamentalDaily.code == code)
                .all()
            }
            objs: list[FundamentalDaily] = []
            for idx, row in df.iterrows():
                try:
                    d = pd.Timestamp(idx).date()
                except (TypeError, ValueError):
                    continue
                if d in existing:
                    continue
                objs.append(
                    FundamentalDaily(
                        code=code,
                        date=d,
                        per=_pos_or_none(row.get("PER")),
                        pbr=_pos_or_none(row.get("PBR")),
                        eps=_num(row.get("EPS")),
                        bps=_num(row.get("BPS")),
                        div_yield=_num(row.get("DIV")),
                    )
                )
                existing.add(d)
            if objs:
                try:
                    db.add_all(objs)
                    db.commit()
                    total += len(objs)
                except Exception:
                    db.rollback()
                    logger.exception("펀더멘탈 insert 실패: %s", code)
    logger.info("collect_fundamentals_daily 완료: %d행", total)
    return total


def _upsert_quarter(db: Session, code: str, period: str, metrics: dict) -> None:
    """quarterly_financials (code, period) 기준 upsert."""
    rev = metrics.get("revenue")
    op = metrics.get("operating_income")
    net = metrics.get("net_income")
    op_margin = (
        op / rev * 100.0 if (op is not None and rev is not None and rev != 0) else None
    )
    row = (
        db.query(QuarterlyFinancial)
        .filter(QuarterlyFinancial.code == code, QuarterlyFinancial.period == period)
        .one_or_none()
    )
    if row is None:
        db.add(
            QuarterlyFinancial(
                code=code,
                period=period,
                revenue=rev,
                operating_income=op,
                net_income=net,
                roe=None,
                op_margin=op_margin,
            )
        )
    else:
        row.revenue = rev
        row.operating_income = op
        row.net_income = net
        row.op_margin = op_margin


def _dart_cumulative(dart, code: str, year: int, reprt_code: str) -> dict | None:
    """DART 손익계산서에서 누적 매출/영업이익/순이익 추출. 없으면 None."""
    df = None
    for fs_div in ("CFS", "OFS"):
        try:
            df = dart.finstate_all(code, year, reprt_code=reprt_code, fs_div=fs_div)
        except Exception:
            logger.debug(
                "finstate_all 실패: %s %s %s %s", code, year, reprt_code, fs_div
            )
            df = None
        if df is not None and len(df) > 0:
            break
    if df is None or len(df) == 0:
        return None
    if "sj_div" not in df.columns or "account_nm" not in df.columns:
        return None

    # 손익계산서(IS) 우선, 포괄손익계산서(CIS) 보조
    income = pd.concat([df[df["sj_div"] == "IS"], df[df["sj_div"] == "CIS"]])
    if income.empty:
        return None

    def find(names: set[str]) -> float | None:
        for _, r in income.iterrows():
            nm = str(r.get("account_nm") or "").strip()
            if nm in names:
                return to_float(r.get("thstrm_amount"))
        return None

    metrics = {
        "revenue": find(_REVENUE_NAMES),
        "operating_income": find(_OP_NAMES),
        "net_income": find(_NET_NAMES),
    }
    if all(metrics[k] is None for k in _METRIC_KEYS):
        return None
    return metrics


def _sub_metrics(a: dict, b: dict) -> dict:
    """누적 차분 (둘 중 하나라도 None이면 None)."""
    out = {}
    for key in _METRIC_KEYS:
        va, vb = a.get(key), b.get(key)
        out[key] = va - vb if (va is not None and vb is not None) else None
    return out


def _collect_dart_quarterly(code: str) -> int:
    """DART 누적 재무 → 분기 변환 upsert. 반환=upsert 분기 수."""
    dart = _get_dart()
    if dart is None:
        return 0
    this_year = date.today().year
    count = 0
    with SessionLocal() as db:
        for year in (this_year - 1, this_year):
            cum: dict[str, dict | None] = {}
            for rc in _REPRT_CODES:
                try:
                    cum[rc] = _dart_cumulative(dart, code, year, rc)
                except Exception:
                    logger.warning(
                        "DART 분기 조회 실패: %s %s %s", code, year, rc, exc_info=True
                    )
                    cum[rc] = None

            quarters: list[tuple[str, dict]] = []
            if cum["11013"]:
                quarters.append((f"{year}Q1", cum["11013"]))
            if cum["11012"] and cum["11013"]:
                quarters.append((f"{year}Q2", _sub_metrics(cum["11012"], cum["11013"])))
            if cum["11014"] and cum["11012"]:
                quarters.append((f"{year}Q3", _sub_metrics(cum["11014"], cum["11012"])))
            if cum["11011"] and cum["11014"]:
                quarters.append((f"{year}Q4", _sub_metrics(cum["11011"], cum["11014"])))

            for period, metrics in quarters:
                if all(metrics.get(k) is None for k in _METRIC_KEYS):
                    continue
                _upsert_quarter(db, code, period, metrics)
                count += 1
        db.commit()
    return count


def _yf_value(df: pd.DataFrame, name: str, col) -> float | None:
    if name not in df.index:
        return None
    v = df.loc[name, col]
    if isinstance(v, pd.Series):
        v = v.iloc[0]
    return _num(v)


def _collect_yf_quarterly(code: str) -> int:
    """yfinance quarterly_income_stmt fallback. 반환=upsert 분기 수."""
    symbol = code
    if is_kr_code(code):
        market = None
        with SessionLocal() as db:
            st = db.get(Stock, code)
            market = st.market if st else None
        symbol = code + (".KQ" if market == "KOSDAQ" else ".KS")
    try:
        import yfinance as yf

        df = yf.Ticker(symbol).quarterly_income_stmt
    except Exception:
        logger.warning("yfinance 분기 재무 실패: %s (%s)", code, symbol, exc_info=True)
        return 0
    if df is None or getattr(df, "empty", True):
        return 0

    count = 0
    with SessionLocal() as db:
        for col in df.columns:
            try:
                ts = pd.Timestamp(col)
            except (TypeError, ValueError):
                continue
            period = f"{ts.year}Q{(ts.month - 1) // 3 + 1}"
            metrics = {
                "revenue": _yf_value(df, "Total Revenue", col),
                "operating_income": _yf_value(df, "Operating Income", col),
                "net_income": _yf_value(df, "Net Income", col),
            }
            if all(metrics[k] is None for k in _METRIC_KEYS):
                continue
            _upsert_quarter(db, code, period, metrics)
            count += 1
        db.commit()
    return count


def collect_quarterly_financials(codes: list[str] | None = None) -> int:
    """분기 재무 수집. KR=DART 우선(키 있으면) → yfinance 폴백, US=yfinance."""
    if codes is None:
        codes = get_watchlist_codes()
    total = 0
    for code in codes:
        try:
            n = 0
            if is_kr_code(code) and settings.has_dart:
                n = _collect_dart_quarterly(code)
            if n == 0:
                n = _collect_yf_quarterly(code)
            total += n
        except Exception:
            logger.exception("분기 재무 수집 실패: %s", code)
    logger.info("collect_quarterly_financials 완료: %d분기", total)
    return total
