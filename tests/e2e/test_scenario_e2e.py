"""
A breach scenario, live: start the first upcoming one through the gateway, then
advance the real replay one pull at a time, as the dashboard does, and check the
forecasting service raises its alert for the host before the breach arrives.

Needs the replay (data/raw/telemetry.csv mounted) and the forecasting model; skips
without the replay. Run it on a stack of its own and without cron, so only this
test moves the replay: the other e2e modules drop files dated today.
"""

from datetime import datetime, timedelta

import httpx
import pytest
from conftest import wait_until

MAX_PULLS = 40  # the 5 h run-up is 20 buckets, plus slack


def _advance(gateway_url: str, auth_headers: dict) -> list[str]:
    response = httpx.post(f"{gateway_url}/api/demo/advance", headers=auth_headers, timeout=300.0)
    assert response.status_code == 200, response.text
    return response.json()["files"]


def _scored(forecasting_url: str, files: list[str]) -> None:
    """Wait until forecasting has worked through this pull, so the alert check sees its result."""
    if files:
        wait_until(
            lambda: httpx.get(f"{forecasting_url}/health", timeout=5.0).json()["last_batch"] == files[-1],
            timeout=300.0,
            what=f"forecasting to process {files[-1]}",
        )


def _forecast_alert(judge_url: str, host: str, since: datetime) -> dict | None:
    verdicts = httpx.get(f"{judge_url}/verdicts", params={"limit": 200}, timeout=10.0).json()
    return next(
        (
            v
            for v in verdicts
            if v["host"] == host and v["source_service"] == "forecasting" and datetime.fromisoformat(v["created_at"]) >= since
        ),
        None,
    )


def test_a_started_scenario_is_predicted_before_its_breach(
    gateway_url, ingestion_url, judge_url, forecasting_url, auth_headers
):
    listed = httpx.get(f"{gateway_url}/api/demo/scenarios", headers=auth_headers, timeout=10.0)
    if listed.status_code == 404:
        pytest.skip("demo mode is off")
    if listed.json()["replay_time"] is None:
        _scored(forecasting_url, _advance(gateway_url, auth_headers))  # the 28-day seed
        listed = httpx.get(f"{gateway_url}/api/demo/scenarios", headers=auth_headers, timeout=10.0)
    if listed.json()["replay_time"] is None:
        pytest.skip("incoming has no replay mounted (data/raw/telemetry.csv)")

    scenario = listed.json()["upcoming"][0]
    onset = datetime.fromisoformat(scenario["onset"])
    started = httpx.post(f"{gateway_url}/api/demo/scenarios/{scenario['id']}/start", headers=auth_headers, timeout=10.0)
    assert started.status_code == 202, started.text
    since = datetime.now(tz=onset.tzinfo) - timedelta(seconds=5)  # verdicts carry wall-clock time

    alert_at = None
    for _ in range(MAX_PULLS):
        files = _advance(gateway_url, auth_headers)
        _scored(forecasting_url, files)
        state = httpx.get(f"{gateway_url}/api/demo/scenarios", headers=auth_headers, timeout=10.0).json()
        replay_time = datetime.fromisoformat(state["replay_time"])
        if alert_at is None and _forecast_alert(judge_url, scenario["host"], since):
            alert_at = replay_time
        if replay_time >= onset:
            break

    assert alert_at is not None, f"no forecasting alert for {scenario['host']} before {onset}"
    lead = onset - alert_at
    print(f"{scenario['id']}: forecasting alerted {lead} before the breach (offline test: {scenario['lead_h']} h)")
    assert lead > timedelta(0)
