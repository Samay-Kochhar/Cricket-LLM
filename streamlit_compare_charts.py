from __future__ import annotations

from typing import Any

import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots


BOWLING_PANELS = (
    ("Economy", "Runs per over", ".2f", ""),
    ("Wickets", "Wickets", ",.0f", ""),
    ("Bowling average", "Runs per wicket", ".2f", ""),
    ("Bowling strike rate", "Balls per wicket", ".2f", ""),
    ("Dot %", "Dot balls", ".1f", "%"),
    ("Boundary % conceded", "Boundary balls", ".1f", "%"),
)
BATTING_PANELS = (
    ("Batting average", "Runs per dismissal", ".2f", ""),
    ("Strike Rate", "Runs per 100 balls", ".2f", ""),
    ("Dot %", "Dot balls", ".1f", "%"),
    ("False shot %", "False shots", ".1f", "%"),
    ("Runs", "Runs", ",.0f", ""),
    ("Boundary %", "Boundary balls", ".1f", "%"),
)
PLAYER_COLOURS = ("#F28F3B", "#82B4FF")
TEXT_COLOUR = "#F3EDE4"


def build_comparison_figure(
    players: list[tuple[str, str]],
    splits: dict[str, list[dict[str, Any]]],
    mode: str,
) -> go.Figure:
    panels = BATTING_PANELS if mode == "batting" else BOWLING_PANELS
    sample_label = "Balls faced" if mode == "batting" else "Legal balls"
    sample_field = "Balls" if mode == "batting" else "Legal balls"
    figure = make_subplots(
        rows=3, cols=2, vertical_spacing=0.15,
        horizontal_spacing=0.18,
        subplot_titles=["Batting strike rate" if panel[0] == "Strike Rate" else panel[0] for panel in panels],
    )
    phases = list(splits)
    for index, (metric, unit, number_format, suffix) in enumerate(panels):
        row, col = index // 2 + 1, index % 2 + 1
        has_values = False
        for (player_id, name), colour in zip(players, PLAYER_COLOURS, strict=True):
            samples = [
                next((item for item in splits[phase] if item.get("player_id", item["Player"]) == player_id), {})
                for phase in phases
            ]
            values = [item.get(metric) for item in samples]
            has_values |= any(value is not None for value in values)
            sample_details = f"<br>{sample_label}: %{{customdata:,}}"
            sample_counts = [item.get(sample_field) for item in samples]
            if metric == "False shot %":
                sample_details = "<br>Balls with control recorded: %{customdata:,}"
                sample_counts = [item.get("Control balls") for item in samples]
            figure.add_bar(
                x=phases, y=values, name=name, marker_color=colour,
                legendgroup=player_id, showlegend=index == 0, offsetgroup=player_id,
                text=["0" if value == 0 else "" for value in values],
                textposition="outside", cliponaxis=False,
                customdata=sample_counts,
                hovertemplate=(
                    f"<b>%{{fullData.name}}</b> · %{{x}}<br>{unit}: %{{y:{number_format}}}{suffix}"
                    f"{sample_details}<extra></extra>"
                ),
                row=row, col=col,
            )
        if not has_values:
            axis = str(index + 1) if index else ""
            figure.add_annotation(
                x=0.5, y=0.5, xref=f"x{axis} domain", yref=f"y{axis} domain",
                text="No value available", showarrow=False,
            )
        figure.update_yaxes(
            rangemode="tozero", ticksuffix=suffix, gridcolor="rgba(243,237,228,0.13)",
            row=row, col=col,
        )
        figure.update_xaxes(
            categoryorder="array", categoryarray=phases, type="category", row=row, col=col,
        )
    figure.update_layout(
        barmode="group", height=695, margin=dict(l=26, r=16, t=64, b=52),
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        font_color=TEXT_COLOUR, legend=dict(orientation="h", y=1.12, x=0),
    )
    return figure


def render_comparison_charts(
    players: list[tuple[str, str]], splits: dict[str, list[dict[str, Any]]],
    mode: str,
) -> None:
    if not any(splits.values()):
        return
    st.markdown(f"### {mode.title()} comparison")
    st.plotly_chart(
        build_comparison_figure(players, splits, mode),
        width="stretch", config={"displayModeBar": False},
    )
    st.caption((
        "False-shot percentage counts the share of balls judged out of control among balls with a "
        "recorded control judgement. "
        if mode == "batting" else
        "Economy is runs per over. Bowling average is runs per wicket. Bowling strike rate is balls "
        "per wicket. "
    ) + "A missing bar means the value is unavailable. Hover over a bar for the number of balls.")
