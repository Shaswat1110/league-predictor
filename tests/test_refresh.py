"""A failed refresh keeps the last verified forecast and marks it stale; a checker failure publishes nothing."""
import json
import shutil
from pathlib import Path

import scripts.refresh_all as ra

ROOT = Path(__file__).resolve().parents[1]


def test_outage_keeps_last_verified_and_flags_stale(tmp_path, monkeypatch):
    shutil.copy(ROOT / "app" / "data" / "isl.json", tmp_path / "isl.json")
    before = json.loads((tmp_path / "isl.json").read_text())
    monkeypatch.setattr(ra, "PUBLIC", tmp_path)

    def boom(*a, **k):
        raise ConnectionError("source unreachable (simulated)")
    monkeypatch.setattr(ra, "build", boom)
    r = ra.refresh("isl", 100)
    after = json.loads((tmp_path / "isl.json").read_text())
    assert r["status"] == "stale" and "simulated" in r["error"]
    assert after["status"] == "stale" and after["as_of"] == before["as_of"]
    assert after["teams"] == before["teams"]          # forecast itself untouched
    assert not (tmp_path / "isl.candidate.json").exists()


def test_checker_failure_publishes_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(ra, "PUBLIC", tmp_path)
    bad = json.loads((ROOT / "app" / "data" / "isl.json").read_text())
    bad["teams"][0]["position_probabilities"][0] += 0.2   # break a probability sum
    monkeypatch.setattr(ra, "build", lambda *a, **k: bad)
    r = ra.refresh("isl", 100)
    assert r["status"] == "missing" and "checker failed" in r["error"]
    assert not (tmp_path / "isl.json").exists()
