"""Build one league's current forecast (dashboard JSON, also valid checker input)."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from pipeline.ingest import loader
from pipeline.leagues import LEAGUES, League
from pipeline.models.rates import fixture_model
from pipeline.simulate.season_sim import simulate_season, summarise

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "outputs"
MODEL_VERSION = "poisson-elo-v2"


def season_label(lg: League, s: str) -> str:
    if lg.id == "mls":
        return s
    if lg.id == "isl":
        return f"{s}-{(int(s) + 1) % 100:02d}"
    return f"20{s[:2]}-{s[2:]}"


def _f(x):
    return None if x is None or (isinstance(x, float) and np.isnan(x)) else float(x)


def backtest_summary(lid: str) -> dict:
    out = {}
    p = OUT / f"{lid}_backtest.json"
    if p.exists():
        b = json.loads(p.read_text())
        t = b["test"]
        out["match"] = {"seasons": t["seasons"],
                        "metrics": {k: {m: v[m] for m in ("n", "log_loss", "brier", "rps")} for k, v in t["metrics"].items()},
                        "log_loss_diff": t["log_loss_diff"], "calibration": t.get("calibration_blend", t["calibration_poisson_tuned"]),
                        "season_labels": [season_label(LEAGUES[lid], x) for x in t["seasons"]],
                        "validation_seasons": b["validation"]["seasons"]}
    p = OUT / f"{lid}_season_backtest.json"
    if p.exists():
        s = json.loads(p.read_text())
        rows = [r for r in s["by_sd"] if abs(r["sd"] - s["strength_sd"]) < 1e-9]
        out["season"] = {"strength_sd": s["strength_sd"], "summary": rows, "by_horizon": s["chosen_by_horizon"],
                         "n_val_seasons": s["n_val_seasons"], "n_test_seasons": s["n_test_seasons"]}
    return out


def build(lid: str, played=None, sched=None, n_sims=20000, seed=20261215, strength_sd=None):
    lg = LEAGUES[lid]
    if played is None:
        played, sched = loader.load(lg)
    hp = json.loads((OUT / f"{lid}_hyperparams.json").read_text())
    if strength_sd is None:
        sp = OUT / f"{lid}_season_backtest.json"
        strength_sd = json.loads(sp.read_text())["strength_sd"] if sp.exists() else 0.2
    season = loader.current_season(played, sched)
    ps = played[played.season == season]
    ss = sched[sched.season == season] if sched is not None else None
    remaining = loader.remaining_for(ps, ss, lg)
    cutoff = played.date.max()
    train = played[(played.date <= cutoff) & (played.date >= cutoff - pd.Timedelta(days=int(365 * lg.hist_years)))]
    _, rates, w = fixture_model(train, hp, now=cutoff + pd.Timedelta(days=1))
    lh, la, pm = rates(remaining)
    sim = simulate_season(None, ps, remaining, lg.rules, n_sims=n_sims, seed=seed, strength_sd=strength_sd, rates=(lh, la))
    summ = summarise(sim, lg.rules).set_index("team")
    base = sim["base"]
    teams = []
    for i, t in enumerate(sim["teams"]):
        r = summ.loc[t]
        teams.append({
            "team_id": t, "name": t,
            "position_probabilities": [float(x) for x in sim["position_probs"][i]],
            "expected_points": float(r.exp_points), "p10": float(r.p10), "p90": float(r.p90),
            "title": float(r.title), "top_four": _f(r.top_four), "relegation": _f(r.relegation),
            "played": int(base.played[t]), "points_now": int(base.pts[t]), "gd_now": int(base.gd[t]), "gf_now": int(base.gf[t]),
        })
    fx = []
    for (h, a, d), p in zip(remaining[["home", "away", "date"]].itertuples(index=False), pm):
        ds = None if pd.isna(d) else pd.Timestamp(d).strftime("%Y-%m-%d")
        fx.append({"fixture_id": f"{lid}|{season}|{ds or 'tbd'}|{h}|{a}", "home_id": h, "away_id": a, "date": ds,
                   "home_win": float(p[0]), "draw": float(p[1]), "away_win": float(p[2])})
    fx.sort(key=lambda f: (f["date"] or "9999", f["home_id"]))
    last = ps.sort_values("date").iloc[-1] if len(ps) else played.sort_values("date").iloc[-1]
    try:
        from pipeline.players.live import block as player_block
        api_season = int(season) if lid in ("isl", "mls") else 2000 + int(season[:2])
        players = player_block(lid, teams, remaining, live_season=len(ps) > 0, n_sims=n_sims, api_season=api_season)
    except Exception as e:  # player data is optional: the team forecast still publishes
        players = {"status": "unavailable", "reason": f"{type(e).__name__}: {e}"}
    return {
        "league": {"id": lid, "name": lg.name, "country": lg.country, "season": season, "season_label": season_label(lg, season),
                   "n_teams": len(sim["teams"]),
                   "events": {"title": "Title" if lid not in ("isl", "mls") else ("League Shield" if lid == "isl" else "Supporters' Shield"),
                              "top": f"Top {lg.rules.top_n}" if lg.rules.top_n else None,
                              "relegation": f"Relegation (bottom {lg.rules.relegated_n})" if lg.rules.relegated_n else None}},
        "as_of": cutoff.strftime("%Y-%m-%dT23:59:59Z"), "model_version": MODEL_VERSION, "simulation_count": n_sims, "seed": seed,
        "strength_sd": strength_sd, "hyperparameters": {**hp["poisson"]["params"], "blend_w_poisson": w, "elo": hp["elo"]["params"]},
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "status": "ok", "matches_played": int(len(ps)), "matches_remaining": int(len(remaining)),
        "last_confirmed_result": {"date": last.date.strftime("%Y-%m-%d"), "home": last.home, "away": last.away,
                                  "score": f"{int(last.hg)}-{int(last.ag)}", "season": last.season},
        "data_source": "football-data.co.uk" if lg.source == "fd" else "ESPN public scoreboard endpoint (terms unverified)",
        "notes": list(lg.notes) + ["Tie-break used: points, goal difference, goals scored, then random.",
                                    "Match probabilities and simulated scores use the same goal rates: tuned Poisson, adjusted to the validated Poisson/Elo blend."],
        "teams": teams, "fixtures": fx, "backtest": backtest_summary(lid), "players": players,
    }
