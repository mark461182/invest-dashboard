# 개인 투자 대시보드 — 프로젝트 스펙 (원본)

## 프로젝트 개요
개인용(1인) 주식 투자 대시보드. 한국(KOSPI/KOSDAQ) + 미국 주식 커버.
투자 스타일: 기업 펀더멘탈 기반 장기투자가 주력, 이벤트(악재·조정)로 인한 일시 하락 후 회복 타이밍을 노리는 스윙/단타가 보조. 대시보드는 이 두 가지를 모두 지원해야 한다.
로컬 실행 우선. 추후 셀프호스팅 가능하게.

## 기술 스택

**Backend** (`backend/`)
- Python 3.11+, FastAPI, uvicorn
- SQLAlchemy + SQLite (추후 PostgreSQL 전환 가능한 구조로)
- APScheduler — 배치 데이터 수집
- websockets — KIS 실시간 웹소켓 클라이언트
- 데이터 라이브러리: FinanceDataReader, pykrx, OpenDartReader, finnhub-python, yfinance(백업용)

**Frontend** (`frontend/`)
- Next.js 14+ (App Router) + TypeScript
- Tailwind CSS + shadcn/ui
- lightweight-charts (TradingView) — 캔들/실시간 차트
- Recharts — 재무·밴드·drawdown 차트
- zustand — 전역 상태 (실시간 시세 스토어)

## 아키텍처

```
[KIS 웹소켓] ─실시간 체결/호가─> [FastAPI] ─WS 릴레이─> [Next.js]
[토스증권 Open API (REST)] ─잔고/주문/보조시세 폴링─┤
[FDR / pykrx / OpenDART / Finnhub] ─배치 수집─> [SQLite]
```

### 핵심 구조 원칙
1. **실시간 시세는 전부 KIS 웹소켓.** 토스증권 Open API는 REST만 지원(웹소켓 없음) → 잔고·주문·보조 시세 폴링(최대 1초 간격) 용도로만 사용.
2. KIS 웹소켓은 **세션당 실시간 등록 41건 제한** → 구독 매니저 필수. 우선순위: 현재 보고 있는 종목 상세 > 워치리스트 상단 > 보유종목. 화면 이탈 시 등록 해제.
3. 프론트는 외부 API를 직접 호출하지 않는다. 모든 데이터는 백엔드 경유. **API 키는 백엔드 .env에만 존재.**
4. KIS access_token / approval_key 만료 자동 갱신 로직. 모의투자/실전 도메인은 env로 전환 (`KIS_ENV=paper|real`).
5. 토스 API 인증: OAuth 2.0 Client Credentials Grant (`POST /oauth2/token`), 계좌 관련 호출 시 `X-Tossinvest-Account` 헤더 필요. 공식 문서: developers.tossinvest.com

## 디자인 시스템
- **다크 테마 기본.** 토스증권 WTS 톤: 미니멀, 충분한 여백, 저채도 배경(#0e1011 ~ #17181c 계열), 카드형 패널, 얇은 보더
- 레이아웃: Koyfin 스타일 위젯 그리드. **고정 레이아웃** — react-grid-layout 등 드래그 위젯 시스템 도입 금지
- **색상 컨벤션은 한국식: 상승=빨강(#f04452), 하락=파랑(#3182f6).** lightweight-charts 기본값(초록 상승/빨강 하락)을 반드시 override할 것
- 모든 숫자 표기에 `font-variant-numeric: tabular-nums` — 실시간 갱신 시 레이아웃 흔들림 방지
- 가격 갱신 시 셀 플래시 애니메이션: 상승 시 빨강, 하락 시 파랑 배경 fade-out ~300ms
- UI 언어는 한국어. 원화는 천단위 콤마, 달러는 소수점 2자리. 미국 종목은 원화 환산 병기

## 화면 스펙

### 1. 마켓 대시보드 `/`
- 지수 카드 행: KOSPI, KOSDAQ, S&P500, NASDAQ, USD/KRW — 현재가, 등락률, 스파크라인
- 변동성 카드: VIX, V-KOSPI — 현재 수치 + 최근 3개월 미니 라인차트 (공포 구간 = 매수 후보 스크리닝 신호)
- 워치리스트 테이블: 종목명, 현재가(실시간), 등락률, 거래량. KIS 웹소켓 구독. 행 클릭 → 종목 상세 이동. 종목 추가/삭제 가능
- 이벤트 캘린더: 이번 주 어닝 발표(워치리스트·보유종목 대상), FOMC·CPI 등 매크로 일정 (Finnhub earnings/economic calendar)
- 공시 피드: OpenDART 최신 주요사항보고. 유상증자·전환사채·소송·영업정지 등 악재 키워드는 빨강 태그로 하이라이트
- 뉴스 피드: 워치리스트 종목 관련 뉴스 (Finnhub company news)

### 2. 종목 상세 `/stock/[code]`
- 헤더: 종목명, 현재가(실시간), 등락, 52주 고저 밴드 내 현재 위치 표시
- 메인 캔들차트 (lightweight-charts): 분/일/주/월봉 전환, 거래량 서브차트, 장중 실시간 갱신(현재 봉 업데이트)
- 우측 패널: 호가창(매수/매도 10단계) + 실시간 체결 리스트 — KIS 웹소켓
- 하단 탭 4개:
  - **펀더멘탈**: PER/PBR 밴드 차트(5년 히스토리 + 현재 위치), 분기 매출/영업이익/순이익 추이 바차트, ROE·영업이익률 라인
  - **Drawdown**: 전고점 대비 낙폭 차트 + 과거 -10% 이상 낙폭 이벤트별 회복 소요일 테이블 ← 이벤트 드리븐 진입 판단의 핵심 뷰
  - **공시**: OpenDART 해당 종목 공시 목록 (최신순)
  - **뉴스**: 종목 뉴스
- 미국 종목도 동일 라우트 처리. 데이터 소스만 분기: KR → KIS/pykrx/OpenDART, US → Finnhub/yfinance

### 3. 포트폴리오 `/portfolio`
- 잔고: 토스 Open API 우선, 실패 시 KIS 잔고 fallback
- 보유종목 테이블: 수량, 평단가, 현재가(실시간), 평가손익, 수익률
- 미국주식은 USD/KRW 실시간 환율로 원화 환산 병기
- 시장별/종목별 비중 도넛 차트, 총 평가액·총 손익 요약 카드

## 주의사항
- 과한 추상화 금지. 동작하는 MVP 우선. 테스트는 핵심 로직(구독 매니저, 토큰 갱신, drawdown 계산)에만 작성
- KIS API rate limit(초당 호출 제한) 준수 — 재시도 + 지수 백오프
- pykrx/FDR은 스크래핑 기반이라 깨질 수 있음 → 실패 시 캐시된 데이터 표시하는 graceful degradation
- 장 운영시간 처리: 장중에만 웹소켓 연결 유지, 장외에는 종가 기준 표시. KRX와 미국장 시간대 모두 고려
- 토스 API 폴링은 1초 간격 한도 내에서만, 보조 용도로 제한
- 커밋은 Phase 단위로 의미 있게 분리
