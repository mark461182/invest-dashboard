"""예측 기록·사후평가 — 위키 구상의 '판단→결과→사후평가' 루프.

- 기록: AI 멘토 도구(record_prediction) 또는 API
- 자동 평가: 종목 예측은 due_date 도래 시 가격 비교 (매일 16:00 잡)
  up: +1% 이상 적중 / -1% 이하 실패 / 그 사이 unclear
  neutral: ±3% 이내 적중
- 경제/매크로 예측(코드 없음)은 자동 판정 불가 → /profile에서 수동 판정
"""

import logging
from datetime import date, datetime, timedelta

from sqlalchemy import select

from ..database import SessionLocal
from ..models import DailyPrice, Prediction, Stock
from ..utils import is_kr_code

logger = logging.getLogger(__name__)

VALID_DIRECTIONS = {"up": "상승", "down": "하락", "neutral": "보합"}


def _latest_close(db, code: str) -> float | None:
    row = (
        db.execute(
            select(DailyPrice.close).where(DailyPrice.code == code).order_by(DailyPrice.date.desc()).limit(1)
        ).first()
    )
    return float(row[0]) if row else None


def record_prediction(
    subject_or_code: str,
    direction: str,
    statement: str,
    horizon_days: int = 30,
) -> dict:
    """예측 기록. 종목이면 기준가를 자동 저장."""
    if direction not in VALID_DIRECTIONS:
        return {"error": f"direction은 {sorted(VALID_DIRECTIONS)} 중 하나"}
    horizon_days = max(1, min(int(horizon_days), 365))

    code: str | None = None
    subject = subject_or_code.strip()
    basis_price: float | None = None
    with SessionLocal() as db:
        # 종목 해석 시도 (코드/티커/이름) — 실패하면 매크로 예측으로 취급
        q = subject
        stock = None
        if q.isdigit():
            stock = db.get(Stock, q.zfill(6))
        else:
            stock = db.get(Stock, q.upper())
            if stock is None:
                stock = (
                    db.execute(
                        select(Stock)
                        .where(Stock.name.ilike(f"%{q}%"), Stock.market.notin_(("INDEX", "FX")))
                        .limit(1)
                    )
                    .scalars()
                    .first()
                )
        if stock is not None:
            code = stock.code
            subject = stock.name
            basis_price = _latest_close(db, code)

        pred = Prediction(
            code=code,
            subject=subject,
            statement=statement.strip() or subject,
            direction=direction,
            basis_price=basis_price,
            horizon_days=horizon_days,
            due_date=date.today() + timedelta(days=horizon_days),
        )
        db.add(pred)
        db.commit()
        db.refresh(pred)

    logger.info("예측 기록 #%d: %s %s (%d일)", pred.id, subject, direction, horizon_days)
    return {
        "id": pred.id,
        "subject": subject,
        "code": code,
        "direction": direction,
        "direction_ko": VALID_DIRECTIONS[direction],
        "basis_price": basis_price,
        "due_date": pred.due_date.isoformat(),
        "auto_eval": code is not None,
    }


def _to_dict(p: Prediction) -> dict:
    return {
        "id": p.id,
        "code": p.code,
        "subject": p.subject,
        "statement": p.statement,
        "direction": p.direction,
        "direction_ko": VALID_DIRECTIONS.get(p.direction, p.direction),
        "basis_price": p.basis_price,
        "horizon_days": p.horizon_days,
        "due_date": p.due_date.isoformat(),
        "status": p.status,
        "eval_note": p.eval_note,
        "evaluated_at": p.evaluated_at.isoformat(timespec="seconds") if p.evaluated_at else None,
        "created_at": p.created_at.isoformat(timespec="seconds"),
    }


def list_predictions(limit: int = 50) -> dict:
    with SessionLocal() as db:
        rows = (
            db.execute(select(Prediction).order_by(Prediction.created_at.desc()).limit(limit))
            .scalars()
            .all()
        )
        items = [_to_dict(p) for p in rows]
    evaluated = [p for p in items if p["status"] in ("correct", "wrong")]
    correct = sum(1 for p in evaluated if p["status"] == "correct")
    return {
        "items": items,
        "stats": {
            "total": len(items),
            "pending": sum(1 for p in items if p["status"] == "pending"),
            "correct": correct,
            "wrong": len(evaluated) - correct,
            "hit_rate": round(correct / len(evaluated) * 100, 1) if evaluated else None,
        },
    }


def set_status(pred_id: int, status: str, note: str = "") -> dict | None:
    """수동 판정 (매크로 예측용)."""
    if status not in ("correct", "wrong", "unclear", "pending"):
        return None
    with SessionLocal() as db:
        p = db.get(Prediction, pred_id)
        if p is None:
            return None
        p.status = status
        p.eval_note = note or p.eval_note
        p.evaluated_at = datetime.utcnow() if status != "pending" else None
        db.commit()
        return _to_dict(p)


def evaluate_due_predictions() -> int:
    """기한 도래한 종목 예측 자동 판정 (스케줄러 매일 16:00)."""
    evaluated = 0
    today = date.today()
    with SessionLocal() as db:
        rows = (
            db.execute(
                select(Prediction).where(
                    Prediction.status == "pending",
                    Prediction.due_date <= today,
                    Prediction.code.isnot(None),
                )
            )
            .scalars()
            .all()
        )
        for p in rows:
            try:
                if p.basis_price is None or p.basis_price <= 0:
                    continue
                current = _latest_close(db, p.code)
                if current is None:
                    continue
                change = (current / p.basis_price - 1) * 100
                if p.direction == "up":
                    status = "correct" if change >= 1 else ("wrong" if change <= -1 else "unclear")
                elif p.direction == "down":
                    status = "correct" if change <= -1 else ("wrong" if change >= 1 else "unclear")
                else:  # neutral
                    status = "correct" if abs(change) <= 3 else "wrong"
                p.status = status
                p.evaluated_at = datetime.utcnow()
                p.eval_note = (
                    f"기준가 {p.basis_price:,.0f} → 만기 시점 {current:,.0f} ({change:+.1f}%)"
                )
                evaluated += 1
            except Exception:
                logger.exception("예측 자동평가 실패 #%d", p.id)
        db.commit()
    if evaluated:
        logger.info("예측 자동평가: %d건 판정", evaluated)
    return evaluated
