"""
Peer rules: offline tool, not part of the running service.

Reads the telemetry CSV, finds which hosts warn about their site peers, and
writes data/peer_rules.json. The service only reads that JSON
(app/sources.py). Rerun this when new data arrives.

    python -m app.peer_rules data/3months.csv
    python -m app.peer_rules data/3months.csv --threshold 90 --min-lift 2.0 --dry-run
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

# ======================================================================
# Finding the rules
# ======================================================================
#
# Peer risk rules.
#
# Question: when one host breaches on its own, are its peers likely to breach soon?
# If yes, the RCA can warn about those peers.
#
# A peer group is a site. Hosts in a site share a schedule, so they tend to
# breach together. This looks for the cases where one host goes first.
#
# Method:
#   1. Mark a breach: CPU over the threshold.
#   2. Find buckets where one host breaches and no peer is breaching yet.
#   3. Count how often a peer breaches within the next N minutes.
#   4. Compare that against the normal rate for the same window length.
#      The ratio is the lift. Lift above 1 means the trigger carries a warning.
#   5. Fit on the first 70% of the data, check on the last 30%.
#      A rule is only kept if it works on both halves.
#
# Rules that fail the check are dropped, not reported. Some hosts have a lift
# below 1, meaning a lone breach there makes peer breaches less likely. Those
# are dropped too.

METRIC = "Avg_CPU"
BREACH_THRESHOLD = 80.0
GRID_MINUTES = 15
HORIZON_STEPS = (1, 2, 4, 8)  # 15 min, 30 min, 1 h, 2 h
MIN_HOST_BREACHES = 20  # a host needs this many breaches to be testable
MIN_TRAIN_CASES = 15  # lone breaches needed in the fit half
MIN_TEST_CASES = 5  # lone breaches needed in the check half
MIN_LIFT = 1.5  # must beat the normal rate by this much
TRAIN_SHARE = 0.7


@dataclass
class PeerRule:
    site: str
    trigger_host: str
    peers: tuple[str, ...]
    horizon_minutes: int
    train_cases: int
    train_rate: float
    train_lift: float
    test_cases: int
    test_rate: float
    test_lift: float

    def message(self) -> str:
        peers = ", ".join(host.split(".")[0] for host in self.peers)
        return (
            f"{self.trigger_host.split('.')[0]} breached alone. "
            f"Peers at {self.site} ({peers}) breach within {self.horizon_minutes} min "
            f"in {self.test_rate:.0%} of past cases, "
            f"{self.test_lift:.1f}x the normal rate."
        )


def load_breaches(csv_path: str) -> pd.DataFrame:
    """Read the wide CSV and return a boolean frame: rows are times, columns are hosts."""
    frame = pd.read_csv(csv_path)
    frame["_time"] = pd.to_datetime(frame["_time"], format="ISO8601", utc=True)
    frame = frame.set_index("_time").sort_index()

    hosts = sorted({column.split(": ")[1] for column in frame.columns})
    metric = frame[[f"{METRIC}: {host}" for host in hosts]].astype(float)
    metric.columns = hosts
    return (metric > BREACH_THRESHOLD).fillna(False)


def site_of(host: str) -> str:
    return host.split(".")[1]


def _measure(breaches: pd.DataFrame, trigger: str, peers: list[str], horizon: int) -> dict | None:
    """How often a peer breaches within `horizon` steps of a lone trigger breach."""
    alone = breaches[trigger] & ~breaches[peers].any(axis=1)
    lone_positions = np.flatnonzero(alone.values)
    peer_breaching = breaches[peers].any(axis=1).values

    followed = [
        peer_breaching[position + 1 : position + 1 + horizon].any()
        for position in lone_positions
        if position + 1 < len(peer_breaching)
    ]
    if not followed:
        return None

    rate = float(np.mean(followed))
    normal = float(pd.Series(peer_breaching).rolling(horizon).max().mean())
    if normal <= 0:
        return None

    return {"cases": len(followed), "rate": rate, "lift": rate / normal}


def find_rules(breaches: pd.DataFrame) -> list[PeerRule]:
    """Fit on the first part of the data, keep only what still works on the rest."""
    testable = [h for h in breaches.columns if breaches[h].sum() >= MIN_HOST_BREACHES]
    split = int(len(breaches) * TRAIN_SHARE)
    train, test = breaches.iloc[:split], breaches.iloc[split:]

    rules: list[PeerRule] = []
    sites = sorted({site_of(host) for host in testable})

    for site in sites:
        group = [host for host in testable if site_of(host) == site]
        if len(group) < 2:
            continue

        for trigger in group:
            peers = [host for host in group if host != trigger]

            for horizon in HORIZON_STEPS:
                fitted = _measure(train, trigger, peers, horizon)
                checked = _measure(test, trigger, peers, horizon)
                if fitted is None or checked is None:
                    continue
                if fitted["cases"] < MIN_TRAIN_CASES or checked["cases"] < MIN_TEST_CASES:
                    continue
                if fitted["lift"] < MIN_LIFT or checked["lift"] < MIN_LIFT:
                    continue

                rules.append(
                    PeerRule(
                        site=site,
                        trigger_host=trigger,
                        peers=tuple(peers),
                        horizon_minutes=horizon * GRID_MINUTES,
                        train_cases=fitted["cases"],
                        train_rate=round(fitted["rate"], 3),
                        train_lift=round(fitted["lift"], 2),
                        test_cases=checked["cases"],
                        test_rate=round(checked["rate"], 3),
                        test_lift=round(checked["lift"], 2),
                    )
                )

    return sorted(rules, key=lambda rule: rule.test_lift, reverse=True)


def shortest_rule_per_host(rules: list[PeerRule]) -> list[PeerRule]:
    """One rule per host: the shortest horizon that works, since it warns earliest."""
    best: dict[str, PeerRule] = {}
    for rule in rules:
        current = best.get(rule.trigger_host)
        if current is None or rule.horizon_minutes < current.horizon_minutes:
            best[rule.trigger_host] = rule
    return sorted(best.values(), key=lambda rule: rule.test_lift, reverse=True)


def export_rules(rules: list[PeerRule], path: str, csv_path: str) -> None:
    """
    Write the rules file the service reads at runtime.

    Only the shortest working horizon per host is exported, because that one
    warns earliest. The file records when and from what it was built, so an
    engineer can tell whether it is stale.
    """
    payload = {
        "built_at": datetime.now(timezone.utc).isoformat(),
        "source_file": Path(csv_path).name,
        "metric": METRIC,
        "threshold": BREACH_THRESHOLD,
        "grid_minutes": GRID_MINUTES,
        "rules": [asdict(rule) for rule in shortest_rule_per_host(rules)],
    }
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(payload, indent=2, default=list))


# ======================================================================
# Command line
# ======================================================================
#
# Build the peer rules from telemetry.
#
# Run this when you get new data, or when you want to change how a rule is
# found. It reads a CSV, finds the rules, and writes data/peer_rules.json,
# which the service loads at startup.
#
#     python -m app.peer_rules data/3months.csv
#
#     python -m app.peer_rules data/3months.csv         --threshold 90 --min-lift 2.0 --out data/peer_rules.json
#
# Everything you would want to change is a flag. The defaults are what the
# current data supports.
#
# There is no model here. The rules are counted from history:
#
#     hit rate = how often a peer breached after a lone breach
#     normal   = how often a peer breached in any window of the same length
#     lift     = hit rate / normal
#
# Lift above 1 means the trigger carries a warning. The counting is split:
# rules are found on the first 70% of the data and checked on the last 30%.
# A rule that only works on the half it was found in is dropped. That split
# is what "training" means here, and it is why 3937.stm is rejected: it scored
# 4.1x on the fit half and 0.0 on the check half.


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="peer_rules",
        description="Find peer warning rules from telemetry and write them to JSON.",
    )
    parser.add_argument("csv", help="wide telemetry CSV, columns named '<metric>: <host>'")
    parser.add_argument(
        "--out",
        default="data/peer_rules.json",
        help="where to write the rules (default: data/peer_rules.json)",
    )
    parser.add_argument(
        "--metric",
        default=METRIC,
        help=f"metric to test breaches on (default: {METRIC})",
    )
    parser.add_argument(
        "--threshold",
        type=float,
        default=BREACH_THRESHOLD,
        help=f"a breach is this value or above (default: {BREACH_THRESHOLD})",
    )
    parser.add_argument(
        "--grid-minutes",
        type=int,
        default=GRID_MINUTES,
        help=f"minutes between rows in the CSV (default: {GRID_MINUTES})",
    )
    parser.add_argument(
        "--horizons",
        default=",".join(str(h) for h in HORIZON_STEPS),
        help="how far ahead to look, in rows, comma separated (default: 1,2,4,8)",
    )
    parser.add_argument(
        "--min-lift",
        type=float,
        default=MIN_LIFT,
        help=f"keep rules above this lift (default: {MIN_LIFT})",
    )
    parser.add_argument(
        "--min-train-cases",
        type=int,
        default=MIN_TRAIN_CASES,
        help=f"lone breaches needed in the fit half (default: {MIN_TRAIN_CASES})",
    )
    parser.add_argument(
        "--min-test-cases",
        type=int,
        default=MIN_TEST_CASES,
        help=f"lone breaches needed in the check half (default: {MIN_TEST_CASES})",
    )
    parser.add_argument(
        "--train-share",
        type=float,
        default=TRAIN_SHARE,
        help=f"share of data used to find rules (default: {TRAIN_SHARE})",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="print the rules without writing the file",
    )
    return parser.parse_args(argv)


def apply_settings(args: argparse.Namespace) -> None:
    """Override the module defaults with the flags given."""
    global METRIC, BREACH_THRESHOLD, GRID_MINUTES, HORIZON_STEPS
    global MIN_LIFT, MIN_TRAIN_CASES, MIN_TEST_CASES, TRAIN_SHARE
    METRIC = args.metric
    BREACH_THRESHOLD = args.threshold
    GRID_MINUTES = args.grid_minutes
    HORIZON_STEPS = tuple(int(h) for h in args.horizons.split(","))
    MIN_LIFT = args.min_lift
    MIN_TRAIN_CASES = args.min_train_cases
    MIN_TEST_CASES = args.min_test_cases
    TRAIN_SHARE = args.train_share


def report(breaches: pd.DataFrame, rules: list) -> None:
    """Print what was found, and what was rejected and why."""
    testable = [h for h in breaches.columns if breaches[h].sum() >= MIN_HOST_BREACHES]
    kept = {rule.trigger_host for rule in rules}

    print(f"rows:            {len(breaches)}")
    print(f"hosts:           {len(breaches.columns)}")
    print(f"testable hosts:  {len(testable)} (>= {MIN_HOST_BREACHES} breaches)")
    print(f"hosts with rule: {len(kept)}")
    print()

    if rules:
        print("KEPT")
        for rule in shortest_rule_per_host(rules):
            print(f"  {rule.message()}")
            print(
                f"    fit: {rule.train_rate:.0%} of {rule.train_cases} cases, "
                f"{rule.train_lift:.1f}x | "
                f"check: {rule.test_rate:.0%} of {rule.test_cases} cases, "
                f"{rule.test_lift:.1f}x"
            )
        print()

    rejected = [h for h in testable if h not in kept]
    if rejected:
        print("NO RULE")
        for host in rejected:
            print(f"  {host.split('.')[0]}.{host.split('.')[1]}")
        print()
        print("  A host gets no rule when its peers do not follow more often than")
        print("  normal, when the effect does not survive the check half, or when")
        print("  there are too few lone breaches to tell.")


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv if argv is not None else sys.argv[1:])
    apply_settings(args)

    breaches = load_breaches(args.csv)
    rules = find_rules(breaches)

    report(breaches, rules)

    if args.dry_run:
        print("dry run: nothing written")
        return 0

    export_rules(rules, args.out, args.csv)
    print(f"wrote {args.out}")

    if not rules:
        print()
        print("No rules held up. The service will run without peer warnings,")
        print("which is the correct behaviour for this data.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
