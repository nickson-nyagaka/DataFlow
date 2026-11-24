"""Unit tests for AYP DQA rules."""

import pandas as pd
from AYP.core.cleaning import clean_int_tracker
from AYP.core.dqa import run_ayp_dqa


def test_ayp_dqa_rules(synthetic_int_tracker_df):
    cleaned = clean_int_tracker(synthetic_int_tracker_df)
    res = run_ayp_dqa(cleaned)

    # In synthetic fixture:
    # Row 4 (age 14) and Row 5 (age 27) are outside [15, 25] -> AYP_INVALID_AGE triggered
    assert res.rule_counts["AYP_INVALID_AGE"] == 2

    # Row 4 has PrEP 'R- refill' and HIV Results 'Positive' -> AYP_ARTPREP triggered
    assert res.rule_counts["AYP_ARTPREP"] == 1


def test_ayp_dqa_art_negative():
    df = pd.DataFrame({
        "region": ["WKR"],
        "county": ["BUSIA"],
        "sr_name": ["MIK"],
        "age_numeric": [20],
        "sex": ["Female"],
        "date_of_enrolment": ["01/01/2024"],
        "date_of_birth_dd_mm_yyyy_": ["01/01/2004"],
        "pe_name": ["PE 1"],
        "prep_status": ["None"],
        "hiv_results": ["Negative"],
        "art_initiated": ["Yes"],
    })
    res = run_ayp_dqa(df)
    assert res.rule_counts["AYP_ART_NEGATIVE"] == 1
    assert res.critical_count >= 1


def test_ayp_dqa_prep_status_nan_allowed():
    # NaN, None, or empty prep_status must NOT trigger AYP_UNMAPPED_PREP
    df = pd.DataFrame({
        "region": ["WKR", "LER"],
        "county": ["BUSIA", "MACHAKOS"],
        "sr_name": ["MIK", "DEK"],
        "age_numeric": [20, 22],
        "sex": ["Female", "Female"],
        "date_of_enrolment": ["01/01/2024", "02/01/2024"],
        "date_of_birth_mm_dd_yy_": ["01/01/2004", "05/06/2002"],
        "pe_name": ["PE 1", "PE 2"],
        "prep_status": ["nan", None],
        "hiv_results": ["Negative", "Negative"],
        "art_initiated": ["No", "No"],
    })
    res = run_ayp_dqa(df)
    assert res.rule_counts["AYP_UNMAPPED_PREP"] == 0


def test_ayp_dqa_date_of_birth_mm_dd_yy_():
    # Record with missing date_of_birth_mm_dd_yy_ triggers AYP_MISSING_DATE_OF_BIRTH_MM_DD_YY_
    df = pd.DataFrame({
        "region": ["WKR", "LER"],
        "county": ["BUSIA", "MACHAKOS"],
        "sr_name": ["MIK", "DEK"],
        "age_numeric": [20, 22],
        "sex": ["Female", "Female"],
        "date_of_enrolment": ["01/01/2024", "02/01/2024"],
        "date_of_birth_mm_dd_yy_": ["01/01/2004", None],
        "pe_name": ["PE 1", "PE 2"],
        "prep_status": ["N-new", "nan"],
        "hiv_results": ["Negative", "Negative"],
        "art_initiated": ["No", "No"],
    })
    res = run_ayp_dqa(df)
    assert res.rule_counts["AYP_MISSING_DATE_OF_BIRTH_MM_DD_YY_"] == 1
    assert any("date_of_birth_mm_dd_yy_" in str(p) for p in res.exceptions_df["problem"])


def test_ayp_dqa_dob_column_variants_complete():
    for col_name in [
        "date_of_birth_mm_dd_yy_",
        "date_of_birth_mm_dd_yy",
        "date_of_birth_dd_mm_yyyy_",
        "date_of_birth_dd_mm_yyyy",
        "date_of_birth_dd_mm_yy_",
        "date_of_birth_mm_dd_yyyy_",
        "Date of Birth (mm/dd/yy)",
        "Date of Birth (dd/mm/yyyy)",
        "Date of Birth",
        "DOB",
        "birth_date",
    ]:
        df = pd.DataFrame({
            "region": ["WKR"],
            "county": ["BUSIA"],
            "sr_name": ["MIK"],
            "age": [20],
            "sex": ["Female"],
            "date_of_enrolment": ["01/01/2024"],
            col_name: ["01/01/2004"],
            "pe_name": ["PE 1"],
            "prep_status": ["N-new"],
            "hiv_results": ["Negative"],
            "art_initiated": ["No"],
        })
        cleaned = clean_int_tracker(df)
        res = run_ayp_dqa(cleaned)
        assert res.rule_counts["AYP_MISSING_DATE_OF_BIRTH_MM_DD_YY_"] == 0, f"Failed for {col_name}"
