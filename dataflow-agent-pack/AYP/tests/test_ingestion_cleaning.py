"""Unit tests for AYP cleaning and preprocessing."""

import pandas as pd
from AYP.core.cleaning import clean_ayplhiv_tracker, clean_int_tracker


def test_clean_int_tracker(synthetic_int_tracker_df):
    cleaned = clean_int_tracker(synthetic_int_tracker_df)
    assert len(cleaned) == 5
    assert "sex_standard" in cleaned.columns
    assert list(cleaned["sex_standard"].unique()) == ["F"]
    assert "age_group" in cleaned.columns
    assert "15-19" in cleaned["age_group"].values
    assert "20-24" in cleaned["age_group"].values
    assert "25+" in cleaned["age_group"].values
    assert "Below 15" in cleaned["age_group"].values
    assert cleaned["region"].iloc[0] == "WKR"


def test_clean_ayplhiv_tracker(synthetic_ayplhiv_df):
    cleaned = clean_ayplhiv_tracker(synthetic_ayplhiv_df)
    assert len(cleaned) == 2
    assert cleaned["county"].iloc[0] == "KISII"
