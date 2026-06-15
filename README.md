# Personal Investing Dashboard

A single-user investing cockpit for **KOSPI/KOSDAQ + US equities**, built to support two
very different styles in one screen: **fundamental long-term investing** and
**event-driven (post-drawdown recovery) swing trading**. It fuses real-time quotes,
fundamentals, disclosures, an event calendar, and an AI finance mentor that grounds every
answer in live dashboard data.

> Personal project — designed and built end to end (FastAPI backend + Next.js frontend +
> data pipeline + an AI mentor with its own learning loop). Korean-market domain (KRX/DART/
> Toss), so the UI and code comments are in Korean.

![Market dashboard](docs/assets/market.png)

---

## Highlights at a glance

| | |
|---|---|
| **Real-time** | KIS websocket trades & order book relayed to the browser over a single WS, with a priority-based 41-slot subscription manager |
| **Fundamentals** | PER/PBR bands (pykrx), quarterly financials (DART, with correct 3-month vs cumulative semantics), 5-year drawdown/recovery events |
| **Events** | DART disclosures with bad-news tagging, earnings & macro calendar in KST, D-day chips |
| **AI mentor** | Grounded chat (live data injected as context), cost-optimized model routing, web search, a nightly conversation→profile learning loop, and a self-evaluating prediction journal |
| **Alerts** | Natural-language alert creation ("tell me if Samsung tops 310k") → fires to a browser toast + Telegram |
| **Resilience** | Every external API key is optional; the app boots and serves with zero keys configured |

<table>
  <tr>
    <td width="50%"><img src="docs/assets/stock-detail.png" alt="Stock detail with candle chart, MA/Bollinger overlays, order book"></td>
    <td width="50%"><img src="docs/assets/ai-mentor.png" alt="AI finance mentor chat and learner profile"></td>
  </tr>
  <tr>
    <td width="50%"><img src="docs/assets/fear-gauge.png" alt="Fear gauge and volatility"></td>
    <td width="50%"><img src="docs/assets/drawdown.png" alt="Drawdown / recovery event table"></td>
  </tr>
</table>

---

## Architecture

```
                          ┌────────────────────────────────────────┐
  KIS websocket ──trades/quotes──▶│                            │
  Finnhub ───────US realtime──────▶│   FastAPI  (:8000)         │──WS relay──▶  Next.js (:3000)
                          │   • asyncio lifespan       │              App Router + TS
  FDR / pykrx / OpenDART ─batch───▶│   • APScheduler cron jobs  │              lightweight-charts
  Finnhub / Telegram ────ingest───▶│   • WS hub & subscription  │              zustand · Tailwind
                          │     manager                │
  OpenAI / Anthropic ◀──mentor────▶│   • AI mentor + tools      │
                          └───────────────┬────────────┘
                                          │
                                   SQLite (WAL, Postgres-ready via DATABASE_URL)
```

The backend is the single source of truth: it owns every external credential (none ever
reach the browser), runs the scheduled collectors, bridges realtime upstreams to frontend
websocket clients, and hosts the AI mentor. The frontend is a thin, fast rendering layer.

---

## Engineering highlights

The parts I'd actually want to talk through in an interview:

**Real-time subscription manager (KIS).** KIS caps concurrent websocket registrations, so
a pure function plans the ≤41 active slots by priority — *open stock detail > watchlist >
holdings* — and auto-releases on navigation. A market-hours gate loop reconnects exactly
when the market opens (and stays disconnected off-hours instead of hammering a closed
socket). The dashboard runs **read-only alongside a separate live trading bot** that shares
the same KIS credentials, made safe by KIS's same-token-return policy plus a file-cached
token so the two processes never fight over auth.

**Graceful degradation as a design rule.** Every integration (KIS, Toss, DART, Finnhub,
KRX, OpenAI/Anthropic, Telegram) is independently optional. Missing a key disables exactly
one feature and nothing else; the app boots and serves real data with *zero* keys via free
sources (FinanceDataReader / yfinance). Each collector falls back to its DB cache on a
scrape failure.

**Cost-optimized AI mentor.** A lightweight classifier routes each question: concept/lookup
questions go to a cheap screening model, analysis/discussion/tool-use questions go to the
flagship — roughly a 1/20 cost cut on the easy majority while keeping depth where it
matters. Reasoning effort is tuned down for mentoring. When function-calling and
`reasoning_effort` turned out to be mutually exclusive on the chat-completions path, the
streaming loop was migrated to the **Responses API** (output items, including reasoning,
re-fed across tool rounds). A `web_search` tool lets the model fetch live macro/policy data
it lacks; the prompt makes it prefer already-ingested local news/disclosures first to avoid
paying for redundant searches.

**A learning loop, not just a chatbot.** Every Q&A is logged; a nightly synthesis job
distills it into a **knowledge profile** (per-concept understanding level) and observed
traits (gated at ≥3 pieces of evidence to resist confirmation bias), which are injected into
future prompts so the mentor adapts to what the user already knows. A **prediction journal**
records market/stock calls and auto-evaluates them at maturity — stock calls by price bands,
macro calls by an LLM judge over the period's index/FX/VIX moves and matched news (it must
answer "unclear" when evidence is thin rather than forcing a verdict).

**DART quarterly-financials semantics.** Korean filings report `thstrm_amount` as a 3-month
figure and `thstrm_add_amount` as cumulative; Q4 has to be derived as `annual − Q3
cumulative`. Getting this wrong silently inflates revenue ~4×. The collector encodes the
correct rule and is validated against annual totals.

**Bidirectional Telegram over one client.** A Telethon user session both ingests
breaking-news channels (LLM-screened for ticker mapping, sentiment, importance) *and* serves
the mentor as a chat surface — ask from your phone, get a grounded answer back. Loop
prevention uses a marker + own-message-ID double filter so the bot never answers its own
sends. An optional dedicated BotFather bot upgrades this to a real left/right-bubble chat UI
with streaming edits.

**Event-driven drawdown detection.** Beyond price charts, the backend computes
−10%-correction events and time-to-recovery over 5 years of daily data — the signal the
event-driven swing style actually trades on, which no off-the-shelf tool surfaces for Korean
names.

---

## Tech stack

**Backend** — Python · FastAPI · SQLAlchemy 2.0 (typed `Mapped`) · SQLite (WAL,
Postgres-ready) · APScheduler · asyncio · Telethon · OpenAI/Anthropic SDKs ·
FinanceDataReader / pykrx / OpenDartReader / Finnhub

**Frontend** — Next.js 14 (App Router) · TypeScript · Tailwind CSS · lightweight-charts 4 ·
Recharts · zustand (+persist) · dnd-kit

**Testing** — pytest (subscription planner, KIS auth, drawdown math, market-hours gate,
Telegram loop filter, flash screening)

---

## Project structure

```
backend/app/
  routers/         REST + WS endpoints (stocks, market, events, ai, alerts, briefing, portfolio, realtime)
  services/
    kis/           token/approval auto-refresh, REST (rate-limit + backoff), websocket, 41-slot manager
    collectors/    FDR / pykrx / OpenDART / Finnhub batch jobs
    flash/         Telegram ingestion + LLM screening
    ai/            mentor (routing, tools, streaming), context builder, web search, telegram chat/bot
    alerts/        rule engine + delivery
    hub.py         frontend WS clients ↔ realtime upstreams bridge
  scheduler.py     APScheduler cron registry
frontend/src/
  app/             / (market), /stock/[code], /portfolio, /profile
  components/      charts, cards, calendar, chat dock, briefing modal
  stores/          zustand (layout, chat, alerts)
docs/              SPEC.md, CONTRACT.md
```

---

## Running locally

```bash
# backend
cd backend
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/uvicorn app.main:app --port 8000

# frontend (separate terminal)
cd frontend
npm install
npm run dev            # http://localhost:3000

# or both at once
./scripts/dev.sh
```

On first boot the backend seeds KRX listings + a default watchlist (5y daily prices &
fundamentals) in the background — a few minutes, while the server responds immediately.

### API keys (all optional)

Copy `.env.example` to `.env` and fill what you have. Nothing is required to boot.

| Key | Unlocks | Without it |
|---|---|---|
| *(none)* | KR/US daily prices, drawdown, quarterly financials (yfinance), watchlist | everything works (free sources) |
| `KRX_ID/PW` | daily PER/PBR band charts (pykrx) | bands disabled only — free signup at data.krx.co.kr |
| `DART_API_KEY` | disclosures + bad-news tagging, DART quarterly financials | empty disclosure panel; financials fall back to yfinance |
| `FINNHUB_API_KEY` | earnings/macro calendar, US news, US realtime | those panels empty |
| `KIS_APP_KEY/SECRET` | KR realtime trades/quotes (websocket), minute bars, KIS balance | close-price display; minute bars off |
| `TOSS_CLIENT_ID/SECRET` | Toss Securities balance (primary) | KIS balance fallback → else empty portfolio |
| `OPENAI_API_KEY` *or* `ANTHROPIC_API_KEY` | AI mentor chat, profile synthesis, prediction judging | mentor/profile off; everything else works |
| `TELEGRAM_API_ID/HASH/CHANNELS` | breaking-news flash feed + mentor-over-Telegram | flash panel empty |

`KIS_ENV=paper|real` switches the KIS domain.

### Tests

```bash
cd backend && .venv/bin/python -m pytest
```

---

## Notes

- Color convention is Korean: **up = red (#f04452), down = blue (#3182f6)**, overriding the
  lightweight-charts defaults.
- Realtime registration priority: stock detail > watchlist > holdings; auto-released on
  navigation away.
- SQLite by default; set `DATABASE_URL` to move to PostgreSQL (SQLAlchemy 2.0).
- This is a personal tool shared for portfolio/interview purposes. It is **not** licensed for
  reuse or redistribution, and is provided as-is with no warranty.
