"""DATAFLOW Power BI Dashboard Page — Embedded Power BI Service Report.

Renders the secure Power BI Service embedded KPI dashboard via iframe.
Report access, workspace permissions, and any row-level security are
enforced by Microsoft Entra ID / Power BI Service — never by this app.
"""

from __future__ import annotations

import sys
from pathlib import Path

# Ensure project root takes precedence in sys.path
_ROOT = str(Path(__file__).resolve().parent.parent)
if sys.path and sys.path[0] != _ROOT:
    if _ROOT in sys.path:
        sys.path.remove(_ROOT)
    sys.path.insert(0, _ROOT)

import streamlit as st  # noqa: E402

from core.powerbi import (  # noqa: E402
    PowerBIEmbedConfig,
    is_desktop_launch_supported,
    resolve_powerbi_embed_config,
)
from core.theme_tokens import (  # noqa: E402
    CHARCOAL_900,
    GREEN_500,
    GREEN_600,
    GREEN_700,
    GREEN_800,
    GREEN_900,
    WHITE,
)
from ui.theme import (  # noqa: E402
    card_container,
    footer_html,
    hero_html,
    inject_scoped_css,
)

IFRAME_HEIGHT_PX = 850


def _powerbi_link_button_css() -> str:
    """CSS that renders ``st.link_button`` like the app's themed buttons.

    ``st.link_button`` emits an anchor, which the theme's ``button`` rules do
    not cover — this mirrors the light/dark button states including hover.
    """
    dark = st.session_state.get("theme_mode", "light") == "dark"
    if dark:
        base_bg = f"linear-gradient(135deg, {GREEN_600}, {GREEN_700})"
        base_border = GREEN_900
        base_color = WHITE
        hover_bg = f"linear-gradient(135deg, {GREEN_500}, {GREEN_600})"
        hover_border = GREEN_700
        active_bg = GREEN_800
        base_shadow = "0 4px 12px rgba(0, 167, 78, 0.35)"
        hover_shadow = "0 6px 16px rgba(0, 167, 78, 0.45)"
    else:
        base_bg = "rgba(0, 167, 78, 0.08)"
        base_border = GREEN_600
        base_color = CHARCOAL_900
        hover_bg = f"linear-gradient(135deg, {GREEN_700}, {GREEN_800})"
        hover_border = GREEN_800
        active_bg = GREEN_900
        base_shadow = "0 2px 6px rgba(0, 0, 0, 0.05)"
        hover_shadow = "0 6px 16px rgba(0, 167, 78, 0.35)"

    return f"""
[data-testid^="stBaseLinkButton"] {{
    display: inline-flex !important;
    align-items: center !important;
    justify-content: center !important;
    gap: 0.4rem !important;
    background: {base_bg} !important;
    border: 1.5px solid {base_border} !important;
    border-radius: 10px !important;
    color: {base_color} !important;
    font-weight: 700 !important;
    padding: 0.45rem 1rem !important;
    text-decoration: none !important;
    box-shadow: {base_shadow} !important;
    transition: all 0.15s ease !important;
    cursor: pointer !important;
}}
[data-testid^="stBaseLinkButton"] *,
[data-testid^="stBaseLinkButton"] * * {{
    color: {base_color} !important;
    font-weight: 700 !important;
}}
[data-testid^="stBaseLinkButton"]:hover {{
    background: {hover_bg} !important;
    border-color: {hover_border} !important;
    color: {WHITE} !important;
    transform: translateY(-1px) !important;
    box-shadow: {hover_shadow} !important;
}}
[data-testid^="stBaseLinkButton"]:hover *,
[data-testid^="stBaseLinkButton"]:hover * * {{
    color: {WHITE} !important;
}}
[data-testid^="stBaseLinkButton"]:active {{
    background: {active_bg} !important;
    border-color: {active_bg} !important;
    color: {WHITE} !important;
    transform: translateY(0px) !important;
}}
[data-testid^="stBaseLinkButton"]:focus-visible {{
    outline: 2px solid {GREEN_600} !important;
    outline-offset: 2px !important;
}}
"""


def _load_embed_config() -> PowerBIEmbedConfig:
    """Reads ``powerbi.embed_url`` from Streamlit secrets, failing soft."""
    try:
        secrets = dict(st.secrets)
    except Exception:
        secrets = None
    return resolve_powerbi_embed_config(secrets=secrets)


def _render_not_configured(diagnostic: str) -> None:
    with card_container("card_pbi_embed_missing"):
        st.warning(
            "**Power BI dashboard is not configured for this environment.**",
            icon="⚠️",
        )
        st.markdown(
            f"{diagnostic}\n\n"
            "To enable the embedded dashboard, configure the embed URL "
            "in Streamlit secrets:\n\n"
            "```toml\n"
            "[powerbi]\n"
            'embed_url = "https://app.powerbi.com/reportEmbed'
            '?reportId=<REPORT_ID>&autoAuth=true'
            '&ctid=<TENANT_ID>&actionBarEnabled=true"\n'
            "```\n\n"
            "- **Local development:** place it in "
            "`.streamlit/secrets.toml` (git-ignored).\n"
            "- **Streamlit Cloud:** add it under "
            "*App settings → Secrets* as TOML, or set the "
            "`POWERBI_EMBED_URL` environment variable.\n\n"
            "Contact your Power BI administrator for the secure embed URL."
        )


def render_powerbi_dashboard() -> None:
    """Renders the embedded Power BI Service KPI dashboard page."""
    st.markdown(
        hero_html(
            title="Power BI KPI Dashboard",
            subtitle=(
                "Secure embedded executive dashboard hosted in "
                "Power BI Service. "
                "Access is enforced by Microsoft Entra ID and Power BI "
                "workspace permissions."
            ),
            eyebrow="EXECUTIVE REPORTING",
            badges=[
                ("🔒 Power BI Service", "green"),
                ("🛡️ Entra ID Secured", "red"),
                ("📊 Live Report", "charcoal"),
            ],
            compact=True,
        ),
        unsafe_allow_html=True,
    )

    embed = _load_embed_config()
    if not embed.configured or not embed.embed_url:
        _render_not_configured(embed.diagnostic)
        st.markdown(footer_html(), unsafe_allow_html=True)
        return

    inject_scoped_css(_powerbi_link_button_css())

    link_col, meta_col = st.columns([1, 4])
    with link_col:
        st.link_button(
            "🔗 Open in Power BI",
            embed.embed_url,
            help="Opens the full report in Power BI Service in a new tab.",
        )
    with meta_col:
        meta_parts = []
        if embed.report_id:
            meta_parts.append(f"Report `{embed.report_id}`")
        if embed.tenant_id:
            meta_parts.append(f"Tenant `{embed.tenant_id}`")
        if meta_parts:
            st.caption(" &nbsp;|&nbsp; ".join(meta_parts))

    with card_container("card_pbi_embed_frame"):
        st.iframe(
            src=embed.embed_url,
            height=IFRAME_HEIGHT_PX,
        )

    st.caption(
        "If you see an access or sign-in prompt inside the report, your "
        "account needs viewer permission on the Power BI workspace. "
        "Row-level security, where configured in the dataset, is applied "
        "by Power BI itself."
    )

    if is_desktop_launch_supported():
        st.caption(
            "💻 **Windows workstations:** you can also open the local "
            "`.pbix` workbook via the *Open Power BI Dashboard* button "
            "in the sidebar or Configuration page."
        )

    st.markdown(footer_html(), unsafe_allow_html=True)


render_powerbi_dashboard()
