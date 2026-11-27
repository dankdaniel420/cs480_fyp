"""GET /outlook over the in-memory forecast store and repository."""


def _batch(source_id: str, host_cpu: dict[str, float]) -> dict:
    """A forecasting batch: CPU at `chance` with a median that reaches the 80 line at 23:30."""
    steps = [("2026-05-28T23:00:00Z", 70.0), ("2026-05-28T23:15:00Z", 75.0), ("2026-05-28T23:30:00Z", 85.0)]
    return {
        "source_id": source_id,
        "origin": "2026-05-28T22:45:00Z",
        "horizon_h": 4,
        "flag_score": 0.5,
        "hosts": [
            {
                "host": host,
                "will_breach": chance >= 0.5,
                "breach_score": chance,
                "metrics": [
                    {
                        "metric": "Avg_CPU",
                        "threshold": 80.0,
                        "breach": {"1h": chance, "4h": chance, "12h": chance},
                        "forecast": [{"time": t, "p10": v - 5, "p50": v, "p90": v + 5} for t, v in steps],
                    },
                    {
                        "metric": "pgSwapOutGB",
                        "threshold": 1.0,
                        "breach": {"1h": 0.98, "4h": 0.98, "12h": 0.98},
                        "forecast": [{"time": t, "p10": 2.0, "p50": 2.0, "p90": 2.0} for t, _ in steps],
                    },
                ],
            }
            for host, chance in host_cpu.items()
        ],
    }


def _flag(client, host: str, source_id: str) -> dict:
    flag = {"host": host, "source_service": "forecasting", "source_id": source_id, "score": 0.9}
    response = client.post("/submit", json=flag)
    assert response.status_code == 201, response.text
    return response.json()


def test_the_outlook_lists_likely_breaches_with_the_hosts_open_incident(client):
    client.post("/forecasts", json=_batch("b-1", {"a": 0.9, "b": 0.6, "c": 0.4}))
    incident = _flag(client, "a", "b-1")["incident_id"]

    response = client.get("/outlook")

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["as_of"] == "2026-05-28T22:45:00Z" and body["horizon_h"] == 4 and body["flag_score"] == 0.5
    assert body["hosts"] == 3 and body["received_at"] is not None
    assert [(row["host"], row["metric"]) for row in body["rows"]] == [("a", "Avg_CPU"), ("b", "Avg_CPU")]
    a, b = body["rows"]
    assert a == {
        "host": "a",
        "metric": "Avg_CPU",
        "state": "likely",
        "chance": 0.9,
        "threshold": 80.0,
        "peak": 85.0,
        "expected_at": "2026-05-28T23:30:00Z",
        "expected_basis": "median",
        "breached_since": None,
        "recent_over": None,
        "basis": None,
        "origin": "2026-05-28T22:45:00Z",
        "episode_id": a["episode_id"],
        "warned_at": "2026-05-28T22:45:00Z",
        "incident_id": incident,
        "simulated": False,
    }
    assert a["episode_id"] is not None and b["incident_id"] is None
    assert client.get("/outlook", params={"limit": 1}).json()["rows"] == [a]


def test_a_simulated_incident_is_not_linked_and_an_injected_forecast_is_marked(client):
    client.post("/forecasts", json=_batch("inject-20260528-a", {"a": 0.9}))
    _flag(client, "a", "inject-20260528-a")

    (row,) = client.get("/outlook").json()["rows"]

    assert row["simulated"] and row["incident_id"] is None


def test_no_forecast_held_is_an_empty_outlook(client):
    assert client.get("/outlook").json() == {
        "as_of": None,
        "received_at": None,
        "horizon_h": None,
        "flag_score": None,
        "hosts": 0,
        "history_h": None,
        "rows": [],
    }
    assert client.get("/outlook", params={"limit": 0}).status_code == 422
