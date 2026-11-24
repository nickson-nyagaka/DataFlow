"""Unit tests for AYP indicators and viral suppression."""

import pandas as pd
from AYP.core.cleaning import clean_ayplhiv_tracker, clean_int_tracker
from AYP.core.indicators import (
    calculate_ayplhiv_indicators,
    calculate_int_tracker_indicators,
    extract_ayp_prep_cascade,
    is_suppressed,
    standardize_viral_load,
)


def test_standardize_viral_load():
    assert standardize_viral_load("LDL") == "LDL"
    assert standardize_viral_load("<ldl") == "LDL"
    assert standardize_viral_load("850 cp/ml") == 850
    assert standardize_viral_load("25000 copies") == 25000
    assert standardize_viral_load("invalid") == "UNKNOWN"

    assert is_suppressed("LDL") == 1
    assert is_suppressed(500) == 1
    assert is_suppressed(1500) == 0
    assert is_suppressed("UNKNOWN") == 0


def test_calculate_int_tracker_indicators(synthetic_int_tracker_df):
    cleaned = clean_int_tracker(synthetic_int_tracker_df)
    ind = calculate_int_tracker_indicators(cleaned)

    # 1. InitiatedPrep / PREP: matches 'N-new', 'C- continuing', 'R- refill', 'N- new'
    assert ind["PREP"].sum() == 4
    assert ind["InitiatedPrep"].sum() == 4

    # 2. TestedPositive: row 4 is 'Positive'
    assert ind["TestedPositive"].sum() == 1

    # 3. Known_Positives: row 3 is 'Known positive'
    assert ind["Known_Positives"].sum() == 1

    # 4. TotalPositive: row 3 and row 4 (2 total)
    assert ind["TotalPositive"].sum() == 2

    # 5. TestedNegative: rows 1, 2, 5
    assert ind["TestedNegative"].sum() == 3

    # 6. New_ART: row 3 is 'Yes' (1 total)
    assert ind["New_ART"].sum() == 1

    # 7. Current_On_ART: row 5 is 'On art' (1 total)
    assert ind["Current_On_ART"].sum() == 1

    # 8. HTS: rows 1, 2, 4, 5 tested
    assert ind["HTS"].sum() == 4

    # 9. Received_condom: count > 0 for rows 1, 2, 4, 5
    assert ind["Received_condom"].sum() == 4

    # 10. DefinedPackage
    assert ind["DefinedPackage"].sum() >= 1


def test_calculate_ayplhiv_indicators(synthetic_ayplhiv_df):
    cleaned = clean_ayplhiv_tracker(synthetic_ayplhiv_df)
    ind = calculate_ayplhiv_indicators(cleaned)

    assert ind["Suppressed"].sum() == 2
    assert ind["ONART"].sum() == 2
    assert ind["Contacted"].sum() == 1
    assert ind["Visited"].sum() == 1


def test_extract_ayp_prep_cascade_only_available(synthetic_int_tracker_df):
    cleaned = clean_int_tracker(synthetic_int_tracker_df)
    cascade = extract_ayp_prep_cascade(cleaned)

    # In synthetic data: "N-new", "C- continuing", "None", "R- refill", "N- new"
    # "N-new" and "N- new" combine to 2
    # "C- continuing" is 1
    # "R- refill" is 1
    # "R- restart" was not present in synthetic data, so it MUST NOT be in the cascade dict
    assert cascade == {
        "N-new": 2,
        "C- continuing": 1,
        "R- refill": 1,
    }
    assert "R- restart" not in cascade

    # Test with custom dataset having only N-new
    df_only_new = pd.DataFrame({"prep_status": ["N-new", "n- new", None, "nan"]})
    res_only_new = extract_ayp_prep_cascade(df_only_new)
    assert res_only_new == {"N-new": 2}
    assert "C- continuing" not in res_only_new
    assert "R- restart" not in res_only_new
    assert "R- refill" not in res_only_new

    # Test with empty or non-PrEP dataset
    df_none = pd.DataFrame({"prep_status": [None, "nan", "UNKNOWN"]})
    assert extract_ayp_prep_cascade(df_none) == {}
