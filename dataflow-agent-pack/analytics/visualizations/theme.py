"""DATAFLOW Visualisation Theme and Standard Layout Engine — Kenya Red Cross Society (KRCS) Palette.

Provides consistent dimensions, responsive container rules, Plotly 'krcs' template registration,
and strict design system compliance per .agents/rule.md.
"""

from __future__ import annotations

import plotly.graph_objects as go
import plotly.io as pio

import importlib
import core.theme_tokens
if not hasattr(core.theme_tokens, "CHART_PALETTE_12"):
    importlib.reload(core.theme_tokens)

from core.theme_tokens import (
    CHARCOAL_100,
    CHARCOAL_200,
    CHARCOAL_300,
    CHARCOAL_400,
    CHARCOAL_600,
    CHARCOAL_700,
    CHARCOAL_800,
    CHARCOAL_900,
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
    PLOTLY_GRID_COLOR,
    PLOTLY_HOVER_BG,
    PLOTLY_HOVER_TEXT,
    RED_600,
    RED_700,
    RED_800,
    RED_900,
    RED_950,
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

# ---------------------------------------------------------------------------
# COLOR PALETTE (Modern BI 12-Color System)
# ---------------------------------------------------------------------------
COLOR_BLUE = CHART_COLOR_1        # Royal Blue
COLOR_TEAL = CHART_COLOR_2        # Teal / Cyan
COLOR_ROSE = CHART_COLOR_3        # Coral Pink / Rose
COLOR_PURPLE = CHART_COLOR_4      # Deep Purple
COLOR_AMBER = CHART_COLOR_5       # Warm Gold
COLOR_MAGENTA = CHART_COLOR_6     # Vivid Magenta
COLOR_GREEN = CHART_COLOR_7       # Emerald Green
COLOR_SLATE = CHART_COLOR_8       # Slate Blue
COLOR_LAVENDER = CHART_COLOR_9    # Orchid
COLOR_PINE = CHART_COLOR_10       # Dark Teal
COLOR_FLAME = CHART_COLOR_11      # Orange Red
COLOR_RED = RED_600               # Critical / Alert Red
COLOR_VIOLET = CHART_COLOR_12     # Violet
COLOR_MUTED = CHART_COLOR_8       # Muted Neutral
COLOR_DARK_TEXT = CHARCOAL_800    # Dark Text
COLOR_BG_LIGHT = "rgba(0,0,0,0)"  # Transparent for dual light/dark theme support
COLOR_GRID = "rgba(100, 116, 139, 0.20)"

# Semantic palette for cascades
CASCADE_COLORS = list(CHART_CASCADE_STAGES)

# ---------------------------------------------------------------------------
# STANDARD CHART HEIGHTS (Enforces dimension stability across scroll/render)
# ---------------------------------------------------------------------------
HEIGHT_SPARKLINE = 110
HEIGHT_BULLET = 160
HEIGHT_GAUGE = 220
HEIGHT_STANDARD = 350
HEIGHT_FUNNEL = 360
HEIGHT_LOLLIPOP = 360
HEIGHT_HEATMAP = 400
HEIGHT_PYRAMID = 400
HEIGHT_TREEMAP = 360


# ---------------------------------------------------------------------------
# PLOTLY "krcs" TEMPLATE REGISTRATION
# ---------------------------------------------------------------------------
def register_krcs_template() -> str:
    """Registers and sets the official 'krcs' Plotly template.

    Features:
    - Transparent paper and plot background for seamless light/dark mode support.
    - Clean typography stack (Inter, Segoe UI, Roboto, sans-serif).
    - Subtle 20% opacity neutral gridlines with no zero lines.
    - Charcoal-800 hover tooltip with crisp white text.
    - Left-aligned chart titles.
    - Default categorical colorway matching KRCS specifications.
    """
    template = go.layout.Template()
    template.layout = go.Layout(
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(
            family=PLOTLY_FONT_FAMILY,
            size=12,
            color=CHARCOAL_800,
        ),
        title=dict(
            x=0.01,
            xanchor="left",
            font=dict(size=14, color=CHARCOAL_800),
        ),
        hoverlabel=dict(
            bgcolor=PLOTLY_HOVER_BG,
            bordercolor=CHARCOAL_700,
            font=dict(color=PLOTLY_HOVER_TEXT, size=12),
        ),
        xaxis=dict(
            showgrid=False,
            zeroline=False,
            showline=True,
            linecolor="rgba(100, 116, 139, 0.25)",
            linewidth=1,
            tickfont=dict(size=11, color=CHARCOAL_600, family=PLOTLY_FONT_FAMILY),
        ),
        yaxis=dict(
            showgrid=False,
            zeroline=False,
            showline=True,
            linecolor="rgba(100, 116, 139, 0.25)",
            linewidth=1,
            tickfont=dict(size=11, color=CHARCOAL_600, family=PLOTLY_FONT_FAMILY),
        ),
        colorway=CHART_PALETTE_12,
    )
    pio.templates["krcs"] = template
    pio.templates.default = "krcs"
    return "krcs"


# Register template immediately on module load
register_krcs_template()


def apply_chart_theme(
    fig: go.Figure,
    height: int = HEIGHT_STANDARD,
    title: str | None = None,
    show_legend: bool = False,
    margin_top: int = 40,
    margin_bottom: int = 40,
    margin_left: int = 40,
    margin_right: int = 30,
) -> go.Figure:
    """Applies standardized formatting, removed gridlines, fixed height, and responsive settings.

    - Uses Plotly 'krcs' template with 12-color BI palette.
    - Enforces transparent background surfaces and clean axis lines.
    - Removes gridlines per design specification.
    - Stabilizes explicit pixel height preventing jumps during scroll.
    - Keeps margins tight, rounded bar elements, and responsive.
    """
    layout_update: dict[str, object] = {
        "template": "krcs",
        "height": height,
        "autosize": True,
        "paper_bgcolor": "rgba(0,0,0,0)",
        "plot_bgcolor": "rgba(0,0,0,0)",
        "font": {
            "family": PLOTLY_FONT_FAMILY,
            "size": 12,
            "color": CHARCOAL_800,
        },
        "margin": {
            "t": margin_top if title else 25,
            "b": margin_bottom,
            "l": margin_left,
            "r": margin_right,
            "pad": 4,
        },
        "showlegend": show_legend,
        "hoverlabel": {
            "bgcolor": PLOTLY_HOVER_BG,
            "font": {"color": PLOTLY_HOVER_TEXT, "size": 12},
            "bordercolor": CHARCOAL_700,
        },
    }

    if title:
        layout_update["title"] = {
            "text": f"<b>{title}</b>",
            "font": {"size": 14, "color": CHARCOAL_800},
            "x": 0.01,
            "xanchor": "left",
            "y": 0.96,
        }

    fig.update_layout(**layout_update)

    # Clean axes styling without gridlines
    fig.update_xaxes(
        showgrid=False,
        zeroline=False,
        showline=True,
        linecolor="rgba(100, 116, 139, 0.25)",
        linewidth=1,
        tickfont={"size": 11, "color": CHARCOAL_600, "family": PLOTLY_FONT_FAMILY},
    )
    fig.update_yaxes(
        showgrid=False,
        zeroline=False,
        showline=True,
        linecolor="rgba(100, 116, 139, 0.25)",
        linewidth=1,
        tickfont={"size": 11, "color": CHARCOAL_600, "family": PLOTLY_FONT_FAMILY},
    )

    # Apply rounded corners to bar traces where supported
    for trace in fig.data:
        if getattr(trace, "type", "") == "bar":
            marker = getattr(trace, "marker", None)
            if marker is not None:
                try:
                    trace.marker.cornerradius = 4
                except Exception:
                    pass

    return fig

    return fig
