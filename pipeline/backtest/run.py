"""Shared backtest helpers (metrics, market de-margining, block bootstrap).

The original PL-only v1 backtest main() below is superseded by league_backtest.py; it still works
only with v1 hyperparameter files (keys elo/poisson/dixon_coles).

Walk-forward backtest of match models on the Premier League (v1).

Protocol (no look-ahead):
  * every prediction for a match in block B (14-day window) uses a model fitted only
    on matches with date < start of B;
  * hyperparameters are tuned on VALIDATION seasons only (2022-23..2024-25), then frozen;
  * TEST season 2025-26 is scored once with the frozen settings;
  * 2026-27 to date is reported as an extra, later out-of-sample slice.
Market benchmark: Pinnacle closing odds with the margin removed (hindsight benchmark).
"""
from __future__ import annotations

import itertools
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

from pipeline.models.match_models import EloModel, FrequencyModel, PoissonModel

ROOT = Path(__file__).resolve().parents[2]
VAL = ["2223", "2324", "2425"]
TEST = ["2526"]
LIVE = ["2627"]
BLOCK_DAYS = 14
HIST_YEARS = 7  # training window cap (time decay makes older data negligible)


def outcome(df):
    return np.where(df.hg > df.ag, 0, np.where(df.hg == df.ag, 1, 2))


def blocks(df_season):
    start = df_season.date.min()
    k = ((df_season.date - start).dt.days // BLOCK_DAYS).to_numpy()
    return k


def walk_forward(make_model, data: pd.DataFrame, seasons: list[str]) -> pd.DataFrame:
    """Return rows of out-of-sample probabilities for the given seasons."""
    out = []
    for s in seasons:
        ds = data[data.season == s]
        k = blocks(ds)
        model = make_model()
        for b in np.unique(k):
            blk = ds[k == b]
            t0 = blk.date.min()
            train = data[(data.date < t0) & (data.date >= t0 - pd.Timedelta(days=365 * HIST_YEARS))]
            if isinstance(model, PoissonModel):
                model.fit(train, now=t0)
            else:
                model.fit(train)
            p = model.predict(blk)
            out.append(pd.DataFrame(p, index=blk.index, columns=["pH", "pD", "pA"]))
    return pd.concat(out).sort_index()


def metrics(p: np.ndarray, y: np.ndarray) -> dict:
    p = np.clip(p, 1e-9, 1)
    p = p / p.sum(1, keepdims=True)
    onehot = np.eye(3)[y]
    ll = -np.log(p[np.arange(len(y)), y])
    brier = ((p - onehot) ** 2).sum(1)
    cp, co = np.cumsum(p, 1)[:, :2], np.cumsum(onehot, 1)[:, :2]
    rps = ((cp - co) ** 2).sum(1) / 2
    return {"n": int(len(y)), "log_loss": float(ll.mean()), "brier": float(brier.mean()), "rps": float(rps.mean()),
            "_ll": ll}


def market_probs(df: pd.DataFrame):
    odds = df[["PSCH", "PSCD", "PSCA"]].to_numpy(dtype=float)
    inv = 1 / odds
    return inv / inv.sum(1, keepdims=True)  # remove margin: normalise inverse prices


def block_bootstrap(ll_a, ll_b, groups, n=4000, seed=0):
    """Mean(ll_a - ll_b) with 95% CI, resampling whole matchweek-blocks."""
    rng = np.random.default_rng(seed)
    ug = np.unique(groups)
    diff_by_g = np.array([(ll_a[groups == g] - ll_b[groups == g]).sum() for g in ug])
    cnt = np.array([(groups == g).sum() for g in ug])
    m = []
    for _ in range(n):
        s = rng.integers(0, len(ug), len(ug))
        m.append(diff_by_g[s].sum() / cnt[s].sum())
    return float((ll_a - ll_b).mean()), float(np.percentile(m, 2.5)), float(np.percentile(m, 97.5))


def tune(data):
    """Choose hyperparameters on validation seasons only."""
    mask = data.season.isin(VAL)
    y = outcome(data[mask])
    res = {}
    t = time.time()
    best = None
    for k, c, home in itertools.product([10, 20, 30], [0.45, 0.6], [50, 75]):
        p = walk_forward(lambda: EloModel(k=k, c=c, home=home), data, VAL)
        ll = metrics(p.to_numpy(), y)["log_loss"]
        if best is None or ll < best[0]:
            best = (ll, dict(k=k, c=c, home=home))
    res["elo"] = {"params": best[1], "val_log_loss": best[0]}
    print("elo tuned", res["elo"], f"{time.time()-t:.0f}s", flush=True)
    for dc in (False, True):
        best = None
        for xi, lam in itertools.product([0.2, 0.5, 1.0], [1.0, 3.0, 8.0]):
            p = walk_forward(lambda: PoissonModel(dixon_coles=dc, xi=xi, lam=lam), data, VAL)
            ll = metrics(p.to_numpy(), y)["log_loss"]
            print(" ", "dc" if dc else "poisson", xi, lam, round(ll, 4), flush=True)
            if best is None or ll < best[0]:
                best = (ll, dict(xi=xi, lam=lam))
        res["dixon_coles" if dc else "poisson"] = {"params": best[1], "val_log_loss": best[0]}
    return res


def evaluate(data, hp, seasons, label):
    ds = data[data.season.isin(seasons)]
    y = outcome(ds)
    preds = {
        "frequency": walk_forward(FrequencyModel, data, seasons),
        "elo": walk_forward(lambda: EloModel(**hp["elo"]["params"]), data, seasons),
        "poisson": walk_forward(lambda: PoissonModel(False, **hp["poisson"]["params"]), data, seasons),
        "dixon_coles": walk_forward(lambda: PoissonModel(True, **hp["dixon_coles"]["params"]), data, seasons),
    }
    has_mkt = ds[["PSCH", "PSCD", "PSCA"]].notna().all(axis=1).to_numpy()
    groups = ((ds.date - ds.date.min()).dt.days // 7).to_numpy()
    rows, lls = {}, {}
    for name, p in preds.items():
        m = metrics(p.to_numpy(), y)
        lls[name] = m.pop("_ll")
        rows[name] = m
    mk = None
    if has_mkt.any():
        m = metrics(market_probs(ds[has_mkt]), y[has_mkt])
        m.pop("_ll")
        mk = m
        rows["market_closing_(hindsight)"] = m
    cmp = {}
    for a in ("elo", "poisson", "dixon_coles"):
        cmp[f"{a}_minus_frequency"] = block_bootstrap(lls[a], lls["frequency"], groups)
    cmp["dixon_coles_minus_elo"] = block_bootstrap(lls["dixon_coles"], lls["elo"], groups)
    cmp["dixon_coles_minus_poisson"] = block_bootstrap(lls["dixon_coles"], lls["poisson"], groups)
    if has_mkt.any():
        mll = -np.log(np.clip(market_probs(ds[has_mkt])[np.arange(has_mkt.sum()), y[has_mkt]], 1e-9, 1))
        cmp["dixon_coles_minus_market"] = block_bootstrap(lls["dixon_coles"][has_mkt], mll, groups[has_mkt])
    print(f"\n== {label}: seasons {seasons}")
    print(pd.DataFrame(rows).T.round(4).to_string())
    print("log-loss differences (negative = first is better), mean [95% block-bootstrap CI]:")
    for k, (m, lo, hi) in cmp.items():
        print(f"  {k}: {m:+.4f} [{lo:+.4f}, {hi:+.4f}]")
    return {"seasons": seasons, "metrics": rows, "log_loss_diff": {k: list(v) for k, v in cmp.items()}}, preds


def main():
    data = pd.read_csv(ROOT / "data" / "processed" / "pl_matches.csv", parse_dates=["date"], dtype={"season": str})
    data = data.sort_values(["date", "home"]).reset_index(drop=True)
    hp_path = ROOT / "data" / "outputs" / "pl_hyperparams.json"
    hp_path.parent.mkdir(parents=True, exist_ok=True)
    if hp_path.exists() and "--retune" not in sys.argv:
        hp = json.loads(hp_path.read_text())
    else:
        hp = tune(data)
        hp_path.write_text(json.dumps(hp, indent=2))
    print("frozen hyperparameters:", json.dumps(hp))
    report = {"hyperparameters": hp}
    report["validation"], _ = evaluate(data, hp, VAL, "VALIDATION (used for tuning; optimistic)")
    report["test"], preds = evaluate(data, hp, TEST, "TEST 2025-26 (held out)")
    report["live_2026_27_to_date"], _ = evaluate(data, hp, LIVE, "2026-27 to date (later slice)")
    # save test predictions for calibration plots
    pr = preds["dixon_coles"].join(data[["match_id", "hg", "ag"]])
    pr.to_csv(ROOT / "data" / "outputs" / "pl_test_predictions_dc.csv", index=False)
    (ROOT / "data" / "outputs" / "pl_backtest_report.json").write_text(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
