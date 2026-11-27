"""
The fleet risk outlook: every series whose held forecast gives at least the
forecasting service's own flag level of breaching within its own horizon, the
soonest first. A view over the held forecasts, so nothing is stored.
"""

import uuid
from datetime import timedelta

from app.domain.judging import INJECT_MARKER
from app.schemas import Episode, ForecastRecord, Outlook, OutlookRow
from app.schemas.forecast import MetricForecast

# Cumulative counters, the same set the RCA service keeps (services/rca/app/evidence.py).
# One that only grows crosses its own 99th percentile whenever it grows, so its "breach" is an artefact.
COUNTERS = frozenset({"pgSwapOutGB"})


def _warning(episodes: list[Episode], record: ForecastRecord, metric: MetricForecast) -> Episode | None:
    """The series' standing warning, or the one that just came true: the breach the readings are in."""
    return next(
        (
            e
            for e in episodes
            if (e.host, e.metric) == (record.host, metric.metric)
            and (e.outcome == "pending" or (e.outcome == "predicted" and e.breach_at == metric.breached_since))
        ),
        None,
    )


def _row(
    record: ForecastRecord, metric: MetricForecast, incident_id: uuid.UUID | None, episodes: list[Episode]
) -> OutlookRow | None:
    if metric.metric in COUNTERS or metric.threshold is None or not metric.breach:
        return None
    chance = metric.breach.get(f"{record.horizon_h}h")
    if chance is None or chance < record.flag_score:
        return None
    end = record.origin + timedelta(hours=record.horizon_h)
    steps = [step for step in metric.forecast if step.time <= end]
    median = next((step.time for step in steps if step.p50 >= metric.threshold), None)
    upper = next((step.time for step in steps if step.p90 >= metric.threshold), None)
    warning = _warning(episodes, record, metric)
    return OutlookRow(
        host=record.host,
        metric=metric.metric,
        state="breaching" if metric.breached_since else "likely",
        chance=chance,
        threshold=metric.threshold,
        peak=max((step.p50 for step in steps), default=None),
        expected_at=median or upper,
        expected_basis="median" if median else "upper" if upper else None,
        breached_since=metric.breached_since,
        recent_over=metric.recent_over,
        basis=metric.basis,
        origin=record.origin,
        episode_id=warning.id if warning else None,
        warned_at=warning.predicted_at if warning else None,
        incident_id=incident_id,
        simulated=INJECT_MARKER in record.source_id,
    )


def build_outlook(
    records: list[ForecastRecord], open_incidents: dict[str, uuid.UUID], limit: int, episodes: list[Episode] | None = None
) -> Outlook:
    """
    `open_incidents`: each host's open, real incident; `episodes`: the recorded warnings. Rows already over
    their line first, then soonest, then likeliest; no time last.
    """
    rows = [
        row
        for record in records
        for metric in record.metrics
        if (row := _row(record, metric, open_incidents.get(record.host), episodes or [])) is not None
    ]
    rows.sort(
        key=lambda row: (
            row.state != "breaching",
            row.expected_at is None,
            row.expected_at or row.origin,
            -row.chance,
            row.host,
            row.metric,
        )
    )
    newest = max(records, key=lambda record: record.origin, default=None)
    return Outlook(
        as_of=newest.origin if newest else None,
        received_at=max((record.created_at for record in records), default=None),
        horizon_h=newest.horizon_h if newest else None,
        flag_score=newest.flag_score if newest else None,
        hosts=len(records),
        history_h=newest.history_h if newest else None,
        rows=rows[:limit],
    )
