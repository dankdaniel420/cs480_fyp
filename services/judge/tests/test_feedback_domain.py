"""Pure feedback rules and the permission rule, tested without transport or storage."""

import uuid
from datetime import datetime, timezone

from app.core.security import FEEDBACK_PERMISSION, Actor
from app.domain.feedback import is_same_revision, normalize_note
from app.schemas import FeedbackRecord

NOW = datetime(2026, 10, 1, 12, 0, tzinfo=timezone.utc)


def _record(**overrides) -> FeedbackRecord:
    fields = {
        "verdict_id": uuid.uuid4(),
        "label": "real_incident",
        "note": "note",
        "actor_id": "u-1",
        "actor_name": "Op One",
        "revision": 1,
        "created_at": NOW,
        "updated_at": NOW,
    }
    fields.update(overrides)
    return FeedbackRecord(**fields)


def test_normalize_note():
    assert normalize_note(None) is None
    assert normalize_note("") is None
    assert normalize_note("   ") is None
    assert normalize_note("  hi  ") == "hi"


def test_is_same_revision_without_a_current_label():
    assert is_same_revision(None, label="real_incident", note=None, actor_id="u-1") is False


def test_is_same_revision_matches_the_current_one():
    assert is_same_revision(_record(), label="real_incident", note="note", actor_id="u-1") is True


def test_is_same_revision_detects_any_change():
    current = _record()
    assert is_same_revision(current, label="false_alarm", note="note", actor_id="u-1") is False
    assert is_same_revision(current, label="real_incident", note="other", actor_id="u-1") is False
    assert is_same_revision(current, label="real_incident", note="note", actor_id="u-2") is False


def test_permission_rule():
    permitted = Actor(id="u", name="n", permissions=frozenset({FEEDBACK_PERMISSION}))
    assert permitted.can(FEEDBACK_PERMISSION)
    assert not permitted.can("thresholds:write")
    assert not Actor(id="v", name="n").can(FEEDBACK_PERMISSION)
    # No wildcard: a permission is granted by name or not at all.
    assert not Actor(id="r", name="root", permissions=frozenset({"*"})).can(FEEDBACK_PERMISSION)
