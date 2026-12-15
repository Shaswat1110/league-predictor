"""Validate one unrounded, single-table football forecast using the standard library."""
import argparse
import json
import math
import sys
from datetime import datetime
from pathlib import Path

TOLERANCE = 1e-6


def require(condition, message):
    if not condition:
        raise ValueError(message)


def number(value, label):
    require(type(value) in (int, float) and math.isfinite(value), f"{label} must be a finite number")
    return value


def probability(value, label):
    require(0 <= number(value, label) <= 1, f"{label} must be between 0 and 1")
    return value


def check_sum(values, expected, label):
    actual = math.fsum(values)
    require(abs(actual - expected) <= TOLERANCE, f"{label} equals {actual:.10g}, expected {expected:.10g}")


def identifier(value, label):
    require(isinstance(value, str) and value.strip() and value == value.strip(),
            f"{label} must be a nonempty string with no outer whitespace")
    return value


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, f"Duplicate JSON field {key}")
        result[key] = value
    return result


def validate(data, premier=False):
    require(isinstance(data, dict), "Expected a forecast object")
    date = identifier(data.get("as_of"), "as_of")
    try:
        cutoff = datetime.fromisoformat(date[:-1] + "+00:00" if date.endswith("Z") else date)
    except ValueError as exc:
        raise ValueError("as_of must be an ISO 8601 timestamp") from exc
    require(cutoff.utcoffset() is not None, "as_of must include a time zone")
    identifier(data.get("model_version"), "model_version")
    count = data.get("simulation_count")
    require(type(count) is int and count > 0, "simulation_count must be a positive integer")
    teams = data.get("teams")
    require(isinstance(teams, list) and len(teams) >= 2, "teams must list at least two clubs")
    if premier:
        require(len(teams) == 20, "Premier League mode requires 20 clubs")
    ids, rows = set(), []
    for i, club in enumerate(teams):
        require(isinstance(club, dict), f"teams[{i}] must be an object")
        key = identifier(club.get("team_id"), f"teams[{i}].team_id")
        require(key not in ids, f"Duplicate team_id {key}")
        ids.add(key)
        row = club.get("position_probabilities")
        require(isinstance(row, list) and len(row) == len(teams), f"{key} must cover every position")
        for rank, prob in enumerate(row, 1):
            probability(prob, f"{key} rank {rank}")
        check_sum(row, 1, f"{key} position total")
        rows.append(row)
        for label in ("expected_points", "p10", "p90"):
            number(club.get(label), f"{key} {label}")
        require(club["p10"] <= club["p90"], f"{key} points interval is reversed")
        if premier:
            for event, cells in (("title", row[:1]), ("top_four", row[:4]), ("relegation", row[-3:])):
                p = probability(club.get(event), f"{key} {event}")
                check_sum(cells, p, f"{key} rank mass for {event}")
    for rank, column in enumerate(zip(*rows), 1):
        check_sum(column, 1, f"Rank {rank} total across clubs")
    if premier:
        for event, total in (("title", 1), ("top_four", 4), ("relegation", 3)):
            check_sum((club[event] for club in teams), total, f"League {event} total")
    fixtures = data.get("fixtures")
    require(isinstance(fixtures, list), "fixtures must be a list")
    seen = set()
    for i, match in enumerate(fixtures):
        require(isinstance(match, dict), f"fixtures[{i}] must be an object")
        key = identifier(match.get("fixture_id"), f"fixtures[{i}].fixture_id")
        require(key not in seen, f"Duplicate fixture_id {key}")
        seen.add(key)
        home, away = [identifier(match.get(k), f"{key} {k}") for k in ("home_id", "away_id")]
        require(home in ids and away in ids and home != away, f"{key} needs two distinct listed clubs")
        outcomes = [probability(match.get(k), f"{key} {k}") for k in ("home_win", "draw", "away_win")]
        check_sum(outcomes, 1, f"{key} outcome total")
    return f"{len(teams)} clubs, {len(fixtures)} fixtures, cutoff {date}"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("forecast", type=Path)
    parser.add_argument("--premier-league", action="store_true", help="Check a 20-team, three-relegation table")
    args = parser.parse_args()
    try:
        data = json.loads(args.forecast.read_text(encoding="utf-8-sig"), object_pairs_hook=unique_object)
        summary = validate(data, args.premier_league)
    except (OSError, ValueError, OverflowError, RecursionError) as error:
        print(f"FAIL: {error}", file=sys.stderr)
        return 1
    mode = "Premier League" if args.premier_league else "generic"
    print(f"PASS ({mode} structure and arithmetic only): {summary}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
