"""
The demo incident injector at the gateway: any signed-in user may inject, the
writes are forwarded to the incoming service as the caller and audited, and the
routes exist only when DEMO_MODE is on.
"""

import importlib
import json

import httpx
import pytest
from app import config
from app.models import AuditEvent, Notification
from app.routers import proxy
from conftest import login, make_user

INJECTION = {"host": "vm-web-03", "scenario": "cpu_spike"}


@pytest.fixture
def incoming(monkeypatch):
    """The incoming service: record each request, answer with a scripted reply."""
    backend = {"up": True, "requests": [], "reply": (202, {"id": "inj-1", "host": "vm-web-03", "scenario": "cpu_spike"})}

    def handle(request: httpx.Request) -> httpx.Response:
        if not backend["up"]:
            raise httpx.ConnectError("connection refused", request=request)
        backend["requests"].append(request)
        code, body = backend["reply"]
        return httpx.Response(code, json=body)

    real = httpx.AsyncClient
    monkeypatch.setattr(proxy.config, "INCOMING_URL", "http://incoming:8000")
    monkeypatch.setattr(proxy.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handle), **kw))
    return backend


@pytest.fixture
def demo_app(monkeypatch):
    """The gateway app built with DEMO_MODE on: main mounts the router at import, so reload it."""
    from app import main as main_module

    monkeypatch.setattr(config, "DEMO_MODE", True)
    importlib.reload(main_module)
    yield main_module.app
    monkeypatch.undo()
    importlib.reload(main_module)


@pytest.fixture
def demo_client(demo_app):
    from fastapi.testclient import TestClient

    with TestClient(demo_app) as tc:
        yield tc


def test_a_viewer_can_inject_and_the_request_is_forwarded_and_audited(demo_client, db_session, incoming):
    make_user(db_session, username="vic", role="viewer")
    headers = {**login(demo_client, "vic"), "X-Request-ID": "req-226"}

    resp = demo_client.post("/api/demo/inject", json=INJECTION, headers=headers)

    assert resp.status_code == 202 and resp.json()["id"] == "inj-1"
    (sent,) = incoming["requests"]
    assert (sent.method, sent.url.host, sent.url.path) == ("POST", "incoming", "/inject")
    assert sent.headers["Authorization"] == headers["Authorization"]
    assert sent.headers["X-Request-ID"] == "req-226"
    assert sent.read() == b'{"host":"vm-web-03","scenario":"cpu_spike"}'
    (event,) = db_session.query(AuditEvent).all()
    assert (event.action, event.outcome, event.actor_username, event.target_type, event.target_id) == (
        "demo.inject",
        "success",
        "vic",
        "host",
        "vm-web-03",
    )
    assert event.detail == {"scenario": "cpu_spike", "status": 202}


def test_an_injection_without_a_host_is_audited_against_unknown(demo_client, db_session, incoming):
    make_user(db_session, username="vic", role="viewer")

    demo_client.post("/api/demo/inject", json={"scenario": "cpu_spike"}, headers=login(demo_client, "vic"))

    (event,) = db_session.query(AuditEvent).all()
    assert (event.target_id, event.detail["scenario"]) == ("unknown", "cpu_spike")


def test_an_injection_needs_a_signed_in_user(demo_client, db_session, incoming):
    resp = demo_client.post("/api/demo/inject", json=INJECTION)

    assert resp.status_code == 401 and incoming["requests"] == []


def test_a_conflict_from_the_incoming_service_passes_through_with_its_body(demo_client, db_session, incoming):
    make_user(db_session, username="vic", role="viewer")
    incoming["reply"] = (409, {"detail": "vm-web-03 already has an injection running"})

    resp = demo_client.post("/api/demo/inject", json=INJECTION, headers=login(demo_client, "vic"))

    assert resp.status_code == 409 and resp.json() == {"detail": "vm-web-03 already has an injection running"}
    (event,) = db_session.query(AuditEvent).all()
    assert (event.action, event.outcome, event.detail["status"]) == ("demo.inject", "failed", 409)


def test_a_non_object_body_is_refused_before_anything_is_sent(demo_client, db_session, incoming):
    make_user(db_session, username="vic", role="viewer")
    headers = {**login(demo_client, "vic"), "Content-Type": "application/json"}

    resp = demo_client.post("/api/demo/inject", content=b"not json", headers=headers)

    assert resp.status_code == 422 and incoming["requests"] == []


def test_the_injection_list_is_forwarded_from_the_incoming_service(demo_client, db_session, incoming):
    make_user(db_session, username="vic", role="viewer")
    incoming["reply"] = (200, [{"id": "inj-1", "host": "vm-web-03"}])

    resp = demo_client.get("/api/demo/injections", headers=login(demo_client, "vic"))

    assert resp.status_code == 200 and resp.json() == [{"id": "inj-1", "host": "vm-web-03"}]
    (sent,) = incoming["requests"]
    assert (sent.method, sent.url.host, sent.url.path) == ("GET", "incoming", "/injections")


def test_the_injection_list_needs_a_signed_in_user(demo_client, incoming):
    assert demo_client.get("/api/demo/injections").status_code == 401


def test_the_injection_list_while_incoming_is_down_is_a_503(demo_client, db_session, incoming):
    make_user(db_session, username="vic", role="viewer")
    incoming["up"] = False

    resp = demo_client.get("/api/demo/injections", headers=login(demo_client, "vic"))

    assert resp.status_code == 503 and resp.json()["detail"] == "Incoming service unavailable"


def test_a_demo_write_while_incoming_is_down_is_a_503_and_audited_as_failed(demo_client, db_session, incoming):
    make_user(db_session, username="vic", role="viewer")
    incoming["up"] = False

    resp = demo_client.post("/api/demo/inject", json=INJECTION, headers=login(demo_client, "vic"))

    assert resp.status_code == 503 and resp.json()["detail"] == "Incoming service unavailable"
    (event,) = db_session.query(AuditEvent).all()
    assert (event.outcome, event.detail["status"]) == ("failed", 503)


def test_a_hosts_scores_are_forwarded_with_the_window(demo_client, db_session, incoming):
    make_user(db_session, username="vic", role="viewer")
    incoming["reply"] = (200, [{"time": "2026-11-08T08:00:00+00:00", "ratio": 0.01, "score": 0.0, "simulated": False}])

    resp = demo_client.get(
        "/api/demo/scores/vm-web-03",
        params={"since": "2026-11-08T08:00:00+00:00", "until": "2026-11-08T09:00:00+00:00"},
        headers=login(demo_client, "vic"),
    )

    assert resp.status_code == 200 and resp.json()[0]["simulated"] is False
    (sent,) = incoming["requests"]
    assert (sent.method, sent.url.host, sent.url.path) == ("GET", "detection", "/scores/vm-web-03")
    assert sent.url.params["since"] == "2026-11-08T08:00:00+00:00"
    assert sent.url.params["until"] == "2026-11-08T09:00:00+00:00"


def test_the_scores_while_detection_is_down_is_a_503(demo_client, db_session, incoming):
    make_user(db_session, username="vic", role="viewer")
    incoming["up"] = False

    resp = demo_client.get("/api/demo/scores/vm-web-03", headers=login(demo_client, "vic"))

    assert resp.status_code == 503 and resp.json()["detail"] == "Detection service unavailable"


def test_the_scores_need_a_signed_in_user(demo_client, incoming):
    assert demo_client.get("/api/demo/scores/vm-web-03").status_code == 401
    assert incoming["requests"] == []


def test_the_demo_routes_are_absent_when_demo_mode_is_off(client):
    """The suite runs with DEMO_MODE unset, so the injector's POST route is not mounted."""
    assert config.DEMO_MODE is False
    # POST matches no route (the SPA fallback is GET-only), so it is a 405 rather than a 401.
    assert client.post("/api/demo/inject", json=INJECTION).status_code == 405


def test_the_demo_routes_are_mounted_when_demo_mode_is_on(demo_client):
    assert demo_client.post("/api/demo/inject", json=INJECTION).status_code == 401
    assert demo_client.get("/api/demo/injections").status_code == 401


# --- demo reset -------------------------------------------------------------

REPLIES = {
    "incoming": {"hidden": 2, "cancelled": 1},
    "ingestion": {"hidden": 3},
    "data": {"hidden": 3},
    "detection": {"restored": 4, "hosts": ["vm-web-03"]},
    "forecasting": {"restored": 4},
    "judge": {"hidden_verdicts": 1, "hidden_incidents": 1, "verdict_ids": ["v-1"]},
    "rca": {"hidden": 1},
}
HOSTS = {
    "incoming": "incoming",
    "ingestion_cleaning": "ingestion",
    "data": "data",
    "detection": "detection",
    "forecasting": "forecasting",
    "judge": "judge",
    "rca": "rca",
}


@pytest.fixture
def stores(monkeypatch):
    """Every store's /demo/reset: record the calls in order, fail the ones listed in `down`/`broken`."""
    state = {"calls": [], "client": httpx.AsyncClient, "down": set(), "broken": set(), "replies": dict(REPLIES)}

    def handle(request: httpx.Request) -> httpx.Response:
        name = HOSTS[request.url.host]
        state["calls"].append((name, request))
        if name in state["down"]:
            raise httpx.ConnectError("connection refused", request=request)
        if name in state["broken"]:
            return httpx.Response(500, json={"detail": "boom"})
        return httpx.Response(200, json=state["replies"][name])

    real = httpx.AsyncClient
    for key, host in (
        ("INCOMING_URL", "incoming"),
        ("INGESTION_URL", "ingestion_cleaning"),
        ("DATA_URL", "data"),
        ("DETECTION_URL", "detection"),
        ("FORECASTING_URL", "forecasting"),
        ("JUDGE_URL", "judge"),
        ("RCA_URL", "rca"),
    ):
        monkeypatch.setattr(proxy.config, key, f"http://{host}:8000")
    monkeypatch.setattr(proxy.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handle), **kw))
    return state


def _notify(db_session, user, subject_id):
    item = Notification(user_id=user.id, event="alert.confirmed", subject_id=subject_id, title="t", body="b", link="/judge")
    db_session.add(item)
    db_session.commit()


def test_a_viewer_reset_calls_every_store_in_order_and_hands_the_verdicts_to_rca(demo_client, db_session, stores):
    make_user(db_session, username="vic", role="viewer")
    headers = {**login(demo_client, "vic"), "X-Request-ID": "req-228"}

    resp = demo_client.post("/api/demo/reset", headers=headers)

    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "done"
    assert body["stores"] == {**REPLIES, "notifications": {"hidden": 0}}
    assert [n for n, _ in stores["calls"]] == list(REPLIES)
    for name, sent in stores["calls"]:
        assert (sent.method, sent.url.path) == ("POST", "/demo/reset")
        assert sent.headers["Authorization"] == headers["Authorization"]
        assert sent.headers["X-Request-ID"] == "req-228"
    assert json.loads(stores["calls"][-1][1].read()) == {"alert_ids": ["v-1"]}
    (event,) = db_session.query(AuditEvent).all()
    assert (event.action, event.outcome, event.actor_username, event.target_type, event.target_id) == (
        "demo.reset",
        "success",
        "vic",
        "demo",
        "all",
    )
    assert event.detail == body["stores"]


def test_a_failing_store_makes_the_reset_failed_but_the_rest_still_run(demo_client, db_session, stores):
    make_user(db_session, username="vic", role="viewer")
    stores["down"].add("ingestion")
    stores["broken"].add("detection")

    body = demo_client.post("/api/demo/reset", headers=login(demo_client, "vic")).json()

    assert body["status"] == "failed"
    assert body["stores"]["ingestion"]["error"] and body["stores"]["detection"] == {"error": "500"}
    assert body["stores"]["data"] == REPLIES["data"] and body["stores"]["rca"] == REPLIES["rca"]
    assert len(stores["calls"]) == len(REPLIES)
    (event,) = db_session.query(AuditEvent).all()
    assert (event.action, event.outcome) == ("demo.reset", "failed")


def test_without_verdicts_rca_is_skipped(demo_client, db_session, stores):
    make_user(db_session, username="vic", role="viewer")
    stores["replies"]["judge"] = {"hidden_verdicts": 0, "hidden_incidents": 0, "verdict_ids": []}

    body = demo_client.post("/api/demo/reset", headers=login(demo_client, "vic")).json()

    assert body["status"] == "done" and body["stores"]["rca"] == {"hidden": 0}
    assert "rca" not in [n for n, _ in stores["calls"]]


def test_an_unreadable_reply_is_a_store_error(demo_client, db_session, stores, monkeypatch):
    make_user(db_session, username="vic", role="viewer")
    real = stores["client"]
    monkeypatch.setattr(
        proxy.httpx,
        "AsyncClient",
        lambda **kw: real(transport=httpx.MockTransport(lambda r: httpx.Response(200, content=b"<html>")), **kw),
    )

    body = demo_client.post("/api/demo/reset", headers=login(demo_client, "vic")).json()

    assert body["status"] == "failed" and body["stores"]["data"] == {"error": "invalid response"}


def test_reset_hides_the_notifications_of_the_hidden_verdicts_and_only_those(demo_client, db_session, stores):
    vic = make_user(db_session, username="vic", role="viewer")
    _notify(db_session, vic, "v-1")
    _notify(db_session, vic, "real-verdict")
    headers = login(demo_client, "vic")
    assert demo_client.get("/me/notifications/unread-count", headers=headers).json() == {"unread": 2}

    body = demo_client.post("/api/demo/reset", headers=headers).json()

    assert body["stores"]["notifications"] == {"hidden": 1}
    inbox = demo_client.get("/me/notifications", headers=headers).json()
    assert [n["subject_id"] for n in inbox] == ["real-verdict"]
    assert demo_client.get("/me/notifications/unread-count", headers=headers).json() == {"unread": 1}
    hidden = db_session.query(Notification).filter_by(subject_id="v-1").one()
    assert hidden.hidden_at is not None
    assert demo_client.post(f"/me/notifications/{hidden.id}/read", headers=headers).status_code == 404

    again = demo_client.post("/api/demo/reset", headers=headers).json()
    assert again["stores"]["notifications"] == {"hidden": 0}


def test_a_reset_needs_a_signed_in_user(demo_client, stores):
    assert demo_client.post("/api/demo/reset").status_code == 401 and stores["calls"] == []


def test_the_reset_route_is_absent_when_demo_mode_is_off(client):
    assert client.post("/api/demo/reset").status_code == 405


def test_scenarios_are_listed_from_incoming(demo_client, db_session, incoming):
    make_user(db_session, username="vic", role="viewer")
    incoming["reply"] = (200, {"replay_time": "2026-05-29T00:00:00+00:00", "active": None, "upcoming": []})

    resp = demo_client.get("/api/demo/scenarios", headers=login(demo_client, "vic"))

    assert resp.status_code == 200 and resp.json()["active"] is None
    (sent,) = incoming["requests"]
    assert (sent.method, sent.url.host, sent.url.path) == ("GET", "incoming", "/demo/scenarios")


def test_starting_a_scenario_is_forwarded_and_audited(demo_client, db_session, incoming):
    make_user(db_session, username="vic", role="viewer")
    incoming["reply"] = (202, {"id": "3837-avgcpu-20260702T1615", "phase": "ahead"})

    resp = demo_client.post("/api/demo/scenarios/3837-avgcpu-20260702T1615/start", headers=login(demo_client, "vic"))

    assert resp.status_code == 202
    (sent,) = incoming["requests"]
    assert (sent.method, sent.url.path) == ("POST", "/demo/scenarios/3837-avgcpu-20260702T1615/start")
    (event,) = db_session.query(AuditEvent).all()
    assert (event.action, event.target_type, event.target_id, event.outcome) == (
        "demo.scenario",
        "scenario",
        "3837-avgcpu-20260702T1615",
        "success",
    )


def test_advance_pulls_the_next_slice_through_ingestion(demo_client, db_session, incoming, monkeypatch):
    make_user(db_session, username="vic", role="viewer")
    monkeypatch.setattr(proxy.config, "INGESTION_URL", "http://ingestion_cleaning:8000")
    incoming["reply"] = (200, {"archived": 1, "files": ["20261108T080000Z/replay-002700.csv"]})

    resp = demo_client.post("/api/demo/advance", headers=login(demo_client, "vic"))

    assert resp.status_code == 200 and resp.json()["archived"] == 1
    (sent,) = incoming["requests"]
    assert (sent.method, sent.url.host, sent.url.path) == ("POST", "ingestion_cleaning", "/ingest")


def test_advance_while_ingestion_is_down_is_a_503(demo_client, db_session, incoming):
    make_user(db_session, username="vic", role="viewer")
    incoming["up"] = False

    resp = demo_client.post("/api/demo/advance", headers=login(demo_client, "vic"))

    assert resp.status_code == 503
