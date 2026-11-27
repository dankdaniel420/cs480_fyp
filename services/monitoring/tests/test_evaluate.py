"""The scoring core: counts, ratios that may be undefined, windows, the daily trend, and the retrain advice."""

import pandas as pd
import pytest
from app import evaluate
from conftest import FRAMES, HOSTS


def flags(*values):
    return pd.Series(values, dtype=bool)


def test_counts_and_ratios():
    m = evaluate.metrics(flags(1, 1, 0, 0, 1), flags(1, 0, 1, 0, 1))
    assert (m["tp"], m["fp"], m["fn"], m["tn"]) == (2, 1, 1, 1)
    assert m["precision"] == pytest.approx(2 / 3) and m["recall"] == pytest.approx(2 / 3)
    assert m["f1"] == pytest.approx(2 / 3) and m["fpr"] == pytest.approx(0.5) and m["buckets"] == 5


def test_undefined_ratios_are_none_not_zero():
    quiet = evaluate.metrics(flags(0, 0), flags(0, 0))
    assert quiet["precision"] is None and quiet["recall"] is None and quiet["f1"] is None and quiet["fpr"] == 0

    wrong = evaluate.metrics(flags(1, 0), flags(0, 1))  # defined but nothing right
    assert wrong["precision"] == 0 and wrong["recall"] == 0 and wrong["f1"] == 0


def joined(n: int, flagged_every: int) -> pd.DataFrame:
    times = pd.date_range("2026-08-01", periods=n, freq="15min", tz="UTC")
    frame = pd.DataFrame({"time": times, "host": "h1"})
    frame["flagged"] = frame.index % flagged_every == 0
    frame["critical"] = frame["flagged"]
    for expert in ("cpu", "iowait", "load", "swap"):
        frame[f"{expert}_pred"], frame[f"{expert}_true"] = frame["flagged"], False
    return frame


def test_windows_end_at_the_newest_bucket_and_daily_covers_the_month():
    frame = joined(96 * 40, flagged_every=10)  # 40 days
    report = evaluate.report(frame, frame["time"].max())

    assert {name: w["buckets"] for name, w in report["windows"].items()} == {"24h": 96, "7d": 672, "30d": 2880}
    assert report["windows"]["7d"]["precision"] == 1 and report["windows"]["7d"]["experts"]["cpu"]["fp"] > 0
    assert len(report["daily"]) == 30 and report["daily"][-1]["date"] == "2026-09-09"
    assert set(report["per_host_7d"]) == {"h1"}


def week_and_month(week: dict, month: dict) -> dict:
    blank = {"f1": None, "fpr": None, "recall": None}
    return {"7d": {**blank, **week}, "30d": {**blank, **month}}


@pytest.mark.parametrize(
    "windows, reason",
    [
        (week_and_month({"f1": 0.5}, {"f1": 0.7}), "7-day F1 0.50 is 0.20 under the 30-day 0.70"),
        (week_and_month({"fpr": 0.08}, {}), "7-day false-positive rate 8.0% is over the 5% target"),
        (week_and_month({"recall": 0.6}, {}), "7-day recall 0.60 is under 0.80"),
    ],
)
def test_each_rule_recommends_a_retrain(windows, reason):
    advice = evaluate.recommend(windows, drift_f1_drop=0.1, max_fpr=0.05, min_recall=0.8)
    assert advice == {"recommended": True, "reasons": [reason]}


def test_healthy_or_undefined_scores_do_not():
    healthy = week_and_month({"f1": 0.68, "fpr": 0.01, "recall": 0.95}, {"f1": 0.7})
    assert evaluate.recommend(healthy, drift_f1_drop=0.1, max_fpr=0.05, min_recall=0.8)["recommended"] is False
    assert evaluate.recommend(week_and_month({}, {}), drift_f1_drop=0.1, max_fpr=0.05, min_recall=0.8)["reasons"] == []


def test_truth_is_the_notebooks_rules_per_host():
    actual = evaluate.truth(FRAMES)
    assert set(actual["host"]) == set(HOSTS) and len(actual) == 2 * len(FRAMES[HOSTS[0]])
    busy = actual[actual["host"] == HOSTS[0]]
    assert busy["load"].tail(24).all() and not busy["load"].head(100).any()  # 60 / 4 cores > 2
    assert evaluate.truth({}).empty


def holdout(cand, curr, labelled=None):
    """A holdout with only the numbers the gate reads."""
    return {"candidate": {"f1": cand[0], "fpr": cand[1]}, "current": {"f1": curr[0], "fpr": curr[1]}, "labelled": labelled}


def label_block(real=3, false=3, cand=(3, 1), curr=(2, 2)):
    return {
        "incidents": real + false,
        "skipped": 0,
        "real": real,
        "false_alarm": false,
        "candidate": {"real_flagged": cand[0], "false_flagged": cand[1]},
        "current": {"real_flagged": curr[0], "false_flagged": curr[1]},
    }


@pytest.mark.parametrize(
    "case, verdict",
    [
        # The rule holdout, as the browser had it (#71).
        (holdout((0.39, 0.0274), (0.62, 0.0101)), "worse"),  # the reported case
        (holdout((0.7, 0.01), (0.62, 0.0101)), "better"),
        (holdout((0.7, 0.03), (0.62, 0.01)), "mixed"),  # FPR up, within the target
        (holdout((0.7, 0.06), (0.62, 0.01)), "worse"),  # FPR up, over the target
        (holdout((0.618, 0.01), (0.62, 0.01)), "better"),  # F1 within noise
        (holdout((None, 0.01), (0.62, 0.01)), "mixed"),  # undefined: never better
        # With labels.
        (holdout((0.7, 0.01), (0.62, 0.01), label_block()), "better"),  # flags 3 of 3 real (was 2), 1 false (was 2)
        # Equal holdout, drops a real one.
        (holdout((0.62, 0.01), (0.62, 0.01), label_block(cand=(1, 1), curr=(2, 2))), "worse"),
        (holdout((0.9, 0.0), (0.5, 0.01), label_block(cand=(1, 0), curr=(2, 2))), "worse"),  # whatever its F1
        (holdout((None, None), (0.5, 0.01), label_block(cand=(1, 0), curr=(2, 2))), "worse"),  # even with an undefined rate
        (holdout((0.7, 0.01), (0.62, 0.01), label_block(cand=(3, 3), curr=(3, 2))), "mixed"),  # one more false alarm flagged
        (holdout((0.7, 0.01), (0.62, 0.01), label_block(real=0, false=0, cand=(0, 0), curr=(0, 0))), "better"),  # no labels
        (holdout((0.7, 0.01), (0.62, 0.01), None), "better"),  # judge unreachable: the rule holdout alone
    ],
)
def test_the_promote_verdict(case, verdict):
    assert evaluate.promote_verdict(case, max_fpr=0.05)["verdict"] == verdict


def test_the_reasons_quote_both_sides_and_name_what_made_it_worse():
    got = evaluate.promote_verdict(holdout((0.39, 0.0274), (0.62, 0.0101), label_block(cand=(1, 1), curr=(2, 2))), 0.05)
    assert got["reasons"][0] == "F1 0.39 vs 0.62, false-positive rate 2.74% vs 1.01%"
    assert "F1 is 0.23 lower on the holdout week" in got["reasons"]
    assert "Flags 1 of 3 incidents operators called real (current model: 2)" in got["reasons"]
