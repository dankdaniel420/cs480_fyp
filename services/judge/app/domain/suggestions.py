"""
SCRUM-194: the threshold suggestion algorithm, pure and transport-free.

For each host with enough labelled verdicts, find the highest confirmation
threshold that suppresses labelled false alarms while keeping every labelled
real incident confirmed. The judge's decision predicate is `score >= threshold`
(see `domain/judging.py`), so the lowest real-incident score is a safe upper
bound: inclusive comparison keeps a real incident sitting exactly on the
threshold confirmed.

Only a change that reduces the number of confirmed labelled false alarms is
emitted; a suggestion that keeps the count flat or drops a real incident is
reported as "no suggestion" with a diagnostic. Recall safety can never be
claimed when there are no labelled real incidents.
"""

import math
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import NamedTuple

from app.domain.policy import HostOverrides, resolve_threshold


@dataclass(frozen=True)
class SuggestionParams:
    """Configurable knobs (SCRUM-194 defaults)."""

    min_labels: int = 10
    step: float = 0.1
    bound_low: float = 0.05
    bound_high: float = 0.95


@dataclass(frozen=True)
class LabelledVerdict:
    """One verdict's current feedback plus the decision input it was scored on."""

    verdict_id: uuid.UUID
    host: str
    score: float | None
    label: str  # 'real_incident' | 'false_alarm'
    revision: int
    labelled_at: datetime
    basis: str = "operator"


class ScoredVerdict(NamedTuple):
    """A verdict's decision input, with its own feedback if it carries any."""

    verdict_id: uuid.UUID
    incident_id: uuid.UUID | None
    host: str
    score: float | None
    label: str | None
    revision: int | None
    labelled_at: datetime | None
    basis: str | None = None


def labelled_incidents(verdicts: list[ScoredVerdict]) -> list[LabelledVerdict]:
    """
    One record per labelled incident (a verdict from before incidents is its
    own), from `verdicts` oldest first.

    One click labels an incident, so it counts once towards `min_labels`. The
    label is the one on its first verdict, where feedback is written. Its
    decision input is its highest score: the incident alerts as soon as any
    verdict confirms. A missing or non-finite score anywhere stays missing.
    """
    groups: dict[uuid.UUID, list[ScoredVerdict]] = {}
    for verdict in verdicts:
        groups.setdefault(verdict.incident_id or verdict.verdict_id, []).append(verdict)
    records: list[LabelledVerdict] = []
    for group in groups.values():
        first = group[0]
        if first.label is None:
            continue
        scores = [verdict.score for verdict in group]
        finite = all(score is not None and math.isfinite(score) for score in scores)
        records.append(
            LabelledVerdict(
                verdict_id=first.verdict_id,
                host=first.host,
                score=max(scores) if finite else None,
                label=first.label,
                revision=first.revision,
                labelled_at=first.labelled_at,
                basis=first.basis or "operator",
            )
        )
    return records


@dataclass(frozen=True)
class HostSuggestion:
    """The outcome for one host. `suggested_threshold` is None when no safe,
    beneficial change exists; `diagnostic` explains why."""

    host: str
    current_threshold: float
    suggested_threshold: float | None
    labels_used: int
    real_incident_labels: int
    false_alarm_labels: int
    labelled_alerts_before: int
    labelled_alerts_after: int
    expected_alert_count_change: int
    diagnostic: str | None = None


def confirms(score: float, threshold: float) -> bool:
    """The production decision predicate: confirmed at or above the threshold."""
    return score >= threshold


def _confirmed(scores: list[float], threshold: float) -> int:
    return sum(1 for score in scores if confirms(score, threshold))


def _none(host: str, current: float, real: int, false: int, before: int, diagnostic: str) -> HostSuggestion:
    return HostSuggestion(
        host=host,
        current_threshold=current,
        suggested_threshold=None,
        labels_used=real + false,
        real_incident_labels=real,
        false_alarm_labels=false,
        labelled_alerts_before=before,
        labelled_alerts_after=before,
        expected_alert_count_change=0,
        diagnostic=diagnostic,
    )


def compute_suggestion(
    host: str,
    real_scores: list[float],
    false_scores: list[float],
    current_threshold: float,
    params: SuggestionParams = SuggestionParams(),
) -> HostSuggestion:
    """Compute one host's suggestion from finite decision inputs only."""
    real_count = len(real_scores)
    false_count = len(false_scores)
    before = _confirmed(real_scores, current_threshold) + _confirmed(false_scores, current_threshold)

    if real_count + false_count < params.min_labels:
        return _none(host, current_threshold, real_count, false_count, before, "fewer than N labelled verdicts")

    if false_count == 0:
        return _none(host, current_threshold, real_count, false_count, before, "no labelled false alarms to suppress")

    lo = max(params.bound_low, current_threshold - params.step)
    hi = min(params.bound_high, current_threshold + params.step)
    if lo > hi:
        return _none(host, current_threshold, real_count, false_count, before, "no threshold within step and hard bounds")

    if real_count == 0:
        # No positive recall evidence. A bounded raise may still be offered if
        # it suppresses false alarms, but recall safety is not established.
        candidate = hi
        diagnostic = "no labelled real incidents; recall preservation is not established"
    else:
        safe_hi = min(real_scores)  # inclusive comparator: threshold <= min(real) keeps all confirmed
        if safe_hi < lo:
            return _none(
                host,
                current_threshold,
                real_count,
                false_count,
                before,
                "a labelled real incident lies below every allowed threshold",
            )
        candidate = min(safe_hi, hi)
        diagnostic = None

    if candidate <= current_threshold:
        return _none(host, current_threshold, real_count, false_count, before, "no beneficial threshold above the current one")

    if not any(current_threshold <= score < candidate for score in false_scores):
        return _none(host, current_threshold, real_count, false_count, before, "candidate suppresses no labelled false alarms")

    after = _confirmed(real_scores, candidate) + _confirmed(false_scores, candidate)

    # Revalidate on the serialized value: never drop a labelled real incident.
    if real_count and any(score < candidate for score in real_scores):
        return _none(host, current_threshold, real_count, false_count, before, "candidate would drop a labelled real incident")

    return HostSuggestion(
        host=host,
        current_threshold=current_threshold,
        suggested_threshold=candidate,
        labels_used=real_count + false_count,
        real_incident_labels=real_count,
        false_alarm_labels=false_count,
        labelled_alerts_before=before,
        labelled_alerts_after=after,
        expected_alert_count_change=after - before,
        diagnostic=diagnostic,
    )


def suggestions_for_hosts(
    records: list[LabelledVerdict],
    global_threshold: float,
    host_overrides: HostOverrides | None = None,
    params: SuggestionParams = SuggestionParams(),
) -> list[HostSuggestion]:
    """
    Group distinct labelled verdicts by host and compute one suggestion each.

    A host with any missing or non-finite decision input is reported as
    insufficient evidence rather than having inconvenient records silently
    dropped from the safety calculation.
    """
    real: dict[str, list[float]] = {}
    false: dict[str, list[float]] = {}
    missing: set[str] = set()

    for record in records:
        if record.score is None or not math.isfinite(record.score):
            missing.add(record.host)
            continue
        bucket = real if record.label == "real_incident" else false
        bucket.setdefault(record.host, []).append(record.score)

    hosts = sorted({*real, *false, *missing})
    results: list[HostSuggestion] = []
    for host in hosts:
        current_threshold = resolve_threshold(global_threshold, host_overrides or {}, host)
        if host in missing:
            real_count = len(real.get(host, []))
            false_count = len(false.get(host, []))
            before = _confirmed(real.get(host, []), current_threshold) + _confirmed(false.get(host, []), current_threshold)
            results.append(
                _none(
                    host,
                    current_threshold,
                    real_count,
                    false_count,
                    before,
                    "insufficient evidence: a labelled verdict has no finite decision input",
                )
            )
        else:
            results.append(compute_suggestion(host, real.get(host, []), false.get(host, []), current_threshold, params))
    return results
