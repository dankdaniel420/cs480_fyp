"""
The same endpoints against a real Postgres. Skipped unless TEST_DATABASE_URL
points at a scratch database (compose runs one on :5433).
"""

import os
import uuid
from datetime import datetime, timedelta, timezone

import pytest

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not TEST_DATABASE_URL, reason="TEST_DATABASE_URL not set")


def _ensure_database_exists(url: str) -> None:
    """Create the scratch database if it isn't there yet, like the deploy's would be."""
    from sqlalchemy import create_engine, text
    from sqlalchemy.engine import make_url

    target = make_url(url)
    admin = create_engine(target.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        exists = conn.execute(text("SELECT 1 FROM pg_database WHERE datname = :name"), {"name": target.database}).scalar()
        if not exists:
            conn.execute(text(f'CREATE DATABASE "{target.database}"'))
    admin.dispose()


@pytest.fixture()
def pg_client(monkeypatch):
    """A judge app wired to Postgres, with the app modules reimported fresh."""
    import sys

    _ensure_database_exists(TEST_DATABASE_URL)
    monkeypatch.setenv("DATABASE_URL", TEST_DATABASE_URL)
    for name in [m for m in list(sys.modules) if m == "app" or m.startswith("app.")]:
        del sys.modules[name]

    from alembic import command
    from alembic.config import Config
    from app.main import create_app
    from app.repositories import build_repository
    from app.repositories.postgres import PostgresJudgeResultRepository
    from fastapi.testclient import TestClient

    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    alembic_cfg = Config(os.path.join(root, "alembic.ini"))
    alembic_cfg.set_main_option("script_location", os.path.join(root, "migrations"))
    command.upgrade(alembic_cfg, "head")

    repository = build_repository()
    assert isinstance(repository, PostgresJudgeResultRepository)
    repository.clear()

    # Feedback writes need a verified actor; simulate one, as the in-memory
    # contract tests do.
    from app.api.deps import get_current_actor
    from app.core.security import FEEDBACK_PERMISSION, Actor

    application = create_app()
    application.dependency_overrides[get_current_actor] = lambda: Actor(
        id="u-ops-1", name="Olive Ops", permissions=frozenset({FEEDBACK_PERMISSION})
    )
    with TestClient(application) as client:
        yield client
    repository.clear()


def test_verdicts_survive_a_new_client(pg_client):
    created = pg_client.post(
        "/submit",
        json={
            "host": "srv-ldn-014",
            "source_service": "detection",
            "source_id": "det-9001",
            "score": 0.91,
        },
    ).json()

    assert pg_client.get(f"/verdicts/{created['id']}").json() == created
    assert pg_client.get("/verdicts").json() == [created]


def test_readiness_checks_the_database(pg_client):
    assert pg_client.get("/health/ready").json()["status"] == "ready"


def test_newest_first_from_the_database(pg_client):
    for i in range(3):
        pg_client.post(
            "/submit",
            json={
                "host": f"srv-{i}",
                "source_service": "prediction",
                "source_id": f"pred-{i}",
                "score": 0.4,
            },
        )

    hosts = [v["host"] for v in pg_client.get("/verdicts").json()]
    assert hosts == ["srv-2", "srv-1", "srv-0"]


def test_the_database_refuses_a_false_positive_verdict(pg_client):
    # Migration 0003: only the user will decide a false positive, so the table no longer takes one.
    from app.db.session import get_session_factory
    from sqlalchemy import text
    from sqlalchemy.exc import IntegrityError

    with get_session_factory()() as session:
        with pytest.raises(IntegrityError):
            session.execute(
                text(
                    "INSERT INTO judge_results (id, host, verdict, reason, confidence, source_service, source_id) "
                    "VALUES (gen_random_uuid(), 'srv-1', 'false_positive', 'r', 0.9, 'detection', 'd-1')"
                )
            )
            session.commit()


def test_the_database_accepts_every_source(pg_client):
    # The API literal and the table's check constraint (migration 0002) must agree.
    for source in ("detection", "prediction", "forecasting"):
        response = pg_client.post(
            "/submit", json={"host": "srv-1", "source_service": source, "source_id": f"{source}-1", "score": 0.9}
        )
        assert response.status_code == 201, response.text


# --- SCRUM-191 feedback -------------------------------------------------------


def _submit(pg_client, *, host: str = "srv-ldn-014", **change) -> dict:
    response = pg_client.post(
        "/submit",
        json={"host": host, "source_service": "detection", "source_id": f"det-{host}", "score": 0.91, **change},
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_feedback_survives_a_new_client(pg_client):
    verdict = _submit(pg_client)

    created = pg_client.post(f"/verdicts/{verdict['id']}/feedback", json={"label": "real_incident", "note": "stored"}).json()

    assert created["revision"] == 1
    read_back = pg_client.get(f"/verdicts/{verdict['id']}/feedback").json()["feedback"]
    assert read_back["note"] == "stored"
    assert read_back["actor_id"] == "u-ops-1"


def test_postgres_relabel_keeps_history(pg_client):
    verdict = _submit(pg_client)
    path = f"/verdicts/{verdict['id']}/feedback"

    pg_client.post(path, json={"label": "false_alarm", "note": "looked fine"})
    second = pg_client.post(path, json={"label": "real_incident"}).json()

    assert second["revision"] == 2
    history = pg_client.get(f"{path}/history").json()
    assert [(h["revision"], h["label"]) for h in history] == [(1, "false_alarm"), (2, "real_incident")]


def test_postgres_identical_retry_is_idempotent(pg_client):
    verdict = _submit(pg_client)
    path = f"/verdicts/{verdict['id']}/feedback"
    payload = {"label": "real_incident", "note": "same"}

    first = pg_client.post(path, json=payload).json()
    second = pg_client.post(path, json=payload).json()

    # Compare the decision, not the timestamp string: Postgres returns the same
    # instant in the session timezone, which differs from the freshly built
    # UTC value on the first response.
    assert (first["revision"], first["label"], first["note"], first["actor_id"]) == (
        second["revision"],
        second["label"],
        second["note"],
        second["actor_id"],
    )
    assert first["revision"] == 1
    assert len(pg_client.get(f"{path}/history").json()) == 1


def test_concurrent_relabels_serialise(pg_client):
    from concurrent.futures import ThreadPoolExecutor

    from app.core.security import Actor
    from app.repositories import build_repository

    verdict = _submit(pg_client)
    repository = build_repository()

    def relabel(i: int):
        return repository.upsert_feedback(
            uuid.UUID(verdict["id"]),
            label="real_incident",
            note=f"note-{i}",
            actor=Actor(id=f"u-{i}", name=f"Op {i}"),
        )

    with ThreadPoolExecutor(max_workers=6) as pool:
        records = list(pool.map(relabel, range(6)))

    history = repository.feedback_history(uuid.UUID(verdict["id"]))
    assert [entry.revision for entry in history] == [1, 2, 3, 4, 5, 6]
    assert {record.revision for record in records} == {1, 2, 3, 4, 5, 6}


def test_deleting_a_verdict_removes_its_feedback(pg_client):
    from app.db.session import get_session_factory
    from sqlalchemy import text

    verdict = _submit(pg_client)
    pg_client.post(f"/verdicts/{verdict['id']}/feedback", json={"label": "false_alarm"})
    verdict_id = uuid.UUID(verdict["id"])

    with get_session_factory()() as session:
        session.execute(text("DELETE FROM judge_results WHERE id = :id"), {"id": verdict_id})
        session.commit()

    assert pg_client.get(f"/verdicts/{verdict_id}/feedback").status_code == 404
    with get_session_factory()() as session:
        assert session.execute(text("SELECT count(*) FROM verdict_feedback")).scalar() == 0
        assert session.execute(text("SELECT count(*) FROM verdict_feedback_history")).scalar() == 0


# --- Roles and permissions: acknowledgement and policy ------------------------


def test_of_concurrent_acknowledgements_exactly_one_wins(pg_client):
    from concurrent.futures import ThreadPoolExecutor

    from app.core.security import Actor
    from app.repositories import build_repository

    verdict_id = uuid.UUID(_submit(pg_client)["id"])
    repository = build_repository()

    def acknowledge(i: int):
        return repository.acknowledge(verdict_id, actor=Actor(id=f"u-{i}", name=f"Op {i}"), note=None)

    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(acknowledge, range(6)))

    # Every caller sees the same single winner.
    assert len({result.acknowledgement.by for result in results}) == 1
    assert pg_client.get("/verdicts", params={"state": "open"}).json() == []
    assert pg_client.get("/verdicts", params={"state": "acknowledged"}).json()[0]["id"] == str(verdict_id)


def test_acknowledgement_round_trips_and_reopens(pg_client):
    from app.core.security import Actor
    from app.repositories import build_repository

    verdict_id = uuid.UUID(_submit(pg_client)["id"])
    repository = build_repository()

    acked = repository.acknowledge(verdict_id, actor=Actor(id="u-1", name="Olive Ops"), note="on it")
    reopened = repository.unacknowledge(verdict_id, actor=Actor(id="u-1", name="Olive Ops"))

    assert (acked.acknowledgement.by_name, acked.acknowledgement.note) == ("Olive Ops", "on it")
    assert reopened.acknowledgement is None
    assert repository.acknowledge(uuid.uuid4(), actor=Actor(id="u-1", name="x"), note=None) is None
    assert repository.unacknowledge(uuid.uuid4(), actor=Actor(id="u-1", name="x")) is None


def test_policy_versions_persist_and_verdicts_reference_them(pg_client):
    from app.core.security import Actor
    from app.repositories import build_repository
    from app.schemas import PolicyDocument

    repository = build_repository()
    seeded = pg_client.get("/policy").json()
    saved = repository.save_policy(
        PolicyDocument(confirm_threshold=0.7), expected_version=1, actor=Actor(id="u-9", name="Ada"), reason="lower it"
    )

    assert seeded["version"] == 1 and seeded["changed_by_name"] == "system"
    assert (saved.version, saved.changed_by, saved.policy.confirm_threshold) == (2, "u-9", 0.7)
    assert _submit(pg_client)["policy_version"] == 2
    assert [p["version"] for p in pg_client.get("/policy/history").json()] == [2, 1]


def test_of_two_admins_saving_the_same_version_one_gets_a_conflict(pg_client):
    from concurrent.futures import ThreadPoolExecutor

    from app.core.security import Actor
    from app.repositories import build_repository
    from app.repositories.base import PolicyConflict
    from app.schemas import PolicyDocument

    repository = build_repository()
    repository.current_policy()

    def save(i: int):
        try:
            return repository.save_policy(
                PolicyDocument(confirm_threshold=0.5 + i / 100),
                expected_version=1,
                actor=Actor(id=f"u-{i}", name=f"A{i}"),
                reason="race",
            )
        except PolicyConflict as conflict:
            return conflict

    with ThreadPoolExecutor(max_workers=4) as pool:
        outcomes = list(pool.map(save, range(4)))

    assert sum(not isinstance(o, PolicyConflict) for o in outcomes) == 1
    assert all(o.current.version == 2 for o in outcomes if isinstance(o, PolicyConflict))
    assert [p.version for p in repository.policy_history(10, 0)] == [2, 1]


def test_the_policy_table_is_append_only(pg_client):
    from app.db.session import get_session_factory
    from sqlalchemy import text
    from sqlalchemy.exc import DBAPIError

    pg_client.get("/policy")
    for statement in ("UPDATE judge_policy SET reason = 'rewritten'", "DELETE FROM judge_policy"):
        with get_session_factory()() as session, pytest.raises(DBAPIError, match="append-only"):
            session.execute(text(statement))


def test_migrations_downgrade_and_upgrade_cleanly(pg_client):
    from alembic import command
    from alembic.config import Config

    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    alembic_cfg = Config(os.path.join(root, "alembic.ini"))
    alembic_cfg.set_main_option("script_location", os.path.join(root, "migrations"))
    command.downgrade(alembic_cfg, "0004")
    command.upgrade(alembic_cfg, "head")

    assert _submit(pg_client)["policy_version"] == 1


def test_the_after_cursor_pages_through_the_database_oldest_first(pg_client):
    created = [_submit(pg_client, host=f"srv-cursor-{i}") for i in range(3)]

    page = pg_client.get("/verdicts", params={"after": f"{created[0]['created_at']},{created[0]['id']}"}).json()

    assert [v["id"] for v in page] == [created[1]["id"], created[2]["id"]]


def test_feedback_evidence_joins_scores_and_labels(pg_client):
    from app.repositories import build_repository

    verdict = _submit(pg_client)
    pg_client.post(f"/verdicts/{verdict['id']}/feedback", json={"label": "false_alarm"})

    evidence = build_repository().feedback_evidence()

    matching = [entry for entry in evidence if entry.verdict_id == uuid.UUID(verdict["id"])]
    assert len(matching) == 1
    assert matching[0].score == 0.91
    assert matching[0].label == "false_alarm"
    assert matching[0].revision == 1


def test_alert_evidence_counts_confirmed_only(pg_client):
    from app.repositories import build_repository

    confirmed = _submit(pg_client, host="srv-confirmed")
    pg_client.post(f"/verdicts/{confirmed['id']}/feedback", json={"label": "false_alarm"})
    pg_client.post(
        "/submit",
        json={"host": "srv-inconclusive", "source_service": "detection", "source_id": "det-inconclusive", "score": 0.4},
    )

    evidence = build_repository().alert_evidence()

    assert {entry.host for entry in evidence} == {"srv-confirmed"}
    assert evidence[0].label == "false_alarm"


# --- Incidents --------------------------------------------------------------


def test_flags_racing_for_one_host_open_exactly_one_incident(pg_client):
    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(max_workers=6) as pool:
        verdicts = list(pool.map(lambda _: _submit(pg_client, host="srv-race"), range(6)))

    assert len({v["incident_id"] for v in verdicts}) == 1
    assert sorted(v["incident_event"] for v in verdicts) == ["opened"] + ["repeat"] * 5
    incident = pg_client.get(f"/incidents/{verdicts[0]['incident_id']}").json()
    assert incident["incident"]["flag_count"] == 6 and len(incident["verdicts"]) == 6


def test_an_incident_acknowledgement_covers_its_verdicts_in_the_database(pg_client):
    from app.core.security import Actor
    from app.repositories import build_repository

    first, second = _submit(pg_client, host="srv-own"), _submit(pg_client, host="srv-own")
    repository = build_repository()

    repository.acknowledge(uuid.UUID(second["id"]), actor=Actor(id="u-1", name="Olive Ops"), note="mine")
    later = _submit(pg_client, host="srv-own")

    assert pg_client.get(f"/verdicts/{first['id']}").json()["acknowledgement"]["by_name"] == "Olive Ops"
    assert later["acknowledgement"]["note"] == "mine"
    assert repository.unacknowledge(uuid.UUID(later["id"]), actor=Actor(id="u-1", name="Olive Ops")).acknowledgement is None
    assert pg_client.get(f"/incidents/{first['incident_id']}").json()["incident"]["acknowledgement"] is None


def test_acknowledging_different_verdicts_of_one_incident_at_once_does_not_deadlock(pg_client):
    from concurrent.futures import ThreadPoolExecutor

    from app.core.security import Actor
    from app.repositories import build_repository

    verdicts = [uuid.UUID(_submit(pg_client, host="srv-ack-race")["id"]) for _ in range(4)]
    repository = build_repository()
    actor = Actor(id="u-1", name="Olive Ops")

    def act(i: int):
        verdict = verdicts[i % len(verdicts)]
        return (
            repository.acknowledge(verdict, actor=actor, note=None) if i % 2 else repository.unacknowledge(verdict, actor=actor)
        )

    with ThreadPoolExecutor(max_workers=8) as pool:
        assert all(result is not None for result in pool.map(act, range(40)))


def test_a_labelled_incident_is_one_piece_of_evidence_in_the_database(pg_client):
    from app.repositories import build_repository

    first, second = _submit(pg_client, host="srv-one-label"), _submit(pg_client, host="srv-one-label", score=0.97)
    pg_client.post(f"/verdicts/{second['id']}/feedback", json={"label": "false_alarm"})
    later = _submit(pg_client, host="srv-one-label", source_service="prediction", score=0.99)

    evidence = [e for e in build_repository().feedback_evidence() if e.host == "srv-one-label"]

    assert later["incident_id"] == first["incident_id"]
    assert [(e.verdict_id, e.label, e.score) for e in evidence] == [(uuid.UUID(first["id"]), "false_alarm", 0.99)]
    assert pg_client.get(f"/verdicts/{later['id']}/feedback").json()["feedback"]["label"] == "false_alarm"


def test_quiet_and_resolved_incidents_close_in_the_database(pg_client):
    from datetime import timedelta

    from app.core.security import Actor
    from app.db.session import get_session_factory
    from app.models import IncidentRow
    from app.repositories import build_repository
    from sqlalchemy import update

    quiet = _submit(pg_client, host="srv-quiet")
    with get_session_factory()() as session:
        session.execute(
            update(IncidentRow)
            .where(IncidentRow.id == uuid.UUID(quiet["incident_id"]))
            .values(last_flag_at=IncidentRow.last_flag_at - timedelta(hours=1))
        )
        session.commit()
    manual = _submit(pg_client, host="srv-manual")
    repository = build_repository()
    resolved = repository.resolve_incident(uuid.UUID(manual["incident_id"]), actor=Actor(id="u-1", name="Ada"))

    closed = {i["host"]: i for i in pg_client.get("/incidents", params={"status": "resolved"}).json()}
    assert closed["srv-quiet"]["resolution"] == "quiet"
    assert (resolved.resolution, resolved.resolved_by_name) == ("manual", "Ada")
    assert _submit(pg_client, host="srv-quiet")["incident_event"] == "opened"
    assert _submit(pg_client, host="srv-manual")["incident_event"] == "opened"


def test_alert_metrics_count_incidents_in_the_database(pg_client):
    from datetime import datetime, timedelta, timezone

    for _ in range(3):
        _submit(pg_client, host="srv-metrics")
    today = datetime.now(timezone.utc).date()

    day = pg_client.get(f"/metrics/alerts?from={today}&to={today + timedelta(days=1)}&host=srv-metrics").json()["days"][0]

    assert day["alerts"] == 1


def test_simulated_flags_get_their_own_incident_in_the_database(pg_client):
    real = _submit(pg_client, host="srv-sim")
    injected = [_submit(pg_client, host="srv-sim", source_id=f"inject-{i}") for i in range(2)]

    assert real["simulated"] is False and all(v["simulated"] for v in injected)
    assert injected[0]["incident_id"] == injected[1]["incident_id"] != real["incident_id"]
    assert [v["incident_event"] for v in injected] == ["opened", "repeat"]
    assert [i["id"] for i in pg_client.get("/incidents", params={"simulated": "true"}).json()] == [injected[0]["incident_id"]]
    assert [i["id"] for i in pg_client.get("/incidents", params={"simulated": "false"}).json()] == [real["incident_id"]]
    assert {v["id"] for v in pg_client.get("/verdicts", params={"simulated": "true"}).json()} == {v["id"] for v in injected}
    assert [v["id"] for v in pg_client.get("/verdicts", params={"simulated": "false"}).json()] == [real["id"]]
    assert len(pg_client.get("/verdicts").json()) == 3


def test_flags_racing_for_one_host_and_kind_open_one_incident_each(pg_client):
    from concurrent.futures import ThreadPoolExecutor

    def submit(i: int) -> dict:
        return _submit(pg_client, host="srv-race-sim", source_id="inject-1" if i % 2 else "det-1")

    with ThreadPoolExecutor(max_workers=6) as pool:
        verdicts = list(pool.map(submit, range(6)))

    assert len({v["incident_id"] for v in verdicts}) == 2
    assert sorted(v["incident_event"] for v in verdicts) == ["opened", "opened"] + ["repeat"] * 4


def test_simulated_verdicts_are_not_threshold_evidence_in_the_database(pg_client):
    from app.repositories import build_repository

    injected = _submit(pg_client, host="srv-injected", source_id="20261108T101500Z/inject-cd34.csv")
    pg_client.post(f"/verdicts/{injected['id']}/feedback", json={"label": "false_alarm"})

    repository = build_repository()
    assert all(e.host != "srv-injected" for e in repository.feedback_evidence())
    assert all(e.host != "srv-injected" for e in repository.alert_evidence())


def test_demo_reset_hides_simulated_rows_and_keeps_real_ones(pg_client):
    from test_demo_reset import run_reset_scenario

    run_reset_scenario(pg_client)


def test_reset_at_migration_downgrades_and_upgrades(pg_client):
    from alembic import command
    from alembic.config import Config
    from app.db.session import get_session_factory
    from sqlalchemy import text

    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    alembic_cfg = Config(os.path.join(root, "alembic.ini"))
    alembic_cfg.set_main_option("script_location", os.path.join(root, "migrations"))
    _submit(pg_client)
    command.downgrade(alembic_cfg, "0008")
    with get_session_factory()() as session:
        columns = session.execute(
            text("SELECT column_name FROM information_schema.columns WHERE column_name = 'reset_at'")
        ).all()
    assert columns == []
    command.upgrade(alembic_cfg, "head")
    with get_session_factory()() as session:
        assert session.execute(text("SELECT count(*) FROM judge_results WHERE reset_at IS NULL")).scalar() == 1


def test_data_times_survive_in_the_database(pg_client):
    from datetime import datetime

    first = _submit(pg_client, observed_at="2026-05-28T22:45:00Z")
    _submit(pg_client, observed_at="2026-05-29T01:00:00Z")
    _submit(pg_client)

    def at(value: str) -> datetime:
        return datetime.fromisoformat(value)

    assert at(pg_client.get(f"/verdicts/{first['id']}").json()["observed_at"]) == at("2026-05-28T22:45:00Z")
    incident = pg_client.get(f"/incidents/{first['incident_id']}").json()["incident"]
    assert (at(incident["first_observed_at"]), at(incident["last_observed_at"])) == (
        at("2026-05-28T22:45:00Z"),
        at("2026-05-29T01:00:00Z"),
    )


def test_breach_episodes_are_tracked_read_and_counted_once_in_the_database(pg_client):
    from test_episodes_endpoints import batch, flag, iso

    def post(*args, **kwargs):
        assert pg_client.post("/forecasts", json=batch(*args, **kwargs)).status_code == 201

    post("b-1230", iso(12, 30), chance=0.74)
    verdict = flag(pg_client, "a", "b-1230", iso(12, 30))
    post("b-1230", iso(12, 30), chance=0.74)  # a replay restart
    post("b-1600", iso(16, 15), chance=0.95, since=iso(16))
    post("b-1600", iso(16, 15), chance=0.95, since=iso(16))
    post("b-x", iso(14), host="b", chance=0.9, since=iso(13, 45))  # a breach nobody warned of

    episodes = pg_client.get("/episodes").json()
    assert [(e["host"], e["outcome"], e["lead_minutes"]) for e in episodes] == [
        ("a", "predicted", 210),
        ("b", "not_predicted", None),
    ]
    assert episodes[0]["forecast_verdict_id"] == verdict["id"]
    assert episodes[0]["forecast_incident_id"] == verdict["incident_id"]
    linked = pg_client.get("/episodes", params={"incident_id": verdict["incident_id"], "limit": 5}).json()
    assert [e["host"] for e in linked] == ["a"]
    assert pg_client.get("/episodes", params={"outcome": "predicted"}).json()[0]["metric"] == "Avg_CPU"
    summary = pg_client.get("/metrics/lead-time").json()
    assert (summary["breaches"], summary["predicted"], summary["median_lead_minutes"]) == (2, 1, 210)
    assert pg_client.get("/outlook").json()["rows"][0]["state"] == "breaching"


def test_the_database_holds_the_episode_rules(pg_client):
    from app.db.session import get_session_factory
    from sqlalchemy import text
    from sqlalchemy.exc import IntegrityError

    def insert(outcome: str, lead: str = "NULL", predicted: str = "NULL", breach: str = "NULL", metric: str = "Avg_CPU"):
        with get_session_factory()() as session:
            session.execute(
                text(
                    "INSERT INTO breach_episodes (id, host, metric, outcome, horizon_h, predicted_at, breach_at, lead_minutes) "
                    f"VALUES (gen_random_uuid(), 'h', '{metric}', '{outcome}', 4, {predicted}, {breach}, {lead})"
                )
            )
            session.commit()

    at, later = "'2026-05-30 12:30+00'", "'2026-05-30 16:00+00'"
    for refused in (
        lambda: insert("predicted", predicted=at, breach=later),  # no lead time
        lambda: insert("not_predicted", lead="60", breach=later),  # a lead time with no warning before
        lambda: insert("pending", lead="0", predicted=at),
        lambda: insert("no_breach"),  # a warning needs its time
        lambda: insert("not_predicted"),  # a breach needs its time
        lambda: insert("sleeping", predicted=at),
    ):
        with pytest.raises(IntegrityError):
            refused()
    insert("pending", predicted=at)
    insert("pending", predicted=at, metric="LoadAvg")
    with pytest.raises(IntegrityError):
        insert("pending", predicted=at)  # one pending warning per series
    insert("not_predicted", breach=later)
    with pytest.raises(IntegrityError):
        insert("predicted", lead="210", predicted=at, breach=later)  # one episode per breach onset


def test_the_episodes_migration_downgrades_and_upgrades(pg_client):
    from alembic import command
    from alembic.config import Config
    from app.db.session import get_session_factory
    from sqlalchemy import text

    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    alembic_cfg = Config(os.path.join(root, "alembic.ini"))
    alembic_cfg.set_main_option("script_location", os.path.join(root, "migrations"))

    def table_exists() -> bool:
        with get_session_factory()() as session:
            return bool(session.execute(text("SELECT 1 FROM pg_tables WHERE tablename = 'breach_episodes'")).all())

    assert table_exists()
    command.downgrade(alembic_cfg, "0010")
    assert not table_exists()
    command.upgrade(alembic_cfg, "head")
    assert table_exists()


def test_analytics_in_the_database_leave_out_simulated_and_use_the_newest_label(pg_client):
    from datetime import datetime, timedelta, timezone

    first = _submit(pg_client, host="a.ldn.facts")
    second = _submit(pg_client, host="a.ldn.facts", score=0.97)
    pg_client.post(f"/verdicts/{first['id']}/feedback", json={"label": "real_incident"})
    pg_client.post(f"/verdicts/{second['id']}/feedback", json={"label": "false_alarm"})
    _submit(pg_client, host="b.ldn.facts", source_id="inject-facts-1")
    today = datetime.now(timezone.utc).date()
    window = f"from={today - timedelta(days=1)}&to={today + timedelta(days=1)}"

    body = pg_client.get(f"/analytics/response?{window}").json()
    rows = pg_client.get(f"/analytics/incidents?{window}").json()

    assert (body["totals"]["confirmed"], body["totals"]["labelled_false"]) == (1, 1)
    assert [(r["host"], r["label"], r["site"]) for r in rows] == [("a.ldn.facts", "false_alarm", "ldn")]


def test_episodes_are_read_by_range_and_site_in_the_database(pg_client):
    from test_episodes_endpoints import batch, iso

    def post(*args, **kwargs):
        assert pg_client.post("/forecasts", json=batch(*args, **kwargs)).status_code == 201

    post("b-1230", iso(12, 30), host="a.ldn.x", chance=0.74)
    post("b-1600", iso(16, 15), host="a.ldn.x", chance=0.95, since=iso(16))
    post("b-x", iso(14), host="b.zur.x", since=iso(13, 45))
    post("b-n", iso(14), host="nodots", since=iso(13, 45))

    window = "from=2026-05-24&to=2026-05-31"
    body = pg_client.get(f"/analytics/prediction?{window}").json()
    assert (body["totals"]["breaches"], body["totals"]["predicted"], body["totals"]["median_lead_minutes"]) == (3, 1, 210)
    assert {g["key"]: g["breaches"] for g in body["by_site"]} == {"ldn": 1, "unknown": 1, "zur": 1}
    assert pg_client.get(f"/analytics/prediction?{window}&site=zur").json()["totals"]["breaches"] == 1
    assert pg_client.get("/analytics/prediction?from=2026-06-01&to=2026-06-08").json()["totals"]["breaches"] == 0

    def hosts(**params):
        return sorted(e["host"] for e in pg_client.get("/episodes", params=params).json())

    assert hosts(**{"from": "2026-05-30", "to": "2026-05-31"}) == ["a.ldn.x", "b.zur.x", "nodots"]
    assert hosts(**{"to": "2026-05-30"}) == []
    assert hosts(site="ldn") == ["a.ldn.x"] and hosts(site="unknown") == ["nodots"]
    # The same batches again change nothing.
    post("b-1230", iso(12, 30), host="a.ldn.x", chance=0.74)
    assert pg_client.get(f"/analytics/prediction?{window}").json() == body


def test_alert_host_days_in_the_database(pg_client):
    from test_episodes_endpoints import batch, iso

    window = "from=2026-05-24&to=2026-05-31"
    assert pg_client.post("/forecasts", json=batch("b-x", iso(14), host="b.zur.x", since=iso(13, 45))).status_code == 201
    _submit(pg_client, host="a.ldn.x")  # no observed_at yet
    assert pg_client.get(f"/analytics/prediction?{window}").json()["baseline"] == {
        "breach_host_days": 1,
        "alert_host_days": None,
    }

    for source_id, host, at in (
        ("d-1", "a.ldn.x", "2026-05-30T12:30:00Z"),
        ("d-2", "a.ldn.x", "2026-05-30T16:15:00Z"),
        ("d-3", "b.zur.x", "2026-05-29T23:59:00Z"),
        ("inject-d-4", "c.ldn.x", "2026-05-30T10:00:00Z"),
    ):
        _submit(pg_client, host=host, source_id=source_id, observed_at=at)
    _submit(pg_client, host="a.ldn.x", source_id="d-5", observed_at="2026-05-30T12:30:00Z")  # a replay

    assert pg_client.get(f"/analytics/prediction?{window}").json()["baseline"]["alert_host_days"] == 2
    assert pg_client.get(f"/analytics/prediction?{window}&site=zur").json()["baseline"]["alert_host_days"] == 1
    assert pg_client.get(f"/analytics/prediction?{window}&host=a.ldn.x").json()["baseline"]["alert_host_days"] == 1


def test_the_warning_forecast_is_stored_once_and_the_migration_reverses(pg_client):
    from alembic import command
    from alembic.config import Config
    from app.db.session import get_session_factory
    from sqlalchemy import text
    from test_episodes_endpoints import batch, iso

    def post(*args, **kwargs):
        assert pg_client.post("/forecasts", json=batch(*args, **kwargs)).status_code == 201

    post("b-1230", iso(12, 30), chance=0.74)
    post("b-1245", iso(12, 45), chance=0.9)  # a later flagged batch: moves the peak, not the stored forecast
    post("b-1600", iso(16, 15), chance=0.95, since=iso(16))
    post("b-x", iso(14), host="b", since=iso(13, 45))  # a breach nobody warned of

    listed = pg_client.get("/episodes").json()
    assert all("warning_forecast" not in e for e in listed)
    by_host = {e["host"]: pg_client.get(f"/episodes/{e['id']}").json() for e in listed}
    assert by_host["a"]["warning_forecast"]["breach"]["4h"] == 0.74
    assert by_host["a"]["outcome"] == "predicted"
    assert by_host["b"]["warning_forecast"] is None
    assert pg_client.get("/episodes/00000000-0000-0000-0000-000000000000").status_code == 404

    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    alembic_cfg = Config(os.path.join(root, "alembic.ini"))
    alembic_cfg.set_main_option("script_location", os.path.join(root, "migrations"))

    def column_exists() -> bool:
        with get_session_factory()() as session:
            return bool(
                session.execute(
                    text(
                        "SELECT 1 FROM information_schema.columns "
                        "WHERE table_name = 'breach_episodes' AND column_name = 'warning_forecast'"
                    )
                ).all()
            )

    assert column_exists()
    command.downgrade(alembic_cfg, "0011")
    assert not column_exists()
    command.upgrade(alembic_cfg, "head")
    assert column_exists()


# --- Labels (learning-loop PR 1) ---------------------------------------------


def _breach(pg_client, host: str, since: str, origin: str) -> None:
    body = {
        "source_id": f"b-{host}",
        "origin": origin,
        "horizon_h": 4,
        "flag_score": 0.5,
        "hosts": [
            {
                "host": host,
                "will_breach": True,
                "breach_score": 0.95,
                "breaching_metrics": ["Avg_CPU"],
                "metrics": [
                    {
                        "metric": "Avg_CPU",
                        "threshold": 80.0,
                        "breach": {"1h": 0.95, "4h": 0.95, "12h": 0.95},
                        "breached_since": since,
                        "forecast": [{"time": origin, "p10": 85.0, "p50": 90.0, "p90": 95.0}],
                    }
                ],
            }
        ],
    }
    assert pg_client.post("/forecasts", json=body).status_code == 201


def _resolved(pg_client, host: str) -> dict:
    from app.core.security import Actor
    from app.repositories import build_repository

    verdict = _submit(pg_client, host=host, observed_at="2026-05-30T16:00:00Z")
    build_repository().resolve_incident(uuid.UUID(verdict["incident_id"]), actor=Actor(id="u-1", name="Olive"))
    return verdict


def test_the_label_queue_basis_and_export_against_the_database(pg_client):
    from app.db.session import get_session_factory
    from sqlalchemy import text

    followed = _resolved(pg_client, "a.ldn.x")
    plain = _resolved(pg_client, "b.ldn.x")
    _breach(pg_client, "a.ldn.x", "2026-05-30T16:30:00Z", "2026-05-30T16:45:00Z")

    queue = pg_client.get("/labels/queue").json()
    assert queue["waiting"] == 2
    by_host = {row["host"]: row for row in queue["rows"]}
    assert by_host["a.ldn.x"]["evidence"]["metric"] == "Avg_CPU"
    assert by_host["b.ldn.x"]["evidence"] is None
    assert by_host["a.ldn.x"]["lead_verdict_id"] == followed["id"]

    refused = pg_client.post(f"/verdicts/{plain['id']}/feedback", json={"label": "real_incident", "basis": "suggested"})
    assert refused.status_code == 422
    saved = pg_client.post(f"/verdicts/{followed['id']}/feedback", json={"label": "real_incident", "basis": "suggested"})
    assert saved.status_code == 200 and saved.json()["basis"] == "suggested"
    assert pg_client.post(f"/verdicts/{plain['id']}/feedback", json={"label": "false_alarm"}).json()["basis"] == "operator"

    assert pg_client.get("/labels/queue").json() == {"waiting": 0, "rows": []}
    summary = pg_client.get("/labels/summary?host=a.ldn.x").json()
    assert (summary["labelled"], summary["real"], summary["false_alarm"], summary["suggested"]) == (2, 1, 1, 1)
    assert summary["host"] == {"host": "a.ldn.x", "labels": 1, "needed": 10}

    today = datetime.now(timezone.utc).date()
    export = pg_client.get(f"/labels?from={today - timedelta(days=1)}&to={today + timedelta(days=1)}").json()
    assert [(r["host"], r["label"], r["basis"]) for r in export] == [
        ("a.ldn.x", "real_incident", "suggested"),
        ("b.ldn.x", "false_alarm", "operator"),
    ]
    assert export[0]["first_observed_at"] == "2026-05-30T16:00:00Z"
    assert pg_client.get(f"/incidents/{followed['incident_id']}").json()["evidence"]["breach_at"] == "2026-05-30T16:30:00Z"

    # Spec G8: every label on record was made by a signed-in person, never by the judge.
    with get_session_factory()() as session:
        actors = {row[0] for row in session.execute(text("SELECT actor_id FROM verdict_feedback"))}
        history = {row[0] for row in session.execute(text("SELECT actor_id FROM verdict_feedback_history"))}
    assert actors == history == {"u-ops-1"}


def test_the_database_refuses_an_unknown_basis(pg_client):
    from app.db.session import get_session_factory
    from sqlalchemy import text
    from sqlalchemy.exc import IntegrityError

    verdict = _submit(pg_client)
    with get_session_factory()() as session, pytest.raises(IntegrityError):
        session.execute(
            text(
                "INSERT INTO verdict_feedback (verdict_id, label, actor_id, actor_name, revision, basis) "
                "VALUES (:id, 'real_incident', 'u', 'U', 1, 'auto')"
            ),
            {"id": verdict["id"]},
        )
        session.commit()


def test_migration_0013_adds_and_drops_basis_and_keeps_existing_labels(pg_client):
    from alembic import command
    from alembic.config import Config
    from app.db.session import get_session_factory
    from sqlalchemy import text

    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    alembic_cfg = Config(os.path.join(root, "alembic.ini"))
    alembic_cfg.set_main_option("script_location", os.path.join(root, "migrations"))

    def basis_columns() -> int:
        with get_session_factory()() as session:
            return session.execute(text("SELECT count(*) FROM information_schema.columns WHERE column_name = 'basis'")).scalar()

    verdict = _submit(pg_client)
    command.downgrade(alembic_cfg, "0012")
    assert basis_columns() == 0
    with get_session_factory()() as session:
        session.execute(
            text(
                "INSERT INTO verdict_feedback (verdict_id, label, actor_id, actor_name, revision) "
                "VALUES (:id, 'real_incident', 'u', 'U', 1)"
            ),
            {"id": verdict["id"]},
        )
        session.commit()
    command.upgrade(alembic_cfg, "head")

    assert basis_columns() == 2
    assert pg_client.get(f"/verdicts/{verdict['id']}/feedback").json()["feedback"]["basis"] == "operator"


def test_scorecard_flags_and_followed_breaches_in_the_database(pg_client):
    from datetime import datetime, timedelta, timezone

    from test_episodes_endpoints import batch, iso

    window = "from=2026-05-24&to=2026-05-31"
    assert pg_client.post("/forecasts", json=batch("b-x", iso(14), host="b.zur.x", since=iso(13, 45))).status_code == 201
    _submit(pg_client, host="a.ldn.x")  # no observed_at yet
    assert pg_client.get(f"/analytics/prediction?{window}").json()["flagged_by"] is None

    _submit(pg_client, host="b.zur.x", source_id="d-1", observed_at="2026-05-30T13:50:00Z")
    _submit(pg_client, host="b.zur.x", source_id="d-2", observed_at="2026-05-30T15:46:00Z")  # 2 h after
    _submit(pg_client, host="b.zur.x", source_id="inject-d-3", observed_at="2026-05-30T13:45:00Z")  # simulated

    body = pg_client.get(f"/analytics/prediction?{window}").json()
    assert {f["key"]: f["breaches_flagged"] for f in body["flagged_by"]} == {"detection": 1, "prediction": 0}
    today = datetime.now(timezone.utc).date()
    rows = pg_client.get(f"/analytics/response?from={today - timedelta(days=6)}&to={today + timedelta(days=1)}").json()
    assert {r["key"]: r["breach_followed"] for r in rows["by_source"]}["detection"] == 1


def test_scores_and_policy_impact_against_the_database(pg_client):
    from app.core.security import Actor
    from app.repositories import build_repository
    from app.schemas import PolicyDocument

    followed = _submit(pg_client, host="a.ldn.x", score=0.91, observed_at="2026-05-30T16:00:00Z")
    _submit(pg_client, host="a.ldn.x", score=0.97, source_service="prediction", observed_at="2026-05-30T16:05:00Z")
    _submit(pg_client, host="b.ldn.x", score=0.62)
    _submit(pg_client, host="t.tst.x", score=0.9)
    _breach(pg_client, "a.ldn.x", "2026-05-30T16:30:00Z", "2026-05-30T16:45:00Z")
    pg_client.post(f"/verdicts/{followed['id']}/feedback", json={"label": "false_alarm"})
    today = datetime.now(timezone.utc).date()
    window = f"from={today - timedelta(days=1)}&to={today + timedelta(days=1)}"

    repository = build_repository()
    facts = {
        f.host: f
        for f in repository.incident_facts(
            datetime.now(timezone.utc) - timedelta(days=1), datetime.now(timezone.utc) + timedelta(days=1)
        )
    }
    assert facts["a.ldn.x"].peaks == {"detection": 0.91, "prediction": 0.97}
    assert facts["b.ldn.x"].peaks == {"detection": 0.62}

    body = pg_client.get(f"/analytics/scores?{window}").json()
    assert (body["incidents"], body["unscored"], body["current"]) == (2, 0, 0.8)
    assert body["bins"] == [
        {"bin": 62, "real": 0, "false_alarm": 0, "breach_followed": 0, "unknown": 1},
        {"bin": 97, "real": 0, "false_alarm": 1, "breach_followed": 0, "unknown": 0},
    ]
    detection = pg_client.get(f"/analytics/scores?{window}&source=detection").json()
    assert [b["bin"] for b in detection["bins"]] == [62, 91]

    assert repository.get_policy(1).version == 1 and repository.get_policy(7) is None
    repository.save_policy(
        PolicyDocument(confirm_threshold=0.9), expected_version=1, actor=Actor(id="u-1", name="Ada"), reason="test the impact"
    )
    impact = pg_client.get("/policy/2/impact").json()
    assert (impact["from"]["confirm_threshold"], impact["to"]["confirm_threshold"], impact["complete"]) == (0.8, 0.9, False)
    assert pg_client.get("/policy/1/impact").json()["same_alerts"] is None
    assert pg_client.get("/policy/9/impact").status_code == 404


def _alembic_config():
    from alembic.config import Config

    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    config = Config(os.path.join(root, "alembic.ini"))
    config.set_main_option("script_location", os.path.join(root, "migrations"))
    return config


def test_activity_is_stored_with_the_change_and_read_back_in_the_database(pg_client):
    from app.core.security import Actor
    from app.repositories import build_repository

    flagged = _submit(pg_client, host="srv-activity")
    repository = build_repository()
    olive, ada = Actor(id="u-1", name="Olive Ops"), Actor(id="u-2", name="Ada Admin")
    verdict_id, incident_id = uuid.UUID(flagged["id"]), uuid.UUID(flagged["incident_id"])

    repository.acknowledge(verdict_id, actor=olive, note="on it")
    repository.acknowledge(verdict_id, actor=olive, note="on it")  # a retry
    repository.acknowledge(verdict_id, actor=ada, note=None)  # lost the race
    repository.unacknowledge(verdict_id, actor=olive)
    repository.unacknowledge(verdict_id, actor=olive)  # nothing to clear
    repository.resolve_incident(incident_id, actor=ada)
    repository.resolve_incident(incident_id, actor=ada)  # already resolved

    events = repository.incident_events(incident_id)
    assert [(e.kind, e.actor_id, e.actor_name) for e in events] == [
        ("acknowledged", "u-1", "Olive Ops"),
        ("unacknowledged", "u-1", "Olive Ops"),
        ("resolved", "u-2", "Ada Admin"),
    ]
    assert events[0].note == "on it"
    assert events[2].at == repository.get_incident(incident_id).resolved_at  # one transaction, one now()
    entries = pg_client.get(f"/incidents/{incident_id}/activity").json()
    assert [e["kind"] for e in entries] == ["opened", "acknowledged", "unacknowledged", "resolved"]


def test_resolving_an_unknown_incident_writes_no_event_in_the_database(pg_client):
    from app.core.security import Actor
    from app.repositories import build_repository

    repository = build_repository()
    assert repository.resolve_incident(uuid.uuid4(), actor=Actor(id="u-1", name="x")) is None
    assert repository.incident_events(uuid.uuid4()) == []


def test_reassigning_replaces_the_owner_and_stores_the_event_in_the_database(pg_client):
    from app.core.security import Actor
    from app.repositories import build_repository

    flagged = _submit(pg_client, host="srv-assign")
    _submit(pg_client, host="srv-assign")
    repository = build_repository()
    olive, ada = Actor(id="u-1", name="Olive Ops"), Actor(id="u-2", name="Ada Admin")
    verdict_id, incident_id = uuid.UUID(flagged["id"]), uuid.UUID(flagged["incident_id"])
    repository.acknowledge(verdict_id, actor=olive, note=None)

    assigned = repository.assign_incident(incident_id, actor=olive, assignee_id="u-2", assignee_name="Ada Admin", note="yours")

    assert assigned.acknowledgement.by == "u-2"
    assert {v.acknowledgement.by_name for v in repository.incident_verdicts(incident_id)} == {"Ada Admin"}
    [_, event] = repository.incident_events(incident_id)
    assert (event.kind, event.actor_name, event.note) == ("assigned", "Olive Ops", "yours")
    assert event.meta == {"assignee_id": "u-2", "assignee_name": "Ada Admin", "from_name": "Olive Ops"}

    repository.resolve_incident(incident_id, actor=ada)
    after = repository.assign_incident(incident_id, actor=ada, assignee_id="u-1", assignee_name="Olive Ops", note="back")
    assert after.status == "resolved" and after.acknowledgement.by == "u-2"
    assert len(repository.incident_events(incident_id)) == 3  # no assigned event for the resolved one
    assert repository.assign_incident(uuid.uuid4(), actor=ada, assignee_id="u-1", assignee_name="x", note=None) is None


def test_incident_events_are_append_only_and_clear_still_works(pg_client):
    from app.core.security import Actor
    from app.db.session import get_session_factory
    from app.repositories import build_repository
    from sqlalchemy import text
    from sqlalchemy.exc import DBAPIError

    flagged = _submit(pg_client, host="srv-append-only")
    repository = build_repository()
    repository.acknowledge(uuid.UUID(flagged["id"]), actor=Actor(id="u-1", name="Olive"), note=None)

    for statement in ("UPDATE incident_events SET note = 'rewritten'", "DELETE FROM incident_events"):
        with get_session_factory()() as session, pytest.raises(DBAPIError, match="append-only"):
            session.execute(text(statement))

    repository.clear()
    assert repository.incident_events(uuid.UUID(flagged["incident_id"])) == []


def test_the_database_refuses_an_unknown_event_kind_and_an_event_without_an_incident(pg_client):
    from app.db.session import get_session_factory
    from sqlalchemy import text
    from sqlalchemy.exc import IntegrityError

    flagged = _submit(pg_client, host="srv-event-check")
    insert = "INSERT INTO incident_events (id, incident_id, kind) VALUES (gen_random_uuid(), :incident, :kind)"
    for incident, kind in ((flagged["incident_id"], "went_quiet"), (str(uuid.uuid4()), "commented")):
        with get_session_factory()() as session, pytest.raises(IntegrityError):
            session.execute(text(insert), {"incident": incident, "kind": kind})


def test_migration_0014_upgrades_a_database_at_0013_and_backfills_owner_and_manual_resolve(pg_client):
    from alembic import command
    from app.core.security import Actor
    from app.db.session import get_session_factory
    from app.repositories import build_repository
    from sqlalchemy import text

    owned = _submit(pg_client, host="srv-owned")
    closed = _submit(pg_client, host="srv-closed")
    quiet = _submit(pg_client, host="srv-went-quiet")
    repository = build_repository()
    repository.acknowledge(uuid.UUID(owned["id"]), actor=Actor(id="u-1", name="Olive"), note="mine")
    repository.resolve_incident(uuid.UUID(closed["incident_id"]), actor=Actor(id="u-2", name="Ada"))
    with get_session_factory()() as session:
        session.execute(
            text("UPDATE incidents SET status = 'resolved', resolution = 'quiet', resolved_at = now() WHERE id = :id"),
            {"id": quiet["incident_id"]},
        )
        session.commit()

    # The previous head: no table, and the incident rows still hold the two facts.
    command.downgrade(_alembic_config(), "0013")
    with get_session_factory()() as session:
        assert session.scalar(text("SELECT to_regclass('incident_events')")) is None
    command.upgrade(_alembic_config(), "head")

    owner_events = repository.incident_events(uuid.UUID(owned["incident_id"]))
    assert [(e.kind, e.actor_id, e.actor_name, e.note) for e in owner_events] == [("acknowledged", "u-1", "Olive", "mine")]
    closed_events = repository.incident_events(uuid.UUID(closed["incident_id"]))
    assert [(e.kind, e.actor_id, e.actor_name) for e in closed_events] == [("resolved", None, "Ada")]
    assert repository.incident_events(uuid.UUID(quiet["incident_id"])) == []  # a quiet close is derived, not stored
    entries = pg_client.get(f"/incidents/{owned['incident_id']}/activity").json()
    assert [e["kind"] for e in entries] == ["opened", "acknowledged"]


def test_comments_and_resolution_notes_are_stored_in_the_database(pg_client):
    from app.core.security import Actor
    from app.repositories import build_repository

    flagged = _submit(pg_client, host="srv-comments")
    repository = build_repository()
    olive = Actor(id="u-1", name="Olive Ops")
    incident_id = uuid.UUID(flagged["incident_id"])

    first = repository.add_comment(incident_id, actor=olive, text="looking")
    repository.resolve_incident(incident_id, actor=olive, note="restarted")
    repository.resolve_incident(incident_id, actor=olive, note="again")  # already resolved: no second row
    after = repository.add_comment(incident_id, actor=olive, text="post-mortem")  # allowed once resolved

    assert first.kind == "commented" and first.note == "looking" and first.actor_name == "Olive Ops"
    assert [(e.kind, e.note) for e in repository.incident_events(incident_id)] == [
        ("commented", "looking"),
        ("resolved", "restarted"),
        ("commented", "post-mortem"),
    ]
    assert after.id != first.id
    assert repository.add_comment(uuid.uuid4(), actor=olive, text="nobody home") is None


def test_reopen_keeps_owner_and_label_and_commits_with_its_event_in_the_database(pg_client):
    from app.core.security import Actor
    from app.repositories import build_repository

    flagged = _submit(pg_client, host="srv-reopen")
    repository = build_repository()
    olive, ada = Actor(id="u-1", name="Olive Ops"), Actor(id="u-2", name="Ada Admin")
    incident_id = uuid.UUID(flagged["incident_id"])
    repository.acknowledge(uuid.UUID(flagged["id"]), actor=olive, note="mine")
    pg_client.post(f"/verdicts/{flagged['id']}/feedback", json={"label": "false_alarm"})
    repository.resolve_incident(incident_id, actor=olive)

    reopened = repository.reopen_incident(incident_id, actor=ada, reason="too early")
    repository.reopen_incident(incident_id, actor=ada, reason="again")  # already open: nothing

    assert (reopened.status, reopened.resolved_at, reopened.resolution, reopened.resolved_by_name) == ("open", None, None, None)
    assert reopened.reopened_at is not None and reopened.acknowledgement.by_name == "Olive Ops"
    events = repository.incident_events(incident_id)
    assert [(e.kind, e.actor_name, e.note) for e in events] == [
        ("acknowledged", "Olive Ops", "mine"),
        ("resolved", "Olive Ops", None),
        ("reopened", "Ada Admin", "too early"),
    ]
    assert events[2].at == reopened.reopened_at
    assert pg_client.get(f"/verdicts/{flagged['id']}/feedback").json()["feedback"]["label"] == "false_alarm"


def test_reopen_against_the_unique_index_and_for_unknown_or_reset_incidents_in_the_database(pg_client):
    from app.core.security import Actor
    from app.repositories import build_repository
    from app.repositories.base import OpenIncidentExists

    old = _submit(pg_client, host="srv-reopen-409")
    repository = build_repository()
    actor = Actor(id="u-1", name="Olive")
    repository.resolve_incident(uuid.UUID(old["incident_id"]), actor=actor)
    newer = _submit(pg_client, host="srv-reopen-409")

    with pytest.raises(OpenIncidentExists) as exists:
        repository.reopen_incident(uuid.UUID(old["incident_id"]), actor=actor, reason="x")
    assert str(exists.value.current.id) == newer["incident_id"]
    assert [e.kind for e in repository.incident_events(uuid.UUID(old["incident_id"]))] == ["resolved"]

    assert repository.reopen_incident(uuid.uuid4(), actor=actor, reason="x") is None
    sim = _submit(pg_client, host="srv-sim-reopen", source_id="blob-inject-9")
    pg_client.post("/demo/reset")
    assert repository.reopen_incident(uuid.UUID(sim["incident_id"]), actor=actor, reason="x") is None


def test_a_reopened_incident_stays_open_at_29_minutes_and_closes_at_31_in_the_database(pg_client):
    from app.core.security import Actor
    from app.db.session import get_session_factory
    from app.repositories import build_repository
    from sqlalchemy import text

    flagged = _submit(pg_client, host="srv-reopen-quiet")
    repository = build_repository()
    incident_id = uuid.UUID(flagged["incident_id"])
    actor = Actor(id="u-1", name="Olive")
    repository.resolve_incident(incident_id, actor=actor)
    repository.reopen_incident(incident_id, actor=actor, reason="x")
    quiet = timedelta(minutes=30)

    for minutes_ago, status in ((29, "open"), (31, "resolved")):
        with get_session_factory()() as session:
            # The last flag is hours old: only the reopen keeps it open.
            session.execute(
                text(
                    "UPDATE incidents SET last_flag_at = now() - interval '5 hours', "
                    "reopened_at = now() - make_interval(mins => :m) WHERE id = :id"
                ),
                {"id": flagged["incident_id"], "m": minutes_ago},
            )
            session.commit()
        repository.close_quiet_incidents(quiet)
        incident = repository.get_incident(incident_id)
        assert incident.status == status
    assert incident.resolution == "quiet"
    assert incident.resolved_at == incident.reopened_at + quiet


def test_migration_0015_adds_and_drops_reopened_at_and_keeps_incidents(pg_client):
    from alembic import command
    from app.db.session import get_session_factory
    from app.repositories import build_repository
    from sqlalchemy import text

    flagged = _submit(pg_client, host="srv-0015")
    command.downgrade(_alembic_config(), "0014")
    with get_session_factory()() as session:
        assert session.scalar(text("SELECT count(*) FROM information_schema.columns WHERE column_name = 'reopened_at'")) == 0
        assert session.scalar(text("SELECT count(*) FROM incidents")) == 1
    command.upgrade(_alembic_config(), "head")

    incident = build_repository().get_incident(uuid.UUID(flagged["incident_id"]))
    assert incident is not None and incident.reopened_at is None


def _expire_snooze(host: str) -> None:
    from app.db.session import get_session_factory
    from sqlalchemy import text

    with get_session_factory()() as session:
        session.execute(text("UPDATE host_snoozes SET until = now() - interval '1 second' WHERE host = :h"), {"h": host})
        session.commit()


def test_snooze_is_stored_replaced_filled_on_reads_and_ended_in_the_database(pg_client):
    from app.core.security import Actor
    from app.repositories import build_repository

    flagged = _submit(pg_client, host="srv-snooze")
    other = _submit(pg_client, host="srv-not-snoozed")
    repository = build_repository()
    olive, ada = Actor(id="u-1", name="Olive Ops"), Actor(id="u-2", name="Ada Admin")
    incident_id = uuid.UUID(flagged["incident_id"])

    first = repository.snooze_host(incident_id, hours=1, reason="first", actor=olive)
    second = repository.snooze_host(incident_id, hours=24, reason="second", actor=ada)

    assert first.snooze.reason == "first" and first.snooze.by_name == "Olive Ops"
    assert (second.snooze.reason, second.snooze.by_name) == ("second", "Ada Admin")
    assert second.snooze.until - second.snooze.created_at == timedelta(hours=24)
    assert repository.get_incident(incident_id).snooze == second.snooze
    by_host = {i.host: i.snooze for i in repository.list_incidents(10)}
    assert by_host == {"srv-snooze": second.snooze, "srv-not-snoozed": None}
    assert repository.get_incident(uuid.UUID(other["incident_id"])).snooze is None

    ended = repository.unsnooze_host(incident_id, actor=olive)
    again = repository.unsnooze_host(incident_id, actor=olive)  # nothing left

    assert ended.snooze is None and again.snooze is None
    events = repository.incident_events(incident_id)
    assert [(e.kind, e.actor_name, e.note, e.meta.get("cause")) for e in events] == [
        ("snoozed", "Olive Ops", "first", None),
        ("snoozed", "Ada Admin", "second", None),
        ("unsnoozed", "Olive Ops", None, "manual"),
    ]
    assert events[1].meta["until"] == second.snooze.until.isoformat()
    assert repository.snooze_host(uuid.uuid4(), hours=1, reason="x", actor=olive) is None
    assert repository.unsnooze_host(uuid.uuid4(), actor=olive) is None


def test_a_verdict_while_snoozed_is_muted_in_the_database_and_a_confirmed_one_breaks_through(pg_client):
    from app.core.security import Actor
    from app.repositories import build_repository

    low = _submit(pg_client, host="srv-muted", score=0.4)
    repository = build_repository()
    repository.snooze_host(uuid.UUID(low["incident_id"]), hours=4, reason="noisy", actor=Actor(id="u-1", name="Olive"))

    escalated = _submit(pg_client, host="srv-muted", score=0.45, source_service="prediction", source_id="p-1")
    repeat = _submit(pg_client, host="srv-muted", score=0.4, source_id="det-again")
    assert (escalated["incident_event"], escalated["muted"]) == ("escalated", True)
    assert (repeat["incident_event"], repeat["muted"]) == ("repeat", True)
    stored = {v["id"]: v for v in pg_client.get("/verdicts?limit=10").json()}
    assert [stored[x["id"]]["muted"] for x in (low, escalated, repeat)] == [False, True, True]

    turned = _submit(pg_client, host="srv-muted", score=0.95, source_id="det-high")

    assert (turned["incident_event"], turned["muted"]) == ("escalated", False)
    assert repository.get_incident(uuid.UUID(low["incident_id"])).snooze is None
    ended = [e for e in repository.incident_events(uuid.UUID(low["incident_id"])) if e.kind == "unsnoozed"]
    assert [(e.actor_id, e.actor_name, e.meta) for e in ended] == [(None, None, {"cause": "confirmed_alert"})]
    assert _submit(pg_client, host="srv-muted", score=0.4, source_id="det-after")["muted"] is False


def test_a_new_confirmed_incident_ends_a_snooze_and_an_expired_snooze_mutes_nothing_in_the_database(pg_client):
    from app.core.security import Actor
    from app.repositories import build_repository

    first = _submit(pg_client, host="srv-new-incident")
    repository = build_repository()
    actor = Actor(id="u-1", name="Olive")
    repository.snooze_host(uuid.UUID(first["incident_id"]), hours=1, reason="x", actor=actor)
    repository.resolve_incident(uuid.UUID(first["incident_id"]), actor=actor)

    fresh = _submit(pg_client, host="srv-new-incident", source_id="det-new")
    assert (fresh["incident_event"], fresh["muted"]) == ("opened", False)
    assert [e.kind for e in repository.incident_events(uuid.UUID(fresh["incident_id"]))] == ["unsnoozed"]

    repository.snooze_host(uuid.UUID(fresh["incident_id"]), hours=1, reason="again", actor=actor)
    _expire_snooze("srv-new-incident")
    later = _submit(pg_client, host="srv-new-incident", score=0.4, source_service="prediction", source_id="p-x")
    assert later["muted"] is False
    assert repository.get_incident(uuid.UUID(fresh["incident_id"])).snooze is None
    repository.unsnooze_host(uuid.UUID(fresh["incident_id"]), actor=actor)  # the stale row goes, with no event
    assert [e.kind for e in repository.incident_events(uuid.UUID(fresh["incident_id"]))].count("unsnoozed") == 1


def test_clear_empties_snoozes_and_the_snooze_routes_work_against_the_database(pg_client):
    from app.core.security import ACKNOWLEDGE_PERMISSION, Actor
    from app.repositories import build_repository

    flagged = _submit(pg_client, host="srv-routes")
    # The fixture's actor may only label; snoozing needs the acknowledge permission too.
    from app.api.deps import get_current_actor

    app = pg_client.app
    app.dependency_overrides[get_current_actor] = lambda: Actor(
        id="u-ops-1", name="Olive Ops", permissions=frozenset({ACKNOWLEDGE_PERMISSION})
    )
    response = pg_client.put(f"/incidents/{flagged['incident_id']}/snooze", json={"hours": 4, "reason": "noisy"})
    assert response.status_code == 200 and response.json()["snooze"]["reason"] == "noisy"
    pg_client.post(f"/incidents/{flagged['incident_id']}/resolution")
    assert pg_client.put(f"/incidents/{flagged['incident_id']}/snooze", json={"hours": 4, "reason": "x"}).status_code == 409

    repository = build_repository()
    repository.clear()

    from app.db.session import get_session_factory
    from sqlalchemy import text

    with get_session_factory()() as session:
        assert session.scalar(text("SELECT count(*) FROM host_snoozes")) == 0


def test_migration_0016_adds_and_drops_snoozes_and_muted_and_keeps_verdicts(pg_client):
    from alembic import command
    from app.db.session import get_session_factory
    from app.repositories import build_repository
    from sqlalchemy import text

    flagged = _submit(pg_client, host="srv-0016")
    command.downgrade(_alembic_config(), "0014")  # both 0016 and 0015 go, and come back
    with get_session_factory()() as session:
        assert session.scalar(text("SELECT to_regclass('host_snoozes')")) is None
        assert session.scalar(text("SELECT count(*) FROM information_schema.columns WHERE column_name = 'muted'")) == 0
        assert session.scalar(text("SELECT count(*) FROM judge_results")) == 1
    command.upgrade(_alembic_config(), "head")

    assert build_repository().get(uuid.UUID(flagged["id"])).muted is False


def test_a_demo_reset_deletes_snoozes_set_on_simulated_incidents_in_the_database(pg_client):
    from app.core.security import Actor
    from app.repositories import build_repository

    sim = _submit(pg_client, host="srv-sim-reset", source_id="blob-inject-reset")
    real = _submit(pg_client, host="srv-real-reset")
    repository = build_repository()
    actor = Actor(id="u-1", name="Olive")
    repository.snooze_host(uuid.UUID(sim["incident_id"]), hours=4, reason="x", actor=actor)
    repository.snooze_host(uuid.UUID(real["incident_id"]), hours=4, reason="x", actor=actor)

    assert pg_client.post("/demo/reset").status_code == 200

    assert repository.get_incident(uuid.UUID(real["incident_id"])).snooze is not None
    again = _submit(pg_client, host="srv-sim-reset", score=0.4, source_id="blob-inject-reset-2")
    assert again["muted"] is False
    from app.db.session import get_session_factory
    from sqlalchemy import text

    with get_session_factory()() as session:
        assert session.scalar(text("SELECT array_agg(host) FROM host_snoozes")) == ["srv-real-reset"]


def test_handover_summary_and_notes_round_trip_through_the_database(pg_client):
    from app.core.security import Actor
    from app.repositories import build_repository
    from app.schemas.handover import HandoverSummary

    labelled = _submit(pg_client, host="srv-h1.ldn.x")
    plain = _submit(pg_client, host="srv-h2.ldn.x")
    _submit(pg_client, host="srv-h3.ldn.x", source_id="blob-inject-h")  # simulated: never in a handover
    pg_client.post(f"/verdicts/{labelled['id']}/feedback", json={"label": "false_alarm"})
    repository = build_repository()
    olive = Actor(id="u-1", name="Olive Ops")
    repository.add_comment(uuid.UUID(plain["incident_id"]), actor=olive, text="first")
    repository.add_comment(uuid.UUID(plain["incident_id"]), actor=olive, text="second")
    repository.resolve_incident(uuid.UUID(labelled["incident_id"]), actor=olive)
    repository.snooze_host(uuid.UUID(plain["incident_id"]), hours=1, reason="noisy", actor=olive)

    assert repository.last_comments([]) == {}
    assert repository.last_comments([uuid.UUID(plain["incident_id"]), uuid.UUID(labelled["incident_id"])]) == {
        uuid.UUID(plain["incident_id"]): ("second", "Olive Ops")
    }
    now = datetime.now(timezone.utc)
    ((resolved, label),) = repository.resolved_incidents(now - timedelta(hours=1), now + timedelta(hours=1))
    assert (resolved.host, label) == ("srv-h1.ldn.x", "false_alarm")
    assert repository.resolved_incidents(now + timedelta(hours=1), now + timedelta(hours=2)) == []
    assert [s.host for s in repository.active_snoozes()] == ["srv-h2.ldn.x"]

    summary = pg_client.get("/handover/summary").json()
    assert [r["host"] for r in summary["open"]] == ["srv-h2.ldn.x"] and summary["resolved"][0]["label"] == "false_alarm"
    stored = repository.add_handover(actor=olive, note="two to watch", summary=HandoverSummary(**summary))
    pg_client.post(f"/verdicts/{plain['id']}/feedback", json={"label": "real_incident"})  # later: must not rewrite it

    (read,) = repository.list_handovers(5)
    assert read == stored and read.summary.totals.labelled == 1
    assert (read.by_id, read.by_name, read.note, read.since) == ("u-1", "Olive Ops", "two to watch", stored.summary.since)


def test_clear_empties_handovers_and_migration_0017_adds_and_drops_the_table(pg_client):
    from alembic import command
    from app.core.security import Actor
    from app.db.session import get_session_factory
    from app.repositories import build_repository
    from app.schemas.handover import HandoverSummary
    from sqlalchemy import text

    repository = build_repository()
    summary = HandoverSummary(**pg_client.get("/handover/summary").json())
    repository.add_handover(actor=Actor(id="u-1", name="Olive"), note="n", summary=summary)
    repository.clear()
    assert repository.list_handovers(5) == []

    command.downgrade(_alembic_config(), "0016")
    with get_session_factory()() as session:
        assert session.scalar(text("SELECT to_regclass('handovers')")) is None
    command.upgrade(_alembic_config(), "head")
    with get_session_factory()() as session:
        assert session.scalar(text("SELECT to_regclass('handovers')")) is not None
        assert session.scalar(text("SELECT count(*) FROM pg_indexes WHERE indexname = 'ix_handovers_created_at'")) == 1
