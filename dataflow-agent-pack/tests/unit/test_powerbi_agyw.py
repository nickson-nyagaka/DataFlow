"""Phase 3 unit and integration tests for AGYW Power BI publication and KVP/AGYW concurrency."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import openpyxl
import pandas as pd
import pytest

from core.config_models import PowerBISettings
from core.powerbi import (
    PowerBIValidationError,
    PublicationManifest,
    check_agyw_publish_readiness,
    get_agyw_publication_status,
    publish_agyw_pipeline_result,
    publish_kvp_pipeline_result,
    resolve_powerbi_paths,
    validate_agyw_cross_file,
    validate_agyw_register_csv,
    validate_agyw_summary_excel,
)
from tests.unit.test_powerbi_kvp import _make_mock_kvp_result


def _make_mock_agyw_result(
    period_mode: str = "SEM",
    rows: int = 3,
    cohort_override: int | None = None,
) -> SimpleNamespace:
    reg_df = pd.DataFrame(
        {
            "county": ["KAJIADO", "KISII", "TURKANA"][:rows],
            "sr_name": ["GEM", "DMVV", "AICHM"][:rows],
            "region": ["LER", "WKR", "NRR"][:rows],
            "pe_name": ["PE_A", "PE_B", "PE_C"][:rows],
            "name_of_peer_ayp": ["PEER_1", "PEER_2", "PEER_3"][:rows],
        }
    )

    sum_df = pd.DataFrame(
        {
            "County": ["KAJIADO", "KISII"],
            "SR Name": ["GEM", "DMVV"],
            "Region": ["LER", "WKR"],
            "TotalCohort": [cohort_override if cohort_override is not None else 2, 1][:2]
            if cohort_override is None
            else [cohort_override, 0],
            "TotalPE": [1, 1],
            "15-19": [1, 1],
            "20-24": [1, 0],
            "25+": [0, 0],
            "HTS": [2, 1],
            "PREP": [1, 0],
            "DefinedPackage": [2, 1],
            "New_ART": [0, 0],
            "Current_On_ART": [0, 0],
            "TestedPositive": [0, 0],
            "TestedNegative": [2, 1],
            "TotalPositive": [0, 0],
            "STI_Screened": [2, 1],
            "TB_Screened": [2, 1],
            "SRHinfo": [2, 1],
            "SafeBehavior": [2, 1],
            "PeerEducation": [2, 1],
            "Received_condom": [1, 1],
        }
    )

    return SimpleNamespace(
        period_mode=period_mode,
        cleaned_int_tracker=reg_df,
        flat_summary_df=sum_df,
        int_tracker_hash="hash_session_agyw_001",
        package_paths={},
        critical_dqa_count=0,
    )


def test_agyw_readiness_rejects_non_sem() -> None:
    res = _make_mock_agyw_result(period_mode="Q1")
    report = check_agyw_publish_readiness(res)
    assert not report.ready
    assert any("SEM" in r for r in report.reasons)


def test_publish_agyw_pipeline_result_end_to_end(tmp_path: Path) -> None:
    od_dir = tmp_path / "OneDrive"
    od_dir.mkdir()
    settings = PowerBISettings(onedrive_override_path=str(od_dir), onedrive_poll_interval_seconds=0.1)
    paths, _ = resolve_powerbi_paths(export_dir=tmp_path, powerbi_settings=settings)
    res = _make_mock_agyw_result(rows=3)

    pub = publish_agyw_pipeline_result(res, paths=paths, settings=settings, reporting_year=2026)

    ds_paths = paths.for_dataset("AGYW")
    assert ds_paths.latest_register.is_file()
    assert ds_paths.latest_summary.is_file()
    assert ds_paths.latest_manifest.is_file()
    assert (ds_paths.historical_dir / pub.publication_id / "AGYW_Register.csv").is_file()
    assert (ds_paths.historical_dir / pub.publication_id / "AGYW_Summary.xlsx").is_file()

    from core.powerbi import AGYW_POWERBI_SUMMARY_COLUMNS

    wb = openpyxl.load_workbook(ds_paths.latest_summary, read_only=False)
    assert "Sheet1" in wb.sheetnames
    ws = wb["Sheet1"]
    assert len(ws.merged_cells.ranges) == 0
    rows = list(ws.iter_rows(values_only=True))
    assert list(rows[0]) == list(AGYW_POWERBI_SUMMARY_COLUMNS)
    assert len(rows) == 3
    wb.close()

    manifest = PublicationManifest.from_file(ds_paths.latest_manifest)
    assert manifest.dataset == "AGYW"
    assert manifest.reporting_period == "SEM"
    assert manifest.register_row_count == 3

    status = get_agyw_publication_status(paths=paths)
    assert status["has_latest"] is True
    assert status["manifest"].publication_id == pub.publication_id


def test_concurrent_kvp_and_agyw_publication_succeeds_independently(tmp_path: Path) -> None:
    od_dir = tmp_path / "OneDrive"
    od_dir.mkdir()
    settings = PowerBISettings(onedrive_override_path=str(od_dir), onedrive_poll_interval_seconds=0.1)
    paths, _ = resolve_powerbi_paths(export_dir=tmp_path, powerbi_settings=settings)
    kvp_res = _make_mock_kvp_result()
    agyw_res = _make_mock_agyw_result()

    with ThreadPoolExecutor(max_workers=2) as pool:
        f_kvp = pool.submit(publish_kvp_pipeline_result, kvp_res, paths=paths, settings=settings)
        f_agyw = pool.submit(publish_agyw_pipeline_result, agyw_res, paths=paths, settings=settings)
        pub_kvp = f_kvp.result()
        pub_agyw = f_agyw.result()

    assert pub_kvp.dataset == "KVP"
    assert pub_agyw.dataset == "AGYW"
    assert paths.for_dataset("KVP").latest_manifest.is_file()
    assert paths.for_dataset("AGYW").latest_manifest.is_file()


def test_agyw_validators_reject_invalid_schemas_and_mismatch(tmp_path: Path) -> None:
    bad_csv = tmp_path / "bad_agyw.csv"
    bad_csv.write_text("county,sr_name\nKAJIADO,GEM\n", encoding="utf-8")
    with pytest.raises(PowerBIValidationError):
        validate_agyw_register_csv(bad_csv)

    bad_xlsx = tmp_path / "bad_agyw.xlsx"
    wb = openpyxl.Workbook()
    wb.active.title = "NotSheet1"
    wb.save(bad_xlsx)
    wb.close()
    with pytest.raises(PowerBIValidationError):
        validate_agyw_summary_excel(bad_xlsx)

    mismatch_res = _make_mock_agyw_result(rows=3, cohort_override=99)
    with pytest.raises(PowerBIValidationError):
        validate_agyw_cross_file(
            mismatch_res.cleaned_int_tracker,
            mismatch_res.flat_summary_df,
            session_id="sess",
            period_mode="SEM",
        )
