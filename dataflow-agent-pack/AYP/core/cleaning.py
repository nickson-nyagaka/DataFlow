"""Vectorized cleaning and standardization for AYP Trackers.

Implements data cleaning steps from DataManageAYP.ipynb (cells 5, 12, 13, 15, 18, 20, 26, 34).
Includes intelligent Sub-Recipient normalization and alias reconciliation.
Zero KP dependencies.
"""

from __future__ import annotations

import re
from typing import Any
import numpy as np
import pandas as pd

from AYP.core.normalizer import clean_names

# Canonical Sub-Recipient abbreviation mapping
KNOWN_SR_MAP: dict[str, str] = {
    "DARAJA MBILI VISION VOLUNTEERS": "DMVV",
    "DARAJA MBILI": "DMVV",
    "DMVV": "DMVV",
    "DEAF EMPOWERMENT KENYA": "DEK",
    "DEK": "DEK",
    "GEM TRUST": "GEM",
    "GEM-TRUST": "GEM",
    "GEM": "GEM",
    "AFRICA INLAND CHURCH HEALTH MINISTRIES": "AICHM",
    "AIC HEALTH MINISTRIES": "AICHM",
    "AICHM": "AICHM",
    "APESE ERE": "APESE ERE",
    "APESEERE": "APESE ERE",
}


def standardize_sr_name(val: Any) -> str:
    """Intelligently standardizes Sub-Recipient names to official abbreviations.

    Handles full names vs abbreviations (e.g. DMVV, DEK, GEM, AICHM, APESE ERE).
    """
    if pd.isnull(val):
        return ""
    s = str(val).strip().upper()
    if s in KNOWN_SR_MAP:
        return KNOWN_SR_MAP[s]
    for full_name, abbr in KNOWN_SR_MAP.items():
        if s.startswith(full_name):
            return abbr
    return s


def clean_string_column(series: pd.Series) -> pd.Series:
    """Strips whitespace and converts strings to capitalized/sentence-case."""
    return series.apply(
        lambda x: str(x).strip().capitalize() if pd.notnull(x) and not isinstance(x, (int, float, bool)) else x
    )


def clean_int_tracker(df: pd.DataFrame, mask_identifiers: bool = False) -> pd.DataFrame:
    """Cleans and standardizes the AYP Integrated Tracker dataframe."""
    df_clean = clean_names(df)

    # 1. Strip whitespace from all string columns
    for col in df_clean.columns:
        if df_clean[col].dtype == "object":
            df_clean[col] = df_clean[col].apply(lambda x: str(x).strip() if pd.notnull(x) else x)

    # 2. Filter out records where sr_name is null (Notebook cell 5)
    if "sr_name" in df_clean.columns:
        df_clean = df_clean[df_clean["sr_name"].notnull() & (df_clean["sr_name"] != "")].copy()

    # 3. Capitalize observations across categorical string columns
    cat_cols = [
        "hiv_status_at_enrolment", "prep_status", "tested_for_hiv", "hiv_results",
        "art_initiated", "provided_with_peer_education", "provided_other_srh_information",
        "counseling_on_safe_behaviour", "sti_screening", "tb_screened", "risk_assesment"
    ]
    for col in cat_cols:
        if col in df_clean.columns:
            df_clean[col] = clean_string_column(df_clean[col])

    # 4. Uppercase geography and standardize SR metadata
    geo_cols = ["region", "county", "sub_county", "ward"]
    for col in geo_cols:
        if col in df_clean.columns:
            df_clean[col] = df_clean[col].astype(str).str.strip().str.upper().replace({"NAN": "", "NONE": ""})

    if "sr_name" in df_clean.columns:
        df_clean["sr_name"] = df_clean["sr_name"].apply(standardize_sr_name)

    # 5. Clean sex column (Standardize to 'F', 'M')
    if "sex" in df_clean.columns:
        df_clean["sex_standard"] = (
            df_clean["sex"]
            .astype(str)
            .str.strip()
            .str.upper()
            .replace({
                "FEMALE": "F",
                "WOMAN": "F",
                "GIRL": "F",
                "MALE": "M",
                "MAN": "M",
                "BOY": "M",
            })
        )

    # 5b. Harmonize Date of Birth columns (Ensure date_of_birth_mm_dd_yy_ is available and complete)
    dob_col = None
    for c in df_clean.columns:
        c_clean = str(c).strip().lower()
        if c_clean in [
            "date_of_birth_mm_dd_yy_", "date_of_birth_mm_dd_yy",
            "date_of_birth_dd_mm_yyyy_", "date_of_birth_dd_mm_yyyy",
            "date_of_birth_dd_mm_yy_", "date_of_birth_dd_mm_yy",
            "date_of_birth_mm_dd_yyyy_", "date_of_birth_mm_dd_yyyy",
            "date_of_birth", "dob", "dob_mm_dd_yy_", "dob_dd_mm_yyyy_",
            "birth_date", "client_date_of_birth"
        ] or ("birth" in c_clean or "dob" in c_clean):
            if df_clean[c].notnull().any():
                dob_col = c
                break
            elif dob_col is None:
                dob_col = c

    if dob_col is not None:
        df_clean["date_of_birth_mm_dd_yy_"] = df_clean[dob_col]
        df_clean["date_of_birth_mm_dd_yy"] = df_clean[dob_col]
        df_clean["date_of_birth_dd_mm_yyyy_"] = df_clean[dob_col]
        df_clean["date_of_birth"] = df_clean[dob_col]

    # 6. Numeric age & age grouping (Notebook cell 18)
    if "age" in df_clean.columns:
        df_clean["age_numeric"] = pd.to_numeric(df_clean["age"], errors="coerce")
        df_clean["age_group"] = df_clean["age_numeric"].apply(
            lambda x: "Below 15" if pd.notnull(x) and x < 15
            else ("15-19" if pd.notnull(x) and 15 <= x <= 19
            else ("20-24" if pd.notnull(x) and 20 <= x <= 24
            else ("25+" if pd.notnull(x) and x >= 25 else "Unknown")))
        )

    # 7. Standardize prep_status (Notebook cell 20) focusing on valid observations
    if "prep_status" in df_clean.columns:
        prep_norm = {
            "n- new": "N-new",
            "n-new": "N-new",
            "c-continuing": "C- continuing",
            "c- continuing": "C- continuing",
            "r-restart": "R- restart",
            "r- restart": "R- restart",
            "r-refill": "R- refill",
            "r- refill": "R- refill",
        }
        mask_valid = df_clean["prep_status"].notnull() & ~df_clean["prep_status"].astype(str).str.lower().isin(
            ["nan", "none", "null", "n/a", "nat", ""]
        )
        s_lower = df_clean.loc[mask_valid, "prep_status"].astype(str).str.strip().str.lower()
        for k, v in prep_norm.items():
            df_clean.loc[mask_valid & (s_lower == k), "prep_status"] = v

    # 8. Numeric condoms issued (Notebook cell 26)
    if "number_of_condoms_issued" in df_clean.columns:
        df_clean["number_of_condoms_issued"] = pd.to_numeric(
            df_clean["number_of_condoms_issued"], errors="coerce"
        ).fillna(0)

    # 9. Date parsing for date_of_enrolment (Notebook cell 34)
    if "date_of_enrolment" in df_clean.columns:
        df_clean["date_of_enrolment_dt"] = pd.to_datetime(
            df_clean["date_of_enrolment"], dayfirst=True, errors="coerce"
        )

    # 10. PII Masking (D-035)
    if mask_identifiers:
        for pii_col in ["name_of_client", "name_of_peer_ayp", "pe_name"]:
            if pii_col in df_clean.columns:
                df_clean[pii_col] = "***MASKED***"

    return df_clean


def clean_ayplhiv_tracker(df: pd.DataFrame, mask_identifiers: bool = False) -> pd.DataFrame:
    """Cleans and standardizes the AYPLHIV Tracker dataframe without destroying multi-month data."""
    df_clean = clean_names(df)

    # 1. Filter out records where ccc_number is null (Notebook cell 12)
    if "ccc_number" in df_clean.columns:
        df_clean = df_clean[df_clean["ccc_number"].notnull() & (df_clean["ccc_number"] != "")].copy()

    # 2. Uppercase geography and standardize SR metadata
    for col in ["region", "county", "sub_county", "ward"]:
        if col in df_clean.columns:
            df_clean[col] = df_clean[col].astype(str).str.strip().str.upper().replace({"NAN": "", "NONE": ""})

    if "sr_name" in df_clean.columns:
        df_clean["sr_name"] = df_clean["sr_name"].apply(standardize_sr_name)

    # 3. Numeric age
    if "age" in df_clean.columns:
        df_clean["age_numeric"] = pd.to_numeric(df_clean["age"], errors="coerce")

    # 4. Strip whitespace across object columns
    for col in df_clean.columns:
        if df_clean[col].dtype == "object":
            df_clean[col] = df_clean[col].apply(lambda x: str(x).strip() if pd.notnull(x) else x)

    # 5. PII Masking (D-035)
    if mask_identifiers:
        if "name_of_client" in df_clean.columns:
            df_clean["name_of_client"] = "***MASKED***"
        if "ccc_number" in df_clean.columns:
            df_clean["ccc_number"] = df_clean["ccc_number"].apply(
                lambda x: f"CCC_***{str(x)[-4:]}" if len(str(x)) >= 4 else "***"
            )

    return df_clean


def reconcile_trackers_sr(
    df_int: pd.DataFrame,
    df_plhiv: pd.DataFrame | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame | None]:
    """Reconciles Sub-Recipient names between Integrated Tracker and AYPLHIV Tracker.

    Ensures that if an SR in AYPLHIV shares the same County as an SR in Int_Tracker,
    the names align perfectly for multi-table summaries.
    """
    if df_plhiv is None or df_plhiv.empty:
        return df_int, df_plhiv

    df_p = df_plhiv.copy()

    # Map county to dominant SR name in Int_Tracker
    county_sr_map = (
        df_int.groupby("county")["sr_name"]
        .agg(lambda s: s.value_counts().index[0] if len(s.unique()) == 1 else None)
        .dropna()
        .to_dict()
    )

    for county, dominant_sr in county_sr_map.items():
        mask = (df_p["county"] == county) & (df_p["sr_name"] != dominant_sr)
        if mask.any():
            df_p.loc[mask, "sr_name"] = dominant_sr

    return df_int, df_p
