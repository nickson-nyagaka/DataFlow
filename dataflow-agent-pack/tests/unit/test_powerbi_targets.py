"""Phase 4 unit and integration tests for independent KVP & AGYW targets management."""

from __future__ import annotations

import io
from pathlib import Path

import openpyxl
import pytest

from core.config_models import PowerBISettings
from core.powerbi import (
    TARGETS_REQUIRED_COLUMNS,
    TargetsValidationError,
    ensure_targets_template,
    get_targets_status,
    load_active_targets_dataframe,
    resolve_powerbi_paths,
    upload_targets_workbook,
    validate_targets_workbook,
)


def _build_targets_bytes(sheet_name: str, headers: list[str], rows: list[list]) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = sheet_name
    ws.append(headers)
    for r in rows:
        ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    wb.close()
    return buf.getvalue()


def test_reference_targets_workbooks_validate_successfully() -> None:
    ref_kvp = Path("reference/TARGETS KVP.xlsx")
    ref_agyw = Path("reference/TARGETS AGYW.xlsx")
    if ref_kvp.exists():
        res_kvp = validate_targets_workbook(ref_kvp, "KVP")
        assert res_kvp.sheet_name == "kvp_tag"
        assert res_kvp.row_count == 90
    if ref_agyw.exists():
        res_agyw = validate_targets_workbook(ref_agyw, "AGYW")
        assert res_agyw.sheet_name == "AGYW TAG"
        assert res_agyw.row_count == 5


def test_templates_and_independent_upload_with_no_historical_backups(tmp_path: Path) -> None:
    paths, _ = resolve_powerbi_paths(export_dir=tmp_path, powerbi_settings=PowerBISettings())
    kvp_tmpl = ensure_targets_template("KVP", paths=paths)
    agyw_tmpl = ensure_targets_template("AGYW", paths=paths)
    assert kvp_tmpl.name == "KVP_Targets_Template.xlsx" and kvp_tmpl.is_file()
    assert agyw_tmpl.name == "AGYW_Targets_Template.xlsx" and agyw_tmpl.is_file()

    kvp_bytes = _build_targets_bytes(
        "kvp_tag",
        list(TARGETS_REQUIRED_COLUMNS),
        [["LER", "KAJIADO", "HOYMAS", "MSM", 100, 90, 40]],
    )
    res_kvp = upload_targets_workbook("KVP", kvp_bytes, paths=paths)
    assert res_kvp.active_path == paths.targets / "KVP_Targets.xlsx"
    assert res_kvp.active_path.is_file()

    agyw_bytes = _build_targets_bytes(
        "AGYW TAG",
        list(TARGETS_REQUIRED_COLUMNS),
        [["NRR", "TURKANA", "AICHM", "AGYW", 500, 450, 100]],
    )
    res_agyw = upload_targets_workbook("AGYW", agyw_bytes, paths=paths)
    assert res_agyw.active_path == paths.targets / "AGYW_Targets.xlsx"
    assert res_agyw.active_path.is_file()

    # No historical backups created in Targets/
    targets_files = {p.name for p in paths.targets.iterdir() if p.is_file()}
    assert targets_files == {"KVP_Targets.xlsx", "AGYW_Targets.xlsx"}

    status = get_targets_status("KVP", paths=paths)
    assert status["valid"] is True
    assert status["row_count"] == 1


def test_invalid_targets_upload_rejected_and_preserves_active_workbook(tmp_path: Path) -> None:
    paths, _ = resolve_powerbi_paths(export_dir=tmp_path, powerbi_settings=PowerBISettings())

    valid_bytes = _build_targets_bytes(
        "kvp_tag",
        list(TARGETS_REQUIRED_COLUMNS),
        [["LER", "KAJIADO", "HOYMAS", "MSM", 1144, 1087, 423]],
    )
    upload_targets_workbook("KVP", valid_bytes, paths=paths)
    active_path = paths.targets / "KVP_Targets.xlsx"
    original_bytes = active_path.read_bytes()

    # 1. Wrong sheet name
    bad_sheet = _build_targets_bytes(
        "WrongSheet",
        list(TARGETS_REQUIRED_COLUMNS),
        [["LER", "KAJIADO", "HOYMAS", "MSM", 10, 10, 10]],
    )
    with pytest.raises(TargetsValidationError):
        upload_targets_workbook("KVP", bad_sheet, paths=paths)
    assert active_path.read_bytes() == original_bytes

    # 2. Negative target value
    bad_val = _build_targets_bytes(
        "kvp_tag",
        list(TARGETS_REQUIRED_COLUMNS),
        [["LER", "KAJIADO", "HOYMAS", "MSM", -5, 10, 10]],
    )
    with pytest.raises(TargetsValidationError):
        upload_targets_workbook("KVP", bad_val, paths=paths)
    assert active_path.read_bytes() == original_bytes

    # 3. Wrong column order
    bad_cols = _build_targets_bytes(
        "kvp_tag",
        list(reversed(TARGETS_REQUIRED_COLUMNS)),
        [[10, 10, 10, "MSM", "HOYMAS", "KAJIADO", "LER"]],
    )
    with pytest.raises(TargetsValidationError):
        upload_targets_workbook("KVP", bad_cols, paths=paths)
    assert active_path.read_bytes() == original_bytes

    # 4. Non-finite float value
    bad_nan = _build_targets_bytes(
        "kvp_tag",
        list(TARGETS_REQUIRED_COLUMNS),
        [["LER", "KAJIADO", "HOYMAS", "MSM", float("nan"), 10, 10]],
    )
    with pytest.raises(TargetsValidationError):
        upload_targets_workbook("KVP", bad_nan, paths=paths)
    assert active_path.read_bytes() == original_bytes


def test_targets_template_refresh_onedrive_mirror_and_preview_totals(tmp_path: Path) -> None:
    export_dir = tmp_path / "exports"
    od_dir = tmp_path / "OneDrive"
    od_dir.mkdir()
    settings = PowerBISettings(onedrive_override_path=str(od_dir), onedrive_poll_interval_seconds=0.1)
    paths, _ = resolve_powerbi_paths(export_dir=export_dir, powerbi_settings=settings)
    paths.ensure_directories()

    # Stale cached template should refresh automatically from reference/
    ref_kvp = Path("reference/TARGETS KVP.xlsx")
    if ref_kvp.exists():
        stale = paths.for_dataset("KVP").targets_template
        stale.write_bytes(b"stale-template")
        refreshed = ensure_targets_template("KVP", paths=paths)
        assert refreshed.read_bytes() == ref_kvp.read_bytes()

    # Uploading with sync_onedrive=True saves locally and mirrors to OneDrive/Targets/
    kvp_bytes = _build_targets_bytes(
        "kvp_tag",
        list(TARGETS_REQUIRED_COLUMNS),
        [
            ["LER", "KAJIADO", "HOYMAS", "MSM", 100, 90, 40],
            ["COR", "MOMBASA", "AMKENI", "FSW", 200, 180, 75],
        ],
    )
    res = upload_targets_workbook(
        "KVP",
        kvp_bytes,
        paths=paths,
        settings=settings,
        sync_onedrive=True,
    )
    assert res.active_path == paths.targets / "KVP_Targets.xlsx"
    assert (od_dir / "DataFlow_PowerBI" / "Targets" / "KVP_Targets.xlsx").is_file()

    status = get_targets_status("KVP", paths=paths)
    assert status["valid"] is True
    assert status["row_count"] == 2
    assert status["totals"] == {"DP_Target": 300, "HTS_Target": 270, "PrEP_Target": 115}

    preview_df = load_active_targets_dataframe("KVP", paths=paths)
    assert len(preview_df) == 2
    assert int(preview_df["DP_Target"].sum()) == 300
