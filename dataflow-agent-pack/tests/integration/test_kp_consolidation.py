"""Comprehensive integration tests for Multi-Typology KP Consolidation Mode.

Covers:
1. Five-dataset upload & strict 337/72 structural validation (valid, bad col counts,
   header mismatches/duplicates with 337 cols, missing sheets).
2. Consolidation engine provenance preservation (_source_typology, FFX/TRU preservation)
   and exact record-count reconciliation (raw - blank = retained == consolidated).
3. Faithful OPTMIZED_MERGING.ipynb Cell 19/22/23/26 parity across synthetic 5-typology
   fixtures and real reference workbooks (PWID & TG).
4. PWID NSP requirement vs non-PWID exemption, Q1/Q2/SEM, HTS & PrEP, and
   PLHIV 'Known positive' pathway.
5. Analytics vs Excel export exact parity across Q1, Q2, and SEM.
6. New Session (reset_session) cleanup of all consolidation state and temp files.
"""

from __future__ import annotations

import io
from pathlib import Path
from typing import Any

import openpyxl
import pandas as pd
import pytest

from analytics.consolidated import run_consolidated_analytics
from analytics.display_summary import compute_display_analytics
from core.consolidation import (
    CANONICAL_REGISTER_HEADERS,
    CONSOLIDATION_TYPOLOGIES,
    EXPECTED_KPLHIV_COLUMNS,
    EXPECTED_REGISTER_COLUMNS,
    consolidate_kp_workbooks,
    validate_consolidation_workbooks,
)
from core.runner import run_consolidated_pipeline
from core.template_schema import KPLHIV_HEADERS
from reporting.summary_builder import build_export_summary
from reporting.workbook_validator import validate_summary_workbook
from ui.session import init_session_state, reset_session


def _make_blank_register_row(
    uic: str,
    typology: str,
    sex: str,
    age: int,
    region: str = "COR",
    sr_name: str = "HAPA KENYA KWALE",
    county: str = "TANA-RIVER",
    pe_code: str = "PE-01",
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
    row[10] = "1995-01-01"
    row[11] = age
    row[12] = sex
    row[13] = "2026-01-10"
    row[14] = "2026-01-10"
    row[15] = "Negative"
    row[16] = ""
    row[17] = "Peer Ed"
    row[18] = pe_code
    return row


def _set_month_services(
    row: list[Any],
    month_idx: int,
    *,
    peer_ed: str | None = None,
    hiv_res: str | None = None,
    on_art: str | None = None,
    art_outcome: str | None = None,
    tb_screened: str | None = None,
    condoms: int | None = None,
    nsp: int | None = None,
    sti_screened: str | None = None,
    sti_diag: str | None = None,
    sti_treat: str | None = None,
    prep_status: str | None = None,
    rrc: str | None = None,
) -> None:
    """Sets encounter columns inside month block `month_idx` (0..5)."""
    base = 19 + month_idx * 53
    if peer_ed is not None:
        row[base + 0] = peer_ed
    if hiv_res is not None:
        row[base + 2] = hiv_res
    if on_art is not None:
        row[base + 4] = on_art
    if art_outcome is not None:
        row[base + 5] = art_outcome
    if tb_screened is not None:
        row[base + 6] = tb_screened
    if condoms is not None:
        row[base + 16] = condoms
    if nsp is not None:
        row[base + 20] = nsp
    if sti_screened is not None:
        row[base + 30] = sti_screened
    if sti_diag is not None:
        row[base + 31] = sti_diag
    if sti_treat is not None:
        row[base + 32] = sti_treat
    if prep_status is not None:
        row[base + 37] = prep_status
    if rrc is not None:
        row[base + 46] = rrc


def _make_kplhiv_row(
    uic: str,
    typology: str,
    vl_raw: Any,
    sex: str = "F",
    region: str = "COR",
    sr_name: str = "HAPA KENYA KWALE",
    county: str = "TANA-RIVER",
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


def _build_workbook_bytes(
    reg_headers: list[str],
    reg_rows: list[list[Any]],
    kpl_headers: list[str],
    kpl_rows: list[list[Any]],
    *,
    reg_sheet_name: str = "Register",
    kpl_sheet_name: str = "KPLHIV",
    include_reg_sheet: bool = True,
    include_kpl_sheet: bool = True,
) -> bytes:
    wb = openpyxl.Workbook()
    ws0 = wb.active
    first_used = False

    if include_reg_sheet:
        ws_reg = ws0
        ws_reg.title = reg_sheet_name
        first_used = True
        ws_reg.append(["TITLE"] + [None] * max(0, len(reg_headers) - 1))
        ws_reg.append(["SUB"] + [None] * max(0, len(reg_headers) - 1))
        ws_reg.append(reg_headers)
        for r in reg_rows:
            ws_reg.append(r)

    if include_kpl_sheet:
        ws_kpl = wb.create_sheet(kpl_sheet_name) if first_used else ws0
        ws_kpl.title = kpl_sheet_name
        first_used = True
        ws_kpl.append(["TITLE"] + [None] * max(0, len(kpl_headers) - 1))
        ws_kpl.append(["SUB"] + [None] * max(0, len(kpl_headers) - 1))
        ws_kpl.append(kpl_headers)
        for r in kpl_rows:
            ws_kpl.append(r)

    if not first_used:
        ws0.title = "Empty"

    buf = io.BytesIO()
    wb.save(buf)
    wb.close()
    return buf.getvalue()


def _build_valid_five_typology_bundle() -> dict[str, tuple[str, bytes]]:
    """Creates a realistic, deterministic 5-workbook bundle matching 337/72 schemas."""
    # FSW workbook: 2 FSW + 1 FFX (Fisherfolk -> FFX provenance test) + 1 blank row
    fsw_r1 = _make_blank_register_row("FSW-001", "FSW", "F", 23)
    _set_month_services(
        fsw_r1, 0,
        hiv_res="Negative", sti_screened="Yes", tb_screened="Yes",
        condoms=10, peer_ed="Yes", prep_status="Initiated",
    )  # Q1 DP=1, HTS=1, PrEP=1
    fsw_r2 = _make_blank_register_row("FSW-002", "FSW", "F", 28)
    _set_month_services(
        fsw_r2, 3,
        hiv_res="Positive", on_art="Yes", sti_screened="Yes", sti_diag="Yes",
        sti_treat="Yes", tb_screened="Yes", condoms=5, rrc="Yes",
    )  # Q2 DP=1, HTS_Pos=1, New_on_ART=1
    fsw_r3 = _make_blank_register_row("FFX-001", "Fisherfolk", "F", 26)
    _set_month_services(
        fsw_r3, 1,
        hiv_res="Known positive", sti_screened="Yes", tb_screened="Yes",
        condoms=4, peer_ed="Yes",
    )  # Q1 PLHIVService=1 -> DP=1 (Known positive exact case)
    fsw_blank = [None] * EXPECTED_REGISTER_COLUMNS
    fsw_kpl = [
        _make_kplhiv_row("FSW-002", "FSW", "LDL", sex="F"),       # suppressed
        _make_kplhiv_row("FFX-001", "Fisherfolk", 450, sex="F"), # < 1000 -> suppressed in Cell 22!
    ]

    # MSM workbook (uses sheet name 'MSM' just like Cell 3!)
    msm_r1 = _make_blank_register_row("MSM-001", "MSM", "M", 21, region="NBI", sr_name="SAPTA KAYOLE", county="NAIROBI")
    _set_month_services(
        msm_r1, 0,
        hiv_res="Negative", sti_screened="Yes", tb_screened="Yes",
        condoms=12, rrc="Yes", prep_status="Refill",
    )  # Q1 DP=1, HTS=1, PrEP=1
    msm_r2 = _make_blank_register_row("MSM-002", "MSM", "M", 30, region="NBI", sr_name="SAPTA KAYOLE", county="NAIROBI")
    _set_month_services(
        msm_r2, 0,
        hiv_res="Known Positive",  # Uppercase 'P' -> NOT counted in Cell 19 ['Known positive']!
        sti_screened="Yes", tb_screened="Yes", condoms=6, rrc="Yes",
    )  # Q1 DP=0 in notebook logic
    msm_kpl = [
        _make_kplhiv_row("MSM-002", "MSM", 1500, sex="M", region="NBI", sr_name="SAPTA KAYOLE", county="NAIROBI"),  # unsuppressed
    ]

    # PWID workbook: test NSP gating in Q1 & Q2
    pwid_r1 = _make_blank_register_row("PWID-001", "PWID", "M", 29, region="COR", sr_name="REACHOUT CENTRE TRUST-MOMBASA", county="MOMBASA")
    _set_month_services(
        pwid_r1, 0,
        hiv_res="Negative", sti_screened="Yes", tb_screened="Yes",
        condoms=5, nsp=15, peer_ed="Yes",
    )  # PWID with NSP=15 -> Q1 DP=1, nsp_q1=1, total_nsp_Q1=15
    pwid_r2 = _make_blank_register_row("PWID-002", "PWID", "F", 24, region="COR", sr_name="REACHOUT CENTRE TRUST-MOMBASA", county="MOMBASA")
    _set_month_services(
        pwid_r2, 0,
        hiv_res="Negative", sti_screened="Yes", tb_screened="Yes",
        condoms=5, nsp=0, peer_ed="Yes",
    )  # PWID WITHOUT NSP -> Q1 DP=0!
    pwid_kpl = [
        _make_kplhiv_row("PWID-001", "PWID", "LDL", sex="M", region="COR", sr_name="REACHOUT CENTRE TRUST-MOMBASA", county="MOMBASA"),
    ]

    # TG workbook (with KPLHIV Q5..Q8 & GC7 cycle headers like real TG/PWID differences)
    tg_kpl_headers = list(KPLHIV_HEADERS)
    tg_kpl_headers[29] = "GC7 (June2026 ART STATUS)"
    tg_kpl_headers[67:71] = ["Q5", "Q6", "Q7", "Q8"]

    tg_r1 = _make_blank_register_row("TG-001", "TG", "F", 22, region="WKR", sr_name="MIK", county="KISUMU")
    _set_month_services(
        tg_r1, 4,
        hiv_res="Negative", sti_screened="Yes", tb_screened="Yes",
        condoms=8, nsp=99, peer_ed="Yes", prep_status="Restart",
    )  # TG with condoms + non-NSP -> Q2 DP=1, PrEP=1; NSP forced to 0 for non-PWID!
    tg_kpl = [
        _make_kplhiv_row("TG-001", "TG", "<200", sex="F", region="WKR", sr_name="MIK", county="KISUMU"),
    ]

    # VP workbook (with TRU sub-typology row)
    vp_r1 = _make_blank_register_row("VP-001", "VP", "F", 18, region="COR", sr_name="TWC KWALE", county="KWALE")
    _set_month_services(
        vp_r1, 2,
        hiv_res="Negative", sti_screened="Yes", tb_screened="Yes",
        condoms=6, peer_ed="Yes", prep_status="Switched",
    )  # Month 3 (Q1): DP=1, HTS=1, PrEP=1
    vp_r2 = _make_blank_register_row("TRU-001", "TRU", "M", 35, region="COR", sr_name="TWC KWALE", county="KWALE")
    _set_month_services(
        vp_r2, 5,
        hiv_res="Negative", sti_screened="Yes", tb_screened="Yes",
        condoms=6, rrc="Yes",
    )  # Month 6 (Q2): DP=1, HTS=1
    vp_kpl = [
        _make_kplhiv_row("VP-001", "VP", "UNKNOWN", sex="F", region="COR", sr_name="TWC KWALE", county="KWALE"),
    ]

    return {
        "FSW": (
            "FSW_Register.xlsx",
            _build_workbook_bytes(CANONICAL_REGISTER_HEADERS, [fsw_r1, fsw_r2, fsw_blank, fsw_r3], KPLHIV_HEADERS, fsw_kpl),
        ),
        "MSM": (
            "MSM_Register.xlsx",
            _build_workbook_bytes(CANONICAL_REGISTER_HEADERS, [msm_r1, msm_r2], KPLHIV_HEADERS, msm_kpl, reg_sheet_name="MSM"),
        ),
        "PWID": (
            "PWID_Register.xlsx",
            _build_workbook_bytes(CANONICAL_REGISTER_HEADERS, [pwid_r1, pwid_r2], KPLHIV_HEADERS, pwid_kpl),
        ),
        "TG": (
            "TG_Register.xlsx",
            _build_workbook_bytes(CANONICAL_REGISTER_HEADERS, [tg_r1], tg_kpl_headers, tg_kpl),
        ),
        "VP": (
            "VP_Register.xlsx",
            _build_workbook_bytes(CANONICAL_REGISTER_HEADERS, [vp_r1, vp_r2], KPLHIV_HEADERS, vp_kpl),
        ),
    }


def test_five_dataset_valid_upload_passes():
    bundle = _build_valid_five_typology_bundle()
    report = validate_consolidation_workbooks(bundle)
    assert report.all_uploaded is True
    assert report.all_passed is True
    assert not report.blocking_reasons
    assert len(report.validation_table_rows) == 5
    for typ in CONSOLIDATION_TYPOLOGIES:
        assert report.datasets[typ].passed is True
        assert report.datasets[typ].register_result.col_count == 337
        assert report.datasets[typ].kplhiv_result.col_count == 72


def test_reject_incorrect_register_column_count():
    bundle = _build_valid_five_typology_bundle()
    bad_headers = CANONICAL_REGISTER_HEADERS[:-1]  # 336 columns
    bad_row = _make_blank_register_row("TG-BAD", "TG", "F", 22)[:-1]
    bundle["TG"] = (
        "Bad_TG.xlsx",
        _build_workbook_bytes(bad_headers, [bad_row], KPLHIV_HEADERS, [_make_kplhiv_row("TG-BAD", "TG", "LDL")]),
    )
    report = validate_consolidation_workbooks(bundle)
    assert report.all_passed is False
    assert report.datasets["TG"].passed is False
    assert report.datasets["TG"].register_result.status == "FAIL"
    assert report.datasets["TG"].register_result.col_count == 336
    assert "337" in report.datasets["TG"].register_result.expected_structure
    assert report.datasets["TG"].kplhiv_result.status == "PASS"


def test_reject_incorrect_kplhiv_column_count():
    bundle = _build_valid_five_typology_bundle()
    bad_kpl_headers = KPLHIV_HEADERS[:-1]  # 71 columns
    bad_kpl_row = _make_kplhiv_row("VP-BAD", "VP", "LDL")[:-1]
    bundle["VP"] = (
        "Bad_VP.xlsx",
        _build_workbook_bytes(
            CANONICAL_REGISTER_HEADERS,
            [_make_blank_register_row("VP-BAD", "VP", "F", 22)],
            bad_kpl_headers,
            [bad_kpl_row],
        ),
    )
    report = validate_consolidation_workbooks(bundle)
    assert report.all_passed is False
    assert report.datasets["VP"].passed is False
    assert report.datasets["VP"].kplhiv_result.status == "FAIL"
    assert report.datasets["VP"].kplhiv_result.col_count == 71


def test_detect_header_mismatch_and_duplicate_despite_exact_337_cols():
    bundle = _build_valid_five_typology_bundle()
    swapped_headers = list(CANONICAL_REGISTER_HEADERS)
    # Duplicate inside Month 1 while keeping exactly 337 columns!
    swapped_headers[25] = swapped_headers[24]
    bundle["MSM"] = (
        "Bad_Headers_MSM.xlsx",
        _build_workbook_bytes(
            swapped_headers,
            [_make_blank_register_row("MSM-BAD", "MSM", "M", 25)],
            KPLHIV_HEADERS,
            [_make_kplhiv_row("MSM-BAD", "MSM", "LDL", sex="M")],
        ),
    )
    report = validate_consolidation_workbooks(bundle)
    assert report.all_passed is False
    assert report.datasets["MSM"].register_result.col_count == 337
    assert report.datasets["MSM"].register_result.status == "FAIL"
    assert any("Duplicate" in iss or "mismatch" in iss for iss in report.datasets["MSM"].register_result.issues)


def test_reject_missing_worksheet():
    bundle = _build_valid_five_typology_bundle()
    bundle["PWID"] = (
        "Missing_KPLHIV.xlsx",
        _build_workbook_bytes(
            CANONICAL_REGISTER_HEADERS,
            [_make_blank_register_row("PWID-X", "PWID", "M", 25)],
            KPLHIV_HEADERS,
            [],
            include_kpl_sheet=False,
        ),
    )
    report = validate_consolidation_workbooks(bundle)
    assert report.all_passed is False
    assert report.datasets["PWID"].kplhiv_result.status == "FAIL"
    assert report.datasets["PWID"].kplhiv_result.sheet_name == "(Missing)"


def test_consolidation_provenance_and_reconciliation():
    bundle = _build_valid_five_typology_bundle()
    cons_reg, cons_kpl, audit = consolidate_kp_workbooks(bundle)

    # FSW had 4 raw rows including 1 blank row -> 3 retained; total = 3 + 2 + 2 + 1 + 2 = 10
    assert audit.per_typology["FSW"].register_raw_rows == 4
    assert audit.per_typology["FSW"].register_blank_excluded == 1
    assert audit.per_typology["FSW"].register_retained_rows == 3
    assert audit.total_register_retained == 10
    assert audit.consolidated_register_rows == 10
    assert audit.register_reconciled is True

    assert audit.total_kplhiv_retained == 6
    assert audit.consolidated_kplhiv_rows == 6
    assert audit.kplhiv_reconciled is True

    # Provenance preserved across all 5 upload sources AND sub-typologies (FFX/TRU) retained
    assert set(cons_reg["_source_typology"].unique()) == {"FSW", "MSM", "PWID", "TG", "VP"}
    assert "FFX" in audit.typology_distribution
    assert "TRU" in audit.typology_distribution


def test_consolidated_notebook_logic_pwid_non_pwid_periods_hts_prep():
    bundle = _build_valid_five_typology_bundle()
    cons_reg, cons_kpl, _ = consolidate_kp_workbooks(bundle)
    res = run_consolidated_analytics(cons_reg, cons_kpl)
    reg = res["cleaned_register"]

    def by_uic(u: str) -> pd.Series:
        return reg.loc[reg["kp_vp_unique_identifier_code"] == u].iloc[0]

    # FSW-001: Q1 general pathway (non-PWID exempt from NSP)
    assert by_uic("FSW-001")["nsp_met_q1"] == 1
    assert by_uic("FSW-001")["definedpackage_q1"] == 1
    assert by_uic("FSW-001")["prep_q1"] == 1
    assert by_uic("FSW-001")["hts_q1"] == 1
    assert by_uic("FSW-001")["hts_sem_any"] == 1
    assert by_uic("FSW-001")["hts_sem"] == 0  # Cell 19: hts_sem = Q2 > 0!

    # FSW-002: Q2 general pathway + positive linked to ART
    assert by_uic("FSW-002")["definedpackage_q2"] == 1
    assert by_uic("FSW-002")["definedpackage_sem"] == 1
    assert by_uic("FSW-002")["hts_positive_q2"] == 1
    assert by_uic("FSW-002")["positive_art_q2"] == 1

    # FFX-001: PLHIV 'Known positive' exact case -> plhivservice_q1=1 -> dp_q1=1
    assert by_uic("FFX-001")["key_vulnerable_population_type"] == "FFX"
    assert by_uic("FFX-001")["plhivservice_q1"] == 1
    assert by_uic("FFX-001")["definedpackage_q1"] == 1

    # MSM-002: 'Known Positive' (capital P) -> notebook exact check gives plhiv=0 -> dp_q1=0
    assert by_uic("MSM-002")["plhiv"] == 0
    assert by_uic("MSM-002")["definedpackage_q1"] == 0

    # PWID-001 vs PWID-002: NSP gating
    assert by_uic("PWID-001")["nsp_q1"] == 1
    assert by_uic("PWID-001")["total_nsp_q1"] == 15
    assert by_uic("PWID-001")["definedpackage_q1"] == 1
    assert by_uic("PWID-002")["nsp_q1"] == 0
    assert by_uic("PWID-002")["nsp_met_q1"] == 0
    assert by_uic("PWID-002")["definedpackage_q1"] == 0

    # TG-001: Non-PWID NSP forced to 0 even if nsp cell had 99!
    assert by_uic("TG-001")["nsp_q2"] == 0
    assert by_uic("TG-001")["total_nsp_q2"] == 0
    assert by_uic("TG-001")["definedpackage_q2"] == 1
    assert by_uic("TG-001")["prep_q2"] == 1

    # VP-001 (Q1) and TRU-001 (Q2)
    assert by_uic("VP-001")["definedpackage_q1"] == 1
    assert by_uic("VP-001")["prep_q1"] == 1
    assert by_uic("TRU-001")["definedpackage_q2"] == 1

    # KPLHIV Cell 22 (<1000 cp/ml suppressed): FSW-002 (LDL), FFX-001 (450), PWID-001 (LDL), TG-001 (<200 -> 200 < 1000) = 4 suppressed out of 6
    assert int(res["final_summary"]["Total_KPLHIV"].sum()) == 6
    assert int(res["final_summary"]["Suppressed"].sum()) == 4


def test_analytics_and_excel_exports_agree_across_all_periods(tmp_path: Path):
    bundle = _build_valid_five_typology_bundle()

    for per in ("Q1", "Q2", "SEM"):
        res = run_consolidated_pipeline(
            files_by_typology=bundle,
            period_mode=per,
            force_rerun=True,
            output_dir=tmp_path,
        )
        assert res.processing_mode == "CONSOLIDATED"
        assert res.population == "CONSOLIDATED"

        # Check summary_builder matches display_analytics
        exp_sum = build_export_summary(
            res.cleaned_register,
            res.cleaned_kplhiv,
            population="CONSOLIDATED",
            period_mode=per,
        )
        disp = compute_display_analytics(
            summary_df=exp_sum,
            reg_analyzed=res.cleaned_register,
            kp_analyzed=res.cleaned_kplhiv,
            population="CONSOLIDATED",
            period_mode=per,
            total_cohort=res.total_cohort,
            active_kplhiv=res.active_kplhiv,
            dqa_results=res.dqa_results,
        )
        assert disp["executive_metrics"]["defined_package"] == int(exp_sum[f"DefinedPackage_{per}"].sum())
        assert disp["executive_metrics"]["prep_active"] == int(exp_sum[f"PREP_{per}"].sum())

        # Validate generated summary Excel workbook formulas & structure
        sum_wb = res.package_paths["summary_workbook"]
        assert "CONSOLIDATED" in sum_wb.name
        val = validate_summary_workbook(
            sum_wb,
            population="CONSOLIDATED",
            period_mode=per,
            reference_df=exp_sum,
        )
        assert val.is_valid, f"Workbook validation failed for {per}: {val.issues}"

        # Master workbook contains Typology_Summary & Consolidation_Audit tabs
        wb = openpyxl.load_workbook(res.package_paths["master_workbook"], read_only=True)
        try:
            assert "CONSOLIDATED_Summary" in wb.sheetnames
            assert "Typology_Summary" in wb.sheetnames
            assert "Consolidation_Audit" in wb.sheetnames
        finally:
            wb.close()


def test_real_reference_pwid_and_tg_match_notebook_outputs():
    pwid_p = Path("reference/PWID Register_September 2026.xlsb")
    tg_p = Path("reference/TG Register.xlsb")
    if not (pwid_p.exists() and tg_p.exists()):
        pytest.skip("Real PWID/TG reference workbooks not present")

    import python_calamine  # noqa: F401
    from janitor import clean_names

    pwid_reg = clean_names(
        pd.read_excel(pwid_p, sheet_name="Register", skiprows=2, engine="calamine").dropna(how="all")
    )
    pwid_kpl = clean_names(
        pd.read_excel(pwid_p, sheet_name="KPLHIV", skiprows=2, engine="calamine").dropna(how="all")
    )
    pwid_out = run_consolidated_analytics(pwid_reg, pwid_kpl)
    assert int(pwid_out["final_summary"]["DefinedPackage_Q1"].sum()) == 17770
    assert int(pwid_out["final_summary"]["Total_KPLHIV"].sum()) == 533

    tg_reg = clean_names(
        pd.read_excel(tg_p, sheet_name="Register", skiprows=2, engine="calamine").dropna(how="all")
    )
    tg_kpl = clean_names(
        pd.read_excel(tg_p, sheet_name="KPLHIV", skiprows=2, engine="calamine").dropna(how="all")
    )
    tg_out = run_consolidated_analytics(tg_reg, tg_kpl)
    assert int(tg_out["final_summary"]["DefinedPackage_Q1"].sum()) == 2697
    assert int(tg_out["final_summary"]["DefinedPackage_Q2"].sum()) == 2674


def test_reset_session_clears_consolidation_state(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    import streamlit as st

    mock_state: dict[str, Any] = {}
    monkeypatch.setattr(st, "session_state", mock_state)
    init_session_state()

    mock_state["kp_processing_mode"] = "CONSOLIDATED"
    mock_state["consolidated_uploads"] = {"FSW": ("f.xlsx", b"123")}
    mock_state["consolidated_validation_report"] = {"dummy": True}
    mock_state["consolidation_audit"] = {"dummy": True}
    mock_state["population"] = "CONSOLIDATED"

    reset_session()

    assert mock_state["kp_processing_mode"] == "INDIVIDUAL"
    assert mock_state["consolidated_uploads"] == {}
    assert mock_state["consolidated_validation_report"] is None
    assert mock_state["consolidation_audit"] is None
    assert mock_state["population"] is None
