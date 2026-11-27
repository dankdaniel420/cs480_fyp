"""
The notifier worker against the real gateway database and a scripted judge:
who gets what, exactly once, across restarts, replays and two workers.
"""

import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from app import config, notifier
from app.db import SessionLocal
from app.models import AuditEvent, Notification, NotificationDelivery, NotifierCursor, UserPreferences
from conftest import make_user


def _ago(seconds: float) -> str:
    return (datetime.now(timezone.utc) - timedelta(seconds=seconds)).isoformat()


class FakeJudge:
    """The judge's read API, as the notifier uses it."""

    def __init__(self) -> None:
        self.verdicts: list[dict] = []
        self.policies: list[dict] = [self.policy(1, changed_by=None, name="system")]
        self.incident_hosts: dict[str, str] = {}
        self.up = True

    def verdict(self, *, verdict="confirmed", host="srv-ldn-014", age_s=60, incident_event=None, muted=False) -> dict:
        item = {
            "id": str(uuid.uuid4()),
            "host": host,
            "verdict": verdict,
            "reason": f"scored 0.9 on {host}",
            "created_at": _ago(age_s),
            "incident_event": incident_event,
            "muted": muted,
        }
        self.verdicts.append(item)
        self.verdicts.sort(key=lambda v: (v["created_at"], v["id"]))
        return item

    @staticmethod
    def policy(version, *, changed_by, name, threshold=0.8, reason="Seeded from JUDGE_CONFIRM_THRESHOLD") -> dict:
        return {
            "version": version,
            "policy": {"confirm_threshold": threshold},
            "changed_by": changed_by,
            "changed_by_name": name,
            "reason": reason,
        }

    def handle(self, request: httpx.Request) -> httpx.Response:
        if not self.up:
            raise httpx.ConnectError("connection refused", request=request)
        path = request.url.path
        if path == "/verdicts":
            created_at, last_id = request.url.params["after"].rsplit(",", 1)
            after = (datetime.fromisoformat(created_at), last_id)
            newer = [v for v in self.verdicts if (datetime.fromisoformat(v["created_at"]), v["id"]) > after]
            return httpx.Response(200, json=newer)
        if path.startswith("/verdicts/"):
            found = [v for v in self.verdicts if v["id"] == path.rsplit("/", 1)[1]]
            return httpx.Response(200, json=found[0]) if found else httpx.Response(404, json={"error": {"code": "not_found"}})
        if path.startswith("/incidents/"):
            host = self.incident_hosts.get(path.rsplit("/", 1)[1])
            return httpx.Response(200, json={"incident": {"host": host}}) if host else httpx.Response(404)
        if path == "/policy":
            return httpx.Response(200, json=self.policies[-1])
        if path == "/policy/history":
            return httpx.Response(200, json=list(reversed(self.policies)))
        return httpx.Response(404)


@pytest.fixture
def judge(monkeypatch):
    monkeypatch.setattr(config, "NOTIFIER_SETTLE_S", 5)
    fake = FakeJudge()
    with httpx.Client(base_url="http://judge", transport=httpx.MockTransport(fake.handle)) as client:
        fake.client = client
        yield fake


def _run(judge) -> int:
    return notifier.run_once(judge.client)


def _start(db_session) -> None:
    """A worker that started an hour ago: everything from then on is new."""
    db_session.add(NotifierCursor(name="verdicts", position=f"{_ago(3600)},00000000-0000-0000-0000-000000000000"))
    db_session.commit()


def _inbox(db_session, user) -> list[Notification]:
    db_session.expire_all()
    return db_session.query(Notification).filter(Notification.user_id == user.id).order_by(Notification.created_at).all()


def _subscribe(db_session, user, *events, in_app=True):
    db_session.add(
        UserPreferences(user_id=user.id, notifications={"events": list(events), "channels": {"in_app": in_app, "email": False}})
    )
    db_session.commit()


def test_a_first_run_starts_from_now_and_replays_no_history(db_session, judge):
    viewer = make_user(db_session, username="vic", role="viewer")
    judge.verdict(age_s=3600)

    assert _run(judge) == 0
    assert _inbox(db_session, viewer) == []
    assert {c.name for c in db_session.query(NotifierCursor)} == {"verdicts", "policy", "acknowledgements", "assignments"}


def test_a_confirmed_verdict_reaches_everyone_subscribed_by_default(db_session, judge):
    viewer, operator, admin = (make_user(db_session, username=r, role=r) for r in ("viewer", "operator", "admin"))
    _start(db_session)
    confirmed = judge.verdict(host="srv-ldn-014")
    judge.verdict(verdict="inconclusive", host="srv-ldn-015")

    assert _run(judge) == 3
    for user in (viewer, operator, admin):
        (item,) = _inbox(db_session, user)
        assert (item.event, item.subject_id, item.title) == (
            "alert.confirmed",
            confirmed["id"],
            "Alert confirmed on srv-ldn-014",
        )
        assert item.link == f"/judge/{confirmed['id']}" and item.read_at is None


def test_only_users_who_chose_inconclusive_hear_about_it(db_session, judge):
    keen = make_user(db_session, username="keen", role="operator")
    quiet = make_user(db_session, username="quiet", role="operator")
    _subscribe(db_session, keen, "alert.inconclusive")
    _start(db_session)
    judge.verdict(verdict="inconclusive", host="srv-9")

    _run(judge)

    assert [i.title for i in _inbox(db_session, keen)] == ["Inconclusive alert on srv-9"]
    assert _inbox(db_session, quiet) == []


def test_inactive_users_and_in_app_off_get_nothing(db_session, judge):
    gone = make_user(db_session, username="gone", is_active=False)
    muted = make_user(db_session, username="muted")
    _subscribe(db_session, muted, "alert.confirmed", in_app=False)
    _start(db_session)
    judge.verdict()

    assert _run(judge) == 0
    assert _inbox(db_session, gone) == [] and _inbox(db_session, muted) == []


def test_the_cursor_survives_a_restart_so_nothing_arrives_twice(db_session, judge):
    viewer = make_user(db_session, username="vic")
    _start(db_session)
    judge.verdict()

    _run(judge)
    _run(judge)  # a restarted worker reads the same cursor

    assert len(_inbox(db_session, viewer)) == 1


def test_a_replayed_batch_is_a_no_op(db_session, judge):
    viewer = make_user(db_session, username="vic")
    _start(db_session)
    start = db_session.query(NotifierCursor).filter(NotifierCursor.name == "verdicts").one().position
    judge.verdict()
    _run(judge)
    # A crash after sending but before the cursor moved would replay this batch.
    db_session.query(NotifierCursor).filter(NotifierCursor.name == "verdicts").update({"position": start})
    db_session.commit()

    assert _run(judge) == 0
    assert len(_inbox(db_session, viewer)) == 1
    assert db_session.query(NotificationDelivery).count() == 1


def test_repeats_of_an_incident_are_silent_and_escalations_say_so(db_session, judge):
    viewer = make_user(db_session, username="vic")
    _start(db_session)
    judge.verdict(incident_event="opened", age_s=120)
    for age in (110, 100, 90):
        judge.verdict(incident_event="repeat", age_s=age)
    judge.verdict(incident_event="escalated", age_s=80)

    assert _run(judge) == 2
    assert [item.title for item in _inbox(db_session, viewer)] == [
        "Alert confirmed on srv-ldn-014",
        "Alert escalated on srv-ldn-014",
    ]
    # The repeats were read past, not left to come round again.
    assert _run(judge) == 0


def test_a_muted_verdict_notifies_nobody_and_an_unmuted_confirmed_one_still_does(db_session, judge):
    viewer = make_user(db_session, username="vic")
    keen = make_user(db_session, username="keen", role="operator")
    _subscribe(db_session, keen, "alert.inconclusive", "alert.confirmed")
    _start(db_session)
    # A snoozed host: an inconclusive alert and an escalation, both muted.
    judge.verdict(verdict="inconclusive", host="srv-snoozed", incident_event="opened", muted=True, age_s=120)
    judge.verdict(incident_event="escalated", host="srv-snoozed", muted=True, age_s=110)
    # A confirmed alert broke through the snooze, so the judge stored it unmuted.
    through = judge.verdict(incident_event="opened", host="srv-snoozed", muted=False, age_s=100)

    assert _run(judge) == 2  # the broken-through alert, to each of the two users
    for user in (viewer, keen):
        (item,) = _inbox(db_session, user)
        assert (item.event, item.subject_id) == ("alert.confirmed", through["id"])
    # The muted ones were read past, not left to come round again.
    assert _run(judge) == 0


def test_an_old_judge_without_the_muted_field_still_notifies(db_session, judge):
    viewer = make_user(db_session, username="vic")
    _start(db_session)
    item = judge.verdict(incident_event="opened")
    del item["muted"]

    assert _run(judge) == 1
    assert len(_inbox(db_session, viewer)) == 1


def test_a_verdict_younger_than_the_settle_window_waits_for_the_next_poll(db_session, judge):
    viewer = make_user(db_session, username="vic")
    _start(db_session)
    judge.verdict(age_s=60)
    fresh = judge.verdict(age_s=0)

    _run(judge)
    cursor = db_session.query(NotifierCursor).filter(NotifierCursor.name == "verdicts").one()

    assert len(_inbox(db_session, viewer)) == 1 and fresh["id"] not in cursor.position


def test_threshold_changes_go_to_other_admins_only(db_session, judge):
    ada = make_user(db_session, username="ada", role="admin")
    bea = make_user(db_session, username="bea", role="admin")
    olive = make_user(db_session, username="olive", role="operator")
    _run(judge)
    judge.policies.append(
        judge.policy(2, changed_by=str(ada.id), name="Ada", threshold=0.75, reason="align with the FPR target")
    )

    assert _run(judge) == 1
    (item,) = _inbox(db_session, bea)
    assert item.title == "Thresholds changed by Ada" and "0.75" in item.body and "align with the FPR target" in item.body
    assert item.link == "/thresholds"
    assert _inbox(db_session, ada) == [] and _inbox(db_session, olive) == []


def test_a_demoted_admin_stops_getting_threshold_changes_straight_away(db_session, judge):
    bea = make_user(db_session, username="bea", role="admin")
    _subscribe(db_session, bea, "threshold.changed")
    _run(judge)
    bea.role = "operator"
    db_session.commit()
    judge.policies.append(judge.policy(2, changed_by=str(uuid.uuid4()), name="Ada"))

    _run(judge)

    assert _inbox(db_session, bea) == []


def test_the_seed_policy_is_not_news(db_session, judge):
    bea = make_user(db_session, username="bea", role="admin")
    db_session.add(NotifierCursor(name="policy", position="0"))
    db_session.commit()

    _run(judge)

    assert _inbox(db_session, bea) == []
    assert db_session.query(NotifierCursor).filter(NotifierCursor.name == "policy").one().position == "1"


def _acknowledged(db_session, actor, verdict_id: str, *, note=None, age_s=60):
    db_session.add(
        AuditEvent(
            id=uuid.uuid4(),
            occurred_at=datetime.now(timezone.utc) - timedelta(seconds=age_s),
            actor_id=actor.id,
            actor_username=actor.username,
            actor_role=actor.role,
            action="alert.acknowledge",
            target_type="verdict",
            target_id=verdict_id,
            outcome="success",
            detail={"note": note, "status": 200} if note else {"status": 200},
        )
    )
    db_session.commit()


def test_an_acknowledgement_tells_the_others_who_asked(db_session, judge):
    olive = make_user(db_session, username="olive", role="operator")
    keen = make_user(db_session, username="keen", role="viewer")
    other = make_user(db_session, username="other", role="operator")
    for user in (olive, keen):
        _subscribe(db_session, user, "alert.acknowledged")
    db_session.add(NotifierCursor(name="acknowledgements", position=f"{_ago(3600)},00000000-0000-0000-0000-000000000000"))
    db_session.commit()
    verdict = judge.verdict(host="srv-ldn-014", age_s=600)
    _acknowledged(db_session, olive, verdict["id"], note="on it")
    _acknowledged(db_session, olive, str(uuid.uuid4()))  # a verdict the judge no longer has

    _run(judge)

    first, second = _inbox(db_session, keen)
    assert first.title == "Alert acknowledged by olive" and first.body == "srv-ldn-014: scored 0.9 on srv-ldn-014 — “on it”"
    assert second.body == "An alert"
    assert _inbox(db_session, olive) == [] and _inbox(db_session, other) == []


def _assigned(db_session, actor, incident_id: str, assignee, *, note="your host", age_s=60, outcome="success"):
    db_session.add(
        AuditEvent(
            id=uuid.uuid4(),
            occurred_at=datetime.now(timezone.utc) - timedelta(seconds=age_s),
            actor_id=actor.id,
            actor_username=actor.username,
            actor_role=actor.role,
            action="incident.assign",
            target_type="incident",
            target_id=incident_id,
            outcome=outcome,
            detail={"assignee_id": str(assignee.id), "assignee_name": assignee.name, "note": note, "status": 200},
        )
    )
    db_session.commit()


def _assignment_cursor(db_session) -> None:
    db_session.add(NotifierCursor(name="assignments", position=f"{_ago(3600)},00000000-0000-0000-0000-000000000000"))
    db_session.commit()


def test_an_assignment_rings_the_bell_of_the_assignee_only_and_once(db_session, judge):
    olive = make_user(db_session, username="olive", role="operator")
    ada = make_user(db_session, username="ada", role="admin")
    bystander = make_user(db_session, username="bystander", role="operator")
    _assignment_cursor(db_session)
    incident_id = str(uuid.uuid4())
    judge.incident_hosts[incident_id] = "srv-ldn-014"
    _assigned(db_session, olive, incident_id, ada)

    _run(judge)
    _run(judge)  # the next poll finds nothing new

    (item,) = _inbox(db_session, ada)
    assert (item.event, item.title, item.body) == ("alert.assigned", "olive assigned you srv-ldn-014", "your host")
    assert item.link == f"/judge/incidents/{incident_id}" and item.subject_id
    assert _inbox(db_session, olive) == [] and _inbox(db_session, bystander) == []


def test_an_assignment_reaches_the_assignee_without_a_subscription_to_it(db_session, judge):
    olive = make_user(db_session, username="olive", role="operator")
    ada = make_user(db_session, username="ada", role="admin")
    _subscribe(db_session, ada)  # subscribed to nothing
    _assignment_cursor(db_session)
    _assigned(db_session, olive, str(uuid.uuid4()), ada, note=None)

    _run(judge)

    (item,) = _inbox(db_session, ada)
    assert item.title == "olive assigned you an incident" and item.body == ""  # the judge has no such incident


def test_a_replayed_assignment_batch_is_a_no_op(db_session, judge):
    olive = make_user(db_session, username="olive", role="operator")
    ada = make_user(db_session, username="ada", role="admin")
    _assignment_cursor(db_session)
    _assigned(db_session, olive, str(uuid.uuid4()), ada)
    _run(judge)
    db_session.query(NotifierCursor).filter(
        NotifierCursor.name == "assignments"
    ).one().position = f"{_ago(3600)},00000000-0000-0000-0000-000000000000"
    db_session.commit()

    _run(judge)

    assert len(_inbox(db_session, ada)) == 1


def test_taking_it_yourself_a_failed_write_inactive_and_in_app_off_ring_nothing(db_session, judge):
    olive = make_user(db_session, username="olive", role="operator")
    quiet = make_user(db_session, username="quiet", role="operator")
    gone = make_user(db_session, username="gone", role="operator", is_active=False)
    _subscribe(db_session, quiet, "alert.confirmed", in_app=False)
    _assignment_cursor(db_session)
    _assigned(db_session, olive, str(uuid.uuid4()), olive, note=None)
    _assigned(db_session, olive, str(uuid.uuid4()), quiet)
    _assigned(db_session, olive, str(uuid.uuid4()), gone)
    _assigned(db_session, olive, str(uuid.uuid4()), make_user(db_session, username="bea", role="operator"), outcome="failed")

    assert _run(judge) == 0
    assert db_session.query(Notification).count() == 0


def test_an_assignment_younger_than_the_settle_window_waits(db_session, judge):
    olive = make_user(db_session, username="olive", role="operator")
    ada = make_user(db_session, username="ada", role="admin")
    _assignment_cursor(db_session)
    _assigned(db_session, olive, str(uuid.uuid4()), ada, age_s=0)

    _run(judge)

    assert _inbox(db_session, ada) == []


def test_an_acknowledgement_younger_than_the_settle_window_waits(db_session, judge):
    keen = make_user(db_session, username="keen")
    _subscribe(db_session, keen, "alert.acknowledged")
    db_session.add(NotifierCursor(name="acknowledgements", position=f"{_ago(3600)},00000000-0000-0000-0000-000000000000"))
    db_session.commit()
    _acknowledged(db_session, make_user(db_session, username="olive", role="operator"), str(uuid.uuid4()), age_s=0)

    _run(judge)

    assert _inbox(db_session, keen) == []


def test_a_judge_outage_skips_its_sources_and_loses_nothing(db_session, judge):
    viewer = make_user(db_session, username="vic")
    _start(db_session)
    judge.verdict()
    judge.up = False

    assert _run(judge) == 0
    judge.up = True
    assert _run(judge) == 1
    assert len(_inbox(db_session, viewer)) == 1


def test_what_happens_while_the_first_passes_fail_is_still_delivered(db_session, judge, monkeypatch):
    # Fresh install: the worker is up, but the judge (or the gateway's
    # migrations) isn't ready yet, so its first pass fails.
    monkeypatch.setattr(notifier, "_STARTED", datetime.now(timezone.utc) - timedelta(seconds=60))
    viewer = make_user(db_session, username="vic")
    judge.up = False
    assert _run(judge) == 0

    judge.verdict(age_s=30)
    judge.up = True

    assert _run(judge) == 1
    assert len(_inbox(db_session, viewer)) == 1


def test_two_workers_at_once_deliver_each_item_once(db_session, judge):
    users = [make_user(db_session, username=f"u{i}") for i in range(5)]
    _start(db_session)
    for i in range(10):
        judge.verdict(host=f"srv-{i}")
    barrier = threading.Barrier(2)

    def worker(_):
        barrier.wait()
        return _run(judge)

    with ThreadPoolExecutor(2) as pool:
        created = sum(pool.map(worker, range(2)))

    assert created == 50
    assert all(len(_inbox(db_session, user)) == 10 for user in users)


def test_old_items_are_purged(db_session, judge):
    viewer = make_user(db_session, username="vic")
    old = datetime.now(timezone.utc) - timedelta(days=config.NOTIFICATION_RETENTION_DAYS + 1)
    db_session.add(
        Notification(
            id=uuid.uuid4(),
            user_id=viewer.id,
            event="alert.confirmed",
            subject_id="s",
            title="t",
            body="b",
            link="/",
            created_at=old,
        )
    )
    db_session.add(
        Notification(
            id=uuid.uuid4(), user_id=viewer.id, event="alert.confirmed", subject_id="s2", title="new", body="b", link="/"
        )
    )
    db_session.commit()

    with SessionLocal() as db:
        notifier.purge(db)

    assert [i.title for i in _inbox(db_session, viewer)] == ["new"]


def test_main_runs_a_pass_and_purges(db_session, judge, monkeypatch):
    viewer = make_user(db_session, username="vic")
    _start(db_session)
    judge.verdict()
    real = httpx.Client
    monkeypatch.setattr(notifier.httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(judge.handle), **kw))

    notifier.main(once=True)

    assert len(_inbox(db_session, viewer)) == 1


def test_a_failed_purge_does_not_stop_the_worker(db_session, judge, monkeypatch):
    real = httpx.Client
    monkeypatch.setattr(notifier.httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(judge.handle), **kw))

    def broken(db):
        raise RuntimeError("database restarting")

    monkeypatch.setattr(notifier, "purge", broken)

    notifier.main(once=True)
