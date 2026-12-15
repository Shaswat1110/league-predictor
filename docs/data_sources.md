# Data source probe — 2026-12-15

Measured by direct download into `data/raw/probe/` (reachability and content only; **licence/terms NOT yet verified** — see "Open").

| Source | League / season | Result | Freshness |
|---|---|---|---|
| football-data.co.uk `mmz4281/2627/E0.csv` | PL 2026-27 | 200 OK, 150 matches played | latest 14/12/2026 (current) |
| football-data.co.uk `mmz4281/2526/E0.csv` | PL 2025-26 | 380/380, 132 columns incl. shots, B365/Pinnacle closing odds | complete, last 24/05/2026 |
| football-data.co.uk `new/USA.csv` | MLS 2012–2026 | 6,353 rows, goals + Pinnacle closing odds | latest 13/12/2026 |
| football-data.co.uk `new/SAU.csv`, `new/IND.csv` | Saudi / ISL | HTTP 302 (redirect, not data) — **not covered** | — |
| openfootball `2026-27/en.1.json` | PL 2026-27 | 380 fixtures, only 50 with scores | **stale: last result 2026-09-20** (not usable for live results) |
| openfootball `2025-26/{en.1,es.1,it.1,de.1}.json` | PL, La Liga, Serie A, Bundesliga | 200 OK; PL 380/380 played | complete |

## Findings
- PL 2025-26 is finished; the **current** season is 2026-27 (about 150 of 380 played). Forecasts must use it as the live season.
- openfootball is good for historical fixtures but lags live results by months → use football-data.co.uk for current results, openfootball only as history/fixture-list fallback (fixtures list for remaining games is needed — football-data.co.uk CSV holds only played matches, so the remaining schedule comes from openfootball and must be checked against it).
- Saudi Pro League and ISL have no free CSV from football-data.co.uk; need another source (FBref/openfootball/other) — still to test, and enabling them stays gated.

## Open (unverified)
- football-data.co.uk terms of use for automated collection/model fitting/public dashboard.
- openfootball licence (stated public domain; confirm in repo LICENSE).
- Whether remaining-fixture dates in openfootball are accurate/rescheduled correctly.
- FBref/Understat field availability and terms; Saudi/ISL sources.
