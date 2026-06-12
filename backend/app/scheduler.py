"""APScheduler 배치 수집 등록. 잡 본체는 collectors에 있고 여기선 스케줄만 건다."""

import logging

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

logger = logging.getLogger(__name__)

_scheduler: BackgroundScheduler | None = None


def _safe(fn_path: str):
    """collectors를 lazy import해서 실행. 어떤 예외도 스케줄러를 죽이지 않게."""

    def runner():
        try:
            module_name, fn_name = fn_path.rsplit(".", 1)
            import importlib

            module = importlib.import_module(module_name)
            fn = getattr(module, fn_name)
            result = fn()
            logger.info("job %s done: %s", fn_path, result)
        except Exception:
            logger.exception("job %s failed", fn_path)

    return runner


def start_scheduler() -> None:
    global _scheduler
    if _scheduler is not None:
        return
    sched = BackgroundScheduler(timezone="Asia/Seoul")

    # KRX 마감 후 일봉/펀더멘탈
    sched.add_job(
        _safe("app.services.collectors.prices.collect_daily_prices"),
        CronTrigger(day_of_week="mon-fri", hour=15, minute=45),
        id="kr_daily_prices",
    )
    sched.add_job(
        _safe("app.services.collectors.fundamentals.collect_fundamentals_daily"),
        CronTrigger(day_of_week="mon-fri", hour=16, minute=10),
        id="kr_fundamentals_daily",
    )
    # 미국장 마감 후(KST 아침) 일봉 갱신
    sched.add_job(
        _safe("app.services.collectors.prices.collect_daily_prices"),
        CronTrigger(day_of_week="tue-sat", hour=7, minute=10),
        id="us_daily_prices",
    )
    # 공시: 평일 07~19시 10분 간격
    sched.add_job(
        _safe("app.services.collectors.disclosures.collect_disclosures"),
        CronTrigger(day_of_week="mon-fri", hour="7-19", minute="*/10"),
        id="disclosures",
    )
    # 분기 재무: 매일 새벽 1회
    sched.add_job(
        _safe("app.services.collectors.fundamentals.collect_quarterly_financials"),
        CronTrigger(hour=5, minute=30),
        id="quarterly_financials",
    )
    # 종목 마스터: 일요일
    sched.add_job(
        _safe("app.services.collectors.listings.collect_listings"),
        CronTrigger(day_of_week="sun", hour=9, minute=0),
        id="listings",
    )
    # AI 학습자 프로필 야간 합성 (키 없거나 새 Q&A 부족하면 내부에서 스킵)
    sched.add_job(
        _safe("app.services.ai.profile.synthesize_profile_job"),
        CronTrigger(hour=4, minute=30),
        id="ai_profile_synthesis",
    )
    # 알림 주기 점검 (10분) — 실시간 키 없을 때 폴백 + drawdown/공시 룰
    sched.add_job(
        _safe("app.services.alerts.engine.periodic_check"),
        CronTrigger(minute="*/10"),
        id="alerts_periodic",
    )
    # 예측 자동 판정 — 일봉 수집(15:45) 직후
    sched.add_job(
        _safe("app.services.predictions.evaluate_due_predictions"),
        CronTrigger(day_of_week="mon-fri", hour=16, minute=0),
        id="predictions_eval",
    )

    sched.start()
    _scheduler = sched
    logger.info("scheduler started with %d jobs", len(sched.get_jobs()))


def stop_scheduler() -> None:
    global _scheduler
    if _scheduler is not None:
        _scheduler.shutdown(wait=False)
        _scheduler = None
