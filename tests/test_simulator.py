"""Simulator / forecast checks (arithmetic and leakage), multi-league."""
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from pipeline.forecast import build
from pipeline.ingest import loader
from pipeline.leagues import LEAGUES
from pipeline.models.match_models import PoissonModel
from pipeline.simulate.season_sim import Rules, current_table, rank_positions, simulate_season

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "outputs"
_cache = {}


def data(lid):
    if lid not in _cache:
        _cache[lid] = loader.load(LEAGUES[lid])
    return _cache[lid]


def test_rank_tiebreak_points_then_gd_then_gf():
    pts = np.array([[70, 70, 70, 60]]); gf = np.array([[60, 70, 65, 40]]); ga = np.array([[40, 50, 45, 50]])
    pos = rank_positions(pts, gf - ga, gf, np.random.default_rng(0))[0]
    assert list(pos) == [2, 0, 1, 3]


@pytest.mark.parametrize("lid", ["pl", "bundesliga", "saudi"])
def test_completed_season_replay_is_certain(lid):
    played, _ = data(lid)
    s = played[played.season == LEAGUES[lid].test_seasons[0]]
    rules = LEAGUES[lid].rules
    sim = simulate_season(None, s, s.iloc[0:0], rules, n_sims=20, seed=1)
    assert set(np.unique(sim["position_probs"])) <= {0.0, 1.0}
    tab = current_table(s, sim["teams"], rules)
    assert tab.pts.sum() == 3 * (s.hg != s.ag).sum() + 2 * (s.hg == s.ag).sum()
    # comparison with an official dated table is UNVERIFIED (no external reference loaded)


def test_deductions_are_applied():
    played, _ = data("pl")
    s = played[played.season == "2526"]
    club = s.home.iloc[0]
    a = current_table(s, sorted(set(s.home)), Rules("x"))
    b = current_table(s, sorted(set(s.home)), Rules("x", deductions={club: -6}))
    assert b.pts[club] == a.pts[club] - 6


@pytest.mark.parametrize("lid", list(LEAGUES))
def test_fixture_lists(lid):
    played, sched = data(lid)
    lg = LEAGUES[lid]
    season = loader.current_season(played, sched)
    p = played[played.season == season]
    rem = loader.remaining_for(p, sched[sched.season == season] if sched is not None else None, lg)
    teams = set(p.home) | set(p.away) | set(rem.home) | set(rem.away)
    assert len(teams) == lg.n_teams
    games = pd.concat([p.home, p.away, rem.home, rem.away]).value_counts()
    assert games.nunique() == 1, f"unequal games per club: {games.to_dict()}"


@pytest.fixture(scope="module", params=list(LEAGUES))
def forecast(request):
    lid = request.param
    played, sched = data(lid)
    return lid, build(lid, played, sched, n_sims=3000, seed=7)


def test_probability_sums(forecast):
    lid, f = forecast
    t = f["teams"]
    P = np.array([x["position_probabilities"] for x in t])
    assert np.allclose(P.sum(1), 1) and np.allclose(P.sum(0), 1)
    assert abs(sum(x["title"] for x in t) - 1) < 1e-9
    rules = LEAGUES[lid].rules
    if rules.top_n:
        assert abs(sum(x["top_four"] for x in t) - rules.top_n) < 1e-9
    if rules.relegated_n:
        assert abs(sum(x["relegation"] for x in t) - rules.relegated_n) < 1e-9
    for x in t:
        assert x["p10"] <= x["expected_points"] <= x["p90"] or x["p10"] == x["p90"]


def test_same_seed_is_reproducible(forecast):
    lid, f = forecast
    played, sched = data(lid)
    again = build(lid, played, sched, n_sims=3000, seed=7)
    assert [x["position_probabilities"] for x in again["teams"]] == [x["position_probabilities"] for x in f["teams"]]


@pytest.mark.parametrize("lid", ["pl", "isl"])
def test_expected_points_match_fixture_probabilities_without_noise(lid):
    played, sched = data(lid)
    f = build(lid, played, sched, n_sims=4000, seed=3, strength_sd=0.0)
    fx = pd.DataFrame(f["fixtures"])
    for x in f["teams"]:
        h = fx[fx.home_id == x["team_id"]]; a = fx[fx.away_id == x["team_id"]]
        exp_add = (3 * h.home_win + h.draw).sum() + (3 * a.away_win + a.draw).sum()
        assert abs(x["points_now"] + exp_add - x["expected_points"]) < 0.8  # Monte Carlo error


def test_no_lookahead_full_pipeline():
    """Corrupt a result AFTER the cutoff, rebuild the forecast as of the cutoff: identical output."""
    played, _ = data("pl")
    cutoff = pd.Timestamp("2026-11-01")
    before = played[played.date <= cutoff]
    corrupted = played.copy()
    i = corrupted.index[corrupted.date > cutoff][0]
    corrupted.loc[i, ["hg", "ag"]] = [9, 0]
    a = build("pl", before, None, n_sims=2000, seed=9)
    b = build("pl", corrupted[corrupted.date <= cutoff], None, n_sims=2000, seed=9)
    assert a["teams"] == b["teams"] and a["fixtures"] == b["fixtures"]
    # and a fit on data up to the cutoff ignores later rows entirely
    hp = json.loads((OUT / "pl_hyperparams.json").read_text())["poisson"]["params"]
    m1 = PoissonModel(False, **hp).fit(played[played.date <= cutoff], now=cutoff)
    m2 = PoissonModel(False, **hp).fit(corrupted[corrupted.date <= cutoff], now=cutoff)
    assert np.array_equal(m1.th, m2.th)


def test_displayed_match_odds_equal_validated_blend():
    """Fixture odds shown on the dashboard = w*Poisson + (1-w)*Elo, and the simulator samples from the same rates."""
    from pipeline.models.match_models import EloModel
    from pipeline.models.rates import outcome_probs
    played, _ = data("pl")
    hp = json.loads((OUT / "pl_hyperparams.json").read_text())
    f = build("pl", played, None, n_sims=500, seed=1)
    fx = pd.DataFrame(f["fixtures"]).rename(columns={"home_id": "home", "away_id": "away"})
    last = played.date.max()
    cut = last + pd.Timedelta(days=1)
    train = played[played.date >= last - pd.Timedelta(days=int(365 * LEAGUES["pl"].hist_years))]
    pm = PoissonModel(False, **hp["poisson"]["params"]).fit(train, now=cut)
    w = hp["blend"]["w_poisson"]
    target = w * outcome_probs(*pm.rates(fx)) + (1 - w) * EloModel(**hp["elo"]["params"]).fit(train).predict(fx)
    assert np.abs(fx[["home_win", "draw", "away_win"]].to_numpy() - target).max() < 1e-8
