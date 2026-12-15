"""Current player block for a league forecast: stat leaderboards + top-scorer projection."""
from __future__ import annotations

import json
import os
import unicodedata
from pathlib import Path

import pandas as pd

from pipeline.ingest import players as pl_ingest
from pipeline.ingest.fixtures import match_names
from pipeline.players.scorer_model import project

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data" / "outputs"

# ESPN display name -> football-data.co.uk name, where token matching is ambiguous
ALIASES = {"Athletic Club": "Ath Bilbao", "Atletico Madrid": "Ath Madrid", "Deportivo": "La Coruna",
           "Racing Santander": "Santander", "Espanyol": "Espanol", "Real Betis": "Betis",
           "Rayo Vallecano": "Vallecano", "Real Sociedad": "Sociedad", "Celta Vigo": "Celta",
           "Spurs": "Tottenham", "Man Utd": "Man United"}


def _plain(s: str) -> str:
    return unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()


def map_teams(espn_names, model_names) -> dict:
    model = set(model_names)
    out, rest = {}, []
    for e in espn_names:
        a = ALIASES.get(_plain(e), _plain(e))
        if a in model:
            out[e] = a
        elif e in model:
            out[e] = e
        else:
            rest.append(e)
    left = sorted(model - set(out.values()))
    if rest:
        m = match_names(rest, left)
        if not m or len(m) != len(rest):
            raise ValueError(f"club names not matched one-to-one: {rest}")
        out.update(m)
    return out


def _same_player(a: str, b: str) -> bool:
    """'E. Haaland' vs 'Erling Haaland': same surname and same first initial (accents ignored)."""
    ta, tb = _plain(a).lower().replace(".", " ").split(), _plain(b).lower().replace(".", " ").split()
    if not ta or not tb:
        return False
    if ta[-1] != tb[-1]:
        return False
    return len(ta) == 1 or len(tb) == 1 or ta[0][0] == tb[0][0]


def fpl_block(model_names: list[str]) -> dict:
    """Premier League: current statuses from the official Fantasy Premier League data."""
    from pipeline.ingest import fpl
    try:
        cur, meta = fpl.load()
    except fpl.FPLUnavailable as e:
        return {"status": "unavailable", "reason": str(e)}
    try:
        mp = map_teams(sorted(cur.team.unique()), model_names) if len(cur) else {}
    except ValueError as e:
        return {"status": "unavailable", "reason": f"FPL club names did not match: {e}"}
    rows = [{"name": r.name, "short_name": r.short_name, "club": mp.get(r.team, r.team), "status": r.status, "kind": r.kind,
             "reason": r.reason, "chance": None if pd.isna(r.chance) else int(r.chance), "updated": r.updated}
            for r in cur.itertuples()]
    return {"status": "ok", "rows": rows, "fetched": meta["fetched"], "source": meta["source"],
            "provider_league": "Premier League", "n_records": meta["n_players"],
            "note": "Each player's current status in the official Fantasy Premier League game: injured, suspended or "
                    "ineligible (out), or doubtful with a chance of playing in the next round. Players who have left their "
                    "club are not listed. Shown for reference: the forecasts do not use it."}


SHARED_SITE_NOTE = ("Injury reports are not shown on the shared site: their sources (the Fantasy Premier League game "
                    "and API-Football) allow personal use only.")


def injury_block(lid: str, api_season: int, model_names: list[str]) -> dict:
    if os.environ.get("LP_SHARED_SITE") == "1":   # build for the shared site: no personal-use-only data at all
        return {"status": "off", "reason": SHARED_SITE_NOTE}
    if lid == "pl":
        return fpl_block(model_names)
    from pipeline.ingest import injuries
    try:
        cur, meta = injuries.load(lid, api_season)
    except injuries.InjuryDataUnavailable as e:
        return {"status": "unavailable", "reason": str(e)}
    if len(cur):
        mp = {}
        try:
            mp = map_teams(sorted(cur.team.unique()), model_names)
        except ValueError:
            pass
        cur["club"] = cur.team.map(mp).fillna(cur.team)
    rows = [{"name": r.name, "club": r.club, "status": r.status, "reason": r.reason,
             "fixture_date": r.fixture_date.strftime("%Y-%m-%d")} for r in cur.itertuples()] if len(cur) else []
    return {"status": "ok", "rows": rows, "fetched": meta["fetched"], "source": meta["source"],
            "provider_league": meta["league"], "n_records": meta["n_records"],
            "note": "Players the provider lists as missing (out) or doubtful for each club's next or most recent match. "
                    "No return dates are given, so projections are not adjusted for these absences."}


def _rows(df: pd.DataFrame, col: str, n=10, fmt=None, extra=None):
    d = df.sort_values([col, "goals"], ascending=False).head(n)
    return [{"name": r.name_, "team": r.team, "position": r.position, "value": float(getattr(r, col)),
             "apps": int(r.apps), **({"detail": extra(r)} if extra else {})} for r in d.itertuples()]


def block(lid: str, teams: list[dict], remaining: pd.DataFrame, live_season: bool = True, n_sims: int = 20000,
          api_season: int | None = None) -> dict:
    """teams: forecast team dicts (need team_id, played). remaining: fixtures home/away."""
    season = 2026 if lid == "mls" and not live_season else None
    df, meta = pl_ingest.load(lid, season)
    if df.empty:
        return {"status": "unavailable", "reason": "no player statistics returned by the source"}
    model_names = [t["team_id"] for t in teams]
    if live_season:
        mp = map_teams(sorted(df.espn_team.unique()), model_names)
        df["team"] = df.espn_team.map(mp)
    else:
        df["team"] = df.espn_team
    df = df.rename(columns={"name": "name_"})
    df["ga"] = df.goals + df.assists
    df["acc"] = df.sot / df.shots.where(df.shots > 0)
    df["gpa"] = df.goals / df.apps
    max_apps = df.apps.max()
    leaders = {
        "goals": {"label": "Goals", "rows": _rows(df, "goals")},
        "assists": {"label": "Assists", "rows": _rows(df, "assists")},
        "ga": {"label": "Goals + assists", "rows": _rows(df, "ga", extra=lambda r: f"{int(r.goals)} G, {int(r.assists)} A")},
        "sot": {"label": "Shots on target", "rows": _rows(df, "sot", extra=lambda r: f"{int(r.shots)} shots")},
        "gpa": {"label": "Goals per appearance", "note": f"At least {max(3, int(0.4 * max_apps))} appearances",
                "rows": _rows(df[df.apps >= max(3, int(0.4 * max_apps))], "gpa", extra=lambda r: f"{int(r.goals)} in {int(r.apps)}")},
        "acc": {"label": "Shot accuracy", "note": "Share of shots on target, at least 15 shots",
                "rows": _rows(df[df.shots >= 15], "acc", extra=lambda r: f"{int(r.sot)} of {int(r.shots)}")},
        "saves": {"label": "Saves (goalkeepers)", "rows": _rows(df[df.position == "GK"], "saves",
                                                               extra=lambda r: f"{int(r.conceded)} conceded")},
        "yc": {"label": "Yellow cards", "rows": _rows(df, "yc", extra=lambda r: f"{int(r.rc)} red")},
    }
    inj = injury_block(lid, api_season, model_names) if api_season else {"status": "unavailable", "reason": "season unknown"}
    out = {"status": "ok", "season_label": meta["season_label"], "fetched": meta["fetched"], "source": meta["source"],
           "leaders": leaders, "live_season": live_season, "injuries": inj,
           "not_available": "Injuries, suspensions and minutes played: the free source publishes none, so neither the "
                            "match model nor the scorer projection can adjust for them."}
    if live_season:
        played = {t["team_id"]: t["played"] for t in teams}
        team_gf = {t["team_id"]: t["gf_now"] for t in teams}
        left = pd.concat([remaining.home, remaining.away]).value_counts().to_dict()
        cov = df.groupby("team").goals.sum()
        out["data_check"] = {"player_goals": int(df.goals.sum()), "team_goals": int(sum(team_gf.values())),
                             "note": "Player goals exclude own goals and players no longer in a squad; club totals come from the results feed."}
        bt_path = OUT / f"{lid}_scorer_backtest.json"
        bt = json.loads(bt_path.read_text()) if bt_path.exists() else None
        b = bt["chosen_b"] if bt else 16
        cur = pd.DataFrame({"player_id": df.player_id, "name": df.name_, "team": df.team, "goals": df.goals,
                            "n": df.team.map(played), "left": df.team.map(left).fillna(0)})
        tab, _ = project(cur, b, n_sims=n_sims, seed=20261215)
        extra = df.set_index("player_id")
        rows = []
        for r in tab.sort_values(["expected", "goals"], ascending=False).head(20).itertuples():
            e = extra.loc[r.player_id]
            e = e.iloc[0] if isinstance(e, pd.DataFrame) else e
            avail = None
            if inj["status"] == "ok":
                hit = next((x for x in inj["rows"] if x["club"] == r.team and (
                    _same_player(x["name"], r.name) or (x.get("short_name") and _same_player(x["short_name"], r.name)))), None)
                avail = {"status": hit["status"], "reason": hit["reason"], "chance": hit.get("chance")} if hit else None
            rows.append({"availability": avail, "name": r.name, "team": r.team, "position": e.position, "apps": int(e.apps), "goals": int(r.goals),
                         "assists": int(e.assists), "shots": int(e.shots), "sot": int(e.sot), "expected": float(r.expected),
                         "p10": float(r.p10), "p90": float(r.p90), "p_top": float(r.p_top)})
        out["scorers"] = {"rows": rows, "prior_matches": b, "simulation_count": n_sims,
                          "method": f"Goals per club match so far, pulled towards the pooled rate of all scorers by the equivalent of {b} club matches (tuned on earlier seasons), then simulated over each club's remaining fixtures. Tied top scorers share the award.",
                          "backtest": (bt or {}).get("test_summary"), "backtest_seasons": (bt or {}).get("test_seasons")}
    else:
        out["notes"] = ["The 2027 season has not started: these are 2026 regular-season totals. No top-scorer projection until there are 2027 goals."]
    return out
