"""API-Football injury ingest. All responses here are SYNTHETIC samples shaped like the provider's JSON."""
import io
import json

import pandas as pd
import pytest

import pipeline.ingest.injuries as inj
from pipeline.players.live import _same_player

TODAY = pd.Timestamp("2026-12-15")


def rec(pid, name, typ, reason, team, fid, date):
    return {"player": {"id": pid, "name": name, "type": typ, "reason": reason}, "team": {"name": team},
            "fixture": {"id": fid, "date": date}}


SAMPLE = {"errors": [], "response": [   # SYNTHETIC
    rec(1, "B. Saka", "Missing Fixture", "Thigh Injury", "Arsenal", 10, "2026-12-07T15:00:00+00:00"),
    rec(1, "B. Saka", "Missing Fixture", "Thigh Injury", "Arsenal", 11, "2026-12-20T15:00:00+00:00"),
    rec(2, "M. Zubimendi", "Questionable", "Hamstring", "Arsenal", 11, "2026-12-20T15:00:00+00:00"),
    rec(3, "Old Case", "Missing Fixture", "Knee", "Arsenal", 9, "2026-11-01T15:00:00+00:00"),
    rec(4, "Gone Stale", "Missing Fixture", "Ankle", "Luton", 5, "2026-10-01T15:00:00+00:00"),
]}


def test_current_list_uses_each_clubs_latest_fixture_and_drops_stale_clubs():
    cur = inj.current_unavailable(inj.parse(SAMPLE), TODAY)
    assert set(cur.name) == {"B. Saka", "M. Zubimendi"}          # Old Case was an earlier fixture; Luton is stale
    assert dict(zip(cur.name, cur.status)) == {"B. Saka": "out", "M. Zubimendi": "doubtful"}


def test_no_key_is_reported_not_raised_into_forecast(monkeypatch, tmp_path):
    monkeypatch.delenv("APIFOOTBALL_KEY", raising=False)
    monkeypatch.setattr(inj, "api_key", lambda: None)
    monkeypatch.setattr(inj, "RAW", tmp_path)
    monkeypatch.setattr(inj, "PAUSE", 0)
    with pytest.raises(inj.InjuryDataUnavailable, match="no API-Football key"):
        inj.load("pl", 2026, TODAY)


def test_provider_error_object_becomes_readable_reason(monkeypatch, tmp_path):
    monkeypatch.setattr(inj, "api_key", lambda: "SYNTHETIC-KEY")
    monkeypatch.setattr(inj, "RAW", tmp_path)
    monkeypatch.setattr(inj, "PAUSE", 0)
    body = json.dumps({"errors": {"plan": "Free plans do not have access to this season (synthetic)"}, "response": []}).encode()
    monkeypatch.setattr(inj.urllib.request, "urlopen", lambda *a, **k: io.BytesIO(body))
    with pytest.raises(inj.InjuryDataUnavailable, match="Free plans do not have access"):
        inj.check_coverage("pl", 2026)
    assert not list(tmp_path.iterdir())          # errors are never cached


def test_wrong_league_id_is_refused(monkeypatch, tmp_path):
    monkeypatch.setattr(inj, "api_key", lambda: "SYNTHETIC-KEY")
    monkeypatch.setattr(inj, "RAW", tmp_path)
    monkeypatch.setattr(inj, "PAUSE", 0)
    body = json.dumps({"errors": [], "response": [{"league": {"name": "Ligue 1"}, "seasons": []}]}).encode()
    monkeypatch.setattr(inj.urllib.request, "urlopen", lambda *a, **k: io.BytesIO(body))
    with pytest.raises(inj.InjuryDataUnavailable, match="expected 'Premier League'"):
        inj.check_coverage("pl", 2026)


def test_key_is_sent_only_as_header_and_not_cached(monkeypatch, tmp_path):
    monkeypatch.setattr(inj, "api_key", lambda: "SYNTHETIC-KEY-123")
    monkeypatch.setattr(inj, "RAW", tmp_path)
    monkeypatch.setattr(inj, "PAUSE", 0)
    seen = {}

    def fake(req, timeout):
        seen["url"], seen["hdr"] = req.full_url, dict(req.header_items())
        return io.BytesIO(json.dumps(SAMPLE).encode())
    monkeypatch.setattr(inj.urllib.request, "urlopen", fake)
    inj._get("injuries", {"league": 39, "season": 2026}, tmp_path / "x.json", 1)
    assert "SYNTHETIC-KEY-123" not in seen["url"] and "SYNTHETIC-KEY-123" in seen["hdr"].values()
    assert "SYNTHETIC-KEY-123" not in (tmp_path / "x.json").read_text()


def test_player_name_matching():
    assert _same_player("E. Haaland", "Erling Haaland")
    assert _same_player("Kylian Mbappé", "K. Mbappe")
    assert not _same_player("J. Alvarez", "Julián Quiñones")
    assert not _same_player("A. Silva", "Bernardo Silva")


def test_fpl_parse_keeps_current_absences_and_skips_departed():
    from pipeline.ingest import fpl
    d = {"teams": [{"id": 1, "name": "Spurs"}], "elements": [   # SYNTHETIC sample shaped like FPL JSON
        {"id": 1, "first_name": "A", "second_name": "Injured", "web_name": "Injured", "team": 1, "status": "i",
         "news": "Knee injury - Expected back 27 Dec", "chance_of_playing_next_round": 0, "news_added": "2026-12-01T10:00:00Z"},
        {"id": 2, "first_name": "B", "second_name": "Doubt", "web_name": "Doubt", "team": 1, "status": "d",
         "news": "Knock - 75% chance of playing", "chance_of_playing_next_round": 75, "news_added": "2026-12-10T10:00:00Z"},
        {"id": 3, "first_name": "C", "second_name": "Gone", "web_name": "Gone", "team": 1, "status": "u",
         "news": "Has joined another club", "chance_of_playing_next_round": 0, "news_added": None},
        {"id": 4, "first_name": "D", "second_name": "Fit", "web_name": "Fit", "team": 1, "status": "a",
         "news": "", "chance_of_playing_next_round": None, "news_added": None}]}
    df = fpl.parse(d)
    assert list(df.name) == ["A Injured", "B Doubt"]
    assert dict(zip(df.name, df.status)) == {"A Injured": "out", "B Doubt": "doubtful"}
    assert df.chance.tolist() == [0, 75] and df.updated.tolist() == ["2026-12-01", "2026-12-10"]


def test_shared_site_build_has_no_injury_data(monkeypatch):
    from pipeline.players import live
    monkeypatch.setenv("LP_SHARED_SITE", "1")
    def boom(*a, **k):
        raise AssertionError("injury source must not be called for the shared site")
    monkeypatch.setattr(live, "fpl_block", boom)
    out = live.injury_block("pl", 2026, ["Arsenal"])
    assert out["status"] == "off" and "rows" not in out
