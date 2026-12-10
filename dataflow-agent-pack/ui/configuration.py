"""DATAFLOW Configuration Page.

Implements Master Brief §11 and .agents/rule.md:
- Pure KRCS design system palette (Charcoal, Red, Rose, Green).
- Read-only viewer of effective YAML configurations, active compatibility switches,
  reporting templates, and validation rule registry.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import streamlit as st

from core.compat import CompatSwitches
from core.validation import RULE_DEFINITIONS
from ui.session import render_access_guard
from ui.theme import footer_html, hero_html, inject_theme

# Project root (dataflow-agent-pack/) — config files live here regardless of
# the process working directory (e.g. repo root on Streamlit Cloud).
_PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _resolve_config_path(relative: str) -> Path:
    """Resolve a config-relative path anchored at the project root.

    Falls back to the cwd-relative path when the project-root candidate does
    not exist, preserving local behaviour.
    """
    anchored = _PROJECT_ROOT / relative
    if anchored.exists():
        return anchored
    return Path(relative)


def render_configuration() -> None:
    inject_theme()

    st.title("⚙️ System Configuration")
    st.caption(
        "Read-only inspection of effective configuration files, schema rules, and legacy compatibility switches."
    )

    if not render_access_guard("Configuration"):
        return

    st.markdown(
        hero_html(
            title="System & Schema Configuration Registry",
            subtitle="Read-only inspection of YAML population schemas, reporting templates, and DQA rule definitions.",
            badges=[
                ("🔒 Read-Only Inspection", "charcoal"),
                ("🛡️ 19 DQA Rules", "green"),
                ("⚙️ 5 Typologies", "charcoal"),
            ],
            eyebrow="SYSTEM CONFIGURATION",
            compact=True,
        ),
        unsafe_allow_html=True,
    )

    tab1, tab2, tab3, tab4 = st.tabs(
        [
            "Population Configurations",
            "Excel Template Layouts",
            "Compatibility Switches",
            "DQA Rule Registry",
        ]
    )

    # Tab 1: Population Config
    with tab1:
        st.subheader("1. Population Schema Configuration")
        pop_choice = st.selectbox(
            "Select Population Schema",
            options=["FSW", "MSM", "PWID", "TG", "VP"],
            index=0,
        )
        pop_file = f"config/populations/{pop_choice.lower()}.yaml"
        pop_path = _resolve_config_path(pop_file)
        if pop_path.exists():
            content = pop_path.read_text(encoding="utf-8")
            st.code(content, language="yaml")
        else:
            st.warning(f"Configuration file not found: `{pop_path}`")

    # Tab 2: Excel Templates
    with tab2:
        st.subheader("2. Excel Reporting Layout Templates")
        tmpl_rel = "config/reporting/excel_templates.yaml"
        tmpl_path = _resolve_config_path(tmpl_rel)
        if tmpl_path.exists():
            tmpl_content = tmpl_path.read_text(encoding="utf-8")
            st.code(tmpl_content, language="yaml")
        else:
            st.warning(f"Template configuration file not found: `{tmpl_path}`")

    # Tab 3: Compatibility Switches
    with tab3:
        st.subheader("3. Legacy Compatibility Switches (Decisions D-020..D-028)")
        st.caption("Active bug-compatibility flags isolated from the legacy notebook oracle.")

        compat_path = _resolve_config_path("config/compat.yaml")
        if compat_path.exists():
            st.code(compat_path.read_text(encoding="utf-8"), language="yaml")
        else:
            # Fallback to CompatSwitches dataclass defaults
            switches = CompatSwitches()
            switch_data = [
                {"Switch": k, "Active Default": str(v)} for k, v in switches.__dict__.items()
            ]
            st.table(pd.DataFrame(switch_data))

    # Tab 4: DQA Rule Registry
    with tab4:
        st.subheader("4. DQA Validation Rules Registry")
        st.caption("The 19 clinical and demographic validation rules enforcing cohort integrity.")

        rule_data = [
            {
                "Rule ID": r.id,
                "Name": r.name,
                "Severity": r.severity,
                "Target Sheet": r.sheet_target,
                "Description": r.description,
            }
            for r in RULE_DEFINITIONS.values()
        ]
        st.dataframe(pd.DataFrame(rule_data), use_container_width=True, hide_index=True)

    # Power BI Integration & Targets Management (KVP)
    from ui.powerbi_widgets import render_powerbi_integration_settings, render_powerbi_targets_section

    render_powerbi_integration_settings("kp")
    render_powerbi_targets_section("KVP", key_prefix="cfg")

    # Standard KRCS Footer
    st.markdown(footer_html(), unsafe_allow_html=True)


render_configuration()
