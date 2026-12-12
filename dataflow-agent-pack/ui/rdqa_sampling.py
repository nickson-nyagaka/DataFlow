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
import json
import random
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

from rdqa.audit import RdqaAuditLogger
from rdqa.export import (
    write_pe_summary_workbook,
    write_rdqa_workbook,
    write_sampled_dataset,
)
from rdqa.fields import demographic_columns, resolve_column, resolve_columns
from rdqa.indicators import (
    INDICATOR_REGISTRY,
    available_indicators,
    compute_indicator_results,
    results_to_frame,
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
    generate_sample_from_work,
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
# AGYW is shown but blocked (unresolved master-sample sizing); TCS, HRG and
# Commodities are intentionally not offered.
TYPOLOGY_GROUPS = {
    "Key Populations": ["FSW", "MSM", "PWID", "TG"],
    "Vulnerable Populations": ["FFX", "TRUCKERS"],
}
BLOCKED_TYPELOGIES = ["AGYW"]
UPLOAD_ACCEPT = [".xlsx", ".xls", ".xlsb", ".csv"]
# RDQA typology -> pipeline population config (VP register covers FFX+Truckers)
PIPELINE_POPULATION = {
    "FSW": "FSW", "MSM": "MSM", "PWID": "PWID", "TG": "TG",
    "FFX": "VP", "TRUCKERS": "VP",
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
        st.subheader("Other supported programme")
        for opt in BLOCKED_TYPELOGIES:
            st.button(f"{opt} — unavailable", key=f"rdqa_typ_{opt}", disabled=True,
                      help="AGYW sampling is blocked pending an approved "
                           "master-sample sizing methodology.")
        st.caption("TCS, HRG and Commodities are not supported RDQA sampling "
                   "typologies in this release.")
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

    uploaded = st.file_uploader(
        "Programme register file",
        type=UPLOAD_ACCEPT,
        key="rdqa_dataset_upload",
    )
    if uploaded is None:
        return

    file_bytes = uploaded.getvalue()
    if st.button("Validate & process dataset", type="primary",
                 key="rdqa_process_dataset"):
        from core.exceptions import ProcessingStageError
        from core.runner import run_full_pipeline

        progress = st.progress(0.0, text="Starting dataset processing...")
        status = st.empty()

        def _overall_cb(pct: float, msg: str) -> None:
            progress.progress(min(max(pct, 0.0), 1.0), text=msg)
            status.caption(msg)

        try:
            with st.spinner("Running ingestion, cleaning, DQA and analytics..."):
                result = run_full_pipeline(
                    file_bytes=file_bytes,
                    file_name=uploaded.name,
                    population=PIPELINE_POPULATION[typology],
                    period_mode="SEM",
                    mask_identifiers=False,
                    overall_callback=_overall_cb,
                )
        except ProcessingStageError as exc:
            progress.empty()
            st.error(
                f"**Dataset validation failed:** {exc.message}\n\n"
                f"{exc.remediation or 'Check the workbook structure and try again.'}",
                icon="❌",
            )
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

    # Validation summary once a result exists is rendered by the main flow;
    # show interim dataset facts here after processing completes on rerun.
    result = ds.get("result")
    if result is not None:
        analyzed = result.cleaned_register
        st.success("Dataset processed successfully.")
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Analyzed records", f"{len(analyzed):,}" if analyzed is not None else "0")
        m2.metric("Total cohort", f"{result.total_cohort:,}")
        m3.metric("DQA exceptions", f"{result.total_dqa_exceptions:,}")
        m4.metric("Critical DQA", f"{result.critical_dqa_count:,}")
        st.info("Continue below to review eligible records, exclusions and "
                "duplicate handling, then generate the RDQA sample.")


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
    elif pop in SUPPORTED_KP:
        opts.append(pop)
    else:
        opts.extend(["FSW", "MSM", "PWID", "TG", "FFX", "TRUCKERS"])
    # AGYW intentionally absent — unresolved master-sample sizing.
    if work is not None:
        resolved = resolve_columns(work, ["population_type"])
        if resolved["population_type"] is None and pop == "VP":
            st.warning(
                "No population-type column (e.g. 'Key/Vulnerable population Type') "
                "was found; FFX/Truckers cannot be separated."
            )
    return opts


def render_rdqa_page() -> None:
    st.title("RDQA Sampling & Indicator Verification")
    st.caption(
        "Stratified sampling by Peer Educator, manual sample review, locked "
        "sample versions, and quarterly indicator verification using existing "
        "DataFlow calculations."
    )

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

    # ---------- Session/dataset recovery ----------
    # If this dataset has a persisted snapshot (e.g. after app restart) and the
    # current session has no RDQA state yet, offer recovery of confirmed
    # samples. Integrity-verified versions only.
    if file_hash and not state["versions"] and not state.get("_recovery_attempted"):
        state["_recovery_attempted"] = True
        snap = load_snapshot(file_hash)
        if snap and not snap.get("corrupt") and snap.get("versions"):
            ok_versions = [v for v in snap["versions"]
                           if getattr(v, "_integrity_ok", False)
                           or verify_sample_integrity(v)]
            bad_versions = [v for v in snap["versions"]
                            if v not in ok_versions]
            if bad_versions:
                audit.log("integrity_verification_failed", outcome="failure", file=source_name,
                          versions=[v.version_id for v in bad_versions])
                st.error(
                    "A persisted RDQA sample failed integrity verification and "
                    "was NOT restored. Regenerate the sample."
                )
            elif ok_versions:
                latest = ok_versions[-1]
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
                audit.log("sample_recovered", outcome="success", version=latest.version_id,
                          population=latest.population, file=source_name,
                          versions=len(ok_versions))
                st.info(
                    f"**Recovered confirmed sample {latest.version_id}** "
                    f"({latest.actual_n:,} records, {latest.method} method) "
                    "from the persisted snapshot for this dataset."
                )
        elif snap and snap.get("corrupt"):
            st.warning("A persisted RDQA snapshot for this dataset is corrupt and was ignored.")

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

    # ---------- Step 1: dataset summary ----------
    st.header("1. Dataset")
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Source file", source_name or "unknown")
    c2.metric("Analyzed records", f"{len(analyzed):,}")
    c3.metric("Dataset population", result.population)
    c4.metric("Period mode", result.period_mode)
    if ds.get("typology"):
        st.caption(
            f"Independent RDQA dataset — typology `{ds['typology']}`, "
            f"file `{ds.get('file_name') or source_name}`, "
            f"hash `{(ds.get('file_hash') or file_hash)[:12]}…`"
        )
        if st.button("↺ Change typology / upload a different dataset",
                     key="rdqa_restart"):
            _reset_independent_state()
            st.rerun()

    # ---------- Step 2: population ----------
    st.header("2. Population")
    # Build working frame once per context (adds stable record IDs).
    if state["work"] is None:
        with st.spinner("Preparing RDQA frame (record IDs, educator, duplicates)..."):
            work, prep_report = prepare_frame(analyzed, "FSW")  # population arg unused for IDs
            state["work"] = work
            state["prep_report"] = prep_report
            state["demo_cols"] = demographic_columns(work)

    work: pd.DataFrame = state["work"]
    prep: dict[str, Any] = state["prep_report"]

    pop_options = _population_options(result.population, work) + ["AGYW (blocked)"]
    pop_default = 0
    if typology in pop_options:
        pop_default = pop_options.index(typology)
    pop_col = st.selectbox(
        "RDQA population",
        options=pop_options,
        index=pop_default,
        key="rdqa_pop_select",
    )
    if pop_col.startswith("AGYW"):
        st.info(
            "**AGYW sampling is not activated.** The AGYW master-sample size is an "
            "unresolved programme decision (Phase 0 decision register D7). No "
            "sampling rule has been applied."
        )
        return
    population = pop_col.strip().upper()
    if population != state["population"]:
        state["population"] = population
        state.update({"eligible": None, "sample_df": None, "version_draft": None,
                      "locked": None, "versions": [], "manual_ids": set(),
                      "indicator_rows": [], "mode": "auto"})
        audit.log("population_selected", population=population, file=source_name)

    resolved = resolve_columns(work, ["peer_educator", "region", "population_type", "record_id"])
    st.caption(
        f"Fields — record ID: `{resolved['record_id']}`, educator: "
        f"`{resolved['peer_educator']}`, region: `{resolved['region']}`, "
        f"population type: `{resolved['population_type']}`"
    )

    # Field/exclusion summary
    ex = prep["exclusions"]
    st.markdown(
        f"**Frame report:** {len(work):,} analyzed records — "
        f"missing UIC: {ex.get('missing_uic', 0):,}, "
        f"unresolved duplicate UIC rows: {ex.get('duplicate_uic_unresolved', 0):,} "
        f"({prep.get('duplicate_uic_count', 0)} UIC groups, excluded "
        f"pending authorized resolution), "
        f"educators detected: {work[EDUCATOR_COL].nunique():,}"
    )

    # ---------- Step 3: eligible frame ----------
    if state["eligible"] is None or state.get("_eligible_pop") != population:
        with st.spinner("Computing eligible population..."):
            eligible, applied = apply_population_and_filters(work, population)
            state["eligible"] = eligible
            state["applied"] = applied
            state["_eligible_pop"] = population
            # Recovered-sample frame check: warn if the rebuilt eligible frame
            # no longer matches the snapshot's recorded frame hash.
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
            # Sizing preview per domain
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

        # Apply a persisted manual draft when its population matches. IDs are
        # validated against the rebuilt eligible frame; invalid IDs are dropped
        # (never silently kept). The draft stays unconfirmed working state.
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
    st.dataframe(state["sizing_preview"], use_container_width=True, hide_index=True)

    if eligible.empty:
        st.error("No eligible records for the selected population and filters.")
        return

    # ---------- Step 4: sampling configuration ----------
    # Sequential workflow indicator — each stage unlocks only after the
    # preceding one completes.
    if state["locked"] is not None:
        step_txt = ("Step 5 of 5 — sample approved. Review the PE summary "
                    "and dataset below, calculate indicators, then export.")
    elif state["mode"] == "manual" or state.get("manual_ids"):
        step_txt = ("Step 4 of 5 — adjust the sample (grid or PE proposal), "
                    "then confirm to lock it.")
    elif state["sample_df"] is not None:
        step_txt = ("Step 3 of 5 — review the generated sample, then "
                    "confirm to lock it.")
    else:
        step_txt = ("Step 3 of 5 — generate a stratified sample, or reject "
                    "it and select records manually.")
    st.caption(f"**{step_txt}**")
    st.header("3. Sampling")
    col_seed, col_gen, col_reject = st.columns([2, 2, 3])
    with col_seed:
        seed = st.number_input("Random seed", value=int(state["seed"]), min_value=0,
                               step=1, key="rdqa_seed")
        state["seed"] = int(seed)
    with col_gen:
        generate_clicked = st.button("Generate stratified sample", type="primary",
                                     key="rdqa_generate", use_container_width=True)
    with col_reject:
        manual_clicked = st.button("Reject generated sample and manually select records",
                                   key="rdqa_manual_btn", use_container_width=True,
                                   disabled=state["sample_df"] is None and not state["manual_ids"])

    if generate_clicked:
        audit.log("sampling_initiated", population=population, seed=state["seed"],
                  method="auto", file=source_name)
        with st.spinner("Generating stratified sample by peer educator..."):
            sample_df, version, report = generate_sample_from_work(
                work, population, seed=state["seed"],
                source_file_name=source_name, prep_report=state["prep_report"],
            )
            # Re-derive eligible under same rules for consistency
            eligible2, applied2 = apply_population_and_filters(work, population)
            state["sample_df"] = sample_df
            state["eligible"] = eligible2
            state["applied"] = applied2
            state["version_draft"] = version
            state["mode"] = "auto"
            state["manual_ids"] = set()
            state["_grid_nonce"] = state.get("_grid_nonce", 0) + 1
            state["last_report"] = report
            _clear_manual_draft(state, audit, source_name, population)
        audit.log("sample_generated", outcome="success", population=population, version=version.version_id or "DRAFT",
                  eligible=version.eligible_count, required=version.required_n,
                  actual=version.actual_n, seed=seed, file=source_name)
        st.rerun()

    if manual_clicked:
        if state["sample_df"] is not None:
            audit.log("sample_rejected", outcome="info", population=population,
                      version=(state["version_draft"].version_id or "DRAFT")
                      if state["version_draft"] else None,
                      file=source_name)
        state["mode"] = "manual"
        state["sample_df"] = None
        audit.log("manual_sampling_initiated", population=population, file=source_name)
        st.info("Manual selection mode: pick records below. The generated sample was set aside.")

    # ---------- Step 5: generated sample preview ----------
    has_draft = state["sample_df"] is not None and state["version_draft"] is not None
    if state["mode"] == "auto" and has_draft:
        _render_sample_review(state, eligible, work, audit, source_name, population)
    elif state["mode"] == "manual":
        _render_manual_selection(state, eligible, work, audit, source_name, population)

    # ---------- Step 6: locked versions & indicators ----------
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


def _render_sample_review(state, eligible, work, audit, source_name, population) -> None:
    version = state["version_draft"]
    sample_df = state["sample_df"]
    st.header("4. Generated sample review")

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Eligible", f"{version.eligible_count:,}")
    m2.metric("Required", f"{version.required_n:,}")
    m3.metric("Selected", f"{version.actual_n:,}")
    m4.metric("Educators", f"{sample_df[EDUCATOR_COL].nunique():,}")

    if version.notes:
        for n in version.notes:
            st.warning(n)
    if version.exclusions:
        st.caption("Exclusions: " + ", ".join(f"{k}={v}" for k, v in version.exclusions.items()))

    # Allocation table — eligible counts resolved per sampling domain.
    domains = state.get("domains") or []
    alloc_rows = []
    for group, allocs in version.allocation.items():
        dom_mask = None
        for d in domains:
            if d["group"] == group:
                dom_mask = d["mask"]
                break
        dom_eligible = (
            eligible[dom_mask][EDUCATOR_COL].value_counts()
            if dom_mask is not None else pd.Series(dtype=int)
        )
        for educator, n in allocs.items():
            alloc_rows.append({"Group": group, "Peer Educator": educator,
                               "Eligible": int(dom_eligible.get(educator, 0)),
                               "Allocated": n})
    if alloc_rows:
        with st.expander("Educator-level allocation"):
            st.dataframe(pd.DataFrame(alloc_rows), use_container_width=True, hide_index=True)

    # Actual records preview (first 18 demographic cols + educator + record id)
    st.subheader("Selected records")
    demo = state["demo_cols"] or []
    view_cols = [c for c in demo if c in sample_df.columns]
    if RECORD_ID_COL in sample_df.columns:
        view_cols = [RECORD_ID_COL] + view_cols
    view_cols += [c for c in [EDUCATOR_COL] if c not in view_cols]
    view = sample_df[view_cols].head(500)
    st.dataframe(view, use_container_width=True, hide_index=True)
    st.caption(f"Showing up to 500 of {len(sample_df):,} selected records.")

    if st.button("Confirm and lock sample", type="primary", key="rdqa_confirm"):
        if state["locked"] is not None:
            audit.log("sample_superseded", population=population,
                      superseded=state["locked"].version_id, file=source_name)
        locked = confirm_version(version, state["versions"])
        state["versions"].append(locked)
        state["locked"] = locked
        state["version_draft"] = None
        state["version_frames"][locked.version_id] = sample_df
        audit.log("sample_confirmed", outcome="success", version=locked.version_id, population=population,
                  actual=locked.actual_n, method=locked.method, file=source_name)
        _persist_snapshot(state, audit, source_name)
        _clear_manual_draft(state, audit, source_name, population)
        st.success(f"Sample {locked.version_id} locked ({locked.actual_n:,} records).")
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
    view_cols = [RECORD_ID_COL] + [c for c in demo if c in page_df.columns]
    view_cols += [c for c in [EDUCATOR_COL] if c not in view_cols]
    display = page_df[view_cols].copy()
    display["_sel"] = display[RECORD_ID_COL].isin(manual_ids)
    edited = st.data_editor(
        display,
        column_config={"_sel": st.column_config.CheckboxColumn("Select", default=False)},
        disabled=[c for c in display.columns if c != "_sel"],
        hide_index=True, use_container_width=True,
        key=f"rdqa_manual_editor_{page}",
    )
    if RECORD_ID_COL in edited.columns:
        new_sel = set(edited.loc[edited["_sel"] == True, RECORD_ID_COL])  # noqa: E712
        off_page = manual_ids - set(display[RECORD_ID_COL])
        manual_ids.clear()
        manual_ids.update(off_page | new_sel)
        state["manual_ids"] = manual_ids
        _persist_manual_draft(state, audit, source_name, population)


def _render_manual_selection(state, eligible, work, audit, source_name, population) -> None:
    st.header("4. Manual sample selection")
    manual_ids: set[str] = state["manual_ids"]

    # PE distribution analysis stays available as optional context —
    # it never gates or pre-selects records in the spreadsheet grid.
    with st.expander("Peer Educator summary by subcounty (optional)"):
        _render_pe_selection(state, eligible, work, audit, source_name, population)
    st.divider()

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
        total_row = pd.DataFrame([{
            "Subcounty": "TOTAL", "Peer Educator": "",
            "Total records": int(show["Total records"].sum()),
            "Volume band": "",
        }])
        st.subheader("Proposed Peer Educator sample")
        st.caption(
            f"Required sample: **{total_required:,}** records — "
            f"selected PEs: **{int(tbl['selected'].sum())}**, "
            f"records under them: **{len(pc['ids']):,}**."
        )
        st.dataframe(
            pd.concat([show, total_row], ignore_index=True),
            use_container_width=True, hide_index=True,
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

    grid_df = grid_display_frame(eligible)
    if aggrid_available():
        grid_options = _grid.build_grid_options(
            grid_df, preselected=preselected_rows(manual_ids)
        )
        response = AgGrid_(
            grid_df,
            gridOptions=grid_options,
            height=560,
            update_mode=GridUpdateMode_.SELECTION_CHANGED,
            data_return_mode=DataReturnMode_.FILTERED_AND_SORTED,
            key=f"rdqa_eligible_grid_{state.get('_grid_nonce', 0)}",
            show_search=True,
            show_download_button=False,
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
        state["_grid_nonce"] = state.get("_grid_nonce", 0) + 1
        audit.log("manual_selection_cleared", population=population,
                  file=source_name)
        _persist_manual_draft(state, audit, source_name, population)
        st.rerun()

    # Per-educator selection counts
    if not sel_df.empty:
        counts = sel_df[EDUCATOR_COL].value_counts().rename("Selected").reset_index()
        counts.columns = ["Peer Educator", "Selected"]
        with st.expander("Selected count per peer educator"):
            st.dataframe(counts, use_container_width=True, hide_index=True)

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

    if st.button("Confirm and lock manual sample", type="primary", key="rdqa_manual_confirm",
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
    """Post-approval PE summary: subcounty | PE name | records | TOTAL row."""
    sample_df = state.get("sample_df")
    work = state.get("work")
    if sample_df is None or work is None or sample_df.empty:
        return
    name_col = pe_display_name_column(work)
    sub_col = resolve_column(work, "sub_county")
    df = sample_df.copy()
    if name_col and name_col in df.columns:
        df["_pe_name"] = df[name_col].fillna("(missing)").astype(str)
    else:
        df["_pe_name"] = df.get(EDUCATOR_COL, "(unknown)")
    if sub_col and sub_col in df.columns:
        df["_sub"] = df[sub_col].fillna("(missing)").astype(str)
    else:
        df["_sub"] = "(all)"
    t = (
        df.groupby(["_sub", "_pe_name"], dropna=False)
        .size().rename("Total records").reset_index()
        .rename(columns={"_sub": "Subcounty", "_pe_name": "Peer Educator"})
        .sort_values(["Subcounty", "Total records"], ascending=[True, False])
    )
    total = pd.DataFrame([{
        "Subcounty": "TOTAL", "Peer Educator": "",
        "Total records": int(t["Total records"].sum()),
    }])
    st.subheader("Sampled Peer Educators")
    st.caption(
        f"{int(t['Peer Educator'].nunique())} peer educators across "
        f"{int((t['Subcounty'] != 'TOTAL').sum())} subcounties — "
        "every eligible record of each selected educator is in the sample."
    )
    st.dataframe(
        pd.concat([t, total], ignore_index=True),
        use_container_width=True, hide_index=True,
    )


def _render_locked_and_indicators(state, analyzed, audit, source_name) -> None:
    locked = state["locked"]
    st.header("5. Locked sample & quarterly indicators")
    st.success(
        f"**{locked.version_id}** locked — {locked.actual_n:,} records "
        f"({locked.method} method, seed {locked.seed}, confirmed {locked.confirmed_at})."
    )

    _render_pe_sample_summary(state, locked)

    # Full sampled dataset — original columns, read-only review grid.
    sample_df = state.get("sample_df")
    if sample_df is not None and not sample_df.empty:
        with st.expander(
            f"Sampled dataset — {len(sample_df):,} records "
            "(original columns)", expanded=False
        ):
            st.dataframe(sample_df, use_container_width=True, hide_index=True)
    st.divider()

    # Indicator selection — never affects the sample.
    indicators = available_indicators(locked.population)
    if "NSP" not in indicators and locked.population != "PWID":
        pass
    sel_ind = st.multiselect("Indicators", options=indicators, default=indicators,
                             key="rdqa_indicators")
    available_quarters = sorted({
        p for spec in INDICATOR_REGISTRY.values() for p in spec["flag_cols"]
    })
    sel_q = st.multiselect("Quarters", options=available_quarters,
                           default=available_quarters, key="rdqa_quarters")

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
        try:
            rows, warnings = compute_indicator_results(
                analyzed_df=state["work"],
                population_frame=state["eligible"],
                sample_ids=set(locked.selected_ids),
                population=locked.population,
                uic_col=resolved["record_id"],
                region_col=resolved["region"],
                indicators=sel_ind,
                periods=tuple(sel_q) if sel_q else ("Q1", "Q2"),
            )
        except Exception as exc:
            audit.log("indicator_calculation_failed", outcome="failure", version=locked.version_id,
                      error=type(exc).__name__, file=source_name)
            st.error(f"Indicator calculation failed: {exc}")
            raise
        state["indicator_rows"] = rows
        state["indicator_warnings"] = warnings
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
        st.dataframe(df, use_container_width=True, hide_index=True)
        grand = df[df["Peer Educator"] == "(all)"]
        if not grand.empty:
            st.caption("Rows marked Peer Educator = GRAND TOTAL are population-level "
                       "counts recomputed at full-frame grain (not sums of educator rows).")

        # Pivot: Peer Educator rows x (Quarter, Indicator) — reported reach
        # per educator (numbers reported to society / by the SR), TOTAL
        # margins. Verified counts stay in the detail table and export.
        try:
            piv_src = df[df["Peer Educator"] != "(all)"].copy()
            if not piv_src.empty:
                piv_src["_reach"] = pd.to_numeric(
                    piv_src["Reported"], errors="coerce"
                ).fillna(0)
                piv = piv_src.pivot_table(
                    index="Peer Educator",
                    columns=["Quarter", "Indicator"],
                    values="_reach",
                    aggfunc="sum",
                    margins=True,
                    margins_name="TOTAL",
                ).fillna(0).astype(int)
                st.subheader("Reported reach — per educator")
                st.caption(
                    "Reported counts of peers reached for each service, "
                    "by peer educator and quarter."
                )
                st.dataframe(
                    piv,
                    use_container_width=True,
                )
        except Exception:
            pass

    # ---------- Export ----------
    st.header("6. Export")
    if state["locked"] is not None:
        out_dir = Path("runtime/temporary")
        out_dir.mkdir(parents=True, exist_ok=True)
        out_path = out_dir / f"rdqa_{locked.version_id}_{locked.population}.xlsx"
        export_sig = (
            locked.version_id, len(state["indicator_rows"]),
            ",".join(sorted(sel_ind)), ",".join(sorted(sel_q)),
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

        # Output A — PE sampling summary (separate artifact)
        pe_out = state.get("rdqa_pe_summary_path")
        if not (pe_out and Path(pe_out).is_file()):
            try:
                pe_tbl = state.get("pe_table") or pe_distribution(
                    state["eligible"], resolve_column(state["work"], "sub_county")
                )
                sel_keys = state.get("pe_sel_keys") or proposed_pe_keys(pe_tbl)
                pe_out = str(
                    AUDIT_LOG.parent.parent
                    / f"rdqa_pe_summary_{locked.version_id}.xlsx"
                )
                write_pe_summary_workbook(
                    pe_out, pe_tbl, subcounty_summary(pe_tbl, sel_keys)
                )
                state["rdqa_pe_summary_path"] = pe_out
            except Exception:
                pe_out = None
        if pe_out and Path(pe_out).is_file():
            render_deferred_download_button(
                label="Download PE sampling summary",
                file_path=pe_out,
                file_name=Path(pe_out).name,
                key="rdqa_pe_summary_download",
            )

        # Output B — sampled dataset, original columns only
        ds_out = state.get("rdqa_dataset_path")
        if not (ds_out and Path(ds_out).is_file()):
            try:
                ds_out = str(
                    AUDIT_LOG.parent.parent
                    / f"rdqa_sampled_dataset_{locked.version_id}.xlsx"
                )
                write_sampled_dataset(
                    ds_out, state["work"], locked.selected_ids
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


# ---------------------------------------------------------------------------
# Page entrypoint
# ---------------------------------------------------------------------------
from ui.theme import inject_theme  # noqa: E402

inject_theme()
# Independent workflow — no workflow-stage gate. Typology + own upload are
# handled inside render_rdqa_page; falls back to an active pipeline result.
render_rdqa_page()
