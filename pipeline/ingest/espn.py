"""ESPN public site-API scoreboard ingest (monthly), used for leagues football-data.co.uk lacks.

STATUS: undocumented/unofficial endpoint; terms of use UNVERIFIED. Used for personal, non-commercial
forecasting only: raw responses are cached locally under data/raw/espn and are not redistributed
(published output contains only derived forecasts). Re-check terms before any public deployment.
"""
from __future__ import annotations

import gzip
import json
import os
import time
import urllib.request
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw" / "espn"
URL = "https://site.api.espn.com/apis/site/v2/sports/soccer/{slug}/scoreboard?dates={ym}&limit=500"


# cached months from last month onwards are re-fetched once older than this; the cloud workflow sets
# LP_ESPN_MAX_AGE_HOURS=0 because restored caches may carry fresh file times
MAX_AGE_HOURS = float(os.environ.get("LP_ESPN_MAX_AGE_HOURS", "6"))


def _is_live_month(ym: str) -> bool:
    """Last month, this month and later months can still change (late results, rescheduled fixtures)."""
    return pd.Period(f"{ym[:4]}-{ym[4:]}", "M") >= pd.Period(pd.Timestamp.today(), "M") - 1


def fetch_month(slug: str, ym: str, refresh=False) -> dict:
    RAW.mkdir(parents=True, exist_ok=True)
    path = RAW / f"{slug}_{ym}.json"
    if path.exists() and not refresh:
        fresh = (time.time() - path.stat().st_mtime) < MAX_AGE_HOURS * 3600
        if fresh or not _is_live_month(ym):
            return json.loads(path.read_text(encoding="utf-8"))
    req = urllib.request.Request(URL.format(slug=slug, ym=ym), headers={"User-Agent": "league-predictor/0.1", "Accept-Encoding": "gzip"})
    with urllib.request.urlopen(req, timeout=60) as r:
        raw = r.read()
        if r.headers.get("Content-Encoding") == "gzip" or raw[:2] == b"\x1f\x8b":
            raw = gzip.decompress(raw)
    d = json.loads(raw.decode("utf-8"))
    path.write_text(json.dumps(d), encoding="utf-8")
    time.sleep(0.7)
    return d


def months(start: str, end: str):
    return [p.strftime("%Y%m") for p in pd.period_range(start, end, freq="M")]


def parse(d: dict) -> list[dict]:
    rows = []
    for e in d.get("events", []):
        c = e["competitions"][0]
        h = next(x for x in c["competitors"] if x["homeAway"] == "home")
        a = next(x for x in c["competitors"] if x["homeAway"] == "away")
        st = e["status"]["type"]
        rows.append({"event_id": e["id"], "date": e["date"], "home": h["team"]["displayName"], "away": a["team"]["displayName"],
                     "hg": h.get("score"), "ag": a.get("score"), "status": st["name"], "completed": bool(st.get("completed")),
                     "season_year": e.get("season", {}).get("year"), "season_slug": e.get("season", {}).get("slug")})
    return rows


def load(slug: str, start: str, end: str, refresh_from: str | None = None) -> pd.DataFrame:
    rows = []
    for ym in months(start, end):
        rows += parse(fetch_month(slug, ym, refresh=bool(refresh_from) and ym >= refresh_from))
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    df["date"] = pd.to_datetime(df["date"], utc=True).dt.tz_localize(None).dt.normalize()
    return df.drop_duplicates("event_id")
