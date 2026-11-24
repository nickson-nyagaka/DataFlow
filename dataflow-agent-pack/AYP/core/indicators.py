"""Analytical indicator calculation engine for AYP module.

Implements indicator formulas from DataManageAYP.ipynb and client-approved specifications:
- New_ART: art_initiated == 'Yes' only
- Current_On_ART: art_initiated == 'On art' only
- TestedPositive: hiv_results == 'Positive'
- TestedNegative: hiv_results in ['Negative', 'Previously negative']
- TotalPositive: hiv_results in ['Positive', 'Known positive']
- Multi-month AYPLHIV tracking for Contacted, Visited, and ONART
Zero dependencies on KP calculation engines.
"""

from __future__ import annotations

import re
from typing import Any
import numpy as np
import pandas as pd


def standardize_viral_load(val: Any) -> str | int:
    """Standardizes viral load strings per Notebook cell 41."""
    if pd.isnull(val):
        return "UNKNOWN"
    s = str(val).strip().lower()
    if re.fullmatch(r"[<>]?ldl", s) or "ldl" in s:
        return "LDL"

    match = re.search(r"[\d,]+", s)
    if match:
        try:
            return int(match.group().replace(",", ""))
        except ValueError:
            pass
    return "UNKNOWN"


def is_suppressed(val: Any) -> int:
    """Evaluates viral suppression (< 1000 copies or LDL)."""
    if val == "LDL":
        return 1
    if isinstance(val, (int, float)) and val < 1000:
        return 1
    return 0


def extract_ayp_prep_cascade(df: pd.DataFrame) -> dict[str, int]:
    """Extracts PrEP cascade observations focusing on target statuses, including only available ones in the dataset."""
    if "prep_status" not in df.columns or df.empty:
        return {}

    focus_prep_variants = {
        "n-new": "N-new",
        "n- new": "N-new",
        "c- continuing": "C- continuing",
        "c-continuing": "C- continuing",
        "r- restart": "R- restart",
        "r-restart": "R- restart",
        "r- refill": "R- refill",
        "r-refill": "R- refill",
    }
    canonical_order = ["N-new", "C- continuing", "R- restart", "R- refill"]

    prep_series = df["prep_status"].dropna().astype(str).str.strip()
    valid_series = prep_series[
        ~prep_series.str.lower().isin(["", "nan", "none", "null", "n/a", "nat"])
    ]

    mapped = valid_series.str.lower().map(focus_prep_variants).dropna()
    vc = mapped.value_counts().to_dict()

    result: dict[str, int] = {}
    for stage in canonical_order:
        if stage in vc and vc[stage] > 0:
            result[stage] = int(vc[stage])

    return result


def calculate_int_tracker_indicators(df: pd.DataFrame) -> pd.DataFrame:
    """Computes all coverage and service indicators on the cleaned Integrated Tracker."""
    df_ind = df.copy()

    # 1. InitiatedPrep / PREP (Notebook Cell 20, 29)
    valid_prep_statuses = [
        "N- new", "N-new", "C- continuing", "C-continuing",
        "R- refill", "R-refill", "R- restart", "R-restart"
    ]
    df_ind["PREP"] = np.where(
        df_ind["prep_status"].isin(valid_prep_statuses), 1, 0
    )
    df_ind["InitiatedPrep"] = df_ind["PREP"]

    # 2. HTS (Notebook Cell 29)
    df_ind["HTS"] = np.where(
        df_ind["tested_for_hiv"].astype(str).str.strip().str.capitalize() == "Yes", 1, 0
    )
    df_ind["HTS_sem"] = df_ind["HTS"]

    # 3. Known_Positives (Notebook Cell 29)
    hiv_res_clean = df_ind["hiv_results"].astype(str).str.strip().str.capitalize()
    df_ind["Known_Positives"] = np.where(
        hiv_res_clean.isin(["Known positive", "Known Positive"]), 1, 0
    )

    # 4. TestedPositive (HIV results == 'Positive' only)
    df_ind["TestedPositive"] = np.where(
        hiv_res_clean == "Positive", 1, 0
    )

    # 5. TestedNegative (HIV results in ['Negative', 'Previously negative'])
    df_ind["TestedNegative"] = np.where(
        hiv_res_clean.isin(["Negative", "Previously negative"]), 1, 0
    )

    # 6. TotalPositive (Positive or Known positive)
    df_ind["TotalPositive"] = np.where(
        hiv_res_clean.isin(["Positive", "Known positive", "Known Positive"]), 1, 0
    )

    # 7. New_ART (art_initiated == 'Yes' only per user instruction)
    art_init_clean = df_ind["art_initiated"].astype(str).str.strip().str.capitalize()
    df_ind["New_ART"] = np.where(
        art_init_clean == "Yes", 1, 0
    )

    # 8. Current_On_ART (art_initiated == 'On art' per user instruction)
    art_init_lower = df_ind["art_initiated"].astype(str).str.strip().str.lower()
    df_ind["Current_On_ART"] = np.where(
        art_init_lower == "on art", 1, 0
    )
    df_ind["ON_ART"] = df_ind["New_ART"] + df_ind["Current_On_ART"]

    # 9. PeerEducation (Notebook Cell 29)
    df_ind["PeerEducation"] = np.where(
        df_ind["provided_with_peer_education"].astype(str).str.strip().str.capitalize() == "Yes", 1, 0
    )

    # 10. SRHinfo (Notebook Cell 29)
    df_ind["SRHinfo"] = np.where(
        df_ind["provided_other_srh_information"].astype(str).str.strip().str.capitalize() == "Yes", 1, 0
    )

    # 11. SafeBehavior (Notebook Cell 29)
    df_ind["SafeBehavior"] = np.where(
        df_ind["counseling_on_safe_behaviour"].astype(str).str.strip().str.capitalize() == "Yes", 1, 0
    )

    # 12. STI and TB screening (Notebook Cell 29)
    df_ind["STI_Screened"] = np.where(
        df_ind["sti_screening"].astype(str).str.strip().str.capitalize() == "Yes", 1, 0
    )
    df_ind["TB_Screened"] = np.where(
        df_ind["tb_screened"].astype(str).str.strip().str.capitalize() == "Yes", 1, 0
    )

    # 13. Risk assessment (Notebook Cell 29)
    df_ind["risk_assesment_flag"] = np.where(
        df_ind["risk_assesment"].astype(str).str.strip().str.capitalize() == "Yes", 1, 0
    )

    # 14. Received_condom (Notebook Cell 28, 29)
    condoms_issued = pd.to_numeric(df_ind["number_of_condoms_issued"], errors="coerce").fillna(0)
    df_ind["Received_condom"] = np.where(condoms_issued > 0, 1, 0)
    df_ind["condoms_issued_qty"] = condoms_issued

    # 15. PLHIV_services (Notebook Cell 29)
    df_ind["PLHIV_services"] = np.where(
        (df_ind["Known_Positives"] == 1)
        & (df_ind["PeerEducation"] == 1)
        & (df_ind["SRHinfo"] == 1)
        & (df_ind["SafeBehavior"] == 1)
        & (df_ind["TB_Screened"] == 1)
        & (df_ind["STI_Screened"] == 1)
        & (df_ind["risk_assesment_flag"] == 1),
        1,
        0,
    )

    # 16. DefinedPackage (Notebook Cell 29)
    df_ind["DefinedPackage"] = np.where(
        (
            (df_ind["HTS"] == 1)
            & (df_ind["risk_assesment_flag"] == 1)
            & (df_ind["TB_Screened"] == 1)
            & (df_ind["STI_Screened"] == 1)
            & (df_ind["PeerEducation"] == 1)
            & (df_ind["SRHinfo"] == 1)
            & (df_ind["SafeBehavior"] == 1)
        )
        | (df_ind["PLHIV_services"] == 1),
        1,
        0,
    )

    return df_ind


def calculate_ayplhiv_indicators(df: pd.DataFrame) -> pd.DataFrame:
    """Computes viral suppression, ART, and multi-month tracking on AYPLHIV tracker."""
    df_plhiv = df.copy()

    # 1. Standardize viral load & suppression on baseline_viral_load (Cell 41)
    vl_col = None
    if "baseline_viral_load" in df_plhiv.columns:
        vl_col = "baseline_viral_load"
    elif "vl_copies_number_of_copies_at_12_months" in df_plhiv.columns:
        vl_col = "vl_copies_number_of_copies_at_12_months"

    if vl_col:
        std_vl = df_plhiv[vl_col].apply(standardize_viral_load)
        df_plhiv["standardized_viral_load"] = std_vl
        df_plhiv["Suppressed"] = std_vl.apply(is_suppressed)
    else:
        df_plhiv["Suppressed"] = 0

    # 2. ONART: look at all columns starting with 'defaulter_tracing_status' (Cell 42)
    defaulter_cols = df_plhiv.filter(regex=r"^defaulter_tracing_status")
    if not defaulter_cols.empty:
        df_plhiv["ONART"] = np.where(
            defaulter_cols.astype(str).map(lambda x: str(x).strip().lower() == "on art").any(axis=1),
            1,
            0,
        )
    else:
        df_plhiv["ONART"] = 1
    df_plhiv["ON_ART"] = df_plhiv["ONART"]

    # 3. Contacted: any monthly column starting with 'contacted' equals 'Yes' (Cell 42)
    contacted_cols = df_plhiv.filter(regex=r"^contacted")
    if not contacted_cols.empty:
        df_plhiv["Contacted"] = np.where(
            contacted_cols.astype(str).map(lambda x: str(x).strip().capitalize() == "Yes").any(axis=1),
            1,
            0,
        )
    else:
        df_plhiv["Contacted"] = 0

    # 4. Visited: any monthly column starting with 'visited' equals 'Yes' (Cell 42)
    visited_cols = df_plhiv.filter(regex=r"^visited")
    if not visited_cols.empty:
        df_plhiv["Visited"] = np.where(
            visited_cols.astype(str).map(lambda x: str(x).strip().capitalize() == "Yes").any(axis=1),
            1,
            0,
        )
    else:
        df_plhiv["Visited"] = 0

    return df_plhiv
