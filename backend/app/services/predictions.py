"""예측 기록·사후평가 — 위키 구상의 '판단→결과→사후평가' 루프.

- 기록: AI 멘토 도구(record_prediction) 또는 API
- 자동 평가: 종목 예측은 due_date 도래 시 가격 비교 (매일 16:00 잡)
  up: +1% 이상 적중 / -1% 이하 실패 / 그 사이 unclear
  neutral: ±3% 이내 적중
- 경제/매크로 예측(코드 없음)은 만기 시 LLM이 시장 데이터·속보를 근거로 자동 판정,
  근거 부족하면 unclear로 남겨 /profile에서 수동 판정 가능
"""

import logging
from datetime import date, datetime, timedelta
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy import select

from ..config import settings
from ..database import SessionLocal
from ..models import DailyPrice, NewsFlash, Prediction, Stock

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


def delete_prediction(pred_id: int) -> bool:
    with SessionLocal() as db:
        p = db.get(Prediction, pred_id)
        if p is None:
            return False
        db.delete(p)
        db.commit()
    logger.info("예측 삭제 #%d", pred_id)
    return True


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


class MacroVerdict(BaseModel):
    status: Literal["correct", "wrong", "unclear"]
    note: str = Field(description="판정 근거 1~2문장. 한국어")


def _macro_context(p: Prediction) -> str:
    """매크로 예측 판정용 컨텍스트 — 예측 기간의 시장 변화 + 관련 속보."""
    lines: list[str] = []
    start = p.created_at.date()
    end = min(p.due_date, date.today())
    with SessionLocal() as db:
        # 기간 중 주요 지표 변화
        for code, name in [("KS11", "KOSPI"), ("US500", "S&P500"), ("USDKRW", "원/달러"), ("VIX", "VIX")]:
            rows = db.execute(
                select(DailyPrice.date, DailyPrice.close)
                .where(DailyPrice.code == code, DailyPrice.date >= start, DailyPrice.date <= end)
                .order_by(DailyPrice.date.asc())
            ).all()
            if len(rows) >= 2 and rows[0][1]:
                chg = (rows[-1][1] / rows[0][1] - 1) * 100
                lines.append(f"{name}: {rows[0][1]:,.1f} → {rows[-1][1]:,.1f} ({chg:+.1f}%)")
        # 주제 키워드가 포함된 속보 (미검증 라벨)
        keywords = [w for w in p.subject.split() if len(w) >= 2][:3]
        if keywords:
            flashes = (
                db.execute(
                    select(NewsFlash)
                    .where(NewsFlash.ts >= datetime.combine(start, datetime.min.time()))
                    .order_by(NewsFlash.ts.desc())
                    .limit(200)
                )
                .scalars()
                .all()
            )
            hits = [f for f in flashes if any(k in f.text for k in keywords)][:8]
            for f in hits:
                lines.append(f"속보(미검증) {f.ts.strftime('%m-%d')}: {f.summary or f.text[:60]}")
    return "\n".join(lines) if lines else "(참고 데이터 없음)"


def _llm_judge(p: Prediction, context: str) -> MacroVerdict | None:
    prompt = (
        "사용자의 매크로/경제 예측이 만기됐다. 아래 참고 데이터만 근거로 판정하라.\n"
        "확실한 근거가 없으면 반드시 unclear로 답하라 — 억지 판정 금지.\n\n"
        f"[예측] {p.subject} / 방향: {p.direction} / 기간: {p.created_at.date()} ~ {p.due_date}\n"
        f"[원문] {p.statement}\n\n[참고 데이터]\n{context}"
    )
    try:
        if settings.ai_backend == "openai":
            from openai import OpenAI

            completion = OpenAI(api_key=settings.openai_api_key).beta.chat.completions.parse(
                model=settings.openai_screening_model,
                messages=[{"role": "user", "content": prompt}],
                response_format=MacroVerdict,
            )
            return completion.choices[0].message.parsed
        from anthropic import Anthropic

        response = Anthropic(api_key=settings.anthropic_api_key).messages.parse(
            model=settings.anthropic_screening_model,
            max_tokens=2000,
            messages=[{"role": "user", "content": prompt}],
            output_format=MacroVerdict,
        )
        return response.parsed_output
    except Exception:
        logger.exception("매크로 예측 LLM 판정 실패 #%d", p.id)
        return None


def evaluate_macro_predictions() -> int:
    """기한 도래한 매크로 예측을 LLM으로 자동 판정. 근거 부족하면 unclear (수동 가능)."""
    if not settings.has_ai:
        return 0
    evaluated = 0
    today = date.today()
    with SessionLocal() as db:
        rows = (
            db.execute(
                select(Prediction).where(
                    Prediction.status == "pending",
                    Prediction.due_date <= today,
                    Prediction.code.is_(None),
                )
            )
            .scalars()
            .all()
        )
        ids = [p.id for p in rows]
    for pid in ids:
        with SessionLocal() as db:
            p = db.get(Prediction, pid)
            if p is None:
                continue
            verdict = _llm_judge(p, _macro_context(p))
            if verdict is None:
                continue
            p.status = verdict.status
            p.eval_note = f"자동판정(AI): {verdict.note}"
            p.evaluated_at = datetime.utcnow()
            db.commit()
            evaluated += 1
    if evaluated:
        logger.info("매크로 예측 자동판정: %d건", evaluated)
    return evaluated


def evaluate_due_predictions() -> int:
    """기한 도래 예측 자동 판정 (스케줄러 매일 16:00) — 종목(가격) + 매크로(LLM)."""
    return _evaluate_stock_predictions() + evaluate_macro_predictions()


def _evaluate_stock_predictions() -> int:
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
