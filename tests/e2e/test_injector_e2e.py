"""
The demo incident injector (SCRUM-226), for real: a signed-in user asks the
gateway for a batch-load spike, incoming delivers it on the next pull, and it
goes through cleaning, Service Bus and TranAD to a confirmed, simulated verdict
in the judge, in an incident of its own.

Needs the replay: incoming sizes a spike from the host's replayed range, so the
stack must have `data/raw/telemetry.csv` mounted (it is gitignored). Without it
incoming answers 409 and these tests skip.
Run on a stack of its own: the other e2e modules drop files dated today, which moves the data
service's window off the replay.
"""

from datetime import datetime

import httpx
import pytest
from conftest import replay_host, wait_until


def _ingest(ingestion_url: str) -> list[str]:
    response = httpx.post(f"{ingestion_url}/ingest", timeout=120.0)
    assert response.status_code == 200, response.text
    return response.json()["files"]


@pytest.fixture(scope="module")
def injected(gateway_url, ingestion_url, detection_url, data_url, auth_headers) -> dict:
    """Seed the replay, inject batch-load on a scored, unflagged host, and pull it through."""
    host, _ = replay_host(ingestion_url, detection_url, data_url)

    response = httpx.post(
        f"{gateway_url}/api/demo/inject",
        json={"host": host, "scenario": "batch-load"},
        headers=auth_headers,
        timeout=10.0,
    )
    if response.status_code == 409 and "no replay" in response.text:
        pytest.skip("incoming has no replay mounted (data/raw/telemetry.csv)")
    assert response.status_code == 202, response.text
    injection = response.json()

    files = _ingest(ingestion_url)
    assert len(files) == 1 and files[0].endswith(injection["file"]), files
    return {**injection, "blob": files[0]}


def test_the_injection_is_listed_as_delivered(injected, gateway_url, auth_headers):
    listed = httpx.get(f"{gateway_url}/api/demo/injections", headers=auth_headers, timeout=10.0).json()
    item = next(i for i in listed if i["id"] == injected["id"])
    assert item["status"] == "delivered" and item["bucket"], item
    assert item["values"]["Avg_CPU"] > 0, item


def test_detection_confirms_it_as_a_simulated_verdict(injected, judge_url):
    def verdict():
        verdicts = httpx.get(f"{judge_url}/verdicts", params={"simulated": "true"}, timeout=10.0).json()
        return next((v for v in verdicts if v["source_id"] == injected["blob"]), None)

    found = wait_until(verdict, timeout=120.0, what=f"a verdict for {injected['blob']}")
    assert found["host"] == injected["host"] and found["source_service"] == "detection", found
    assert found["simulated"] is True and found["verdict"] == "confirmed", found["reason"]


def test_it_opens_a_simulated_incident_apart_from_real_ones(injected, judge_url):
    def incident():
        incidents = httpx.get(f"{judge_url}/incidents", params={"simulated": "true"}, timeout=10.0).json()
        return next((i for i in incidents if i["host"] == injected["host"]), None)

    found = wait_until(incident, timeout=120.0, what=f"a simulated incident on {injected['host']}")
    assert found["simulated"] is True and found["status"] == "open", found
    real = httpx.get(f"{judge_url}/incidents", params={"simulated": "false"}, timeout=10.0).json()
    assert found["id"] not in {i["id"] for i in real}


def test_detection_scores_show_the_injected_bucket_over_the_line(injected, gateway_url, auth_headers):
    """The before/after view's scores (SCRUM-227): the injected bucket, over the line, marked simulated.
    (Earlier real buckets only exist once detection has scored more than the replay seed.)"""
    listed = httpx.get(f"{gateway_url}/api/demo/injections", headers=auth_headers, timeout=10.0).json()
    bucket = datetime.fromisoformat(next(i for i in listed if i["id"] == injected["id"])["bucket"].replace("Z", "+00:00"))
    response = httpx.get(f"{gateway_url}/api/demo/scores/{injected['host']}", headers=auth_headers, timeout=10.0)
    assert response.status_code == 200, response.text
    rows = {datetime.fromisoformat(r["time"]): r for r in response.json()}
    assert rows[bucket]["simulated"] is True and rows[bucket]["ratio"] > 1, rows[bucket]
