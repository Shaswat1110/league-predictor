"""Match-outcome models: frequency baseline, draw-aware Elo, Poisson and Dixon-Coles.

Every model exposes fit(train_df) and predict(df) -> array (n,3) of [home, draw, away]
probabilities. fit() sees only rows it is given; callers enforce the time cutoff.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.optimize import minimize
from scipy.special import expit, gammaln

MAXG = 10  # score grid 0..MAXG; tail mass is folded into the grid by renormalising


class FrequencyModel:
    name = "frequency"

    def fit(self, train: pd.DataFrame, now=None):
        r = np.sign(train.hg - train.ag)
        self.p = np.array([(r == 1).mean(), (r == 0).mean(), (r == -1).mean()])
        return self

    def predict(self, df):
        return np.tile(self.p, (len(df), 1))


class EloModel:
    """Elo with home advantage; ordered-logit mapping gives a draw probability.

    P(H)=sigmoid(x-c), P(A)=sigmoid(-x-c), x=(Rh+H-Ra)/s. Ratings are rebuilt from
    the training rows in date order each fit (cheap, and guarantees no look-ahead).
    """
    name = "elo"

    def __init__(self, k=20.0, home=60.0, scale=200.0, c=0.55, revert=0.25):
        self.k, self.home, self.scale, self.c, self.revert = k, home, scale, c, revert

    def _probs(self, rh, ra):
        x = (rh + self.home - ra) / self.scale
        ph, pa = expit(x - self.c), expit(-x - self.c)
        return ph, 1 - ph - pa, pa

    def fit(self, train: pd.DataFrame, now=None):
        self.r: dict[str, float] = {}
        last_season = None
        for row in train.sort_values("date").itertuples():
            if last_season is not None and row.season != last_season:  # regress to mean between seasons
                for t in self.r:
                    self.r[t] = 1500 + (self.r[t] - 1500) * (1 - self.revert)
            last_season = row.season
            rh, ra = self.r.get(row.home, 1450.0), self.r.get(row.away, 1450.0)  # newcomers start low
            ph, pd_, pa = self._probs(rh, ra)
            s = 1.0 if row.hg > row.ag else 0.5 if row.hg == row.ag else 0.0
            e = ph + 0.5 * pd_
            self.r[row.home] = rh + self.k * (s - e)
            self.r[row.away] = ra - self.k * (s - e)
        return self

    def predict(self, df):
        out = []
        for row in df.itertuples():
            rh, ra = self.r.get(row.home, 1450.0), self.r.get(row.away, 1450.0)
            out.append(self._probs(rh, ra))
        return np.array(out)


def _tau(x, y, lh, la, rho):
    t = np.ones_like(lh)
    t = np.where((x == 0) & (y == 0), 1 - lh * la * rho, t)
    t = np.where((x == 0) & (y == 1), 1 + lh * rho, t)
    t = np.where((x == 1) & (y == 0), 1 + la * rho, t)
    t = np.where((x == 1) & (y == 1), 1 - rho, t)
    return t


class PoissonModel:
    """Attack/defence Poisson with time decay and ridge shrinkage.

    dixon_coles=False -> independent Poisson; True adds the low-score correlation rho.
    newcomer: teams with < NEW_MIN matches in the 400 days before `now` (e.g. promoted clubs) are
      shrunk toward attack=defence=-newcomer instead of 0; unseen teams are predicted at that prior.
    shots_b: fit target = (1-b)*goals + b*k*shots_on_target (k = league goals per shot on target in
      the training data); rows without shots use goals only. Quasi-Poisson likelihood.
    """
    NEW_MIN = 19

    def __init__(self, dixon_coles=True, xi=0.5, lam=2.0, newcomer=0.0, shots_b=0.0):
        self.dc, self.xi, self.lam = dixon_coles, xi, lam
        self.newcomer, self.shots_b = newcomer, shots_b
        self.name = "dixon_coles" if dixon_coles else "poisson"
        self._warm = None

    def _unpack(self, th, n):
        return th[:n], th[n:2 * n], th[2 * n], th[2 * n + 1], (th[2 * n + 2] if self.dc else 0.0)

    def fit(self, train: pd.DataFrame, now=None):
        now = train.date.max() if now is None else now
        self.teams = sorted(set(train.home) | set(train.away))
        idx = {t: i for i, t in enumerate(self.teams)}
        self.idx = idx
        n = len(self.teams)
        hi = train.home.map(idx).to_numpy()
        ai = train.away.map(idx).to_numpy()
        x = train.hg.to_numpy()
        y = train.ag.to_numpy()
        xt, yt = x.astype(float), y.astype(float)
        if self.shots_b > 0 and "hst" in train:
            hs, as_ = train.hst.to_numpy(float), train.ast.to_numpy(float)
            ok = ~(np.isnan(hs) | np.isnan(as_))
            if ok.sum() > 50:
                k = (x[ok].sum() + y[ok].sum()) / max(hs[ok].sum() + as_[ok].sum(), 1)
                b = self.shots_b
                xt = np.where(ok, (1 - b) * x + b * k * np.nan_to_num(hs), x)
                yt = np.where(ok, (1 - b) * y + b * k * np.nan_to_num(as_), y)
        age = (now - train.date).dt.days.to_numpy() / 365.25
        w = np.exp(-self.xi * age)
        recent = train[train.date >= now - pd.Timedelta(days=400)]
        cnt = pd.concat([recent.home, recent.away]).value_counts()
        centre = np.array([-self.newcomer if cnt.get(t, 0) < self.NEW_MIN else 0.0 for t in self.teams])
        self.centre = dict(zip(self.teams, centre))

        def nll(th):
            att, dfn, mu, h, rho = self._unpack(th, n)
            eh = mu + h + att[hi] - dfn[ai]
            ea = mu + att[ai] - dfn[hi]
            lh, la = np.exp(eh), np.exp(ea)
            ll = xt * eh - lh + yt * ea - la  # gammaln(target+1) is constant in theta
            gh, ga = xt - lh, yt - la  # d ll / d eta
            grho = 0.0
            if self.dc:
                t = _tau(x, y, lh, la, rho)
                if np.any(t <= 0):
                    return 1e10, np.zeros_like(th)
                ll = ll + np.log(t)
                m00, m01, m10, m11 = (x == 0) & (y == 0), (x == 0) & (y == 1), (x == 1) & (y == 0), (x == 1) & (y == 1)
                gh = gh + np.where(m00, -lh * la * rho / t, 0) + np.where(m01, lh * rho / t, 0)
                ga = ga + np.where(m00, -lh * la * rho / t, 0) + np.where(m10, la * rho / t, 0)
                grho = (w * (np.where(m00, -lh * la / t, 0) + np.where(m01, lh / t, 0)
                             + np.where(m10, la / t, 0) + np.where(m11, -1 / t, 0))).sum()
            f = -(w * ll).sum() + self.lam * (np.sum((att - centre) ** 2) + np.sum((dfn - centre) ** 2))
            wg_h, wg_a = w * gh, w * ga
            g_att = -(np.bincount(hi, wg_h, n) + np.bincount(ai, wg_a, n)) + 2 * self.lam * (att - centre)
            g_dfn = (np.bincount(ai, wg_h, n) + np.bincount(hi, wg_a, n)) + 2 * self.lam * (dfn - centre)
            g = np.concatenate([g_att, g_dfn, [-(wg_h + wg_a).sum(), -wg_h.sum()]])
            if self.dc:
                g = np.append(g, -grho)
            return f, g

        k = 2 * n + 2 + (1 if self.dc else 0)
        th0 = np.zeros(k)
        th0[:n], th0[n:2 * n] = centre, centre
        th0[2 * n] = 0.2
        th0[2 * n + 1] = 0.25
        if self._warm is not None and self._warm[0] == self.teams:
            th0 = self._warm[1].copy()
        bounds = [(None, None)] * (2 * n + 2) + ([(-0.3, 0.3)] if self.dc else [])
        res = minimize(nll, th0, jac=True, method="L-BFGS-B", bounds=bounds)
        self.th = res.x
        self._warm = (self.teams, res.x)
        self.att, self.dfn, self.mu, self.h, self.rho = self._unpack(res.x, n)
        return self

    def rates(self, df):
        nw = -self.newcomer
        att = np.array([self.att[self.idx[t]] if t in self.idx else nw for t in df.home])
        dh = np.array([self.dfn[self.idx[t]] if t in self.idx else nw for t in df.home])
        aa = np.array([self.att[self.idx[t]] if t in self.idx else nw for t in df.away])
        da = np.array([self.dfn[self.idx[t]] if t in self.idx else nw for t in df.away])
        return np.exp(self.mu + self.h + att - da), np.exp(self.mu + aa - dh)

    def score_grid(self, lh, la):
        """(n, MAXG+1, MAXG+1) joint score probabilities, renormalised to sum to 1."""
        g = np.arange(MAXG + 1)
        ph = np.exp(g[None, :] * np.log(lh[:, None]) - lh[:, None] - gammaln(g + 1)[None, :])
        pa = np.exp(g[None, :] * np.log(la[:, None]) - la[:, None] - gammaln(g + 1)[None, :])
        grid = ph[:, :, None] * pa[:, None, :]
        if self.dc:
            X, Y = np.meshgrid(g, g, indexing="ij")
            t = np.stack([_tau(X, Y, np.full(X.shape, a), np.full(X.shape, b), self.rho) for a, b in zip(lh, la)])
            grid = grid * t
        return grid / grid.sum(axis=(1, 2), keepdims=True)

    def predict(self, df):
        lh, la = self.rates(df)
        grid = self.score_grid(lh, la)
        i, j = np.indices((MAXG + 1, MAXG + 1))
        home = (grid * (i > j)).sum(axis=(1, 2))
        draw = (grid * (i == j)).sum(axis=(1, 2))
        return np.stack([home, draw, 1 - home - draw], axis=1)


class BlendModel:
    """Linear pool of two models' probabilities: w*A + (1-w)*B."""

    def __init__(self, a, b, w=0.5):
        self.a, self.b, self.w = a, b, w
        self.name = f"blend({a.name},{b.name})"

    def fit(self, train, now=None):
        self.a.fit(train, now=now)
        self.b.fit(train, now=now)
        return self

    def predict(self, df):
        return self.w * self.a.predict(df) + (1 - self.w) * self.b.predict(df)
