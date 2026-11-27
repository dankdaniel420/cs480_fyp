"""Pure policy rules for SCRUM-193: override validation and threshold resolution."""

import math

import pytest
from app.domain.policy import resolve_threshold, validate_host_overrides
from app.schemas import PolicyDocument
from pydantic import ValidationError


def test_none_and_empty_maps_preserve_global_behaviour():
    assert validate_host_overrides(None) == {}
    assert validate_host_overrides({}) == {}


def test_valid_overrides_are_normalised():
    assert validate_host_overrides({"srv-a": 0.6, "srv-b": 0.9}) == {"srv-a": 0.6, "srv-b": 0.9}


@pytest.mark.parametrize(
    "overrides",
    [
        {"srv-a": float("nan")},
        {"srv-a": float("inf")},
        {"srv-a": -float("inf")},
        {"srv-a": 0.0},
        {"srv-a": 1.0},
        {"srv-a": -0.1},
        {"srv-a": 1.1},
        {"srv-a": "0.8"},  # no type coercion
        {"srv-a": True},  # bool is not a threshold
        {"": 0.8},  # empty host id
        {123: 0.8},  # non-string host id
    ],
)
def test_invalid_overrides_are_rejected(overrides):
    with pytest.raises(ValueError):
        validate_host_overrides(overrides)


def test_non_mapping_is_rejected():
    with pytest.raises(ValueError):
        validate_host_overrides(["srv-a"])  # type: ignore[arg-type]


def test_resolution_prefers_override_and_falls_back_to_global():
    overrides = {"srv-a": 0.6}
    assert resolve_threshold(0.8, overrides, "srv-a") == 0.6
    assert resolve_threshold(0.8, overrides, "srv-b") == 0.8
    assert resolve_threshold(0.8, {}, "srv-a") == 0.8


def test_policy_schema_rejects_coercion_and_non_finite():
    with pytest.raises(ValidationError):
        PolicyDocument(confirm_threshold=0.8, host_overrides={"srv-a": "0.6"})
    with pytest.raises(ValidationError):
        PolicyDocument(confirm_threshold=float("nan"))
    with pytest.raises(ValidationError):
        PolicyDocument(confirm_threshold=0.8, host_overrides={"srv-a": 1.0})


def test_policy_schema_accepts_a_valid_document():
    policy = PolicyDocument(confirm_threshold=0.8, host_overrides={"srv-a": 0.6})
    assert policy.confirm_threshold == 0.8
    assert policy.host_overrides == {"srv-a": 0.6}
    assert math.isfinite(policy.confirm_threshold)
