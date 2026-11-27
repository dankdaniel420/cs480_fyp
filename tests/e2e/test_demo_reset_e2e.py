"""
The demo reset (SCRUM-228), for real: inject an incident, then one reset hides
everything it caused in every store, while every real record stays exactly as
it was. Needs the replay mounted, like test_injector_e2e.
Run on a stack of its own: the other e2e modules drop files dated today, which moves the data
service's window off the replay.
"""

import time
from datetime import datetime

import httpx
import pytest
from conftest import replay_host, wait_until


def _ingest(ingestion_url: str) -> list[str]:
    response = httpx.post(f"{ingestion_url}/ingest", timeout=120.0)
    assert response.status_code == 200, response.text
    return response.json()["files"]


def _real_verdicts(judge_url: str) -> list[dict]:
    return httpx.get(f"{judge_url}/verdicts", params={"simulated": "false", "limit": 500}, timeout=10.0).json()


@pytest.fixture(scope="module")
def injected(gateway_url, ingestion_url, detection_url, data_url, judge_url, auth_headers) -> dict:
    host, health = replay_host(ingestion_url, detection_url, data_url, pick=-1)  # the other end from the injector test
    # The injection overrides the newest replayed bucket: wait until the charts have it, then keep its real reading.
    newest = datetime.fromisoformat(health["last_bucket"])

    def real_reading():
        points = httpx.get(f"{data_url}/hosts/{host}/metrics", timeout=10.0).json()["points"]
        return next((p for p in points if datetime.fromisoformat(p["_time"].replace("Z", "+00:00")) == newest), None)

    before = wait_until(real_reading, timeout=60.0, what=f"the data service to show {newest} for {host}")
    response = httpx.post(
        f"{gateway_url}/api/demo/inject", json={"host": host, "scenario": "batch-load"}, headers=auth_headers, timeout=10.0
    )
    if response.status_code == 409 and "no replay" in response.text:
        pytest.skip("incoming has no replay mounted (data/raw/telemetry.csv)")
    assert response.status_code == 202, response.text
    real_before = _real_verdicts(judge_url)
    [blob] = _ingest(ingestion_url)
    wait_until(
        lambda: any(
            v["source_id"] == blob
            for v in httpx.get(f"{judge_url}/verdicts", params={"simulated": "true"}, timeout=10.0).json()
        ),
        timeout=120.0,
        what=f"the injected verdict for {blob}",
    )
    # The charts show the spike before the reset, so the reset test below proves something.
    wait_until(lambda: (r := real_reading()) and r != before, timeout=60.0, what="the charts to show the injected spike")
    return {"host": host, "blob": blob, "real_before": real_before, "reading_before": before, "real_reading": real_reading}


@pytest.fixture(scope="module")
def reset(injected, gateway_url, auth_headers) -> dict:
    started = time.monotonic()
    response = httpx.post(f"{gateway_url}/api/demo/reset", headers=auth_headers, timeout=120.0)
    assert response.status_code == 200, response.text
    return {**response.json(), "seconds": time.monotonic() - started}


def test_every_store_reports_done_within_a_minute(reset):
    assert reset["status"] == "done", reset["stores"]
    assert reset["seconds"] < 60
    assert reset["stores"]["judge"]["hidden_verdicts"] >= 1
    assert reset["stores"]["ingestion"]["hidden"] >= 1


def test_the_injected_verdict_is_hidden_but_kept(injected, reset, judge_url):
    shown = httpx.get(f"{judge_url}/verdicts", params={"simulated": "true"}, timeout=10.0).json()
    assert all(v["source_id"] != injected["blob"] for v in shown)
    kept = httpx.get(f"{judge_url}/verdicts", params={"simulated": "true", "include_reset": "true"}, timeout=10.0).json()
    assert any(v["source_id"] == injected["blob"] and v["reset_at"] for v in kept)


def test_no_simulated_incident_stays_open(reset, judge_url):
    assert httpx.get(f"{judge_url}/incidents", params={"simulated": "true", "status": "open"}, timeout=10.0).json() == []


def test_detection_forgets_the_injected_flag(injected, reset, detection_url):
    assert injected["host"] not in httpx.get(f"{detection_url}/health", timeout=5.0).json()["flagged"]


def test_charts_show_the_real_reading_again(injected, reset):
    assert injected["real_reading"]() == injected["reading_before"]


def test_the_injection_list_is_empty(reset, gateway_url, auth_headers):
    assert httpx.get(f"{gateway_url}/api/demo/injections", headers=auth_headers, timeout=10.0).json() == []


def test_real_verdicts_are_untouched(injected, reset, judge_url):
    after = {v["id"]: v for v in _real_verdicts(judge_url)}
    for verdict in injected["real_before"]:
        assert after[verdict["id"]] == verdict


def test_a_second_reset_hides_nothing_more(reset, gateway_url, auth_headers):
    again = httpx.post(f"{gateway_url}/api/demo/reset", headers=auth_headers, timeout=120.0).json()
    assert again["status"] == "done"
    assert again["stores"]["judge"]["hidden_verdicts"] == 0 and again["stores"]["ingestion"]["hidden"] == 0
