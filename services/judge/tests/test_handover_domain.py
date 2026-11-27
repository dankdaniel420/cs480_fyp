"""The handover summary's pure rules: the window, the ordering of what is open, and what counts as resolved since."""

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from app.domain.handover import build_summary, check_since, default_since
from app.schemas import Acknowledgement, Incident
from app.schemas.handover import SnoozedHost

NOW = datetime(2026, 11, 12, 12, 0, tzinfo=timezone.utc)


def incident(
    host: str, *, severity="confirmed", opened_min_ago=60, owner=None, resolved_min_ago=None, resolution=None
) -> Incident:
    opened = NOW - timedelta(minutes=opened_min_ago)
    return Incident(
        id=uuid.uuid4(),
        host=host,
        status="open" if resolved_min_ago is None else "resolved",
        severity=severity,
        opened_at=opened,
        last_flag_at=opened,
        flag_count=1,
        peak_score=0.9,
        notified_score=0.9,
        sources=["detection"],
        lead_verdict_id=uuid.uuid4(),
        acknowledgement=Acknowledgement(by="u", by_name=owner, at=opened) if owner else None,
        resolved_at=None if resolved_min_ago is None else NOW - timedelta(minutes=resolved_min_ago),
        resolution=resolution,
        resolved_by_name="Olive" if resolution == "manual" else None,
    )


def summary(since=NOW - timedelta(hours=1), **parts):
    args = {"facts": [], "open_incidents": [], "comments": {}, "resolved": [], "snoozes": []} | parts
    return build_summary(since, NOW, **args)


def test_the_default_window_is_12_hours_or_the_last_handover_and_never_beyond_7_days():
    assert default_since(None, NOW) == NOW - timedelta(hours=12)
    assert default_since(NOW - timedelta(hours=3), NOW) == NOW - timedelta(hours=3)
    assert default_since(NOW - timedelta(days=30), NOW) == NOW - timedelta(days=7)


def test_since_may_not_be_in_the_future_or_more_than_7_days_back():
    check_since(NOW - timedelta(days=7), NOW)
    check_since(NOW, NOW)
    for bad in (NOW + timedelta(seconds=1), NOW - timedelta(days=7, seconds=1)):
        with pytest.raises(ValueError, match="since"):
            check_since(bad, NOW)


def test_open_incidents_go_confirmed_first_then_unowned_then_oldest():
    rows = [
        incident("owned-old", owner="Ada", opened_min_ago=500),
        incident("inconclusive", severity="inconclusive", opened_min_ago=900),
        incident("unowned-new", opened_min_ago=10),
        incident("unowned-old", opened_min_ago=300),
    ]

    assert [r.host for r in summary(open_incidents=rows).open] == ["unowned-old", "unowned-new", "owned-old", "inconclusive"]


def test_an_open_row_carries_owner_snooze_and_newest_comment():
    owned, bare = incident("a", owner="Ada"), incident("b")

    rows = {r.host: r for r in summary(open_incidents=[owned, bare], comments={owned.id: ("restarted", "Olive")}).open}

    assert (rows["a"].owner_name, rows["a"].last_comment, rows["a"].last_comment_by) == ("Ada", "restarted", "Olive")
    assert (rows["b"].owner_name, rows["b"].last_comment, rows["b"].snooze) == (None, None, None)


def test_resolved_rows_are_those_resolved_in_the_window_newest_first_and_a_missing_label_stays_none():
    inside_new = incident("new", resolved_min_ago=5, resolution="manual")
    inside_old = incident("old", resolved_min_ago=50, resolution="quiet")
    before = incident("before", resolved_min_ago=120, resolution="quiet")

    done = summary(resolved=[(inside_old, "false_alarm"), (before, None), (inside_new, None)]).resolved

    assert [(r.host, r.label, r.resolution, r.resolved_by_name) for r in done] == [
        ("new", None, "manual", "Olive"),
        ("old", "false_alarm", "quiet", None),
    ]


def test_snoozes_come_soonest_ending_first():
    def snooze(host, hours):
        return SnoozedHost(host=host, until=NOW + timedelta(hours=hours), reason="r", by_name="Olive", created_at=NOW)

    assert [s.host for s in summary(snoozes=[snooze("late", 4), snooze("soon", 1)]).snoozed] == ["soon", "late"]
