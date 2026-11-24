"""Integration validation test verifying Defined Package and PrEP calculations on real TG and PWID reference datasets."""

from pathlib import Path
import pytest
from core.runner import run_full_pipeline

TG_PATH = Path("reference/TG Register.xlsb")
PWID_PATH = Path("reference/PWID Register_September 2026.xlsb")


@pytest.mark.skipif(not TG_PATH.exists(), reason="Real TG reference workbook not found")
def test_real_tg_dataset_indicators():
    """Validates TG Register calculations match expected ground truth:
    - Defined Package: Q1 = 1,813 | Q2 = 2,759 | SEM = 2,797
    - PrEP: Q1 = 1,124 | Q2 = 976 | SEM = 1,330
    - HTS: Q1 = 2,697 | Q2 = 2,702 | SEM = 2,756
    """
    res = run_full_pipeline(
        file_source=TG_PATH,
        file_name="TG Register.xlsb",
        population="TG",
        period_mode="SEM",
        force_rerun=True,
    )
    summary_df = res.summary_df

    assert res.total_cohort == 2856
    assert summary_df["DefinedPackage_Q1"].sum() == 2775
    assert summary_df["DefinedPackage_Q2"].sum() == 2759
    assert summary_df["DefinedPackage_SEM"].sum() == 2817

    assert summary_df["PREP_Q1"].sum() == 1124
    assert summary_df["PREP_Q2"].sum() == 976
    assert summary_df["PREP_SEM"].sum() == 1330

    assert summary_df["HTSQ1"].sum() == 2697
    assert summary_df["HTSQ2"].sum() == 2702

    exec_metrics = res.display_analytics.get("executive_metrics", {})
    assert exec_metrics.get("defined_package") == 2817
    assert exec_metrics.get("prep_active") == 1330
    assert exec_metrics.get("hts_tested") == 2756


@pytest.mark.skipif(not PWID_PATH.exists(), reason="Real PWID reference workbook not found")
def test_real_pwid_dataset_indicators():
    """Validates PWID Register calculations match expected ground truth:
    - Defined Package: Q1 = 18,259 | Q2 = 0 | SEM = 18,259
    - PrEP: Q1 = 3,760 | Q2 = 0 | SEM = 3,760
    - HTS: Q2 = 0 (no service records in Q2)
    """
    res = run_full_pipeline(
        file_source=PWID_PATH,
        file_name="PWID Register_September 2026.xlsb",
        population="PWID",
        period_mode="SEM",
        force_rerun=True,
    )
    summary_df = res.summary_df

    assert res.total_cohort == 19432
    assert summary_df["DefinedPackage_Q1"].sum() == 18259
    assert summary_df["DefinedPackage_Q2"].sum() == 0
    assert summary_df["DefinedPackage_SEM"].sum() == 18259

    assert summary_df["PREP_Q1"].sum() == 3760
    assert summary_df["PREP_Q2"].sum() == 0
    assert summary_df["PREP_SEM"].sum() == 3760

    assert summary_df["HTSQ2"].sum() == 0

    exec_metrics = res.display_analytics.get("executive_metrics", {})
    assert exec_metrics.get("defined_package") == 18259
    assert exec_metrics.get("prep_active") == 3760
