"""League registry: data source, rules, evaluation seasons.

`verified` lists what has actually been checked; anything else is flagged UNVERIFIED in outputs.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from pipeline.simulate.season_sim import Rules


@dataclass(frozen=True)
class League:
    id: str
    name: str
    country: str
    source: str                # "fd" (football-data.co.uk) or "espn"
    code: str                  # fd division or ESPN slug
    rules: Rules
    val_seasons: tuple
    test_seasons: tuple
    hist_years: float = 7
    first_year: int = 2014     # fd: first season start year
    espn_start: str = "2021-01"
    n_teams: int | None = None
    notes: tuple = ()
    events: dict = field(default_factory=dict)  # which headline events are shown: title/top/rel labels


LEAGUES = {
    "pl": League("pl", "Premier League", "England", "fd", "E0", Rules("Premier League", top_n=4, relegated_n=3),
                 ("2223", "2324", "2425"), ("2526",), n_teams=20,
                 notes=("Top-four = Champions League places (European qualification beyond top four not modelled).",)),
    "laliga": League("laliga", "La Liga", "Spain", "fd", "SP1", Rules("La Liga", top_n=4, relegated_n=3),
                     ("2223", "2324", "2425"), ("2526",), n_teams=20,
                     notes=("Official tie-break is head-to-head first; approximated here by goal difference (UNVERIFIED impact).",)),
    "seriea": League("seriea", "Serie A", "Italy", "fd", "I1", Rules("Serie A", top_n=4, relegated_n=3),
                     ("2223", "2324", "2425"), ("2526",), n_teams=20,
                     notes=("Head-to-head tie-break approximated by goal difference.",)),
    "bundesliga": League("bundesliga", "Bundesliga", "Germany", "fd", "D1", Rules("Bundesliga", top_n=4, relegated_n=2),
                         ("2223", "2324", "2425"), ("2526",), n_teams=18,
                         notes=("Relegation = bottom two only; 16th-place relegation play-off not modelled.",)),
    "saudi": League("saudi", "Saudi Pro League", "Saudi Arabia", "espn", "ksa.1", Rules("Saudi Pro League", top_n=0, relegated_n=3),
                    ("2324", "2425"), ("2526",), hist_years=5, espn_start="2022-07", n_teams=18,
                    notes=("Data from ESPN public endpoint: terms UNVERIFIED, no shots/xG.",
                           "Relegation places (3) UNVERIFIED for 2026-27; continental-qualification places not modelled.")),
    "isl": League("isl", "Indian Super League", "India", "espn", "ind.1", Rules("Indian Super League", top_n=0, relegated_n=0),
                  ("2023", "2024"), ("2025",), hist_years=5, espn_start="2022-09", n_teams=13,
                  notes=("Data from ESPN public endpoint: terms UNVERIFIED, no shots/xG.",
                         "Only league-phase table (winner of the table) is forecast: playoff format for 2026-27 not verified, so playoff odds are disabled.")),
    "mls": League("mls", "Major League Soccer", "USA/Canada", "espn", "usa.1", Rules("MLS", top_n=0, relegated_n=0),
                  ("2024", "2025"), ("2026",), hist_years=5, espn_start="2021-01", n_teams=30,
                  notes=("Data from ESPN public endpoint: terms UNVERIFIED, no shots/xG.",
                         "2027 Sprint Season (14 matches per club): only the regular-season table (Supporters' Shield race) is forecast; conference tables, playoffs and MLS Cup are not modelled.",
                         "Preseason forecast: no 2027 results exist yet.")),
}
