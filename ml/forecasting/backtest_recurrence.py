"""
Backtest of the recurrence rule for spiky metrics (planning/hld/wait-queue-forecasting.md). No model: numpy and
pandas only, under a minute.

For Avg Wait and Avg Queue the forecaster's breach chance also comes from a table: the share of past moments,
with the same number of the last 16 readings (4 h) at or over the line, that were followed by a new breach within
1, 4 and 12 h. This script fits that table on the first half of the export after the 28-day seed, checks it against
forecast.RECURRENCE, and scores the rule on the second half the way the judge scores warnings
(services/judge/app/domain/episodes.py track()), with every 15-minute bucket an origin, as live.

    python ml/forecasting/backtest_recurrence.py data/raw/telemetry.csv
"""

import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]  # the repo root, from ml/forecasting/
sys.path[:0] = [str(ROOT / "services" / "forecasting"), str(ROOT / "services" / "ingestion_cleaning")]
import forecast as F  # noqa: E402
from cleaning import clean_frame  # noqa: E402

METRICS = ("Avg Wait", "Avg Queue")
WINDOW, CAP = 16, 8  # readings counted (forecast.RECENT); counts of CAP or more share the last entry
HORIZON, FLAG = 16, 0.5  # the service's ALERT_HORIZON_H (in buckets) and FLAG_SCORE
FIRST = F.CONTEXT - 1  # the first origin: the 28-day seed is held


def lines_for(metric: str, v: np.ndarray) -> np.ndarray:
    """The line the service holds at each origin: threshold_for over the CONTEXT readings ending there."""
    out = np.full(len(v), np.nan)
    for t in range(FIRST, len(v)):
        window = v[t - F.CONTEXT + 1 : t + 1]
        if (~np.isnan(window)).sum() >= F.MIN_HISTORY:
            line = F.threshold_for(metric, window)
            out[t] = np.nan if line is None else line
    return out


def breach_starts(v: np.ndarray, ln: np.ndarray, sustain: int) -> np.ndarray:
    """Per origin: the first bucket of the sustained run the service reports there (breached_since), else -1."""
    out = np.full(len(v), -1)
    for t in range(FIRST, len(v)):
        if np.isfinite(ln[t]) and v[t] >= ln[t]:
            s = t
            while s > 0 and v[s - 1] >= ln[t]:
                s -= 1
            if t - s + 1 >= sustain:
                out[t] = s
    return out


def first_reports(bs: np.ndarray) -> np.ndarray:
    """True at the origin where each breach is first reported (a run start not seen before)."""
    seen, new = set(), np.zeros(len(bs), bool)
    for t in range(FIRST, len(bs)):
        if bs[t] >= 0 and bs[t] not in seen:
            seen.add(bs[t])
            new[t] = True
    return new


def follows(new: np.ndarray, steps: int) -> np.ndarray:
    """y[t]: a breach is first reported in (t, t + steps]."""
    c = np.r_[0, np.cumsum(new)]
    idx = np.arange(len(new))
    return (c[np.minimum(idx + steps + 1, len(new))] - c[idx + 1]) > 0


def counts(v: np.ndarray, ln: np.ndarray) -> np.ndarray:
    """n[t]: how many of the WINDOW readings ending at t are at or over the line held at t."""
    n = np.zeros(len(v), int)
    for t in range(FIRST, len(v)):
        if np.isfinite(ln[t]):
            n[t] = int((v[t - WINDOW + 1 : t + 1] >= ln[t]).sum())
    return n


def isotonic(y: np.ndarray, w: np.ndarray) -> list[float]:
    """Weighted non-decreasing fit (pool adjacent violators)."""
    blocks = [[yi, wi, 1] for yi, wi in zip(y, w)]
    i = 0
    while i < len(blocks) - 1:
        if blocks[i][0] > blocks[i + 1][0]:
            a, b = blocks[i], blocks.pop(i + 1)
            blocks[i] = [(a[0] * a[1] + b[0] * b[1]) / (a[1] + b[1]), a[1] + b[1], a[2] + b[2]]
            i = max(i - 1, 0)
        else:
            i += 1
    return [value for value, _, n in blocks for _ in range(n)]


def track(bs: np.ndarray, flag: np.ndarray) -> list[dict]:
    """The judge's episodes for one series (episodes.py track()), in buckets."""
    episodes, pending, seen = [], None, set()
    for t in range(FIRST, len(bs)):
        if bs[t] >= 0:
            if bs[t] in seen:
                continue
            seen.add(bs[t])
            if pending is None:
                episodes.append({"outcome": "not_predicted", "at": bs[t], "lead": None})
            else:
                lead = bs[t] - pending["at"]
                pending.update(outcome="predicted" if lead > 0 else "not_predicted", lead=lead if lead > 0 else None)
                pending = None
        elif flag[t]:
            if pending is None:
                pending = {"outcome": "pending", "at": t, "last": t, "lead": None}
                episodes.append(pending)
            else:
                pending["last"] = t
        elif pending is not None and pending["last"] + HORIZON < t:
            pending["outcome"] = "no_breach"
            pending = None
    return episodes


def main(csv: str) -> dict:
    long = clean_frame(pd.read_csv(csv))
    long["event_time"] = pd.to_datetime(long["event_time"], utc=True)
    wide = long.pivot_table(index="event_time", columns=["host_id", "metric_name"], values="value", aggfunc="mean").asfreq(
        F.FREQ
    )
    T = len(wide)
    mid = (FIRST + T) // 2
    print(f"{T} buckets, {wide.index[0]} .. {wide.index[-1]}; fit on origins before {wide.index[mid]}, test from it")
    result = {}
    for metric in METRICS:
        sustain = F.BREACHES[metric].sustain
        series = []
        for (host, name), column in wide.items():
            if name != metric:
                continue
            v = column.to_numpy(np.float32)
            ln = lines_for(metric, v)
            if np.isfinite(ln).any():
                bs = breach_starts(v, ln, sustain)
                series.append({"v": v, "ln": ln, "bs": bs, "new": first_reports(bs), "n": np.minimum(counts(v, ln), CAP)})

        table = {}
        for hours in F.HORIZONS_H:
            hit, total = np.zeros(CAP + 1), np.zeros(CAP + 1)
            for s in series:
                ok = np.zeros(T, bool)
                ok[FIRST : min(mid, T - hours * 4)] = True
                ok &= s["bs"] < 0  # not already in a breach
                np.add.at(total, s["n"][ok], 1)
                np.add.at(hit, s["n"][ok], follows(s["new"], hours * 4)[ok])
            # never certain: a count seen a handful of times and always followed by a breach still reads 99%
            table[hours] = [
                min(round(float(p), 3), 0.99) for p in isotonic(hit / np.maximum(total, 1), np.maximum(total, 1e-9))
            ]
        for shorter, longer in zip(F.HORIZONS_H, F.HORIZONS_H[1:]):  # a longer horizon can only be likelier
            table[longer] = [max(a, b) for a, b in zip(table[shorter], table[longer])]

        chance = np.array(table[4])
        flagged = followed = quiet = 0
        episodes, observed, isolated, breaches_seen = [], np.zeros((CAP + 1, 2), int), 0, 0
        for s in series:
            flag = chance[s["n"]] >= FLAG
            y = follows(s["new"], HORIZON)
            ok = np.zeros(T, bool)
            ok[mid : T - HORIZON] = True
            ok &= s["bs"] < 0
            quiet += int(ok.sum())
            flagged += int((flag & ok).sum())
            followed += int((flag & ok & y).sum())
            np.add.at(observed[:, 0], s["n"][ok], y[ok])
            np.add.at(observed[:, 1], s["n"][ok], 1)
            episodes += [e for e in track(s["bs"], flag) if e["at"] >= mid]
            for t in np.flatnonzero(s["new"] & (np.arange(T) >= mid)):
                start = s["bs"][t]
                breaches_seen += 1
                isolated += int(not (s["v"][start - WINDOW : start] >= s["ln"][t]).any())
        breaches = [e for e in episodes if e["outcome"] in ("predicted", "not_predicted")]
        warned = [e for e in breaches if e["outcome"] == "predicted"]
        closed = [
            e
            for e in episodes
            if e["outcome"] in ("predicted", "no_breach") or (e["outcome"] == "not_predicted" and "last" in e)
        ]
        none = [e for e in closed if e["outcome"] == "no_breach"]
        days = (T - mid) / 96
        result[metric] = {
            "table": {str(h): table[h] for h in F.HORIZONS_H},
            "flags_from_count": next((c for c, p in enumerate(table[4]) if p >= FLAG), None),
            "test": {
                "series": len(series),
                "breaches": len(breaches),
                "warned": len(warned),
                "warned_1h": sum(e["lead"] >= 4 for e in warned),
                "median_lead_min": int(np.median([e["lead"] for e in warned]) * 15) if warned else None,
                "warnings": len(closed),
                "warnings_no_breach": len(none),
                "warnings_per_day": round(len(closed) / days, 1),
                "flagged_origins": flagged,
                "flagged_origins_followed": followed,
                "origins": quiet,
                "isolated_breaches": isolated,
                "breaches_first_reported": breaches_seen,
                "observed_4h": [round(float(a / b), 3) if b else None for a, b in observed],
            },
        }
        r = result[metric]["test"]
        share = lambda part, whole: f"{part} of {whole} ({part / max(whole, 1):.1%})"  # noqa: E731
        print(f"\n{metric} (sustain {sustain}, {len(series)} series)")
        for hours in F.HORIZONS_H:
            print(f"  table {hours:2d} h: {table[hours]}")
        print(
            f"  flags from count {result[metric]['flags_from_count']}; observed 4 h chance on the test half: {r['observed_4h']}"
        )
        print(f"  breaches {r['breaches']}: warned of {share(r['warned'], r['breaches'])}, ", end="")
        print(f"1 h or more ahead {share(r['warned_1h'], r['breaches'])}, median warning {r['median_lead_min']} min")
        none_after = share(r["warnings_no_breach"], r["warnings"])
        print(f"  warnings {r['warnings']} ({r['warnings_per_day']} a day): no breach after {none_after}")
        print(f"  flagged origins {share(flagged, quiet)}: a breach followed within 4 h after {share(followed, flagged)}")
        print(f"  breaches with no reading over the line in the 4 h before: {share(isolated, breaches_seen)}")
        held = getattr(F, "RECURRENCE", None)
        if held is not None:
            assert held[metric] == table, f"forecast.RECURRENCE[{metric!r}] differs from the fitted table"
            print("  forecast.RECURRENCE matches")
    return result


if __name__ == "__main__":
    main(sys.argv[1])
