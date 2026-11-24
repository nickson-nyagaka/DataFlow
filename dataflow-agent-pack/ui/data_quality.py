"""DATAFLOW Data Quality Assurance (DQA) Page — Clinical Integrity & Rule Audit.

Primary Audience: Monitoring & Evaluation (M&E) Specialists, Clinical Supervisors, Data Officers.
Primary Question: "What data quality anomalies exist across demographic and clinical fields, are there critical exceptions, and what remediation actions are required?"

Strictly adheres to Master Brief §11, Decisions D-040, D-041, D-042, and .agents/rule.md:
- Presentation layer only (Zero analytical calculations).
- Pure KRCS design system palette (Charcoal, Red, Rose, Green).
- Exception review grouped by severity (Critical Red-600, Major Rose-400, Minor Charcoal-600).
- Aggregate summary table (rule ID, name, severity, count, remediation).
- Multi-field supervisory override protocol for Critical exceptions requiring authorized name and >= 20 char reason.
- Standalone DQA exceptions workbook generation and download for facility-level follow-up.
"""

from __future__ import annotations

import html
import sys
from pathlib import Path

# Ensure project root takes precedence in sys.path
_ROOT = str(Path(__file__).resolve().parent.parent)
if sys.path and sys.path[0] != _ROOT:
    if _ROOT in sys.path:
        sys.path.remove(_ROOT)
    sys.path.insert(0, _ROOT)

import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

from core.override import OverrideManager  # noqa: E402
from core.theme_tokens import (  # noqa: E402
    CHARCOAL_600,
    GREEN_600,
    RED_600,
    ROSE_400,
)
from core.validation import RULE_DEFINITIONS  # noqa: E402
from core.workflow_manager import WorkflowStage  # noqa: E402
from reporting.dqa_exporter import export_dqa_exceptions_workbook  # noqa: E402
from ui.session import (  # noqa: E402
    advance_workflow_stage,
    get_active_pipeline_result,
    render_access_guard,
)
from ui.theme import (  # noqa: E402
    badge_html,
    badges_html,
    card_container,
    escape_text,
    footer_html,
    hero_html,
    inject_theme,
    metric_card_accent_css,
    pill_html,
    section_container,
)

_section_container = section_container
_card_container = card_container
_esc = escape_text


def render_data_quality() -> None:
    # Dynamic metric card accents for dqa_cards
    dqa_accents = metric_card_accent_css("dqa_cards", [RED_600, ROSE_400, CHARCOAL_600, GREEN_600])
    inject_theme(extra_css=dqa_accents)

    st.title("🛡️ Data Quality Assurance (DQA)")
    st.caption("Clinical Integrity & Rule Audit — Exception review grouped by severity, supervisory overrides, and remediation.")

    # Guard check
    if not render_access_guard("Data Quality"):
        return

    # 1. Retrieve active session pipeline result (resolving current upload if present)
    result = get_active_pipeline_result()
    if not result:
        st.warning("No processed cohort records available. Please run processing first.", icon="⚠️")
        return

    dqa = result.dqa_results
    file_hash = result.input_file_hash
    population = result.population
    period_mode = result.period_mode
    file_name = result.input_file_name

    crit_n = dqa.severity_counts.get("Critical", 0)
    major_n = dqa.severity_counts.get("Major", 0)
    minor_n = dqa.severity_counts.get("Minor", 0)
    total_exceptions = dqa.total_exceptions

    override_mgr: OverrideManager = st.session_state.get("override_manager")
    if override_mgr is None:
        override_mgr = OverrideManager()
        st.session_state["override_manager"] = override_mgr

    critical_counts = dqa.get_critical_counts()
    block_on_crit = st.session_state.get("block_on_critical", False)
    is_blocked, blocking_reasons, is_prov = override_mgr.check_export_status(
        dqa_results=dqa,
        file_hash=file_hash,
        block_on_critical=block_on_crit,
    )

    # 2. Executive Hero Banner
    status_label = f"{crit_n} Critical Exceptions Detected" if crit_n > 0 else ("Review Recommended" if major_n > 0 else "Verified Clean Register")
    hero_badges = [
        (f"🛡️ {status_label}", "red" if crit_n > 0 else ("rose" if major_n > 0 else "green")),
        (f"📋 {total_exceptions:,} Total Exceptions", "charcoal"),
        (f"👥 Typology: {population}", "charcoal"),
        (f"🗓️ Period: {period_mode}", "charcoal"),
    ]

    st.markdown(
        hero_html(
            title="Data Quality Assurance & Clinical Verification",
            subtitle=f"Workbook: {file_name} — Clinical exception validation, supervisory overrides & audit integrity.",
            badges=hero_badges,
            eyebrow="QUALITY AUDIT & GOVERNANCE",
            compact=True,
        ),
        unsafe_allow_html=True,
    )

    # Context Badges
    st.markdown(
        badges_html([
            (f"🔴 {crit_n:,} Critical", "bad" if crit_n > 0 else "neutral"),
            (f"🟠 {major_n:,} Major", "warn" if major_n > 0 else "neutral"),
            (f"⚪ {minor_n:,} Minor", "neutral"),
            (f"🔑 Hash: {file_hash[:16]}...", "neutral"),
        ]),
        unsafe_allow_html=True,
    )

    # 3. Severity Summary Metrics
    with _section_container("dqa_cards"):
        c1, c2, c3, c4 = st.columns(4)
        c1.metric(
            label="Critical (Blocking)",
            value=f"{crit_n:,}",
            delta="Requires Action" if crit_n > 0 else "0 Defects",
            delta_color="inverse" if crit_n > 0 else "normal",
            help="High-severity data discrepancies (e.g. invalid dates, age out of range, missing core IDs).",
        )
        c2.metric(
            label="Major Exceptions",
            value=f"{major_n:,}",
            delta="Review" if major_n > 0 else "Clean",
            delta_color="inverse" if major_n > 0 else "normal",
            help="Clinical and service linkage inconsistencies.",
        )
        c3.metric(
            label="Minor Exceptions",
            value=f"{minor_n:,}",
            delta="Informational",
            delta_color="off",
            help="Formatting anomalies, extra spaces, or non-standard casing.",
        )
        c4.metric(
            label="Total DQA Findings",
            value=f"{total_exceptions:,}",
            delta=f"{result.total_cohort:,} Records Evaluated",
            delta_color="off",
            help="Sum of all data quality exceptions across all evaluated rules.",
        )

    st.markdown("<div style='height: 12px;'></div>", unsafe_allow_html=True)

    # 4. Critical Warning & Export Advisory Notice
    if critical_counts:
        st.warning(
            f"**Critical Data Quality Notice ({crit_n:,} exception records detected):**\n\n"
            f"{blocking_reasons[0] if blocking_reasons else 'Critical exceptions were detected in the source cohort.'}\n\n"
            "**Notice:** All master Excel reporting packages and export workbooks remain accessible for download on the Export Reports page. "
            "Supervisors may log a formal clinical review or operational justification below if required.",
            icon="⚠️",
        )
    elif is_prov:
        st.info(
            "**PROVISIONAL Mode Active:** Critical exceptions acknowledged under supervisory override. Master Excel packages will be stamped `PROVISIONAL`.",
            icon="ℹ️",
        )
    elif total_exceptions == 0:
        st.success(
            "**Clean Quality Verification:** 0 Data Quality exceptions detected across all rules. All cohort records meet approved standards.",
            icon="✅",
        )

    # 5. Supervisory Override Protocol (Decision D-042)
    if critical_counts and block_on_crit:
        with st.expander("✍️ Authorize Critical DQA Override (Supervisory Access)", expanded=is_blocked):
            st.markdown(
                "Supervisors may authorize provisional export by recording their full name and an "
                "operational / clinical justification of at least 20 characters per Critical rule. "
                "This action is logged in `runtime/audit/override_log.jsonl` with zero client identifiers."
            )

            unoverridden = [
                r
                for r, cnt in critical_counts.items()
                if not (
                    r in override_mgr.overrides
                    and override_mgr.overrides[r].is_valid_for(file_hash, cnt)
                )
            ]

            if not unoverridden:
                st.success("All Critical rules for this workbook have valid active overrides.")
            else:
                with st.form("override_form", clear_on_submit=False):
                    rule_to_override = st.selectbox(
                        "Critical Rule to Override",
                        options=unoverridden,
                        format_func=lambda r: (
                            f"{r} ({critical_counts[r]} exceptions) — {RULE_DEFINITIONS.get(r).name if r in RULE_DEFINITIONS else r}"
                        ),
                    )
                    auth_name = st.text_input(
                        "Authorized Supervisor Name *",
                        placeholder="e.g. Dr. Jane Doe (Program Lead / M&E Director)",
                    )
                    auth_reason = st.text_area(
                        "Clinical / Operational Justification * (min 20 characters)",
                        placeholder="Explain why records are accepted provisionally and describe remediation steps...",
                    )
                    submitted = st.form_submit_button("Authorize and Log Override", type="primary")

                    if submitted:
                        try:
                            override_mgr.record_override(
                                rule_id=rule_to_override,
                                authorized_by=auth_name,
                                reason=auth_reason,
                                file_hash=file_hash,
                                exception_count=critical_counts[rule_to_override],
                            )
                            st.success(
                                f"Override recorded for `{rule_to_override}`. Logged to audit trail.",
                                icon="✅",
                            )
                            st.rerun()
                        except ValueError as err:
                            st.error(f"Override rejected: {err}", icon="❌")

    st.divider()

    # 6. Aggregate Exceptions Registry Table
    st.subheader("📋 DQA Exceptions Aggregate Registry")
    st.caption("Detailed catalog of all triggered rules, affected sheets, exception counts, and recommended actions.")

    if not dqa.exceptions_df.empty:
        agg_rows = []
        for rule_id, count in dqa.rule_counts.items():
            rule_def = RULE_DEFINITIONS.get(rule_id)
            agg_rows.append(
                {
                    "Rule ID": rule_id,
                    "Rule Name": rule_def.name if rule_def else rule_id,
                    "Severity": rule_def.severity if rule_def else "Unknown",
                    "Sheet Target": rule_def.sheet_target if rule_def else "Register",
                    "Exceptions Count": count,
                    "Suggested Action": rule_def.suggested_action if rule_def else "Review record in Excel",
                }
            )

        agg_df = pd.DataFrame(agg_rows)

        # Severity filter
        sev_choice = st.radio(
            "Filter Registry by Severity",
            options=["All", "Critical", "Major", "Minor"],
            horizontal=True,
        )
        if sev_choice != "All":
            agg_df = agg_df[agg_df["Severity"] == sev_choice]

        st.dataframe(
            agg_df,
            use_container_width=True,
            hide_index=True,
            column_config={
                "Exceptions Count": st.column_config.NumberColumn(format="%d"),
            },
        )
    else:
        st.info("No exceptions recorded for this cohort register.")

    # 7. Standalone DQA Exceptions Workbook Download (Always accessible per Decision D-042)
    st.divider()
    st.subheader("📥 Export Standalone DQA Exceptions Workbook")
    st.caption("Providers, Sub-Recipients, and facility teams can use this workbook to trace and correct invalid cohort entries in Excel.")

    dqa_path = Path("runtime/temporary") / f"dqa_exceptions_{population}_{period_mode}.xlsx"
    export_dqa_exceptions_workbook(
        exceptions_df=dqa.exceptions_df,
        output_path=dqa_path,
    )

    if dqa_path.exists():
        with open(dqa_path, "rb") as f:
            dqa_bytes = f.read()

        d_col1, d_col2 = st.columns([1, 1])
        with d_col1:
            st.download_button(
                label=f"📥 Download Standalone DQA Exceptions Workbook ({population}_{period_mode}.xlsx)",
                data=dqa_bytes,
                file_name=f"DATAFLOW_DQA_Exceptions_{population}_{period_mode}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                use_container_width=True,
                type="secondary",
            )
        with d_col2:
            st.caption(f"✓ Standalone remedial workbook containing {len(dqa.exceptions_df):,} line-level exception rows.")

    # 8. Workflow Progression: Continue to Dashboard
    with _section_container("next_section"):
        st.subheader("🏁 Next Workflow Step")
        st.caption("Acknowledge review of the DQA findings above to unlock the Executive Performance Dashboard.")

        col_ack, col_btn = st.columns([2, 1])
        with col_ack:
            st.info("Proceeding to the Dashboard certifies that data quality findings have been reviewed for this cohort.")
        with col_btn:
            if st.button("📊 Continue to Dashboard ➡️", type="primary", use_container_width=True):
                st.session_state["dqa_reviewed"] = True
                advance_workflow_stage(WorkflowStage.DQA_REVIEWED)
                st.switch_page("ui/dashboard.py")

    # Standard KRCS Footer
    st.markdown(footer_html(), unsafe_allow_html=True)


render_data_quality()
