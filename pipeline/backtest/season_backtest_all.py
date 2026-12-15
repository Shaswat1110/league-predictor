"""Per-league checkpoint backtest of season forecasts; chooses rating-noise `strength_sd` on validation.

Checkpoints: 0%, 25%, 50%, 75% of each season's matches played (chronological). The model (frozen
tuned Poisson) is fitted strictly before the checkpoint; the season's real remaining fixtures are
simulated and compared with the actual final regular-season table. strength_sd is chosen as the value
whose validation 80%-interval coverage is closest to 0.80; the test season is reported separately.
Checkpoints within a season are dependent; the number of distinct seasons is reported.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from pipeline.ingest import loader
from pipeline.leagues import LEAGUES
from pipeline.models.rates import fixture_model
from pipeline.simulate.season_sim import current_table, simulate_season, summarise

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data" / "outputs"
FRACS = [0.0, 0.25, 0.5, 0.75]
SDS = [0.0, 0.1, 0.15, 0.2, 0.25, 0.3]


def run(lid, n_sims=2000):
    lg = LEAGUES[lid]
    played, _ = loader.load(lg)
    hp = json.loads((OUT / f"{lid}_hyperparams.json").read_text())
    P = hp["poisson"]["params"]
    rows = []
    for s in list(lg.val_seasons) + list(lg.test_seasons):
        ds = played[played.season == s].sort_values(["date", "home"]).reset_index(drop=True)
        teams = sorted(set(ds.home) | set(ds.away))
        final = current_table(ds, teams, lg.rules)
        apos = (final.pts * 1e8 + (final.gd + 1000) * 1e4 + final.gf).rank(ascending=False, method="first").astype(int) - 1
        nt = len(teams)
        for f in FRACS:
            k = int(round(f * len(ds)))
            pl_, rem = ds.iloc[:k], ds.iloc[k:]
            t0 = pl_.date.max() + pd.Timedelta(days=1) if k else ds.date.min() - pd.Timedelta(days=1)
            if k and (rem.date.min() < t0):  # same-day split: move the cut to a date boundary
                t0 = rem.date.min()
                pl_, rem = ds[ds.date < t0], ds[ds.date >= t0]
            train = played[(played.date < t0) & (played.date >= t0 - pd.Timedelta(days=int(365 * lg.hist_years)))]
            _, rates, _ = fixture_model(train, hp, now=t0)
            fx = rem[["home", "away"]].reset_index(drop=True)
            lh, la, _ = rates(fx)
            for sd in SDS:
                sim = simulate_season(None, pl_, fx, lg.rules, n_sims=n_sims, seed=5, strength_sd=sd, rates=(lh, la))
                sm = summarise(sim, lg.rules).set_index("team").loc[teams]
                for t in teams:
                    r = sm.loc[t]
                    rows.append(dict(season=s, split="test" if s in lg.test_seasons else "val", frac=f, sd=sd, team=t,
                                     exp=r.exp_points, p10=r.p10, p90=r.p90, title=r.title, top=r.top_four, rel=r.relegation,
                                     actual_pts=final.pts[t], actual_pos=apos[t], n_teams=nt))
    d = pd.DataFrame(rows)
    d["abs_err"] = (d.exp - d.actual_pts).abs()
    d["covered"] = ((d.actual_pts >= d.p10) & (d.actual_pts <= d.p90)).astype(float)
    d["width"] = d.p90 - d.p10
    d["b_title"] = (d.title - (d.actual_pos == 0)) ** 2
    if lg.rules.top_n:
        d["b_top"] = (d.top - (d.actual_pos < lg.rules.top_n)) ** 2
    if lg.rules.relegated_n:
        d["b_rel"] = (d.rel - (d.actual_pos >= d.n_teams - lg.rules.relegated_n)) ** 2
    cols = [c for c in ["abs_err", "covered", "width", "b_title", "b_top", "b_rel"] if c in d]
    g = d.groupby(["split", "sd"])[cols].mean()
    val = g.loc["val"]
    sd_star = float((val.covered - 0.8).abs().idxmin())
    by_h = d[d.sd == sd_star].groupby(["split", "frac"])[cols].mean()
    res = {"league": lid, "strength_sd": sd_star, "n_val_seasons": len(lg.val_seasons), "n_test_seasons": len(lg.test_seasons),
           "by_sd": json.loads(g.reset_index().to_json(orient="records")),
           "chosen_by_horizon": json.loads(by_h.reset_index().to_json(orient="records"))}
    (OUT / f"{lid}_season_backtest.json").write_text(json.dumps(res, indent=2))
    print(f"[{lid}] strength_sd={sd_star}")
    print(g.round(3).to_string())
    return res


if __name__ == "__main__":
    for lid in [a for a in sys.argv[1:]] or list(LEAGUES):
        run(lid)
