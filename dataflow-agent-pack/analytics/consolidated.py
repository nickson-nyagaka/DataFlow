"""Consolidated KP analytical engine faithfully implementing `OPTMIZED_MERGING.ipynb`.

STRICT SEPARATION NOTICE:
This module serves ONLY the Consolidated Multi-Typology KP workflow
(processing FSW, MSM, PWID, TG, VP together via `population='CONSOLIDATED'`).
The individual single-dataset KP indicator modules (`analytics/defined_package.py`,
`analytics/hts.py`, `analytics/prep.py`, `analytics/kplhiv.py`, etc.) are
intentionally NOT called or modified here so both modes remain 100% independent.

Faithfully reproduces Cells 11, 12, 14, 16, 18, 19, 22, 23, 26, and 29 of
`reference/OPTMIZED_MERGING.ipynb`.
"""

from __future__ import annotations

import re
from typing import Any

import numpy as np
import pandas as pd
from janitor import clean_names

# =====================================================================
# Notebook Cells 14 & 22: SR Name & County Standardization Maps
# =====================================================================
CONSOLIDATED_SR_NAME_MAP: dict[str, str] = {
    "HAPA KENYA KWALE": "HAPA KENYA",
    "HAPA KENYA": "HAPA KENYA",
    "AMKENI-MALINDI": "AMKENI",
    "AMKENI MALINDI": "AMKENI",
    "PUP TOP": "TOP",
    "TOP PUP": "TOP",
    "PUP-AMKENI": "AMKENI",
    "SAPTA KAYOLE": "SAPTA",
    "SAPTA KAWANGWARE": "SAPTA",
    "SAPTA GITHURAI": "SAPTA",
    "SAPTA MURANG'A": "SAPTA",
    "SAPTA PANGANI": "SAPTA",
    "SAPTA": "SAPTA",
    "NSA": "NORTHSTAR ALLIANCE",
    "NORTH STAR ALLIANCE": "NORTHSTAR ALLIANCE",
    "NORTHSTAR ALLIANCE": "NORTHSTAR ALLIANCE",
    "MILDMAY KENYA": "MIK",
    "MIK": "MIK",
    "REACHOUT CENTRE TRUST-MOMBASA": "RCT",
    "REACHOUT CENTRE TRUST-TAITA TAVETA": "RCT",
    "RCT": "RCT",
    "TWC KWALE": "TWC",
    "TWC TANA": "TWC",
    "TWC": "TWC",
}

CONSOLIDATED_COUNTY_MAP: dict[str, str] = {
    "TANARIVER": "TANA RIVER",
    "TANA RIVER": "TANA RIVER",
    "TRANSNZOIA": "TRANS NZOIA",
    "TRANS NZOIA": "TRANS NZOIA",
    "TAITA-TAVETA": "TAITA TAVETA",
    "TAITA TAVETA": "TAITA TAVETA",
}

KNOWN_CONSOLIDATED_TYPOLOGIES: set[str] = {
    "MSM",
    "FSW",
    "TG",
    "VP",
    "PWID",
    "FFX",
    "TRU",
}

EXPECTED_MONTHS = 6


# =====================================================================
# Notebook Cell 19 Helpers (Exact Regex & Row-Wise Evaluation Semantics)
# =====================================================================
def get_cols(df: pd.DataFrame, pattern: str) -> list[str]:
    """Cell 19: get columns by regex fullmatch pattern, sorted by trailing integer suffix."""
    cols = [col for col in df.columns if re.fullmatch(pattern, str(col))]

    def month_key(c: str) -> int:
        m = re.search(r"(\d+)$", str(c))
        return int(m.group(1)) if m else -1

    return sorted(cols, key=month_key)


def month_cols(df: pd.DataFrame, pattern: str, name: str, strict: bool = True) -> list[str]:
    """Cell 19: validates 6 monthly columns matching pattern for positional Q1[:3]/Q2[3:6] split."""
    cols = get_cols(df, pattern)
    if len(cols) != EXPECTED_MONTHS:
        msg = f"{name}: matched {len(cols)} columns, expected {EXPECTED_MONTHS}: {cols}"
        if strict:
            raise ValueError(msg)
    return cols


def any_in(df: pd.DataFrame, cols: list[str], values: list[str]) -> pd.Series:
    """Cell 19: exact row-wise membership check across specified monthly columns."""
    if not cols:
        return pd.Series(False, index=df.index)
    return df[cols].isin(values).any(axis=1)


def any_gt0(df: pd.DataFrame, cols: list[str]) -> pd.Series:
    """Cell 19: row-wise check for any numeric value > 0 across columns."""
    if not cols:
        return pd.Series(False, index=df.index)
    return df[cols].gt(0).any(axis=1)


def row_sum(df: pd.DataFrame, cols: list[str]) -> pd.Series:
    """Cell 19: row-wise sum across columns ignoring NaNs."""
    if not cols:
        return pd.Series(0, index=df.index)
    return df[cols].sum(axis=1, skipna=True)


def _standardize_text(val: Any) -> str:
    """Cell 22: converts missing values to 'MISSING' and trims/uppercases strings."""
    if pd.isna(val):
        return "MISSING"
    s = str(val).strip()
    if not s or s.upper() in {"NAN", "NONE"}:
        return "MISSING"
    return s.upper()


def clean_sr(val: Any) -> str:
    v = _standardize_text(val)
    return CONSOLIDATED_SR_NAME_MAP.get(v, v)


def clean_county(val: Any) -> str:
    v = _standardize_text(val).replace("-", " ")
    return CONSOLIDATED_COUNTY_MAP.get(v, v)


def standardize_consolidated_viral_load(val: Any) -> int | str:
    """Cell 22: viral load parser preserving exact notebook regex & extraction behavior."""
    val_s = str(val).strip().lower()
    if re.fullmatch(r"[<>]?ldl", val_s):
        return "LDL"
    match = re.search(r"[\d,]+", val_s)
    if match:
        return int(match.group().replace(",", ""))
    return "UNKNOWN"


def is_consolidated_suppressed(val: Any) -> bool:
    """Cell 22: viral suppression threshold (< 1000 copies/ml or 'LDL')."""
    if val == "LDL":
        return True
    if isinstance(val, int) and val < 1000:
        return True
    return False


def _vectorized_standardize_text(series: pd.Series) -> pd.Series:
    """Vectorized equivalent of `_standardize_text` preserving exact missing/blank semantics."""
    s = series.astype("string").str.strip().str.upper()
    return s.fillna("MISSING").replace({"": "MISSING", "NAN": "MISSING", "NONE": "MISSING"})


def _vectorized_clean_sr(series: pd.Series) -> pd.Series:
    return _vectorized_standardize_text(series).replace(CONSOLIDATED_SR_NAME_MAP)


def _vectorized_clean_county(series: pd.Series) -> pd.Series:
    s = _vectorized_standardize_text(series).str.replace("-", " ", regex=False)
    return s.replace(CONSOLIDATED_COUNTY_MAP)


def _ensure_clean_register(register_df: pd.DataFrame) -> pd.DataFrame:
    has_raw_headers = any(
        " " in str(c) or "(" in str(c) or "\n" in str(c) for c in register_df.columns
    )
    df = register_df.copy(deep=False)
    if has_raw_headers:
        df = clean_names(df)
    return df


def _ensure_clean_kplhiv(kplhiv_df: pd.DataFrame) -> pd.DataFrame:
    has_raw_headers = any(
        " " in str(c) or "(" in str(c) or "\n" in str(c) for c in kplhiv_df.columns
    )
    df = kplhiv_df.copy(deep=False)
    if has_raw_headers:
        df = clean_names(df)
    return df


def compute_consolidated_register_indicators(
    register_df: pd.DataFrame,
    strict_columns: bool = True,
    strict_typology: bool = True,
) -> pd.DataFrame:
    """Reproduces OPTMIZED_MERGING.ipynb Cells 11, 14, 16, 18, 19 & 29 faithfully."""
    kvp_merged = _ensure_clean_register(register_df)

    # Resolve typology column (Notebook Cell 18 & 19)
    typology_col = (
        "key_vulnerable_population_type"
        if "key_vulnerable_population_type" in kvp_merged.columns
        else "key_vulnerable_population_type_"
    )
    if typology_col not in kvp_merged.columns:
        if "_source_typology" in kvp_merged.columns:
            kvp_merged[typology_col] = kvp_merged["_source_typology"]
        else:
            raise ValueError("Missing 'key_vulnerable_population_type' column in consolidated Register.")

    # Notebook Cell 18 & 23: standardize Fisherfolk -> FFX while keeping case-normalized typologies
    raw_typ = kvp_merged[typology_col].replace({"Fisherfolk": "FFX", "FISHERFOLK": "FFX"})
    # Only fallback to upload _source_typology if cell itself is blank/NaN (never overwrite valid sub-typologies like FFX/TRU)
    if "_source_typology" in kvp_merged.columns:
        is_blank_typ = raw_typ.isna() | raw_typ.astype(str).str.strip().str.upper().isin({"", "NAN", "NONE", "MISSING"})
        raw_typ = raw_typ.where(~is_blank_typ, kvp_merged["_source_typology"])

    kvp_merged["key_vulnerable_population_type"] = (
        raw_typ.astype(str).str.strip().str.upper().replace({"FISHERFOLK": "FFX"})
    )
    typology = kvp_merged["key_vulnerable_population_type"]

    if strict_typology:
        unexpected = sorted(set(typology.unique()) - KNOWN_CONSOLIDATED_TYPOLOGIES)
        if unexpected:
            raise ValueError(
                f"Unexpected typology labels: {unexpected}. Expected one of {sorted(KNOWN_CONSOLIDATED_TYPOLOGIES)}."
            )

    # Cell 11 & 14 & 23 key standardization (vectorized)
    for demo_col in [
        "region",
        "kp_vp_unique_identifier_code",
        "kp_vp_unique_identifier_code_",
        "peer_educator_code",
        "sub_county",
    ]:
        if demo_col in kvp_merged.columns:
            kvp_merged[demo_col] = kvp_merged[demo_col].astype("string").str.strip().str.upper()

    if "region" in kvp_merged.columns:
        kvp_merged["region"] = _vectorized_standardize_text(kvp_merged["region"])
    if "sr_name" in kvp_merged.columns:
        kvp_merged["sr_name"] = _vectorized_clean_sr(kvp_merged["sr_name"])
    if "county" in kvp_merged.columns:
        kvp_merged["county"] = _vectorized_clean_county(kvp_merged["county"])

    # Ensure standard UIC reference column exists (no fabricated identifiers)
    if "kp_vp_unique_identifier_code" not in kvp_merged.columns:
        if "kp_vp_unique_identifier_code_" in kvp_merged.columns:
            kvp_merged["kp_vp_unique_identifier_code"] = kvp_merged["kp_vp_unique_identifier_code_"]
        else:
            kvp_merged["kp_vp_unique_identifier_code"] = pd.Series(
                pd.NA, index=kvp_merged.index, dtype="string"
            )

    # Notebook Cell 16: Age group calculation (vectorized)
    ages = pd.to_numeric(kvp_merged.get("age", pd.Series(np.nan, index=kvp_merged.index)), errors="coerce")
    age_group = pd.Series(
        np.select(
            [
                ages.notna() & (ages >= 15) & (ages <= 19),
                ages.notna() & (ages >= 20) & (ages <= 24),
                ages.notna() & (ages >= 25),
            ],
            ["15-19", "20-24", "25+"],
            default="Below 15",
        ),
        index=kvp_merged.index,
    )

    # Notebook Cell 29: Sex & Age-Sex grouping
    sex_col = "sex_m_f_" if "sex_m_f_" in kvp_merged.columns else (
        "sex_m_f" if "sex_m_f" in kvp_merged.columns else "sex"
    )
    if sex_col in kvp_merged.columns:
        sex_group = (
            kvp_merged[sex_col]
            .astype("string")
            .str.strip()
            .str.upper()
            .replace({"MALE": "M", "FEMALE": "F"})
            .fillna("F")
        )
    else:
        sex_group = pd.Series("F", index=kvp_merged.index)

    age_sex_group = age_group.astype(str) + "_" + sex_group.astype(str)

    # Collect all Cell 19 derived columns cleanly to avoid DataFrame fragmentation
    derived: dict[str, Any] = {
        "age_group": age_group,
        "sex_group": sex_group,
        "age_sex_group": age_sex_group,
    }

    # =====================
    # 0. TYPOLOGY RULES (Cell 19)
    # =====================
    is_pwid = typology.eq("PWID")
    derived["nsp_required"] = np.where(is_pwid, 1, 0)

    # =====================
    # 1. PrEP indicators (Cell 19)
    # =====================
    prep_cols = month_cols(kvp_merged, r"prep_status_?\d*", "prep_status", strict=strict_columns)
    prep_q1_cols, prep_q2_cols = prep_cols[:3], prep_cols[3:6]

    derived["prep_q1"] = np.where(
        any_in(kvp_merged, prep_q1_cols, ["Initiated", "Restart", "Refill", "Switched"]), 1, 0
    )
    derived["prep_refill_q1"] = np.where(any_in(kvp_merged, prep_q1_cols, ["Refill"]), 1, 0)
    derived["prep_initiate_q1"] = np.where(any_in(kvp_merged, prep_q1_cols, ["Initiated"]), 1, 0)
    derived["prep_restart_q1"] = np.where(any_in(kvp_merged, prep_q1_cols, ["Restart"]), 1, 0)
    derived["prep_disc_q1"] = np.where(any_in(kvp_merged, prep_q1_cols, ["Discontinued"]), 1, 0)
    derived["prep_switched_q1"] = np.where(any_in(kvp_merged, prep_q1_cols, ["Switched"]), 1, 0)

    derived["prep_q2"] = np.where(
        any_in(kvp_merged, prep_q2_cols, ["Initiated", "Restart", "Refill", "Switched"]), 1, 0
    )
    derived["prep_refill_q2"] = np.where(any_in(kvp_merged, prep_q2_cols, ["Refill"]), 1, 0)
    derived["prep_switched_q2"] = np.where(any_in(kvp_merged, prep_q2_cols, ["Switched"]), 1, 0)
    derived["prep_initiate_q2"] = np.where(any_in(kvp_merged, prep_q2_cols, ["Initiated"]), 1, 0)
    derived["prep_restart_q2"] = np.where(any_in(kvp_merged, prep_q2_cols, ["Restart"]), 1, 0)
    derived["prep_disc_q2"] = np.where(any_in(kvp_merged, prep_q2_cols, ["Discontinued"]), 1, 0)
    derived["prep_sem"] = np.where((derived["prep_q1"] + derived["prep_q2"]) >= 1, 1, 0)

    # =====================
    # 2. HIV testing indicators (Cell 19)
    # =====================
    hiv_cols = month_cols(kvp_merged, r"hiv_tested_results_p_n_nd_na_.*", "hiv_tested_results", strict=strict_columns)
    hiv_q1_cols, hiv_q2_cols = hiv_cols[:3], hiv_cols[3:6]

    derived["hts_q1"] = np.where(any_in(kvp_merged, hiv_q1_cols, ["Negative", "Positive"]), 1, 0)
    derived["hts_negative_q1"] = np.where(any_in(kvp_merged, hiv_q1_cols, ["Negative"]), 1, 0)
    derived["hts_positive_q1"] = np.where(any_in(kvp_merged, hiv_q1_cols, ["Positive"]), 1, 0)

    derived["hts_q2"] = np.where(any_in(kvp_merged, hiv_q2_cols, ["Negative", "Positive"]), 1, 0)
    derived["hts_negative_q2"] = np.where(any_in(kvp_merged, hiv_q2_cols, ["Negative"]), 1, 0)
    derived["hts_positive_q2"] = np.where(any_in(kvp_merged, hiv_q2_cols, ["Positive"]), 1, 0)

    # Exact Cell 19 expressions for hts_*_sem and hts_sem_any:
    derived["hts_negative_sem"] = np.where(
        ((derived["hts_negative_q1"] > 0) & (derived["hts_negative_q2"] > 0))
        | ((derived["hts_negative_q1"] == 0) & (derived["hts_negative_q2"] > 0)),
        1,
        0,
    )
    derived["hts_positive_sem"] = np.where(
        ((derived["hts_positive_q1"] > 0) & (derived["hts_positive_q2"] > 0))
        | ((derived["hts_positive_q1"] == 0) & (derived["hts_positive_q2"] > 0)),
        1,
        0,
    )
    derived["hts_sem"] = np.where(
        ((derived["hts_q1"] > 0) & (derived["hts_q2"] > 0))
        | ((derived["hts_q1"] == 0) & (derived["hts_q2"] > 0)),
        1,
        0,
    )
    derived["hts_sem_any"] = np.where(
        (derived["hts_q1"] > 0) | (derived["hts_q2"] > 0),
        1,
        0,
    )

    # =====================
    # 3. ART outcome indicators (Cell 19)
    # =====================
    art_cols = month_cols(kvp_merged, r"art_outcome(_\d+)?$", "art_outcome", strict=strict_columns)
    art_q1_cols, art_q2_cols = art_cols[:3], art_cols[3:6]

    derived["activeart"] = np.where(any_in(kvp_merged, art_q1_cols, ["Active"]), 1, 0)
    derived["activeart_q2"] = np.where(any_in(kvp_merged, art_q2_cols, ["Active"]), 1, 0)

    # =====================
    # 4. STI indicators (Cell 19)
    # =====================
    sti_screened_cols = month_cols(kvp_merged, r"screened_for_stis_y_n_.*", "sti_screened", strict=strict_columns)
    sti_diag_cols = month_cols(kvp_merged, r"diagnosed_with_sti_y_n_.*", "sti_diagnosed", strict=strict_columns)
    sti_treat_cols = month_cols(kvp_merged, r".*treated_for_stis.*", "sti_treated", strict=False)

    sti_screened_q1_cols, sti_screened_q2_cols = sti_screened_cols[:3], sti_screened_cols[3:6]
    sti_diag_q1_cols, sti_diag_q2_cols = sti_diag_cols[:3], sti_diag_cols[3:6]
    sti_treat_q1_cols, sti_treat_q2_cols = sti_treat_cols[:3], sti_treat_cols[3:6]

    derived["sti_screened_q1"] = np.where(any_in(kvp_merged, sti_screened_q1_cols, ["Yes"]), 1, 0)
    derived["sti_screened_q2"] = np.where(any_in(kvp_merged, sti_screened_q2_cols, ["Yes"]), 1, 0)
    derived["sti_screened_sem"] = np.where((derived["sti_screened_q1"] + derived["sti_screened_q2"]) >= 1, 1, 0)

    derived["sti_diagnosed_q1"] = np.where(any_in(kvp_merged, sti_diag_q1_cols, ["Yes"]), 1, 0)
    derived["sti_diagnosed_q2"] = np.where(any_in(kvp_merged, sti_diag_q2_cols, ["Yes"]), 1, 0)
    derived["sti_diagnosed_sem"] = np.where((derived["sti_diagnosed_q1"] + derived["sti_diagnosed_q2"]) >= 1, 1, 0)

    derived["sti_treated_q1"] = np.where(any_in(kvp_merged, sti_treat_q1_cols, ["Yes"]), 1, 0)
    derived["sti_treated_q2"] = np.where(any_in(kvp_merged, sti_treat_q2_cols, ["Yes"]), 1, 0)
    derived["sti_treated_sem"] = np.where((derived["sti_treated_q1"] + derived["sti_treated_q2"]) >= 1, 1, 0)

    # =====================
    # 5. Peer Education & RRC (Cell 19)
    # =====================
    peer_ed_cols = month_cols(kvp_merged, r"received_peer_education_y_n_.*", "peer_education", strict=strict_columns)
    rrc_cols = month_cols(kvp_merged, r"provided_with_risk_reduction_counselling_y_n_.*", "rrc", strict=strict_columns)

    peer_ed_q1_cols, peer_ed_q2_cols = peer_ed_cols[:3], peer_ed_cols[3:6]
    rrc_q1_cols, rrc_q2_cols = rrc_cols[:3], rrc_cols[3:6]

    derived["peereducation_q1"] = np.where(any_in(kvp_merged, peer_ed_q1_cols, ["Yes"]), 1, 0)
    derived["peereducation_q2"] = np.where(any_in(kvp_merged, peer_ed_q2_cols, ["Yes"]), 1, 0)
    derived["peereducation_sem"] = np.where((derived["peereducation_q1"] + derived["peereducation_q2"]) >= 1, 1, 0)

    derived["rrc_q1"] = np.where(any_in(kvp_merged, rrc_q1_cols, ["Yes"]), 1, 0)
    derived["rrc_q2"] = np.where(any_in(kvp_merged, rrc_q2_cols, ["Yes"]), 1, 0)

    derived["he_rrc_q1"] = np.where((derived["peereducation_q1"] == 1) | (derived["rrc_q1"] == 1), 1, 0)
    derived["he_rrc_q2"] = np.where((derived["peereducation_q2"] == 1) | (derived["rrc_q2"] == 1), 1, 0)
    derived["he_rrc_sem"] = np.where((derived["he_rrc_q1"] + derived["he_rrc_q2"]) >= 1, 1, 0)

    # =====================
    # 6. TB screening indicators (Cell 19)
    # =====================
    tb_screened_cols = month_cols(kvp_merged, r"screened_for_tb_?\d*", "tb_screened", strict=strict_columns)
    tb_screened_q1_cols, tb_screened_q2_cols = tb_screened_cols[:3], tb_screened_cols[3:6]

    derived["tb_screened_q1"] = np.where(any_in(kvp_merged, tb_screened_q1_cols, ["Yes"]), 1, 0)
    derived["tb_screened_q2"] = np.where(any_in(kvp_merged, tb_screened_q2_cols, ["Yes"]), 1, 0)
    derived["tb_screened_sem"] = np.where((derived["tb_screened_q1"] + derived["tb_screened_q2"]) >= 1, 1, 0)

    # =====================
    # 7. Condoms & NSP (Cell 19)
    # =====================
    condoms_cols = month_cols(
        kvp_merged, r"condoms_distributed_indicate_number_n_a_for_inmates_.*", "condoms", strict=strict_columns
    )
    nsp_cols = month_cols(
        kvp_merged, r"needles_and_syringes_distributed_indicate_number_n_a_for_inmates_.*", "nsp", strict=strict_columns
    )
    condoms_q1_cols, condoms_q2_cols = condoms_cols[:3], condoms_cols[3:6]
    nsp_q1_cols, nsp_q2_cols = nsp_cols[:3], nsp_cols[3:6]

    if condoms_cols or nsp_cols:
        kvp_merged[condoms_cols + nsp_cols] = kvp_merged[condoms_cols + nsp_cols].apply(
            pd.to_numeric, errors="coerce"
        )

    derived["condoms_q1"] = np.where(any_gt0(kvp_merged, condoms_q1_cols), 1, 0)
    derived["condoms_q2"] = np.where(any_gt0(kvp_merged, condoms_q2_cols), 1, 0)
    derived["condoms_sem"] = np.where((derived["condoms_q1"] + derived["condoms_q2"]) >= 1, 1, 0)

    derived["total_condoms_q1"] = row_sum(kvp_merged, condoms_q1_cols)
    derived["total_condoms_q2"] = row_sum(kvp_merged, condoms_q2_cols)
    derived["total_condoms_sem"] = derived["total_condoms_q1"] + derived["total_condoms_q2"]

    # NSP (PWID ONLY: every other typology is forced to 0)
    derived["nsp_q1"] = np.where(is_pwid & any_gt0(kvp_merged, nsp_q1_cols), 1, 0)
    derived["nsp_q2"] = np.where(is_pwid & any_gt0(kvp_merged, nsp_q2_cols), 1, 0)
    derived["nsp_sem"] = np.where((derived["nsp_q1"] + derived["nsp_q2"]) >= 1, 1, 0)

    derived["total_nsp_q1"] = np.where(is_pwid, row_sum(kvp_merged, nsp_q1_cols), 0)
    derived["total_nsp_q2"] = np.where(is_pwid, row_sum(kvp_merged, nsp_q2_cols), 0)
    derived["total_nsp_sem"] = derived["total_nsp_q1"] + derived["total_nsp_q2"]

    derived["nsp_met_q1"] = np.where((~is_pwid) | (derived["nsp_q1"] == 1), 1, 0)
    derived["nsp_met_q2"] = np.where((~is_pwid) | (derived["nsp_q2"] == 1), 1, 0)

    # =====================
    # 8. Positive / ART / PLHIV (Cell 19)
    # =====================
    derived["testedpositive_q1"] = np.where(any_in(kvp_merged, hiv_q1_cols, ["Positive"]), 1, 0)
    derived["testedpositive_q2"] = np.where(any_in(kvp_merged, hiv_q2_cols, ["Positive"]), 1, 0)
    derived["testedpositive_sem"] = np.where((derived["testedpositive_q1"] + derived["testedpositive_q2"]) >= 1, 1, 0)

    onart_cols = month_cols(kvp_merged, r"currently_on_art_y_n_n_a_.*", "on_art", strict=strict_columns)
    onart_q1_cols, onart_q2_cols = onart_cols[:3], onart_cols[3:6]

    derived["onart_q1"] = np.where(any_in(kvp_merged, onart_q1_cols, ["Yes"]), 1, 0)
    derived["onart_q2"] = np.where(any_in(kvp_merged, onart_q2_cols, ["Yes"]), 1, 0)
    derived["onart_sem"] = np.where((derived["onart_q1"] + derived["onart_q2"]) >= 1, 1, 0)

    derived["positive_art"] = np.where((derived["testedpositive_q1"] == 1) & (derived["onart_q1"] == 1), 1, 0)
    derived["positive_art_q2"] = np.where((derived["testedpositive_q2"] == 1) & (derived["onart_q2"] == 1), 1, 0)
    derived["positive_art_sem"] = np.where((derived["positive_art"] + derived["positive_art_q2"]) >= 1, 1, 0)
    derived["plhiv"] = np.where(any_in(kvp_merged, hiv_q1_cols, ["Known positive"]), 1, 0)
    derived["plhiv_q2"] = np.where(any_in(kvp_merged, hiv_q2_cols, ["Known positive"]), 1, 0)

    # =====================
    # 9. PLHIV Service (Cell 19)
    # =====================
    derived["plhivservice_q1"] = np.where(
        (derived["plhiv"] == 1)
        & (derived["sti_screened_q1"] == 1)
        & (derived["condoms_q1"] == 1)
        & (derived["nsp_met_q1"] == 1)
        & (derived["he_rrc_q1"] == 1)
        & (derived["tb_screened_q1"] == 1),
        1,
        0,
    )
    derived["plhivservice_q2"] = np.where(
        (derived["plhiv_q2"] == 1)
        & (derived["sti_screened_q2"] == 1)
        & (derived["condoms_q2"] == 1)
        & (derived["nsp_met_q2"] == 1)
        & (derived["he_rrc_q2"] == 1)
        & (derived["tb_screened_q2"] == 1),
        1,
        0,
    )

    # =====================
    # 10. Defined Package (Cell 19)
    # =====================
    derived["definedpackage_q1"] = np.where(
        (
            (derived["hts_q1"] == 1)
            & (derived["nsp_met_q1"] == 1)
            & (derived["sti_screened_q1"] == 1)
            & (derived["tb_screened_q1"] == 1)
            & (derived["condoms_q1"] == 1)
            & (derived["he_rrc_q1"] == 1)
        )
        | (derived["plhivservice_q1"] == 1),
        1,
        0,
    )
    derived["definedpackage_q2"] = np.where(
        (
            (derived["hts_q2"] == 1)
            & (derived["nsp_met_q2"] == 1)
            & (derived["sti_screened_q2"] == 1)
            & (derived["tb_screened_q2"] == 1)
            & (derived["condoms_q2"] == 1)
            & (derived["he_rrc_q2"] == 1)
        )
        | (derived["plhivservice_q2"] == 1),
        1,
        0,
    )
    derived["definedpackage_sem"] = np.where(
        (derived["definedpackage_q1"] + derived["definedpackage_q2"]) >= 1, 1, 0
    )

    # Attach all derived columns cleanly (replacing if already present)
    base_cols_to_drop = [c for c in derived if c in kvp_merged.columns]
    if base_cols_to_drop:
        kvp_merged = kvp_merged.drop(columns=base_cols_to_drop)
    derived_df = pd.DataFrame(derived, index=kvp_merged.index)
    return pd.concat([kvp_merged, derived_df], axis=1)


def compute_consolidated_kplhiv_summary(
    kplhiv_df: pd.DataFrame | None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Reproduces OPTMIZED_MERGING.ipynb Cells 12 & 22 faithfully."""
    keys = ["region", "sr_name", "county", "key_vulnerable_population_type"]
    if kplhiv_df is None or kplhiv_df.empty:
        return pd.DataFrame(), pd.DataFrame(columns=keys + ["Total_KPLHIV", "Suppressed"])

    ckp = _ensure_clean_kplhiv(kplhiv_df)
    ckp = ckp.rename(
        columns={
            "program_uic": "kp_vp_unique_identifier_code_",
            "ccc_no_provided_by_art_centre_": "ccc_number_nupi_n_a_10_digit_number_",
        }
    )

    vl_col = "levels_copies_ml_" if "levels_copies_ml_" in ckp.columns else (
        next((c for c in ckp.columns if "levels_copies_ml" in str(c)), None)
    )
    if vl_col:
        unique_vl = ckp[vl_col].unique()
        vl_map = {v: standardize_consolidated_viral_load(v) for v in unique_vl}
        supp_map = {v: is_consolidated_suppressed(sv) for v, sv in vl_map.items()}
        ckp["standardized_viral_load"] = ckp[vl_col].map(vl_map)
        ckp["is_suppressed"] = ckp[vl_col].map(supp_map).astype(bool)
    else:
        ckp["standardized_viral_load"] = "UNKNOWN"
        ckp["is_suppressed"] = False

    ckp["region"] = _vectorized_standardize_text(
        ckp.get("region", pd.Series("MISSING", index=ckp.index))
    )
    ckp["sr_name"] = _vectorized_clean_sr(
        ckp.get("sr_name", pd.Series("MISSING", index=ckp.index))
    )
    ckp["county"] = _vectorized_clean_county(
        ckp.get("county", pd.Series("MISSING", index=ckp.index))
    )

    pop_src_col = "population_type" if "population_type" in ckp.columns else (
        "key_vulnerable_population_type" if "key_vulnerable_population_type" in ckp.columns else None
    )
    if pop_src_col:
        ckp["key_vulnerable_population_type"] = (
            _vectorized_standardize_text(ckp[pop_src_col]).replace({"FISHERFOLK": "FFX"})
        )
    elif "_source_typology" in ckp.columns:
        ckp["key_vulnerable_population_type"] = (
            _vectorized_standardize_text(ckp["_source_typology"]).replace({"FISHERFOLK": "FFX"})
        )
    else:
        ckp["key_vulnerable_population_type"] = "FSW"

    # Cell 22 line 732: recover missing typology
    if "_source_typology" in ckp.columns:
        missing_mask = ckp["key_vulnerable_population_type"] == "MISSING"
        if missing_mask.any():
            ckp.loc[missing_mask, "key_vulnerable_population_type"] = (
                _vectorized_standardize_text(ckp.loc[missing_mask, "_source_typology"]).replace({"FISHERFOLK": "FFX"})
            )
    ckp.loc[
        ckp["key_vulnerable_population_type"] == "MISSING",
        "key_vulnerable_population_type",
    ] = "FSW"

    if "kp_vp_unique_identifier_code_" not in ckp.columns:
        if "kp_vp_unique_identifier_code" in ckp.columns:
            ckp["kp_vp_unique_identifier_code_"] = ckp["kp_vp_unique_identifier_code"]
        else:
            ckp["kp_vp_unique_identifier_code_"] = pd.Series(
                pd.NA, index=ckp.index, dtype="string"
            )

    ckp["kp_vp_unique_identifier_code_"] = (
        ckp["kp_vp_unique_identifier_code_"].astype("string").str.strip().str.upper()
    )

    summary_kplhiv = (
        ckp.groupby(keys, observed=True)
        .agg(
            Total_KPLHIV=("kp_vp_unique_identifier_code_", "nunique"),
            Suppressed=("is_suppressed", "sum"),
        )
        .reset_index()
    )
    summary_kplhiv["Total_KPLHIV"] = summary_kplhiv["Total_KPLHIV"].astype(int)
    summary_kplhiv["Suppressed"] = summary_kplhiv["Suppressed"].astype(int)
    return ckp, summary_kplhiv


def run_consolidated_analytics(
    register_df: pd.DataFrame,
    kplhiv_df: pd.DataFrame | None = None,
    strict_columns: bool = True,
    strict_typology: bool = True,
) -> dict[str, Any]:
    """Full end-to-end Consolidated Analytics pipeline matching OPTMIZED_MERGING.ipynb Cells 11-29."""
    kvp_merged = compute_consolidated_register_indicators(
        register_df, strict_columns=strict_columns, strict_typology=strict_typology
    )
    cleaned_kplhiv, summary_kplhiv = compute_consolidated_kplhiv_summary(kplhiv_df)

    # Cell 23 & 26 grain
    keys = ["region", "sr_name", "county", "key_vulnerable_population_type"]
    agg_df = kvp_merged.assign(**{k: kvp_merged[k].fillna("MISSING") for k in keys})
    if "peer_educator_code" not in agg_df.columns:
        agg_df["peer_educator_code"] = "PE_UNKNOWN"

    # Cell 23 Step 2: Age group counts pivoted by all 4 keys
    age_order = ["Below 15", "15-19", "20-24", "25+"]
    age_group_counts = (
        agg_df.groupby(keys + ["age_group"], observed=True)
        .size()
        .reset_index(name="total")
        .pivot_table(
            index=keys,
            columns="age_group",
            values="total",
            fill_value=0,
        )
        .reset_index()
    )
    age_group_counts.columns.name = None
    for ag in age_order:
        if ag not in age_group_counts.columns:
            age_group_counts[ag] = 0
    age_group_cols = [c for c in age_order if c in age_group_counts.columns] + [
        c for c in age_group_counts.columns if c not in keys and c not in age_order
    ]
    age_group_counts = age_group_counts[keys + age_group_cols]

    # Cell 23 Step 3: Main indicator aggregation
    summary_register = (
        agg_df.groupby(keys, observed=True)
        .agg(
            TotalCohort=("kp_vp_unique_identifier_code", "nunique"),
            TotalPE=("peer_educator_code", "nunique"),
            HTSQ1=("hts_q1", "sum"),
            HTSQ2=("hts_q2", "sum"),
            HTS_SEM=("hts_sem", "sum"),
            HTS_SEM_ANY=("hts_sem_any", "sum"),
            HTS_Negative=("hts_negative_q1", "sum"),
            HTS_Negative_Q2=("hts_negative_q2", "sum"),
            HTS_Negative_SEM=("hts_negative_sem", "sum"),
            HTS_Positive=("hts_positive_q1", "sum"),
            HTS_Positive_Q2=("hts_positive_q2", "sum"),
            HTS_Positive_SEM=("hts_positive_sem", "sum"),
            DefinedPackage_Q1=("definedpackage_q1", "sum"),
            DefinedPackage_Q2=("definedpackage_q2", "sum"),
            DefinedPackage_SEM=("definedpackage_sem", "sum"),
            TestedPositive_Q1=("testedpositive_q1", "sum"),
            TestedPositive_Q2=("testedpositive_q2", "sum"),
            TestedPositive_SEM=("testedpositive_sem", "sum"),
            New_on_ART=("positive_art", "sum"),
            New_on_ART_Q2=("positive_art_q2", "sum"),
            New_on_ART_SEM=("positive_art_sem", "sum"),
            CurrentArt_Q1=("onart_q1", "sum"),
            CurrentArt_Q2=("onart_q2", "sum"),
            CurrentArt_SEM=("onart_sem", "sum"),
            ReceivedCondom_Q1=("condoms_q1", "sum"),
            ReceivedCondom_Q2=("condoms_q2", "sum"),
            ReceivedCondom_SEM=("condoms_sem", "sum"),
            STISCREENEDQ_1=("sti_screened_q1", "sum"),
            STISCREENEDQ_2=("sti_screened_q2", "sum"),
            STI_SCREENED_SEM=("sti_screened_sem", "sum"),
            STIDiagnosid_Q1=("sti_diagnosed_q1", "sum"),
            STI_DIAGNOSED_Q2=("sti_diagnosed_q2", "sum"),
            STI_DIAGNOSED_SEM=("sti_diagnosed_sem", "sum"),
            STItreated_Q1=("sti_treated_q1", "sum"),
            STI_TREATED_Q2=("sti_treated_q2", "sum"),
            STI_TREATED_SEM=("sti_treated_sem", "sum"),
            TB_SCREENED_Q1=("tb_screened_q1", "sum"),
            TB_SCREENED_Q2=("tb_screened_q2", "sum"),
            TB_SCREENED_SEM=("tb_screened_sem", "sum"),
            PeerEducation_Q1=("peereducation_q1", "sum"),
            PeerEducation_Q2=("peereducation_q2", "sum"),
            PeerEducation_SEM=("peereducation_sem", "sum"),
            HE_RRC_Q1=("he_rrc_q1", "sum"),
            HE_RRC_Q2=("he_rrc_q2", "sum"),
            HE_RRC_SEM=("he_rrc_sem", "sum"),
            PREP_Q1=("prep_q1", "sum"),
            PREP_Q2=("prep_q2", "sum"),
            PREP_SEM=("prep_sem", "sum"),
            NSP_Q1=("nsp_q1", "sum"),
            NSP_Q2=("nsp_q2", "sum"),
            NSP_SEM=("nsp_sem", "sum"),
            total_condoms_Q1=("total_condoms_q1", "sum"),
            total_condoms_Q2=("total_condoms_q2", "sum"),
            total_condoms_SEM=("total_condoms_sem", "sum"),
            total_nsp_Q1=("total_nsp_q1", "sum"),
            total_nsp_Q2=("total_nsp_q2", "sum"),
            total_nsp_SEM=("total_nsp_sem", "sum"),
        )
        .reset_index()
    )

    # Cell 26 merges & column order
    final_summary = pd.merge(
        summary_register,
        age_group_counts,
        on=keys,
        how="left",
        validate="one_to_one",
    )
    final_summary = pd.merge(
        final_summary,
        summary_kplhiv,
        on=keys,
        how="left",
    )

    kplhiv_cols = ["Total_KPLHIV", "Suppressed"]
    for c in age_group_cols + kplhiv_cols:
        if c not in final_summary.columns:
            final_summary[c] = 0
        final_summary[c] = final_summary[c].fillna(0).astype(int)

    remaining = [
        c for c in final_summary.columns if c not in keys + age_group_cols + kplhiv_cols
    ]
    base_order = keys + age_group_cols + remaining
    anchor = "HTS_Positive_Q2"
    if anchor in base_order:
        idx = base_order.index(anchor) + 1
        new_order = base_order[:idx] + kplhiv_cols + base_order[idx:]
    else:
        new_order = base_order + kplhiv_cols

    seen: set[str] = set()
    ordered: list[str] = []
    for c in new_order:
        if c in final_summary.columns and c not in seen:
            seen.add(c)
            ordered.append(c)
    final_summary = final_summary[ordered]

    # Cast numeric indicators cleanly to integer
    for c in final_summary.columns:
        if c not in keys:
            final_summary[c] = pd.to_numeric(final_summary[c], errors="coerce").fillna(0).astype(int)

    # Typology-level aggregate summary table (useful for dashboards, analytics, exports)
    num_ind_cols = [c for c in final_summary.columns if c not in keys]
    typology_summary = (
        final_summary.groupby("key_vulnerable_population_type", observed=True)[num_ind_cols]
        .sum()
        .reset_index()
        .sort_values("TotalCohort", ascending=False)
        .reset_index(drop=True)
    )

    return {
        "cleaned_register": kvp_merged,
        "cleaned_kplhiv": cleaned_kplhiv,
        "summary_register": summary_register,
        "summary_fsw": summary_register,
        "summary_kplhiv": summary_kplhiv,
        "age_group_counts": age_group_counts,
        "final_summary": final_summary,
        "typology_summary": typology_summary,
    }
