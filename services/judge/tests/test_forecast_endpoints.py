def _batch(source_id: str, host_cpu: dict[str, float]) -> dict:
    """A forecasting batch in the shape the forecasting service sends."""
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
                "breaching_metrics": ["Avg_CPU"] if chance >= 0.5 else [],
                "metrics": [
                    {
                        "metric": "Avg_CPU",
                        "threshold": 80.0,
                        "sustain": 2,
                        "breach": {"1h": chance, "4h": chance, "12h": chance},
                        "forecast": [{"time": "2026-05-28T23:00:00Z", "p10": 70.0, "p50": 85.0, "p90": 95.0}],
                    },
                    {
                        "metric": "Req/S",
                        "threshold": None,
                        "breach": None,
                        "forecast": [{"time": "2026-05-28T23:00:00Z", "p10": 1.0, "p50": 2.0, "p90": 3.0}],
                    },
                ],
            }
            for host, chance in host_cpu.items()
        ],
    }


def test_every_host_of_a_batch_is_served(client):
    response = client.post("/forecasts", json=_batch("b-1", {"a": 0.9, "b": 0.1}))

    assert response.status_code == 201 and response.json() == {"accepted": 2}
    records = client.get("/forecasts").json()
    assert {r["host"] for r in records} == {"a", "b"}

    a = next(r for r in records if r["host"] == "a")
    assert a["source_id"] == "b-1" and a["will_breach"] and a["breaching_metrics"] == ["Avg_CPU"]
    cpu, req = a["metrics"]
    assert cpu["breach"]["4h"] == 0.9 and cpu["forecast"][0]["p50"] == 85.0
    assert req["breach"] is None and req["threshold"] is None
    assert cpu["sustain"] == 2 and req["sustain"] is None


def test_a_newer_forecast_replaces_a_hosts_previous_one(client):
    client.post("/forecasts", json=_batch("b-1", {"a": 0.2, "c": 0.3}))
    client.post("/forecasts", json=_batch("b-2", {"a": 0.8, "b": 0.1}))

    # Only the newest per host is kept: storing every forecast is a future feature.
    assert [r["source_id"] for r in client.get("/forecasts", params={"host": "a"}).json()] == ["b-2"]
    # A host the newer batch didn't cover keeps its last forecast.
    assert [r["source_id"] for r in client.get("/forecasts", params={"host": "c"}).json()] == ["b-1"]
    assert client.get("/forecasts", params={"host": "nope"}).json() == []
    assert len(client.get("/forecasts").json()) == 3


def test_malformed_forecasts_are_rejected(client):
    batch = _batch("b-1", {"a": 0.9})
    batch["hosts"][0]["metrics"][0]["breach"] = {"2h": 0.5}
    assert client.post("/forecasts", json=batch).status_code == 422

    batch = _batch("b-1", {"a": 0.9})
    batch["hosts"][0]["breach_score"] = 1.5
    assert client.post("/forecasts", json=batch).status_code == 422


def test_history_hours_are_served_when_sent_and_optional_when_not(client):
    client.post("/forecasts", json={**_batch("b-1", {"a": 0.9}), "history_h": 36.75})
    client.post("/forecasts", json=_batch("b-2", {"b": 0.9}))  # an older forecasting image sends none

    served = {r["host"]: r["history_h"] for r in client.get("/forecasts").json()}
    assert served == {"a": 36.75, "b": None}
    assert client.post("/forecasts", json={**_batch("b-3", {"a": 0.9}), "history_h": -1}).status_code == 422


def test_the_count_and_the_basis_are_served_when_sent_and_null_when_not(client):
    batch = _batch("b-1", {"a": 0.9, "b": 0.9})
    batch["hosts"][0]["metrics"][0].update(recent_over=3, basis="recurrence")
    assert client.post("/forecasts", json=batch).status_code == 201

    by_host = {r["host"]: r["metrics"][0] for r in client.get("/forecasts").json()}
    assert (by_host["a"]["recent_over"], by_host["a"]["basis"]) == (3, "recurrence")
    # An older forecasting image sends neither.
    assert (by_host["b"]["recent_over"], by_host["b"]["basis"]) == (None, None)


def test_a_negative_count_or_an_unknown_basis_is_rejected(client):
    for bad in ({"recent_over": -1}, {"basis": "guess"}):
        batch = _batch("b-1", {"a": 0.9})
        batch["hosts"][0]["metrics"][0].update(bad)
        assert client.post("/forecasts", json=batch).status_code == 422
