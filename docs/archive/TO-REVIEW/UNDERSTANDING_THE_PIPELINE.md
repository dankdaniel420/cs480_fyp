# Understanding the Gradient-Boosted Risk Pipeline

A complete walkthrough of every file, every decision, and every piece of jargon.
Written to be read top to bottom by someone who has not built an ML system
before. By the end you should be able to defend any line of this to a UBS
mentor.

---

## Part 0 — What we are actually trying to do

### The business problem

UBS monitors servers with **static thresholds**: "alert me when CPU goes over
80%." The complaint in the brief is that this is *reactive*. By the time CPU is
at 80%, the problem is already happening. They want something *proactive*:
tell me CPU is **going to** hit 80% in an hour, so someone can act first.

### What that means technically

This is **supervised learning**. You need two things:

- **X (features)** — everything you know at time *t*. CPU right now, CPU an hour
  ago, how fast it's climbing, what time of day it is, and so on.
- **y (label / target)** — the thing you want to predict, which happens *after*
  time *t*. In our case: "did this host breach its threshold at any point in the
  next hour?" This is either 0 (no) or 1 (yes).

The model's job is to learn a function `f(X) → y`. You give it thousands of
historical (X, y) pairs, it finds the pattern, and then on new data you give it
X and it predicts y.

Because y is 0-or-1, this is **binary classification**. The model doesn't output
a hard 0 or 1 — it outputs a **probability** between 0 and 1, e.g. "0.83 chance
this host breaches in the next hour." You then choose a cutoff to turn that into
an alert.

### The single most important rule

> **Every feature must be computable at time *t* using only information from
> time *t* or earlier.**

If a feature accidentally contains information from the future, the model will
score brilliantly in testing and fail completely in production. This is called
**data leakage**, and it is the number one way ML projects silently fail. You
will see this rule enforced over and over in the code below.

---

## Part 1 — The raw data

### What you were given

Three files:

| File | Period | Contents |
|---|---|---|
| `anonymized_dataset_byid.csv` | Jun 17–24 | 22 hosts, 11 metrics, 3-min grid |
| `pmul_jun5-12_splunk_anonymized.csv` | Jun 5–12 | 24 hosts, same 11 metrics, 15-min grid |
| `pmul_jun5_jun12_db_host_anonymized.csv` | Jun 6–12 | ONLINE/OFFLINE status per host |

### The shape of the metric files — "wide" format

The CSV looks like this:

```
_time                | Avg Queue: 3937.stm... | Avg Queue: 8649.stm... | Avg_CPU: 3937.stm... | ...
2026-06-17T08:54:00  | 0.32                   | 0.00                   | 12.4                 | ...
```

One row per timestamp, and **one column for every metric-host combination**.
With 11 metrics × 22 hosts that's 242 columns. This is called **wide format**.

The column naming convention is `Metric Name: host.site.domain.net`, so
`Avg_CPU: 4595.ldn.domain.net` = CPU for host 4595 at the London site.

### The 11 metrics

| Metric | Meaning |
|---|---|
| `Avg_CPU` | CPU utilisation, 0–100% |
| `LoadAvg` | Unix load average — roughly, how many processes are queued for CPU |
| `Avg Queue` | Average disk I/O queue length |
| `Avg Wait` | Average time a request waits in that queue |
| `Req/S` | Requests per second |
| `Write/S` | Writes per second |
| `BandwPct` | Network bandwidth utilisation, % |
| `memTotalGB` | Total RAM |
| `memUsedGB` | RAM in use |
| `memFreeGB` | RAM free |
| `pgSwapOutGB` | Pages swapped out to disk — a sign of memory pressure |

### What we discovered by looking

Three things that changed the design:

1. **The 3-minute grid is a lie.** The file has rows every 3 minutes, but each
   metric only has ~1008 or ~2016 real values across the week. 7 days at 5-min
   intervals = 2016; at 10-min = 1008. So `Avg_CPU`, `LoadAvg`, `mem*` and
   `pgSwapOutGB` are genuinely sampled every **5 minutes**, and the I/O family
   (`Avg Queue`, `Avg Wait`, `Req/S`, `Write/S`, `BandwPct`) every **10 minutes**.
   Everything else is padding NaN. That's why 53% of the raw file is empty.

2. **Memory is barely used.** `memUsedGB` is a whole number between 2 and 6,
   against `memTotalGB` of 15–31. Median utilisation is 20%, maximum 40%,
   with only 3–6 distinct values. This has consequences later.

3. **`memTotalGB` never changes** within a host. A column that never varies
   carries zero information — it has no standard deviation, so any correlation
   against it is undefined, and it is useless as a model input.

---

## Part 2 — `gradient_boosted_risk/config.py`

Every tunable number lives in one file. This matters because the data pipeline,
the training script and the dashboard must all agree on definitions like "what
counts as a breach". If those definitions were copy-pasted into three files they
would drift apart and you'd get silent bugs.

Nothing clever happens here — it's constants. The interesting ones are explained
where they get used below.

---

## Part 3 — `gradient_boosted_risk/data.py` — ingestion and normalisation

*(This is Deliverable 2 in the brief: "ingest and normalise".)*

### Step 1: wide → long

```python
long = df.melt(id_vars=["_time"], var_name="metric_host", value_name="value")
```

`melt` is the pandas operation that turns wide into **long format**:

```
_time                | host              | site | metric    | value
2026-06-17T08:54:00  | 3937.stm.domain   | stm  | Avg Queue | 0.32
2026-06-17T08:54:00  | 8649.stm.domain   | stm  | Avg Queue | 0.00
```

One row per observation. This is worse for humans and better for computers — you
can now group by host, by metric, or by site with a single operation instead of
juggling 242 column names. A regex splits `"Avg Queue: 3937.stm.domain.net"`
into metric and host, and the site is the second part of the hostname.

### Step 2: long → panel (resampling)

```python
panel = long.pivot_table(
    index=["host", pd.Grouper(key="_time", freq="10min")], columns="metric", values="value", aggfunc="mean"
)
```

This produces the **panel** — the table everything downstream uses:

```
host                 _time                | Avg Queue | Avg_CPU | LoadAvg | ...
3937.stm.domain.net  2026-06-17 09:00     | 0.32      | 12.4    | 0.9     | ...
3937.stm.domain.net  2026-06-17 09:10     | 0.28      | 11.8    | 0.8     | ...
```

Two things happened at once:

- **Pivot**: metrics became columns again, but now with `host` as part of the
  row identity instead of baked into the column name. 22 hosts × 1009
  timestamps = 22,198 rows, 12 metric columns.
- **Resample to 10 minutes**: all observations inside each 10-minute bucket get
  averaged.

**Why 10 minutes?** It's the *coarsest native sampling rate* in the data. Go
finer (5 min) and the I/O metrics have empty buckets half the time. Go coarser
(1 hour) and you throw away real resolution and blur short spikes. 10 minutes is
the smallest grid on which every metric has at least one real reading per bucket.

> **Why not aggregate coarser to reduce nulls?** A larger bucket does contain
> fewer empty cells, but that is not the objective. Two reasons we stay at 10
> minutes: (a) a queue length of `0` means the disk was idle — it is a real
> measurement, not a failed one, and dropping zeros biases every average upward;
> (b) the CPU breaches here last 10–20 minutes, so at 1- or 2-hour buckets they
> average away to nothing, and short spikes are exactly what we are trying to
> predict. Optimising for *fewer nulls* is not the same as optimising for
> *not destroying the signal*.

### Step 3: a complete rectangular index

```python
full_index = pd.MultiIndex.from_product([hosts, times])
panel = panel.reindex(full_index)
```

This forces every host to have a row at every timestamp, inserting NaN where
there's no data. It looks wasteful but it's essential: later we compute "the
value 6 buckets ago", and that's only meaningful if row *n−6* is reliably 60
minutes earlier. With gaps, `shift(6)` would silently reach back different
distances for different hosts.

### Step 4: NaNs are left alone

We do **not** fill in missing values. Two reasons:

- The model we use (`HistGradientBoostingClassifier`) handles NaN natively — it
  learns which side of a split missing values should go.
- Imputing would invent measurements the monitoring platform never made. "We
  don't know" is real information; replacing it with a guessed number destroys it.

### Step 5: one derived metric

```python
panel["memUsedPct"] = panel["memUsedGB"] / total * 100
```

Absolute GB is not comparable across hosts with different RAM. A percentage is.

---

## Part 4 — `gradient_boosted_risk/features.py`, first half: the features

A **feature** is one number describing the situation at one (host, timestamp).
The model sees only these numbers. Raw current values alone are not enough — "CPU
is 60%" means something completely different if it was 10% an hour ago versus
58% an hour ago. So we manufacture features that capture **history, trend and
context**.

For each of the 12 metrics we build:

### 1. Current value — `Avg_CPU__now`
Where it is right now.

### 2. Lags — `Avg_CPU__lag1, lag2, lag3, lag6, lag12`

```python
out[f"{m}__lag{lag}"] = W.shift(lag)
```

The value 1, 2, 3, 6 and 12 buckets ago = 10 min, 20 min, 30 min, 1 h and 2 h
ago. `shift(k)` moves data *forward* in time, so row *t* receives the value from
row *t−k*. This is safely backward-looking.

### 3. Rolling statistics — `__mean6, __std6, __max6` (and for 18, 72)

Windows of 6, 18 and 72 buckets = **1 hour, 3 hours, 12 hours**.

- `mean` — the recent typical level, ignoring noise
- `std` (standard deviation) — how *volatile* it's been. A host bouncing between
  20% and 90% is behaving differently from one steady at 55%, even with the same
  average.
- `max` — the worst point in the window. Catches spikes that averaging hides.

pandas' `.rolling(6)` is **trailing** by default: at row *t* it uses rows *t−5*
through *t*. Backward-looking. Safe.

`min_periods=max(2, w//3)` says: produce a value once at least a third of the
window is populated, rather than requiring all 72 points and returning NaN for
the first 12 hours of every host.

### 4. Deltas and slopes — `__delta6, __slope6` (and 18)

```python
delta = W - W.shift(d)
slope = delta / d
```

How much it changed over the last hour / 3 hours, and the per-bucket rate. This
is the "is it climbing?" signal, and it's often the most useful thing you can
give a model that's trying to predict a threshold crossing.

### 5. Expanding z-score — `__zscore`

```python
exp_mean = W.expanding(min_periods=12).mean().shift(1)
exp_std = W.expanding(min_periods=12).std().shift(1)
zscore = (W - exp_mean) / exp_std
```

A **z-score** answers "how many standard deviations from normal is this?" A
z-score of 3 means "way outside this host's usual range."

This matters because hosts are not comparable. 60% CPU is a quiet afternoon for
one host and an emergency for another. The z-score converts every host onto the
same "how weird is this *for you*" scale.

- **`expanding`** means "all history up to now", growing over time — as opposed
  to `rolling`, which is a fixed-size window. We use expanding so the baseline
  keeps improving as we see more of the host's behaviour.
- **`.shift(1)` is critical.** Without it, the current value would be included in
  the mean and standard deviation used to judge the current value. That's a
  subtle self-reference — a mild form of leakage. The shift excludes it.

### 6. Calendar features

```python
feats["tod_sin"] = np.sin(2 * np.pi * hour / 24)
feats["tod_cos"] = np.cos(2 * np.pi * hour / 24)
```

Server load is strongly diurnal. But you cannot feed "hour = 23" and "hour = 0"
as plain numbers, because the model would think they're 23 apart when they're
actually adjacent. Encoding the hour as a point on a circle via sine and cosine
fixes this — 23:00 and 00:00 land next to each other. This is the standard trick
for any cyclical quantity.

Plus `dow` (day of week) and `is_weekend`.

### 7. Site code
`ldn`, `hkg`, `stm`… as an integer. Tree models handle integer category codes
fine — they don't assume 3 is "bigger than" 1 in any meaningful sense, they just
split on it.

### Total: 225 features

12 metrics × 18 features each = 216, plus 5 calendar/site = **221–225** depending
on the metric set. 22,198 rows × 225 columns.

### A note on the implementation

The panel index is a complete (host × time) rectangle, so instead of looping
per host we reshape each metric into a `time × host` matrix, let pandas roll all
22 columns at once in C, and reshape back:

```python
def _to_wide(panel, metric):
    return panel[metric].unstack(level="host")


def _to_panel(wide, index):
    return wide.stack(...).reorder_levels(...).reindex(index)
```

The first version of this used `groupby().transform(lambda ...)` and took over
two minutes; this version takes **2.3 seconds**. Same maths, ~50× faster. Worth
knowing because the naive version is what most tutorials show.

---

## Part 5 — `gradient_boosted_risk/features.py`, second half: the labels

This is the part that decides what the model is actually learning, and it is
where most of the judgement calls live.

### What is a "breach"?

Ronald's table (8 Jul 2026) gives values like ">80% sustained" for CPU. We
translate that into two kinds of threshold:

**Static** — a fixed number straight from the table. Only CPU qualifies:
warning at 80%, critical at 90%.

**Quantile (baseline-relative)** — a per-host percentile, used where either:
- the table says "baseline + anomaly" and gives no number (Avg Queue), or
- the table's number can never be reached on this estate (memory: the table says
  >80%, but the observed maximum is ~40%, so a static rule would never fire once).

We use the **99th percentile per host**: a value this host exceeds only 1% of the
time is, by definition, unusual for that host.

> **Why the quantile must be computed on training data only.** The threshold is
> part of the *label definition*. If you compute the 99th percentile over the
> whole dataset, that number is influenced by the test period — and now your
> labels contain information from the future. It's a sneaky form of leakage
> because it doesn't live in the features at all. `resolve_thresholds()` takes
> `train_mask` and only ever looks at training rows.

### The "sustained" rule

The UBS table says "ignore short spikes." One 10-minute bucket over the line is
noise. So a breach requires **k consecutive buckets** over the threshold:

```python
Sustained = Over.rolling(k, min_periods=k).min() == 1
```

`rolling(k).min() == 1` is a neat trick meaning "all of the last k values were 1".

k differs by metric, and this is an empirical finding, not a guess:

| Metric | sustain | Why |
|---|---|---|
| `Avg_CPU`, `LoadAvg`, `pgSwapOutGB` | 3 (30 min) | These ramp up and stay up |
| `Avg Queue` | 2 (20 min) | Spikier |
| `Avg Wait` | 1 (10 min) | A pure spike metric — at k=3 it produced **zero** positive labels all week |

### The degeneracy guard

Some (host, metric) pairs have thresholds that mean nothing:

- Hosts where `pgSwapOutGB` is constant — the 99th percentile equals the only
  value, so `value >= threshold` is **always true** and the host would be labelled
  as permanently breaching.
- `memUsedPct` with only 3–6 distinct values, where p99 equals the median.

So we measure how often each host actually crosses its own threshold on the
training window, and throw out anything outside 0.05%–10%:

```python
bad = (exceedance < 0.0005) | (exceedance > 0.10)
thresholds.loc[bad, ["threshold", "critical"]] = np.nan
```

Result: `Avg_CPU` keeps **10 of 22 hosts** (the other 12 never reach 80% all
week), `pgSwapOutGB` keeps 10, the rest keep all 22. Excluded hosts get NaN
labels and are dropped from that target, rather than poisoning it.

**`memUsedPct` was dropped as a target entirely** for this reason. It stays as a
*feature* — it's still a useful predictor of other things — but there is no
memory-pressure event on this estate to predict.

### Building the forward-looking label

```python
Srev = Sustained.iloc[::-1]
fut = Srev.rolling(steps, min_periods=1).max().iloc[::-1].shift(-1)
```

Read that carefully, because it's the one place we deliberately look forward:

1. `.iloc[::-1]` — reverse the time series
2. `.rolling(steps).max()` — trailing max on the reversed series = **forward** max
   on the real one
3. `.iloc[::-1]` — flip back
4. `.shift(-1)` — exclude the current bucket, so we only look strictly ahead

Result: 1 if a sustained breach occurs at any point in the next `steps` buckets.
For a 1-hour horizon, steps = 6.

Three horizons: **1 h, 4 h, 12 h**. Longer horizon = more useful lead time but
harder to predict.

### The persistence baseline label

We also store `<metric>__now_breach` — "is it breaching *right now*". This is the
comparison model: a static-threshold system essentially predicts "it's breaching
now, so assume it still will be." Every result gets reported against this, so the
question "is the ML actually adding anything over what UBS already has?" is
answered numerically instead of asserted.

### Resulting positive rates

| Target | 1 h | 4 h | 12 h |
|---|---|---|---|
| Avg_CPU | 1.1% | 4.3% | 12.3% |
| LoadAvg | 0.6% | 1.8% | 5.1% |
| Avg Queue | 0.3% | 1.1% | 2.9% |
| Avg Wait | 5.8% | 20.9% | 48.6% |
| pgSwapOutGB | 21% | 23% | 28% |

These are **imbalanced** — for CPU at 1 hour, 99% of rows are "no breach". That
has major consequences for evaluation, covered in Part 7.

---

## Part 6 — Splitting the data

### Why you cannot use a random split

The default in every tutorial is `train_test_split(X, y, test_size=0.3)`, which
shuffles rows randomly. **For time series this is catastrophically wrong.**

Consecutive rows are 10 minutes apart and nearly identical. A random split puts
09:00 in training and 09:10 in test. The model has effectively seen the answer.
You get a wonderful score that means nothing.

Worse — and this is exactly what happened with the outage labels — the model can
memorise *which host* it's looking at from its metric fingerprint, and recall
what that host was doing.

**You must split by time.** Everything before a cutoff trains; everything after
tests. That mirrors reality: you train on the past and predict the future.

### The embargo gap

```python
test_start = cut + pd.Timedelta(hours=gap_hours)
gap_hours = max(gap_hours, max(HORIZONS_H))
```

Even a clean chronological split has a subtle leak. The label for the last
training row describes what happens in the following 12 hours — which is the
start of the test set. So we discard a **gap** (also called an embargo) between
train and test, at least as long as the longest horizon.

### Walk-forward cross-validation — and why we switched to it

We started with one 70/30 chronological split. Then this happened:

```
LoadAvg__h1   SKIPPED - 134 train positives / 0 test positives
```

**Zero events in the test window.** Looking at the daily breach counts explains
it: LoadAvg has essentially one incident all week, on 20 June, which fell in the
training period. There was nothing left to test on.

That's not a bug — it's the dataset telling you it's too small. The fix is
**walk-forward cross-validation** (also called rolling-origin or expanding-window
CV):

```
fold 0: train < Jun 20 11:30 | embargo | test Jun 20 23:30 → Jun 21 10:30
fold 1: train < Jun 21 10:30 | embargo | test Jun 21 22:30 → Jun 22 09:30
fold 2: train < Jun 22 09:30 | embargo | test Jun 22 21:30 → Jun 23 08:30
fold 3: train < Jun 23 08:30 | embargo | test Jun 23 20:30 → Jun 24 07:30
```

Each fold trains on everything before its cutoff and tests on the next block.
Predictions from all folds are pooled ("out-of-fold" predictions) and scored
together. Every part of the series gets to be test data at some point, while time
order is never violated.

The model that ships to the dashboard is then **refitted on all available data** —
you want the deployed model to have seen everything. The reported metrics come
from the folds.

---

## Part 7 — `gradient_boosted_risk/train.py` — the model and its evaluation

### The algorithm: gradient-boosted decision trees

We use `HistGradientBoostingClassifier` from scikit-learn.

**A decision tree** asks a chain of yes/no questions: "Is CPU 1h ago > 45? Is the
3h rolling std > 12? → predict breach." Easy to understand, but one tree is weak.

**Gradient boosting** builds hundreds of small trees *in sequence*, where each
new tree is trained to fix the errors of everything before it. Tree 1 makes rough
predictions; tree 2 focuses on what tree 1 got wrong; and so on. The final
prediction sums all of them. It is consistently the best-performing family of
models on tabular data — better than neural networks on this kind of problem.

**Why the `Hist` version specifically:**

- It **handles NaN natively.** Given a 53%-empty dataset, this alone is decisive.
- It bins each feature into 256 buckets before splitting, which makes it fast on
  wide data (225 columns).

### The hyperparameters

```python
HistGradientBoostingClassifier(
    max_iter=120,  # number of trees
    learning_rate=0.08,  # how much each tree contributes
    max_leaf_nodes=15,  # complexity per tree
    min_samples_leaf=40,  # don't split on fewer than 40 samples
    l2_regularization=1.0,  # penalty on extreme predictions
    early_stopping=False,
)
```

`learning_rate` and `max_iter` trade off: lower rate needs more trees but
generalises better. `max_leaf_nodes=15` and `min_samples_leaf=40` keep individual
trees shallow — with only ~25 positive examples in some targets, deep trees would
memorise them instantly. `l2_regularization` pulls predictions toward the middle.
All four are **anti-overfitting** controls.

**`early_stopping=False` is deliberate.** Early stopping would carve a random
validation slice out of the training data — which reintroduces the random-split
problem we just spent Part 6 avoiding. Better to fix the tree count.

### Why accuracy is a useless metric here

CPU breaches happen in ~1.3% of rows. A model that predicts "no breach" every
single time scores **98.7% accuracy** and is completely worthless.

So we never look at accuracy. Instead:

### ROC-AUC

Take a random breach row and a random non-breach row. **ROC-AUC is the
probability the model gives the breach row a higher score.**

- 1.0 = perfect
- 0.5 = coin flip
- below 0.5 = worse than guessing

It's threshold-independent — it measures *ranking* quality, not any particular
cutoff. Its weakness: on very imbalanced data it can look flattering, because
there are so many easy negatives to get right.

### PR-AUC (average precision) — the honest one

Precision-Recall AUC. Two definitions first:

- **Precision** — of the rows I alerted on, what fraction were real? Low
  precision = alert fatigue.
- **Recall** — of the real breaches, what fraction did I catch? Low recall =
  missed incidents.

PR-AUC summarises the trade-off across all cutoffs. Crucially, **a random model
scores PR-AUC ≈ prevalence.** So at 1.3% prevalence, random = 0.013.

That's why we report:

```python
pr_auc_lift_vs_random = pr_auc / prevalence
```

**PR-AUC of 0.242 at 1.3% prevalence = 19× better than random.** That single
number is far more meaningful than any raw score, and it's the one to quote.

### Precision/recall at an alert budget

```python
k = round(prevalence * len(prob))  # alert on the top-k riskiest rows
```

Ops teams have finite attention. This simulates "we can afford k alerts" and asks
how many real breaches land in the top k. It converts an abstract score into an
operational one.

### Brier score
Mean squared error of the predicted probabilities. Measures **calibration** — when
the model says 70%, does it happen 70% of the time? Lower is better.

### `n_episodes_test` — the metric that keeps you honest

```python
def count_episodes(y):
    return np.sum(y & ~np.concatenate([[False], y[:-1]]))
```

Counts **contiguous runs of 1s** — i.e. distinct incidents, not rows.

This matters enormously. If one CPU incident lasts 4 hours, it produces ~24
positive rows at 10-minute resolution. Reporting "96 positive test rows" implies
96 independent observations. In reality it's **4 incidents**. Those rows are
almost perfectly correlated; your effective sample size is 4, not 96.

Every result in `metrics.csv` carries this column. It's the number that tells you
how much to trust the rest of the row.

### Grouped permutation importance

To find out which signals drive a prediction, we **shuffle** a feature and see how
much performance drops. Big drop = important feature.

We shuffle *all 18 columns belonging to a metric together* — all the `Avg_CPU__*`
features at once. Two reasons: it's ~15× cheaper, and it answers the question ops
actually asks ("which signal matters?") rather than "which of my 18 hand-made CPU
transforms matters?". Because the 18 are highly correlated, per-column importance
would split the credit and make everything look unimportant.

### The other two agents

**Anomaly detection — `IsolationForest`.** Unsupervised: no labels needed. It
builds random trees and measures how few splits it takes to isolate each point.
Weird points get isolated fast. It catches "this host is behaving unlike anything
we've seen" cases that no threshold covers. Trained on `__now` and `__zscore`
features only, `contamination=0.02` (expect ~2% anomalies).

**Health scoring.** A weighted blend of the risk probabilities into one 0–100
number per host:

```python
health = 100 * (1 - Σ(weight_m × prob_m) / Σ(weight_m))
```

Weights in `config.HEALTH_WEIGHTS` (CPU 0.30, LoadAvg 0.25, …). This is a
**presentation layer**, not a learned model — the weights are a judgement call and
should be labelled as such, not defended as science.

### Checkpointing

Training all targets takes minutes. `train.py` saves after every target and
resumes if interrupted. `--only` filters targets, `--force` retrains cached ones.

---

## Part 8 — `gradient_boosted_risk/outage_analysis.py` — the negative result

This file exists to answer "why didn't you just use the ONLINE/OFFLINE column?"
with evidence rather than opinion.

### What the label contains

| Host / service | Offline period | Onset observed? |
|---|---|---|
| 8151.hkg MASTER | Jun 6 00:05 → Jun 7 05:04 | ✗ already down at first record |
| 4820.hkg LOGD | Jun 6 00:05 → Jun 7 05:14 | ✗ already down at first record |
| 8924.zur MASTER | Jun 6 01:29 → end of data | ✓ |
| 0236.zur LOGD | Jun 6 01:39 → end of data | ✓ |

The hkg pair was already offline when logging began — you see them recover but
never fail, so the run-up isn't there. The zur pair failed 10 minutes apart at
the same site, which is **one incident**. Total usable failure onsets: **1**.

> A detail worth knowing: `outage_episodes()` takes a `max_gap` parameter. The
> zur pair flickers back ONLINE for ~15 minutes three times. At `max_gap="10min"`
> those flaps split into four "episodes" and the count looks like 8 onsets — which
> would flatter the data. At 60 minutes they're correctly treated as one incident
> that never really recovered. **The default is deliberately the conservative one.**
> Be aware that a careless analysis here inflates your event count by 4×.

### The leave-site-out experiment

| Experiment | ROC-AUC |
|---|---|
| Random 70/30 split, all hosts mixed | **0.9988** |
| Train on all sites except hkg → test on hkg | **0.4333** |
| Train on all sites except zur → test on zur | **0.5000** |

The first is the trap. Because rows are shuffled, the model saw 8924.zur in
training and memorised its fingerprint — "LoadAvg pinned near 5.5, swap zero,
4 GB used" — then recognised the same host at test time. It learned **which
server this is**, not **what failure looks like**.

Leave-site-out hides an entire site's failure until test time, removing the
shortcut. Performance collapses to chance. **0.43 is worse than a coin flip.**

The gap between 0.9988 and 0.43 *is* the argument. Any model built on this label
looks excellent in a notebook and does nothing in production.

### The precursor check

For each observed onset, compare the 6 hours immediately before against that
host's own healthy baseline, as a robust z-score (using median and IQR, which
aren't distorted by outliers the way mean and standard deviation are).

Result: **1 of 16 metric-onset pairs moved by 3+ robust SD.** The exception was
swap at 315 vs a baseline of 309 — a 2% change that only looks large because that
host's IQR is tiny.

The servers gave no measurable warning in the metrics collected.

> One subtlety in the code: the baseline must **exclude periods when the host was
> offline**. A host that spends most of the week offline would otherwise have its
> "normal" computed largely from offline traffic (near zero), manufacturing huge
> fake z-scores. We exclude only timestamps *known* to be offline, because metric
> coverage starts a day before status coverage and treating "no status record" as
> "not online" would throw away the entire usable baseline.

---

## Part 9 — How to run it

```bash
pip install pandas numpy scikit-learn pyarrow streamlit plotly

python -m gradient_boosted_risk.data              # raw CSV  -> data/processed/panel.parquet
python -m gradient_boosted_risk.features          # panel    -> features + labels (prints label rates)
python -m gradient_boosted_risk.train             # walk-forward CV -> models/gradient-boosted-risk/
python -m gradient_boosted_risk.outage_analysis   # the negative result
streamlit run gradient_boosted_risk/app.py        # dashboard
```

`train.py` accepts `--only Avg_CPU` to train a subset and `--force` to retrain.

**Note:** the feature matrix (22,198 × 225) is *not* saved to disk by default. It
rebuilds in ~2 seconds, and writing 20 MB is slower than recomputing it. Pass
`save_features=True` if you want it.

---

## Part 10 — Glossary

| Term | Meaning |
|---|---|
| **Feature** | One input number describing the situation at a (host, time) |
| **Label / target** | The 0/1 answer we're predicting |
| **Supervised learning** | Learning `f(X) → y` from labelled examples |
| **Binary classification** | Predicting one of two classes; output is a probability |
| **Data leakage** | Future information sneaking into features or labels. Inflates scores, destroys real-world performance |
| **Class imbalance** | One class much rarer than the other (1.3% vs 98.7%) |
| **Prevalence** | The fraction of positive rows — the random-guessing baseline for PR-AUC |
| **ROC-AUC** | P(model ranks a random positive above a random negative). 0.5 = random |
| **PR-AUC / Average Precision** | Area under precision-recall curve. Random ≈ prevalence |
| **Precision** | Of my alerts, how many were real |
| **Recall** | Of the real events, how many I caught |
| **F1** | Harmonic mean of precision and recall |
| **Brier score** | Calibration error of predicted probabilities. Lower better |
| **Lag** | The value k steps ago |
| **Rolling window** | A statistic over the last k steps |
| **Expanding window** | A statistic over all history so far |
| **Z-score** | Standard deviations from normal |
| **Quantile / percentile** | p99 = the value exceeded 1% of the time |
| **Walk-forward CV** | Time-respecting cross-validation with expanding training windows |
| **Embargo / gap** | Discarded period between train and test to prevent label overlap |
| **Out-of-fold (OOF)** | Predictions made on data the model didn't train on |
| **Gradient boosting** | Sequential ensemble where each tree corrects the last |
| **Hyperparameter** | A setting you choose, not something learned from data |
| **Overfitting** | Memorising training data instead of learning the pattern |
| **Regularisation** | Constraints that discourage overfitting |
| **IsolationForest** | Unsupervised anomaly detector |
| **Permutation importance** | Shuffle a feature, measure the performance drop |
| **Episode** | One contiguous incident, as opposed to one row |
| **Persistence baseline** | "It's happening now, so assume it continues" — the naive comparison |


