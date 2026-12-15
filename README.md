# League Predictor

Probabilistic season forecasts for seven football leagues, updated automatically twice a day.

**Premier League · La Liga · Serie A · Bundesliga · Saudi Pro League · Indian Super League · MLS**

### [Open the dashboard → league-predictor.pages.dev](https://league-predictor.pages.dev)

Anyone can open it: enter your email address and type the one-time code Cloudflare emails you.
No password needed; you stay signed in for 24 hours.
To run it on your own computer instead, see [Quick start](#quick-start).

For every league the dashboard shows who is likely to win the title, finish in the top four or go
down, each club's projected points with an 80% range, the chance of every finishing position, odds
for the upcoming matches, the top-scorer race, and player stat leaders (on a local copy, also
current injuries). Every number comes from a match model tested on seasons it never saw, and 20,000 simulated
seasons.

---

## Contents

- [What it shows](#what-it-shows)
- [How it works](#how-it-works)
- [How accurate is it?](#how-accurate-is-it)
- [Quick start](#quick-start)
- [Automatic updates in the cloud](#automatic-updates-in-the-cloud)
- [Project structure](#project-structure)
- [Data sources and terms](#data-sources-and-terms)
- [Limitations](#limitations)

---

## What it shows

| Section | Contents |
|---|---|
| Summary tiles | Title favourite, club most at risk of relegation, matches played and remaining |
| Title odds | Every club's chance of winning the league |
| Next fixtures | Home win / draw / away win probabilities for the next matches |
| Projected table | Current points, expected final points with 80% range, title / top-four / relegation chances; sortable |
| Finishing positions | Heatmap of each club's probability of finishing in every position |
| Players | Top-scorer race with projected goals and top-scorer chance, eight stat leaderboards, injuries (local copy only) |
| How accurate is it? | Held-out results against simple baselines and bookmaker odds, plus a calibration chart |

The dashboard has Light, Dark and Night themes, works on phones, and picks up new forecasts by itself
while it is open.

## How it works

```
results & fixtures ──► match model ──► 20,000 simulated seasons ──► checks ──► dashboard
 (football-data,        Poisson goals     every remaining fixture      probability     app/data/*.json
  ESPN, openfootball)   + Elo ratings     played once per season       sums, schema
```

1. **Data.** Results, shots on target and fixtures are downloaded and cached. Recent months are
   re-downloaded on every update so late results and rescheduled matches are picked up.
2. **Match model.** A Poisson goal model (time-weighted, with shrinkage, a prior for promoted clubs
   and, where available, shots on target) is blended with Elo ratings. The blend weight and all
   settings are tuned per league on earlier seasons only.
3. **Season simulation.** Each remaining fixture is played once in each of 20,000 simulated seasons,
   using the same goal rates as the displayed match odds. Team strength varies a little between
   simulations, by an amount chosen so that 80% ranges contain the real outcome about 80% of the
   time. Tie-breaks: points, goal difference, goals scored.
4. **Players.** Each scorer's goals per club match is pulled towards the pooled rate of all scorers
   (by an amount tuned on past seasons) and simulated over the club's remaining fixtures.
5. **Checks.** A forecast is published only if it passes structural and arithmetic checks (for
   example, title chances sum to 100%). If a refresh fails, the last verified forecast stays up with
   an "out of date" warning.

## How accurate is it?

Each model was tuned on earlier seasons and then scored once on the 2025-26 season (ISL 2025,
MLS 2026), predicting every match without seeing later results. Log loss: lower is better.

| League | This model | Home/draw/away frequency | Bookmaker closing odds* |
|---|---|---|---|
| Premier League | 1.019 | 1.085 | 0.988 |
| La Liga | 0.977 | 1.050 | 0.948 |
| Serie A | 0.999 | 1.086 | 0.991 |
| Bundesliga | 0.975 | 1.071 | 0.921 |
| Saudi Pro League | 0.894 | 1.066 | – |
| Indian Super League | 1.040 | 1.116 | – |
| MLS | 1.048 | 1.064 | – |

\*Closing odds are set just before kick-off, so they are a hindsight benchmark.

- The model is clearly better than the simple baseline in six leagues (MLS: better, but within the
  margin of error).
- Bookmaker odds score better in all four leagues where they exist; the gap is clear in Serie A and
  the Bundesliga and within the margin of error in the Premier League and La Liga.
- The 80% points ranges contained the real final total for 78–90% of clubs in the held-out seasons.
- Top-scorer projections: final-goal error for the top 20 scorers was 1.7–3.0 goals, against
  2.1–4.8 for "current pace continues", and the 80% ranges held the real tally 77–88% of the time.
  Top-scorer *award* odds are not yet shown to beat the pace baseline.

Full tables: [`docs/accuracy.md`](docs/accuracy.md) and [`docs/scorer_accuracy.md`](docs/scorer_accuracy.md).
Only a few seasons are available per league, so treat these figures as indicative.

## Quick start

Requires Python 3.11+.

```powershell
pip install -r requirements.txt
python -m scripts.refresh_all                                  # download, fit, simulate, check, publish
python -m http.server 8765 --bind 127.0.0.1 --directory app    # open http://127.0.0.1:8765
```

Other commands:

```powershell
python -m pytest -q tests                                      # test suite
python -m scripts.refresh_all pl laliga --sims 5000            # selected leagues, fewer simulations
python -m pipeline.backtest.league_backtest --retune           # re-tune match models (once a season)
python -m pipeline.backtest.season_backtest_all                # re-check season ranges
python -m pipeline.backtest.scorer_backtest                    # re-tune top-scorer projection
python -m scripts.accuracy_report                              # rebuild docs/accuracy.md
```

Re-tune each summer, once a season has finished.

## Automatic updates in the cloud

[`.github/workflows/update.yml`](.github/workflows/update.yml) runs at **09:00 and 21:00 India time**
(or on demand from the Actions tab). Each run tests the code, refreshes every league, stores the new
forecasts in this repository and deploys the dashboard to Cloudflare Pages, where Cloudflare Access asks each
visitor to sign in with an email code. Cloud builds set `LP_SHARED_SITE=1`, which leaves the
personal-use-only injury data out of the shared site entirely.

Setup, once:

1. Push this project to a **private** GitHub repository.
2. In Cloudflare, create an API token with *Account › Cloudflare Pages › Edit* and note your account ID.
3. Add the repository secrets `CLOUDFLARE_API_TOKEN` and `CLOUDFLARE_ACCOUNT_ID`
   (optionally `APIFOOTBALL_KEY`).
4. Run the workflow once; it creates the Pages project `league-predictor`.
5. In Cloudflare Zero Trust, add a self-hosted Access application for `league-predictor.pages.dev`
   (a policy allowing everyone, signed in by one-time email code), and turn on *Restrict previews* in the Pages project settings.
6. Add the repository variable `ACCESS_READY` = `true` and run the workflow again.

Deployment stays off until step 6, so the site is never public, not even briefly.

## Project structure

| Path | Purpose |
|---|---|
| `pipeline/leagues.py` | League registry: data source, rules, evaluation seasons, notes |
| `pipeline/ingest/` | Results, fixtures, player statistics and injury feeds |
| `pipeline/models/` | Frequency, Elo and Poisson models; blended goal rates |
| `pipeline/simulate/season_sim.py` | Monte Carlo season simulator |
| `pipeline/players/` | Stat leaderboards and the top-scorer projection |
| `pipeline/backtest/` | Match, season and top-scorer backtests |
| `pipeline/forecast.py` | Builds one league's forecast file |
| `scripts/refresh_all.py` | Refreshes, checks and publishes every league |
| `scripts/update.ps1` | Local scheduled update with a log (Windows) |
| `football-forecast-checks/` | Forecast file checker |
| `app/` | Static dashboard (HTML, CSS, JavaScript) and published forecasts in `app/data/` |
| `data/outputs/` | Tuned settings and backtest results |
| `docs/` | Accuracy reports and data-source notes |
| `tests/` | Test suite |

## Data sources and terms

| Data | Source | Leagues |
|---|---|---|
| Results, shots on target, closing odds | football-data.co.uk | Premier League, La Liga, Serie A, Bundesliga |
| Results, fixtures, goal events | ESPN public scoreboard (undocumented) | All seven |
| Fixture dates | openfootball | Premier League, La Liga, Serie A, Bundesliga |
| Player season statistics | ESPN public team pages (undocumented) | All seven |
| Injuries and suspensions | Fantasy Premier League game data | Premier League |
| Injuries (optional, key needed) | API-Football | Free plan covers past seasons only |

**Personal use only for injuries.** The Fantasy Premier League and API-Football terms allow private,
personal use, so injury reports appear only when you run the dashboard on your own computer; the
shared site never includes them. The terms of ESPN and football-data.co.uk have not been verified
for public display. Raw downloads stay in
`data/raw/` and are never published.

## Limitations

- Injuries, suspensions, transfers and minutes played are not part of the model; injury reports (local
  copy only) are shown for reference only.
- La Liga and Serie A break ties on head-to-head results; the simulator uses goal difference.
- Playoffs, relegation play-offs, the ISL playoff format and MLS conferences and MLS Cup are not
  modelled; only the league table is forecast.
- Before a European season's first matches, the four European leagues show the previous season's
  final table rather than a preseason forecast.
- Forecasts are probabilities, not certainties.
