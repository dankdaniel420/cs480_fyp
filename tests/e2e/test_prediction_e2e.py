"""
The prediction path, for real: a CSV lands in the incoming service, the
cleaning service publishes it to Service Bus, the prediction service scores it
with the committed MoE bundle (models/pyod/moe_w1_005_Standard_prc_p99_min1_v2_joint.joblib), submits
the host it flags to the judge, and publishes every scored bucket to monitoring.
"""

import uuid
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from conftest import INCOMING_DIR, wait_until

# The experts are per host, so these are two hosts the bundle was trained on:
# one at a load of 15 per core (4 cores), one at its own last training readings.
BUSY = "4595.ldn.domain.net"
CALM = "8604.she.domain.net"
READINGS = {
    BUSY: {
        "Avg Queue": 0.16,
        "Avg Wait": 0.17,
        "Avg_CPU": 11.65,
        "BandwPct": 0.02,
        "LoadAvg": 60,
        "Req/S": 0.17,
        "Write/S": 0.67,
        "memFreeGB": 12,
        "memTotalGB": 15,
        "memUsedGB": 3,
        "pgSwapOutGB": 391,
    },
    CALM: {
        "Avg Queue": 0.0054,
        "Avg Wait": 0.33,
        "Avg_CPU": 3.05,
        "BandwPct": 0.033,
        "LoadAvg": 0.69,
        "Req/S": 0.33,
        "Write/S": 2.67,
        "memFreeGB": 13,
        "memTotalGB": 15,
        "memUsedGB": 3,
        "pgSwapOutGB": 11,
    },
}
# Each run's buckets are newer than any earlier run's, which the service has already scored.
START = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0) - timedelta(days=2)


def _splunk_csv() -> str:
    """A day and an hour of both hosts (100 rows): past the 96-row warm-up."""
    start = START
    columns = [(host, metric) for host, metrics in READINGS.items() for metric in metrics]
    header = "_time," + ",".join(f"{metric}: {host}" for host, metric in columns)
    values = ",".join(str(READINGS[host][metric]) for host, metric in columns)
    rows = [f"{(start + timedelta(minutes=15 * i)).isoformat()},{values}" for i in range(100)]
    return "\n".join([header, *rows]) + "\n"


@pytest.fixture(scope="module")
def batch(ingestion_url: str, prediction_url: str) -> str:
    """Drop the file in, trigger one cycle, return the archived blob name (the batch id)."""
    INCOMING_DIR.mkdir(parents=True, exist_ok=True)
    dropped = INCOMING_DIR / f"e2e-{uuid.uuid4().hex[:8]}.csv"
    dropped.write_text(_splunk_csv())
    try:
        response = httpx.post(f"{ingestion_url}/ingest", timeout=60.0)
        assert response.status_code == 200, response.text
        files = response.json()["files"]
        assert len(files) == 1, files
    finally:
        dropped.unlink(missing_ok=True)
    return files[0]


def test_both_hosts_are_scored_up_to_the_newest_bucket(batch: str, prediction_url: str):
    newest = (START + timedelta(minutes=15 * 99)).isoformat()
    hosts = wait_until(
        lambda: (
            all(
                (h := httpx.get(f"{prediction_url}/health", timeout=5.0).json()["hosts"]).get(host, {}).get("last_scored")
                == newest
                for host in READINGS
            )
            and h
        ),
        what=f"prediction to score both hosts from {batch}",
    )
    assert set(READINGS) <= set(hosts)


def test_the_judge_gets_one_flag_for_the_busy_host_only(batch: str, judge_url: str):
    def flags():
        verdicts = httpx.get(f"{judge_url}/verdicts", params={"limit": 200}, timeout=10.0).json()
        return [v for v in verdicts if v["source_id"].startswith(batch) and v["source_service"] == "prediction"]

    wait_until(flags, what=f"the judge to record prediction's flag for {BUSY}")
    (flag,) = flags()  # a day of history, but only the newest bucket goes to the judge; the calm host none
    assert flag["host"] == BUSY
    assert flag["source_id"] == f"{batch}:{BUSY}"[:128]


def test_monitoring_stores_every_bucket_and_scores_it(batch: str, monitoring_url: str):
    """Prediction publishes all 200 scored buckets; monitoring scores them against the same clean batch."""

    def scored():
        body = httpx.get(f"{monitoring_url}/performance", timeout=30.0).json()
        hosts = body.get("per_host_7d") or {}
        return body if all(hosts.get(h, {}).get("buckets") == 100 for h in READINGS) else None

    body = wait_until(scored, what=f"monitoring to store and score {batch}")
    busy, calm = body["per_host_7d"][BUSY], body["per_host_7d"][CALM]
    assert busy["tp"] == 100 and busy["fn"] == 0  # 15 load per core: critical every bucket, flagged every bucket
    assert calm["fp"] == 0 and calm["tp"] == 0
    assert body["model_version"] == "moe_w1_005_Standard_prc_p99_min1_v2_joint"
