"""Score the CPU-only methods on the breach notebook's task, next to its GPU run.

1. The SemiSupervised_Optimisation.ipynb detectors (PyOD IForest / COPOD / ECOD), as configured there.
2. Matched controls, which give each method the information the Chronos-2 breach score has (the threshold, the sustain
   length, 28 days of history), so differences can be put down to the method rather than its inputs:
   - closeness to threshold: no model, just the latest readings relative to the threshold;
   - risk model, matched: the notebook's risk model, retrained with threshold-relative and 28-day features;
   - IForest per metric: one detector per target metric (queue included) over 1 h or 12 h of its own readings.

Same labels, folds, scored rows, metrics and F1 threshold tuning as ../breach_forecast.ipynb, so the numbers sit
directly next to that notebook's GPU run (data/gpu_breach_summary.json, pasted from its final cell). Writes
data/breach_results.json, which make_figures.py plots. Needs pyod and ../3monts.csv; CPU only, about 30 minutes.
"""

import io
import json
import os
import sys
import types
from contextlib import redirect_stdout
from pathlib import Path

import numpy as np
import pandas as pd
from joblib import Parallel, delayed
from numpy.lib.stride_tricks import sliding_window_view
from pyod.models.copod import COPOD
from pyod.models.ecod import ECOD
from pyod.models.iforest import IForest
from sklearn.metrics import average_precision_score, precision_recall_curve, precision_recall_fscore_support, roc_auc_score

HERE = Path(__file__).resolve().parent
REF = json.load(open(HERE / "data/gpu_breach_summary.json"))
os.chdir(HERE.parent)  # the notebook code reads 3monts.csv from ml/forecasting/
GPU_METHODS = ["risk + forecast", "risk model", "forecast", "combined", "clock", "persistence"]

# ---------------------------------------------------------------- breach notebook: settings, data, labels, folds
torch_stub = types.ModuleType("torch")
torch_stub.cuda = types.SimpleNamespace(is_available=lambda: False)
sys.modules["torch"] = torch_stub
nb = json.load(open("breach_forecast.ipynb"))
cells = ["".join(c["source"]) for c in nb["cells"] if c["cell_type"] == "code"]
ns = {"FORECASTER": "chronos2", "CALENDAR_COVARIATES": False}  # the first cell (pip) sets these
print("training the notebook's risk model (a few minutes)", file=sys.stderr)
with redirect_stdout(io.StringIO()):
    for c in cells[1:4] + cells[5:6]:  # settings, load, thresholds / labels / folds, risk model
        exec(c, ns)  # nosec B102: this repo's own notebook cells
panel, labels, folds, scored, TARGETS, TARGET_METRICS = (
    ns[k] for k in ("panel", "labels", "folds", "scored", "TARGETS", "TARGET_METRICS")
)
ts, hosts, uniq, THR, SUSTAIN = ns["ts"], ns["hosts"], ns["uniq"], ns["THR"], ns["SUSTAIN"]
to_wide, to_panel = ns["to_wide"], ns["to_panel"]
DAY = 24 * ns["STEPS_PER_HOUR"]

# The notebook's test rows, with its clock lookup and risk model rerun here (the GPU run's risk model is in REF).
now_any = labels[[f"{m}__now_breach" for m in TARGET_METRICS]].max(axis=1).to_numpy()
oof = ns["oof"]
for target, df in oof.items():
    metric = target.split("__")[0]
    now = now_any if metric == "any" else labels[f"{metric}__now_breach"].to_numpy()
    df.rename(columns={"risk model": "risk model, rerun"}, inplace=True)
    df["persistence"] = np.nan_to_num(now[df["row"]], nan=0.0)


def attach(name, per_metric):
    """Add a score to every target. per_metric: metric -> panel-aligned score; 'any' takes the max over metrics."""
    per_metric = {**per_metric, "any": np.fmax.reduce(np.stack(list(per_metric.values())), axis=0)}
    for target, df in oof.items():
        df[name] = np.nan_to_num(per_metric[target.split("__")[0]][df["row"]], nan=0.0)


def relative(m):
    """time x host frame: metric m over each host's threshold, gaps filled from earlier readings only."""
    W = to_wide(m).ffill()
    return W.div(THR.loc[m].reindex(W.columns), axis=1)


# ---------------------------------------------------------------- matched control 1: closeness to threshold
# No model and no history beyond the sustain length, but told the threshold, like the breach score: the weakest of
# the last SUSTAIN readings relative to the threshold (1.0 = a sustained breach right now).
attach(
    "closeness to threshold",
    {m: to_panel(relative(m).rolling(SUSTAIN[m], min_periods=SUSTAIN[m]).min()) for m in TARGET_METRICS},
)

# ---------------------------------------------------------------- matched control 2: risk model with matched inputs
# The breach score knows the threshold and reads 28 days; the risk model reads at most 12 h of raw values. These
# features give it both, for each target metric.
extra = {}
for m in TARGET_METRICS:
    R = relative(m)
    extra[f"{m}__rel_now"] = to_panel(R)
    for name, lag in (("1d", DAY), ("7d", 7 * DAY)):
        extra[f"{m}__rel_lag_{name}"] = to_panel(R.shift(lag))
    for name, w in (("12h", DAY // 2), ("1d", DAY), ("7d", 7 * DAY), ("28d", 28 * DAY)):
        extra[f"{m}__rel_max_{name}"] = to_panel(R.rolling(w, min_periods=w // 3).max())
    for h in ns["HORIZONS_H"]:
        # Share of the last 28 days on which a breach followed within h hours of this time of day. Day d's label
        # looks at most 12 h ahead of a point 24*d hours ago, so it is entirely in the past.
        L = labels[f"{m}__h{h}"].unstack(level="host").sort_index()
        past = np.stack([L.shift(d * DAY).to_numpy() for d in range(1, 29)])
        seen = (~np.isnan(past)).sum(0)
        rate = np.nansum(past, 0) / np.where(seen > 0, seen, np.nan)
        extra[f"{m}__past_rate_h{h}"] = to_panel(pd.DataFrame(rate, index=L.index, columns=L.columns))
X_matched = np.hstack([ns["X"], pd.DataFrame(extra, index=panel.index).to_numpy(np.float32)])

fold_by_id = {f["fold"]: f for f in folds}
for target, df in oof.items():
    y_all = labels[target].to_numpy()
    df["risk model, matched"] = np.nan
    for k, idx in df.groupby("fold").groups.items():  # same training rows as the notebook's loop
        tr = fold_by_id[k]["train"] & ~np.isnan(y_all)
        model = ns["fit_classifier"](X_matched[tr], y_all[tr])
        df.loc[idx, "risk model, matched"] = model.predict_proba(X_matched[df.loc[idx, "row"]])[:, 1]
    print(f"risk model, matched: {target} done", file=sys.stderr)
print(f"risk model, matched: {ns['X'].shape[1]} + {len(extra)} features")

# ---------------------------------------------------------------- matched control 3: Isolation Forest per metric
# One detector per (target metric, host, fold) on that metric's own readings, queue included, over 1 h or 12 h (the
# risk model's longest window). Both window sizes are reported; neither is picked on the test results.
IF_WINDOWS = {"1h": 4, "12h": 48}
fold_masks = [(np.asarray(uniq < f["cut"]), np.asarray((uniq >= f["test_start"]) & (uniq < f["test_end"]))) for f in folds]


def iforest_per_metric(v, now):
    """One host's readings of one metric -> {window: percentile score per step}, fitted on non-breaching windows."""
    out = {name: np.full(len(v), np.nan) for name in IF_WINDOWS}
    for train, test in fold_masks:
        for name, w in IF_WINDOWS.items():
            win, end = sliding_window_view(v, w), np.arange(w - 1, len(v))  # window ending at each step: past only
            ok = ~np.isnan(win).any(1)
            det = IForest(random_state=42).fit(win[ok & train[end] & (now[end] == 0)])
            te = ok & test[end]
            out[name][end[te]] = np.searchsorted(np.sort(det.decision_scores_), det.decision_function(win[te])) / len(
                det.decision_scores_
            )
    return out


jobs = [(m, h) for m in TARGET_METRICS for h in hosts if not np.isnan(THR[m, h])]
wide_now = {m: labels[f"{m}__now_breach"].unstack(level="host").sort_index() for m in TARGET_METRICS}
results = Parallel(n_jobs=-1)(
    delayed(iforest_per_metric)(to_wide(m)[h].ffill().to_numpy(), wide_now[m][h].to_numpy()) for m, h in jobs
)
for name in IF_WINDOWS:
    per_metric = {m: pd.DataFrame(np.nan, index=uniq, columns=hosts) for m in TARGET_METRICS}
    for (m, h), out in zip(jobs, results):
        per_metric[m][h] = out[name]
    attach(f"IForest per metric ({name})", {m: to_panel(W) for m, W in per_metric.items()})
print(f"IForest per metric: {len(jobs)} host-metric series x {len(folds)} folds x {len(IF_WINDOWS)} windows")
MATCHED = ["risk model, rerun", "risk model, matched", "closeness to threshold"]
MATCHED += [f"IForest per metric ({name})" for name in IF_WINDOWS]

# ---------------------------------------------------------------- the detectors, as in SemiSupervised_Optimisation
FEATURES = ["Avg Wait", "Avg_CPU", "LoadAvg", "pgSwapOutGB"]  # the notebook's columns after dropping memTotalGB
DETECTORS = {"IForest": lambda: IForest(random_state=42), "COPOD": COPOD, "ECOD": ECOD}
WINDOWS = [2, 3]
row_of = pd.Series(np.arange(len(panel)), index=panel.index)
det_scores = {f"{d} (w{w})": np.full(len(panel), np.nan) for d in DETECTORS for w in WINDOWS}

for host in hosts:
    X = panel.loc[host, FEATURES].copy()
    X = X.replace(0, np.nan).ffill().bfill().fillna(0)  # notebook: zeros -> NaN, then fill (past-only here)
    Xv = X.to_numpy()
    rows = row_of.loc[host].to_numpy()
    host_now = np.nan_to_num(now_any[rows], nan=0.0)
    host_ts = X.index
    for f in folds:
        train = np.asarray(host_ts < f["cut"])
        test = np.asarray((host_ts >= f["test_start"]) & (host_ts < f["test_end"]))
        mu, sd = Xv[train].mean(0), Xv[train].std(0)
        Z = (Xv - mu) / np.where(sd > 0, sd, 1)  # scaler fitted on the fold's training rows only
        for w in WINDOWS:
            win = np.lib.stride_tricks.sliding_window_view(Z, w, axis=0).reshape(len(Z) - w + 1, -1)
            end = np.arange(w - 1, len(Z))  # window i ends at row end[i]: past data only
            fit = train[end] & (host_now[end] == 0)  # semi-supervised: fit on non-breaching windows
            for name, make in DETECTORS.items():
                det = make().fit(win[fit])
                train_scores = np.sort(det.decision_scores_)
                s = det.decision_function(win[test[end]])
                # Percentile against this host's training scores, like a per-host contamination threshold.
                det_scores[f"{name} (w{w})"][rows[end[test[end]]]] = np.searchsorted(train_scores, s) / len(train_scores)
    print(f"{host}: done", file=sys.stderr)

DET_METHODS = list(det_scores)
for target, df in oof.items():
    for m in DET_METHODS:
        df[m] = det_scores[m][df["row"]]
    assert not df[DET_METHODS].isna().any().any()


# ---------------------------------------------------------------- scoring, copied from breach_forecast.ipynb
def evaluate(y, p):
    return {"roc_auc": roc_auc_score(y, p), "pr_lift": average_precision_score(y, p) / y.mean()}


def best_threshold(y, p):
    prec, rec, thr = precision_recall_curve(y, p)
    f1 = 2 * prec[:-1] * rec[:-1] / np.maximum(prec[:-1] + rec[:-1], 1e-12)
    return thr[np.argmax(f1)]


def tuned_prf(df, method, rows=None):
    df = df if rows is None else df[rows]
    order = sorted(df["fold"].unique())
    y_out, alert = [], []
    for i in range(1, len(order)):
        past, now = df[df["fold"].isin(order[:i])], df[df["fold"] == order[i]]
        if past["y"].sum() == 0:
            continue
        y_out.append(now["y"].to_numpy())
        alert.append(now[method].to_numpy() >= best_threshold(past["y"], past[method]))
    y, a = np.concatenate(y_out).astype(int), np.concatenate(alert).astype(int)
    p, r, f1, _ = precision_recall_fscore_support(y, a, average="binary", zero_division=0)
    return {"precision": p, "recall": r, "f1": f1}


# Check: clock and persistence recomputed here must match the GPU run exactly.
for target in TARGETS:
    for i, m in ((4, "clock"), (5, "persistence")):
        mine, theirs = round(tuned_prf(oof[target], m)["f1"], 4), REF["f1_by_target"][target][i]
        assert abs(mine - theirs) < 1e-4, (target, m, mine, theirs)
print("check passed: clock and persistence F1 match the GPU run on all 18 targets\n")

f1 = pd.DataFrame(REF["f1_by_target"], index=GPU_METHODS).T
pr = pd.DataFrame(REF["pr_lift"], index=GPU_METHODS).T
auc_new = pd.DataFrame(REF["roc_auc_new"], index=GPU_METHODS[:5]).T
for m in DET_METHODS + MATCHED:
    f1[m] = [tuned_prf(oof[t], m)["f1"] for t in f1.index]
    pr[m] = [evaluate(oof[t]["y"].to_numpy(), oof[t][m].to_numpy())["pr_lift"] for t in pr.index]
    auc_new[m] = [
        evaluate(
            oof[t]["y"].to_numpy()[oof[t]["persistence"].to_numpy() == 0],
            oof[t][m].to_numpy()[oof[t]["persistence"].to_numpy() == 0],
        )["roc_auc"]
        for t in auc_new.index
    ]

cols = [f"{h}_{k}" for h in ("1h", "4h", "12h") for k in ("precision", "recall", "f1")]
f1_any = pd.DataFrame(REF["f1_any"], index=cols).T
f1_any_new = pd.DataFrame(REF["f1_any_new"], index=cols).T
for m in DET_METHODS + MATCHED:
    f1_any.loc[m] = [tuned_prf(oof[f"any__h{h}"], m)[k] for h in (1, 4, 12) for k in ("precision", "recall", "f1")]
    f1_any_new.loc[m] = [
        tuned_prf(oof[f"any__h{h}"], m, (oof[f"any__h{h}"]["persistence"] == 0).to_numpy())[k]
        for h in (1, 4, 12)
        for k in ("precision", "recall", "f1")
    ]

pd.set_option("display.width", 220)
print("Breach on ANY metric: precision / recall / F1 (thresholds tuned on earlier folds)")
print(f1_any.round(3).to_string())
print("\nBreach on ANY metric, NEW breaches only")
print(f1_any_new.round(3).to_string())
print("\nF1 by target")
print(f1.round(3).to_string())
print("\nPR-AUC lift vs random, by target")
print(pr.round(2).to_string())
print("\nROC-AUC on new breaches only, by target")
print(auc_new.round(3).to_string())

# The matched comparison: the GPU run's breach score and risk model next to the controls, all on the same rows.
gap = (f1["risk model, rerun"] - f1["risk model"]).abs()
print(f"\nrisk model rerun here vs GPU run: F1 differs by {gap.mean():.4f} on average, {gap.max():.4f} at most")
SUMMARY = ["forecast", "risk model, rerun", "risk model, matched", "closeness to threshold", "IForest (w2)", "IForest (w3)"]
SUMMARY += [f"IForest per metric ({name})" for name in IF_WINDOWS]
print("\nMatched comparison, F1 by target")
print(f1[SUMMARY].round(3).to_string())
print("\nMatched comparison, ROC-AUC on new breaches only")
print(auc_new[SUMMARY].round(3).to_string())
print("\nMatched comparison, breach on ANY metric (F1 all rows | new breaches only)")
print(
    pd.concat(
        {
            "all": f1_any.loc[SUMMARY, ["1h_f1", "4h_f1", "12h_f1"]],
            "new": f1_any_new.loc[SUMMARY, ["1h_f1", "4h_f1", "12h_f1"]],
        },
        axis=1,
    )
    .round(3)
    .to_string()
)

out = {
    "f1_any": f1_any.round(4).to_dict(orient="index"),
    "f1_any_new": f1_any_new.round(4).to_dict(orient="index"),
    "f1_by_target": f1.round(4).to_dict(orient="index"),
    "pr_lift": pr.round(4).to_dict(orient="index"),
    "roc_auc_new": auc_new.round(4).to_dict(orient="index"),
}
json.dump(out, open(HERE / "data/breach_results.json", "w"), indent=1)
