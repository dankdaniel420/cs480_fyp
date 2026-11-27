"""
Where predictions and model versions are stored. Postgres when DATABASE_URL is
set, memory otherwise; both have the same methods, so routes and tests never
know which one they have.
"""

import logging
import threading
from datetime import datetime, timezone
from typing import Protocol

import pandas as pd
from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError

from app.config import settings
from app.db import ModelVersionRow, PredictionRow, get_session_factory

logger = logging.getLogger(__name__)

PREDICTION_COLUMNS = ["time", "host", "model_version", "cpu", "iowait", "load", "swap", "flagged", "score"]
VERSION_FIELDS = [c.name for c in ModelVersionRow.__table__.columns]


class Repository(Protocol):
    def add_predictions(self, frame: pd.DataFrame) -> int:
        """Store the rows not already stored (a redelivered batch is a no-op). Returns how many were new."""

    def predictions(self, version: str, since: datetime) -> pd.DataFrame:
        """One model's rows from `since` on, PREDICTION_COLUMNS."""

    def first_prediction(self, version: str) -> datetime | None:
        """The first bucket this version scored, in data time; None if it has scored nothing."""

    def versions(self) -> list[dict]:
        """Newest first."""

    def get_version(self, version: str) -> dict | None: ...

    def save_version(self, row: dict) -> None:
        """Insert or replace the row for row['version']."""

    def healthy(self) -> bool: ...


def parse_predictions(frame: pd.DataFrame) -> pd.DataFrame:
    """A published predictions CSV, typed. Raises ValueError on a column missing or unreadable."""
    missing = set(PREDICTION_COLUMNS) - set(frame.columns)
    if missing:
        raise ValueError(f"Predictions are missing columns: {sorted(missing)}")
    out = frame[PREDICTION_COLUMNS].copy()
    out["time"] = pd.to_datetime(out["time"], utc=True)
    for column in ("cpu", "iowait", "load", "swap", "flagged"):
        out[column] = out[column].map({True: True, False: False, "True": True, "False": False}).astype(bool)
    out["score"] = out["score"].astype(float)
    return out


class MemoryRepository:
    def __init__(self) -> None:
        self._predictions = pd.DataFrame(columns=PREDICTION_COLUMNS)
        self._versions: dict[str, dict] = {}
        self._lock = threading.Lock()

    def add_predictions(self, frame: pd.DataFrame) -> int:
        with self._lock:
            before = len(self._predictions)
            merged = pd.concat([self._predictions, frame]) if before else frame.copy()
            self._predictions = merged.drop_duplicates(["time", "host", "model_version"], keep="first")
            return len(self._predictions) - before

    def predictions(self, version: str, since: datetime) -> pd.DataFrame:
        rows = self._predictions
        return rows[(rows["model_version"] == version) & (rows["time"] >= since)].reset_index(drop=True)

    def first_prediction(self, version: str) -> datetime | None:
        times = self._predictions.loc[self._predictions["model_version"] == version, "time"]
        return None if times.empty else pd.Timestamp(times.min()).to_pydatetime()

    def versions(self) -> list[dict]:
        return sorted(self._versions.values(), key=lambda row: row["created_at"], reverse=True)

    def get_version(self, version: str) -> dict | None:
        return self._versions.get(version)

    def save_version(self, row: dict) -> None:
        with self._lock:
            previous = self._versions.get(row["version"], {})
            created = previous.get("created_at") or datetime.now(timezone.utc)
            self._versions[row["version"]] = {**dict.fromkeys(VERSION_FIELDS), **row, "created_at": created}

    def healthy(self) -> bool:
        return True


class PostgresRepository:
    def add_predictions(self, frame: pd.DataFrame) -> int:
        if frame.empty:
            return 0
        rows = [{**row, "time": row["time"].to_pydatetime()} for row in frame.to_dict("records")]
        statement = insert(PredictionRow).on_conflict_do_nothing().returning(PredictionRow.time)
        with get_session_factory()() as session:
            added = len(session.execute(statement, rows).all())
            session.commit()
        return added

    def predictions(self, version: str, since: datetime) -> pd.DataFrame:
        query = select(*[getattr(PredictionRow, c) for c in PREDICTION_COLUMNS]).where(
            PredictionRow.model_version == version, PredictionRow.time >= since
        )
        with get_session_factory()() as session:
            rows = session.execute(query).all()
        frame = pd.DataFrame(rows, columns=PREDICTION_COLUMNS)
        frame["time"] = pd.to_datetime(frame["time"], utc=True)
        return frame

    def first_prediction(self, version: str) -> datetime | None:
        with get_session_factory()() as session:
            return session.scalar(select(func.min(PredictionRow.time)).where(PredictionRow.model_version == version))

    def versions(self) -> list[dict]:
        with get_session_factory()() as session:
            rows = session.scalars(select(ModelVersionRow).order_by(ModelVersionRow.created_at.desc()))
            return [_as_dict(row) for row in rows]

    def get_version(self, version: str) -> dict | None:
        with get_session_factory()() as session:
            row = session.get(ModelVersionRow, version)
            return _as_dict(row) if row else None

    def save_version(self, row: dict) -> None:
        values = {k: v for k, v in row.items() if k in VERSION_FIELDS and k != "created_at"}
        statement = insert(ModelVersionRow).values(**values)
        statement = statement.on_conflict_do_update(index_elements=["version"], set_=values)
        with get_session_factory()() as session:
            session.execute(statement)
            session.commit()

    def healthy(self) -> bool:
        try:
            with get_session_factory()() as session:
                session.execute(text("SELECT 1"))
            return True
        except SQLAlchemyError as exc:
            logger.warning("Monitoring database unreachable: %s", exc)
            return False


def _as_dict(row: ModelVersionRow) -> dict:
    return {field: getattr(row, field) for field in VERSION_FIELDS}


def build_repository() -> Repository:
    return PostgresRepository() if settings.database_url else MemoryRepository()
