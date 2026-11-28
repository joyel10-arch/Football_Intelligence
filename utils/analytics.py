"""Build match, team and player measures from flattened StatsBomb events."""

from dataclasses import dataclass

import numpy as np
import pandas as pd

PERIOD_STARTS = {1: 0, 2: 45, 3: 90, 4: 105}
PERIOD_MINUTES = {1: 45, 2: 45, 3: 15, 4: 15}
ON_TARGET = {"Goal", "Saved", "Saved To Post"}
EVENT_FIELDS = [
    "id", "index", "period", "timestamp", "minute", "second", "type",
    "team", "player_id", "player", "location", "play_pattern",
    "shot_outcome", "shot_type", "shot_statsbomb_xg", "shot_body_part",
    "pass_outcome", "pass_end_location", "pass_recipient", "pass_type",
    "pass_shot_assist", "pass_goal_assist",
]


@dataclass
class MatchAnalysis:
    events: pd.DataFrame
    shots: pd.DataFrame
    passes: pd.DataFrame
    team_stats: pd.DataFrame
    player_stats: pd.DataFrame
    timeline: pd.DataFrame
    period_ends: dict[int, float]
    shootout: tuple[int, ...] | None


def _match_clock(events: pd.DataFrame) -> tuple[pd.Series, dict[int, float]]:
    """Concatenate period clocks, keeping stoppage time and excluding breaks."""
    stamps = pd.to_timedelta(events["timestamp"].astype("string"), errors="coerce")
    local_minutes = stamps.dt.total_seconds().div(60)
    fallback = events["minute"].add(events["second"].fillna(0).div(60))
    fallback = fallback.sub(events["period"].map(PERIOD_STARTS)).clip(lower=0)
    local_minutes = local_minutes.where(local_minutes.ge(0)).fillna(fallback)
    elapsed = pd.Series(np.nan, index=events.index, dtype=float)
    ends = {}
    offset = 0.0
    for period, nominal in PERIOD_MINUTES.items():
        mask = events["period"].eq(period)
        if mask.any():
            clock = local_minutes.loc[mask]
            elapsed.loc[mask] = clock + offset
            offset += max(nominal, clock.max()) if clock.notna().any() else nominal
            ends[period] = offset
        elif events["period"].gt(period).any():
            offset += nominal
    return elapsed, ends


def _add_coordinates(frame: pd.DataFrame, field: str, x: str, y: str) -> None:
    def unpack(value):
        if isinstance(value, (list, tuple, np.ndarray)) and len(value) >= 2:
            return value[0], value[1]
        return None, None

    coords = pd.DataFrame(
        [unpack(value) for value in frame[field]], index=frame.index, columns=[x, y]
    ).apply(pd.to_numeric, errors="coerce")
    valid = coords[x].between(0, 120) & coords[y].between(0, 80)
    frame[[x, y]] = coords.where(valid, axis=0)


def _totals(events: pd.DataFrame, shots: pd.DataFrame, passes: pd.DataFrame) -> dict:
    completed = int(passes["completed"].sum())
    return {
        "xg": shots["xg"].sum(min_count=1) if len(shots) else 0.0,
        "xg_shots": int(shots["xg"].count()),
        "shots": len(shots),
        "shots_on_target": int(shots["shot_outcome"].isin(ON_TARGET).sum()),
        "shot_goals": int(shots["is_goal"].sum()),
        "passes": len(passes),
        "completed_passes": completed,
        "pass_completion": 100 * completed / len(passes) if len(passes) else np.nan,
        "key_passes": int(passes["key_pass"].sum()),
        "pressures": int(events["type"].eq("Pressure").sum()),
        "recoveries": int(events["type"].eq("Ball Recovery").sum()),
        "fouls": int(events["type"].eq("Foul Committed").sum()),
    }


def _player_totals(events: pd.DataFrame, shots: pd.DataFrame, passes: pd.DataFrame) -> pd.DataFrame:
    records = []
    named = events.dropna(subset=["team", "player", "player_key"])
    for (team, player_key), player_events in named.groupby(["team", "player_key"], sort=False):
        player_shots = shots.loc[shots["team"].eq(team) & shots["player_key"].eq(player_key)]
        player_passes = passes.loc[passes["team"].eq(team) & passes["player_key"].eq(player_key)]
        records.append({
            "team": team,
            "player_key": player_key,
            "player": player_events["player"].iloc[0],
            **_totals(player_events, player_shots, player_passes),
        })
    columns = ["team", "player_key", "player", *_totals(events.iloc[:0], shots.iloc[:0], passes.iloc[:0])]
    return pd.DataFrame(records, columns=columns).sort_values(["team", "player", "player_key"])


def _xg_timeline(shots: pd.DataFrame, teams: tuple[str, ...], end: float) -> pd.DataFrame:
    records = []
    for team in teams:
        team_shots = shots.loc[shots["team"].eq(team)]
        timed = team_shots.dropna(subset=["elapsed", "xg"]).sort_values(["elapsed", "index"])
        if len(team_shots) and timed.empty:
            continue
        records.append({"team": team, "elapsed": 0.0, "cumulative_xg": 0.0, "point": "start"})
        total = 0.0
        for shot in timed.itertuples():
            total += shot.xg
            records.append({
                "team": team, "elapsed": shot.elapsed, "cumulative_xg": total,
                "point": "goal" if shot.is_goal else "shot", "xg": shot.xg,
                "player": shot.player, "minute": shot.minute, "outcome": shot.shot_outcome,
            })
        records.append({"team": team, "elapsed": end, "cumulative_xg": total, "point": "end"})
    columns = ["team", "elapsed", "cumulative_xg", "point", "xg", "player", "minute", "outcome"]
    return pd.DataFrame(records, columns=columns)


def _shootout_score(events: pd.DataFrame, teams: tuple[str, ...]) -> tuple[int, ...] | None:
    kicks = events.loc[events["period"].eq(5) & events["type"].eq("Shot")]
    if set(kicks["team"].dropna()) != set(teams) or kicks[["team", "shot_outcome"]].isna().any().any():
        return None
    goals = kicks.loc[kicks["shot_outcome"].eq("Goal"), "team"].value_counts()
    score = tuple(int(goals.get(team, 0)) for team in teams)
    return score if len(set(score)) > 1 else None


def analyze_match(raw_events: pd.DataFrame, teams: tuple[str, ...]) -> MatchAnalysis:
    """Use periods 1–4 for every analytical view and keep shootout scoring separate."""
    raw = raw_events.reindex(columns=EVENT_FIELDS).reset_index(drop=True)
    for field in ("index", "period", "minute", "second"):
        raw[field] = pd.to_numeric(raw[field], errors="coerce")
    duplicate_id = raw["id"].notna() & raw["id"].duplicated()
    raw = raw.loc[~duplicate_id]
    events = raw.loc[raw["period"].isin(PERIOD_STARTS)].copy()
    events = events.sort_values(["period", "index"], kind="stable")
    ids = pd.to_numeric(events["player_id"], errors="coerce").astype("Int64").astype("string")
    events["player_key"] = ("id:" + ids).fillna("name:" + events["player"].astype("string"))
    events["elapsed"], period_ends = _match_clock(events)

    shots = events.loc[events["type"].eq("Shot")].copy()
    xg = pd.to_numeric(shots["shot_statsbomb_xg"], errors="coerce")
    shots["xg"] = xg.where(xg.between(0, 1))
    shots["is_goal"] = shots["shot_outcome"].eq("Goal").fillna(False)
    _add_coordinates(shots, "location", "x", "y")

    passes = events.loc[events["type"].eq("Pass")].copy()
    passes["completed"] = passes["pass_outcome"].isna()
    passes["key_pass"] = passes["pass_shot_assist"].eq(True) | passes["pass_goal_assist"].eq(True)
    _add_coordinates(passes, "location", "x", "y")
    _add_coordinates(passes, "pass_end_location", "end_x", "end_y")

    team_stats = pd.DataFrame([
        {"team": team, **_totals(
            events.loc[events["team"].eq(team)],
            shots.loc[shots["team"].eq(team)],
            passes.loc[passes["team"].eq(team)],
        )}
        for team in teams
    ]).set_index("team")
    return MatchAnalysis(
        events=events, shots=shots, passes=passes, team_stats=team_stats,
        player_stats=_player_totals(events, shots, passes),
        timeline=_xg_timeline(shots, teams, max(period_ends.values(), default=0)),
        period_ends=period_ends,
        shootout=_shootout_score(raw, teams),
    )
