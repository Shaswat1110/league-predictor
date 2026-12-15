"""Player availability (injuries, suspensions) from API-Football (api-sports.io), free plan.

TERMS: API-Sports states it grants no licence to publish its data on websites or apps, and that
leagues may hold rights over the data (https://api-sports.io/terms). Use is therefore limited to
running this predictor privately on your own machine. Do not deploy the dashboard publicly while
injury data is enabled. Raw responses are cached under data/raw/apifootball (never under app/).

KEY: read from the APIFOOTBALL_KEY environment variable, the Windows user environment, or the file
data/secrets/apifootball.key (in that order). The key is sent only to v3.football.api-sports.io and
is never written to any output.

FREE PLAN: 100 requests a day. One refresh uses at most 2 requests per league (coverage check,
cached for 7 days, plus the injury list, cached per day), so at most 14 a day for 7 leagues.

What a record means: the provider lists, per fixture, the players reported as missing it
("Missing Fixture") or doubtful ("Questionable"), with a reason. There is no expected return date.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw" / "apifootball"
KEY_FILE = ROOT / "data" / "secrets" / "apifootball.key"
HOST = "https://v3.football.api-sports.io"
PAUSE = 7.0  # seconds after each live request, to stay under the free plan's 10 requests per minute

# API-Football league ids; the coverage check confirms each name before any injury data is used.
LEAGUE_IDS = {"pl": (39, "Premier League"), "laliga": (140, "La Liga"), "seriea": (135, "Serie A"),
              "bundesliga": (78, "Bundesliga"), "saudi": (307, "Pro League"), "isl": (323, "Indian Super League"),
              "mls": (253, "Major League Soccer")}


class InjuryDataUnavailable(Exception):
    """Raised with a reader-facing reason (no key, plan limit, no coverage, provider error)."""


def api_key() -> str | None:
    k = os.environ.get("APIFOOTBALL_KEY")
    if not k and os.name == "nt":
        try:  # a key set with SetEnvironmentVariable(..., "User") is visible here before a restart
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as h:
                k = winreg.QueryValueEx(h, "APIFOOTBALL_KEY")[0]
        except OSError:
            k = None
    if not k and KEY_FILE.exists():
        k = KEY_FILE.read_text(encoding="utf-8").strip()
    return k or None


def _get(path: str, params: dict, cache: Path, max_age_days: float) -> dict:
    if cache.exists() and (time.time() - cache.stat().st_mtime) < max_age_days * 86400:
        return json.loads(cache.read_text(encoding="utf-8"))
    key = api_key()
    if not key:
        raise InjuryDataUnavailable("no API-Football key set (see README, 'Injury data')")
    url = f"{HOST}/{path}?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(url, headers={"x-apisports-key": key, "User-Agent": "league-predictor/0.1"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            d = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise InjuryDataUnavailable(f"API-Football HTTP {e.code}") from None
    except urllib.error.URLError as e:
        raise InjuryDataUnavailable(f"API-Football unreachable ({e.reason})") from None
    errs = d.get("errors")
    if errs:  # the provider reports plan limits, bad keys and quota as a 200 with an errors object
        msg = "; ".join(f"{v}" for v in (errs.values() if isinstance(errs, dict) else errs))
        raise InjuryDataUnavailable(f"API-Football: {msg}")
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(d), encoding="utf-8")
    time.sleep(PAUSE)  # free plan: 10 requests per minute
    return d


def check_coverage(lid: str, season: int) -> dict:
    """Confirms the league id's name and whether the provider has injury data for this season."""
    league_id, expect = LEAGUE_IDS[lid]
    d = _get("leagues", {"id": league_id}, RAW / f"leagues_{league_id}.json", max_age_days=7)
    if not d.get("response"):
        raise InjuryDataUnavailable(f"API-Football has no league {league_id}")
    lg = d["response"][0]
    name = lg["league"]["name"]
    if expect.lower() not in name.lower():
        raise InjuryDataUnavailable(f"league id {league_id} is '{name}', expected '{expect}'")
    seasons = {s["year"]: s for s in lg.get("seasons", [])}
    s = seasons.get(season)
    if s is None:
        raise InjuryDataUnavailable(f"API-Football lists no {season} season for {name}")
    if not s.get("coverage", {}).get("injuries"):
        raise InjuryDataUnavailable(f"API-Football has no injury coverage for {name} {season}")
    return {"league": name, "country": lg.get("country", {}).get("name"), "season": season}


def parse(d: dict) -> pd.DataFrame:
    rows = []
    for r in d.get("response", []):
        p, t, f = r.get("player", {}), r.get("team", {}), r.get("fixture", {})
        rows.append({"player_id": p.get("id"), "name": p.get("name", ""), "type": p.get("type", ""),
                     "reason": p.get("reason", ""), "team": t.get("name", ""), "fixture_id": f.get("id"),
                     "fixture_date": pd.Timestamp(f["date"]).tz_convert(None) if f.get("date") else pd.NaT})
    return pd.DataFrame(rows, columns=["player_id", "name", "type", "reason", "team", "fixture_id", "fixture_date"])


def current_unavailable(records: pd.DataFrame, today: pd.Timestamp, window_days: int = 10) -> pd.DataFrame:
    """Each club's latest listed fixture within `window_days` of today; players listed for it are current.

    A club whose latest listed fixture is older than the window is treated as having no current report
    (rather than carrying stale absences forward).
    """
    if records.empty:
        return records.assign(status=pd.Series(dtype=str))
    r = records.dropna(subset=["fixture_date"])
    latest = r.groupby("team").fixture_date.transform("max")
    cur = r[(r.fixture_date == latest) & ((latest - today).abs() <= pd.Timedelta(days=window_days))].copy()
    cur["status"] = cur.type.map(lambda t: "out" if "missing" in t.lower() else "doubtful" if "question" in t.lower() else "listed")
    return cur.drop_duplicates(["team", "player_id"]).sort_values(["team", "status", "name"]).reset_index(drop=True)


def load(lid: str, season: int, today: pd.Timestamp | None = None) -> tuple[pd.DataFrame, dict]:
    """Returns (current unavailable players, meta). Raises InjuryDataUnavailable with a readable reason."""
    today = today if today is not None else pd.Timestamp.today().normalize()
    meta = check_coverage(lid, season)
    league_id, _ = LEAGUE_IDS[lid]
    day = dt.date.today().isoformat()
    d = _get("injuries", {"league": league_id, "season": season}, RAW / f"injuries_{league_id}_{season}_{day}.json", max_age_days=1)
    cur = current_unavailable(parse(d), today)
    meta.update(fetched=day, source="API-Football (api-sports.io) free plan; personal use only, see terms",
                n_records=len(d.get("response", [])))
    return cur, meta
