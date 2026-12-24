"""Multi-module sequential RDQA Sampling, Indicator Verification & Master Export UI.

Reuses all existing single-module RDQA engines, styling, and review/manual
verification components without altering any sampling methodology.
"""

from __future__ import annotations

import random
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

from rdqa.audit import RdqaAuditLogger
from rdqa.export import (
    DEFAULT_RDQA_TEMPLATE,
    RDQA_PERIOD_OPTIONS,
    RDQA_REGION_OPTIONS,
    build_master_rdqa_zip,
    fill_rdqa_template,
    rdqa_template_filename,
    validate_rdqa_header_metadata,
    write_indicator_pivot_workbook,
    write_pe_summary_workbook,
    write_sampled_dataset,
)
from rdqa.fields import demographic_columns, resolve_column, resolve_columns
from rdqa.indicators import (
    available_periods,
    compute_full_dataset_indicators,
    compute_indicator_results,
    results_to_frame,
    sampled_indicators,
)
from rdqa.pe_selection import (
    pe_display_name_column,
)
from rdqa.sampling import (
    apply_population_and_filters,
    generate_pe_cluster_sample_from_work,
    prepare_frame,
)
from ui.download_helpers import render_deferred_download_button

AUDIT_LOG = Path("runtime/audit/rdqa_log.jsonl")
UPLOAD_ACCEPT = [".xlsx", ".xls", ".xlsb", ".csv"]


def _fmt_elapsed_minutes(elapsed_sec: float) -> str:
    """Format elapsed seconds as live mm:ss + decimal minutes (e.g. '01:24 (1.40 min)')."""
    secs_total = max(0.0, float(elapsed_sec))
    mins = int(secs_total // 60)
    secs = int(secs_total % 60)
    return f"{mins:02d}:{secs:02d} ({secs_total / 60.0:.2f} min)"


def _run_with_live_timer(
    fn: Any,
    *args: Any,
    prog: Any,
    pct: float,
    label: str,
    t_start: float,
    **kwargs: Any,
) -> Any:
    """Execute ``fn`` in a background thread while ticking the Streamlit progress timer in real time."""
    with ThreadPoolExecutor(max_workers=1) as pool:
        fut = pool.submit(fn, *args, **kwargs)
        while not fut.done():
            prog.progress(pct, text=f"{label} • ⏱️ {_fmt_elapsed_minutes(time.perf_counter() - t_start)}")
            wait({fut}, timeout=0.5)
        return fut.result()


def _fresh_module_state(population: str, file_hash: str) -> dict[str, Any]:
    return {
        "population": population,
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
        "context_key": f"{file_hash}|{population}",
        "demo_cols": [],
        "_file_hash": file_hash,
    }


def _remove_module_from_multi(multi: dict[str, Any], mod: str) -> bool:
    """Remove a single typology from an active multi-module workflow without losing others.

    Returns True if modules remain, or False if the last module was removed.
    """
    modules: list[str] = list(multi.get("modules") or [])
    if mod not in modules:
        return bool(modules)
    removed_idx = modules.index(mod)
    modules.remove(mod)
    multi["modules"] = modules
    multi.get("datasets", {}).pop(mod, None)
    multi.get("states", {}).pop(mod, None)
    exp_cache = multi.get("export_cache")
    if isinstance(exp_cache, dict):
        exp_cache.pop(mod, None)
        exp_cache.pop("_master", None)
    if not modules:
        return False
    cur_idx = int(multi.get("active_idx", 0))
    if removed_idx < cur_idx:
        cur_idx -= 1
    multi["active_idx"] = max(0, min(cur_idx, len(modules) - 1))
    return True


def render_multi_module_rdqa(
    *,
    ingest_fn: Any,
    pe_summary_fn: Any,
    render_html_table_fn: Any,
    render_sample_review_fn: Any,
    render_manual_selection_fn: Any,
) -> None:
    """Render the multi-module SR RDQA workflow."""
    _ingest_rdqa_upload = ingest_fn
    _pe_summary_from_sample = pe_summary_fn
    _render_rdqa_html_table = render_html_table_fn
    _render_sample_review = render_sample_review_fn
    _render_manual_selection = render_manual_selection_fn

    multi = st.session_state.get("rdqa_multi")
    if not multi:
        return

    modules: list[str] = multi["modules"]
    audit = RdqaAuditLogger(AUDIT_LOG, session_id=st.session_state.get("session_id", ""))

    st.caption(
        f"**Multi-Module SR Workflow** — Selected modules (in order): "
        f"`{' → '.join(modules)}`"
    )
    top_cols = st.columns([2] + [1] * len(modules))
    with top_cols[0]:
        if st.button("← Back to typology selection", key="rdqa_multi_back"):
            st.session_state["rdqa_multi"] = None
            st.rerun()
    for idx_m, mod in enumerate(modules):
        with top_cols[idx_m + 1]:
            if st.button(
                f"✕ {mod}",
                key=f"rdqa_multi_cancel_top_{mod}",
                help=f"Remove {mod} from this multi-module session without losing other datasets",
                use_container_width=True,
            ):
                still_has = _remove_module_from_multi(multi, mod)
                st.session_state.pop(f"rdqa_multi_up_{mod}", None)
                if not still_has:
                    st.session_state["rdqa_multi"] = None
                st.rerun()

    # =========================================================================
    # STAGE 1: Upload & Validate datasets for all selected modules
    # =========================================================================
    datasets: dict[str, dict[str, Any]] = multi["datasets"]
    states: dict[str, dict[str, Any]] = multi["states"]
    all_validated = all(mod in datasets and datasets[mod].get("result") is not None for mod in modules)

    with st.expander("1. Upload & Validate Datasets", expanded=not all_validated):
        from core.upload_limits import (
            UPLOAD_LIMIT_CAPTION,
            get_widget_max_upload_mb,
            uploaded_file_size_bytes,
            validate_total_upload_size,
            validate_upload_size,
        )

        st.caption(UPLOAD_LIMIT_CAPTION)
        uploaded_files: dict[str, Any] = {}
        oversized = False
        size_items: list[tuple[str, int]] = []
        widget_max_mb = get_widget_max_upload_mb()
        for mod in modules:
            existing = datasets.get(mod)
            status_lbl = (
                f" — ✅ Validated ({existing['file_name']}, {len(states[mod]['eligible']):,} eligible)"
                if existing and existing.get("result") is not None and mod in states
                else ""
            )
            up = st.file_uploader(
                f"{mod} register workbook{status_lbl}",
                type=UPLOAD_ACCEPT,
                key=f"rdqa_multi_up_{mod}",
                max_upload_size=widget_max_mb,
            )
            if up is not None:
                sz = uploaded_file_size_bytes(up)
                ok_sz, err_sz = validate_upload_size(up.name, sz)
                if not ok_sz:
                    st.error(err_sz, icon="🚫")
                    oversized = True
                    up = None
                else:
                    size_items.append((up.name, sz))
            uploaded_files[mod] = up

        tot_ok, tot_err = validate_total_upload_size(size_items)
        if not tot_ok:
            st.error(tot_err, icon="🚫")
            oversized = True

        ready_to_process = (not oversized) and all(
            uploaded_files[mod] is not None or (mod in datasets and datasets[mod].get("result") is not None)
            for mod in modules
        )
        if st.button(
            "Process & Validate All Datasets",
            type="primary",
            key="rdqa_multi_process_all",
            disabled=not ready_to_process,
        ):
            to_run: list[tuple[str, bytes, str]] = []
            for mod in modules:
                up = uploaded_files[mod]
                if up is not None:
                    to_run.append((mod, up.getvalue(), up.name))
                elif mod in datasets and datasets[mod].get("result") is not None:
                    continue

            def _process_one(item: tuple[str, bytes, str]) -> tuple[str, dict[str, Any], dict[str, Any]]:
                m, fbytes, fname = item
                res = _ingest_rdqa_upload(
                    file_bytes=fbytes,
                    file_name=fname,
                    typology=m,
                )
                work, prep = prepare_frame(res.cleaned_register, m)
                eligible, applied = apply_population_and_filters(work, m)
                fhash = getattr(res, "input_file_hash", "") or ""
                st_mod = _fresh_module_state(m, fhash)
                st_mod["work"] = work
                st_mod["prep_report"] = prep
                st_mod["demo_cols"] = demographic_columns(work)
                st_mod["eligible"] = eligible
                st_mod["applied"] = applied
                ds_mod = {
                    "typology": m,
                    "result": res,
                    "file_name": fname,
                    "file_hash": fhash,
                }
                return m, ds_mod, st_mod

            t_start = time.perf_counter()
            prog = st.progress(
                0.0,
                text=f"Processing {len(to_run)} dataset(s) in parallel via Calamine... • ⏱️ {_fmt_elapsed_minutes(0.0)}",
            )
            ok = True
            done_cnt = 0
            total_run = max(1, len(to_run))
            last_label = f"Processing {len(to_run)} dataset(s)..."
            with ThreadPoolExecutor(max_workers=min(4, total_run)) as pool:
                futs = {pool.submit(_process_one, item): item[0] for item in to_run}
                pending = set(futs.keys())
                while pending:
                    done_set, pending = wait(pending, timeout=0.5, return_when=FIRST_COMPLETED)
                    for fut in done_set:
                        m = futs[fut]
                        try:
                            mod_out, ds_mod, st_mod = fut.result()
                            datasets[mod_out] = ds_mod
                            states[mod_out] = st_mod
                            done_cnt += 1
                            last_label = f"Validated {mod_out} ({done_cnt}/{total_run})..."
                        except Exception as exc:
                            msg = exc.to_actionable_markdown() if hasattr(exc, "to_actionable_markdown") else str(exc)
                            st.error(f"**{m} validation failed:**\n\n{msg}", icon="❌")
                            ok = False
                    prog.progress(
                        done_cnt / total_run,
                        text=f"{last_label} • ⏱️ {_fmt_elapsed_minutes(time.perf_counter() - t_start)}",
                    )
            prog.empty()
            if ok:
                multi["samples_generated"] = False
                multi["indicators_calculated"] = False
                multi["export_cache"] = {}
                multi["active_idx"] = 0
                st.rerun()

    if not all_validated:
        st.info("Upload and validate all selected module datasets above to unlock sample generation.")
        return

    # Summary strip of all validated datasets
    st.subheader("Validated Datasets Summary")
    sum_rows = []
    for mod in modules:
        ds_m = datasets[mod]
        st_m = states[mod]
        sum_rows.append({
            "Module": mod,
            "Source file": ds_m["file_name"],
            "Eligible records": int(len(st_m["eligible"])),
            "Period mode": "Semestral" if mod == "AGYW" else "Quarterly",
            "Sample status": (
                f"Locked ({st_m['locked'].actual_n:,})"
                if st_m.get("locked") is not None
                else (
                    f"Generated ({st_m['version_draft'].actual_n:,})"
                    if st_m.get("version_draft") is not None
                    else "Pending"
                )
            ),
        })
    _render_rdqa_html_table(
        pd.DataFrame(sum_rows), with_total=False, table_key="multi_ds_summary"
    )

    # =========================================================================
    # STAGE 2: Generate Sample Sizes systematically for ALL uploaded datasets
    # =========================================================================
    if not multi.get("samples_generated"):
        st.header("2. Generate Stratified Samples")
        if st.button(
            "Generate Stratified Samples for All Modules",
            type="primary",
            key="rdqa_multi_gen_all",
            use_container_width=True,
        ):
            t_start = time.perf_counter()
            prog = st.progress(0.0, text=f"Generating PE-cluster samples... • ⏱️ {_fmt_elapsed_minutes(0.0)}")
            for idx, mod in enumerate(modules):
                st_m = states[mod]
                ds_m = datasets[mod]
                sample_df, version, report = _run_with_live_timer(
                    generate_pe_cluster_sample_from_work,
                    st_m["work"],
                    mod,
                    seed=st_m["seed"],
                    source_file_name=ds_m["file_name"],
                    prep_report=st_m["prep_report"],
                    prog=prog,
                    pct=idx / len(modules),
                    label=f"Sampling {mod} ({idx + 1}/{len(modules)})...",
                    t_start=t_start,
                )
                st_m["sample_df"] = sample_df
                st_m["version_draft"] = version
                st_m["pe_sample_table"] = report.get("pe_table")
                st_m["last_report"] = report
                st_m["mode"] = "auto"
                st_m["locked"] = None
                st_m["indicator_rows"] = []
                st_m["indicator_warnings"] = []
                audit.log(
                    "sample_generated", outcome="success", population=mod,
                    eligible=version.eligible_count, required=version.required_n,
                    actual=version.actual_n, seed=st_m["seed"], file=ds_m["file_name"],
                )
            prog.empty()
            multi["samples_generated"] = True
            multi["active_idx"] = 0
            st.rerun()
        return

    # =========================================================================
    # STAGE 3: Sequential Review, Manual Adjustment & Confirmation (FSW -> ...)
    # =========================================================================
    locked_flags = [states[m].get("locked") is not None for m in modules]
    all_locked = all(locked_flags)

    if not all_locked:
        # Advance active_idx to the first module that is not yet locked
        first_unlocked = next(i for i, is_l in enumerate(locked_flags) if not is_l)
        active_mod = modules[first_unlocked]
        st_m = states[active_mod]
        ds_m = datasets[active_mod]

        status_badges = "  ·  ".join(
            f"**{m}** {'✅ Locked' if states[m].get('locked') is not None else ('🔍 Active' if m == active_mod else '⏳ Pending')}"
            for m in modules
        )
        st.header(f"3. Review & Confirm Samples ({first_unlocked + 1} of {len(modules)}: {active_mod})")
        st.markdown(status_badges)
        st.progress(sum(locked_flags) / len(modules), text=f"{sum(locked_flags)} of {len(modules)} modules confirmed and locked")

        # Determine clear button label: proceed to next dataset OR indicator calculation
        next_mod = modules[first_unlocked + 1] if (first_unlocked + 1) < len(modules) else None
        confirm_lbl = (
            f"Confirm {active_mod} & Proceed to Next Dataset ({next_mod})"
            if next_mod
            else f"Confirm {active_mod} & Proceed to Indicator Calculation"
        )

        # Reuse exact single-module review / manual verification UI
        if st_m["mode"] == "auto" and st_m.get("version_draft") is not None:
            _render_sample_review(
                st_m, st_m["eligible"], st_m["work"], audit, ds_m["file_name"], active_mod,
                confirm_label=confirm_lbl,
            )
        elif st_m["mode"] == "manual":
            _render_manual_selection(
                st_m, st_m["eligible"], st_m["work"], audit, ds_m["file_name"], active_mod,
                confirm_label=confirm_lbl,
            )
        return

    # =========================================================================
    # STAGE 4: Calculate Indicators for ALL Locked Modules (in sampled order)
    # =========================================================================
    st.success(f"All {len(modules)} module samples are confirmed and locked (`{' → '.join(modules)}`).")
    st.header("4. Calculate Indicators for All Sampled Datasets")

    if st.button(
        "Calculate Indicators for All Modules",
        type="primary",
        key="rdqa_multi_calc_all",
        use_container_width=True,
    ):
        t_start = time.perf_counter()
        prog = st.progress(0.0, text=f"Calculating indicators... • ⏱️ {_fmt_elapsed_minutes(0.0)}")
        for idx, mod in enumerate(modules):
            st_m = states[mod]
            ds_m = datasets[mod]
            locked = st_m["locked"]
            resolved = resolve_columns(st_m["work"], ["record_id", "region"])
            pe_name_col = pe_display_name_column(st_m["work"])
            inds = sampled_indicators(mod)
            periods = tuple(available_periods(mod))

            def _calc_mod(
                _st_m: dict[str, Any] = st_m,
                _locked: Any = locked,
                _mod: str = mod,
                _resolved: dict[str, Any] = resolved,
                _inds: Any = inds,
                _periods: tuple[str, ...] = periods,
                _pe_col: Any = pe_name_col,
            ) -> tuple[Any, Any, Any, Any]:
                r, w = compute_indicator_results(
                    analyzed_df=_st_m["work"],
                    population_frame=_st_m["eligible"],
                    sample_ids=set(_locked.selected_ids),
                    population=_mod,
                    uic_col=_resolved["record_id"],
                    region_col=_resolved["region"],
                    indicators=_inds,
                    periods=_periods,
                    educator_col=_pe_col,
                )
                ft, fd = compute_full_dataset_indicators(
                    _st_m["work"],
                    _mod,
                    uic_col=_resolved["record_id"],
                    periods=_periods,
                )
                return r, w, ft, fd

            rows, warns, full_totals, full_df = _run_with_live_timer(
                _calc_mod,
                prog=prog,
                pct=idx / len(modules),
                label=f"Calculating {mod} indicators ({idx + 1}/{len(modules)})...",
                t_start=t_start,
            )
            st_m["indicator_rows"] = rows
            st_m["indicator_warnings"] = warns
            st_m["full_indicators"] = full_totals
            st_m["full_indicators_df"] = full_df
            st_m["calc_meta"] = {
                "version_id": locked.version_id,
                "population": mod,
                "indicators": inds,
                "periods": list(periods),
                "computed_at": datetime.now(UTC).isoformat(),
            }
            audit.log(
                "indicator_calculation_completed", outcome="success",
                version=locked.version_id, population=mod,
                rows=len(rows), warnings=len(warns), file=ds_m["file_name"],
            )
        prog.empty()
        multi["indicators_calculated"] = True
        multi["export_cache"] = {}
        st.rerun()

    if not multi.get("indicators_calculated"):
        st.info("Click **Calculate Indicators for All Modules** above to compute results and unlock exports.")
        return

    # =========================================================================
    # STAGE 4b: Display per-module Sample & Indicator Tables + Individual Downloads
    # =========================================================================
    out_dir = Path("runtime/temporary/rdqa_multi")
    out_dir.mkdir(parents=True, exist_ok=True)
    master_artifacts: dict[str, dict[str, Any]] = {}

    for mod in modules:
        st_m = states[mod]
        locked = st_m["locked"]
        st.divider()
        st.subheader(f"{mod} — Sample & Reported Reach")

        # 1. Sampled Peer Educators table + per-table downloads
        pe_tbl = _pe_summary_from_sample(st_m["sample_df"], st_m["work"])
        _render_rdqa_html_table(
            pe_tbl, with_total=True, label_col="Subcounty", table_key=f"multi_pe_{mod}"
        )

        # Build per-module files once and cache paths so UI toggles stay instant.
        exp_cache = multi.setdefault("export_cache", {})
        mod_cache = exp_cache.setdefault(mod, {})

        ds_path = Path(mod_cache["ds"]) if mod_cache.get("ds") and Path(mod_cache["ds"]).is_file() else (
            out_dir / f"{mod}_Sampled_Dataset_{locked.version_id}.xlsx"
        )
        if not mod_cache.get("ds") or not ds_path.is_file():
            raw_reg = getattr(datasets[mod].get("result"), "raw_register", None)
            write_sampled_dataset(
                ds_path,
                st_m["work"],
                locked.selected_ids,
                raw_df=raw_reg,
                uic_col=resolve_column(st_m["work"], "record_id"),
                population=mod,
            )
            mod_cache["ds"] = str(ds_path)

        pe_path = Path(mod_cache["pe"]) if mod_cache.get("pe") and Path(mod_cache["pe"]).is_file() else (
            out_dir / f"{mod}_Sampled_PEs_{locked.version_id}.xlsx"
        )
        if not mod_cache.get("pe") or not pe_path.is_file():
            tot_pe = pd.DataFrame([{
                "Subcounty": "TOTAL",
                "Peer Educator": "",
                "Sampled Peers": int(pe_tbl["Sampled Peers"].sum()),
            }])
            pe_export_df = pd.concat([pe_tbl, tot_pe], ignore_index=True)
            write_pe_summary_workbook(pe_path, pe_export_df, subcounty_table=None)
            mod_cache["pe"] = str(pe_path)

        ind_path = Path(mod_cache["ind"]) if mod_cache.get("ind") and Path(mod_cache["ind"]).is_file() else (
            out_dir / f"{mod}_Indicator_Results_{locked.version_id}.xlsx"
        )
        if not mod_cache.get("ind") or not ind_path.is_file():
            write_indicator_pivot_workbook(
                ind_path,
                st_m["indicator_rows"],
                mod,
                full_dataset_df=st_m.get("full_indicators_df"),
            )
            mod_cache["ind"] = str(ind_path)

        c_dl1, c_dl2 = st.columns(2)
        with c_dl1:
            render_deferred_download_button(
                label=f"Download {mod} Sampled Dataset (.xlsx)",
                file_path=str(ds_path),
                file_name=ds_path.name,
                key=f"rdqa_multi_dl_ds_{mod}",
            )
        with c_dl2:
            render_deferred_download_button(
                label=f"Download {mod} PE Summary (.xlsx)",
                file_path=str(pe_path),
                file_name=pe_path.name,
                key=f"rdqa_multi_dl_pe_{mod}",
            )

        # 2. Indicator Results table (aligned Indicator — Quarter, collapsed default) + download
        for w in st_m.get("indicator_warnings") or []:
            st.warning(f"[{mod}] {w}")
        ind_df = results_to_frame(st_m["indicator_rows"])
        piv_src = ind_df[ind_df["Peer Educator"] != "(all)"].copy()
        if not piv_src.empty:
            piv_src["_reach"] = pd.to_numeric(piv_src["Reported"], errors="coerce").fillna(0)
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
            show_pe = st.toggle(
                f"Show {mod} Peer Educator breakdown ({len(piv_flat):,} educators)",
                value=False,
                key=f"rdqa_multi_show_pe_{mod}",
            )
            if show_pe:
                _render_rdqa_html_table(
                    piv_flat, with_total=True, label_col="Peer Educator", table_key=f"multi_ind_{mod}"
                )
            else:
                tot_only: dict[str, Any] = {"Peer Educator": "TOTAL"}
                for c in piv_flat.columns:
                    if c != "Peer Educator":
                        tot_only[c] = int(piv_flat[c].sum())
                _render_rdqa_html_table(
                    pd.DataFrame([tot_only]),
                    with_total=False,
                    label_col="Peer Educator",
                    table_key=f"multi_ind_{mod}",
                )
            render_deferred_download_button(
                label=f"Download {mod} Indicator Table (.xlsx)",
                file_path=str(ind_path),
                file_name=ind_path.name,
                key=f"rdqa_multi_dl_ind_{mod}",
            )

        if st_m.get("full_indicators_df") is not None and not st_m["full_indicators_df"].empty:
            st.caption(
                f"**{mod} — 100% Full-Dataset Indicators** "
                "(PrEP, Tested Positive, Linked to Treatment, PEs Engaged & Reporting)"
            )
            _render_rdqa_html_table(
                st_m["full_indicators_df"],
                with_total=False,
                table_key=f"multi_full_ind_{mod}",
            )

        master_artifacts[mod] = {
            "indicator_rows": st_m["indicator_rows"],
            "full_indicators": st_m.get("full_indicators") or {},
            "sampled_dataset_path": ds_path,
            "pe_summary_path": pe_path,
            "indicator_workbook_path": ind_path,
        }

    # =========================================================================
    # STAGE 5: Master Export Section (Required RDQA Header Details -> Template + ZIP)
    # =========================================================================
    st.divider()
    st.header("5. Master Export")
    st.caption(
        "Select **Region** and **RDQA Period** and enter **Implementing Partner** "
        "and **County** below to unlock the filled RDQA Template and Master RDQA Package downloads."
    )
    mc1, mc2 = st.columns(2)
    m_region = mc1.selectbox(
        "Region",
        options=list(RDQA_REGION_OPTIONS),
        index=None,
        placeholder="Select Region...",
        help="Select the applicable KRCS region.",
        key="rdqa_multi_tpl_region",
    )
    m_period = mc2.selectbox(
        "RDQA Period",
        options=list(RDQA_PERIOD_OPTIONS),
        index=None,
        placeholder="Select RDQA Period...",
        help="Select the RDQA reporting period.",
        key="rdqa_multi_tpl_period",
    )
    mc3, mc4 = st.columns(2)
    m_partner = mc3.text_input(
        "Implementing Partner",
        placeholder="HWWK",
        help="Short name or acronym of the Implementing Partner (used in the exported filename, e.g. RDQA_HWWK.xlsx).",
        key="rdqa_multi_tpl_partner",
    )
    m_county = mc4.text_input(
        "County",
        placeholder="Nakuru",
        help="County name (e.g. Nakuru, Kilifi, Nairobi).",
        key="rdqa_multi_tpl_county",
    )
    hdr_meta = {
        "region": (m_region or "").strip(),
        "implementing_partner": m_partner.strip(),
        "rdqa_period": (m_period or "").strip(),
        "county": m_county.strip(),
    }
    hdr_errors = validate_rdqa_header_metadata(hdr_meta)

    if hdr_errors:
        if any(hdr_meta.values()):
            for err in hdr_errors:
                st.error(err)
        else:
            st.info(
                "Select **Region** and **RDQA Period**, and enter **Implementing Partner** "
                "(e.g. `HWWK`) and **County** (e.g. `Nakuru`) to display the download buttons."
            )
        return

    ind_map = {m: states[m]["indicator_rows"] for m in modules if states[m].get("indicator_rows")}
    full_ind_map = {m: states[m].get("full_indicators") or {} for m in modules}
    hdr_sig = "|".join([hdr_meta["region"], hdr_meta["implementing_partner"], hdr_meta["rdqa_period"], hdr_meta["county"]])
    tpl_fname = rdqa_template_filename(hdr_meta["implementing_partner"])
    partner_tag = Path(tpl_fname).stem

    c_tpl, c_zip = st.columns(2)
    exp_cache = multi.setdefault("export_cache", {})
    if DEFAULT_RDQA_TEMPLATE.is_file() and (ind_map or full_ind_map):
        filled_tpl_path = out_dir / tpl_fname
        if exp_cache.get("tpl_sig") != hdr_sig or not filled_tpl_path.is_file():
            fill_rdqa_template(
                filled_tpl_path,
                ind_map,
                module_full_indicators=full_ind_map,
                header_metadata=hdr_meta,
            )
            exp_cache["tpl"] = str(filled_tpl_path)
            exp_cache["tpl_sig"] = hdr_sig
        with c_tpl:
            render_deferred_download_button(
                label=f"Download {tpl_fname}",
                file_path=str(filled_tpl_path),
                file_name=tpl_fname,
                key="rdqa_multi_dl_template",
            )
    zip_path = out_dir / f"{partner_tag}_Master_Package_{'_'.join(modules)}.zip"
    if exp_cache.get("zip_sig") != hdr_sig or not zip_path.is_file():
        build_master_rdqa_zip(zip_path, master_artifacts, header_metadata=hdr_meta)
        exp_cache["zip"] = str(zip_path)
        exp_cache["zip_sig"] = hdr_sig
    with c_zip:
        render_deferred_download_button(
            label=f"Download Master RDQA Package ({zip_path.name})",
            file_path=str(zip_path),
            file_name=zip_path.name,
            key="rdqa_multi_dl_master_zip",
        )
