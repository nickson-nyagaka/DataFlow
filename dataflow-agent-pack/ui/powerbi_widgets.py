"""Shared Streamlit UI widgets for Power BI Configuration & Targets Management."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

_ROOT = str(Path(__file__).resolve().parent.parent)
if not sys.path or sys.path[0] != _ROOT:
    if _ROOT in sys.path:
        sys.path.remove(_ROOT)
    sys.path.insert(0, _ROOT)

import streamlit as st  # noqa: E402

from core.config_models import PowerBISettings  # noqa: E402
from core.environment import is_local_environment  # noqa: E402
from core.powerbi import (
    DatasetLockError,
    PowerBIValidationError,
    PublicationError,
    PublicationFileLockError,
    TargetsValidationError,
    check_agyw_publish_readiness,
    check_kvp_publish_readiness,
    detect_onedrive_root,
    get_agyw_publication_status,
    get_kvp_publication_status,
    get_restoration_history,
    get_targets_status,
    is_desktop_launch_supported,
    is_onedrive_running,
    list_historical_publications,
    load_published_summary_preview,
    open_powerbi_dashboard,
    publish_agyw_pipeline_result,
    publish_kvp_pipeline_result,
    recheck_onedrive_sync,
    recover_missing_or_corrupted_latest,
    resolve_dashboard_pbix_path,
    resolve_onedrive_destination,
    resolve_powerbi_paths,
    restore_historical_publication,
    save_powerbi_settings,
    sync_targets_to_onedrive,
    upload_targets_workbook,
    validate_dashboard_pbix_setting,
)
from ui.download_helpers import format_file_size, render_deferred_download_button  # noqa: E402
from ui.theme import card_container  # noqa: E402


def _render_powerbi_local_only_notice() -> None:
    """Subtle notice shown in cloud deployments where Power BI is view-only."""
    st.caption(
        "🔒 Power BI dataset management is available only in local (Windows) deployments. "
        "The live report is on the **Power BI Dashboard** page.",
    )


def _powerbi_management_enabled() -> bool:
    """True only in local deployments; cloud environments are view-only."""
    return is_local_environment()


def render_open_powerbi_dashboard_button(
    key_prefix: str = "default",
    *,
    button_type: str = "secondary",
    show_status_caption: bool = True,
) -> None:
    """Render a button that opens the configured or root .pbix workbook in Power BI Desktop.

    Desktop launch is Windows-only. On Linux/cloud deployments a descriptive
    caption is shown instead so no code path attempts ``os.startfile``.
    """
    if not is_desktop_launch_supported():
        st.caption(
            "📊 **Power BI Desktop launch is only available in local Windows deployments.** "
            "View the live report on the **Power BI Dashboard** page instead.",
            help="The embedded Power BI Service dashboard is available under Reporting → Power BI Dashboard.",
        )
        return

    resolution = resolve_dashboard_pbix_path()
    if show_status_caption:
        if resolution.exists and resolution.pbix_path is not None:
            size_txt = format_file_size(resolution.pbix_path)
            st.caption(
                f"**Dashboard File:** `{resolution.pbix_path.name}` ({size_txt}) — "
                f"`{resolution.pbix_path}`"
            )
        else:
            st.warning(resolution.diagnostic, icon="⚠️")

    if st.button(
        "📊 Open Power BI Dashboard",
        type=button_type,
        disabled=not resolution.exists,
        key=f"btn_open_pbi_dashboard_{key_prefix}",
        use_container_width=True,
    ):
        launch_res = open_powerbi_dashboard(pbix_path=resolution.pbix_path)
        if launch_res.launched:
            st.success(launch_res.message, icon="🚀")
        else:
            st.error(f"{launch_res.message} {launch_res.error or ''}".strip(), icon="❌")


def render_sidebar_powerbi_launcher(key_prefix: str = "sidebar") -> None:
    """Render a compact sidebar button to open the Power BI Desktop dashboard."""
    render_open_powerbi_dashboard_button(
        key_prefix=f"sidebar_{key_prefix}",
        button_type="secondary",
        show_status_caption=False,
    )


def render_gateway_powerbi_section() -> None:
    """Render the Power BI Executive Dashboard launcher card on the Gateway screen."""
    if not _powerbi_management_enabled():
        with card_container("card_gateway_powerbi"):
            st.markdown("### 📊 Power BI Executive Dashboard")
            st.caption(
                "The live Power BI Service report is available inside each module "
                "under **Reporting → Power BI Dashboard**."
            )
        return

    resolution = resolve_dashboard_pbix_path()
    kvp_status = get_kvp_publication_status()
    agyw_status = get_agyw_publication_status()

    with card_container("card_gateway_powerbi"):
        col_info, col_action = st.columns([3, 2])
        with col_info:
            st.markdown("### 📊 Power BI Executive Dashboard")
            if resolution.exists and resolution.pbix_path is not None:
                size_txt = format_file_size(resolution.pbix_path)
                st.caption(
                    f"Open **{resolution.pbix_path.name}** ({size_txt}) directly in Power BI Desktop "
                    "using the latest published KVP and AGYW datasets."
                )
            else:
                st.warning(resolution.diagnostic, icon="⚠️")

            kvp_manifest = kvp_status.get("manifest")
            agyw_manifest = agyw_status.get("manifest")
            kvp_label = (
                f"Published ({kvp_manifest.register_row_count:,} rows)"
                if kvp_status.get("has_latest") and kvp_manifest
                else "Not Published"
            )
            agyw_label = (
                f"Published ({agyw_manifest.register_row_count:,} rows)"
                if agyw_status.get("has_latest") and agyw_manifest
                else "Not Published"
            )
            st.markdown(f"**KVP Latest:** `{kvp_label}` &nbsp;|&nbsp; **AGYW Latest:** `{agyw_label}`")

        with col_action:
            render_open_powerbi_dashboard_button(
                key_prefix="gateway",
                button_type="primary",
                show_status_caption=False,
            )


def render_powerbi_integration_settings(key_prefix: str = "kp") -> None:
    """Renders the Power BI Integration & OneDrive settings section."""
    if not _powerbi_management_enabled():
        _render_powerbi_local_only_notice()
        return

    st.divider()
    st.subheader("Power BI Integration & OneDrive Settings")
    st.caption(
        "Configure OneDrive cloud-mirror destination, historical retention, and sync checks. "
        "Local publication always succeeds independently of OneDrive."
    )

    _, settings = resolve_powerbi_paths()
    detected_root, detected_src = detect_onedrive_root()
    od_running = is_onedrive_running()
    dest = resolve_onedrive_destination(settings)

    c1, c2, c3 = st.columns(3)
    with c1:
        st.metric("OneDrive Desktop", "Running" if od_running else "Not Running / Paused")
    with c2:
        st.metric("Detected Root", str(detected_root) if detected_root else "Not Detected")
    with c3:
        st.metric("Mirror Status", "Usable" if dest.usable else "Unavailable")

    st.caption(f"**Destination Resolution ({dest.source}):** {dest.diagnostic}")

    override_val = st.text_input(
        "Manual OneDrive Path Override (leave blank to auto-detect)",
        value=settings.onedrive_override_path or "",
        key=f"txt_pbi_od_override_{key_prefix}",
        help="Optional local OneDrive folder path if auto-detection does not match your preferred sync folder.",
    )
    pbix_val = st.text_input(
        "Power BI Dashboard Workbook (.pbix path, relative to project root or full path)",
        value=settings.dashboard_pbix_path or "",
        key=f"txt_pbi_dashboard_path_{key_prefix}",
        help="Leave blank to auto-detect KPI DASHBOARD.pbix in the project root folder.",
    )
    col_r1, col_r2 = st.columns(2)
    with col_r1:
        retention_val = st.number_input(
            "Historical Retention Count (per dataset)",
            min_value=1,
            max_value=500,
            value=int(settings.historical_retention_count),
            step=1,
            key=f"num_pbi_retention_{key_prefix}",
        )
    with col_r2:
        timeout_val = st.number_input(
            "OneDrive Sync Check Timeout (seconds)",
            min_value=1,
            max_value=300,
            value=int(settings.onedrive_sync_timeout_seconds),
            step=1,
            key=f"num_pbi_sync_timeout_{key_prefix}",
        )

    if st.button("💾 Save Power BI Integration Settings", key=f"btn_save_pbi_cfg_{key_prefix}"):
        cleaned_override = override_val.strip() or None
        pbix_valid, cleaned_pbix, pbix_err = validate_dashboard_pbix_setting(pbix_val)
        if cleaned_override is not None and not Path(cleaned_override).is_dir():
            st.error(f"Override path does not exist or is not a directory: `{cleaned_override}`", icon="❌")
        elif not pbix_valid:
            st.error(pbix_err, icon="❌")
        else:
            new_settings = PowerBISettings(
                output_subdir=settings.output_subdir,
                historical_retention_count=int(retention_val),
                stale_lock_seconds=settings.stale_lock_seconds,
                onedrive_override_path=cleaned_override,
                onedrive_sync_timeout_seconds=int(timeout_val),
                onedrive_poll_interval_seconds=settings.onedrive_poll_interval_seconds,
                dashboard_pbix_path=cleaned_pbix,
            )
            save_powerbi_settings(new_settings)
            st.success("Power BI Integration settings saved.", icon="✅")

    render_open_powerbi_dashboard_button(
        key_prefix=f"cfg_{key_prefix}",
        button_type="secondary",
        show_status_caption=True,
    )


@st.fragment
def _render_powerbi_targets_fragment(ds: str, kp: str) -> None:
    """Isolated Streamlit fragment so targets download/upload never reruns full 1GB Export Reports."""
    _, settings = resolve_powerbi_paths()
    status = get_targets_status(ds)
    tmpl_path: Path = status["template_path"]
    active_path: Path = status["active_path"]

    c1, c2, c3 = st.columns(3)
    with c1:
        st.metric("Active Targets", "Present" if status["active_exists"] else "Not Uploaded")
    with c2:
        st.metric("Required Sheet", status["sheet_name"])
    with c3:
        st.metric("Target Rows", f"{status['row_count']:,}" if status["row_count"] is not None else "N/A")

    totals = status.get("totals") or {}
    if status["valid"] and totals:
        t1, t2, t3 = st.columns(3)
        with t1:
            st.metric("Total DP Target", f"{totals.get('DP_Target', 0):,}")
        with t2:
            st.metric("Total HTS Target", f"{totals.get('HTS_Target', 0):,}")
        with t3:
            st.metric("Total PrEP Target", f"{totals.get('PrEP_Target', 0):,}")

    st.caption(
        f"**Power BI Targets Path:** `{active_path}` | "
        "**Required Columns:** `region`, `county`, `sr_name`, `key_vulnerable_population_type_`, "
        "`DP_Target`, `HTS_Target`, `PrEP_Target`"
    )

    if status["active_exists"] and not status["valid"]:
        st.warning(f"Active targets file failed validation: {status['error']}", icon="⚠️")

    dl_col1, dl_col2 = st.columns(2)
    with dl_col1:
        if tmpl_path.is_file():
            render_deferred_download_button(
                label=f"📥 Download {ds} Targets Template (.xlsx)",
                file_path=tmpl_path,
                file_name=tmpl_path.name,
                key=f"btn_dl_targets_tmpl_{kp}",
            )
    with dl_col2:
        if active_path.is_file():
            render_deferred_download_button(
                label=f"📄 Download Active {ds} Targets (.xlsx)",
                file_path=active_path,
                file_name=active_path.name,
                key=f"btn_dl_targets_active_{kp}",
            )

    from core.upload_limits import (
        UPLOAD_LIMIT_CAPTION,
        get_widget_max_upload_mb,
        uploaded_file_size_bytes,
        validate_upload_size,
    )

    st.caption(UPLOAD_LIMIT_CAPTION)
    uploaded = st.file_uploader(
        f"Upload Completed {ds} Targets Workbook (.xlsx)",
        type=["xlsx"],
        key=f"uploader_targets_{kp}",
        help=f"Must contain worksheet '{status['sheet_name']}' with the exact 7-column schema.",
        max_upload_size=get_widget_max_upload_mb(),
    )

    if uploaded is not None:
        ok_sz, err_sz = validate_upload_size(
            uploaded.name, uploaded_file_size_bytes(uploaded)
        )
        if not ok_sz:
            st.error(err_sz, icon="🚫")
            return
        if st.button(
            f"✅ Validate & Replace Active {ds} Targets",
            type="primary",
            key=f"btn_upload_targets_{kp}",
            use_container_width=True,
        ):
            try:
                res = upload_targets_workbook(
                    ds,
                    uploaded.getvalue(),
                    settings=settings,
                    sync_onedrive=True,
                    verify_onedrive_sync=False,
                )
                od_note = ""
                if res.onedrive_sync is not None and res.onedrive_sync.status != "unknown":
                    od_note = f" OneDrive Targets Sync: `{res.onedrive_sync.status.upper()}`."
                st.session_state[f"_targets_msg_{kp}"] = (
                    "success",
                    f"**{ds} Targets Replaced:** `{res.active_path.name}` "
                    f"({res.validation.row_count:,} validated rows in `{res.validation.sheet_name}`).{od_note} "
                    "You may now refresh Power BI Desktop.",
                )
                st.rerun(scope="fragment")
            except PublicationFileLockError as exc:
                st.session_state[f"_targets_msg_{kp}"] = (
                    "lock",
                    f"Targets file locked (`{exc.locked_file.name}`): {exc}",
                )
            except TargetsValidationError as exc:
                st.session_state[f"_targets_msg_{kp}"] = (
                    "error",
                    f"**Validation Failed — Active {ds} Targets Preserved:**\n\n"
                    + "\n".join(f"- {issue}" for issue in exc.issues[:10]),
                )
            except Exception as exc:
                st.session_state[f"_targets_msg_{kp}"] = (
                    "error",
                    f"Unexpected error replacing {ds} targets: {exc}",
                )

    flash = st.session_state.pop(f"_targets_msg_{kp}", None)
    if flash:
        kind, text = flash
        if kind == "success":
            st.success(text, icon="✅")
        elif kind == "lock":
            st.error(text, icon="🔒")
        else:
            st.error(text, icon="❌")

    if status["active_exists"]:
        od_dest = resolve_onedrive_destination(settings)
        if od_dest.usable:
            if st.button(
                f"🔄 Verify {ds} Targets OneDrive Sync",
                key=f"btn_verify_od_targets_{kp}",
            ):
                od_rec = sync_targets_to_onedrive(ds, *resolve_powerbi_paths(), verify_sync=True)
                st.info(f"OneDrive Targets Sync: **{od_rec.status.upper()}** — {od_rec.diagnostic}")

    if status["valid"]:
        preview_df = status.get("preview_df")
        if preview_df is not None and not preview_df.empty:
            with st.expander(f"📋 Preview Active {ds} Targets ({len(preview_df):,} rows)", expanded=False):
                st.dataframe(preview_df, use_container_width=True, hide_index=True)


def render_powerbi_targets_section(dataset: str, key_prefix: str = "default") -> None:
    """Renders the Power BI Targets template download, upload, validation, and preview UI."""
    if not _powerbi_management_enabled():
        _render_powerbi_local_only_notice()
        return

    ds = dataset.strip().upper()
    kp = f"{key_prefix}_{ds.lower()}"
    st.divider()
    st.subheader(f"Power BI Dashboard Targets ({ds})")
    st.caption(
        f"Download the approved {ds} targets template, populate targets on sheet "
        f"`{'kvp_tag' if ds == 'KVP' else 'AGYW TAG'}`, and upload to update the active "
        f"Power BI targets workbook immediately (no historical backups)."
    )
    _render_powerbi_targets_fragment(ds, kp)


@st.fragment
def _render_powerbi_history_fragment(ds: str) -> None:
    """Isolated fragment for Power BI publication history, OneDrive sync check, and restoration."""
    import pandas as pd

    paths, settings = resolve_powerbi_paths()
    ds_paths = paths.for_dataset(ds)

    if any(p.exists() for p in ds_paths.latest_files()):
        if st.button(f"🔄 Recheck {ds} OneDrive Sync Status", key=f"btn_recheck_od_{ds.lower()}"):
            rec = recheck_onedrive_sync(ds, paths=paths, settings=settings)
            st.info(f"OneDrive Sync Status: **{rec.status.upper()}** — {rec.diagnostic}")

    records = list_historical_publications(ds, paths=paths)
    if not records:
        st.caption(f"No historical {ds} Power BI publications recorded yet.")
        return

    rows = [
        {
            "Dataset": r.dataset,
            "Date/Time (UTC)": r.publication_timestamp,
            "Version ID": r.publication_id,
            "Status": "Current Latest" if r.is_current_latest else r.status_label,
            "Records": r.register_row_count,
            "Period": r.reporting_period,
            "Validation": r.validation_status,
            "OneDrive Sync": r.onedrive_sync_status.upper(),
            "Session ID": (r.source_session_id[:12] + "...") if len(r.source_session_id) > 12 else r.source_session_id,
        }
        for r in records
    ]
    st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

    # Recovery action if Latest is missing or corrupted
    has_valid_latest = any(r.is_current_latest and r.integrity_valid for r in records)
    if not has_valid_latest and any(r.integrity_valid for r in records):
        st.warning(
            f"Latest {ds} publication is missing or corrupted. Restore the most recent valid historical version.",
            icon="⚠️",
        )
        if st.button(f"🛠️ Recover Latest {ds} from Valid History", key=f"btn_recover_latest_{ds.lower()}"):
            try:
                rec_res = recover_missing_or_corrupted_latest(ds, paths=paths, settings=settings)
                st.success(f"Recovered Latest {ds}: {rec_res.detail}", icon="✅")
            except (DatasetLockError, PublicationError) as exc:
                st.error(f"Recovery failed: {exc}", icon="❌")

    # Manual Historical Restoration
    restorable = [r for r in records if r.integrity_valid and not r.is_current_latest]
    if restorable:
        with st.expander(f"Restore a Previous {ds} Publication"):
            selected_id = st.selectbox(
                "Select Valid Historical Version",
                options=[r.publication_id for r in restorable],
                key=f"sel_restore_hist_{ds.lower()}",
            )
            sel_rec = next(r for r in restorable if r.publication_id == selected_id)
            st.caption(
                f"**Preview:** `{sel_rec.publication_timestamp}` | "
                f"**Rows:** `{sel_rec.register_row_count:,}` | "
                f"**Period:** `{sel_rec.reporting_period}` | "
                f"**Integrity:** `{sel_rec.status_label}`"
            )
            confirm = st.checkbox(
                f"I confirm restoring {ds} version `{selected_id}` as Latest (current Latest will be archived).",
                value=False,
                key=f"chk_confirm_restore_{ds.lower()}",
            )
            if st.button(
                f"⏪ Restore {ds} Version",
                disabled=not confirm,
                key=f"btn_restore_hist_{ds.lower()}",
            ):
                try:
                    res = restore_historical_publication(ds, selected_id, paths=paths, settings=settings)
                    st.success(f"Restored {ds} version `{res.publication_id}` to Latest.", icon="✅")
                except (DatasetLockError, PublicationFileLockError, PublicationError) as exc:
                    st.error(f"Restoration failed: {exc}", icon="❌")

    restorations = get_restoration_history(ds, paths=paths)
    if restorations:
        with st.expander(f"Restoration & Recovery Log ({len(restorations)})"):
            log_rows = [
                {
                    "Timestamp": e.timestamp,
                    "Action": e.state.value,
                    "Version ID": e.publication_id,
                    "Previous ID": e.previous_publication_id or "-",
                    "Detail": e.detail,
                }
                for e in reversed(restorations)
            ]
            st.dataframe(pd.DataFrame(log_rows), use_container_width=True, hide_index=True)


def render_powerbi_history_section(dataset: str) -> None:
    """Renders Publication History, OneDrive Sync Recheck, and Restoration UI."""
    if not _powerbi_management_enabled():
        _render_powerbi_local_only_notice()
        return

    ds = dataset.strip().upper()
    st.subheader(f"Publication History & Recovery ({ds})")
    _render_powerbi_history_fragment(ds)


_PUBLISH_DATASET_CONFIG: dict[str, dict[str, Any]] = {
    "KVP": {
        "check_readiness": check_kvp_publish_readiness,
        "get_status": get_kvp_publication_status,
        "publish": publish_kvp_pipeline_result,
        "subheader": "4. Publish to Power BI",
        "caption": "Publish validated Consolidated KVP (SEM) Register & Summary to Power BI Desktop.",
        "locked_msg": "A KVP Power BI publication is currently active.",
        "approve_label": (
            "Approve replacing the current Power BI Latest KVP dataset "
            "(previous version will be archived in Historical)."
        ),
        "approve_key": "chk_confirm_kvp_pbi_replace",
        "button_label": "🚀 Publish Consolidated KVP to Power BI",
        "button_key": "btn_publish_kvp_powerbi",
        "spinner": "Validating, staging, and publishing Consolidated KVP to Power BI...",
        "replace_reason": "User approved replacement of Latest KVP publication via Export Reports UI",
        "initial_reason": "Initial KVP Power BI publication via Export Reports UI",
        "success_label": "Published KVP to Power BI",
    },
    "AGYW": {
        "check_readiness": check_agyw_publish_readiness,
        "get_status": get_agyw_publication_status,
        "publish": publish_agyw_pipeline_result,
        "subheader": "Publish to Power BI",
        "caption": "Publish validated AGYW (SEM) Register & Summary_AGYW to Power BI Desktop.",
        "locked_msg": "An AGYW Power BI publication is currently active.",
        "approve_label": (
            "Approve replacing the current Power BI Latest AGYW dataset "
            "(previous version will be archived in Historical)."
        ),
        "approve_key": "chk_confirm_agyw_pbi_replace",
        "button_label": "🚀 Publish AGYW to Power BI",
        "button_key": "btn_publish_agyw_powerbi",
        "spinner": "Validating, staging, and publishing AGYW to Power BI...",
        "replace_reason": "User approved replacement of Latest AGYW publication via AYP Export Reports UI",
        "initial_reason": "Initial AGYW Power BI publication via AYP Export Reports UI",
        "success_label": "Published AGYW to Power BI",
    },
}


@st.fragment
def _render_powerbi_publish_fragment(
    ds: str,
    pipeline_result: Any,
    key_prefix: str,
) -> None:
    """Isolated fragment for Power BI readiness, approval checkbox, and publish button."""
    cfg = _PUBLISH_DATASET_CONFIG[ds]
    readiness = cfg["check_readiness"](pipeline_result)
    pbi_status = cfg["get_status"]()
    latest_manifest = pbi_status.get("manifest")

    c1, c2, c3, c4 = st.columns(4)
    with c1:
        st.metric("Readiness", "Ready" if readiness.ready else "Not Eligible")
    with c2:
        st.metric("Latest Status", "Published" if pbi_status["has_latest"] else "None")
    with c3:
        st.metric(
            "Reporting Period",
            latest_manifest.reporting_period if latest_manifest else "SEM",
        )
    with c4:
        sync_state = (
            latest_manifest.onedrive_sync.status.upper() if latest_manifest else "N/A"
        )
        st.metric("OneDrive Sync", sync_state)

    if latest_manifest:
        st.caption(
            f"**Last Publication:** `{latest_manifest.publication_timestamp}` | "
            f"**Version ID:** `{latest_manifest.publication_id}` | "
            f"**Validation:** `{latest_manifest.validation_status}` | "
            f"**Rows:** `{latest_manifest.register_row_count:,}`"
        )

    if pbi_status.get("is_locked"):
        st.warning(cfg["locked_msg"], icon="⏳")

    if not readiness.ready:
        for reason in readiness.reasons:
            st.info(reason, icon="ℹ️")
    else:
        for notice in getattr(readiness, "notices", []):
            st.info(notice, icon="ℹ️")
        for warn in readiness.warnings:
            st.warning(warn, icon="⚠️")

        confirm_replace = True
        if pbi_status["has_latest"]:
            confirm_replace = st.checkbox(
                cfg["approve_label"],
                value=False,
                key=cfg["approve_key"],
            )

        if st.button(
            cfg["button_label"],
            type="primary",
            disabled=(not confirm_replace or bool(pbi_status.get("is_locked"))),
            key=cfg["button_key"],
            use_container_width=True,
        ):
            with st.spinner(cfg["spinner"]):
                try:
                    pub_res = cfg["publish"](
                        pipeline_result,
                        allow_replace_existing=confirm_replace,
                        publication_source="dataflow_ui_export",
                        replacement_reason=(
                            cfg["replace_reason"]
                            if pbi_status["has_latest"]
                            else cfg["initial_reason"]
                        ),
                    )
                    st.success(
                        f"**{cfg['success_label']}:** `{pub_res.publication_id}` "
                        f"({pub_res.manifest.register_row_count:,} register rows). "
                        "You may now refresh Power BI Desktop.",
                        icon="✅",
                    )
                except DatasetLockError as exc:
                    st.warning(f"Publication already in progress: {exc}", icon="🔒")
                except PublicationFileLockError as exc:
                    st.error(
                        f"File locked (`{exc.locked_file.name}`): {exc}\n\n"
                        "Close Power BI Desktop or Excel if open and retry.",
                        icon="🔒",
                    )
                except (PowerBIValidationError, PublicationError, ValueError) as exc:
                    st.error(f"Power BI publication failed: {exc}", icon="❌")

    render_open_powerbi_dashboard_button(
        key_prefix=f"pub_{ds.lower()}_{key_prefix}",
        button_type="secondary",
        show_status_caption=True,
    )
    render_powerbi_summary_preview(ds, key_prefix=key_prefix)


def render_powerbi_publish_section(
    dataset: str,
    pipeline_result: Any,
    key_prefix: str = "exports",
) -> None:
    """Render the isolated Publish to Power BI section for KVP or AGYW."""
    if not _powerbi_management_enabled():
        _render_powerbi_local_only_notice()
        return

    ds = dataset.strip().upper()
    cfg = _PUBLISH_DATASET_CONFIG[ds]
    st.subheader(cfg["subheader"])
    st.caption(cfg["caption"])
    _render_powerbi_publish_fragment(ds, pipeline_result, key_prefix)


@st.cache_data(show_spinner=False)
def _cached_published_summary_preview(
    dataset: str,
    summary_path_str: str,
    mtime_ns: int,
    size_bytes: int,
    settings_path: str,
) -> tuple[Any, dict[str, Any]]:
    """Caches Latest Power BI summary preview keyed by file mtime and size."""
    _ = (summary_path_str, mtime_ns, size_bytes)
    return load_published_summary_preview(dataset, settings_path=settings_path)


def render_powerbi_summary_preview(
    dataset: str,
    key_prefix: str = "default",
    settings_path: str = "config/settings.yaml",
) -> None:
    """Renders a collapsed-by-default preview of the currently published Power BI summary."""
    if not _powerbi_management_enabled():
        return

    _ = key_prefix
    ds = dataset.strip().upper()
    paths, _ = resolve_powerbi_paths(settings_path=settings_path)
    ds_paths = paths.for_dataset(ds)
    summary_path = ds_paths.latest_summary

    if not summary_path.is_file():
        return

    stat = summary_path.stat()
    preview_df, meta = _cached_published_summary_preview(
        ds,
        str(summary_path.resolve()),
        stat.st_mtime_ns,
        stat.st_size,
        settings_path,
    )

    if meta.get("error"):
        with st.expander(f"📋 Preview Published {ds} Power BI Summary", expanded=False):
            st.warning(str(meta["error"]), icon="⚠️")
        return

    rows_cnt = int(meta.get("rows", 0))
    cols_cnt = int(meta.get("columns", 0))
    fmt = str(meta.get("format", "flat_wide"))
    fmt_label = (
        "Flat Single-Header Format (1 Header Row — Power BI Schema)"
        if fmt == "flat_wide"
        else "Legacy Grouped Format (Republish to switch to 1-row flat format)"
    )

    with st.expander(
        f"📋 Preview Published {ds} Power BI Summary ({rows_cnt:,} rows × {cols_cnt} columns)",
        expanded=False,
    ):
        st.caption(
            f"**Workbook:** `{meta.get('file_name', summary_path.name)}` | "
            f"**Sheet:** `{meta.get('sheet_name', '')}` | "
            f"**Structure:** {fmt_label}"
        )
        if preview_df is not None and not preview_df.empty:
            if meta.get("truncated"):
                st.caption(f"Showing first {len(preview_df):,} of {rows_cnt:,} published rows.")
            st.dataframe(preview_df, width="stretch", hide_index=True)
        else:
            st.info(f"No preview rows found in published {ds} Power BI summary.")
