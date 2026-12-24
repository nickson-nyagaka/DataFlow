"""RDQA Sampling & Quarterly Indicator Verification — Streamlit page.

Workflow: dataset summary -> population -> generate stratified sample ->
inspect records -> optional manual selection -> confirm & lock -> quarterly
indicator calculation by Peer Educator -> Excel export.

Reuses the processed pipeline result (cleaned + analyzed register). Sampling
and indicator logic live in the ``rdqa`` package; this file is orchestration
and presentation only.
"""

from __future__ import annotations

import hashlib
import html
import importlib
import json
import random
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

import rdqa.export as _rdqa_export
import rdqa.indicators as _rdqa_indicators
from rdqa.audit import RdqaAuditLogger

if not hasattr(_rdqa_export, "DEFAULT_KP_TEMPLATE"):
    importlib.reload(_rdqa_export)
if not hasattr(_rdqa_indicators, "compute_full_dataset_indicators"):
    importlib.reload(_rdqa_indicators)

from rdqa.export import (  # noqa: E402
    DEFAULT_RDQA_TEMPLATE,
    RDQA_PERIOD_OPTIONS,
    RDQA_REGION_OPTIONS,
    build_master_rdqa_zip,
    fill_rdqa_template,
    rdqa_template_filename,
    validate_rdqa_header_metadata,
    write_indicator_pivot_workbook,
    write_pe_summary_workbook,
    write_rdqa_workbook,
    write_sampled_dataset,
)
from rdqa.fields import demographic_columns, resolve_column, resolve_columns
from rdqa.indicators import (  # noqa: E402
    available_periods,
    compute_full_dataset_indicators,
    compute_indicator_results,
    results_to_frame,
    sampled_indicators,
)
from rdqa.pe_selection import (
    pe_display_name_column,
    pe_distribution,
    pe_selection_audit,
    proposed_pe_keys,
    sample_peer_educators,
    selected_pe_record_ids,
    subcounty_summary,
)
from rdqa.persistence import (
    clear_manual_draft,
    load_manual_draft,
    load_snapshot,
    save_manual_draft,
    save_snapshot,
    validate_draft_ids,
    verify_sample_integrity,
)
from rdqa.sampling import (
    EDUCATOR_COL,
    RECORD_ID_COL,
    apply_population_and_filters,
    build_manual_version,
    confirm_version,
    generate_pe_cluster_sample_from_work,
    prepare_frame,
    sampling_domains,
)
from rdqa.sizing import compute_sample_size
from ui.download_helpers import render_deferred_download_button
from ui.session import get_active_pipeline_result

PAGE_NAME = "RDQA Sampling"
AUDIT_LOG = Path("runtime/audit/rdqa_log.jsonl")
MANUAL_PAGE_SIZE = 50

SUPPORTED_KP = {"FSW", "MSM", "PWID", "TG"}
VP_OPTIONS = ["FFX", "TRUCKERS"]

# Independent-workflow onboarding: typology -> own upload -> own pipeline run.
# TCS, HRG and Commodities are intentionally not offered.
TYPOLOGY_GROUPS = {
    "Key Populations": ["FSW", "MSM", "PWID", "TG"],
    "Vulnerable Populations": ["FFX", "TRUCKERS"],
    "Adolescent Girls & Young Women": ["AGYW"],
}
BLOCKED_TYPELOGIES: list[str] = []
UPLOAD_ACCEPT = [".xlsx", ".xls", ".xlsb", ".csv"]
# RDQA typology -> pipeline population config (VP register covers FFX+Truckers)
PIPELINE_POPULATION = {
    "FSW": "FSW", "MSM": "MSM", "PWID": "PWID", "TG": "TG",
    "FFX": "VP", "TRUCKERS": "VP", "AGYW": "AGYW",
}


def _rdqa_dataset() -> dict[str, Any]:
    """Namespaced independent-workflow dataset state (isolated from the
    main Reporting/Workflow session keys)."""
    if "rdqa_dataset" not in st.session_state or st.session_state["rdqa_dataset"] is None:
        st.session_state["rdqa_dataset"] = {"typology": None, "result": None,
                                            "file_name": "", "file_hash": ""}
    return st.session_state["rdqa_dataset"]


def _reset_independent_state() -> None:
    """Clear the independent dataset + sampling state (typology switch / new upload)."""
    st.session_state["rdqa_dataset"] = {"typology": None, "result": None,
                                        "file_name": "", "file_hash": ""}
    st.session_state["rdqa"] = None


def _load_raw_uploaded_register(
    file_bytes: bytes,
    file_name: str,
    typology: str,
) -> pd.DataFrame | None:
    """Read the untouched uploaded Excel register via Calamine so Sampled
    Dataset exports preserve the exact original column headers as uploaded."""
    import tempfile

    try:
        if typology.strip().upper() == "AGYW":
            from AYP.config.models import load_ayp_config
            from AYP.core.ingestion import read_worksheet

            cfg = load_ayp_config()
            spec = cfg.trackers.integrated_tracker
            return read_worksheet(file_bytes, spec.sheet_name, skiprows=spec.skiprows)

        from core.config_models import load_population_config
        from core.ingestion import (
            detect_header_skiprows,
            detect_sheet_name,
            list_workbook_sheets,
            load_sheet_frame,
        )

        suffix = Path(file_name).suffix or ".xlsx"
        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
            tmp.write(file_bytes)
            tmp_path = Path(tmp.name)
        try:
            pop_cfg = load_population_config(PIPELINE_POPULATION[typology.strip().upper()])
            sheets = list_workbook_sheets(tmp_path)
            reg_sheet = detect_sheet_name(sheets, pop_cfg.sheet_aliases_register, sheet_type="Register")
            skip = detect_header_skiprows(tmp_path, reg_sheet, fallback_skiprows=pop_cfg.header_skiprows)
            raw_df, _, _ = load_sheet_frame(tmp_path, reg_sheet, skip)
            return raw_df
        finally:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass
    except Exception:
        return None


def _ingest_rdqa_upload(
    file_bytes: bytes,
    file_name: str,
    typology: str,
    overall_callback: Any | None = None,
) -> Any:
    """Ingest and process one RDQA register workbook (KP/VP or AGYW)."""
    from core.runner import run_full_pipeline

    raw_df = _load_raw_uploaded_register(file_bytes, file_name, typology)

    if typology.strip().upper() == "AGYW":
        from types import SimpleNamespace

        from AYP.core.indicators import calculate_int_tracker_indicators
        from AYP.core.runner import run_ayp_pipeline

        if overall_callback:
            overall_callback(0.2, "Ingesting AGYW Int_Tracker via Calamine...")
        ayp_res = run_ayp_pipeline(
            int_tracker_source=file_bytes,
            int_tracker_name=file_name,
            population="AGYW",
            period_mode="SEM",
            mask_identifiers=False,
        )
        reg_df = calculate_int_tracker_indicators(ayp_res.cleaned_int_tracker)
        if resolve_column(reg_df, "record_id") is None:
            fuzzy_id = next(
                (
                    c for c in reg_df.columns
                    if any(tok in str(c).lower() for tok in ("uic", "unique", "client_id", "ayp_id"))
                ),
                None,
            )
            if fuzzy_id is not None:
                reg_df["uic"] = reg_df[fuzzy_id]
            else:
                reg_df["uic"] = [f"AGYW-{i + 1:06d}" for i in range(len(reg_df))]
        return SimpleNamespace(
            cleaned_register=reg_df,
            raw_register=raw_df,
            population="AGYW",
            period_mode="SEM",
            input_file_name=file_name,
            input_file_hash=ayp_res.int_tracker_hash,
            total_cohort=ayp_res.total_cohort,
            total_dqa_exceptions=ayp_res.total_dqa_exceptions,
            critical_dqa_count=ayp_res.critical_dqa_count,
        )
    res = run_full_pipeline(
        file_bytes=file_bytes,
        file_name=file_name,
        population=PIPELINE_POPULATION[typology.strip().upper()],
        period_mode="SEM",
        mask_identifiers=False,
        overall_callback=overall_callback,
    )
    res.raw_register = raw_df
    return res


def _render_onboarding() -> None:
    """Step 1-2 of the independent workflow: typology selection, then upload."""
    st.caption(
        "Independent workflow — select a typology, upload the programme "
        "register, then generate, review and verify RDQA samples."
    )

    ds = _rdqa_dataset()
    typology = ds.get("typology")

    if typology is None:
        st.header("1. Select typology")
        st.caption("Choose the population group this register belongs to. "
                   "You cannot proceed until a typology is selected.")
        for group_name, options in TYPOLOGY_GROUPS.items():
            st.subheader(group_name)
            cols = st.columns(len(options))
            for col, opt in zip(cols, options, strict=True):
                with col:
                    if st.button(opt, key=f"rdqa_typ_{opt}", use_container_width=True,
                                 help=f"Start an RDQA workflow for {opt}"):
                        ds["typology"] = opt
                        ds["result"] = None
                        ds["file_name"] = ""
                        ds["file_hash"] = ""
                        st.session_state["rdqa"] = None
                        st.rerun()
        if BLOCKED_TYPELOGIES:
            st.subheader("Other supported programme")
            for opt in BLOCKED_TYPELOGIES:
                st.button(f"{opt} — unavailable", key=f"rdqa_typ_{opt}", disabled=True)
        st.caption("TCS, HRG and Commodities are not supported RDQA sampling "
                   "typologies in this release.")

        st.divider()
        st.subheader("Multi-Module SR Sampling")
        st.caption(
            "If this SR implements multiple modules (e.g. FSW, MSM, PWID, TG, AGYW), "
            "select all supported modules below to upload, sample sequentially, "
            "calculate indicators, and export a combined RDQA package."
        )
        all_supported = ["FSW", "MSM", "PWID", "TG", "FFX", "TRUCKERS", "AGYW"]
        sel_mods = st.multiselect(
            "Select modules supported by this SR (in review order)",
            options=all_supported,
            key="rdqa_multi_select",
        )
        if st.button(
            "Start Multi-Module RDQA",
            type="primary",
            key="rdqa_start_multi",
            disabled=len(sel_mods) < 2,
        ):
            st.session_state["rdqa_multi"] = {
                "modules": list(sel_mods),
                "datasets": {},
                "states": {},
                "active_idx": 0,
                "samples_generated": False,
                "indicators_calculated": False,
            }
            st.rerun()
        return

    # ---- Step 2: upload ----
    st.header(f"2. Upload dataset — {typology}")
    st.caption(
        f"Selected typology: **{typology}** "
        f"(pipeline population: `{PIPELINE_POPULATION[typology]}`). "
        "Upload the programme register workbook (.xlsx/.xls/.xlsb/.csv). "
        "The dataset is validated and processed by the standard DataFlow "
        "pipeline before sampling."
    )
    c_back, c_change = st.columns([1, 3])
    with c_back:
        if st.button("← Change typology", key="rdqa_change_typ"):
            _reset_independent_state()
            st.rerun()

    from core.upload_limits import (
        UPLOAD_LIMIT_CAPTION,
        get_widget_max_upload_mb,
        uploaded_file_size_bytes,
        validate_upload_size,
    )

    st.caption(UPLOAD_LIMIT_CAPTION)
    uploaded = st.file_uploader(
        "Programme register file",
        type=UPLOAD_ACCEPT,
        key="rdqa_dataset_upload",
        max_upload_size=get_widget_max_upload_mb(),
    )
    if uploaded is None:
        return

    size_ok, size_err = validate_upload_size(
        uploaded.name, uploaded_file_size_bytes(uploaded)
    )
    if not size_ok:
        st.error(size_err, icon="🚫")
        return

    file_bytes = uploaded.getvalue()
    if st.button("Process Dataset", type="primary",
                 key="rdqa_process_dataset"):
        from core.exceptions import ProcessingStageError

        progress = st.progress(0.0, text="Starting dataset processing...")
        status = st.empty()

        def _overall_cb(pct: float, msg: str) -> None:
            progress.progress(min(max(pct, 0.0), 1.0), text=msg)
            status.caption(msg)

        try:
            with st.spinner("Running ingestion, cleaning, DQA and analytics..."):
                result = _ingest_rdqa_upload(
                    file_bytes=file_bytes,
                    file_name=uploaded.name,
                    typology=typology,
                    overall_callback=_overall_cb,
                )
        except ProcessingStageError as exc:
            progress.empty()
            st.error(exc.to_actionable_markdown(), icon="❌")
            return
        except Exception as exc:
            progress.empty()
            st.error(f"Dataset processing failed: {exc}", icon="❌")
            return

        progress.progress(1.0, text="Processing complete")
        progress.empty()
        ds["result"] = result
        ds["file_name"] = uploaded.name
        ds["file_hash"] = result.input_file_hash
        st.session_state["rdqa"] = None  # fresh sampling state for new dataset
        st.rerun()


def _state() -> dict[str, Any]:
    # reset_session() / module switches store None — treat as uninitialized.
    if st.session_state.get("rdqa") is None:
        st.session_state["rdqa"] = {
            "population": None,
            "seed": random.randint(1, 2_000_000_000),
            "work": None,
            "eligible": None,
            "prep_report": None,
            "applied": None,
            "sample_df": None,
            "version_draft": None,
            "versions": [],
            "locked": None,
            "mode": "auto",
            "manual_ids": set(),
            "manual_page": 0,
            "indicator_rows": [],
            "indicator_warnings": [],
            "calc_meta": None,
            "version_frames": {},
            "context_key": None,
            "demo_cols": [],
        }
    return st.session_state["rdqa"]


def _reset_for_context(state: dict[str, Any], key: str) -> None:
    if state["context_key"] != key:
        state.update({
            "population": None, "work": None, "eligible": None,
            "prep_report": None, "applied": None, "sample_df": None,
            "version_draft": None, "versions": [], "locked": None,
            "mode": "auto", "manual_ids": set(), "manual_page": 0,
            "indicator_rows": [], "indicator_warnings": [], "calc_meta": None,
            "version_frames": {}, "_reset_notice": None,
            "_recovery_attempted": False, "_draft_attempted": False,
            "_pending_draft": None, "_draft_sig": None, "_draft_restored": None,
            "demo_cols": [], "context_key": key,
        })


def _population_options(result_population: str | None, work: pd.DataFrame | None) -> list[str]:
    pop = (result_population or "").strip().upper()
    opts: list[str] = []
    if pop == "VP":
        opts.extend(VP_OPTIONS)
    elif pop in SUPPORTED_KP or pop == "AGYW":
        opts.append(pop)
    else:
        opts.extend(["FSW", "MSM", "PWID", "TG", "FFX", "TRUCKERS", "AGYW"])
    if work is not None:
        resolved = resolve_columns(work, ["population_type"])
        if resolved["population_type"] is None and pop == "VP":
            st.warning(
                "No population-type column (e.g. 'Key/Vulnerable population Type') "
                "was found; FFX/Truckers cannot be separated."
            )
    return opts


def _rdqa_table_palette() -> dict[str, str]:
    """Return official KRCS theme-token colors for RDQA tables (light & dark mode).

    Headers use Clean Warm Neutral Charcoal so they blend seamlessly with
    DataFlow's theme surfaces and never clash with the KRCS Green TOTAL row.
    """
    from core.theme_tokens import (
        CHARCOAL_50,
        CHARCOAL_100,
        CHARCOAL_200,
        CHARCOAL_300,
        CHARCOAL_600,
        CHARCOAL_700,
        CHARCOAL_800,
        CHARCOAL_900,
        COLOR_TEXT_SUCCESS_DARK,
        GREEN_100,
        GREEN_800,
        GREEN_950,
        WHITE,
    )

    is_dark = str(st.session_state.get("theme_mode", "light")).lower() == "dark"
    if is_dark:
        return {
            "hdr_fg": CHARCOAL_50,
            "hdr_bg": CHARCOAL_800,
            "hdr_border": CHARCOAL_600,
            "tot_bg": GREEN_950,
            "tot_fg": COLOR_TEXT_SUCCESS_DARK,
            "row_bg": CHARCOAL_900,
            "row_alt": CHARCOAL_800,
            "row_fg": CHARCOAL_50,
            "border": CHARCOAL_700,
        }
    return {
        "hdr_fg": CHARCOAL_900,
        "hdr_bg": CHARCOAL_100,
        "hdr_border": CHARCOAL_300,
        "tot_bg": GREEN_100,
        "tot_fg": GREEN_800,
        "row_bg": WHITE,
        "row_alt": CHARCOAL_50,
        "row_fg": CHARCOAL_900,
        "border": CHARCOAL_200,
    }


def _inject_rdqa_table_css() -> None:
    """Apply theme-aware green, bold, larger column headers across all RDQA tables."""
    p = _rdqa_table_palette()
    st.markdown(
        f"""
        <style>
        /* Theme-aware green, bold, larger column headers for all RDQA tables */
        [data-testid="stDataFrame"] [role="columnheader"],
        [data-testid="stDataEditor"] [role="columnheader"],
        [data-testid="stDataFrame"] th,
        [data-testid="stDataEditor"] th {{
            color: {p["hdr_fg"]} !important;
            background-color: {p["hdr_bg"]} !important;
            font-weight: 700 !important;
            font-size: 15px !important;
            border-bottom: 2px solid {p["hdr_border"]} !important;
        }}
        </style>
        """,
        unsafe_allow_html=True,
    )


def render_rdqa_page() -> None:
    _inject_rdqa_table_css()
    st.title("RDQA Sampling & Indicator Verification")
    st.caption(
        "Stratified sampling by Peer Educator, manual sample review, locked "
        "sample versions, and indicator verification using existing "
        "DataFlow calculations."
    )

    if st.session_state.get("rdqa_multi"):
        import ui.rdqa_multi as _rdqa_multi

        importlib.reload(_rdqa_multi)
        _rdqa_multi.render_multi_module_rdqa(
            ingest_fn=_ingest_rdqa_upload,
            pe_summary_fn=_pe_summary_from_sample,
            render_html_table_fn=_render_rdqa_html_table,
            render_sample_review_fn=_render_sample_review,
            render_manual_selection_fn=_render_manual_selection,
        )
        return

    ds = _rdqa_dataset()
    result = ds.get("result") if ds.get("result") is not None else get_active_pipeline_result()
    if result is None:
        _render_onboarding()
        return
    typology = (ds.get("typology") or "").strip().upper()

    state = _state()
    had_locked = state.get("locked") is not None
    context_key = f"{getattr(result, 'input_file_hash', '')}|{result.population}"
    _reset_for_context(state, context_key)
    if had_locked and state.get("locked") is None:
        state["_reset_notice"] = (
            "RDQA context changed — the previously locked sample was set aside. "
            "A persisted snapshot may allow recovery (see notice below)."
        )

    analyzed = result.cleaned_register
    if analyzed is None or analyzed.empty:
        st.error("The processed register is empty; nothing to sample.")
        return

    audit = RdqaAuditLogger(
        AUDIT_LOG, session_id=st.session_state.get("session_id", "")
    )
    source_name = getattr(result, "input_file_name", "") or ""
    file_hash = getattr(result, "input_file_hash", "") or ""
    state["_file_hash"] = file_hash

    # ---------- Session/dataset recovery (explicit opt-in) ----------
    # If this dataset has a persisted snapshot from a prior session, offer an
    # explicit restore button rather than silently jumping past sampling.
    if file_hash and not state["versions"] and not state.get("_recovery_attempted"):
        state["_recovery_attempted"] = True
        snap = load_snapshot(file_hash)
        if snap and not snap.get("corrupt") and snap.get("versions"):
            ok_versions = [v for v in snap["versions"]
                           if getattr(v, "_integrity_ok", False)
                           or verify_sample_integrity(v)]
            bad_versions = [v for v in snap["versions"] if v not in ok_versions]
            if bad_versions:
                audit.log("integrity_verification_failed", outcome="failure", file=source_name,
                          versions=[v.version_id for v in bad_versions])
                st.error(
                    "A persisted RDQA sample failed integrity verification and "
                    "was NOT restored. Regenerate the sample."
                )
            elif ok_versions:
                state["_pending_snapshot"] = (snap, ok_versions)
        elif snap and snap.get("corrupt"):
            st.warning("A persisted RDQA snapshot for this dataset is corrupt and was ignored.")

    if state.get("_pending_snapshot") and state["locked"] is None and state["sample_df"] is None:
        snap, ok_versions = state["_pending_snapshot"]
        latest = ok_versions[-1]
        st.info(
            f"A previously confirmed sample (**{latest.version_id}**, "
            f"{latest.actual_n:,} records) exists for this dataset."
        )
        if st.button(f"Restore confirmed sample {latest.version_id}", key="rdqa_restore_snapshot"):
            frame = snap["frames"].get(latest.version_id)
            state["versions"] = ok_versions
            state["locked"] = latest
            state["population"] = latest.population
            state["seed"] = latest.seed if latest.seed is not None else state["seed"]
            state["version_frames"] = {
                v.version_id: snap["frames"][v.version_id]
                for v in ok_versions if v.version_id in snap["frames"]
            }
            if frame is not None:
                state["sample_df"] = frame
            snap_state = snap.get("state") or {}
            state["manual_ids"] = set(snap_state.get("manual_ids") or [])
            state["_grid_nonce"] = state.get("_grid_nonce", 0) + 1
            state["mode"] = snap_state.get("mode", "auto")
            state["calc_meta"] = snap_state.get("calc_meta")
            ind = snap["indicators"].get(latest.version_id)
            if ind:
                state["indicator_rows"] = ind
            state["_pending_snapshot"] = None
            audit.log("sample_recovered", outcome="success", version=latest.version_id,
                      population=latest.population, file=source_name,
                      versions=len(ok_versions))
            st.rerun()

    # ---------- Manual draft recovery ----------
    # Unconfirmed manual-selection drafts persist separately from confirmed
    # versions. Stashed here; applied only when its population is selected and
    # validated against the eligible frame. Never auto-confirmed.
    if file_hash and not state.get("_draft_attempted"):
        state["_draft_attempted"] = True
        draft = load_manual_draft(file_hash)
        if draft and not draft.get("corrupt"):
            state["_pending_draft"] = draft
        elif draft and draft.get("corrupt"):
            audit.log("manual_draft_corrupt", outcome="failure", file=source_name)
            st.warning("A persisted manual-selection draft is corrupt and was ignored.")

    if state.get("_reset_notice"):
        st.warning(state.pop("_reset_notice"))

    # ---------- Step 3: Dataset preparation & summary ----------
    # Build working frame once per context (adds internal stable record IDs).
    if state["work"] is None:
        with st.spinner("Preparing RDQA frame (record IDs, educator, duplicates)..."):
            work, prep_report = prepare_frame(analyzed, typology or result.population)
            state["work"] = work
            state["prep_report"] = prep_report
            state["demo_cols"] = demographic_columns(work)

    work: pd.DataFrame = state["work"]
    prep: dict[str, Any] = state["prep_report"]

    # Resolve typology without rendering a separate Population UI section.
    population = (typology or result.population or "").strip().upper()
    if population == "VP":
        pop_opts = _population_options(result.population, work)
        population = pop_opts[0] if pop_opts else "FFX"

    if population != state["population"]:
        state["population"] = population
        state.update({
            "eligible": None, "sample_df": None, "version_draft": None,
            "locked": None, "versions": [], "manual_ids": set(),
            "indicator_rows": [], "indicator_warnings": [], "calc_meta": None,
            "pe_sample_table": None, "rdqa_export_path": None,
            "rdqa_pe_summary_path": None, "rdqa_dataset_path": None,
            "rdqa_export_sig": None, "mode": "auto",
        })
        audit.log("population_selected", population=population, file=source_name)

    resolved = resolve_columns(work, ["peer_educator", "region", "population_type", "record_id"])

    # ---------- Eligible frame ----------
    if state["eligible"] is None or state.get("_eligible_pop") != population:
        with st.spinner("Computing eligible population..."):
            eligible, applied = apply_population_and_filters(work, population)
            state["eligible"] = eligible
            state["applied"] = applied
            state["_eligible_pop"] = population
            locked_now = state.get("locked")
            if locked_now is not None and locked_now.frame_hash:
                from rdqa.sampling import _hash_frame_ids
                cur_hash = _hash_frame_ids(
                    sorted(eligible[RECORD_ID_COL].astype(str).tolist())
                )
                if cur_hash != locked_now.frame_hash:
                    st.warning(
                        "The rebuilt eligible frame differs from the snapshot "
                        "context (frame hash mismatch). The recovered sample "
                        "membership is preserved, but verify the dataset before "
                        "relying on it."
                    )
                    audit.log("frame_hash_mismatch", outcome="warning", version=locked_now.version_id,
                              file=source_name)
            domains = sampling_domains(population, eligible, resolved["region"])
            sizing_rows = []
            state["domains"] = domains
            for d in domains:
                dom = eligible[d["mask"]]
                sz = compute_sample_size(population, len(dom), region_group=d["region_group"])
                sizing_rows.append({
                    "Group": d["group"], "Region Group": d["region_group"] or "-",
                    "Eligible": sz.eligible_count, "Required N": sz.required_n,
                    "Rule": sz.rule_text,
                })
            state["sizing_preview"] = pd.DataFrame(sizing_rows)
        audit.log("eligible_frame_built", population=population,
                  eligible=len(eligible), file=source_name)

        pending = state.get("_pending_draft")
        if pending and not pending.get("corrupt"):
            draft_pop = str(pending.get("population") or "").strip().upper()
            if draft_pop == population:
                valid_ids = set(eligible[RECORD_ID_COL].astype(str).tolist())
                kept, dropped = validate_draft_ids(pending, valid_ids)
                if dropped:
                    st.warning(
                        f"{dropped} record ID(s) from the saved manual draft are "
                        "no longer in the eligible frame and were dropped."
                    )
                    audit.log("manual_draft_ids_dropped", outcome="warning",
                              population=population, dropped=dropped, file=source_name)
                if kept:
                    state["manual_ids"] = set(kept)
                    state["_grid_nonce"] = state.get("_grid_nonce", 0) + 1
                    state["mode"] = "manual"
                    state["_draft_restored"] = {
                        "count": len(kept),
                        "updated_at": pending.get("updated_at"),
                    }
                    audit.log("manual_draft_restored", outcome="success",
                              population=population, selected=len(kept),
                              file=source_name)
                    st.info(
                        f"**Unconfirmed manual draft restored** — "
                        f"{len(kept):,} selected record(s) from "
                        f"{pending.get('updated_at') or 'a previous session'}. "
                        "This is working state only; confirm the sample to lock it."
                    )
                state["_pending_draft"] = None

    eligible: pd.DataFrame = state["eligible"]
    applied: dict[str, Any] = state["applied"]

    # Dataset Summary Cards (2x2 grid)
    st.header("Dataset Summary")
    period_display = (
        "Semestral" if population == "AGYW"
        else ("Quarterly" if str(result.period_mode).upper() == "SEM" else str(result.period_mode))
    )
    row1_c1, row1_c2 = st.columns(2)
    row1_c1.metric("Source file", source_name or "unknown")
    row1_c2.metric("Analyzed records", f"{len(eligible):,}")
    row2_c1, row2_c2 = st.columns(2)
    row2_c1.metric("Dataset population", population)
    row2_c2.metric("Period mode", period_display)

    ex = prep["exclusions"]
    st.caption(
        f"Eligible unique records: **{len(eligible):,}** "
        f"(raw analyzed: {len(work):,}, missing UIC: {ex.get('missing_uic', 0):,}, "
        f"duplicate UIC rows excluded: {ex.get('duplicate_uic_unresolved', 0):,})."
    )
    if ds.get("typology"):
        if st.button("↺ Change typology / upload a different dataset",
                     key="rdqa_restart"):
            _reset_independent_state()
            st.rerun()

    if eligible.empty:
        st.error("No eligible records for the selected population and filters.")
        return

    # ---------- Progressive workflow stage indicator ----------
    stage_slot = st.empty()

    def _render_stage_bar() -> None:
        _has_draft = state["sample_df"] is not None and state["version_draft"] is not None
        if state["locked"] is not None:
            if state.get("indicator_rows"):
                s_num, s_msg = 9, "Results and Export — review quarterly indicators and download exports."
            else:
                s_num, s_msg = 8, "Indicator Calculation — sample approved. Select indicators and calculate results."
        elif state["mode"] == "manual":
            s_num, s_msg = 6, "Manual Verification — select educators/records below, then confirm to lock."
        elif _has_draft:
            s_num, s_msg = 5, "Review Sample — inspect the PE cohorts below, then accept or reject."
        else:
            s_num, s_msg = 4, "Generate Stratified Sample — click Generate Stratified Sample to select complete PE cohorts."
        stage_slot.progress(s_num / 9.0, text=f"Step {s_num} of 9 — {s_msg}")

    _render_stage_bar()

    # ---------- Step 4: Generate Stratified Sample ----------
    st.header("Sampling")
    # The seed is not user-facing: it is auto-assigned per session in
    # _state(), used only for reproducible tie-breaking between PEs with
    # equal peer counts, and recorded in the version/audit trail.
    generate_clicked = st.button(
        "Generate Stratified Sample", type="primary",
        key="rdqa_generate", use_container_width=True,
    )

    if generate_clicked:
        audit.log("sampling_initiated", population=population, seed=state["seed"],
                  method="pe_cluster", file=source_name)
        with st.spinner("Selecting complete Peer Educator cohorts..."):
            sample_df, version, report = generate_pe_cluster_sample_from_work(
                work, population, seed=state["seed"],
                source_file_name=source_name, prep_report=state["prep_report"],
            )
            state["sample_df"] = sample_df
            state["version_draft"] = version
            state["pe_sample_table"] = report.get("pe_table")
            state["mode"] = "auto"
            state["manual_ids"] = set()
            state["_grid_nonce"] = state.get("_grid_nonce", 0) + 1
            state["last_report"] = report
            # Invalidate downstream locked/indicator/export state
            state["locked"] = None
            state["indicator_rows"] = []
            state["indicator_warnings"] = []
            state["calc_meta"] = None
            state["rdqa_export_path"] = None
            state["rdqa_pe_summary_path"] = None
            state["rdqa_dataset_path"] = None
            state["rdqa_export_sig"] = None
            _clear_manual_draft(state, audit, source_name, population)
        audit.log("sample_generated", outcome="success", population=population,
                  version=version.version_id or "DRAFT",
                  eligible=version.eligible_count, required=version.required_n,
                  actual=version.actual_n, seed=state["seed"], file=source_name)
        _render_stage_bar()

    has_draft = state["sample_df"] is not None and state["version_draft"] is not None

    # ---------- Step 5 & 6: Review Sample / Manual Verification ----------
    if state["mode"] == "auto" and has_draft and state["locked"] is None:
        _render_sample_review(state, eligible, work, audit, source_name, population)
    elif state["mode"] == "manual" and state["locked"] is None:
        _render_manual_selection(state, eligible, work, audit, source_name, population)

    # ---------- Step 7, 8 & 9: Locked Sample, Indicators & Export ----------
    if state["locked"] is not None:
        _render_locked_and_indicators(state, analyzed, audit, source_name)


def _persist_manual_draft(state, audit, source_name: str, population: str) -> None:
    """Persist the in-progress manual selection as an unconfirmed draft.

    Writes only when the selection signature changes; clears the draft file
    when the selection becomes empty.
    """
    ids = state.get("manual_ids") or set()
    sig = (
        hashlib.sha1(",".join(sorted(ids)).encode("utf-8")).hexdigest()
        if ids else "empty"
    )
    if sig == state.get("_draft_sig"):
        return
    state["_draft_sig"] = sig
    file_hash = state.get("_file_hash") or ""
    if not file_hash:
        return
    if not ids:
        clear_manual_draft(file_hash)
        audit.log("manual_draft_cleared", population=population, file=source_name)
        return
    try:
        save_manual_draft(
            file_hash, population=population, manual_ids=sorted(ids),
            seed=state.get("seed"),
            session_id=st.session_state.get("session_id", ""),
        )
        audit.log("manual_draft_saved", population=population,
                  selected=len(ids), file=source_name)
    except Exception as exc:
        audit.log("manual_draft_failed", outcome="failure",
                  error=type(exc).__name__, file=source_name)
        st.warning(f"Manual selection draft could not be persisted: {exc}")


def _clear_manual_draft(state, audit, source_name: str, population: str) -> None:
    file_hash = state.get("_file_hash") or ""
    if file_hash:
        clear_manual_draft(file_hash)
    state["_draft_sig"] = None
    audit.log("manual_draft_cleared", population=population, file=source_name)


def _persist_snapshot(state, audit, source_name: str) -> None:
    """Write the dataset-scoped RDQA snapshot (versions + sample frames)."""
    file_hash = state.get("_file_hash") or ""
    if not file_hash or not state.get("versions"):
        return
    frames = {
        vid: df for vid, df in (state.get("version_frames") or {}).items()
        if df is not None
    }
    snap_state = {
        "population": state.get("population"),
        "mode": state.get("mode"),
        "seed": state.get("seed"),
        "manual_ids": sorted(state.get("manual_ids") or []),
        "session_id": st.session_state.get("session_id", ""),
        "saved_at": datetime.now(UTC).isoformat(),
        "calc_meta": state.get("calc_meta"),
    }
    ind = {}
    locked = state.get("locked")
    if locked is not None and state.get("indicator_rows"):
        ind[locked.version_id] = state["indicator_rows"]
    try:
        save_snapshot(file_hash, state["versions"], frames, snap_state, ind)
        audit.log("snapshot_saved",
                  version=locked.version_id if locked else None,
                  versions=len(state["versions"]), file=source_name)
    except Exception as exc:
        audit.log("snapshot_failed", outcome="failure", error=type(exc).__name__, file=source_name)
        st.warning(f"Sample snapshot could not be persisted: {exc}")


def _pe_summary_from_sample(sample_df: pd.DataFrame, work: pd.DataFrame) -> pd.DataFrame:
    """Build Subcounty | Peer Educator | Sampled Peers table from a sample."""
    name_col = pe_display_name_column(work)
    sub_col = resolve_column(work, "sub_county")
    pe_s = (
        sample_df[name_col].fillna("(missing)").astype(str).str.strip()
        if name_col and name_col in sample_df.columns
        else sample_df.get(EDUCATOR_COL, pd.Series("(unknown)", index=sample_df.index)).astype(str).str.strip()
    )
    sub_s = (
        sample_df[sub_col].fillna("(missing)").astype(str).str.strip()
        if sub_col and sub_col in sample_df.columns
        else pd.Series("(all)", index=sample_df.index)
    )
    df = pd.DataFrame({
        "_sub": sub_s,
        "_pe_name": pe_s,
        "_sub_norm": sub_s.str.upper(),
        "_pe_norm": pe_s.str.upper(),
    })
    return (
        df.groupby(["_sub_norm", "_pe_norm"], dropna=False)
        .agg(
            Subcounty=("_sub", "first"),
            **{"Peer Educator": ("_pe_name", "first"), "Sampled Peers": ("_sub", "size")},
        )
        .reset_index(drop=True)
        .sort_values(["Sampled Peers", "Subcounty", "Peer Educator"],
                     ascending=[False, True, True])
        .reset_index(drop=True)
    )


def _render_rdqa_html_table(
    df: pd.DataFrame,
    *,
    with_total: bool = False,
    label_col: str = "Subcounty",
    include_index: bool = False,
    max_height: int = 440,
    table_key: str | None = None,
) -> None:
    """Render a real HTML table so green, bold, larger column headers work
    reliably in Streamlit (unlike Glide Data Grid <canvas> headers) and adapt
    cleanly to both light and dark mode. Includes per-table A- / A+ font-size
    controls at the top of each table."""
    if df is None or df.empty:
        return
    tid = table_key or f"tbl_{hashlib.md5('|'.join(map(str, df.columns)).encode()).hexdigest()[:8]}"
    fs_key = f"_rdqa_font_size_{tid}"
    if fs_key not in st.session_state:
        st.session_state[fs_key] = 16  # larger, readable default cell font size

    c_sp, c_lbl, c_dec, c_inc = st.columns([7, 1.6, 0.7, 0.7])
    with c_lbl:
        st.caption(f"Font: **{st.session_state[fs_key]}px**")
    with c_dec:
        if st.button("A−", key=f"rdqa_fs_dec_{tid}", help="Decrease table font size",
                     disabled=st.session_state[fs_key] <= 12, use_container_width=True):
            st.session_state[fs_key] = max(12, st.session_state[fs_key] - 2)
            st.rerun()
    with c_inc:
        if st.button("A+", key=f"rdqa_fs_inc_{tid}", help="Increase table font size",
                     disabled=st.session_state[fs_key] >= 24, use_container_width=True):
            st.session_state[fs_key] = min(24, st.session_state[fs_key] + 2)
            st.rerun()

    cell_fs = int(st.session_state[fs_key])
    hdr_fs = cell_fs + 1

    work_df = df.copy()
    if include_index:
        work_df = work_df.reset_index()
    if with_total:
        total_row: dict[str, Any] = {}
        for col in work_df.columns:
            if pd.api.types.is_numeric_dtype(work_df[col]):
                total_row[col] = int(work_df[col].sum())
            elif col == label_col:
                total_row[col] = "TOTAL"
            else:
                total_row[col] = ""
        work_df = pd.concat([work_df, pd.DataFrame([total_row])], ignore_index=True)

    p = _rdqa_table_palette()
    num_cols = {c for c in work_df.columns if pd.api.types.is_numeric_dtype(work_df[c])}

    def _fmt_col(col: Any) -> str:
        if isinstance(col, tuple):
            return " — ".join(str(x) for x in col if str(x) != "")
        return str(col)

    th_cells = []
    for col in work_df.columns:
        align = "right" if col in num_cols else "left"
        th_cells.append(
            f'<th style="position:sticky;top:0;z-index:2;text-align:{align};'
            f'padding:10px 14px;background:{p["hdr_bg"]};color:{p["hdr_fg"]};'
            f'font-weight:700;font-size:{hdr_fs}px;border-bottom:2px solid {p["hdr_border"]};'
            f'white-space:nowrap;">{html.escape(_fmt_col(col))}</th>'
        )
    thead = f"<thead><tr>{''.join(th_cells)}</tr></thead>"

    body_rows = []
    for r_idx, (_, row) in enumerate(work_df.iterrows()):
        is_tot = any(
            str(v).strip().upper() in {"TOTAL", "GRAND TOTAL"} for v in row.values
        )
        bg = p["tot_bg"] if is_tot else (p["row_alt"] if r_idx % 2 else p["row_bg"])
        fg = p["tot_fg"] if is_tot else p["row_fg"]
        fw = "700" if is_tot else "400"
        tds = []
        for col in work_df.columns:
            val = row[col]
            align = "right" if col in num_cols else "left"
            if pd.isna(val):
                txt = ""
            elif isinstance(val, (int, float)) and not isinstance(val, bool):
                if float(val).is_integer():
                    txt = f"{int(val):,}"
                else:
                    txt = f"{val:,.2f}"
            else:
                txt = str(val)
            tds.append(
                f'<td style="text-align:{align};padding:8px 14px;'
                f'background:{bg};color:{fg};font-weight:{fw};font-size:{cell_fs}px;'
                f'border-bottom:1px solid {p["border"]};white-space:nowrap;">'
                f'{html.escape(txt)}</td>'
            )
        body_rows.append(f"<tr>{''.join(tds)}</tr>")

    table_html = (
        f'<div style="max-height:{max_height}px;overflow:auto;border:1px solid {p["border"]};'
        f'border-radius:8px;margin-bottom:0.75rem;">'
        f'<table style="width:100%;border-collapse:collapse;font-size:{cell_fs}px;">'
        f'{thead}<tbody>{"".join(body_rows)}</tbody></table></div>'
    )
    st.markdown(table_html, unsafe_allow_html=True)


def _render_sample_review(
    state, eligible, work, audit, source_name, population,
    *, confirm_label: str = "Proceed to Indicator Calculation",
) -> None:
    version = state["version_draft"]
    sample_df = state["sample_df"]
    st.header("Review Generated Sample")

    pe_summary = _pe_summary_from_sample(sample_df, work)
    n_pes = len(pe_summary)
    n_subs = int(pe_summary["Subcounty"].nunique()) if not pe_summary.empty else 0
    sample_pct = (
        100.0 * version.actual_n / version.eligible_count
        if version.eligible_count > 0 else 0.0
    )

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Total eligible", f"{version.eligible_count:,}")
    m2.metric("Sample size", f"{version.actual_n:,} ({sample_pct:.1f}%)")
    m3.metric("Selected Peer Educators", f"{n_pes:,}")
    m4.metric("Subcounties represented", f"{n_subs:,}")

    if version.notes:
        for n in version.notes:
            st.warning(n)
    if version.exclusions:
        st.caption("Exclusions: " + ", ".join(f"{k}={v}" for k, v in version.exclusions.items()))

    st.subheader("Sampled Peer Educators")
    pe_display = pe_summary[["Subcounty", "Peer Educator", "Sampled Peers"]].copy()
    _render_rdqa_html_table(
        pe_display, with_total=True, label_col="Subcounty", table_key="review_pe"
    )

    # Preview sampled records — never expose _rdqa_record_id or _ helpers.
    demo = state["demo_cols"] or []
    view_cols = [c for c in demo if c in sample_df.columns and not str(c).startswith("_")]
    if not view_cols:
        view_cols = [c for c in sample_df.columns if not str(c).startswith("_")][:18]
    with st.expander(f"Preview sampled records ({len(sample_df):,} rows)", expanded=False):
        _render_rdqa_html_table(
            sample_df[view_cols].head(200),
            with_total=False,
            table_key="review_preview",
        )
        st.caption(f"Showing up to 200 of {len(sample_df):,} selected records.")

    st.divider()
    st.subheader("Approve or Reject Sample")
    st.write("Are you satisfied with the generated sample?")
    c_accept, c_reject = st.columns(2)
    with c_accept:
        if st.button(confirm_label, type="primary",
                     key="rdqa_confirm", use_container_width=True):
            if state["locked"] is not None:
                audit.log("sample_superseded", population=population,
                          superseded=state["locked"].version_id, file=source_name)
            locked = confirm_version(version, state["versions"])
            state["versions"].append(locked)
            state["locked"] = locked
            state["version_draft"] = None
            state["version_frames"][locked.version_id] = sample_df
            audit.log("sample_confirmed", outcome="success", version=locked.version_id,
                      population=population, actual=locked.actual_n,
                      method=locked.method, file=source_name)
            _persist_snapshot(state, audit, source_name)
            _clear_manual_draft(state, audit, source_name, population)
            st.success(f"Sample {locked.version_id} locked ({locked.actual_n:,} records).")
            st.rerun()
    with c_reject:
        if st.button("Reject Sample / Manual Verification",
                     key="rdqa_manual_btn", use_container_width=True):
            audit.log("sample_rejected", outcome="info", population=population,
                      version=(version.version_id or "DRAFT"), file=source_name)
            state["mode"] = "manual"
            state["rejected_sample_ids"] = set(version.selected_ids)
            state["rejected_sample_subcounties"] = {
                str(s).strip().upper() for s in pe_summary["Subcounty"].tolist()
            }
            state["sample_df"] = None
            state["version_draft"] = None
            state["manual_ids"] = set(version.selected_ids)
            state["_manual_applied"] = False
            state["_grid_nonce"] = state.get("_grid_nonce", 0) + 1
            audit.log("manual_sampling_initiated", population=population, file=source_name)
            st.rerun()


def _render_pe_selection(state, eligible, work, audit, source_name, population) -> None:
    """Peer-Educator-level selection within subcounties.

    Analyses PE distribution per subcounty, proposes highest/lowest-volume
    PEs (ties disclosed), and lets the user adjust the PE set. Applying a PE
    selection replaces the manual record picks with that PE cohort; the
    record-level grid below can then refine individual records.
    """
    sub_col = resolve_column(work, "sub_county")
    cache_key = f"pe_table_{id(eligible)}"
    if state.get("_pe_cache_key") != cache_key or "pe_table" not in state:
        state["pe_table"] = pe_distribution(eligible, sub_col)
        state["_pe_cache_key"] = cache_key
    pe_table = state["pe_table"]

    st.subheader("Peer Educator selection by subcounty")
    st.caption(
        "PEs are ranked by eligible peer count within each subcounty. "
        "Highest- and lowest-volume educators are proposed; ties are shown "
        "and never silently broken."
    )

    # Filters on the PE table
    c1, c2, c3 = st.columns(3)
    subs = sorted(pe_table["Subcounty"].unique().tolist())
    f_subs = c1.multiselect("Subcounty", options=subs, key="rdqa_pe_f_sub")
    f_search = c2.text_input("Search PE", key="rdqa_pe_f_search")
    f_sort = c3.selectbox(
        "Sort", options=["Subcounty", "Total peers"], key="rdqa_pe_f_sort"
    )
    view = pe_table
    if f_subs:
        view = view[view["Subcounty"].isin(f_subs)]
    if f_search:
        view = view[
            view["Peer Educator"].astype(str).str.contains(f_search, case=False, na=False)
        ]
    view = view.sort_values(
        [f_sort] if f_sort == "Subcounty" else ["Subcounty", "Total peers"],
        ascending=[True] if f_sort == "Subcounty" else [True, False],
    )

    with st.expander("Subcounty summary"):
        st.dataframe(
            subcounty_summary(pe_table, state.get("pe_sel_keys")),
            use_container_width=True, hide_index=True,
        )
    st.dataframe(view, use_container_width=True, hide_index=True)

    # PE multiselect — labels carry counts; keys are (subcounty, PE) tuples
    all_labels = {
        f"{r['Subcounty']} | {r['Peer Educator']} ({int(r['Total peers'])})":
            (str(r["Subcounty"]), str(r["Peer Educator"]))
        for _, r in pe_table.iterrows()
    }
    sel_labels = st.multiselect(
        "Select Peer Educators", options=list(all_labels.keys()),
        default=[k for k, v in all_labels.items() if v in (state.get("pe_sel_keys") or set())],
        key="rdqa_pe_multiselect",
    )
    state["pe_sel_keys"] = {all_labels[x] for x in sel_labels}

    b1, b2 = st.columns(2)
    if b1.button("Propose highest/lowest PEs", key="rdqa_pe_propose"):
        state["pe_sel_keys"] = proposed_pe_keys(pe_table)
        st.rerun()
    cohort_ids = selected_pe_record_ids(
        eligible, state["pe_sel_keys"], sub_col
    ) if state["pe_sel_keys"] else set()
    st.caption(
        f"Selected PEs: **{len(state['pe_sel_keys'])}** → "
        f"**{len(cohort_ids):,}** eligible peer records."
    )
    if b2.button(
        "Apply PE selection as sample", type="primary", key="rdqa_pe_apply",
        disabled=not cohort_ids,
    ):
        state["manual_ids"] = set(cohort_ids)
        state["_grid_nonce"] = state.get("_grid_nonce", 0) + 1
        state["_pe_audit"] = pe_selection_audit(pe_table, state["pe_sel_keys"])
        state["pe_sel_keys"] = state.get("pe_sel_keys") or set()
        audit.log("pe_selection_applied", population=population,
                  selected_pes=len(state["pe_sel_keys"]),
                  selected_records=len(cohort_ids), file=source_name)
        _persist_manual_draft(state, audit, source_name, population)
        st.rerun()


def _render_manual_grid_fallback(state, eligible, manual_ids, audit,
                                 source_name, population) -> None:
    """Paginated checkbox grid used only when st_aggrid is unavailable."""
    total_pages = max(1, (len(eligible) + MANUAL_PAGE_SIZE - 1) // MANUAL_PAGE_SIZE)
    page = st.number_input(
        "Page", min_value=1, max_value=total_pages,
        value=min(state.get("manual_page", 0) + 1, total_pages),
        key="rdqa_manual_page",
    ) - 1
    state["manual_page"] = page
    page_df = eligible.iloc[page * MANUAL_PAGE_SIZE:(page + 1) * MANUAL_PAGE_SIZE]
    demo = state.get("demo_cols") or demographic_columns(eligible)
    view_cols = [c for c in demo if c in page_df.columns and not str(c).startswith("_")]
    display = page_df[view_cols].copy().reset_index(drop=True)
    page_rids = page_df[RECORD_ID_COL].astype(str).tolist()
    display.insert(0, "_sel", [rid in manual_ids for rid in page_rids])
    edited = st.data_editor(
        display,
        column_config={"_sel": st.column_config.CheckboxColumn("Select", default=False)},
        disabled=[c for c in display.columns if c != "_sel"],
        hide_index=True, use_container_width=True,
        key=f"rdqa_manual_editor_{page}",
    )
    if len(edited) == len(page_rids):
        new_sel = {
            rid for rid, flag in zip(page_rids, edited["_sel"].tolist(), strict=True)
            if flag
        }
        off_page = manual_ids - set(page_rids)
        manual_ids.clear()
        manual_ids.update(off_page | new_sel)
        state["manual_ids"] = manual_ids
        _persist_manual_draft(state, audit, source_name, population)


def _build_subcounty_pivot(
    eligible: pd.DataFrame,
    sub_col: str | None,
    name_col: str | None,
    selected_pairs: set[tuple[str, str]],
) -> pd.DataFrame:
    """Build manual subcounty-PE pivot: Select | Subcounty | Peer Educator | Total peers.

    Displays all (Subcounty, Peer Educator) rows (repeating subcounties for
    every PE) so the user decides exactly which educators/subcounties to include.
    Already-sampled (Subcounty, Peer Educator) pairs are checked by default.
    """
    edu = name_col if (name_col and name_col in eligible.columns) else EDUCATOR_COL
    sc_s = (
        eligible[sub_col].fillna("(missing subcounty)").astype(str).str.strip().replace("", "(missing subcounty)")
        if sub_col and sub_col in eligible.columns
        else pd.Series("(all)", index=eligible.index)
    )
    pe_s = (
        eligible[edu].fillna("(missing peer educator)").astype(str).str.strip().replace("", "(missing peer educator)")
    )
    df = pd.DataFrame({"_sc": sc_s, "_pe": pe_s})

    grp = (
        df.groupby(["_sc", "_pe"], dropna=False)
        .size()
        .rename("Total peers")
        .reset_index()
        .sort_values(["_sc", "Total peers", "_pe"], ascending=[True, False, True])
        .reset_index(drop=True)
    )
    sel_flags = [
        (str(sc).strip().upper(), str(pe).strip().upper()) in selected_pairs
        for sc, pe in zip(grp["_sc"], grp["_pe"], strict=True)
    ]
    out_piv = pd.DataFrame({
        "Select": sel_flags,
        "Subcounty": grp["_sc"],
        "Peer Educator": grp["_pe"],
        "Total peers": grp["Total peers"].astype(int),
    })
    # Place already-sampled (checked) rows at the top so the user immediately
    # sees them and can uncheck or select additional rows.
    return out_piv.sort_values(
        ["Select", "Subcounty", "Total peers", "Peer Educator"],
        ascending=[False, True, False, True],
    ).reset_index(drop=True)


def _render_manual_selection(
    state, eligible, work, audit, source_name, population,
    *, confirm_label: str = "Confirm and lock manual sample",
) -> None:
    st.header("4. Manual sample selection")
    manual_ids: set[str] = state["manual_ids"]

    # Sizing reference
    domains = sampling_domains(population, eligible, resolve_columns(work, ["region"])["region"])
    total_required = 0
    for d in domains:
        dom = eligible[d["mask"]]
        sz = compute_sample_size(population, len(dom),
                                 region_group=d["region_group"])
        total_required += sz.required_n
    st.info(
        f"Required sample size for {population}: **{total_required:,}** "
        f"(eligible {len(eligible):,}). Current manual selection: **{len(manual_ids):,}**."
    )

    # Excel-like AG Grid — the full eligible register with per-column
    # filters, multi-sort, search, checkbox selection and pagination.
    # manual_ids (stable _rdqa_record_id values) stays authoritative and
    # persists across filters, sorts, pages and reruns.
    from ui import rdqa_grid as _grid
    from ui.rdqa_grid import (
        aggrid_available,
        grid_display_frame,
        preselected_rows,
        selected_ids_from_response,
    )
    AgGrid_ = _grid.AgGrid
    GridUpdateMode_ = _grid.GridUpdateMode
    DataReturnMode_ = _grid.DataReturnMode

    sub_col_name = resolve_column(work, "sub_county")
    sel_df = eligible[eligible[RECORD_ID_COL].isin(manual_ids)]
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Eligible records", f"{len(eligible):,}")
    m2.metric("Selected records", f"{len(manual_ids):,}")
    m3.metric("Selected PEs", f"{sel_df[EDUCATOR_COL].nunique():,}")
    m4.metric(
        "Subcounties covered",
        f"{sel_df[sub_col_name].nunique():,}"
        if sub_col_name and sub_col_name in sel_df.columns else "—",
    )

    # ---- PE-cluster proposal: sample whole Peer Educators (by name) ----
    # Volume-balanced random draw per subcounty; every eligible record of a
    # selected PE enters the sample. Target = approved sizing rule
    # (10% / min 384; PWID per-region; AGYW 50%).
    name_col = pe_display_name_column(work)
    if st.button("Propose PE-based sample", key="rdqa_pe_cluster_propose"):
        tbl, ids, audit_d = sample_peer_educators(
            eligible, sub_col_name, name_col, total_required,
            seed=state.get("seed"),
        )
        state["pe_cluster"] = {"table": tbl, "ids": ids, "audit": audit_d}
        audit.log("pe_cluster_proposed", population=population,
                  required_n=total_required, selected_pes=audit_d["selected_pes"],
                  selected_records=len(ids), file=source_name)
        st.rerun()

    pc = state.get("pe_cluster")
    if pc and pc.get("table") is not None:
        tbl = pc["table"].copy()
        tbl["Volume band"] = tbl["band"].map({0: "Low", 1: "Mid", 2: "High", -1: "-"})
        show = tbl[tbl["selected"]][
            ["Subcounty", "Peer Educator", "peers", "Volume band"]
        ].rename(columns={"peers": "Total records", "Peer Educator": "Peer Educator"})
        st.subheader("Proposed Peer Educator sample")
        st.caption(
            f"Required sample: **{total_required:,}** records — "
            f"selected PEs: **{int(tbl['selected'].sum())}**, "
            f"records under them: **{len(pc['ids']):,}**."
        )
        _render_rdqa_html_table(
            show, with_total=True, label_col="Subcounty", table_key="manual_pe_proposal"
        )
        if st.button("Use this PE sample", type="primary",
                     key="rdqa_pe_cluster_use"):
            manual_ids.clear()
            manual_ids.update(pc["ids"])
            state["manual_ids"] = manual_ids
            state["_pe_audit"] = pc["audit"]
            state["_grid_nonce"] = state.get("_grid_nonce", 0) + 1
            audit.log("pe_cluster_applied", population=population,
                      selected_records=len(pc["ids"]), file=source_name)
            _persist_manual_draft(state, audit, source_name, population)
            st.rerun()
        st.divider()

    # ---- Manual selection view switcher: Subcounty Pivot Table vs Full Dataset Grid ----
    manual_view = st.radio(
        "Manual selection view",
        options=["Subcounty Pivot Table", "Full Dataset (Excel-like Grid)"],
        horizontal=True,
        key="rdqa_manual_view",
    )

    if manual_view == "Subcounty Pivot Table":
        edu_col_eff = name_col if (name_col and name_col in eligible.columns) else EDUCATOR_COL
        if not sel_df.empty:
            sc_vals = (
                sel_df[sub_col_name].fillna("(missing subcounty)").astype(str).str.strip().replace("", "(missing subcounty)")
                if sub_col_name and sub_col_name in sel_df.columns
                else pd.Series("(all)", index=sel_df.index)
            )
            pe_vals = (
                sel_df[edu_col_eff].fillna("(missing peer educator)").astype(str).str.strip().replace("", "(missing peer educator)")
            )
            cur_pairs = {
                (s.upper(), p.upper()) for s, p in zip(sc_vals, pe_vals, strict=True)
            }
        else:
            cur_pairs = set()

        pivot_df = _build_subcounty_pivot(
            eligible, sub_col_name, name_col, cur_pairs
        )
        applied_banner = state.pop("_manual_applied_banner", None)
        if applied_banner:
            st.success(applied_banner, icon="✅")

        is_applied = bool(state.get("_manual_applied", False))
        exp_label = (
            "Select Subcounties & Peer Educators (Selection Applied — click to edit)"
            if is_applied
            else "Select Subcounties & Peer Educators"
        )
        with st.expander(exp_label, expanded=not is_applied):
            st.caption(
                "All Subcounty × Peer Educator rows are listed below (already-sampled "
                "educators are checked by default). Check or uncheck rows, then click "
                "**Apply selection**."
            )
            if aggrid_available():
                pal = _rdqa_table_palette()
                piv_display = pivot_df[["Subcounty", "Peer Educator", "Total peers"]].copy()
                # AG Grid v32 initialState.rowSelection matches string node IDs ("0", "1", ...).
                pre_idx = [str(i) for i, f in enumerate(pivot_df["Select"].tolist()) if f]
                gb_piv = _grid.GridOptionsBuilder.from_dataframe(piv_display)
                gb_piv.configure_selection(
                    selection_mode="multiple",
                    use_checkbox=True,
                    header_checkbox=True,
                    header_checkbox_filtered_only=True,
                    pre_selected_rows=pre_idx,
                )
                piv_opts = gb_piv.build()
                for cdef in piv_opts.get("columnDefs", []):
                    cdef["sortable"] = True
                    cdef["floatingFilter"] = True
                    cdef["filter"] = (
                        "agNumberColumnFilter"
                        if cdef.get("field") == "Total peers"
                        else "agTextColumnFilter"
                    )
                piv_opts.setdefault("defaultColDef", {}).update({
                    "resizable": True, "flex": 1, "minWidth": 120,
                })
                piv_resp = AgGrid_(
                    piv_display,
                    gridOptions=piv_opts,
                    height=440,
                    update_mode=GridUpdateMode_.SELECTION_CHANGED,
                    data_return_mode=DataReturnMode_.FILTERED_AND_SORTED,
                    key=f"rdqa_subcounty_pivot_grid_{state.get('_grid_nonce', 0)}",
                    show_search=True,
                    show_download_button=False,
                    custom_css={
                        ".ag-header-cell-text": {
                            "color": f"{pal['hdr_fg']} !important",
                            "font-weight": "700 !important",
                            "font-size": "16px !important",
                        },
                        ".ag-header": {
                            "background-color": f"{pal['hdr_bg']} !important",
                            "border-bottom": f"2px solid {pal['hdr_border']} !important",
                        },
                        ".ag-cell": {
                            "font-size": "15px !important",
                        },
                    },
                )
                sel_payload = getattr(piv_resp, "selected_rows", None)
                if isinstance(sel_payload, pd.DataFrame):
                    checked_rows = sel_payload
                    state["_pivot_live_rows"] = sel_payload[["Subcounty", "Peer Educator", "Total peers"]].copy() if not sel_payload.empty else piv_display.iloc[0:0]
                elif isinstance(sel_payload, list):
                    checked_rows = pd.DataFrame(sel_payload) if sel_payload else piv_display.iloc[0:0]
                    state["_pivot_live_rows"] = checked_rows[["Subcounty", "Peer Educator", "Total peers"]].copy() if not checked_rows.empty else piv_display.iloc[0:0]
                elif "_pivot_live_rows" in state:
                    checked_rows = state["_pivot_live_rows"]
                else:
                    checked_rows = pivot_df[pivot_df["Select"] == True][  # noqa: E712
                        ["Subcounty", "Peer Educator", "Total peers"]
                    ]
                total_piv_rows = len(piv_display)
            else:
                edited_piv = st.data_editor(
                    pivot_df,
                    column_config={
                        "Select": st.column_config.CheckboxColumn("Select", default=False),
                    },
                    disabled=["Subcounty", "Peer Educator", "Total peers"],
                    hide_index=True,
                    use_container_width=True,
                    key="rdqa_subcounty_pivot_editor",
                )
                checked_rows = edited_piv[edited_piv["Select"] == True]  # noqa: E712
                total_piv_rows = len(edited_piv)
            st.caption(
                f"Checked rows: **{len(checked_rows):,} / {total_piv_rows:,}** — "
                f"Subcounties: **{int(checked_rows['Subcounty'].nunique()) if not checked_rows.empty else 0:,}**, "
                f"Peer Educators: **{int(checked_rows['Peer Educator'].nunique()) if not checked_rows.empty else 0:,}**, "
                f"Total peers: **{int(pd.to_numeric(checked_rows['Total peers'], errors='coerce').fillna(0).sum()) if not checked_rows.empty else 0:,}**."
            )
            if st.button("Apply selection", type="primary",
                         key="rdqa_apply_subcounty_pivot"):
                checked_pairs = {
                    (str(sc).strip().upper(), str(pe).strip().upper())
                    for sc, pe in zip(
                        checked_rows["Subcounty"], checked_rows["Peer Educator"], strict=True
                    )
                }
                if sub_col_name and sub_col_name in eligible.columns:
                    sc_series = (
                        eligible[sub_col_name].fillna("(missing subcounty)")
                        .astype(str).str.strip().replace("", "(missing subcounty)").str.upper()
                    )
                else:
                    sc_series = pd.Series("(ALL)", index=eligible.index)
                pe_series = (
                    eligible[edu_col_eff].fillna("(missing peer educator)")
                    .astype(str).str.strip().replace("", "(missing peer educator)").str.upper()
                )
                mask = [
                    (s, p) in checked_pairs
                    for s, p in zip(sc_series, pe_series, strict=True)
                ]
                new_ids = set(eligible.loc[mask, RECORD_ID_COL].astype(str).tolist())
                manual_ids.clear()
                manual_ids.update(new_ids)
                state["manual_ids"] = manual_ids
                state["_manual_applied"] = True
                state.pop("_pivot_live_rows", None)
                state["_manual_applied_banner"] = (
                    f"Applied manual selection: **{len(checked_pairs):,}** Peer Educator(s) "
                    f"across **{int(checked_rows['Subcounty'].nunique()) if not checked_rows.empty else 0:,}** subcounty(ies) "
                    f"(**{len(manual_ids):,}** eligible clients). Review the updated summary below and click **Confirm & Lock**."
                )
                state["_grid_nonce"] = state.get("_grid_nonce", 0) + 1
                audit.log("manual_subcounty_pivot_applied", population=population,
                          selected_pairs=len(checked_pairs), selected_records=len(manual_ids),
                          file=source_name)
                _persist_manual_draft(state, audit, source_name, population)
                st.rerun()
    else:
        grid_df = grid_display_frame(eligible)
        if aggrid_available():
            grid_options = _grid.build_grid_options(
                grid_df, preselected=preselected_rows(manual_ids)
            )
            pal = _rdqa_table_palette()
            response = AgGrid_(
                grid_df,
                gridOptions=grid_options,
                height=560,
                update_mode=GridUpdateMode_.SELECTION_CHANGED,
                data_return_mode=DataReturnMode_.FILTERED_AND_SORTED,
                key=f"rdqa_eligible_grid_{state.get('_grid_nonce', 0)}",
                show_search=True,
                show_download_button=False,
                custom_css={
                    ".ag-header-cell-text": {
                        "color": f"{pal['hdr_fg']} !important",
                        "font-weight": "700 !important",
                        "font-size": "16px !important",
                    },
                    ".ag-header": {
                        "background-color": f"{pal['hdr_bg']} !important",
                        "border-bottom": f"2px solid {pal['hdr_border']} !important",
                    },
                    ".ag-cell": {
                        "font-size": "15px !important",
                    },
                },
            )
            new_ids = selected_ids_from_response(response)
            if new_ids is not None and new_ids != manual_ids:
                manual_ids.clear()
                manual_ids.update(new_ids)
                state["manual_ids"] = manual_ids
                prev_count = state.get("_manual_last_count")
                if prev_count is not None and prev_count != len(manual_ids):
                    audit.log("manual_selection_changed", population=population,
                              selected=len(manual_ids),
                              delta=len(manual_ids) - prev_count, file=source_name)
                state["_manual_last_count"] = len(manual_ids)
                _persist_manual_draft(state, audit, source_name, population)
        else:
            st.warning(
                "AG Grid component unavailable — falling back to paginated view. "
                "Install `streamlit-aggrid` for the full spreadsheet experience."
            )
            _render_manual_grid_fallback(state, eligible, manual_ids, audit,
                                         source_name, population)

    if st.button("Clear all selections", key="rdqa_clear_sel"):
        manual_ids.clear()
        state["manual_ids"] = manual_ids
        state["_manual_applied"] = False
        state.pop("_pivot_live_rows", None)
        state.pop("_manual_applied_banner", None)
        state["_grid_nonce"] = state.get("_grid_nonce", 0) + 1
        audit.log("manual_selection_cleared", population=population,
                  file=source_name)
        _persist_manual_draft(state, audit, source_name, population)
        st.rerun()

    # Per-educator selection counts (use Peer Educator display names, not codes).
    # Displayed directly once Apply selection is clicked (or expanded when selected).
    if not sel_df.empty:
        edu_display_col = (
            name_col if (name_col and name_col in sel_df.columns) else EDUCATOR_COL
        )
        counts = (
            sel_df[edu_display_col]
            .fillna("(missing peer educator)")
            .astype(str)
            .str.strip()
            .value_counts()
            .rename("Selected")
            .reset_index()
        )
        counts.columns = ["Peer Educator", "Selected"]
        if state.get("_manual_applied"):
            st.subheader("Selected count per peer educator")
            _render_rdqa_html_table(
                counts, with_total=True, label_col="Peer Educator", table_key="manual_pe_counts"
            )
        else:
            with st.expander("Selected count per peer educator", expanded=False):
                _render_rdqa_html_table(
                    counts, with_total=True, label_col="Peer Educator", table_key="manual_pe_counts"
                )

    deviation = ""
    if manual_ids and len(manual_ids) != total_required:
        deviation = (
            f"Manual selection ({len(manual_ids):,}) deviates from "
            f"required {total_required:,}."
        )
        st.warning(
            deviation + " You may still confirm; the deviation is recorded "
            "in the audit trail."
        )

    if st.button(confirm_label, type="primary", key="rdqa_manual_confirm",
                 disabled=not manual_ids):
        # Build sizing results for reference
        sizing_results = []
        for d in domains:
            dom = eligible[d["mask"]]
            sz = compute_sample_size(population, len(dom), region_group=d["region_group"])
            sizing_results.append({"group": d["group"], "region_group": d["region_group"],
                                   "eligible": sz.eligible_count, "required_n": sz.required_n,
                                   "rule_kind": sz.rule_kind, "rule_text": sz.rule_text})
        sample_df, version = build_manual_version(
            sorted(manual_ids), eligible, population, seed=state["seed"],
            sizing_results=sizing_results, prep_report=state["prep_report"],
            applied=state["applied"], source_file_name=source_name,
            notes=[deviation] if deviation else [],
        )
        if state["locked"] is not None:
            audit.log("sample_superseded", population=population,
                      superseded=state["locked"].version_id, file=source_name)
        locked = confirm_version(version, state["versions"])
        state["versions"].append(locked)
        state["locked"] = locked
        state["sample_df"] = sample_df
        state["version_frames"][locked.version_id] = sample_df
        state["mode"] = "auto"
        audit.log("manual_sample_confirmed", outcome="success", version=locked.version_id, population=population,
                  actual=locked.actual_n, required=locked.required_n, file=source_name)
        _persist_snapshot(state, audit, source_name)
        _clear_manual_draft(state, audit, source_name, population)
        st.success(f"Manual sample {locked.version_id} locked ({locked.actual_n:,} records).")
        st.rerun()


def _build_educator_detail(state, locked) -> list[dict[str, Any]]:
    """Per-(group, educator) eligible/selected counts for the export summary."""
    if state.get("population") != locked.population or not locked.allocation:
        return []
    eligible = state.get("eligible")
    if eligible is None or eligible.empty:
        return []
    domains = state.get("domains") or []
    selected_counts = (
        state["sample_df"][EDUCATOR_COL].value_counts().to_dict()
        if state.get("sample_df") is not None and EDUCATOR_COL in state["sample_df"].columns
        else {}
    )
    # Manual-locked samples keep membership only in selected_ids.
    if not selected_counts and locked.selected_ids:
        sel = eligible[eligible[RECORD_ID_COL].isin(locked.selected_ids)]
        selected_counts = sel[EDUCATOR_COL].value_counts().to_dict()
    detail: list[dict[str, Any]] = []
    for group, allocs in locked.allocation.items():
        mask = None
        for d in domains:
            if d["group"] == group:
                mask = d["mask"]
                break
        dom = eligible[mask] if mask is not None else eligible.iloc[0:0]
        edu_counts = dom[EDUCATOR_COL].value_counts().to_dict() if not dom.empty else {}
        for educator in allocs:
            detail.append({
                "group": group,
                "educator": educator,
                "eligible": int(edu_counts.get(educator, 0)),
                "selected": int(selected_counts.get(educator, 0)),
            })
    return detail


def _render_pe_sample_summary(state, locked) -> None:
    """Post-approval PE summary: Subcounty | Peer Educator | Sampled Peers."""
    sample_df = state.get("sample_df")
    work = state.get("work")
    if sample_df is None or work is None or sample_df.empty:
        return
    t = _pe_summary_from_sample(sample_df, work)
    st.subheader("Sampled Peer Educators")
    st.caption(
        f"{int(len(t))} peer educators across "
        f"{int(t['Subcounty'].nunique())} subcounties — "
        "every eligible record of each selected educator is in the sample."
    )
    _render_rdqa_html_table(
        t, with_total=True, label_col="Subcounty", table_key="locked_pe"
    )


def _render_locked_and_indicators(state, analyzed, audit, source_name) -> None:
    locked = state["locked"]
    is_agyw = locked.population.strip().upper() == "AGYW"
    ind_heading = "5. Locked sample & semestral indicators" if is_agyw else "5. Locked sample & quarterly indicators"
    st.header(ind_heading)
    st.success(
        f"**{locked.version_id}** locked — {locked.actual_n:,} records "
        f"({locked.method} method, confirmed {locked.confirmed_at})."
    )

    _render_pe_sample_summary(state, locked)

    # Full sampled dataset — original columns only (never expose _ helpers).
    sample_df = state.get("sample_df")
    if sample_df is not None and not sample_df.empty:
        orig_cols = [c for c in sample_df.columns if not str(c).startswith("_")]
        with st.expander(
            f"Sampled dataset — {len(sample_df):,} records "
            "(original columns)", expanded=False
        ):
            _render_rdqa_html_table(
                sample_df[orig_cols].head(200),
                with_total=False,
                table_key="locked_dataset_preview",
            )
            st.caption(
                f"Showing up to 200 of {len(sample_df):,} sampled records "
                "(use Export below to download the complete sampled dataset)."
            )
    st.divider()

    # Sampled indicator selection — excludes 100% full-dataset indicators
    # (PrEP, Tested Positive, Linked to Treatment, PEs Engaged & Reporting).
    indicators = sampled_indicators(locked.population)
    sel_ind = st.multiselect("Sampled indicators", options=indicators, default=indicators,
                             key="rdqa_indicators")
    pop_periods = available_periods(locked.population)
    if is_agyw:
        sel_q = ["SEM"]
        st.caption("Reporting period: **Semestral (SEM)** — calculated via the AYP indicator engine.")
    else:
        sel_q = st.multiselect("Quarters", options=pop_periods,
                               default=pop_periods, key="rdqa_quarters")

    if st.button("Calculate indicator results", type="primary", key="rdqa_calc"):
        if not verify_sample_integrity(locked):
            audit.log("integrity_verification_failed", outcome="failure", version=locked.version_id,
                      file=source_name)
            st.error(
                f"Sample {locked.version_id} failed integrity verification "
                "(membership hash mismatch). Calculation refused — regenerate "
                "or re-confirm the sample."
            )
            return
        audit.log("indicator_calculation_initiated", version=locked.version_id,
                  indicators=sel_ind, quarters=sel_q, file=source_name)
        resolved = resolve_columns(state["work"], ["record_id", "region"])
        pe_name_col = pe_display_name_column(state["work"])
        try:
            rows, warnings = compute_indicator_results(
                analyzed_df=state["work"],
                population_frame=state["eligible"],
                sample_ids=set(locked.selected_ids),
                population=locked.population,
                uic_col=resolved["record_id"],
                region_col=resolved["region"],
                indicators=sel_ind,
                periods=tuple(sel_q) if sel_q else tuple(pop_periods),
                educator_col=pe_name_col,
            )
        except Exception as exc:
            audit.log("indicator_calculation_failed", outcome="failure", version=locked.version_id,
                      error=type(exc).__name__, file=source_name)
            st.error(f"Indicator calculation failed: {exc}")
            raise
        state["indicator_rows"] = rows
        state["indicator_warnings"] = warnings
        full_totals, full_df = compute_full_dataset_indicators(
            state["work"],
            locked.population,
            uic_col=resolved["record_id"],
            periods=tuple(sel_q) if sel_q else tuple(pop_periods),
        )
        state["full_indicators"] = full_totals
        state["full_indicators_df"] = full_df
        state["calc_meta"] = {
            "version_id": locked.version_id,
            "population": locked.population,
            "frame_hash": locked.frame_hash,
            "config_hash": locked.config_hash,
            "sample_hash": locked.sample_hash,
            "indicators": list(sel_ind),
            "periods": list(sel_q) if sel_q else ["Q1", "Q2"],
            "computed_at": datetime.now(UTC).isoformat(),
            "calculation": "analytics flag columns via rdqa.indicators (unique-UIC grain)",
        }
        audit.log("indicator_calculation_completed", outcome="success", version=locked.version_id,
                  rows=len(rows), warnings=len(warnings), file=source_name)
        _persist_snapshot(state, audit, source_name)

    for w in state["indicator_warnings"]:
        st.warning(w)

    if state["indicator_rows"]:
        df = results_to_frame(state["indicator_rows"])
        # Pivot: Peer Educator (name) rows x (Quarter, Indicator) — reported
        # reach per educator with TOTAL margins.
        try:
            piv_src = df[df["Peer Educator"] != "(all)"].copy()
            if not piv_src.empty:
                piv_src["_reach"] = pd.to_numeric(
                    piv_src["Reported"], errors="coerce"
                ).fillna(0)
                piv = piv_src.pivot_table(
                    index="Peer Educator",
                    columns=["Indicator", "Quarter"],
                    values="_reach",
                    aggfunc="sum",
                    margins=False,
                ).fillna(0).astype(int)
                piv_flat = piv.copy()
                piv_flat.columns = [
                    str(ind) if (isinstance(col, tuple) and str(q).upper() == "SEM")
                    else (f"{ind} — {q}" if isinstance(col, tuple) else str(col))
                    for col in piv.columns
                    for ind, q in ([col] if isinstance(col, tuple) else [(col, "")])
                ]
                piv_flat = piv_flat.reset_index()
                st.subheader("Reported reach — per educator")
                st.caption(
                    "Reported counts of peers reached for each service, "
                    "grouped by indicator and reporting period."
                )
                show_pe_rows = st.toggle(
                    f"Show Peer Educator breakdown ({len(piv_flat):,} educators)",
                    value=False,
                    key="rdqa_show_pe_breakdown",
                )
                if show_pe_rows:
                    _render_rdqa_html_table(
                        piv_flat, with_total=True, label_col="Peer Educator", table_key="ind_pivot"
                    )
                else:
                    # Collapsed view: headers + TOTAL row only (exact same alignment)
                    tot_only: dict[str, Any] = {"Peer Educator": "TOTAL"}
                    for c in piv_flat.columns:
                        if c != "Peer Educator":
                            tot_only[c] = int(piv_flat[c].sum())
                    _render_rdqa_html_table(
                        pd.DataFrame([tot_only]),
                        with_total=False,
                        label_col="Peer Educator",
                        table_key="ind_pivot",
                    )
        except Exception:
            pass

    if state.get("full_indicators_df") is not None and not state["full_indicators_df"].empty:
        st.subheader("100% Full-Dataset Indicators")
        st.caption(
            "Calculated from the entire uploaded register (100% verification — "
            "PrEP, Tested HIV Positive, Positive Linked to Treatment, and unique Peer Educators engaged & reporting)."
        )
        _render_rdqa_html_table(
            state["full_indicators_df"],
            with_total=False,
            table_key="full_dataset_ind",
        )

    # ---------- Export ----------
    st.header("6. Export")
    if state["locked"] is not None:
        out_dir = Path("runtime/temporary")
        out_dir.mkdir(parents=True, exist_ok=True)
        out_path = out_dir / f"rdqa_{locked.version_id}_{locked.population}.xlsx"
        export_sig = (
            locked.version_id, len(state["indicator_rows"]),
            ",".join(sorted(sel_ind)), ",".join(sorted(sel_q)),
            (state.get("calc_meta") or {}).get("computed_at") or "",
        )
        needs_build = state.get("rdqa_export_sig") != export_sig
        if st.button("Generate RDQA Excel export", key="rdqa_export") or needs_build:
            # §5.4 consistency: sample integrity + calc/version agreement.
            if not verify_sample_integrity(locked):
                audit.log("integrity_verification_failed", outcome="failure", version=locked.version_id,
                          file=source_name, context="export")
                st.error(
                    f"Sample {locked.version_id} failed integrity verification; "
                    "export refused."
                )
                return
            calc_meta = state.get("calc_meta") or {}
            if calc_meta and calc_meta.get("version_id") not in (None, locked.version_id):
                audit.log("calc_version_mismatch", outcome="warning", version=locked.version_id,
                          calc_version=calc_meta.get("version_id"), file=source_name)
                st.warning(
                    "Indicator results on screen belong to a different sample "
                    "version; they will not be included in this export."
                )
                state["indicator_rows"] = []
            display_cols = state["demo_cols"] or None
            meta = {
                "Sample Version": locked.version_id,
                "Generated At": locked.created_at,
                "Confirmed At": locked.confirmed_at or "",
                "Algorithm": locked.algorithm_version,
                "Sample Hash": locked.sample_hash,
                "Calculation Version": (state.get("calc_meta") or {}).get("version_id") or "",
                "Computed At": (state.get("calc_meta") or {}).get("computed_at") or "",
                "Seed": locked.seed,
                "Method": locked.method,
                "Population": locked.population,
                "Source Dataset": source_name,
                "Analyzed Records": len(state["work"]),
                "Eligible Records": locked.eligible_count,
                "Selected Records": locked.actual_n,
                "Exclusions": json.dumps(locked.exclusions, default=str),
                "Indicators": ", ".join(sel_ind),
                "Quarters": ", ".join(sel_q),
                "Period Config": "config/reporting/periods.yaml (Q1=Jul-Sep, Q2=Oct-Dec)",
                "Calculation": "analytics.engine.run_analytics flag columns; unique-UIC grain",
            }
            sample_for_export = (
                state["sample_df"]
                if state["sample_df"] is not None
                else state["eligible"][state["eligible"][RECORD_ID_COL].isin(locked.selected_ids)]
            )
            educator_detail = _build_educator_detail(state, locked)
            try:
                write_rdqa_workbook(
                    out_path,
                    sample_for_export,
                    locked,
                    state["indicator_rows"],
                    state.get("last_report", {}),
                    meta,
                    display_columns=display_cols,
                    educator_detail=educator_detail,
                )
            except Exception as exc:
                audit.log("export_failed", outcome="failure", version=locked.version_id,
                          error=type(exc).__name__, file=source_name)
                st.error(f"RDQA export failed: {exc}")
                raise
            audit.log("export_generated", outcome="success", version=locked.version_id, file=source_name)
            state["rdqa_export_path"] = str(out_path)
            state["rdqa_export_sig"] = export_sig
        export_path = state.get("rdqa_export_path")
        if export_path and Path(export_path).is_file():
            render_deferred_download_button(
                label="Download RDQA workbook",
                file_path=export_path,
                file_name=Path(export_path).name,
                key="rdqa_download",
            )

        # Output A — Sampled Peer Educators per subcounty (single sheet, matches review table)
        pe_out = state.get("rdqa_pe_summary_path")
        if not (pe_out and Path(pe_out).is_file()):
            try:
                sampled_pe_df = _pe_summary_from_sample(sample_for_export, state["work"])
                tot_pe = pd.DataFrame([{
                    "Subcounty": "TOTAL",
                    "Peer Educator": "",
                    "Sampled Peers": int(sampled_pe_df["Sampled Peers"].sum()),
                }])
                pe_export_df = pd.concat([sampled_pe_df, tot_pe], ignore_index=True)
                pe_out = str(
                    out_dir / f"rdqa_sampled_pes_{locked.version_id}_{locked.population}.xlsx"
                )
                write_pe_summary_workbook(pe_out, pe_export_df, subcounty_table=None)
                state["rdqa_pe_summary_path"] = pe_out
            except Exception:
                pe_out = None
        if pe_out and Path(pe_out).is_file():
            render_deferred_download_button(
                label="Download Sampled Peer Educators (.xlsx)",
                file_path=pe_out,
                file_name=Path(pe_out).name,
                key="rdqa_pe_summary_download",
            )

        # Output B — sampled dataset with exact original uploaded Excel column headers
        ds_out = state.get("rdqa_dataset_path")
        if not (ds_out and Path(ds_out).is_file()):
            try:
                ds_out = str(
                    out_dir / f"rdqa_sampled_dataset_{locked.version_id}_{locked.population}.xlsx"
                )
                raw_reg = getattr(
                    (_rdqa_dataset().get("result") or get_active_pipeline_result()),
                    "raw_register",
                    None,
                )
                write_sampled_dataset(
                    ds_out,
                    state["work"],
                    locked.selected_ids,
                    raw_df=raw_reg,
                    uic_col=resolve_column(state["work"], "record_id"),
                    population=locked.population,
                )
                state["rdqa_dataset_path"] = ds_out
            except Exception:
                ds_out = None
        if ds_out and Path(ds_out).is_file():
            render_deferred_download_button(
                label="Download sampled dataset (original columns)",
                file_path=ds_out,
                file_name=Path(ds_out).name,
                key="rdqa_dataset_download",
            )

        # Output C — Individual Indicator Table + Filled RDQA Template + Master ZIP
        ind_out = None
        if state.get("indicator_rows"):
            try:
                ind_out = str(
                    out_dir / f"rdqa_indicators_{locked.version_id}_{locked.population}.xlsx"
                )
                write_indicator_pivot_workbook(
                    ind_out,
                    state["indicator_rows"],
                    locked.population,
                    full_dataset_df=state.get("full_indicators_df"),
                )
            except Exception:
                ind_out = None
        if ind_out and Path(ind_out).is_file():
            render_deferred_download_button(
                label="Download indicator results table (.xlsx)",
                file_path=ind_out,
                file_name=Path(ind_out).name,
                key="rdqa_ind_table_download",
            )

        if state.get("indicator_rows") and DEFAULT_RDQA_TEMPLATE.is_file():
            st.subheader("RDQA Template Export")
            st.caption(
                "Select **Region** and **RDQA Period** and enter **Implementing Partner** "
                "and **County** below to unlock the RDQA Template and Master Package downloads."
            )
            mc1, mc2 = st.columns(2)
            tpl_region = mc1.selectbox(
                "Region",
                options=list(RDQA_REGION_OPTIONS),
                index=None,
                placeholder="Select Region...",
                help="Select the applicable KRCS region.",
                key="rdqa_tpl_region",
            )
            tpl_period = mc2.selectbox(
                "RDQA Period",
                options=list(RDQA_PERIOD_OPTIONS),
                index=None,
                placeholder="Select RDQA Period...",
                help="Select the RDQA reporting period.",
                key="rdqa_tpl_period",
            )
            mc3, mc4 = st.columns(2)
            tpl_partner = mc3.text_input(
                "Implementing Partner",
                placeholder="HWWK",
                help="Short name or acronym of the Implementing Partner (used in the exported filename, e.g. RDQA_HWWK.xlsx).",
                key="rdqa_tpl_partner",
            )
            tpl_county = mc4.text_input(
                "County",
                placeholder="Nakuru",
                help="County name (e.g. Nakuru, Kilifi, Nairobi).",
                key="rdqa_tpl_county",
            )
            hdr_meta = {
                "region": (tpl_region or "").strip(),
                "implementing_partner": tpl_partner.strip(),
                "rdqa_period": (tpl_period or "").strip(),
                "county": tpl_county.strip(),
            }
            hdr_errors = validate_rdqa_header_metadata(hdr_meta)
            hdr_complete = len(hdr_errors) == 0
            if hdr_complete:
                try:
                    tpl_fname = rdqa_template_filename(hdr_meta["implementing_partner"])
                    tpl_out = str(out_dir / tpl_fname)
                    fill_rdqa_template(
                        tpl_out,
                        {locked.population: state["indicator_rows"]},
                        module_full_indicators={
                            locked.population: state.get("full_indicators") or {}
                        },
                        header_metadata=hdr_meta,
                    )
                    render_deferred_download_button(
                        label=f"Download {tpl_fname}",
                        file_path=tpl_out,
                        file_name=tpl_fname,
                        key="rdqa_filled_template_download",
                    )
                except Exception as exc:
                    st.warning(f"Could not populate RDQA Template: {exc}")
            elif any(hdr_meta.values()):
                for err in hdr_errors:
                    st.error(err)
            else:
                st.info(
                    "Select **Region** and **RDQA Period**, and enter **Implementing Partner** "
                    "(e.g. `HWWK`) and **County** (e.g. `Nakuru`) to display the RDQA Template download button."
                )

            if hdr_complete:
                try:
                    partner_tag = Path(rdqa_template_filename(hdr_meta["implementing_partner"])).stem
                    master_zip = str(
                        out_dir / f"{partner_tag}_Master_Package_{locked.population}.zip"
                    )
                    build_master_rdqa_zip(
                        master_zip,
                        {
                            locked.population: {
                                "indicator_rows": state.get("indicator_rows") or [],
                                "full_indicators": state.get("full_indicators") or {},
                                "sampled_dataset_path": ds_out,
                                "pe_summary_path": pe_out,
                                "indicator_workbook_path": ind_out,
                                "rdqa_workbook_path": export_path,
                            }
                        },
                        header_metadata=hdr_meta,
                    )
                    if Path(master_zip).is_file():
                        render_deferred_download_button(
                            label=f"Download Master RDQA Package ({Path(master_zip).name})",
                            file_path=master_zip,
                            file_name=Path(master_zip).name,
                            key="rdqa_master_zip_download",
                        )
                except Exception as exc:
                    st.warning(f"Could not build Master RDQA ZIP: {exc}")


# ---------------------------------------------------------------------------
# Page entrypoint
# ---------------------------------------------------------------------------
from ui.theme import inject_theme  # noqa: E402

inject_theme()
# Independent workflow — no workflow-stage gate. Typology + own upload are
# handled inside render_rdqa_page; falls back to an active pipeline result.
render_rdqa_page()
