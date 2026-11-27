"""
Model performance, pure and transport-free: predictions joined to the truth the
notebook's threshold rules give for the same bucket (moe.status), scored over
windows that end at the newest clean bucket.

Ratios follow the judge's replay scoring (services/judge/app/domain/replay.py):
counts are pooled across hosts first, and an undefined ratio is None, never a
fabricated zero or one.
"""

import moe
import pandas as pd

WINDOWS = {"24h": pd.Timedelta(hours=24), "7d": pd.Timedelta(days=7), "30d": pd.Timedelta(days=30)}
TRUTH_COLUMNS = ["time", "host", *moe.STATUSES, "critical"]


def truth(readings: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Each host's status per bucket, from its whole kept history (so the rolling rules see what came before)."""
    frames = []
    for host, frame in readings.items():
        features, _ = moe.host_features(frame, host)
        frames.append(moe.status(features).rename_axis("time").reset_index().assign(host=host))
    return pd.concat(frames, ignore_index=True)[TRUTH_COLUMNS] if frames else pd.DataFrame(columns=TRUTH_COLUMNS)


def join(predictions: pd.DataFrame, actual: pd.DataFrame) -> pd.DataFrame:
    """Predictions with the truth for their bucket. A bucket with no clean data yet is left out."""
    # An empty side has untyped columns; give `time` its type so the windows still apply.
    predictions = predictions.assign(time=pd.to_datetime(predictions["time"], utc=True))
    actual = actual.assign(time=pd.to_datetime(actual["time"], utc=True))
    return predictions.merge(actual, on=["time", "host"], suffixes=("_pred", "_true"))


def _ratio(numerator: int, denominator: int) -> float | None:
    return numerator / denominator if denominator > 0 else None


def metrics(predicted: pd.Series, actual: pd.Series) -> dict:
    predicted, actual = predicted.astype(bool).to_numpy(), actual.astype(bool).to_numpy()
    tp, fp = int((predicted & actual).sum()), int((predicted & ~actual).sum())
    fn, tn = int((~predicted & actual).sum()), int((~predicted & ~actual).sum())
    precision, recall = _ratio(tp, tp + fp), _ratio(tp, tp + fn)
    if precision is None or recall is None:
        f1 = None
    else:
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {
        "buckets": len(predicted),
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "tn": tn,
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "fpr": _ratio(fp, fp + tn),
    }


def summary(joined: pd.DataFrame) -> dict:
    """The pooled MoE call against `critical`, and each expert against its own rule."""
    return {
        **metrics(joined["flagged"], joined["critical"]),
        "experts": {e: metrics(joined[f"{e}_pred"], joined[f"{e}_true"]) for e in moe.STATUSES},
    }


def report(joined: pd.DataFrame, as_of: pd.Timestamp) -> dict:
    windows = {name: summary(joined[joined["time"] > as_of - span]) for name, span in WINDOWS.items()}
    week = joined[joined["time"] > as_of - WINDOWS["7d"]]
    month = joined[joined["time"] > as_of - WINDOWS["30d"]]
    return {
        "windows": windows,
        "per_host_7d": {host: metrics(g["flagged"], g["critical"]) for host, g in week.groupby("host")},
        "daily": [
            {"date": day.date().isoformat(), **metrics(g["flagged"], g["critical"])}
            for day, g in month.groupby(month["time"].dt.floor("D"))
        ],
    }


def recommend(windows: dict, *, drift_f1_drop: float, max_fpr: float, min_recall: float) -> dict:
    """Whether to retrain, and why. A ratio that is undefined (None) never triggers it."""
    week, month = windows["7d"], windows["30d"]
    reasons = []
    if week["f1"] is not None and month["f1"] is not None and month["f1"] - week["f1"] > drift_f1_drop:
        reasons.append(f"7-day F1 {week['f1']:.2f} is {month['f1'] - week['f1']:.2f} under the 30-day {month['f1']:.2f}")
    if week["fpr"] is not None and week["fpr"] > max_fpr:
        reasons.append(f"7-day false-positive rate {week['fpr']:.1%} is over the {max_fpr:.0%} target")
    if week["recall"] is not None and week["recall"] < min_recall:
        reasons.append(f"7-day recall {week['recall']:.2f} is under {min_recall:.2f}")
    return {"recommended": bool(reasons), "reasons": reasons}


F1_TOLERANCE = 0.005  # F1 differences under this are noise on a one-week holdout
REASON_MIN, REASON_MAX = 10, 500  # characters of the reason that lets an admin promote a Worse candidate


def _f1(m: dict) -> str:
    return "–" if m["f1"] is None else f"{m['f1']:.2f}"


def _fpr(m: dict) -> str:
    return "–" if m["fpr"] is None else f"{m['fpr'] * 100:.2f}%"


def promote_verdict(holdout: dict, max_fpr: float) -> dict:
    """
    Is a candidate better than the model it would replace? {"verdict": better|worse|mixed, "reasons": [...]}.
    The rule holdout is the old browser rule (#71): Worse if F1 drops by more than the tolerance, or the
    false-positive rate is over the target and above the current model's. The label check adds one line:
    Worse if the candidate stops flagging an incident operators called real that the current model flags.
    Better needs F1 to hold, FPR not to rise, and no more known false alarms flagged. Anything else is Mixed,
    and so is an undefined rate. With no label check (judge unreachable, none labelled) the label lines are skipped.
    """
    candidate, current = holdout["candidate"], holdout["current"]
    numbers = f"F1 {_f1(candidate)} vs {_f1(current)}, false-positive rate {_fpr(candidate)} vs {_fpr(current)}"
    labelled = holdout.get("labelled")
    checked = bool(labelled and labelled["real"] + labelled["false_alarm"] > 0)
    worse, mixed = [], []

    if checked and labelled["candidate"]["real_flagged"] < labelled["current"]["real_flagged"]:
        worse.append(
            f"Flags {labelled['candidate']['real_flagged']} of {labelled['real']} incidents operators called real "
            f"(current model: {labelled['current']['real_flagged']})"
        )
    rates = [candidate["f1"], current["f1"], candidate["fpr"], current["fpr"]]
    if any(r is None for r in rates):
        mixed.append("A holdout rate is undefined, so F1 and the false-positive rate cannot be compared")
    else:
        if candidate["f1"] < current["f1"] - F1_TOLERANCE:
            worse.append(f"F1 is {current['f1'] - candidate['f1']:.2f} lower on the holdout week")
        if candidate["fpr"] > max_fpr and candidate["fpr"] > current["fpr"]:
            worse.append(f"False-positive rate is over the {max_fpr:.0%} target and above the current model's")
        if candidate["fpr"] > current["fpr"]:
            mixed.append("False-positive rate is higher than the current model's")
    if checked and labelled["candidate"]["false_flagged"] > labelled["current"]["false_flagged"]:
        mixed.append(
            f"Flags {labelled['candidate']['false_flagged']} of {labelled['false_alarm']} incidents operators called "
            f"false alarms (current model: {labelled['current']['false_flagged']})"
        )
    if worse:
        return {"verdict": "worse", "reasons": [numbers, *worse]}
    if mixed:
        return {"verdict": "mixed", "reasons": [numbers, *mixed]}
    return {"verdict": "better", "reasons": [numbers]}
