"""
Where RCAs are stored. Postgres when DATABASE_URL is set, memory otherwise.

Both stores have the same methods (RCARepository below), so routes and tests
never know which one they have.
"""

import logging
import threading
import uuid
from collections import Counter
from collections.abc import Sequence
from datetime import datetime, timezone
from typing import Protocol

from sqlalchemy import delete, func, or_, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError

from app.config import settings
from app.db import RCARatingRow, RCARow, get_session_factory
from app.schemas import (
    RCA,
    CauseAccuracy,
    Correction,
    RatedRow,
    Rating,
    RatingRequest,
    RatingSummary,
    SourceAccuracy,
)
from app.security import Actor

logger = logging.getLogger(__name__)


# ======================================================================
# Contract
# ======================================================================
#
# Storage contract. Everything above this line works with RCAs, not rows.


class RCARepository(Protocol):
    def add(self, rca: RCA) -> RCA:
        """Store the RCA, unless one already exists for its alert_id: then return that one, unchanged."""

    def list(self, limit: int, include_reset: bool = False) -> list[RCA]:
        """Newest first. Rows hidden by a demo reset are left out unless include_reset."""

    def get(self, rca_id: uuid.UUID, include_reset: bool = False) -> RCA | None:
        """As list: a hidden row is None unless include_reset."""

    def get_by_alert(self, alert_id: str) -> RCA | None:
        """Used to avoid re-running an investigation already done. Sees hidden rows too."""

    def reset(self, alert_ids: Sequence[str]) -> int:
        """Hide the RCAs of these alerts (set reset_at). Never deletes. Returns how many were newly hidden."""

    def clear(self) -> None:
        """Drop everything. Tests and local resets."""

    def healthy(self) -> bool:
        """Whether the store can currently be reached."""

    def rate(self, rca_id: uuid.UUID, request: RatingRequest, actor: Actor) -> Rating:
        """Set the RCA's one rating. A change bumps the revision; the same rating from the same actor changes nothing."""

    def get_rating(self, rca_id: uuid.UUID) -> Rating | None:
        """The current rating, or None if nobody has rated it."""

    def rated(self, include_reset: bool = False) -> tuple[int, Sequence[RatedRow]]:
        """(visible RCAs, the rated ones with what they said). Hidden RCAs and their ratings only with include_reset."""


# ======================================================================
# Accuracy summary
# ======================================================================


def summarize(total: int, rows: Sequence[RatedRow]) -> RatingSummary:
    """
    The accuracy figures from the rated RCAs. Same for both stores.

    ponytail: counted in Python, not SQL GROUP BYs; the table grows by about
    13 rows a day. Move it into SQL if the summary gets slow.
    """

    def tally(key) -> list[tuple[str, int, int]]:
        rated, right = Counter(key(r) for r in rows), Counter(key(r) for r in rows if r.rating == "right")
        return [(name, rated[name], right[name]) for name in sorted(rated)]

    right = sum(r.rating == "right" for r in rows)
    pairs = Counter((r.likely_cause, r.correct_cause) for r in rows if r.rating == "wrong" and r.correct_cause)
    return RatingSummary(
        total=total,
        rated=len(rows),
        right=right,
        wrong=len(rows) - right,
        accuracy=right / len(rows) if rows else None,
        by_cause=[CauseAccuracy(cause=c, rated=n, right=k, accuracy=k / n) for c, n, k in tally(lambda r: r.likely_cause)],
        by_source=[SourceAccuracy(source=s, rated=n, right=k, accuracy=k / n) for s, n, k in tally(lambda r: r.source)],
        # Most frequent first; ties in a fixed order so the list doesn't shuffle between reads.
        corrections=[
            Correction(said=said, was=was, count=count)
            for (said, was), count in sorted(pairs.items(), key=lambda item: (-item[1], item[0]))
        ],
    )


def _same(rating: Rating, request: RatingRequest, actor: Actor) -> bool:
    return (rating.rating, rating.correct_cause, rating.note, rating.actor_id) == (
        request.rating,
        request.correct_cause,
        request.note,
        actor.id,
    )


# ======================================================================
# In memory
# ======================================================================
#
# In-memory storage. Used by tests and by a bare uvicorn run.


class MemoryRCARepository:
    def __init__(self) -> None:
        self._items: list[RCA] = []
        self._ratings: dict[uuid.UUID, Rating] = {}
        self._lock = threading.Lock()

    def add(self, rca: RCA) -> RCA:
        with self._lock:
            existing = self._newest_for(rca.alert_id)
            if existing is not None:
                return existing
            self._items.append(rca)
            return rca

    def list(self, limit: int, include_reset: bool = False) -> list[RCA]:
        items = [r for r in self._items if include_reset or r.reset_at is None]
        return sorted(items, key=lambda r: r.created_at, reverse=True)[:limit]

    def get(self, rca_id: uuid.UUID, include_reset: bool = False) -> RCA | None:
        return next((r for r in self._items if r.id == rca_id and (include_reset or r.reset_at is None)), None)

    def get_by_alert(self, alert_id: str) -> RCA | None:
        return self._newest_for(alert_id)

    def reset(self, alert_ids: Sequence[str]) -> int:
        ids = set(alert_ids)
        now = datetime.now(timezone.utc)
        hidden = 0
        with self._lock:
            for i, rca in enumerate(self._items):
                if rca.alert_id in ids and rca.reset_at is None:
                    self._items[i] = rca.model_copy(update={"reset_at": now})
                    hidden += 1
        return hidden

    def _newest_for(self, alert_id: str) -> RCA | None:
        matches = [r for r in self._items if r.alert_id == alert_id]
        return max(matches, key=lambda r: r.created_at) if matches else None

    def clear(self) -> None:
        self._items.clear()
        self._ratings.clear()

    def healthy(self) -> bool:
        return True

    def rate(self, rca_id: uuid.UUID, request: RatingRequest, actor: Actor) -> Rating:
        with self._lock:
            current = self._ratings.get(rca_id)
            if current is not None and _same(current, request, actor):
                return current
            now = datetime.now(timezone.utc)
            rating = Rating(
                rca_id=rca_id,
                rating=request.rating,
                correct_cause=request.correct_cause,
                note=request.note,
                actor_id=actor.id,
                actor_name=actor.name,
                revision=current.revision + 1 if current else 1,
                created_at=current.created_at if current else now,
                updated_at=now,
            )
            self._ratings[rca_id] = rating
            return rating

    def get_rating(self, rca_id: uuid.UUID) -> Rating | None:
        return self._ratings.get(rca_id)

    def rated(self, include_reset: bool = False) -> tuple[int, Sequence[RatedRow]]:
        visible = [r for r in self._items if include_reset or r.reset_at is None]
        rows = [
            RatedRow(likely_cause=r.likely_cause, source=r.source, rating=rating.rating, correct_cause=rating.correct_cause)
            for r in visible
            if (rating := self._ratings.get(r.id)) is not None
        ]
        return len(visible), rows


# ======================================================================
# Postgres
# ======================================================================
#
# RCAs in Postgres. This service's own database, no other service's.


def _row_values(rca: RCA) -> dict:
    return {**rca.model_dump(mode="json"), "id": rca.id, "created_at": rca.created_at}


class PostgresRCARepository:
    def add(self, rca: RCA) -> RCA:
        # The unique index on alert_id settles races between the poller and
        # POST /investigate: the second insert does nothing, and the caller
        # gets the RCA that won.
        statement = (
            insert(RCARow)
            .values(**_row_values(rca))
            .on_conflict_do_nothing(index_elements=["alert_id"])
            .returning(RCARow.id)  # no row back means the insert was skipped
        )
        with get_session_factory()() as session:
            inserted = session.execute(statement).first()
            session.commit()
        return rca if inserted else self.get_by_alert(rca.alert_id)

    def list(self, limit: int, include_reset: bool = False) -> list[RCA]:
        statement = select(RCARow).order_by(RCARow.created_at.desc()).limit(limit)
        if not include_reset:
            statement = statement.where(RCARow.reset_at.is_(None))
        with get_session_factory()() as session:
            rows = session.scalars(statement)
            return [RCA.model_validate(row) for row in rows]

    def get(self, rca_id: uuid.UUID, include_reset: bool = False) -> RCA | None:
        with get_session_factory()() as session:
            row = session.get(RCARow, rca_id)
            if row is None or (row.reset_at is not None and not include_reset):
                return None
            return RCA.model_validate(row)

    def get_by_alert(self, alert_id: str) -> RCA | None:
        with get_session_factory()() as session:
            row = session.scalars(
                select(RCARow).where(RCARow.alert_id == alert_id).order_by(RCARow.created_at.desc()).limit(1)
            ).first()
            return RCA.model_validate(row) if row else None

    def reset(self, alert_ids: Sequence[str]) -> int:
        if not alert_ids:
            return 0
        statement = update(RCARow).where(RCARow.alert_id.in_(alert_ids), RCARow.reset_at.is_(None)).values(reset_at=func.now())
        with get_session_factory()() as session:
            result = session.execute(statement)
            session.commit()
        return result.rowcount

    def clear(self) -> None:
        with get_session_factory()() as session:
            session.execute(delete(RCARow))
            session.commit()

    def healthy(self) -> bool:
        try:
            with get_session_factory()() as session:
                session.execute(text("SELECT 1"))
            return True
        except SQLAlchemyError as exc:
            logger.warning("Database health check failed: %s", exc)
            return False

    def rate(self, rca_id: uuid.UUID, request: RatingRequest, actor: Actor) -> Rating:
        # One statement, no lock: concurrent raters both land, in arrival order.
        # The WHERE makes an identical resubmission a no-op that returns nothing.
        values = {
            "rating": request.rating,
            "correct_cause": request.correct_cause,
            "note": request.note,
            "actor_id": actor.id,
            "actor_name": actor.name,
        }
        statement = insert(RCARatingRow).values(rca_id=rca_id, **values)
        changed = or_(
            *(
                getattr(RCARatingRow, k).is_distinct_from(statement.excluded[k])
                for k in ("rating", "correct_cause", "note", "actor_id")
            )
        )
        bumped = {**{k: statement.excluded[k] for k in values}, "revision": RCARatingRow.revision + 1, "updated_at": func.now()}
        statement = statement.on_conflict_do_update(index_elements=["rca_id"], set_=bumped, where=changed).returning(
            RCARatingRow
        )
        with get_session_factory()() as session:
            row = session.scalars(statement).first()
            session.commit()
            if row is None:
                row = session.get(RCARatingRow, rca_id)
            return Rating.model_validate(row)

    def get_rating(self, rca_id: uuid.UUID) -> Rating | None:
        with get_session_factory()() as session:
            row = session.get(RCARatingRow, rca_id)
            return Rating.model_validate(row) if row else None

    def rated(self, include_reset: bool = False) -> tuple[int, Sequence[RatedRow]]:
        visible = RCARow.reset_at.is_(None) if not include_reset else text("true")
        rated = (
            select(RCARow.likely_cause, RCARow.source, RCARatingRow.rating, RCARatingRow.correct_cause)
            .join(RCARatingRow, RCARatingRow.rca_id == RCARow.id)
            .where(visible)
        )
        with get_session_factory()() as session:
            total = session.scalar(select(func.count()).select_from(RCARow).where(visible)) or 0
            rows = [RatedRow.model_validate(dict(row)) for row in session.execute(rated).mappings()]
        return total, rows


# ======================================================================
# Pick one
# ======================================================================


def build_repository() -> RCARepository:
    """Postgres when DATABASE_URL is set, memory otherwise."""
    if settings.database_url:
        return PostgresRCARepository()
    return MemoryRCARepository()
