"""Download and normalise football-data.co.uk season CSVs (cached under data/raw/fd).

Terms of use for automated collection are UNVERIFIED (see docs/data_sources.md);
raw files are cached locally and not redistributed.
"""
from __future__ import annotations

import io
import time
import urllib.request
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw" / "fd"
PROCESSED = ROOT / "data" / "processed"
URL = "https://www.football-data.co.uk/mmz4281/{season}/{div}.csv"

ODDS_COLS = ["PSCH", "PSCD", "PSCA", "B365H", "B365D", "B365A"]
SHOT_COLS = {"HST": "hst", "AST": "ast"}  # shots on target; NaN when absent


def season_codes(first: int, last: int) -> list[str]:
    """first/last are start years, e.g. 2014 -> '1415'."""
    return [f"{y % 100:02d}{(y + 1) % 100:02d}" for y in range(first, last + 1)]


def fetch(season: str, div: str = "E0", refresh: bool = False) -> Path:
    RAW.mkdir(parents=True, exist_ok=True)
    path = RAW / f"{div}_{season}.csv"
    if path.exists() and not refresh:
        return path
    req = urllib.request.Request(URL.format(season=season, div=div),
                                 headers={"User-Agent": "league-predictor/0.1"})
    with urllib.request.urlopen(req, timeout=60) as r:
        data = r.read()
    path.write_bytes(data)
    time.sleep(1)  # be polite
    return path


def load_season(season: str, div: str = "E0", refresh: bool = False) -> pd.DataFrame:
    path = fetch(season, div, refresh)
    df = pd.read_csv(io.BytesIO(path.read_bytes()), encoding="utf-8-sig")
    df = df.dropna(subset=["HomeTeam", "AwayTeam"])
    df = df[df["FTHG"].notna() & df["FTAG"].notna()]  # played matches only
    out = pd.DataFrame({
        "season": season,
        "date": pd.to_datetime(df["Date"], format="mixed", dayfirst=True),
        "home": df["HomeTeam"].str.strip(),
        "away": df["AwayTeam"].str.strip(),
        "hg": df["FTHG"].astype(int),
        "ag": df["FTAG"].astype(int),
    })
    for src, dst in SHOT_COLS.items():
        out[dst] = pd.to_numeric(df[src], errors="coerce") if src in df else float("nan")
    for c in ODDS_COLS:  # a missing odds column is unknown, not zero
        out[c] = pd.to_numeric(df[c], errors="coerce") if c in df else float("nan")
    return out


def load_all(first: int = 2014, last: int = 2026, div: str = "E0", refresh_current: bool = True, prefix: str = "") -> pd.DataFrame:
    import urllib.error
    frames = []
    newest = season_codes(last, last)[0]
    for s in season_codes(first, last):
        try:
            frames.append(load_season(s, div, refresh=refresh_current and s == newest))
        except urllib.error.HTTPError as e:
            # Between seasons (from 1 July) the new season's file may not be published yet: treat the
            # season as not started rather than failing the whole league. Older seasons must exist.
            if s != newest or e.code != 404:
                raise
    df = pd.concat(frames, ignore_index=True).sort_values(["date", "home"]).reset_index(drop=True)
    df["match_id"] = (prefix + df["season"] + "|" + df["date"].dt.strftime("%Y-%m-%d") + "|" + df["home"] + "|" + df["away"])
    assert df["match_id"].is_unique, "duplicate fixture ids"
    return df


if __name__ == "__main__":
    PROCESSED.mkdir(parents=True, exist_ok=True)
    d = load_all()
    d.to_csv(PROCESSED / "pl_matches.csv", index=False)
    print(d.groupby("season").size().to_string())
    print("latest result:", d["date"].max().date(), "| total", len(d))
