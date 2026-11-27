"""GET /analytics/response and /analytics/incidents over the in-memory repository."""

import uuid
from datetime import datetime, timedelta, timezone

import pytest


def _submit(client, host: str, score: float = 0.9, **change) -> dict:
    body = {"host": host, "source_service": "detection", "source_id": f"det-{uuid.uuid4().hex[:8]}", "score": score, **change}
    response = client.post("/submit", json=body)
    assert response.status_code == 201, response.text
    return response.json()


def _window() -> str:
    today = datetime.now(timezone.utc).date()
    return f"from={today - timedelta(days=6)}&to={today + timedelta(days=1)}"


def test_totals_follow_acknowledgement_labels_and_resolution(client, act_as, operator):
    act_as(operator)
    real = _submit(client, "a.ldn.x")
    false = _submit(client, "b.zur.x")
    _submit(client, "c.ldn.x")
    _submit(client, "d.ldn.x", score=0.5)  # inconclusive: not confirmed
    client.post(f"/verdicts/{real['id']}/acknowledgement", json={})
    client.post(f"/verdicts/{real['id']}/feedback", json={"label": "real_incident"})
    client.post(f"/verdicts/{false['id']}/feedback", json={"label": "false_alarm"})
    client.post(f"/incidents/{false['incident_id']}/resolution")

    body = client.get(f"/analytics/response?{_window()}").json()

    totals = body["totals"]
    assert body["clock"] == "alert"
    assert (totals["confirmed"], totals["unconfirmed"], totals["labelled"], totals["labelled_false"]) == (3, 1, 2, 1)
    assert (totals["acknowledged"], totals["median_ack_minutes"], totals["open_unowned"]) == (1, 0, 1)
    assert (totals["resolved_manual"], totals["false_alarm_share"]) == (1, 0.5)
    assert len(body["weeks"]) == 8 and body["previous"]["confirmed"] == 0
    assert {g["key"]: g["confirmed"] for g in body["by_site"]} == {"ldn": 2, "zur": 1}

    ldn = client.get(f"/analytics/response?{_window()}&site=ldn").json()
    assert ldn["totals"]["confirmed"] == 2


def test_a_quiet_incident_is_closed_before_it_is_counted_as_open(client, repository):
    made = _submit(client, "a.ldn.x")
    incident = repository._incidents[uuid.UUID(made["incident_id"])]
    repository._incidents[incident.id] = incident.model_copy(
        update={"last_flag_at": incident.last_flag_at - timedelta(hours=1)}
    )

    totals = client.get(f"/analytics/response?{_window()}").json()["totals"]

    assert (totals["open_unowned"], totals["closed_unowned"], totals["resolved_quiet"]) == (0, 1, 1)


def test_simulated_incidents_change_nothing(client):
    _submit(client, "a.ldn.x")
    before = client.get(f"/analytics/response?{_window()}").json()
    rows = client.get(f"/analytics/incidents?{_window()}").json()

    _submit(client, "b.ldn.x", source_id="inject-batch-1")

    assert client.get(f"/analytics/response?{_window()}").json() == before
    assert client.get(f"/analytics/incidents?{_window()}").json() == rows


def test_the_register_is_the_confirmed_incidents_newest_first_and_capped(client):
    for host in ("a.ldn.x", "b.ldn.x", "c.zur.x"):
        _submit(client, host)
    _submit(client, "d.ldn.x", score=0.5)

    rows = client.get(f"/analytics/incidents?{_window()}").json()
    total = client.get(f"/analytics/response?{_window()}").json()["totals"]["confirmed"]

    assert [r["host"] for r in rows] == ["c.zur.x", "b.ldn.x", "a.ldn.x"]
    assert len(rows) == total
    assert rows[0]["site"] == "zur" and rows[0]["owner"] is None
    assert len(client.get(f"/analytics/incidents?{_window()}&limit=2").json()) == 2
    assert [r["host"] for r in client.get(f"/analytics/incidents?{_window()}&site=ldn").json()] == ["b.ldn.x", "a.ldn.x"]


def test_bad_parameters_are_422(client):
    today = datetime.now(timezone.utc).date()
    for query in (
        f"from={today}&to={today}",
        f"from={today - timedelta(days=367)}&to={today}",
        f"from={today - timedelta(days=7)}&to={today}&weeks=27",
        f"from={today - timedelta(days=7)}&to={today}&weeks=0",
    ):
        response = client.get(f"/analytics/response?{query}")
        assert response.status_code == 422, query
        assert response.json()["error"]["code"] == "invalid_request"
    assert client.get(f"/analytics/incidents?from={today}&to={today}").status_code == 422
    assert client.get("/analytics/response").status_code == 422


# --- prediction, data time ----------------------------------------------------------------------------------


def _post(client, source_id, origin, host="a.ldn.x", chance=0.9, since=None):
    from test_episodes_endpoints import batch

    assert client.post("/forecasts", json=batch(source_id, origin, host=host, chance=chance, since=since)).status_code == 201


def _two_episodes(client):
    """A predicted breach on a.ldn.x (warned 12:30, breach 16:00) and a missed one on b.zur.x."""
    from test_episodes_endpoints import iso

    _post(client, "b-1230", iso(12, 30), chance=0.74)
    _post(client, "b-1600", iso(16, 15), chance=0.95, since=iso(16))
    _post(client, "b-x", iso(14), host="b.zur.x", since=iso(13, 45))


PREDICTION = "from=2026-05-24&to=2026-05-31"


def test_prediction_follows_the_episodes_in_data_time(client):
    _two_episodes(client)

    body = client.get(f"/analytics/prediction?{PREDICTION}").json()

    assert body["clock"] == "data"
    totals = body["totals"]
    assert (totals["breaches"], totals["predicted"], totals["not_predicted"], totals["median_lead_minutes"]) == (2, 1, 1, 210)
    assert body["lead_histogram"][3] == {"bin": "3-4h", "count": 1}
    assert {g["key"]: g["breaches"] for g in body["by_site"]} == {"ldn": 1, "zur": 1}
    assert len(body["weeks"]) == 8 and body["previous"]["breaches"] == 0
    # Placed by the breach, not by the wall clock the episodes were created at (months later).
    assert client.get("/analytics/prediction?from=2026-06-01&to=2026-06-08").json()["totals"]["breaches"] == 0
    assert client.get(f"/analytics/prediction?{PREDICTION}&site=zur").json()["totals"]["breaches"] == 1
    assert client.get(f"/analytics/prediction?{PREDICTION}&metric=LoadAvg").json()["totals"]["breaches"] == 0


def test_posting_the_same_batches_again_changes_nothing(client):
    _two_episodes(client)
    before = client.get(f"/analytics/prediction?{PREDICTION}").json()

    _two_episodes(client)

    assert client.get(f"/analytics/prediction?{PREDICTION}").json() == before


def test_injected_batches_are_in_no_prediction_figure(client):
    from test_episodes_endpoints import iso

    before = client.get(f"/analytics/prediction?{PREDICTION}").json()
    _post(client, "20260530T000000Z/inject-hot.csv", iso(14), since=iso(13, 45))

    assert client.get(f"/analytics/prediction?{PREDICTION}").json() == before


@pytest.mark.parametrize(
    "query",
    [
        "from=2026-05-31&to=2026-05-24",
        "from=2025-01-01&to=2026-05-31",
        f"{PREDICTION}&weeks=27",
        f"{PREDICTION}&weeks=0",
        "from=2026-05-24",
    ],
)
def test_prediction_refuses_a_bad_range(client, query):
    assert client.get(f"/analytics/prediction?{query}").status_code == 422


def test_the_episode_list_takes_a_range_and_a_site_and_matches_the_totals(client):
    _two_episodes(client)

    inside = client.get("/episodes", params={"from": "2026-05-24", "to": "2026-05-31"}).json()
    totals = client.get(f"/analytics/prediction?{PREDICTION}").json()["totals"]

    assert len(inside) == totals["breaches"] + totals["no_breach"] + totals["pending"]
    assert client.get("/episodes", params={"from": "2026-05-31"}).json() == []
    assert client.get("/episodes", params={"to": "2026-05-30"}).json() == []
    assert [e["host"] for e in client.get("/episodes", params={"site": "zur"}).json()] == ["b.zur.x"]
    assert client.get("/episodes", params={"from": "2026-05-31", "to": "2026-05-24"}).status_code == 422


def _flag(client, host, source_id, observed_at):
    body = {"host": host, "source_service": "detection", "source_id": source_id, "score": 0.9, "observed_at": observed_at}
    assert client.post("/submit", json=body).status_code == 201


def test_the_fixed_line_comparison_counts_host_days_once_however_often_a_day_is_replayed(client):
    _two_episodes(client)
    assert client.get(f"/analytics/prediction?{PREDICTION}").json()["baseline"] == {
        "breach_host_days": 2,
        "alert_host_days": None,
    }

    _flag(client, "a.ldn.x", "d-1", "2026-05-30T12:30:00Z")
    _flag(client, "a.ldn.x", "d-2", "2026-05-30T16:15:00Z")  # same host and day
    _flag(client, "b.zur.x", "d-3", "2026-05-29T10:00:00Z")
    _flag(client, "c.ldn.x", "20260530T000000Z/inject-hot.csv", "2026-05-30T10:00:00Z")  # simulated
    first = client.get(f"/analytics/prediction?{PREDICTION}").json()["baseline"]
    assert first == {"breach_host_days": 2, "alert_host_days": 2}

    _flag(client, "a.ldn.x", "d-1-again", "2026-05-30T12:30:00Z")  # the replay restarted
    assert client.get(f"/analytics/prediction?{PREDICTION}").json()["baseline"] == first
    assert client.get(f"/analytics/prediction?{PREDICTION}&site=zur").json()["baseline"] == {
        "breach_host_days": 1,
        "alert_host_days": 1,
    }
    assert client.get("/analytics/prediction?from=2026-06-01&to=2026-06-08").json()["baseline"]["alert_host_days"] == 0


def test_the_scorecard_figures_count_evidence_apart_from_labels_and_flags_within_an_hour(client, act_as, operator):
    act_as(operator)
    _two_episodes(client)  # breaches: a.ldn.x 16:00, b.zur.x 13:45
    labelled = _submit(client, "c.ldn.x", observed_at="2026-05-30T10:00:00Z")
    client.post(f"/verdicts/{labelled['id']}/feedback", json={"label": "real_incident"})
    _submit(client, "a.ldn.x", observed_at="2026-05-30T15:50:00Z")  # unlabelled, breach followed
    _submit(client, "d.ldn.x", observed_at="2026-05-30T10:00:00Z")  # unlabelled, nothing followed
    _submit(client, "b.zur.x", source_service="prediction", observed_at="2026-05-30T14:45:00Z")  # 60 min after
    _submit(client, "b.zur.x", source_service="prediction", observed_at="2026-05-30T14:46:00Z")  # 61 min: the line is 60

    rows = {r["key"]: r for r in client.get(f"/analytics/response?{_window()}").json()["by_source"]}
    flagged = client.get(f"/analytics/prediction?{PREDICTION}").json()["flagged_by"]

    detection = rows["detection"]
    assert [detection[k] for k in ("confirmed", "labelled_real", "labelled_false", "breach_followed")] == [3, 1, 0, 1]
    assert [(k["key"], k["breaches_flagged"]) for k in flagged] == [("detection", 1), ("prediction", 1)]
    # Posting the same forecast batches again changes nothing.
    _two_episodes(client)
    assert client.get(f"/analytics/prediction?{PREDICTION}").json()["flagged_by"] == flagged


def test_flagged_by_is_null_until_a_verdict_carries_observed_at(client):
    _two_episodes(client)

    assert client.get(f"/analytics/prediction?{PREDICTION}").json()["flagged_by"] is None


# --- GET /analytics/scores -------------------------------------------------------------------------------------


def test_scores_bin_each_incident_by_its_peak_and_class(client, act_as, admin):
    act_as(admin)
    real = _submit(client, "a.ldn.x", 0.92)
    false = _submit(client, "b.ldn.x", 0.85)
    _submit(client, "b.ldn.x", 0.88, source_service="prediction")  # the same incident, a higher peak from another model
    _submit(client, "c.ldn.x", 0.5)  # inconclusive: still an incident the line would cut
    _submit(client, "d.tst.x", 0.9)
    _submit(client, "e.ldn.x", 0.9, source_id="inject-1")
    client.post(f"/verdicts/{real['id']}/feedback", json={"label": "real_incident"})
    client.post(f"/verdicts/{false['id']}/feedback", json={"label": "false_alarm"})

    body = client.get(f"/analytics/scores?{_window()}").json()

    assert (body["clock"], body["policy_version"], body["current"]) == ("alert", 1, 0.8)
    assert (body["incidents"], body["unscored"], body["excluded_hosts"]) == (3, 0, 0)
    assert body["bins"] == [
        {"bin": 50, "real": 0, "false_alarm": 0, "breach_followed": 0, "unknown": 1},
        {"bin": 88, "real": 0, "false_alarm": 1, "breach_followed": 0, "unknown": 0},
        {"bin": 92, "real": 1, "false_alarm": 0, "breach_followed": 0, "unknown": 0},
    ]
    prediction = client.get(f"/analytics/scores?{_window()}&source=prediction").json()
    assert prediction["incidents"] == 1 and prediction["bins"][0]["bin"] == 88
    assert client.get(f"/analytics/scores?{_window()}&source=nonsense").status_code == 422


def test_a_host_with_its_own_line_is_counted_out_of_the_fleet_and_has_its_own_histogram(client, act_as, admin):
    act_as(admin)
    _submit(client, "a.ldn.x", 0.9)
    _submit(client, "b.ldn.x", 0.9)
    client.put("/policy", json={**CHANGE, "host_overrides": {"a.ldn.x": 0.6}})

    fleet = client.get(f"/analytics/scores?{_window()}").json()
    own = client.get(f"/analytics/scores?{_window()}&host=a.ldn.x").json()

    assert (fleet["incidents"], fleet["excluded_hosts"], fleet["current"], fleet["policy_version"]) == (1, 1, 0.9, 2)
    assert (own["incidents"], own["excluded_hosts"], own["current"], own["host"]) == (1, 0, 0.6, "a.ldn.x")


def test_scores_refuse_an_empty_or_too_long_range(client):
    today = datetime.now(timezone.utc).date()

    assert client.get(f"/analytics/scores?from={today}&to={today}").status_code == 422
    assert client.get(f"/analytics/scores?from={today - timedelta(days=400)}&to={today}").status_code == 422


def test_an_empty_database_gives_an_empty_histogram(client):
    body = client.get(f"/analytics/scores?{_window()}").json()

    assert (body["incidents"], body["bins"], body["current"]) == (0, [], 0.8)


# --- GET /policy/{version}/impact ------------------------------------------------------------------------------

CHANGE = {"confirm_threshold": 0.9, "expected_version": 1, "reason": "fewer false alarms please"}


def test_a_policy_impact_judges_the_same_alerts_at_both_lines(client, repository, act_as, admin):
    act_as(admin)
    seed = repository.current_policy()
    repository._policies[0] = seed.model_copy(update={"created_at": datetime.now(timezone.utc) - timedelta(days=30)})
    real = _submit(client, "a.ldn.x", 0.95)
    false = _submit(client, "b.ldn.x", 0.85)
    _submit(client, "c.ldn.x", 0.5)
    client.post(f"/verdicts/{real['id']}/feedback", json={"label": "real_incident"})
    client.post(f"/verdicts/{false['id']}/feedback", json={"label": "false_alarm"})
    client.put("/policy", json=CHANGE)

    body = client.get("/policy/2/impact").json()

    assert (body["version"], body["window_hours"], body["complete"], body["unscored"]) == (2, 168, False, 0)
    assert body["from"] == {"version": 1, "confirm_threshold": 0.8} and body["to"] == {"version": 2, "confirm_threshold": 0.9}
    assert body["same_alerts"] == {
        "before": {"confirmed": 2, "real": 1, "false_alarm": 1, "breach_followed": 0},
        "after": {"confirmed": 1, "real": 1, "false_alarm": 0, "breach_followed": 0},
    }
    assert body["what_followed"]["before"]["confirmed"] == 2 and body["what_followed"]["after"]["confirmed"] == 0


def test_the_seed_version_has_no_before_and_an_unknown_version_is_404(client):
    seed = client.get("/policy/1/impact")

    assert seed.status_code == 200
    assert seed.json()["from"] is None and seed.json()["same_alerts"] is None and seed.json()["what_followed"] is None
    assert client.get("/policy/9/impact").status_code == 404
    assert client.get("/policy/history").status_code == 200


def test_a_version_saved_moments_after_the_last_has_a_window_under_a_day(client, act_as, admin):
    act_as(admin)
    client.put("/policy", json=CHANGE)

    body = client.get("/policy/2/impact").json()

    assert body["window_hours"] < 24 and body["followed_hours"] < 24
