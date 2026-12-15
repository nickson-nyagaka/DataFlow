"""DATAFLOW Upload Page — Landing Page, Cohort Register Ingestion & Pre-Flight Validation.

Primary Audience: Monitoring & Evaluation (M&E) Specialists, Data Officers, Lead Analysts.
Primary Question: "Is this workbook structurally sound, does it match approved DataFlow templates, and is it ready for automated processing?"

Strictly adheres to Master Brief §3, §4, §5 and Decisions D-040/D-041:
- Landing-page presentation in the Kenya Red Cross palette (hero, capability strip, workflow guide,
  keyed containers, cards, hover lift) mirroring the Dashboard and Analytics design system.
- Actionable, non-technical pre-flight validation reporting with downloadable audit artifacts.
- Deterministic SHA-256 file hashing and session state synchronization.
- Seamless sequential progression to Stage 1–5 processing.
"""

from __future__ import annotations

import html
import io
import re
import sys
import textwrap
from pathlib import Path

# Ensure project root takes precedence in sys.path
_ROOT = str(Path(__file__).resolve().parent.parent)
if sys.path and sys.path[0] != _ROOT:
    if _ROOT in sys.path:
        sys.path.remove(_ROOT)
    sys.path.insert(0, _ROOT)

import openpyxl  # noqa: E402
import streamlit as st  # noqa: E402

from core.runner import compute_file_hash  # noqa: E402
from core.template_validator import validate_kp_template_concordance  # noqa: E402
from core.theme_tokens import (  # noqa: E402
    HERO_DECO_CORAL,
    HERO_DECO_GREEN,
    HERO_DECO_RED,
    HERO_DECO_ROSE,
)
from core.workflow_manager import WorkflowStage  # noqa: E402
from ui.session import advance_workflow_stage, render_access_guard  # noqa: E402
from ui.theme import (  # noqa: E402
    badge_html,
    badges_html,
    card_container,
    escape_text,
    footer_html,
    inject_theme,
    pill_html,
    section_container,
)

VALID_EXTENSIONS = {".xlsx", ".xls", ".xlsb", ".csv"}
POPULATIONS = ["FSW", "MSM", "PWID", "TG", "VP"]
PERIOD_MODES = ["SEM", "Q1", "Q2"]
POPULATION_CHOICES = ["Select Population Type", "FSW", "MSM", "PWID", "TG", "VP"]
PERIOD_CHOICES = ["Select Period", "SEM", "Q1", "Q2"]

# Backwards-compatible aliases for internal functions
_section_container = section_container
_card_container = card_container
_esc = escape_text


def _format_size(num_bytes: int) -> str:
    """Formats byte counts cleanly (KB or MB)."""
    if num_bytes < 1024 * 1024:
        return f"{num_bytes / 1024:.1f} KB"
    return f"{num_bytes / (1024 * 1024):.2f} MB"


def _hero_html() -> str:
    """Landing hero: brand, tagline and trust pills (decorative SVG is abstract, not an emblem)."""
    return textwrap.dedent(f"""
    <div class="krcs-hero">
        <svg class="deco" viewBox="0 0 360 260" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
            <circle cx="250" cy="90" r="120" fill="none" stroke="{HERO_DECO_CORAL}" stroke-opacity="0.35" stroke-width="2"/>
            <circle cx="250" cy="90" r="80"  fill="none" stroke="{HERO_DECO_ROSE}" stroke-opacity="0.35" stroke-width="2"/>
            <circle cx="250" cy="90" r="40"  fill="{HERO_DECO_RED}" fill-opacity="0.45"/>
            <circle cx="120" cy="190" r="26" fill="{HERO_DECO_GREEN}" fill-opacity="0.40"/>
            <circle cx="320" cy="200" r="14" fill="{HERO_DECO_ROSE}" fill-opacity="0.55"/>
        </svg>
        <div class="eyebrow">Key Population Data Platform</div>
        <div class="title">Data<span>Flow</span></div>
        <div class="tagline">
            Turn raw Key Population registers into verified, Global Fund-ready insight &mdash;
            validated, processed and visualised in one secure workspace.
        </div>
        <div class="sub">Cohort Register Ingestion &amp; Pre-Flight Validation &mdash; automated template structure inspection, worksheet verification, and typology concordance.</div>
        <div class="pills">
            <span class="hero-pill green">🛡️ Pre-Flight Verification</span>
            <span class="hero-pill red">🔒 100% Localhost / Offline</span>
            <span class="hero-pill">⚡ Calamine Acceleration</span>
        </div>
    </div>
    """).strip()


def _stats_html() -> str:
    """Capability strip (counts come straight from the page constants)."""
    return textwrap.dedent(f"""
    <div class="krcs-stats">
        <div class="krcs-stat"><div class="value">{len(POPULATIONS)}</div><div class="label">Key Population Typologies</div></div>
        <div class="krcs-stat"><div class="value">{len(PERIOD_MODES)}</div><div class="label">Reporting Period Modes</div></div>
        <div class="krcs-stat"><div class="value">{len(VALID_EXTENSIONS)}</div><div class="label">Supported File Formats</div></div>
        <div class="krcs-stat"><div class="value">SHA-256</div><div class="label">Deterministic File Integrity</div></div>
    </div>
    """).strip()


def _steps_html() -> str:
    """Five-step workflow guide; step 1 is the page the user is on."""
    steps = [
        ("1", "Upload &amp; Validate", "Select typology, then upload complete 6-month register to verify workbook structure.", True),
        ("2", "Process", "Multi-stage cleaning, normalisation and DQA exception checks.", False),
        ("3", "Dashboard", "Executive performance cockpit and regional coverage.", False),
        ("4", "Analytics", "Cascades, demographics and facility-level tables.", False),
        ("5", "Export Reports", "Generate consolidated Global Fund workbooks.", False),
    ]
    cards = []
    for num, name, desc, active in steps:
        cls = "krcs-step active" if active else "krcs-step"
        here = '<span class="here">You are here</span>' if active else ""
        cards.append(
            f'<div class="{cls}">{here}<div class="num">{num}</div>'
            f'<div class="name">{name}</div><div class="desc">{desc}</div></div>'
        )
    return f'<div class="krcs-steps">{"".join(cards)}</div>'


def detect_population_from_name(filename: str) -> str:
    """Heuristic population detection from filename using token matching; returns UNKNOWN if undetected."""
    name_upper = filename.upper()
    for pop in ["PWID", "MSM", "TG", "VP", "FSW"]:
        if re.search(rf"(?:^|[\s_\-.\(\)\[\]]){pop}(?:$|[\s_\-.\(\)\[\]])", name_upper):
            return pop
    return "UNKNOWN"


def detect_population_from_content(file_bytes: bytes, ext: str) -> str:
    """Inspects Register sheet header/rows for typology type column values."""
    if ext in [".xlsx", ".xlsb", ".xls", ".xlsm"]:
        try:
            from python_calamine import CalamineWorkbook

            wb = CalamineWorkbook.from_filelike(io.BytesIO(file_bytes))
            for s in wb.sheet_names:
                if any(x in s.upper() for x in ["REGISTER", "REG"]):
                    rows = wb.get_sheet_by_name(s).to_python()
                    for r_idx in range(min(5, len(rows))):
                        row = rows[r_idx]
                        for c_idx, cell in enumerate(row):
                            c_str = str(cell).strip().lower()
                            if any(k in c_str for k in ["key/vulnerable population", "typology", "population type"]):
                                for data_r in rows[r_idx + 1 : r_idx + 20]:
                                    if len(data_r) > c_idx and data_r[c_idx]:
                                        val = str(data_r[c_idx]).strip().upper()
                                        if val in POPULATIONS:
                                            return val
        except Exception:
            pass
    return "UNKNOWN"


def validate_uploaded_bytes(
    file_bytes: bytes, file_name: str, population: str
) -> tuple[bool, str | None]:
    """Validates uploaded file structure without exposing client identifiers.

    Returns (is_valid, error_message).
    """
    ext = Path(file_name).suffix.lower()
    if ext not in VALID_EXTENSIONS:
        return (
            False,
            f"Unsupported file extension '{ext}'. Please upload an Excel workbook (.xlsx, .xls, .xlsb) or CSV.",
        )

    if len(file_bytes) == 0:
        return False, "The uploaded file is empty (0 bytes). Please upload a valid cohort workbook."

    # For Excel workbooks, inspect sheet structure
    if ext in [".xlsx", ".xlsm", ".xlsb", ".xls"]:
        sheetnames: list[str] = []

        # 1. Try Calamine (fast, native xlsx/xlsb/xls support)
        try:
            from python_calamine import CalamineWorkbook

            wb_c = CalamineWorkbook.from_filelike(io.BytesIO(file_bytes))
            sheetnames = wb_c.sheet_names
        except Exception:
            pass

        # 2. Try openpyxl if .xlsx/.xlsm and calamine failed
        if not sheetnames and ext in [".xlsx", ".xlsm"]:
            try:
                wb = openpyxl.load_workbook(io.BytesIO(file_bytes), read_only=True, data_only=True)
                sheetnames = wb.sheetnames
                wb.close()
            except Exception:
                pass

        if not sheetnames:
            return (
                False,
                "The uploaded Excel workbook appears to be corrupt or malformed and could not be parsed.",
            )

        # Check for at least one sheet containing Register
        reg_found = any(
            "REGISTER" in s.upper() or "REG" in s.upper() or population.upper() in s.upper()
            for s in sheetnames
        )
        if not reg_found and len(sheetnames) == 1:
            # Single sheet workbook is accepted as register
            reg_found = True

        if not reg_found:
            return (
                False,
                f"Required register sheet not found. Workbook contains: {sheetnames}. "
                "Expected a worksheet named 'Register' or matching the target population.",
            )

    return True, None


def render_upload() -> None:
    # Inject Scoped Presentation Stylesheet
    inject_theme()

    st.title("📁 Upload Cohort Data")
    st.caption("Workbook Ingestion & Pre-Flight Validation — Ingest and verify Key Population registers before processing.")

    # Guard check
    if not render_access_guard("Upload Data"):
        return

    # 1. Landing Hero Banner
    st.markdown(_hero_html(), unsafe_allow_html=True)

    # 1b. Capability strip
    st.markdown(_stats_html(), unsafe_allow_html=True)

    # 1c. Workflow guide
    st.markdown(
        '<div class="krcs-section-title">How DataFlow works</div>'
        '<div class="krcs-section-sub">Five guided steps from raw register to Global Fund-ready reports.</div>',
        unsafe_allow_html=True,
    )
    st.markdown(_steps_html(), unsafe_allow_html=True)

    # 2. Guidance Checklist Cards (Visible before and during file selection)
    st.markdown(
        '<div class="krcs-section-title">Before you upload</div>'
        '<div class="krcs-section-sub">A quick checklist so your workbook passes pre-flight first time.</div>',
        unsafe_allow_html=True,
    )
    g_col1, g_col2, g_col3 = st.columns(3)
    with g_col1:
        st.markdown(
            """
            <div class="dfx-guidance-card">
                <div class="card-title">📑 1. Required Worksheets</div>
                <div class="card-body">
                    Must strictly contain <b>Register</b> (client encounters) and <b>KPLHIV</b> (clinical tracking) sheets.
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with g_col2:
        st.markdown(
            """
            <div class="dfx-guidance-card green">
                <div class="card-title">⚡ 2. Supported Formats</div>
                <div class="card-body">
                    Supports <b>.xlsx</b>, <b>.xlsb</b> (recommended for &gt;10k rows), <b>.xls</b>, and <b>.csv</b> formats.
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with g_col3:
        st.markdown(
            """
            <div class="dfx-guidance-card dark">
                <div class="card-title">🛡️ 3. Privacy & Integrity</div>
                <div class="card-body">
                    Deterministic SHA-256 fingerprinting. Client identifiers (UIC/CCC) can be salted and masked on export.
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    st.markdown("<div style='height: 14px;'></div>", unsafe_allow_html=True)

    # 2b. KP Processing Mode Selection (Individual vs Multi-Typology Consolidation)
    with _card_container("kp_mode_selector_card"):
        st.markdown("#### 🧭 Select Key Population Processing Mode")
        st.caption(
            "Choose **Process Individual Dataset** for a single typology register, or "
            "**Consolidate Multiple KP Datasets** to combine 2 to 5 KP workbooks implemented in your region (FSW, MSM, PWID, TG, VP)."
        )
        cur_mode = st.session_state.get("kp_processing_mode")
        m_col1, m_col2 = st.columns(2)
        with m_col1:
            ind_type = "primary" if cur_mode == "INDIVIDUAL" else "secondary"
            if st.button(
                "1️⃣ Process Individual Dataset",
                type=ind_type,
                use_container_width=True,
                key="btn_kp_mode_individual",
            ):
                if cur_mode != "INDIVIDUAL":
                    st.session_state["pipeline_result"] = None
                    st.session_state["activity_logs"] = []
                    st.session_state["stage_timings"] = {}
                st.session_state["kp_processing_mode"] = "INDIVIDUAL"
                st.rerun()
            st.caption("Protected single-typology workflow (FSW, MSM, PWID, TG, or VP).")
        with m_col2:
            cons_type = "primary" if cur_mode == "CONSOLIDATED" else "secondary"
            if st.button(
                "2️⃣ Consolidate Multiple KP Datasets",
                type=cons_type,
                use_container_width=True,
                key="btn_kp_mode_consolidated",
            ):
                if cur_mode != "CONSOLIDATED":
                    st.session_state["pipeline_result"] = None
                    st.session_state["activity_logs"] = []
                    st.session_state["stage_timings"] = {}
                st.session_state["kp_processing_mode"] = "CONSOLIDATED"
                st.rerun()
            st.caption("Combine 2 to 5 selected KP workbooks (337-col Register + 72-col KPLHIV) via notebook methodology.")

    if st.session_state.get("kp_processing_mode") is None:
        st.info("👆 Select a processing mode above to continue.", icon="ℹ️")
        st.markdown(footer_html(), unsafe_allow_html=True)
        return

    if st.session_state.get("kp_processing_mode") == "CONSOLIDATED":
        _render_consolidated_upload_workflow()
        st.markdown(footer_html(), unsafe_allow_html=True)
        return

    # 3. Parameters & File Ingestion Section (Individual Mode — Unchanged)
    with _card_container("config_card"):
        st.markdown('<span class="dfx-stepbadge">Step 1 of 2</span>', unsafe_allow_html=True)
        st.markdown("#### ⚙️ 1. Target Cohort Configuration & Parameters")

        # Ensure fresh default state: initialize to placeholders if not set
        if st.session_state.get("sel_target_population") not in POPULATION_CHOICES:
            st.session_state["sel_target_population"] = "Select Population Type"

        # Determine currently selected population from session state
        current_pop = st.session_state.get("population") or st.session_state.get("sel_target_population")
        pop_index = POPULATION_CHOICES.index(current_pop) if current_pop in POPULATION_CHOICES else 0

        selected_pop = st.selectbox(
            "Target Key Population *",
            options=POPULATION_CHOICES,
            index=pop_index,
            help="Mandatory: Select the key population cohort register typology (FSW, MSM, PWID, TG, VP) before uploading.",
            key="sel_target_population",
        )

        # Update session state with explicitly chosen values only
        if selected_pop in POPULATIONS:
            st.session_state["population"] = selected_pop
            st.session_state["population_explicitly_selected"] = True
            population = selected_pop
        else:
            st.session_state["population"] = None
            st.session_state["population_explicitly_selected"] = False
            population = None

        # Full 6-month dataset processed in ingestion and cleaning; period filtering happens in Analytics & Exports
        period_mode = "SEM"
        st.session_state["period_mode"] = "SEM"
        st.session_state["period_explicitly_selected"] = True

        is_configured = bool(population)

        # Live selection chips
        pop_chip = (
            f'<span class="dfx-badge active">👥 Typology: {_esc(population)}</span>'
            if population
            else '<span class="dfx-badge pending">👥 Typology: not selected</span>'
        )
        cohort_chip = '<span class="dfx-badge active">🗓️ Complete 6-Month Cohort Dataset</span>'
        st.markdown(f'<div class="dfx-badges">{pop_chip}{cohort_chip}</div>', unsafe_allow_html=True)

        st.markdown("##### 🔒 Quality & Privacy Options")
        col_crit, col_mask = st.columns(2)
        with col_crit:
            block_on_crit = st.checkbox(
                "Strict DQA Gating (Flag Critical exceptions as PROVISIONAL)",
                value=st.session_state.get("block_on_critical", False),
                help="When enabled, requires supervisory override before final approval. All exports remain downloadable with advisory notice.",
            )
            st.session_state["block_on_critical"] = block_on_crit

        with col_mask:
            mask_ident = st.checkbox(
                "Mask client identifiers (UIC/CCC) in exports",
                value=st.session_state.get("mask_identifiers", False),
                help="Enforces Decision D-035: replaces raw UIC and CCC numbers with salted hash MASK-XXXX.",
            )
            st.session_state["mask_identifiers"] = mask_ident

    st.markdown("<div style='height: 14px;'></div>", unsafe_allow_html=True)

    # 4. File Dropzone Section
    with _card_container("upload_card"):
        st.markdown('<span class="dfx-stepbadge green">Step 2 of 2</span>', unsafe_allow_html=True)
        st.markdown("#### 📂 2. Cohort Register File Upload")
        st.caption("Upload the cohort register workbook containing client encounters and KPLHIV tracking records.")

        if not is_configured:
            st.warning(
                "**Upload Locked — Population Selection Required**\n\n"
                "Please select a **Target Key Population** in Section 1 above to reveal the cohort file upload area.",
                icon="🔒",
            )
            uploaded_file = None
        else:
            st.success(
                f"**Upload Unlocked:** Ready to accept complete six-month **{population}** cohort register.",
                icon="🔓",
            )

            sample_path = Path("samples/Sample_FSW_Cohort.xlsx")
            col_up, col_smp = st.columns([3, 1])
            with col_up:
                from core.upload_limits import UPLOAD_LIMIT_CAPTION, get_widget_max_upload_mb

                st.caption(UPLOAD_LIMIT_CAPTION)
                uploaded_file = st.file_uploader(
                    label="Upload Register Workbook (.xlsx, .xls, .xlsb, .csv)",
                    type=["xlsx", "xls", "xlsb", "csv"],
                    help="Select the Excel workbook conforming to the Kenya KP Data Standard template.",
                    label_visibility="collapsed",
                    key="cohort_file_uploader",
                    max_upload_size=get_widget_max_upload_mb(),
                )
            with col_smp:
                if sample_path.exists():
                    if st.button("🧪 Quick Load Sample FSW Cohort", use_container_width=True, key="quick_load_sample_btn"):
                        sample_bytes = sample_path.read_bytes()
                        sample_bio = io.BytesIO(sample_bytes)
                        sample_bio.name = sample_path.name
                        st.session_state["_sample_loaded_file"] = sample_bio
                        st.rerun()

            if uploaded_file is not None:
                st.session_state.pop("_sample_loaded_file", None)
            elif "_sample_loaded_file" in st.session_state:
                uploaded_file = st.session_state["_sample_loaded_file"]

    # 5. Handle file upload & validation execution
    if uploaded_file is not None and is_configured:
        from core.upload_limits import uploaded_file_size_bytes, validate_upload_size

        file_name = uploaded_file.name
        size_ok, size_err = validate_upload_size(file_name, uploaded_file_size_bytes(uploaded_file))
        if not size_ok:
            st.session_state["stage"] = "ERROR"
            st.session_state["error_message"] = size_err
            st.error(size_err, icon="🚫")
            return

        file_bytes = uploaded_file.getvalue()
        file_hash = compute_file_hash(file_bytes)
        ext = Path(file_name).suffix.lower()

        # Typology mismatch advisory check
        detected_pop = detect_population_from_name(file_name)
        if detected_pop == "UNKNOWN":
            detected_pop = detect_population_from_content(file_bytes, ext)
        if detected_pop != "UNKNOWN" and detected_pop != population:
            st.warning(
                f"**Typology Mismatch Detected:** You selected **{population}**, but the uploaded file appears to be **{detected_pop}** (`{file_name}`). "
                f"If this is unintentional, update the Target Key Population dropdown in Section 1 to **{detected_pop}**.",
                icon="⚠️",
            )

        # Basic format & emptiness checks
        if ext not in VALID_EXTENSIONS:
            st.session_state["stage"] = "ERROR"
            err_msg = f"Unsupported file extension '{ext}'. Please upload an Excel workbook (.xlsx, .xls, .xlsb) or CSV."
            st.session_state["error_message"] = err_msg
            st.error(f"**Validation Failed:** {err_msg}", icon="❌")
            return

        if len(file_bytes) == 0:
            st.session_state["stage"] = "ERROR"
            err_msg = "The uploaded file is empty (0 bytes). Please upload a valid cohort workbook."
            st.session_state["error_message"] = err_msg
            st.error(f"**Validation Failed:** {err_msg}", icon="❌")
            return

        # Save uploaded bytes to temporary session storage
        temp_dir = Path("runtime/temporary")
        temp_dir.mkdir(parents=True, exist_ok=True)
        # Sanitise the name for the temp path only (the original name is kept for display/session)
        safe_name = re.sub(r"[^\w.\-]+", "_", file_name)
        temp_path = temp_dir / f"upload_{file_hash[:10]}_{safe_name}"
        temp_path.write_bytes(file_bytes)

        # Centralized Workbook & Template Concordance Validation
        template_report = validate_kp_template_concordance(temp_path, population=population)

        # Update session state with valid metadata
        st.session_state["uploaded_file_name"] = file_name
        st.session_state["uploaded_file_hash"] = file_hash
        st.session_state["uploaded_file_bytes"] = file_bytes
        st.session_state["population"] = population
        st.session_state["period_mode"] = period_mode

        val_df = template_report.to_dataframe()

        # Handle validation failures
        if not template_report.is_valid:
            st.session_state["stage"] = "ERROR"
            st.session_state["error_message"] = "; ".join(template_report.errors)

            st.markdown("<div style='height: 10px;'></div>", unsafe_allow_html=True)
            st.markdown(
                f"""
                <div class="dfx-hero error">
                    <div>
                        <div class="title">❌ Pre-Flight Workbook Validation Blocked</div>
                        <div class="sub">The uploaded workbook does not match mandatory template requirements.</div>
                    </div>
                    <div class="pills">
                        <span class="dfx-pill bad">🔴 {len(template_report.errors)} Structural Errors</span>
                        <span class="dfx-pill warn">⚠️ Action Required</span>
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )

            # Actionable non-technical error markdown
            st.error(template_report.actionable_error_markdown(), icon="❌")

            # Expandable validation issues report table
            with st.expander("📋 Pre-Flight Workbook Validation Report (Validation Issues Detected)", expanded=True):
                st.caption("Review discrete structural validation checks below. All 'Failed' items must be resolved in Excel before processing.")
                st.dataframe(val_df, use_container_width=True, hide_index=True)

                d_col1, d_col2 = st.columns(2)
                with d_col1:
                    st.download_button(
                        label="📥 Download Validation Report (CSV)",
                        data=template_report.to_csv_bytes(),
                        file_name=f"Validation_Report_{population}_{file_name}.csv",
                        mime="text/csv",
                        use_container_width=True,
                    )
                with d_col2:
                    st.download_button(
                        label="📥 Download Validation Report (Excel)",
                        data=template_report.to_excel_bytes(),
                        file_name=f"Validation_Report_{population}_{file_name}.xlsx",
                        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        use_container_width=True,
                    )

            # Technical developer diagnostics
            with st.expander("🛠️ Technical Diagnostic Details (for Developers)", expanded=False):
                st.json({
                    "filename": file_name,
                    "file_size_bytes": len(file_bytes),
                    "sha256": file_hash,
                    "detected_format": template_report.detected_format,
                    "detected_sheets": template_report.detected_sheets,
                    "errors": template_report.errors,
                    "warnings": template_report.warnings,
                    "missing_core_columns": template_report.missing_core_columns,
                })

            st.warning("**Processing is blocked** until mandatory structural validation checks pass. Please correct your workbook and re-upload.")
            return

        # When workbook validation passes successfully
        advance_workflow_stage(WorkflowStage.UPLOADED)
        st.session_state["error_message"] = None

        # Reset pipeline execution state for uploaded cohort so user can run it fresh on processing page
        st.session_state["pipeline_result"] = None
        st.session_state["stage_timings"] = {}
        st.session_state["overall_progress"] = 0.0
        st.session_state["activity_logs"] = []

        st.markdown("<div style='height: 10px;'></div>", unsafe_allow_html=True)

        # Success Hero Banner
        st.markdown(
            f"""
            <div class="dfx-hero success">
                <div>
                    <div class="title">✅ Pre-Flight Validation Passed Successfully</div>
                    <div class="sub">
                        📄 <b>{_esc(file_name)}</b> &nbsp;·&nbsp; 👥 <b>{_esc(population)}</b> &nbsp;·&nbsp; 🗓️ <b>Complete 6-Month Cohort</b>
                    </div>
                </div>
                <div class="pills">
                    <span class="dfx-pill ok">🛡️ All Mandatory Checks Passed</span>
                    <span class="dfx-pill info">⚡ {_format_size(len(file_bytes))}</span>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        # Context Badges
        st.markdown(
            f"""
            <div class="dfx-badges">
                <span class="dfx-badge active">👥 Typology: {_esc(population)}</span>
                <span class="dfx-badge active">🗓️ Complete 6-Month Dataset</span>
                <span class="dfx-badge">🔑 SHA-256: {_esc(file_hash[:16])}...</span>
                <span class="dfx-badge">📋 Layout: {_esc(template_report.detected_format)}</span>
            </div>
            """,
            unsafe_allow_html=True,
        )

        # 6. Pre-Flight Audit KPI Metric Cards
        with _section_container("audit_cards"):
            m1, m2, m3 = st.columns(3)
            m1.metric(
                label="Workbook Size & Format",
                value=_format_size(len(file_bytes)),
                delta=ext.upper().replace(".", ""),
                help="Uploaded file payload size and detected binary/xml format.",
            )
            sheets_count = len(template_report.detected_sheets)
            m2.metric(
                label="Detected Worksheets",
                value=f"{sheets_count} Sheets",
                delta="Register & KPLHIV" if "KPLHIV" in template_report.detected_sheets else "Register Only",
                delta_color="normal",
                help="Worksheets detected conforming to KP reporting template specifications.",
            )
            pass_count = sum(1 for item in template_report.items if item.status == "Passed")
            total_checks = len(template_report.items)
            m3.metric(
                label="Pre-Flight Health",
                value=f"{pass_count}/{total_checks} Checks",
                delta="100% Passed",
                delta_color="normal",
                help="Discrete pre-flight structural checks evaluated on this workbook.",
            )

        # 7. Collapsible Pre-Flight Validation Report Table (Collapsed when passed)
        with st.expander("📋 Pre-Flight Workbook Validation Report (All Mandatory Checks Passed)", expanded=False):
            st.caption("Discrete structural validation audit results. All mandatory checks have succeeded.")
            st.dataframe(val_df, use_container_width=True, hide_index=True)

            d_col1, d_col2 = st.columns(2)
            with d_col1:
                st.download_button(
                    label="📥 Download Validation Report (CSV)",
                    data=template_report.to_csv_bytes(),
                    file_name=f"Validation_Report_{population}_{file_name}.csv",
                    mime="text/csv",
                    use_container_width=True,
                )
            with d_col2:
                st.download_button(
                    label="📥 Download Validation Report (Excel)",
                    data=template_report.to_excel_bytes(),
                    file_name=f"Validation_Report_{population}_{file_name}.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    use_container_width=True,
                )

        # 8. Workflow Progression: Proceed to Processing Card
        with _section_container("next_section"):
            st.subheader("🏁 Next Workflow Step")
            st.caption("Your cohort register is structurally verified. Proceed to automated multi-stage processing.")

            col_inf, col_btn = st.columns([2, 1])
            with col_inf:
                st.info("Next Stage: Ingests register records, normalizes dates/geography, and assesses DQA exceptions.")
            with col_btn:
                if st.button("🚀 Proceed to Processing ➡️", type="primary", use_container_width=True):
                    advance_workflow_stage(WorkflowStage.UPLOADED)
                    st.switch_page("ui/processing.py")

    elif uploaded_file is not None and not is_configured:
        st.error(
            "**Configuration Required:** Please select both **Target Key Population** and **Reporting Period Mode** in Section 1 above before uploading.",
            icon="❌",
        )

    # Footer
    st.markdown(footer_html(), unsafe_allow_html=True)


def _render_consolidated_upload_workflow() -> None:
    """Renders regional typology selection (2-5 typologies), uploaders, and structural gate."""
    import pandas as pd
    from core.consolidation import (
        CONSOLIDATION_TYPOLOGIES,
        MIN_CONSOLIDATION_TYPOLOGIES,
        validate_consolidation_workbooks,
    )

    typology_display = {
        "FSW": ("FSW", "Female Sex Workers"),
        "MSM": ("MSM", "Men Who Have Sex With Men"),
        "PWID": ("PWID", "People Who Inject Drugs"),
        "TG": ("TG", "Transgender Persons"),
        "VP": ("VP", "Vulnerable Populations"),
    }

    default_selected = st.session_state.get("consolidated_selected_typologies")
    if not isinstance(default_selected, list):
        default_selected = list(CONSOLIDATION_TYPOLOGIES)
    for typ in CONSOLIDATION_TYPOLOGIES:
        sel_key = f"cons_sel_{typ}"
        if sel_key not in st.session_state:
            st.session_state[sel_key] = typ in default_selected

    uploads: dict[str, tuple[str, bytes]] = dict(
        st.session_state.get("consolidated_uploads") or {}
    )

    with _card_container("consolidated_upload_card"):
        st.markdown('<span class="dfx-stepbadge">Consolidated Mode • Step 1 of 2</span>', unsafe_allow_html=True)
        st.markdown("#### 📚 Regional KP Typology Selection & Dataset Upload")
        st.caption(
            "Tick the KP typologies implemented in your region (minimum **2**), then upload one workbook per selected typology. "
            "Each workbook must contain a **337-column Register** sheet and a **72-column KPLHIV** sheet."
        )

        chk_cols = st.columns(len(CONSOLIDATION_TYPOLOGIES))
        selected_typs: list[str] = []
        for idx, typ in enumerate(CONSOLIDATION_TYPOLOGIES):
            code, full_name = typology_display[typ]
            with chk_cols[idx]:
                if st.checkbox(
                    code,
                    key=f"cons_sel_{typ}",
                    help=f"Include {full_name} ({typ}) workbook in regional consolidation.",
                ):
                    selected_typs.append(typ)

        st.session_state["consolidated_selected_typologies"] = list(selected_typs)

        col_sel_summary, col_clear = st.columns([4, 1])
        with col_sel_summary:
            sel_desc = ", ".join(selected_typs) if selected_typs else "None"
            st.caption(
                f"**Active Regional Typologies ({len(selected_typs)}/{len(CONSOLIDATION_TYPOLOGIES)}):** `{sel_desc}`"
            )
        with col_clear:
            if uploads and st.button("🗑️ Clear Uploads", key="btn_cons_clear_uploads", use_container_width=True):
                for typ_k in CONSOLIDATION_TYPOLOGIES:
                    st.session_state.pop(f"cons_upload_{typ_k}", None)
                st.session_state["consolidated_uploads"] = {}
                st.session_state["consolidated_validation_report"] = None
                st.rerun()

        if len(selected_typs) < MIN_CONSOLIDATION_TYPOLOGIES:
            st.warning(
                f"Select at least **{MIN_CONSOLIDATION_TYPOLOGIES} KP typologies** to consolidate. "
                "To process a single typology register, choose **1️⃣ Process Individual Dataset** above.",
                icon="⚠️",
            )
        else:
            from core.upload_limits import UPLOAD_LIMIT_CAPTION, get_widget_max_upload_mb

            st.divider()
            st.caption(UPLOAD_LIMIT_CAPTION)
            _cons_max_mb = get_widget_max_upload_mb()
            for row_start in range(0, len(selected_typs), 3):
                row_slice = selected_typs[row_start : row_start + 3]
                row_cols = st.columns(len(row_slice))
                for col, typ in zip(row_cols, row_slice):
                    _, full_name = typology_display[typ]
                    with col:
                        uf = st.file_uploader(
                            f"{typ} Workbook *",
                            type=["xlsx", "xlsb", "xls", "xlsm"],
                            key=f"cons_upload_{typ}",
                            help=f"Upload the {full_name} ({typ}) register (.xlsx or .xlsb) with 337 Register & 72 KPLHIV columns.",
                            max_upload_size=_cons_max_mb,
                        )
                        if uf is not None:
                            from core.upload_limits import (
                                uploaded_file_size_bytes,
                                validate_upload_size,
                            )

                            ok_sz, err_sz = validate_upload_size(
                                uf.name, uploaded_file_size_bytes(uf)
                            )
                            if not ok_sz:
                                st.error(err_sz, icon="🚫")
                                uploads.pop(typ, None)
                            else:
                                uploads[typ] = (uf.name, uf.getvalue())
                        elif typ in uploads:
                            st.caption(f"Loaded in session: `{uploads[typ][0]}`")

        st.session_state["consolidated_uploads"] = uploads

        from core.upload_limits import validate_total_upload_size

        loaded_sizes = [
            (uploads[t][0], len(uploads[t][1]))
            for t in selected_typs
            if t in uploads and uploads[t] and uploads[t][1]
        ]
        tot_ok, tot_err = validate_total_upload_size(loaded_sizes)
        if not tot_ok:
            st.error(tot_err, icon="🚫")
            st.button(
                "🚀 Proceed to Data Processing",
                type="primary",
                disabled=True,
                use_container_width=True,
                key="btn_proceed_cons_locked_size",
            )
            return

    if len(selected_typs) < MIN_CONSOLIDATION_TYPOLOGIES:
        st.button(
            "🚀 Proceed to Data Processing",
            type="primary",
            disabled=True,
            use_container_width=True,
            key="btn_proceed_cons_locked_min",
        )
        return

    active_uploads = {
        t: uploads[t]
        for t in selected_typs
        if t in uploads and uploads[t] and uploads[t][1]
    }
    missing_typs = [t for t in selected_typs if t not in active_uploads]
    if missing_typs:
        st.warning(
            f"**Please upload all {len(selected_typs)} selected workbooks before validation can complete.** "
            f"Missing: **{', '.join(missing_typs)}**.",
            icon="⚠️",
        )
        st.button(
            "🚀 Proceed to Data Processing",
            type="primary",
            disabled=True,
            use_container_width=True,
            key="btn_proceed_cons_locked_missing",
        )
        return

    with st.spinner(
        f"Validating {len(selected_typs)} selected KP workbooks ({', '.join(selected_typs)}) — "
        "sheets, 337/72 column counts, headers & cross-file alignment..."
    ):
        val_report = validate_consolidation_workbooks(
            active_uploads, selected_typologies=selected_typs
        )
    st.session_state["consolidated_validation_report"] = val_report

    with _card_container("consolidated_validation_table_card"):
        st.markdown(
            f"#### 🔍 Structural Validation Results ({len(selected_typs)} Selected: {', '.join(selected_typs)})"
        )
        val_df = pd.DataFrame(val_report.validation_table_rows)
        st.dataframe(val_df, use_container_width=True, hide_index=True)

        if not val_report.all_passed:
            st.error(
                "**Consolidation Processing Locked:** One or more selected datasets failed structural validation. "
                "Inspect the affected typology and worksheet details below.",
                icon="❌",
            )
            for typ in selected_typs:
                ds = val_report.datasets.get(typ)
                if ds and not ds.passed:
                    with st.expander(f"❌ {typ} — {ds.file_name} (Action Required)", expanded=True):
                        for ws_res in (ds.register_result, ds.kplhiv_result):
                            if ws_res.status == "FAIL":
                                st.markdown(
                                    f"- **Affected Worksheet:** `{ws_res.worksheet_kind}` (`{ws_res.sheet_name}`)\n"
                                    f"- **Expected Structure:** {ws_res.expected_structure}\n"
                                    f"- **Detected Structure:** {ws_res.detected_structure}\n"
                                    f"- **Issues:** {'; '.join(ws_res.issues)}\n"
                                    f"- **Corrective Action:** {ws_res.corrective_action}"
                                )
            for c_issue in val_report.cross_file_issues:
                st.warning(f"**Cross-Workbook Compatibility:** {c_issue}", icon="⚠️")

            st.button(
                "🚀 Proceed to Data Processing",
                type="primary",
                disabled=True,
                use_container_width=True,
                key="btn_proceed_cons_locked_fail",
            )
            return

    omitted_typs = [t for t in CONSOLIDATION_TYPOLOGIES if t not in selected_typs]
    omitted_note = f" (Omitted for region: {', '.join(omitted_typs)}.)" if omitted_typs else ""
    st.success(
        f"✅ **All {len(selected_typs)} selected KP workbooks passed strict structural validation** "
        f"({', '.join(selected_typs)} — 337-col Register & 72-col KPLHIV). Ready to consolidate and process.{omitted_note}",
        icon="🎉",
    )
    st.session_state["population"] = "CONSOLIDATED"
    st.session_state["period_mode"] = "SEM"
    st.session_state["population_explicitly_selected"] = True
    st.session_state["period_explicitly_selected"] = True
    st.session_state["uploaded_file_name"] = f"CONSOLIDATED_KP ({', '.join(selected_typs)})"
    advance_workflow_stage(WorkflowStage.UPLOADED)

    if st.button(
        "🚀 Proceed to Data Processing",
        type="primary",
        use_container_width=True,
        key="btn_proceed_cons_unlocked",
    ):
        st.switch_page("ui/processing.py")


render_upload()