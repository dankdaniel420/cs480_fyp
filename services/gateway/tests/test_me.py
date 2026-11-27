"""
Profile and settings: self-service on the token's own sub. Profile, server-side
preferences with role defaults, sessions, and the in-app inbox.
"""

import uuid

import pytest
from app.models import AuditEvent, Notification, User, UserPreferences
from conftest import bearer, login, make_user, sign
from fastapi.testclient import TestClient


def _prefs(client, headers) -> dict:
    resp = client.get("/me/preferences", headers=headers)
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_profile_shows_who_i_am_and_my_previous_sign_in(client, db_session):
    make_user(db_session, username="olive", role="operator", name="Olive Ops", email="olive@example.com")
    first = login(client, "olive")
    assert client.get("/me/profile", headers=first).json()["last_sign_in_at"] is None

    profile = client.get("/me/profile", headers=login(client, "olive")).json()

    assert (profile["username"], profile["name"], profile["email"], profile["role"]) == (
        "olive",
        "Olive Ops",
        "olive@example.com",
        "operator",
    )
    assert profile["permissions"] == ["alerts:acknowledge", "alerts:feedback", "models:view", "monitoring:read"]
    assert profile["last_sign_in_at"] is not None


@pytest.mark.parametrize(
    ("role", "events", "allowed"),
    [
        ("viewer", ["alert.confirmed"], ["alert.confirmed", "alert.inconclusive", "alert.acknowledged"]),
        ("operator", ["alert.confirmed"], ["alert.confirmed", "alert.inconclusive", "alert.acknowledged"]),
        (
            "admin",
            ["alert.confirmed", "threshold.changed"],
            ["alert.confirmed", "alert.inconclusive", "alert.acknowledged", "threshold.changed"],
        ),
    ],
)
def test_role_defaults_apply_until_the_first_save(client, db_session, role, events, allowed):
    make_user(db_session, username="u", role=role)

    prefs = _prefs(client, login(client, "u"))

    assert (prefs["theme"], prefs["timezone"]) == ("system", None)
    assert prefs["notifications"]["events"] == events
    assert prefs["notifications"]["channels"] == {"in_app": True, "email": False}
    assert prefs["allowed_events"] == allowed
    assert db_session.query(UserPreferences).count() == 0


def test_a_partial_update_leaves_the_rest_alone(client, db_session):
    make_user(db_session, username="u", role="admin")
    headers = login(client, "u")

    client.patch("/me/preferences", json={"theme": "dark"}, headers=headers)
    client.patch("/me/preferences", json={"timezone": "Asia/Singapore"}, headers=headers)
    client.patch("/me/preferences", json={"notifications": {"events": ["alert.inconclusive"]}}, headers=headers)
    prefs = _prefs(client, headers)

    assert (prefs["theme"], prefs["timezone"]) == ("dark", "Asia/Singapore")
    assert prefs["notifications"]["events"] == ["alert.inconclusive"]
    assert prefs["notifications"]["channels"] == {"in_app": True, "email": False}

    # null means "use the browser's zone" again.
    assert client.patch("/me/preferences", json={"timezone": None}, headers=headers).json()["timezone"] is None


def test_preferences_follow_the_user_to_another_browser(app, client, db_session):
    make_user(db_session, username="u")
    client.patch("/me/preferences", json={"theme": "dark", "timezone": "Europe/Zurich"}, headers=login(client, "u"))

    with TestClient(app) as laptop_b:
        prefs = _prefs(laptop_b, login(laptop_b, "u"))

    assert (prefs["theme"], prefs["timezone"]) == ("dark", "Europe/Zurich")


@pytest.mark.parametrize(
    ("body", "message"),
    [
        ({"timezone": "Mars/Olympus_Mons"}, "Unknown timezone"),
        ({"theme": "neon"}, "theme"),
        ({"notifications": {"events": ["threshold.changed"]}}, "Your role can't subscribe to: threshold.changed"),
        ({"notifications": {"events": ["alert.everything"]}}, "unknown events"),
        ({"notifications": {"channels": {"in_app": True, "email": True}}}, "no email address on file"),
        ({"notifications": {"quiet_hours": {"enabled": True, "start": "25:00", "end": "07:00"}}}, "HH:MM"),
        ({"notifications": {"digest_at": "7am"}}, "HH:MM"),
        ({"notifications": {"carrier_pigeon": True}}, "notifications"),
        ({"email": "me@example.com"}, "email"),
    ],
    ids=[
        "bad zone",
        "bad theme",
        "forbidden event",
        "unknown event",
        "email, no address",
        "bad quiet hours",
        "bad digest time",
        "unknown notification field",
        "self-set email",
    ],
)
def test_bad_preferences_are_a_422_and_change_nothing(client, db_session, body, message):
    make_user(db_session, username="vic", role="viewer")
    headers = login(client, "vic")

    resp = client.patch("/me/preferences", json=body, headers=headers)

    assert resp.status_code == 422 and message in resp.text
    assert db_session.query(UserPreferences).count() == 0


def test_email_can_be_switched_on_once_an_admin_adds_an_address(client, db_session):
    make_user(db_session, username="olive", role="operator", email="olive@example.com")

    resp = client.patch(
        "/me/preferences", json={"notifications": {"channels": {"in_app": True, "email": True}}}, headers=login(client, "olive")
    )

    assert resp.status_code == 200 and resp.json()["notifications"]["channels"]["email"] is True


def test_a_demoted_admin_stops_seeing_threshold_events_without_an_edit(client, db_session):
    admin = make_user(db_session, username="ada", role="admin")
    client.patch(
        "/me/preferences",
        json={"notifications": {"events": ["alert.confirmed", "threshold.changed"]}},
        headers=login(client, "ada"),
    )
    admin.role = "operator"
    db_session.commit()

    prefs = _prefs(client, login(client, "ada"))

    assert prefs["notifications"]["events"] == ["alert.confirmed"]
    assert "threshold.changed" not in prefs["allowed_events"]


def test_my_sessions_list_marks_this_device_and_ends_another(app, client, db_session):
    make_user(db_session, username="u")
    here = login(client, "u")
    with TestClient(app) as other_device:
        login(other_device, "u")
        sessions = client.get("/me/sessions", headers=here).json()
        other = next(s for s in sessions if not s["current"])

        assert len(sessions) == 2 and sum(s["current"] for s in sessions) == 1
        assert client.delete(f"/me/sessions/{other['id']}", headers=here).status_code == 204
        assert other_device.post("/auth/refresh").status_code == 401

    assert [s["current"] for s in client.get("/me/sessions", headers=here).json()] == [True]
    (event,) = db_session.query(AuditEvent).filter(AuditEvent.action == "session.revoke").all()
    assert event.target_id == other["id"] and event.actor_username == "u"


def test_someone_elses_session_or_a_spent_one_is_a_404(app, client, db_session):
    make_user(db_session, username="u")
    make_user(db_session, username="mallory")
    with TestClient(app) as theirs:
        theirs_id = client.get("/me/sessions", headers=login(theirs, "u")).json()[0]["id"]
    mine = login(client, "mallory")

    assert client.delete(f"/me/sessions/{theirs_id}", headers=mine).status_code == 404
    assert client.delete(f"/me/sessions/{uuid.uuid4()}", headers=mine).status_code == 404
    own = client.get("/me/sessions", headers=mine).json()[0]["id"]
    client.delete(f"/me/sessions/{own}", headers=mine)
    assert client.delete(f"/me/sessions/{own}", headers=mine).status_code == 404


def test_password_changes_and_signing_out_everywhere_are_audited(client, db_session):
    make_user(db_session, username="u")
    headers = login(client, "u")

    client.post("/auth/password", json={"current_password": "wrong-one", "new_password": "brand-new-pass-1"}, headers=headers)
    client.post(
        "/auth/password", json={"current_password": "correct-horse-1", "new_password": "brand-new-pass-1"}, headers=headers
    )
    client.post("/auth/logout-all", headers=headers)

    events = [(e.action, e.outcome) for e in db_session.query(AuditEvent).order_by(AuditEvent.occurred_at)]
    assert events == [
        ("auth.password_change", "failed"),
        ("auth.password_change", "success"),
        ("session.revoke_all", "success"),
    ]


def test_a_deactivated_user_gets_nothing_from_me_even_with_a_live_token(client, db_session):
    gone = make_user(db_session, username="gone", is_active=False)

    assert client.get("/me/profile", headers=bearer(sign(gone))).status_code == 401


def _notify(db_session, user, title="Alert confirmed on srv-1", **kwargs):
    item = Notification(
        user_id=user.id, event="alert.confirmed", subject_id=str(uuid.uuid4()), title=title, body="b", link="/judge", **kwargs
    )
    db_session.add(item)
    db_session.commit()
    return item


def test_the_inbox_is_mine_newest_first_and_can_be_marked_read(client, db_session):
    me = make_user(db_session, username="u")
    them = make_user(db_session, username="them")
    first, second = _notify(db_session, me, "first"), _notify(db_session, me, "second")
    theirs = _notify(db_session, them, "theirs")
    headers = login(client, "u")

    assert [n["title"] for n in client.get("/me/notifications", headers=headers).json()] == ["second", "first"]
    assert client.get("/me/notifications/unread-count", headers=headers).json() == {"unread": 2}

    read = client.post(f"/me/notifications/{first.id}/read", headers=headers)
    assert read.status_code == 200 and read.json()["read_at"] is not None
    assert client.post(f"/me/notifications/{first.id}/read", headers=headers).json()["read_at"] == read.json()["read_at"]
    assert [n["title"] for n in client.get("/me/notifications", params={"unread": True}, headers=headers).json()] == ["second"]
    assert client.post(f"/me/notifications/{theirs.id}/read", headers=headers).status_code == 404

    assert client.post("/me/notifications/read-all", headers=headers).json() == {"unread": 0}
    assert client.get("/me/notifications/unread-count", headers=headers).json() == {"unread": 0}
    db_session.refresh(theirs)
    assert theirs.read_at is None and second.id


def test_an_admin_sets_changes_and_clears_a_users_email_with_an_audit_trail(client, db_session):
    make_user(db_session, username="root", role="admin")
    headers = login(client, "root")
    created = client.post(
        "/admin/users", json={"username": "bob", "name": "Bob", "email": "Bob@Example.com"}, headers=headers
    ).json()
    bob_id = created["user"]["id"]

    changed = client.patch(f"/admin/users/{bob_id}", json={"email": "bob@sentinel.example.org"}, headers=headers)
    kept = client.patch(f"/admin/users/{bob_id}", json={"role": "operator"}, headers=headers)
    cleared = client.patch(f"/admin/users/{bob_id}", json={"email": None}, headers=headers)

    assert db_session.get(User, uuid.UUID(bob_id)).email is None
    assert changed.json()["email"] == "bob@sentinel.example.org" and kept.json()["email"] == "bob@sentinel.example.org"
    assert cleared.status_code == 200
    update = db_session.query(AuditEvent).filter(AuditEvent.action == "user.update").order_by(AuditEvent.occurred_at).first()
    assert (update.detail["before"]["email"], update.detail["after"]["email"]) == (
        "bob@example.com",
        "bob@sentinel.example.org",
    )


def test_an_email_belongs_to_one_user_and_must_be_an_address(client, db_session):
    make_user(db_session, username="root", role="admin", email="root@example.com")
    bob = make_user(db_session, username="bob")
    headers = login(client, "root")

    taken = client.post("/admin/users", json={"username": "x", "name": "X", "email": "ROOT@example.com"}, headers=headers)
    taken_on_update = client.patch(f"/admin/users/{bob.id}", json={"email": "root@example.com"}, headers=headers)
    own_again = client.patch(f"/admin/users/{bob.id}", json={"email": "bob@example.com"}, headers=headers)
    bad = client.patch(f"/admin/users/{bob.id}", json={"email": "not-an-address"}, headers=headers)

    assert taken.status_code == 409 and taken_on_update.status_code == 409
    assert own_again.status_code == 200
    assert client.patch(f"/admin/users/{bob.id}", json={"email": "bob@example.com"}, headers=headers).status_code == 200
    assert bad.status_code == 422
