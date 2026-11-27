from datetime import datetime, timedelta, timezone

import jwt
import pytest
from app import config
from app.models import LoginAttempt, RefreshToken
from conftest import bearer, make_user, new_key_pair, sign


def test_login_succeeds_with_correct_credentials(client, db_session):
    make_user(db_session, username="alice", password="correct-horse-1")
    resp = client.post("/auth/login", json={"username": "alice", "password": "correct-horse-1"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["user"]["username"] == "alice"
    assert "access_token" in body
    assert client.cookies.get("refresh") is not None


def test_login_rejects_wrong_password(client, db_session):
    make_user(db_session, username="alice", password="correct-horse-1")
    resp = client.post("/auth/login", json={"username": "alice", "password": "wrong"})
    assert resp.status_code == 401
    assert resp.json()["detail"] == "Invalid username or password"


def test_login_rejects_unknown_user_with_same_message(client):
    resp = client.post("/auth/login", json={"username": "ghost", "password": "whatever12"})
    assert resp.status_code == 401
    assert resp.json()["detail"] == "Invalid username or password"


def test_login_rejects_deactivated_user(client, db_session):
    make_user(db_session, username="alice", password="correct-horse-1", is_active=False)
    resp = client.post("/auth/login", json={"username": "alice", "password": "correct-horse-1"})
    assert resp.status_code == 401
    assert resp.json()["detail"] == "Invalid username or password"


def test_expired_access_token_rejected(client, db_session):
    user = make_user(db_session, username="alice", password="correct-horse-1")
    expired = sign(
        user, iat=datetime.now(timezone.utc) - timedelta(minutes=30), exp=datetime.now(timezone.utc) - timedelta(minutes=1)
    )
    assert client.get("/auth/me", headers=bearer(expired)).status_code == 401


@pytest.mark.parametrize(
    "forged",
    [
        pytest.param({"key": new_key_pair()[0]}, id="signed with another key"),
        pytest.param({"kid": "retired"}, id="unknown key id"),
        pytest.param({"aud": "some-other-app"}, id="wrong audience"),
        pytest.param({"iss": "someone-else"}, id="wrong issuer"),
        pytest.param({"key": "the-public-key-as-an-hmac-secret", "algorithm": "HS256"}, id="HS256, not ES256"),
    ],
)
def test_a_token_the_gateway_did_not_sign_for_sentinel_is_refused(client, db_session, forged):
    user = make_user(db_session, username="alice", password="correct-horse-1")
    assert client.get("/auth/me", headers=bearer(sign(user, **forged))).status_code == 401


def test_the_access_token_is_es256_and_carries_the_roles_permissions(client, db_session):
    make_user(db_session, username="olive", role="operator")
    token = client.post("/auth/login", json={"username": "olive", "password": "correct-horse-1"}).json()["access_token"]

    assert jwt.get_unverified_header(token) == {"alg": "ES256", "kid": "test", "typ": "JWT"}
    claims = jwt.decode(token, options={"verify_signature": False})
    assert claims["iss"] == "sentinel-gateway" and claims["aud"] == "sentinel"
    assert claims["perms"] == ["alerts:acknowledge", "alerts:feedback", "models:view", "monitoring:read"]
    me = client.get("/auth/me", headers=bearer(token)).json()
    assert me["role"] == "operator" and me["permissions"] == claims["perms"]


def test_refresh_rotates_and_returns_working_access_token(client, db_session):
    make_user(db_session, username="alice", password="correct-horse-1")
    client.post("/auth/login", json={"username": "alice", "password": "correct-horse-1"})
    old_refresh_cookie = client.cookies.get("refresh")

    resp = client.post("/auth/refresh")
    assert resp.status_code == 200
    new_access_token = resp.json()["access_token"]
    assert client.cookies.get("refresh") != old_refresh_cookie

    me = client.get("/auth/me", headers={"Authorization": f"Bearer {new_access_token}"})
    assert me.status_code == 200
    assert me.json()["username"] == "alice"


def test_replaying_revoked_refresh_token_revokes_whole_chain(client, db_session):
    make_user(db_session, username="alice", password="correct-horse-1")
    client.post("/auth/login", json={"username": "alice", "password": "correct-horse-1"})
    stolen_old_cookie = client.cookies.get("refresh")

    # Legitimate rotation.
    client.post("/auth/refresh")
    current_cookie = client.cookies.get("refresh")

    # Now replay the token that was already rotated away (simulating theft).
    client.cookies.set("refresh", stolen_old_cookie)
    resp = client.post("/auth/refresh")
    assert resp.status_code == 401

    # The legitimate, newer token must now be dead too.
    client.cookies.set("refresh", current_cookie)
    resp = client.post("/auth/refresh")
    assert resp.status_code == 401


def test_logout_revokes_current_session(client, db_session):
    make_user(db_session, username="alice", password="correct-horse-1")
    client.post("/auth/login", json={"username": "alice", "password": "correct-horse-1"})

    resp = client.post("/auth/logout")
    assert resp.status_code == 204

    resp = client.post("/auth/refresh")
    assert resp.status_code == 401


def test_logout_all_kills_every_session(client, db_session):
    make_user(db_session, username="alice", password="correct-horse-1")
    login = client.post("/auth/login", json={"username": "alice", "password": "correct-horse-1"})
    token = login.json()["access_token"]

    resp = client.post("/auth/logout-all", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 204

    resp = client.post("/auth/refresh")
    assert resp.status_code == 401


def test_password_change_requires_current_password(client, db_session):
    make_user(db_session, username="alice", password="correct-horse-1")
    login = client.post("/auth/login", json={"username": "alice", "password": "correct-horse-1"})
    token = login.json()["access_token"]

    resp = client.post(
        "/auth/password",
        json={"current_password": "wrong", "new_password": "brand-new-pass-1"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 401


def test_password_change_revokes_other_sessions(client, db_session):
    make_user(db_session, username="alice", password="correct-horse-1")
    login = client.post("/auth/login", json={"username": "alice", "password": "correct-horse-1"})
    token = login.json()["access_token"]

    resp = client.post(
        "/auth/password",
        json={"current_password": "correct-horse-1", "new_password": "brand-new-pass-1"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 204

    resp = client.post("/auth/refresh")
    assert resp.status_code == 401

    resp = client.post("/auth/login", json={"username": "alice", "password": "brand-new-pass-1"})
    assert resp.status_code == 200
    assert resp.json()["user"]["must_change_password"] is False


def test_must_change_password_is_informational_not_a_gate(client, db_session):
    # A pending password change is surfaced to the client but never blocks
    # access -- change-password is a voluntary, self-service action, not a
    # forced gate. (An admin can still choose to call /auth/password.)
    make_user(
        db_session,
        username="alice",
        password="temp-pass-1",
        role="admin",
        must_change_password=True,
    )
    login = client.post("/auth/login", json={"username": "alice", "password": "temp-pass-1"})
    token = login.json()["access_token"]
    assert login.json()["user"]["must_change_password"] is True

    resp = client.get("/admin/users", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200

    resp = client.post(
        "/auth/password",
        json={"current_password": "temp-pass-1", "new_password": "brand-new-pass-1"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 204


def test_non_admin_role_forbidden_from_admin_routes(client, db_session):
    make_user(db_session, username="alice", password="correct-horse-1", role="operator")
    login = client.post("/auth/login", json={"username": "alice", "password": "correct-horse-1"})
    token = login.json()["access_token"]

    resp = client.get("/admin/users", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 403


def test_a_token_that_is_not_an_access_token_is_refused(client, db_session):
    user = make_user(db_session, username="alice", password="correct-horse-1")
    assert client.get("/auth/me", headers=bearer(sign(user, typ="refresh"))).status_code == 401


def test_refresh_with_a_token_the_gateway_never_issued_is_refused(client):
    client.cookies.set("refresh", "not-a-token-we-issued")

    resp = client.post("/auth/refresh")

    assert resp.status_code == 401 and resp.json()["detail"] == "Invalid session"


def test_an_expired_refresh_token_is_refused(client, db_session):
    make_user(db_session, username="alice", password="correct-horse-1")
    client.post("/auth/login", json={"username": "alice", "password": "correct-horse-1"})
    db_session.query(RefreshToken).update({"expires_at": datetime.now(timezone.utc) - timedelta(minutes=1)})
    db_session.commit()

    resp = client.post("/auth/refresh")

    assert resp.status_code == 401 and resp.json()["detail"] == "Session expired"


def test_a_deactivated_users_refresh_token_is_refused(client, db_session):
    user = make_user(db_session, username="alice", password="correct-horse-1")
    client.post("/auth/login", json={"username": "alice", "password": "correct-horse-1"})
    user.is_active = False
    db_session.commit()

    resp = client.post("/auth/refresh")

    assert resp.status_code == 401 and resp.json()["detail"] == "Invalid session"


def test_login_attempts_are_logged_on_success_and_failure(client, db_session):
    make_user(db_session, username="alice", password="correct-horse-1")
    client.post("/auth/login", json={"username": "alice", "password": "wrong"})
    client.post("/auth/login", json={"username": "alice", "password": "correct-horse-1"})

    attempts = db_session.query(LoginAttempt).filter(LoginAttempt.username == "alice").all()
    assert len(attempts) == 2
    assert sorted(a.succeeded for a in attempts) == [False, True]


def _fail(client, username="alice", times=1):
    return [client.post("/auth/login", json={"username": username, "password": "wrong"}) for _ in range(times)][-1]


def test_the_fifth_failure_in_the_window_locks_the_account(client, db_session):
    make_user(db_session, username="alice", password="correct-horse-1")

    assert _fail(client, times=4).status_code == 401
    fifth = _fail(client)

    assert fifth.status_code == 423
    retry_after = fifth.json()["detail"]["retry_after"]
    assert 0 < retry_after <= config.LOCKOUT_WINDOW_MIN * 60


def test_a_locked_account_refuses_the_right_password_too(client, db_session):
    make_user(db_session, username="alice", password="correct-horse-1")
    _fail(client, times=5)

    resp = client.post("/auth/login", json={"username": "alice", "password": "correct-horse-1"})

    assert resp.status_code == 423
    # Attempts while locked aren't counted, so they can't extend the lock.
    assert db_session.query(LoginAttempt).filter(LoginAttempt.username == "alice").count() == 5


def test_the_lock_lifts_once_the_failures_age_out_of_the_window(client, db_session):
    make_user(db_session, username="alice", password="correct-horse-1")
    _fail(client, times=5)
    db_session.query(LoginAttempt).update(
        {"created_at": datetime.now(timezone.utc) - timedelta(minutes=config.LOCKOUT_WINDOW_MIN + 1)}
    )
    db_session.commit()

    assert client.post("/auth/login", json={"username": "alice", "password": "correct-horse-1"}).status_code == 200


def test_a_successful_login_resets_the_failure_count(client, db_session):
    make_user(db_session, username="alice", password="correct-horse-1")
    _fail(client, times=4)
    client.post("/auth/login", json={"username": "alice", "password": "correct-horse-1"})

    assert _fail(client).status_code == 401


def test_a_session_ended_on_purpose_does_not_take_the_others_down(app, client, db_session):
    # Unlike a rotated token replayed (theft), an ended session's cookie is
    # simply refused: the user's other devices stay signed in.
    from fastapi.testclient import TestClient

    make_user(db_session, username="alice", password="correct-horse-1")
    client.post("/auth/login", json={"username": "alice", "password": "correct-horse-1"})
    with TestClient(app) as laptop:
        laptop.post("/auth/login", json={"username": "alice", "password": "correct-horse-1"})
        ended = laptop.cookies.get("refresh")
        laptop.post("/auth/logout")
        laptop.cookies.set("refresh", ended)

        replay = laptop.post("/auth/refresh")

    assert replay.status_code == 401 and replay.json()["detail"] == "Session ended"
    assert client.post("/auth/refresh").status_code == 200
