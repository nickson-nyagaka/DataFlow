"""Demographic analytics: Age grouping and Sex disaggregations for DATAFLOW."""

from __future__ import annotations

import numpy as np
import pandas as pd

from core.compat import CompatSwitches
from core.population_rules import (
    get_typology_age_sex_labels,
)


def assign_age_groups(
    df: pd.DataFrame,
    age_col: str = "age",
    compat: CompatSwitches | None = None,
) -> pd.Series:
    """Assigns standard 4-tier age bands to a cleaned Register DataFrame.

    Bands:
    - 15-19
    - 20-24
    - 25+
    - Below 15
    - Unknown (modern D-021) vs Below 15 (legacy defect in notebook cell 57)
    """
    if compat is None:
        compat = CompatSwitches()

    if age_col not in df.columns:
        default_missing = "Below 15" if compat.legacy_missing_age_below_15 else "Unknown"
        return pd.Series(default_missing, index=df.index)

    ages = pd.to_numeric(df[age_col], errors="coerce")
    missing_label = "Below 15" if compat.legacy_missing_age_below_15 else "Unknown"
    result = np.select(
        [
            ages.isna(),
            (ages >= 15) & (ages <= 19),
            (ages >= 20) & (ages <= 24),
            ages >= 25,
        ],
        [missing_label, "15-19", "20-24", "25+"],
        default="Below 15",
    )
    return pd.Series(result, index=df.index)


def compute_age_group_counts(
    df: pd.DataFrame,
    group_cols: list[str] | None = None,
    compat: CompatSwitches | None = None,
) -> pd.DataFrame:
    """Computes pivoted age group counts by county, sr_name, and region (notebook cell 66)."""
    if group_cols is None:
        group_cols = ["county", "sr_name", "region"]

    res = df.copy()
    if "age_group" not in res.columns:
        res["age_group"] = assign_age_groups(res, compat=compat)

    valid_group_cols = [c for c in group_cols if c in res.columns]

    counts = (
        res.groupby(valid_group_cols + ["age_group"])
        .size()
        .reset_index(name="total")
        .pivot_table(
            index=valid_group_cols,
            columns="age_group",
            values="total",
            fill_value=0,
        )
        .reset_index()
    )

    return counts


def compute_kpi_demographic_summary(
    df: pd.DataFrame,
    population: str = "TG",
    period_mode: str = "Q1",
    compat: CompatSwitches | None = None,
) -> pd.DataFrame:
    """Computes the typology-aware KPI Indicators by Age and Sex table.

    Indicators:
    - DEFINED PACKAGE (definedpackage_q1, definedpackage_q2, or definedpackage_sem)
    - HTS (hts_q1, hts_q2, hts_sem_any / hts_sem)
    - PREP (prep_q1, prep_q2, or prep_sem)

    Disaggregated across typology-specific age x sex combinations:
    - FSW: 15-19_F, 20-24_F, 25+_F, and Total (15 columns total)
    - MSM: 15-19_M, 20-24_M, 25+_M, and Total (15 columns total)
    - PWID / TG / VP: 15-19_M, 15-19_F, 20-24_M, 20-24_F, 25+_M, 25+_F, and Total (24 columns total)
    Grouped by sr_name, region, county (uppercase).
    """
    if compat is None:
        compat = CompatSwitches()

    # Determine indicators based on period_mode
    mode_upper = period_mode.upper()
    if mode_upper in ["Q1", "Q2"]:
        p_sfx = f"_{mode_upper.lower()}"
        def_pkg_col = f"definedpackage{p_sfx}"
        hts_col = f"hts{p_sfx}"
        prep_col = f"prep{p_sfx}"
    else:
        def_pkg_col = "definedpackage_sem"
        hts_col = "hts_sem_any" if "hts_sem_any" in df.columns else "hts_sem"
        prep_col = "prep_sem"

    indicator_map = {
        def_pkg_col: "DEFINED PACKAGE",
        hts_col: "HTS",
        prep_col: "PREP",
    }

    sex_col = "sex_m_f_" if "sex_m_f_" in df.columns else "sex"
    group_cols = ["sr_name", "region", "county"]

    # Slice only the ~8 needed columns instead of copying all 340+ register columns
    needed_cols = [
        c
        for c in ("age", sex_col, *group_cols, def_pkg_col, hts_col, prep_col)
        if c in df.columns
    ]
    kvp = pd.DataFrame(index=df.index)
    for c in needed_cols:
        kvp[c] = df[c]

    # Vectorized age group classification
    ages = pd.to_numeric(kvp["age"], errors="coerce") if "age" in kvp.columns else pd.Series(np.nan, index=df.index)
    kvp["age_group"] = np.select(
        [
            ages.isna(),
            (ages >= 15) & (ages <= 19),
            (ages >= 20) & (ages <= 24),
            ages >= 25,
        ],
        ["Unknown", "15-19", "20-24", "25+"],
        default="Below 15",
    )

    # Standardize sex values per cell 84
    if sex_col in kvp.columns:
        sex_clean = (
            kvp[sex_col]
            .astype(str)
            .str.strip()
            .str.upper()
            .replace({"MALE": "M", "FEMALE": "F"})
        )
        if population.strip().upper() == "TG" and compat and compat.legacy_impute_missing_sex_f:
            sex_clean = sex_clean.fillna("F")
    else:
        sex_clean = pd.Series(
            "F" if (population.strip().upper() == "TG" and compat and compat.legacy_impute_missing_sex_f) else "Unknown",
            index=kvp.index,
        )

    kvp["age_sex_group"] = kvp["age_group"].astype(str) + "_" + sex_clean.astype(str)

    for col in group_cols:
        if col in kvp.columns:
            kvp[col] = kvp[col].astype(str).str.strip().str.upper()
        else:
            kvp[col] = "(MISSING)"

    for ind_col in indicator_map:
        if ind_col not in kvp.columns:
            kvp[ind_col] = 0

    # Resolve typology-specific age x sex column ordering
    age_sex_order = get_typology_age_sex_labels(population)

    # Single groupby across all 3 indicator columns, then unstack by age_sex_group
    ind_cols = list(indicator_map.keys())
    grouped = (
        kvp.groupby([*group_cols, "age_sex_group"], sort=True, observed=True)[ind_cols]
        .sum()
        .unstack(fill_value=0)
    )

    block_tables = []
    for ind_col, block_name in indicator_map.items():
        if ind_col in grouped.columns.get_level_values(0):
            block = grouped[ind_col].reindex(columns=age_sex_order, fill_value=0)
        else:
            block = pd.DataFrame(0, index=grouped.index, columns=age_sex_order)
        block.columns = [f"{block_name}_{ag}" for ag in block.columns]
        block[f"{block_name}_Total"] = block.sum(axis=1)
        block_tables.append(block)

    kpi_summary = pd.concat(block_tables, axis=1).reset_index()
    return kpi_summary
