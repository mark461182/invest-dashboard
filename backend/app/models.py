from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Float,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base


class Stock(Base):
    """종목 마스터. 지수/환율도 market=INDEX/FX 로 함께 저장한다."""

    __tablename__ = "stocks"

    code: Mapped[str] = mapped_column(String(20), primary_key=True)
    name: Mapped[str] = mapped_column(String(100), index=True)
    market: Mapped[str] = mapped_column(String(10), index=True)  # KOSPI|KOSDAQ|KONEX|US|INDEX|FX
    currency: Mapped[str] = mapped_column(String(5), default="KRW")
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class DailyPrice(Base):
    __tablename__ = "daily_prices"
    __table_args__ = (
        UniqueConstraint("code", "date", name="uq_price_code_date"),
        Index("ix_price_code_date", "code", "date"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(20), index=True)
    date: Mapped[date] = mapped_column(Date, index=True)
    open: Mapped[float | None] = mapped_column(Float, nullable=True)
    high: Mapped[float | None] = mapped_column(Float, nullable=True)
    low: Mapped[float | None] = mapped_column(Float, nullable=True)
    close: Mapped[float] = mapped_column(Float)
    volume: Mapped[float | None] = mapped_column(Float, nullable=True)


class FundamentalDaily(Base):
    """pykrx 일별 PER/PBR/EPS/BPS/배당수익률 (KR 전용)."""

    __tablename__ = "fundamentals_daily"
    __table_args__ = (
        UniqueConstraint("code", "date", name="uq_fund_code_date"),
        Index("ix_fund_code_date", "code", "date"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(20), index=True)
    date: Mapped[date] = mapped_column(Date, index=True)
    per: Mapped[float | None] = mapped_column(Float, nullable=True)
    pbr: Mapped[float | None] = mapped_column(Float, nullable=True)
    eps: Mapped[float | None] = mapped_column(Float, nullable=True)
    bps: Mapped[float | None] = mapped_column(Float, nullable=True)
    div_yield: Mapped[float | None] = mapped_column(Float, nullable=True)


class QuarterlyFinancial(Base):
    __tablename__ = "quarterly_financials"
    __table_args__ = (UniqueConstraint("code", "period", name="uq_qf_code_period"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(20), index=True)
    period: Mapped[str] = mapped_column(String(10))  # "2024Q3"
    revenue: Mapped[float | None] = mapped_column(Float, nullable=True)
    operating_income: Mapped[float | None] = mapped_column(Float, nullable=True)
    net_income: Mapped[float | None] = mapped_column(Float, nullable=True)
    roe: Mapped[float | None] = mapped_column(Float, nullable=True)
    op_margin: Mapped[float | None] = mapped_column(Float, nullable=True)


class Disclosure(Base):
    __tablename__ = "disclosures"

    rcept_no: Mapped[str] = mapped_column(String(20), primary_key=True)
    code: Mapped[str | None] = mapped_column(String(20), index=True, nullable=True)
    corp_name: Mapped[str] = mapped_column(String(100))
    title: Mapped[str] = mapped_column(Text)
    rcept_dt: Mapped[str] = mapped_column(String(10), index=True)  # YYYY-MM-DD
    url: Mapped[str] = mapped_column(Text)
    is_bad: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    tags: Mapped[str] = mapped_column(Text, default="[]")  # JSON 배열 문자열


class WatchlistItem(Base):
    __tablename__ = "watchlist"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(20), unique=True)
    rank: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class DashboardState(Base):
    """대시보드 전역 상태 KV (마지막 접속 시각 등)."""

    __tablename__ = "dashboard_state"

    key: Mapped[str] = mapped_column(String(50), primary_key=True)
    value: Mapped[str] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class Prediction(Base):
    """사용자의 시장/종목 예측 기록 — 사후평가로 적중 여부 추적 (확증편향 방지 루프)."""

    __tablename__ = "predictions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str | None] = mapped_column(String(20), index=True, nullable=True)  # 종목 예측이면 코드
    subject: Mapped[str] = mapped_column(String(100))  # "삼성전자" 또는 "미국 금리" 등
    statement: Mapped[str] = mapped_column(Text)  # 예측 원문
    direction: Mapped[str] = mapped_column(String(10))  # up | down | neutral
    basis_price: Mapped[float | None] = mapped_column(Float, nullable=True)  # 기록 시점 가격
    horizon_days: Mapped[int] = mapped_column(Integer, default=30)
    due_date: Mapped[date] = mapped_column(Date, index=True)
    status: Mapped[str] = mapped_column(String(10), default="pending", index=True)  # pending|correct|wrong|unclear
    eval_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    evaluated_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class Alert(Base):
    """가격/조건 알림 — AI 멘토 도구 또는 API로 생성, 충족 시 토스트+텔레그램."""

    __tablename__ = "alerts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str | None] = mapped_column(String(20), index=True, nullable=True)  # bad_disclosure는 None=워치리스트 전체
    name: Mapped[str] = mapped_column(String(100), default="")  # 종목명 (표시용)
    rule: Mapped[str] = mapped_column(String(30))  # price_above|price_below|change_pct_above|change_pct_below|drawdown_below|bad_disclosure
    threshold: Mapped[float | None] = mapped_column(Float, nullable=True)
    memo: Mapped[str] = mapped_column(Text, default="")  # 원래 자연어 요청
    repeating: Mapped[bool] = mapped_column(Boolean, default=False)  # False=1회 발동 후 비활성
    active: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    triggered_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class NewsFlash(Base):
    """속보 (텔레그램 등 소스 어댑터 공통). 뉴스 보도 전재 — 공시성 확정은 DART 우선."""

    __tablename__ = "news_flashes"
    __table_args__ = (UniqueConstraint("source", "channel", "msg_id", name="uq_flash_src_ch_msg"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source: Mapped[str] = mapped_column(String(20), default="telegram")  # telegram | rss | ...
    channel: Mapped[str] = mapped_column(String(100), index=True)
    msg_id: Mapped[str] = mapped_column(String(50))
    ts: Mapped[datetime] = mapped_column(DateTime, index=True)  # 메시지 발생 시각(UTC)
    text: Mapped[str] = mapped_column(Text)
    # 스크리닝 결과 (LLM)
    screened: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    codes: Mapped[str] = mapped_column(Text, default="[]")  # 관련 종목코드 JSON 배열
    sentiment: Mapped[str | None] = mapped_column(String(10), nullable=True)  # 악재|호재|중립
    importance: Mapped[float | None] = mapped_column(Float, nullable=True)  # 0~1
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class AiMessage(Base):
    """AI 멘토와의 Q&A 로그 — 야간 프로필 합성의 원천 데이터."""

    __tablename__ = "ai_messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    role: Mapped[str] = mapped_column(String(10))  # user | assistant
    content: Mapped[str] = mapped_column(Text)
    code: Mapped[str | None] = mapped_column(String(20), index=True, nullable=True)  # 보던 종목
    page: Mapped[str | None] = mapped_column(String(100), nullable=True)
    profiled: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)


class KnowledgeNote(Base):
    """금융 개념별 사용자의 이해 수준 — 프로필 합성이 갱신."""

    __tablename__ = "knowledge_notes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    concept: Mapped[str] = mapped_column(String(100), unique=True)
    summary: Mapped[str] = mapped_column(Text)  # 사용자가 어디까지 이해했는지
    level: Mapped[str] = mapped_column(String(10))  # 입문|감잡음|이해|설명가능
    evidence_count: Mapped[int] = mapped_column(Integer, default=1)
    first_seen: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    last_seen: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class ProfileTrait(Base):
    """투자/학습 경향 — 근거 3회 이상일 때만 합성이 생성 (확증편향 방지)."""

    __tablename__ = "profile_traits"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    trait: Mapped[str] = mapped_column(Text, unique=True)
    basis: Mapped[str] = mapped_column(Text)  # 근거 요약
    evidence_count: Mapped[int] = mapped_column(Integer, default=0)
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
