# Top-scorer projection: held-out accuracy

Generated from `data/outputs/<league>_scorer_backtest.json` (`python -m pipeline.backtest.scorer_backtest`).
Goals dated before each checkpoint (25/50/75% of the season) only; prior strength *b* tuned on the validation seasons, scored once on the test season.
Baseline = "current pace continues" (goals per club match so far × club matches left).

| League | Test season | b | Final-goal error, top 20 (model / pace) | 80% range held real tally (model / pace) | Log score per player (model / pace) | Top-scorer log loss (model / pace) |
|---|---|---|---|---|---|---|
| pl | 2526 | 16 | 2.06 / 3.86 | 82% / 65% | -2.413 / -3.103 | 0.12 / 0.02 |
| laliga | 2526 | 16 | 2.76 / 4.26 | 77% / 50% | -2.465 / -3.362 | 0.17 / 0.02 |
| seriea | 2526 | 32 | 2.10 / 3.48 | 80% / 60% | -2.317 / -3.140 | 1.53 / 1.91 |
| bundesliga | 2526 | 32 | 2.59 / 3.75 | 83% / 60% | -2.378 / -2.964 | 0.07 / 0.00 |
| saudi | 2526 | 8 | 3.00 / 4.26 | 83% / 60% | -2.493 / -3.104 | 1.99 / 3.50 |
| isl | 2025 | 4 | 1.74 / 2.13 | 88% / 72% | -1.596 / -1.950 | 1.03 / 0.75 |
| mls | 2026 | 16 | 2.64 / 4.76 | 82% / 57% | -2.903 / -3.828 | 1.80 / 1.85 |

Higher log score is better; lower error and log loss are better.

Limits: one test season per league, and its three checkpoints are not independent, so top-scorer (Golden Boot) odds are not yet shown to beat pace; tally projections and ranges clearly do.
No injuries, suspensions, minutes or transfers: the free source publishes none. Assists are not projected (goal events name only the scorer).
Data: ESPN public scoreboard goal events and team-roster season totals; terms of use UNVERIFIED.
