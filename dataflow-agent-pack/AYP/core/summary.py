"""Summary builders for AYP flat county/SR matrix and AGYW pivoted matrix.

Directly reproduces logic from DataManageAYP.ipynb and client-approved specifications:
- Flat summary: Includes demographic age columns (15-19, 20-24, 25+, and Below 15 only if present).
  Includes New_ART, Current_On_ART, TestedPositive, TestedNegative, TotalPositive.
- AGYW KPI Pivot: Strictly 2 official AGYW age cohorts (15-19_F and 20-24_F) for Defined Package, HTS, and PREP.
Zero KP dependencies.
"""

from __future__ import annotations

import pandas as pd


def build_ayp_flat_summary(
    df_int: pd.DataFrame,
    df_plhiv: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """Builds the master flat summary dataframe grouped by County, SR Name, and Region.

    Demographic age columns are placed between TotalPE and HTS.
    'Below 15' is included only if records exist in that bracket.
    If df_plhiv is provided, includes the 5 PLHIV care cascade columns.
    If df_plhiv is None (optional), excludes the 5 PLHIV columns.
    """
    # 1. Base aggregations from Integrated Tracker
    grp = df_int.groupby(["county", "sr_name", "region"], as_index=False)
    summary_int = grp.agg(
        TotalCohort=("region", "size"),
        TotalPE=("pe_name", "nunique"),
        HTS=("HTS", "sum"),
        PREP=("PREP", "sum"),
        DefinedPackage=("DefinedPackage", "sum"),
        New_ART=("New_ART", "sum"),
        Current_On_ART=("Current_On_ART", "sum"),
        TestedPositive=("TestedPositive", "sum"),
        TestedNegative=("TestedNegative", "sum"),
        TotalPositive=("TotalPositive", "sum"),
        STI_Screened=("STI_Screened", "sum"),
        TB_Screened=("TB_Screened", "sum"),
        SRHinfo=("SRHinfo", "sum"),
        SafeBehavior=("SafeBehavior", "sum"),
        PeerEducation=("PeerEducation", "sum"),
        Received_condom=("Received_condom", "sum"),
    )

    # 2. Demographic age counts per (county, sr_name, region)
    has_below_15 = (df_int["age_group"] == "Below 15").any()
    age_cols: list[str] = []
    if has_below_15:
        age_cols.append("Below 15")
    age_cols.extend(["15-19", "20-24", "25+"])

    age_grp = (
        df_int.groupby(["county", "sr_name", "region", "age_group"])
        .size()
        .unstack(fill_value=0)
        .reset_index()
    )
    for col in age_cols:
        if col not in age_grp.columns:
            age_grp[col] = 0

    # Merge base indicators with demographic age breakdown
    summary_combined = pd.merge(
        summary_int,
        age_grp[["county", "sr_name", "region"] + age_cols],
        on=["county", "sr_name", "region"],
        how="left",
    )

    # 3. Merge AYPLHIV if available
    plhiv_cols: list[str] = []
    if df_plhiv is not None and not df_plhiv.empty:
        grp_plhiv = df_plhiv.groupby(["county", "sr_name", "region"], as_index=False)
        summary_plhiv = grp_plhiv.agg(
            Total_PLHIV=("ccc_number", "nunique"),
            ONART=("ONART", "sum"),
            Suppressed=("Suppressed", "sum"),
            Contacted=("Contacted", "sum"),
            Visited=("Visited", "sum"),
        )
        summary_combined = pd.merge(
            summary_combined, summary_plhiv, on=["county", "sr_name", "region"], how="left"
        ).fillna(0)
        plhiv_cols = ["Total_PLHIV", "ONART", "Suppressed", "Contacted", "Visited"]

    summary_combined = summary_combined.rename(
        columns={"county": "County", "sr_name": "SR Name", "region": "Region"}
    )

    # Order columns strictly per user specification
    ordered_cols = [
        "County", "SR Name", "Region", "TotalCohort", "TotalPE",
    ] + age_cols + [
        "HTS", "PREP", "DefinedPackage",
        "New_ART", "Current_On_ART", "TestedPositive", "TestedNegative", "TotalPositive",
        "STI_Screened", "TB_Screened", "SRHinfo", "SafeBehavior", "PeerEducation", "Received_condom",
    ] + plhiv_cols

    return summary_combined[ordered_cols]


def build_agyw_pivot_summary(df_int: pd.DataFrame) -> pd.DataFrame:
    """Builds the 3-indicator AGYW demographic pivot table (Defined Package, HTS, PREP).

    Restricted to Female cohort ('F') and strictly 2 age cohorts (15-19_F and 20-24_F).
    """
    df_females = df_int[df_int["sex_standard"] == "F"].copy()

    # Strictly 2 official AGYW age cohorts per client specification
    df_females = df_females[df_females["age_group"].isin(["15-19", "20-24"])].copy()
    df_females["age_sex_group"] = df_females["age_group"] + "_F"

    group_cols = ["region", "sr_name", "county"]
    indicators = [
        ("DefinedPackage", "DefinedPackage"),
        ("HTS", "HTS"),
        ("PREP", "PREP"),
    ]
    age_sex_order = ["15-19_F", "20-24_F"]

    blocks = []
    for ind_col, prefix in indicators:
        pvt = df_females.pivot_table(
            index=group_cols,
            columns="age_sex_group",
            values=ind_col,
            aggfunc="sum",
            fill_value=0,
        )
        pvt = pvt.reindex(columns=age_sex_order, fill_value=0)
        pvt.columns = [f"{prefix}_{c}" for c in pvt.columns]
        pvt[f"{prefix}_Total"] = pvt.sum(axis=1)
        blocks.append(pvt)

    pvt_combined = pd.concat(blocks, axis=1).reset_index()
    pvt_combined = pvt_combined.rename(
        columns={"region": "Region", "sr_name": "SR Name", "county": "County"}
    )

    ordered_cols = ["Region", "SR Name", "County"]
    for _, prefix in indicators:
        for asg in age_sex_order:
            ordered_cols.append(f"{prefix}_{asg}")
        ordered_cols.append(f"{prefix}_Total")

    return pvt_combined[ordered_cols]
