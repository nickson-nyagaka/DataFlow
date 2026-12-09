"""Comprehensive protection tests verifying Power BI Latest/ immutability.

Covers all 10 mandatory scenarios independently for both KVP and AGYW:
1. Publishing real KVP and AGYW datasets works.
2. Restarting DataFlow does not replace Latest/.
3. Navigating between application pages does not replace Latest/.
4. Generating default templates (and blocked template/startup/seed writes) does not replace Latest/.
5. Processing new source datasets without publishing does not replace Latest/.
6. OneDrive synchronization does not replace valid published datasets with defaults,
   untrusted roots, corrupted locals, or older publications.
7. An intentional new publication replaces only the relevant dataset.
8. Historical versions remain intact and verified.
9. Failed or unapproved publication preserves the previous valid Latest/.
10. Recovery procedures never restore default templates over a valid publication.
"""

from __future__ import annotations

import hashlib
import io
import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import openpyxl
import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from AYP.core.dqa import AYPDQAResult
from AYP.core.runner import AYPPipelineResult, clear_ayp_cache, run_ayp_pipeline
from AYP.reporting.package_builder import build_ayp_reporting_package
from AYP.ui.session import ayp_init_session_state, ayp_reset_session
from core.config_models import PowerBISettings
from core.powerbi import (
    SYNC_STATUS_FAILED,
    SYNC_STATUS_SYNCED,
    DatasetPaths,
    JournalState,
    PowerBIValidationError,
    PublicationError,
    PublicationJournal,
    PublicationManifest,
    ShellSyncProbeResult,
    compute_file_sha256,
    ensure_targets_template,
    get_agyw_publication_status,
    get_kvp_publication_status,
    list_historical_publications,
    publish_agyw_pipeline_result,
    publish_kvp_pipeline_result,
    publish_staged_files,
    recover_incomplete_publication,
    recover_missing_or_corrupted_latest,
    resolve_onedrive_destination,
    resolve_powerbi_paths,
    restore_historical_publication,
    sync_publication_to_onedrive,
    upload_targets_workbook,
    verify_historical_version,
)
from core.runner import PipelineResult, clear_pipeline_cache, run_full_pipeline
from core.validation import DQAResults
from core.workflow_manager import WorkflowStage
from reporting.package_builder import build_reporting_package
from tests.synthetic.generator import generate_synthetic_data
from ui.session import init_session_state, reset_session

PROJECT_ROOT = Path(__file__).resolve().parents[2]
PROD_LATEST_DIR = PROJECT_ROOT / "runtime" / "exports" / "PowerBI" / "Latest"


def _snapshot_dir(directory: Path) -> dict[str, tuple[str, int, int]]:
    """Returns deterministic {filename: (sha256, size, mtime_ns)} snapshot."""
    if not directory.exists():
        return {}
    snap: dict[str, tuple[str, int, int]] = {}
    for entry in sorted(directory.iterdir()):
        if entry.is_file():
            st_stat = entry.stat()
            snap[entry.name] = (
                compute_file_sha256(entry),
                st_stat.st_size,
                st_stat.st_mtime_ns,
            )
    return snap


def _make_settings(onedrive_dir: Path | None, retention: int = 5) -> PowerBISettings:
    return PowerBISettings(
        output_subdir="PowerBI",
        historical_retention_count=retention,
        stale_lock_seconds=60,
        onedrive_override_path=str(onedrive_dir) if onedrive_dir is not None else None,
        onedrive_sync_timeout_seconds=1,
        onedrive_poll_interval_seconds=0.1,
    )


def _make_kvp_result(
    *,
    population: str = "CONSOLIDATED",
    period_mode: str = "SEM",
    tag: str = "V1",
    rows: int = 5,
    extra_col_value: str | None = None,
) -> SimpleNamespace:
    uics = [f"KE-{tag}-{i:04d}" for i in range(rows)]
    reg_df = pd.DataFrame(
        {
            "uic": uics,
            "region": ["LER"] * rows,
            "county": ["KAJIADO"] * rows,
            "sr_name": [f"SR_{tag}"] * rows,
            "key_vulnerable_population_type": ["MSM"] * rows,
            "age_sex_group": ["20-24_M"] * rows,
            "peer_educator_code": [f"PE_{tag}_{i}" for i in range(rows)],
            "hts_tst_pos_sem": [1 if i == 0 else 0 for i in range(rows)],
        }
    )
    if extra_col_value is not None:
        reg_df["batch_marker"] = extra_col_value

    summary_df = pd.DataFrame(
        {
            "county": ["KAJIADO"],
            "sr_name": [f"SR_{tag}"],
            "region": ["LER"],
            "key_vulnerable_population_type": ["MSM"],
            "Below 15": [0],
            "15-19": [0],
            "20-24": [rows],
            "25+": [0],
            "TotalCohort": [rows],
            "HTS_TST_POS": [min(1, rows)],
        }
    )
    return SimpleNamespace(
        input_file_name=f"kvp_{tag}.xlsx",
        input_file_hash=hashlib.sha256(f"kvp_{tag}".encode("utf-8")).hexdigest(),
        config_hash="cfg_kvp_prot",
        population=population,
        period_mode=period_mode,
        processing_mode="CONSOLIDATED",
        cleaned_register=reg_df,
        summary_df=summary_df,
        kplhiv_summary_df=pd.DataFrame({"County": ["KAJIADO"], "active_kplhiv": [2]}),
        dqa_results=SimpleNamespace(exceptions_df=pd.DataFrame()),
        display_analytics={"mask_identifiers": False},
    )


def _make_agyw_result(
    *,
    tag: str = "V1",
    rows: int = 4,
    period_mode: str = "SEM",
) -> AYPPipelineResult:
    int_df = pd.DataFrame(
        {
            "region": ["LER"] * rows,
            "county": ["KAJIADO"] * rows,
            "sr_name": [f"AYP_SR_{tag}"] * rows,
            "sub_county": ["Kajiado North"] * rows,
            "ward": ["Ward 1"] * rows,
            "age": [18 + i for i in range(rows)],
            "sex": ["Female"] * rows,
            "pe_name": [f"PE_{tag}"] * rows,
            "name_of_peer_ayp": [f"PEER_{tag}_{i}" for i in range(rows)],
            "age_group": ["15-19" if i % 2 == 0 else "20-24" for i in range(rows)],
            "DefinedPackage": [1] * rows,
            "HTS_sem": [1] * rows,
            "TestedNegative": [1] * rows,
            "TestedPositive": [0] * rows,
            "Known_Positives": [0] * rows,
            "TotalPositive": [0] * rows,
            "InitiatedPrep": [1] * rows,
            "PreP_Continuing": [0] * rows,
            "PreP_Refill": [0] * rows,
            "PreP_Current": [1] * rows,
            "condoms_issued_qty": [10] * rows,
            "Received_condom": [1] * rows,
            "STI_Screened": [1] * rows,
            "TB_Screened": [1] * rows,
            "SRHinfo": [1] * rows,
            "PeerEducation": [1] * rows,
            "SafeBehavior": [1] * rows,
            "ON_ART": [0] * rows,
            "New_ART": [0] * rows,
            "Current_On_ART": [0] * rows,
        }
    )
    flat_df = pd.DataFrame(
        {
            "County": ["KAJIADO"],
            "SR Name": [f"AYP_SR_{tag}"],
            "Region": ["LER"],
            "TotalCohort": [rows],
            "TotalPE": [1],
            "HTS": [rows],
            "PREP": [rows],
            "DefinedPackage": [rows],
            "STI_Screened": [rows],
            "TB_Screened": [rows],
            "Received_condom": [rows],
        }
    )
    pivot_df = pd.DataFrame(
        {
            "County": ["KAJIADO"],
            "SR Name": [f"AYP_SR_{tag}"],
            "Region": ["LER"],
            "DefinedPackage_Total": [rows],
            "HTS_Total": [rows],
            "PREP_Total": [rows],
        }
    )
    return AYPPipelineResult(
        int_tracker_name=f"agyw_{tag}.xlsx",
        int_tracker_hash=hashlib.sha256(f"agyw_{tag}".encode("utf-8")).hexdigest(),
        ayplhiv_tracker_name=None,
        ayplhiv_tracker_hash=None,
        population="AYP",
        period_mode=period_mode,
        cleaned_int_tracker=int_df,
        cleaned_ayplhiv=None,
        dqa_results=AYPDQAResult(
            exceptions_df=pd.DataFrame(),
            rule_counts={},
            total_exceptions=0,
            critical_count=0,
            major_count=0,
            minor_count=0,
        ),
        flat_summary_df=flat_df,
        agyw_pivot_df=pivot_df,
        package_paths={},
        display_analytics={
            "total_cohort": rows,
            "active_plhiv": 0,
            "hts_tested": rows,
            "total_positive": 0,
            "tested_positive": 0,
            "tested_negative": rows,
            "known_positive": 0,
            "prep_initiated": rows,
            "defined_package": rows,
            "condoms_distributed": rows * 10,
            "condoms_clients_reached": rows,
            "sti_screened": rows,
            "tb_screened": rows,
            "srh_info": rows,
            "peer_education": rows,
            "safe_behavior": rows,
            "on_art": 0,
            "new_art": 0,
            "current_on_art": 0,
            "plhiv_on_art": 0,
            "suppressed": 0,
            "prep_cascade": {"Screened": rows, "Eligible": rows, "New": rows, "Current": rows},
        },
        stage_timings={"ingestion": 0.1},
        total_cohort=rows,
        active_plhiv=0,
        total_dqa_exceptions=0,
        critical_dqa_count=0,
        major_dqa_count=0,
        minor_dqa_count=0,
    )


def _publish_pair(
    tmp_path: Path,
    *,
    kvp_tag: str = "REAL_KVP_1",
    agyw_tag: str = "REAL_AGYW_1",
) -> tuple[object, PowerBISettings, object, object]:
    od_dir = tmp_path / "OneDrive"
    od_dir.mkdir(parents=True, exist_ok=True)
    settings = _make_settings(od_dir)
    paths, _ = resolve_powerbi_paths(export_dir=tmp_path, powerbi_settings=settings)

    kvp_res = publish_kvp_pipeline_result(
        _make_kvp_result(tag=kvp_tag, rows=6),
        paths=paths,
        settings=settings,
        publication_source="dataflow_ui_export",
        replacement_reason="Initial authorized KVP publication",
    )
    agyw_res = publish_agyw_pipeline_result(
        _make_agyw_result(tag=agyw_tag, rows=5),
        paths=paths,
        settings=settings,
        publication_source="dataflow_ui_export",
        replacement_reason="Initial authorized AGYW publication",
    )
    return paths, settings, kvp_res, agyw_res


def _build_kvp_ui_result(tmp_path: Path) -> PipelineResult:
    master_p = tmp_path / "mock_master.xlsx"
    master_p.write_bytes(b"mock")
    zip_p = tmp_path / "mock.zip"
    zip_p.write_bytes(b"zip")
    dqa = DQAResults(
        exceptions_df=pd.DataFrame([{"rule_id": "missing_age", "severity": "Minor", "uic": "UIC-1"}]),
        summary_df=pd.DataFrame([{"rule_id": "missing_age", "count": 1}]),
        rule_counts={"missing_age": 1},
        severity_counts={"Minor": 1},
        has_critical=False,
        total_exceptions=1,
    )
    return PipelineResult(
        input_file_name="ui_nav.xlsx",
        input_file_hash="ui_nav_hash",
        config_hash="cfg_hash",
        population="MSM",
        period_mode="SEM",
        cleaned_register=pd.DataFrame(
            [
                {
                    "uic": "UIC-1",
                    "region": "LER",
                    "county": "KAJIADO",
                    "sr_name": "HOYMAS",
                    "key_vulnerable_population_type": "MSM",
                    "age_sex_group": "20-24_M",
                    "peer_educator_code": "PE1",
                }
            ]
        ),
        cleaned_kplhiv=pd.DataFrame(),
        dqa_results=dqa,
        summary_df=pd.DataFrame([{"County": "KAJIADO", "SR Name": "HOYMAS", "Region": "LER", "hts_tst_pos_SEM": 1}]),
        kplhiv_summary_df=pd.DataFrame(),
        package_paths={"master_workbook": master_p, "zip_package": zip_p},
        display_analytics={
            "hts_cascade": {"Tested": 10, "Negative": 9, "Positive": 1, "Linked": 1},
            "prep_cascade": {"Screened": 8, "Eligible": 6, "New": 3, "Current": 5},
            "art_suppression": {"Active KPLHIV": 2, "On ART": 2, "Viral Load Done": 2, "Suppressed": 2},
            "commodities": {"Male Condoms": 50, "Female Condoms": 0, "Lubricants": 10, "Needles & Syringes": 0},
            "geography_breakdown": [{"County": "KAJIADO", "SR Name": "HOYMAS", "Region": "LER"}],
        },
        stage_timings={"ingestion": 0.1},
        total_cohort=1,
        active_kplhiv=0,
        total_dqa_exceptions=1,
        critical_dqa_count=0,
        major_dqa_count=0,
        minor_dqa_count=1,
        duration_seconds=0.5,
        timestamp="2026-12-02T00:00:00Z",
    )


# ---------------------------------------------------------------------------
# 1. Publishing real KVP and AGYW datasets works
# ---------------------------------------------------------------------------


def test_01_publishing_real_kvp_and_agyw_works(tmp_path: Path) -> None:
    paths, settings, kvp_res, agyw_res = _publish_pair(tmp_path)

    assert kvp_res.manifest.dataset == "KVP"
    assert agyw_res.manifest.dataset == "AGYW"
    assert kvp_res.manifest.artifact_kind == "published"
    assert agyw_res.manifest.artifact_kind == "published"
    assert kvp_res.manifest.approved_replacement is True
    assert agyw_res.manifest.approved_replacement is True
    assert kvp_res.manifest.publication_source == "dataflow_ui_export"
    assert agyw_res.manifest.publication_source == "dataflow_ui_export"

    kvp_status = get_kvp_publication_status(paths=paths)
    agyw_status = get_agyw_publication_status(paths=paths)
    assert kvp_status["has_latest"] is True
    assert kvp_status["manifest"].register_row_count == 6
    assert agyw_status["has_latest"] is True
    assert agyw_status["manifest"].register_row_count == 5

    od_dest = resolve_onedrive_destination(settings, local_powerbi_root=paths.root)
    assert od_dest.usable is True and od_dest.mirror_dir is not None
    od_latest = od_dest.mirror_dir / "Latest"
    for ds, reg_name, sum_name, man_name, expected_id in [
        ("KVP", "KVP_Register.csv", "KVP_Summary.xlsx", "KVP_manifest.json", kvp_res.publication_id),
        ("AGYW", "AGYW_Register.csv", "AGYW_Summary.xlsx", "AGYW_manifest.json", agyw_res.publication_id),
    ]:
        assert compute_file_sha256(od_latest / reg_name) == compute_file_sha256(paths.latest / reg_name)
        assert compute_file_sha256(od_latest / sum_name) == compute_file_sha256(paths.latest / sum_name)
        mirrored = PublicationManifest.model_validate_json((od_latest / man_name).read_text(encoding="utf-8"))
        assert mirrored.dataset == ds
        assert mirrored.publication_id == expected_id
        assert mirrored.artifact_kind == "published"


# ---------------------------------------------------------------------------
# 2. Restarting DataFlow does not replace published Latest/
# ---------------------------------------------------------------------------


def test_02_restart_and_initialization_do_not_replace_latest(tmp_path: Path, monkeypatch) -> None:
    paths, settings, _, _ = _publish_pair(tmp_path)
    before_tmp = _snapshot_dir(paths.latest)
    before_prod = _snapshot_dir(PROD_LATEST_DIR)

    # Exercise startup/session initialization and reset cycles repeatedly
    monkeypatch.setattr("streamlit.session_state", {})
    init_session_state()
    reset_session()
    ayp_init_session_state()
    ayp_reset_session()
    clear_pipeline_cache()
    clear_ayp_cache()

    # Exercise configuration/path bootstrap and startup recovery routines
    resolve_powerbi_paths(export_dir=tmp_path, powerbi_settings=PowerBISettings())
    assert recover_incomplete_publication("KVP", paths=paths).action_taken == "none"
    assert recover_incomplete_publication("AGYW", paths=paths).action_taken == "none"
    assert recover_missing_or_corrupted_latest("KVP", paths=paths, settings=settings).action_taken == "already_valid"
    assert recover_missing_or_corrupted_latest("AGYW", paths=paths, settings=settings).action_taken == "already_valid"

    # Boot launcher.py and app.py via AppTest (simulates clean app restarts)
    for entry in ("launcher.py", "app.py"):
        at = AppTest.from_file(str(PROJECT_ROOT / entry), default_timeout=20)
        at.run()
        assert not at.exception

    assert _snapshot_dir(paths.latest) == before_tmp
    assert _snapshot_dir(PROD_LATEST_DIR) == before_prod


# ---------------------------------------------------------------------------
# 3. Navigating between application pages does not replace Latest/
# ---------------------------------------------------------------------------


def test_03_page_navigation_does_not_replace_latest(tmp_path: Path) -> None:
    paths, _, _, _ = _publish_pair(tmp_path)
    before_tmp = _snapshot_dir(paths.latest)
    before_prod = _snapshot_dir(PROD_LATEST_DIR)

    kp_res = _build_kvp_ui_result(tmp_path)

    # Build a genuine AYP result in temp storage for realistic AYP UI navigation
    raw_int = pd.DataFrame(
        {
            "Region": ["WKR", "LER", "NRR", "WKR"],
            "County": ["BUSIA", "KAJIADO", "TURKANA", "KISII"],
            "SR Name": ["MIK", "GEM", "AICHM", "DMVV"],
            "Sub County": ["Teso", "Kajiado North", "Turkana West", "Kitutu"],
            "Ward": ["Ward 1", "Ward 2", "Ward 3", "Ward 4"],
            "Age": [17, 21, 16, 23],
            "Sex": ["Female", "Female", "Female", "Female"],
            "Date of Birth (dd/mm/yyyy)": ["01/05/2008", "01/05/2004", "01/05/2009", "01/05/2002"],
            "Date of Enrolment": ["01/01/2025"] * 4,
            "HIV status at Enrolment": ["Negative"] * 4,
            "PE Name": ["PE 1", "PE 2", "PE 3", "PE 4"],
            "Name of Peer AYP": ["Peer 1", "Peer 2", "Peer 3", "Peer 4"],
            "PrEP Status": ["N-new", "C- continuing", "None", "R- refill"],
            "Tested for HIV": ["Yes", "Yes", "Yes", "No"],
            "HIV Results": ["Negative", "Negative", "Negative", "Known positive"],
            "ART Initiated": ["No", "No", "No", "On art"],
            "Provided with Peer Education": ["Yes"] * 4,
            "Provided other SRH information": ["Yes"] * 4,
            "Counseling on Safe Behaviour": ["Yes"] * 4,
            "STI Screening": ["Yes"] * 4,
            "TB Screened": ["Yes"] * 4,
            "Risk Assesment": ["Yes"] * 4,
            "Number of Condoms Issued": [10, 5, 0, 15],
        }
    )
    int_path = tmp_path / "Nav_Int_Tracker.xlsx"
    with pd.ExcelWriter(str(int_path), engine="openpyxl") as writer:
        pd.DataFrame([["Meta 1"], ["Meta 2"]]).to_excel(writer, sheet_name="Int_Tracker", header=False, index=False)
        raw_int.to_excel(writer, sheet_name="Int_Tracker", startrow=2, index=False)

    nav_ayp_out = tmp_path / "nav_ayp_exports"
    with patch(
        "AYP.core.runner.build_ayp_reporting_package",
        side_effect=lambda *a, **kw: build_ayp_reporting_package(*a, **{**kw, "output_dir": nav_ayp_out}),
    ):
        clear_ayp_cache()
        ayp_res = run_ayp_pipeline(int_tracker_source=int_path, int_tracker_name=int_path.name, force_rerun=True)
        clear_ayp_cache()

    # Navigate across KP pages
    for page_name, stage in [
        ("upload.py", WorkflowStage.EMPTY),
        ("dashboard.py", WorkflowStage.ANALYTICS_VIEWED),
        ("analytics.py", WorkflowStage.ANALYTICS_VIEWED),
        ("exports.py", WorkflowStage.ANALYTICS_VIEWED),
        ("configuration.py", WorkflowStage.EMPTY),
        ("about.py", WorkflowStage.EMPTY),
    ]:
        at = AppTest.from_file(str(PROJECT_ROOT / "ui" / page_name), default_timeout=20)
        at.session_state["workflow_stage"] = stage
        if stage == WorkflowStage.ANALYTICS_VIEWED:
            at.session_state["pipeline_result"] = kp_res
        at.run()
        assert not at.exception

    # Navigate across AYP pages
    for page_name, stage in [
        ("upload.py", WorkflowStage.EMPTY),
        ("dashboard.py", WorkflowStage.ANALYTICS_VIEWED),
        ("analytics.py", WorkflowStage.ANALYTICS_VIEWED),
        ("exports.py", WorkflowStage.ANALYTICS_VIEWED),
        ("about.py", WorkflowStage.EMPTY),
    ]:
        at = AppTest.from_file(str(PROJECT_ROOT / "AYP" / "ui" / page_name), default_timeout=20)
        at.session_state["ayp_workflow_stage"] = stage
        if stage == WorkflowStage.ANALYTICS_VIEWED:
            at.session_state["ayp_pipeline_result"] = ayp_res
        at.run()
        assert not at.exception

    assert _snapshot_dir(paths.latest) == before_tmp
    assert _snapshot_dir(PROD_LATEST_DIR) == before_prod


# ---------------------------------------------------------------------------
# 4. Default/template generation must never replace published Latest/
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("dataset", ["KVP", "AGYW"])
def test_04_default_template_generation_never_replaces_published_latest(
    tmp_path: Path, dataset: str
) -> None:
    paths, settings, _, _ = _publish_pair(tmp_path)
    before_latest = _snapshot_dir(paths.latest)
    before_prod = _snapshot_dir(PROD_LATEST_DIR)

    # 4a. Targets template generation & upload write only inside Targets/, never Latest/
    tmpl_path = ensure_targets_template(dataset, paths=paths)
    assert tmpl_path.exists()
    assert paths.latest not in tmpl_path.parents

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "kvp_tag" if dataset == "KVP" else "AGYW TAG"
    ws.append(["region", "county", "sr_name", "key_vulnerable_population_type_", "DP_Target", "HTS_Target", "PrEP_Target"])
    ws.append(["LER", "KAJIADO", "HOYMAS", "MSM" if dataset == "KVP" else "AGYW", 100, 90, 80])
    buf = io.BytesIO()
    wb.save(buf)
    wb.close()
    upload_targets_workbook(dataset, buf.getvalue(), paths=paths)

    assert _snapshot_dir(paths.latest) == before_latest

    # 4b. Targets directory separation guard blocks configuring targets inside Latest/
    from core.powerbi import PowerBIPaths

    bad_paths = PowerBIPaths(
        root=paths.root,
        latest=paths.latest,
        historical=paths.historical,
        targets=paths.latest,
        targets_templates=paths.latest / "Templates",
        staging=paths.staging,
        journal=paths.journal,
        locks=paths.locks,
    )
    with pytest.raises((ValueError, PublicationError)):
        ensure_targets_template(dataset, paths=bad_paths)

    # 4c. Attempting to publish default/template/startup/seed data is explicitly blocked
    with pytest.raises(PublicationError):
        if dataset == "KVP":
            publish_kvp_pipeline_result(
                _make_kvp_result(tag="DEFAULT_TMPL", rows=2),
                paths=paths,
                settings=settings,
                is_default_template=True,
                publication_source="default_template",
            )
        else:
            publish_agyw_pipeline_result(
                _make_agyw_result(tag="DEFAULT_TMPL", rows=2),
                paths=paths,
                settings=settings,
                is_default_template=True,
                publication_source="default_template",
            )

    assert _snapshot_dir(paths.latest) == before_latest

    # 4d. Low-level publish_staged_files also blocks disallowed template/startup/background sources
    ds_paths = paths.for_dataset(dataset)
    valid_reg_copy = tmp_path / f"copy_{dataset}.csv"
    valid_sum_copy = tmp_path / f"copy_{dataset}.xlsx"
    shutil.copy2(ds_paths.latest_register, valid_reg_copy)
    shutil.copy2(ds_paths.latest_summary, valid_sum_copy)

    def _copy_stage(_sd: Path, s_reg: Path, s_sum: Path) -> None:
        shutil.copy2(valid_reg_copy, s_reg)
        shutil.copy2(valid_sum_copy, s_sum)

    for bad_source in ("default_seed", "template_init", "startup_bootstrap", "background_auto_copy"):
        with pytest.raises(PublicationError):
            publish_staged_files(
                dataset=dataset,
                paths=paths,
                settings=settings,
                population="Consolidated KVP" if dataset == "KVP" else "AGYW",
                reporting_period="SEM",
                reporting_year=2025,
                source_processing_session_id="sess_bad_src_01",
                register_row_count=5,
                summary_dimensions={"rows": 1, "columns": 10},
                indicator_count=4,
                stage_fn=_copy_stage,
                publication_source=bad_source,
                is_default_template=False,
            )

    journal = PublicationJournal(dataset, ds_paths.journal_file)
    entries = journal.read_entries()
    assert any(e.state == JournalState.OVERWRITE_BLOCKED for e in entries)
    assert _snapshot_dir(paths.latest) == before_latest
    assert _snapshot_dir(PROD_LATEST_DIR) == before_prod


# ---------------------------------------------------------------------------
# 5. Processing new source datasets without publishing preserves Latest/
# ---------------------------------------------------------------------------


def test_05_processing_new_datasets_without_publishing_preserves_latest(
    tmp_path: Path, monkeypatch
) -> None:
    paths, _, _, _ = _publish_pair(tmp_path)
    before_tmp = _snapshot_dir(paths.latest)
    before_prod = _snapshot_dir(PROD_LATEST_DIR)

    # Build fresh KP Excel source and process full pipeline into isolated temp paths
    reg_df, kp_df, _ = generate_synthetic_data("MSM", num_clients=20, seed=42)
    wb_kp = openpyxl.Workbook()
    ws_r = wb_kp.active
    ws_r.title = "Register"
    ws_r.append(["MSM Test Register"])
    ws_r.append([])
    ws_r.append(list(reg_df.columns))
    for row in reg_df.itertuples(index=False):
        ws_r.append(list(row))
    ws_k = wb_kp.create_sheet("KPLHIV")
    ws_k.append(["KPLHIV Test"])
    ws_k.append([])
    ws_k.append(list(kp_df.columns))
    for row in kp_df.itertuples(index=False):
        ws_k.append(list(row))
    kp_bytes = io.BytesIO()
    wb_kp.save(kp_bytes)
    wb_kp.close()

    kp_out_dir = tmp_path / "kp_processed_exports"

    def _isolated_kp_packager(*args, **kwargs):
        kwargs["output_dir"] = kp_out_dir
        return build_reporting_package(*args, **kwargs)

    monkeypatch.setattr("core.runner.RUN_METADATA_PATH", tmp_path / "run_metadata.json")
    monkeypatch.setattr("core.runner.build_reporting_package", _isolated_kp_packager)
    clear_pipeline_cache()

    kp_pipeline_res = run_full_pipeline(
        file_bytes=kp_bytes.getvalue(),
        file_name="fresh_msm.xlsx",
        population="MSM",
        period_mode="SEM",
        force_rerun=True,
    )
    assert kp_pipeline_res.total_cohort == 20
    assert kp_pipeline_res.package_paths["master_workbook"].exists()

    # Build fresh AGYW Excel source and process full AYP pipeline into isolated temp paths
    int_path = tmp_path / "Fresh_Int_Tracker.xlsx"
    raw_int = pd.DataFrame(
        {
            "Region": ["WKR", "LER", "NRR", "WKR"],
            "County": ["BUSIA", "KAJIADO", "TURKANA", "KISII"],
            "SR Name": ["MIK", "GEM", "AICHM", "DMVV"],
            "Sub County": ["Teso", "Kajiado North", "Turkana West", "Kitutu"],
            "Ward": ["Ward 1", "Ward 2", "Ward 3", "Ward 4"],
            "Age": [17, 21, 16, 23],
            "Sex": ["Female", "Female", "Female", "Female"],
            "Date of Birth (dd/mm/yyyy)": ["01/05/2008", "01/05/2004", "01/05/2009", "01/05/2002"],
            "Date of Enrolment": ["01/01/2025"] * 4,
            "HIV status at Enrolment": ["Negative"] * 4,
            "PE Name": ["PE 1", "PE 2", "PE 3", "PE 4"],
            "Name of Peer AYP": ["Peer 1", "Peer 2", "Peer 3", "Peer 4"],
            "PrEP Status": ["N-new", "C- continuing", "None", "R- refill"],
            "Tested for HIV": ["Yes", "Yes", "Yes", "No"],
            "HIV Results": ["Negative", "Negative", "Negative", "Known positive"],
            "ART Initiated": ["No", "No", "No", "On art"],
            "Provided with Peer Education": ["Yes"] * 4,
            "Provided other SRH information": ["Yes"] * 4,
            "Counseling on Safe Behaviour": ["Yes"] * 4,
            "STI Screening": ["Yes"] * 4,
            "TB Screened": ["Yes"] * 4,
            "Risk Assesment": ["Yes"] * 4,
            "Number of Condoms Issued": [10, 5, 0, 15],
        }
    )
    with pd.ExcelWriter(str(int_path), engine="openpyxl") as writer:
        pd.DataFrame([["Meta 1"], ["Meta 2"]]).to_excel(writer, sheet_name="Int_Tracker", header=False, index=False)
        raw_int.to_excel(writer, sheet_name="Int_Tracker", startrow=2, index=False)

    ayp_out_dir = tmp_path / "ayp_processed_exports"

    def _isolated_ayp_packager(*args, **kwargs):
        kwargs["output_dir"] = ayp_out_dir
        return build_ayp_reporting_package(*args, **kwargs)

    monkeypatch.setattr("AYP.core.runner.build_ayp_reporting_package", _isolated_ayp_packager)
    clear_ayp_cache()

    ayp_pipeline_res = run_ayp_pipeline(
        int_tracker_source=int_path,
        int_tracker_name=int_path.name,
        force_rerun=True,
    )
    assert ayp_pipeline_res.total_cohort == 4
    assert ayp_pipeline_res.package_paths["flat_summary"].exists()

    clear_pipeline_cache()
    clear_ayp_cache()

    assert _snapshot_dir(paths.latest) == before_tmp
    assert _snapshot_dir(PROD_LATEST_DIR) == before_prod


# ---------------------------------------------------------------------------
# 6. OneDrive sync protects valid published data against defaults/untrusted/older sources
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("dataset", ["KVP", "AGYW"])
def test_06_onedrive_sync_protection_for_dataset(tmp_path: Path, dataset: str) -> None:
    auth_root = tmp_path / "auth_export"
    fake_host_od = tmp_path / "HostOneDrive"
    fake_host_od.mkdir(parents=True)

    # 6a. Host OneDrive auto-detection (onedrive_override_path=None) must be blocked under pytest/non-prod
    with patch("core.powerbi.onedrive.detect_onedrive_root", return_value=fake_host_od):
        dest = resolve_onedrive_destination(
            PowerBISettings(onedrive_override_path=None),
            local_powerbi_root=auth_root / "PowerBI",
        )
        assert dest.usable is False
        assert "disabled" in dest.diagnostic.lower() or "blocked" in dest.diagnostic.lower()

    # 6b. Publish real dataset from auth_root to dedicated OneDrive mirror
    od_mirror = tmp_path / "OfficialOneDrive"
    od_mirror.mkdir(parents=True, exist_ok=True)
    od_settings = _make_settings(od_mirror)
    auth_paths, _ = resolve_powerbi_paths(export_dir=auth_root, powerbi_settings=od_settings)
    if dataset == "KVP":
        pub_auth = publish_kvp_pipeline_result(
            _make_kvp_result(tag="AUTH_REAL", rows=8),
            paths=auth_paths,
            settings=od_settings,
        )
    else:
        pub_auth = publish_agyw_pipeline_result(
            _make_agyw_result(tag="AUTH_REAL", rows=7),
            paths=auth_paths,
            settings=od_settings,
        )
    assert pub_auth.manifest.dataset == dataset
    od_dest = resolve_onedrive_destination(od_settings, local_powerbi_root=auth_paths.root)
    assert od_dest.mirror_dir is not None
    od_latest = od_dest.mirror_dir / "Latest"
    before_od = _snapshot_dir(od_latest)

    # 6c. Attempting to sync from a non-authoritative secondary export root is refused
    other_od = tmp_path / "OtherOD"
    other_od.mkdir(parents=True, exist_ok=True)
    rogue_root = tmp_path / "rogue_export"
    rogue_paths, _ = resolve_powerbi_paths(export_dir=rogue_root, powerbi_settings=od_settings)
    if dataset == "KVP":
        publish_kvp_pipeline_result(
            _make_kvp_result(tag="ROGUE_SMALL", rows=1),
            paths=rogue_paths,
            settings=_make_settings(other_od),
        )
    else:
        publish_agyw_pipeline_result(
            _make_agyw_result(tag="ROGUE_SMALL", rows=1),
            paths=rogue_paths,
            settings=_make_settings(other_od),
        )
    rogue_sync = sync_publication_to_onedrive(
        dataset,
        paths=rogue_paths,
        settings=od_settings,
        process_running_fn=lambda: False,
    )
    assert rogue_sync.status == SYNC_STATUS_FAILED
    assert _snapshot_dir(od_latest) == before_od

    # 6d. Corrupting local Latest/ manifest artifact_kind to "template" is refused before touching OneDrive
    ds_auth_paths = auth_paths.for_dataset(dataset)
    orig_manifest_bytes = ds_auth_paths.latest_manifest.read_bytes()
    manifest_obj = PublicationManifest.model_validate_json(orig_manifest_bytes.decode("utf-8"))
    older_ts = (datetime.now(UTC) - timedelta(days=2)).isoformat()
    tampered = manifest_obj.model_copy(
        update={
            "artifact_kind": "template",
            "publication_timestamp": older_ts,
        }
    )
    ds_auth_paths.latest_manifest.write_text(tampered.model_dump_json(indent=2), encoding="utf-8")
    tampered_sync = sync_publication_to_onedrive(
        dataset,
        paths=auth_paths,
        settings=od_settings,
        process_running_fn=lambda: False,
    )
    assert tampered_sync.status == SYNC_STATUS_FAILED
    assert _snapshot_dir(od_latest) == before_od

    # Restore local manifest and confirm clean re-sync from authoritative root works
    ds_auth_paths.latest_manifest.write_bytes(orig_manifest_bytes)
    ok_sync = sync_publication_to_onedrive(
        dataset,
        paths=auth_paths,
        settings=od_settings,
        process_running_fn=lambda: True,
        shell_probe_fn=lambda _p: ShellSyncProbeResult(
            availability_status="Available on this device",
            storage_provider_state_hex="0x0",
            inferred_state=SYNC_STATUS_SYNCED,
        ),
    )
    assert ok_sync.status == SYNC_STATUS_SYNCED
    after_od = _snapshot_dir(od_latest)
    reg_fn = f"{dataset}_Register.csv"
    sum_fn = f"{dataset}_Summary.xlsx"
    assert after_od[reg_fn][0] == before_od[reg_fn][0]
    assert after_od[sum_fn][0] == before_od[sum_fn][0]


# ---------------------------------------------------------------------------
# 7. Intentional new publication replaces only the relevant dataset
# ---------------------------------------------------------------------------


def test_07_intentional_publication_replaces_only_target_dataset(tmp_path: Path) -> None:
    paths, settings, kvp_v1, agyw_v1 = _publish_pair(tmp_path, kvp_tag="KVP_V1", agyw_tag="AGYW_V1")

    kvp_snap_v1 = {k: v for k, v in _snapshot_dir(paths.latest).items() if k.startswith("KVP_")}
    agyw_snap_v1 = {k: v for k, v in _snapshot_dir(paths.latest).items() if k.startswith("AGYW_")}

    # Intentionally replace KVP only
    kvp_v2 = publish_kvp_pipeline_result(
        _make_kvp_result(tag="KVP_V2", rows=9),
        paths=paths,
        settings=settings,
        allow_replace_existing=True,
        publication_source="dataflow_ui_export",
        replacement_reason="Q2 KVP update",
    )
    assert kvp_v2.manifest.previous_publication_id == kvp_v1.publication_id
    assert kvp_v2.manifest.replacement_reason == "Q2 KVP update"
    assert kvp_v2.manifest.approved_replacement is True

    kvp_snap_v2 = {k: v for k, v in _snapshot_dir(paths.latest).items() if k.startswith("KVP_")}
    agyw_after_kvp = {k: v for k, v in _snapshot_dir(paths.latest).items() if k.startswith("AGYW_")}
    assert kvp_snap_v2 != kvp_snap_v1
    assert agyw_after_kvp == agyw_snap_v1

    # Now intentionally replace AGYW only
    agyw_v2 = publish_agyw_pipeline_result(
        _make_agyw_result(tag="AGYW_V2", rows=7),
        paths=paths,
        settings=settings,
        allow_replace_existing=True,
        publication_source="dataflow_ui_export",
        replacement_reason="Q2 AGYW update",
    )
    assert agyw_v2.manifest.previous_publication_id == agyw_v1.publication_id
    assert agyw_v2.manifest.replacement_reason == "Q2 AGYW update"
    assert agyw_v2.manifest.approved_replacement is True

    kvp_after_agyw = {k: v for k, v in _snapshot_dir(paths.latest).items() if k.startswith("KVP_")}
    agyw_snap_v2 = {k: v for k, v in _snapshot_dir(paths.latest).items() if k.startswith("AGYW_")}
    assert kvp_after_agyw == kvp_snap_v2
    assert agyw_snap_v2 != agyw_snap_v1


# ---------------------------------------------------------------------------
# 8. Historical versions remain intact across replacements
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("dataset", ["KVP", "AGYW"])
def test_08_historical_versions_remain_intact(tmp_path: Path, dataset: str) -> None:
    od_dir = tmp_path / "OneDrive"
    od_dir.mkdir(parents=True, exist_ok=True)
    settings = _make_settings(od_dir, retention=10)
    paths, _ = resolve_powerbi_paths(export_dir=tmp_path, powerbi_settings=settings)

    if dataset == "KVP":
        r1 = publish_kvp_pipeline_result(_make_kvp_result(tag="HIST_1", rows=4), paths=paths, settings=settings)
        r2 = publish_kvp_pipeline_result(_make_kvp_result(tag="HIST_2", rows=6), paths=paths, settings=settings)
    else:
        r1 = publish_agyw_pipeline_result(_make_agyw_result(tag="HIST_1", rows=4), paths=paths, settings=settings)
        r2 = publish_agyw_pipeline_result(_make_agyw_result(tag="HIST_2", rows=6), paths=paths, settings=settings)

    versions = list_historical_publications(dataset, paths=paths)
    version_ids = {v.publication_id for v in versions}
    assert {r1.publication_id, r2.publication_id}.issubset(version_ids)

    for v_id in (r1.publication_id, r2.publication_id):
        rec = verify_historical_version(dataset, v_id, paths=paths)
        assert rec.integrity_valid is True
        assert rec.manifest is not None
        assert rec.manifest.dataset == dataset
        assert rec.manifest.artifact_kind == "published"


# ---------------------------------------------------------------------------
# 9. Failed or unapproved publication preserves previous valid Latest/
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("dataset", ["KVP", "AGYW"])
def test_09_failed_or_unapproved_publication_preserves_latest(
    tmp_path: Path, dataset: str
) -> None:
    paths, settings, v1_kvp, v1_agyw = _publish_pair(tmp_path)
    before_latest = _snapshot_dir(paths.latest)
    v1_manifest = v1_kvp.manifest if dataset == "KVP" else v1_agyw.manifest

    # 9a. Unapproved overwrite (allow_replace_existing=False) fails & keeps Latest intact
    with pytest.raises(PublicationError):
        if dataset == "KVP":
            publish_kvp_pipeline_result(
                _make_kvp_result(tag="UNAPPROVED", rows=2),
                paths=paths,
                settings=settings,
                allow_replace_existing=False,
            )
        else:
            publish_agyw_pipeline_result(
                _make_agyw_result(tag="UNAPPROVED", rows=2),
                paths=paths,
                settings=settings,
                allow_replace_existing=False,
            )
    assert _snapshot_dir(paths.latest) == before_latest

    # 9b. Invalid dataset (0 rows -> ValueError/PowerBIValidationError) fails & keeps Latest intact
    with pytest.raises((PowerBIValidationError, PublicationError, ValueError)):
        if dataset == "KVP":
            publish_kvp_pipeline_result(
                _make_kvp_result(tag="EMPTY", rows=0),
                paths=paths,
                settings=settings,
                allow_replace_existing=True,
            )
        else:
            publish_agyw_pipeline_result(
                _make_agyw_result(tag="EMPTY", rows=0),
                paths=paths,
                settings=settings,
                allow_replace_existing=True,
            )
    assert _snapshot_dir(paths.latest) == before_latest

    # 9c. Mid-commit failure rolls back & preserves previous valid Latest/ byte-for-byte
    ds_paths = paths.for_dataset(dataset)
    valid_reg_copy = tmp_path / f"fail_copy_{dataset}.csv"
    valid_sum_copy = tmp_path / f"fail_copy_{dataset}.xlsx"
    shutil.copy2(ds_paths.latest_register, valid_reg_copy)
    shutil.copy2(ds_paths.latest_summary, valid_sum_copy)

    def _stage_valid_copy(_sd: Path, s_reg: Path, s_sum: Path) -> None:
        shutil.copy2(valid_reg_copy, s_reg)
        shutil.copy2(valid_sum_copy, s_sum)

    call_count = {"n": 0}

    def _boom_replace(src: Path, dst: Path) -> None:
        call_count["n"] += 1
        if call_count["n"] == 2:
            raise OSError("Simulated disk failure mid-commit")
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)

    with pytest.raises(PublicationError):
        publish_staged_files(
            dataset=dataset,
            paths=paths,
            settings=settings,
            population=v1_manifest.population,
            reporting_period="SEM",
            reporting_year=v1_manifest.reporting_year,
            source_processing_session_id="sess_mid_commit_fail",
            register_row_count=v1_manifest.register_row_count,
            summary_dimensions=v1_manifest.summary_dimensions,
            indicator_count=v1_manifest.indicator_count,
            stage_fn=_stage_valid_copy,
            replacer=_boom_replace,
            allow_replace_existing=True,
        )

    after_hashes = {k: v[0] for k, v in _snapshot_dir(paths.latest).items()}
    before_hashes = {k: v[0] for k, v in before_latest.items()}
    assert after_hashes[ds_paths.latest_register.name] == before_hashes[ds_paths.latest_register.name]
    assert after_hashes[ds_paths.latest_summary.name] == before_hashes[ds_paths.latest_summary.name]
    other_prefix = "AGYW_" if dataset == "KVP" else "KVP_"
    for fname, digest in before_hashes.items():
        if fname.startswith(other_prefix):
            assert after_hashes[fname] == digest
    rolled_back_manifest = PublicationManifest.from_file(ds_paths.latest_manifest)
    assert rolled_back_manifest.publication_id == v1_manifest.publication_id
    assert rolled_back_manifest.artifact_kind == "published"
    assert rolled_back_manifest.register_row_count == v1_manifest.register_row_count
    assert rolled_back_manifest.files == v1_manifest.files


# ---------------------------------------------------------------------------
# 10. Recovery never restores default templates over valid publication
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("dataset", ["KVP", "AGYW"])
def test_10_recovery_never_restores_templates_over_publication(
    tmp_path: Path, dataset: str
) -> None:
    paths, settings, kvp_v1, agyw_v1 = _publish_pair(tmp_path)
    expected_real_id = kvp_v1.publication_id if dataset == "KVP" else agyw_v1.publication_id
    before_latest = _snapshot_dir(paths.latest)

    # 10a. While Latest/ is valid, recovery reports already_valid and writes nothing
    rec_valid = recover_missing_or_corrupted_latest(dataset, paths=paths, settings=settings)
    assert rec_valid.action_taken == "already_valid"
    assert _snapshot_dir(paths.latest) == before_latest

    # 10b. Inject a bogus "template" snapshot with a newer folder timestamp into Historical/
    ds_paths = paths.for_dataset(dataset)
    real_hist_dir = ds_paths.historical_dir / expected_real_id
    fake_tmpl_id = "20991231T235959Z_tmpl9999"
    fake_hist_dir = ds_paths.historical_dir / fake_tmpl_id
    shutil.copytree(real_hist_dir, fake_hist_dir)

    tmpl_manifest_path = fake_hist_dir / ds_paths.latest_manifest.name
    tmpl_manifest = PublicationManifest.model_validate_json(tmpl_manifest_path.read_text(encoding="utf-8"))
    fake_manifest = tmpl_manifest.model_copy(
        update={
            "publication_id": fake_tmpl_id,
            "publication_timestamp": "2099-12-31T23:59:59+00:00",
            "artifact_kind": "template",
            "publication_source": "default_template",
        }
    )
    tmpl_manifest_path.write_text(fake_manifest.model_dump_json(indent=2), encoding="utf-8")

    # Even explicit manual restore of the template snapshot must be refused
    with pytest.raises((PublicationError, ValueError)):
        restore_historical_publication(dataset, fake_tmpl_id, paths=paths, settings=settings)
    assert _snapshot_dir(paths.latest) == before_latest

    # 10c. Simulate accidental deletion of Latest register: recovery skips template snapshot
    # and restores ONLY the verified real publication!
    ds_paths.latest_register.unlink()
    rec_corrupt = recover_missing_or_corrupted_latest(dataset, paths=paths, settings=settings)
    assert rec_corrupt.action_taken == "recovered_from_history"
    assert rec_corrupt.restored_publication_id == expected_real_id

    restored_manifest = PublicationManifest.model_validate_json(
        ds_paths.latest_manifest.read_text(encoding="utf-8")
    )
    assert restored_manifest.publication_id == expected_real_id
    assert restored_manifest.artifact_kind == "published"
