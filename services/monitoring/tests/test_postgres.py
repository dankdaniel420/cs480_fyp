"""
The Postgres store, migrated by the real alembic revision. Skipped unless
TEST_DATABASE_URL points at a scratch database (compose runs one on :5435).
"""

import os
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

import pytest
from app import db, storage
from app.config import settings
from conftest import FRAMES, TIMES, predicted

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not TEST_DATABASE_URL, reason="TEST_DATABASE_URL not set")


@pytest.fixture
def pg(monkeypatch):
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine, text
    from sqlalchemy.engine import make_url

    target = make_url(TEST_DATABASE_URL)
    admin = create_engine(target.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        if not conn.execute(text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": target.database}).scalar():
            conn.execute(text(f'CREATE DATABASE "{target.database}"'))
    admin.dispose()

    monkeypatch.setattr(db, "settings", replace(settings, database_url=TEST_DATABASE_URL))
    monkeypatch.setattr(storage, "settings", replace(settings, database_url=TEST_DATABASE_URL))
    db.get_session_factory.cache_clear()
    monkeypatch.setenv("DATABASE_URL", TEST_DATABASE_URL)
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    config.set_main_option("script_location", str(Path(__file__).resolve().parents[1] / "migrations"))
    command.downgrade(config, "base")
    command.upgrade(config, "head")
    yield storage.build_repository()
    db.get_session_factory.cache_clear()


def test_predictions_are_stored_once(pg):
    rows = storage.parse_predictions(predicted(FRAMES))
    assert isinstance(pg, storage.PostgresRepository)
    assert pg.add_predictions(rows) == len(rows)
    assert pg.add_predictions(rows) == 0
    assert pg.add_predictions(rows.iloc[:0]) == 0

    back = pg.predictions("moe_w1_005_Standard_prc_p99_min1_v2_joint", TIMES[-96])
    assert len(back) == 2 * 96 and back["time"].min() == TIMES[-96]
    assert back["flagged"].dtype == bool


def test_model_versions_upsert(pg):
    pg.save_version({"version": "moe_a", "status": "training"})
    pg.save_version({"version": "moe_a", "status": "candidate", "holdout": {"f1": 0.7}})
    pg.save_version({"version": "moe_b", "status": "failed", "error": "no data"})

    assert pg.get_version("moe_a")["status"] == "candidate" and pg.get_version("moe_a")["holdout"] == {"f1": 0.7}
    assert [v["version"] for v in pg.versions()] == ["moe_b", "moe_a"]
    assert pg.get_version("moe_none") is None
    pg.save_version({**pg.get_version("moe_a"), "status": "current", "promoted_at": datetime.now(timezone.utc)})
    assert pg.get_version("moe_a")["promoted_at"] is not None
    assert pg.healthy()


def test_an_unreachable_database_is_unhealthy(monkeypatch):
    monkeypatch.setattr(db, "settings", replace(settings, database_url="postgresql+psycopg://x:y@127.0.0.1:1/none"))
    db.get_session_factory.cache_clear()
    assert storage.PostgresRepository().healthy() is False
    db.get_session_factory.cache_clear()


def test_a_promote_reason_is_stored(pg):
    pg.save_version({"version": "moe_a", "status": "candidate"})
    assert pg.get_version("moe_a")["promote_reason"] is None
    pg.save_version({**pg.get_version("moe_a"), "status": "current", "promote_reason": "known bad holdout week"})
    assert pg.get_version("moe_a")["promote_reason"] == "known bad holdout week"


def test_the_first_bucket_a_version_scored(pg):
    pg.add_predictions(storage.parse_predictions(predicted(FRAMES)))
    assert pg.first_prediction("moe_w1_005_Standard_prc_p99_min1_v2_joint") == TIMES[0].to_pydatetime()
    assert pg.first_prediction("moe_none") is None
