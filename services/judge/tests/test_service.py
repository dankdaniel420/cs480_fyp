"""
The judge's wiring: which store it picks, what it says when storage is down,
which settings stop it at boot, and the error shape for the unexpected.
"""

from dataclasses import replace

import pytest
from app import repositories
from app.api.deps import get_forecasts, get_repository
from app.config import _validate, settings
from app.db import session as db
from app.main import create_app
from app.repositories import postgres
from app.repositories.memory import InMemoryJudgeResultRepository
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

SUBMISSION = {"host": "srv-ldn-014", "source_service": "detection", "source_id": "det-1", "score": 0.9}


def _serving(repository) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_repository] = lambda: repository
    return TestClient(app, raise_server_exceptions=False)


def test_readiness_fails_while_storage_is_unreachable():
    class Unreachable(InMemoryJudgeResultRepository):
        def healthy(self):
            return False

    response = _serving(Unreachable()).get("/health/ready")

    assert response.status_code == 503 and response.json()["error"]["code"] == "dependency_unavailable"


def test_the_postgres_store_reports_a_database_it_cannot_reach(monkeypatch):
    # Port 1 refuses at once: no database needed to see the failure path.
    unreachable = sessionmaker(bind=create_engine("postgresql+psycopg://judge:judge@127.0.0.1:1/judge"))
    monkeypatch.setattr(postgres, "get_session_factory", lambda: unreachable)

    assert postgres.PostgresJudgeResultRepository().healthy() is False


@pytest.mark.parametrize(
    ("overrides", "complaint"),
    [({"confirm_threshold": 1.5}, "must be between 0 and 1"), ({"max_page_size": 0}, "must be at least 1")],
)
def test_bad_settings_stop_the_service_at_boot(overrides, complaint):
    with pytest.raises(RuntimeError, match=complaint):
        _validate(replace(settings, **overrides))


def test_verdicts_go_to_postgres_only_when_a_database_is_configured(monkeypatch):
    monkeypatch.setattr(repositories, "settings", replace(settings, database_url="postgresql+psycopg://u:p@db/judge"))
    assert isinstance(repositories.build_repository(), postgres.PostgresJudgeResultRepository)

    monkeypatch.setattr(repositories, "settings", replace(settings, database_url=None))
    assert isinstance(repositories.build_repository(), InMemoryJudgeResultRepository)


def test_without_a_database_url_there_is_no_engine(monkeypatch):
    monkeypatch.setattr(db, "settings", replace(settings, database_url=None))
    db.get_engine.cache_clear()
    try:
        with pytest.raises(RuntimeError, match="DATABASE_URL is not configured"):
            db.get_engine()
    finally:
        db.get_engine.cache_clear()


def test_one_forecast_store_serves_every_request():
    assert get_forecasts() is get_forecasts()


def test_the_in_memory_store_can_be_cleared(client, repository):
    client.post("/submit", json=SUBMISSION)
    assert len(repository.list(10)) == 1

    repository.clear()

    assert repository.list(10) == []


def test_an_unknown_route_answers_in_the_shared_error_shape(client):
    response = client.get("/nothing-here")

    assert response.status_code == 404 and response.json()["error"]["code"] == "http_error"


def test_an_unexpected_failure_is_a_500_that_leaks_nothing():
    class Broken:
        def __getattr__(self, name):
            raise RuntimeError("password=hunter2 in a stack trace")

    response = _serving(Broken()).get("/verdicts")

    assert response.status_code == 500
    error = response.json()["error"]
    assert (error["code"], error["message"]) == ("internal_error", "Internal server error")
    assert "hunter2" not in response.text
