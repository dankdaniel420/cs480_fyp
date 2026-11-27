"""
The versioned policy: seeded from the env var, changed only by thresholds:write
with a reason, protected against lost updates, applied from the next submit and
never retroactively.
"""

import pytest

FLAG = {"host": "srv-ldn-014", "source_service": "prediction", "source_id": "pred-1", "score": 0.77}
CHANGE = {"confirm_threshold": 0.75, "expected_version": 1, "reason": "align with the UBS 5% FPR target"}


def test_version_one_is_seeded_from_the_env_var_as_system(client):
    policy = client.get("/policy").json()

    assert (policy["version"], policy["changed_by"]) == (1, None)
    assert policy["policy"] == {"confirm_threshold": 0.8, "host_overrides": {}}
    assert policy["changed_by_name"] == "system" and policy["reason"] == "Seeded from JUDGE_CONFIRM_THRESHOLD"


def test_readiness_reports_the_active_version(client):
    assert client.get("/health/ready").json()["policy_version"] == 1


def test_every_verdict_records_the_version_it_was_judged_under(client):
    assert client.post("/submit", json=FLAG).json()["policy_version"] == 1


def test_an_admin_change_applies_from_the_next_submit_only(client, act_as, admin):
    before = client.post("/submit", json=FLAG).json()
    act_as(admin)

    saved = client.put("/policy", json=CHANGE)
    after = client.post("/submit", json=FLAG).json()

    assert saved.status_code == 200
    assert (saved.json()["version"], saved.json()["changed_by"], saved.json()["changed_by_name"]) == (2, admin.id, admin.name)
    assert (before["verdict"], before["policy_version"]) == ("inconclusive", 1)
    assert (after["verdict"], after["policy_version"]) == ("confirmed", 2)
    # Not retroactive: the earlier verdict keeps its outcome.
    assert client.get(f"/verdicts/{before['id']}").json()["verdict"] == "inconclusive"


def test_a_host_override_beats_the_global_threshold(client, act_as, admin):
    act_as(admin)
    client.put("/policy", json={**CHANGE, "confirm_threshold": 0.9, "host_overrides": {"srv-ldn-014": 0.7}})

    assert client.post("/submit", json=FLAG).json()["verdict"] == "confirmed"
    assert client.post("/submit", json={**FLAG, "host": "srv-ldn-015"}).json()["verdict"] == "inconclusive"


def test_a_stale_version_is_a_409_with_the_current_policy(client, act_as, admin):
    act_as(admin)
    client.put("/policy", json=CHANGE)

    response = client.put("/policy", json={**CHANGE, "confirm_threshold": 0.9})

    assert response.status_code == 409
    error = response.json()["error"]
    assert error["message"] == "Policy is now at version 2, saved by Ada Admin"
    assert error["current"]["version"] == 2 and error["current"]["policy"]["confirm_threshold"] == 0.75


def test_a_restore_is_a_new_version_so_the_history_shows_it(client, act_as, admin):
    act_as(admin)
    client.put("/policy", json=CHANGE)
    client.put("/policy", json={"confirm_threshold": 0.8, "expected_version": 2, "reason": "Restore version 1"})

    history = client.get("/policy/history").json()

    assert [(p["version"], p["policy"]["confirm_threshold"]) for p in history] == [(3, 0.8), (2, 0.75), (1, 0.8)]
    assert [p["version"] for p in client.get("/policy/history", params={"limit": 1, "offset": 1}).json()] == [2]


@pytest.mark.parametrize(
    "change",
    [
        {**CHANGE, "confirm_threshold": 0.0},
        {**CHANGE, "confirm_threshold": 1.0},
        {**CHANGE, "confirm_threshold": 1.5},
        {k: v for k, v in CHANGE.items() if k != "reason"},
        {**CHANGE, "reason": "   too short  "},
        {**CHANGE, "reason": "x" * 501},
        {**CHANGE, "expected_version": 0},
        {**CHANGE, "weights": {"detection": 2}},
    ],
    ids=[
        "0 confirms all",
        "1 confirms none",
        "above 1",
        "no reason",
        "short reason",
        "long reason",
        "bad version",
        "unknown knob",
    ],
)
def test_guardrails(client, act_as, admin, change):
    act_as(admin)

    response = client.put("/policy", json=change)

    assert response.status_code == 422 and response.json()["error"]["code"] == "invalid_request"
    assert client.get("/policy").json()["version"] == 1


def test_an_operator_cannot_change_the_policy(client, act_as, operator):
    act_as(operator)

    assert client.put("/policy", json=CHANGE).status_code == 403


def test_everyone_can_read_the_policy_without_a_token(client):
    assert client.get("/policy").status_code == 200 and client.get("/policy/history").status_code == 200
