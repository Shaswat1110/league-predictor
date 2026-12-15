"""Monte Carlo season simulator for a single-table league.

Starts from the played results, simulates every remaining fixture exactly once per
simulated season, applies the season's rules, and returns finishing-position counts.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from pipeline.models.match_models import MAXG, PoissonModel



@dataclass(frozen=True)
class Rules:
    """League rules, stored per competition AND season (see RULES)."""
    name: str
    win: int = 3
    draw: int = 1
    top_n: int = 4          # 'top four' event
    relegated_n: int = 3    # bottom places
    deductions: dict = field(default_factory=dict)  # club -> points (negative = deducted)
    # tie-break after points: goal difference, goals for, then random (head-to-head ignored; documented)


RULES = {
    ("PL", "2526"): Rules("Premier League 2025-26"),
    ("PL", "2627"): Rules("Premier League 2026-27"),  # no deductions known as of 2026-12-15 (UNVERIFIED)
}
for _s in ("1415", "1516", "1617", "1718", "1819", "1920", "2021", "2122", "2223", "2324", "2425"):
    RULES[("PL", _s)] = Rules(f"Premier League {_s}")


def current_table(played: pd.DataFrame, teams: list[str], rules: Rules) -> pd.DataFrame:
    t = pd.DataFrame(0, index=teams, columns=["played", "pts", "gf", "ga"])
    for r in played.itertuples():
        for team, f, a in ((r.home, r.hg, r.ag), (r.away, r.ag, r.hg)):
            t.loc[team, "played"] += 1
            t.loc[team, "gf"] += f
            t.loc[team, "ga"] += a
            t.loc[team, "pts"] += rules.win if f > a else rules.draw if f == a else 0
    for club, d in rules.deductions.items():
        t.loc[club, "pts"] += d
    t["gd"] = t.gf - t.ga
    return t


def rank_positions(pts, gd, gf, rng) -> np.ndarray:
    """pts/gd/gf: (n_sims, n_teams). Returns position (0=champion) per team per sim."""
    key = pts.astype(np.float64) * 1e8 + (gd + 1000) * 1e4 + gf + rng.random(pts.shape) * 0.5  # random final tie-break
    order = np.argsort(-key, axis=1, kind="stable")
    pos = np.empty_like(order)
    np.put_along_axis(pos, order, np.arange(pts.shape[1])[None, :].repeat(pts.shape[0], 0), axis=1)
    return pos


def _poisson_grid(lh, la):
    from scipy.special import gammaln
    g = np.arange(MAXG + 1)
    ph = np.exp(g[None, :] * np.log(lh[:, None]) - lh[:, None] - gammaln(g + 1)[None, :])
    pa = np.exp(g[None, :] * np.log(la[:, None]) - la[:, None] - gammaln(g + 1)[None, :])
    grid = ph[:, :, None] * pa[:, None, :]
    return grid / grid.sum(axis=(1, 2), keepdims=True)


def sample_scores(model, fixtures: pd.DataFrame, n_sims: int, rng, strength_sd: float = 0.0, rates=None):
    """Return home/away goals arrays (n_sims, n_fixtures).

    rates: optional precomputed (lh, la) per fixture (e.g. blend-adjusted); otherwise model.rates().
    """
    if rates is not None:
        lh, la = rates
        grid_fn = _poisson_grid
    else:
        lh, la = model.rates(fixtures)
        grid_fn = model.score_grid
    if strength_sd <= 0:  # exact score distribution
        grid = grid_fn(lh, la).reshape(len(fixtures), -1)
        cum = np.cumsum(grid, axis=1)
        u = rng.random((n_sims, len(fixtures)))
        idx = np.stack([np.searchsorted(cum[f], u[:, f]) for f in range(len(fixtures))], axis=1)
        idx = np.minimum(idx, grid.shape[1] - 1)
        return idx // (MAXG + 1), idx % (MAXG + 1)
    # joint rating uncertainty: one attack and one defence draw per club per simulated season
    teams = sorted(set(fixtures.home) | set(fixtures.away))
    ti = {t: i for i, t in enumerate(teams)}
    ea = rng.normal(0, strength_sd, (n_sims, len(teams)))
    ed = rng.normal(0, strength_sd, (n_sims, len(teams)))
    hi = fixtures.home.map(ti).to_numpy()
    ai = fixtures.away.map(ti).to_numpy()
    lam_h = lh[None, :] * np.exp(ea[:, hi] - ed[:, ai])
    lam_a = la[None, :] * np.exp(ea[:, ai] - ed[:, hi])
    return rng.poisson(lam_h), rng.poisson(lam_a)


def simulate_season(model, played: pd.DataFrame, remaining: pd.DataFrame, rules: Rules,
                    n_sims=20000, seed=20261215, strength_sd=0.0, rates=None) -> dict:
    teams = sorted(set(played.home) | set(played.away) | set(remaining.home) | set(remaining.away))
    base = current_table(played, teams, rules)
    ti = {t: i for i, t in enumerate(teams)}
    rng = np.random.default_rng(seed)
    pts = np.tile(base.pts.to_numpy(), (n_sims, 1)).astype(np.int64)
    gf = np.tile(base.gf.to_numpy(), (n_sims, 1)).astype(np.int64)
    ga = np.tile(base.ga.to_numpy(), (n_sims, 1)).astype(np.int64)
    if len(remaining):
        hg, ag = sample_scores(model, remaining, n_sims, rng, strength_sd, rates=rates)
        for f, r in enumerate(remaining.itertuples()):  # each fixture exactly once per simulated season
            h, a = ti[r.home], ti[r.away]
            pts[:, h] += np.where(hg[:, f] > ag[:, f], rules.win, np.where(hg[:, f] == ag[:, f], rules.draw, 0))
            pts[:, a] += np.where(ag[:, f] > hg[:, f], rules.win, np.where(hg[:, f] == ag[:, f], rules.draw, 0))
            gf[:, h] += hg[:, f]; ga[:, h] += ag[:, f]
            gf[:, a] += ag[:, f]; ga[:, a] += hg[:, f]
    pos = rank_positions(pts, gf - ga, gf, rng)
    n_t = len(teams)
    counts = np.zeros((n_t, n_t), dtype=np.int64)
    for t in range(n_t):
        counts[t] = np.bincount(pos[:, t], minlength=n_t)
    return {"teams": teams, "position_probs": counts / n_sims, "pts": pts, "pos": pos, "base": base,
            "n_sims": n_sims, "seed": seed}


def summarise(sim: dict, rules: Rules) -> pd.DataFrame:
    pp = sim["position_probs"]
    pts = sim["pts"]
    return pd.DataFrame({
        "team": sim["teams"],
        "played": sim["base"].played.to_numpy(),
        "points_now": sim["base"].pts.to_numpy(),
        "exp_points": pts.mean(0),
        "p10": np.percentile(pts, 10, axis=0),
        "p90": np.percentile(pts, 90, axis=0),
        "title": pp[:, 0],
        "top_four": pp[:, :rules.top_n].sum(1) if rules.top_n else np.nan,
        "relegation": pp[:, pp.shape[1] - rules.relegated_n:].sum(1) if rules.relegated_n else np.nan,
    }).sort_values("exp_points", ascending=False).reset_index(drop=True)
