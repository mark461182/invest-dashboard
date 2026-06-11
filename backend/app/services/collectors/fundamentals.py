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


def _dart_metrics(dart, code: str, year: int, reprt_code: str) -> dict | None:
    """DART 손익계산서에서 (당분기 3개월, 누적) 금액 추출.

    실데이터 검증 결과(005930, 2025): 분기/반기 보고서의 IS 항목은
    thstrm_amount = 해당 분기 3개월, thstrm_add_amount = 기초부터 누적.
    사업보고서(11011)는 thstrm_amount = 연간 총액, add 없음.
    반환: {"q": {metric: 3개월}, "cum": {metric: 누적}} 또는 None.
    """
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

    def find(names: set[str]) -> tuple[float | None, float | None]:
        for _, r in income.iterrows():
            nm = str(r.get("account_nm") or "").strip()
            if nm in names:
                return to_float(r.get("thstrm_amount")), to_float(r.get("thstrm_add_amount"))
        return None, None

    q: dict = {}
    cum: dict = {}
    for key, names in (
        ("revenue", _REVENUE_NAMES),
        ("operating_income", _OP_NAMES),
        ("net_income", _NET_NAMES),
    ):
        q[key], cum[key] = find(names)
    if all(q[k] is None for k in _METRIC_KEYS):
        return None
    return {"q": q, "cum": cum}


def _collect_dart_quarterly(code: str) -> int:
    """DART 보고서 → 분기 실적 upsert. 반환=upsert 분기 수.

    Q1~Q3는 각 보고서의 thstrm_amount(3개월)를 그대로 쓰고,
    Q4 = 사업보고서 연간 − 3분기보고서 누적(thstrm_add_amount).
    """
    dart = _get_dart()
    if dart is None:
        return 0
    this_year = date.today().year
    count = 0
    with SessionLocal() as db:
        for year in (this_year - 1, this_year):
            data: dict[str, dict | None] = {}
            for rc in _REPRT_CODES:
                try:
                    data[rc] = _dart_metrics(dart, code, year, rc)
                except Exception:
                    logger.warning(
                        "DART 분기 조회 실패: %s %s %s", code, year, rc, exc_info=True
                    )
                    data[rc] = None

            quarters: list[tuple[str, dict]] = []
            for rc, qnum in (("11013", 1), ("11012", 2), ("11014", 3)):
                if data.get(rc):
                    quarters.append((f"{year}Q{qnum}", data[rc]["q"]))

            if data.get("11011"):
                annual = data["11011"]["q"]  # 사업보고서 thstrm = 연간 총액
                q4: dict = {}
                for key in _METRIC_KEYS:
                    total = annual.get(key)
                    cum9 = data["11014"]["cum"].get(key) if data.get("11014") else None
                    if cum9 is None:
                        # 누적 컬럼이 없으면 Q1+Q2+Q3 합으로 폴백
                        parts = [
                            data[rc]["q"].get(key)
                            for rc in ("11013", "11012", "11014")
                            if data.get(rc)
                        ]
                        cum9 = sum(parts) if len(parts) == 3 and all(p is not None for p in parts) else None
                    q4[key] = total - cum9 if (total is not None and cum9 is not None) else None
                if any(q4.get(k) is not None for k in _METRIC_KEYS):
                    quarters.append((f"{year}Q4", q4))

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
