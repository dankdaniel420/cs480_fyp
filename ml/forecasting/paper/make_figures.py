"""Generate the paper's figures into figures/.

Data: data/forecast_results.json and data/breach_results.json (copied from the notebooks' summary JSONs), plus
../3monts.csv for the two data figures. Run from this folder:  python make_figures.py
"""

import json
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.colors import TwoSlopeNorm

HERE = Path(__file__).parent
OUT = HERE / "figures"
OUT.mkdir(exist_ok=True)
FC = json.load(open(HERE / "data/forecast_results.json"))
BR = json.load(open(HERE / "data/breach_results.json"))
CSV = HERE.parent / "3monts.csv"

COL, TEXT = 3.5, 7.16  # IEEE column / text width, inches
INK, INK2, MUTED, GRID = "#0b0b0b", "#52514e", "#9a9994", "#e6e5e0"
# One colour per model for the whole paper.
C = {
    "Toto 2.0": "#e34948",
    "Chronos-2": "#4a3aa7",
    "TimesFM 2.5": "#eda100",
    "PatchTST": "#2a78d6",
    "Prophet": "#eb6834",
    "Fourier ridge": "#008300",
    "Recent mean": "#c3c2b7",
    "Seasonal naive": "#9a9994",
    "Naive": "#77766f",
    "forecast": "#4a3aa7",
    "risk + forecast": "#eb6834",
    "combined": "#1baf7a",
    "risk model": "#2a78d6",
    "IForest": "#e87ba4",
    "persistence": "#52514e",
    "clock": "#b4b3ab",
}
plt.rcParams.update(
    {
        "font.family": "serif",
        "font.serif": ["DejaVu Serif"],
        "font.size": 7.5,
        "axes.titlesize": 8,
        "axes.labelsize": 7.5,
        "xtick.labelsize": 7,
        "ytick.labelsize": 7,
        "legend.fontsize": 6.8,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.grid": True,
        "grid.color": GRID,
        "grid.linewidth": 0.5,
        "axes.edgecolor": INK2,
        "axes.linewidth": 0.6,
        "xtick.color": INK2,
        "ytick.color": INK2,
        "axes.labelcolor": INK,
        "legend.frameon": False,
        "lines.linewidth": 1.1,
        "savefig.bbox": "tight",
        "savefig.pad_inches": 0.02,
        "pdf.fonttype": 42,
    }
)
METRICS = FC["metrics"]
SHORT = {
    "Avg Queue": "Queue",
    "Avg Wait": "Wait",
    "Avg_CPU": "CPU",
    "BandwPct": "Bandw.",
    "LoadAvg": "Load",
    "Req/S": "Req/s",
    "Write/S": "Write/s",
    "memFreeGB": "Mem free",
    "memUsedGB": "Mem used",
    "pgSwapOutGB": "Swap",
}


def save(fig, name):
    fig.savefig(OUT / f"{name}.pdf")
    plt.close(fig)
    print("wrote", name)


def load_wide():
    raw = pd.read_csv(CSV)
    raw["_time"] = pd.to_datetime(raw["_time"], utc=True)
    return raw.set_index("_time")


# ---------------------------------------------------------------- 1. what the telemetry looks like
def fig_behaviours(raw):
    host = "0236.zur.domain.net"
    t0, t1 = pd.Timestamp("2026-08-08", tz="UTC"), pd.Timestamp("2026-08-11", tz="UTC")
    panels = [
        ("BandwPct", "Bandwidth (%)\non/off bursts"),
        ("Avg_CPU", "CPU (%)\ndaily scheduled spikes"),
        ("memUsedGB", "Memory used (GB)\nlevel steps"),
        ("pgSwapOutGB", "Swap out (GB)\nrunning total"),
    ]
    fig, axes = plt.subplots(1, 4, figsize=(TEXT, 1.6))
    for ax, (m, title) in zip(axes, panels):
        s = pd.to_numeric(raw[f"{m}: {host}"], errors="coerce").loc[t0:t1]
        ax.plot(s.index, s.to_numpy(), color=INK, linewidth=0.6)
        ax.set_title(title, loc="left")
        ax.set_xticks([t0 + pd.Timedelta(days=d) for d in range(4)], ["08-08", "08-09", "08-10", "08-11"])
    save(fig, "fig_behaviours")


# ---------------------------------------------------------------- 2. FFT of the training period
def fig_fft(raw):
    cols = [c for c in raw.columns if c.split(":")[0] in METRICS]
    wide = raw[cols].apply(pd.to_numeric, errors="coerce").ffill().bfill()
    train = wide.iloc[: int(len(wide) * 0.7)]
    train = train.loc[:, train.std() > 0].to_numpy()
    t = np.arange(len(train))
    slope, icept = np.polyfit(t, train, 1)
    spec = np.abs(np.fft.rfft((train - (slope * t[:, None] + icept)) * np.hanning(len(t))[:, None], axis=0)) ** 2
    with np.errstate(divide="ignore"):
        period = 1 / np.fft.rfftfreq(len(t), d=0.25)
    keep = (period >= 2) & (period <= 24 * 14)
    rel = np.median(spec[keep] / spec[keep].max(0), axis=1)
    fig, ax = plt.subplots(figsize=(COL, 1.55))
    ax.plot(period[keep], rel, color=INK, linewidth=0.7)
    for h, lab, ha in [(8, "8 h ", "right"), (12, "12 h", "center"), (24, " 24 h", "left"), (168, "1 wk", "center")]:
        ax.axvline(h, color=MUTED, linewidth=0.6, linestyle=":")
        ax.text(h, rel.max() * 1.03, lab, ha=ha, va="bottom", fontsize=6.5, color=INK2)
    ax.set_xscale("log")
    ax.set_xticks([2, 4, 8, 12, 24, 48, 168, 336], ["2h", "4h", "8h", "12h", "24h", "2d", "1w", "2w"])
    ax.set_xlabel("period")
    ax.set_ylabel("relative power")
    ax.set_ylim(0, rel.max() * 1.18)
    save(fig, "fig_fft")


# ---------------------------------------------------------------- 3. evaluation protocols
def fig_protocol():
    d = lambda s: pd.Timestamp(s)  # noqa: E731
    start = d("2026-04-30")
    x = lambda s: (d(s) - start).days  # noqa: E731
    fig, ax = plt.subplots(figsize=(TEXT, 1.55))
    rows = {
        "Forecasting split": [
            ("2026-04-30", "2026-07-11", "#d9e6f7", "train 70%"),
            ("2026-07-11", "2026-07-26", "#eceae3", "val"),
            ("2026-07-26", "2026-08-11", "#fbdcd6", "test (15 x 24 h)"),
        ],
    }
    folds = [
        ("2026-06-16", "2026-06-30"),
        ("2026-06-30", "2026-07-14"),
        ("2026-07-14", "2026-07-28"),
        ("2026-07-28", "2026-08-11"),
    ]
    y = 4.2
    for label, segs in rows.items():
        for a, b, col, txt in segs:
            ax.barh(y, x(b) - x(a), left=x(a), height=0.7, color=col, edgecolor="white", linewidth=1.2)
            ax.text((x(a) + x(b)) / 2, y, txt, ha="center", va="center", fontsize=6.5, color=INK)
        ax.text(-1.5, y, label, ha="right", va="center", fontsize=7)
    for i, (a, b) in enumerate(folds):
        yy = 3 - i * 0.85
        ax.barh(yy, x(a), left=0, height=0.55, color="#d9e6f7", edgecolor="white", linewidth=1)
        ax.barh(yy, 0.5, left=x(a), height=0.55, color="white")
        ax.barh(yy, x(b) - x(a) - 0.5, left=x(a) + 0.5, height=0.55, color="#fbdcd6", edgecolor="white", linewidth=1)
        ax.text(x(a) + (x(b) - x(a)) / 2, yy, f"fold {i} test", ha="center", va="center", fontsize=6.3)
        ax.text(-1.5, yy, f"Breach fold {i}", ha="right", va="center", fontsize=7)
    ax.axvline(x("2026-05-28"), color=INK2, linewidth=0.8, linestyle="--")
    ax.text(x("2026-05-28") + 0.8, 4.75, "first 28-day forecast context", fontsize=6.3, color=INK2, va="bottom")
    ticks = ["2026-05-01", "2026-06-01", "2026-07-01", "2026-08-01"]
    ax.set_xticks([x(t) for t in ticks], [t[5:] for t in ticks])
    ax.set_xlim(0, x("2026-08-11"))
    ax.set_yticks([])
    ax.grid(False)
    ax.spines["left"].set_visible(False)
    save(fig, "fig_protocol")


# ---------------------------------------------------------------- 4. forecasting leaderboard
def fig_leaderboard():
    o = FC["overall"]
    names = sorted(o, key=lambda k: o[k]["mae"])
    fig, ax = plt.subplots(figsize=(COL, 2.1))
    ax.barh(names, [o[n]["mae"] for n in names], color=[C[n] for n in names], height=0.62)
    for i, n in enumerate(names):
        ax.text(o[n]["mae"] + 0.004, i, f"{o[n]['mae']:.3f}", va="center", fontsize=6.5, color=INK)
    ax.invert_yaxis()
    ax.set_xlim(0.28, 0.48)
    ax.set_xlabel("test MAE (standardised, lower is better)")
    ax.grid(axis="y", visible=False)
    save(fig, "fig_leaderboard")


# ---------------------------------------------------------------- 5. per-metric skill heatmap
def fig_metric_skill():
    bm = {k: np.array(v) for k, v in FC["by_metric"].items()}
    best_base = np.minimum.reduce([bm["Recent mean"], bm["Seasonal naive"], bm["Naive"]])
    models = ["Toto 2.0", "Chronos-2", "TimesFM 2.5", "PatchTST", "Prophet", "Fourier ridge"]
    skill = np.array([100 * (1 - bm[m] / best_base) for m in models])
    fig, ax = plt.subplots(figsize=(TEXT, 1.75))
    im = ax.imshow(skill, cmap="RdBu", norm=TwoSlopeNorm(0, -60, 60), aspect="auto")
    for i in range(skill.shape[0]):
        for j in range(skill.shape[1]):
            v = skill[i, j]
            ax.text(j, i, f"{v:+.0f}", ha="center", va="center", fontsize=6.5, color="white" if abs(v) > 38 else INK)
    ax.set_xticks(range(len(METRICS)), [SHORT[m] for m in METRICS])
    ax.set_yticks(range(len(models)), models)
    ax.grid(False)
    cb = fig.colorbar(im, ax=ax, fraction=0.025, pad=0.01)
    cb.set_label("% MAE reduction vs best baseline", fontsize=6.5)
    cb.ax.tick_params(labelsize=6)
    save(fig, "fig_metric_skill")


# ---------------------------------------------------------------- 6. calibration of the forecast ranges
def fig_calibration():
    iv = FC["interval"]
    models = ["Toto 2.0", "Chronos-2", "TimesFM 2.5"]
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(TEXT, 1.85), sharey=True)
    y = np.arange(len(METRICS))
    for k, m in enumerate(models):
        off = (k - 1) * 0.22
        a1.scatter(
            np.array(iv[m]["coverage_by_metric"]) * 100,
            y + off,
            s=16,
            color=C[m],
            label=m,
            zorder=3,
            edgecolor="white",
            linewidth=0.6,
        )
        a2.scatter(
            np.array(iv[m]["above_by_metric"]) * 100, y + off, s=16, color=C[m], zorder=3, edgecolor="white", linewidth=0.6
        )
    for ax, target, title in [(a1, 80, "inside the 10th-90th percentile range (%)"), (a2, 10, "above the 90th percentile (%)")]:
        ax.axvline(target, color=INK2, linewidth=0.8, linestyle="--")
        ax.set_title(title, loc="left")
    a1.set_yticks(y, [SHORT[m] for m in METRICS])
    a1.invert_yaxis()
    a1.set_xlim(50, 95)
    a2.set_xlim(2, 18)
    fig.legend(
        *a1.get_legend_handles_labels(),
        loc="upper center",
        ncol=3,
        bbox_to_anchor=(0.5, 1.07),
        fontsize=6.5,
        handletextpad=0.2,
        columnspacing=1.2,
    )
    save(fig, "fig_calibration")


# ---------------------------------------------------------------- 7. breach score, illustrated
def fig_breach_score():
    rng = np.random.default_rng(3)
    steps = np.arange(1, 17)
    med = 62 + 22 * np.exp(-((steps - 9) ** 2) / 10)
    spread = 7 + 0.6 * steps
    q10, q90 = med - 1.28 * spread, med + 1.28 * spread
    thr = 80
    from math import erf

    p = np.array([0.5 * (1 - erf((thr - mu) / (s * np.sqrt(2)))) for mu, s in zip(med, spread)])
    run = np.minimum(p[:-1], p[1:])  # sustained for k = 2 buckets
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(TEXT, 1.7))
    hist = np.arange(-12, 1)
    a1.plot(hist, 60 + 2.5 * np.sin(hist / 2) + rng.normal(0, 1.2, len(hist)), color=MUTED, linewidth=0.8, label="history")
    a1.fill_between(steps, q10, q90, color=C["Chronos-2"], alpha=0.15, linewidth=0, label="10th-90th pct")
    a1.plot(steps, med, color=C["Chronos-2"], label="median forecast")
    a1.axhline(thr, color=INK2, linestyle="--", linewidth=0.8, label="threshold")
    a1.set_title("(a) quantile forecast", loc="left")
    a1.set_xlabel("steps (15 min)")
    a1.set_ylim(35, 105)
    a1.legend(loc="upper left", fontsize=6.2, ncol=2)
    a2.bar(steps, p, color=C["Chronos-2"], alpha=0.35, width=0.8, label=r"$P(y_{t+j}\geq\tau)$")
    a2.step(steps[1:], run, where="mid", color=INK, label="sustained (2 steps): min")
    for h, lab, x_txt, y_txt, ha in [(4, "1 h", 1.3, 0.1, "left"), (16, "4 h", 16, run.max() + 0.08, "right")]:
        s = run[: h - 1].max()
        a2.hlines(s, 1.5, h, color=C["risk + forecast"], linewidth=1.2)
        a2.text(x_txt, y_txt, f"score$_{{{lab}}}$ = {s:.2f}", ha=ha, va="bottom", fontsize=6.3, color=INK2)
    a2.set_ylim(0, 1.05)
    a2.set_xlim(0.3, 16.8)
    a2.set_title("(b) breach score = max over horizon", loc="left")
    a2.set_xlabel("steps (15 min)")
    a2.legend(loc="upper left", fontsize=6.2)
    save(fig, "fig_breach_score")


# ---------------------------------------------------------------- 8. breach F1, any metric
def best_iforest(table, col):
    return max(table["IForest (w2)"][col], table["IForest (w3)"][col])


def fig_breach_f1():
    methods = ["forecast", "risk + forecast", "combined", "risk model", "IForest", "persistence", "clock"]
    fig, axes = plt.subplots(1, 2, figsize=(TEXT, 1.9), sharey=True)
    for ax, key, title in [(axes[0], "f1_any", "(a) all rows"), (axes[1], "f1_any_new", "(b) new breaches only")]:
        tab = BR[key]
        ms = [m for m in methods if m in tab or m == "IForest"]
        x = np.arange(3)
        w = 0.8 / len(ms)
        for k, m in enumerate(ms):
            vals = [best_iforest(tab, f"{h}_f1") if m == "IForest" else tab[m][f"{h}_f1"] for h in ("1h", "4h", "12h")]
            ax.bar(
                x + (k - (len(ms) - 1) / 2) * w,
                vals,
                width=w,
                color=C[m],
                label=m if key == "f1_any" else None,
                edgecolor="white",
                linewidth=0.5,
            )
        ax.set_xticks(x, ["1 h ahead", "4 h ahead", "12 h ahead"])
        ax.set_title(title, loc="left")
        ax.grid(axis="x", visible=False)
    axes[0].set_ylabel("F1 (breach on any metric)")
    fig.legend(loc="upper center", ncol=7, bbox_to_anchor=(0.5, 1.1), fontsize=6.5, handlelength=1.2)
    save(fig, "fig_breach_f1")


# ---------------------------------------------------------------- 9. breach F1 per metric at 4 h
def fig_breach_metric():
    tab = BR["f1_by_target"]
    metrics = ["Avg_CPU", "LoadAvg", "Avg Queue", "Avg Wait", "pgSwapOutGB"]
    methods = ["forecast", "risk + forecast", "combined", "risk model", "IForest", "persistence"]
    fig, ax = plt.subplots(figsize=(TEXT, 1.6))
    y = np.arange(len(metrics))
    for k, m in enumerate(methods):
        vals = [
            max(tab[f"{t}__h4"]["IForest (w2)"], tab[f"{t}__h4"]["IForest (w3)"]) if m == "IForest" else tab[f"{t}__h4"][m]
            for t in metrics
        ]  # f1_by_target is keyed target -> method
        ax.scatter(vals, y + (k - 2.5) * 0.11, s=18, color=C[m], label=m, zorder=3, edgecolor="white", linewidth=0.6)
    ax.set_yticks(y, [SHORT[m] for m in metrics])
    ax.invert_yaxis()
    ax.set_xlim(-0.02, 1.02)
    ax.set_xlabel("F1, breach within 4 h")
    ax.legend(loc="center left", bbox_to_anchor=(1.0, 0.5), fontsize=6.5)
    save(fig, "fig_breach_metric")


if __name__ == "__main__":
    raw = load_wide()
    fig_behaviours(raw)
    fig_fft(raw)
    fig_protocol()
    fig_leaderboard()
    fig_metric_skill()
    fig_calibration()
    fig_breach_score()
    fig_breach_f1()
    fig_breach_metric()
