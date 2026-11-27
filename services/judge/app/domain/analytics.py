"""
Management analytics. Over incidents, in alert time (the wall clock people acted on); over breach episodes,
in data time (the readings' clock), where a forecast and a breach can be compared.

Windows are UTC days, half-open `[from, to)`, like `domain/metrics.py`. An
incident is placed by `confirmed_at`, or `opened_at` if it was never confirmed.
A share is null when its denominator is 0, and a median when there is nothing
to take it over. Nothing here is grouped by person.
"""

import statistics
import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone

from app.domain.metrics import MAX_RANGE_DAYS
from app.schemas import Episode
from app.schemas.analytics import (
    Baseline,
    ChanceBin,
    FlaggedBy,
    WarnedBy,
    IncidentRow,
    LeadBin,
    PredictionGroup,
    PredictionReport,
    PredictionTotals,
    PredictionWeek,
    ResponseGroup,
    ResponseReport,
    ResponseTotals,
    ResponseWeek,
    SourceRow,
)

MAX_WEEKS = 26
SOURCES = ("detection", "prediction", "forecasting")


@dataclass(frozen=True)
class IncidentFact:
    """One real (non-simulated) incident with its current label."""

    id: uuid.UUID
    host: str
    status: str
    opened_at: datetime
    confirmed_at: datetime | None
    acknowledged_at: datetime | None
    owner: str | None
    resolved_at: datetime | None
    resolution: str | None
    sources: list[str]
    label: str | None
    observed_at: datetime | None = None
    # What the label queue needs: the data-time end of its flags, the verdict to label through, how bad it got,
    # and how and when the current label was made.
    last_observed_at: datetime | None = None
    lead_verdict_id: uuid.UUID | None = None
    peak_score: float | None = None
    basis: str | None = None
    labelled_at: datetime | None = None
    # The highest verdict score per source; a source with no scored verdict is absent.
    peaks: dict[str, float] = field(default_factory=dict)

    @property
    def placed_at(self) -> datetime:
        return self.confirmed_at or self.opened_at


def site_of(host: str) -> str:
    """The second label of the host name (`4595.ldn.domain.net` is `ldn`).

    Mirrors services/data/app/domain/grid.py: the data service owns the rule.
    """
    parts = host.split(".")
    return parts[1] if len(parts) > 1 and parts[1] else "unknown"


def _utc(value: datetime) -> datetime:
    return value.astimezone(timezone.utc) if value.tzinfo else value.replace(tzinfo=timezone.utc)


def day_start(day: date) -> datetime:
    return datetime.combine(day, time.min, tzinfo=timezone.utc)


def check_range(from_date: date, to_date: date, weeks: int) -> None:
    if from_date >= to_date:
        raise ValueError("from must be before to")
    if (to_date - from_date).days > MAX_RANGE_DAYS:
        raise ValueError(f"date range exceeds {MAX_RANGE_DAYS} days")
    if not 1 <= weeks <= MAX_WEEKS:
        raise ValueError(f"weeks must be between 1 and {MAX_WEEKS}")


def widest_window(from_date: date, to_date: date, weeks: int) -> tuple[datetime, datetime]:
    """The one read that covers the period, the previous period and every week."""
    span = to_date - from_date
    return day_start(min(from_date - span, to_date - timedelta(days=7 * weeks))), day_start(to_date)


def week_blocks(to_date: date, weeks: int) -> list[tuple[date, date]]:
    """`weeks` 7-day blocks, oldest first, the newest ending at `to_date`."""
    ends = [to_date - timedelta(days=7 * (weeks - 1 - index)) for index in range(weeks)]
    return [(end - timedelta(days=7), end) for end in ends]


def _minutes(later: datetime, earlier: datetime) -> int:
    return round((later - earlier).total_seconds() / 60)


def _median(values: list[int]) -> int | None:
    return round(statistics.median(values)) if values else None


def _ratio(part: int, whole: int) -> float | None:
    return part / whole if whole else None


def ack_minutes(fact: IncidentFact) -> int | None:
    """Confirmation to the standing acknowledgement, in real minutes; never negative."""
    if fact.confirmed_at is None or fact.acknowledged_at is None:
        return None
    return max(0, _minutes(fact.acknowledged_at, fact.confirmed_at))


def resolve_minutes(fact: IncidentFact) -> int | None:
    """Only a person's resolution: a quiet close measures the models' silence, not work."""
    if fact.confirmed_at is None or fact.resolved_at is None or fact.resolution != "manual":
        return None
    return _minutes(fact.resolved_at, fact.confirmed_at)


def response_totals(facts: list[IncidentFact]) -> ResponseTotals:
    confirmed = [f for f in facts if f.confirmed_at is not None]
    real = sum(f.label == "real_incident" for f in confirmed)
    false = sum(f.label == "false_alarm" for f in confirmed)
    acks = [m for m in map(ack_minutes, confirmed) if m is not None]
    manual = [f for f in confirmed if f.resolution == "manual"]
    return ResponseTotals(
        confirmed=len(confirmed),
        unconfirmed=len(facts) - len(confirmed),
        labelled=real + false,
        labelled_real=real,
        labelled_false=false,
        labelled_share=_ratio(real + false, len(confirmed)),
        false_alarm_share=_ratio(false, real + false),
        acknowledged=len(acks),
        median_ack_minutes=_median(acks),
        closed_unowned=sum(f.resolution == "quiet" and f.acknowledged_at is None for f in confirmed),
        open_unowned=sum(f.status == "open" and f.acknowledged_at is None for f in confirmed),
        resolved_manual=len(manual),
        resolved_quiet=sum(f.resolution == "quiet" for f in confirmed),
        median_resolve_minutes=_median([m for m in map(resolve_minutes, manual) if m is not None]),
    )


def _in(facts: list[IncidentFact], start: date, end: date) -> list[IncidentFact]:
    return [f for f in facts if start <= _utc(f.placed_at).date() < end]


def _groups(facts: list[IncidentFact], key) -> list[ResponseGroup]:
    buckets: dict[str, list[IncidentFact]] = defaultdict(list)
    for fact in facts:
        buckets[key(fact)].append(fact)
    rows = [ResponseGroup(key=k, **response_totals(v).model_dump()) for k, v in buckets.items()]
    rows = [r for r in rows if r.confirmed]
    return sorted(rows, key=lambda r: (-r.confirmed, r.key))


def _by_source(facts: list[IncidentFact], followed: frozenset[uuid.UUID] = frozenset()) -> list[SourceRow]:
    """Per model. `breach_followed` is unlabelled alerts with a breach after them: inferred, never added to `labelled_real`."""
    confirmed = [f for f in facts if f.confirmed_at is not None]
    rows = []
    for source in SOURCES:
        mine = [f for f in confirmed if source in f.sources]
        rows.append(
            SourceRow(
                key=source,
                confirmed=len(mine),
                labelled=sum(f.label in ("real_incident", "false_alarm") for f in mine),
                labelled_false=sum(f.label == "false_alarm" for f in mine),
                labelled_real=sum(f.label == "real_incident" for f in mine),
                breach_followed=sum(f.label is None and f.id in followed for f in mine),
                suggested=sum(f.label is not None and f.basis == "suggested" for f in mine),
            )
        )
    return rows


# The e2e suite names its hosts `*.tst.domain.net` and leaves them behind in dev databases.
# They are test fixtures, not fleet, so management figures leave them out.
TEST_SITES = {"tst"}


def _filtered(facts: list[IncidentFact], site: str | None, host: str | None) -> list[IncidentFact]:
    return [
        f
        for f in facts
        if site_of(f.host) not in TEST_SITES and (site is None or site_of(f.host) == site) and (host is None or f.host == host)
    ]


def response_report(
    facts: list[IncidentFact],
    from_date: date,
    to_date: date,
    weeks: int,
    site: str | None,
    host: str | None,
    followed: frozenset[uuid.UUID] = frozenset(),
) -> ResponseReport:
    """Totals for the period and the one before it, splits for the period, and weekly blocks."""
    check_range(from_date, to_date, weeks)
    facts = _filtered(facts, site, host)
    span = to_date - from_date
    current = _in(facts, from_date, to_date)
    blocks = [
        ResponseWeek(
            from_date=start,
            to_date=end,
            by_source=_by_source(_in(facts, start, end), followed),
            **response_totals(_in(facts, start, end)).model_dump(),
        )
        for start, end in week_blocks(to_date, weeks)
    ]
    return ResponseReport(
        from_date=from_date,
        to_date=to_date,
        site=site,
        host=host,
        totals=response_totals(current),
        previous=response_totals(_in(facts, from_date - span, from_date)),
        by_source=_by_source(current, followed),
        by_site=_groups(current, lambda f: site_of(f.host)),
        by_host=_groups(current, lambda f: f.host),
        weeks=blocks,
    )


def incident_rows(
    facts: list[IncidentFact], from_date: date, to_date: date, site: str | None, host: str | None, limit: int
) -> list[IncidentRow]:
    """The period's confirmed incidents, newest confirmation first: the register behind the totals."""
    check_range(from_date, to_date, 1)
    chosen = [f for f in _in(_filtered(facts, site, host), from_date, to_date) if f.confirmed_at is not None]
    chosen.sort(key=lambda f: f.confirmed_at, reverse=True)
    return [
        IncidentRow(
            id=f.id,
            host=f.host,
            site=site_of(f.host),
            status=f.status,
            confirmed_at=f.confirmed_at,
            observed_at=f.observed_at,
            sources=f.sources,
            owner=f.owner,
            ack_minutes=ack_minutes(f),
            label=f.label,
            resolution=f.resolution,
            resolve_minutes=resolve_minutes(f),
        )
        for f in chosen[:limit]
    ]


# --- Prediction, in data time -------------------------------------------------------------------------------

LEAD_BINS = (("<1h", 0, 60), ("1-2h", 60, 120), ("2-3h", 120, 180), ("3-4h", 180, 240), ("4h+", 240, None))
# Warnings start at the flag level (50%), so there is no bin below it.
CHANCE_BINS = (("50-69", 0.5, 0.7), ("70-89", 0.7, 0.9), ("90-100", 0.9, None))


def event_time(episode: Episode) -> datetime:
    """The breach, or the warning when no breach followed: a breach counts on the day it happened."""
    return episode.breach_at or episode.predicted_at


def prediction_totals(episodes: list[Episode], forecast_episodes: list[Episode] | None = None) -> PredictionTotals:
    """`episodes` count a breach as warned of by either model; `forecast_episodes` (the same, forecasting's own
    outcomes) give forecasting's share. Without them the two are the same list."""
    predicted = [e for e in episodes if e.outcome == "predicted"]
    breaches = len(predicted) + sum(e.outcome == "not_predicted" for e in episodes)
    no_breach = sum(e.outcome == "no_breach" for e in episodes)
    forecast_warned = sum(e.outcome == "predicted" for e in (episodes if forecast_episodes is None else forecast_episodes))
    leads = [e.lead_minutes for e in predicted]
    return PredictionTotals(
        breaches=breaches,
        predicted=len(predicted),
        forecast_warned=forecast_warned,
        not_predicted=breaches - len(predicted),
        predicted_share=_ratio(len(predicted), breaches),
        median_lead_minutes=_median(leads),
        lead_60_plus=sum(m >= 60 for m in leads),
        lead_minutes_total=sum(leads),
        no_breach=no_breach,
        no_breach_share=_ratio(no_breach, forecast_warned + no_breach),
        pending=sum(e.outcome == "pending" for e in episodes),
    )


def _in_episodes(episodes: list[Episode], start: date, end: date) -> list[Episode]:
    return [e for e in episodes if start <= _utc(event_time(e)).date() < end]


def _episode_groups(episodes: list[Episode], key) -> list[PredictionGroup]:
    buckets: dict[str, list[Episode]] = defaultdict(list)
    for episode in episodes:
        buckets[key(episode)].append(episode)
    rows = [PredictionGroup(key=k, **prediction_totals(v).model_dump()) for k, v in buckets.items()]
    return sorted(rows, key=lambda r: (-r.breaches, r.key))


def _in_bin(value: float, low: float, high: float | None) -> bool:
    return value >= low and (high is None or value < high)


FLAG_WINDOW = timedelta(hours=1)
FLAGGING = ("detection", "prediction")


# A prediction flag on the breach's host this long before it is a warning of it, as a forecast alert within its 4 h is.
PREDICTION_WINDOW = timedelta(hours=4)


def _prediction_leads(episodes: list[Episode], flags: list[tuple[str, str, datetime]] | None) -> dict[int, int]:
    """For each breach (by position) that prediction warned of: minutes from its earliest flag in the window to the breach."""
    by_host: dict[str, list[datetime]] = defaultdict(list)
    for host, source, at in flags or []:
        if source == "prediction":
            by_host[host].append(_utc(at))
    leads = {}
    for index, e in enumerate(episodes):
        if e.breach_at is None:
            continue
        breach = _utc(e.breach_at)
        early = [at for at in by_host.get(e.host, []) if breach - PREDICTION_WINDOW <= at < breach]
        if early:
            leads[index] = _minutes(breach, min(early))
    return leads


def with_prediction_warnings(episodes: list[Episode], flags: list[tuple[str, str, datetime]] | None) -> list[Episode]:
    """
    The episodes with prediction's flags counted as warnings: a breach is warned of when forecasting alerted for it or
    prediction flagged its host within PREDICTION_WINDOW before it, and its lead is from the earliest of those. A
    breach is still counted once. Prediction is host-level: a flag on the host warns of a breach on any of its metrics.
    """
    leads = _prediction_leads(episodes, flags)
    out = []
    for index, e in enumerate(episodes):
        lead = leads.get(index)
        if lead is None:
            out.append(e)
        else:
            best = max(lead, e.lead_minutes or 0) if e.outcome == "predicted" else lead
            out.append(e.model_copy(update={"outcome": "predicted", "lead_minutes": best}))
    return out


def warned_by(episodes: list[Episode], flags: list[tuple[str, str, datetime]] | None) -> list[WarnedBy]:
    """Each warning model on its own: forecasting's alerts, and prediction's flags in the window before a breach."""
    forecast = [e.lead_minutes for e in episodes if e.outcome == "predicted" and e.lead_minutes is not None]
    prediction = list(_prediction_leads(episodes, flags).values())
    return [
        WarnedBy(key="forecasting", breaches_warned=len(forecast), median_lead_minutes=_median(forecast)),
        WarnedBy(key="prediction", breaches_warned=len(prediction), median_lead_minutes=_median(prediction)),
    ]


def flagged_by(episodes: list[Episode], flags: list[tuple[str, str, datetime]] | None) -> list[FlaggedBy] | None:
    """How many of the breaches each model flagged: a real verdict from it, confirmed or not, on the breach's host
    within an hour either side of `breach_at`. `flags` are (host, source, observed_at); null when none is known."""
    if flags is None:
        return None
    breaches = [e for e in episodes if e.breach_at is not None]
    return [
        FlaggedBy(
            key=source,
            breaches_flagged=sum(
                any(h == e.host and s == source and abs(at - e.breach_at) <= FLAG_WINDOW for h, s, at in flags)
                for e in breaches
            ),
        )
        for source in FLAGGING
    ]


def breach_host_days(episodes: list[Episode]) -> int:
    """Distinct (host, UTC day of the breach): the alerts a fixed-line monitor would have sent."""
    return len({(e.host, _utc(e.breach_at).date()) for e in episodes if e.breach_at is not None})


def prediction_report(
    episodes: list[Episode],
    from_date: date,
    to_date: date,
    weeks: int,
    site: str | None,
    host: str | None,
    metric: str | None,
    alert_host_days: int | None = None,
    flags: list[tuple[str, str, datetime]] | None = None,
) -> PredictionReport:
    """Totals for the period and the one before it, splits for the period, lead times, calibration and weekly blocks."""
    check_range(from_date, to_date, weeks)
    episodes = [
        e
        for e in episodes
        if (site is None or site_of(e.host) == site)
        and (host is None or e.host == host)
        and (metric is None or e.metric == metric)
    ]
    span = to_date - from_date
    # Calibration is about forecast chances, so it reads the forecast's own outcomes; everything else counts a breach
    # as warned of when either forecasting or prediction warned of it (with_prediction_warnings).
    raw = episodes
    forecast_only = _in_episodes(raw, from_date, to_date)
    warned = [e for e in forecast_only if e.predicted_at is not None and e.outcome != "pending"]
    episodes = with_prediction_warnings(raw, flags)
    current = _in_episodes(episodes, from_date, to_date)
    leads = [e.lead_minutes for e in current if e.outcome == "predicted"]
    return PredictionReport(
        from_date=from_date,
        to_date=to_date,
        site=site,
        host=host,
        metric=metric,
        totals=prediction_totals(current, forecast_only),
        previous=prediction_totals(_in_episodes(episodes, from_date - span, from_date), _in_episodes(raw, from_date - span, from_date)),
        lead_histogram=[LeadBin(bin=name, count=sum(_in_bin(m, low, high) for m in leads)) for name, low, high in LEAD_BINS],
        calibration=[
            ChanceBin(
                bin=name,
                warnings=len(own := [e for e in warned if _in_bin(e.predicted_chance, low, high)]),
                breached=sum(e.breach_at is not None for e in own),
            )
            for name, low, high in CHANCE_BINS
        ],
        by_metric=_episode_groups(current, lambda e: e.metric),
        by_site=_episode_groups(current, lambda e: site_of(e.host)),
        by_host=_episode_groups(current, lambda e: e.host),
        weeks=[
            PredictionWeek(from_date=start, to_date=end, **prediction_totals(_in_episodes(episodes, start, end), _in_episodes(raw, start, end)).model_dump())
            for start, end in week_blocks(to_date, weeks)
        ],
        baseline=Baseline(breach_host_days=breach_host_days(current), alert_host_days=alert_host_days),
        flagged_by=flagged_by(current, flags),
        warned_by=warned_by(forecast_only, flags),
    )
