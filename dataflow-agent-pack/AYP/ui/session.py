"""Session State Management and Sequential Access Guard for AYP Module.

Isolates all session variables under the 'ayp_' prefix to guarantee zero collision with KP.
Zero edits to ui/session.py.
"""

from __future__ import annotations

import shutil
import uuid
from pathlib import Path
from typing import Any

import streamlit as st

from core.workflow_manager import WorkflowStage, can_access_page, get_earliest_incomplete_page, get_required_preceding_stage

AYP_PAGE_SCRIPT_PATHS = {
    "Upload Data": "AYP/ui/upload.py",
    "Processing": "AYP/ui/processing.py",
    "Data Quality": "AYP/ui/data_quality.py",
    "Dashboard": "AYP/ui/dashboard.py",
    "Analytics": "AYP/ui/analytics.py",
    "Export Reports": "AYP/ui/exports.py",
    "Configuration": "AYP/ui/configuration.py",
    "About": "AYP/ui/about.py",
}


def ayp_generate_session_id() -> str:
    """Generates a unique AYP session identifier."""
    return f"AYP_SES_{uuid.uuid4().hex[:12].upper()}"


def ayp_init_session_state() -> None:
    """Initializes isolated AYP session state keys."""
    defaults: dict[str, Any] = {
        "ayp_session_id": ayp_generate_session_id(),
        "ayp_workflow_stage": WorkflowStage.EMPTY,
        "ayp_stage": "IDLE",
        "ayp_int_tracker_name": "",
        "ayp_int_tracker_hash": "",
        "ayp_int_tracker_bytes": None,
        "ayp_ayplhiv_name": None,
        "ayp_ayplhiv_hash": None,
        "ayp_ayplhiv_bytes": None,
        "ayp_pipeline_result": None,
        "ayp_stage_timings": {},
        "ayp_overall_progress": 0,
        "ayp_activity_logs": [],
        "ayp_dqa_reviewed": False,
        "ayp_dashboard_viewed": False,
        "ayp_analytics_viewed": False,
        "ayp_mask_identifiers": False,
        "ayp_active_page": "Upload Data",
    }

    for key, val in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = val


def ayp_reset_session() -> None:
    """Resets AYP session state completely without affecting KP keys."""
    keys_to_clear = [k for k in st.session_state.keys() if k.startswith("ayp_")]
    for k in keys_to_clear:
        del st.session_state[k]
    ayp_init_session_state()


def ayp_get_current_workflow_stage() -> WorkflowStage:
    """Returns active AYP WorkflowStage."""
    return st.session_state.get("ayp_workflow_stage", WorkflowStage.EMPTY)


def ayp_advance_workflow_stage(target_stage: WorkflowStage) -> None:
    """Safely advances AYP workflow stage."""
    st.session_state["ayp_workflow_stage"] = target_stage
    st.session_state["ayp_stage"] = target_stage.value


def ayp_check_page_access(page_name: str) -> bool:
    """Checks page access permissions against the centralized state machine."""
    current_stage = ayp_get_current_workflow_stage()
    return can_access_page(page_name, current_stage)


def ayp_render_access_guard(page_name: str) -> bool:
    """Enforces sequential workflow page-access for AYP.

    If locked, presents an explanatory notice and a redirect button to the earliest
    incomplete AYP page.
    """
    if ayp_check_page_access(page_name):
        return True

    current_stage = ayp_get_current_workflow_stage()
    preceding = get_required_preceding_stage(page_name)
    earliest = get_earliest_incomplete_page(current_stage)

    st.warning(
        f"**{page_name} is currently locked.** Please complete **{preceding}** first.",
        icon="🔒",
    )

    col1, col2 = st.columns([2, 1])
    with col1:
        st.info(f"Current Workflow Position: **{current_stage.value.replace('_', ' ').title()}**")
    with col2:
        if earliest in AYP_PAGE_SCRIPT_PATHS:
            if st.button(f"Go to {earliest} ➡️", type="primary", use_container_width=True, key=f"ayp_guard_{page_name}"):
                st.switch_page(AYP_PAGE_SCRIPT_PATHS[earliest])

    return False
