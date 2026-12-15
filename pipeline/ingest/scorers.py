"""Dated goal events (scorer, club, penalty, own goal) from ESPN monthly scoreboards.

Used to replay the scorer race at past checkpoints (the roster endpoint only has season totals).
Same source and UNVERIFIED terms as espn.py; cached under data/raw/espn. Assists are NOT in these
events (only the scorer is listed), so assist projections cannot be backtested and are not published.
"""
from __future__ import annotations

import pandas as pd

from pipeline.ingest import espn
from pipeline.ingest.loader import REGULAR, TODAY, _espn_season
from pipeline.ingest.players import SLUGS

START = {"pl": "2022-07", "laliga": "2022-07", "seriea": "2022-07", "bundesliga": "2022-07",
         "saudi": "2022-07", "isl": "2022-09", "mls": "2023-02"}


def load(league_id: str, refresh_from: str | None = None) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Returns (goals, team_matches).

    goals: season, date, event_id, player_id, name, team, penalty, own_goal (one row per goal, no shoot-outs)
    team_matches: season, date, team (one row per club per completed league match)
    """
    slug = SLUGS[league_id]
    keep = REGULAR.get(slug)
    end = f"{TODAY.year + 1}-06"
    goals, apps = [], []
    for ym in espn.months(START[league_id], end):
        if pd.Period(ym, "M") > pd.Period(TODAY, "M"):
            break
        d = espn.fetch_month(slug, ym, refresh=bool(refresh_from) and ym >= refresh_from)
        for e in d.get("events", []):
            if not e["status"]["type"].get("completed"):
                continue
            sslug = e.get("season", {}).get("slug")
            if keep is not None and sslug not in keep:
                continue
            c = e["competitions"][0]
            date = pd.Timestamp(e["date"]).tz_localize(None).normalize()
            kind = slug if slug in ("ksa.1", "usa.1", "ind.1") else "eur"
            season = _espn_season(date, sslug, kind)
            names = {x["team"]["id"]: x["team"]["displayName"] for x in c["competitors"]}
            for t in names.values():
                apps.append({"season": season, "date": date, "team": t, "event_id": e["id"]})
            for x in c.get("details", []):
                if not x.get("scoringPlay") or x.get("shootout"):
                    continue
                ath = (x.get("athletesInvolved") or [{}])[0]
                goals.append({"season": season, "date": date, "event_id": e["id"], "player_id": str(ath.get("id", "")),
                              "name": ath.get("displayName", ""), "team": names.get(x.get("team", {}).get("id"), ""),
                              "penalty": bool(x.get("penaltyKick")), "own_goal": bool(x.get("ownGoal"))})
    g = pd.DataFrame(goals)
    m = pd.DataFrame(apps).drop_duplicates(["event_id", "team"])
    if len(g):
        g = g[g.event_id.isin(m.event_id)]
    return g, m
