"""
The judge against its own Postgres: a submission is scored, stored, and still
there when it's read back through a different request.
"""

import uuid
from datetime import datetime, timedelta, timezone

import httpx
import pytest


def _submission(score: float, host: str | None = None) -> dict:
    # A fresh host each time: flags for one host join one incident, across runs too.
    return {
        "host": host or f"9002-{uuid.uuid4().hex[:8]}.tst.domain.net",
        "source_service": "detection",
        "source_id": f"e2e-{uuid.uuid4().hex[:8]}",
        "score": score,
        "detail": "raised by the e2e suite",
    }


@pytest.mark.parametrize(
    ("score", "verdict"),
    [
        # JUDGE_CONFIRM_THRESHOLD=0.8 in compose. Nothing is ever a false positive.
        (0.95, "confirmed"),
        (0.6, "inconclusive"),
        (0.1, "inconclusive"),
    ],
)
def test_submissions_are_scored_against_the_configured_thresholds(judge_url: str, score: float, verdict: str):
    response = httpx.post(f"{judge_url}/submit", json=_submission(score), timeout=10.0)

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["verdict"] == verdict
    # Confidence is distance from the nearer end of the scale, not the score.
    assert body["confidence"] == pytest.approx(round(max(score, 1.0 - score), 2))
    assert body["reason"]


def test_a_verdict_is_persisted_and_readable_by_id(judge_url: str):
    submitted = httpx.post(f"{judge_url}/submit", json=_submission(0.9), timeout=10.0).json()

    fetched = httpx.get(f"{judge_url}/verdicts/{submitted['id']}", timeout=10.0)

    assert fetched.status_code == 200, fetched.text
    assert fetched.json() == submitted


def test_recent_verdicts_come_back_newest_first(judge_url: str):
    first = httpx.post(f"{judge_url}/submit", json=_submission(0.9), timeout=10.0).json()
    second = httpx.post(f"{judge_url}/submit", json=_submission(0.9), timeout=10.0).json()

    listed = httpx.get(f"{judge_url}/verdicts", params={"limit": 50}, timeout=10.0).json()

    ids = [verdict["id"] for verdict in listed]
    assert ids.index(second["id"]) < ids.index(first["id"])


def test_unknown_and_invalid_input_return_the_shared_error_shape(judge_url: str):
    missing = httpx.get(f"{judge_url}/verdicts/{uuid.uuid4()}", timeout=10.0)
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "not_found"

    # score must be within [0, 1]
    invalid = httpx.post(f"{judge_url}/submit", json=_submission(7.0), timeout=10.0)
    assert invalid.status_code == 422
    assert invalid.json()["error"]["code"] == "invalid_request"
    assert invalid.headers["X-Request-ID"]


def test_health_and_readiness(judge_url: str):
    assert httpx.get(f"{judge_url}/health").json()["status"] == "ok"

    ready = httpx.get(f"{judge_url}/health/ready", timeout=10.0)
    assert ready.status_code == 200, ready.text


def test_feedback_is_readable_and_writes_need_a_signed_in_user(judge_url: str):
    # Migration 0004 in the real container: an unlabelled verdict is a success
    # with no feedback, and its history is empty.
    verdict = httpx.post(f"{judge_url}/submit", json=_submission(0.9), timeout=10.0).json()

    unlabelled = httpx.get(f"{judge_url}/verdicts/{verdict['id']}/feedback", timeout=10.0)
    assert unlabelled.status_code == 200, unlabelled.text
    assert unlabelled.json() == {"verdict_id": verdict["id"], "feedback": None}
    assert httpx.get(f"{judge_url}/verdicts/{verdict['id']}/feedback/history", timeout=10.0).json() == []

    # Writes need the user's gateway-signed token. Reaching the judge directly
    # gives no identity, so it fails closed rather than trusting the body.
    write = httpx.post(
        f"{judge_url}/verdicts/{verdict['id']}/feedback",
        json={"label": "real_incident", "note": "raised by the e2e suite"},
        timeout=10.0,
    )
    assert write.status_code == 401, write.text
    assert write.json()["error"]["code"] == "unauthenticated"

    missing = httpx.get(f"{judge_url}/verdicts/{uuid.uuid4()}/feedback", timeout=10.0)
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "not_found"


def test_the_policy_is_seeded_and_writes_need_a_signed_in_user(judge_url: str):
    # Migration 0005 in the real container: version 1 is seeded from the env
    # var, every verdict carries the version it was judged under, and neither
    # the policy nor an acknowledgement can be changed without a token.
    policy = httpx.get(f"{judge_url}/policy", timeout=10.0).json()
    verdict = httpx.post(f"{judge_url}/submit", json=_submission(0.9), timeout=10.0).json()

    assert policy["changed_by_name"] == "system" or policy["version"] > 1
    assert verdict["policy_version"] == policy["version"] and verdict["acknowledgement"] is None
    change = {"confirm_threshold": 0.5, "expected_version": policy["version"], "reason": "from the e2e suite"}
    assert httpx.put(f"{judge_url}/policy", json=change, timeout=10.0).status_code == 401
    assert httpx.post(f"{judge_url}/verdicts/{verdict['id']}/acknowledgement", timeout=10.0).status_code == 401


def test_verdict_records_the_decision_score(judge_url: str):
    submitted = httpx.post(f"{judge_url}/submit", json=_submission(0.9), timeout=10.0).json()

    fetched = httpx.get(f"{judge_url}/verdicts/{submitted['id']}", timeout=10.0)

    assert fetched.status_code == 200, fetched.text
    assert fetched.json()["score"] == 0.9


def test_suggestions_are_readable_and_empty_without_feedback(judge_url: str):
    response = httpx.get(f"{judge_url}/policy/suggestions", timeout=10.0)

    assert response.status_code == 200, response.text
    body = response.json()
    assert isinstance(body["policy_version"], int)
    assert body["computed_at"]
    assert body["suggestions"] == []


def test_alert_metrics_endpoint_answers_with_daily_buckets(judge_url: str):
    today = datetime.now(timezone.utc).date()
    tomorrow = today + timedelta(days=1)

    response = httpx.get(
        f"{judge_url}/metrics/alerts",
        params={"from": today.isoformat(), "to": tomorrow.isoformat()},
        timeout=10.0,
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["host"] is None
    assert len(body["days"]) == 1
    assert body["days"][0]["alerts"] >= 0
    assert body["days"][0]["false_alarm_rate"] is None  # nothing labelled in the container
