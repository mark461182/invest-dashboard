"""종목 마스터 수집(KRX 전종목) + on-demand 등록 + 초기 시드."""

import logging
from datetime import datetime

from ...database import SessionLocal
from ...models import DailyPrice, Stock, WatchlistItem
from ...utils import is_kr_code
from . import prices

logger = logging.getLogger(__name__)

#: CONTRACT §3 기본 워치리스트
DEFAULT_WATCHLIST: list[str] = ["005930", "000660", "035420", "AAPL", "NVDA", "MSFT"]

#: 지수/FX 의사 종목 (code, name, market, currency)
PSEUDO_STOCKS: list[tuple[str, str, str, str]] = [
    ("KS11", "KOSPI", "INDEX", "KRW"),
    ("KQ11", "코스닥", "INDEX", "KRW"),
    ("US500", "S&P 500", "INDEX", "USD"),
    ("IXIC", "나스닥", "INDEX", "USD"),
    ("VIX", "VIX", "INDEX", "USD"),
    ("USDKRW", "원/달러", "FX", "KRW"),
]

#: 기본 US 종목
DEFAULT_US_STOCKS: list[tuple[str, str]] = [
    ("AAPL", "Apple"),
    ("NVDA", "NVIDIA"),
    ("MSFT", "Microsoft"),
]

_KR_MARKETS = ("KOSPI", "KOSDAQ", "KONEX")


def collect_listings() -> int:
    """KRX 전종목(KOSPI/KOSDAQ/KONEX)을 stocks에 upsert. 반환=처리 건수."""
    try:
        import FinanceDataReader as fdr

        df = fdr.StockListing("KRX")
    except Exception:
        logger.exception("KRX 종목 리스팅 조회 실패")
        return 0
    if df is None or df.empty:
        logger.warning("KRX 리스팅 빈 결과")
        return 0

    needed = {"Code", "Name", "Market"}
    if not needed.issubset(set(df.columns)):
        logger.error("KRX 리스팅 컬럼 불일치: %s", list(df.columns))
        return 0

    df = df[df["Market"].isin(_KR_MARKETS)]
    count = 0
    with SessionLocal() as db:
        existing: dict[str, Stock] = {
            s.code: s
            for s in db.query(Stock).filter(Stock.market.in_(_KR_MARKETS)).all()
        }
        for code, name, market in df[["Code", "Name", "Market"]].itertuples(
            index=False
        ):
            code = str(code).strip().zfill(6)
            name = str(name).strip()
            market = str(market).strip()
            if not code or not name:
                continue
            obj = existing.get(code)
            if obj is None:
                db.add(Stock(code=code, name=name, market=market, currency="KRW"))
            elif obj.name != name or obj.market != market:
                obj.name = name
                obj.market = market
                obj.updated_at = datetime.utcnow()
            count += 1
        db.commit()
    logger.info("collect_listings 완료: %d 종목", count)
    return count


def ensure_stock(code: str) -> bool:
    """stocks에 코드가 존재하도록 보장. KR=리스팅 재수집, US=yfinance on-demand 등록."""
    with SessionLocal() as db:
        if db.get(Stock, code) is not None:
            return True

    if is_kr_code(code):
        try:
            collect_listings()
        except Exception:
            logger.exception("ensure_stock: 리스팅 재수집 실패 (%s)", code)
        with SessionLocal() as db:
            return db.get(Stock, code) is not None

    # US 티커: yfinance로 이름 조회 후 등록 + 5년 일봉 시드
    name = code
    name_found = False
    try:
        import yfinance as yf

        ticker = yf.Ticker(code)
        info: dict = {}
        try:
            info = ticker.info or {}
        except Exception:
            logger.debug("yfinance .info 실패: %s", code)
        nm = info.get("shortName") or info.get("longName")
        if nm:
            name = str(nm)
            name_found = True
    except Exception:
        logger.warning("yfinance 이름 조회 실패: %s", code, exc_info=True)

    try:
        with SessionLocal() as db:
            db.merge(Stock(code=code, name=name, market="US", currency="USD"))
            db.commit()
    except Exception:
        logger.exception("US 종목 삽입 실패: %s", code)
        return False

    seeded = 0
    try:
        seeded = prices.collect_daily_prices([code])
    except Exception:
        logger.exception("US 일봉 시드 실패: %s", code)

    if seeded <= 0 and not name_found:
        # 어떤 소스에서도 확인 안 됨 — 잘못된 티커로 보고 롤백
        with SessionLocal() as db:
            has_price = (
                db.query(DailyPrice.id).filter(DailyPrice.code == code).first()
            )
            if has_price is None:
                obj = db.get(Stock, code)
                if obj is not None:
                    db.delete(obj)
                    db.commit()
                logger.info("ensure_stock 실패 — 미확인 티커 제거: %s", code)
                return False
    return True


def seed_if_empty() -> None:
    """stocks 테이블이 비어있을 때만 전체 초기 시드."""
    with SessionLocal() as db:
        if db.query(Stock.code).first() is not None:
            logger.info("stocks 테이블 비어있지 않음 — 시드 생략")
            return

    logger.info("초기 시드 시작")

    try:
        collect_listings()
    except Exception:
        logger.exception("시드 1단계(리스팅) 실패")

    try:
        with SessionLocal() as db:
            for code, name, market, currency in PSEUDO_STOCKS:
                db.merge(Stock(code=code, name=name, market=market, currency=currency))
            db.commit()
    except Exception:
        logger.exception("시드 2단계(지수/FX) 실패")

    try:
        with SessionLocal() as db:
            for code, name in DEFAULT_US_STOCKS:
                db.merge(Stock(code=code, name=name, market="US", currency="USD"))
            db.commit()
    except Exception:
        logger.exception("시드 3단계(US 기본종목) 실패")

    try:
        with SessionLocal() as db:
            if db.query(WatchlistItem.id).first() is None:
                for i, code in enumerate(DEFAULT_WATCHLIST, start=1):
                    db.add(WatchlistItem(code=code, rank=i))
                db.commit()
    except Exception:
        logger.exception("시드 4단계(워치리스트) 실패")

    try:
        prices.collect_daily_prices()
    except Exception:
        logger.exception("시드 5단계(일봉) 실패")

    try:
        from . import fundamentals

        fundamentals.collect_fundamentals_daily()
    except Exception:
        logger.exception("시드 6단계(일별 펀더멘탈) 실패")

    try:
        from . import fundamentals

        fundamentals.collect_quarterly_financials()
    except Exception:
        logger.exception("시드 7단계(분기 재무) 실패")

    try:
        from . import disclosures

        disclosures.collect_disclosures(days=7)
    except Exception:
        logger.exception("시드 8단계(공시) 실패")

    logger.info("초기 시드 완료")
