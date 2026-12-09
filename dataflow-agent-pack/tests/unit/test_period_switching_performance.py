"""Accuracy equivalence, cache invalidation, and static reuse tests for period switching."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from analytics.demographics import assign_age_groups, compute_kpi_demographic_summary
from analytics.display_summary import extract_demographic_pyramid
from core.compat import CompatSwitches
from core.population_rules import get_typology_age_sex_labels
from reporting.package_builder import build_reporting_package
from reporting.summary_builder import (
    _standardize_geography_series,
    _standardize_geography_value,
    build_export_summary,
)
from reporting.template_manager import get_template_manager


def _legacy_compute_kpi_demographic_summary(
    df: pd.DataFrame,
    population: str = "TG",
    period_mode: str = "Q1",
    compat: CompatSwitches | None = None,
) -> pd.DataFrame:
    """Reference implementation matching the pre-optimization pivot_table logic."""
    if compat is None:
        compat = CompatSwitches()
    kvp = df.copy()
    ages = pd.to_numeric(kvp.get("age", pd.Series(dtype=float)), errors="coerce")

    def classify_age(x: float) -> str:
        if pd.isna(x):
            return "Unknown"
        if 15 <= x <= 19:
            return "15-19"
        if 20 <= x <= 24:
            return "20-24"
        if x >= 25:
            return "25+"
        return "Below 15"

    kvp["age_group"] = ages.apply(classify_age)
    sex_col = "sex_m_f_" if "sex_m_f_" in kvp.columns else "sex"
    if sex_col in kvp.columns:
        sex_clean = (
            kvp[sex_col].astype(str).str.strip().str.upper().replace({"MALE": "M", "FEMALE": "F"})
        )
        if population.strip().upper() == "TG" and compat and compat.legacy_impute_missing_sex_f:
            sex_clean = sex_clean.fillna("F")
    else:
        sex_clean = pd.Series(
            "F" if (population.strip().upper() == "TG" and compat and compat.legacy_impute_missing_sex_f) else "Unknown",
            index=kvp.index,
        )
    kvp["age_sex_group"] = kvp["age_group"].astype(str) + "_" + sex_clean.astype(str)
    mode_upper = period_mode.upper()
    if mode_upper in ["Q1", "Q2"]:
        p_sfx = f"_{mode_upper.lower()}"
        ind_map = {f"definedpackage{p_sfx}": "DEFINED PACKAGE", f"hts{p_sfx}": "HTS", f"prep{p_sfx}": "PREP"}
    else:
        hts_col = "hts_sem_any" if "hts_sem_any" in kvp.columns else "hts_sem"
        ind_map = {"definedpackage_sem": "DEFINED PACKAGE", hts_col: "HTS", "prep_sem": "PREP"}
    group_cols = ["sr_name", "region", "county"]
    for col in group_cols:
        kvp[col] = kvp[col].astype(str).str.strip().str.upper() if col in kvp.columns else "(MISSING)"
    age_sex_order = get_typology_age_sex_labels(population)
    blocks = []
    for ind_col, bname in ind_map.items():
        if ind_col not in kvp.columns:
            kvp[ind_col] = 0
        blk = kvp.pivot_table(index=group_cols, columns="age_sex_group", values=ind_col, aggfunc="sum", fill_value=0)
        blk = blk.reindex(columns=age_sex_order, fill_value=0)
        blk.columns = [f"{bname}_{ag}" for ag in blk.columns]
        blk[f"{bname}_Total"] = blk.sum(axis=1)
        blocks.append(blk)
    return pd.concat(blocks, axis=1).reset_index()


def test_vectorized_geography_standardization_matches_scalar_exactly() -> None:
    vals = [None, np.nan, "", "   ", "nan", "None", "missing", "(missing)", "Kajiado", " ler ", "HOYMAS", 123]
    s = pd.Series(vals, dtype=object)
    expected = s.apply(_standardize_geography_value)
    actual = _standardize_geography_series(s)
    pd.testing.assert_series_equal(actual, expected)


@pytest.mark.parametrize("pop", ["FSW", "MSM", "PWID", "TG", "VP", "CONSOLIDATED"])
@pytest.mark.parametrize("period", ["SEM", "Q1", "Q2"])
def test_optimized_kpi_demographic_summary_matches_reference(pop: str, period: str) -> None:
    rng = np.random.default_rng(7)
    n = 120
    df = pd.DataFrame(
        {
            "sr_name": rng.choice(["Hoymas", " Amkeni ", None], n),
            "region": rng.choice(["LER", "cor", "WKR"], n),
            "county": rng.choice(["Kajiado", "Mombasa", "Kisumu"], n),
            "age": rng.choice([14.0, 15.0, 19.0, 20.0, 24.0, 25.0, np.nan], n),
            "sex_m_f_": rng.choice(["M", "F", "Male", "Female", None, "Other"], n),
            "definedpackage_q1": rng.integers(0, 2, n),
            "definedpackage_q2": rng.integers(0, 2, n),
            "definedpackage_sem": rng.integers(0, 2, n),
            "hts_q1": rng.integers(0, 2, n),
            "hts_q2": rng.integers(0, 2, n),
            "hts_sem_any": rng.integers(0, 2, n),
            "prep_q1": rng.integers(0, 2, n),
            "prep_q2": rng.integers(0, 2, n),
            "prep_sem": rng.integers(0, 2, n),
        }
    )
    expected = _legacy_compute_kpi_demographic_summary(df, pop, period)
    actual = compute_kpi_demographic_summary(df, pop, period)
    pd.testing.assert_frame_equal(actual, expected)


def test_assign_age_groups_and_pyramid_match_expected() -> None:
    df = pd.DataFrame(
        {
            "age": [12, 15, 19, 20, 24, 25, 40, np.nan],
            "sex_m_f_": ["M", "male", "F", "female", "1", "2", "unknown", None],
        }
    )
    df["age_group"] = assign_age_groups(df, compat=CompatSwitches(legacy_missing_age_below_15=False))
    assert list(df["age_group"]) == ["Below 15", "15-19", "15-19", "20-24", "20-24", "25+", "25+", "Unknown"]
    pyr = extract_demographic_pyramid(df, "CONSOLIDATED")
    assert pyr["male_counts"] == [1, 1, 1, 0]
    assert pyr["female_counts"] == [0, 1, 1, 1]
    assert pyr["unknown_counts"] == [0, 0, 0, 1]


def test_precomputed_summary_fast_path_matches_full_summary() -> None:
    layout = get_template_manager().get_layout_for("CONSOLIDATED", "SEM")
    final_sum = pd.DataFrame(
        {
            c: (
                [" kajiado ", None]
                if c == "county"
                else ["hoymas", "amkeni"]
                if c == "sr_name"
                else ["ler", "cor"]
                if c == "region"
                else ["MSM", "FSW"]
                if c == "key_vulnerable_population_type"
                else [5, 7]
            )
            for c in layout.all_columns
        }
    )
    reg_df = pd.DataFrame(
        {
            "kp_vp_unique_identifier_code": ["U1", "U2"],
            "county": ["KAJIADO", "MOMBASA"],
            "sr_name": ["HOYMAS", "AMKENI"],
            "region": ["LER", "COR"],
            "key_vulnerable_population_type": ["MSM", "FSW"],
        }
    )
    kp_df = pd.DataFrame()
    for period in ("SEM", "Q1", "Q2"):
        out = build_export_summary(
            reg_df, kp_df, "CONSOLIDATED", period, precomputed_analytics={"final_summary": final_sum}
        )
        assert list(out.columns) == get_template_manager().get_layout_for("CONSOLIDATED", period).all_columns
        assert out.loc[out["sr_name"] == "HOYMAS", "county"].iloc[0] == "KAJIADO"
        assert "(MISSING)" in set(out["county"])


def test_package_builder_static_xml_cache_reuses_and_invalidates_on_hash_change(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import reporting.package_builder as pb

    calls = {"xml": 0}
    orig_gen = pb.generate_sheet_xml_rows

    def _counting_gen(df: pd.DataFrame, mask_identifiers: bool = False):
        calls["xml"] += 1
        return orig_gen(df, mask_identifiers=mask_identifiers)

    monkeypatch.setattr(pb, "generate_sheet_xml_rows", _counting_gen)

    n = 510  # triggers is_large (> 500) streaming XML path
    reg_df = pd.DataFrame(
        {
            "kp_vp_unique_identifier_code": [f"UIC_{i:04d}" for i in range(n)],
            "county": ["KAJIADO"] * n,
            "sr_name": ["HOYMAS"] * n,
            "region": ["LER"] * n,
            "key_vulnerable_population_type": ["MSM"] * n,
        }
    )
    kp_df = pd.DataFrame({"program_uic": ["UIC_0001"], "county": ["KAJIADO"], "sr_name": ["HOYMAS"], "region": ["LER"]})
    layout = get_template_manager().get_layout_for("CONSOLIDATED", "SEM")
    sum_df = pd.DataFrame(
        {
            c: (
                ["KAJIADO"]
                if c == "county"
                else ["HOYMAS"]
                if c == "sr_name"
                else ["LER"]
                if c == "region"
                else ["MSM"]
                if c == "key_vulnerable_population_type"
                else [n]
            )
            for c in layout.all_columns
        }
    )

    # 1. Cold SEM build generates XML once
    pb.build_reporting_package(
        reg_df, kp_df, "CONSOLIDATED", "SEM", output_dir=tmp_path, input_file_hash="hash_A", config_hash="cfg_1", precomputed_summary=sum_df
    )
    assert calls["xml"] == 1

    # 2. Q1 build with same hash reuses cached XML (0 extra XML builds!)
    sum_q1 = sum_df[get_template_manager().get_layout_for("CONSOLIDATED", "Q1").all_columns]
    pb.build_reporting_package(
        reg_df, kp_df, "CONSOLIDATED", "Q1", output_dir=tmp_path, input_file_hash="hash_A", config_hash="cfg_1", precomputed_summary=sum_q1, reuse_static_workbooks=True
    )
    assert calls["xml"] == 1

    # 3. Different input_file_hash invalidates static XML cache and rebuilds
    pb.build_reporting_package(
        reg_df, kp_df, "CONSOLIDATED", "Q1", output_dir=tmp_path, input_file_hash="hash_B", config_hash="cfg_1", precomputed_summary=sum_q1, reuse_static_workbooks=True
    )
    assert calls["xml"] == 2


def test_exports_period_switch_does_not_rebuild_full_package(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from streamlit.testing.v1 import AppTest
    import reporting.package_builder as pb
    from core.workflow_manager import WorkflowStage
    from tests.unit.test_ui import _build_test_pipeline_result, ui_path

    rebuild_calls = {"count": 0}
    orig_build = pb.build_reporting_package

    def _spy_build(*args, **kwargs):
        rebuild_calls["count"] += 1
        return orig_build(*args, **kwargs)

    monkeypatch.setattr(pb, "build_reporting_package", _spy_build)

    res = _build_test_pipeline_result(tmp_path)
    at = AppTest.from_file(ui_path("exports.py"), default_timeout=20)
    at.session_state["workflow_stage"] = WorkflowStage.ANALYTICS_VIEWED
    at.session_state["pipeline_result"] = res
    at.run()
    assert not at.exception

    # Switch period dropdown from SEM -> Q1 -> Q2 -> SEM
    at.selectbox("ui_export_period_selector").set_value("Q1").run()
    assert not at.exception
    at.selectbox("ui_export_period_selector").set_value("Q2").run()
    assert not at.exception
    at.selectbox("ui_export_period_selector").set_value("SEM").run()
    assert not at.exception

    assert rebuild_calls["count"] == 0


def test_cache_invalidation_when_dataset_hash_changes(tmp_path: Path) -> None:
    from streamlit.testing.v1 import AppTest
    from core.workflow_manager import WorkflowStage
    from tests.unit.test_ui import _build_test_pipeline_result, ui_path

    res_a = _build_test_pipeline_result(tmp_path)
    res_a.input_file_hash = "hash_dataset_A"
    res_a.total_cohort = 111

    res_b = _build_test_pipeline_result(tmp_path)
    res_b.input_file_hash = "hash_dataset_B"
    res_b.total_cohort = 222

    at = AppTest.from_file(ui_path("dashboard.py"), default_timeout=20)
    at.session_state["workflow_stage"] = WorkflowStage.DASHBOARD_VIEWED
    at.session_state["pipeline_result"] = res_a
    at.run()
    assert not at.exception
    assert "111" in [m.value for m in at.metric]

    # Swap to dataset B and verify metrics reflect dataset B, never stale dataset A
    at.session_state["pipeline_result"] = res_b
    at.run()
    assert not at.exception
    assert "222" in [m.value for m in at.metric]


def test_package_builder_reuses_precomputed_kpi_and_streams_dqa_and_kplhiv(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import openpyxl

    import reporting.excel_exporter as ee
    import reporting.package_builder as pb

    n_reg, n_kp, n_dqa = 520, 520, 220
    reg_df = pd.DataFrame(
        {
            "kp_vp_unique_identifier_code": [f"UIC_{i:04d}" for i in range(n_reg)],
            "county": ["KAJIADO"] * n_reg,
            "sr_name": ["HOYMAS"] * n_reg,
            "region": ["LER"] * n_reg,
            "sex": ["Male"] * n_reg,
            "age": [25] * n_reg,
            "definedpackage_q1": [1] * n_reg,
            "definedpackage_sem": [1] * n_reg,
            "hts_q1": [1] * n_reg,
            "hts_sem": [1] * n_reg,
            "prep_q1": [0] * n_reg,
            "prep_sem": [0] * n_reg,
        }
    )
    kp_df = pd.DataFrame(
        {
            "program_uic": [f"KP_{i:04d}" for i in range(n_kp)],
            "county": ["KAJIADO"] * n_kp,
            "sr_name": ["HOYMAS"] * n_kp,
            "region": ["LER"] * n_kp,
        }
    )
    dqa_df = pd.DataFrame(
        {
            "rule_id": [f"DQA-{(i % 3) + 1:03d}" for i in range(n_dqa)],
            "severity": (["Critical", "Major", "Minor"] * ((n_dqa // 3) + 1))[:n_dqa],
            "uic": [f"UIC_{i:04d}" for i in range(n_dqa)],
            "county": ["KAJIADO"] * n_dqa,
            "sr_name": ["HOYMAS"] * n_dqa,
            "offending_columns": [["age", "sex"] if i % 2 == 0 else "age" for i in range(n_dqa)],
            "suggested_action": [f"Fix & verify <{i}>" for i in range(n_dqa)],
        }
    )

    layout_sem = get_template_manager().get_layout_for("MSM", "SEM")
    sum_sem = pd.DataFrame(
        {
            c: (
                ["KAJIADO"]
                if c == "county"
                else ["HOYMAS"]
                if c == "sr_name"
                else ["LER"]
                if c == "region"
                else [n_reg]
            )
            for c in layout_sem.all_columns
        }
    )
    kpi_q1 = compute_kpi_demographic_summary(reg_df, population="MSM", period_mode="Q1")

    kpi_calls = {"count": 0}
    orig_kpi_pb = pb.compute_kpi_demographic_summary
    orig_kpi_ee = ee.compute_kpi_demographic_summary

    def _spy_pb(*args, **kwargs):
        kpi_calls["count"] += 1
        return orig_kpi_pb(*args, **kwargs)

    def _spy_ee(*args, **kwargs):
        kpi_calls["count"] += 1
        return orig_kpi_ee(*args, **kwargs)

    monkeypatch.setattr(pb, "compute_kpi_demographic_summary", _spy_pb)
    monkeypatch.setattr(ee, "compute_kpi_demographic_summary", _spy_ee)

    # Cold SEM build populates static XML caches for Register, KPLHIV, and DQA
    pb.build_reporting_package(
        reg_df,
        kp_df,
        "MSM",
        "SEM",
        dqa_exceptions_df=dqa_df,
        output_dir=tmp_path,
        input_file_hash="hash_stream_A",
        config_hash="cfg_stream_1",
        precomputed_summary=sum_sem,
        precomputed_kpi=kpi_q1,
    )
    assert kpi_calls["count"] == 0

    static_dir = next((tmp_path / ".static_cache").iterdir())
    assert (static_dir / "register_rows.xml.zlib").is_file()
    assert (static_dir / "kplhiv_rows.xml.zlib").is_file()
    assert (static_dir / "dqa_rows.xml.zlib").is_file()

    # Warm Q1 export with reuse_static_workbooks=True reuses cached XML + precomputed_kpi
    layout_q1 = get_template_manager().get_layout_for("MSM", "Q1")
    sum_q1 = sum_sem[[c for c in layout_q1.all_columns if c in sum_sem.columns]].copy()
    for c in layout_q1.all_columns:
        if c not in sum_q1.columns:
            sum_q1[c] = 0
    sum_q1 = sum_q1[layout_q1.all_columns]

    q1_pkg = pb.build_reporting_package(
        reg_df,
        kp_df,
        "MSM",
        "Q1",
        dqa_exceptions_df=dqa_df,
        output_dir=tmp_path,
        input_file_hash="hash_stream_A",
        config_hash="cfg_stream_1",
        precomputed_summary=sum_q1,
        precomputed_kpi=kpi_q1,
        reuse_static_workbooks=True,
    )
    assert kpi_calls["count"] == 0

    wb = openpyxl.load_workbook(q1_pkg["master_workbook"], data_only=True)
    try:
        assert wb["Cleaned Register"].max_row == n_reg + 1
        assert wb["Cleaned KPLHIV"].max_row == n_kp + 1
        ws_dqa = wb["DQA Exceptions"]
        assert ws_dqa.max_row == n_dqa + 1
        assert ws_dqa.cell(2, 2).value == "Critical"
        assert ws_dqa.cell(2, 2).fill.start_color.rgb == "00FCE4D6"
        assert ws_dqa.cell(3, 2).value == "Major"
        assert ws_dqa.cell(3, 2).fill.start_color.rgb == "00FFF2CC"
        assert ws_dqa.cell(4, 2).value == "Minor"
        assert ws_dqa.cell(2, 6).value == "age, sex"
        assert ws_dqa.cell(2, 7).value == "Fix & verify <0>"
        assert ws_dqa.row_dimensions[2].height == 20
    finally:
        wb.close()

    # DQA signature change invalidates dqa cache even with reuse_static_workbooks=True
    dqa_changed = dqa_df.iloc[:210].copy()
    q2_pkg = pb.build_reporting_package(
        reg_df,
        kp_df,
        "MSM",
        "Q2",
        dqa_exceptions_df=dqa_changed,
        output_dir=tmp_path,
        input_file_hash="hash_stream_A",
        config_hash="cfg_stream_1",
        precomputed_summary=sum_q1,
        precomputed_kpi=kpi_q1,
        reuse_static_workbooks=True,
    )
    wb_q2 = openpyxl.load_workbook(q2_pkg["master_workbook"], read_only=True, data_only=True)
    try:
        assert wb_q2["DQA Exceptions"].max_row == 211
    finally:
        wb_q2.close()


def test_export_dqa_exceptions_workbook_streaming_parity(tmp_path: Path) -> None:
    import openpyxl

    from reporting.dqa_exporter import (
        DQA_COLUMNS,
        export_dqa_exceptions_sheet,
        export_dqa_exceptions_workbook,
    )

    n = 215
    dqa_df = pd.DataFrame(
        {
            "rule_id": [f"R-{i:03d}" for i in range(n)],
            "severity": (["Critical", "Major", "Minor"] * ((n // 3) + 1))[:n],
            "uic": [f"U_{i:03d}" if i % 7 != 0 else None for i in range(n)],
            "county": ["NAIROBI"] * n,
            "sr_name": ["SR & Partners \"One\""] * n,
            "offending_columns": [["col_a", "col_b"] if i % 3 == 0 else "col_c" for i in range(n)],
            "suggested_action": [f"Check <{i}> 'val'" for i in range(n)],
        }
    )

    stream_path = tmp_path / "stream_dqa.xlsx"
    export_dqa_exceptions_workbook(dqa_df, stream_path)

    ref_path = tmp_path / "ref_dqa.xlsx"
    wb_ref = openpyxl.Workbook()
    wb_ref.remove(wb_ref.active)
    export_dqa_exceptions_sheet(wb_ref, "DQA_Exceptions", exceptions_df=dqa_df, header_only=False)
    wb_ref.save(ref_path)
    wb_ref.close()

    wb_s = openpyxl.load_workbook(stream_path, data_only=True)
    wb_r = openpyxl.load_workbook(ref_path, data_only=True)
    try:
        ws_s = wb_s["DQA_Exceptions"]
        ws_r = wb_r["DQA_Exceptions"]
        assert ws_s.max_row == ws_r.max_row == n + 1
        assert ws_s.max_column == ws_r.max_column == len(DQA_COLUMNS)
        for row_idx in range(1, n + 2):
            for col_idx in range(1, len(DQA_COLUMNS) + 1):
                cs = ws_s.cell(row_idx, col_idx)
                cr = ws_r.cell(row_idx, col_idx)
                assert cs.value == cr.value
                assert cs.fill.start_color.rgb == cr.fill.start_color.rgb
                assert cs.alignment.horizontal == cr.alignment.horizontal
                assert cs.font.bold == cr.font.bold
    finally:
        wb_s.close()
        wb_r.close()
