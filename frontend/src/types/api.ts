/** 백엔드 REST/WS 응답 타입 — docs/CONTRACT.md §1·§2와 1:1 */

export interface StockSearchItem {
  code: string;
  name: string;
  market: string;
  currency: string;
}

export interface StockDetail {
  code: string;
  name: string;
  market: string;
  currency: string;
  close: number | null;
  prev_close: number | null;
  change: number | null;
  change_pct: number | null;
  volume: number | null;
  high_52w: number | null;
  low_52w: number | null;
  updated_date: string | null;
}

export interface Candle {
  time: string | number; // D/W/M: "YYYY-MM-DD", m: epoch 초
  open: number | null;
  high: number | null;
  low: number | null;
  close: number;
  volume: number | null;
}

export interface OhlcvResponse {
  code: string;
  tf: string;
  available: boolean;
  reason: string | null;
  candles: Candle[];
}

export interface BandStats {
  min: number | null;
  p25: number | null;
  median: number | null;
  p75: number | null;
  max: number | null;
}

export interface FundamentalBand {
  dates: string[];
  per: (number | null)[];
  pbr: (number | null)[];
  per_now: number | null;
  pbr_now: number | null;
  per_stats: BandStats | null;
  pbr_stats: BandStats | null;
}

export interface QuarterRow {
  period: string;
  revenue: number | null;
  operating_income: number | null;
  net_income: number | null;
  roe: number | null;
  op_margin: number | null;
}

export interface FundamentalsResponse {
  code: string;
  currency: string;
  source: string;
  band: FundamentalBand | null;
  quarterly: QuarterRow[];
}

export interface DrawdownPoint {
  time: string;
  close: number;
  dd_pct: number;
}

export interface DrawdownEvent {
  peak_date: string;
  trough_date: string;
  depth_pct: number;
  days_to_trough: number;
  recovery_date: string | null;
  recovery_days: number | null;
}

export interface DrawdownResponse {
  code: string;
  current_dd_pct: number | null;
  series: DrawdownPoint[];
  events: DrawdownEvent[];
}

export interface DisclosureItem {
  rcept_no: string;
  code: string | null;
  corp_name: string;
  title: string;
  rcept_dt: string;
  url: string;
  is_bad: boolean;
  tags: string[];
}

export interface NewsItemT {
  id: string;
  symbol?: string | null;
  datetime: string;
  headline: string;
  source: string | null;
  summary: string | null;
  url: string;
}

export interface IndexCardT {
  code: string;
  name: string;
  price: number | null;
  change: number | null;
  change_pct: number | null;
  spark: number[];
}

export interface VolPoint {
  time: string;
  close: number;
}

export interface VolatilityCardT {
  code: string;
  name: string;
  value: number | null;
  change_pct: number | null;
  proxy: boolean;
  history: VolPoint[];
}

export interface WatchlistRow {
  code: string;
  name: string;
  market: string;
  currency: string;
  rank: number;
  close: number | null;
  change: number | null;
  change_pct: number | null;
  volume: number | null;
}

export interface EarningsEvent {
  symbol: string;
  date: string;
  hour: string;
  kst_label?: string;
  eps_estimate: number | null;
  eps_actual: number | null;
}

/* ---- 수급 (외국인/기관) ---- */

export interface InvestorDaily {
  date: string;
  close: number | null;
  inst_value: number; // 억원 (네이버=추정, KRX=정확)
  frgn_value: number;
  indi_value: number | null;
  frgn_ratio: number | null; // 외국인 보유율 %
}

export interface InvestorFlows {
  available: boolean;
  reason?: string;
  source: "krx" | "naver" | null;
  unit?: string;
  daily: InvestorDaily[];
  breakdown: {
    available: boolean;
    reason?: string;
    window?: string;
    items?: { name: string; value: number }[];
  };
}

export interface EconomicEvent {
  event: string;
  country: string;
  date: string;
  time: string;
  impact: string;
  actual: number | null;
  estimate: number | null;
  prev: number | null;
}

export interface CalendarResponse {
  earnings: EarningsEvent[];
  economic: EconomicEvent[];
  available: { earnings: boolean; economic: boolean };
}

export interface Holding {
  code: string;
  name: string;
  market: "KR" | "US";
  currency: "KRW" | "USD";
  qty: number;
  avg_price: number;
  current_price: number | null;
  value: number | null;
  pnl: number | null;
  pnl_pct: number | null;
  value_krw: number | null;
  weight_pct: number | null;
}

export interface BalanceSummary {
  total_value_krw: number | null;
  total_pnl_krw: number | null;
  total_pnl_pct: number | null;
  cash_krw: number | null;
}

export interface BalanceResponse {
  source: "toss" | "kis" | "none";
  error: string | null;
  fx_usdkrw: number | null;
  summary: BalanceSummary;
  holdings: Holding[];
}

export interface MarketStatus {
  krx_open: boolean;
  us_open: boolean;
  kst: string;
}

export interface FxResponse {
  usdkrw: number;
  date: string;
}

/* ---- 속보 (텔레그램 등 — 항상 미검증 등급) ---- */

export interface FlashItem {
  id: number;
  source: string;
  channel: string;
  ts: string;
  text: string;
  summary: string | null;
  codes: string[];
  sentiment: "악재" | "호재" | "중립" | null;
  importance: number | null;
  screened: boolean;
}

/* ---- 부재중 브리핑 ---- */

export interface Briefing {
  last_seen: string;
  gap_hours: number;
  item_count: number;
  bad_disclosures: { rcept_dt: string; corp_name: string; code: string | null; title: string; tags: string[] }[];
  flashes: { ts: string; summary: string; sentiment: string | null; codes: string[]; channel: string }[];
  triggered_alerts: { rule_text: string; name: string; code: string | null; memo: string; triggered_at: string }[];
  evaluated_predictions: { subject: string; direction: string; status: string; eval_note: string | null }[];
  price_moves: { code: string; name: string; change_pct: number; from_close: number; to_close: number }[];
  summary: string | null;
}

/* ---- 예측 기록 ---- */

export interface PredictionItem {
  id: number;
  code: string | null;
  subject: string;
  statement: string;
  direction: "up" | "down" | "neutral";
  direction_ko: string;
  basis_price: number | null;
  horizon_days: number;
  due_date: string;
  status: "pending" | "correct" | "wrong" | "unclear";
  eval_note: string | null;
  evaluated_at: string | null;
  created_at: string;
}

export interface PredictionsResponse {
  items: PredictionItem[];
  stats: { total: number; pending: number; correct: number; wrong: number; hit_rate: number | null };
}

/* ---- 알림 ---- */

export interface AlertItem {
  id: number;
  code: string | null;
  name: string;
  rule: string;
  rule_text: string;
  threshold: number | null;
  memo: string;
  repeating: boolean;
  active: boolean;
  triggered_at: string | null;
  created_at: string;
}

/* ---- AI 멘토 ---- */

export interface AiStatus {
  available: boolean;
  provider: string | null;
  model: string | null;
}

export interface AiHistoryItem {
  id: number;
  role: "user" | "assistant";
  content: string;
  code: string | null;
  created_at: string;
}

export interface AiKnowledgeNote {
  concept: string;
  summary: string;
  level: "입문" | "감잡음" | "이해" | "설명가능" | string;
  evidence_count: number;
  last_seen: string;
}

export interface AiProfileTrait {
  trait: string;
  basis: string;
  evidence_count: number;
  confidence: number;
}

export interface AiProfile {
  available: boolean;
  stats: { total_messages: number; unprofiled_messages: number };
  notes: AiKnowledgeNote[];
  traits: AiProfileTrait[];
}

/* ---- WS 메시지 ---- */

export interface WsQuote {
  code: string;
  price: number;
  change: number;
  change_pct: number;
  volume: number;
  ts?: string;
}

export interface WsOrderBookLevel {
  price: number;
  qty: number;
}

export interface WsOrderBook {
  code: string;
  ts?: string;
  asks: WsOrderBookLevel[];
  bids: WsOrderBookLevel[];
}

export interface WsTrade {
  code: string;
  ts: string;
  price: number;
  qty: number;
  side: "buy" | "sell" | null;
}
