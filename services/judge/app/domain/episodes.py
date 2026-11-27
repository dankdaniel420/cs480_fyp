"""
Breach episodes: did the forecast see a breach coming, and how early. Pure functions, all in data time.

For each (host, metric) the forecasting service reports every batch: the chance of a sustained breach within
the horizon, and since when the readings have been in one (`breached_since`). `track` turns that into a
warning (pending), then its outcome: predicted when the breach came after the first alert, not_predicted when
there was no earlier alert, no_breach when the horizon passed with nothing.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from statistics import median

from app.domain.judging import INJECT_MARKER
from app.domain.outlook import COUNTERS
from app.schemas import Episode, ForecastRecord, Incident, LeadTimeSummary, MetricForecast, MetricLeadTime

# How far an incident's flags may sit from an episode and still be about it (HLD D10).
LINK_SLACK = timedelta(hours=1)


@dataclass(frozen=True)
class Observation:
    """One series in one forecast batch."""

    host: str
    metric: str
    origin: datetime
    chance: float | None  # at the batch's horizon
    threshold: float | None
    breached_since: datetime | None
    # The series as the batch forecast it: kept on the episode this batch opens, if it opens one.
    forecast: MetricForecast | None = None


def observations(record: ForecastRecord) -> list[Observation]:
    """The series of a held forecast that episodes follow: a breach line, and not a cumulative counter or an injection."""
    if INJECT_MARKER in record.source_id:
        return []
    return [
        Observation(
            record.host,
            metric.metric,
            record.origin,
            metric.breach.get(f"{record.horizon_h}h"),
            metric.threshold,
            metric.breached_since,
            metric,
        )
        for metric in record.metrics
        if metric.metric not in COUNTERS and metric.threshold is not None and metric.breach
    ]


def _newest(episodes: list[Episode]) -> datetime | None:
    times = [t for e in episodes for t in (e.predicted_at, e.last_flagged_at, e.breach_at) if t is not None]
    return max(times, default=None)


def track(
    episodes: list[Episode], obs: Observation, *, source_id: str, horizon_h: int, flag_score: float, now: datetime
) -> list[Episode]:
    """
    The episodes to store (new or changed) after `obs`, given every episode on record for its series.
    A batch no newer than what is on record changes nothing, so a replayed run counts once.
    """
    seen = _newest(episodes)
    if seen is not None and obs.origin <= seen:
        return []
    pending = next((e for e in episodes if e.outcome == "pending"), None)

    if obs.breached_since is not None:
        if any(e.breach_at == obs.breached_since for e in episodes):
            return []  # the same run, already recorded
        if pending is None:
            return [
                Episode(
                    id=uuid.uuid4(),
                    host=obs.host,
                    metric=obs.metric,
                    outcome="not_predicted",
                    horizon_h=horizon_h,
                    threshold=obs.threshold,
                    breach_at=obs.breached_since,
                    created_at=now,
                    updated_at=now,
                )
            ]
        # A warning in the breach's own first bucket, or later, is not a warning of it.
        lead = obs.breached_since - pending.predicted_at
        predicted = lead > timedelta(0)
        return [
            pending.model_copy(
                update={
                    "outcome": "predicted" if predicted else "not_predicted",
                    "breach_at": obs.breached_since,
                    "lead_minutes": int(lead.total_seconds() // 60) if predicted else None,
                    "updated_at": now,
                }
            )
        ]

    if obs.chance is not None and obs.chance >= flag_score:
        if pending is not None:
            return [
                pending.model_copy(
                    update={
                        "last_flagged_at": obs.origin,
                        "peak_chance": max(pending.peak_chance or 0.0, obs.chance),
                        "updated_at": now,
                    }
                )
            ]
        return [
            Episode(
                id=uuid.uuid4(),
                host=obs.host,
                metric=obs.metric,
                outcome="pending",
                horizon_h=horizon_h,
                threshold=obs.threshold,
                predicted_at=obs.origin,
                predicted_chance=obs.chance,
                peak_chance=obs.chance,
                last_flagged_at=obs.origin,
                source_id=source_id,
                warning_forecast=obs.forecast,
                created_at=now,
                updated_at=now,
            )
        ]

    if pending is not None and pending.last_flagged_at + timedelta(hours=pending.horizon_h) < obs.origin:
        return [pending.model_copy(update={"outcome": "no_breach", "updated_at": now})]
    return []


def span(episode: Episode) -> tuple[datetime, datetime]:
    """From the warning (or the breach, when there was none) to the breach (or the end of the warning's horizon)."""
    start = episode.predicted_at or episode.breach_at
    end = episode.breach_at or episode.last_flagged_at + timedelta(hours=episode.horizon_h)
    return start, end


def meets(episode: Episode, first: datetime | None, last: datetime | None) -> bool:
    """Whether the episode's span meets [first, last], in data time, widened by LINK_SLACK."""
    if first is None or last is None:
        return False
    start, end = span(episode)
    return start <= last + LINK_SLACK and end >= first - LINK_SLACK


def about_incident(episode: Episode, incident: Incident) -> bool:
    """Whether the episode's span meets the span of the incident's flags, in data time, widened by LINK_SLACK."""
    return not incident.simulated and meets(episode, incident.first_observed_at, incident.last_observed_at)


def _median_lead(episodes: list[Episode]) -> int | None:
    leads = [e.lead_minutes for e in episodes if e.lead_minutes is not None]
    return round(median(leads)) if leads else None


def _breaches(episodes: list[Episode]) -> list[Episode]:
    return [e for e in episodes if e.outcome in ("predicted", "not_predicted")]


def lead_time_summary(episodes: list[Episode]) -> LeadTimeSummary:
    """Counts, not rates, where the sample is small: the share is None until there is a breach to share."""
    breaches = _breaches(episodes)
    predicted = [e for e in breaches if e.outcome == "predicted"]
    return LeadTimeSummary(
        breaches=len(breaches),
        predicted=len(predicted),
        not_predicted=len(breaches) - len(predicted),
        predicted_share=round(len(predicted) / len(breaches), 3) if breaches else None,
        median_lead_minutes=_median_lead(predicted),
        no_breach=sum(e.outcome == "no_breach" for e in episodes),
        pending=sum(e.outcome == "pending" for e in episodes),
        by_metric=[
            MetricLeadTime(
                metric=metric,
                breaches=len(own := _breaches(group)),
                predicted=sum(e.outcome == "predicted" for e in own),
                median_lead_minutes=_median_lead(group),
                no_breach=sum(e.outcome == "no_breach" for e in group),
            )
            for metric in sorted({e.metric for e in episodes})
            if (group := [e for e in episodes if e.metric == metric])
        ],
    )
