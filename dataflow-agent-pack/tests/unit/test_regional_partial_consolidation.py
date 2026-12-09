"""Tests for regional partial-typology KP consolidation (2 to 5 selected typologies)."""

from __future__ import annotations

import io
from pathlib import Path
from typing import Any

import openpyxl
import pytest
from streamlit.testing.v1 import AppTest

from core.config_models import PowerBISettings
from core.consolidation import (
    CANONICAL_REGISTER_HEADERS,
    CONSOLIDATION_TYPOLOGIES,
    EXPECTED_KPLHIV_COLUMNS,
    EXPECTED_REGISTER_COLUMNS,
    build_consolidated_file_label,
    consolidate_kp_workbooks,
    validate_consolidation_workbooks,
)
from core.powerbi import check_kvp_publish_readiness, publish_kvp_pipeline_result, resolve_powerbi_paths
from core.runner import run_consolidated_pipeline
from core.template_schema import KPLHIV_HEADERS
from core.workflow_manager import WorkflowStage
from reporting.workbook_validator import validate_summary_workbook

_ROOT = Path(__file__).resolve().parents[2]


def _make_reg_row(
    uic: str,
    typology: str,
    sex: str,
    age: int,
    *,
    region: str = "WKR",
    sr_name: str = "MIK",
    county: str = "KISUMU",
    hiv_res: str = "Negative",
    condoms: int = 8,
    nsp: int | None = None,
) -> list[Any]:
    row: list[Any] = [None] * EXPECTED_REGISTER_COLUMNS
    row[0] = region
    row[1] = sr_name
    row[2] = county
    row[3] = "SUB1"
    row[4] = "WARD1"
    row[5] = "HOTSPOT1"
    row[6] = f"CLIENT {uic}"
    row[7] = "0712345678"
    row[8] = uic
    row[9] = typology
    row[10] = "1998-01-01"
    row[11] = age
    row[12] = sex
    row[13] = "2026-01-10"
    row[14] = "2026-01-10"
    row[15] = "Negative"
    row[16] = ""
    row[17] = "Peer Ed"
    row[18] = "PE-01"

    base_q1 = 19
    row[base_q1 + 0] = "Yes"
    row[base_q1 + 2] = hiv_res
    row[base_q1 + 6] = "Yes"
    row[base_q1 + 16] = condoms
    if nsp is not None:
        row[base_q1 + 20] = nsp
    row[base_q1 + 30] = "Yes"
    row[base_q1 + 37] = "Initiated"
    return row


def _make_kpl_row(
    uic: str,
    typology: str,
    vl_raw: Any,
    *,
    sex: str = "F",
    region: str = "WKR",
    sr_name: str = "MIK",
    county: str = "KISUMU",
) -> list[Any]:
    row: list[Any] = [None] * EXPECTED_KPLHIV_COLUMNS
    row[0] = region
    row[1] = uic
    row[2] = sr_name
    row[3] = county
    row[4] = "SUB1"
    row[5] = "PE-01"
    row[6] = "1234567890"
    row[7] = sex
    row[8] = typology
    row[54] = vl_raw
    return row


def _build_wb_bytes(
    reg_headers: list[str],
    reg_rows: list[list[Any]],
    kpl_headers: list[str],
    kpl_rows: list[list[Any]],
) -> bytes:
    wb = openpyxl.Workbook()
    ws_reg = wb.active
    assert ws_reg is not None
    ws_reg.title = "Register"
    ws_reg.append(["TITLE"] + [None] * (len(reg_headers) - 1))
    ws_reg.append(["SUB"] + [None] * (len(reg_headers) - 1))
    ws_reg.append(reg_headers)
    for r in reg_rows:
        ws_reg.append(r)

    ws_kpl = wb.create_sheet("KPLHIV")
    ws_kpl.append(["TITLE"] + [None] * (len(kpl_headers) - 1))
    ws_kpl.append(["SUB"] + [None] * (len(kpl_headers) - 1))
    ws_kpl.append(kpl_headers)
    for r in kpl_rows:
        ws_kpl.append(r)

    buf = io.BytesIO()
    wb.save(buf)
    wb.close()
    return buf.getvalue()


def _build_regional_workbooks() -> dict[str, tuple[str, bytes]]:
    tg_kpl_headers = list(KPLHIV_HEADERS)
    tg_kpl_headers[29] = "GC7 (June2026 ART STATUS)"
    tg_kpl_headers[67:71] = ["Q5", "Q6", "Q7", "Q8"]

    return {
        "FSW": (
            "WKR_FSW.xlsx",
            _build_wb_bytes(
                CANONICAL_REGISTER_HEADERS,
                [_make_reg_row("FSW-R1", "FSW", "F", 24)],
                KPLHIV_HEADERS,
                [_make_kpl_row("FSW-R1", "FSW", "LDL", sex="F")],
            ),
        ),
        "MSM": (
            "WKR_MSM.xlsx",
            _build_wb_bytes(
                CANONICAL_REGISTER_HEADERS,
                [_make_reg_row("MSM-R1", "MSM", "M", 22)],
                KPLHIV_HEADERS,
                [_make_kpl_row("MSM-R1", "MSM", 500, sex="M")],
            ),
        ),
        "TG": (
            "WKR_TG.xlsx",
            _build_wb_bytes(
                CANONICAL_REGISTER_HEADERS,
                [_make_reg_row("TG-R1", "TG", "F", 26, nsp=42)],
                tg_kpl_headers,
                [_make_kpl_row("TG-R1", "TG", "<200", sex="F")],
            ),
        ),
    }


def test_file_label_formatting_for_full_vs_partial_consolidation() -> None:
    assert build_consolidated_file_label(list(CONSOLIDATION_TYPOLOGIES)) == "CONSOLIDATED"
    assert build_consolidated_file_label(["TG", "FSW", "MSM"]) == "CONSOLIDATED_FSW_MSM_TG"
    assert build_consolidated_file_label(["FSW", "VP"]) == "CONSOLIDATED_FSW_VP"


def test_partial_validation_accepts_2_to_4_typologies_and_rejects_under_2() -> None:
    wbs = _build_regional_workbooks()

    # 3 selected typologies (FSW, MSM, TG) without PWID or VP
    report_3 = validate_consolidation_workbooks(
        wbs, selected_typologies=["FSW", "MSM", "TG"]
    )
    assert report_3.all_uploaded is True
    assert report_3.all_passed is True
    assert report_3.selected_typologies == ["FSW", "MSM", "TG"]
    assert report_3.omitted_typologies == ["PWID", "VP"]
    assert len(report_3.validation_table_rows) == 3

    # Omitted selected_typologies argument auto-detects uploaded subset >= 2
    report_auto = validate_consolidation_workbooks({"FSW": wbs["FSW"], "TG": wbs["TG"]})
    assert report_auto.all_passed is True
    assert report_auto.selected_typologies == ["FSW", "TG"]

    # Missing file for one selected typology fails
    report_missing_sel = validate_consolidation_workbooks(
        {"FSW": wbs["FSW"], "MSM": wbs["MSM"]},
        selected_typologies=["FSW", "MSM", "TG"],
    )
    assert report_missing_sel.all_uploaded is False
    assert report_missing_sel.all_passed is False

    # Single typology violates minimum 2 requirement
    report_single = validate_consolidation_workbooks(
        {"FSW": wbs["FSW"]}, selected_typologies=["FSW"]
    )
    assert report_single.all_passed is False
    assert any("At least 2" in r for r in report_single.blocking_reasons)

    # Verify direct backend API rejects < 2 typologies cleanly with ConsolidationValidationError
    from core.consolidation import ConsolidationValidationError

    with pytest.raises(ConsolidationValidationError):
        consolidate_kp_workbooks({"FSW": wbs["FSW"]})


def test_consolidate_without_pwid_or_vp_and_run_pipeline_outputs(tmp_path: Path) -> None:
    wbs = _build_regional_workbooks()
    subset = {"FSW": wbs["FSW"], "TG": wbs["TG"]}

    reg_df, kpl_df, audit = consolidate_kp_workbooks(subset, selected_typologies=["FSW", "TG"])
    assert len(reg_df) == 2
    assert len(kpl_df) == 2
    assert audit.included_typologies == ["FSW", "TG"]
    assert audit.omitted_typologies == ["MSM", "PWID", "VP"]
    assert list(audit.to_dataframe()["Source Typology"]) == ["FSW", "TG", "TOTAL / CONSOLIDATED"]

    res = run_consolidated_pipeline(
        files_by_typology=subset,
        selected_typologies=["FSW", "TG"],
        period_mode="SEM",
        force_rerun=True,
        output_dir=tmp_path / "exports",
    )
    assert res.population == "CONSOLIDATED"
    assert res.processing_mode == "CONSOLIDATED"
    assert res.input_file_name == "CONSOLIDATED_KP (FSW, TG)"
    assert res.total_cohort == 2
    assert res.active_kplhiv == 2

    # Non-PWID NSP columns remain zeroed per standard Consolidated schema
    assert int(res.summary_df["NSP_SEM"].sum()) == 0
    assert int(res.summary_df["total_nsp_SEM"].sum()) == 0
    assert int(res.summary_df["DefinedPackage_SEM"].sum()) == 2

    master_wb = res.package_paths["master_workbook"]
    summary_wb = res.package_paths["summary_workbook"]
    zip_pkg = res.package_paths["zip_package"]
    assert master_wb.name == "DATAFLOW_Master_CONSOLIDATED_FSW_TG_SEM.xlsx"
    assert summary_wb.name == "01_Summary_CONSOLIDATED_FSW_TG_SEM.xlsx"
    assert zip_pkg.name == "DATAFLOW_Package_CONSOLIDATED_FSW_TG_SEM.zip"

    wb_check = validate_summary_workbook(
        summary_wb, population="CONSOLIDATED", period_mode="SEM", reference_df=res.summary_df
    )
    assert wb_check.is_valid, f"Summary workbook validation issues: {wb_check.issues}"

    # Power BI readiness allows regional subset cleanly with informational notice
    readiness = check_kvp_publish_readiness(res)
    assert readiness.ready is True
    assert readiness.included_typologies == ["FSW", "TG"]
    assert any("FSW, TG" in note for note in readiness.notices)

    pbi_paths, pbi_settings = resolve_powerbi_paths(
        export_dir=tmp_path / "exports",
        powerbi_settings=PowerBISettings(
            onedrive_override_path=str(tmp_path / "onedrive_mock"),
            onedrive_sync_timeout_seconds=1,
        ),
    )
    (tmp_path / "onedrive_mock").mkdir(parents=True, exist_ok=True)
    pub_res = publish_kvp_pipeline_result(res, paths=pbi_paths, settings=pbi_settings)
    assert pub_res.manifest.register_row_count == 2


def test_upload_ui_regional_checkbox_selection_and_validation() -> None:
    wbs = _build_regional_workbooks()

    at = AppTest.from_file(str(_ROOT / "ui" / "upload.py"), default_timeout=20)
    at.run()
    assert not at.exception

    # Switch to Consolidated Mode
    at.button(key="btn_kp_mode_consolidated").click().run()
    assert not at.exception

    # Default selects all 5 typologies -> untick PWID & VP so only 3 remain
    at.checkbox(key="cons_sel_PWID").set_value(False).run()
    at.checkbox(key="cons_sel_VP").set_value(False).run()
    assert not at.exception
    assert at.session_state["consolidated_selected_typologies"] == ["FSW", "MSM", "TG"]
    assert any("**Active Regional Typologies (3/5):** `FSW, MSM, TG`" in c.value for c in at.caption)

    # Supply the 3 uploaded files (plus an unticked VP file that must be ignored)
    at.session_state["consolidated_uploads"] = {
        "FSW": wbs["FSW"],
        "MSM": wbs["MSM"],
        "TG": wbs["TG"],
        "VP": wbs["TG"],  # unticked; should NOT block or enter validation table
    }
    at.run()
    assert not at.exception
    assert at.session_state["workflow_stage"] == WorkflowStage.UPLOADED
    assert at.session_state["uploaded_file_name"] == "CONSOLIDATED_KP (FSW, MSM, TG)"
    assert any("All 3 selected KP workbooks passed strict structural validation" in s.value for s in at.success)
    proceed_btns = [b for b in at.button if b.key == "btn_proceed_cons_unlocked"]
    assert len(proceed_btns) == 1
    assert not proceed_btns[0].disabled

    # Unchecking down to 1 typology locks proceed button with guidance
    at.checkbox(key="cons_sel_MSM").set_value(False).run()
    at.checkbox(key="cons_sel_TG").set_value(False).run()
    assert not at.exception
    assert any("At least" in w.value or "Select at least **2 KP typologies**" in w.value for w in at.warning)
    locked_btns = [b for b in at.button if b.key == "btn_proceed_cons_locked_min"]
    assert len(locked_btns) == 1
    assert locked_btns[0].disabled


def test_processing_and_exports_ui_handle_regional_subset(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Processing & Export Reports UI handle 2-typology regional consolidation cleanly."""
    wbs = _build_regional_workbooks()
    subset = {"FSW": wbs["FSW"], "TG": wbs["TG"]}

    # Verify processing page recognizes 2-typology regional consolidation as ready
    at_proc = AppTest.from_file(str(_ROOT / "ui" / "processing.py"), default_timeout=20)
    at_proc.session_state["workflow_stage"] = WorkflowStage.UPLOADED
    at_proc.session_state["kp_processing_mode"] = "CONSOLIDATED"
    at_proc.session_state["consolidated_selected_typologies"] = ["FSW", "TG"]
    at_proc.session_state["consolidated_uploads"] = subset
    at_proc.session_state["population"] = "CONSOLIDATED"
    at_proc.session_state["period_mode"] = "SEM"
    at_proc.run()
    assert not at_proc.exception
    assert not any("No active cohort register" in w.value for w in at_proc.warning)
    assert any("CONSOLIDATED_KP (FSW, TG)" in m.value for m in at_proc.markdown)

    # Verify exports page displays subset label and Power BI subset notice
    res = run_consolidated_pipeline(
        files_by_typology=subset,
        selected_typologies=["FSW", "TG"],
        period_mode="SEM",
        force_rerun=True,
        output_dir=tmp_path / "exports",
    )
    at_exp = AppTest.from_file(str(_ROOT / "ui" / "exports.py"), default_timeout=20)
    at_exp.session_state["workflow_stage"] = WorkflowStage.ANALYTICS_VIEWED
    at_exp.session_state["pipeline_result"] = res
    at_exp.session_state["block_on_critical"] = False
    at_exp.session_state["mask_identifiers"] = False
    at_exp.run()
    assert not at_exp.exception
    assert any("CONSOLIDATED_FSW_TG" in info.value for info in at_exp.info)
    assert any("Regional Subset Consolidated Publication (2/5 typologies): FSW, TG" in info.value for info in at_exp.info)

