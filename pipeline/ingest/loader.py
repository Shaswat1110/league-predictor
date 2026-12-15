"""Uniform loader: played matches + remaining fixtures for any league in the registry."""
from __future__ import annotations

import re

import pandas as pd

from pipeline.ingest import espn, football_data
from pipeline.leagues import League

TODAY = pd.Timestamp.today().normalize()


def _espn_season(row_date: pd.Timestamp, slug: str | None, kind: str) -> str:
    if kind == "ksa.1":
        m = re.match(r"(\d{4})-(\d{2})", slug or "")
        return f"{m.group(1)[2:]}{m.group(2)}" if m else f"{row_date.year % 100:02d}{(row_date.year + 1) % 100:02d}"
    if kind == "usa.1":
        return str(row_date.year)
    y = row_date.year if row_date.month >= 7 else row_date.year - 1  # ind.1: Sep-May seasons
    return str(y) if kind == "ind.1" else f"{y % 100:02d}{(y + 1) % 100:02d}"


REGULAR = {"ksa.1": None, "ind.1": {"regular-season"}, "usa.1": {"regular-season", "sprint-season"}}


def load_espn(league: League, refresh_from: str | None = None):
    end = f"{TODAY.year + 1}-06"
    df = espn.load(league.code, league.espn_start, end, refresh_from=refresh_from)
    keep = REGULAR[league.code]
    if keep is not None:
        df = df[df.season_slug.isin(keep)]
    df = df[df.status != "STATUS_CANCELED"].copy()
    df["season"] = [_espn_season(d, s, league.code) for d, s in zip(df.date, df.season_slug)]
    played = df[df.completed & df.hg.notna()].copy()
    played["hg"], played["ag"] = played.hg.astype(int), played.ag.astype(int)
    sched = df[~df.completed].copy()
    played = played.sort_values(["date", "home"]).reset_index(drop=True)
    played["match_id"] = league.id + "|" + played.event_id
    for c in ("hst", "ast", "PSCH", "PSCD", "PSCA"):
        played[c] = float("nan")
    return played[["season", "date", "home", "away", "hg", "ag", "hst", "ast", "PSCH", "PSCD", "PSCA", "match_id"]], \
        sched[["season", "date", "home", "away"]].reset_index(drop=True)


def load_fd(league: League):
    last = TODAY.year if TODAY.month >= 7 else TODAY.year - 1
    df = football_data.load_all(league.first_year, last, div=league.code, prefix=league.id + "|")
    return df, None


def load(league: League, refresh_from: str | None = None):
    """Returns (played, scheduled_or_None). scheduled is authoritative only for ESPN leagues."""
    if league.source == "fd":
        return load_fd(league)
    return load_espn(league, refresh_from)


def current_season(played: pd.DataFrame, sched: pd.DataFrame | None) -> str:
    if sched is not None and len(sched):
        return sched.sort_values("date").season.iloc[0]
    return played.sort_values("date").season.iloc[-1]


def remaining_for(played_season: pd.DataFrame, sched_season: pd.DataFrame | None, league: League) -> pd.DataFrame:
    """Remaining fixtures. ESPN: the published schedule (validated). FD: double round-robin complement."""
    if sched_season is not None:
        r = sched_season[["home", "away", "date"]].reset_index(drop=True)
        assert not r.duplicated(["home", "away"]).any() or league.id == "mls", "duplicate scheduled pair"
        dup = set(zip(played_season.home, played_season.away)) & set(zip(r.home, r.away))
        assert not dup or league.id == "mls", f"fixtures both played and scheduled: {sorted(dup)[:3]}"
        return r
    teams = sorted(set(played_season.home) | set(played_season.away))
    assert len(teams) == league.n_teams, f"{league.id}: expected {league.n_teams} clubs, got {len(teams)}"
    pairs = list(zip(played_season.home, played_season.away))
    assert len(set(pairs)) == len(pairs), "a fixture was played twice"
    rem = sorted({(h, a) for h in teams for a in teams if h != a} - set(pairs))
    out = pd.DataFrame(rem, columns=["home", "away"])
    out["date"] = pd.NaT
    if len(played_season):
        from pipeline.ingest.fixtures import fd_dates
        out = fd_dates(league.code, played_season.season.iloc[0], out, played_season)
    return out
