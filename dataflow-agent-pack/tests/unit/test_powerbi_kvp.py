"""Phase 2 unit and integration tests for Consolidated KVP Power BI publication."""

from __future__ import annotations

from types import SimpleNamespace
from pathlib import Path

import openpyxl
import pandas as pd
import pytest

from core.config_models import PowerBISettings
from core.powerbi import (
    PowerBIValidationError,
    PublicationManifest,
    check_kvp_publish_readiness,
    get_kvp_publication_status,
    publish_kvp_pipeline_result,
    resolve_powerbi_paths,
    validate_kvp_cross_file,
    validate_kvp_register_csv,
    validate_kvp_summary_excel,
)
from reporting.template_manager import get_template_manager


def _make_mock_kvp_result(
    population: str = "CONSOLIDATED",
    period_mode: str = "SEM",
    rows: int = 3,
    cohort_override: int | None = None,
) -> SimpleNamespace:
    reg_df = pd.DataFrame(
        {
            "county": ["KAJIADO", "MOMBASA", "KISUMU"][:rows],
            "sr_name": ["HOYMAS", "AMKENI", "MAAYGO"][:rows],
            "region": ["LER", "COR", "WKR"][:rows],
            "key_vulnerable_population_type": ["MSM", "FSW", "PWID"][:rows],
            "age_sex_group": ["20-24_M", "20-24_F", "25+_M"][:rows],
            "peer_educator_code": ["PE01", "PE02", "PE03"][:rows],
        }
    )

    layout = get_template_manager().get_layout_for("CONSOLIDATED", "SEM")
    sum_data: dict[str, list] = {}
    for col in layout.all_columns:
        if col == "county":
            sum_data[col] = ["KAJIADO"]
        elif col == "sr_name":
            sum_data[col] = ["HOYMAS"]
        elif col == "region":
            sum_data[col] = ["LER"]
        elif col == "key_vulnerable_population_type":
            sum_data[col] = ["MSM"]
        elif col == "TotalCohort":
            sum_data[col] = [cohort_override if cohort_override is not None else rows]
        elif col == "20-24":
            sum_data[col] = [rows]
        elif col in ("Below 15", "15-19", "25+"):
            sum_data[col] = [0]
        else:
            sum_data[col] = [1]
    sum_df = pd.DataFrame(sum_data)

    return SimpleNamespace(
        population=population,
        period_mode=period_mode,
        cleaned_register=reg_df,
        summary_df=sum_df,
        input_file_hash="hash_session_kvp_001",
        package_paths={},
        display_analytics={"mask_identifiers": False},
        critical_dqa_count=0,
    )


@pytest.mark.parametrize("pop", ["FSW", "MSM", "PWID", "TG", "VP"])
def test_kvp_readiness_rejects_individual_typologies(pop: str) -> None:
    res = _make_mock_kvp_result(population=pop, period_mode="SEM")
    report = check_kvp_publish_readiness(res)
    assert not report.ready
    assert any("Consolidated KVP" in r for r in report.reasons)


@pytest.mark.parametrize("period", ["Q1", "Q2"])
def test_kvp_readiness_rejects_non_sem_periods(period: str) -> None:
    res = _make_mock_kvp_result(population="CONSOLIDATED", period_mode=period)
    report = check_kvp_publish_readiness(res)
    assert not report.ready
    assert any("SEM" in r for r in report.reasons)


def test_publish_kvp_pipeline_result_end_to_end(tmp_path: Path) -> None:
    od_dir = tmp_path / "OneDrive"
    od_dir.mkdir()
    settings = PowerBISettings(onedrive_override_path=str(od_dir), onedrive_poll_interval_seconds=0.1)
    paths, _ = resolve_powerbi_paths(export_dir=tmp_path, powerbi_settings=settings)
    res = _make_mock_kvp_result()

    pub = publish_kvp_pipeline_result(
        res,
        paths=paths,
        settings=settings,
        reporting_year=2026,
    )

    ds_paths = paths.for_dataset("KVP")
    assert ds_paths.latest_register.is_file()
    assert ds_paths.latest_summary.is_file()
    assert ds_paths.latest_manifest.is_file()
    assert (ds_paths.historical_dir / pub.publication_id / "KVP_Register.csv").is_file()
    assert (ds_paths.historical_dir / pub.publication_id / "KVP_Summary.xlsx").is_file()

    # Verify flat single-header-row Power BI summary structure
    from core.powerbi import KVP_POWERBI_SUMMARY_COLUMNS

    wb = openpyxl.load_workbook(ds_paths.latest_summary, read_only=False)
    assert "CONSOLIDATED_Summary" in wb.sheetnames
    ws = wb["CONSOLIDATED_Summary"]
    assert len(ws.merged_cells.ranges) == 0
    rows = list(ws.iter_rows(values_only=True))
    assert list(rows[0]) == list(KVP_POWERBI_SUMMARY_COLUMNS)
    assert len(rows) == 2
    wb.close()

    manifest = PublicationManifest.from_file(ds_paths.latest_manifest)
    assert manifest.dataset == "KVP"
    assert manifest.reporting_period == "SEM"
    assert manifest.register_row_count == 3
    assert manifest.source_processing_session_id == "hash_session_kvp_001"

    status = get_kvp_publication_status(paths=paths)
    assert status["has_latest"] is True
    assert status["manifest"].publication_id == pub.publication_id


def test_kvp_validators_reject_invalid_schemas_and_cross_file_mismatch(tmp_path: Path) -> None:
    bad_csv = tmp_path / "bad.csv"
    bad_csv.write_text("county,sr_name\nKAJIADO,HOYMAS\n", encoding="utf-8")
    with pytest.raises(PowerBIValidationError):
        validate_kvp_register_csv(bad_csv)

    bad_xlsx = tmp_path / "bad.xlsx"
    wb = openpyxl.Workbook()
    wb.active.title = "WrongSheet"
    wb.save(bad_xlsx)
    wb.close()
    with pytest.raises(PowerBIValidationError):
        validate_kvp_summary_excel(bad_xlsx)

    mismatch_res = _make_mock_kvp_result(rows=3, cohort_override=99)
    with pytest.raises(PowerBIValidationError):
        validate_kvp_cross_file(
            mismatch_res.cleaned_register,
            mismatch_res.summary_df,
            session_id="sess",
            population="CONSOLIDATED",
            period_mode="SEM",
        )


def test_kvp_allows_duplicate_uics_without_readiness_warning() -> None:
    dup_res = _make_mock_kvp_result(rows=3, cohort_override=2)
    readiness = check_kvp_publish_readiness(dup_res)
    assert readiness.ready is True
    assert not any("duplicate" in w.lower() for w in readiness.warnings)
    validate_kvp_cross_file(
        dup_res.cleaned_register,
        dup_res.summary_df,
        session_id="sess",
        population="CONSOLIDATED",
        period_mode="SEM",
    )


def test_kvp_publish_drops_duplicate_uics_from_exported_csv(tmp_path: Path) -> None:
    od_dir = tmp_path / "OneDrive"
    od_dir.mkdir()
    settings = PowerBISettings(onedrive_override_path=str(od_dir), onedrive_poll_interval_seconds=0.1)
    paths, _ = resolve_powerbi_paths(export_dir=tmp_path, powerbi_settings=settings)
    dup_res = _make_mock_kvp_result(rows=3, cohort_override=2)
    dup_res.cleaned_register["kp_vp_unique_identifier_code"] = ["UIC-001", "uic-001 ", "UIC-002"]

    pub = publish_kvp_pipeline_result(dup_res, paths=paths, settings=settings, reporting_year=2026)
    published_df = pd.read_csv(paths.for_dataset("KVP").latest_register)
    assert len(published_df) == 2
    assert pub.manifest.register_row_count == 2
