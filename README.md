# 개인 투자 대시보드

한국(KOSPI/KOSDAQ) + 미국 주식. **펀더멘탈 장기투자 + 이벤트 드리븐(조정 후 회복) 스윙** 두 스타일을 모두 지원하는 1인용 대시보드.

```
[KIS 웹소켓] ─실시간 체결/호가─> [FastAPI :8000] ─WS 릴레이─> [Next.js :3000]
[토스증권 Open API (REST)] ─잔고 폴링─┤
[FDR / pykrx / OpenDART / Finnhub] ─배치 수집─> [SQLite]
```

## 빠른 시작

```bash
# 1) 백엔드
cd backend
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/uvicorn app.main:app --port 8000

# 2) 프론트 (새 터미널)
cd frontend
npm install
npm run dev          # http://localhost:3000

# 또는 한 번에
./scripts/dev.sh
```

첫 부팅 시 백그라운드로 KRX 전종목 + 기본 워치리스트 5년 일봉/펀더멘탈을 시드한다(수 분 소요, 서버는 즉시 응답).

## API 키 (전부 선택 — 없어도 부팅·기본 기능 동작)

`.env.example`을 레포 루트에 `.env`로 복사 후 채운다.

| 키 | 켜지는 기능 | 없을 때 |
|---|---|---|
| (없음) | 한국/미국 일봉, drawdown, 분기재무(yfinance), 워치리스트 | 전부 동작 (FDR/yfinance 무료) |
| `KRX_ID/PW` | 일별 PER/PBR 밴드 차트 (pykrx) | 밴드 차트만 비활성 — data.krx.co.kr 무료 가입 |
| `DART_API_KEY` | 공시 피드 + 악재 태깅, DART 분기 재무 | 공시 빈 패널, 분기 재무는 yfinance 폴백 |
| `FINNHUB_API_KEY` | 어닝/매크로 캘린더, 미국 뉴스, 미국 실시간 시세 | 해당 패널 빈 상태 |
| `KIS_APP_KEY/SECRET` | 한국 실시간 체결·호가(웹소켓), 분봉, KIS 잔고 | 종가 기준 표시, 분봉 비활성 |
| `TOSS_CLIENT_ID/SECRET` | 토스증권 잔고 (1순위) | KIS 잔고 폴백 → 둘 다 없으면 빈 포트폴리오 |

`KIS_ENV=paper|real` 로 모의/실전 도메인 전환.

## 구조

- `backend/app/routers/` — stocks(검색/시세/펀더멘탈/drawdown), market(지수/변동성/워치리스트), events(캘린더/공시/뉴스), portfolio(잔고), realtime(WS 릴레이)
- `backend/app/services/collectors/` — FDR/pykrx/OpenDART/Finnhub 배치 수집 (APScheduler, `scheduler.py`)
- `backend/app/services/kis/` — 토큰/approval 자동갱신, REST(rate limit+백오프), 웹소켓, **41슬롯 구독 매니저**
- `backend/app/services/hub.py` — 프론트 WS 클라이언트 ↔ KIS/Finnhub 업스트림 브리지
- `frontend/src/app/` — `/`(마켓), `/stock/[code]`(종목 상세), `/portfolio`
- 색상 컨벤션: **상승=빨강(#f04452), 하락=파랑(#3182f6)** (한국식, lightweight-charts 기본값 override)

## 테스트

```bash
cd backend && .venv/bin/python -m pytest   # 구독 매니저 / KIS 토큰 / drawdown / 장시간
```

## 메모

- 실시간 등록 우선순위: 종목 상세 > 워치리스트 > 보유종목. 화면 이탈 시 자동 해제.
- pykrx/FDR은 스크래핑 기반 — 실패 시 DB 캐시로 표시(graceful degradation).
- 토스 Open API는 공식 스펙 기준으로 연동: `POST /oauth2/token` → `GET /api/v1/holdings` (X-Tossinvest-Account). `TOSS_ACCOUNT_SEQ` 비우면 `GET /api/v1/accounts`에서 자동 선택. 실패 시 자동으로 KIS 폴백. 시세/주문 API(`/api/v1/prices`, `/api/v1/orders` 등)도 스펙에 있어 추후 확장 가능.
- DB는 SQLite(기본). `DATABASE_URL`로 PostgreSQL 전환 가능(SQLAlchemy 2.0).
