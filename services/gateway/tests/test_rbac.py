"""
Roles and permissions at the gateway: the role matrix, deny by default, the
fresh check on writes, and the judge write routes with their audit trail.
"""

import json
import uuid

import httpx
import pytest
from app import audit, permissions, security
from app.main import app as gateway_app
from app.models import AuditEvent, User
from app.routers import proxy
from conftest import bearer, login, make_user, sign
from fastapi.routing import APIRoute

# The role matrix as the HLD (§4.2) states it. Written out, not derived from
# ROLE_PERMISSIONS, so changing a role's rights has to change this test too.
MATRIX = {
    "viewer": {"monitoring:read", "models:view"},
    "operator": {"monitoring:read", "models:view", "alerts:acknowledge", "alerts:feedback"},
    "admin": {
        "monitoring:read",
        "models:view",
        "alerts:acknowledge",
        "alerts:feedback",
        "thresholds:write",
        "users:manage",
        "audit:read",
        "models:retrain",
    },
}

VERDICT = "8f7c2a52-3f0e-4c55-9a6b-0f1d2b3c4d5e"

# Every guarded route, with a request that passes validation and the permission it needs.
ROUTES = [
    ("GET", "/api/judge/verdicts", None, "monitoring:read"),
    ("GET", f"/api/judge/incidents/{VERDICT}/activity", None, "monitoring:read"),
    ("GET", "/api/data/hosts", None, "monitoring:read"),
    ("GET", "/api/rca/rca", None, "monitoring:read"),
    ("GET", "/api/monitoring/performance", None, "models:view"),
    ("POST", "/api/monitoring/models/retrain", None, "models:retrain"),
    ("POST", "/api/monitoring/models/moe_20261029T000000Z/promote", None, "models:retrain"),
    ("POST", f"/api/judge/verdicts/{VERDICT}/acknowledgement", {"note": "on it"}, "alerts:acknowledge"),
    ("DELETE", f"/api/judge/verdicts/{VERDICT}/acknowledgement", None, "alerts:acknowledge"),
    ("POST", f"/api/judge/verdicts/{VERDICT}/feedback", {"label": "false_alarm"}, "alerts:feedback"),
    ("POST", f"/api/judge/incidents/{VERDICT}/resolution", None, "alerts:acknowledge"),
    ("POST", f"/api/judge/incidents/{VERDICT}/resolution", {"note": "restarted"}, "alerts:acknowledge"),
    ("POST", f"/api/judge/incidents/{VERDICT}/comments", {"text": "looking"}, "alerts:acknowledge"),
    ("GET", "/api/judge/assignees", None, "alerts:acknowledge"),
    ("PUT", f"/api/judge/incidents/{VERDICT}/assignment", {"assignee_id": "{target}", "note": "yours"}, "alerts:acknowledge"),
    ("POST", f"/api/judge/incidents/{VERDICT}/reopening", {"reason": "closed too early"}, "alerts:acknowledge"),
    ("PUT", f"/api/judge/incidents/{VERDICT}/snooze", {"hours": 4, "reason": "known noisy"}, "alerts:acknowledge"),
    ("DELETE", f"/api/judge/incidents/{VERDICT}/snooze", None, "alerts:acknowledge"),
    ("POST", "/api/judge/handovers", {"note": "quiet night, two open"}, "alerts:acknowledge"),
    ("GET", "/api/judge/handover/summary", None, "monitoring:read"),
    ("GET", "/api/judge/handovers", None, "monitoring:read"),
    ("PUT", f"/api/rca/rca/{VERDICT}/rating", {"rating": "right"}, "alerts:feedback"),
    (
        "PUT",
        "/api/judge/policy",
        {"confirm_threshold": 0.75, "expected_version": 1, "reason": "align with the FPR target"},
        "thresholds:write",
    ),
    ("GET", "/admin/users", None, "users:manage"),
    ("POST", "/admin/users", {"username": "newbie", "name": "New Bie"}, "users:manage"),
    ("PATCH", "/admin/users/{target}", {"role": "operator"}, "users:manage"),
    ("GET", "/admin/audit", None, "audit:read"),
]

# Reachable without a permission: anonymous, or any valid session acting on itself.
PUBLIC = {
    ("GET", "/health"),
    ("POST", "/auth/login"),
    ("POST", "/auth/refresh"),
    ("POST", "/auth/logout"),
    ("GET", "/{path:path}"),
}
SESSION_ONLY = {
    ("GET", "/auth/me"),
    ("POST", "/auth/password"),
    ("POST", "/auth/logout-all"),
    # Profile and settings: self-service, keyed only on the token's sub.
    ("GET", "/me/profile"),
    ("GET", "/me/preferences"),
    ("PATCH", "/me/preferences"),
    ("GET", "/me/sessions"),
    ("DELETE", "/me/sessions/{session_id}"),
    ("GET", "/me/notifications"),
    ("GET", "/me/notifications/unread-count"),
    ("POST", "/me/notifications/read-all"),
    ("POST", "/me/notifications/{notification_id}/read"),
}


@pytest.fixture
def judge(monkeypatch):
    """The backend services: record each request, answer with a scripted reply."""
    backend = {"up": True, "requests": [], "reply": (200, {"ok": True})}

    def handle(request: httpx.Request) -> httpx.Response:
        if not backend["up"]:
            raise httpx.ConnectError("connection refused", request=request)
        backend["requests"].append(request)
        if request.method == "GET" and request.url.path == "/policy":
            return httpx.Response(200, json={"version": 1, "policy": {"confirm_threshold": 0.8}})
        code, body = backend["reply"]
        return httpx.Response(code, json=body)

    real = httpx.AsyncClient
    monkeypatch.setattr(proxy.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handle), **kw))
    return backend


def _dependency_calls(dependant):
    for sub in dependant.dependencies:
        yield sub.call
        yield from _dependency_calls(sub)


def test_the_role_map_matches_the_approved_matrix():
    assert {role: set(perms) for role, perms in permissions.ROLE_PERMISSIONS.items()} == MATRIX
    assert permissions.permissions_for("ops") == frozenset()


@pytest.mark.parametrize("role", sorted(MATRIX))
@pytest.mark.parametrize(("method", "path", "body", "permission"), ROUTES, ids=[f"{m} {p}" for m, p, *_ in ROUTES])
def test_every_role_gets_exactly_its_permissions(client, db_session, judge, role, method, path, body, permission):
    make_user(db_session, username="actor", role=role)
    target = make_user(db_session, username="target", role="operator")
    path = path.format(target=target.id)
    if isinstance(body, dict):
        body = {k: v.format(target=target.id) if isinstance(v, str) else v for k, v in body.items()}

    resp = client.request(method, path, json=body, headers=login(client, "actor"))

    if permission in MATRIX[role]:
        assert resp.status_code < 300, resp.text
    else:
        assert resp.status_code == 403 and resp.json()["detail"] == "Insufficient permission"


def _api_routes(routes):
    """Every APIRoute, descending into included routers: FastAPI mounts each
    include_router() as one lazy entry holding the original router."""
    for route in routes:
        if hasattr(route, "original_router"):
            yield from _api_routes(route.original_router.routes)
        elif isinstance(route, APIRoute):
            yield route


def test_every_route_needs_a_permission_unless_it_is_explicitly_public():
    """Deny by default: a new route that forgets require_permission fails here."""
    seen = set()
    for route in _api_routes(gateway_app.routes):
        calls = list(_dependency_calls(route.dependant))
        guarded = any(hasattr(call, "permission") for call in calls)
        for method in route.methods:
            key = (method, route.path)
            seen.add(key)
            if key in PUBLIC:
                assert not guarded, f"{key} is listed public but guarded"
            elif key in SESSION_ONLY:
                assert security.current_user in calls, f"{key} must at least need a session"
            else:
                assert guarded, f"{key} has no require_permission and is not on the public allowlist"
    # Guard the guard: if the walk ever stops finding routes, this test must fail, not pass empty.
    expected = (
        PUBLIC
        | SESSION_ONLY
        | {
            ("GET", "/api/judge/{path:path}"),
            ("POST", "/api/judge/verdicts/{verdict_id}/acknowledgement"),
            ("PUT", "/api/judge/policy"),
            ("PATCH", "/admin/users/{user_id}"),
            ("GET", "/admin/audit"),
        }
    )
    assert expected <= seen, f"routes the walk never saw: {sorted(expected - seen)}"


def test_a_stale_admin_token_still_reads_but_can_no_longer_write(client, db_session, judge):
    demoted = make_user(db_session, username="demoted", role="viewer")
    stale = bearer(sign(demoted, role="admin", perms=sorted(MATRIX["admin"])))

    assert client.get("/admin/users", headers=stale).status_code == 200
    assert client.post("/admin/users", json={"username": "x", "name": "X"}, headers=stale).status_code == 403


def test_a_deactivated_user_can_no_longer_write(client, db_session, judge):
    gone = make_user(db_session, username="gone", role="admin", is_active=False)

    resp = client.put("/api/judge/policy", json={}, headers=bearer(sign(gone, perms=sorted(MATRIX["admin"]))))

    assert resp.status_code == 403 and judge["requests"] == []


def test_a_denied_write_never_reaches_the_judge_and_is_audited(client, db_session, judge):
    make_user(db_session, username="vic", role="viewer")

    resp = client.post(f"/api/judge/verdicts/{VERDICT}/acknowledgement", json={}, headers=login(client, "vic"))

    assert resp.status_code == 403 and judge["requests"] == []
    (event,) = db_session.query(AuditEvent).all()
    assert (event.action, event.outcome, event.actor_username, event.actor_role) == ("authz.denied", "denied", "vic", "viewer")
    assert event.target_id == f"POST /api/judge/verdicts/{VERDICT}/acknowledgement"
    assert event.detail == {"permission": "alerts:acknowledge"}


def test_an_acknowledgement_goes_to_the_judge_as_the_user_and_is_audited(client, db_session, judge):
    make_user(db_session, username="olive", role="operator")
    headers = {**login(client, "olive"), "X-Request-ID": "req-123"}
    judge["reply"] = (200, {"id": VERDICT, "acknowledgement": {"by_name": "Alice Example"}})

    resp = client.post(f"/api/judge/verdicts/{VERDICT}/acknowledgement", json={"note": "on it"}, headers=headers)

    assert resp.status_code == 200 and resp.json()["id"] == VERDICT
    (sent,) = judge["requests"]
    assert (sent.method, sent.url.path) == ("POST", f"/verdicts/{VERDICT}/acknowledgement")
    assert sent.headers["Authorization"] == headers["Authorization"]
    assert sent.headers["X-Request-ID"] == "req-123"
    assert json.loads(sent.content) == {"note": "on it"}
    (event,) = db_session.query(AuditEvent).all()
    assert (event.action, event.outcome, event.target_type, event.target_id) == (
        "alert.acknowledge",
        "success",
        "verdict",
        VERDICT,
    )
    assert event.request_id == "req-123" and event.detail == {"note": "on it", "status": 200}


def test_a_comment_and_a_resolution_note_are_forwarded_and_audited_with_their_text(client, db_session, judge):
    make_user(db_session, username="olive", role="operator")
    headers = login(client, "olive")
    judge["reply"] = (201, {"id": "e1", "kind": "commented"})

    resp = client.post(f"/api/judge/incidents/{VERDICT}/comments", json={"text": "looking"}, headers=headers)
    judge["reply"] = (200, {"id": VERDICT, "status": "resolved"})
    client.post(f"/api/judge/incidents/{VERDICT}/resolution", json={"note": "restarted"}, headers=headers)
    client.post(f"/api/judge/incidents/{VERDICT}/resolution", headers=headers)

    assert resp.status_code == 201
    comment, resolve_note, resolve_bare = judge["requests"]
    assert (comment.url.path, json.loads(comment.content)) == (f"/incidents/{VERDICT}/comments", {"text": "looking"})
    assert json.loads(resolve_note.content) == {"note": "restarted"}
    events = db_session.query(AuditEvent).order_by(AuditEvent.id).all()
    assert [(e.action, e.target_type, e.target_id, e.outcome) for e in events] == [
        ("incident.comment", "incident", VERDICT, "success"),
        ("incident.resolve", "incident", VERDICT, "success"),
        ("incident.resolve", "incident", VERDICT, "success"),
    ]
    assert [e.detail for e in events] == [
        {"text": "looking", "status": 201},
        {"note": "restarted", "status": 200},
        {"status": 200},
    ]


def test_a_viewer_cannot_comment_and_it_never_reaches_the_judge(client, db_session, judge):
    make_user(db_session, username="vic", role="viewer")

    resp = client.post(f"/api/judge/incidents/{VERDICT}/comments", json={"text": "hi"}, headers=login(client, "vic"))

    assert resp.status_code == 403 and judge["requests"] == []
    (event,) = db_session.query(AuditEvent).all()
    assert (event.action, event.outcome) == ("authz.denied", "denied")


def test_a_reopen_is_audited_against_the_incident_with_its_reason(client, db_session, judge):
    make_user(db_session, username="olive", role="operator")
    judge["reply"] = (200, {"id": VERDICT, "status": "open"})

    resp = client.post(
        f"/api/judge/incidents/{VERDICT}/reopening", json={"reason": "closed too early"}, headers=login(client, "olive")
    )

    assert resp.status_code == 200
    (sent,) = judge["requests"]
    assert (sent.method, sent.url.path, json.loads(sent.content)) == (
        "POST",
        f"/incidents/{VERDICT}/reopening",
        {"reason": "closed too early"},
    )
    (event,) = db_session.query(AuditEvent).all()
    assert (event.action, event.outcome, event.target_type, event.target_id) == (
        "incident.reopen",
        "success",
        "incident",
        VERDICT,
    )
    assert event.detail == {"reason": "closed too early", "status": 200}


def test_a_snooze_and_ending_it_are_audited_against_the_incident(client, db_session, judge):
    make_user(db_session, username="olive", role="operator")
    headers = login(client, "olive")
    body = {"hours": 4, "reason": "known noisy"}

    assert client.put(f"/api/judge/incidents/{VERDICT}/snooze", json=body, headers=headers).status_code == 200
    assert client.delete(f"/api/judge/incidents/{VERDICT}/snooze", headers=headers).status_code == 200

    put, delete = judge["requests"]
    assert (put.method, put.url.path, json.loads(put.content)) == ("PUT", f"/incidents/{VERDICT}/snooze", body)
    assert (delete.method, delete.url.path) == ("DELETE", f"/incidents/{VERDICT}/snooze")
    snoozed, ended = db_session.query(AuditEvent).order_by(AuditEvent.occurred_at).all()
    assert (snoozed.action, snoozed.target_type, snoozed.target_id) == ("incident.snooze", "incident", VERDICT)
    assert snoozed.detail == {"hours": 4, "reason": "known noisy", "status": 200}
    assert (ended.action, ended.target_type, ended.target_id, ended.detail) == (
        "incident.unsnooze",
        "incident",
        VERDICT,
        {"status": 200},
    )


def test_a_snooze_by_a_viewer_never_reaches_the_judge_and_is_audited_as_denied(client, db_session, judge):
    make_user(db_session, username="vic", role="viewer")

    resp = client.put(f"/api/judge/incidents/{VERDICT}/snooze", json={"hours": 1, "reason": "x"}, headers=login(client, "vic"))

    assert resp.status_code == 403 and judge["requests"] == []
    (event,) = db_session.query(AuditEvent).all()
    assert (event.action, event.outcome) == ("authz.denied", "denied")


def test_a_handover_is_audited_as_shift_with_its_note_and_a_viewer_is_denied(client, db_session, judge):
    make_user(db_session, username="olive", role="operator")
    make_user(db_session, username="vic", role="viewer")
    judge["reply"] = (201, {"id": VERDICT})

    resp = client.post("/api/judge/handovers", json={"note": "two open"}, headers=login(client, "olive"))
    denied = client.post("/api/judge/handovers", json={"note": "x"}, headers=login(client, "vic"))

    assert resp.status_code == 201 and denied.status_code == 403
    (sent,) = judge["requests"]
    assert (sent.method, sent.url.path, json.loads(sent.content)) == ("POST", "/handovers", {"note": "two open"})
    done, refused = db_session.query(AuditEvent).order_by(AuditEvent.occurred_at).all()
    assert (done.action, done.outcome, done.target_type, done.target_id) == ("handover.create", "success", "handover", "shift")
    assert done.detail == {"note": "two open", "status": 201}
    assert (refused.action, refused.outcome) == ("authz.denied", "denied")


def test_a_reopen_the_judge_refuses_is_audited_as_failed_and_comes_back_as_is(client, db_session, judge):
    make_user(db_session, username="olive", role="operator")
    judge["reply"] = (409, {"error": {"code": "conflict", "message": "newer", "current": {"id": "x"}}})

    resp = client.post(f"/api/judge/incidents/{VERDICT}/reopening", json={"reason": "r"}, headers=login(client, "olive"))

    assert resp.status_code == 409 and resp.json()["error"]["current"] == {"id": "x"}
    (event,) = db_session.query(AuditEvent).all()
    assert (event.action, event.outcome) == ("incident.reopen", "failed")


@pytest.mark.parametrize(("code", "outcome"), [(409, "failed"), (403, "denied"), (404, "failed")])
def test_a_write_the_judge_refuses_comes_back_as_is_and_is_audited(client, db_session, judge, code, outcome):
    make_user(db_session, username="olive", role="operator")
    judge["reply"] = (code, {"error": {"code": "conflict", "message": "Already acknowledged by Bea"}})

    resp = client.delete(f"/api/judge/verdicts/{VERDICT}/acknowledgement", headers=login(client, "olive"))

    assert resp.status_code == code and resp.json()["error"]["message"] == "Already acknowledged by Bea"
    (event,) = db_session.query(AuditEvent).all()
    assert (event.action, event.outcome, event.detail) == ("alert.unacknowledge", outcome, {"status": code})


def test_a_threshold_change_is_audited_with_before_after_and_reason(client, db_session, judge):
    make_user(db_session, username="root", role="admin")
    body = {"confirm_threshold": 0.75, "expected_version": 1, "reason": "align with the 5% FPR target"}

    resp = client.put("/api/judge/policy", json=body, headers=login(client, "root"))

    assert resp.status_code == 200
    (event,) = db_session.query(AuditEvent).all()
    assert (event.action, event.target_type) == ("threshold.update", "policy")
    assert event.detail == {
        "before": {"confirm_threshold": 0.8},
        "after": {"confirm_threshold": 0.75},
        "reason": "align with the 5% FPR target",
        "expected_version": 1,
        "status": 200,
    }


def test_a_host_line_change_is_audited_with_the_overrides(client, db_session, judge):
    make_user(db_session, username="root", role="admin")
    reason = "operator feedback: 12 labels"
    body = {"confirm_threshold": 0.8, "host_overrides": {"web-1": 0.9}, "expected_version": 1, "reason": reason}

    client.put("/api/judge/policy", json=body, headers=login(client, "root"))

    (event,) = db_session.query(AuditEvent).all()
    assert event.detail["after"] == {"confirm_threshold": 0.8, "host_overrides": {"web-1": 0.9}}


def test_a_feedback_label_is_forwarded_and_audited(client, db_session, judge):
    make_user(db_session, username="olive", role="operator")

    client.post(f"/api/judge/verdicts/{VERDICT}/feedback", json={"label": "false_alarm"}, headers=login(client, "olive"))

    (event,) = db_session.query(AuditEvent).all()
    assert (event.action, event.detail) == ("alert.feedback", {"label": "false_alarm", "status": 200})


def test_a_suggested_label_is_audited_with_its_basis(client, db_session, judge):
    make_user(db_session, username="olive", role="operator")

    client.post(
        f"/api/judge/verdicts/{VERDICT}/feedback",
        json={"label": "real_incident", "basis": "suggested"},
        headers=login(client, "olive"),
    )

    (event,) = db_session.query(AuditEvent).all()
    assert event.detail == {"label": "real_incident", "basis": "suggested", "status": 200}


def test_a_write_while_the_judge_is_down_is_a_503_and_audited_as_failed(client, db_session, judge):
    make_user(db_session, username="root", role="admin")
    judge["up"] = False

    resp = client.put("/api/judge/policy", json={"confirm_threshold": 0.7}, headers=login(client, "root"))

    assert resp.status_code == 503 and resp.json()["detail"] == "Judge service unavailable"
    (event,) = db_session.query(AuditEvent).all()
    assert (event.outcome, event.detail["before"], event.detail["status"]) == ("failed", None, 503)


def test_a_lost_audit_row_does_not_fail_the_users_action(client, db_session, judge, monkeypatch):
    make_user(db_session, username="olive", role="operator")
    headers = login(client, "olive")

    def broken(*args, **kwargs):
        raise RuntimeError("audit table unavailable")

    monkeypatch.setattr(audit, "record", broken)
    resp = client.post(f"/api/judge/verdicts/{VERDICT}/acknowledgement", headers=headers)

    assert resp.status_code == 200


@pytest.mark.parametrize("raw", [b"not json", b"[1, 2]"])
def test_a_write_body_must_be_a_json_object(client, db_session, judge, raw):
    make_user(db_session, username="olive", role="operator")
    headers = {**login(client, "olive"), "Content-Type": "application/json"}

    resp = client.post(f"/api/judge/verdicts/{VERDICT}/feedback", content=raw, headers=headers)

    assert resp.status_code == (422 if raw == b"not json" else 200)


def test_a_request_id_is_minted_when_the_browser_sends_none(client, db_session, judge):
    make_user(db_session, username="olive", role="operator")

    client.post(f"/api/judge/verdicts/{VERDICT}/acknowledgement", headers=login(client, "olive"))

    (sent,) = judge["requests"]
    (event,) = db_session.query(AuditEvent).all()
    assert uuid.UUID(sent.headers["X-Request-ID"]) and event.request_id == sent.headers["X-Request-ID"]


def test_a_new_users_default_role_is_viewer(client, db_session):
    make_user(db_session, username="root", role="admin")

    created = client.post("/admin/users", json={"username": "newbie", "name": "New Bie"}, headers=login(client, "root")).json()

    assert created["user"]["role"] == "viewer" and created["user"]["permissions"] == ["models:view", "monitoring:read"]
    assert db_session.query(User).filter(User.username == "newbie").one().role == "viewer"


def test_a_retrain_and_a_promotion_go_to_monitoring_as_the_user_and_are_audited(client, db_session, judge, monkeypatch):
    monkeypatch.setattr(proxy.config, "MONITORING_URL", "http://monitoring:8000")
    make_user(db_session, username="root", role="admin")
    headers = login(client, "root")

    assert client.post("/api/monitoring/models/retrain", headers=headers).status_code == 200
    assert client.post("/api/monitoring/models/moe_b/promote", headers=headers).status_code == 200

    retrain, promote = judge["requests"]
    assert (retrain.url.host, retrain.url.path) == ("monitoring", "/models/retrain")
    assert promote.url.path == "/models/moe_b/promote" and promote.headers["Authorization"] == headers["Authorization"]
    events = db_session.query(AuditEvent).order_by(AuditEvent.id).all()
    assert [(e.action, e.target_type, e.target_id) for e in events] == [
        ("model.retrain", "model", "moe"),
        ("model.promote", "model", "moe_b"),
    ]


def test_a_retrain_while_monitoring_is_down_is_a_503(client, db_session, judge):
    make_user(db_session, username="root", role="admin")
    judge["up"] = False

    resp = client.post("/api/monitoring/models/retrain", headers=login(client, "root"))

    assert resp.status_code == 503 and resp.json()["detail"] == "Monitoring service unavailable"


def test_an_rca_rating_goes_to_the_rca_service_as_the_user_and_is_audited(client, db_session, judge, monkeypatch):
    monkeypatch.setattr(proxy.config, "RCA_URL", "http://rca:8000")
    make_user(db_session, username="olive", role="operator")
    headers = login(client, "olive")
    body = {"rating": "wrong", "correct_cause": "disk_io", "note": "queue spiked"}

    resp = client.put(f"/api/rca/rca/{VERDICT}/rating", json=body, headers=headers)

    assert resp.status_code == 200
    (sent,) = judge["requests"]
    assert (sent.method, sent.url.host, sent.url.path) == ("PUT", "rca", f"/rca/{VERDICT}/rating")
    assert sent.headers["Authorization"] == headers["Authorization"]
    (event,) = db_session.query(AuditEvent).all()
    assert (event.action, event.outcome, event.target_type, event.target_id) == ("rca.rate", "success", "rca", VERDICT)
    assert event.detail == {**body, "status": 200}


def test_an_rca_rating_the_service_refuses_is_audited_as_failed(client, db_session, judge):
    make_user(db_session, username="olive", role="operator")
    judge["reply"] = (404, {"error": {"code": "not_found", "message": "No RCA"}})

    resp = client.put(f"/api/rca/rca/{VERDICT}/rating", json={"rating": "right"}, headers=login(client, "olive"))

    assert resp.status_code == 404
    (event,) = db_session.query(AuditEvent).all()
    assert (event.outcome, event.detail) == ("failed", {"rating": "right", "status": 404})


def test_an_rca_rating_while_rca_is_down_is_a_503(client, db_session, judge):
    make_user(db_session, username="olive", role="operator")
    judge["up"] = False

    resp = client.put(f"/api/rca/rca/{VERDICT}/rating", json={"rating": "right"}, headers=login(client, "olive"))

    assert resp.status_code == 503 and resp.json()["detail"] == "Rca service unavailable"


def test_a_promotion_reason_is_audited(client, db_session, judge, monkeypatch):
    monkeypatch.setattr(proxy.config, "MONITORING_URL", "http://monitoring:8000")
    make_user(db_session, username="root", role="admin")
    headers = login(client, "root")

    reason = "known bad holdout week"
    assert client.post("/api/monitoring/models/moe_b/promote", json={"reason": reason}, headers=headers).status_code == 200
    assert client.post("/api/monitoring/models/moe_c/promote", headers=headers).status_code == 200

    sent, _ = judge["requests"]
    assert reason.encode() in sent.content  # forwarded to monitoring, which enforces it
    first, second = db_session.query(AuditEvent).order_by(AuditEvent.id).all()
    assert first.detail == {"reason": reason, "status": 200}
    assert second.detail == {"status": 200}


def test_the_assignees_are_active_operators_and_admins_by_name(client, db_session, judge):
    make_user(db_session, username="olive", role="operator", name="Olive Ops")
    make_user(db_session, username="root", role="admin", name="Ada Admin")
    make_user(db_session, username="vic", role="viewer", name="Vic Viewer")
    make_user(db_session, username="gone", role="operator", name="Gone Gus", is_active=False)

    resp = client.get("/api/judge/assignees", headers=login(client, "olive"))

    assert resp.status_code == 200 and judge["requests"] == []
    assert [(u["name"], u["username"], u["role"]) for u in resp.json()] == [
        ("Ada Admin", "root", "admin"),
        ("Olive Ops", "olive", "operator"),
    ]
    assert set(resp.json()[0]) == {"id", "name", "username", "role"}


def test_an_assignment_forwards_the_name_from_the_database_not_the_browser_and_is_audited(client, db_session, judge):
    make_user(db_session, username="olive", role="operator")
    ada = make_user(db_session, username="root", role="admin", name="Ada Admin")
    judge["reply"] = (200, {"id": VERDICT})

    resp = client.put(
        f"/api/judge/incidents/{VERDICT}/assignment",
        json={"assignee_id": str(ada.id), "assignee_name": "Mallory", "note": "your host"},
        headers=login(client, "olive"),
    )

    assert resp.status_code == 200
    (sent,) = judge["requests"]
    assert (sent.method, sent.url.path) == ("PUT", f"/incidents/{VERDICT}/assignment")
    assert json.loads(sent.content) == {"assignee_id": str(ada.id), "assignee_name": "Ada Admin", "note": "your host"}
    (event,) = db_session.query(AuditEvent).all()
    assert (event.action, event.outcome, event.target_type, event.target_id) == (
        "incident.assign",
        "success",
        "incident",
        VERDICT,
    )
    assert event.detail == {"assignee_id": str(ada.id), "assignee_name": "Ada Admin", "note": "your host", "status": 200}


@pytest.mark.parametrize("assignee", ["viewer", "inactive", "unknown", "garbage", "missing"])
def test_an_assignment_to_someone_who_cannot_own_it_is_a_422_and_never_reaches_the_judge(client, db_session, judge, assignee):
    make_user(db_session, username="olive", role="operator")
    chosen = {
        "viewer": make_user(db_session, username="vic", role="viewer"),
        "inactive": make_user(db_session, username="gone", role="operator", is_active=False),
    }.get(assignee)
    ids = {"unknown": str(uuid.uuid4()), "garbage": "not-a-uuid", "missing": None}
    body = {"assignee_id": str(chosen.id) if chosen else ids[assignee], "note": "x"}

    resp = client.put(f"/api/judge/incidents/{VERDICT}/assignment", json=body, headers=login(client, "olive"))

    assert resp.status_code == 422 and resp.json()["detail"] == "Assignee must be an active operator or admin"
    assert judge["requests"] == []
