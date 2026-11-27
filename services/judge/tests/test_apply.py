"""SCRUM-195: pure review-and-apply logic."""

from app.domain.apply import evidence_changed, format_apply_reason, merge_host_override, remove_host_override


def test_merge_preserves_unrelated_overrides_and_global():
    overrides = {"srv-a": 0.6, "srv-b": 0.7}
    merged = merge_host_override(overrides, "srv-c", 0.8)
    assert merged == {"srv-a": 0.6, "srv-b": 0.7, "srv-c": 0.8}
    assert overrides == {"srv-a": 0.6, "srv-b": 0.7}  # input untouched


def test_merge_replaces_an_existing_host():
    assert merge_host_override({"srv-a": 0.6}, "srv-a", 0.9) == {"srv-a": 0.9}


def test_removal_restores_global_fallback():
    assert remove_host_override({"srv-a": 0.6, "srv-b": 0.7}, "srv-a") == {"srv-b": 0.7}


def test_reason_uses_exact_ticket_format():
    assert format_apply_reason(12) == "operator feedback: 12 labels"


def test_evidence_change_detection():
    assert evidence_changed("abc", "def") is True
    assert evidence_changed("abc", "abc") is False
    assert evidence_changed(None, "def") is True
