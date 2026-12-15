"""Refresh every league: ingest -> fit -> simulate -> check -> publish to app/data/.

A league's public JSON is replaced only when its checks pass. On any failure the previous file is
kept and marked stale (status="stale", with the error) so the dashboard can warn the user.
Usage: python -m scripts.refresh_all [league ...] [--sims N]
"""
from __future__ import annotations

import json
import subprocess
import sys
import traceback
from datetime import datetime, timezone
from pathlib import Path

from pipeline.forecast import build
from pipeline.leagues import LEAGUES

ROOT = Path(__file__).resolve().parents[1]
PUBLIC = ROOT / "app" / "data"
CHECKER = ROOT / "football-forecast-checks" / "scripts" / "check_forecast.py"


def check(path: Path, lid: str) -> tuple[bool, str]:
    args = [sys.executable, str(CHECKER), str(path)] + (["--premier-league"] if lid == "pl" else [])
    r = subprocess.run(args, capture_output=True, text=True)
    return r.returncode == 0, (r.stdout + r.stderr).strip()


def refresh(lid: str, n_sims: int) -> dict:
    PUBLIC.mkdir(parents=True, exist_ok=True)
    final, cand = PUBLIC / f"{lid}.json", PUBLIC / f"{lid}.candidate.json"
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    try:
        f = build(lid, n_sims=n_sims)
        cand.write_text(json.dumps(f, separators=(",", ":")), encoding="utf-8")
        ok, msg = check(cand, lid)
        if not ok:
            raise RuntimeError(f"checker failed: {msg}")
        cand.replace(final)
        return {"id": lid, "status": "ok", "checked_at": now, "check": msg, "as_of": f["as_of"]}
    except Exception as e:  # keep last verified output, flag it
        if cand.exists():
            cand.unlink()
        err = f"{type(e).__name__}: {e}"
        traceback.print_exc()
        if final.exists():
            old = json.loads(final.read_text(encoding="utf-8"))
            old["status"], old["stale_reason"], old["stale_since"] = "stale", err, now
            final.write_text(json.dumps(old, separators=(",", ":")), encoding="utf-8")
            return {"id": lid, "status": "stale", "checked_at": now, "error": err, "as_of": old.get("as_of")}
        return {"id": lid, "status": "missing", "checked_at": now, "error": err}


def main():
    argv = sys.argv[1:]
    n = int(argv[argv.index("--sims") + 1]) if "--sims" in argv else 20000
    ids = [a for a in argv if a in LEAGUES] or list(LEAGUES)
    idx_path = PUBLIC / "index.json"
    index = json.loads(idx_path.read_text()) if idx_path.exists() else {"leagues": {}}
    for lid, lg in LEAGUES.items():  # every league listed, even before its first successful build
        index["leagues"].setdefault(lid, {"id": lid, "status": "missing", "error": "not built yet"})
        index["leagues"][lid]["name"] = lg.name
    for lid in ids:
        r = refresh(lid, n)
        r["name"] = LEAGUES[lid].name
        index["leagues"][lid] = r
        print(f"{lid:11s} {r['status']:7s} {r.get('as_of')}  {r.get('check') or r.get('error')}")
    index["order"] = list(LEAGUES)
    index["updated_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    idx_path.write_text(json.dumps(index, indent=1), encoding="utf-8")
    if any(index["leagues"][l]["status"] != "ok" for l in ids):
        sys.exit(1)


if __name__ == "__main__":
    main()
