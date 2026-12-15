"""Top-scorer projection: shrunk scoring pace, simulated to the end of the season.

Each candidate's goals per club match so far, g / n, is treated as uncertain: its rate follows a
Gamma(g + m*b, n + b) posterior, where m is the candidates' pooled rate and b (prior strength, in club
matches) is tuned on validation seasons. b = 0 is the plain pace baseline (rate fixed at g / n).
Remaining goals ~ Poisson(rate * club matches left). Penalties count; own goals do not.

Not modelled (no permitted data): injuries, suspensions, minutes, transfers after the cutoff. Those
are absorbed only to the extent that past availability is reflected in goals per club match.
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def project(cur: pd.DataFrame, b: float, n_sims: int = 20000, seed: int = 7, max_candidates: int = 150) -> tuple[pd.DataFrame, np.ndarray]:
    """cur: player_id, name, team, goals, n (club matches played), left (club matches remaining).

    Returns (table with expected/p10/p90/p_top, simulated finals [sims x players]).
    """
    c = cur[cur.goals > 0].sort_values("goals", ascending=False).head(max_candidates).reset_index(drop=True)
    rng = np.random.default_rng(seed)
    g, n, left = c.goals.to_numpy(float), np.maximum(c.n.to_numpy(float), 1), c.left.to_numpy(float)
    m = g.sum() / n.sum()
    if b > 0:
        lam = rng.gamma(g + m * b, 1.0 / (n + b), size=(n_sims, len(c)))
    else:
        lam = np.broadcast_to(g / n, (n_sims, len(c)))
    final = g + rng.poisson(lam * left)
    top = final.max(axis=1, keepdims=True)
    win = final == top
    share = win / win.sum(axis=1, keepdims=True)          # tied winners share the award
    c["expected"] = final.mean(axis=0)
    c["p10"], c["p90"] = np.percentile(final, 10, axis=0), np.percentile(final, 90, axis=0)
    c["p_top"] = share.mean(axis=0)
    return c, final


def state_at(goals: pd.DataFrame, team_matches: pd.DataFrame, season: str, cutoff: pd.Timestamp) -> pd.DataFrame:
    """Scorer state from dated events before `cutoff`; each player's club = the club he last scored for."""
    gs = goals[(goals.season == season) & ~goals.own_goal]
    tm = team_matches[team_matches.season == season]
    before, after = gs[gs.date < cutoff], tm[tm.date >= cutoff]
    played = tm[tm.date < cutoff].groupby("team").size()
    left = after.groupby("team").size()
    cur = before.sort_values("date").groupby("player_id").agg(name=("name", "last"), team=("team", "last"), goals=("name", "size")).reset_index()
    cur["n"] = cur.team.map(played).fillna(0)
    cur["left"] = cur.team.map(left).fillna(0)
    return cur
