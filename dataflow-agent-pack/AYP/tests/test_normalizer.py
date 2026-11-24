"""Unit tests for AYP column name normalizer."""

import pandas as pd
from AYP.core.normalizer import clean_column_name, clean_names


def test_clean_column_name():
    assert clean_column_name("Date of Birth (dd/mm/yyyy)") == "date_of_birth_dd_mm_yyyy_"
    assert clean_column_name("VL copies/# copies.2") == "vl_copies_#_copies_2"
    assert clean_column_name("SR Name") == "sr_name"
    assert clean_column_name("  HIV Status at Enrolment  ") == "hiv_status_at_enrolment"
    assert clean_column_name("Tested_for_HIV") == "tested_for_hiv"


def test_clean_names_dataframe():
    df = pd.DataFrame(columns=["SR Name", "Date of Birth (dd/mm/yyyy)", "VL copies/# copies.2"])
    cleaned = clean_names(df)
    assert list(cleaned.columns) == ["sr_name", "date_of_birth_dd_mm_yyyy_", "vl_copies_#_copies_2"]
