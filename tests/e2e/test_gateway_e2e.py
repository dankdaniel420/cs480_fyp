"""
The gateway as the browser sees it: log in against the real Postgres, then
reach the judge and the data service through the gateway's own origin and
auth, never at their own addresses.
"""

import uuid

import httpx
import pytest
from conftest import ADMIN_PASSWORD, ADMIN_USER, wait_until


def test_login_issues_a_token_and_a_refresh_cookie(gateway_url: str):
    response = httpx.post(
        f"{gateway_url}/auth/login",
        json={"username": ADMIN_USER, "password": ADMIN_PASSWORD},
        timeout=10.0,
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["user"]["username"] == ADMIN_USER
    assert body["user"]["role"] == "admin"
    assert "refresh" in response.cookies  # REFRESH_COOKIE in app/routers/auth.py


def test_bad_credentials_are_rejected(gateway_url: str):
    response = httpx.post(
        f"{gateway_url}/auth/login",
        json={"username": ADMIN_USER, "password": "not-the-password"},
        timeout=10.0,
    )

    assert response.status_code == 401


def test_me_identifies_the_token_holder(gateway_url: str, auth_headers: dict):
    response = httpx.get(f"{gateway_url}/auth/me", headers=auth_headers, timeout=10.0)

    assert response.status_code == 200, response.text
    assert response.json()["username"] == ADMIN_USER


@pytest.mark.parametrize("path", ["/api/data/hosts", "/api/judge/verdicts", "/api/judge/forecasts", "/auth/me", "/admin/users"])
def test_protected_routes_refuse_an_anonymous_caller(gateway_url: str, path: str):
    response = httpx.get(f"{gateway_url}{path}", timeout=10.0)

    assert response.status_code == 401, f"{path} answered {response.status_code} without a token"


def test_data_service_is_reachable_through_the_proxy(gateway_url: str, auth_headers: dict, data_url: str):
    proxied = httpx.get(f"{gateway_url}/api/data/hosts", headers=auth_headers, timeout=15.0)

    assert proxied.status_code == 200, proxied.text
    assert proxied.json() == httpx.get(f"{data_url}/hosts", timeout=10.0).json()


def test_judge_is_reachable_through_the_proxy(gateway_url: str, auth_headers: dict, judge_url: str):
    submitted = httpx.post(
        f"{judge_url}/submit",
        json={
            "host": "9003.tst.domain.net",
            "source_service": "prediction",
            "source_id": "gateway-e2e",
            "score": 0.91,
        },
        timeout=10.0,
    ).json()

    proxied = httpx.get(f"{gateway_url}/api/judge/verdicts", headers=auth_headers, timeout=15.0)

    assert proxied.status_code == 200, proxied.text
    assert any(verdict["id"] == submitted["id"] for verdict in proxied.json())


def test_query_parameters_survive_the_proxy(gateway_url: str, auth_headers: dict):
    proxied = httpx.get(
        f"{gateway_url}/api/judge/verdicts",
        params={"limit": 1},
        headers=auth_headers,
        timeout=15.0,
    )

    assert proxied.status_code == 200, proxied.text
    assert len(proxied.json()) <= 1


def test_admin_can_list_users(gateway_url: str, auth_headers: dict):
    response = httpx.get(f"{gateway_url}/admin/users", headers=auth_headers, timeout=10.0)

    assert response.status_code == 200, response.text
    assert any(user["username"] == ADMIN_USER for user in response.json())


def test_health_is_open(gateway_url: str):
    assert httpx.get(f"{gateway_url}/health").status_code == 200


def _user(gateway_url: str, auth_headers: dict[str, str], role: str) -> dict[str, str]:
    """A fresh user with `role`, signed in; unique per run so reruns don't collide."""
    import uuid

    username = f"e2e-{role}-{uuid.uuid4().hex[:8]}"
    created = httpx.post(
        f"{gateway_url}/admin/users",
        json={"username": username, "name": f"E2E {role}", "role": role},
        headers=auth_headers,
        timeout=10.0,
    )
    assert created.status_code == 201, created.text
    login = httpx.post(
        f"{gateway_url}/auth/login", json={"username": username, "password": created.json()["temporary_password"]}, timeout=10.0
    )
    assert login.status_code == 200, login.text
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def test_each_role_can_do_exactly_its_job_through_the_gateway(gateway_url: str, judge_url: str, auth_headers: dict[str, str]):
    viewer, operator = _user(gateway_url, auth_headers, "viewer"), _user(gateway_url, auth_headers, "operator")
    verdict = httpx.post(
        f"{judge_url}/submit",
        json={
            "host": f"9004-{uuid.uuid4().hex[:8]}.tst.domain.net",
            "source_service": "detection",
            "source_id": "gateway-rbac-e2e",
            "score": 0.95,
        },
        timeout=10.0,
    ).json()
    ack_url = f"{gateway_url}/api/judge/verdicts/{verdict['id']}/acknowledgement"

    # A viewer reads but can't act; the judge is never asked.
    assert httpx.get(f"{gateway_url}/api/judge/verdicts", headers=viewer, timeout=10.0).status_code == 200
    assert httpx.post(ack_url, json={}, headers=viewer, timeout=10.0).status_code == 403

    # An operator acknowledges; the judge stamps them from their own token.
    acked = httpx.post(ack_url, json={"note": "e2e owns this"}, headers=operator, timeout=10.0)
    assert acked.status_code == 200, acked.text
    assert acked.json()["acknowledgement"]["by_name"] == "E2E operator"
    # ...but can't move the thresholds.
    policy = httpx.get(f"{gateway_url}/api/judge/policy", headers=operator, timeout=10.0).json()
    change = {
        "confirm_threshold": policy["policy"]["confirm_threshold"],
        "expected_version": policy["version"],
        "reason": "e2e no-op",
    }
    assert httpx.put(f"{gateway_url}/api/judge/policy", json=change, headers=operator, timeout=10.0).status_code == 403

    # An admin can: the same value saved again is a new, audited version.
    saved = httpx.put(
        f"{gateway_url}/api/judge/policy",
        json={**change, "reason": "e2e: same value, new version"},
        headers=auth_headers,
        timeout=10.0,
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["version"] == policy["version"] + 1

    audit = httpx.get(f"{gateway_url}/admin/audit", params={"target_id": verdict["id"]}, headers=auth_headers, timeout=10.0)
    assert audit.status_code == 200, audit.text
    assert [(e["action"], e["outcome"]) for e in audit.json()["items"]] == [("alert.acknowledge", "success")]


def test_a_confirmed_verdict_reaches_a_viewers_inbox_through_the_notifier(
    gateway_url: str, judge_url: str, auth_headers: dict[str, str]
):
    viewer = _user(gateway_url, auth_headers, "viewer")
    verdict = httpx.post(
        f"{judge_url}/submit",
        json={
            "host": f"9005-{uuid.uuid4().hex[:8]}.tst.domain.net",
            "source_service": "detection",
            "source_id": "notifier-e2e",
            "score": 0.97,
        },
        timeout=10.0,
    ).json()

    def delivered() -> bool:
        inbox = httpx.get(f"{gateway_url}/me/notifications", headers=viewer, timeout=10.0).json()
        return any(item["subject_id"] == verdict["id"] for item in inbox)

    # One poll interval plus the settle window, with room to spare.
    wait_until(delivered, timeout=60.0, interval=2.0, what="the notifier to deliver the verdict")
    assert httpx.get(f"{gateway_url}/me/notifications/unread-count", headers=viewer, timeout=10.0).json()["unread"] >= 1
