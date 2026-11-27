# ML Work Documentation

## Contents

1. [How comparable are the numbers?](#1-how-comparable-are-the-numbers)
2. [TranAD](#2-tranad)
3. [pyod](#3-pyod)
4. [Forecasting](#4-forecasting)
5. [Eval](#5-eval)
6. [Future Work](#6-future-work)


## 1. How comparable are the numbers?

The folders were built with different training and evaluation choices (training window, label rules, whether thresholds were tuned in-sample, which period was held out). **Numbers across model families should not be ranked against each other** without re-running them in one harness.

**Within one family, the version-to-version changes use the same eval pipeline, truth rules and test month, so the deltas inside the pyod MoE family are valid and reusable for further studies.**

Specific inconsistencies:

- pyod notebooks v2 to v3.2 score the model **in-sample**. `1month.csv` is only loaded to remove overlap, and thresholds are tuned on the rows they are scored on. Only the eval notebook gives held-out numbers.
- The swap rule is worded differently (training: swap streak > 1; eval: a strict rise over 3 consecutive values) but is effectively the same condition.
---

## 2. TranAD

**File:** `tranad/tranad.ipynb` (single version, outputs cleared).

| Item | Detail |
|---|---|
| Model | TranAD (Tuli et al., VLDB 2022), unsupervised, reconstruction-based |
| Inputs | 10 of 12 cleaned metrics (`memTotalGB` and `memUsedGB` dropped; swap converted to its per-bucket increase) |
| Window | 10 buckets of 15 min (2.5 h) |
| Training | 5 epochs, batch 128, lr 1e-4, AdamW; one shared model for all 24 hosts. Step decay is configured every 5 epochs, so it never applies in a 5-epoch run |
| Scaling | Min-max per host on its own training range; out-of-range values kept, not clipped |
| Split | First 70% of time trains, scales and sets thresholds; last 30% is test |
| Threshold | Per host, POT (generalised Pareto fit above the 98th percentile of training scores), risk 1e-3 |
| Score | Mean over metrics of the two-phase reconstruction error; per-metric scores identify which metric drove an alarm |
| Output | `tranad.pt` (weights, metric order, per-host scaling and thresholds), loads with `weights_only=True` |

**Evaluation design:** there are no labelled incidents, so it uses alerts per day, the share of flags within 1 h of a breach versus chance, and breaches caught versus chance, plus a risk sweep from 1e-2 to 1e-5. Breaches are the forecasting service's definitions (CPU >= 80 or a host's 99th-percentile line, sustained), not the pyod truth rules.

**Results.** The notebook's outputs are cleared, but its quoted numbers reproduce when the shipped `models/tranad/tranad.pt` is scored on the 3-month export with the notebook's own evaluation cells (31 test days, 783 breaches):

| Risk | Alerts per day | Flags within 1 h of a breach | Breaches caught |
|---|---|---|---|
| 1e-2 | 13.5 | 32% | 18.8% |
| **1e-3 (shipped)** | **1.8** | **75%** (10% by chance) | **6.4%** (under 1% by chance) |
| 1e-4 (POT's usual) | 0.16 (one every 6 days) | 100% | 0.9% |
| 1e-5 | 0.03 | 100% | 0.1% |

**Reading:**

- **Precise but low coverage.** At 1e-3, 3 in 4 flags are near a breach, but only 6.4% of breaches are caught. By metric: queue 19% of 26, load 11% of 19, wait 6.5% of 568, CPU 1.8% of 164, swap 3 of 6 (no better than chance).
- **The raw score does not rank breaches.** Score versus "in a breach now", with no threshold: ROC-AUC 0.425, PR-AUC 0.078 against a base rate of 0.058.
- **This is expected by design.** TranAD flags what is unusual for that host. A breach the host has every day is normal to it, and an anomaly need not cross a breach line. TranAD should not be read as a breach detector.
- **Risk 1e-3 was chosen from this sweep on the test period**, so the numbers at that operating point are mildly optimistic.

---

## 3. pyod

### 3.1 Version history

| Version | Change | Result (in-sample unless stated) |
|---|---|---|
| **CLAUDE** | COPOD, IForest and ECOD at windows 2 and 3; labels include warnings; critical rows dropped from training | Fleet-mean critical F1: IForest 0.133 (P 0.195, R 0.149), COPOD 0.129, ECOD 0.100. Warning F1 0.035 to 0.042 |
| **v2** | Warnings removed (critical only). Engineered features: load per core, memory %, swap streak counter. Four OCSVM experts (cpu, iowait, load, swap), window 1, contamination 0.005, max-pooled. Critical rows masked then ffilled for training | TP 3,047, FP 2,360, FN 131. P 0.5635, R 0.9588, **F1 0.7098** |
| **v3** | Per-expert, per-host PR-curve thresholds at min precision 0.99 (fallback: max non-critical score) | TP 2,494, FP 122, FN 684. P 0.9534, R 0.7848, **F1 0.8609** |
| **v3.1** | Critical rows **removed** from training instead of ffilled, with the per-expert thresholds | TP 2,671, FP 119, FN 507. P 0.9573, R 0.8405, **F1 0.8951** |
| **v3.2** | Joint coordinate-ascent threshold tuning across the four experts, at min precision 0.99. Other experts' false positives may help overall criticality; the trade-off is lost per-expert explainability | TP 2,675, FP 16, FN 503. P 0.9941, R 0.8417, **F1 0.9116** |
| **Lead_Time_v1** | Chain-based lead-time evaluation, strict versus lenient, L = 1 to 8 rows; lead window excluded from training | Lenient L=7: default F1 0.199; PR-tuned P 1.0, R 0.125, F1 0.222 |


**Notes**

- Feature-subset search in v2 (all combinations of up to 4 of 9 features) found `load_avg_per_core` in 91.6% of top-5 sets for the critical label, `pg_swap_out_gb_inc` in 68.4%, and `avg_queue` in 89.1% for the iowait label. That drove the expert design.
- `moe.py` is the serving port of **v2**. Its `train()` reproduces v2 and does not apply the later PR or joint thresholds.

### 3.2 Version comparison: in-sample versus held-out

In-sample figures come from the re-run notebooks. Held-out figures come from the last row of each entry in the eval notebook's log (same eval pipeline and test month, about 909 positive rows of 71,424), so **the held-out columns are the like-for-like comparison**.

| Artifact | Meaning | In-sample F1 | Held-out TP | FP | TN | FN | Precision | Recall | Held-out F1 |
|---|---|---|---|---|---|---|---|---|---|
| `moe_w1_005_Standard` | v2, untuned | 0.7098 | 875 | 1231 | 69284 | 34 | 0.4155 | 0.9626 | 0.5804 |
| `..._prc_p99_min1` | v3: per-expert PR thresholds | 0.8609 | 692 | 152 | 70363 | 217 | 0.8199 | 0.7613 | 0.7895 |
| `..._prc_p99_min1_v2` | v3.1: critical rows removed from training | 0.8951 | 752 | 159 | 70356 | 157 | 0.8255 | 0.8273 | 0.8264 |
| `..._prc_p99_min1_v2_joint` | v3.2: joint tuning | 0.9116 | 771 | 149 | 70366 | 138 | **0.8380** | **0.8482** | **0.8431** |

The v3.2 held-out row is from the final eval log. The live re-run gives TN 70,367 and FN 137 (F1 0.8435) because of the one-row truth-rule change.

**What each change bought (held-out):**

| Step | Precision | Recall | F1 | Effect |
|---|---|---|---|---|
| v2 to v3 (PR-curve thresholds) | +0.404 | -0.201 | **+0.209** | False positives drop 1231 to 152, at the cost of 183 more misses |
| v3 to v3.1 (remove critical rows) | +0.006 | +0.066 | **+0.037** | Mostly recovers recall: 60 more true positives for 7 more false positives |
| v3.1 to v3.2 (joint tuning) | +0.013 | +0.021 | **+0.017** | Improves both: 10 fewer false positives, 19 more true positives |
| **Total, v2 to v3.2** | +0.423 | -0.114 | **+0.263** | False positives down 88% (1231 to 149); alerts fall from 2,106 to 920 |

**Same steps in-sample, for reference:** v2 to v3 +0.151 F1, v3 to v3.1 +0.034 (P +0.004, R +0.056), v3.1 to v3.2 +0.017 (P +0.037, R +0.001).

**Reading:** the ordering and the shape of each change agree in-sample and held-out. Threshold tuning gives the biggest gain by trading recall for precision, removing critical rows then recovers recall, and joint tuning adds a smaller improvement to both. The in-sample to held-out gap shrinks and then levels off (F1 -0.129, -0.071, -0.069, -0.069), so the untuned v2 over-reports the most. Each change helped on the held-out month, so the ordering is a reasonable basis for further studies.

### 3.3 Baseline OCSVMs (one model per host, all features)

Held-out, from the eval log. The log's progression note says the work went from experimenting with scalers, to thresholds, to combining into the MoE, to threshold tuning (after which contamination and threshold settings no longer mattered).

| Artifact | TP | FP | TN | FN | Precision | Recall | F1 |
|---|---|---|---|---|---|---|---|
| ocsvm_w1_001_MinMax | 310 | 62186 | 8329 | 599 | 0.0050 | 0.3410 | 0.0098 |
| ocsvm_w1_01_Robust | 309 | 56235 | 14280 | 600 | 0.0055 | 0.3399 | 0.0108 |
| ocsvm_w1_005_Standard | 463 | 53105 | 17410 | 446 | 0.0086 | 0.5094 | 0.0170 |
| ocsvm_w1_01_Standard | 234 | 1240 | 69275 | 675 | 0.1588 | 0.2574 | **0.1964** |

The Standard scaler at contamination 0.01 is the only baseline with a usable false-positive count (1,240 versus 53,000 to 62,000 for the others). The MoE with engineered features is a large step up from the best baseline: F1 0.58 even before tuning, roughly 3x, and 0.85 after joint tuning.

### 3.4 Lead-time model (held-out, eval v4)

Exported model: L=7 (105 min), lenient. Evaluated on 441 critical chains (440 evaluated, 1 dropped).

| View | TP | FP | FN | TN | Precision | Recall | F1 |
|---|---|---|---|---|---|---|---|
| Chain-level, lenient (target operating point) | 102 | 447 | 338 | 66591 | 0.1858 | 0.2318 | 0.2063 |
| Event-level (`pyod_moe_lt` in the main results table) | 822 | 568 | 86 | 69948 | 0.5914 | 0.9053 | 0.7154 |

Event level `pyod_moe_lt` should not be compared with the other rows of the main eval table, because it should be judged on critical chains rather than critical events.

### 4.5 Caveat: how thresholds are currently picked
 
**What the code does (v3 to v3.2)**
 
| Version | How the threshold is set | Values it can take |
|---|---|---|
| v3, v3.1 (per expert) | For each host and expert: if there are fewer than `min_pos_count` (= 1) critical rows, the threshold is the **maximum of that expert's healthy (non-critical) scores**. Otherwise the PR curve picks the point with the highest recall at precision >= 0.99 (fallback: highest precision with recall > 0) | A point on the PR curve, or the healthy maximum |
| v3.2 (joint) | Every expert's threshold **starts at the healthy maximum** (plus a tiny epsilon, so it raises no alerts). Two coordinate-ascent passes then lower thresholds to catch more critical rows while pooled precision stays >= 0.99 | Only the healthy maximum or the score of one of that host's critical rows |
 
In both cases the scores are computed on the same rows the thresholds are tuned on (in-sample).
 
#### Caveat 1: the maximum of healthy scores is a local, single-point value
 
![Schematic of a threshold set at the maximum of healthy scores in the training window](../images/threshold_local_max.png)
 
*Figure 1. Schematic with simulated scores (not project data). A: one row in the training window sets the threshold. Later, a healthy spike crosses it (false alarm) and a critical event that scores below it is missed. B: the running maximum of healthy scores rises step by step as data accumulates, so the threshold depends on where the window happens to end.*
 
- **It rests on one row.** The threshold is the single most extreme healthy reading in the window, which says little about where healthy behaviour really ends.
- **It is not stable.** The maximum of a sample typically rises as more data is added (panel B), so the same host would get a different threshold from a 2-month window than from a 3-month one.
- **It is local to the window.** Later healthy spikes above it become false alarms, while critical events that score below it are missed (panel A). One unusual healthy row, such as a maintenance spike, can lift the threshold above many genuine events.
- **Candidates are limited to observed points.** The joint search can only choose the healthy maximum or an observed critical score, so it cannot interpolate or extrapolate.
- **Evidence in this project.** The in-sample to held-out gap of about 0.07 F1 at v3.2 (0.9116 versus 0.8431) is consistent with this, but these notebooks do not isolate threshold selection as the cause.

#### Caveat 2: many hosts and rules lack enough events to set a meaningful threshold
 
| Rule | Critical rows (fleet) | Hosts with 0 | Hosts with 1 to 10 | Hosts with more than 10 | Share held by top 3 hosts |
|---|---|---|---|---|---|
| cpu | 590 | 16 | 4 | 4 | 96% |
| iowait | 99 | 5 | 18 | 1 | 35% |
| swap | 1,806 | 11 | 3 | 10 | 84% |
 
Overall there are 2,089 critical rows across 24 hosts. Three hosts have none, another ten have between 1 and 7, and three hosts (4595, 3837, 4232) hold 81% of all critical rows (1,688).
 
What this means for thresholds:
 
- **No events (0 rows):** the only threshold available is the healthy maximum. Nothing tells the model where critical behaviour begins, and recall for that host and rule is effectively untested.
- **Very few events (1 to 10 rows):** the PR curve has at most ten positive points, so each event moves recall by 10 points or more, and the threshold is fit to individual rows. This is the situation for 18 of 24 hosts on iowait (no host has more than 15).
- **A few hosts dominate:** pooled tuning and fleet-level scores are driven by a handful of busy hosts, so a high fleet F1 can overstate how well a typical quiet host is covered.
*Data note:* these counts come from the first notebook (3 months, labels as defined then, before the critical-only change and the load rule). The v3.2 training set has 3,178 critical rows across hosts (any of the four rules, including load), but its per-host and per-rule breakdown is not stored in the outputs. Printing the same table from the v3.2 labels would confirm whether the picture holds.
 
**Possible direction** (see also section 6)

- Collect or label more events, especially iowait and cpu on the quieter hosts.

---

## 4. Forecasting

Setup: 24 hosts, 233 usable host-metric series (31 flat series dropped), 102 days of 15-minute data, 70/15/15 time split, test = 15 non-overlapping 24 h windows per series. Errors are standardised, and **MAE is the headline metric**.

**Source of the numbers:** `results.md` and `paper/data/forecast_results.json`. The notebooks behind them (`patchtst`, `prophet`, `fourier`, `toto2`, `chronos2`, `timesfm`) have cleared outputs, so the tables cannot be checked from the notebooks without re-running them.

### 4.1 24-hour forecast accuracy

| Model | Test MAE | Test MSE | vs PatchTST (MAE) |
|---|---|---|---|
| Toto 2.0 (2.5B, zero-shot) | **0.325** | 0.817 | -15.3% |
| Chronos-2 (120M, zero-shot) | 0.333 | 0.813 | -13.3% |
| TimesFM 2.5 (200M, zero-shot) | 0.340 | 0.811 | -11.5% |
| PatchTST | 0.384 | **0.762** | n/a |
| PatchTST + pretraining | 0.380 | 0.766 | -1.0% (within seed noise) |
| Prophet | 0.442 | 0.864 | +15.0% |
| Recent mean | 0.444 | 0.875 | +15.6% |
| Fourier ridge | 0.447 | 1.108 | +16.5% |
| Seasonal naive | 0.449 | 1.379 | +16.9% |
| Naive | 0.457 | 1.262 | +18.9% |

- Toto is best on 9 of 10 metrics. Chronos-2 is within 2.3% of Toto at 1/20 of the size and about 6x faster (5.5 s versus 33.5 s for all forecasts), so it is the practical deployment choice.
- PatchTST has the lowest MSE because it forecasts the mean, while the foundation models are scored on the median. Quote MAE.
- Prophet performs like a rolling mean (+0.5% over it) and has the largest failures (worst series -383%).
- **Interval calibration (80% target):** Toto 81.9% inside, TimesFM 83.9%, Chronos-2 71.6% (lower edge too high).
- **Open comparisons:** PatchTST with an L1 loss, Toto at 313M and 1B, an ensemble of the three, and PatchTST pretraining over multiple seeds are not yet run.

### 4.2 Breach prediction (`paper/data/breach_results.json`)

F1 for "any breach within 1 h":

| Method | F1 |
|---|---|
| Forecast-based breach score (no training) | 0.706 |
| Risk model + forecast features* | 0.682 |
| Persistence ("breaching now") | 0.594 |
| Risk model alone* | 0.439 |
| Best unsupervised detector (IForest, window 3) | 0.346 |
| Matched control (risk model given the same thresholds and history)* | 0.727 |

\*These rows come from the gradient-boosted risk model, whose folder (`ml/gradient-boosted-risk`) is no longer in the repo. `breach_forecast.ipynb` carries its own copy of the risk model's code, so these rows can be re-run without that folder.

The forecast's lead over the risk model alone (0.706 versus 0.439) comes from one cumulative metric, swap: given the same thresholds and 28 days of history, the risk model ties it (matched control, 0.727).

For breaches not already under way, all learned methods converge at about F1 0.33 at 1 h. The paper attributes this to unpredictable I/O-wait bursts. It also identifies two label pitfalls: swap-out is a running total, and the percentile thresholds overlap the test folds.

The paper (`paper/main.tex`) also critiques the original pyod evaluation. Its labels are deterministic rules, so the rule detects them perfectly, and the warning label was true on about 63% of rows because cumulative swap was divided by memory.

### 4.3 Other forecasting artifacts

| File | Purpose | Results |
|---|---|---|
| `fft_three_host_poc` (.ipynb/.py) | Two-stage FFT/Fourier proof of concept on 3 hosts | Two-stage F1 0.424 (P 0.290, R 0.786) versus direct classifier F1 0.043 (P 0.972, R 0.022) on test |
| `breach_forecast.ipynb` | Whether Chronos-2 or Toto forecasts improve breach prediction | Outputs cleared; numbers are in the paper JSON. Self-contained: the risk model's thresholds, labels, features and folds are copied in |
| `paper/detectors_vs_forecast.py`, `paper/data/gpu_breach_summary.json` | CPU-only detectors and matched controls scored on the breach notebook's task; the JSON is the notebook's GPU summary, pasted from its final cell | Writes `paper/data/breach_results.json` (section 4.2) |
| `chronos2_threshold_eval.ipynb` | Fixed Chronos alarms for the earlier eval script, `Evaluation_script_v3` (swap rounding, quantile paths, windows). That script has been removed, and the Chronos pipeline is no longer in `eval/` | Outputs cleared |
| `chronos2_eda_shap.ipynb` | EDA plus SHAP on Chronos-2 | Outputs kept. EDA: swap is a resetting counter, memory sums are consistent. SHAP, four worked cases: repeating events are forecast from the same hour across the week, one-off level changes from the newest 6 h only, so Chronos-2 resets its level after about 6 h of new behaviour |
| `backtest_breaches.py`, `backtest_recurrence.py` | Lead time of Chronos-2 on real breach onsets; recurrence rule for Avg Wait and Avg Queue | Scripts only |
| `SemiSupervised_Optimisation.ipynb` | pyod detectors (IForest, COPOD, ECOD, trained with critical rows dropped); the source of the detector rows in section 4.2 | Belongs with section 3 |

---

## 5. Eval

**Files:** `eval/Evaluation_script_v4.ipynb`, `README.md`, and the model artifacts listed below. Place `1month.csv` beside the notebook before running (the README also mentions `3months.csv`).

- Replays August (`1month.csv`, 2,976 rows per host, 24 hosts) one row at a time, mimicking a live stream.
- **Truth:** critical if any of: mean of last 2 CPU > 90, mean of last 2 wait > 30, swap rising over 3 consecutive values, load per core > 2. This gives 908 positive rows of 71,424.
- **Models evaluated:** the pyod baseline (`ocsvm_w1_01_Standard`), the pyod MoE (`..._v2_joint`) and the lead-time MoE (`pyod_moe_lt`, L=7 lenient).
- **Live results table (final):**

| Model | TP | FP | TN | FN | Precision | Recall | F1 |
|---|---|---|---|---|---|---|---|
| pyod | 234 | 1240 | 69276 | 674 | 0.1588 | 0.2577 | 0.1965 |
| pyod_moe | 771 | 149 | 70367 | 137 | 0.8380 | 0.8491 | 0.8435 |
| pyod_moe_lt (chains, not comparable) | 822 | 568 | 69948 | 86 | 0.5914 | 0.9053 | 0.7154 |

- **Results log:** the raw cell at the bottom records every artifact version (sections 4.2 and 4.3).

**Artifacts in the folder**

| File | What it is |
|---|---|
| `moe_w1_005_Standard.joblib` | Untuned v2 MoE (thresholds at the 99.5th percentile) |
| `moe_w1_005_Standard_prc_p99_min1_v2_joint.joblib` | v3.2 joint-tuned MoE (24 hosts, 4 experts; tuned thresholds) |
| `moe_w1_005_Standard_joint_prc_p99_L7_lenient.joblib` | Lead-time MoE, L=7 lenient (same structure, also tuned) |
| `ocsvm_w1_01_Standard.joblib`, `_MinMax`, `_Robust` | Baseline OCSVMs, per-host thresholds at the 99th percentile |

---

## 6. Future work
 
### 6.1 Motivation
 
The pyod results point in one direction: each step that let the experts work together helped on the held-out month.
 
| Step | Held-out F1 | What it showed |
|---|---|---|
| v2: four experts, max-pooled | 0.5804 | Splitting the model into per-rule experts is a large step up from one OCSVM per host (best baseline F1 0.1965) |
| v3: per-expert PR thresholds | 0.7895 | Threshold tuning is the biggest single gain |
| v3.2: joint tuning across experts | 0.8431 | Tuning the four experts' thresholds together beat tuning each alone (+0.017 F1, 19 more true positives, 10 fewer false positives) |
 
**Joint tuning works** because one expert's score can compensate for another's false positives. That costs some explainability, since a threshold no longer maps to one rule. The proposal is to go further down this path and accept a further loss of explainability.
 
### 6.2 Proposal
 
1. **More models per host.** Instead of four fixed experts (cpu, iowait, load, swap), train several models per host, each on a unique combination of the row metrics. The v2 feature-subset search (all combinations of up to 4 of the 9 features, 255 per host) is a ready-made candidate pool; the combinations could be chosen per host and kept diverse, not fixed fleet-wide.
2. **Neural network structure.** Replace max-pooling over experts with a learned combiner that takes every model's score and outputs one critical-or-not score per host. This is the natural extension of joint tuning, which already lets experts interact.
3. **Threshold tuning on the combined output**, by either:
   - **PRC:** the existing approach, now applied to the combiner's output (precision-recall curve with a minimum-precision target). Simple and comparable with v3 to v3.2.
   - **SGD:** learn the threshold, or the combiner's weights and threshold together, with a differentiable loss such as cross-entropy. An earlier plan/suggestion but never implemented .

### 6.3 Sparse variant: keep only the influential models
 
The dense version of 6.2 gives up explainability: many models feed one score. A sparser version would try to win some of it back by **isolating the models that influence the score most and dropping the rest**, so that each alert is explained by a handful of models instead of dozens.
 
The sparsity idea is inspired by GoogLeNet (Szegedy et al., 2015), whose Inception design was motivated by approximating a sparse network structure with dense building blocks. Although that paper motivates sparsity mainly for computation and accuracy, not interpretability, the idea is the same as finding important metrics in forming MOE.
 
**Questions the sparse version can answer**
 
- How few models per host are needed to stay close to the dense result? 
- Are the kept models the same across hosts (a fleet-wide set) or different per host?
- Do the kept models agree with the v2 feature search, where `load_avg_per_core` appeared in 91.6% of the best subsets for the critical label, `pg_swap_out_gb_inc` in 68.4%, and `avg_queue` in 89.1% for iowait? Agreement would support that pruning finds real signal.

### 6.4 Detection (TranAD) and Forecasting (Chronos)

Neither model's weights or architecture have been tuned in this project.

**Chronos-2** is used zero-shot, so its point accuracy is set by the pretrained model. Options that need no new release are listed in `results.md` and have not been run: recalibrating its 10th-90th range (71.6% coverage against an 80% target), fine-tuning on the training period, an ensemble with Toto and TimesFM, and the smaller Toto sizes (313M, 1B). Newer foundation-model releases are a further option.

**TranAD** is trained on our data and follows the official implementation, with deviations the notebook documents: one shared model for all hosts instead of one per machine, POT fitted once on training scores instead of streaming over the test scores, and no adversarial phase (as in the official code). The only setting chosen here is the alarm risk (1e-3, from the sweep in section 2). Gains would come from retraining with more data, choosing the risk on a separate validation period, or from newer anomaly-detection models.