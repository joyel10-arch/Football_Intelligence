"""Plotly comparisons and Matplotlib pitches in the dashboard palette."""

from html import escape

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from matplotlib.figure import Figure
from mplsoccer import Pitch

HOME = "#3CE5AA"
AWAY = "#80AFFF"
UNSUCCESSFUL = "#FFA27E"
PANEL = "#101B2B"
PITCH = "#122D2B"
GRID = "#243449"
TEXT = "#EDF4FF"
MUTED = "#AEBED1"

METRICS = {
    "xg": "Expected goals (xG)",
    "shots": "Shots",
    "shots_on_target": "Shots on target",
    "shot_goals": "Shot-derived goals",
    "passes": "Pass attempts",
    "completed_passes": "Completed passes",
    "pass_completion": "Pass completion",
    "key_passes": "Key passes",
    "pressures": "Pressures",
    "recoveries": "Ball recoveries",
    "fouls": "Fouls committed",
}


def format_metric(value, metric: str) -> str:
    if pd.isna(value):
        return "—"
    if metric == "xg":
        return f"{value:.2f}"
    if metric == "pass_completion":
        return f"{value:.1f}%"
    return f"{int(value):,}"


def _style_chart(fig: go.Figure, height: int) -> go.Figure:
    fig.update_layout(
        template="plotly_dark", height=height, paper_bgcolor=PANEL, plot_bgcolor=PANEL,
        font=dict(color=MUTED, family="system-ui, sans-serif", size=12),
        margin=dict(l=14, r=26, t=22, b=16),
        hoverlabel=dict(bgcolor="#18283C", font_color=TEXT),
        legend=dict(orientation="h", yanchor="top", y=-0.2, x=0),
    )
    fig.update_xaxes(gridcolor=GRID, zeroline=False, automargin=True)
    fig.update_yaxes(gridcolor=GRID, zeroline=False, automargin=True)
    return fig


def comparison_chart(stats: pd.DataFrame, metric: str, colors: dict[str, str]) -> go.Figure:
    values = stats[metric]
    labels = [format_metric(value, metric) for value in values]
    fig = go.Figure(go.Bar(
        x=[None if pd.isna(value) else float(value) for value in values],
        y=values.index.tolist(), orientation="h", width=0.38,
        marker_color=[colors[team] for team in values.index],
        text=labels, textposition="outside", textfont_color=TEXT, cliponaxis=False,
        hovertemplate="%{y}<br>%{text}<extra></extra>",
    ))
    _style_chart(fig, 247)
    fig.update_yaxes(autorange="reversed", showgrid=False)
    fig.update_xaxes(rangemode="tozero", ticksuffix="%" if metric == "pass_completion" else "")
    if metric == "pass_completion":
        fig.update_xaxes(range=[0, 105])
    for team in values.index[values.isna()]:
        fig.add_annotation(x=0, y=team, text="Unavailable", showarrow=False, xanchor="left", xshift=8)
    return fig


def timeline_chart(timeline: pd.DataFrame, ends: dict[int, float], colors: dict[str, str]) -> go.Figure:
    fig = go.Figure()
    for team, color in colors.items():
        team_data = timeline.loc[timeline["team"].eq(team)]
        if team_data.empty:
            continue
        fig.add_scatter(
            x=team_data["elapsed"], y=team_data["cumulative_xg"], name=team,
            mode="lines", line_shape="hv", line=dict(color=color, width=3),
            legendgroup=team, hoverinfo="skip",
        )
        points = team_data.loc[team_data["point"].isin(["shot", "goal"])]
        details = [
            [
                escape(str(row.player)) if pd.notna(row.player) else "Unknown player",
                f"Match clock {int(row.minute)}′" if pd.notna(row.minute) else "Match minute unavailable",
                escape(str(row.outcome)) if pd.notna(row.outcome) else "Outcome unavailable",
                row.xg,
            ]
            for row in points.itertuples()
        ]
        fig.add_scatter(
            x=points["elapsed"], y=points["cumulative_xg"], mode="markers",
            showlegend=False, legendgroup=team, name=team, customdata=details,
            marker=dict(
                color=color, symbol=np.where(points["point"].eq("goal"), "diamond", "circle"),
                size=np.where(points["point"].eq("goal"), 11, 6),
                line=dict(color=PANEL, width=1),
            ),
            hovertemplate=(
                "%{customdata[0]} · %{customdata[1]}<br>%{customdata[2]} · %{customdata[3]:.2f} xG"
                "<br>%{y:.2f} cumulative xG<extra>%{fullData.name}</extra>"
            ),
        )
    labels = {1: "HT", 2: "90′", 3: "ET break"}
    for period, end in list(ends.items())[:-1]:
        fig.add_vline(
            x=end, line_width=1, line_dash="dot", line_color="#627790",
            annotation_text=labels[period], annotation_font_color=MUTED,
            annotation_position="top left",
        )
    _style_chart(fig, 365)
    fig.update_layout(margin=dict(l=18, r=20, t=28, b=22))
    fig.update_xaxes(title="Elapsed match minutes", rangemode="tozero")
    fig.update_yaxes(title="Cumulative xG", rangemode="tozero")
    return fig


def _make_pitch() -> tuple[Figure, Pitch, object]:
    fig = Figure(figsize=(7.4, 4.9), facecolor=PITCH)
    ax = fig.add_axes([0.02, 0.02, 0.96, 0.96])
    pitch = Pitch(pitch_type="statsbomb", pitch_color=PITCH, line_color="#74948E", linewidth=1)
    pitch.draw(ax=ax)
    return fig, pitch, ax


def shot_map(shots: pd.DataFrame, color: str) -> Figure:
    fig, pitch, ax = _make_pitch()
    located = shots.dropna(subset=["x", "y"])
    for goal, selection in located.groupby("is_goal"):
        known = selection.loc[selection["xg"].notna()]
        unknown = selection.loc[selection["xg"].isna()]
        marker = "*" if goal else "o"
        if not known.empty:
            pitch.scatter(
                known["x"], known["y"], s=38 + 430 * known["xg"], ax=ax,
                marker=marker, color=color, edgecolors=TEXT if goal else PITCH,
                linewidth=0.9, alpha=0.92 if goal else 0.65, zorder=3 + int(goal),
            )
        if not unknown.empty:
            pitch.scatter(
                unknown["x"], unknown["y"], ax=ax, s=55, marker=marker,
                facecolors="none", edgecolors=TEXT, linewidth=1, zorder=5,
            )
    return fig


def pass_map(passes: pd.DataFrame, color: str) -> Figure:
    fig, pitch, ax = _make_pitch()
    located = passes.dropna(subset=["x", "y", "end_x", "end_y"])
    dense = len(located) > 100
    for completed, attempts in located.groupby("completed", sort=False):
        pitch.arrows(
            attempts["x"], attempts["y"], attempts["end_x"], attempts["end_y"],
            ax=ax, width=1.2 if dense else 2, headwidth=4, headlength=4,
            color=color if completed else UNSUCCESSFUL,
            alpha=(0.29 if completed else 0.52) if dense else 0.8, zorder=3,
        )
    return fig
