"""Scorer projection arithmetic and club-name mapping (synthetic inputs, labelled as such)."""
import numpy as np
import pandas as pd

from pipeline.players.live import map_teams
from pipeline.players.scorer_model import project


def _synthetic():
    # SYNTHETIC test data: 30 players, 3 clubs, 15 played / 23 left
    rng = np.random.default_rng(0)
    return pd.DataFrame({"player_id": [str(i) for i in range(30)], "name": [f"P{i}" for i in range(30)],
                         "team": [f"T{i % 3}" for i in range(30)], "goals": rng.integers(0, 14, 30),
                         "n": 15, "left": 23})


def test_top_scorer_probabilities_sum_to_one_and_finals_never_drop():
    tab, sims = project(_synthetic(), b=16, n_sims=5000)
    assert abs(tab.p_top.sum() - 1) < 1e-9
    assert (sims >= tab.goals.to_numpy()).all()
    assert (tab.p10 <= tab.expected).all() and (tab.expected <= tab.p90).all()


def test_season_over_means_no_more_goals():
    cur = _synthetic().assign(left=0)
    tab, _ = project(cur, b=16, n_sims=2000)
    assert np.allclose(tab.expected, tab.goals)


def test_shrinkage_pulls_hot_starts_towards_pool():
    cur = _synthetic()
    pace, _ = project(cur, b=0, n_sims=20000, seed=1)
    shrunk, _ = project(cur, b=32, n_sims=20000, seed=1)
    top = pace.goals.idxmax()
    assert shrunk.expected[top] < pace.expected[top]


def test_laliga_names_map_one_to_one():
    espn = ["Alavés", "Athletic Club", "Atlético Madrid", "Barcelona", "Celta Vigo", "Deportivo", "Elche", "Espanyol",
            "Getafe", "Levante", "Málaga", "Osasuna", "Racing Santander", "Rayo Vallecano", "Real Betis", "Real Madrid",
            "Real Sociedad", "Sevilla", "Valencia", "Villarreal"]
    model = ["Alaves", "Ath Bilbao", "Ath Madrid", "Barcelona", "Betis", "Celta", "Elche", "Espanol", "Getafe", "La Coruna",
             "Levante", "Malaga", "Osasuna", "Real Madrid", "Santander", "Sevilla", "Sociedad", "Valencia", "Vallecano", "Villarreal"]
    m = map_teams(espn, model)
    assert len(set(m.values())) == 20 and m["Atlético Madrid"] == "Ath Madrid" and m["Deportivo"] == "La Coruna"
