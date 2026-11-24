"""End-to-end pipeline test for AYP module."""

from pathlib import Path
import openpyxl
import pandas as pd

from AYP.core.runner import run_ayp_pipeline


def test_ayp_e2e_pipeline(synthetic_int_tracker_df, synthetic_ayplhiv_df, tmp_path):
    int_path = tmp_path / "Consolidated_Int_Tracker.xlsx"
    plhiv_path = tmp_path / "Consolidated_AYPLHIV_Tracker.xlsx"

    # Write synthetic workbooks with proper skiprows
    with pd.ExcelWriter(str(int_path), engine="openpyxl") as writer:
        pd.DataFrame([["Metadata 1"], ["Metadata 2"]]).to_excel(writer, sheet_name="Int_Tracker", header=False, index=False)
        synthetic_int_tracker_df.to_excel(writer, sheet_name="Int_Tracker", startrow=2, index=False)

    with pd.ExcelWriter(str(plhiv_path), engine="openpyxl") as writer:
        pd.DataFrame([["Metadata 1"]]).to_excel(writer, sheet_name="AYPLHIV", header=False, index=False)
        synthetic_ayplhiv_df.to_excel(writer, sheet_name="AYPLHIV", startrow=1, index=False)

    # 1. Run pipeline with both trackers
    res = run_ayp_pipeline(
        int_tracker_source=int_path,
        int_tracker_name=int_path.name,
        ayplhiv_source=plhiv_path,
        ayplhiv_tracker_name=plhiv_path.name,
        force_rerun=True,
    )

    assert res.total_cohort == 5
    assert res.active_plhiv == 2
    assert res.display_analytics["plhiv_on_art"] == 2
    assert res.display_analytics["suppressed"] == 2
    # 5 base + 4 age (Below 15 present) + 14 indicators + 5 plhiv = 28 columns
    assert res.flat_summary_df.shape[1] == 28
    # 3 demographics + 3 indicators * 3 sub-cols = 12 columns
    assert res.agyw_pivot_df.shape[1] == 12
    assert "flat_summary" in res.package_paths
    assert "agyw_pivot" in res.package_paths
    assert "Summary_AGYW" in res.package_paths["flat_summary"].name
    assert "AGYW_KPI_Summary" in res.package_paths["agyw_pivot"].name
    assert res.package_paths["flat_summary"].exists()
    assert res.package_paths["agyw_pivot"].exists()

    # 2. Run pipeline with ONLY Integrated Tracker (AYPLHIV omitted as optional)
    res_optional = run_ayp_pipeline(
        int_tracker_source=int_path,
        int_tracker_name=int_path.name,
        ayplhiv_source=None,
        ayplhiv_tracker_name=None,
        force_rerun=True,
    )

    assert res_optional.total_cohort == 5
    assert res_optional.active_plhiv == 0
    # 28 - 5 plhiv = 23 columns
    assert res_optional.flat_summary_df.shape[1] == 23
    assert res_optional.package_paths["flat_summary"].exists()
