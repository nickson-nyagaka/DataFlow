"""Peer-Educator-level sampling analysis for RDQA.

Sampling unit: the Peer Educator (PE), stratified within each subcounty.
For every subcounty the engine ranks PEs by eligible peer count and proposes
the highest- and lowest-volume educators; ties are disclosed, never silently
broken. The user inspects and adjusts the proposal before record-level
sampling proceeds.

This module is analysis/proposal only — it does not replace the approved
record-level sample-size rules in ``rdqa.sizing``/``rdqa.sampling``. Selected
PEs define *which educators' peer cohorts are in scope*; the record-level
sample within them still follows the existing methodology (or explicit
manual record selection).
"""

from __future__ import annotations

from typing import Any

import pandas as pd

from rdqa.fields import MISSING_EDUCATOR_LABEL
from rdqa.sampling import EDUCATOR_COL, RECORD_ID_COL

MISSING_SUBCOUNTY_LABEL = "(missing subcounty)"

PE_SUMMARY_COLUMNS = [
    "Subcounty", "Peer Educator", "Total peers",
    "Rank within subcounty", "Boundary", "Selection status",
]
SUBCOUNTY_SUMMARY_COLUMNS = [
    "Subcounty", "Total PEs", "Total peers",
    "Selected PEs", "Peers under selected PEs",
]


def _clean_key(series: pd.Series, missing_label: str) -> pd.Series:
    return series.fillna("").astype("string").str.strip().replace("", missing_label)


def pe_distribution(
    eligible: pd.DataFrame,
    subcounty_col: str | None,
    educator_col: str | None = None,
) -> pd.DataFrame:
    """PE-level peer distribution within each subcounty.

    Returns one row per (subcounty, PE) with peer counts, rank, boundary
    flag (HIGHEST / LOWEST / BOTH / "" / TIE note) and proposed status.
    Rows with missing PE or missing subcounty are grouped under explicit
    missing-labels — never silently merged into real groups.
    """
    edu_col = educator_col or EDUCATOR_COL
    if edu_col not in eligible.columns:
        raise ValueError("Educator column not present in eligible frame.")

    sub = eligible.copy()
    if subcounty_col and subcounty_col in sub.columns:
        sub["_rdqa_subcounty"] = _clean_key(sub[subcounty_col], MISSING_SUBCOUNTY_LABEL)
    else:
        sub["_rdqa_subcounty"] = MISSING_SUBCOUNTY_LABEL
    sub["_rdqa_pe"] = _clean_key(sub[edu_col], MISSING_EDUCATOR_LABEL)

    grp = (
        sub.groupby(["_rdqa_subcounty", "_rdqa_pe"], dropna=False)
        .size()
        .rename("peer_count")
        .reset_index()
    )
    grp["peer_count"] = grp["peer_count"].astype(int)

    # Rank within subcounty (1 = most peers). Ties share the min rank.
    grp["rank_in_subcounty"] = grp.groupby("_rdqa_subcounty")["peer_count"].rank(
        method="min", ascending=False
    ).astype(int)

    # Boundary detection per subcounty — include ALL tied PEs at the edge.
    maxc = grp.groupby("_rdqa_subcounty")["peer_count"].transform("max")
    minc = grp.groupby("_rdqa_subcounty")["peer_count"].transform("min")
    is_max = grp["peer_count"] == maxc
    is_min = grp["peer_count"] == minc
    n_max = is_max.groupby(grp["_rdqa_subcounty"]).transform("sum")
    n_min = is_min.groupby(grp["_rdqa_subcounty"]).transform("sum")

    def _label(hi: bool, lo: bool, tie: bool) -> str:
        if hi and lo:
            return "BOTH"
        if hi:
            return "HIGHEST" + (" (tie)" if tie else "")
        if lo:
            return "LOWEST" + (" (tie)" if tie else "")
        return ""

    grp["boundary"] = [
        _label(hi, lo, (nmax_t > 1) if hi else (nmin_t > 1))
        for hi, lo, nmax_t, nmin_t in zip(
            is_max, is_min, n_max, n_min, strict=True
        )
    ]

    # Proposed selection = every boundary PE (high+low, ties included).
    grp["proposed"] = grp["boundary"] != ""

    out = grp.rename(columns={
        "_rdqa_subcounty": "Subcounty",
        "_rdqa_pe": "Peer Educator",
        "peer_count": "Total peers",
        "rank_in_subcounty": "Rank within subcounty",
    })
    out["Selection status"] = out["proposed"].map(
        {True: "Proposed", False: "Available"}
    )
    out["Boundary"] = out["boundary"].replace("", "-")
    return out[PE_SUMMARY_COLUMNS].sort_values(
        ["Subcounty", "Total peers"], ascending=[True, False]
    ).reset_index(drop=True)


def subcounty_summary(
    pe_table: pd.DataFrame,
    selected_pe_keys: set[tuple[str, str]] | None = None,
) -> pd.DataFrame:
    """Subcounty-level rollup of the PE table."""
    t = pe_table.copy()
    if selected_pe_keys:
        t["_sel"] = [
            (str(r["Subcounty"]), str(r["Peer Educator"])) in selected_pe_keys
            for _, r in t.iterrows()
        ]
    else:
        t["_sel"] = t["Selection status"] == "Proposed"
    rows = []
    for sub, g in t.groupby("Subcounty", sort=True):
        sel = g[g["_sel"]]
        rows.append({
            "Subcounty": sub,
            "Total PEs": int(len(g)),
            "Total peers": int(g["Total peers"].sum()),
            "Selected PEs": int(len(sel)),
            "Peers under selected PEs": int(sel["Total peers"].sum()),
        })
    return pd.DataFrame(rows, columns=SUBCOUNTY_SUMMARY_COLUMNS)


def selected_pe_record_ids(
    eligible: pd.DataFrame,
    selected_pe_keys: set[tuple[str, str]],
    subcounty_col: str | None,
    educator_col: str | None = None,
) -> set[str]:
    """Record IDs belonging to the selected (subcounty, PE) pairs.

    PE identity is (subcounty, educator) so same-named educators in different
    subcounties are never conflated.
    """
    edu_col = educator_col or EDUCATOR_COL
    sub = eligible.copy()
    if subcounty_col and subcounty_col in sub.columns:
        sub["_rdqa_subcounty"] = _clean_key(sub[subcounty_col], MISSING_SUBCOUNTY_LABEL)
    else:
        sub["_rdqa_subcounty"] = MISSING_SUBCOUNTY_LABEL
    sub["_rdqa_pe"] = _clean_key(sub[edu_col], MISSING_EDUCATOR_LABEL)
    mask = [
        (str(s), str(p)) in selected_pe_keys
        for s, p in zip(sub["_rdqa_subcounty"], sub["_rdqa_pe"], strict=True)
    ]
    return set(sub.loc[mask, RECORD_ID_COL].astype(str).tolist())


def pe_keys_for_ids(
    eligible: pd.DataFrame,
    record_ids: set[str] | list[str],
    subcounty_col: str | None,
    educator_col: str | None = None,
) -> set[tuple[str, str]]:
    """Inverse mapping: which (subcounty, PE) pairs the selected IDs cover."""
    edu_col = educator_col or EDUCATOR_COL
    sub = eligible.copy()
    if subcounty_col and subcounty_col in sub.columns:
        sub["_rdqa_subcounty"] = _clean_key(sub[subcounty_col], MISSING_SUBCOUNTY_LABEL)
    else:
        sub["_rdqa_subcounty"] = MISSING_SUBCOUNTY_LABEL
    sub["_rdqa_pe"] = _clean_key(sub[edu_col], MISSING_EDUCATOR_LABEL)
    ids = set(map(str, record_ids))
    sel = sub[sub[RECORD_ID_COL].astype(str).isin(ids)]
    return set(zip(sel["_rdqa_subcounty"].astype(str), sel["_rdqa_pe"].astype(str), strict=True))


def proposed_pe_keys(pe_table: pd.DataFrame) -> set[tuple[str, str]]:
    """The engine's proposed selection (all boundary PEs incl. ties)."""
    t = pe_table[pe_table["Selection status"] == "Proposed"]
    return set(zip(t["Subcounty"].astype(str), t["Peer Educator"].astype(str), strict=True))


def pe_selection_audit(
    pe_table: pd.DataFrame,
    selected_pe_keys: set[tuple[str, str]],
) -> dict[str, Any]:
    """Transparent, reproducible record of the PE-level decision."""
    return {
        "method": "pe_subcounty_boundary_v1",
        "proposed_pe_count": int((pe_table["Selection status"] == "Proposed").sum()),
        "selected_pe_count": int(len(selected_pe_keys)),
        "added_by_user": sorted(
            f"{s}|{p}" for s, p in selected_pe_keys
            if (s, p) not in proposed_pe_keys(pe_table)
        ),
        "removed_by_user": sorted(
            f"{s}|{p}" for s, p in proposed_pe_keys(pe_table)
            if (s, p) not in selected_pe_keys
        ),
        "tie_disclosed": bool(
            pe_table["Boundary"].astype(str).str.contains("tie", case=False, na=False).any()
        ),
    }
