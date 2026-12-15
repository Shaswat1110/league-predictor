"""Remaining-fixture list for a season, reconciled against the played results.

Results come from football-data.co.uk (current). openfootball (stale for scores) is used
only as an independent cross-check of the fixture list. The remaining fixtures are derived
from the double round-robin structure itself: every ordered (home, away) pair of the
season's clubs is played once, so remaining = all pairs - played pairs.
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]

# openfootball name -> football-data name (verified for 2026-27; extend per league)
NAME_MAP = {
    "AFC Bournemouth": "Bournemouth", "Brighton & Hove Albion FC": "Brighton", "Coventry City FC": "Coventry",
    "Hull City AFC": "Hull", "Ipswich Town FC": "Ipswich", "Leeds United FC": "Leeds",
    "Manchester City FC": "Man City", "Manchester United FC": "Man United", "Newcastle United FC": "Newcastle",
    "Nottingham Forest FC": "Nott'm Forest", "Sunderland AFC": "Sunderland", "Tottenham Hotspur FC": "Tottenham",
}


def norm(name: str) -> str:
    if name in NAME_MAP:
        return NAME_MAP[name]
    return name[:-3] if name.endswith(" FC") else name


def remaining_fixtures(played: pd.DataFrame, openfootball_json: Path | None = None) -> pd.DataFrame:
    """played: season rows (home, away). Returns remaining (home, away[, date]) and validates it."""
    teams = sorted(set(played.home) | set(played.away))
    assert len(teams) == 20, f"expected 20 clubs, got {len(teams)}"
    pairs = played[["home", "away"]].apply(tuple, axis=1)
    assert pairs.is_unique, "a fixture was played twice"
    all_pairs = {(h, a) for h in teams for a in teams if h != a}
    rem = sorted(all_pairs - set(pairs))
    out = pd.DataFrame(rem, columns=["home", "away"])
    out["date"] = pd.NaT
    if openfootball_json is not None:
        o = json.loads(Path(openfootball_json).read_text())["matches"]
        of = {(norm(m["team1"]), norm(m["team2"])): m["date"] for m in o}
        assert set(of) == all_pairs, "openfootball fixture list disagrees with the round-robin structure"
        out["date"] = pd.to_datetime([of[(h, a)] for h, a in rem])
    return out


# ---------------------------------------------------------------------------
# Generic openfootball date lookup for football-data leagues (fuzzy club-name matching, validated).
OF_CODES = {"E0": "en.1", "SP1": "es.1", "I1": "it.1", "D1": "de.1"}
OF_URL = "https://raw.githubusercontent.com/openfootball/football.json/master/{season}/{code}.json"
_STRIP = {"fc", "cf", "afc", "ac", "ssc", "as", "us", "uc", "sc", "vfl", "vfb", "tsg", "rcd", "rc", "ud", "sd", "cd", "ca",
          "sv", "bc", "fsv", "club", "de", "calcio", "1", "bsc", "hellas", "deportivo", "and", "&", "hove",
          "wanderers", "1899", "1846", "1848", "1904", "1907", "1909", "1910", "1913", "05", "04"}
_ALIASES = {"man city": "manchester city", "man united": "manchester united", "nott'm forest": "nottingham forest",
            "ath madrid": "atletico madrid", "ath bilbao": "athletic bilbao", "sociedad": "real sociedad", "betis": "real betis",
            "espanol": "espanyol", "vallecano": "rayo vallecano", "celta": "celta vigo", "alaves": "alaves",
            "m'gladbach": "monchengladbach", "ein frankfurt": "eintracht frankfurt", "fc koln": "koln", "st pauli": "st pauli",
            "inter": "internazionale", "milan": "milan"}


def _tokens(name: str) -> set:
    import unicodedata
    n = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    n = _ALIASES.get(n, n)
    toks = {t.strip(".'") for t in n.replace("-", " ").split()}
    return {t for t in toks if t and t not in _STRIP} or toks


def match_names(fd_names: list[str], of_names: list[str]) -> dict:
    """fd name -> openfootball name, by best token overlap; returns {} unless the match is one-to-one."""
    import difflib
    out = {}
    for f in fd_names:
        ft = _tokens(f)
        scored = []
        for o in of_names:
            ot = _tokens(o)
            j = len(ft & ot) / max(len(ft | ot), 1)
            r = difflib.SequenceMatcher(None, " ".join(sorted(ft)), " ".join(sorted(ot))).ratio()
            scored.append((j + 0.5 * r, o))
        scored.sort(reverse=True)
        out[f] = scored[0][1]
    return out if len(set(out.values())) == len(out) else {}


def fd_dates(div: str, season: str, remaining: pd.DataFrame, played: pd.DataFrame) -> pd.DataFrame:
    """Attach openfootball dates to round-robin fixtures when the club mapping validates; else leave NaT."""
    import urllib.request
    code = OF_CODES.get(div)
    if code is None:
        return remaining
    raw = ROOT / "data" / "raw" / "openfootball"
    raw.mkdir(parents=True, exist_ok=True)
    path = raw / f"{season}_{code}.json"
    of_season = f"20{season[:2]}-{season[2:]}"
    try:
        req = urllib.request.Request(OF_URL.format(season=of_season, code=code), headers={"User-Agent": "league-predictor/0.1"})
        with urllib.request.urlopen(req, timeout=60) as r:
            path.write_bytes(r.read())
    except Exception:
        if not path.exists():
            return remaining
    matches = json.loads(path.read_text(encoding="utf-8"))["matches"]
    of_names = sorted({m["team1"] for m in matches} | {m["team2"] for m in matches})
    fd_names = sorted(set(played.home) | set(played.away) | set(remaining.home) | set(remaining.away))
    mp = match_names(fd_names, of_names)
    if not mp:
        return remaining
    inv = {v: k for k, v in mp.items()}
    of = {(inv.get(m["team1"]), inv.get(m["team2"])): m["date"] for m in matches}
    all_pairs = {(h, a) for h in fd_names for a in fd_names if h != a}
    if set(of) != all_pairs:  # mapping did not reproduce the round robin: do not trust it
        return remaining
    out = remaining.copy()
    out["date"] = pd.to_datetime([of[(h, a)] for h, a in zip(out.home, out.away)])
    return out
