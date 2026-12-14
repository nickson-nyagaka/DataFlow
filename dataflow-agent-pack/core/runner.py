"""DATAFLOW Pipeline Execution Engine and Run Metadata Tracker.

Orchestrates all pipeline stages: Ingestion -> Cleaning -> DQA -> Analytics -> Reports.
Calculates per-stage timings, pre-computes presentation analytics for the UI (zero indicator
logic in ui/), and writes run metadata to runtime/run_metadata.json.
Supports SHA-256 caching keyed by input file hash and active config hash.
"""

from __future__ import annotations

import gc
import hashlib
import json
import os
import re
import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from analytics.demographics import compute_kpi_demographic_summary
from analytics.display_summary import compute_display_analytics
from analytics.engine import run_analytics
from analytics.kplhiv import compute_kplhiv_summary, process_kplhiv_frame
from core.cleaning import clean_kplhiv_frame, clean_register_frame
from core.config_models import load_population_config
from core.exceptions import ProcessingStageError
from core.ingestion import ingest_workbook
from core.progress_manager import ProgressManager
from core.record_validation import count_unique_client_ids
from core.validation import RULE_DEFINITIONS, DQAResults, run_dqa
from reporting.package_builder import build_export_summary, build_reporting_package

RUN_METADATA_PATH = Path("runtime/run_metadata.json")


def safe_upload_name(file_name: str) -> str:
    """Reduce an uploaded filename to a safe single path component.

    Uploaded filenames are user-controlled and may contain path separators or
    traversal sequences; only the basename is kept and unsafe characters are
    replaced so the name cannot escape the temp directory.
    """
    safe = Path(str(file_name).replace("\\", "/")).name
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", safe).replace("..", ".")
    safe = safe.strip("._")[:120]
    return safe or "upload"
_MAX_PIPELINE_CACHE_ENTRIES = max(1, int(os.environ.get("DATAFLOW_MAX_CACHE_ENTRIES", "1")))
_PIPELINE_CACHE: OrderedDict[tuple[str, str, str, str], PipelineResult] = OrderedDict()


def _store_pipeline_cache(key: tuple[str, str, str, str], result: PipelineResult) -> None:
    """Store a pipeline result in a bounded LRU cache so old cohorts don't accumulate in RAM."""
    if key in _PIPELINE_CACHE:
        _PIPELINE_CACHE.move_to_end(key)
    _PIPELINE_CACHE[key] = result
    evicted = False
    while len(_PIPELINE_CACHE) > _MAX_PIPELINE_CACHE_ENTRIES:
        _PIPELINE_CACHE.popitem(last=False)
        evicted = True
    if evicted:
        gc.collect()


@dataclass
class PipelineResult:
    """Complete result bundle produced by the pipeline runner."""

    input_file_name: str
    input_file_hash: str
    config_hash: str
    population: str
    period_mode: str
    cleaned_register: pd.DataFrame
    cleaned_kplhiv: pd.DataFrame
    dqa_results: DQAResults
    summary_df: pd.DataFrame
    kplhiv_summary_df: pd.DataFrame
    package_paths: dict[str, Path]
    display_analytics: dict[str, Any]
    stage_timings: dict[str, float]
    total_cohort: int
    active_kplhiv: int
    total_dqa_exceptions: int
    critical_dqa_count: int
    major_dqa_count: int
    minor_dqa_count: int
    duration_seconds: float
    timestamp: str
    cached: bool = False
    progress_snapshot: dict[str, Any] = field(default_factory=dict)
    processing_mode: str = "INDIVIDUAL"
    consolidation_audit: Any = None
    precomputed_analytics: dict[str, Any] | None = None


def compute_file_hash(source: bytes | Path | str) -> str:
    """Calculates SHA-256 hash of a file or byte stream."""
    sha = hashlib.sha256()
    if isinstance(source, bytes):
        sha.update(source)
    else:
        path = Path(source)
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(65536), b""):
                sha.update(chunk)
    return sha.hexdigest()


def compute_config_hash(
    population: str, period_mode: str, config_dir: str = "config/populations"
) -> str:
    """Calculates SHA-256 hash of active configuration files."""
    sha = hashlib.sha256()
    sha.update(population.encode("utf-8"))
    sha.update(period_mode.encode("utf-8"))

    pop_file = Path(config_dir) / f"{population.lower()}.yaml"
    if not pop_file.exists():
        pkg_root = Path(__file__).resolve().parent.parent
        candidate = pkg_root / config_dir / f"{population.lower()}.yaml"
        if candidate.exists():
            pop_file = candidate
    if pop_file.exists():
        sha.update(pop_file.read_bytes())

    tmpl_file = Path("config/reporting/excel_templates.yaml")
    if not tmpl_file.exists():
        pkg_root = Path(__file__).resolve().parent.parent
        candidate = pkg_root / "config/reporting/excel_templates.yaml"
        if candidate.exists():
            tmpl_file = candidate
    if tmpl_file.exists():
        sha.update(tmpl_file.read_bytes())

    return sha.hexdigest()[:16]


def get_cached_result(
    file_hash: str,
    config_hash: str,
    population: str,
    period_mode: str,
) -> PipelineResult | None:
    """Returns cached pipeline result if available, else None."""
    key = (file_hash, config_hash, population, period_mode)
    res = _PIPELINE_CACHE.get(key)
    if res:
        _PIPELINE_CACHE.move_to_end(key)
        res.cached = True
    return res


def clear_pipeline_cache() -> None:
    """Wipes the in-memory pipeline run cache."""
    _PIPELINE_CACHE.clear()
    gc.collect()


def run_full_pipeline(
    file_source: Path | str | bytes | None = None,
    file_name: str = "",
    population: str = "FSW",
    period_mode: str = "SEM",
    config_dir: str = "config/populations",
    mask_identifiers: bool = False,
    force_rerun: bool = False,
    provisional_indicators: list[str] | None = None,
    progress_callback: Callable[[dict[str, Any]], None] | None = None,
    file_bytes: bytes | None = None,
    stage_callback: Callable[[str, str, float, str, str | None], None] | None = None,
    overall_callback: Callable[[float, str], None] | None = None,
) -> PipelineResult:
    """
    Executes the complete DATAFLOW pipeline across all stages with per-stage timings.
    Pre-computes presentation analytics for the UI layer (zero logic in UI).
    Writes runtime/run_metadata.json.
    """
    if file_source is None:
        if file_bytes is not None:
            file_source = file_bytes
        else:
            raise ValueError("Either file_source or file_bytes must be provided.")

    if progress_callback is None and (stage_callback is not None or overall_callback is not None):
        def _bridged_callback(snapshot: dict[str, Any]) -> None:
            if overall_callback:
                overall_pct = snapshot.get("overall_progress", 0.0) / 100.0
                overall_callback(overall_pct, f"Overall progress: {int(overall_pct * 100)}%")
            if stage_callback:
                for s_id, s_data in snapshot.get("stages", {}).items():
                    s_status = s_data.get("status", "pending")
                    s_pct = s_data.get("progress_pct", 0.0) / 100.0
                    s_op = s_data.get("current_operation", "")
                    dur_s = s_data.get("duration_seconds", 0.0)
                    stage_callback(s_id, s_status, s_pct, s_op, dur_s)
        progress_callback = _bridged_callback

    start_total = time.perf_counter()
    stage_timings: dict[str, float] = {}
    pm = ProgressManager(callback=progress_callback)

    # 1. Compute file hash and config hash
    file_hash = compute_file_hash(file_source)
    config_hash = compute_config_hash(population, period_mode, config_dir=config_dir)

    if not force_rerun:
        cached = get_cached_result(file_hash, config_hash, population, period_mode)
        if cached is not None:
            for s_id in ["ingestion", "cleaning", "dqa", "analytics", "reporting"]:
                pm.complete_stage(s_id, "Completed (Retrieved from cache)")
            cached.progress_snapshot = pm.snapshot()
            write_run_metadata(cached)
            return cached

    # Save bytes to temporary file if bytes provided.
    # The uploaded filename is attacker-controlled: strip any directory
    # components and unsafe characters so it cannot escape temp_dir.
    temp_file: Path | None = None
    if isinstance(file_source, bytes):
        temp_dir = Path("runtime/temporary")
        temp_dir.mkdir(parents=True, exist_ok=True)
        temp_file = temp_dir / f"upload_{file_hash[:10]}_{safe_upload_name(file_name)}"
        temp_file.write_bytes(file_source)
        work_path = temp_file
    else:
        work_path = Path(file_source)

    try:
        # Stage 1: Ingestion
        pm.start_stage("ingestion", f"Ingesting {population} register and KPLHIV worksheets...")
        t0 = time.perf_counter()
        pop_config = load_population_config(population, config_dir=config_dir)
        pm.update_progress("ingestion", 30.0, f"Parsing {population} workbook worksheets via Calamine engine...")
        reg_raw, kp_raw, audit = ingest_workbook(work_path, pop_config)
        stage_timings["ingestion"] = round(time.perf_counter() - t0, 3)
        pm.complete_stage(
            "ingestion",
            f"Ingested {len(reg_raw):,} register records & {len(kp_raw):,} KPLHIV records",
            metrics={
                "register_rows": len(reg_raw),
                "kplhiv_rows": len(kp_raw),
                "duration_seconds": stage_timings["ingestion"],
            },
        )

        # Stage 2: Cleaning
        pm.start_stage("cleaning", "Applying vectorized cleaning and missing geography standardization...")
        t0 = time.perf_counter()
        pm.update_progress("cleaning", 25.0, "Standardizing dates (DD/MM/YYYY) and demographics...")
        reg_clean = clean_register_frame(reg_raw, inplace=True)
        del reg_raw
        pm.update_progress("cleaning", 65.0, "Standardizing geographic hierarchy (County, Sub-County, Ward)...", completed_op="Register cleaning completed")
        kp_clean = clean_kplhiv_frame(kp_raw, inplace=True) if not kp_raw.empty else kp_raw
        del kp_raw
        gc.collect()
        stage_timings["cleaning"] = round(time.perf_counter() - t0, 3)
        pm.complete_stage(
            "cleaning",
            f"Standardized {len(reg_clean):,} records with normalized geography",
            metrics={"cleaned_rows": len(reg_clean), "duration_seconds": stage_timings["cleaning"]},
        )

        # Stage 3: Data Quality Assurance
        rule_count = len(RULE_DEFINITIONS)
        pm.start_stage("dqa", f"Evaluating {rule_count} DQA rules across demographic and clinical fields...")
        t0 = time.perf_counter()
        pm.update_progress("dqa", 35.0, "Auditing demographic, clinical, and commodity validation rules...")
        dqa_results = run_dqa(
            reg_clean,
            kp_clean,
            population=population,
            block_on_critical=False,
        )
        stage_timings["dqa"] = round(time.perf_counter() - t0, 3)
        crit_n = dqa_results.severity_counts.get("Critical", 0)
        pm.complete_stage(
            "dqa",
            f"Evaluated {rule_count} rules. Found {dqa_results.total_exceptions:,} exceptions ({crit_n} Critical)",
            metrics={
                "rules_total": rule_count,
                "total_exceptions": dqa_results.total_exceptions,
                "critical_count": crit_n,
                "duration_seconds": stage_timings["dqa"],
            },
        )

        # Stage 4: Analytical Calculations
        pm.start_stage("analytics", f"Calculating cascade indicators and service metrics for {population}...")
        t0 = time.perf_counter()
        pm.update_progress("analytics", 25.0, "Computing HTS testing cascade, PrEP continuum, and ART suppression...")
        total_cohort = count_unique_client_ids(reg_clean, kind="register")
        analytics_dict = run_analytics(reg_clean, kp_clean, population=population, inplace=True)
        reg_analyzed = analytics_dict.get("cleaned_register", reg_clean)
        kp_analyzed = analytics_dict.get("cleaned_kplhiv", kp_clean)
        del reg_clean
        gc.collect()

        # KPLHIV processing & summary
        if not kp_clean.empty:
            kp_processed = process_kplhiv_frame(kp_clean)
            kp_summary_df = compute_kplhiv_summary(kp_processed)
            active_kplhiv = count_unique_client_ids(kp_processed, kind="kplhiv")
        else:
            kp_summary_df = pd.DataFrame()
            active_kplhiv = 0

        pm.update_progress("analytics", 65.0, "Compiling summary tables and regional performance rankings...")
        # Build standardized summary table with (MISSING) retention
        summary_df = build_export_summary(
            cleaned_register=reg_analyzed,
            cleaned_kplhiv=kp_analyzed,
            population=population,
            period_mode=period_mode,
        )
        pm.update_progress("analytics", 85.0, "Computing KPI Age x Sex cross-disaggregation matrix...")
        # Compute KPI age x sex disaggregation summary
        kpi_summary_df = compute_kpi_demographic_summary(
            reg_analyzed,
            population=population,
            period_mode=period_mode,
        )
        stage_timings["analytics"] = round(time.perf_counter() - t0, 3)
        pm.complete_stage(
            "analytics",
            f"Calculated 48 indicators across {len(summary_df):,} geographic groupings",
            metrics={"summary_rows": len(summary_df), "duration_seconds": stage_timings["analytics"]},
        )

        # Stage 5: Reporting Package Generation
        pm.start_stage("reporting", "Assembling Master Multi-Tab Excel Workbook and Modular ZIP Package...")
        t0 = time.perf_counter()
        pm.update_progress("reporting", 25.0, "Formatting summary tabs, indicators, and DQA registry...")
        package_paths = build_reporting_package(
            cleaned_register=reg_analyzed,
            cleaned_kplhiv=kp_analyzed,
            population=population,
            period_mode=period_mode,
            dqa_exceptions_df=dqa_results.exceptions_df,
            input_file_hash=file_hash,
            config_hash=config_hash,
            mask_identifiers=mask_identifiers,
            provisional_indicators=provisional_indicators,
            precomputed_summary=summary_df,
            precomputed_kpi=kpi_summary_df,
        )
        pm.update_progress("reporting", 85.0, "Packaging modular ZIP files and generating SHA-256 manifest...")
        stage_timings["reporting"] = round(time.perf_counter() - t0, 3)
        pm.complete_stage(
            "reporting",
            "Master Excel Workbook and Modular ZIP Package successfully assembled",
            metrics={"package_count": len(package_paths), "duration_seconds": stage_timings["reporting"]},
        )

        total_duration = round(time.perf_counter() - start_total, 3)

        # Pre-compute Presentation Analytics (ZERO formulas in ui/)
        crit_count = dqa_results.severity_counts.get("Critical", 0)
        major_count = dqa_results.severity_counts.get("Major", 0)
        minor_count = dqa_results.severity_counts.get("Minor", 0)

        display_analytics = compute_display_analytics(
            summary_df=summary_df,
            reg_analyzed=reg_analyzed,
            kp_analyzed=kp_analyzed,
            population=population,
            period_mode=period_mode,
            total_cohort=total_cohort,
            active_kplhiv=active_kplhiv,
            kpi_summary_df=kpi_summary_df,
            dqa_results=dqa_results,
        )

        ts = datetime.now(UTC).isoformat()
        result = PipelineResult(
            input_file_name=file_name,
            input_file_hash=file_hash,
            config_hash=config_hash,
            population=population,
            period_mode=period_mode,
            cleaned_register=reg_analyzed,
            cleaned_kplhiv=kp_clean,
            dqa_results=dqa_results,
            summary_df=summary_df,
            kplhiv_summary_df=kp_summary_df,
            package_paths=package_paths,
            display_analytics=display_analytics,
            stage_timings=stage_timings,
            total_cohort=total_cohort,
            active_kplhiv=active_kplhiv,
            total_dqa_exceptions=dqa_results.total_exceptions,
            critical_dqa_count=crit_count,
            major_dqa_count=major_count,
            minor_dqa_count=minor_count,
            duration_seconds=total_duration,
            timestamp=ts,
            cached=False,
            progress_snapshot=pm.snapshot(),
            precomputed_analytics=analytics_dict,
        )

        # Cache result (bounded LRU so old uploads are released from RAM)
        cache_key = (file_hash, config_hash, population, period_mode)
        _store_pipeline_cache(cache_key, result)

        # Write latest run metadata (JSON in runtime/, no identifiers)
        write_run_metadata(result)

        return result

    except Exception as exc:
        active_stage = "ingestion"
        stage_titles = {
            "ingestion": ("Stage 1: Workbook Ingestion", "File reading and worksheet ingestion"),
            "cleaning": ("Stage 2: Data Cleaning & Normalization", "Vectorized cleaning and date standardization"),
            "dqa": ("Stage 3: Data Quality Assessment (DQA)", "Evaluating demographic and clinical validation rules"),
            "analytics": ("Stage 4: Analytical Calculations", "Calculating cascade indicators and service metrics"),
            "reporting": ("Stage 5: Reporting Package Assembly", "Assembling Master workbook & ZIP package"),
        }
        if "ingestion" in stage_timings:
            active_stage = "cleaning"
        if "cleaning" in stage_timings:
            active_stage = "dqa"
        if "dqa" in stage_timings:
            active_stage = "analytics"
        if "analytics" in stage_timings:
            active_stage = "reporting"

        pm.fail_stage(active_stage, str(exc))

        if isinstance(exc, ProcessingStageError):
            raise exc

        import traceback
        tb_str = traceback.format_exc()
        stage_name, op_desc = stage_titles.get(active_stage, (f"Stage: {active_stage}", "Pipeline execution"))

        wrapped_err = ProcessingStageError(
            stage=stage_name,
            operation=op_desc,
            problem=str(exc),
            recommended_action=(
                "1. Open your Excel workbook.\n"
                "2. Check that dates, IDs, and indicators conform strictly to the DataFlow template.\n"
                "3. Ensure there are no unexpected text strings in numeric columns.\n"
                "4. Save and re-upload the workbook."
            ),
            likely_cause="An unhandled data structure anomaly or invalid data type was encountered during processing.",
            technical_details=tb_str,
        )
        raise wrapped_err from exc

    finally:
        # Preserve raw uploaded file in runtime/temporary for the active session per requirements
        pass


def write_run_metadata(result: PipelineResult, path: Path | str = RUN_METADATA_PATH) -> None:
    """Writes run metadata JSON containing aggregate statistics and display cascades (zero client identifiers)."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    serializable_disp = {}
    if result.display_analytics:
        for k, v in result.display_analytics.items():
            if k != "kpi_summary_df" and not isinstance(v, pd.DataFrame):
                serializable_disp[k] = v

    meta = {
        "timestamp": result.timestamp,
        "input_file_name": result.input_file_name,
        "input_file_hash": result.input_file_hash,
        "config_hash": result.config_hash,
        "population": result.population,
        "processing_mode": getattr(result, "processing_mode", "INDIVIDUAL"),
        "period_mode": result.period_mode,
        "total_cohort": result.total_cohort,
        "active_kplhiv": result.active_kplhiv,
        "total_dqa_exceptions": result.total_dqa_exceptions,
        "critical_dqa_count": result.critical_dqa_count,
        "major_dqa_count": result.major_dqa_count,
        "minor_dqa_count": result.minor_dqa_count,
        "duration_seconds": result.duration_seconds,
        "stage_timings": result.stage_timings,
        "display_analytics": serializable_disp,
        "status": "SUCCESS",
    }
    with open(p, "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2)


def run_consolidated_pipeline(
    files_by_typology: dict[str, tuple[str, bytes]],
    period_mode: str = "SEM",
    config_dir: Path | str | None = None,
    mask_identifiers: bool = False,
    force_rerun: bool = False,
    provisional_indicators: list[str] | None = None,
    output_dir: Path | str = "runtime/exports",
    progress_callback: Callable[[str, float, str], None] | None = None,
    stage_callback: Callable[[str, str, float, str, str | None], None] | None = None,
    overall_callback: Callable[[float, str], None] | None = None,
    selected_typologies: list[str] | tuple[str, ...] | None = None,
) -> PipelineResult:
    """Executes the full 5-stage pipeline for Consolidated Multi-Typology KP datasets.

    Combines 2 to 5 selected typology workbooks (FSW, MSM, PWID, TG, VP) via
    `core.consolidation`, evaluates indicators strictly via `analytics.consolidated`
    (OPTMIZED_MERGING.ipynb), runs the standard 19-rule DQA engine, and assembles
    clearly-labeled CONSOLIDATED reporting packages.
    """
    from analytics.consolidated import run_consolidated_analytics
    from core.consolidation import (
        CONSOLIDATION_TYPOLOGIES,
        MIN_CONSOLIDATION_TYPOLOGIES,
        ConsolidationValidationError,
        build_consolidated_file_label,
        consolidate_kp_workbooks,
        resolve_active_consolidation_typologies,
    )

    if progress_callback is None and (stage_callback is not None or overall_callback is not None):
        def _bridged_callback(snapshot: dict[str, Any]) -> None:
            if overall_callback:
                overall_pct = snapshot.get("overall_progress", snapshot.get("overall_progress_pct", 0.0)) / 100.0
                active_msg = next(
                    (
                        s_data.get("current_operation", "")
                        for s_data in snapshot.get("stages", {}).values()
                        if s_data.get("status") == "running" and s_data.get("current_operation")
                    ),
                    f"Overall progress: {int(overall_pct * 100)}%",
                )
                overall_callback(overall_pct, active_msg)
            if stage_callback:
                for s_id, s_data in snapshot.get("stages", {}).items():
                    s_status = s_data.get("status", "pending")
                    s_pct = s_data.get("progress_pct", 0.0) / 100.0
                    s_op = s_data.get("current_operation", "")
                    dur_s = s_data.get("duration_seconds", 0.0)
                    stage_callback(s_id, s_status, s_pct, s_op, dur_s)
        progress_callback = _bridged_callback

    start_total = time.perf_counter()
    stage_timings: dict[str, float] = {}
    population = "CONSOLIDATED"

    pm = ProgressManager(callback=progress_callback)

    active_typologies = resolve_active_consolidation_typologies(
        files_by_typology, selected_typologies=selected_typologies
    )
    if len(active_typologies) < MIN_CONSOLIDATION_TYPOLOGIES:
        raise ConsolidationValidationError(
            message=(
                f"Consolidated Mode requires at least {MIN_CONSOLIDATION_TYPOLOGIES} KP typology "
                f"workbooks (received {len(active_typologies)})."
            ),
            remediation="Select and upload 2 to 5 KP typology workbooks, or use Individual Mode for 1 dataset.",
        )

    hasher = hashlib.sha256()
    file_names: list[str] = []
    for typ in active_typologies:
        entry = files_by_typology.get(typ)
        if not entry or not entry[1]:
            raise ConsolidationValidationError(
                message=f"Missing required KP workbook for selected typology '{typ}'.",
                remediation=f"Upload the {typ} workbook before running consolidation.",
            )
        fname, fbytes = entry
        file_names.append(f"{typ}:{fname}")
        hasher.update(typ.encode("utf-8"))
        hasher.update(hashlib.sha256(fbytes).hexdigest().encode("utf-8"))
    file_hash = hasher.hexdigest()
    combined_file_name = "CONSOLIDATED_KP (" + ", ".join(active_typologies) + ")"
    file_label = build_consolidated_file_label(active_typologies)

    cfg_hash = compute_config_hash(
        population,
        period_mode,
        config_dir=str(config_dir) if config_dir else "config/populations",
    )
    cache_key = (population, file_hash, cfg_hash, period_mode)

    if not force_rerun and cache_key in _PIPELINE_CACHE:
        cached_res = _PIPELINE_CACHE[cache_key]
        cached_res.cached = True
        for st_id, dur in cached_res.stage_timings.items():
            pm.start_stage(st_id, f"Loaded verified consolidated result from cache ({dur:.2f}s)")
            pm.complete_stage(st_id, f"Completed in {dur:.2f}s (cached)", {"duration_seconds": dur})
        return cached_res

    try:
        # Stage 1: Single-Pass Parallel Multi-Typology Validation & Consolidation
        pm.start_stage(
            "ingestion",
            f"Validating and consolidating {', '.join(active_typologies)} workbooks...",
        )
        t0 = time.perf_counter()
        reg_raw, kp_raw, audit = consolidate_kp_workbooks(
            files_by_typology=files_by_typology,
            selected_typologies=active_typologies,
            progress_callback=lambda pct, msg: pm.update_progress("ingestion", pct, msg),
        )
        stage_timings["ingestion"] = round(time.perf_counter() - t0, 3)
        pm.complete_stage(
            "ingestion",
            (
                f"Consolidated {len(reg_raw):,} Register & {len(kp_raw):,} KPLHIV records "
                f"across {len(active_typologies)} typologies ({', '.join(active_typologies)})"
            ),
            metrics={
                "register_rows": len(reg_raw),
                "kplhiv_rows": len(kp_raw),
                "duration_seconds": stage_timings["ingestion"],
            },
        )

        # Stage 2: Cleaning (Zero-copy reference pass; Cell 19 standardization runs in Stage 4)
        pm.start_stage("cleaning", "Standardizing consolidated identifiers and demographic fields...")
        t0 = time.perf_counter()
        pm.update_progress("cleaning", 50.0, "Preparing cleaned consolidated dataframes...")
        reg_clean = reg_raw
        kp_clean = kp_raw
        stage_timings["cleaning"] = round(time.perf_counter() - t0, 3)
        pm.complete_stage(
            "cleaning",
            f"Prepared {len(reg_clean):,} consolidated client records for DQA and notebook analytics",
            metrics={"duration_seconds": stage_timings["cleaning"]},
        )

        # Stage 3: 19-Rule Data Quality Assurance
        pm.start_stage("dqa", "Executing 19-rule DQA audit on consolidated cohort...")
        t0 = time.perf_counter()
        pm.update_progress("dqa", 50.0, "Evaluating demographic, linkage, and clinical consistency rules...")
        dqa_results = run_dqa(reg_clean, kp_clean, population=population, block_on_critical=False)
        stage_timings["dqa"] = round(time.perf_counter() - t0, 3)
        pm.complete_stage(
            "dqa",
            f"Identified {dqa_results.total_exceptions:,} DQA exceptions",
            metrics={
                "total_exceptions": dqa_results.total_exceptions,
                "critical": dqa_results.severity_counts.get("Critical", 0),
                "duration_seconds": stage_timings["dqa"],
            },
        )

        # Stage 4: Consolidated Analytical Engine (OPTMIZED_MERGING.ipynb — single pass)
        pm.start_stage("analytics", "Computing Consolidated Defined Package & cascade indicators...")
        t0 = time.perf_counter()
        pm.update_progress("analytics", 35.0, "Evaluating Cell 19 row-wise indicators and PWID NSP gating...")
        cons_res = run_consolidated_analytics(reg_clean, kp_clean)
        reg_analyzed = cons_res["cleaned_register"]
        kp_analyzed = cons_res["cleaned_kplhiv"]
        kp_summary_df = cons_res["summary_kplhiv"]
        typology_summary_df = cons_res["typology_summary"]

        pm.update_progress("analytics", 70.0, "Building 4-key consolidated summary and KPI Age x Sex tables...")
        summary_df = build_export_summary(
            cleaned_register=reg_analyzed,
            cleaned_kplhiv=kp_analyzed,
            population=population,
            period_mode=period_mode,
            precomputed_analytics=cons_res,
        )
        kpi_summary_df = compute_kpi_demographic_summary(
            reg_analyzed,
            population=population,
            period_mode=period_mode,
        )
        stage_timings["analytics"] = round(time.perf_counter() - t0, 3)
        pm.complete_stage(
            "analytics",
            f"Computed consolidated indicators across {len(summary_df):,} County/SR/Region/Typology rows",
            metrics={"summary_rows": len(summary_df), "duration_seconds": stage_timings["analytics"]},
        )

        # Stage 5: Consolidated Reporting Package (reusing precomputed_summary)
        pm.start_stage("reporting", "Assembling Consolidated Master Excel Workbook and ZIP Package...")
        t0 = time.perf_counter()
        pm.update_progress("reporting", 20.0, "Preparing Consolidated Summary, Typology Summary, and Audit tabs...")
        package_paths = build_reporting_package(
            cleaned_register=reg_analyzed,
            cleaned_kplhiv=kp_analyzed,
            population=population,
            period_mode=period_mode,
            dqa_exceptions_df=dqa_results.exceptions_df,
            input_file_hash=file_hash,
            config_hash=cfg_hash,
            mask_identifiers=mask_identifiers,
            provisional_indicators=provisional_indicators,
            output_dir=output_dir,
            extra_sheets={
                "Typology_Summary": typology_summary_df,
                "Consolidation_Audit": audit.to_dataframe(),
            },
            precomputed_summary=summary_df,
            precomputed_kpi=kpi_summary_df,
            progress_callback=lambda pct, msg: pm.update_progress("reporting", pct, msg),
            file_label=file_label,
        )
        stage_timings["reporting"] = round(time.perf_counter() - t0, 3)
        pm.complete_stage(
            "reporting",
            "Consolidated Master Excel Workbook and Modular ZIP Package assembled",
            metrics={"package_count": len(package_paths), "duration_seconds": stage_timings["reporting"]},
        )

        total_duration = round(time.perf_counter() - start_total, 3)
        total_cohort = count_unique_client_ids(reg_clean, kind="register")
        active_kplhiv = count_unique_client_ids(kp_clean, kind="kplhiv")
        crit_count = dqa_results.severity_counts.get("Critical", 0)
        major_count = dqa_results.severity_counts.get("Major", 0)
        minor_count = dqa_results.severity_counts.get("Minor", 0)

        display_analytics = compute_display_analytics(
            summary_df=summary_df,
            reg_analyzed=reg_analyzed,
            kp_analyzed=kp_analyzed,
            population=population,
            period_mode=period_mode,
            total_cohort=total_cohort,
            active_kplhiv=active_kplhiv,
            kpi_summary_df=kpi_summary_df,
            dqa_results=dqa_results,
        )
        display_analytics["consolidation_audit"] = audit.to_dataframe().to_dict(orient="records")
        display_analytics["consolidation_reconciled"] = (
            audit.register_reconciled and audit.kplhiv_reconciled
        )
        display_analytics["included_typologies"] = list(active_typologies)
        display_analytics["omitted_typologies"] = [
            t for t in CONSOLIDATION_TYPOLOGIES if t not in active_typologies
        ]
        display_analytics["source_files"] = file_names

        ts = datetime.now(UTC).isoformat()
        result = PipelineResult(
            input_file_name=combined_file_name,
            input_file_hash=file_hash,
            config_hash=cfg_hash,
            population=population,
            period_mode=period_mode,
            cleaned_register=reg_analyzed,
            cleaned_kplhiv=kp_analyzed,
            dqa_results=dqa_results,
            summary_df=summary_df,
            kplhiv_summary_df=kp_summary_df,
            package_paths=package_paths,
            display_analytics=display_analytics,
            stage_timings=stage_timings,
            total_cohort=total_cohort,
            active_kplhiv=active_kplhiv,
            total_dqa_exceptions=dqa_results.total_exceptions,
            critical_dqa_count=crit_count,
            major_dqa_count=major_count,
            minor_dqa_count=minor_count,
            duration_seconds=total_duration,
            timestamp=ts,
            cached=False,
            progress_snapshot=pm.snapshot(),
            processing_mode="CONSOLIDATED",
            consolidation_audit=audit,
            precomputed_analytics=cons_res,
        )
        _store_pipeline_cache(cache_key, result)
        write_run_metadata(result)
        return result

    except Exception as exc:
        if isinstance(exc, ProcessingStageError):
            raise
        raise ConsolidationValidationError(
            message=str(exc),
            remediation="Verify all selected KP workbooks match the 337/72 template schemas and retry.",
        ) from exc


def read_latest_run_metadata(path: Path | str = RUN_METADATA_PATH) -> dict[str, Any] | None:
    """Reads the latest run metadata JSON if available, else None."""
    p = Path(path)
    if not p.exists():
        return None
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None
