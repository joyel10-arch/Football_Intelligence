"""Streamlit entry point for Football Match Intelligence."""

from base64 import b64encode
from html import escape
from pathlib import Path

import pandas as pd
import streamlit as st

from utils.analytics import MatchAnalysis, analyze_match
from utils.data_loader import DataLoadError, load_competitions, load_events, load_matches
from utils.visualizations import (
    AWAY,
    HOME,
    METRICS,
    comparison_chart,
    format_metric,
    pass_map,
    shot_map,
    timeline_chart,
)

ASSETS = Path(__file__).resolve().parent / "assets"
SOURCE = "StatsBomb Open Data"
SOURCE_URL = "https://github.com/hudl/open-data"
NAVIGATION = ("Overview", "Shooting", "Passing", "Players", "Export")
CHART_CONFIG = {"displaylogo": False, "scrollZoom": False}


def _select_match() -> tuple[pd.Series, str, str, bool]:
    competitions, stale_competitions = load_competitions()
    if competitions.empty:
        st.info("StatsBomb has no competitions available.")
        st.stop()
    competitions = competitions.assign(
        label=competitions["competition_name"] + " · "
        + competitions["country_name"].fillna("Region unavailable") + " · "
        + competitions["competition_gender"].fillna("Category unavailable").str.title()
    )
    labels = competitions.drop_duplicates("competition_id").set_index("competition_id")["label"]
    options = labels.sort_values().index.tolist()
    competition_id = st.selectbox(
        "Competition", options, index=options.index(43) if 43 in options else 0,
        format_func=labels.__getitem__, key="competition",
    )
    seasons = competitions.loc[competitions["competition_id"].eq(competition_id)]
    season_labels = seasons.drop_duplicates("season_id").set_index("season_id")["season_name"]
    season_options = season_labels.sort_values(ascending=False).index.tolist()
    season_id = st.selectbox(
        "Season", season_options, format_func=season_labels.__getitem__, key=f"season-{competition_id}",
        index=season_options.index(106) if competition_id == 43 and 106 in season_options else 0,
    )
    matches, stale_matches = load_matches(competition_id, season_id)
    if matches.empty:
        st.info("This season has no available matches. Try another season.")
        st.stop()
    matches = matches.set_index("match_id")
    match_labels = (
        matches["home_team"] + " vs " + matches["away_team"]
        + " · " + matches["match_date"].fillna("Date unavailable").astype(str)
    )
    match_options = matches.index.tolist()
    match_id = st.selectbox(
        "Match", match_options, format_func=match_labels.__getitem__,
        index=match_options.index(3869685) if 3869685 in match_options else 0,
        key=f"match-{competition_id}-{season_id}",
    )
    competition = seasons["competition_name"].iloc[0]
    return matches.loc[match_id], competition, season_labels[season_id], stale_competitions or stale_matches


def _sidebar_branding() -> None:
    st.html(
        '<div class="fi-brand"><span class="fi-mark" aria-hidden="true">FI</span>'
        '<div><div class="fi-brand-name">Football Match<br>Intelligence</div>'
        '<div class="fi-brand-version">v1.0</div></div></div>'
    )
    logo = b64encode((ASSETS / "statsbomb.png").read_bytes()).decode("ascii")
    st.html(
        f'<div class="fi-source">Data source'
        f'<a href="{SOURCE_URL}" target="_blank" rel="noopener noreferrer">'
        f'<img src="data:image/png;base64,{logo}" alt="{SOURCE}"></a></div>'
    )
    st.divider()
    st.subheader("Match selection")


def _scorecard(match: pd.Series, competition: str, season: str, analysis: MatchAnalysis | None) -> None:
    def score(value):
        return format_metric(value, "shot_goals")

    result_label = "Official score"
    if analysis is not None:
        if any(period >= 3 for period in analysis.period_ends):
            result_label += " after extra time"
        if analysis.shootout is not None:
            home_pens, away_pens = analysis.shootout
            result_label += f" · Shootout {home_pens}–{away_pens}"
    details = [match[field] for field in ("stage", "match_date", "stadium") if pd.notna(match[field])]
    context = " · ".join(str(item) for item in (competition, season, *details))
    st.html(
        '<section class="fi-scorecard" aria-label="Match scorecard">'
        f'<div class="fi-context">{escape(context)}</div>'
        '<div class="fi-scoreline">'
        f'<div class="fi-team">{escape(match["home_team"])}</div>'
        f'<div class="fi-score">{score(match["home_score"])} – {score(match["away_score"])}</div>'
        f'<div class="fi-team">{escape(match["away_team"])}</div></div>'
        f'<div class="fi-stage">{escape(result_label)}</div></section>'
    )


def _paired_cards(stats: pd.DataFrame, metrics: tuple[str, ...]) -> None:
    cards = []
    for metric in metrics:
        home, away = (format_metric(value, metric) for value in stats[metric])
        cards.append(
            f'<div class="fi-kpi"><div class="fi-kpi-label">{METRICS[metric]}</div>'
            f'<div class="fi-kpi-value"><span class="fi-home">{home}</span>'
            f'<span class="fi-vs">vs</span><span class="fi-away">{away}</span></div></div>'
        )
    st.html('<div class="fi-kpis">' + "".join(cards) + "</div>")


def _player_cards(player: pd.Series) -> None:
    metrics = ("xg", "shot_goals", "key_passes", "pass_completion")
    cards = [
        f'<div class="fi-kpi"><div class="fi-kpi-label">{METRICS[metric]}</div>'
        f'<div class="fi-kpi-value">{format_metric(player[metric], metric)}</div></div>'
        for metric in metrics
    ]
    st.html('<div class="fi-kpis fi-kpis-player">' + "".join(cards) + "</div>")


def _timeline(analysis: MatchAnalysis, colors: dict[str, str]) -> None:
    st.subheader("Cumulative xG")
    st.caption("Elapsed minutes include stoppage time and exclude breaks. Diamonds mark goals with recorded xG.")
    if analysis.timeline.empty:
        st.info("No shots have both an xG value and usable timing.")
        return
    st.plotly_chart(
        timeline_chart(analysis.timeline, analysis.period_ends, colors),
        theme=None, config=CHART_CONFIG,
    )
    unavailable = len(analysis.shots) - int(analysis.timeline["point"].isin(["goal", "shot"]).sum())
    if unavailable:
        st.caption(f"Shots omitted from this chart because timing or xG is unavailable · {unavailable}")


def _overview(analysis: MatchAnalysis, colors: dict[str, str]) -> None:
    _paired_cards(analysis.team_stats, ("xg", "shots", "shots_on_target", "pass_completion"))
    timeline_column, comparison_column = st.columns([1.65, 1], gap="medium")
    with timeline_column, st.container(border=True):
        _timeline(analysis, colors)
    with comparison_column, st.container(border=True):
        st.subheader("Team comparison")
        metric = st.selectbox(
            "Compare by", list(METRICS), format_func=METRICS.__getitem__, key="comparison-metric",
        )
        st.plotly_chart(
            comparison_chart(analysis.team_stats, metric, colors), theme=None, config=CHART_CONFIG,
        )
    st.subheader("Team performance")
    display = analysis.team_stats.loc[:, list(METRICS)].rename(columns=METRICS).T
    for team in display:
        display[team] = [
            format_metric(value, metric) for value, metric in zip(display[team], METRICS, strict=True)
        ]
    st.dataframe(display, width="stretch")
    st.caption("Shot-derived goals count shots recorded as goals. Own goals can change the official score.")
    partial = analysis.team_stats["xg_shots"].lt(analysis.team_stats["shots"])
    if partial.any():
        st.caption("xG coverage is incomplete for " + ", ".join(analysis.team_stats.index[partial]) + ".")


def _shooting(analysis: MatchAnalysis, colors: dict[str, str]) -> None:
    st.subheader("Shot maps")
    st.caption("Larger markers indicate higher xG. Stars mark goals and outlines mark missing xG. Attack is left to right.")
    for column, (team, color) in zip(st.columns(2, gap="medium"), colors.items(), strict=True):
        with column, st.container(border=True):
            st.subheader(team)
            shots = analysis.shots.loc[analysis.shots["team"].eq(team)]
            with_location = shots.dropna(subset=["x", "y"])
            known = shots["xg"].count()
            stats = analysis.team_stats.loc[team]
            st.caption(
                f"{len(shots)} shots · {format_metric(stats['xg'], 'xg')} xG · "
                f"{known}/{len(shots)} with xG"
            )
            if with_location.empty:
                st.info("No shots with usable pitch coordinates.")
            else:
                st.pyplot(shot_map(with_location, color), width="stretch")
                if len(with_location) < len(shots):
                    st.caption(f"Shots without usable coordinates · {len(shots) - len(with_location)}")
    if analysis.shots.empty:
        return
    st.subheader("Shot log")
    fields = {
        "period": "Period", "minute": "Match minute", "team": "Team", "player": "Player",
        "shot_type": "Type", "shot_body_part": "Body part", "shot_outcome": "Outcome", "xg": "xG",
    }
    st.dataframe(
        analysis.shots[list(fields)].rename(columns=fields).round({"xG": 3}),
        hide_index=True, width="stretch",
    )


def _render_pass_map(passes: pd.DataFrame, color: str, key: str) -> None:
    completed = int(passes["completed"].sum())
    percentage = format_metric(100 * completed / len(passes) if len(passes) else None, "pass_completion")
    st.caption(f"{completed:,} of {len(passes):,} completed · {percentage}")
    outcome = st.selectbox("Pass outcomes", ["All attempts", "Completed", "Other outcomes"], key=key)
    if outcome != "All attempts":
        passes = passes.loc[passes["completed"].eq(outcome == "Completed")]
    located = passes.dropna(subset=["x", "y", "end_x", "end_y"])
    if located.empty:
        st.info("No passes with usable start and end coordinates for this selection.")
        return
    st.pyplot(pass_map(located, color), width="stretch")
    st.caption(
        f"{len(located):,} of {len(passes):,} selected passes mapped · "
        "Team color marks completed passes. Coral marks all other outcomes."
    )


def _passing(analysis: MatchAnalysis, colors: dict[str, str]) -> None:
    st.subheader("Team pass map")
    team = st.selectbox("Team", list(colors), key="pass-team")
    _render_pass_map(analysis.passes.loc[analysis.passes["team"].eq(team)], colors[team], "team-outcome")
    st.caption("Completion uses all recorded pass attempts, including restarts.")


def _players(analysis: MatchAnalysis, colors: dict[str, str]) -> None:
    st.subheader("Player performance")
    team = st.selectbox("Team", list(colors), key="player-team")
    players = analysis.player_stats.loc[analysis.player_stats["team"].eq(team)].set_index("player_key")
    if players.empty:
        st.info("No named player events are available for this team.")
        return
    names = players["player"].copy()
    repeated = names.duplicated(keep=False)
    names.loc[repeated] = [f"{names[key]} ({key.removeprefix('id:')})" for key in names.index[repeated]]
    player_key = st.selectbox("Player", names.index.tolist(), format_func=names.__getitem__, key=f"player-{team}")
    player = players.loc[player_key]
    _player_cards(player)
    stats_column, map_column = st.columns([1, 1.5], gap="medium")
    with stats_column, st.container(border=True):
        st.subheader("Match statistics")
        table = pd.DataFrame({
            "Metric": list(METRICS.values()),
            "Value": [format_metric(player[metric], metric) for metric in METRICS],
        })
        st.dataframe(table, hide_index=True, width="stretch")
        if player["xg_shots"] < player["shots"]:
            st.caption(f"xG recorded for {int(player['xg_shots'])}/{int(player['shots'])} shots.")
    with map_column, st.container(border=True):
        st.subheader("Player pass map")
        passes = analysis.passes
        selected = passes.loc[passes["team"].eq(team) & passes["player_key"].eq(player_key)]
        _render_pass_map(selected, colors[team], "player-outcome")


def _exports(analysis: MatchAnalysis, match: pd.Series) -> None:
    st.subheader("Download match data")
    st.caption("CSV files cover regulation and extra time. The team summary includes the official match score.")
    st.caption("Keep event exports for local research under the StatsBomb data agreement.")
    teams = analysis.team_stats.reset_index()
    teams["official_goals"] = teams["team"].map({
        match["home_team"]: match["home_score"], match["away_team"]: match["away_score"],
    })
    common = ["id", "index", "period", "minute", "second", "elapsed", "team", "player_id", "player", "x", "y"]
    exports = [
        ("Team summary", "teams", teams),
        ("Player summary", "players", analysis.player_stats),
        ("Shot events", "shots", analysis.shots[common + ["shot_type", "shot_outcome", "xg", "is_goal"]]),
        ("Pass events", "passes", analysis.passes[common + [
            "end_x", "end_y", "pass_recipient", "pass_outcome", "pass_type", "completed", "key_pass",
        ]]),
    ]
    for column, (label, slug, data) in zip(st.columns(4), exports, strict=True):
        dataset = data.assign(match_id=int(match.name), data_source=SOURCE)
        column.download_button(
            f"{label} CSV", dataset.to_csv(index=False).encode("utf-8-sig"),
            file_name=f"match_{int(match.name)}_{slug}.csv", mime="text/csv",
            on_click="ignore", width="stretch",
        )


def main() -> None:
    st.set_page_config(page_title="Football Match Intelligence", page_icon="⚽", layout="wide")
    st.html(ASSETS / "dashboard.css")
    st.html(
        '<header class="fi-header"><h1>Football Match Intelligence</h1>'
        '<p>Explore historical matches through shots, passing and player performance.</p></header>'
    )
    with st.sidebar:
        _sidebar_branding()
        try:
            match, competition, season, stale_metadata = _select_match()
        except DataLoadError as error:
            st.error(str(error))
            if st.button("Retry loading data"):
                st.rerun()
            st.stop()

    teams = (match["home_team"], match["away_team"])
    colors = dict(zip(teams, (HOME, AWAY), strict=True))
    try:
        with st.spinner("Loading StatsBomb match events…"):
            events, stale_events = load_events(int(match.name))
            analysis = analyze_match(events, teams)
    except DataLoadError as error:
        _scorecard(match, competition, season, None)
        st.error(str(error))
        if st.button("Retry loading match"):
            st.rerun()
        return

    _scorecard(match, competition, season, analysis)
    if stale_metadata or stale_events:
        st.warning("StatsBomb could not be refreshed. Showing previously cached data.")
    if analysis.events.empty:
        st.info("No regulation or extra-time events are available for this match.")
        return
    section = st.segmented_control(
        "Analysis view", NAVIGATION, default="Overview", selection_mode="single",
        label_visibility="collapsed", width="stretch", key="section",
    )
    if section == "Shooting":
        _shooting(analysis, colors)
    elif section == "Passing":
        _passing(analysis, colors)
    elif section == "Players":
        _players(analysis, colors)
    elif section == "Export":
        _exports(analysis, match)
    else:
        _overview(analysis, colors)


if __name__ == "__main__":
    main()
