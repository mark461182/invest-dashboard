import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from .config import settings
from .database import engine, init_db
from .scheduler import start_scheduler, stop_scheduler
from .services.hub import hub

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()

    # 알림 엔진에 메인 루프 등록 (스케줄러 스레드 → async 알림 전달용)
    from .services.alerts.engine import set_loop

    set_loop(asyncio.get_running_loop())

    # 초기 시드는 백그라운드(부팅 블로킹 금지)
    from .services.collectors.listings import seed_if_empty

    seed_task = asyncio.create_task(asyncio.to_thread(seed_if_empty))

    def _catch_up() -> None:
        """컴퓨터가 꺼져 있던 공백 메우기 — 스케줄러는 꺼진 시간의 잡을 안 돌리므로
        부팅 시 일봉이 뒤처졌으면 즉시 수집하고, 최근 공시도 당겨온다."""
        try:
            from datetime import date

            from sqlalchemy import func, select

            from .database import SessionLocal
            from .models import DailyPrice

            with SessionLocal() as db:
                last = db.execute(
                    select(func.max(DailyPrice.date)).where(DailyPrice.code == "KS11")
                ).scalar()
            if last is None:
                return  # 첫 부팅 — seed_if_empty가 처리
            if (date.today() - last).days >= 1:
                from .services.collectors.prices import collect_daily_prices

                logger.info("부팅 캐치업: 일봉 최신화 (마지막 %s)", last)
                collect_daily_prices()
            from .services.collectors.disclosures import collect_disclosures

            collect_disclosures(days=3)
        except Exception:
            logger.exception("부팅 캐치업 실패 (계속)")

    catch_up_task = asyncio.create_task(asyncio.to_thread(_catch_up))

    start_scheduler()

    upstreams = []
    if settings.has_kis:
        try:
            from .services.kis.subscriptions import KISRealtime

            kis_rt = KISRealtime(hub)
            hub.attach_upstream(kis_rt)
            await kis_rt.start()
            upstreams.append(kis_rt)
            logger.info("KIS realtime upstream started (%s)", settings.kis_env)
        except Exception:
            logger.exception("KIS realtime start failed — 실시간 없이 계속")
    if settings.has_finnhub:
        try:
            from .services.finnhub_ws import FinnhubRealtime

            fh_rt = FinnhubRealtime(hub)
            hub.attach_upstream(fh_rt)
            await fh_rt.start()
            upstreams.append(fh_rt)
            logger.info("Finnhub realtime upstream started")
        except Exception:
            logger.exception("Finnhub realtime start failed — 계속")

    # 텔레그램 속보 리스너 (키/채널/세션 없으면 내부에서 스킵)
    from .services.flash.telegram_listener import listener as flash_listener

    try:
        await flash_listener.start()
    except Exception:
        logger.exception("텔레그램 리스너 시작 실패 — 계속")

    # 전용 멘토 봇 (TELEGRAM_BOT_TOKEN 있으면 활성)
    from .services.ai.telegram_bot import bot as mentor_bot

    try:
        await mentor_bot.start()
    except Exception:
        logger.exception("멘토 봇 시작 실패 — 계속")

    yield

    try:
        await mentor_bot.stop()
    except Exception:
        pass
    try:
        await flash_listener.stop()
    except Exception:
        pass

    for upstream in upstreams:
        try:
            await upstream.stop()
        except Exception:
            pass
    stop_scheduler()
    seed_task.cancel()
    catch_up_task.cancel()


app = FastAPI(title="invest-dashboard", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.cors_origins.split(",") if o.strip()],
    allow_methods=["*"],
    allow_headers=["*"],
)

from .routers import ai, alerts, briefing, events, market, portfolio, realtime, stocks  # noqa: E402

app.include_router(stocks.router, prefix="/api")
app.include_router(market.router, prefix="/api")
app.include_router(events.router, prefix="/api")
app.include_router(portfolio.router, prefix="/api")
app.include_router(ai.router, prefix="/api")
app.include_router(alerts.router, prefix="/api")
app.include_router(briefing.router, prefix="/api")
app.include_router(realtime.router)


@app.get("/api/health")
def health():
    db_ok = True
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception:
        db_ok = False
    return {
        "status": "ok",
        "db": db_ok,
        "kis": settings.has_kis,
        "toss": settings.has_toss,
        "dart": settings.has_dart,
        "finnhub": settings.has_finnhub,
    }
