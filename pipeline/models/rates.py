"""Fixture goal rates used by the simulator and the displayed match odds.

The tuned Poisson model gives goal rates (lh, la). When the league's validated blend weight w < 1,
the target home/away-win probabilities are w*Poisson + (1-w)*Elo; the rates are then adjusted per
fixture (Newton on log-rates) so an independent Poisson with the adjusted rates reproduces the blended
home-win and away-win probabilities. Simulated scores and displayed odds therefore come from the same
numbers. Everything is fitted only on `train` (data before the forecast cutoff).
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.special import gammaln

from pipeline.models.match_models import MAXG, EloModel, PoissonModel

G = np.arange(MAXG + 1)


def outcome_probs(lh, la):
    ph = np.exp(G[None, :] * np.log(lh[:, None]) - lh[:, None] - gammaln(G + 1)[None, :])
    pa = np.exp(G[None, :] * np.log(la[:, None]) - la[:, None] - gammaln(G + 1)[None, :])
    grid = ph[:, :, None] * pa[:, None, :]
    grid /= grid.sum(axis=(1, 2), keepdims=True)
    i, j = np.indices((MAXG + 1, MAXG + 1))
    h = (grid * (i > j)).sum(axis=(1, 2))
    d = (grid * (i == j)).sum(axis=(1, 2))
    return np.stack([h, d, 1 - h - d], axis=1)


def match_rates(lh, la, target, iters=30, tol=1e-9):
    """Adjust (lh, la) so Poisson P(home win), P(away win) equal target[:,0], target[:,2]."""
    x = np.log(np.stack([lh, la], 1))
    eps = 1e-5
    for _ in range(iters):
        p = outcome_probs(np.exp(x[:, 0]), np.exp(x[:, 1]))
        r = np.stack([p[:, 0] - target[:, 0], p[:, 2] - target[:, 2]], 1)
        if np.abs(r).max() < tol:
            break
        J = np.empty((len(x), 2, 2))
        for k in range(2):
            xe = x.copy(); xe[:, k] += eps
            pe = outcome_probs(np.exp(xe[:, 0]), np.exp(xe[:, 1]))
            J[:, 0, k] = (pe[:, 0] - p[:, 0]) / eps
            J[:, 1, k] = (pe[:, 2] - p[:, 2]) / eps
        step = np.linalg.solve(J, r[:, :, None])[:, :, 0]
        x = x - np.clip(step, -0.5, 0.5)
    return np.exp(x[:, 0]), np.exp(x[:, 1])


def fixture_model(train: pd.DataFrame, hp: dict, now):
    """Fit the frozen tuned models on `train`; return a callable fixtures -> (lh, la, probs)."""
    pm = PoissonModel(False, **hp["poisson"]["params"]).fit(train, now=now)
    w = float(hp.get("blend", {}).get("w_poisson", 1.0))
    elo = EloModel(**hp["elo"]["params"]).fit(train) if w < 1 else None

    def rates(fixtures: pd.DataFrame):
        if len(fixtures) == 0:
            return np.zeros(0), np.zeros(0), np.zeros((0, 3))
        lh, la = pm.rates(fixtures)
        if elo is not None:
            target = w * outcome_probs(lh, la) + (1 - w) * elo.predict(fixtures)
            lh, la = match_rates(lh, la, target)
        return lh, la, outcome_probs(lh, la)

    return pm, rates, w
