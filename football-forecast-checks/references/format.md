# Input format for the local checker

Use a single UTF-8 JSON object with full precision probabilities between 0 and 1. The checker allows an absolute error of 0.000001 on sums. This synthetic two-club example is for the generic mode.

```json
{
  "as_of": "2026-08-20T12:00:00Z",
  "model_version": "example-v1",
  "simulation_count": 20000,
  "teams": [
    {"team_id": "A", "position_probabilities": [0.65, 0.35], "expected_points": 1.55, "p10": 0, "p90": 3},
    {"team_id": "B", "position_probabilities": [0.35, 0.65], "expected_points": 1.25, "p10": 0, "p90": 3}
  ],
  "fixtures": [
    {"fixture_id": "m1", "home_id": "A", "away_id": "B", "home_win": 0.45, "draw": 0.2, "away_win": 0.35}
  ]
}
```

The first probability is for first place. Include all clubs and all finishing positions. Both each club's row and each position's column must sum to 1. Use unique nonempty string IDs. Supply future fixtures, or an empty list at season end. The checker cannot know if a fixture was omitted. Compare the list against a separate schedule.

The Premier League flag also requires each of 20 teams to have numeric `title`, `top_four` and `relegation` probabilities matching first, the first four and the final three positions. These events should sum across clubs to 1, 4 and 3 respectively. Generic mode ignores these additional event fields. Neither mode validates a playoff bracket.

Exit code 0 means the structural and arithmetic checks passed. A failed check returns a nonzero exit code and identifies the first failure. Fix it and rerun. The example and all checker tests use synthetic data.
