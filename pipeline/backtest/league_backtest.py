"""Per-league walk-forward tuning + held-out evaluation of match models.

Protocol (no look-ahead): predictions for a 14-day block use a model fitted on matches dated before
the block. Hyperparameters are chosen on the league's VALIDATION seasons only (coordinate search),
then frozen and scored once on the TEST season(s). Results -> data/outputs/<league>_backtest.json
"""
from __future__ import annotations

import itertools
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

from pipeline.backtest.run import block_bootstrap, market_probs, metrics, outcome
from pipeline.ingest import loader
from pipeline.leagues import LEAGUES, League
from pipeline.models.match_models import BlendModel, EloModel, FrequencyModel, PoissonModel

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data" / "outputs"
BLOCK_DAYS = 14


def walk_forward(make_model, data, seasons, hist_years):
    out = []
    for s in seasons:
        ds = data[data.season == s]
        k = ((ds.date - ds.date.min()).dt.days // BLOCK_DAYS).to_numpy()
        model = make_model()
        for b in np.unique(k):
            blk = ds[k == b]
            t0 = blk.date.min()
            train = data[(data.date < t0) & (data.date >= t0 - pd.Timedelta(days=int(365 * hist_years)))]
            model.fit(train, now=t0)
            out.append(pd.DataFrame(model.predict(blk), index=blk.index, columns=["pH", "pD", "pA"]))
    return pd.concat(out).sort_index()


def ll_of(p, y):
    return metrics(np.asarray(p), y)["log_loss"]


def tune(lg: League, data, log=print):
    vmask = data.season.isin(lg.val_seasons)
    y = outcome(data[vmask])
    has_shots = data.loc[vmask, "hst"].notna().mean() > 0.9
    wf = lambda mk: walk_forward(mk, data, list(lg.val_seasons), lg.hist_years)
    res = {}
    # --- Poisson: coordinate search
    p = dict(xi=1.0, lam=1.0, newcomer=0.15, shots_b=0.0)
    cache = {}

    def score(pp):
        key = tuple(sorted(pp.items()))
        if key not in cache:
            pr = wf(lambda: PoissonModel(False, **pp))
            cache[key] = (ll_of(pr, y), pr)
        return cache[key][0]

    def best():
        return dict(min(((v[0], dict(k)) for k, v in cache.items()), key=lambda t: t[0])[1])

    def line(param, grid, step, floor=0.0):
        """Score a grid for one parameter; keep stepping outward (either side) while the best sits on an edge."""
        nonlocal p
        for v in grid:
            score({**p, param: v})
        p = best()
        for _ in range(4):
            if p[param] >= max(grid) - 1e-9:
                nxt = round(p[param] + step, 3)
            elif p[param] <= min(grid) + 1e-9 and p[param] > floor + 1e-9:
                nxt = round(max(floor, p[param] / 3 if param == "lam" else p[param] - step), 3)
            else:
                break
            if nxt in grid:
                break
            grid = grid + [nxt]
            score({**p, param: nxt})
            p = best()

    for xi, lam in itertools.product([0.5, 1.0, 1.5], [0.3, 1.0, 3.0]):
        score({**p, "xi": xi, "lam": lam})
    p = best()
    line("xi", [0.5, 1.0, 1.5], 0.25, floor=0.1)
    line("newcomer", [0.0, 0.15, 0.3, 0.45], 0.15)
    if has_shots:
        line("shots_b", [0.0, 0.2, 0.4, 0.6], 0.2)
        p["shots_b"] = min(p["shots_b"], 1.0)
    line("lam", [0.3, 1.0, 3.0], 2.0, floor=0.01)
    best_ll, best_pred = cache[tuple(sorted(p.items()))]
    res["poisson"] = {"params": p, "val_log_loss": best_ll}
    log(f"  poisson {p} val {best_ll:.4f} ({len(cache)} configs)")
    # --- Elo
    best = None
    for k_, home, c in itertools.product([15, 25, 40, 60], [50, 75, 100], [0.5, 0.6, 0.7]):
        pr = wf(lambda: EloModel(k=k_, home=home, c=c))
        ll = ll_of(pr, y)
        if best is None or ll < best[0]:
            best = (ll, dict(k=k_, home=home, c=c), pr)
    res["elo"] = {"params": best[1], "val_log_loss": best[0]}
    log(f"  elo {best[1]} val {best[0]:.4f}")
    # --- blend weight on cached validation predictions (weight on Poisson)
    bw = min(((ll_of(w * best_pred.to_numpy() + (1 - w) * best[2].to_numpy(), y), w) for w in np.linspace(0, 1, 11)))
    res["blend"] = {"w_poisson": float(bw[1]), "val_log_loss": float(bw[0])}
    log(f"  blend w={bw[1]:.1f} val {bw[0]:.4f}")
    res["v1_reference"] = {"params": dict(xi=1.0, lam=1.0, newcomer=0.0, shots_b=0.0)}
    return res


def calibration(p, y, bins=10):
    """Pooled one-vs-rest reliability over H/D/A: mean predicted vs observed frequency per bin."""
    pp = np.asarray(p).ravel()
    oo = np.eye(3)[y].ravel()
    edges = np.linspace(0, 1, bins + 1)
    out = []
    for lo, hi in zip(edges[:-1], edges[1:]):
        m = (pp >= lo) & (pp < hi if hi < 1 else pp <= hi)
        if m.sum():
            out.append({"lo": float(lo), "hi": float(hi), "n": int(m.sum()), "mean_pred": float(pp[m].mean()), "observed": float(oo[m].mean())})
    return out


def evaluate(lg: League, data, hp, seasons):
    ds = data[data.season.isin(seasons)]
    y = outcome(ds)
    P = hp["poisson"]["params"]
    preds = {
        "frequency": walk_forward(FrequencyModel, data, seasons, lg.hist_years),
        "elo": walk_forward(lambda: EloModel(**hp["elo"]["params"]), data, seasons, lg.hist_years),
        "poisson_v1": walk_forward(lambda: PoissonModel(False, **hp["v1_reference"]["params"]), data, seasons, lg.hist_years),
        "poisson_tuned": walk_forward(lambda: PoissonModel(False, **P), data, seasons, lg.hist_years),
    }
    w = hp["blend"]["w_poisson"]
    preds["blend"] = w * preds["poisson_tuned"] + (1 - w) * preds["elo"]
    groups = ((ds.date - ds.date.min()).dt.days // 7).to_numpy()
    rows, lls = {}, {}
    for name, p in preds.items():
        m = metrics(p.to_numpy(), y)
        lls[name] = m.pop("_ll")
        rows[name] = m
    has_mkt = ds[["PSCH", "PSCD", "PSCA"]].notna().all(axis=1).to_numpy()
    diffs = {}
    for a in ("elo", "poisson_v1", "poisson_tuned", "blend"):
        diffs[f"{a}_vs_frequency"] = block_bootstrap(lls[a], lls["frequency"], groups)
    diffs["poisson_tuned_vs_v1"] = block_bootstrap(lls["poisson_tuned"], lls["poisson_v1"], groups)
    diffs["poisson_tuned_vs_elo"] = block_bootstrap(lls["poisson_tuned"], lls["elo"], groups)
    diffs["blend_vs_poisson_tuned"] = block_bootstrap(lls["blend"], lls["poisson_tuned"], groups)
    diffs["blend_vs_elo"] = block_bootstrap(lls["blend"], lls["elo"], groups)
    if has_mkt.sum() >= 50:
        mp = market_probs(ds[has_mkt])
        m = metrics(mp, y[has_mkt]); mll = m.pop("_ll")
        rows["market_closing_hindsight"] = m
        diffs["poisson_tuned_vs_market_same_matches"] = block_bootstrap(lls["poisson_tuned"][has_mkt], mll, groups[has_mkt])
        diffs["blend_vs_market_same_matches"] = block_bootstrap(lls["blend"][has_mkt], mll, groups[has_mkt])
    return {"seasons": list(seasons), "metrics": rows, "log_loss_diff": {k: list(v) for k, v in diffs.items()},
            "calibration_poisson_tuned": calibration(preds["poisson_tuned"].to_numpy(), y),
            "calibration_blend": calibration(preds["blend"].to_numpy(), y)}


def run_league(lid: str, retune=False):
    lg = LEAGUES[lid]
    played, _ = loader.load(lg)
    played = played.sort_values(["date", "home"]).reset_index(drop=True)
    hp_path = OUT / f"{lid}_hyperparams.json"
    t = time.time()
    if hp_path.exists() and not retune:
        hp = json.loads(hp_path.read_text())
    else:
        print(f"[{lid}] tuning on {lg.val_seasons}", flush=True)
        hp = tune(lg, played)
        hp_path.write_text(json.dumps(hp, indent=2))
    rep = {"league": lid, "hyperparameters": hp,
           "validation": evaluate(lg, played, hp, list(lg.val_seasons)),
           "test": evaluate(lg, played, hp, list(lg.test_seasons))}
    (OUT / f"{lid}_backtest.json").write_text(json.dumps(rep, indent=2))
    tm = rep["test"]["metrics"]
    print(f"[{lid}] TEST {lg.test_seasons} ({time.time()-t:.0f}s)")
    print(pd.DataFrame(tm).T[["n", "log_loss", "brier", "rps"]].round(4).to_string())
    for k, (m, lo, hi) in rep["test"]["log_loss_diff"].items():
        print(f"   {k}: {m:+.4f} [{lo:+.4f}, {hi:+.4f}]")
    return rep


if __name__ == "__main__":
    ids = [a for a in sys.argv[1:] if not a.startswith("--")] or list(LEAGUES)
    for lid in ids:
        run_league(lid, retune="--retune" in sys.argv)
