"""Postgres: the tables, and the connection to them."""

from datetime import datetime
from functools import lru_cache

from sqlalchemy import Boolean, CheckConstraint, DateTime, Float, String, create_engine, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

from app.config import settings

STATUSES = ("training", "candidate", "current", "retired", "failed")


class Base(DeclarativeBase):
    pass


class PredictionRow(Base):
    """One scored bucket per host per model, flagged or not, as prediction published it."""

    __tablename__ = "predictions"

    time: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    host: Mapped[str] = mapped_column(String, primary_key=True)
    model_version: Mapped[str] = mapped_column(String, primary_key=True)
    cpu: Mapped[bool] = mapped_column(Boolean, nullable=False)
    iowait: Mapped[bool] = mapped_column(Boolean, nullable=False)
    load: Mapped[bool] = mapped_column(Boolean, nullable=False)
    swap: Mapped[bool] = mapped_column(Boolean, nullable=False)
    flagged: Mapped[bool] = mapped_column(Boolean, nullable=False)
    score: Mapped[float] = mapped_column(Float, nullable=False)


class ModelVersionRow(Base):
    """A retrained bundle and how it went: training, then a candidate with its holdout scores."""

    __tablename__ = "model_versions"
    __table_args__ = (CheckConstraint("status IN " + str(STATUSES), name="ck_model_versions_status"),)

    version: Mapped[str] = mapped_column(String, primary_key=True)
    status: Mapped[str] = mapped_column(String, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    trained_from: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    trained_to: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    holdout: Mapped[dict | None] = mapped_column(JSONB)
    error: Mapped[str | None] = mapped_column(String)
    promoted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    promoted_by: Mapped[str | None] = mapped_column(String)
    # Why an admin promoted a candidate the gate called Worse (also kept in the gateway's audit log).
    promote_reason: Mapped[str | None] = mapped_column(String(500))


@lru_cache(maxsize=1)
def get_session_factory() -> sessionmaker:
    """One engine, built on first use, so the service starts without a database."""
    if not settings.database_url:
        raise RuntimeError("DATABASE_URL is not set")
    engine = create_engine(settings.database_url, pool_pre_ping=True)
    return sessionmaker(bind=engine, expire_on_commit=False)
