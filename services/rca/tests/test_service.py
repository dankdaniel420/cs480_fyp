"""Settings, errors and the judge poller: the parts around the pipeline."""

import asyncio
import threading
from dataclasses import replace
from pathlib import Path

import httpx
import pytest
from app import api as deps
from app import config, main
from app.sources import FileRuleSource
from app.storage import MemoryRCARepository
from fastapi.testclient import TestClient


@pytest.mark.parametrize(
    "change",
    [
        {"max_page_size": 0},
        {"http_timeout_seconds": 0},
        {"llm_timeout_seconds": 0},
        {"judge_poll_seconds": -1},
        {"incident_group_minutes": -1},
        {"llm_base_url": "http://llm", "llm_model": ""},
    ],
)
def test_a_bad_setting_stops_the_service(change):
    with pytest.raises(RuntimeError):
        config._validate(replace(config.settings, **change))


# ----- errors ---------------------------------------------------------


class UnreachableRepository(MemoryRCARepository):
    def healthy(self) -> bool:
        return False


class BrokenOrchestrator:
    def investigate(self, alert):
        raise RuntimeError("boom")


def test_unreachable_storage_is_not_ready():
    app = main.create_app()
    app.dependency_overrides[deps.get_repository] = UnreachableRepository
    response = TestClient(app).get("/health/ready")
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "dependency_unavailable"


def test_a_wrong_method_gets_the_shared_error_shape(client):
    response = client.put("/health")
    assert response.status_code == 405
    assert response.json()["error"]["code"] == "http_error"


def test_an_unexpected_error_is_a_500_without_details(repository, alert):
    app = main.create_app()
    app.dependency_overrides[deps.get_repository] = lambda: repository
    app.dependency_overrides[deps.get_orchestrator] = BrokenOrchestrator
    response = TestClient(app, raise_server_exceptions=False).post("/investigate", json=alert.model_dump(mode="json"))
    assert response.status_code == 500
    error = response.json()["error"]
    assert (error["code"], error["message"]) == ("internal_error", "Unexpected error")
    assert error["request_id"] != "-"


# ----- sources --------------------------------------------------------


def test_the_committed_peer_rules_load():
    rules = FileRuleSource(str(Path(__file__).parents[1] / "data" / "peer_rules.json"))
    assert rules.for_host("3837.ldn.domain.net")["horizon_minutes"] == 15
    assert rules.built_at()
    assert rules.healthy()


@pytest.mark.parametrize("content", [None, "{not json"])
def test_missing_or_unreadable_peer_rules_turn_warnings_off(tmp_path, content):
    path = tmp_path / "peer_rules.json"
    if content is not None:
        path.write_text(content)
    rules = FileRuleSource(str(path))
    assert rules.for_host("3837.ldn.domain.net") is None
    assert rules.built_at() is None


# ----- judge poller ---------------------------------------------------


class Stop(Exception):
    pass


def test_the_poller_survives_a_failed_poll(monkeypatch):
    results = iter([httpx.ConnectError("judge down"), []])
    fetches = []

    def fetch(_client, _skip):
        fetches.append(1)
        result = next(results)
        if isinstance(result, Exception):
            raise result
        return result

    async def sleep(_seconds):
        if len(fetches) == 2:
            raise Stop

    monkeypatch.setattr(main, "new_confirmed_alerts", fetch)
    monkeypatch.setattr(main.asyncio, "sleep", sleep)
    with pytest.raises(Stop):
        asyncio.run(main._poll_judge())
    assert len(fetches) == 2  # the failure didn't end the loop


def test_a_slow_investigation_does_not_hold_up_fetching(monkeypatch, alert):
    """Review #6: fetching keeps its interval while the worker is busy, and a queued alert isn't queued twice."""
    release = threading.Event()
    skips, investigated = [], []

    def fetch(_client, skip):
        skips.append(set(skip))
        return [] if alert.alert_id in skip else [alert]

    def investigate(queued_alert):
        release.wait(5)  # a slow LLM call
        investigated.append(queued_alert.alert_id)
        return True

    real_sleep = asyncio.sleep

    async def tick(_seconds):
        await real_sleep(0.01)
        if len(skips) == 3:
            release.set()
            await real_sleep(0.05)  # let the worker finish
            raise Stop

    monkeypatch.setattr(main, "new_confirmed_alerts", fetch)
    monkeypatch.setattr(main, "investigate_and_store", investigate)
    monkeypatch.setattr(main.asyncio, "sleep", tick)
    with pytest.raises(Stop):
        asyncio.run(main._poll_judge())

    assert skips[0] == set()
    assert alert.alert_id in skips[1] and alert.alert_id in skips[2]  # still queued: not fetched again
    assert investigated == [alert.alert_id]


def test_a_failed_investigation_is_dropped_from_the_queue(monkeypatch, alert):
    skips = []

    def fetch(_client, skip):
        skips.append(set(skip))
        return [alert] if len(skips) == 1 else []

    def investigate(_alert):
        raise RuntimeError("llm exploded")

    real_sleep = asyncio.sleep

    async def tick(_seconds):
        await real_sleep(0.05)
        if len(skips) == 2:
            raise Stop

    monkeypatch.setattr(main, "new_confirmed_alerts", fetch)
    monkeypatch.setattr(main, "investigate_and_store", investigate)
    monkeypatch.setattr(main.asyncio, "sleep", tick)
    with pytest.raises(Stop):
        asyncio.run(main._poll_judge())
    assert skips[1] == set()  # released, so the next fetch can retry it


def test_the_poller_starts_and_stops_with_the_app(monkeypatch):
    monkeypatch.setattr(main, "settings", replace(main.settings, judge_poll_seconds=3600))
    monkeypatch.setattr(main, "new_confirmed_alerts", lambda _client, _skip: [])
    with TestClient(main.create_app()) as client:
        assert client.get("/health").status_code == 200
