"""DATAFLOW About Page.

Implements Master Brief §11 and .agents/rule.md:
- Pure KRCS design system palette (Charcoal, Red, Rose, Green).
- System information, dynamic version metadata, architecture overview, and confidentiality notices.
"""

from __future__ import annotations

import platform
import sys
from pathlib import Path

import streamlit as st

from core.version import get_app_version_label, get_version_tag
from ui.session import render_access_guard
from ui.theme import footer_html, hero_html, inject_theme


def render_about() -> None:
    inject_theme()

    st.title("ℹ️ About DATAFLOW")
    st.caption("Automated Data Management, Quality Assurance & Reporting System")

    if not render_access_guard("About"):
        return

    ver_tag = get_version_tag()
    ver_label = get_app_version_label()

    st.markdown(
        hero_html(
            title=f"{ver_label} — Architecture & System Info",
            subtitle="Automated, local, privacy-preserving analytical pipeline engineered for Kenyan Key Population and AYP Global Fund reporting.",
            badges=[
                (f"🏷️ Release {ver_tag}", "green"),
                ("🔒 100% Offline Localhost", "green"),
                ("🛡️ Zero PII Leakage", "green"),
                ("⚡ Calamine Acceleration", "charcoal"),
            ],
            eyebrow="ABOUT DATAFLOW",
            compact=True,
        ),
        unsafe_allow_html=True,
    )

    st.markdown(
        f"""
        ### {ver_label} (Multi-Module Platform, Power BI Sync & High-Speed Period Engine)
        **DATAFLOW** is an automated, local, privacy-preserving data management and analytical platform
        engineered to convert Kenyan Key Population cohort registers (FSW, MSM, PWID, TG, VP) and Adolescents &
        Young People trackers (Integrated AYP & AYPLHIV) into verified data structures, DQA exception workbooks,
        and standardized multi-tab Excel reporting packages.
        """
    )

    st.divider()

    col1, col2 = st.columns(2)

    with col1:
        st.markdown("#### 🚀 Core Capabilities")
        st.markdown(
            """
            - **Multi-Population Ingestion:** Ingests complex multi-header Excel (`.xlsx`, `.xls`, `.xlsb`) registers.
            - **Vectorized Cleaning:** Standardizes phone numbers, dates, viral load titles, and missing geography.
            - **19-Rule DQA Engine:** Evaluates demographic and clinical rules (Duplicate UIC, Negative on ART, etc.).
            - **Analytical Engine:** Calculates all 48 Global Fund indicators and KPLHIV cascade metrics.
            - **Excel Reporting Exporter:** Produces formatted workbooks with dynamic `=SUM()` formulas, Cascadia Code headers, Candara body, and freeze panes.
            """
        )

    with col2:
        st.markdown("#### 🛡️ Privacy & Security Standards")
        st.markdown(
            """
            - **100% Local Execution:** Bound strictly to `127.0.0.1:8501` with telemetry disabled.
            - **Zero Identifier Leakage:** No client UICs, names, or phone numbers in logs, tracebacks, or metadata.
            - **Deterministic Masking:** Optional `MASK-XXXX` salted pseudo-hashing preserving cross-sheet linkage.
            - **Supervisory Override Audit:** Immutable append-only audit trail in `runtime/audit/override_log.jsonl`.
            - **Clean Session Hygiene:** All temporary working files purged on session reset.
            """
        )

    st.divider()

    st.warning(
        """
        **CONFIDENTIAL HEALTH DATA NOTICE:**
        This system processes sensitive Key Population health records subject to the **Kenya Data Protection Act 2019**
        and the **National AIDS & STI Control Programme (NASCOP)** data governance guidelines.
        Exported unmasked packages must never be transmitted over unsecured channels or shared with unauthorized entities.
        """,
        icon="⚠️",
    )

    with st.expander("💻 System Runtime Environment", expanded=False):
        st.write(f"• **Application Version:** `{ver_label} (Git Tag: {ver_tag})`")
        st.write(f"• **Python Version:** `{sys.version}`")
        st.write(f"• **Streamlit Version:** `{st.__version__}`")
        st.write(
            f"• **Operating System:** `{platform.system()} {platform.release()} ({platform.machine()})`"
        )
        st.write("• **Network Binding:** `127.0.0.1:8501 (Localhost Only)`")
        st.write("• **Telemetry / Usage Stats:** `Disabled (gatherUsageStats = false)`")

    with st.expander(f"🏷️ Release Notes & Changelog ({ver_tag})", expanded=False):
        st.markdown(
            """
            #### What's New in DATAFLOW v1.0.6
            - **Power BI Desktop Integration & OneDrive Sync:** Crash-safe staged publication of deduplicated KVP (`KVP_Register.csv`, `KVP_Summary.xlsx`) and AGYW (`AGYW_Register.csv`, `AGYW_Summary.xlsx`) datasets with SHA-256 verification, atomic manifest/history rollback, and OneDrive mirror verification.
            - **UIC Export & Publication Deduplication:** Vectorized, deterministic `deduplicate_register_by_uic()` cleanup ensures cleaned KVP and AGYW registers match unique-client cohort counts across Excel exports and Power BI outputs.
            - **High-Speed Period Switching (Q1, Q2, SEM):** Vectorized geography standardization, period-scoped demographic and display summary caching, and reusable cleaned-register OpenXML worksheet components across Dashboard, Analytics, and Export Reports.
            - **Unified Release Metadata Sync:** Dynamic application version and release tag (`v1.0.6`) across About pages, footers, Excel run metadata, and Power BI manifests.

            #### Earlier Release: DATAFLOW v1.0.5
            - **Multi-Module Platform Gateway:** Seamless switching between Key Populations (KP) and Adolescents & Young People (AYP/AGYW) workflows with complete session isolation.
            - **Dynamic Reporting Period Engine (Q1, Q2, SEM):** Removed period filtering during upload; ingestion and DQA process full 6-month registers, while Analytics and Export Reports dynamically support Q1 (first 3 months), Q2 (remaining 3 months), and SEM (all 6 months deduplicated).
            - **Extra-Client Bug Eradication:** Fixed `NaN` truthiness bug in `any_in_unique_allrows` that caused blank/missing UICs to evaluate as positive.
            - **PrEP Cascade Deduplication:** Evaluates encounter row status directly, preventing double-counting of multi-encounter clients while capturing all active statuses (Initiated, Refill, Restarted, Switched).
            - **Full 3-Month Quarterly Coverage:** Verified across Defined Package, PrEP, and HTS cascades, ensuring clients receiving services in Month 1 (July) are 100% counted in Q1.
            - **Reference Dataset Validation:** 100% mathematical concordance against real Transgender (`TG Register.xlsb`, 2,856 rows) and PWID (`PWID Register_September 2026.xlsb`, 19,432 rows) reference workbooks.
            - **KRCS Design System Tokens:** Unified elevation, consistent box shadows across KP and AYP cards, and WCAG 2.1 AA accessible contrast.
            """
        )

    st.divider()
    st.subheader("🩺 Diagnostic Support Bundle")
    st.caption(
        "Generate a sanitized diagnostic ZIP archive containing environment specs, configuration hashes, "
        "and redacted logs (with zero client identifiers or PII) for technical assistance."
    )
    from core.diagnostics import build_diagnostic_bundle

    if st.button("Generate Diagnostic Support Bundle 📦", type="primary", use_container_width=True):
        bundle_path = build_diagnostic_bundle()
        st.session_state["diag_bundle_path"] = str(bundle_path)
        st.success(f"Diagnostic bundle generated: `{bundle_path.name}`")

    bundle_path_str = st.session_state.get("diag_bundle_path")
    if bundle_path_str and Path(bundle_path_str).exists():
        with open(bundle_path_str, "rb") as bf:
            bbytes = bf.read()
        st.download_button(
            label="Download Diagnostic Support Bundle (.zip) 📥",
            data=bbytes,
            file_name=Path(bundle_path_str).name,
            mime="application/zip",
            type="secondary",
            use_container_width=True,
        )

    # Standard KRCS Footer
    st.markdown(footer_html(), unsafe_allow_html=True)


render_about()
