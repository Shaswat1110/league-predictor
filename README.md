# League Predictor

Season forecasts for seven leagues: Premier League, La Liga, Serie A, Bundesliga, Saudi Pro League,
Indian Super League and MLS. The forecasts cover title, top-four and relegation odds, projected
points with 80% ranges, finishing-position probabilities and match odds. They come from a
backtested Poisson/Elo match model and 20,000 simulated seasons.

## Run it

```powershell
pip install pandas numpy scipy pytest
python -m pipeline.backtest.league_backtest --retune     # tune on validation seasons, score held-out season (all leagues)
python -m pipeline.backtest.season_backtest_all          # choose rating uncertainty from interval coverage
python -m scripts.refresh_all                            # ingest -> fit -> simulate -> check -> app/data/*.json
python -m pytest -q tests
python -m http.server 8765 --bind 127.0.0.1 --directory app   # then open http://127.0.0.1:8765
```

You only need `refresh_all` after new results; re-tune every few months or after a season ends.

## Layout

| Path | What it does |
|---|---|
| `pipeline/leagues.py` | League registry: source, rules, validation/test seasons, verified-vs-unverified notes |
| `pipeline/ingest/` | football-data.co.uk (PL, La Liga, Serie A, Bundesliga), ESPN scoreboard (Saudi, ISL, MLS), openfootball fixture dates |
| `pipeline/models/match_models.py` | Frequency, Elo, Poisson / Dixon–Coles (time decay, shrinkage, promoted-club prior, shots-on-target blend) |
| `pipeline/models/rates.py` | Poisson rates adjusted so the simulator reproduces the validated Poisson/Elo blend |
| `pipeline/simulate/season_sim.py` | Monte Carlo season simulator: each fixture once per simulated season, rules per league |
| `pipeline/backtest/` | Walk-forward match backtest, season-checkpoint backtest |
| `pipeline/forecast.py`, `scripts/refresh_all.py` | Build, check (football-forecast-checks), publish; the last verified file is kept if a refresh fails |
| `app/` | Static dashboard (reads `app/data/*.json`) |
| `docs/` | Data-source probe, backtest notes |

## Accuracy

See `docs/accuracy.md` for every league's held-out results and `docs/scorer_accuracy.md` for the top-scorer projection. Passing the arithmetic checks
(probability sums, reproducibility, no look-ahead) does not by itself show the forecasts are
accurate. The accuracy evidence is the held-out log loss, the calibration and the interval
coverage, and only a few seasons are available.

## Data and terms

Results come from football-data.co.uk and the undocumented ESPN public scoreboard endpoint.
Fixture dates for the four European leagues come from openfootball. **The terms of use for
automated collection and public display have not been verified for any source.** Check them
before publishing the dashboard. Raw data stays in `data/raw/`, and only the derived forecasts go
into `app/data/`.

## Injury data (optional, personal use only)

Premier League: current injured, suspended, ineligible and doubtful players come from the official
Fantasy Premier League game data (free, no key). The Premier League's terms allow private, personal
use only, so keep the dashboard on your own computer.

Other leagues: reports come from API-Football. Its free plan covers only past seasons (2022-2024), so
current reports need a paid plan; Saudi Pro League and ISL have no injury coverage there. Details:
API-Football's free plan (100 requests a day; a refresh uses
at most 14). Its terms grant no licence to publish the data, so keep the dashboard on your own
computer while this is enabled.

1. Create a free account at api-football.com and copy your API key from its dashboard.
2. Save it as a Windows user environment variable (replace the placeholder):
   `[Environment]::SetEnvironmentVariable("APIFOOTBALL_KEY", "<your key>", "User")`
   or put it alone in `data/secrets/apifootball.key`. Never put it under `app/`.
3. Run `python -m scripts.refresh_all`. Each league's Injuries tab then lists the players reported
   out or doubtful. If the free plan does not cover a league or season, that tab says why.

The reports are shown for reference: they carry no return dates and no history exists to test an
adjustment, so the match model and the scorer projection do not use them.

## Running in the cloud (no PC needed)

`.github/workflows/update.yml` runs on GitHub at 09:00 and 21:00 India time (or on demand from the
Actions tab). Each run tests the code, refreshes every league, saves the new forecasts in this private
repository and deploys `app/` to Cloudflare Pages. A login (Cloudflare Access) keeps the dashboard
private, which the personal-use terms of the injury sources require.

One-time setup:
1. GitHub: create an empty **private** repository and push this project to it.
2. Cloudflare: note your Account ID; create an API token with the permission
   *Account > Cloudflare Pages > Edit*.
3. GitHub repository > Settings > Secrets and variables > Actions > Secrets: add
   `CLOUDFLARE_API_TOKEN` and `CLOUDFLARE_ACCOUNT_ID` (and `APIFOOTBALL_KEY` if you have one).
4. Run the workflow once (Actions > Update forecasts > Run workflow). It creates the Pages project
   `league-predictor` but does not deploy yet.
5. Cloudflare Zero Trust > Access > Applications > Add a self-hosted application for
   `league-predictor.pages.dev` and `*.league-predictor.pages.dev`, with a policy that allows only
   your email address.
6. GitHub > Settings > Secrets and variables > Actions > Variables: add `ACCESS_READY` = `true`,
   then run the workflow again. The dashboard is then at https://league-predictor.pages.dev, behind
   the login.
