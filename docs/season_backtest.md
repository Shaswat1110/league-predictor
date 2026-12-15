# Season-forecast checkpoint backtest (PL, 2022-23..2025-26)

Method: `pipeline/backtest/season_backtest.py`. Fit before each checkpoint (0/95/190/285 matches played), simulate the
real remaining pairs (3-4k sims), compare with the actual final table. 4 seasons only; checkpoints within a season are
dependent. Values are 80% interval coverage (target 0.80) on validation seasons 2022-25 / test 2025-26.

| strength_sd (rating noise) | coverage val | coverage test | mean width (val) |
|---|---|---|---|
| 0 (no uncertainty) | 0.64 | 0.73 | 14.7 |
| 0.12 | 0.71 | 0.83 | 17.2 |
| **0.20 (chosen on val)** | 0.79 | 0.88 | 20.5 |
| 0.25 | 0.83 | 0.93 | 23.0 |

Dixon-Coles and independent Poisson simulators are indistinguishable on points error and Brier scores
(MAE ~6.8 pts, title Brier ~0.018, top-4 ~0.069, relegation ~0.063 averaged over checkpoints).
Preseason (0 played) coverage stays below target even with noise (promoted teams start league-average).
Noise barely changes Brier scores for title/top-4/relegation; it mainly widens the points intervals.
