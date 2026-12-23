"""Comprehensive unit, integration, and golden-reference tests for Regional Review (KP Multi-SR Consolidation)."""

from __future__ import annotations

import datetime
import re
from pathlib import Path

import openpyxl
import pytest

from core.sr_consolidation import (
    SRConsolidationContext,
    consolidate_sr_batch,
    export_consolidated_sr_workbook,
    inspect_sr_workbook_headers,
    normalize_typology_label,
    resolve_period_selection,
    run_regional_review_pipeline,
    transform_sr_register,
    validate_sr_batch,
    validate_sr_workbook,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
SR_TEMPLATE = PROJECT_ROOT / "reference" / "KP_SR_TEMPLATE.xlsx"
DMY_RE = re.compile(r"^\d{2}/\d{2}/\d{4}$")


def _make_sr_workbook(
    dest: Path,
    reg_rows: list[dict[int, object]],
    kp_rows: list[dict[int, object]] | None = None,
    *,
    drop_kplhiv: bool = False,
) -> Path:
    """Clone real 655-col KP_SR_TEMPLATE.xlsx and populate synthetic rows (1-based col indices)."""
    wb = openpyxl.load_workbook(SR_TEMPLATE)
    ws_r = wb["Register"]
    if ws_r.max_row >= 4:
        ws_r.delete_rows(4, ws_r.max_row - 3)
    for r_offset, row_map in enumerate(reg_rows):
        excel_r = 4 + r_offset
        for col_1based, val in row_map.items():
            ws_r.cell(excel_r, col_1based, value=val)

    if drop_kplhiv:
        del wb["KPLHIV"]
    else:
        ws_k = wb["KPLHIV"]
        if ws_k.max_row >= 4:
            ws_k.delete_rows(4, ws_k.max_row - 3)
        for r_offset, row_map in enumerate(kp_rows or []):
            excel_r = 4 + r_offset
            for col_1based, val in row_map.items():
                ws_k.cell(excel_r, col_1based, value=val)

    wb.save(dest)
    wb.close()
    return dest


def _sample_reg_row(
    sno: int,
    sr: str,
    uic: str,
    typology: str = "FSW",
    sex: str = "F",
    dob: object = datetime.date(1998, 8, 10),
    enr: object = datetime.date(2025, 1, 15),
    hiv_status: str = "Negative",
    jul_pe: str = "Yes",
    jan_pe: str = "No",
) -> dict[int, object]:
    return {
        1: sno,
        2: sr,
        3: "Uasin Gishu",
        4: "Soy",
        5: "Ziwa",
        6: "Hotspot A",
        7: f"Client {uic}",
        8: "0712345678",
        9: uic,
        10: typology,
        11: dob,
        12: 27,
        13: sex,
        14: enr,
        15: enr,
        16: hiv_status,
        17: "0012345678" if hiv_status == "Known Positive" else "N/A",
        18: "PE One",
        19: "001-PE-01",
        20: jul_pe,  # July (Block 1) Received peer education
        338: jan_pe,  # January (Block 7) Received peer education
    }


def _sample_kp_row(sno: int, uic: str, sr: str, typology: str = "FSW") -> dict[int, object]:
    return {
        1: sno,
        2: uic,
        3: sr,
        4: "Uasin Gishu",
        5: "Soy",
        6: "001-PE-01",
        7: "0012345678",
        8: "F",
        9: typology,
        10: datetime.date(2025, 1, 15),
    }


@pytest.mark.skipif(not SR_TEMPLATE.is_file(), reason="KP_SR_TEMPLATE.xlsx not in reference/")
class TestSRTemplateTransformAndValidation:
    def test_period_extraction_jul_dec_and_jan_jun_no_leakage(self, tmp_path: Path) -> None:
        """655-col SR workbook transforms to exact 337 cols with zero cross-period leakage."""
        f = _make_sr_workbook(
            tmp_path / "sr_a.xlsx",
            [_sample_reg_row(1, "SR_A", "001/UIC/001", "FSW", jul_pe="JUL_ONLY", jan_pe="JAN_ONLY")],
            [_sample_kp_row(1, "001/UIC/001", "SR_A", "FSW")],
        )
        hmap = inspect_sr_workbook_headers(f)
        assert hmap.register_max_col == 655
        assert hmap.kplhiv_max_col == 72

        # July-December retains JUL_ONLY and drops JAN_ONLY
        ctx_jd = SRConsolidationContext("July–December", "NRR", "FSW")
        plan_jd = resolve_period_selection(hmap, "July–December")
        assert plan_jd.is_valid and plan_jd.output_column_count == 337
        df_jd, raw_n, _excl = transform_sr_register(f, hmap, plan_jd, ctx_jd)
        assert raw_n == 1 and df_jd.shape == (1, 337)
        assert df_jd.columns[0] == "Region"
        assert "S No." not in list(df_jd.columns)
        assert df_jd.iloc[0, 0] == "NRR"
        assert df_jd.iloc[0, 7] == "0712345678"  # leading zero preserved
        assert df_jd.iloc[0, 19] == "JUL_ONLY"
        assert "JAN_ONLY" not in df_jd.iloc[0].astype(str).tolist()

        # January-June retains JAN_ONLY and drops JUL_ONLY
        ctx_jj = SRConsolidationContext("January–June", "WKR", "FSW")
        plan_jj = resolve_period_selection(hmap, "January–June")
        assert plan_jj.is_valid and plan_jj.output_column_count == 337
        df_jj, _, _ = transform_sr_register(f, hmap, plan_jj, ctx_jj)
        assert df_jj.shape == (1, 337)
        assert df_jj.iloc[0, 0] == "WKR"
        assert df_jj.iloc[0, 19] == "JAN_ONLY"
        assert "JUL_ONLY" not in df_jj.iloc[0].astype(str).tolist()

    def test_typology_validation_rejects_mismatch_mixed_and_blanks(self, tmp_path: Path) -> None:
        ctx_fsw = SRConsolidationContext("July–December", "NRR", "FSW")

        # Wrong typology (MSM in FSW)
        f_msm = _make_sr_workbook(tmp_path / "msm.xlsx", [_sample_reg_row(1, "SR_A", "UIC1", "MSM")])
        res_msm = validate_sr_workbook(f_msm, ctx_fsw)
        assert not res_msm.passed
        assert any(i.check_name == "Typology Consistency" for i in res_msm.issues)

        # Mixed FSW + MSM
        f_mix = _make_sr_workbook(
            tmp_path / "mix.xlsx",
            [_sample_reg_row(1, "SR_A", "UIC1", "FSW"), _sample_reg_row(2, "SR_A", "UIC2", "MSM")],
        )
        res_mix = validate_sr_workbook(f_mix, ctx_fsw)
        assert not res_mix.passed
        assert any(i.check_name == "Typology Consistency" for i in res_mix.issues)

        # Blank typology -> hard reject
        f_blank = _make_sr_workbook(tmp_path / "blank.xlsx", [_sample_reg_row(1, "SR_A", "UIC1", "")])
        res_blank = validate_sr_workbook(f_blank, ctx_fsw)
        assert not res_blank.passed
        assert any(i.check_name == "Typology Completeness" for i in res_blank.issues)

        # Fisherfolk normalized to FFX -> passes FFX context & maps to vp.yaml
        assert normalize_typology_label("Fisherfolk") == "FFX"
        ctx_ffx = SRConsolidationContext("July–December", "WKR", "FFX")
        assert ctx_ffx.population_config_code == "VP"
        f_ffx = _make_sr_workbook(tmp_path / "ffx.xlsx", [_sample_reg_row(1, "SR_FF", "UIC1", "Fisherfolk")])
        assert validate_sr_workbook(f_ffx, ctx_ffx).passed

        # Deferred typologies (AGYW, TCS) blocked
        for deferred in ("AGYW", "TCS"):
            ctx_def = SRConsolidationContext("July–December", "NRR", deferred)
            assert not ctx_def.is_supported
            assert not validate_sr_workbook(f_ffx, ctx_def).passed

    def test_mandatory_kplhiv_and_broken_formula_rejection(self, tmp_path: Path) -> None:
        ctx = SRConsolidationContext("July–December", "NRR", "FSW")

        # Missing KPLHIV tab -> hard reject
        f_nokp = _make_sr_workbook(
            tmp_path / "no_kp.xlsx",
            [_sample_reg_row(1, "SR_A", "UIC1", "FSW")],
            drop_kplhiv=True,
        )
        res_nokp = validate_sr_workbook(f_nokp, ctx)
        assert not res_nokp.passed
        assert any("KPLHIV" in i.check_name for i in res_nokp.issues)

        # Broken Excel formula (#N/A / #REF!) -> hard reject with Paste Values guidance
        f_err = _make_sr_workbook(
            tmp_path / "broken_formula.xlsx",
            [_sample_reg_row(1, "SR_A", "UIC1", "FSW")],
            [{1: 1, 2: "UIC1", 3: "#REF!", 4: "#N/A", 5: "Soy"}],
        )
        res_err = validate_sr_workbook(f_err, ctx)
        assert not res_err.passed
        f_issues = [i for i in res_err.issues if i.check_name == "Broken Excel Formulas"]
        assert f_issues and "Paste Special" in f_issues[0].corrective_action

    def test_batch_gate_blocks_duplicate_sr_and_duplicate_file(self, tmp_path: Path) -> None:
        ctx = SRConsolidationContext("July–December", "NRR", "FSW")
        f1 = _make_sr_workbook(tmp_path / "sr1_v1.xlsx", [_sample_reg_row(1, "HWWK", "UIC1", "FSW")])
        f2 = _make_sr_workbook(tmp_path / "sr1_v2.xlsx", [_sample_reg_row(1, "HWWK", "UIC2", "FSW")])

        # Same SR Name across 2 different files -> hard blocked
        rep_dup_sr = validate_sr_batch([("sr1_v1.xlsx", f1), ("sr1_v2.xlsx", f2)], ctx)
        assert not rep_dup_sr.all_passed
        assert any(i.check_name == "Duplicate SR Submission" for i in rep_dup_sr.batch_issues)

        # Identical file uploaded twice -> hard blocked
        rep_dup_file = validate_sr_batch([("sr1_v1.xlsx", f1), ("copy.xlsx", f1)], ctx)
        assert not rep_dup_file.all_passed
        assert any(i.check_name == "Duplicate File Upload" for i in rep_dup_file.batch_issues)

    def test_multi_sr_consolidation_duplicates_dqa_gaps_and_pipeline_handoff(self, tmp_path: Path) -> None:
        """End-to-end golden-reference check: 2 SRs -> dedupe + DQA gaps -> KP_TEMPLATE export -> run_full_pipeline."""
        ctx = SRConsolidationContext("July–December", "NRR", "FSW")
        assert ctx.export_filename == "NRR FSW Jul-Dec 2026.xlsx"

        f_sr1 = _make_sr_workbook(
            tmp_path / "hwwk_fsw.xlsx",
            [
                _sample_reg_row(1, "HWWK", "UIC-001", "FSW", sex="F", hiv_status="Known Positive"),
                _sample_reg_row(2, "HWWK", "UIC-001", "FSW", sex="F"),  # within-SR duplicate -> dropped
                _sample_reg_row(3, "HWWK", "UIC-002", "FSW", dob="NOT_A_DATE"),  # unparseable date -> DQA
            ],
            [
                _sample_kp_row(1, "UIC-001", "HWWK", "FSW"),
                _sample_kp_row(2, "UIC-ORPHAN", "HWWK", "FSW"),  # absent in Register -> DQA
            ],
        )
        f_sr2 = _make_sr_workbook(
            tmp_path / "maaygo_fsw.xlsx",
            [
                _sample_reg_row(1, "MAAYGO", "UIC-001", "FSW", sex="M"),  # cross-SR dup + Sex conflict -> dropped
                _sample_reg_row(2, "MAAYGO", "UIC-003", "FSW", sex="F"),
            ],
            [],
        )

        files = [("hwwk_fsw.xlsx", f_sr1), ("maaygo_fsw.xlsx", f_sr2)]
        rep = validate_sr_batch(files, ctx)
        assert rep.all_passed, f"Unexpected validation errors: {rep.blocking_issues}"

        cons = consolidate_sr_batch(files, rep)
        # 3 unique valid Register clients remain: UIC-001, UIC-002, UIC-003
        assert cons.consolidated_register.shape == (3, 337)
        assert cons.consolidated_kplhiv.shape == (2, 72)

        gap_rules = set(cons.dqa_gap_rows["rule_id"].tolist())
        assert "SR_DUPLICATE_UIC_WITHIN_SR" in gap_rules
        assert "SR_DEMOGRAPHIC_CONFLICT_CROSS_SR" in gap_rules
        assert "SR_UNPARSEABLE_DATE" in gap_rules
        assert "SR_KPLHIV_UIC_ABSENT_IN_REGISTER" in gap_rules

        # Export in official KP_TEMPLATE.xlsx format with Candara font + DD/MM/YYYY dates
        out_xlsx = export_consolidated_sr_workbook(cons, output_dir=tmp_path / "exports")
        assert out_xlsx.name == "NRR FSW Jul-Dec 2026.xlsx"
        wb = openpyxl.load_workbook(out_xlsx)
        assert wb.sheetnames == ["Register", "KPLHIV"]
        ws_r = wb["Register"]
        assert ws_r.max_column == 337 and ws_r.max_row == 6  # 3 header rows + 3 unique clients
        assert ws_r.cell(4, 1).value == "NRR"
        assert ws_r.cell(4, 1).font.name == "Candara"
        assert DMY_RE.match(str(ws_r.cell(4, 15).value))  # Enrolment date DD/MM/YYYY
        wb.close()

        # Full pipeline handoff (reuses standard DataFlow cleaning, DQA, analytics, exports)
        pipe_res = run_regional_review_pipeline(cons, output_dir=tmp_path / "exports_pipe")
        assert pipe_res.total_cohort == 3
        assert pipe_res.dqa_results is not None
        merged_rules = set(pipe_res.dqa_results.exceptions_df["rule_id"].tolist())
        assert "SR_KPLHIV_UIC_ABSENT_IN_REGISTER" in merged_rules
        assert "SR_DEMOGRAPHIC_CONFLICT_CROSS_SR" in merged_rules

    def test_drops_alien_named_and_unnamed_columns_in_register_and_kplhiv(self, tmp_path: Path) -> None:
        """Unnamed and named non-template columns are dropped cleanly without shifting canonical cols."""
        base = _make_sr_workbook(
            tmp_path / "with_aliens.xlsx",
            [_sample_reg_row(1, "SR_ALIEN", "UIC-ALIEN-1", "FSW", jul_pe="JUL_OK", jan_pe="JAN_NO")],
            [_sample_kp_row(1, "UIC-ALIEN-1", "SR_ALIEN", "FSW")],
        )
        # Inject alien columns into Register & KPLHIV directly
        wb = openpyxl.load_workbook(base)
        ws_r = wb["Register"]
        # 1) Insert unnamed helper col at Col 4 (between County and Sub-County in fixed section)
        ws_r.insert_cols(4, amount=1)
        ws_r.cell(3, 4, value="")
        ws_r.cell(4, 4, value="QUICK_CHECK_FIXED")
        # 2) Insert named alien col inside July block (now shifted by +1 -> Col 23)
        ws_r.insert_cols(23, amount=1)
        ws_r.cell(1, 23, value=ws_r.cell(1, 22).value)
        ws_r.cell(2, 23, value=ws_r.cell(2, 22).value)
        ws_r.cell(3, 23, value="Quick Check July")
        ws_r.cell(4, 23, value="ALIEN_JULY_VAL")
        # 3) Append trailing unnamed col + named alien col after June
        trail_start = ws_r.max_column + 1
        ws_r.cell(3, trail_start, value="")
        ws_r.cell(4, trail_start, value="TRAIL_UNNAMED")
        ws_r.cell(3, trail_start + 1, value="SR Scratchpad")
        ws_r.cell(4, trail_start + 1, value="TRAIL_NAMED")

        ws_k = wb["KPLHIV"]
        # 4) Insert unnamed alien col in middle of KPLHIV (Col 4, between SR Name and County)
        ws_k.insert_cols(4, amount=1)
        ws_k.cell(3, 4, value="")
        ws_k.cell(4, 4, value="KPLHIV_CHECK_MID")
        # 5) Append named alien col at end of KPLHIV
        ws_k.cell(3, ws_k.max_column + 1, value="Quick Formula Check")
        ws_k.cell(4, ws_k.max_column, value="KPLHIV_CHECK_END")

        wb.save(base)
        wb.close()

        ctx = SRConsolidationContext("July–December", "NRR", "FSW")
        rep = validate_sr_batch([("with_aliens.xlsx", base)], ctx)
        assert rep.all_passed, f"Unexpected validation errors: {rep.blocking_issues}"
        fr = rep.file_results[0]
        assert fr.period_plan is not None and len(fr.period_plan.dropped_alien_cols) == 4
        assert fr.kplhiv_plan is not None and len(fr.kplhiv_plan.dropped_alien_cols) == 2
        assert fr.total_dropped_alien_cols == 6

        cons = consolidate_sr_batch([("with_aliens.xlsx", base)], rep)
        assert cons.consolidated_register.shape == (1, 337)
        assert cons.consolidated_kplhiv.shape == (1, 72)
        # Verify zero column shifting and zero alien values leaked
        assert cons.consolidated_register.iloc[0, 0] == "NRR"
        assert cons.consolidated_register.iloc[0, 1] == "SR_ALIEN"
        assert cons.consolidated_register.iloc[0, 2] == "Uasin Gishu"
        assert cons.consolidated_register.iloc[0, 3] == "Soy"
        assert cons.consolidated_register.iloc[0, 19] == "JUL_OK"
        row_vals = cons.consolidated_register.iloc[0].astype(str).tolist()
        for alien_tok in ("QUICK_CHECK_FIXED", "ALIEN_JULY_VAL", "TRAIL_UNNAMED", "TRAIL_NAMED"):
            assert alien_tok not in row_vals
        assert cons.consolidated_kplhiv.iloc[0, 0] == "NRR"
        assert cons.consolidated_kplhiv.iloc[0, 1] == "UIC-ALIEN-1"
        assert cons.consolidated_kplhiv.iloc[0, 2] == "SR_ALIEN"
        assert cons.consolidated_kplhiv.iloc[0, 3] == "Uasin Gishu"
        kp_vals = cons.consolidated_kplhiv.iloc[0].astype(str).tolist()
        assert "KPLHIV_CHECK_MID" not in kp_vals and "KPLHIV_CHECK_END" not in kp_vals

    def test_missing_canonical_column_still_hard_fails(self, tmp_path: Path) -> None:
        """Deleting a required canonical column must still fail validation."""
        f_bad = _make_sr_workbook(
            tmp_path / "missing_col.xlsx",
            [_sample_reg_row(1, "SR_BAD", "UIC-1", "FSW")],
            [_sample_kp_row(1, "UIC-1", "SR_BAD", "FSW")],
        )
        wb = openpyxl.load_workbook(f_bad)
        wb["Register"].delete_cols(3, amount=1)  # Delete 'County'
        wb["KPLHIV"].delete_cols(4, amount=1)  # Delete 'County'
        wb.save(f_bad)
        wb.close()

        ctx = SRConsolidationContext("July–December", "NRR", "FSW")
        res = validate_sr_workbook(f_bad, ctx)
        assert not res.passed
        checks = {i.check_name for i in res.issues}
        assert "Register Structure & Reporting Period" in checks
        assert "KPLHIV Column Structure" in checks

    def test_recovers_unnamed_required_typology_column_from_observations(self, tmp_path: Path) -> None:
        """Unnamed required columns (e.g. Typology with 'FSW' observations) are recovered, not dropped."""
        f_un = _make_sr_workbook(
            tmp_path / "unnamed_typology.xlsx",
            [
                _sample_reg_row(1, "SR_REC", "UIC-REC-1", "FSW", jul_pe="Yes"),
                _sample_reg_row(2, "SR_REC", "UIC-REC-2", "FSW", jul_pe="No"),
            ],
            [_sample_kp_row(1, "UIC-REC-1", "SR_REC", "FSW")],
        )
        wb = openpyxl.load_workbook(f_un)
        ws_r = wb["Register"]
        # Clear Row 3 header of Typology (Col 10) AND insert an unnamed check column next to it
        # (shift merged_cells like Excel does; openpyxl.insert_cols does not update merge coords)
        ws_r.cell(3, 10, value="")
        old_merges = [str(r) for r in ws_r.merged_cells.ranges]
        for ref in old_merges:
            ws_r.unmerge_cells(ref)
        ws_r.insert_cols(10, amount=1)
        for ref in old_merges:
            c1, r1, c2, r2 = openpyxl.utils.range_boundaries(ref)
            if c1 >= 10:
                c1 += 1
            if c2 >= 10:
                c2 += 1
            ws_r.merge_cells(start_row=r1, start_column=c1, end_row=r2, end_column=c2)
        ws_r.cell(3, 10, value="")
        ws_r.cell(4, 10, value="CHECK_OK")
        ws_r.cell(5, 10, value="CHECK_OK")
        # Now Col 10 is unnamed check col ('CHECK_OK') and Col 11 is unnamed Typology ('FSW')

        # Also clear Row 3 header of KPLHIV Population Type (Col 9)
        ws_k = wb["KPLHIV"]
        ws_k.cell(3, 9, value="")
        wb.save(f_un)
        wb.close()

        ctx = SRConsolidationContext("July–December", "NRR", "FSW")
        rep = validate_sr_batch([("unnamed_typology.xlsx", f_un)], ctx)
        assert rep.all_passed, f"Unexpected validation errors: {rep.blocking_issues}"
        fr = rep.file_results[0]
        assert fr.period_plan is not None
        assert any("Key/Vulnerable population Type" in h for _c, h in fr.period_plan.recovered_unnamed_cols)
        assert len(fr.period_plan.dropped_alien_cols) == 1  # The 'CHECK_OK' unnamed col was dropped
        assert fr.kplhiv_plan is not None
        assert any("Population Type" in h for _c, h in fr.kplhiv_plan.recovered_unnamed_cols)

        cons = consolidate_sr_batch([("unnamed_typology.xlsx", f_un)], rep)
        assert cons.consolidated_register.shape == (2, 337)
        assert cons.consolidated_kplhiv.shape == (1, 72)
        assert cons.consolidated_register.iloc[0, 9] == "FSW"
        assert "CHECK_OK" not in cons.consolidated_register.iloc[0].astype(str).tolist()
        assert cons.consolidated_kplhiv.iloc[0, 8] == "FSW"

    def test_unnamed_typology_column_with_invalid_observations_is_rejected(self, tmp_path: Path) -> None:
        """An unnamed column in the Typology slot with non-typology text must NOT be falsely recovered."""
        f_bad = _make_sr_workbook(
            tmp_path / "bad_unnamed_typology.xlsx",
            [_sample_reg_row(1, "SR_BAD", "UIC-1", "RANDOM_TEXT")],
            [_sample_kp_row(1, "UIC-1", "SR_BAD", "FSW")],
        )
        wb = openpyxl.load_workbook(f_bad)
        wb["Register"].cell(3, 10, value="")
        wb.save(f_bad)
        wb.close()

        ctx = SRConsolidationContext("July–December", "NRR", "FSW")
        res = validate_sr_workbook(f_bad, ctx)
        assert not res.passed
        assert any(i.check_name == "Register Structure & Reporting Period" for i in res.issues)


def test_gateway_exposes_regional_review_module() -> None:
    """Two-card Home Page exposes Regional Review -> KP Multi-SR module cleanly."""
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(str(PROJECT_ROOT / "app.py"), default_timeout=60)
    at.run()
    assert not at.exception
    # Stage 1: Home page has National Review and Regional Review cards
    open_reg = next((b for b in at.button if "Open Regional Review" in b.label), None)
    assert open_reg is not None, f"Open Regional Review button missing from {[b.label for b in at.button]}"
    open_reg.click()
    at.run()
    assert not at.exception
    assert at.session_state.get("gateway_scope") == "REGIONAL"

    # Stage 2: Regional Review module picker exposes Regional KP, AGYW, Regional TCS, RDQA
    kp_reg_btn = next((b for b in at.button if "Launch Regional KP Module" in b.label), None)
    assert kp_reg_btn is not None, f"Regional KP button missing from {[b.label for b in at.button]}"
    kp_reg_btn.click()
    at.run()
    assert not at.exception
    assert at.session_state.get("active_module") == "REGIONAL_REVIEW"


def test_kp_duplicate_requires_matching_uic_name_and_phone(tmp_path: Path) -> None:
    """KP drops duplicates ONLY when UIC + Name + Phone all match; UIC-only dups are kept & flagged."""
    import pandas as pd

    from core.deduplication import deduplicate_register_by_uic

    # 1. Direct unit test on deduplicate_register_by_uic (used by Individual KP cleaned exports)
    df = pd.DataFrame(
        [
            {
                "kp_vp_unique_identifier_code": "UIC-100",
                "kps_vps_name_three_names_and_nickname_": "Jane Mary Doe",
                "kp_vp_phone_no_block_no_": "0712345678",
            },
            {
                # Exact match on UIC + Name + Phone (case/space/float variant) -> TRUE DUPLICATE -> DROP
                "kp_vp_unique_identifier_code": "uic-100",
                "kps_vps_name_three_names_and_nickname_": "  JANE  MARY DOE ",
                "kp_vp_phone_no_block_no_": "0712 345 678",
            },
            {
                # Same UIC, DIFFERENT Name -> KEEP (flagged in DQA, NOT dropped)
                "kp_vp_unique_identifier_code": "UIC-100",
                "kps_vps_name_three_names_and_nickname_": "Alice Wanjiku",
                "kp_vp_phone_no_block_no_": "0712345678",
            },
            {
                # Same UIC & Name, DIFFERENT Phone -> KEEP (flagged in DQA, NOT dropped)
                "kp_vp_unique_identifier_code": "UIC-100",
                "kps_vps_name_three_names_and_nickname_": "Jane Mary Doe",
                "kp_vp_phone_no_block_no_": "0799888777",
            },
        ]
    )
    deduped = deduplicate_register_by_uic(df)
    assert len(deduped) == 3  # Only row 2 dropped; rows 1, 3, 4 kept

    # 2. Regional Review Multi-SR Consolidation test: UIC-only dup kept & flagged in DQA gaps
    ctx = SRConsolidationContext("July–December", "NRR", "FSW")
    r1 = _sample_reg_row(1, "HWWK", "UIC-200", "FSW")
    r2_true_dup = _sample_reg_row(2, "HWWK", "UIC-200", "FSW")  # same UIC + Name + Phone -> drop
    r3_diff_name = _sample_reg_row(3, "HWWK", "UIC-200", "FSW")
    r3_diff_name[7] = "Different Client Name"  # Col 7 is Name in 655-col source
    r4_diff_phone = _sample_reg_row(4, "HWWK", "UIC-200", "FSW")
    r4_diff_phone[8] = "0799000111"  # Col 8 is Phone in 655-col source

    f_sr = _make_sr_workbook(
        tmp_path / "hwwk_uic_only.xlsx",
        [r1, r2_true_dup, r3_diff_name, r4_diff_phone],
        [_sample_kp_row(1, "UIC-200", "HWWK", "FSW")],
    )
    files = [("hwwk_uic_only.xlsx", f_sr)]
    rep = validate_sr_batch(files, ctx)
    assert rep.all_passed, f"Unexpected errors: {rep.blocking_issues}"

    cons = consolidate_sr_batch(files, rep)
    assert len(cons.consolidated_register) == 3  # r1, r3_diff_name, r4_diff_phone retained; r2_true_dup dropped
    gap_rules = cons.dqa_gap_rows["rule_id"].tolist()
    assert gap_rules.count("SR_DUPLICATE_UIC_WITHIN_SR") == 1
    assert gap_rules.count("SR_DUPLICATE_UIC_ONLY_RETAINED") == 2
