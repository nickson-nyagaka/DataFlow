"""Tests verifying exact user-requested Power BI flat summary schemas (KVP 66 cols & AGYW 23 cols).

Verifies:
1. KVP Power BI Summary (`CONSOLIDATED_Summary`, 66 cols) and AGYW Power BI Summary (`Sheet1`, 23 cols)
   match exact requested column names, order, 1 header row, zero merged cells, and no TOTAL footer row.
2. Exact numerical equivalence against trusted consolidated KVP and AYP calculations
   (including client-level SEM rules, AGYW `ON_ART`, and PWID NSP gating).
3. Strict isolation: DataFlow's existing grouped Service Summary exports remain completely unchanged.
4. Validators reject grouped headers, merged cells, duplicate columns, and TOTAL rows.
5. UI summary preview renders inside Power BI sections collapsed by default (`expanded=False`).
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import openpyxl
import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from AYP.core.runner import clear_ayp_cache, run_ayp_pipeline
from AYP.reporting.package_builder import build_ayp_reporting_package
from core.config_models import PowerBISettings
from core.consolidation import CANONICAL_REGISTER_HEADERS, CONSOLIDATION_TYPOLOGIES
from core.powerbi import (
    AGYW_POWERBI_SUMMARY_COLUMNS,
    KVP_POWERBI_SUMMARY_COLUMNS,
    PowerBIValidationError,
    build_agyw_powerbi_summary_df,
    build_kvp_powerbi_summary_df,
    load_published_summary_preview,
    publish_agyw_pipeline_result,
    publish_kvp_pipeline_result,
    resolve_powerbi_paths,
    validate_agyw_summary_excel,
    validate_kvp_summary_excel,
)
from core.runner import clear_pipeline_cache, run_consolidated_pipeline
from core.template_schema import KPLHIV_HEADERS
from core.workflow_manager import WorkflowStage
from tests.integration.test_kp_consolidation import (
    _build_workbook_bytes,
    _make_blank_register_row,
    _make_kplhiv_row,
    _set_month_services,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]

EXPECTED_KVP_COLUMNS = [
    "region", "sr_name", "county", "key_vulnerable_population_type",
    "Below 15", "15-19", "20-24", "25+", "TotalCohort",
    "HTSQ1", "HTSQ2", "HTS_SEM", "HTS_SEM_ANY",
    "HTS_Negative", "HTS_Negative_Q2", "HTS_Negative_SEM",
    "HTS_Positive", "HTS_Positive_Q2", "Total_KPLHIV", "Suppressed", "HTS_Positive_SEM",
    "DefinedPackage_Q1", "DefinedPackage_Q2", "DefinedPackage_SEM",
    "TestedPositive_Q1", "TestedPositive_Q2", "TestedPositive_SEM",
    "New_on_ART", "New_on_ART_Q2", "New_on_ART_SEM",
    "CurrentArt_Q1", "CurrentArt_Q2", "CurrentArt_SEM",
    "ReceivedCondom_Q1", "ReceivedCondom_Q2", "ReceivedCondom_SEM",
    "STISCREENEDQ_1", "STISCREENEDQ_2", "STI_SCREENED_SEM",
    "STIDiagnosid_Q1", "STI_DIAGNOSED_Q2", "STI_DIAGNOSED_SEM",
    "STItreated_Q1", "STI_TREATED_Q2", "STI_TREATED_SEM",
    "TB_SCREENED_Q1", "TB_SCREENED_Q2", "TB_SCREENED_SEM",
    "PeerEducation_Q1", "PeerEducation_Q2", "PeerEducation_SEM",
    "HE_RRC_Q1", "HE_RRC_Q2", "HE_RRC_SEM",
    "PREP_Q1", "PREP_Q2", "PREP_SEM",
    "NSP_Q1", "NSP_Q2", "NSP_SEM",
    "total_condoms_Q1", "total_condoms_Q2", "total_condoms_SEM",
    "total_nsp_Q1", "total_nsp_Q2", "total_nsp_SEM",
]

EXPECTED_AGYW_COLUMNS = [
    "index", "county", "sr_name", "region",
    "TotalCohort", "TotalPE", "New_ART", "ON_ART", "TotalPositive",
    "HTS", "STI_Screened", "TB_Screened", "SRHinfo", "SafeBehavior",
    "PeerEducation", "Received_condom", "PREP", "DefinedPackage",
    "Total_PLHIV", "ONART", "Suppressed", "Contacted", "Visited",
]


def _read_excel_sheet(path: Path, sheet_name: str) -> tuple[list[tuple], int]:
    wb = openpyxl.load_workbook(path, read_only=False, data_only=False)
    try:
        ws = wb[sheet_name]
        merged_count = len(ws.merged_cells.ranges)
        rows = [
            row
            for row in ws.iter_rows(values_only=True)
            if any(v is not None and str(v).strip() != "" for v in row)
        ]
        return rows, merged_count
    finally:
        wb.close()


def test_kvp_flat_summary_schema_and_end_to_end_equivalence(tmp_path: Path, monkeypatch) -> None:
    """Publishes 5-typology KVP dataset and verifies exact 66-col Power BI parity + Service Summary isolation."""
    assert list(KVP_POWERBI_SUMMARY_COLUMNS) == EXPECTED_KVP_COLUMNS
    assert len(EXPECTED_KVP_COLUMNS) == 66

    reg_by_typ: dict[str, list[list]] = {t: [] for t in CONSOLIDATION_TYPOLOGIES}
    kpl_by_typ: dict[str, list[list]] = {t: [] for t in CONSOLIDATION_TYPOLOGIES}

    # FSW client 1 (Q1 only + HIV Positive -> ART) and client 2 (Q1 + Q2 SEM dedup check)
    r_fsw1 = _make_blank_register_row("UIC-FSW-1", "FSW", "Female", 22, region="COR", sr_name="AMKENI", county="MOMBASA")
    _set_month_services(
        r_fsw1, 0,
        peer_ed="Yes", hiv_res="Positive", on_art="Yes", tb_screened="Yes",
        condoms=30, nsp=5, sti_screened="Yes", sti_diag="Yes", sti_treat="Yes",
        prep_status="Initiated", rrc="Yes",
    )
    r_fsw2 = _make_blank_register_row("UIC-FSW-2", "FSW", "Female", 27, region="COR", sr_name="AMKENI", county="MOMBASA")
    _set_month_services(
        r_fsw2, 1,
        peer_ed="Yes", hiv_res="Negative", tb_screened="Yes",
        condoms=20, sti_screened="Yes", sti_diag="No", prep_status="Refill", rrc="No",
    )
    _set_month_services(
        r_fsw2, 4,
        peer_ed="Yes", hiv_res="Negative", tb_screened="Yes",
        condoms=15, sti_screened="Yes", sti_diag="Yes", sti_treat="Yes", prep_status="Refill", rrc="Yes",
    )
    reg_by_typ["FSW"] = [r_fsw1, r_fsw2]
    kpl_by_typ["FSW"] = [_make_kplhiv_row("UIC-FSW-1", "FSW", "LDL", region="COR", sr_name="AMKENI", county="MOMBASA")]

    r_msm = _make_blank_register_row("UIC-MSM-1", "MSM", "Male", 24, region="LER", sr_name="HOYMAS", county="KAJIADO")
    _set_month_services(
        r_msm, 3,
        peer_ed="Yes", hiv_res="Negative", tb_screened="Yes", condoms=40,
        sti_screened="Yes", prep_status="Initiated", rrc="Yes",
    )
    reg_by_typ["MSM"] = [r_msm]
    kpl_by_typ["MSM"] = [_make_kplhiv_row("UIC-MSM-K1", "MSM", "2500", sex="M", region="LER", sr_name="HOYMAS", county="KAJIADO")]

    r_pwid = _make_blank_register_row("UIC-PWID-1", "PWID", "Male", 30, region="COR", sr_name="RCT", county="KILIFI")
    _set_month_services(r_pwid, 0, hiv_res="Negative", tb_screened="Yes", condoms=10, nsp=25, sti_screened="Yes", rrc="Yes")
    _set_month_services(r_pwid, 5, hiv_res="Negative", tb_screened="Yes", condoms=15, nsp=35, sti_screened="No", rrc="Yes")
    reg_by_typ["PWID"] = [r_pwid]
    kpl_by_typ["PWID"] = [_make_kplhiv_row("UIC-PWID-K1", "PWID", "<LDL", sex="M", region="COR", sr_name="RCT", county="KILIFI")]

    r_tg = _make_blank_register_row("UIC-TG-1", "TG", "Female", 19, region="NER", sr_name="SAPTA", county="NAIROBI")
    _set_month_services(r_tg, 2, hiv_res="Negative", sti_screened="Yes", tb_screened="Yes", condoms=12, peer_ed="Yes")
    reg_by_typ["TG"] = [r_tg]
    kpl_by_typ["TG"] = [_make_kplhiv_row("UIC-TG-K1", "TG", "500", region="NER", sr_name="SAPTA", county="NAIROBI")]

    r_vp = _make_blank_register_row("UIC-VP-1", "VP", "Female", 14, region="WKR", sr_name="MIK", county="KISUMU")
    _set_month_services(r_vp, 4, hiv_res="Negative", sti_screened="Yes", tb_screened="Yes", condoms=8, peer_ed="Yes")
    reg_by_typ["VP"] = [r_vp]
    kpl_by_typ["VP"] = [_make_kplhiv_row("UIC-VP-K1", "VP", "900", region="WKR", sr_name="MIK", county="KISUMU")]

    files_by_typ = {
        typ: (
            f"{typ}.xlsx",
            _build_workbook_bytes(CANONICAL_REGISTER_HEADERS, reg_by_typ[typ], list(KPLHIV_HEADERS), kpl_by_typ[typ]),
        )
        for typ in CONSOLIDATION_TYPOLOGIES
    }

    svc_out = tmp_path / "svc_exports"
    monkeypatch.setattr("core.runner.RUN_METADATA_PATH", tmp_path / "run_metadata.json")
    clear_pipeline_cache()

    res = run_consolidated_pipeline(
        files_by_typology=files_by_typ,
        period_mode="SEM",
        force_rerun=True,
        output_dir=svc_out,
    )

    od_dir = tmp_path / "OneDrive"
    od_dir.mkdir()
    settings = PowerBISettings(onedrive_override_path=str(od_dir), onedrive_poll_interval_seconds=0.1)
    pbi_paths, _ = resolve_powerbi_paths(export_dir=tmp_path / "pbi_root", powerbi_settings=settings)

    pub = publish_kvp_pipeline_result(res, paths=pbi_paths, settings=settings, reporting_year=2026)
    pbi_sum_path = pbi_paths.for_dataset("KVP").latest_summary
    rows, merged_count = _read_excel_sheet(pbi_sum_path, "CONSOLIDATED_Summary")

    # 1. Exact 1 header row, 0 merged cells, exact 66 columns & order, no TOTAL row
    assert merged_count == 0
    headers = [str(c) for c in rows[0]]
    assert headers == EXPECTED_KVP_COLUMNS
    assert len(rows) == len(res.precomputed_analytics["final_summary"]) + 1
    assert not any(str(r[0] or "").strip().upper() == "TOTAL" for r in rows[1:])

    # 2. Numerical parity against precomputed trusted analytics
    flat_df = pd.DataFrame([r[:len(headers)] for r in rows[1:]], columns=headers)
    expected_flat = build_kvp_powerbi_summary_df(res)
    pd.testing.assert_frame_equal(flat_df, expected_flat, check_dtype=False)

    fsw_row = flat_df[flat_df["key_vulnerable_population_type"] == "FSW"].iloc[0]
    assert int(fsw_row["TotalCohort"]) == 2
    assert int(fsw_row["STISCREENEDQ_1"]) == 2
    assert int(fsw_row["STISCREENEDQ_2"]) == 1
    assert int(fsw_row["STI_SCREENED_SEM"]) == 2
    assert int(fsw_row["NSP_Q1"]) == 0
    assert int(fsw_row["total_nsp_SEM"]) == 0

    pwid_row = flat_df[flat_df["key_vulnerable_population_type"] == "PWID"].iloc[0]
    assert int(pwid_row["NSP_Q1"]) == 1
    assert int(pwid_row["NSP_Q2"]) == 1
    assert int(pwid_row["NSP_SEM"]) == 1
    assert int(pwid_row["total_nsp_Q1"]) == 25
    assert int(pwid_row["total_nsp_Q2"]) == 35
    assert int(pwid_row["total_nsp_SEM"]) == 60

    assert pub.manifest.summary_dimensions == {"rows": len(flat_df), "columns": 66}
    assert pub.manifest.indicator_count == 62

    # 3. Normal Service Summary export MUST remain untouched (grouped 2-row + TOTAL)
    svc_rows, svc_merged = _read_excel_sheet(res.package_paths["summary_workbook"], "CONSOLIDATED_Summary")
    assert svc_merged > 0
    assert "STI SCREENING" in [str(x or "") for x in svc_rows[0]]
    assert str(svc_rows[-1][0]).strip().upper() == "TOTAL"

    clear_pipeline_cache()


def test_agyw_flat_summary_schema_and_end_to_end_equivalence(tmp_path: Path, monkeypatch) -> None:
    """Tests AGYW exact 23-col Power BI summary parity + normal Summary_AGYW isolation."""
    assert list(AGYW_POWERBI_SUMMARY_COLUMNS) == EXPECTED_AGYW_COLUMNS
    assert len(EXPECTED_AGYW_COLUMNS) == 23

    int_df = pd.DataFrame(
        {
            "Region": ["LER", "LER", "LER", "WKR"],
            "County": ["KAJIADO", "KAJIADO", "KAJIADO", "BUSIA"],
            "SR Name": ["GEM", "GEM", "GEM", "MIK"],
            "Sub County": ["Kajiado North", "Kajiado North", "Kajiado North", "Teso"],
            "Ward": ["Ward 1", "Ward 1", "Ward 1", "Ward 2"],
            "Age": [14, 18, 22, 26],
            "Sex": ["Female", "Female", "Female", "Female"],
            "Date of Birth (dd/mm/yyyy)": ["01/01/2011", "01/01/2007", "01/01/2003", "01/01/1999"],
            "Date of Enrolment": ["15/07/2025", "10/11/2025", "20/08/2025", "05/12/2025"],
            "HIV status at Enrolment": ["Negative", "Negative", "Known Positive", "Negative"],
            "PE Name": ["PE_A", "PE_A", "PE_B", "PE_C"],
            "Name of Peer AYP": ["P1", "P2", "P3", "P4"],
            "PrEP Status": ["N-new", "C- continuing", "None", "R- refill"],
            "Tested for HIV": ["Yes", "Yes", "No", "Yes"],
            "HIV Results": ["Negative", "Positive", "Known positive", "Negative"],
            "ART Initiated": ["No", "Yes", "On art", "No"],
            "Provided with Peer Education": ["Yes", "Yes", "Yes", "Yes"],
            "Provided other SRH information": ["Yes", "Yes", "Yes", "Yes"],
            "Counseling on Safe Behaviour": ["Yes", "Yes", "Yes", "Yes"],
            "STI Screening": ["Yes", "No", "Yes", "Yes"],
            "TB Screened": ["Yes", "Yes", "Yes", "Yes"],
            "Risk Assesment": ["Yes", "Yes", "Yes", "Yes"],
            "Number of Condoms Issued": [10, 0, 5, 20],
        }
    )

    plhiv_df = pd.DataFrame(
        {
            "Region": ["LER", "LER"],
            "County": ["KAJIADO", "KAJIADO"],
            "SR Name": ["GEM", "GEM"],
            "Sub County": ["Kajiado North", "Kajiado North"],
            "Ward": ["Ward 1", "Ward 1"],
            "CCC Number": ["CCC-001", "CCC-002"],
            "Name of Client": ["C1", "C2"],
            "Age": [18, 22],
            "Sex": ["Female", "Female"],
            "Baseline Viral Load": ["LDL", "2500"],
            "Contacted": ["No", "No"],
            "Visited": ["Yes", "No"],
            "Defaulter Tracing Status": ["On art", "On art"],
            "Contacted.1": ["Yes", "Yes"],
            "Visited.1": ["No", "No"],
            "Defaulter Tracing Status.1": ["On art", "On art"],
        }
    )

    int_path = tmp_path / "Int_Tracker.xlsx"
    plhiv_path = tmp_path / "AYPLHIV.xlsx"
    with pd.ExcelWriter(str(int_path), engine="openpyxl") as w:
        pd.DataFrame([["M1"], ["M2"]]).to_excel(w, sheet_name="Int_Tracker", header=False, index=False)
        int_df.to_excel(w, sheet_name="Int_Tracker", startrow=2, index=False)
    with pd.ExcelWriter(str(plhiv_path), engine="openpyxl") as w:
        pd.DataFrame([["M1"]]).to_excel(w, sheet_name="AYPLHIV", header=False, index=False)
        plhiv_df.to_excel(w, sheet_name="AYPLHIV", startrow=1, index=False)

    svc_out = tmp_path / "ayp_svc_exports"
    monkeypatch.setattr(
        "AYP.core.runner.build_ayp_reporting_package",
        lambda *a, **kw: build_ayp_reporting_package(*a, **{**kw, "output_dir": svc_out}),
    )
    clear_ayp_cache()

    res = run_ayp_pipeline(
        int_tracker_source=int_path,
        int_tracker_name=int_path.name,
        ayplhiv_source=plhiv_path,
        ayplhiv_tracker_name=plhiv_path.name,
        force_rerun=True,
    )

    od_dir = tmp_path / "OneDrive"
    od_dir.mkdir()
    settings = PowerBISettings(onedrive_override_path=str(od_dir), onedrive_poll_interval_seconds=0.1)
    pbi_paths, _ = resolve_powerbi_paths(export_dir=tmp_path / "pbi_root", powerbi_settings=settings)

    pub = publish_agyw_pipeline_result(res, paths=pbi_paths, settings=settings, reporting_year=2026)
    pbi_sum_path = pbi_paths.for_dataset("AGYW").latest_summary
    rows, merged_count = _read_excel_sheet(pbi_sum_path, "Sheet1")

    # 1. Exact 1 header row, 0 merged cells, exact 23 columns & order, no TOTAL row
    assert merged_count == 0
    headers = [str(c) for c in rows[0]]
    assert headers == EXPECTED_AGYW_COLUMNS
    assert len(rows) == len(res.flat_summary_df) + 1
    assert not any(str(r[0] or "").strip().upper() == "TOTAL" for r in rows[1:])

    flat_df = pd.DataFrame([r[:len(headers)] for r in rows[1:]], columns=headers)
    expected_flat = build_agyw_powerbi_summary_df(res)
    pd.testing.assert_frame_equal(flat_df, expected_flat, check_dtype=False)
    assert list(flat_df["index"].astype(int)) == list(range(len(flat_df)))

    kaj_row = flat_df[flat_df["county"] == "KAJIADO"].iloc[0]
    assert int(kaj_row["TotalCohort"]) == 3
    assert int(kaj_row["TotalPE"]) == 2
    assert int(kaj_row["New_ART"]) == 1
    assert int(kaj_row["ON_ART"]) == 2  # New_ART (1) + Current_On_ART (1)
    assert int(kaj_row["TotalPositive"]) == 2
    assert int(kaj_row["HTS"]) == 2
    assert int(kaj_row["STI_Screened"]) == 2
    assert int(kaj_row["DefinedPackage"]) == 2
    assert int(kaj_row["Total_PLHIV"]) == 2
    assert int(kaj_row["ONART"]) == 2
    assert int(kaj_row["Suppressed"]) == 1
    assert int(kaj_row["Contacted"]) == 2
    assert int(kaj_row["Visited"]) == 1

    # Exact parity against flat_summary_df across all rows
    src_aligned = res.flat_summary_df.sort_values(["County", "SR Name", "Region"]).reset_index(drop=True)
    assert list(flat_df["ON_ART"].astype(int)) == list(
        (src_aligned["New_ART"] + src_aligned["Current_On_ART"]).astype(int)
    )
    for col in (
        "TotalCohort", "TotalPE", "New_ART", "TotalPositive", "HTS",
        "STI_Screened", "TB_Screened", "SRHinfo", "SafeBehavior",
        "PeerEducation", "Received_condom", "PREP", "DefinedPackage",
        "Total_PLHIV", "ONART", "Suppressed", "Contacted", "Visited",
    ):
        assert list(flat_df[col].astype(int)) == list(src_aligned[col].astype(int))

    assert pub.manifest.summary_dimensions == {"rows": len(flat_df), "columns": 23}
    assert pub.manifest.indicator_count == 19

    # 3. Existing Summary_AGYW Service Summary MUST remain untouched (grouped Row 1 headers + TOTAL row)
    svc_rows, svc_merged = _read_excel_sheet(res.package_paths["flat_summary"], "Sheet1")
    assert svc_merged > 0
    assert str(svc_rows[0][0]).strip().upper() == "DEMOGRAPHICS"
    assert str(svc_rows[-1][0]).strip().upper() == "TOTAL"

    clear_ayp_cache()


def test_validators_reject_grouped_headers_merged_cells_duplicates_and_totals(tmp_path: Path) -> None:
    grouped_kvp = tmp_path / "grouped_kvp.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "CONSOLIDATED_Summary"
    ws.merge_cells("A1:B1")
    ws.append(["REGION", None] + list(KVP_POWERBI_SUMMARY_COLUMNS[2:]))
    ws.append(["LER", "HOYMAS"] + [0] * (len(KVP_POWERBI_SUMMARY_COLUMNS) - 2))
    wb.save(grouped_kvp)
    wb.close()
    with pytest.raises(PowerBIValidationError):
        validate_kvp_summary_excel(grouped_kvp)

    total_agyw = tmp_path / "total_agyw.xlsx"
    wb2 = openpyxl.Workbook()
    ws2 = wb2.active
    ws2.title = "Sheet1"
    ws2.append(list(AGYW_POWERBI_SUMMARY_COLUMNS))
    ws2.append([0, "KAJIADO", "GEM", "LER"] + [1] * (len(AGYW_POWERBI_SUMMARY_COLUMNS) - 4))
    ws2.append(["TOTAL", None, None, None] + [1] * (len(AGYW_POWERBI_SUMMARY_COLUMNS) - 4))
    wb2.save(total_agyw)
    wb2.close()
    with pytest.raises(PowerBIValidationError):
        validate_agyw_summary_excel(total_agyw)

    dup_kvp = tmp_path / "dup_kvp.xlsx"
    wb3 = openpyxl.Workbook()
    ws3 = wb3.active
    ws3.title = "CONSOLIDATED_Summary"
    cols_dup = list(KVP_POWERBI_SUMMARY_COLUMNS)
    cols_dup[-1] = "STI_SCREENED_SEM"
    ws3.append(cols_dup)
    ws3.append(["LER", "HOYMAS", "KAJIADO", "MSM"] + [0] * (len(cols_dup) - 4))
    wb3.save(dup_kvp)
    wb3.close()
    with pytest.raises(PowerBIValidationError):
        validate_kvp_summary_excel(dup_kvp)


def test_ui_powerbi_summary_preview_collapsed_by_default(tmp_path: Path) -> None:
    """Verifies preview loader & collapsed-by-default UI expanders for KVP and AGYW."""
    from tests.unit.test_powerbi_agyw import _make_mock_agyw_result
    from tests.unit.test_powerbi_kvp import _make_mock_kvp_result
    from tests.unit.test_ui import _build_test_pipeline_result

    od_dir = tmp_path / "OneDrive"
    od_dir.mkdir()
    settings = PowerBISettings(onedrive_override_path=str(od_dir), onedrive_poll_interval_seconds=0.1)
    pbi_paths, _ = resolve_powerbi_paths(export_dir=tmp_path, powerbi_settings=settings)

    publish_kvp_pipeline_result(_make_mock_kvp_result(), paths=pbi_paths, settings=settings)
    publish_agyw_pipeline_result(_make_mock_agyw_result(), paths=pbi_paths, settings=settings)

    kvp_prev, kvp_meta = load_published_summary_preview("KVP", paths=pbi_paths)
    agyw_prev, agyw_meta = load_published_summary_preview("AGYW", paths=pbi_paths)
    assert kvp_meta["format"] == "flat_wide" and kvp_meta["header_rows"] == 1
    assert agyw_meta["format"] == "flat_wide" and agyw_meta["header_rows"] == 1
    assert list(kvp_prev.columns) == EXPECTED_KVP_COLUMNS
    assert list(agyw_prev.columns) == EXPECTED_AGYW_COLUMNS

    kp_ui_res = _build_test_pipeline_result(tmp_path)
    with patch("core.powerbi.config.resolve_powerbi_paths", return_value=(pbi_paths, settings)), patch(
        "ui.powerbi_widgets.resolve_powerbi_paths", return_value=(pbi_paths, settings)
    ):
        at_kp = AppTest.from_file(str(PROJECT_ROOT / "ui" / "exports.py"), default_timeout=20)
        at_kp.session_state["workflow_stage"] = WorkflowStage.ANALYTICS_VIEWED
        at_kp.session_state["pipeline_result"] = kp_ui_res
        at_kp.run()
        assert not at_kp.exception
        kvp_expanders = [e for e in at_kp.expander if "Preview Published KVP Power BI Summary" in e.label]
        assert len(kvp_expanders) == 1
        assert kvp_expanders[0].proto.expanded is False

        ayp_mock_res = _make_mock_agyw_result()
        ayp_mock_res.package_paths = {
            "flat_summary": tmp_path / "missing_flat.xlsx",
            "agyw_pivot": tmp_path / "missing_pivot.xlsx",
        }
        at_ayp = AppTest.from_file(str(PROJECT_ROOT / "AYP" / "ui" / "exports.py"), default_timeout=20)
        at_ayp.session_state["ayp_workflow_stage"] = WorkflowStage.ANALYTICS_VIEWED
        at_ayp.session_state["ayp_pipeline_result"] = ayp_mock_res
        at_ayp.run()
        assert not at_ayp.exception
        agyw_expanders = [e for e in at_ayp.expander if "Preview Published AGYW Power BI Summary" in e.label]
        assert len(agyw_expanders) == 1
        assert agyw_expanders[0].proto.expanded is False


def test_real_reference_agyw_workbooks_flat_summary_equivalence(tmp_path: Path, monkeypatch) -> None:
    """If reference AGYW trackers are present, verifies real 39,095-row 23-column parity."""
    ref_int = PROJECT_ROOT / "reference" / "KRCS AGYW DP JUL-DEC 2025 FINAL.xlsb"
    ref_plhiv = PROJECT_ROOT / "reference" / "Consolidated AYPLHIV Tracker_July to Dec 2025.xlsx"
    if not ref_int.is_file() or not ref_plhiv.is_file():
        pytest.skip("Reference AGYW workbooks not present.")

    svc_out = tmp_path / "ref_ayp_svc"
    monkeypatch.setattr(
        "AYP.core.runner.build_ayp_reporting_package",
        lambda *a, **kw: build_ayp_reporting_package(*a, **{**kw, "output_dir": svc_out}),
    )
    clear_ayp_cache()

    res = run_ayp_pipeline(
        int_tracker_source=ref_int,
        int_tracker_name=ref_int.name,
        ayplhiv_source=ref_plhiv,
        ayplhiv_tracker_name=ref_plhiv.name,
        force_rerun=True,
    )
    flat_df = build_agyw_powerbi_summary_df(res)
    assert list(flat_df.columns) == EXPECTED_AGYW_COLUMNS
    assert int(flat_df["TotalCohort"].sum()) == 39095
    assert int(flat_df["ON_ART"].sum()) == int((res.flat_summary_df["New_ART"] + res.flat_summary_df["Current_On_ART"]).sum())
    for col in (
        "TotalCohort", "TotalPE", "New_ART", "TotalPositive", "HTS",
        "STI_Screened", "TB_Screened", "SRHinfo", "SafeBehavior",
        "PeerEducation", "Received_condom", "PREP", "DefinedPackage",
        "Total_PLHIV", "ONART", "Suppressed", "Contacted", "Visited",
    ):
        assert int(flat_df[col].sum()) == int(res.flat_summary_df[col].sum())

    clear_ayp_cache()
