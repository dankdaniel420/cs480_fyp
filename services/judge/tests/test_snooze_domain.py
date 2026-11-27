"""Snooze: which verdicts break through one, and when a snooze is active."""

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from app.domain.snooze import breaks_through, is_active
from app.schemas import JudgeResult, Snooze

NOW = datetime(2026, 11, 12, 3, 0, tzinfo=timezone.utc)


def verdict(kind: str) -> JudgeResult:
    return JudgeResult(
        id=uuid.uuid4(),
        host="srv-a",
        verdict=kind,
        reason="r",
        confidence=0.9,
        source_service="detection",
        source_id="s",
        created_at=NOW,
    )


@pytest.mark.parametrize(
    ("kind", "event", "previous", "expected"),
    [
        ("confirmed", "opened", None, True),  # a new confirmed incident
        ("confirmed", "escalated", "inconclusive", True),  # an inconclusive one turned confirmed
        ("confirmed", "repeat", "inconclusive", True),
        ("confirmed", "repeat", "confirmed", False),  # a confirmed one flagging again: nothing new
        ("confirmed", "escalated", "confirmed", False),  # worse, but already confirmed
        ("inconclusive", "opened", None, False),
        ("inconclusive", "escalated", "inconclusive", False),
        ("inconclusive", "repeat", "confirmed", False),
    ],
)
def test_only_a_confirmed_open_or_a_turn_to_confirmed_breaks_through(kind, event, previous, expected):
    assert breaks_through(verdict(kind), event, previous) is expected


def test_a_snooze_is_active_until_its_end():
    snooze = Snooze(until=NOW + timedelta(hours=1), reason="noisy", by_name="Olive", created_at=NOW)
    assert is_active(snooze, NOW)
    assert not is_active(snooze, NOW + timedelta(hours=1))  # at `until` it is over
    assert not is_active(snooze, NOW + timedelta(hours=2))
    assert not is_active(None, NOW)
