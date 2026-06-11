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

    # 초기 시드는 백그라운드(부팅 블로킹 금지)
    from .services.collectors.listings import seed_if_empty

    seed_task = asyncio.create_task(asyncio.to_thread(seed_if_empty))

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

    yield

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


app = FastAPI(title="invest-dashboard", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.cors_origins.split(",") if o.strip()],
    allow_methods=["*"],
    allow_headers=["*"],
)

from .routers import ai, events, market, portfolio, realtime, stocks  # noqa: E402

app.include_router(stocks.router, prefix="/api")
app.include_router(market.router, prefix="/api")
app.include_router(events.router, prefix="/api")
app.include_router(portfolio.router, prefix="/api")
app.include_router(ai.router, prefix="/api")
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
