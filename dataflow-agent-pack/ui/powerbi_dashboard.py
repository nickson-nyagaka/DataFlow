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
from ui.theme import card_container, footer_html, hero_html  # noqa: E402

IFRAME_HEIGHT_PX = 850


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
