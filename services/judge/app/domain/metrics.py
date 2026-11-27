"""
SCRUM-196: daily alert-volume and labelled-false-alarm-rate aggregation.

"Alert" means a confirmed verdict, counted on its decision timestamp in UTC
half-open day buckets `[from, to)`. The false-alarm rate is the false-discovery
fraction among labelled alerts: labelled false divided by labelled real plus
labelled false. An unlabelled day is reported with a null rate, never as zero
noise. Live operator labels cannot identify unalerted incidents, so this
endpoint cannot establish recall; SCRUM-197 measures recall against ground
truth.
"""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

MAX_RANGE_DAYS = 366


@dataclass(frozen=True)
class AlertRecord:
    """One confirmed verdict plus its current feedback label, if any."""

    host: str
    created_at: datetime
    label: str | None


@dataclass(frozen=True)
class DayMetrics:
    date: date
    alerts: int
    labelled_real: int
    labelled_false: int
    labelled_coverage: int
    false_alarm_rate: float | None


def _utc_date(value: datetime) -> date:
    if value.tzinfo is not None:
        value = value.astimezone(timezone.utc)
    return value.date()


def daily_alert_metrics(
    records: list[AlertRecord],
    host: str | None,
    from_date: date,
    to_date: date,
) -> list[DayMetrics]:
    """Aggregate confirmed verdicts into UTC day buckets, zero-filled in order."""
    if from_date >= to_date:
        raise ValueError("from must be before to")
    if (to_date - from_date).days > MAX_RANGE_DAYS:
        raise ValueError(f"date range exceeds {MAX_RANGE_DAYS} days")

    counts: dict[date, list[int]] = defaultdict(lambda: [0, 0, 0])  # alerts, real, false
    for record in records:
        if host is not None and record.host != host:
            continue
        day = _utc_date(record.created_at)
        if from_date <= day < to_date:
            bucket = counts[day]
            bucket[0] += 1
            if record.label == "real_incident":
                bucket[1] += 1
            elif record.label == "false_alarm":
                bucket[2] += 1

    days: list[DayMetrics] = []
    cursor = from_date
    while cursor < to_date:
        alerts, real, false = counts[cursor]
        coverage = real + false
        rate = (false / coverage) if coverage > 0 else None
        days.append(
            DayMetrics(
                date=cursor,
                alerts=alerts,
                labelled_real=real,
                labelled_false=false,
                labelled_coverage=coverage,
                false_alarm_rate=rate,
            )
        )
        cursor += timedelta(days=1)
    return days
