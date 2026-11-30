"""Shared Streamlit UI widgets for Power BI Configuration & Targets Management."""

from __future__ import annotations

from pathlib import Path

import streamlit as st

from core.config_models import PowerBISettings
from core.powerbi import (
    DatasetLockError,
    PublicationError,
    PublicationFileLockError,
    TargetsValidationError,
    detect_onedrive_root,
    get_restoration_history,
    get_targets_status,
    is_onedrive_running,
    list_historical_publications,
    recheck_onedrive_sync,
    recover_missing_or_corrupted_latest,
    resolve_onedrive_destination,
    resolve_powerbi_paths,
    restore_historical_publication,
    save_powerbi_settings,
    upload_targets_workbook,
)


def render_powerbi_integration_settings(key_prefix: str = "kp") -> None:
    """Renders the Power BI Integration & OneDrive settings section."""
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
        if cleaned_override is not None and not Path(cleaned_override).is_dir():
            st.error(f"Override path does not exist or is not a directory: `{cleaned_override}`", icon="❌")
        else:
            new_settings = PowerBISettings(
                output_subdir=settings.output_subdir,
                historical_retention_count=int(retention_val),
                stale_lock_seconds=settings.stale_lock_seconds,
                onedrive_override_path=cleaned_override,
                onedrive_sync_timeout_seconds=int(timeout_val),
                onedrive_poll_interval_seconds=settings.onedrive_poll_interval_seconds,
            )
            save_powerbi_settings(new_settings)
            st.success("Power BI Integration settings saved.", icon="✅")


def render_powerbi_targets_section(dataset: str) -> None:
    """Renders the Power BI Targets management section for KVP or AGYW."""
    ds = dataset.strip().upper()
    st.divider()
    st.subheader(f"Power BI Targets ({ds})")
    st.caption(
        f"Download the approved {ds} targets template, upload a completed workbook, "
        "and validate before immediate active replacement (no historical backups)."
    )

    status = get_targets_status(ds)
    tmpl_path: Path = status["template_path"]

    c1, c2, c3 = st.columns(3)
    with c1:
        st.metric("Active Targets", "Present" if status["active_exists"] else "Not Uploaded")
    with c2:
        st.metric("Required Sheet", status["sheet_name"])
    with c3:
        st.metric("Target Rows", f"{status['row_count']:,}" if status["row_count"] is not None else "N/A")

    if status["active_exists"] and not status["valid"]:
        st.warning(f"Active targets file failed validation: {status['error']}", icon="⚠️")

    if tmpl_path.is_file():
        st.download_button(
            label=f"📥 Download Approved {ds} Targets Template (.xlsx)",
            data=tmpl_path.read_bytes(),
            file_name=tmpl_path.name,
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            key=f"btn_dl_targets_tmpl_{ds.lower()}",
        )

    uploaded = st.file_uploader(
        f"Upload Completed {ds} Targets Workbook (.xlsx)",
        type=["xlsx"],
        key=f"uploader_targets_{ds.lower()}",
    )

    if uploaded is not None:
        if st.button(
            f"✅ Validate & Replace Active {ds} Targets",
            type="primary",
            key=f"btn_upload_targets_{ds.lower()}",
        ):
            try:
                res = upload_targets_workbook(ds, uploaded.getvalue())
                st.success(
                    f"**{ds} Targets Replaced:** `{res.active_path.name}` "
                    f"({res.validation.row_count:,} validated rows in `{res.validation.sheet_name}`).",
                    icon="✅",
                )
            except TargetsValidationError as exc:
                st.error(
                    f"**Validation Failed — Active {ds} Targets Preserved:**\n\n"
                    + "\n".join(f"- {issue}" for issue in exc.issues[:10]),
                    icon="❌",
                )
            except Exception as exc:
                st.error(f"Unexpected error replacing {ds} targets: {exc}", icon="❌")


def render_powerbi_history_section(dataset: str) -> None:
    """Renders Publication History, OneDrive Sync Recheck, and Restoration UI."""
    import pandas as pd

    ds = dataset.strip().upper()
    st.subheader(f"Publication History & Recovery ({ds})")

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
