import threading
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from app.models import User
from conftest import login, make_user
from fastapi.testclient import TestClient


def _as_admin(client, db_session) -> dict[str, str]:
    make_user(db_session, username="root", password="correct-horse-1", role="admin", name="Root Admin")
    login = client.post("/auth/login", json={"username": "root", "password": "correct-horse-1"})
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def test_an_admin_creates_a_user_who_signs_in_with_the_temporary_password(client, db_session):
    headers = _as_admin(client, db_session)

    resp = client.post("/admin/users", json={"username": "bob", "name": "Bob Ops", "role": "operator"}, headers=headers)

    assert resp.status_code == 201
    created = resp.json()
    assert created["user"]["username"] == "bob" and created["user"]["role"] == "operator"
    assert created["user"]["must_change_password"] is True
    login = client.post("/auth/login", json={"username": "bob", "password": created["temporary_password"]})
    assert login.status_code == 200
    assert [user["username"] for user in client.get("/admin/users", headers=headers).json()] == ["root", "bob"]


def test_creating_a_user_checks_the_role_and_that_the_username_is_free(client, db_session):
    headers = _as_admin(client, db_session)

    bad_role = client.post("/admin/users", json={"username": "bob", "name": "Bob", "role": "superuser"}, headers=headers)
    taken = client.post("/admin/users", json={"username": "root", "name": "Another Root"}, headers=headers)

    assert bad_role.status_code == 422
    assert taken.status_code == 409 and taken.json()["detail"] == "Username already exists"


def test_an_admin_changes_a_users_role(client, db_session):
    headers = _as_admin(client, db_session)
    bob = make_user(db_session, username="bob", password="correct-horse-2")

    changed = client.patch(f"/admin/users/{bob.id}", json={"role": "operator"}, headers=headers)
    bad_role = client.patch(f"/admin/users/{bob.id}", json={"role": "superuser"}, headers=headers)
    nobody = client.patch(f"/admin/users/{uuid.uuid4()}", json={"role": "operator"}, headers=headers)

    assert changed.status_code == 200 and changed.json()["role"] == "operator"
    assert bad_role.status_code == 422
    assert nobody.status_code == 404


def test_deactivating_a_user_ends_the_sessions_they_already_have(client, app, db_session):
    headers = _as_admin(client, db_session)
    bob = make_user(db_session, username="bob", password="correct-horse-2")

    with TestClient(app) as bobs_browser:
        assert bobs_browser.post("/auth/login", json={"username": "bob", "password": "correct-horse-2"}).status_code == 200

        resp = client.patch(f"/admin/users/{bob.id}", json={"is_active": False}, headers=headers)

        assert resp.status_code == 200 and resp.json()["is_active"] is False
        assert bobs_browser.post("/auth/refresh").status_code == 401
        assert bobs_browser.post("/auth/login", json={"username": "bob", "password": "correct-horse-2"}).status_code == 401


def test_an_admin_cant_demote_or_deactivate_themself(client, db_session):
    headers = _as_admin(client, db_session)
    make_user(db_session, username="second", role="admin")
    root = db_session.query(User).filter(User.username == "root").one()

    demote = client.patch(f"/admin/users/{root.id}", json={"role": "operator"}, headers=headers)
    deactivate = client.patch(f"/admin/users/{root.id}", json={"is_active": False}, headers=headers)

    assert demote.status_code == 409 and deactivate.status_code == 409
    db_session.refresh(root)
    assert root.role == "admin" and root.is_active


def test_two_admins_demoting_each_other_at_once_leave_one_admin(app, db_session):
    # Sequentially the self-change guard and the fresh permission check already
    # stop this; the last-admin guard is for the race, where both requests pass
    # the permission check before either commits.
    ada = make_user(db_session, username="ada", role="admin")
    bea = make_user(db_session, username="bea", role="admin")
    with TestClient(app) as first, TestClient(app) as second:
        ada_headers, bea_headers = login(first, "ada"), login(second, "bea")
        barrier = threading.Barrier(2)

        def demote(client, headers, target):
            barrier.wait()
            return client.patch(f"/admin/users/{target.id}", json={"role": "viewer"}, headers=headers).status_code

        with ThreadPoolExecutor(2) as pool:
            statuses = sorted(pool.map(demote, (first, second), (ada_headers, bea_headers), (bea, ada)))

    assert statuses in ([200, 403], [200, 409])
    db_session.expire_all()
    assert db_session.query(User).filter(User.role == "admin", User.is_active).count() == 1


def test_an_admin_can_demote_another_admin_while_one_remains(client, db_session):
    headers = _as_admin(client, db_session)
    other = make_user(db_session, username="other", role="admin")

    assert client.patch(f"/admin/users/{other.id}", json={"is_active": False}, headers=headers).status_code == 200


def test_user_admin_changes_are_audited_with_before_and_after(client, db_session):
    headers = _as_admin(client, db_session)
    bob = make_user(db_session, username="bob")

    client.patch(f"/admin/users/{bob.id}", json={"role": "operator"}, headers=headers)
    created = client.post("/admin/users", json={"username": "carol", "name": "Carol"}, headers=headers).json()

    events = client.get("/admin/audit", headers=headers).json()
    assert events["total"] == 2
    create, update = events["items"]  # newest first
    assert create["action"] == "user.create" and create["target_id"] == created["user"]["id"]
    assert create["detail"] == {"username": "carol", "after": {"role": "viewer", "is_active": True, "email": None}}
    assert update["action"] == "user.update" and update["actor_username"] == "root" and update["actor_role"] == "admin"
    assert update["detail"]["before"] == {"role": "viewer", "is_active": True, "email": None}
    assert update["detail"]["after"] == {"role": "operator", "is_active": True, "email": None}
    # Nothing secret is ever recorded.
    assert created["temporary_password"] not in str(events)


def test_the_audit_log_filters_and_pages_newest_first(client, db_session):
    headers = _as_admin(client, db_session)
    for name in ("bob", "carol", "dave"):
        client.post("/admin/users", json={"username": name, "name": name.title()}, headers=headers)
    make_user(db_session, username="vic")
    client.get("/admin/users", headers=login(client, "vic"))  # a denial is audited too

    page = client.get("/admin/audit", params={"action": "user.create", "limit": 2}, headers=headers).json()
    rest = client.get("/admin/audit", params={"action": "user.create", "limit": 2, "offset": 2}, headers=headers).json()
    denied = client.get("/admin/audit", params={"actor": "vic"}, headers=headers).json()
    future = client.get("/admin/audit", params={"from": "2999-01-01T00:00:00Z"}, headers=headers).json()
    past = client.get("/admin/audit", params={"to": "2000-01-01T00:00:00Z"}, headers=headers).json()
    by_target = client.get(
        "/admin/audit", params={"target_type": "route", "target_id": "GET /admin/users"}, headers=headers
    ).json()

    assert page["total"] == 3 and [e["detail"]["username"] for e in page["items"] + rest["items"]] == ["dave", "carol", "bob"]
    assert [(e["action"], e["outcome"], e["detail"]) for e in denied["items"]] == [
        ("authz.denied", "denied", {"permission": "users:manage"})
    ]
    assert future["total"] == 0 and past["total"] == 0
    assert by_target["total"] == 1


def test_the_audit_table_refuses_updates_and_deletes(client, db_session):
    from sqlalchemy import text
    from sqlalchemy.exc import DBAPIError

    headers = _as_admin(client, db_session)
    client.post("/admin/users", json={"username": "bob", "name": "Bob"}, headers=headers)

    for statement in ("UPDATE audit_events SET outcome = 'failed'", "DELETE FROM audit_events"):
        with pytest.raises(DBAPIError, match="append-only"):
            db_session.execute(text(statement))
        db_session.rollback()


def test_the_last_active_admin_guard_holds_even_past_the_other_checks(db_session):
    # Unreachable through HTTP without the race above, so call the route body
    # directly, as the request that lost the race would reach it.
    from app.routers.admin import update_user
    from app.schemas import AdminUserUpdate
    from fastapi import HTTPException

    last = make_user(db_session, username="last", role="admin")
    for change in (AdminUserUpdate(role="operator"), AdminUserUpdate(is_active=False)):
        with pytest.raises(HTTPException) as refused:
            update_user(last.id, change, request=None, claims={"sub": str(uuid.uuid4())}, db=db_session)
        assert refused.value.status_code == 409
        db_session.rollback()
