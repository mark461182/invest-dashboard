"""API 응답 스키마 (docs/CONTRACT.md §1과 1:1). 라우터에서 response_model로 쓰거나 dict 형태를 맞출 것."""

from pydantic import BaseModel


class StockSearchItem(BaseModel):
    code: str
    name: str
    market: str
    currency: str


class StockDetail(BaseModel):
    code: str
    name: str
    market: str
    currency: str
    close: float | None = None
    prev_close: float | None = None
    change: float | None = None
    change_pct: float | None = None
    volume: float | None = None
    high_52w: float | None = None
    low_52w: float | None = None
    updated_date: str | None = None


class Candle(BaseModel):
    time: str | int  # 일/주/월봉: "YYYY-MM-DD", 분봉: epoch 초
    open: float | None = None
    high: float | None = None
    low: float | None = None
    close: float
    volume: float | None = None


class OhlcvResponse(BaseModel):
    code: str
    tf: str
    available: bool = True
    reason: str | None = None
    candles: list[Candle] = []


class BandStats(BaseModel):
    min: float | None = None
    p25: float | None = None
    median: float | None = None
    p75: float | None = None
    max: float | None = None


class FundamentalBand(BaseModel):
    dates: list[str]
    per: list[float | None]
    pbr: list[float | None]
    per_now: float | None = None
    pbr_now: float | None = None
    per_stats: BandStats | None = None
    pbr_stats: BandStats | None = None


class QuarterRow(BaseModel):
    period: str
    revenue: float | None = None
    operating_income: float | None = None
    net_income: float | None = None
    roe: float | None = None
    op_margin: float | None = None


class FundamentalsResponse(BaseModel):
    code: str
    currency: str
    source: str  # pykrx+dart | yfinance | none
    band: FundamentalBand | None = None
    quarterly: list[QuarterRow] = []


class DrawdownPoint(BaseModel):
    time: str
    close: float
    dd_pct: float


class DrawdownEvent(BaseModel):
    peak_date: str
    trough_date: str
    depth_pct: float
    days_to_trough: int
    recovery_date: str | None = None
    recovery_days: int | None = None


class DrawdownResponse(BaseModel):
    code: str
    current_dd_pct: float | None = None
    series: list[DrawdownPoint] = []
    events: list[DrawdownEvent] = []


class DisclosureItem(BaseModel):
    rcept_no: str
    code: str | None = None
    corp_name: str
    title: str
    rcept_dt: str
    url: str
    is_bad: bool = False
    tags: list[str] = []


class NewsItem(BaseModel):
    id: str
    symbol: str | None = None
    datetime: str
    headline: str
    source: str | None = None
    summary: str | None = None
    url: str


class IndexCard(BaseModel):
    code: str
    name: str
    price: float | None = None
    change: float | None = None
    change_pct: float | None = None
    spark: list[float] = []


class VolPoint(BaseModel):
    time: str
    close: float


class VolatilityCard(BaseModel):
    code: str
    name: str
    value: float | None = None
    change_pct: float | None = None
    proxy: bool = False
    history: list[VolPoint] = []


class WatchlistRow(BaseModel):
    code: str
    name: str
    market: str
    currency: str
    rank: int = 0
    close: float | None = None
    change: float | None = None
    change_pct: float | None = None
    volume: float | None = None


class EarningsEvent(BaseModel):
    symbol: str
    date: str
    hour: str = ""
    eps_estimate: float | None = None
    eps_actual: float | None = None


class EconomicEvent(BaseModel):
    event: str
    country: str = ""
    date: str
    time: str = ""
    impact: str = ""
    actual: float | None = None
    estimate: float | None = None
    prev: float | None = None


class CalendarResponse(BaseModel):
    earnings: list[EarningsEvent] = []
    economic: list[EconomicEvent] = []
    available: dict[str, bool] = {"earnings": False, "economic": False}


class Holding(BaseModel):
    code: str
    name: str
    market: str  # KR | US
    currency: str  # KRW | USD
    qty: float
    avg_price: float
    current_price: float | None = None
    value: float | None = None
    pnl: float | None = None
    pnl_pct: float | None = None
    value_krw: float | None = None
    weight_pct: float | None = None


class BalanceSummary(BaseModel):
    total_value_krw: float | None = None
    total_pnl_krw: float | None = None
    total_pnl_pct: float | None = None
    cash_krw: float | None = None


class BalanceResponse(BaseModel):
    source: str  # toss | kis | none
    error: str | None = None
    fx_usdkrw: float | None = None
    summary: BalanceSummary = BalanceSummary()
    holdings: list[Holding] = []
