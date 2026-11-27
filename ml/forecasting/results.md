# 24-hour telemetry forecasting: model comparison

Results from:
- `patchtst.ipynb`: PatchTST and the baselines.
- `toto2.ipynb`, `chronos2.ipynb` and `timesfm.ipynb`: three pretrained foundation models, run zero-shot.
- A separate Prophet run.

All models are scored on the same test windows. Runs from 2026-09-23 on an NVIDIA RTX 5090.

## Summary

On 15 days of held-out telemetry across 233 host metrics, **all three pretrained foundation models beat every other
model, with no training on this data**:
- **Toto 2.0 was the most accurate**: best on 9 of 10 metrics, 15% lower 24-hour forecast MAE than PatchTST.
- **Chronos-2 came within 2.3% of Toto** at a twentieth of the size.
- **TimesFM 2.5** placed third, 11.5% ahead of PatchTST.
- **PatchTST**, trained on this data, was the best of the rest.
- **Prophet** did no better than a rolling mean (+0.5%).

| Model | Test MAE | Test MSE | vs PatchTST (MAE) |
|---|---|---|---|
| **Toto 2.0 (2.5B, zero-shot)** | **0.325** | 0.817 | **-15.3%** |
| Chronos-2 (120M, zero-shot) | 0.333 | 0.813 | -13.3% |
| TimesFM 2.5 (200M, zero-shot) | 0.340 | 0.811 | -11.5% |
| PatchTST | 0.384 | **0.762** | - |
| PatchTST + pretraining | 0.380 | 0.766 | -1.0% |
| Combined (PatchTST + per-metric fallback) | 0.381 | 0.927 | -0.7% |
| Prophet | 0.442 | 0.864 | +15.0% |
| Recent mean (baseline) | 0.444 | 0.875 | +15.6% |
| Seasonal naive (baseline) | 0.449 | 1.379 | +16.9% |
| Naive (baseline) | 0.457 | 1.262 | +18.9% |

Errors are standardised (1.0 = one train-period standard deviation of that series), so metrics with different units
average fairly. **MAE is the headline metric.**
- MSE makes the gap to the naive baselines look larger than it is.
- PatchTST's lower MSE than the foundation models comes from forecasting the mean rather than the median.

Both are explained under [Limitations](#limitations).

## Data and evaluation setup

| | |
|---|---|
| Source | `3monts.csv`, raw Splunk export |
| Cleaning | Same rules as `services/ingestion_cleaning/cleaning.py`: 11 metrics, 15-min buckets, forward-fill gaps |
| Coverage | 24 hosts x 11 metrics = 264 series, 9,827 steps (2026-04-30 to 2026-08-11, 102 days) |
| Missing before fill | 1.7% mean, 4.7% worst (`3937.stm.domain.net\|Avg Queue`) |
| Dropped | 31 series flat during training (all `memTotalGB`, plus some `memFreeGB` / `pgSwapOutGB`), leaving **233** |
| Split (in time order) | Train 70% (04-30 to 07-11), validation 15% (to 07-26), test 15% (to 08-11) |
| Scaling | Each series standardised with train-period mean and std only |
| Test set | Every non-overlapping 24 h window in the test period: 15 windows x 233 series |
| Skill | 1 - MAE(model) / MAE(seasonal naive), per series. 4 series flat through the test period are excluded because seasonal naive scores 0 on them |

All models were scored on identical windows. The Prophet, Toto, Chronos-2 and TimesFM runs all reproduce the notebook's
baseline scores to 4 decimals.

## Models

### Pretrained foundation models (zero-shot)

All three are pretrained on large collections of other time series and used **zero-shot**: no training or fine-tuning
on this data. For each test window, they:
- read the 2,688 steps (28 days) before the window and forecast the next 96 steps (24 h),
- forecast each series on its own (univariate), the same as PatchTST,
- output quantiles. The median is the point forecast scored here; the 10th and 90th percentiles form the forecast range
  checked in [Forecast ranges](#forecast-ranges-foundation-models).

| | Toto 2.0 | Chronos-2 | TimesFM 2.5 |
|---|---|---|---|
| From | Datadog, May 2026 ([paper](https://arxiv.org/abs/2605.20119)) | Amazon, Oct 2025 ([paper](https://arxiv.org/abs/2510.15821)) | Google, Sep 2025 ([paper](https://arxiv.org/abs/2310.10688), original design) |
| Checkpoint | `Datadog/Toto-2.0-2.5B` | `amazon/chronos-2` | `google/timesfm-2.5-200m-pytorch` |
| Size | 2.5B parameters, 9.8 GB | 120M parameters, 0.48 GB | 200M parameters, 0.93 GB |
| Licence | Apache-2.0 | Apache-2.0 | Apache-2.0 |
| Notes | Built for observability data (server and application metrics). Reported at the top of GIFT-Eval | Led GIFT-Eval on release | Top three on GIFT-Eval and TIME. Compiled with input normalisation, the continuous quantile head and quantile-crossing fix |
| Time for 3,495 forecasts | 33.5 s | 5.5 s | 9.4 s |

TimesFM 3.0 (August 2026) is reported first on GIFT-Eval, TIME and fev-bench. It wasn't used because its weights are
licensed for non-commercial, non-production use only.

### Trained on this data

**PatchTST** (Nie et al., ICLR 2023). One shared transformer forecasts each (host, metric) series independently.
- Input 336 steps (3.5 days), output 96 steps (24 h).
- Patch length 16, stride 8, 42 patches per window.
- 3 encoder layers, d_model 128, 8 heads, dropout 0.2, 921,184 parameters.
- RevIN normalisation per window.
- Trained with MSE, AdamW (lr 1e-3, one-cycle schedule), 5,000 steps of 512 random windows from the train period.
- The checkpoint with the best validation MSE was kept.

**PatchTST + pretraining**: before forecasting training, 3,000 steps of self-supervised masked reconstruction. 40% of each
window is hidden in 8-step blocks and the model fills it in. Then fine-tuned as above.

**Combined**: PatchTST plus a fallback. For each metric, all hosts use whichever of PatchTST, naive or seasonal naive had
the lowest validation MAE. The choice is made before test is touched.

**Prophet**: fitted per series and refitted for every test window on the preceding 2,688 steps (28 days).
- 3,495 fits in 1.2 min.
- Run with a separate script. Its settings (e.g. `changepoint_prior_scale`, seasonality config) were not recorded here.

### Baselines

All held for 24 h:
- **Naive**: the last observed value.
- **Seasonal naive**: the previous day's values repeated.
- **Recent mean**: the average of the 3.5-day input window. This checks whether a model does more than a rolling average.

## Results by metric

Test MAE. **Bold** = best model for that metric.

| Metric | Toto 2.0 | Chronos-2 | TimesFM 2.5 | PatchTST | Prophet | Recent mean | Seasonal naive | Naive |
|---|---|---|---|---|---|---|---|---|
| Avg Queue | **0.302** | 0.306 | 0.305 | 0.344 | 0.369 | 0.358 | 0.417 | 0.434 |
| Avg Wait | **0.204** | 0.206 | 0.208 | 0.236 | 0.252 | 0.237 | 0.319 | 0.314 |
| Avg_CPU | **0.555** | 0.562 | 0.567 | 0.612 | 0.651 | 0.643 | 0.754 | 0.786 |
| BandwPct | **0.452** | 0.469 | 0.467 | 0.491 | 0.552 | 0.557 | 0.575 | 0.553 |
| LoadAvg | **0.244** | 0.246 | 0.254 | 0.287 | 0.355 | 0.336 | 0.351 | 0.400 |
| Req/S | **0.510** | 0.523 | 0.521 | 0.549 | 0.612 | 0.617 | 0.678 | 0.661 |
| Write/S | **0.412** | 0.421 | 0.417 | 0.443 | 0.487 | 0.492 | 0.549 | 0.534 |
| memFreeGB | 0.276 | **0.272** | 0.320 | 0.412 | 0.514 | 0.511 | 0.386 | 0.397 |
| memUsedGB | **0.167** | 0.184 | 0.204 | 0.268 | 0.378 | 0.334 | 0.246 | 0.318 |
| pgSwapOutGB | **0.060** | 0.069 | 0.064 | 0.136 | 0.185 | 0.325 | 0.132 | 0.068 |

MAE reduction of the foundation models vs PatchTST (positive = foundation model better):

| Metric | Toto 2.0 | Chronos-2 | TimesFM 2.5 | Toto vs best baseline* |
|---|---|---|---|---|
| Avg Queue | +12% | +11% | +11% | +16% |
| Avg Wait | +13% | +13% | +12% | +14% |
| Avg_CPU | +9% | +8% | +7% | +14% |
| BandwPct | +8% | +4% | +5% | +18% |
| LoadAvg | +15% | +14% | +12% | +27% |
| Req/S | +7% | +5% | +5% | +17% |
| Write/S | +7% | +5% | +6% | +16% |
| memFreeGB | +33% | +34% | +22% | +28% |
| memUsedGB | +38% | +31% | +24% | +32% |
| pgSwapOutGB | +56% | +50% | +53% | +11% |
| **Overall** | **+15.3%** | **+13.3%** | **+11.5%** | **+26.7%**\*\* |

\* Whichever of naive, seasonal naive and recent mean has the lowest MAE on that metric.
\*\* Overall, the best baseline is recent mean.

MAE reduction among the other models (positive = first model better):

| Metric | PatchTST vs Prophet | PatchTST vs recent mean | Prophet vs recent mean |
|---|---|---|---|
| Avg Queue | +7% | +4% | -3% |
| Avg Wait | +6% | +1% | -6% |
| Avg_CPU | +6% | +5% | -1% |
| BandwPct | +11% | +12% | +1% |
| LoadAvg | +19% | +14% | -6% |
| Req/S | +10% | +11% | +1% |
| Write/S | +9% | +10% | +1% |
| memFreeGB | +20% | +19% | 0% |
| memUsedGB | +29% | +20% | -13% |
| pgSwapOutGB | +26% | +58% | +43% |
| **Overall** | **+13.1%** | **+13.5%** | **+0.5%** |

## Consistency across series

Against seasonal naive:

| | Wins | Loses | Median skill | Worst series |
|---|---|---|---|---|
| **Toto 2.0** | **98.3%** | **1.7%** | **+30.1%** | **-4%** |
| Chronos-2 | 96.9% | 3.1% | +28.7% | -14% |
| TimesFM 2.5 | 95.6% | 4.4% | +28.0% | -26% |
| PatchTST | 81.7% | 18.3% | +15.3% | -60% |
| Combined | - | 5.7% | +18.0% | - |
| Prophet | 57.6% | 42.4% | +4.8% | -383% |

Against recent mean:
- Toto wins on 94.4% of series (median skill +22.2%).
- TimesFM also wins on 94.4% (median +18.9%), Chronos-2 on 92.7% (median +20.6%).
- Prophet wins on only 38.2% (median skill -1.9%).
- The PatchTST run predates this statistic, so it only has the per-metric and overall comparison above.

Best and worst series vs seasonal naive:

| Model | Best 3 | Worst 3 |
|---|---|---|
| Toto 2.0 | `9217.sng\|Avg Wait` +87%, `4595.ldn\|pgSwapOutGB` +80%, `3837.ldn\|pgSwapOutGB` +79% | `4820.hkg\|BandwPct` -4%, `9484.ldn\|BandwPct` -2%, `4820.hkg\|Req/S` -1% |
| Chronos-2 | `9217.sng\|Avg Wait` +86%, `0669.ash\|memUsedGB` +76%, `3837.ldn\|pgSwapOutGB` +73% | `8604.she\|memUsedGB` -14%, `9484.ldn\|BandwPct` -13%, `9484.ldn\|Req/S` -9% |
| TimesFM 2.5 | `9217.sng\|Avg Wait` +85%, `3837.ldn\|pgSwapOutGB` +80%, `4595.ldn\|pgSwapOutGB` +78% | `8604.she\|memUsedGB` -26%, `3937.stm\|memFreeGB` -26%, `4595.ldn\|memFreeGB` -24% |
| PatchTST | `0669.ash\|memUsedGB` +42%, `4097.syd\|memUsedGB` +39%, `2766.tky\|Avg Wait` +32% | `4595.ldn\|memUsedGB` -60%, `8604.she\|pgSwapOutGB` -54%, `9217.sng\|memFreeGB` -48% |
| Prophet | `7615.stm\|pgSwapOutGB` +42%, `3937.stm\|pgSwapOutGB` +35%, `4826.syd\|LoadAvg` +32% | `2138.stm\|memUsedGB` -383%, `9217.sng\|memFreeGB` -337%, `8604.she\|pgSwapOutGB` -335% |

The notebooks plot the best and worst series for the **last** of the 15 test windows only, while the scores above
average all 15. A single plotted day can look worse than the score suggests (e.g. Toto on `9484.ldn|BandwPct`).

## Forecast ranges (foundation models)

The foundation models forecast a range as well as a median. A well-calibrated 10th-90th percentile range contains about
80% of actual values, with about 10% above it and 10% below.

| | Inside 10th-90th | Above 90th | Below 10th | Average width (std) | Quantile loss |
|---|---|---|---|---|---|
| **Target** | 80% | 10% | 10% | - | lower is better |
| Toto 2.0 | **81.9%** | **10.0%** | 8.1% | 0.89 | **0.108** |
| Chronos-2 | 71.6% | 11.9% | 16.5% | 0.85 | 0.110 |
| TimesFM 2.5 | 83.9% | 9.5% | 6.6% | 0.87 | 0.115 |

Quantile loss is the pinball loss averaged over the 10th, 50th and 90th percentiles.

By metric:

| Metric | Toto inside | Chronos inside | TimesFM inside | Toto above 90th | Chronos above 90th | TimesFM above 90th |
|---|---|---|---|---|---|---|
| Avg Queue | 81.4% | 62.7% | 86.4% | 11.3% | 11.4% | 8.7% |
| Avg Wait | 79.2% | 69.1% | 83.2% | 10.8% | 13.8% | 9.2% |
| Avg_CPU | 78.9% | 74.3% | 80.8% | 10.7% | 11.3% | 12.6% |
| BandwPct | 78.5% | 63.2% | 81.3% | 12.9% | 16.3% | 9.7% |
| LoadAvg | 79.3% | 76.9% | 82.2% | 10.0% | 10.7% | 10.0% |
| Req/S | 78.7% | 63.8% | 81.1% | 12.2% | 12.9% | 11.2% |
| Write/S | 77.9% | 54.9% | 80.7% | 12.3% | 13.1% | 10.5% |
| memFreeGB | 90.7% | 90.0% | 88.0% | 4.3% | 5.9% | 5.2% |
| memUsedGB | 91.5% | 86.1% | 90.9% | 4.5% | 10.7% | 4.6% |
| pgSwapOutGB | 84.5% | 77.5% | 84.4% | 10.5% | 12.4% | 14.4% |

- **Toto 2.0** is almost exactly calibrated: 81.9% inside, 10.0% above. On the bursty metrics (`BandwPct`, `Req/S`,
  `Write/S`) actuals exceed its 90th percentile 12-13% of the time. On memory its ranges are too wide (91% inside).
- **TimesFM 2.5** is slightly too wide (83.9% inside), i.e. a little cautious. It is best on the bursty metrics' upper
  edge (`BandwPct` 9.7% above).
- **Chronos-2's ranges are too narrow, mostly at the bottom.** Actuals fall below its 10th percentile 16.5% of the time
  overall, and 32% on `Write/S`, 26% on `Avg Queue` and 23% on `Req/S`. It underestimates how often on/off metrics drop
  to near zero. Its upper edge is closer to target (11.9% above), so this matters less for alerts on high values.

## Findings

1. **All three foundation models beat every other model, zero-shot.** Toto 2.0, Chronos-2 and TimesFM 2.5 cut MAE by
   15.3%, 13.3% and 11.5% vs PatchTST, and each beats PatchTST on all 10 metrics. Three models from three companies, with
   different architectures and training data, landing 11-15% ahead makes the gain very unlikely to be a fluke.
2. **Toto 2.0 is the most accurate**: best on 9 of 10 metrics, 26.4% better than Prophet. Chronos-2 is best on
   `memFreeGB` (0.272 vs Toto's 0.276).
3. **Chronos-2 is the best accuracy for the cost.** It is 2.3% behind Toto in MAE with 1/20 of the parameters (120M vs
   2.5B) and 6x faster (5.5 s vs 33.5 s for all forecasts). Its forecast ranges need correcting before use (finding 6).
4. **The foundation models are the first to beat the baselines on memory and swap.** Those step-like metrics hold a value
   for hours then jump, and "repeat the last value" or "repeat yesterday" beat PatchTST and Prophet there.
   - All three beat them on `memFreeGB` and `memUsedGB`.
   - On `pgSwapOutGB`, Toto (0.060) and TimesFM (0.064) beat naive (0.068), and Chronos-2 ties it (0.069).
5. **The foundation models are also far more consistent.** Worst series vs seasonal naive: Toto -4%, Chronos-2 -14%,
   TimesFM -26%, against -60% for PatchTST and -383% for Prophet. This makes a fallback like "combined" unnecessary.
6. **Toto's and TimesFM's forecast ranges are usable for alerting; Chronos-2's need recalibrating.** About 10% of
   actuals exceed Toto's and TimesFM's 90th percentile, as intended, so a threshold alert on that line would fire about
   as often as designed. Chronos-2's ranges hold only 72% of actuals, mostly because its lower edge is too high.
   PatchTST only produces one line.
7. **PatchTST is the best trained model**: behind the three foundation models on every metric, better than Prophet on
   all 10.
8. **Prophet is effectively a rolling mean here.** It beats recent mean by 0.5% overall and is worse on 5 of 10 metrics.
   Its trend + smooth seasonality model does not fit spiky, on-off telemetry, so it settles near the average.
9. **Prophet's failures are much larger**: -383% worst series vs PatchTST's -60%, all on memory and swap. Prophet
   projects its trend line forward, so after a step change it can drift the wrong way for the whole 24 hours.
10. **PatchTST does more than average, but not everywhere.** It gains 10-14% over recent mean on bandwidth, load and
    request metrics, and 19-58% on memory and swap, where it follows level shifts that a 3.5-day mean lags behind. On
    `Avg Wait` (+1%), `Avg Queue` (+4%) and `Avg_CPU` (+5%) it is close to a rolling average.
11. **The fallback mainly reduces bad forecasts rather than improving the average.** It picked PatchTST for the 7 load
    metrics, seasonal naive for `memFreeGB` and naive for `memUsedGB` / `pgSwapOutGB`.
    - MAE moved only from 0.384 to 0.381, but series losing to seasonal naive fell from 18.3% to 5.7%.
    - Its `memUsedGB` choice (naive) was the worst of the three on test, because memory behaved differently in
      validation and test.
12. **Choosing the fallback per metric beat choosing per series.** Per series, each choice rested on 15 validation
    windows and 102 series fell back to naive, which hurt 6 of the 7 load metrics. Per metric pools about 24 hosts x 15
    windows per choice.
13. **PatchTST pretraining is inconclusive.** See below.

## PatchTST: self-supervised pretraining

Same notebook, `PRETRAIN = True` vs `False`, one seed each.

| | With pretraining | Without | Difference |
|---|---|---|---|
| Test MAE | 0.3802 | 0.3839 | -0.0037 |
| Test MSE | 0.7661 | 0.7615 | +0.0046 |
| Win rate vs seasonal naive* | 85.4% | 80.3% | +5.1 pts |
| Median skill vs seasonal naive* | +17.1% | +15.0% | +2.1 pts |
| `pgSwapOutGB` MAE | 0.102 | 0.136 | -0.034 |
| `memUsedGB` MAE | 0.277 | 0.268 | +0.009 |
| Best validation MSE (step) | 0.7100 (4750) | 0.7119 (3250) | |

\* Old win-rate definition, which counted the 4 flat-in-test series as losses. It is used here so both runs are comparable.

Almost all of the gain is on `pgSwapOutGB`; every other metric moved by less than 0.01.

The reconstruction loss fell from 0.86 to 0.83 by step 1,000 and then hovered between 0.82 and 0.85. On this scale 1.0 =
predicting the window mean, so the model learned little from the masked task on this data.

The MAE difference is small enough that changing the random seed alone could explain it. Seed variation hasn't been
measured yet; claiming a benefit needs about 3 seeds per setting.

## PatchTST: training behaviour

- Validation MSE fell from 0.761 to 0.713 over 5,000 steps (no pretraining). Most of the gain came by step 2,500, and
  the last 2,000 steps changed it by about 0.002. More steps would add little.
- Test MSE (0.762) is close to best validation MSE (0.712), so there is no sign of overfitting.

## Limitations

- **The foundation models forecast the median, PatchTST the mean, which favours the foundation models on MAE.** The
  median minimises MAE and the mean minimises MSE. On spiky data they differ.
  - All three foundation models have higher MSE (0.81-0.82) than PatchTST (0.762), which confirms the effect is general
    rather than specific to one model.
  - Part of their MAE lead may come from this. The fair check is to retrain PatchTST with an MAE (L1) loss, so every
    model forecasts a median.
  - That seems unlikely to close an 11-15% gap, especially the 22-56% gaps on memory and swap, but it hasn't been run.
- **Toto is large.** 2.5B parameters and 9.8 GB of weights. Serving it needs a GPU with 24 GB+ of memory. Its 1B and
  313m versions haven't been tested yet. Chronos-2 (0.48 GB) and TimesFM (0.93 GB) are small enough for modest GPUs.
- **Point forecasts are smooth, so they don't forecast spikes.** When spike timing can't be predicted (e.g. `BandwPct`
  flipping between 0 and 15 every 15 minutes), the MAE- or MSE-optimal forecast is a flat line near the typical level.
  Regular spikes (e.g. `LoadAvg` at about 03:00 and 15:00 daily) do appear in the forecast.
  - This applies to PatchTST and to the foundation models' medians alike.
  - The foundation models' 90th percentile gives a usable spike bound (see
    [Forecast ranges](#forecast-ranges-foundation-models)).
- **MSE exaggerates the gap to naive baselines.** Seasonal naive copies spikes, and when they land in the wrong slot it
  pays twice: for the false spike and for the missed one. PatchTST's MSE lead (-45% vs seasonal naive) is much larger
  than its MAE lead (-14%). Quote MAE.
- **Short test period**: 15 days, 15 windows per series. The direction is reliable; exact percentages could move a few
  points on another period.
- **Seeds.** The foundation models' zero-shot forecasts involve no training, so there is no seed to vary. PatchTST had
  one seed per configuration, so its seed-to-seed variation is unmeasured.
  - The pretraining on/off difference (0.004 MAE) gives a rough sense of how much small changes move PatchTST's results.
  - That is far below the gaps to the foundation models (0.044-0.059) and to Prophet (0.058), but the same size as the
    pretraining effect itself.
- **Prophet settings not recorded.** A stiffer trend (lower `changepoint_prior_scale`) would likely reduce its
  memory and swap blow-ups. It is unlikely to close a 13% gap, since Prophet is already level with a rolling mean.
- **Different history lengths**: the foundation models and Prophet saw 28 days per forecast, PatchTST 3.5 days.
  PatchTST's advantage over Prophet comes from learning across all 233 series, which is part of the method.
- **Foundation models' training data.** `3monts.csv` is a private export, so it should not be in any of the three
  models' pretraining data. Their pretraining corpora do include a lot of other operational data (especially Toto's,
  from Datadog), which is part of why they do well here.

## Next steps

1. **Rerun Toto at `SIZE = "313m"` and `"1B"`.** If 313m (1.25 GB) lands near 0.325, it beats Chronos-2 on the
   cost/accuracy trade-off too.
2. **Ensemble the three foundation models.** Averaging different models' forecasts often beats the best single one; the
   top GIFT-Eval entry for Toto 2.0 is itself an ensemble. Needs each notebook to save its forecasts, plus a short
   notebook to average and score them.
3. **Retrain PatchTST with MAE loss** (`l1_loss`), so the comparison is median vs median.
4. **Recalibrate Chronos-2's ranges** (e.g. widen its lower tail using validation-period errors), if it's chosen for cost.
5. **Fine-tune the chosen foundation model** on the training period, if the zero-shot result needs to go further.
6. **3 seeds per PatchTST pretraining setting**, if the report needs to claim pretraining helps.
7. **Tuned Prophet** (lower `changepoint_prior_scale`), if the comparison needs to be bulletproof.

## Reproducing

**PatchTST**
1. Upload `patchtst.ipynb` and `3monts.csv` to a GPU runtime (Colab or Kaggle).
2. Run all. Set `PRETRAIN = True` in section 4b for the pretrained variant.
3. The final cell prints the JSON summary these tables were built from. It also saves `patchtst.pt` (weights, scaling
   constants and per-metric fallback).

**Foundation models** (`toto2.ipynb`, `chronos2.ipynb`, `timesfm.ipynb`)
1. Upload the notebook and `3monts.csv` to a GPU runtime. Chronos-2 and TimesFM run on any modern GPU. Toto 2.5B needs
   24 GB+ of GPU memory (e.g. RTX 4090/5090, A100); on a 16 GB GPU, set `SIZE = "1B"` or `"313m"`.
2. Run all. If the install cell asks you to restart the runtime, restart and run all again. The first run downloads the
   weights: 9.8 GB for Toto 2.5B, 0.48 GB for Chronos-2, 0.93 GB for TimesFM.
3. The final cell prints the JSON summary.
