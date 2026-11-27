"""Breach episodes through the API: POST /forecasts tracks them, GET /episodes, /metrics/lead-time and /outlook read them."""

from datetime import datetime, timedelta, timezone

import pytest

DAY = datetime(2026, 5, 30, tzinfo=timezone.utc)


def iso(hour: int, minute: int = 0) -> str:
    return (DAY + timedelta(hours=hour, minutes=minute)).strftime("%Y-%m-%dT%H:%M:%SZ")


def batch(
    source_id: str, origin: str, host: str = "a", chance: float = 0.9, since: str | None = None, metric: str = "Avg_CPU"
) -> dict:
    """What forecasting sends: one host, one metric with a line, the breach chance at 4 h and since when it is over the line."""
    return {
        "source_id": source_id,
        "origin": origin,
        "horizon_h": 4,
        "flag_score": 0.5,
        "hosts": [
            {
                "host": host,
                "will_breach": chance >= 0.5,
                "breach_score": chance,
                "breaching_metrics": [metric] if chance >= 0.5 else [],
                "metrics": [
                    {
                        "metric": metric,
                        "threshold": 80.0,
                        "breach": {"1h": chance, "4h": chance, "12h": chance},
                        "breached_since": since,
                        "forecast": [{"time": iso(17), "p10": 85.0, "p50": 90.0, "p90": 95.0}],
                    }
                ],
            }
        ],
    }


def post(client, *args, **kwargs) -> None:
    assert client.post("/forecasts", json=batch(*args, **kwargs)).status_code == 201


def flag(client, host: str, source_id: str, observed_at: str, source: str = "forecasting") -> dict:
    body = {"host": host, "source_service": source, "source_id": source_id, "score": 0.9, "observed_at": observed_at}
    response = client.post("/submit", json=body)
    assert response.status_code == 201, response.text
    return response.json()


@pytest.fixture()
def predicted(client):
    """A forecast alert at 12:30 (raised as a verdict) and the breach seen from 16:00."""
    post(client, "b-1230", iso(12, 30), chance=0.74)
    verdict = flag(client, "a", "b-1230", iso(12, 30))
    post(client, "b-1600", iso(16, 15), chance=0.95, since=iso(16))
    return verdict


def test_a_forecast_then_a_breach_is_an_episode_with_its_lead_time_and_its_alert(client, predicted):
    (episode,) = client.get("/episodes").json()
    assert (episode["host"], episode["metric"], episode["outcome"], episode["lead_minutes"]) == (
        "a",
        "Avg_CPU",
        "predicted",
        210,
    )
    assert (episode["predicted_at"], episode["breach_at"]) == (iso(12, 30), iso(16))
    assert episode["forecast_verdict_id"] == predicted["id"] and episode["forecast_incident_id"] == predicted["incident_id"]


def test_episodes_filter_by_host_metric_and_outcome_and_newest_first(client, predicted):
    post(client, "b-x", iso(14), host="b", chance=0.9, since=iso(13, 45))  # a breach nobody warned of
    assert [e["host"] for e in client.get("/episodes").json()] == ["a", "b"]  # by breach: 16:00, then 13:45
    newest = client.get("/episodes", params={"limit": 1}).json()
    assert [e["host"] for e in newest] == ["a"]  # a's breach at 16:00 is newer than b's at 13:45
    assert [e["host"] for e in client.get("/episodes", params={"outcome": "not_predicted"}).json()] == ["b"]
    assert client.get("/episodes", params={"host": "a", "metric": "Avg_CPU"}).json()[0]["outcome"] == "predicted"
    assert client.get("/episodes", params={"metric": "LoadAvg"}).json() == []
    assert client.get("/episodes", params={"outcome": "nonsense"}).status_code == 422


def test_an_incident_lists_the_episode_its_flags_were_about(client, predicted):
    incident = predicted["incident_id"]
    flag(client, "a", "b-1600", iso(16, 15), source="detection")  # joins the same incident, observed 16:15
    (episode,) = client.get("/episodes", params={"incident_id": incident}).json()
    assert episode["outcome"] == "predicted" and episode["breach_at"] == iso(16)


def test_an_incident_observed_long_before_the_episode_gets_none(client):
    post(client, "b-1230", iso(12, 30), chance=0.74)
    post(client, "b-1600", iso(16, 15), chance=0.95, since=iso(16))
    early = flag(client, "a", "old", iso(2, 0), source="detection")
    assert client.get("/episodes", params={"incident_id": early["incident_id"]}).json() == []
    # A different host's incident never matches, however its times fall.
    elsewhere = flag(client, "z", "z-1", iso(12, 30))
    assert client.get("/episodes", params={"incident_id": elsewhere["incident_id"]}).json() == []


def test_a_simulated_incident_and_an_unknown_one(client, predicted):
    simulated = flag(client, "a", "20260530T000000Z/inject-hot.csv", iso(12, 30))
    assert simulated["simulated"] is True
    assert client.get("/episodes", params={"incident_id": simulated["incident_id"]}).json() == []
    assert client.get("/episodes", params={"incident_id": "00000000-0000-0000-0000-000000000000"}).status_code == 404


def test_injected_batches_and_counters_open_no_episode(client):
    post(client, "20260530T000000Z/inject-hot.csv", iso(12, 30))
    post(client, "b-1", iso(12, 45), metric="pgSwapOutGB")
    assert client.get("/episodes").json() == []


def test_the_same_batches_twice_count_once(client, predicted):
    post(client, "b-1230", iso(12, 30), chance=0.74)  # a replay restart
    post(client, "b-1600", iso(16, 15), chance=0.95, since=iso(16))
    assert len(client.get("/episodes").json()) == 1
    assert client.get("/metrics/lead-time").json()["breaches"] == 1


def test_a_batch_from_an_older_forecasting_image_has_no_breach_and_changes_nothing(client):
    body = batch("b-1", iso(12, 30), chance=0.9)
    del body["hosts"][0]["metrics"][0]["breached_since"]
    assert client.post("/forecasts", json=body).status_code == 201
    assert [e["outcome"] for e in client.get("/episodes").json()] == ["pending"]


def test_a_batch_without_a_timezone_in_breached_since_is_refused(client):
    assert client.post("/forecasts", json=batch("b-1", iso(12, 30), since="2026-05-30T16:00:00")).status_code == 422


def test_a_tracking_error_still_stores_the_forecast(client, repository, monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError("database down")

    monkeypatch.setattr(repository, "track_episodes", broken)
    assert client.post("/forecasts", json=batch("b-1", iso(12, 30))).status_code == 201
    assert [r["host"] for r in client.get("/forecasts").json()] == ["a"]


def test_the_lead_time_summary_over_all_episodes(client, predicted):
    post(client, "b-x", iso(14), host="b", chance=0.9, since=iso(13, 45))  # a breach nobody warned of
    post(client, "b-y", iso(8), host="c", chance=0.9)  # a warning ...
    post(client, "b-z", iso(13), host="c", chance=0.1)  # ... whose four hours passed
    summary = client.get("/metrics/lead-time").json()
    assert (summary["breaches"], summary["predicted"], summary["not_predicted"]) == (2, 1, 1)
    assert (summary["predicted_share"], summary["median_lead_minutes"], summary["no_breach"], summary["pending"]) == (
        0.5,
        210,
        1,
        0,
    )
    assert summary["by_metric"] == [
        {"metric": "Avg_CPU", "breaches": 2, "predicted": 1, "median_lead_minutes": 210, "no_breach": 1}
    ]


def test_no_episodes_is_an_empty_summary(client):
    assert client.get("/metrics/lead-time").json() == {
        "breaches": 0,
        "predicted": 0,
        "not_predicted": 0,
        "predicted_share": None,
        "median_lead_minutes": None,
        "no_breach": 0,
        "pending": 0,
        "by_metric": [],
    }


def test_the_outlook_names_the_warning_and_puts_a_breach_first(client):
    post(client, "b-1230", iso(12, 30), host="a", chance=0.74)  # warned, not breaching yet
    post(client, "b-1245", iso(12, 45), host="b", chance=0.9, since=iso(12, 30))  # already over its line
    rows = client.get("/outlook").json()["rows"]
    assert [(r["host"], r["state"]) for r in rows] == [("b", "breaching"), ("a", "likely")]
    assert rows[0]["breached_since"] == iso(12, 30) and rows[0]["warned_at"] is None
    assert rows[1]["warned_at"] == iso(12, 30) and rows[1]["episode_id"] is not None


def test_a_breach_that_was_predicted_keeps_its_warning_in_the_outlook(client, predicted):
    (row,) = client.get("/outlook").json()["rows"]
    assert (row["state"], row["warned_at"], row["breached_since"]) == ("breaching", iso(12, 30), iso(16))


def test_an_episode_is_served_with_the_forecast_its_warning_was_raised_on_and_the_list_leaves_it_out(client, predicted):
    (listed,) = client.get("/episodes").json()
    assert "warning_forecast" not in listed

    detail = client.get(f"/episodes/{listed['id']}").json()

    assert detail["forecast_verdict_id"] == predicted["id"] and detail["lead_minutes"] == 210
    # The batch that opened the warning (74%), not the one that saw the breach (95%).
    assert detail["warning_forecast"]["breach"]["4h"] == 0.74
    assert detail["warning_forecast"]["threshold"] == 80.0 and len(detail["warning_forecast"]["forecast"]) == 1


def test_a_breach_with_no_warning_has_no_forecast_and_an_unknown_episode_is_a_404(client):
    post(client, "b-x", iso(14), host="b", chance=0.9, since=iso(13, 45))
    (listed,) = client.get("/episodes").json()

    assert client.get(f"/episodes/{listed['id']}").json()["warning_forecast"] is None
    assert client.get("/episodes/00000000-0000-0000-0000-000000000000").status_code == 404
    assert client.get("/episodes/not-an-id").status_code == 422
