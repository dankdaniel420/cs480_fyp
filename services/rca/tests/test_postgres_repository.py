"""
The Postgres store, migrated by the real alembic revision. Skipped unless
TEST_DATABASE_URL points at a scratch database (compose runs one on :5434).
"""

import os
from dataclasses import replace
from pathlib import Path

import pytest
from app import db, storage
from app.config import settings
from app.summary import build_template

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")
needs_postgres = pytest.mark.skipif(not TEST_DATABASE_URL, reason="TEST_DATABASE_URL not set")


def _ensure_database_exists(url: str) -> None:
    """Create the scratch database if it isn't there yet, like the deploy's would be."""
    from sqlalchemy import create_engine, text
    from sqlalchemy.engine import make_url

    target = make_url(url)
    admin = create_engine(target.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        exists = conn.execute(text("SELECT 1 FROM pg_database WHERE datname = :name"), {"name": target.database}).scalar()
        if not exists:
            conn.execute(text(f'CREATE DATABASE "{target.database}"'))
    admin.dispose()


def _point_at(monkeypatch, url: str | None) -> None:
    monkeypatch.setattr(db, "settings", replace(settings, database_url=url))
    monkeypatch.setattr(storage, "settings", replace(settings, database_url=url))
    db.get_session_factory.cache_clear()


@pytest.fixture(autouse=True)
def fresh_engine():
    yield
    db.get_session_factory.cache_clear()


@pytest.fixture
def pg_repository(monkeypatch):
    from alembic import command
    from alembic.config import Config

    _ensure_database_exists(TEST_DATABASE_URL)
    _point_at(monkeypatch, TEST_DATABASE_URL)
    monkeypatch.setenv("DATABASE_URL", TEST_DATABASE_URL)
    root = Path(__file__).parents[1]
    cfg = Config(str(root / "alembic.ini"))
    cfg.set_main_option("script_location", str(root / "migrations"))
    command.upgrade(cfg, "head")

    repository = storage.build_repository()
    assert isinstance(repository, storage.PostgresRCARepository)
    repository.clear()
    yield repository
    repository.clear()


@needs_postgres
def test_an_rca_round_trips(pg_repository, alert, evidence):
    rca = pg_repository.add(build_template(alert, evidence, []))

    assert pg_repository.get(rca.id) == rca
    assert pg_repository.get_by_alert(alert.alert_id) == rca
    assert pg_repository.list(10) == [rca]
    assert pg_repository.healthy()


@needs_postgres
def test_one_rca_per_alert(pg_repository, alert, evidence):
    """Review #5: a second insert for the same alert stores nothing and returns the first."""
    first = pg_repository.add(build_template(alert, evidence, []))
    second = pg_repository.add(build_template(alert, evidence, []))  # new id, same alert_id

    assert second == first
    assert pg_repository.list(10) == [first]


def test_memory_store_keeps_one_rca_per_alert(alert, evidence):
    repository = storage.MemoryRCARepository()
    first = repository.add(build_template(alert, evidence, []))
    assert repository.add(build_template(alert, evidence, [])) == first
    assert repository.list(10) == [first]


@needs_postgres
def test_reset_hides_rows_without_deleting_them(pg_repository, alert, evidence):
    kept = pg_repository.add(build_template(alert, evidence, []))
    hidden = pg_repository.add(build_template(alert.model_copy(update={"alert_id": "det-9002"}), evidence, []))

    assert pg_repository.reset(["det-9002", "never-seen"]) == 1
    assert pg_repository.reset(["det-9002"]) == 0  # idempotent
    assert pg_repository.reset([]) == 0

    assert pg_repository.list(10) == [kept]
    assert pg_repository.get(hidden.id) is None
    assert pg_repository.get(hidden.id, include_reset=True).reset_at is not None
    assert pg_repository.get_by_alert("det-9002").id == hidden.id  # still counts as investigated
    assert {r.id for r in pg_repository.list(10, include_reset=True)} == {kept.id, hidden.id}


@needs_postgres
def test_unknown_ids_are_none(pg_repository):
    import uuid

    assert pg_repository.get(uuid.uuid4()) is None
    assert pg_repository.get_by_alert("never-seen") is None


def test_an_unreachable_database_is_unhealthy(monkeypatch):
    _point_at(monkeypatch, "postgresql+psycopg://postgres:postgres@127.0.0.1:1/rca")
    assert not storage.PostgresRCARepository().healthy()


def test_no_database_url_means_memory(monkeypatch):
    _point_at(monkeypatch, None)
    assert isinstance(storage.build_repository(), storage.MemoryRCARepository)
    with pytest.raises(RuntimeError):
        db.get_session_factory()


# ----- ratings (HLD rca-feedback §4.2, §5) -----------------------------------


def _rating(rating="right", **fields):
    from app.schemas import RatingRequest

    return RatingRequest(rating=rating, **fields)


def _actor(sub="op-1", name="Olive"):
    from app.security import Actor

    return Actor(id=sub, name=name, permissions=frozenset({"alerts:feedback"}))


@needs_postgres
def test_postgres_rating_upsert_bumps_the_revision_only_on_change(pg_repository, alert, evidence):
    rca = pg_repository.add(build_template(alert, evidence, []))

    first = pg_repository.rate(rca.id, _rating(), _actor())
    same = pg_repository.rate(rca.id, _rating(), _actor())
    changed = pg_repository.rate(rca.id, _rating("wrong", correct_cause="disk_io", note="queue"), _actor())
    other_actor = pg_repository.rate(rca.id, _rating("wrong", correct_cause="disk_io", note="queue"), _actor("op-2", "Otto"))

    assert (first.revision, same.revision, changed.revision, other_actor.revision) == (1, 1, 2, 3)
    assert same == first
    assert changed.created_at == first.created_at and changed.updated_at >= first.updated_at
    assert pg_repository.get_rating(rca.id) == other_actor


@needs_postgres
def test_postgres_rejects_a_cause_with_a_right_rating(pg_repository, alert, evidence):
    """The CHECK holds even if a caller skips the request model."""
    import sqlalchemy as sa
    from sqlalchemy.exc import IntegrityError

    rca = pg_repository.add(build_template(alert, evidence, []))
    with db.get_session_factory()() as session, pytest.raises(IntegrityError):
        session.execute(
            sa.text(
                "INSERT INTO rca_ratings (rca_id, rating, correct_cause, actor_id, actor_name) "
                "VALUES (:id, 'right', 'disk_io', 'x', 'x')"
            ),
            {"id": rca.id},
        )
        session.commit()


@needs_postgres
def test_postgres_summary_counts_visible_ratings_only(pg_repository, alert, evidence):
    kept = pg_repository.add(build_template(alert.model_copy(update={"alert_id": "det-1"}), evidence, []))
    hidden = pg_repository.add(build_template(alert.model_copy(update={"alert_id": "det-2"}), evidence, []))
    pg_repository.add(build_template(alert.model_copy(update={"alert_id": "det-3"}), evidence, []))  # unrated
    pg_repository.rate(kept.id, _rating(), _actor())
    pg_repository.rate(hidden.id, _rating("wrong", correct_cause="disk_io"), _actor())

    pg_repository.reset(["det-2"])

    total, rows = pg_repository.rated()
    assert (total, [r.rating for r in rows]) == (2, ["right"])
    total, rows = pg_repository.rated(include_reset=True)
    assert (total, sorted(r.rating for r in rows)) == (3, ["right", "wrong"])
    assert storage.summarize(total, rows).corrections[0].was == "disk_io"


@needs_postgres
def test_postgres_clear_removes_ratings_with_their_rcas(pg_repository, alert, evidence):
    rca = pg_repository.add(build_template(alert, evidence, []))
    pg_repository.rate(rca.id, _rating(), _actor())
    pg_repository.clear()
    assert pg_repository.get_rating(rca.id) is None
