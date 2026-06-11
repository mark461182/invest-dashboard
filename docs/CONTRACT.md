# 구현 계약 (CONTRACT) — 모든 빌더 에이전트의 단일 기준

이 문서는 REST/WS API 형태, 모듈 간 인터페이스, 파일 소유권을 고정한다.
**여기 정의된 시그니처/JSON 형태에서 벗어나지 말 것.** 형태를 바꿔야 한다면 바꾸지 말고 concerns에 보고하라.

## 0. 공통 원칙
- **키 없는 환경에서도 서버가 부팅되고 무료 데이터(FDR/pykrx)는 동작해야 한다.**
  외부 키(KIS/토스/DART/Finnhub)가 없으면 해당 기능은 빈 결과 + 명시적 플래그/이유를 반환한다. 절대 부팅 실패/500 금지.
- 외부 호출은 전부 try/except로 감싸고 logging 후 graceful degradation (캐시/빈 결과).
- DB는 `app.database`의 `SessionLocal`/`get_db` 사용. 모델은 `app.models` (이미 작성됨 — 수정 금지).
- pydantic 스키마는 `app.schemas` 참고(이미 작성됨). 라우터 응답은 아래 JSON 형태와 일치해야 한다.
- 블로킹(pandas/requests) 작업을 async 라우터에서 할 땐 `await asyncio.to_thread(...)` 또는 sync def 라우터 사용.
- 종목코드 규칙: 한국 = 6자리 숫자 문자열("005930"), 미국 = 알파벳 티커("AAPL"). `app/utils.py`의 `is_kr_code()` 사용.

## 1. REST API (전부 `/api` prefix)

### stocks (routers/stocks.py — B1 소유)
```
GET /api/stocks/search?q=&limit=10
→ [{"code":"005930","name":"삼성전자","market":"KOSPI","currency":"KRW"}]
  - DB의 stocks 테이블 검색(이름 부분일치 + 코드 prefix).
  - q가 ^[A-Za-z.\-]{1,6}$ 이고 DB에 없으면 yfinance로 조회해 US 종목 upsert 후 포함(실패 시 무시).

GET /api/stocks/{code}
→ {"code","name","market","currency","close","prev_close","change","change_pct",
   "volume","high_52w","low_52w","updated_date":"YYYY-MM-DD"}
  - daily_prices 최근 2개 행으로 계산. US 코드가 DB에 없으면 yfinance로 5년 일봉 on-demand 수집 후 응답.
  - 404: 코드를 어떤 소스에서도 못 찾을 때만.

GET /api/stocks/{code}/ohlcv?tf=D&limit=500
  tf ∈ m|D|W|M (m=1분봉)
→ {"code","tf","available":true,"reason":null,"candles":[{"time":"2026-06-10","open":..,"high":..,"low":..,"close":..,"volume":..}]}
  - D: daily_prices에서. W/M: D를 서버에서 리샘플(주=ISO주 마지막, 월=월 마지막).
  - m: KR 코드 + KIS 키 있을 때만 `app.services.kis.client.fetch_intraday_candles(code)` 호출.
    그 외 → {"available":false,"reason":"KIS_KEYS_REQUIRED"(또는 "KR_ONLY"),"candles":[]}
    분봉의 time은 unix epoch 초(int).

GET /api/stocks/{code}/fundamentals
→ {"code","currency","source":"pykrx+dart"|"yfinance"|"none",
   "band": {"dates":[...],"per":[...],"pbr":[...],
            "per_now":12.3,"pbr_now":1.1,
            "per_stats":{"min":..,"p25":..,"median":..,"p75":..,"max":..},
            "pbr_stats":{...}} | null,
   "quarterly":[{"period":"2024Q3","revenue":...,"operating_income":...,"net_income":...,
                 "roe":...|null,"op_margin":...|null}]}
  - KR: band=fundamentals_daily 5년(per<=0 또는 결측은 null로), quarterly=quarterly_financials 테이블.
  - US: band=null(현재 PER/PBR만 per_now/pbr_now에, stats는 null 허용 → band 자체를 null로 두고
        quarterly는 yfinance quarterly_income_stmt에서. roe/op_margin 계산 가능하면 채움.
  - 금액 단위: 원/달러 그대로(프론트에서 억/조 변환).

GET /api/stocks/{code}/drawdown
→ {"code","current_dd_pct":-12.3,
   "series":[{"time":"YYYY-MM-DD","close":...,"dd_pct":-5.2}],
   "events":[{"peak_date","trough_date","depth_pct":-23.1,"days_to_trough":45,
              "recovery_date":"..."|null,"recovery_days":120|null}]}
  - `app.services.analytics.drawdown.compute_drawdown` (B3 소유) 호출. 5년 일봉 기준, threshold -10%.

GET /api/stocks/{code}/disclosures?limit=30
→ [{"rcept_no","title","rcept_dt":"YYYY-MM-DD","corp_name","url","is_bad":true,"tags":["유상증자"]}]
  - disclosures 테이블에서 code 기준. 비어 있고 DART 키 있으면 on-demand 수집 시도.
  - US 코드 → [].

GET /api/stocks/{code}/news?limit=20
→ [{"id":"...","datetime":"2026-06-10T12:00:00","headline","source","summary","url"}]
  - US + Finnhub 키 있을 때만. KR 또는 키 없음 → [] (200).
```

### market (routers/market.py — B1 소유)
```
GET /api/market/indices
→ [{"code":"KS11","name":"KOSPI","price":...,"change":...,"change_pct":...,"spark":[...최근30개 종가...]}, ...]
  코드 고정: KS11(KOSPI), KQ11(KOSDAQ), US500(S&P 500), IXIC(나스닥), USDKRW(원/달러)

GET /api/market/volatility
→ [{"code":"VIX","name":"VIX","value":...,"change_pct":...,"proxy":false,
    "history":[{"time":"YYYY-MM-DD","close":...}]},   // 최근 3개월
   {"code":"VKOSPI","name":"V-KOSPI","proxy":false|true, ...}]
  - VKOSPI를 FDR에서 못 가져오면 KOSPI 20일 실현변동성(연율화, %)으로 대체하고 proxy=true, name="KOSPI 실현변동성(20D)".

GET /api/market/fx → {"usdkrw":1378.5,"date":"YYYY-MM-DD"}
GET /api/market/status → {"krx_open":true,"us_open":false,"kst":"2026-06-11T10:30:00+09:00"}  // app.market_hours 사용

GET /api/watchlist
→ [{"code","name","market","currency","rank","close","change","change_pct","volume"}]  // rank 오름차순
POST /api/watchlist  body {"code":"005930"} → 201 {"code",...same row}  (DB에 없는 US 티커면 on-demand 등록)
DELETE /api/watchlist/{code} → 204
```

### events (routers/events.py — B1 소유)
```
GET /api/events/calendar
→ {"earnings":[{"symbol","date":"YYYY-MM-DD","hour":"bmo|amc|dmh|","eps_estimate":..|null,"eps_actual":..|null}],
   "economic":[{"event","country","date","time","impact":"low|medium|high|","actual":..|null,"estimate":..|null,"prev":..|null}],
   "available":{"earnings":true,"economic":false}}
  - 이번 주(월~일). earnings는 워치리스트 US 심볼 대상 Finnhub. economic은 Finnhub(무료 불가 시 available.economic=false, []).
  - 키 없음 → 둘 다 [], available 모두 false. 5분 in-memory 캐시.

GET /api/events/disclosures?limit=50
→ [{"rcept_no","code","corp_name","title","rcept_dt","url","is_bad","tags":[...]}]  // 전 시장 최신, disclosures 테이블

GET /api/events/news?limit=30
→ [{"symbol","id","datetime","headline","source","summary","url"}]  // 워치리스트 US 종목 합본, 최신순
```

### portfolio (routers/portfolio.py — B3 소유)
```
GET /api/portfolio/balance
→ {"source":"toss"|"kis"|"none","error":null|"TOSS_FAILED: ...","fx_usdkrw":1378.5,
   "summary":{"total_value_krw":...,"total_pnl_krw":...,"total_pnl_pct":...,"cash_krw":...|null},
   "holdings":[{"code","name","market":"KR"|"US","currency":"KRW"|"USD","qty":...,"avg_price":...,
                "current_price":...,"value":...,"pnl":...,"pnl_pct":...,"value_krw":...,"weight_pct":...}]}
  - 토스 우선 → 실패 시 KIS(`app.services.kis.client.fetch_kis_holdings`) → 둘 다 없으면 source="none", holdings=[].
  - 2초 in-memory 캐시(토스 1초 폴링 한도 보호).
```

### health (main.py — 작성됨)
```
GET /api/health → {"status":"ok","db":true,"kis":false,"toss":false,"dart":true,"finnhub":true}
```

## 2. WebSocket 프로토콜 — `/ws/realtime` (hub는 작성됨)

클라이언트 → 서버:
```json
{"type":"subscribe","context":"detail|watchlist|portfolio","codes":["005930","AAPL"],"orderbook":true}
```
- 같은 context로 다시 보내면 그 context의 구독 집합을 **교체**한다(페이지 이동 처리).
- codes 빈 배열 = 해당 context 해제. `{"type":"ping"}` → `{"type":"pong"}`.

서버 → 클라이언트:
```json
{"type":"snapshot","quotes":[Quote...]}                      // subscribe 직후 마지막 알려진 시세
{"type":"quote","data":{"code","price","change","change_pct","volume","ts"}}
{"type":"orderbook","data":{"code","ts","asks":[{"price","qty"}×10],"bids":[{"price","qty"}×10]}}
                                                             // asks[0]=1호가(최우선 매도), bids[0]=1호가
{"type":"trade","data":{"code","ts":"HHMMSS","price","qty","side":"buy"|"sell"|null}}
{"type":"status","data":{"kis":true,"krx_open":true,"us_open":false}}
```
- orderbook/trade는 `orderbook:true`로 구독한 클라이언트에게만 전송된다(hub가 처리).

### 업스트림 인터페이스 (B2가 구현)
`app/services/hub.py`(작성됨)의 `DesiredSub(code, orderbook, priority)` 리스트를 받아 동기화:
```python
class KISRealtime:                      # app/services/kis/subscriptions.py
    def __init__(self, hub): ...
    async def start(self): ...          # 백그라운드 태스크 시작(연결은 lazy/장중에만)
    async def stop(self): ...
    async def sync(self, desired: list[DesiredSub]) -> None: ...  # KR 코드만 처리, 41슬롯 계획→ws반영

class FinnhubRealtime:                  # app/services/finnhub_ws.py
    # 동일 인터페이스. US 코드만 처리(trade → quote 변환, prev_close는 finnhub REST quote로 1회 시드)
```
priority: 0=detail, 1=watchlist, 2=portfolio. 시세 수신 시 `await hub.broadcast_quote(code, {...})` 등 호출.

### KIS 41슬롯 규칙 (B2)
- 등록 1건 = (code, kind) 쌍. kind ∈ {price(H0STCNT0), orderbook(H0STASP0)}. 총 ≤ 41.
- 계획 함수는 **순수 함수로 분리**해 단위 테스트: `plan_registrations(desired, current, max_slots=41) -> set[(code,kind)]`
  - price 우선 배정(우선순위 낮은 숫자 먼저, 같은 우선순위면 기존 등록 유지 선호), 남는 슬롯에 orderbook(priority 0만 orderbook 필요하다고 가정하지 말고 desired.orderbook 따름).

## 3. 모듈 간 함수 계약

```python
# B2: app/services/kis/auth.py
class KISAuth:
    async def get_access_token(self) -> str      # 파일캐시 backend/data/kis_token.json, 만료 1시간 전 갱신, EGW00133(1분 1회) 대응
    async def get_approval_key(self) -> str

# B2: app/services/kis/client.py
async def fetch_intraday_candles(code: str) -> list[dict]   # [{"time":epoch초,"open","high","low","close","volume"}] 오늘 1분봉(최근 ~120개)
async def fetch_kis_holdings() -> dict                       # {"holdings":[Holding...],"summary":{...}} contract §1 portfolio 형태(국내+해외 합산), 키 없으면 raise KISNotConfigured
class KISError(Exception); class KISNotConfigured(KISError)
# REST 공통: 초당 호출 제한(real 15/s, paper 2/s) 토큰버킷 + 재시도(지수 백오프, 최대 3회)

# B3: app/services/analytics/drawdown.py
def compute_drawdown(rows: list[tuple[str, float]], threshold: float = -0.10) -> dict
# rows = [("YYYY-MM-DD", close), ...] 날짜 오름차순. 반환 = contract §1 drawdown 응답에서 "code" 뺀 dict.
# 이벤트: 신고점 이후 threshold 이하로 내려간 구간. recovery = 이전 고점 회복일(미회복이면 null).

# B3: app/services/toss/client.py
async def fetch_toss_holdings() -> dict       # contract §1 portfolio의 holdings/summary 형태, 실패 raise TossError(메시지에 원인)
class TossError(Exception); class TossNotConfigured(TossError)
# OAuth2 client_credentials POST {TOSS_BASE_URL}/oauth2/token, Bearer 토큰 파일캐시 backend/data/toss_token.json
# 계좌 호출 헤더 X-Tossinvest-Account: settings.toss_account_seq
# ⚠️ 실제 잔고 endpoint 경로는 공식문서 확인 전 — settings.toss_balance_path 로 분리해놨다. 404/4xx면 TossError로 명확히.

# B1: app/services/collectors/*  (스케줄러가 임포트하는 시그니처 — 전부 sync 함수)
listings.seed_if_empty() -> None                 # DB 비었으면: KRX 전종목 + 지수/FX/US 기본종목 + 기본워치리스트 + 5년 일봉 + KR 펀더멘탈 + 공시 초기수집
listings.collect_listings() -> int
prices.collect_daily_prices(codes: list[str] | None = None, days: int = 1825) -> int   # None=워치리스트+지수+VIX
fundamentals.collect_fundamentals_daily(codes=None, days=1825) -> int                   # KR만, pykrx
fundamentals.collect_quarterly_financials(codes=None) -> int                            # KR=DART(키 있으면, 최근 8분기, 누적→분기 변환), 폴백 yfinance
disclosures.collect_disclosures(days: int = 3) -> int                                   # DART list API 전시장, 악재 태깅 후 upsert
news_calendar.get_calendar() -> dict      # §1 events/calendar 형태, 5분 캐시
news_calendar.get_company_news(symbol: str, limit: int = 20) -> list[dict]
news_calendar.get_watchlist_news(limit: int = 30) -> list[dict]
fx.get_usdkrw() -> dict                   # {"usdkrw": float, "date": "..."} DB 우선, 없으면 FDR 즉석
```

### 악재 키워드 (B1 disclosures)
```python
BAD_KEYWORDS = ["유상증자","무상감자","감자","전환사채","신주인수권","교환사채","소송","영업정지",
                "거래정지","불성실공시","회생","파산","관리종목","상장폐지","감사의견","의견거절","횡령","배임"]
```
제목에 포함된 키워드를 tags로, 1개 이상이면 is_bad=True.

### 기본 워치리스트
`["005930","000660","035420","AAPL","NVDA","MSFT"]`

## 4. KIS 프로토콜 메모 (B2)
- REST base: real `https://openapi.koreainvestment.com:9443` / paper `https://openapivts.koreainvestment.com:29443` (settings.kis_rest_base)
- 토큰: `POST /oauth2/tokenP` {"grant_type":"client_credentials","appkey","appsecret"} → access_token(~24h). 1분 1회 발급 제한.
- approval: `POST /oauth2/Approval` {"grant_type":"client_credentials","appkey","secretkey"} → approval_key
- WS: real `ws://ops.koreainvestment.com:21000` / paper `ws://ops.koreainvestment.com:31000` (settings.kis_ws_url)
- 구독: `{"header":{"approval_key":...,"custtype":"P","tr_type":"1"(해지"2"),"content-type":"utf-8"},"body":{"input":{"tr_id":"H0STCNT0","tr_key":"005930"}}}`
- 수신 텍스트가 `0|` 또는 `1|`로 시작 → `암호화여부|TR_ID|건수|본문`, 본문은 `^` 구분(여러 건 연속). H0STCNT0/H0STASP0은 평문.
- JSON 수신: PINGPONG이면 **받은 메시지 그대로 echo**. SUBSCRIBE SUCCESS 등 ack는 로깅.
- H0STCNT0(주식체결) 필드 인덱스: 0 종목코드, 1 체결시간(HHMMSS), 2 현재가, 3 전일대비부호(1상한2상승3보합4하한5하락), 4 전일대비, 5 전일대비율, 7 시가, 8 고가, 9 저가, 12 체결거래량, 13 누적거래량, 21 체결구분(1=매수,5=매도)
  - change 부호: 부호코드 4,5 → 음수로 변환해서 broadcast.
- H0STASP0(주식호가) 필드 인덱스: 0 종목코드, 1 영업시간, 3~12 매도호가1~10, 13~22 매수호가1~10, 23~32 매도잔량1~10, 33~42 매수잔량1~10
- 재연결: 지수 백오프(1,2,4,...최대 60s) + 재연결 시 현재 계획된 등록 전체 재구독. KRX 장외(`app.market_hours.is_krx_open()` False)면 연결하지 않고 대기(5분 간격 체크), 단 이미 연결돼 있으면 유지해도 됨.

## 5. 파일 소유권 (서로의 파일 수정 금지)

| 에이전트 | 소유 파일 |
|---|---|
| (작성됨) | backend: config, database, models, schemas, market_hours, utils, scheduler, main, services/hub.py, routers/realtime.py / frontend: 설정파일, app/layout.tsx, globals.css, lib/*, stores/*, types/*, components/ui|common|layout/* |
| B1 backend-data | services/collectors/{listings,prices,fundamentals,disclosures,news_calendar}.py, services/fx.py, routers/{stocks,market,events}.py |
| B2 backend-realtime | services/kis/{auth,client,ws_client,subscriptions}.py, services/finnhub_ws.py, tests/test_subscriptions.py, tests/test_kis_auth.py |
| B3 backend-portfolio | services/toss/client.py, services/analytics/drawdown.py, routers/portfolio.py, tests/test_drawdown.py, tests/test_market_hours.py |
| F1 frontend-market | app/page.tsx, components/market/* |
| F2 frontend-stock | app/stock/[code]/page.tsx, components/stock/* |
| F3 frontend-portfolio | app/portfolio/page.tsx, components/portfolio/* |

## 6. 프론트 공용 모듈 (작성됨 — import해서 사용, 수정 금지)

```ts
// lib/api.ts
api<T>(path: string): Promise<T>                       // fetch wrapper, /api/* 는 Next rewrite로 백엔드 프록시
// lib/hooks.ts
useApi<T>(path: string | null, opts?: { refreshMs?: number }): { data: T|null; error: string|null; loading: boolean; refetch: () => void }
// lib/ws.ts
useRealtimeContext(context: "detail"|"watchlist"|"portfolio", codes: string[], orderbook?: boolean): void
// stores/quotes.ts (zustand)
useQuotes(): { quotes: Record<string, QuoteEntry>; orderbooks: Record<string, OrderBook>; trades: Record<string, Trade[]>; connected: boolean }
  // QuoteEntry = { code, price, change, change_pct, volume, ts?, dir: "up"|"down"|null, seq: number }
// lib/format.ts
fmtPrice(v, currency)  fmtKRW(v)  fmtUSD(v)  fmtPct(v)  fmtSignedPct(v)  fmtVolume(v)  fmtKrwCompact(v /*억·조*/)  fmtDate(s)
// lib/utils.ts: cn(...), isKrCode(code), changeColorClass(v): "text-up"|"text-down"|"text-muted"
// components/common: <PriceText value currency colorBy seq dir className/>(플래시 내장), <ChangePct value/>, <Sparkline data color?/>, <EmptyState title hint?/>
// components/ui: Card CardHeader CardTitle CardContent, Button, Input, Badge(variant: default|red|blue|outline), Skeleton, Table류, Tabs(value/onValueChange)/TabsList/TabsTrigger/TabsContent
```

### 디자인 토큰 (globals.css 작성됨)
- 색: `bg`(#0e1011) `card`(#17181c) `border`(#26282c) `muted`(#8b8f97) `fg`(#e4e6eb) `up`(#f04452) `down`(#3182f6) `accent`(#3182f6)
- Tailwind 클래스: `bg-bg bg-card border-border text-fg text-muted text-up text-down`
- 숫자엔 항상 `tnum` 클래스(tabular-nums). 플래시: `flash-up`/`flash-down`(PriceText가 처리).
- 상승=빨강, 하락=파랑. lightweight-charts 캔들 색 반드시 override: up=#f04452, down=#3182f6.
- 한국어 UI. 원화 천단위 콤마(소수 없음), 달러 소수점 2자리, 미국 종목은 원화 환산 병기.

## 7. 품질 기준
- TODO/placeholder/`pass` 스텁 금지 — 전부 동작하는 완성 코드.
- 새 의존성 추가 금지(requirements.txt / package.json에 있는 것만).
- Python: 타입힌트, 모듈 상단 `logger = logging.getLogger(__name__)`.
- TS: `any` 남발 금지, `types/api.ts`의 타입 사용. 클라이언트 컴포넌트는 `"use client"`.
- 작성 후 자기 파일은 `python3 -m py_compile <files>`로 문법 확인(백엔드).
