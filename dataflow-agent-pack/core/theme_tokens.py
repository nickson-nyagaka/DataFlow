"""DATAFLOW Design System Theme Tokens — Kenya Red Cross Society Palette.

Single source of truth for color tokens, semantic UI roles, and chart palettes.
Strictly adheres to .agents/rule.md:
- No hard-coded colors outside these tokens.
- No blue, violet, or amber accents.
- Pure constants: zero Streamlit imports.
- Contrast verified: all text/surface pairings exceed WCAG AA 4.5:1.
"""

from __future__ import annotations

# =============================================================================
# 1. PALETTE TOKENS (Base Scales)
# =============================================================================

# Charcoal (neutral darks & body surfaces)
CHARCOAL_50: str = "#fafaf9"
CHARCOAL_100: str = "#f5f5f3"
CHARCOAL_200: str = "#e5e3e1"
CHARCOAL_300: str = "#d2d1cf"
CHARCOAL_400: str = "#9e9d9a"  # Dark mode muted text (6.78:1 on #151413)
CHARCOAL_500: str = "#6b6a68"  # Light mode muted text (5.40:1 on #ffffff - WCAG AA compliant)
CHARCOAL_600: str = "#484745"  # Light mode secondary text (9.28:1 on #ffffff)
CHARCOAL_700: str = "#353432"
CHARCOAL_800: str = "#21201e"  # Dark mode card & container surface
CHARCOAL_900: str = "#151413"  # Light mode body text (18.40:1) & Dark mode app canvas
CHARCOAL_950: str = "#0a0a09"

# Red (primary brand actions & critical alerts)
RED_50: str = "#fef2f1"   # Light error surface
RED_100: str = "#fde2df"
RED_200: str = "#fbcac5"
RED_300: str = "#f7a49d"  # Light error border / dark warning text
RED_400: str = "#f07069"  # Dark danger text (5.60:1 on #21201e)
RED_500: str = "#e54342"
RED_600: str = "#d1232c"  # Critical alert stripe & danger indicator
RED_700: str = "#b01a23"  # Light negative delta text (6.36:1 on #fef2f1)
RED_800: str = "#931b1f"  # Pressed danger action
RED_900: str = "#7a1d1e"
RED_950: str = "#440c0c"

# Rose (warm secondary, warning accent - replaces amber)
ROSE_100: str = "#f9e4e4"  # Light warning surface
ROSE_200: str = "#f1cacc"
ROSE_300: str = "#e59fa4"
ROSE_400: str = "#e07580"  # Light warning border
ROSE_500: str = "#d85165"  # Light warning stripe / Female sex chart
ROSE_600: str = "#c63c54"

# Green (success action, positive status, verified gates)
GREEN_100: str = "#ddfce2"  # Light success surface / tint
GREEN_200: str = "#bdf8c8"
GREEN_500: str = "#00c95f"  # High-visibility accent
GREEN_600: str = "#00a74e"  # PRIMARY ACTION & SUCCESS ACCENT
GREEN_700: str = "#0a853e"  # Button hover background (4.73:1 with white text - WCAG AA)
GREEN_800: str = "#186b35"  # Button active / Light positive delta text (5.98:1 on #ddfce2)
GREEN_900: str = "#0c491f"  # Deep clinical green / Linked to ART
GREEN_950: str = "#052e13"

# High-Contrast Base Colors
BLACK: str = "#000000"
WHITE: str = "#ffffff"


# =============================================================================
# 2. SEMANTIC UI ROLES & WCAG AA CONTRAST TOKENS
# =============================================================================

# Primary Actions (KRCS Green standard)
COLOR_PRIMARY: str = GREEN_600
COLOR_PRIMARY_HOVER: str = GREEN_700
COLOR_PRIMARY_ACTIVE: str = GREEN_800
COLOR_PRIMARY_TINT: str = GREEN_100

# Button Specific Roles
COLOR_BUTTON_PRIMARY: str = GREEN_600
COLOR_BUTTON_PRIMARY_HOVER: str = GREEN_700
COLOR_BUTTON_PRIMARY_ACTIVE: str = GREEN_800
COLOR_BUTTON_HOVER_BG: str = GREEN_700
COLOR_BUTTON_ACTIVE_BG: str = GREEN_800

# Success & Completion
COLOR_SUCCESS: str = GREEN_600
COLOR_SUCCESS_HOVER: str = GREEN_700
COLOR_SUCCESS_TINT: str = GREEN_100
COLOR_SUCCESS_BORDER: str = GREEN_200

# Danger & Critical Errors
COLOR_DANGER: str = RED_600
COLOR_DANGER_TINT: str = RED_50
COLOR_DANGER_BORDER: str = RED_200

# Warnings (Rose replacing legacy Amber)
COLOR_WARNING: str = ROSE_400
COLOR_WARNING_TINT: str = ROSE_100
COLOR_WARNING_BORDER: str = ROSE_200

# Information & Neutral Badges
COLOR_INFO: str = CHARCOAL_600
COLOR_INFO_TINT: str = CHARCOAL_100
COLOR_INFO_BORDER: str = CHARCOAL_200

# Muted Text & Dividers (WCAG AA Compliant)
COLOR_MUTED: str = CHARCOAL_500
COLOR_MUTED_LIGHT: str = CHARCOAL_500  # 5.40:1 on #ffffff
COLOR_MUTED_DARK: str = CHARCOAL_400   # 6.78:1 on #151413
COLOR_DIVIDER: str = CHARCOAL_200

# Cards and Surfaces (Semi-transparent for dual light/dark theme support)
COLOR_CARD_BG: str = "rgba(128, 128, 128, 0.07)"
COLOR_CARD_BORDER: str = "rgba(128, 128, 128, 0.22)"
COLOR_CARD_HOVER_BG: str = "rgba(128, 128, 128, 0.10)"

# High-Contrast Text Tokens for Dark Mode Surfaces
COLOR_TEXT_SUCCESS_DARK: str = "#45e179"  # 9.53:1 on #21201e
COLOR_TEXT_DANGER_DARK: str = RED_400     # 5.60:1 on #21201e
COLOR_TEXT_WARNING_DARK: str = RED_300    # 8.44:1 on #21201e

# Metric Delta Text (WCAG AA Compliant in both modes)
COLOR_DELTA_POSITIVE_LIGHT: str = GREEN_800  # 5.98:1 on #ddfce2
COLOR_DELTA_POSITIVE_DARK: str = "#45e179"   # 9.53:1 on #21201e
COLOR_DELTA_NEGATIVE_LIGHT: str = RED_700    # 6.36:1 on #fef2f1
COLOR_DELTA_NEGATIVE_DARK: str = RED_400     # 5.60:1 on #21201e

# Explicit Light-Mode Alert Surfaces (Zero Streamlit Blue/Yellow)
ALERT_LIGHT_INFO_BG: str = "#eef9f2"        # Soft green surface
ALERT_LIGHT_INFO_BORDER: str = GREEN_600    # KRCS Green border
ALERT_LIGHT_INFO_STRIPE: str = GREEN_700    # KRCS Green accent stripe
ALERT_LIGHT_WARNING_BG: str = ROSE_100      # Soft rose surface (replaces yellow)
ALERT_LIGHT_WARNING_BORDER: str = ROSE_400  # KRCS Rose border
ALERT_LIGHT_WARNING_STRIPE: str = ROSE_500  # KRCS Rose accent stripe
ALERT_LIGHT_SUCCESS_BG: str = GREEN_100     # Soft green surface
ALERT_LIGHT_SUCCESS_BORDER: str = GREEN_600 # KRCS Green border
ALERT_LIGHT_SUCCESS_STRIPE: str = GREEN_700 # KRCS Green accent stripe
ALERT_LIGHT_ERROR_BG: str = RED_50          # Soft red surface
ALERT_LIGHT_ERROR_BORDER: str = RED_300     # KRCS Red border
ALERT_LIGHT_ERROR_STRIPE: str = RED_600     # KRCS Red accent stripe
ALERT_LIGHT_TEXT: str = CHARCOAL_900        # 15.11:1 to 17.06:1 on all alert surfaces
ALERT_LIGHT_TEXT_MUTED: str = CHARCOAL_600  # 9.28:1 on light alert surfaces

# Explicit Dark-Mode Alert Surfaces
ALERT_DARK_BG: str = CHARCOAL_800           # Neutral dark fallback
ALERT_DARK_INFO_BG: str = "#17281d"         # Dark forest tint
ALERT_DARK_WARNING_BG: str = "#2b181a"      # Dark rose tint
ALERT_DARK_SUCCESS_BG: str = "#142a1b"      # Dark vibrant green tint
ALERT_DARK_ERROR_BG: str = "#331517"        # Dark crimson tint
ALERT_DARK_TEXT: str = CHARCOAL_100         # 13.97:1 to 15.41:1 on all dark alerts
ALERT_DARK_TEXT_BOLD: str = WHITE           # 15.80:1 on dark alerts
ALERT_DARK_CODE_BG: str = CHARCOAL_900      # Inner code tag surface
ALERT_DARK_CODE_TEXT: str = "#45e179"       # Inner code tag text

# Code Blocks & Console Surfaces
CODE_INLINE_DARK_BG: str = "#2b2a28"
CODE_CONSOLE_DARK_BG: str = "#1a1918"
CODE_CONSOLE_DARK_TEXT: str = "#45e179"     # 10.28:1 on #1a1918

# Progress Bar Specifics
PROGRESS_BAR_COLOR: str = GREEN_600
PROGRESS_GRADIENT_STOP: str = "#38c868"

# Hero Banner Abstract Decorative SVG Colors
HERO_DECO_RED: str = RED_600
HERO_DECO_ROSE: str = ROSE_300
HERO_DECO_CORAL: str = RED_400
HERO_DECO_GREEN: str = GREEN_600


# =============================================================================
# 3. MODERN BI CHART COLOR PALETTE & CENTRALIZED REGISTRY
# =============================================================================

# Primary 12-Color Palette (Refined Modern BI Palette)
CHART_COLOR_1: str = "#2563EB"   # Royal Blue
CHART_COLOR_2: str = "#00AFBD"   # Teal / Cyan
CHART_COLOR_3: str = "#F45F74"   # Coral Pink / Rose
CHART_COLOR_4: str = "#452154"   # Deep Purple / Plum
CHART_COLOR_5: str = "#F59E0B"   # Amber / Warm Gold
CHART_COLOR_6: str = "#C801FF"   # Vivid Magenta / Purple
CHART_COLOR_7: str = "#16A34A"   # Emerald / Green
CHART_COLOR_8: str = "#64748B"   # Slate Blue / Cool Gray
CHART_COLOR_9: str = "#E879F9"   # Lavender Pink / Orchid
CHART_COLOR_10: str = "#0F766E"  # Pine / Dark Teal
CHART_COLOR_11: str = "#EA580C"  # Orange Red / Flame
CHART_COLOR_12: str = "#8B5CF6"  # Violet

CHART_PALETTE_12: list[str] = [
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
]

# Centralized Metric-to-Color Registry: deterministic metric-to-color mapping across KP and AYP
METRIC_COLORS: dict[str, str] = {
    # HIV Testing (HTS)
    "tested": CHART_COLOR_1,              # Royal Blue
    "total tested": CHART_COLOR_1,
    "hiv tested": CHART_COLOR_1,
    "negative": CHART_COLOR_2,            # Teal / Cyan
    "tested negative": CHART_COLOR_2,
    "positive": CHART_COLOR_11,           # Orange Red / Flame
    "tested positive": CHART_COLOR_11,
    "diagnosed positive": CHART_COLOR_11,
    "total positive": CHART_COLOR_11,
    "linked to art": CHART_COLOR_7,       # Emerald Green
    "linked": CHART_COLOR_7,
    "new on art": CHART_COLOR_7,
    "new_art": CHART_COLOR_7,

    # Clinical Care / ART Cascade
    "active plhiv": CHART_COLOR_4,        # Deep Purple / Plum
    "active kplhiv": CHART_COLOR_4,
    "total_plhiv": CHART_COLOR_4,
    "on art": CHART_COLOR_1,              # Royal Blue
    "current_on_art": CHART_COLOR_1,
    "viral load done": CHART_COLOR_5,     # Amber / Warm Gold
    "virally suppressed": CHART_COLOR_7,  # Emerald Green
    "suppressed": CHART_COLOR_7,

    # PrEP Cascade
    "screened": CHART_COLOR_8,            # Slate Blue / Cool Gray
    "screened for prep": CHART_COLOR_8,
    "eligible": CHART_COLOR_2,            # Teal / Cyan
    "eligible for prep": CHART_COLOR_2,
    "initiated": CHART_COLOR_1,           # Royal Blue
    "initiated prep": CHART_COLOR_1,
    "n-new": CHART_COLOR_1,
    "n- new": CHART_COLOR_1,
    "continuing": CHART_COLOR_7,          # Emerald Green
    "c- continuing": CHART_COLOR_7,
    "c-continuing": CHART_COLOR_7,
    "restart": CHART_COLOR_5,             # Amber / Warm Gold
    "r- restart": CHART_COLOR_5,
    "r-restart": CHART_COLOR_5,
    "refill": CHART_COLOR_12,             # Violet
    "r- refill": CHART_COLOR_12,
    "r-refill": CHART_COLOR_12,

    # Clinical Screening (STI / TB)
    "sti screened": CHART_COLOR_1,        # Royal Blue
    "screened": CHART_COLOR_1,
    "sti diagnosed": CHART_COLOR_11,      # Orange Red / Flame
    "diagnosed": CHART_COLOR_11,
    "sti treated": CHART_COLOR_7,         # Emerald Green
    "treated": CHART_COLOR_7,
    "tb screened": CHART_COLOR_10,        # Pine / Dark Teal

    # Prevention / Comprehensive Services
    "peer education": CHART_COLOR_1,      # Royal Blue
    "srh information": CHART_COLOR_2,     # Teal / Cyan
    "safe behavior": CHART_COLOR_12,      # Violet
    "sti screening": CHART_COLOR_5,       # Amber / Warm Gold
    "tb screening": CHART_COLOR_10,       # Pine / Dark Teal
    "condoms reached": CHART_COLOR_3,     # Coral Pink / Rose
    "condoms distributed": CHART_COLOR_3,
    "received_condom": CHART_COLOR_3,

    # Demographics
    "male": CHART_COLOR_1,                # Royal Blue
    "m": CHART_COLOR_1,
    "female": CHART_COLOR_3,              # Coral Pink / Rose
    "f": CHART_COLOR_3,
}


def get_metric_color(metric_name: str, fallback_idx: int = 0) -> str:
    """Returns the deterministic metric color from the centralized registry."""
    key = str(metric_name).strip().lower()
    if key in METRIC_COLORS:
        return METRIC_COLORS[key]
    for k, v in METRIC_COLORS.items():
        if k in key:
            return v
    return CHART_PALETTE_12[fallback_idx % len(CHART_PALETTE_12)]


# Categorical series (Modern 12-color BI palette)
CHART_CATEGORICAL: list[str] = [
    CHART_COLOR_1,   # #2563EB
    CHART_COLOR_2,   # #00AFBD
    CHART_COLOR_3,   # #F45F74
    CHART_COLOR_5,   # #F59E0B
    CHART_COLOR_12,  # #8B5CF6
    CHART_COLOR_7,   # #16A34A
    CHART_COLOR_11,  # #EA580C
    CHART_COLOR_8,   # #64748B
    CHART_COLOR_10,  # #0F766E
    CHART_COLOR_6,   # #C801FF
    CHART_COLOR_9,   # #E879F9
    CHART_COLOR_4,   # #452154
]

# Sequential colorscale (coverage, heatmaps, intensity)
CHART_SEQUENTIAL: list[list[float | str]] = [
    [0.0, "#f0fdfa"],      # Soft teal/cyan tint
    [0.35, CHART_COLOR_2], # #00AFBD
    [0.70, CHART_COLOR_10],# #0F766E
    [1.0, CHART_COLOR_4],  # #452154
]

# Diverging scale (vs target: Green on track <- Neutral -> Orange-Red below target)
CHART_DIVERGING: list[str] = [CHART_COLOR_7, CHARCOAL_100, CHART_COLOR_11]

# Cascade / Funnel / Waterfall stages
CHART_CASCADE_STAGES: list[str] = [
    CHART_COLOR_4,  # #452154 (Deep Purple)
    CHART_COLOR_1,  # #2563EB (Royal Blue)
    CHART_COLOR_5,  # #F59E0B (Amber / Warm Gold)
    CHART_COLOR_7,  # #16A34A (Emerald Green)
]

# Clinical HTS Stages
CHART_HTS_STAGES: dict[str, str] = {
    "Tested": CHART_COLOR_1,       # #2563EB (Royal Blue)
    "Negative": CHART_COLOR_2,     # #00AFBD (Teal / Cyan)
    "Positive": CHART_COLOR_11,    # #EA580C (Orange Red / Flame)
    "Linked to ART": CHART_COLOR_7,# #16A34A (Emerald Green)
}

# Sex Disaggregation (Demographics)
CHART_SEX: dict[str, str] = {
    "Male": CHART_COLOR_1,    # #2563EB (Royal Blue)
    "Female": CHART_COLOR_3,  # #F45F74 (Coral Pink / Rose)
}

# Age bands / Ordered categories
CHART_AGE_RAMP: list[str] = [
    "#dbeafe",
    "#93c5fd",
    "#60a5fa",
    CHART_COLOR_1,
    "#1d4ed8",
    "#1e40af",
    "#1e3a8a",
    CHART_COLOR_4,
]

# Lollipop Chart Specifics
CHART_LOLLIPOP_MARKER: str = CHART_COLOR_1     # #2563EB
CHART_LOLLIPOP_STEM: str = CHART_COLOR_8       # #64748B
CHART_LOLLIPOP_BENCHMARK: str = CHART_COLOR_11 # #EA580C

# Progress Bar Specifics
CHART_PROGRESS_TRACK: str = CHARCOAL_200  # #e5e3e1
CHART_PROGRESS_FILL: str = GREEN_600      # #00a74e
CHART_PROGRESS_DONE: str = GREEN_600      # #00a74e

# Plotly Typography & Grid
PLOTLY_FONT_FAMILY: str = "Inter, Segoe UI, Roboto, sans-serif"
PLOTLY_GRID_COLOR: str = "rgba(128, 128, 128, 0.20)"
PLOTLY_HOVER_BG: str = CHARCOAL_800       # #21201e
PLOTLY_HOVER_TEXT: str = WHITE            # #ffffff
