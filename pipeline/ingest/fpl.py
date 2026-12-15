"""Premier League player availability from the official Fantasy Premier League game data.

Source: https://fantasy.premierleague.com/api/bootstrap-static/ (public JSON, no key; undocumented).
TERMS: the Premier League's site terms allow download "for your own private and personal use" and
require written approval to redistribute or build a database from its material. So this is for
running the predictor privately on your own machine; do not deploy the dashboard publicly with it.
Raw responses are cached per day under data/raw/fpl (never under app/).

Status codes used: i = injured, s = suspended, n = ineligible (e.g. on loan against the parent club),
d = doubtful (with a percentage chance of playing). u = left the club / unavailable for the season,
which is skipped because those players are no longer in the squad.
"""
from __future__ import annotations

import datetime as dt
import json
import time
import urllib.request
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw" / "fpl"
URL = "https://fantasy.premierleague.com/api/bootstrap-static/"
STATUS = {"i": "out", "s": "out", "n": "out", "d": "doubtful"}
KIND = {"i": "Injured", "s": "Suspended", "n": "Ineligible", "d": "Doubtful"}


class FPLUnavailable(Exception):
    pass


def fetch(refresh: bool = False) -> dict:
    RAW.mkdir(parents=True, exist_ok=True)
    path = RAW / f"bootstrap_{dt.date.today().isoformat()}.json"
    if path.exists() and not refresh:
        return json.loads(path.read_text(encoding="utf-8"))
    req = urllib.request.Request(URL, headers={"User-Agent": "league-predictor/0.1 (personal use)"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            d = json.loads(r.read().decode("utf-8"))
    except Exception as e:  # network, HTTP or JSON error: report, never crash the forecast
        raise FPLUnavailable(f"FPL data unreachable ({type(e).__name__})") from None
    if not d.get("elements") or not d.get("teams"):
        raise FPLUnavailable("FPL data had no players or clubs")
    path.write_text(json.dumps(d), encoding="utf-8")
    time.sleep(0.5)
    return d


def parse(d: dict) -> pd.DataFrame:
    teams = {t["id"]: t["name"] for t in d["teams"]}
    rows = []
    for p in d["elements"]:
        st = p.get("status")
        if st not in STATUS:
            continue
        added = p.get("news_added")
        rows.append({"player_id": p["id"], "name": f'{p.get("first_name", "")} {p.get("second_name", "")}'.strip(),
                     "short_name": p.get("web_name", ""), "team": teams.get(p["team"], ""), "status": STATUS[st],
                     "kind": KIND[st], "reason": p.get("news") or KIND[st],
                     "chance": p.get("chance_of_playing_next_round"),
                     "updated": pd.Timestamp(added).tz_convert(None).strftime("%Y-%m-%d") if added else None})
    cols = ["player_id", "name", "short_name", "team", "status", "kind", "reason", "chance", "updated"]
    return pd.DataFrame(rows, columns=cols).sort_values(["team", "status", "name"], ascending=[True, False, True]).reset_index(drop=True)


def load(refresh: bool = False) -> tuple[pd.DataFrame, dict]:
    d = fetch(refresh)
    return parse(d), {"fetched": dt.date.today().isoformat(), "n_players": len(d["elements"]),
                      "source": "Fantasy Premier League game data (official, free); personal use only, see terms"}
