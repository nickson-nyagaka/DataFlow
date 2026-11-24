"""Golden Regression Gate Test for Key Populations.

Enforces 100% bit-for-bit parity with the pre-change baseline for FSW cohort pipeline.
"""

import hashlib
import json
from pathlib import Path
from core.runner import run_full_pipeline


def test_kp_golden_regression_gate():
    _root = Path(__file__).resolve().parents[2]
    baseline_dir = _root / "runtime" / "regression_baselines"
    baseline_file = baseline_dir / "baseline_FSW_golden.json"
    sample_file = baseline_dir / "golden_FSW_sample.xlsx"

    assert baseline_file.exists(), f"Golden baseline missing: {baseline_file}"
    assert sample_file.exists(), f"Golden sample workbook missing: {sample_file}"

    with open(baseline_file, "r") as f:
        baseline = json.load(f)

    # Execute full pipeline on golden sample
    res = run_full_pipeline(
        file_source=sample_file,
        file_name="golden_FSW_sample.xlsx",
        population="FSW",
        period_mode="SEM",
        force_rerun=True,
    )

    summary_csv = res.summary_df.to_csv(index=False)
    computed_sha256 = hashlib.sha256(summary_csv.encode()).hexdigest()

    # Compare exact metrics
    assert res.total_cohort == baseline["total_cohort"], "Total cohort mismatch!"
    assert res.active_kplhiv == baseline["active_kplhiv"], "Active KPLHIV mismatch!"
    assert res.total_dqa_exceptions == baseline["total_dqa_exceptions"], "Total DQA exceptions mismatch!"
    assert res.critical_dqa_count == baseline["critical_dqa_count"], "Critical DQA mismatch!"
    assert res.major_dqa_count == baseline["major_dqa_count"], "Major DQA mismatch!"
    assert computed_sha256 == baseline["summary_sha256"], "Summary DataFrame SHA-256 mismatch!"
