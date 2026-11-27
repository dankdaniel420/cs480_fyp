"""
Labels, and what the readings add to them. Pure functions.

A label is a person's call. A breach that followed an incident is a fact the readings show: `breach_evidence`
finds it, `truth_class` keeps it apart from labels, and nothing here ever writes or infers a false alarm.
"""

from datetime import date, datetime, timedelta

from app.domain.analytics import TEST_SITES, IncidentFact, site_of
from app.domain.episodes import meets
from app.domain.policy import resolve_threshold
from app.domain.suggestions import LabelledVerdict, confirms
from app.schemas import Episode, Evidence, Policy
from app.schemas.labels import (
    HostLabels,
    ImpactCounts,
    Judged,
    LabelExportRow,
    LabelSummary,
    PolicyImpact,
    PolicyLine,
    QueueRow,
    ScoreBin,
    ScoreHistogram,
)

# How far back the queue asks an operator to remember an alert (HLD learning-loop D16).
QUEUE_DAYS = 28


def breach_evidence(first: datetime | None, last: datetime | None, episodes: list[Episode]) -> Evidence | None:
    """The earliest breach on the host whose span meets the incident's flags; `episodes` are the host's.

    Only an episode that has a breach counts. A warning that expired is a fact about the forecast and
    says nothing about whether an alert was real.
    """
    found = sorted((e for e in episodes if e.breach_at is not None and meets(e, first, last)), key=lambda e: e.breach_at)
    return Evidence(episode_id=found[0].id, metric=found[0].metric, breach_at=found[0].breach_at) if found else None


def truth_class(label: str | None, evidence: Evidence | None) -> str:
    """real, false_alarm, breach_followed or unknown. false_alarm only ever comes from a label."""
    if label == "real_incident":
        return "real"
    if label == "false_alarm":
        return "false_alarm"
    return "breach_followed" if evidence else "unknown"


def followed_ids(facts: list[IncidentFact], episodes: list[Episode]) -> frozenset:
    """Ids of the incidents with no label and a breach after them: the scorecard's inferred class."""
    by_host: dict[str, list[Episode]] = {}
    for episode in episodes:
        by_host.setdefault(episode.host, []).append(episode)
    return frozenset(
        f.id for f in facts if f.label is None and breach_evidence(f.observed_at, f.last_observed_at, by_host.get(f.host, []))
    )


def waiting(facts: list[IncidentFact]) -> list[IncidentFact]:
    """Confirmed, resolved incidents with no label, newest first; test sites left out."""
    chosen = [
        f
        for f in facts
        if f.confirmed_at is not None and f.status == "resolved" and f.label is None and site_of(f.host) not in TEST_SITES
    ]
    return sorted(chosen, key=lambda f: f.placed_at, reverse=True)


def queue_rows(facts: list[IncidentFact], episodes: list[Episode], limit: int) -> tuple[int, list[QueueRow]]:
    """(how many wait, the first `limit` as rows with their evidence)."""
    waiters = waiting(facts)
    by_host: dict[str, list[Episode]] = {}
    for episode in episodes:
        by_host.setdefault(episode.host, []).append(episode)
    rows = [
        QueueRow(
            incident_id=f.id,
            lead_verdict_id=f.lead_verdict_id,
            host=f.host,
            sources=f.sources,
            confirmed_at=f.confirmed_at,
            resolved_at=f.resolved_at,
            peak_score=f.peak_score,
            evidence=breach_evidence(f.observed_at, f.last_observed_at, by_host.get(f.host, [])),
        )
        for f in waiters[:limit]
    ]
    return len(waiters), rows


def summary(
    labels: list[LabelledVerdict], waiting_count: int, *, since: datetime | None, host: str | None, needed: int
) -> LabelSummary:
    """Counts over labelled incidents. `since` keeps those labelled after it; a host's count is all its labels."""
    own = [r for r in labels if site_of(r.host) not in TEST_SITES]
    kept = [r for r in own if since is None or r.labelled_at > since]
    return LabelSummary(
        since=since,
        labelled=len(kept),
        real=sum(r.label == "real_incident" for r in kept),
        false_alarm=sum(r.label == "false_alarm" for r in kept),
        suggested=sum(r.basis == "suggested" for r in kept),
        waiting=waiting_count,
        host=HostLabels(host=host, labels=sum(r.host == host for r in own), needed=needed) if host else None,
    )


def export_rows(facts: list[IncidentFact]) -> list[LabelExportRow]:
    """Labelled incidents, oldest first, test sites left out."""
    return [
        LabelExportRow(
            incident_id=f.id,
            host=f.host,
            sources=f.sources,
            label=f.label,
            basis=f.basis or "operator",
            labelled_at=f.labelled_at,
            first_observed_at=f.observed_at,
            last_observed_at=f.last_observed_at,
            peak_score=f.peak_score,
        )
        for f in sorted(facts, key=lambda f: f.placed_at)
        if f.label is not None and site_of(f.host) not in TEST_SITES
    ]


# --- The threshold what-if ----------------------------------------------------------------------------------

CLASSES = ("real", "false_alarm", "breach_followed", "unknown")
# Each side of a before/after looks this far, or as long as the earlier version was in force.
IMPACT_DAYS = 7


def bin_of(score: float) -> int:
    """The 0.01-wide bin a score falls in; the epsilon keeps 0.29 out of bin 28 (0.29 * 100 is 28.999...)."""
    return min(99, int(score * 100 + 1e-9))


def _classes(facts: list[IncidentFact], episodes: list[Episode]) -> dict:
    """Each incident's truth class, by incident id."""
    by_host: dict[str, list[Episode]] = {}
    for episode in episodes:
        by_host.setdefault(episode.host, []).append(episode)
    return {
        f.id: truth_class(f.label, breach_evidence(f.observed_at, f.last_observed_at, by_host.get(f.host, []))) for f in facts
    }


def _real(facts: list[IncidentFact]) -> list[IncidentFact]:
    return [f for f in facts if site_of(f.host) not in TEST_SITES]


def score_histogram(
    facts: list[IncidentFact],
    episodes: list[Episode],
    policy: Policy,
    *,
    from_date: date,
    to_date: date,
    source: str | None,
    host: str | None,
) -> ScoreHistogram:
    """The period's incidents by peak score and truth class.

    An incident's score is its highest verdict score, among `source`'s verdicts when given (an incident that
    model took no part in is left out). The score is read against one line, today's, whatever version judged it.
    """
    overrides = policy.policy.host_overrides
    chosen = [f for f in _real(facts) if (host is None or f.host == host) and (source is None or source in f.sources)]
    left_out = {f.host for f in chosen if host is None and f.host in overrides}
    chosen = [f for f in chosen if f.host not in left_out]
    classes = _classes(chosen, episodes)
    counts: dict[int, dict[str, int]] = {}
    unscored = 0
    for f in chosen:
        scores = ([f.peaks[source]] if source in f.peaks else []) if source else list(f.peaks.values())
        if not scores:
            unscored += 1
            continue
        counts.setdefault(bin_of(max(scores)), dict.fromkeys(CLASSES, 0))[classes[f.id]] += 1
    line = policy.policy.confirm_threshold
    return ScoreHistogram(
        from_date=from_date,
        to_date=to_date,
        source=source,
        host=host,
        policy_version=policy.version,
        current=resolve_threshold(line, overrides, host) if host else line,
        incidents=sum(sum(c.values()) for c in counts.values()),
        unscored=unscored,
        excluded_hosts=len(left_out),
        bins=[ScoreBin(bin=b, **counts[b]) for b in sorted(counts)],
    )


def impact_window(version: Policy, previous: Policy | None, now: datetime) -> tuple[datetime, datetime, timedelta] | None:
    """(start, end, length) of the incidents to read for a version's before/after; None for the seed, which has no before.

    `length` is each side's full length. `end` stops at `now` while the side after the change is still running.
    """
    if previous is None:
        return None
    length = min(timedelta(days=IMPACT_DAYS), version.created_at - previous.created_at)
    return version.created_at - length, min(version.created_at + length, now), length


def _counts(facts: list[IncidentFact], classes: dict, confirmed) -> ImpactCounts:
    kept = [f for f in facts if confirmed(f)]
    return ImpactCounts(
        confirmed=len(kept),
        real=sum(classes[f.id] == "real" for f in kept),
        false_alarm=sum(classes[f.id] == "false_alarm" for f in kept),
        breach_followed=sum(classes[f.id] == "breach_followed" for f in kept),
    )


def impact(
    version: Policy, previous: Policy | None, facts: list[IncidentFact], episodes: list[Episode], now: datetime
) -> PolicyImpact:
    """What a policy version did. `facts` are the incidents `impact_window` names.

    Same alerts, both lines: the incidents before the change, judged again from their scores at each version's
    lines (a host's own line where it has one). What followed: the incidents each side of the change as they were
    actually judged; the second side may still be running.
    """
    changed = version.created_at
    to = PolicyLine(version=version.version, confirm_threshold=version.policy.confirm_threshold)
    window = impact_window(version, previous, now)
    if previous is None or window is None:
        return PolicyImpact(
            version=version.version,
            changed_at=changed,
            window_hours=0,
            complete=True,
            followed_hours=0,
            to=to,
            unscored=0,
            same_alerts=None,
            what_followed=None,
        )
    start, end, length = window
    facts = _real(facts)
    classes = _classes(facts, episodes)
    before = [f for f in facts if start <= f.placed_at < changed]
    after = [f for f in facts if changed <= f.placed_at < end]
    scored = [f for f in before if f.peaks]

    def at(policy: Policy):
        document = policy.policy
        return lambda f: confirms(
            max(f.peaks.values()), resolve_threshold(document.confirm_threshold, document.host_overrides, f.host)
        )

    def as_judged(f: IncidentFact) -> bool:
        return f.confirmed_at is not None

    return PolicyImpact(
        version=version.version,
        changed_at=changed,
        window_hours=int(length.total_seconds() // 3600),
        complete=now >= changed + length,
        followed_hours=int((end - changed).total_seconds() // 3600),
        from_=PolicyLine(version=previous.version, confirm_threshold=previous.policy.confirm_threshold),
        to=to,
        unscored=len(before) - len(scored),
        same_alerts=Judged(before=_counts(scored, classes, at(previous)), after=_counts(scored, classes, at(version))),
        what_followed=Judged(before=_counts(before, classes, as_judged), after=_counts(after, classes, as_judged)),
    )
