"""DATAFLOW Reusable Chart Builders (Plotly 7.1.0 Engine) — Modern BI 12-Color Palette.

Implements visual enhancements for KP and AYP visualisations:
- Refined 12-color BI palette with strict metric-to-color mapping.
- Zero gridlines with clean, styled axis lines.
- Consistent heights, responsive margins, and rounded bar corners.
- Modern typography stack (Inter, Segoe UI, Roboto) and clear data labels.
- Strict adherence to typology rules for demographic and clinical representations.
"""

from __future__ import annotations

import plotly.graph_objects as go

import importlib
import core.theme_tokens
if not hasattr(core.theme_tokens, "CHART_PALETTE_12"):
    importlib.reload(core.theme_tokens)

from core.theme_tokens import (
    CHARCOAL_100,
    CHARCOAL_200,
    CHARCOAL_300,
    CHARCOAL_400,
    CHARCOAL_500,
    CHARCOAL_600,
    CHARCOAL_700,
    CHARCOAL_800,
    CHARCOAL_900,
    CHART_AGE_RAMP,
    CHART_CASCADE_STAGES,
    CHART_CATEGORICAL,
    CHART_COLOR_1,
    CHART_COLOR_2,
    CHART_COLOR_3,
    CHART_COLOR_4,
    CHART_COLOR_5,
    CHART_COLOR_6,
    CHART_COLOR_7,
    CHART_COLOR_8,
    CHART_COLOR_9,
    CHART_COLOR_10,
    CHART_COLOR_11,
    CHART_COLOR_12,
    CHART_DIVERGING,
    CHART_HTS_STAGES,
    CHART_LOLLIPOP_BENCHMARK,
    CHART_LOLLIPOP_MARKER,
    CHART_LOLLIPOP_STEM,
    CHART_SEQUENTIAL,
    CHART_SEX,
    COLOR_PRIMARY,
    COLOR_SUCCESS,
    GREEN_600,
    GREEN_900,
    METRIC_COLORS,
    PLOTLY_FONT_FAMILY,
    RED_50,
    RED_300,
    RED_600,
    RED_700,
    RED_800,
    RED_900,
    RED_950,
    ROSE_100,
    ROSE_300,
    ROSE_400,
    ROSE_500,
    WHITE,
    get_metric_color,
)

CHART_PALETTE_12 = getattr(
    core.theme_tokens,
    "CHART_PALETTE_12",
    getattr(core.theme_tokens, "CHART_CATEGORICAL", []),
)
from .theme import (
    CASCADE_COLORS,
    COLOR_AMBER,
    COLOR_BLUE,
    COLOR_DARK_TEXT,
    COLOR_GREEN,
    COLOR_PURPLE,
    COLOR_RED,
    COLOR_TEAL,
    HEIGHT_BULLET,
    HEIGHT_FUNNEL,
    HEIGHT_HEATMAP,
    HEIGHT_LOLLIPOP,
    HEIGHT_PYRAMID,
    HEIGHT_STANDARD,
    HEIGHT_TREEMAP,
    apply_chart_theme,
)


def create_bullet_chart(
    title: str,
    actual: float,
    target: float,
    max_val: float = 100.0,
    unit: str = "%",
    numerator: int | None = None,
    denominator: int | None = None,
) -> go.Figure:
    """Creates a high-impact executive performance bullet chart with modern BI styling."""
    if actual >= target:
        bar_color = CHART_COLOR_7   # Emerald Green on track
        status_label = "On Track"
    elif actual >= target - 10.0:
        bar_color = CHART_COLOR_5   # Amber Gold needs attention
        status_label = "Needs Attention"
    else:
        bar_color = CHART_COLOR_11  # Flame below target
        status_label = "Below Target"

    context_str = ""
    if numerator is not None and denominator is not None and denominator > 0:
        context_str = f" ({numerator:,} / {denominator:,})"

    fig = go.Figure()

    # Background benchmark track
    fig.add_trace(
        go.Bar(
            y=[title],
            x=[max_val],
            orientation="h",
            marker={"color": CHARCOAL_100, "cornerradius": 4},
            hoverinfo="none",
            showlegend=False,
        )
    )

    # Actual performance bar with rounded corners
    fig.add_trace(
        go.Bar(
            y=[title],
            x=[min(actual, max_val)],
            orientation="h",
            marker={"color": bar_color, "cornerradius": 4},
            name="Actual",
            hovertemplate=(
                f"<b>{title}</b><br>"
                f"Actual: {actual:.1f}{unit}{context_str}<br>"
                f"Target: {target:.1f}{unit}<br>"
                f"Status: {status_label}<extra></extra>"
            ),
            text=[f"  {actual:.1f}{unit}{context_str}"],
            textposition="inside" if actual > 25 else "outside",
            textfont={"size": 11, "color": WHITE if actual > 25 else CHARCOAL_800, "family": PLOTLY_FONT_FAMILY},
            showlegend=False,
        )
    )

    # Target marker line
    fig.add_shape(
        type="line",
        x0=target,
        x1=target,
        y0=-0.4,
        y1=0.4,
        line={"color": CHART_COLOR_4, "width": 3, "dash": "dash"},
    )

    # Subtitle annotation
    fig.add_annotation(
        x=target,
        y=0.45,
        text=f"Target: {target:.1f}{unit}",
        showarrow=False,
        font={"size": 10, "color": CHARCOAL_600, "family": PLOTLY_FONT_FAMILY},
        xanchor="center",
    )

    fig.update_xaxes(range=[0, max(max_val, actual * 1.05)], title_text=f"Achievement ({unit})", showgrid=False)
    fig.update_yaxes(showticklabels=False, showgrid=False)
    fig.update_layout(barmode="overlay")

    return apply_chart_theme(fig, height=HEIGHT_BULLET, title=f"{title} — {status_label}")


def create_cascade_funnel(
    stages: list[str],
    values: list[int],
    title: str,
    colors: list[str] | None = None,
) -> go.Figure:
    """Creates an interactive sequential cascade funnel chart for genuine flows (e.g. HTS, ART)."""
    if not colors:
        colors = [get_metric_color(s, idx) for idx, s in enumerate(stages)]

    fig = go.Figure(
        go.Funnel(
            y=stages,
            x=values,
            textinfo="value",
            texttemplate="%{value:,}",
            textposition="inside",
            marker={"color": colors},
            textfont={"family": PLOTLY_FONT_FAMILY, "size": 13, "color": WHITE},
            hovertemplate="<b>%{y}</b><br>Clients: %{x:,}<extra></extra>",
            connector={"line": {"color": "rgba(100, 116, 139, 0.35)", "dash": "dot", "width": 1.5}},
        )
    )

    return apply_chart_theme(fig, height=HEIGHT_FUNNEL, title=title, margin_left=90)


def create_waterfall_chart(
    stages: list[str],
    values: list[int],
    title: str,
    annotations_text: list[str] | None = None,
) -> go.Figure:
    """Creates a vertical Waterfall chart with connector lines and prominent stage values."""
    if not annotations_text:
        annotations_text = [f"<b>{v:,}</b>" for v in values]

    max_v = max(values) if values else 100
    fig = go.Figure(
        go.Waterfall(
            name=title,
            orientation="v",
            measure=["absolute"] * len(stages),
            x=stages,
            y=values,
            text=annotations_text,
            textposition="outside",
            cliponaxis=False,
            connector={"line": {"color": CHART_COLOR_8, "width": 2, "dash": "solid"}},
            decreasing={"marker": {"color": CHART_COLOR_11}},
            increasing={"marker": {"color": CHART_COLOR_7}},
            totals={"marker": {"color": CHART_COLOR_4}},
            textfont={"family": PLOTLY_FONT_FAMILY, "size": 12},
            hovertemplate="<b>%{x}</b><br>Clients: %{y:,}<extra></extra>",
        )
    )

    fig.update_yaxes(range=[0, max_v * 1.25], title_text="Clients", showgrid=False)
    fig.update_xaxes(showgrid=False)
    return apply_chart_theme(fig, height=HEIGHT_FUNNEL, title=title)


def create_regional_heatmap(
    x_labels: list[str],
    y_labels: list[str],
    z_data: list[list[float]],
    title: str,
    z_unit: str = "%",
) -> go.Figure:
    """Creates a clean regional / Sub-Recipient performance heatmap in modern sequential ramp."""
    text_data = [[f"{val:.1f}{z_unit}" if val > 0 else "0.0%" for val in row] for row in z_data]

    fig = go.Figure(
        data=go.Heatmap(
            z=z_data,
            x=x_labels,
            y=y_labels,
            text=text_data,
            texttemplate="%{text}",
            textfont=dict(size=12, color=CHARCOAL_800, family=PLOTLY_FONT_FAMILY),
            colorscale=CHART_SEQUENTIAL,
            showscale=True,
            xgap=3,
            ygap=3,
            colorbar={"title": z_unit, "thickness": 14, "len": 0.85},
            hovertemplate="<b>%{y}</b> | %{x}<br>Coverage: %{z:.1f}" + z_unit + "<extra></extra>",
        )
    )
    fig.update_xaxes(showgrid=False)
    fig.update_yaxes(showgrid=False)

    return apply_chart_theme(fig, height=HEIGHT_HEATMAP, title=title, margin_left=90)


def create_lollipop_chart(
    categories: list[str],
    values: list[float],
    title: str,
    x_label: str = "Coverage (%)",
    benchmark_line: float | None = None,
) -> go.Figure:
    """Creates a horizontal lollipop / ranked chart for comparing Sub-Recipients or Counties."""
    fig = go.Figure()

    # Stem lines in Slate Blue
    for cat, val in zip(categories, values, strict=False):
        fig.add_trace(
            go.Scatter(
                x=[0, val],
                y=[cat, cat],
                mode="lines",
                line={"color": CHART_LOLLIPOP_STEM, "width": 2.5},
                hoverinfo="none",
                showlegend=False,
            )
        )

    # Bubble heads in Royal Blue with crisp white border
    fig.add_trace(
        go.Scatter(
            x=values,
            y=categories,
            mode="markers+text",
            marker={
                "color": CHART_LOLLIPOP_MARKER,
                "size": 15,
                "line": {"color": WHITE, "width": 2},
            },
            text=[f"{v:.1f}%" if "%" in x_label else f"{int(v):,}" for v in values],
            textposition="middle right",
            textfont={"size": 11, "color": CHARCOAL_800, "family": PLOTLY_FONT_FAMILY},
            hovertemplate="<b>%{y}</b><br>" + x_label + ": %{x}<extra></extra>",
            showlegend=False,
        )
    )

    # Benchmark line in Flame
    if benchmark_line is not None:
        fig.add_shape(
            type="line",
            x0=benchmark_line,
            x1=benchmark_line,
            y0=-0.5,
            y1=len(categories) - 0.5,
            line={"color": CHART_LOLLIPOP_BENCHMARK, "width": 2, "dash": "dash"},
        )
        fig.add_annotation(
            x=benchmark_line,
            y=len(categories) - 0.5,
            text=f"Benchmark: {benchmark_line:.0f}%",
            showarrow=False,
            font={"size": 10, "color": CHART_LOLLIPOP_BENCHMARK, "family": PLOTLY_FONT_FAMILY},
            xanchor="left",
        )

    max_x = max(values) if values else 100
    fig.update_xaxes(range=[0, max(max_x * 1.25, 105)], title_text=x_label, showgrid=False)
    fig.update_yaxes(autorange="reversed", showgrid=False)

    return apply_chart_theme(fig, height=HEIGHT_LOLLIPOP, title=title, margin_left=110)


def create_population_pyramid(
    age_groups: list[str],
    male_counts: list[int],
    female_counts: list[int],
    population: str,
    title: str = "Cohort Demographic Distribution",
) -> go.Figure:
    """Renders demographic age/sex distribution with strict adherence to typology business rules.

    - FSW: Female-only horizontal bar chart (Coral Pink / Rose).
    - MSM: Male-only horizontal bar chart (Royal Blue).
    - PWID, TG, VP: Bilateral population pyramid (Male Royal Blue vs Female Coral Pink).
    """
    pop_upper = population.strip().upper()
    fig = go.Figure()

    male_color = CHART_SEX["Male"]      # Royal Blue
    female_color = CHART_SEX["Female"]  # Coral Pink / Rose

    if pop_upper == "FSW":
        fig.add_trace(
            go.Bar(
                y=age_groups,
                x=female_counts,
                orientation="h",
                marker={"color": female_color, "cornerradius": 4},
                name="Female",
                hovertemplate="Age Group: %{y}<br>Female Clients: %{x:,}<extra></extra>",
                text=[f"{c:,}" for c in female_counts],
                textposition="inside",
                textfont={"family": PLOTLY_FONT_FAMILY, "size": 11, "color": WHITE},
            )
        )
        fig.update_xaxes(title_text="Female Clients (FSW Typology Rule)", showgrid=False)
        fig.update_yaxes(showgrid=False)

    elif pop_upper == "MSM":
        fig.add_trace(
            go.Bar(
                y=age_groups,
                x=male_counts,
                orientation="h",
                marker={"color": male_color, "cornerradius": 4},
                name="Male",
                hovertemplate="Age Group: %{y}<br>Male Clients: %{x:,}<extra></extra>",
                text=[f"{c:,}" for c in male_counts],
                textposition="inside",
                textfont={"family": PLOTLY_FONT_FAMILY, "size": 11, "color": WHITE},
            )
        )
        fig.update_xaxes(title_text="Male Clients (MSM Typology Rule)", showgrid=False)
        fig.update_yaxes(showgrid=False)

    else:
        neg_males = [-c for c in male_counts]
        fig.add_trace(
            go.Bar(
                y=age_groups,
                x=neg_males,
                orientation="h",
                marker={"color": male_color, "cornerradius": 4},
                name="Male",
                hovertemplate="Age Group: %{y}<br>Male Clients: %{customdata:,}<extra></extra>",
                customdata=male_counts,
                text=[f"{c:,}" if c > 0 else "" for c in male_counts],
                textposition="auto",
                textfont={"family": PLOTLY_FONT_FAMILY, "size": 11},
            )
        )

        fig.add_trace(
            go.Bar(
                y=age_groups,
                x=female_counts,
                orientation="h",
                marker={"color": female_color, "cornerradius": 4},
                name="Female",
                hovertemplate="Age Group: %{y}<br>Female Clients: %{x:,}<extra></extra>",
                text=[f"{c:,}" if c > 0 else "" for c in female_counts],
                textposition="auto",
                textfont={"family": PLOTLY_FONT_FAMILY, "size": 11},
            )
        )

        max_c = max(max(male_counts, default=0), max(female_counts, default=0), 10)
        tick_vals = [-max_c, -int(max_c / 2), 0, int(max_c / 2), max_c]
        tick_text = [f"{abs(v):,}" for v in tick_vals]

        fig.update_xaxes(
            tickvals=tick_vals,
            ticktext=tick_text,
            title_text="Male ◄ | ► Female Clients",
            showgrid=False,
        )
        fig.update_yaxes(showgrid=False)

    fig.update_layout(
        barmode="relative",
        legend=dict(
            orientation="h",
            yanchor="bottom",
            y=1.02,
            xanchor="left",
            x=0.01,
            title=dict(text="<b>Cohort Sex:</b>"),
        ),
    )
    return apply_chart_theme(fig, height=HEIGHT_PYRAMID, title=title, show_legend=True, margin_left=80)


def create_treemap(
    labels: list[str],
    parents: list[str],
    values: list[int],
    title: str,
) -> go.Figure:
    """Creates a hierarchical treemap in modern BI colorway."""
    fig = go.Figure(
        go.Treemap(
            labels=labels,
            parents=parents,
            values=values,
            textinfo="label+value",
            marker={"colors": CHART_PALETTE_12[:len(labels)] if len(labels) <= 12 else CHART_PALETTE_12 * 2},
            textfont=dict(size=14, family=PLOTLY_FONT_FAMILY),
            hovertemplate="<b>%{label}</b><br>Total Units: %{value:,}<extra></extra>",
        )
    )

    return apply_chart_theme(fig, height=HEIGHT_TREEMAP, title=title)


def create_grouped_bar(
    categories: list[str],
    series_dict: dict[str, list[int]],
    title: str,
    y_label: str = "Clients",
) -> go.Figure:
    """Creates grouped horizontal or vertical bars with deterministic metric colors and rounded bars."""
    fig = go.Figure()

    for idx, (series_name, vals) in enumerate(series_dict.items()):
        color = get_metric_color(series_name, fallback_idx=idx)
        fig.add_trace(
            go.Bar(
                x=categories,
                y=vals,
                name=series_name,
                marker={"color": color, "cornerradius": 4},
                hovertemplate=f"<b>%{{x}}</b><br>{series_name}: %{{y:,}}<extra></extra>",
                text=[f"{v:,}" if v > 0 else "" for v in vals],
                textposition="inside",
                textfont={"family": PLOTLY_FONT_FAMILY, "size": 11, "color": WHITE},
            )
        )

    fig.update_layout(
        barmode="group",
        legend=dict(
            orientation="h",
            yanchor="bottom",
            y=1.02,
            xanchor="left",
            x=0.01,
        ),
    )
    fig.update_yaxes(title_text=y_label, showgrid=False)
    fig.update_xaxes(showgrid=False)

    return apply_chart_theme(fig, height=HEIGHT_STANDARD, title=title, show_legend=True)
