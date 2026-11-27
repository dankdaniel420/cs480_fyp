"""
Snoozing a host: while it is snoozed its inconclusive alerts and escalations notify nobody. A confirmed
alert is never silenced, so a snooze set for noise cannot hide the one real incident.
"""

from datetime import datetime

from app.schemas import IncidentEvent, JudgeResult, Snooze, Verdict


def is_active(snooze: Snooze | None, now: datetime) -> bool:
    return snooze is not None and snooze.until > now


def breaks_through(result: JudgeResult, event: IncidentEvent, previous_severity: Verdict | None) -> bool:
    """A confirmed verdict that opens an incident, or that turns an inconclusive one confirmed."""
    return result.verdict == "confirmed" and (event == "opened" or previous_severity == "inconclusive")
