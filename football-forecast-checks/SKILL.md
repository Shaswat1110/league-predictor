---
name: football-forecast-checks
description: Audit football league forecasts for stale fixtures, future data leakage, invalid probabilities and rule errors. Use when building, backtesting or refreshing a football predictor.
---

# Football forecast checks

Start with the league, season, forecast cutoff and predictions under review. Distinguish an audit of existing work from an implementation request. Report missing evidence as unverified. Use local copies of authorised data. The bundled checker reads a file and makes no network calls.

## Verify what was knowable

- Reconcile team IDs, played matches, points and deductions with a dated standings reference. Flag duplicate fixture IDs, unresolved past kickoffs and postponed games separately. Check the source's latest completed match as well as the time the file was fetched.
- At each historical cutoff use only inputs then available, including xG, ratings, transfers and lineups. For a regression test, change a later score and rerun the full pipeline with the same seed. Earlier features, fitted parameters and forecasts must stay unchanged. If snapshots are missing, document which fields were reconstructed.
- When a feed is incomplete, preserve the last verified output and show its age. A missing statistic is unknown, not zero.

## Verify the model and simulator

- Fit integer goal counts. Compare draw-aware Elo, independent Poisson and Dixon–Coles on identical fixtures in chronological folds. Confirm the low-score adjustment yields nonnegative cells and that the score grid accounts for its tails. Keep model selection and calibration separate from the final held-out season.
- Check match log loss, Brier score and reliability by league and horizon. Label closing prices observed after a forecast. Remove market margin before scoring. Never use later market prices as past inputs.
- Verify each remaining fixture runs once per simulated season. Test equal-points tie-breaks, postponed games, point deductions and a completed season. Parameterise rules by competition and season. A regular-season leader and a playoff champion can be different clubs.
- Check interval coverage and width across historical checkpoints. Report distinct seasons. Repeated checkpoints in a single race are dependent. Check player totals against team scores, including own goals, assist rules and tied awards when player projections exist.

## Check exported JSON

From the skill directory run the following on an unrounded single-table forecast, substituting the actual file path.

```sh
python scripts/check_forecast.py /path/to/forecast.json --premier-league
```

Use the flag only for a 20-team Premier League format with three relegations. Omit it for generic single-table checks. For a conference format check each complete table separately, then test playoff and award rules in the project. Map existing exports to the [input format](references/format.md) in a temporary file when needed. Keep the production interface intact. If Python or the required data is unavailable, state which checks could only be reviewed manually.

## Report the evidence

Give each finding a status of **passed**, **failed** or **unverified**, the affected file or test and the observed result. Distinguish arithmetic consistency from forecasting accuracy. Include the cutoff, sample size and baseline comparison when available. Recommend the smallest fix for each failure. Rerun affected tests after authorised changes. A passing JSON check alone cannot establish source freshness, correct rules, freedom from leakage or calibration.
