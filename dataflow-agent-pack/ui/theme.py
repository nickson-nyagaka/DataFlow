"""DATAFLOW Design System Theme Engine — Kenya Red Cross Society (KRCS) Palette.

Provides centralized CSS injection, reusable layout containers, and standardized
HTML components across all Streamlit pages. Strictly enforces .agents/rule.md:
- No hard-coded colors outside core.theme_tokens.
- Complete elimination of legacy blue, violet, and amber.
- Scoped containers with graceful fallback for older Streamlit versions.
- Safe HTML escaping for all dynamic content.
- Presentation layer only (Zero analytical calculations).
"""

from __future__ import annotations

import html
from pathlib import Path
import re
from typing import Any
import streamlit as st

from core.version import get_version_tag
from core.theme_tokens import (
    ALERT_DARK_BG,
    ALERT_DARK_CODE_BG,
    ALERT_DARK_CODE_TEXT,
    ALERT_DARK_ERROR_BG,
    ALERT_DARK_INFO_BG,
    ALERT_DARK_SUCCESS_BG,
    ALERT_DARK_TEXT,
    ALERT_DARK_TEXT_BOLD,
    ALERT_DARK_WARNING_BG,
    ALERT_LIGHT_ERROR_BG,
    ALERT_LIGHT_ERROR_BORDER,
    ALERT_LIGHT_ERROR_STRIPE,
    ALERT_LIGHT_INFO_BG,
    ALERT_LIGHT_INFO_BORDER,
    ALERT_LIGHT_INFO_STRIPE,
    ALERT_LIGHT_SUCCESS_BG,
    ALERT_LIGHT_SUCCESS_BORDER,
    ALERT_LIGHT_SUCCESS_STRIPE,
    ALERT_LIGHT_TEXT,
    ALERT_LIGHT_TEXT_MUTED,
    ALERT_LIGHT_WARNING_BG,
    ALERT_LIGHT_WARNING_BORDER,
    ALERT_LIGHT_WARNING_STRIPE,
    BLACK,
    CHARCOAL_50,
    CHARCOAL_100,
    CHARCOAL_200,
    CHARCOAL_300,
    CHARCOAL_400,
    CHARCOAL_500,
    CHARCOAL_600,
    CHARCOAL_700,
    CHARCOAL_800,
    CHARCOAL_900,
    CHARCOAL_950,
    CODE_CONSOLE_DARK_BG,
    CODE_CONSOLE_DARK_TEXT,
    CODE_INLINE_DARK_BG,
    COLOR_BUTTON_ACTIVE_BG,
    COLOR_BUTTON_HOVER_BG,
    COLOR_CARD_BG,
    COLOR_CARD_BORDER,
    COLOR_CARD_HOVER_BG,
    COLOR_DANGER,
    COLOR_DANGER_BORDER,
    COLOR_DANGER_TINT,
    COLOR_DELTA_NEGATIVE_DARK,
    COLOR_DELTA_NEGATIVE_LIGHT,
    COLOR_DELTA_POSITIVE_DARK,
    COLOR_DELTA_POSITIVE_LIGHT,
    COLOR_INFO,
    COLOR_INFO_BORDER,
    COLOR_INFO_TINT,
    COLOR_MUTED,
    COLOR_MUTED_DARK,
    COLOR_MUTED_LIGHT,
    COLOR_PRIMARY,
    COLOR_PRIMARY_ACTIVE,
    COLOR_PRIMARY_HOVER,
    COLOR_SUCCESS,
    COLOR_SUCCESS_BORDER,
    COLOR_SUCCESS_TINT,
    COLOR_TEXT_DANGER_DARK,
    COLOR_TEXT_SUCCESS_DARK,
    COLOR_TEXT_WARNING_DARK,
    COLOR_WARNING,
    COLOR_WARNING_BORDER,
    COLOR_WARNING_TINT,
    GREEN_100,
    GREEN_200,
    GREEN_500,
    GREEN_600,
    GREEN_700,
    GREEN_800,
    GREEN_900,
    GREEN_950,
    HERO_DECO_CORAL,
    HERO_DECO_GREEN,
    HERO_DECO_RED,
    HERO_DECO_ROSE,
    PROGRESS_BAR_COLOR,
    PROGRESS_GRADIENT_STOP,
    RED_50,
    RED_100,
    RED_200,
    RED_300,
    RED_400,
    RED_500,
    RED_600,
    RED_700,
    RED_800,
    RED_900,
    RED_950,
    ROSE_100,
    ROSE_200,
    ROSE_300,
    ROSE_400,
    ROSE_500,
    ROSE_600,
    WHITE,
)


# =============================================================================
# 1. CORE CSS TEMPLATE
# =============================================================================

_THEME_CSS = f"""
<style>
:root {{
    --dfx-charcoal-50:  {CHARCOAL_50};
    --dfx-charcoal-100: {CHARCOAL_100};
    --dfx-charcoal-200: {CHARCOAL_200};
    --dfx-charcoal-300: {CHARCOAL_300};
    --dfx-charcoal-400: {CHARCOAL_400};
    --dfx-charcoal-500: {CHARCOAL_500};
    --dfx-charcoal-600: {CHARCOAL_600};
    --dfx-charcoal-700: {CHARCOAL_700};
    --dfx-charcoal-800: {CHARCOAL_800};
    --dfx-charcoal-900: {CHARCOAL_900};
    --dfx-charcoal-950: {CHARCOAL_950};

    --dfx-red-50:  {RED_50};
    --dfx-red-100: {RED_100};
    --dfx-red-200: {RED_200};
    --dfx-red-300: {RED_300};
    --dfx-red-400: {RED_400};
    --dfx-red-500: {RED_500};
    --dfx-red-600: {RED_600};
    --dfx-red-700: {RED_700};
    --dfx-red-800: {RED_800};
    --dfx-red-900: {RED_900};
    --dfx-red-950: {RED_950};

    --dfx-rose-100: {ROSE_100};
    --dfx-rose-200: {ROSE_200};
    --dfx-rose-300: {ROSE_300};
    --dfx-rose-400: {ROSE_400};
    --dfx-rose-500: {ROSE_500};
    --dfx-rose-600: {ROSE_600};

    --dfx-green-100: {GREEN_100};
    --dfx-green-200: {GREEN_200};
    --dfx-green-500: {GREEN_500};
    --dfx-green-600: {GREEN_600};
    --dfx-green-700: {GREEN_700};
    --dfx-green-800: {GREEN_800};
    --dfx-green-900: {GREEN_900};
    --dfx-green-950: {GREEN_950};

    --dfx-primary: {COLOR_PRIMARY};
    --dfx-primary-hover: {COLOR_PRIMARY_HOVER};
    --dfx-primary-active: {COLOR_PRIMARY_ACTIVE};

    --dfx-card-bg: {COLOR_CARD_BG};
    --dfx-card-border: {COLOR_CARD_BORDER};
    --dfx-card-hover-bg: {COLOR_CARD_HOVER_BG};
}}

/* ---------------- HERO HEADERS ---------------- */
.krcs-hero, .dfx-hero-banner {{
    position: relative;
    overflow: hidden;
    padding: 30px 36px 26px 36px;
    margin: 4px 0 22px 0;
    border-radius: 20px;
    color: {WHITE};
    border: 1px solid rgba(255, 255, 255, 0.10);
    background:
        radial-gradient(900px 360px at 88% -12%, rgba(209, 35, 44, 0.55), transparent 62%),
        radial-gradient(520px 260px at 4% 110%, rgba(26, 89, 46, 0.50), transparent 65%),
        linear-gradient(135deg, {CHARCOAL_900} 0%, {CHARCOAL_800} 55%, {RED_950} 100%);
    box-shadow: 0 12px 30px rgba(0, 0, 0, 0.25);
}}

.krcs-hero.compact, .dfx-hero-banner.compact {{
    padding: 18px 24px 16px 24px;
    margin: 2px 0 16px 0;
    border-radius: 16px;
}}

.krcs-hero .deco {{
    position: absolute;
    right: -40px;
    top: -30px;
    width: 360px;
    height: 260px;
    opacity: 0.50;
    pointer-events: none;
}}

.krcs-hero .eyebrow, .dfx-hero-banner .eyebrow {{
    font-size: 0.70rem;
    font-weight: 800;
    letter-spacing: 0.18em;
    text-transform: uppercase;
    color: {ROSE_300};
    margin-bottom: 6px;
}}

.krcs-hero .title, .dfx-hero-banner .title {{
    font-size: 2.2rem;
    font-weight: 800;
    line-height: 1.1;
    margin: 0 0 8px 0;
    color: {WHITE};
}}

.krcs-hero.compact .title, .dfx-hero-banner.compact .title {{
    font-size: 1.6rem;
    margin-bottom: 4px;
}}

.krcs-hero .title span, .dfx-hero-banner .title span {{
    color: {RED_400};
}}

.krcs-hero .tagline, .dfx-hero-banner .tagline {{
    font-size: 0.96rem;
    max-width: 720px;
    color: rgba(255, 255, 255, 0.90);
    line-height: 1.45;
    margin-bottom: 4px;
}}

.krcs-hero.compact .tagline, .dfx-hero-banner.compact .tagline {{
    font-size: 0.88rem;
    max-width: 800px;
    margin-bottom: 8px;
}}

.krcs-hero .sub, .dfx-hero-banner .sub {{
    font-size: 0.82rem;
    color: rgba(255, 255, 255, 0.65);
    margin-bottom: 14px;
}}

.krcs-hero .pills, .dfx-hero-banner .pills {{
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
    position: relative;
    margin-top: 10px;
}}

.hero-pill {{
    display: inline-flex;
    align-items: center;
    gap: 6px;
    padding: 6px 14px;
    border-radius: 999px;
    font-size: 0.78rem;
    font-weight: 700;
    color: {WHITE};
    background: rgba(255, 255, 255, 0.10);
    border: 1px solid rgba(255, 255, 255, 0.22);
    backdrop-filter: blur(4px);
}}

.hero-pill.red {{
    background: rgba(209, 35, 44, 0.35);
    border-color: rgba(240, 112, 105, 0.65);
}}

.hero-pill.green {{
    background: rgba(0, 167, 78, 0.28);
    border-color: rgba(69, 225, 121, 0.55);
}}

.hero-pill.charcoal {{
    background: rgba(72, 71, 69, 0.35);
    border-color: rgba(158, 157, 154, 0.50);
}}

.hero-pill.rose {{
    background: rgba(224, 117, 128, 0.30);
    border-color: rgba(241, 202, 204, 0.60);
}}

/* ---------------- HERO BANNERS (Workflow / Status alerts) ---------------- */
.dfx-hero {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    flex-wrap: wrap;
    gap: 16px;
    padding: 18px 24px;
    margin: 4px 0 18px 0;
    border-radius: 16px;
    border: 1px solid rgba(128, 128, 128, 0.25);
    background: linear-gradient(135deg, rgba(72, 71, 69, 0.18), rgba(53, 52, 50, 0.10));
}}

.dfx-hero.error, .dfx-hero.bad {{
    background: linear-gradient(135deg, rgba(209, 35, 44, 0.18), rgba(229, 159, 164, 0.12));
    border-color: rgba(209, 35, 44, 0.50);
}}

.dfx-hero.warn {{
    background: linear-gradient(135deg, rgba(224, 117, 128, 0.20), rgba(249, 228, 228, 0.12));
    border-color: rgba(224, 117, 128, 0.55);
}}

.dfx-hero.success, .dfx-hero.ok {{
    background: linear-gradient(135deg, rgba(26, 89, 46, 0.22), rgba(0, 167, 78, 0.12));
    border-color: rgba(0, 167, 78, 0.50);
}}

.dfx-hero .title {{
    font-size: 1.18rem;
    font-weight: 800;
    margin: 0 0 4px 0;
}}

.dfx-hero .sub {{
    font-size: 0.86rem;
    opacity: 0.82;
}}

/* ---------------- PILLS & BADGES ---------------- */
.dfx-pills {{
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
    margin: 4px 0 12px 0;
}}

.dfx-pill {{
    display: inline-flex;
    align-items: center;
    gap: 6px;
    padding: 5px 12px;
    border-radius: 999px;
    font-size: 0.80rem;
    font-weight: 700;
    border: 1px solid rgba(128, 128, 128, 0.35);
    background: rgba(128, 128, 128, 0.10);
}}

.dfx-pill.ok, .dfx-pill.success {{
    background: rgba(0, 167, 78, 0.16);
    border-color: rgba(0, 167, 78, 0.60);
    color: {GREEN_900};
}}

.dfx-pill.warn, .dfx-pill.warning {{
    background: rgba(224, 117, 128, 0.20);
    border-color: rgba(224, 117, 128, 0.60);
    color: {CHARCOAL_900};
}}

.dfx-pill.bad, .dfx-pill.danger, .dfx-pill.error {{
    background: rgba(209, 35, 44, 0.16);
    border-color: rgba(209, 35, 44, 0.60);
    color: {RED_900};
}}

.dfx-pill.info, .dfx-pill.neutral {{
    background: rgba(72, 71, 69, 0.14);
    border-color: rgba(72, 71, 69, 0.45);
    color: {CHARCOAL_600};
}}

.dfx-badges {{
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
    margin: 4px 0 14px 0;
}}

.dfx-badge {{
    display: inline-flex;
    align-items: center;
    gap: 6px;
    padding: 4px 11px;
    border-radius: 999px;
    font-size: 0.78rem;
    font-weight: 600;
    background: rgba(72, 71, 69, 0.12);
    border: 1px solid rgba(72, 71, 69, 0.35);
}}

.dfx-badge.active {{
    background: rgba(0, 167, 78, 0.15);
    border-color: rgba(0, 167, 78, 0.50);
}}

.dfx-badge.pending {{
    background: rgba(209, 35, 44, 0.10);
    border-color: rgba(209, 35, 44, 0.45);
}}

/* ---------------- CARDS & CONTAINERS ---------------- */
.krcs-card, .dfx-guidance-card,
[data-testid="stVerticalBlockBorderWrapper"],
div[data-testid="stVerticalBlockBorderWrapper"] > div {{
    position: relative;
    overflow: hidden;
    height: 100%;
    background: {COLOR_CARD_BG} !important;
    border: 1px solid {COLOR_CARD_BORDER} !important;
    border-radius: 16px !important;
    padding: 18px 20px 16px 20px;
    box-shadow: 0 4px 12px rgba(0, 0, 0, 0.08), 0 1px 3px rgba(0, 0, 0, 0.05) !important;
    transition: transform 0.15s ease, box-shadow 0.15s ease;
}}

.krcs-card:hover, .dfx-guidance-card:hover,
[data-testid="stVerticalBlockBorderWrapper"]:hover,
div[data-testid="stVerticalBlockBorderWrapper"] > div:hover {{
    transform: translateY(-2px);
    box-shadow: 0 8px 20px rgba(0, 0, 0, 0.12) !important;
}}

.krcs-card::before, .dfx-guidance-card::before {{
    content: "";
    position: absolute;
    left: 0;
    top: 0;
    bottom: 0;
    width: 5px;
    background: {RED_600};
}}

.dfx-guidance-card.green::before {{ background: {GREEN_600}; }}
.dfx-guidance-card.charcoal::before, .dfx-guidance-card.dark::before {{ background: {CHARCOAL_600}; }}
.dfx-guidance-card.rose::before {{ background: {ROSE_400}; }}

.dfx-guidance-card .card-title {{
    font-size: 0.96rem;
    font-weight: 800;
    margin-bottom: 6px;
    display: flex;
    align-items: center;
    gap: 8px;
}}

.dfx-guidance-card .card-body {{
    font-size: 0.83rem;
    opacity: 0.85;
    line-height: 1.45;
}}

/* ---------------- CAPABILITY / STAT STRIP ---------------- */
.krcs-stats {{
    display: grid;
    grid-template-columns: repeat(4, minmax(0, 1fr));
    gap: 12px;
    margin: 0 0 22px 0;
}}

.krcs-stat {{
    position: relative;
    overflow: hidden;
    padding: 16px 18px 14px 18px;
    border-radius: 16px;
    background: {COLOR_CARD_BG};
    border: 1px solid {COLOR_CARD_BORDER};
    box-shadow: 0 2px 6px rgba(0, 0, 0, 0.06);
    transition: transform 0.15s ease, box-shadow 0.15s ease;
}}

.krcs-stat:hover {{
    transform: translateY(-2px);
    box-shadow: 0 8px 18px rgba(0, 0, 0, 0.12);
}}

.krcs-stat::before {{
    content: "";
    position: absolute;
    left: 0;
    top: 0;
    right: 0;
    height: 4px;
    background: {RED_600};
}}

.krcs-stat:nth-child(2)::before {{ background: {CHARCOAL_600}; }}
.krcs-stat:nth-child(3)::before {{ background: {GREEN_600}; }}
.krcs-stat:nth-child(4)::before {{ background: {ROSE_400}; }}

.krcs-stat .value {{
    font-size: 1.85rem;
    font-weight: 800;
    line-height: 1.1;
}}

.krcs-stat .label {{
    font-size: 0.72rem;
    font-weight: 700;
    letter-spacing: 0.07em;
    text-transform: uppercase;
    opacity: 0.70;
    margin-top: 4px;
}}

/* ---------------- WORKFLOW GUIDE STEPS ---------------- */
.krcs-steps {{
    display: grid;
    grid-template-columns: repeat(5, minmax(0, 1fr));
    gap: 12px;
    margin: 0 0 22px 0;
}}

.krcs-step {{
    position: relative;
    padding: 14px 14px 12px 14px;
    border-radius: 14px;
    background: {COLOR_CARD_BG};
    border: 1px solid {COLOR_CARD_BORDER};
}}

.krcs-step .num {{
    width: 28px;
    height: 28px;
    border-radius: 50%;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    font-size: 0.84rem;
    font-weight: 800;
    color: {WHITE};
    background: {CHARCOAL_700};
    margin-bottom: 8px;
}}

.krcs-step .name {{
    font-size: 0.88rem;
    font-weight: 700;
    margin-bottom: 3px;
}}

.krcs-step .desc {{
    font-size: 0.76rem;
    opacity: 0.75;
    line-height: 1.35;
}}

.krcs-step.active {{
    background: rgba(209, 35, 44, 0.09);
    border-color: rgba(209, 35, 44, 0.60);
    box-shadow: 0 6px 16px rgba(209, 35, 44, 0.12);
}}

.krcs-step.active .num {{
    background: {RED_600};
}}

.krcs-step .here {{
    position: absolute;
    top: 10px;
    right: 10px;
    font-size: 0.60rem;
    font-weight: 800;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    padding: 2px 7px;
    border-radius: 999px;
    background: {RED_600};
    color: {WHITE};
}}

/* ---------------- PODIUM / LEADERBOARD ---------------- */
.dfx-podium {{
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
    margin: 4px 0 10px 0;
}}

.dfx-podium .item {{
    padding: 6px 13px;
    border-radius: 12px;
    font-size: 0.82rem;
    font-weight: 600;
    background: {COLOR_CARD_BG};
    border: 1px solid {COLOR_CARD_BORDER};
    display: inline-flex;
    align-items: center;
    gap: 6px;
}}

.dfx-podium .item.gold {{
    border-left: 4px solid {RED_600};
}}

.dfx-podium .item.silver {{
    border-left: 4px solid {CHARCOAL_600};
}}

.dfx-podium .item.bronze {{
    border-left: 4px solid {ROSE_400};
}}

/* ---------------- PROCESSING STAGE BOXES ---------------- */
.dfx-stage-box {{
    padding: 12px 14px;
    border-radius: 12px;
    margin-bottom: 8px;
    border: 1px solid {COLOR_CARD_BORDER};
    background: {COLOR_CARD_BG};
    transition: all 0.2s ease;
}}

.dfx-stage-box.completed {{
    border-left: 5px solid {GREEN_600};
    background: rgba(0, 167, 78, 0.07);
}}

.dfx-stage-box.running {{
    border-left: 5px solid {RED_600};
    background: rgba(209, 35, 44, 0.08);
    box-shadow: 0 4px 12px rgba(209, 35, 44, 0.12);
}}

.dfx-stage-box.pending {{
    border-left: 5px solid {CHARCOAL_400};
    opacity: 0.70;
}}

.dfx-stage-box.failed {{
    border-left: 5px solid {RED_600};
    background: rgba(209, 35, 44, 0.15);
}}

/* ---------------- NEXT STEP CARD ---------------- */
.st-key-next_section {{
    border: 1px solid rgba(209, 35, 44, 0.40);
    background: linear-gradient(135deg, rgba(209, 35, 44, 0.08), rgba(26, 89, 46, 0.08));
    border-radius: 16px;
    padding: 18px 22px 14px 22px;
    margin-top: 14px;
}}

/* ---------------- STREAMLIT WIDGET RESTYLING ---------------- */
/* Buttons — In Light Mode: crisp subtle green surface with bold black text ({CHARCOAL_900})
   for crystal-clear readability, smoothly transitioning to vibrant solid KRCS Green on hover with pure white text */
button[kind="primary"],
[data-testid="stBaseButton-primary"],
button[kind="secondary"],
[data-testid="stBaseButton-secondary"],
.stButton > button,
[data-testid="stDownloadButton"] > button,
[data-testid="stFormSubmitButton"] > button {{
    background: rgba(0, 167, 78, 0.08) !important;
    background-color: rgba(0, 167, 78, 0.08) !important;
    border: 1.5px solid {GREEN_600} !important;
    color: {CHARCOAL_900} !important;
    font-weight: 700 !important;
    border-radius: 10px !important;
    box-shadow: 0 2px 6px rgba(0, 0, 0, 0.05) !important;
    transition: all 0.15s ease !important;
}}

button[kind="primary"] *,
[data-testid="stBaseButton-primary"] *,
button[kind="secondary"] *,
[data-testid="stBaseButton-secondary"] *,
.stButton > button *,
[data-testid="stDownloadButton"] > button *,
[data-testid="stFormSubmitButton"] > button * {{
    color: {CHARCOAL_900} !important;
    font-weight: 700 !important;
}}

/* Hover state: Vibrant solid KRCS Green with crisp pure white text */
button[kind="primary"]:hover,
[data-testid="stBaseButton-primary"]:hover,
button[kind="secondary"]:hover,
[data-testid="stBaseButton-secondary"]:hover,
.stButton > button:hover,
[data-testid="stDownloadButton"] > button:hover,
[data-testid="stFormSubmitButton"] > button:hover {{
    background: linear-gradient(135deg, {GREEN_700}, {GREEN_800}) !important;
    background-color: {COLOR_BUTTON_HOVER_BG} !important;
    border-color: {GREEN_800} !important;
    color: {WHITE} !important;
    transform: translateY(-1px) !important;
    box-shadow: 0 6px 16px rgba(0, 167, 78, 0.35) !important;
}}

button[kind="primary"]:hover *,
[data-testid="stBaseButton-primary"]:hover *,
button[kind="secondary"]:hover *,
[data-testid="stBaseButton-secondary"]:hover *,
.stButton > button:hover *,
[data-testid="stDownloadButton"] > button:hover *,
[data-testid="stFormSubmitButton"] > button:hover * {{
    color: {WHITE} !important;
}}

/* Active state: Deep forest green */
button[kind="primary"]:active,
[data-testid="stBaseButton-primary"]:active,
button[kind="secondary"]:active,
[data-testid="stBaseButton-secondary"]:active,
.stButton > button:active,
[data-testid="stDownloadButton"] > button:active,
[data-testid="stFormSubmitButton"] > button:active {{
    background: {GREEN_900} !important;
    background-color: {GREEN_900} !important;
    border-color: {GREEN_950} !important;
    color: {WHITE} !important;
    transform: translateY(0px) !important;
}}

button[kind="primary"]:active *,
[data-testid="stBaseButton-primary"]:active *,
button[kind="secondary"]:active *,
[data-testid="stBaseButton-secondary"]:active *,
.stButton > button:active *,
[data-testid="stDownloadButton"] > button:active *,
[data-testid="stFormSubmitButton"] > button:active * {{
    color: {WHITE} !important;
}}

/* Focus visible state */
button[kind="primary"]:focus-visible,
[data-testid="stBaseButton-primary"]:focus-visible,
button[kind="secondary"]:focus-visible,
[data-testid="stBaseButton-secondary"]:focus-visible,
.stButton > button:focus-visible,
[data-testid="stDownloadButton"] > button:focus-visible,
[data-testid="stFormSubmitButton"] > button:focus-visible {{
    outline: 2px solid {GREEN_600} !important;
    outline-offset: 2px !important;
}}

/* Disabled buttons */
button:disabled,
button[disabled],
[data-testid^="stBaseButton"]:disabled,
.stButton > button:disabled,
[data-testid="stDownloadButton"] > button:disabled {{
    opacity: 0.50 !important;
    cursor: not-allowed !important;
    pointer-events: none !important;
    box-shadow: none !important;
    background: rgba(128, 128, 128, 0.08) !important;
    border-color: rgba(128, 128, 128, 0.25) !important;
    color: {CHARCOAL_500} !important;
}}

button:disabled *,
button[disabled] *,
[data-testid^="stBaseButton"]:disabled *,
.stButton > button:disabled *,
[data-testid="stDownloadButton"] > button:disabled * {{
    color: {CHARCOAL_500} !important;
}}

/* Metric Cards */
[data-testid="stMetric"] {{
    background: {COLOR_CARD_BG} !important;
    border: 1px solid {COLOR_CARD_BORDER} !important;
    border-radius: 14px !important;
    padding: 14px 18px 12px 18px !important;
    box-shadow: 0 4px 12px rgba(0, 0, 0, 0.08), 0 1px 3px rgba(0, 0, 0, 0.05) !important;
    transition: transform 0.15s ease, box-shadow 0.15s ease !important;
}}

[data-testid="stMetric"]:hover {{
    transform: translateY(-2px) !important;
    box-shadow: 0 8px 20px rgba(0, 0, 0, 0.12) !important;
}}

[data-testid="stMetricLabel"] p {{
    font-size: 0.76rem !important;
    font-weight: 700 !important;
    letter-spacing: 0.06em !important;
    text-transform: uppercase !important;
    opacity: 0.75 !important;
}}

[data-testid="stMetricValue"] {{
    font-size: 1.85rem !important;
    font-weight: 800 !important;
    line-height: 1.15 !important;
}}

/* Metric Delta Pill */
[data-testid="stMetricDelta"] {{
    border-radius: 999px !important;
    padding: 2px 10px !important;
    font-weight: 700 !important;
    font-size: 0.80rem !important;
    width: fit-content !important;
    display: inline-flex !important;
    align-items: center !important;
}}

[data-testid="stMetricDelta"] svg {{
    fill: currentColor !important;
}}

/* File Uploader Dropzone */
[data-testid="stFileUploaderDropzone"] {{
    border: 2px dashed rgba(209, 35, 44, 0.50) !important;
    border-radius: 16px !important;
    background: rgba(209, 35, 44, 0.04) !important;
    padding: 22px !important;
    transition: background 0.15s ease, border-color 0.15s ease;
}}

[data-testid="stFileUploaderDropzone"]:hover {{
    background: rgba(209, 35, 44, 0.08) !important;
    border-color: {RED_600} !important;
}}

/* Progress Bar Track & KRCS Green Animated Fill */
[data-testid="stProgress"] [data-testid="stProgressBarTrack"] {{
    background: rgba(128, 128, 128, 0.18) !important;
    border-radius: 999px !important;
    height: 12px !important;
    overflow: hidden !important;
}}

[data-testid="stProgressBarTrack"] > div,
[data-testid="stProgress"] div[role="progressbar"] [data-testid="stProgressBarTrack"] > div,
[data-testid="stProgress"] div[role="progressbar"] > div > div {{
    background: linear-gradient(90deg, {GREEN_600}, {PROGRESS_GRADIENT_STOP}) !important;
    background-color: {GREEN_600} !important;
    border-radius: 999px !important;
    transition: transform 0.3s ease, width 0.3s ease !important;
}}

/* Progress Bar Label (Percentage & Timing text alongside the bar) */
[data-testid="stProgress"] [data-testid="stMarkdownContainer"] p {{
    font-size: 0.86rem !important;
    font-weight: 700 !important;
    color: inherit !important;
    background: transparent !important;
    letter-spacing: 0.02em !important;
    margin-bottom: 5px !important;
}}

/* Tabs */
button[data-baseweb="tab"][aria-selected="true"] {{
    border-bottom-color: {GREEN_600} !important;
    color: {GREEN_600} !important;
    font-weight: 700 !important;
}}

/* Expanders & DataFrames */
[data-testid="stExpander"] {{
    border-radius: 12px !important;
    border: 1px solid {COLOR_CARD_BORDER} !important;
}}

[data-testid="stDataFrame"] {{
    border-radius: 12px !important;
    border: 1px solid {COLOR_CARD_BORDER} !important;
    overflow: hidden;
}}

/* Plotly Chart Container Frame */
[data-testid="stPlotlyChart"] {{
    border: 1px solid {COLOR_CARD_BORDER};
    border-radius: 14px;
    padding: 6px;
    background: rgba(128, 128, 128, 0.02);
}}

/* Footer */
.krcs-footer {{
    text-align: center;
    font-size: 0.76rem;
    opacity: 0.60;
    margin: 28px 0 8px 0;
    letter-spacing: 0.04em;
}}

/* ---------------- RESPONSIVE BREAKPOINTS ---------------- */
@media (max-width: 1000px) {{
    .krcs-steps {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
    .krcs-stats {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
    .krcs-hero, .dfx-hero-banner {{ padding: 22px 20px; }}
    .krcs-hero .title, .dfx-hero-banner .title {{ font-size: 1.8rem; }}
}}
</style>
"""

# =============================================================================
# 1.05 LIGHT THEME SPECIFIC OVERLAY CSS
# =============================================================================

_LIGHT_THEME_CSS = f"""
<style>
/* Explicit Light Mode Alert Surfaces — Strictly KRCS Palette, Zero Streamlit Blue/Yellow */
.stApp [data-testid="stAlert"],
.stApp .stAlert {{
    border: none !important;
    background: transparent !important;
    background-color: transparent !important;
    box-shadow: none !important;
    padding: 0 !important;
    margin: 0 0 1rem 0 !important;
}}

.stApp [data-testid="stAlertContainer"],
.stApp .stAlertContainer {{
    border-radius: 14px !important;
    overflow: hidden !important;
    box-shadow: 0 2px 8px rgba(0, 0, 0, 0.04) !important;
}}

.stApp [data-testid^="stAlertContent"],
.stApp .stAlert [data-testid^="stAlertContent"],
.stApp [data-testid="stAlertContainer"] > div,
.stApp [data-testid="stAlertContainer"] [data-testid^="stAlertContent"],
.stApp [data-testid="stAlertContainer"] [data-testid="stMarkdownContainer"],
.stApp div[class*="ep9twe70"] > div,
.stApp div[class*="ep9twe71"] {{
    background-color: transparent !important;
    background: transparent !important;
    border: none !important;
    box-shadow: none !important;
}}

.stApp [data-testid="stAlertContainer"],
.stApp [data-testid="stAlertContainer"] *,
.stApp [data-testid^="stAlertContent"],
.stApp [data-testid^="stAlertContent"] * {{
    color: {ALERT_LIGHT_TEXT} !important;
}}

.stApp [data-testid="stAlertContainer"] strong,
.stApp [data-testid="stAlertContainer"] b {{
    color: {CHARCOAL_950} !important;
    font-weight: 700 !important;
}}

/* Light Mode Info Alert: Soft Green Surface */
.stApp [data-testid="stAlertContainer"]:has([data-testid="stAlertContentInfo"]),
.stApp [data-testid="stAlertContainer"]:has(svg[data-testid="stIconMaterial-info"]),
.stApp [data-testid="stAlertContainer"]:has([data-testid*="Info"]),
.stApp .stAlertContainer:has([data-testid*="Info"]),
.stApp [data-testid="stAlertContainer"][role="status"]:not(:has([data-testid*="Success"])) {{
    background: {ALERT_LIGHT_INFO_BG} !important;
    background-color: {ALERT_LIGHT_INFO_BG} !important;
    border: 1.5px solid {ALERT_LIGHT_INFO_BORDER} !important;
}}

/* Light Mode Warning Alert: Soft Rose Surface (Zero Yellow) */
.stApp [data-testid="stAlertContainer"]:has([data-testid="stAlertContentWarning"]),
.stApp [data-testid="stAlertContainer"]:has(svg[data-testid="stIconMaterial-warning"]),
.stApp [data-testid="stAlertContainer"]:has([data-testid*="Warning"]),
.stApp .stAlertContainer:has([data-testid*="Warning"]),
.stApp [data-testid="stAlertContainer"][role="alert"]:not(:has([data-testid*="Error"])) {{
    background: {ALERT_LIGHT_WARNING_BG} !important;
    background-color: {ALERT_LIGHT_WARNING_BG} !important;
    border: 1.5px solid {ALERT_LIGHT_WARNING_BORDER} !important;
}}

/* Light Mode Success Alert: Soft Green Surface */
.stApp [data-testid="stAlertContainer"]:has([data-testid="stAlertContentSuccess"]),
.stApp [data-testid="stAlertContainer"]:has(svg[data-testid="stIconMaterial-check_circle"]),
.stApp [data-testid="stAlertContainer"]:has([data-testid*="Success"]),
.stApp .stAlertContainer:has([data-testid*="Success"]) {{
    background: {ALERT_LIGHT_SUCCESS_BG} !important;
    background-color: {ALERT_LIGHT_SUCCESS_BG} !important;
    border: 1.5px solid {ALERT_LIGHT_SUCCESS_BORDER} !important;
}}

/* Light Mode Error Alert: Soft Red Surface */
.stApp [data-testid="stAlertContainer"]:has([data-testid="stAlertContentError"]),
.stApp [data-testid="stAlertContainer"]:has(svg[data-testid="stIconMaterial-error"]),
.stApp [data-testid="stAlertContainer"]:has([data-testid*="Error"]),
.stApp .stAlertContainer:has([data-testid*="Error"]) {{
    background: {ALERT_LIGHT_ERROR_BG} !important;
    background-color: {ALERT_LIGHT_ERROR_BG} !important;
    border: 1.5px solid {ALERT_LIGHT_ERROR_BORDER} !important;
}}

.krcs-navbar-brand {{
    color: #21201E !important;
}}
</style>
"""


# =============================================================================
# 1.1 DARK THEME OVERLAY CSS
# =============================================================================

_DARK_THEME_CSS = f"""
<style>
/* Dark Theme System Overrides */
[data-testid="stAppViewContainer"],
.stApp,
body {{
    background-color: {CHARCOAL_900} !important;
    color: {CHARCOAL_100} !important;
}}

[data-testid="stHeader"] {{
    background-color: rgba(21, 20, 19, 0.96) !important;
    border-bottom: 1px solid rgba(255, 255, 255, 0.08) !important;
}}

.krcs-navbar-brand {{
    color: #FAF5F0 !important;
}}

[data-testid="stSidebar"],
[data-testid="stSidebarContent"] {{
    background-color: {CHARCOAL_800} !important;
    color: {CHARCOAL_100} !important;
    border-right: 1px solid rgba(255, 255, 255, 0.08) !important;
}}

/* Base typography in dark mode */
[data-testid="stAppViewContainer"] p,
[data-testid="stAppViewContainer"] span,
[data-testid="stAppViewContainer"] label,
[data-testid="stAppViewContainer"] div,
[data-testid="stAppViewContainer"] h1,
[data-testid="stAppViewContainer"] h2,
[data-testid="stAppViewContainer"] h3,
[data-testid="stAppViewContainer"] h4,
[data-testid="stAppViewContainer"] h5,
[data-testid="stAppViewContainer"] h6,
[data-testid="stSidebar"] p,
[data-testid="stSidebar"] span,
[data-testid="stSidebar"] label,
[data-testid="stSidebar"] div,
[data-testid="stSidebar"] h1,
[data-testid="stSidebar"] h2,
[data-testid="stSidebar"] h3,
[data-testid="stSidebar"] h4,
[data-testid="stSidebar"] h5,
[data-testid="stSidebar"] h6 {{
    color: {CHARCOAL_100};
}}

/* Secondary muted text */
[data-testid="stAppViewContainer"] .stCaption,
[data-testid="stSidebar"] .stCaption,
[data-testid="stAppViewContainer"] small {{
    color: {CHARCOAL_400} !important;
}}

/* Cards & containers in Dark Mode */
[data-testid="stMetric"],
[data-testid="stVerticalBlockBorderWrapper"],
div[data-testid="stVerticalBlockBorderWrapper"] > div,
.krcs-card,
.dfx-guidance-card,
.krcs-stat,
.krcs-step,
.dfx-stage-box,
[data-testid="stExpander"] {{
    background-color: {CHARCOAL_800} !important;
    border-color: rgba(255, 255, 255, 0.12) !important;
    box-shadow: 0 4px 16px rgba(0, 0, 0, 0.40), 0 1px 4px rgba(0, 0, 0, 0.25) !important;
    color: {CHARCOAL_100} !important;
}}

[data-testid="stExpander"] summary {{
    color: {CHARCOAL_100} !important;
    font-weight: 700 !important;
}}

[data-testid="stExpander"] summary svg {{
    fill: {CHARCOAL_100} !important;
}}

[data-testid="stMetricLabel"] p {{
    color: rgba(255, 255, 255, 0.70) !important;
}}

[data-testid="stMetricValue"] {{
    color: {WHITE} !important;
}}

/* Inputs & selects in dark mode */
[data-baseweb="input"] > div,
[data-baseweb="select"] > div,
[data-baseweb="popover"],
[data-baseweb="menu"],
input,
textarea,
select {{
    background-color: {CHARCOAL_800} !important;
    color: {WHITE} !important;
    border-color: rgba(255, 255, 255, 0.20) !important;
}}

[data-baseweb="select"] * {{
    color: {WHITE} !important;
}}

/* DataFrames and Tables in dark mode */
[data-testid="stDataFrame"],
[data-testid="stTable"] {{
    background-color: {CHARCOAL_800} !important;
    border-color: rgba(255, 255, 255, 0.12) !important;
}}

/* Podiums */
.dfx-podium .item {{
    background-color: {CHARCOAL_800} !important;
    border-color: rgba(255, 255, 255, 0.14) !important;
    color: {WHITE} !important;
}}

/* Inline code tags */
code:not([class*="language-"]) {{
    background-color: {CODE_INLINE_DARK_BG} !important;
    color: {CHARCOAL_100} !important;
    border: 1px solid rgba(255, 255, 255, 0.12) !important;
}}

/* Dividers */
hr {{
    border-color: rgba(255, 255, 255, 0.12) !important;
}}

/* Metric Delta Badges in Dark Mode — Crisp contrast with no white washout */
.stApp [data-testid="stMetricDelta"],
.stApp [data-testid="stMetricDelta"] > div,
.stApp [data-testid="stMetricDelta"] div,
.stApp [data-testid="stMetricDelta"] span,
.stApp div[class*="e1cukady5"] {{
    background-color: rgba(255, 255, 255, 0.12) !important;
    background: rgba(255, 255, 255, 0.12) !important;
    border-radius: 999px !important;
    color: {CHARCOAL_100} !important;
    font-weight: 700 !important;
}}

.stApp [data-testid="stMetricDelta"],
.stApp div[class*="e1cukady5"] {{
    border: 1px solid rgba(255, 255, 255, 0.22) !important;
    padding: 3px 10px !important;
    font-size: 0.82rem !important;
    width: fit-content !important;
    display: inline-flex !important;
    align-items: center !important;
}}

.stApp [data-testid="stMetricDelta"] *,
.stApp div[class*="e1cukady5"] * {{
    color: inherit !important;
    font-weight: 700 !important;
}}

.stApp [data-testid="stMetricDelta"] svg,
.stApp div[class*="e1cukady5"] svg {{
    fill: currentColor !important;
}}

.stApp [data-testid="stMetricDelta"]:has([data-testid="stMetricDeltaIcon-Up"]),
.stApp [data-testid="stMetricDelta"]:has([data-testid="stMetricDeltaIcon-Up"]) > div,
.stApp [data-testid="stMetricDelta"]:has([data-testid="stMetricDeltaIcon-Up"]) div,
.stApp [data-testid="stMetricDelta"]:has([data-testid="stMetricDeltaIcon-Up"]) span,
.stApp div[class*="e1cukady5"]:has([data-testid="stMetricDeltaIcon-Up"]) {{
    background: rgba(0, 167, 78, 0.24) !important;
    background-color: rgba(0, 167, 78, 0.24) !important;
    border-color: rgba(0, 167, 78, 0.55) !important;
    color: {COLOR_TEXT_SUCCESS_DARK} !important;
}}

.stApp [data-testid="stMetricDelta"]:has([data-testid="stMetricDeltaIcon-Down"]),
.stApp [data-testid="stMetricDelta"]:has([data-testid="stMetricDeltaIcon-Down"]) > div,
.stApp [data-testid="stMetricDelta"]:has([data-testid="stMetricDeltaIcon-Down"]) div,
.stApp [data-testid="stMetricDelta"]:has([data-testid="stMetricDeltaIcon-Down"]) span,
.stApp div[class*="e1cukady5"]:has([data-testid="stMetricDeltaIcon-Down"]) {{
    background: rgba(209, 35, 44, 0.24) !important;
    background-color: rgba(209, 35, 44, 0.24) !important;
    border-color: rgba(209, 35, 44, 0.55) !important;
    color: {COLOR_TEXT_DANGER_DARK} !important;
}}

/* Alerts & Info Callouts in Dark Mode — Replaces glaring white/cream cards with dark high-contrast surfaces */
.stApp [data-testid="stAlert"],
.stApp .stAlert {{
    border: none !important;
    background: transparent !important;
    background-color: transparent !important;
    box-shadow: none !important;
    padding: 0 !important;
    margin: 0 0 1rem 0 !important;
}}

.stApp [data-testid="stAlertContainer"],
.stApp .stAlertContainer,
.stApp div[class*="ep9twe70"] {{
    background-color: {ALERT_DARK_BG} !important;
    background: {ALERT_DARK_BG} !important;
    border: 1px solid rgba(255, 255, 255, 0.16) !important;
    border-radius: 14px !important;
    color: {CHARCOAL_100} !important;
    overflow: hidden !important;
}}

.stApp [data-testid^="stAlertContent"],
.stApp .stAlert [data-testid^="stAlertContent"],
.stApp [data-testid="stAlertContainer"] > div,
.stApp [data-testid="stAlertContainer"] [data-testid^="stAlertContent"],
.stApp [data-testid="stAlertContainer"] [data-testid="stMarkdownContainer"],
.stApp div[class*="ep9twe70"] > div,
.stApp div[class*="ep9twe71"] {{
    background-color: transparent !important;
    background: transparent !important;
    border: none !important;
    box-shadow: none !important;
}}

/* Base text contrast inside all alerts */
.stApp [data-testid="stAlertContainer"],
.stApp [data-testid="stAlertContainer"] *,
.stApp [data-testid^="stAlertContent"],
.stApp [data-testid^="stAlertContent"] *,
.stApp div[class*="ep9twe70"] *,
.stApp div[class*="ep9twe71"] * {{
    color: {CHARCOAL_100} !important;
}}

.stApp [data-testid="stAlertContainer"] p,
.stApp [data-testid="stAlertContainer"] span,
.stApp [data-testid="stAlertContainer"] label,
.stApp [data-testid="stAlertContainer"] div,
.stApp [data-testid="stAlertContainer"] [data-testid="stMarkdownContainer"] p,
.stApp div[class*="ep9twe70"] p,
.stApp div[class*="ep9twe70"] span,
.stApp div[class*="ep9twe70"] div {{
    color: {CHARCOAL_100} !important;
    font-weight: 500 !important;
}}

.stApp [data-testid="stAlertContainer"] strong,
.stApp [data-testid="stAlertContainer"] b,
.stApp div[class*="ep9twe70"] strong,
.stApp div[class*="ep9twe70"] b {{
    color: {WHITE} !important;
    font-weight: 700 !important;
}}

/* Inline code tags inside alerts */
.stApp [data-testid="stAlertContainer"] code,
.stApp div[class*="ep9twe70"] code {{
    background-color: {CHARCOAL_900} !important;
    color: {COLOR_TEXT_SUCCESS_DARK} !important;
    border: 1px solid rgba(255, 255, 255, 0.22) !important;
    padding: 2px 7px !important;
    border-radius: 6px !important;
    font-weight: 600 !important;
}}

/* 1. INFO Callout — Dark KRCS Green Surface */
.stApp [data-testid="stAlertContainer"]:has([data-testid="stAlertContentInfo"]),
.stApp [data-testid="stAlertContainer"]:has(svg[data-testid="stIconMaterial-info"]),
.stApp [data-testid="stAlertContainer"]:has([data-testid*="Info"]),
.stApp .stAlertContainer:has([data-testid*="Info"]),
.stApp [data-testid="stAlertContainer"][role="status"]:not(:has([data-testid*="Success"])),
.st-key-next_section [data-testid="stAlertContainer"],
.st-key-next_section .stAlertContainer,
div[class*="st-key-next_section"] [data-testid="stAlertContainer"],
div[class*="st-key-next_section"] .stAlertContainer {{
    background: {ALERT_DARK_INFO_BG} !important;
    background-color: {ALERT_DARK_INFO_BG} !important;
    border: 1.5px solid rgba(0, 167, 78, 0.50) !important;
    box-shadow: 0 4px 14px rgba(0, 0, 0, 0.30) !important;
}}

.stApp [data-testid="stAlertContainer"]:has([data-testid="stAlertContentInfo"]) svg,
.stApp [data-testid="stAlertContainer"]:has(svg[data-testid="stIconMaterial-info"]) svg,
.stApp [data-testid="stAlertContainer"]:has([data-testid*="Info"]) svg {{
    fill: {COLOR_TEXT_SUCCESS_DARK} !important;
    color: {COLOR_TEXT_SUCCESS_DARK} !important;
}}

/* 2. WARNING Callout — Dark Rose/Red Surface */
.stApp [data-testid="stAlertContainer"]:has([data-testid="stAlertContentWarning"]),
.stApp [data-testid="stAlertContainer"]:has(svg[data-testid="stIconMaterial-warning"]),
.stApp [data-testid="stAlertContainer"]:has([data-testid*="Warning"]),
.stApp .stAlertContainer:has([data-testid*="Warning"]),
.stApp [data-testid="stAlertContainer"][role="alert"]:not(:has([data-testid*="Error"])) {{
    background: {ALERT_DARK_WARNING_BG} !important;
    background-color: {ALERT_DARK_WARNING_BG} !important;
    border: 1.5px solid rgba(240, 112, 105, 0.55) !important;
    box-shadow: 0 4px 14px rgba(0, 0, 0, 0.30) !important;
}}

.stApp [data-testid="stAlertContainer"]:has([data-testid="stAlertContentWarning"]) svg,
.stApp [data-testid="stAlertContainer"]:has(svg[data-testid="stIconMaterial-warning"]) svg,
.stApp [data-testid="stAlertContainer"]:has([data-testid*="Warning"]) svg {{
    fill: {COLOR_TEXT_WARNING_DARK} !important;
    color: {COLOR_TEXT_WARNING_DARK} !important;
}}

/* 3. SUCCESS Callout — Dark Vibrant Green Surface */
.stApp [data-testid="stAlertContainer"]:has([data-testid="stAlertContentSuccess"]),
.stApp [data-testid="stAlertContainer"]:has(svg[data-testid="stIconMaterial-check_circle"]),
.stApp [data-testid="stAlertContainer"]:has([data-testid*="Success"]),
.stApp .stAlertContainer:has([data-testid*="Success"]) {{
    background: {ALERT_DARK_SUCCESS_BG} !important;
    background-color: {ALERT_DARK_SUCCESS_BG} !important;
    border: 1.5px solid rgba(69, 225, 121, 0.55) !important;
    box-shadow: 0 4px 14px rgba(0, 0, 0, 0.30) !important;
}}

.stApp [data-testid="stAlertContainer"]:has([data-testid="stAlertContentSuccess"]) svg,
.stApp [data-testid="stAlertContainer"]:has(svg[data-testid="stIconMaterial-check_circle"]) svg,
.stApp [data-testid="stAlertContainer"]:has([data-testid*="Success"]) svg {{
    fill: {COLOR_TEXT_SUCCESS_DARK} !important;
    color: {COLOR_TEXT_SUCCESS_DARK} !important;
}}

/* 4. ERROR Callout — Dark Crimson Surface */
.stApp [data-testid="stAlertContainer"]:has([data-testid="stAlertContentError"]),
.stApp [data-testid="stAlertContainer"]:has(svg[data-testid="stIconMaterial-error"]),
.stApp [data-testid="stAlertContainer"]:has([data-testid*="Error"]),
.stApp .stAlertContainer:has([data-testid*="Error"]) {{
    background: {ALERT_DARK_ERROR_BG} !important;
    background-color: {ALERT_DARK_ERROR_BG} !important;
    border: 1.5px solid rgba(209, 35, 44, 0.65) !important;
    box-shadow: 0 4px 14px rgba(0, 0, 0, 0.30) !important;
}}

.stApp [data-testid="stAlertContainer"]:has([data-testid="stAlertContentError"]) svg,
.stApp [data-testid="stAlertContainer"]:has(svg[data-testid="stIconMaterial-error"]) svg,
.stApp [data-testid="stAlertContainer"]:has([data-testid*="Error"]) svg {{
    fill: {COLOR_TEXT_DANGER_DARK} !important;
    color: {COLOR_TEXT_DANGER_DARK} !important;
}}

/* Direct fallback on stAlertContent elements */
.stApp [data-testid^="stAlertContent"] {{
    background-color: transparent !important;
}}

/* Code Blocks & Execution Activity Console in Dark Mode */
[data-testid="stCodeBlock"],
[data-testid="stCode"],
.stCode,
pre {{
    background-color: {CODE_CONSOLE_DARK_BG} !important;
    border: 1px solid rgba(255, 255, 255, 0.14) !important;
    border-radius: 12px !important;
    color: {COLOR_TEXT_SUCCESS_DARK} !important;
}}

[data-testid="stCodeBlock"] pre,
[data-testid="stCodeBlock"] code,
[data-testid="stCode"] pre,
[data-testid="stCode"] code,
.stCode pre,
.stCode code {{
    background-color: transparent !important;
    color: {COLOR_TEXT_SUCCESS_DARK} !important;
    font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, "Liberation Mono", "Courier New", monospace !important;
}}

/* Hero Pills & Badges High Contrast in Dark Mode */
.hero-pill,
.dfx-pill,
.dfx-badge {{
    background: rgba(255, 255, 255, 0.12) !important;
    background-color: rgba(255, 255, 255, 0.12) !important;
    border: 1px solid rgba(255, 255, 255, 0.26) !important;
    color: {WHITE} !important;
    font-weight: 700 !important;
    backdrop-filter: blur(8px) !important;
}}

.hero-pill *,
.dfx-pill *,
.dfx-badge * {{
    color: inherit !important;
}}

.hero-pill.charcoal,
.dfx-pill.info, .dfx-pill.neutral,
.dfx-badge.neutral {{
    background: rgba(255, 255, 255, 0.12) !important;
    background-color: rgba(255, 255, 255, 0.12) !important;
    border-color: rgba(255, 255, 255, 0.26) !important;
    color: {WHITE} !important;
}}

.hero-pill.green,
.dfx-pill.ok, .dfx-pill.success,
.dfx-badge.active, .dfx-badge.ok, .dfx-badge.success {{
    background: rgba(0, 167, 78, 0.28) !important;
    background-color: rgba(0, 167, 78, 0.28) !important;
    border-color: rgba(69, 225, 121, 0.65) !important;
    color: {COLOR_TEXT_SUCCESS_DARK} !important;
}}

.hero-pill.red,
.dfx-pill.bad, .dfx-pill.danger, .dfx-pill.error,
.dfx-badge.pending, .dfx-badge.bad, .dfx-badge.error, .dfx-badge.danger {{
    background: rgba(209, 35, 44, 0.28) !important;
    background-color: rgba(209, 35, 44, 0.28) !important;
    border-color: rgba(240, 112, 105, 0.65) !important;
    color: {COLOR_TEXT_DANGER_DARK} !important;
}}

.hero-pill.rose,
.dfx-pill.warn, .dfx-pill.warning,
.dfx-badge.warn, .dfx-badge.warning {{
    background: rgba(224, 117, 128, 0.28) !important;
    background-color: rgba(224, 117, 128, 0.28) !important;
    border-color: rgba(224, 117, 128, 0.65) !important;
    color: {COLOR_TEXT_WARNING_DARK} !important;
}}

.dfx-stepbadge {{
    display: inline-block;
    padding: 3px 10px;
    border-radius: 999px;
    font-size: 0.74rem;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.06em;
    background: rgba(209, 35, 44, 0.25) !important;
    border: 1px solid rgba(240, 112, 105, 0.65) !important;
    color: {COLOR_TEXT_DANGER_DARK} !important;
    margin-bottom: 8px;
}}

.dfx-stepbadge.green {{
    background: rgba(0, 167, 78, 0.25) !important;
    border-color: rgba(69, 225, 121, 0.65) !important;
    color: {COLOR_TEXT_SUCCESS_DARK} !important;
}}

/* Status Hero Banners in Dark Mode */
.dfx-hero {{
    background: linear-gradient(135deg, rgba(72, 71, 69, 0.35), rgba(33, 32, 30, 0.50)) !important;
    border-color: rgba(255, 255, 255, 0.16) !important;
    color: {WHITE} !important;
}}

.dfx-hero .sub {{
    color: rgba(255, 255, 255, 0.85) !important;
}}

.dfx-hero.error, .dfx-hero.bad {{
    background: linear-gradient(135deg, rgba(209, 35, 44, 0.30), rgba(68, 12, 12, 0.45)) !important;
    border-color: rgba(240, 112, 105, 0.60) !important;
}}

.dfx-hero.warn {{
    background: linear-gradient(135deg, rgba(224, 117, 128, 0.28), rgba(53, 52, 50, 0.45)) !important;
    border-color: rgba(224, 117, 128, 0.60) !important;
}}

.dfx-hero.success, .dfx-hero.ok {{
    background: linear-gradient(135deg, rgba(0, 167, 78, 0.28), rgba(5, 46, 19, 0.45)) !important;
    border-color: rgba(69, 225, 121, 0.60) !important;
}}

/* Next Section workflow step card in Dark Mode */
.st-key-next_section,
div[class*="st-key-next_section"] {{
    border: 1.5px solid rgba(0, 167, 78, 0.45) !important;
    background: linear-gradient(135deg, rgba(0, 167, 78, 0.12), rgba(26, 89, 46, 0.18)) !important;
    border-radius: 16px !important;
    padding: 18px 22px 14px 22px !important;
    margin-top: 14px !important;
}}

.st-key-next_section [data-testid="stAlertContainer"],
.st-key-next_section .stAlertContainer,
div[class*="st-key-next_section"] [data-testid="stAlertContainer"],
div[class*="st-key-next_section"] .stAlertContainer {{
    background: {ALERT_DARK_INFO_BG} !important;
    background-color: {ALERT_DARK_INFO_BG} !important;
    border: 1.5px solid rgba(0, 167, 78, 0.55) !important;
}}

.st-key-next_section [data-testid="stAlertContainer"] *,
.st-key-next_section .stAlertContainer *,
div[class*="st-key-next_section"] [data-testid="stAlertContainer"] *,
div[class*="st-key-next_section"] .stAlertContainer *,
.st-key-next_section [data-testid^="stAlertContent"] *,
div[class*="st-key-next_section"] [data-testid^="stAlertContent"] * {{
    color: {CHARCOAL_100} !important;
}}

.st-key-next_section [data-testid="stAlertContainer"] svg,
.st-key-next_section .stAlertContainer svg,
div[class*="st-key-next_section"] [data-testid="stAlertContainer"] svg,
div[class*="st-key-next_section"] .stAlertContainer svg,
.st-key-next_section [data-testid^="stAlertContent"] svg,
div[class*="st-key-next_section"] [data-testid^="stAlertContent"] svg {{
    fill: {COLOR_TEXT_SUCCESS_DARK} !important;
    color: {COLOR_TEXT_SUCCESS_DARK} !important;
}}

/* Progress Bar in dark mode */
[data-testid="stProgress"] [data-testid="stProgressBarTrack"] {{
    background: rgba(255, 255, 255, 0.14) !important;
}}

[data-testid="stProgress"] [data-testid="stMarkdownContainer"] p {{
    color: {CHARCOAL_100} !important;
}}

/* Primary buttons in dark mode — Solid vibrant KRCS Green */
button[kind="primary"],
[data-testid="stBaseButton-primary"],
.stButton > button[kind="primary"],
[data-testid="stDownloadButton"] > button,
[data-testid="stFormSubmitButton"] > button {{
    background: linear-gradient(135deg, {GREEN_600}, {GREEN_700}) !important;
    background-color: {GREEN_600} !important;
    border: 1px solid {GREEN_900} !important;
    color: {WHITE} !important;
    font-weight: 700 !important;
    box-shadow: 0 4px 12px rgba(0, 167, 78, 0.35) !important;
}}

button[kind="primary"]:hover,
[data-testid="stBaseButton-primary"]:hover,
.stButton > button[kind="primary"]:hover {{
    background: linear-gradient(135deg, {GREEN_500}, {GREEN_600}) !important;
    background-color: {GREEN_700} !important;
    color: {WHITE} !important;
    transform: translateY(-1px) !important;
}}

button[kind="primary"] *,
[data-testid="stBaseButton-primary"] *,
.stButton > button[kind="primary"] *,
[data-testid="stDownloadButton"] > button *,
[data-testid="stFormSubmitButton"] > button * {{
    color: {WHITE} !important;
}}

/* Secondary buttons contrast in dark mode */
button[kind="secondary"],
[data-testid="stBaseButton-secondary"],
.stButton > button:not([kind="primary"]) {{
    background: rgba(0, 167, 78, 0.20) !important;
    border: 1.5px solid {GREEN_500} !important;
    color: {COLOR_TEXT_SUCCESS_DARK} !important;
}}

button[kind="secondary"] *,
[data-testid="stBaseButton-secondary"] *,
.stButton > button:not([kind="primary"]) * {{
    color: {COLOR_TEXT_SUCCESS_DARK} !important;
}}

button[kind="secondary"]:hover,
[data-testid="stBaseButton-secondary"]:hover,
.stButton > button:not([kind="primary"]):hover {{
    background: linear-gradient(135deg, {GREEN_600}, {GREEN_700}) !important;
    border-color: {GREEN_700} !important;
    color: {WHITE} !important;
}}

button[kind="secondary"]:hover *,
[data-testid="stBaseButton-secondary"]:hover *,
.stButton > button:not([kind="primary"]):hover * {{
    color: {WHITE} !important;
}}
</style>
"""


# =============================================================================
# 2. UI CONTAINER & INJECTION FUNCTIONS
# =============================================================================

@st.cache_resource
def _krcs_svg() -> str:
    """Reads, strips XML prolog/DOCTYPE, recolors charcoal to currentColor, and caches KRCS SVG logo."""
    svg_path = Path(__file__).resolve().parent.parent / "assets" / "krcs_60_years.svg"
    if not svg_path.exists():
        return ""
    with open(svg_path, "r", encoding="utf-8") as f:
        content = f.read()

    # 1. Strip XML prolog, DOCTYPE, and comments
    content = re.sub(r"<\?xml[^>]*\?>", "", content, flags=re.IGNORECASE)
    content = re.sub(r"<!DOCTYPE[^>]*>", "", content, flags=re.IGNORECASE)
    content = re.sub(r"<!--.*?-->", "", content, flags=re.DOTALL)
    content = content.strip()

    # 2. Replace charcoal (#21201e, rgb(33,32,30), case-insensitive) in fill="..." and style/class blocks
    charcoal_re = r"#(?:21201[eE]|393837|3e3c3b|4c4a49|3f3d3c|474544|464443|41403f|4b4948|484645|444241|353535|262626|111(?:111)?|101(?:010)?)|rgb\(33,\s*32,\s*30\)"
    content = re.sub(
        rf'fill=["\'](?:{charcoal_re})["\']',
        'fill="currentColor"',
        content,
        flags=re.IGNORECASE,
    )
    content = re.sub(
        rf'fill:\s*(?:{charcoal_re})',
        'fill:currentColor',
        content,
        flags=re.IGNORECASE,
    )

    # 3. Add class="krcs-logo" role="img" aria-label="Kenya Red Cross Society, 60 Years" to <svg>
    def _clean_svg_tag(match: re.Match) -> str:
        attrs = match.group(1)
        attrs = re.sub(r'\s+class=["\'][^"\']*["\']', "", attrs)
        attrs = re.sub(r'\s+role=["\'][^"\']*["\']', "", attrs)
        attrs = re.sub(r'\s+aria-label=["\'][^"\']*["\']', "", attrs)
        attrs = re.sub(r'\s+width=["\'][^"\']*["\']', "", attrs)
        attrs = re.sub(r'\s+height=["\'][^"\']*["\']', "", attrs)
        return f'<svg class="krcs-logo" role="img" aria-label="Kenya Red Cross Society, 60 Years"{attrs}>'

    content = re.sub(r"<svg([^>]*)>", _clean_svg_tag, content, count=1)
    return content


def inject_krcs_logo() -> None:
    """Injects KRCS 60 Years SVG logo into top navbar replacing the Deploy button."""
    svg_markup = _krcs_svg()
    if not svg_markup:
        return

    payload = f"""
<style>
/* 1. Hide Deploy button properly across Streamlit versions */
.stDeployButton,
[data-testid="stAppDeployButton"],
[data-testid="stDeployButton"] {{
    display: none !important;
}}

/* 2. KRCS Top Navbar Brand Container (Always visible at Left of Top Navbar) */
.krcs-navbar-brand {{
    position: fixed;
    top: 0;
    left: 1.5rem;
    right: auto;
    height: var(--header-height, 3.75rem);
    display: flex;
    align-items: center;
    z-index: 999992;
    pointer-events: none;
    color: var(--text-color, inherit);
    transition: left 0.3s ease;
}}

/* Ensure responsiveness to Streamlit dark theme settings */
[data-theme="dark"] .krcs-navbar-brand,
.stApp[data-theme="dark"] .krcs-navbar-brand,
[data-testid="stAppViewContainer"].dark .krcs-navbar-brand {{
    color: #FAF5F0 !important;
}}

/* 3. KRCS SVG Logo sizing & crisp geometric rendering */
.krcs-logo {{
    height: 50px;
    max-height: calc(100% - 10px);
    width: auto;
    display: block;
    shape-rendering: geometricPrecision;
}}
</style>
<div class="krcs-navbar-brand" id="krcs-navbar-brand">
    {svg_markup}
</div>
"""
    st.markdown(payload, unsafe_allow_html=True)

    # Inject the sidebar-aware logo positioning script via a zero-height component.
    # st.markdown drops <script> tags; st.components.v1.html() runs JS inside an iframe
    # that shares the same origin, so window.parent.document reaches the main app DOM.
    import streamlit.components.v1 as _components
    _components.html(
        """
<script>
(function () {
    'use strict';
    var PARENT = window.parent.document;
    var COLLAPSE_BTN = '[data-testid="stSidebarCollapseButton"]';
    var EXPAND_BTN   = '[data-testid="stExpandSidebarButton"]';
    var SIDEBAR_SEL  = '[data-testid="stSidebar"]';
    var BRAND_ID     = 'krcs-navbar-brand';

    function updateLogoPos() {
        var brands = PARENT.querySelectorAll('.krcs-navbar-brand');
        if (!brands.length) return;

        // Deduplicate visually without removing React-owned DOM nodes:
        // calling .remove() detaches a node React still tracks and causes
        // "NotFoundError: Failed to execute 'removeChild' on 'Node'" on module switch.
        var brand = brands[0];
        brand.style.display = '';
        for (var i = 1; i < brands.length; i++) {
            brands[i].style.display = 'none';
        }

        var sidebar     = PARENT.querySelector(SIDEBAR_SEL);
        var collapseBtn = PARENT.querySelector(COLLAPSE_BTN);
        var expandBtn   = PARENT.querySelector(EXPAND_BTN);

        if (collapseBtn && sidebar) {
            // Sidebar is EXPANDED — keep logo in the top-left of the sidebar
            brand.style.left = '1.5rem';
        } else if (expandBtn) {
            // Sidebar is COLLAPSED — clear of the expand toggle button (~46px)
            brand.style.left = '4.25rem';
        } else {
            brand.style.left = '1.5rem';
        }
        brand.style.transition = 'left 0.3s ease';
    }

    function init() {
        var brand = PARENT.getElementById(BRAND_ID)
                    || PARENT.querySelector('.krcs-navbar-brand');
        if (!brand) { setTimeout(init, 150); return; }

        updateLogoPos();

        // Replace any prior observer/listener so reruns never leak duplicate observers.
        if (window.parent.__krcsBrandObs) {
            try { window.parent.__krcsBrandObs.disconnect(); } catch (e) {}
        }
        if (window.parent.__krcsBrandResize) {
            try { window.parent.removeEventListener('resize', window.parent.__krcsBrandResize); } catch (e) {}
        }

        // Watch for sidebar toggle (attribute changes on stSidebar or body child changes)
        var obs = new MutationObserver(function (mutations) {
            var hit = mutations.some(function (m) {
                return m.type === 'childList'
                    || (m.type === 'attributes'
                        && (m.attributeName === 'aria-expanded'
                            || m.attributeName === 'style'
                            || m.attributeName === 'class'));
            });
            if (hit) updateLogoPos();
        });
        obs.observe(PARENT.body, {
            childList: true,
            subtree: true,
            attributes: true,
            attributeFilter: ['aria-expanded', 'style', 'class', 'data-testid']
        });
        window.parent.__krcsBrandObs = obs;
        window.parent.__krcsBrandResize = updateLogoPos;
        window.parent.addEventListener('resize', updateLogoPos);
    }

    if (PARENT.readyState === 'loading') {
        PARENT.addEventListener('DOMContentLoaded', init);
    } else {
        init();
    }
})();
</script>
""",
        height=0,
    )


def inject_theme(extra_css: str = "") -> None:
    """Injects the unified Kenya Red Cross Society design system CSS once.

    Safely combines the master stylesheet with theme mode (Light/Dark) and page overrides.
    """
    mode = st.session_state.get("theme_mode", "light")
    css_payload = [_THEME_CSS]
    if mode == "dark":
        css_payload.append(_DARK_THEME_CSS)
    else:
        css_payload.append(_LIGHT_THEME_CSS)
    if extra_css:
        css_payload.append(f"<style>{extra_css}</style>")
    st.markdown("\n".join(css_payload), unsafe_allow_html=True)
    inject_krcs_logo()


def inject_scoped_css(css: str) -> None:
    """Injects a snippet of component or section-scoped CSS into the DOM.

    Use this for section-specific styling (such as metric card accent stripes)
    after inject_theme() has already initialized the master stylesheet.
    """
    if css:
        st.markdown(f"<style>{css}</style>", unsafe_allow_html=True)


def section_container(key: str) -> Any:
    """Creates a keyed container so scoped CSS targeting works reliably.

    Gracefully falls back to plain st.container() on Streamlit < 1.39.
    """
    try:
        return st.container(key=key)
    except TypeError:
        return st.container()


def card_container(
    key: str | None = None,
    *,
    height: int | str | None = None,
    vertical_alignment: str | None = None,
) -> Any:
    """Creates a bordered container for unified card presentations.

    Gracefully handles versions where key, border, height, or vertical_alignment is not accepted.
    """
    kwargs: dict[str, Any] = {"border": True}
    if key:
        kwargs["key"] = key
    if height is not None:
        kwargs["height"] = height
    if vertical_alignment is not None:
        kwargs["vertical_alignment"] = vertical_alignment
    try:
        return st.container(**kwargs)
    except TypeError:
        try:
            if key:
                return st.container(border=True, key=key)
            return st.container(border=True)
        except TypeError:
            return st.container()


def escape_text(val: object) -> str:
    """Safe HTML entity escape for all dynamic strings."""
    return html.escape(str(val) if val is not None else "")


# =============================================================================
# 3. HTML COMPONENT BUILDERS
# =============================================================================

def hero_html(
    title: str,
    subtitle: str,
    badges: list[tuple[str, str]] | None = None,
    eyebrow: str = "DATAFLOW REPORTING SYSTEM",
    compact: bool = False,
    right_graphic_html: str = "",
) -> str:
    """Generates the standardized KRCS dark gradient hero banner.

    Args:
        title: Main hero title (can contain HTML for emphasis or span tags).
        subtitle: Secondary descriptive explanation.
        badges: Optional list of (label, variant) tuples.
        eyebrow: Top kicker uppercase text.
        compact: Whether to render in dense layout (for analytical pages).
        right_graphic_html: Optional right-aligned SVG or illustration.
    """
    compact_cls = " compact" if compact else ""
    pills_markup = ""
    if badges:
        pill_items = []
        for label, variant in badges:
            v = variant.lower() if variant else "neutral"
            pill_items.append(f'<span class="hero-pill {escape_text(v)}">{escape_text(label)}</span>')
        pills_markup = f'<div class="pills">{"".join(pill_items)}</div>'

    deco_markup = right_graphic_html
    if not deco_markup and not compact:
        deco_markup = (
            '<svg class="deco" viewBox="0 0 360 260" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">'
            f'<circle cx="250" cy="90" r="120" fill="none" stroke="{HERO_DECO_CORAL}" stroke-opacity="0.30" stroke-width="2"/>'
            f'<circle cx="250" cy="90" r="80"  fill="none" stroke="{HERO_DECO_ROSE}" stroke-opacity="0.30" stroke-width="2"/>'
            f'<circle cx="250" cy="90" r="40"  fill="{HERO_DECO_RED}" fill-opacity="0.40"/>'
            f'<circle cx="120" cy="190" r="26" fill="{HERO_DECO_GREEN}" fill-opacity="0.35"/>'
            f'<circle cx="320" cy="200" r="14" fill="{HERO_DECO_ROSE}" fill-opacity="0.45"/>'
            '</svg>'
        )

    parts = [
        f'<div class="krcs-hero{compact_cls}">',
        deco_markup,
        f'<div class="eyebrow">{escape_text(eyebrow)}</div>',
        f'<div class="title">{title}</div>',
        f'<div class="tagline">{escape_text(subtitle)}</div>',
        pills_markup,
        '</div>',
    ]
    return "".join(part for part in parts if part)


def badge_html(label: str, variant: str = "neutral", icon: str = "") -> str:
    """Generates an individual status chip/badge."""
    icon_prefix = f"{icon} " if icon else ""
    return f'<span class="dfx-badge {escape_text(variant)}">{icon_prefix}{escape_text(label)}</span>'


def badges_html(badges: list[tuple[str, str]]) -> str:
    """Renders a flex container of badges."""
    rendered = [badge_html(label, variant) for label, variant in badges]
    return f'<div class="dfx-badges">{"".join(rendered)}</div>'


def pill_html(label: str, variant: str = "ok", icon: str = "") -> str:
    """Generates an individual status pill."""
    icon_prefix = f"{icon} " if icon else ""
    return f'<span class="dfx-pill {escape_text(variant)}">{icon_prefix}{escape_text(label)}</span>'


def podium_html(label: str, county: str, val_str: str, medal_type: str = "gold") -> str:
    """Generates a podium card item for regional top performers."""
    medals = {
        "gold": "🥇",
        "silver": "🥈",
        "bronze": "🥉",
    }
    icon = medals.get(medal_type.lower(), "🏅")
    return (
        f'<div class="item {escape_text(medal_type.lower())}">'
        f'<span>{icon} <b>{escape_text(label)}:</b> {escape_text(county)} ({escape_text(val_str)})</span>'
        f'</div>'
    )


def metric_card_accent_css(key: str, accents: list[str]) -> str:
    """Generates scoped CSS rules to give each metric card in a container a distinctive left edge and elevation shadow.

    Args:
        key: The key used in st.container(key=key).
        accents: List of hex color strings, one for each column child.
    """
    css_rules = [
        f".st-key-{key} [data-testid=\"stMetric\"] {{"
        f"    border-radius: 14px !important;"
        f"    border: 1px solid {COLOR_CARD_BORDER} !important;"
        f"    border-left: 5px solid {RED_600} !important;"
        f"    box-shadow: 0 4px 12px rgba(0, 0, 0, 0.08), 0 1px 3px rgba(0, 0, 0, 0.05) !important;"
        f"    background: {COLOR_CARD_BG} !important;"
        f"}}",
        f".st-key-{key} [data-testid=\"stMetric\"]:hover {{"
        f"    transform: translateY(-2px) !important;"
        f"    box-shadow: 0 8px 20px rgba(0, 0, 0, 0.12) !important;"
        f"}}",
    ]
    for i, color in enumerate(accents, start=1):
        css_rules.append(
            f'.st-key-{key} [data-testid="stHorizontalBlock"] > div:nth-child({i}) '
            f'[data-testid="stMetric"] {{ border-left-color: {color} !important; }}'
        )
    return "\n".join(css_rules)


def footer_html(version: str | None = None) -> str:
    """Renders the standard KRCS data governance footer."""
    resolved_version = version if version is not None else get_version_tag()
    return (
        f'<div class="krcs-footer">'
        f'Kenya Red Cross Society &mdash; Global Fund HIV/TB Key Population Data Platform &bull; {escape_text(resolved_version)}<br/>'
        f'Strict Data Governance: All calculations computed in core analytics engine. Local execution only.'
        f'</div>'
    )
