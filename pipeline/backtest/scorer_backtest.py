"""Backtest the top-scorer projection against the plain-pace baseline, per league.

Checkpoints at 25/50/75% of each season's club matches; only goals dated before the checkpoint are
used. The prior strength b is chosen on the validation seasons (mean log score of each top-30
candidate's final tally) and then scored once on the test season. Writes
data/outputs/<id>_scorer_backtest.json.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from pipeline.ingest import scorers
from pipeline.leagues import LEAGUES
from pipeline.players.scorer_model import project, state_at

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data" / "outputs"
BS = [0, 2, 4, 8, 16, 32, 64]
FRACS = (0.25, 0.5, 0.75)


def checkpoint_dates(tm: pd.DataFrame, season: str) -> list[pd.Timestamp]:
    d = tm[tm.season == season].sort_values("date").date.reset_index(drop=True)
    return [d.iloc[int(f * len(d))] for f in FRACS]


def score(goals, tm, season, cutoff, b, n_sims=10000):
    cur = state_at(goals, tm, season, cutoff)
    fin = goals[(goals.season == season) & ~goals.own_goal].groupby("player_id").size()
    tab, sims = project(cur, b, n_sims=n_sims)
    actual = tab.player_id.map(fin).fillna(0).to_numpy()
    top30 = np.argsort(-tab.goals.to_numpy(), kind="stable")[:30]
    # log score of each top-30 candidate's final tally (simulated pmf, add-0.5 smoothing)
    ls = [np.log((np.sum(sims[:, j] == actual[j]) + 0.5) / (len(sims) + 1)) for j in top30]
    winners = set(fin[fin == fin.max()].index)
    p_win = tab.loc[tab.player_id.isin(winners), "p_top"].sum()
    top20 = top30[:20]
    cover = np.mean((actual[top20] >= tab.p10.to_numpy()[top20]) & (actual[top20] <= tab.p90.to_numpy()[top20]))
    mae = np.mean(np.abs(actual[top20] - tab.expected.to_numpy()[top20]))
    return {"log_score": float(np.mean(ls)), "gb_log_loss": float(-np.log(max(p_win, 1e-4))), "gb_p_winner": float(p_win),
            "mae_top20": float(mae), "coverage80_top20": float(cover), "winner": sorted(fin[fin == fin.max()].index.map(
                lambda i: goals.loc[goals.player_id == i, "name"].iloc[-1])), "winner_goals": int(fin.max()),
            "leader_at_cutoff": cur.sort_values("goals").iloc[-1]["name"] if len(cur) else None}


def run(lid: str) -> dict:
    lg = LEAGUES[lid]
    goals, tm = scorers.load(lid)
    res = {"league": lid, "grid": {}, "val_seasons": list(lg.val_seasons), "test_seasons": list(lg.test_seasons)}
    for b in BS:
        rows = [score(goals, tm, s, c, b) for s in lg.val_seasons if s in set(tm.season) for c in checkpoint_dates(tm, s)]
        res["grid"][b] = {k: float(np.mean([r[k] for r in rows])) for k in ("log_score", "gb_log_loss", "mae_top20", "coverage80_top20")}
    best = max(BS, key=lambda b: res["grid"][b]["log_score"])
    res["chosen_b"] = best
    test = {}
    for name, b in (("model", best), ("pace", 0)):
        rows = []
        for s in lg.test_seasons:
            for f, c in zip(FRACS, checkpoint_dates(tm, s)):
                r = score(goals, tm, s, c, b, n_sims=20000)
                r.update(season=s, checkpoint=f, cutoff=str(c.date()))
                rows.append(r)
        test[name] = rows
    res["test"] = test
    res["test_summary"] = {name: {k: float(np.mean([r[k] for r in rows])) for k in ("log_score", "gb_log_loss", "mae_top20", "coverage80_top20", "gb_p_winner")}
                           for name, rows in test.items()}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"{lid}_scorer_backtest.json").write_text(json.dumps(res, indent=1, default=str), encoding="utf-8")
    return res


if __name__ == "__main__":
    for lid in (sys.argv[1:] or LEAGUES):
        r = run(lid)
        t = r["test_summary"]
        print(f"{lid:10s} b={r['chosen_b']:>3}  test log score model {t['model']['log_score']:.3f} vs pace {t['pace']['log_score']:.3f} | "
              f"golden-boot log loss {t['model']['gb_log_loss']:.2f} vs {t['pace']['gb_log_loss']:.2f} | "
              f"MAE {t['model']['mae_top20']:.2f} vs {t['pace']['mae_top20']:.2f} | cover80 {t['model']['coverage80_top20']:.2f} vs {t['pace']['coverage80_top20']:.2f}")
