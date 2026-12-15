ously"""AYP Module - Stage 1: Upload & Pre-Flight Validation Page."""

from __future__ import annotations

import streamlit as st

from AYP.config.models import load_ayp_config
from AYP.core.ingestion import compute_hash
from AYP.core.validator import validate_ayp_tracker_file
from AYP.ui.session import (
    ayp_advance_workflow_stage,
    ayp_init_session_state,
)
from core.workflow_manager import WorkflowStage
from ui.theme import (
    card_container,
    escape_text,
    footer_html,
    hero_html,
    inject_theme,
    section_container,
)

ayp_init_session_state()
inject_theme()

st.markdown(
    hero_html(
        title="AGYW Tracker Ingestion",
        subtitle="Upload your Consolidated Integrated Tracker (and optional AYPLHIV Tracker) for automated structure audit, cleaning, and Global Fund reporting.",
        eyebrow="ADOLESCENTS & YOUNG PEOPLE",
        badges=[
            ("🛡️ Pre-Flight Verification", "green"),
            ("🔒 Localhost Execution", "red"),
            ("⚡ Dual Tracker Support", "charcoal"),
        ],
    ),
    unsafe_allow_html=True,
)

config = load_ayp_config()
spec_int = config.trackers.integrated_tracker
spec_plhiv = config.trackers.ayplhiv_tracker

with section_container("sec_ayp_upload"):
    st.subheader("1. Source Data Ingestion")
    st.caption("Upload the Integrated Tracker (mandatory) and AYPLHIV Tracker (optional).")

    from core.upload_limits import UPLOAD_LIMIT_CAPTION, get_widget_max_upload_mb

    st.caption(UPLOAD_LIMIT_CAPTION)
    _ayp_max_mb = get_widget_max_upload_mb()
    col1, col2 = st.columns(2)

    with col1:
        with card_container("card_int_upload"):
            st.markdown("#### 📋 Integrated Tracker (Mandatory)")
            st.caption(f"Requires sheet **'{spec_int.sheet_name}'** (headers on Row {spec_int.header_row}).")
            file_int = st.file_uploader(
                "Upload Integrated Tracker",
                type=["xlsx", "xls", "xlsb", "csv"],
                key="ayp_upload_int_file",
                label_visibility="collapsed",
                max_upload_size=_ayp_max_mb,
            )

    with col2:
        with card_container("card_plhiv_upload"):
            st.markdown("#### 🩺 AYPLHIV Tracker (Optional)")
            st.caption(f"Requires sheet **'{spec_plhiv.sheet_name}'** (headers on Row {spec_plhiv.header_row}).")
            file_plhiv = st.file_uploader(
                "Upload AYPLHIV Tracker",
                type=["xlsx", "xls", "xlsb", "csv"],
                key="ayp_upload_plhiv_file",
                label_visibility="collapsed",
                max_upload_size=_ayp_max_mb,
            )

    if file_int is not None:
        from core.upload_limits import uploaded_file_size_bytes, validate_upload_size

        ok_int, err_int = validate_upload_size(
            file_int.name, uploaded_file_size_bytes(file_int)
        )
        if not ok_int:
            st.error(err_int, icon="🚫")
            st.stop()
        if file_plhiv is not None:
            ok_pl, err_pl = validate_upload_size(
                file_plhiv.name, uploaded_file_size_bytes(file_plhiv)
            )
            if not ok_pl:
                st.error(err_pl, icon="🚫")
                st.stop()

        int_bytes = file_int.getvalue()
        int_hash = compute_hash(int_bytes)
        st.session_state["ayp_int_tracker_bytes"] = int_bytes
        st.session_state["ayp_int_tracker_name"] = file_int.name
        st.session_state["ayp_int_tracker_hash"] = int_hash

        # Run pre-flight validation on Integrated Tracker
        valid_int, errs_int, items_int = validate_ayp_tracker_file(
            file_source=int_bytes,
            expected_sheet=spec_int.sheet_name,
            expected_skiprows=spec_int.skiprows,
            required_columns=spec_int.required_columns,
            is_optional=False,
        )

        # Handle optional AYPLHIV tracker
        valid_plhiv = True
        errs_plhiv = []
        if file_plhiv is not None:
            plhiv_bytes = file_plhiv.getvalue()
            plhiv_hash = compute_hash(plhiv_bytes)
            st.session_state["ayp_ayplhiv_bytes"] = plhiv_bytes
            st.session_state["ayp_ayplhiv_name"] = file_plhiv.name
            st.session_state["ayp_ayplhiv_hash"] = plhiv_hash

            valid_plhiv, errs_plhiv, items_plhiv = validate_ayp_tracker_file(
                file_source=plhiv_bytes,
                expected_sheet=spec_plhiv.sheet_name,
                expected_skiprows=spec_plhiv.skiprows,
                required_columns=spec_plhiv.required_columns,
                is_optional=True,
            )
        else:
            st.session_state["ayp_ayplhiv_bytes"] = None
            st.session_state["ayp_ayplhiv_name"] = None
            st.session_state["ayp_ayplhiv_hash"] = None

        st.divider()
        st.subheader("2. Pre-Flight Validation Audit")

        c1, c2 = st.columns(2)
        with c1:
            st.markdown(f"**Integrated Tracker:** {file_int.name}")
            if valid_int:
                st.success("Integrated Tracker structure verified. Ready for processing.")
            else:
                for e in errs_int:
                    st.error(f"{escape_text(e)}")

        with c2:
            if file_plhiv is not None:
                st.markdown(f"**AYPLHIV Tracker:** {file_plhiv.name}")
                if valid_plhiv:
                    st.success("AYPLHIV Tracker structure verified.")
                else:
                    for e in errs_plhiv:
                        st.error(f"{escape_text(e)}")
            else:
                st.info("No AYPLHIV tracker uploaded (Optional). Flat summary will include Integrated Tracker indicators.")

        if valid_int and valid_plhiv:
            ayp_advance_workflow_stage(WorkflowStage.UPLOADED)
            st.markdown("---")
            if st.button("Proceed to Processing Pipeline ➡️", type="primary", use_container_width=True, key="ayp_btn_goto_processing"):
                st.switch_page("AYP/ui/processing.py")

st.markdown(footer_html(), unsafe_allow_html=True)
