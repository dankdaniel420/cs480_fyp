"""
The judge verifies the user's gateway-signed token on its own writes, with only
the gateway's public key: nothing reaching the judge directly can act as a user.
"""

from datetime import datetime, timedelta, timezone

import pytest
from conftest import as_user, gateway_token, new_private_key

CHANGE = {"confirm_threshold": 0.75, "expected_version": 1, "reason": "align with the UBS 5% FPR target"}
ADMIN_PERMS = ["alerts:acknowledge", "alerts:feedback", "audit:read", "monitoring:read", "thresholds:write", "users:manage"]


def test_a_valid_admin_token_changes_the_policy_as_that_user(client):
    token = gateway_token(sub="9b0c", name="Ada Admin", perms=ADMIN_PERMS)

    response = client.put("/policy", json=CHANGE, headers=as_user(token))

    assert response.status_code == 200
    assert (response.json()["changed_by"], response.json()["changed_by_name"]) == ("9b0c", "Ada Admin")


def test_the_name_falls_back_to_the_username_then_the_id(client):
    no_name = gateway_token(name="", username="ada", perms=ADMIN_PERMS)
    nothing = gateway_token(sub="9b0c", name="", username="", perms=ADMIN_PERMS)

    client.put("/policy", json=CHANGE, headers=as_user(no_name))
    second = client.put("/policy", json={**CHANGE, "expected_version": 2}, headers=as_user(nothing))

    assert client.get("/policy/history").json()[1]["changed_by_name"] == "ada"
    assert second.json()["changed_by_name"] == "9b0c"


@pytest.mark.parametrize(
    "forged",
    [
        pytest.param({"key": new_private_key()[0]}, id="signed with another key"),
        pytest.param({"kid": "retired"}, id="unknown key id"),
        pytest.param({"aud": "some-other-app"}, id="wrong audience"),
        pytest.param({"iss": "someone-else"}, id="wrong issuer"),
        pytest.param({"exp": datetime.now(timezone.utc) - timedelta(minutes=1)}, id="expired"),
        pytest.param({"typ": "refresh"}, id="not an access token"),
        pytest.param({"key": "an-hmac-secret", "algorithm": "HS256"}, id="HS256, not ES256"),
    ],
)
def test_a_token_the_gateway_did_not_issue_is_a_401(client, forged):
    response = client.put("/policy", json=CHANGE, headers=as_user(gateway_token(perms=ADMIN_PERMS, **forged)))

    assert response.status_code == 401 and response.json()["error"]["code"] == "unauthenticated"


def test_garbage_and_missing_tokens_are_a_401(client):
    assert client.put("/policy", json=CHANGE, headers=as_user("not-a-jwt")).status_code == 401
    assert client.put("/policy", json=CHANGE).status_code == 401


def test_a_valid_token_without_the_permission_is_a_403(client):
    response = client.put("/policy", json=CHANGE, headers=as_user(gateway_token()))

    assert response.status_code == 403
    assert response.json()["error"]["message"] == "Missing required permission: thresholds:write"
