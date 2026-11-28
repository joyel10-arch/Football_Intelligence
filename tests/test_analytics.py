"""Offline regression tests and opt-in checks against StatsBomb Open Data."""

import os
from pathlib import Path
from urllib.error import HTTPError, URLError

import pandas as pd
import pytest

from utils import data_loader
from utils.analytics import analyze_match

HOME, AWAY = "Home", "Away"
TEAMS = (HOME, AWAY)


def shot(index, xg, outcome="Saved", team=HOME, **fields):
    return {
        "index": index, "type": "Shot", "team": team, "period": 1, "minute": index,
        "shot_statsbomb_xg": xg, "shot_outcome": outcome, **fields,
    }


def test_shootout_never_changes_analytics_but_match_penalties_count():
    rows = [
        shot(1, 0.76, "Goal", shot_type="Penalty"),
        shot(2, 0.1, team=AWAY, period=4, minute=117),
        shot(3, 0.8, "Goal", period=5),
        shot(4, 0.8, "Saved", team=AWAY, period=5),
        {"period": 5, "type": "Pass", "team": HOME, "player": "Shootout only"},
    ]
    result = analyze_match(pd.DataFrame(rows), TEAMS)
    assert result.shootout == (1, 0)
    assert result.shots["index"].tolist() == [1, 2]
    assert result.team_stats["shot_goals"].tolist() == [1, 0]
    assert result.team_stats["xg"].tolist() == pytest.approx([0.76, 0.1])
    assert result.passes.empty
    assert result.player_stats.empty
    assert result.timeline.groupby("team")["cumulative_xg"].last()[HOME] == pytest.approx(0.76)


def test_own_goals_are_separate_and_missing_coordinates_keep_statistical_counts():
    rows = [
        {"period": 1, "team": HOME, "type": "Own Goal For"},
        {"period": 1, "team": AWAY, "type": "Own Goal Against"},
        shot(1, 0.22, "Goal", team=AWAY),
        shot(2, 0.1, "Saved To Post", team=AWAY, location=[87, 30, 0]),
        shot(3, 0.08, "Saved Off T", team=AWAY, location=[130, 20]),
    ]
    result = analyze_match(pd.DataFrame(rows), TEAMS)
    assert result.team_stats["shot_goals"].tolist() == [0, 1]
    assert result.team_stats["shots_on_target"].tolist() == [0, 2]
    assert result.team_stats["shots"].tolist() == [0, 3]
    assert result.shots[["x", "y"]].dropna().to_numpy().tolist() == [[87, 30]]


def test_pass_completion_and_assists_use_statsbomb_outcomes():
    event = {"type": "Pass", "team": HOME, "period": 1}
    rows = [
        dict(event, pass_type="Throw-in", location=[0, 0], pass_end_location=[30, 20]),
        dict(event, pass_outcome=None, pass_shot_assist=True, pass_goal_assist=True),
        dict(event, pass_outcome="Incomplete", pass_end_location=[1]),
        dict(event, pass_outcome="Unknown"),
        dict(event, pass_outcome="Pass Offside"),
    ]
    result = analyze_match(pd.DataFrame(rows), TEAMS)
    home = result.team_stats.loc[HOME]
    assert (home["passes"], home["completed_passes"], home["key_passes"]) == (5, 2, 1)
    assert home["pass_completion"] == pytest.approx(40)
    assert pd.isna(result.team_stats.loc[AWAY, "pass_completion"])
    assert result.passes[["x", "y", "end_x", "end_y"]].dropna().to_numpy().tolist() == [[0, 0, 30, 20]]


def test_timeline_preserves_stoppage_time_and_same_timestamp_event_order():
    rows = [
        shot(4, 0.1, period=2, minute=45, timestamp="00:00:10.000"),
        shot(2, 0.2, "Goal", minute=47, timestamp="00:47:00.000"),
        shot(1, 0.3, minute=47, timestamp="00:47:00.000"),
        {"index": 3, "type": "Half End", "period": 1, "timestamp": "00:48:30.000"},
        {"index": 5, "type": "Half End", "period": 2, "timestamp": "00:49:00.000"},
    ]
    result = analyze_match(pd.DataFrame(rows), TEAMS)
    series = result.timeline.loc[result.timeline["team"].eq(HOME)]
    assert result.period_ends == {1: 48.5, 2: 97.5}
    assert series["elapsed"].tolist() == pytest.approx([0, 47, 47, 48.5 + 10 / 60, 97.5])
    assert series["cumulative_xg"].tolist() == pytest.approx([0, 0.3, 0.5, 0.6, 0.6])
    assert series["point"].tolist() == ["start", "shot", "goal", "shot", "end"]


def test_missing_xg_is_distinct_from_zero_and_partial_totals():
    rows = [
        shot(1, None), shot(2, 0.0), shot(3, 0.2), shot(4, 1.2, team=AWAY),
    ]
    result = analyze_match(pd.DataFrame(rows), TEAMS)
    assert result.team_stats.loc[HOME, ["xg", "xg_shots"]].tolist() == pytest.approx([0.2, 2])
    assert pd.isna(result.team_stats.loc[AWAY, "xg"])
    assert result.timeline["team"].unique().tolist() == [HOME]
    assert result.timeline["point"].eq("shot").sum() == 2


def test_empty_and_unknown_period_data_keep_output_schema():
    for raw in [pd.DataFrame(), pd.DataFrame([{"type": "Shot", "team": HOME}])]:
        result = analyze_match(raw, TEAMS)
        assert result.events.empty and result.shots.empty and result.passes.empty
        assert result.player_stats.empty
        assert result.team_stats["xg"].tolist() == [0, 0]
        assert result.team_stats["pass_completion"].isna().all()
        assert result.period_ends == {}
        assert result.shootout is None


def test_players_group_by_identifier_and_repeated_event_ids_count_once():
    rows = [
        shot(1, 0.2, "Goal", id="same-event", player="Same Name", player_id=21),
        shot(1, 0.2, "Goal", id="same-event", player="Same Name", player_id=21),
        shot(2, 0.1, player="Same Name", player_id=22),
        shot(3, 0.16, player="Missing ID"),
    ]
    result = analyze_match(pd.DataFrame(rows), TEAMS)
    players = result.player_stats.set_index("player_key")
    assert result.team_stats.loc[HOME, "shots"] == 3
    assert players.loc["id:21", "shot_goals"] == 1
    assert players.loc["id:22", "xg"] == pytest.approx(0.1)
    assert players.loc["name:Missing ID", "xg"] == pytest.approx(0.16)


def test_expired_cache_is_available_if_source_fails(tmp_path, monkeypatch):
    monkeypatch.setattr(data_loader, "CACHE_DIR", tmp_path)
    cache = tmp_path / "competitions.json"
    cache.write_text('[{"competition_id": 43}]', encoding="utf-8")
    os.utime(cache, (1, 1))

    def unavailable(*args, **kwargs):
        raise URLError("Connection unavailable")

    monkeypatch.setattr(data_loader, "urlopen", unavailable)
    assert data_loader._load_rows("competitions.json") == ([{"competition_id": 43}], True)
    with pytest.raises(data_loader.DataLoadError, match="Could not reach"):
        data_loader._load_rows("events/1.json")


def test_missing_open_data_file_has_clear_error(tmp_path, monkeypatch):
    monkeypatch.setattr(data_loader, "CACHE_DIR", tmp_path)

    def missing(url, **kwargs):
        raise HTTPError(url, 404, "Not Found", {}, None)

    monkeypatch.setattr(data_loader, "urlopen", missing)
    with pytest.raises(data_loader.DataLoadError, match="unavailable"):
        data_loader._load_rows("events/1.json")


def test_cache_write_failure_preserves_previous_download(tmp_path, monkeypatch):
    cache = tmp_path / "competitions.json"
    cache.write_text("[{}]", encoding="utf-8")

    def busy(self, target):
        raise PermissionError("Cache file in use")

    monkeypatch.setattr(Path, "replace", busy)
    data_loader._write_cache(cache, "[]")
    assert cache.read_text(encoding="utf-8") == "[{}]"
    assert list(tmp_path.iterdir()) == [cache]


@pytest.mark.skipif(
    os.environ.get("RUN_STATSBOMB_INTEGRATION") != "1",
    reason="Set RUN_STATSBOMB_INTEGRATION=1 to use public StatsBomb data",
)
@pytest.mark.parametrize(
    "match_id, official, shot_goals, shootout, shots, xg, passes, completed",
    [
        (3869685, (3, 3), [3, 3], (4, 2), [20, 10], [2.758305926, 2.272617949], [693, 570], [560, 434]),
        (3857276, (1, 2), [0, 2], None, [5, 7], [1.095618012, 0.426403825], [562, 393], [480, 310]),
    ],
    ids=["world-cup-final", "canada-morocco-own-goal"],
)
def test_real_match(match_id, official, shot_goals, shootout, shots, xg, passes, completed):
    matches, _ = data_loader.load_matches(43, 106)
    match = matches.set_index("match_id").loc[match_id]
    events, _ = data_loader.load_events(match_id)
    teams = (match["home_team"], match["away_team"])
    result = analyze_match(events, teams)
    assert (match["home_score"], match["away_score"]) == official
    assert result.shootout == shootout
    assert result.events["period"].isin([1, 2, 3, 4]).all()
    assert result.team_stats["shot_goals"].tolist() == shot_goals
    assert result.team_stats["shots"].tolist() == shots
    assert result.team_stats["xg"].tolist() == pytest.approx(xg)
    assert result.team_stats["passes"].tolist() == passes
    assert result.team_stats["completed_passes"].tolist() == completed
    ending = result.timeline.loc[result.timeline["point"].eq("end")].set_index("team")
    assert ending.loc[list(teams), "cumulative_xg"].tolist() == pytest.approx(xg)
