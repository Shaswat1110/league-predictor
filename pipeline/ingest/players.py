"""Player season statistics from ESPN's public team-roster endpoint (all 7 leagues).

STATUS: undocumented/unofficial endpoint; terms of use UNVERIFIED (same caveat as espn.py). Raw
responses are cached under data/raw/espn_players and are not redistributed; published output holds
per-player season totals and derived projections only.

What the endpoint gives per player and league season: appearances, substitute appearances, goals,
assists, shots, shots on target, offsides, fouls, cards, own goals and (keepers) saves, shots faced
and goals conceded. It gives NO minutes, NO injury or suspension list (the injuries field is empty
for every club checked on 2026-12-15) and NO dated per-match lines, so player projections cannot be
replayed at past checkpoints.
"""
from __future__ import annotations

import datetime as dt
import gzip
import json
import time
import urllib.request
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw" / "espn_players"
BASE = "https://site.api.espn.com/apis/site/v2/sports/soccer/{slug}"

SLUGS = {"pl": "eng.1", "laliga": "esp.1", "seriea": "ita.1", "bundesliga": "ger.1",
         "saudi": "ksa.1", "isl": "ind.1", "mls": "usa.1"}

STATS = {"appearances": "apps", "subIns": "sub_apps", "totalGoals": "goals", "goalAssists": "assists",
         "totalShots": "shots", "shotsOnTarget": "sot", "yellowCards": "yc", "redCards": "rc",
         "ownGoals": "og", "saves": "saves", "goalsConceded": "conceded", "shotsFaced": "shots_faced",
         "foulsSuffered": "fouls_won", "offsides": "offsides"}


def _get(url: str, path: Path, refresh: bool) -> dict:
    if path.exists() and not refresh:
        return json.loads(path.read_text(encoding="utf-8"))
    req = urllib.request.Request(url, headers={"User-Agent": "league-predictor/0.1", "Accept-Encoding": "gzip"})
    with urllib.request.urlopen(req, timeout=60) as r:
        raw = r.read()
    if raw[:2] == b"\x1f\x8b":
        raw = gzip.decompress(raw)
    d = json.loads(raw.decode("utf-8"))
    path.write_text(json.dumps(d), encoding="utf-8")
    time.sleep(0.5)
    return d


def load(league_id: str, season: int | None = None, refresh: bool = False) -> tuple[pd.DataFrame, dict]:
    """One row per player and club for a league season. Cached per day (refresh forces a re-fetch).

    season: ESPN season year (start year; MLS calendar year). None = ESPN's current season.
    Returns (players, meta) where meta has the season label and fetch date.
    """
    slug = SLUGS[league_id]
    RAW.mkdir(parents=True, exist_ok=True)
    day = dt.date.today().isoformat()
    tag = f"{slug}_{season or 'cur'}_{day}"
    q = f"?season={season}" if season else ""
    teams = _get(BASE.format(slug=slug) + f"/teams{q}", RAW / f"{tag}_teams.json", refresh)
    teams = teams["sports"][0]["leagues"][0]["teams"]
    rows, label = [], None
    for t in teams:
        tid, tname = t["team"]["id"], t["team"]["displayName"]
        r = _get(BASE.format(slug=slug) + f"/teams/{tid}/roster{q}", RAW / f"{tag}_{tid}.json", refresh)
        label = label or r.get("season", {}).get("displayName")
        for p in r.get("athletes", []):
            st = {}
            for c in p.get("statistics", {}).get("splits", {}).get("categories", []):
                for s in c.get("stats", []):
                    if s["name"] in STATS:
                        st[STATS[s["name"]]] = float(s.get("value") or 0)
            if not st.get("apps"):
                continue
            pos = (p.get("position") or {}).get("abbreviation", "")
            rows.append({"player_id": str(p["id"]), "name": p.get("displayName", ""), "espn_team": tname,
                         "espn_team_id": str(tid), "position": {"G": "GK", "D": "DF", "M": "MF", "F": "FW"}.get(pos[:1], pos or "?"),
                         "age": p.get("age"), **{v: st.get(v, 0.0) for v in STATS.values()}})
    df = pd.DataFrame(rows)
    return df, {"season_label": label, "fetched": day, "source": "ESPN public team-roster endpoint (terms UNVERIFIED)"}
