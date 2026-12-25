"""Local SQLAlchemy schema and database initialization for GOVINDA."""

import os
from datetime import date, datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    JSON,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    URL,
    create_engine,
    func,
)
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.current_timestamp()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.current_timestamp(),
        onupdate=func.current_timestamp(),
    )


class Deal(TimestampMixin, Base):
    __tablename__ = "deals"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    deal_date: Mapped[Optional[date]] = mapped_column(Date)
    stock_number: Mapped[Optional[str]] = mapped_column(String(64))
    customer_id: Mapped[Optional[str]] = mapped_column(String(64))
    year: Mapped[Optional[int]] = mapped_column(Integer)
    make: Mapped[Optional[str]] = mapped_column(String(100))
    model: Mapped[Optional[str]] = mapped_column(String(100))
    trim: Mapped[Optional[str]] = mapped_column(String(100))
    sale_price: Mapped[Optional[Decimal]] = mapped_column(Numeric(12, 2))
    cost: Mapped[Optional[Decimal]] = mapped_column(Numeric(12, 2))
    pack: Mapped[Optional[Decimal]] = mapped_column(Numeric(12, 2))
    holdback: Mapped[Optional[Decimal]] = mapped_column(Numeric(12, 2))
    trade_allowance: Mapped[Optional[Decimal]] = mapped_column(Numeric(12, 2))
    trade_acv: Mapped[Optional[Decimal]] = mapped_column(Numeric(12, 2))
    front_gross: Mapped[Optional[Decimal]] = mapped_column(Numeric(12, 2))
    back_gross: Mapped[Optional[Decimal]] = mapped_column(Numeric(12, 2))
    total_gross: Mapped[Optional[Decimal]] = mapped_column(Numeric(12, 2))
    deal_type: Mapped[Optional[str]] = mapped_column(String(100))
    notes: Mapped[Optional[str]] = mapped_column(Text)


class PendingDeal(Base):
    __tablename__ = "pending_deals"
    __table_args__ = (
        CheckConstraint(
            "stage IN ('pending','ordered','financing','delivered','canceled')",
            name="ck_pending_deal_stage",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    stock_no: Mapped[Optional[str]] = mapped_column(Text)
    vin: Mapped[Optional[str]] = mapped_column(Text)
    model: Mapped[Optional[str]] = mapped_column(Text)
    stage: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        info={"check": "stage IN ('pending','ordered','financing','delivered','canceled')"},
    )
    expected_date: Mapped[Optional[str]] = mapped_column(Text)
    note: Mapped[Optional[str]] = mapped_column(Text)
    archived: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[str] = mapped_column(Text, server_default=func.current_timestamp())


class Note(Base):
    __tablename__ = "notes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    note_date: Mapped[Optional[str]] = mapped_column(Text)
    title: Mapped[Optional[str]] = mapped_column(Text)
    body: Mapped[Optional[str]] = mapped_column(Text)
    category: Mapped[str] = mapped_column(Text, nullable=False, default="general")
    pinned: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    archived: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[str] = mapped_column(Text, server_default=func.current_timestamp())
    updated_at: Mapped[Optional[str]] = mapped_column(Text)


class WorkSchedule(Base):
    __tablename__ = "work_schedule"
    __table_args__ = (
        CheckConstraint("weekday BETWEEN 0 AND 6", name="ck_work_schedule_weekday"),
    )

    weekday: Mapped[int] = mapped_column(Integer, primary_key=True)
    start_time: Mapped[Optional[str]] = mapped_column(Text)
    end_time: Mapped[Optional[str]] = mapped_column(Text)
    is_off: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    alternate_rule: Mapped[str] = mapped_column(Text, nullable=False, default="none")


class ScheduleOverride(Base):
    __tablename__ = "schedule_overrides"

    date: Mapped[str] = mapped_column(Text, primary_key=True)
    start_time: Mapped[Optional[str]] = mapped_column(Text)
    end_time: Mapped[Optional[str]] = mapped_column(Text)
    is_off: Mapped[int] = mapped_column(Integer, nullable=False)
    reason: Mapped[Optional[str]] = mapped_column(Text)


class CommissionReconciliation(Base):
    __tablename__ = "commission_reconciliations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    week_start: Mapped[date] = mapped_column(Date, nullable=False)
    week_end: Mapped[date] = mapped_column(Date, nullable=False)
    calculated_pay: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    actual_pay_from_office: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    variance: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    notes: Mapped[Optional[str]] = mapped_column(Text)
    reconciled_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.current_timestamp()
    )


class Goal(Base):
    __tablename__ = "goals"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    horizon: Mapped[str] = mapped_column(
        Enum("daily", "weekly", "monthly", "yearly", name="goal_horizon"),
        nullable=False,
    )
    target_units: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    target_gross: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    target_pay: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    notes: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.current_timestamp()
    )


class GoalProgressSnapshot(Base):
    __tablename__ = "goal_progress_snapshots"
    __table_args__ = (UniqueConstraint("goal_id", "snapshot_date"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    goal_id: Mapped[int] = mapped_column(ForeignKey("goals.id"), nullable=False)
    snapshot_date: Mapped[date] = mapped_column(Date, nullable=False)
    actual_units: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    actual_gross: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    actual_pay: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)


class TeamGoalSnapshot(Base):
    __tablename__ = "team_goal_snapshots"
    __table_args__ = (
        UniqueConstraint(
            "snapshot_month", "rep_alias", name="uq_team_goal_snapshot_month_alias"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    snapshot_month: Mapped[str] = mapped_column(String(7), nullable=False)
    rep_alias: Mapped[str] = mapped_column(String(32), nullable=False)
    units: Mapped[int] = mapped_column(Integer, nullable=False)
    rank_position: Mapped[int] = mapped_column(Integer, nullable=False)
    top_quartile: Mapped[bool] = mapped_column(Boolean, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.current_timestamp()
    )


class DailyCheckin(Base):
    __tablename__ = "daily_checkins"
    __table_args__ = (UniqueConstraint("checkin_date"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    checkin_date: Mapped[date] = mapped_column(Date, nullable=False)
    contacts: Mapped[int] = mapped_column(Integer, nullable=False)
    appointments_set: Mapped[int] = mapped_column(Integer, nullable=False)
    demos: Mapped[int] = mapped_column(Integer, nullable=False)
    write_ups: Mapped[int] = mapped_column(Integer, nullable=False)
    deals_closed: Mapped[int] = mapped_column(Integer, nullable=False)
    notes: Mapped[Optional[str]] = mapped_column(Text)
    coach_feedback: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.current_timestamp()
    )


class CoachingInsight(Base):
    __tablename__ = "coaching_insights"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    insight_date: Mapped[date] = mapped_column(
        Date, nullable=False, server_default=func.current_date()
    )
    category: Mapped[str] = mapped_column(
        Enum("skill", "activity", "mindset", name="coaching_insight_category"),
        nullable=False,
    )
    content: Mapped[str] = mapped_column(Text, nullable=False)
    source: Mapped[str] = mapped_column(
        Enum("daily_review", "weekly_review", "user_saved", name="coaching_insight_source"),
        nullable=False,
    )
    approved: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class Inventory(Base):
    __tablename__ = "inventory"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    stock_number: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    vin: Mapped[Optional[str]] = mapped_column(Text)
    year: Mapped[Optional[int]] = mapped_column(Integer)
    make: Mapped[Optional[str]] = mapped_column(Text)
    model: Mapped[Optional[str]] = mapped_column(Text)
    trim: Mapped[Optional[str]] = mapped_column(Text)
    condition: Mapped[Optional[str]] = mapped_column(
        Enum("new", "used", name="inventory_condition")
    )
    price: Mapped[Optional[Decimal]] = mapped_column(Numeric(12, 2))
    mileage: Mapped[Optional[int]] = mapped_column(Integer)
    exterior_color: Mapped[Optional[str]] = mapped_column(Text)
    days_on_lot: Mapped[Optional[int]] = mapped_column(Integer)
    source: Mapped[str] = mapped_column(
        Enum("csv", "web", name="inventory_source"), nullable=False
    )
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.current_timestamp()
    )


class PayComponent(TimestampMixin, Base):
    __tablename__ = "pay_components"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    deal_id: Mapped[Optional[int]] = mapped_column(ForeignKey("deals.id"))
    component_name: Mapped[Optional[str]] = mapped_column(String(100))
    amount: Mapped[Optional[Decimal]] = mapped_column(Numeric(12, 2))
    pay_period: Mapped[Optional[str]] = mapped_column(String(32))


class OnstarRecord(TimestampMixin, Base):
    __tablename__ = "onstar_records"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    deal_id: Mapped[Optional[int]] = mapped_column(ForeignKey("deals.id"))
    customer_id: Mapped[Optional[str]] = mapped_column(String(64))
    activation_date: Mapped[Optional[date]] = mapped_column(Date)
    subscription_tier: Mapped[Optional[str]] = mapped_column(String(100))
    commission_amount: Mapped[Optional[Decimal]] = mapped_column(Numeric(12, 2))
    trial_end_date: Mapped[Optional[date]] = mapped_column(Date)
    notes: Mapped[Optional[str]] = mapped_column(Text)


class Document(TimestampMixin, Base):
    __tablename__ = "documents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    filename: Mapped[Optional[str]] = mapped_column(String(255))
    file_path: Mapped[Optional[str]] = mapped_column(String(1024))
    doc_type: Mapped[Optional[str]] = mapped_column(String(100))
    deal_id: Mapped[Optional[int]] = mapped_column(ForeignKey("deals.id"))
    parsed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    raw_text: Mapped[Optional[str]] = mapped_column(Text)
    notes: Mapped[Optional[str]] = mapped_column(Text)


class Followup(TimestampMixin, Base):
    __tablename__ = "followups"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    customer_id: Mapped[Optional[str]] = mapped_column(String(64))
    deal_id: Mapped[Optional[int]] = mapped_column(ForeignKey("deals.id"))
    due_date: Mapped[Optional[date]] = mapped_column(Date)
    reason: Mapped[Optional[str]] = mapped_column(Text)
    completed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class Conversation(TimestampMixin, Base):
    __tablename__ = "conversations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    title: Mapped[Optional[str]] = mapped_column(String(255))
    messages: Mapped[Optional[object]] = mapped_column(JSON)


class Memory(TimestampMixin, Base):
    __tablename__ = "memories"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    category: Mapped[Optional[str]] = mapped_column(String(100))
    content: Mapped[Optional[str]] = mapped_column(Text)
    source: Mapped[Optional[str]] = mapped_column(String(255))
    approved: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class KnowledgeDocument(TimestampMixin, Base):
    __tablename__ = "knowledge_documents"
    __table_args__ = (UniqueConstraint("file_path"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    file_path: Mapped[str] = mapped_column(String(1024), nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    chunk_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class KnowledgeChunk(TimestampMixin, Base):
    __tablename__ = "knowledge_chunks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    document_id: Mapped[int] = mapped_column(
        ForeignKey("knowledge_documents.id"), nullable=False, index=True
    )
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    embedding: Mapped[list] = mapped_column(JSON, nullable=False)


def get_engine(database_path: Optional[str] = None) -> Engine:
    """Create an engine for the local GOVINDA database or a supplied SQLite path."""
    if database_path is None:
        project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        database_path = os.path.join(project_root, "data", "govinda.db")

    os.makedirs(os.path.dirname(os.path.abspath(database_path)), exist_ok=True)
    return create_engine(
        URL.create("sqlite", database=database_path),
        connect_args={"check_same_thread": False},
    )


def create_db(engine: Optional[Engine] = None) -> Engine:
    """Create all declared tables and return the engine used."""
    if engine is None:
        engine = get_engine()
    Base.metadata.create_all(engine)
    return engine