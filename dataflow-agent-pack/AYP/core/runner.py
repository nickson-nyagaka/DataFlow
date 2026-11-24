"""AYP Pipeline Execution Engine and Run Metadata Tracker.

Orchestrates all 5 pipeline stages for AYP cohorts:
Ingestion -> Cleaning -> DQA -> Analytics -> Reports.
Zero dependencies on KP runner or KP engines.
"""

from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

import pandas as pd

from AYP.config.models import AYPConfig, load_ayp_config
from AYP.core.cleaning import clean_ayplhiv_tracker, clean_int_tracker, reconcile_trackers_sr
from AYP.core.dqa import AYPDQAResult, run_ayp_dqa
from AYP.core.indicators import (
    calculate_ayplhiv_indicators,
    calculate_int_tracker_indicators,
    extract_ayp_prep_cascade,
)
from AYP.core.ingestion import ingest_ayp_trackers
from AYP.core.summary import build_agyw_pivot_summary, build_ayp_flat_summary
from AYP.reporting.package_builder import build_ayp_reporting_package


@dataclass
class AYPPipelineResult:
    int_tracker_name: str
    int_tracker_hash: str
    ayplhiv_tracker_name: str | None
    ayplhiv_tracker_hash: str | None
    population: str
    period_mode: str
    cleaned_int_tracker: pd.DataFrame
    cleaned_ayplhiv: pd.DataFrame | None
    dqa_results: AYPDQAResult
    flat_summary_df: pd.DataFrame
    agyw_pivot_df: pd.DataFrame
    package_paths: dict[str, Path]
    display_analytics: dict[str, Any]
    stage_timings: dict[str, float]
    total_cohort: int
    active_plhiv: int
    total_dqa_exceptions: int
    critical_dqa_count: int
    major_dqa_count: int
    minor_dqa_count: int


_AYP_CACHE: dict[tuple[str, str | None], AYPPipelineResult] = {}


def clear_ayp_cache() -> None:
    """Purges in-memory AYP pipeline cache."""
    _AYP_CACHE.clear()


def run_ayp_pipeline(
    int_tracker_source: bytes | str | Path,
    int_tracker_name: str = "Integrated_Tracker.xlsx",
    ayplhiv_source: bytes | str | Path | None = None,
    ayplhiv_tracker_name: str | None = None,
    population: str = "AYP",
    period_mode: str = "SEM",
    mask_identifiers: bool = False,
    force_rerun: bool = False,
    stage_callback: Callable[[str, str, float, str, float], None] | None = None,
) -> AYPPipelineResult:
    """Executes the complete AYP pipeline across all 5 stages."""
    start_total = time.perf_counter()
    stage_timings: dict[str, float] = {}

    def _notify(stage_id: str, status: str, pct: float, op: str, dur: float = 0.0) -> None:
        if stage_callback:
            stage_callback(stage_id, status, pct, op, dur)

    # 1. Ingestion
    _notify("ingestion", "running", 10.0, "Ingesting AYP Integrated Tracker worksheets...")
    t0 = time.perf_counter()
    config = load_ayp_config()
    int_raw, plhiv_raw, meta = ingest_ayp_trackers(int_tracker_source, ayplhiv_source, config)
    stage_timings["ingestion"] = round(time.perf_counter() - t0, 3)
    _notify(
        "ingestion",
        "completed",
        100.0,
        f"Ingested {len(int_raw):,} cohort records" + (f" & {len(plhiv_raw):,} PLHIV records" if plhiv_raw is not None else ""),
        stage_timings["ingestion"]
    )

    # Check cache
    cache_key = (meta["int_tracker_hash"], meta["ayplhiv_hash"])
    if not force_rerun and cache_key in _AYP_CACHE:
        return _AYP_CACHE[cache_key]

    # 2. Cleaning
    _notify("cleaning", "running", 20.0, "Standardizing dates, geography, demographics, and vocabulary...")
    t0 = time.perf_counter()
    int_clean = clean_int_tracker(int_raw, mask_identifiers=mask_identifiers)
    plhiv_clean = clean_ayplhiv_tracker(plhiv_raw, mask_identifiers=mask_identifiers) if plhiv_raw is not None else None
    int_clean, plhiv_clean = reconcile_trackers_sr(int_clean, plhiv_clean)
    stage_timings["cleaning"] = round(time.perf_counter() - t0, 3)
    _notify("cleaning", "completed", 100.0, "Cohort data cleaning completed", stage_timings["cleaning"])

    # 3. DQA
    _notify("dqa", "running", 40.0, "Executing clinical integrity & demographic audit rules...")
    t0 = time.perf_counter()
    dqa_res = run_ayp_dqa(int_clean)
    stage_timings["dqa"] = round(time.perf_counter() - t0, 3)
    _notify(
        "dqa",
        "completed",
        100.0,
        f"DQA Audit finished: {dqa_res.critical_count} Critical, {dqa_res.major_count} Major exceptions",
        stage_timings["dqa"]
    )

    # 4. Indicators & Analytics
    _notify("analytics", "running", 60.0, "Computing coverage indicators, Defined Package, and summaries...")
    t0 = time.perf_counter()
    int_ind = calculate_int_tracker_indicators(int_clean)
    plhiv_ind = calculate_ayplhiv_indicators(plhiv_clean) if plhiv_clean is not None else None

    flat_summary = build_ayp_flat_summary(int_ind, plhiv_ind)
    agyw_pivot = build_agyw_pivot_summary(int_ind)

    # Compute presentation analytics
    total_cohort = len(int_clean)
    active_plhiv = len(plhiv_clean["ccc_number"].unique()) if plhiv_clean is not None else 0
    display_analytics = {
        "total_cohort": total_cohort,
        "active_plhiv": active_plhiv,
        "hts_tested": int(int_ind["HTS_sem"].sum()),
        "total_positive": int(int_ind["TotalPositive"].sum()),
        "tested_positive": int(int_ind["TestedPositive"].sum()),
        "tested_negative": int(int_ind["TestedNegative"].sum()),
        "known_positive": int(int_ind["Known_Positives"].sum()),
        "prep_initiated": int(int_ind["InitiatedPrep"].sum()),
        "defined_package": int(int_ind["DefinedPackage"].sum()),
        "condoms_distributed": int(int_ind["condoms_issued_qty"].sum()),
        "condoms_clients_reached": int(int_ind["Received_condom"].sum()),
        "sti_screened": int(int_ind["STI_Screened"].sum()),
        "tb_screened": int(int_ind["TB_Screened"].sum()),
        "srh_info": int(int_ind["SRHinfo"].sum()),
        "peer_education": int(int_ind["PeerEducation"].sum()),
        "safe_behavior": int(int_ind["SafeBehavior"].sum()),
        "on_art": int(int_ind["ON_ART"].sum()),
        "new_art": int(int_ind["New_ART"].sum()),
        "current_on_art": int(int_ind["Current_On_ART"].sum()),
        "plhiv_on_art": int(plhiv_ind["ONART"].sum()) if plhiv_ind is not None else 0,
        "suppressed": int(plhiv_ind["Suppressed"].sum()) if plhiv_ind is not None else 0,
        "prep_cascade": extract_ayp_prep_cascade(int_clean),
    }
    stage_timings["analytics"] = round(time.perf_counter() - t0, 3)
    _notify("analytics", "completed", 100.0, "Analytical cascades and indicators computed", stage_timings["analytics"])

    # 5. Reporting
    _notify("reporting", "running", 80.0, "Building Excel summary workbooks and reporting package...")
    t0 = time.perf_counter()
    package_paths = build_ayp_reporting_package(
        flat_summary=flat_summary,
        agyw_pivot=agyw_pivot,
        dqa_results=dqa_res,
        int_clean=int_clean,
        plhiv_clean=plhiv_clean,
        int_tracker_name=int_tracker_name,
    )
    stage_timings["reporting"] = round(time.perf_counter() - t0, 3)
    _notify("reporting", "completed", 100.0, "AYP Summary & AGYW Pivot exports ready", stage_timings["reporting"])

    res = AYPPipelineResult(
        int_tracker_name=int_tracker_name,
        int_tracker_hash=meta["int_tracker_hash"],
        ayplhiv_tracker_name=ayplhiv_tracker_name,
        ayplhiv_tracker_hash=meta["ayplhiv_hash"],
        population=population,
        period_mode=period_mode,
        cleaned_int_tracker=int_clean,
        cleaned_ayplhiv=plhiv_ind if plhiv_ind is not None else plhiv_clean,
        dqa_results=dqa_res,
        flat_summary_df=flat_summary,
        agyw_pivot_df=agyw_pivot,
        package_paths=package_paths,
        display_analytics=display_analytics,
        stage_timings=stage_timings,
        total_cohort=total_cohort,
        active_plhiv=active_plhiv,
        total_dqa_exceptions=dqa_res.total_exceptions,
        critical_dqa_count=dqa_res.critical_count,
        major_dqa_count=dqa_res.major_count,
        minor_dqa_count=dqa_res.minor_count,
    )

    _AYP_CACHE[cache_key] = res
    return res
