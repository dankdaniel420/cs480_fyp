"""
Gather step: everything the RCA is built from. No LLM in this file.

    ModelTools          the detector's flag, and the host's metrics from the data service
    PeerWarningService  applies the fitted peer rules from data/peer_rules.json

No logs: an RCA rests on the metrics and the models' results alone.

Each returns Evidence items. A source that fails returns nothing rather than
stopping the RCA.
"""

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta

import httpx

from app.config import settings
from app.schemas import Alert, Evidence

logger = logging.getLogger(__name__)


# ======================================================================
# Model tools
# ======================================================================
#
# What the detector said, and what the host's metrics did. Plain HTTP, no LLM.
#
#   signal()          the flag itself: which service, what score, its reasons.
#                     Comes with the alert, so no call is needed.
#   recent_metrics()  the host's readings from the data service over the last
#                     hour of the feed (its newest bucket, not the wall clock:
#                     replayed data is in the past), as a trend in plain words.
#                     Only metrics past a breach line become evidence:
#                     the cause is picked from which metrics are present, so a
#                     normal reading listed here would point at the wrong cause.
#
# A failed call returns no evidence rather than stopping the RCA.


METRICS_WINDOW_MINUTES = 60

# Breach lines. A metric only becomes evidence at or above its line.
# Avg Wait / Avg Queue / LoadAvg are left out until someone picks a line for
# them; their units depend on the host.
BREACH_AT: dict[str, float] = {
    "Avg_CPU": 80.0,  # same line the peer rules were fitted on
    "memUsedPct": 90.0,
    "pgSwapOutGB": 0.01,  # any swapping out within the window
}

# Running totals, not levels: they only ever rise (pgSwapOutGB never fell on
# any of 24 hosts over a day, and 17 sit above 0.01 GB for good). Their line
# applies to the growth over the window, or every alert would read as memory.
COUNTERS = {"pgSwapOutGB"}

# How each metric reads to a person: its name, and how to print a value.
READABLE: dict[str, tuple[str, str]] = {
    "Avg_CPU": ("CPU", "{:.0f}%"),
    "memUsedPct": ("Memory use", "{:.0f}%"),
    "pgSwapOutGB": ("Swap-out", "{:.2f} GB"),
}


def describe_trend(name: str, values: list[float], line: float) -> str:
    """One metric over the window, oldest first, as a sentence: where it went and where it stands."""
    label, unit = READABLE[name]
    first, last, peak = values[0], values[-1], max(values)
    change = last - first
    if abs(change) < line * 0.02:
        trend = f"held at about {unit.format(last)}"
    elif change > 0:
        trend = f"rose from {unit.format(first)} to {unit.format(last)}"
    else:
        trend = f"fell from {unit.format(first)} to {unit.format(last)}"
    where = "above" if last >= line else "back under"
    # Only worth saying when the peak came mid-window, not as the first or last reading.
    peaked = f", after peaking at {unit.format(peak)}" if peak > max(first, last) else ""
    return f"{label} {trend} over the last {METRICS_WINDOW_MINUTES} min{peaked}, {where} its {unit.format(line)} alarm line"


def describe_growth(name: str, grown: float, line: float) -> str:
    """A counter's growth over the window, as a sentence."""
    label, unit = READABLE[name]
    window = f"over the last {METRICS_WINDOW_MINUTES} min"
    return f"{label} grew by {unit.format(grown)} {window}, past its {unit.format(line)} alarm line"


class ModelTools:
    name = "model_tools"

    def __init__(self, client: httpx.Client | None = None) -> None:
        self._client = client or httpx.Client(timeout=settings.http_timeout_seconds)

    def signal(self, alert: Alert) -> list[Evidence]:
        """The detector's own flag, as evidence."""
        score = f"{alert.score:.2f}"
        value = f"The {alert.source_service} model flagged it with a score of {score}"
        if alert.detail:
            # The judge's reason already states the score; don't say it twice.
            value = alert.detail if score in alert.detail else f"{value}: {alert.detail}"
            value = value[:1].upper() + value[1:]
        return [
            Evidence(
                id="model-1",
                type="model",
                reference=f"{alert.source_service}.score",
                observed_at=alert.detected_at,
                value=value,
            )
        ]

    def recent_metrics(self, alert: Alert) -> list[Evidence]:
        """Peak and average of each breaching metric over the hour up to the flagged bucket, from the data service.

        The window ends at the bucket the model flagged (`alert.observed_at`, data time), so an analysis that runs
        after newer readings have arrived still looks at the readings behind the flag, not a later, quieter hour.
        Without it (older verdicts, a manual POST) the window ends at the newest bucket the data service has: never
        the alert time, because the replayed export is in the past and a wall-clock window would find nothing.
        """
        params = {"metrics": ",".join(BREACH_AT)}
        if alert.observed_at is not None:
            params["since"] = (alert.observed_at - timedelta(minutes=METRICS_WINDOW_MINUTES)).isoformat()
            params["until"] = alert.observed_at.isoformat()
        try:
            response = self._client.get(f"{settings.data_url}/hosts/{alert.host}/metrics", params=params)
            response.raise_for_status()
            points = response.json().get("points", [])
        except (httpx.HTTPError, ValueError) as exc:
            # The data service being down must not stop the RCA.
            logger.warning("Metrics for %s unavailable: %s", alert.host, exc)
            return []

        timed = sorted(
            ((when, point) for point in points if (when := _point_time(point)) is not None), key=lambda pair: pair[0]
        )
        if not timed:
            return []
        newest = timed[-1][0]
        # The flagged bucket when there is one; points after it (a data service that ignored the range) are not evidence.
        end = min(alert.observed_at, newest) if alert.observed_at is not None else newest
        recent = [point for when, point in timed if end - timedelta(minutes=METRICS_WINDOW_MINUTES) < when <= end]
        newest = end

        found = []
        for name, line in BREACH_AT.items():
            values = [p[name] for p in recent if isinstance(p.get(name), (int, float))]
            if not values:
                continue
            if name in COUNTERS:
                grown = values[-1] - values[0]
                if grown < line:
                    continue
                value = describe_growth(name, grown, line)
            elif max(values) < line:
                continue
            else:
                value = describe_trend(name, values, line)
            found.append(
                Evidence(id=f"metric-{len(found) + 1}", type="metric", reference=name, observed_at=newest, value=value)
            )
        return found


def _point_time(point: dict) -> datetime | None:
    """A point's `_time` as a datetime, or None if it is missing or unreadable."""
    try:
        # "Z" suffix: fromisoformat only accepts it from Python 3.11.
        return datetime.fromisoformat(str(point["_time"]).replace("Z", "+00:00"))
    except (KeyError, ValueError):
        return None


# ======================================================================
# Peer warning
# ======================================================================
#
# Peer warning.
#
# When a host breaches on its own, some hosts at the same site tend to breach
# soon after. app/analysis/peer_risk.py finds those rules from history. This
# applies one when an alert arrives.
#
# Only 3 of 12 hosts in the current data have a rule that holds up. Most alerts
# produce no warning, which is correct. A host with no rule gets nothing rather
# than a guess.


@dataclass(frozen=True)
class PeerWarning:
    peers: list[str]
    horizon_minutes: int
    hit_rate: float  # share of past cases where a peer followed
    lift: float  # how many times the normal rate that is
    sample_size: int  # cases behind the hit rate, so a reader can judge it

    def as_evidence(self, observed_at: datetime) -> Evidence:
        return Evidence(
            id="peer-1",
            type="peer_risk",
            reference="peer_risk_rule",
            observed_at=observed_at,
            value=(
                f"In {self.hit_rate:.0%} of {self.sample_size} past cases, {_names(self.peers)} also breached "
                f"within {self.horizon_minutes} minutes of this host ({self.lift:.1f}x their usual rate)"
            ),
        )

    def sentence(self) -> str:
        return (
            f"Watch {_names(self.peers)} for the next {self.horizon_minutes} minutes: "
            f"they followed in {self.hit_rate:.0%} of past cases."
        )


def _names(hosts: list[str]) -> str:
    """Short host names as a person lists them: "1605, 4232 and 4595"."""
    short = [host.split(".")[0] for host in hosts]
    return short[0] if len(short) == 1 else f"{', '.join(short[:-1])} and {short[-1]}"


class PeerWarningService:
    """Looks up the rule for a host and turns it into a warning."""

    def __init__(self, rules) -> None:
        self._rules = rules

    def check(self, host: str) -> PeerWarning | None:
        rule = self._rules.for_host(host)
        if rule is None:
            return None
        return PeerWarning(
            peers=list(rule["peers"]),
            horizon_minutes=int(rule["horizon_minutes"]),
            hit_rate=float(rule["test_rate"]),
            lift=float(rule["test_lift"]),
            sample_size=int(rule["test_cases"]),
        )
