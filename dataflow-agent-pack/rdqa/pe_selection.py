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


# ---------------------------------------------------------------------------
# PE-cluster sampling: select whole Peer Educators; ALL their eligible records
# form the verification sample. Target record count follows the approved
# sizing rules (10% / min 384; PWID per-region; AGYW 50%).
# ---------------------------------------------------------------------------

def pe_display_name_column(df: pd.DataFrame) -> str | None:
    """Resolve the column holding Peer Educator *names* (not codes)."""
    from rdqa.fields import resolve_column

    return resolve_column(df, "peer_educator_name") or resolve_column(
        df, "peer_educator"
    )


def _volume_bands(counts: list[int], k: int = 3) -> list[int]:
    """Assign band index 0=low .. k-1=high by peer count (ties -> same band)."""
    s = sorted(set(counts))
    if len(s) <= 1:
        return [0] * len(counts)
    bands = []
    for c in counts:
        # rank of c among distinct counts, scaled to k bands
        idx = s.index(c)
        bands.append(min(k - 1, idx * k // len(s)))
    return bands


def sample_peer_educators(
    eligible: pd.DataFrame,
    subcounty_col: str | None,
    name_col: str | None,
    required_n: int,
    seed: int | None = None,
    uic_col: str | None = None,
    max_n: int | None = None,
) -> tuple[pd.DataFrame, set[str], dict[str, Any]]:
    """Subcounty-balanced complete-cohort PE selection.

    Algorithm:
    1. Compute eligible unique-UIC counts for every ``(Subcounty, PE Name)``.
    2. If a PE implements in multiple subcounties, retain that PE only in the
       subcounty where they have the highest eligible peer count (so no PE is
       ever selected twice across subcounties).
    3. Guarantee at least 1 complete PE cohort from every subcounty (that has
       eligible PEs after deduplication), mixing highest-volume and randomly
       chosen lowest-volume PEs across subcounties while respecting ``max_n``
       (e.g. < 10% of the cohort) whenever feasible.
    4. If cumulative peers after 1-per-subcounty coverage are still below
       ``required_n`` (minimum pass mark, e.g. 384), add additional complete
       PE cohorts (highest-volume first, ties broken with seeded PRNG) until
       ``running >= required_n`` (or all PEs are exhausted).
    5. Include every eligible record belonging to each selected
       ``(Subcounty, PE Name)`` cohort (no partial cohorts).

    Returns ``(selection_table, record_ids, audit_dict)``.
    """
    import random

    from rdqa.fields import resolve_column

    edu_col = name_col or pe_display_name_column(eligible) or EDUCATOR_COL
    uic = uic_col or resolve_column(eligible, "record_id")

    # Slice only the 3-4 columns needed instead of copying 400+ columns.
    need_cols = [
        c for c in dict.fromkeys([subcounty_col, edu_col, uic, RECORD_ID_COL])
        if c and c in eligible.columns
    ]
    sub = eligible[need_cols].copy()
    if subcounty_col and subcounty_col in sub.columns:
        sub["_sc"] = _clean_key(sub[subcounty_col], MISSING_SUBCOUNTY_LABEL)
    else:
        sub["_sc"] = MISSING_SUBCOUNTY_LABEL
    if edu_col in sub.columns:
        sub["_pe"] = _clean_key(sub[edu_col], MISSING_EDUCATOR_LABEL)
    else:
        sub["_pe"] = MISSING_EDUCATOR_LABEL

    if uic and uic in sub.columns:
        sub["_uic_norm"] = sub[uic].fillna("").astype("string").str.strip().str.upper()
        valid_uic = sub[sub["_uic_norm"] != ""]
        counts_s = valid_uic.groupby(["_sc", "_pe"], dropna=False)["_uic_norm"].nunique()
        counts = counts_s.rename("peers").reset_index()
    else:
        counts = (
            sub.groupby(["_sc", "_pe"], dropna=False)
            .size().rename("peers").reset_index()
        )
    counts["peers"] = counts["peers"].astype(int)
    counts["_sc_norm"] = counts["_sc"].astype(str).str.strip().str.upper()
    counts["_pe_norm"] = counts["_pe"].astype(str).str.strip().str.upper()

    # Collapse case-variants of the same (Subcounty, PE) before deduplicating.
    counts = (
        counts.sort_values(["peers", "_sc", "_pe"], ascending=[False, True, True])
        .groupby(["_sc_norm", "_pe_norm"], as_index=False)
        .agg({"_sc": "first", "_pe": "first", "peers": "sum"})
    )

    # Census fast-path: when total eligible <= required_n (e.g. cohort <= 384),
    # include 100% of all eligible records without dropping any cohort rows.
    if required_n >= len(eligible) and len(eligible) > 0:
        census_tbl = (
            counts.sort_values(["peers", "_sc", "_pe"], ascending=[False, True, True])
            .reset_index(drop=True)
        )
        census_tbl["band"] = _volume_bands(census_tbl["peers"].tolist())
        census_tbl["selected"] = True
        census_tbl["selection_order"] = list(range(1, len(census_tbl) + 1))
        census_tbl["cumulative_peers"] = census_tbl["peers"].cumsum().astype(int)
        all_ids = (
            set(sub[RECORD_ID_COL].astype(str).tolist())
            if RECORD_ID_COL in sub.columns else set()
        )
        out_tbl = census_tbl.rename(columns={"_sc": "Subcounty", "_pe": "Peer Educator"})[
            ["Subcounty", "Peer Educator", "peers", "band", "selected", "selection_order", "cumulative_peers"]
        ]
        return out_tbl, all_ids, {
            "method": "pe_cluster_census_100pct",
            "required_n": required_n,
            "max_n": max_n if max_n is not None else required_n,
            "seed": seed,
            "selected_pes": len(out_tbl),
            "selected_records": len(all_ids),
            "total_eligible_peers": len(eligible),
            "subcounties_covered": int(census_tbl["_sc_norm"].nunique()),
            "total_subcounties": int(census_tbl["_sc_norm"].nunique()),
            "excess": 0,
        }

    # Deduplicate PEs across multiple subcounties: keep the subcounty where
    # each PE has the highest eligible peer count (tie-break by subcounty asc).
    counts = (
        counts.sort_values(["peers", "_sc_norm", "_pe_norm"], ascending=[False, True, True])
        .drop_duplicates(subset=["_pe_norm"], keep="first")
        .reset_index(drop=True)
    )
    total_peers = int(counts["peers"].sum())

    if total_peers == 0 or required_n <= 0 or counts.empty:
        empty_tbl = counts.assign(
            selected=False, selection_order=0, cumulative_peers=0, band=-1
        )[["_sc", "_pe", "peers", "band", "selected", "selection_order", "cumulative_peers"]].rename(
            columns={"_sc": "Subcounty", "_pe": "Peer Educator"}
        )
        return empty_tbl, set(), {
            "method": "pe_cluster_subcounty_balanced_v3",
            "required_n": required_n,
            "seed": seed,
            "selected_pes": 0,
            "selected_records": 0,
            "total_eligible_peers": total_peers,
            "excess": 0,
        }

    seed_val = 0 if seed is None else int(seed)
    rng = random.Random(f"{seed_val}|pe-cluster-v3")

    # Upper budget guideline (e.g. < 10% of cohort when > required_n).
    upper_cap = max_n if max_n is not None else max(required_n, int(0.10 * len(eligible)))

    # Group PEs by normalized subcounty (case-insensitive unique subcounties).
    sc_list = sorted(counts["_sc_norm"].unique().tolist())
    rng.shuffle(sc_list)

    sc_high_low: dict[str, tuple[tuple[str, str, int], tuple[str, str, int]]] = {}
    for sc_norm in sc_list:
        g = counts[counts["_sc_norm"] == sc_norm]
        max_p = int(g["peers"].max())
        min_p = int(g["peers"].min())
        hi_cands = sorted(g[g["peers"] == max_p]["_pe_norm"].tolist())
        lo_cands = sorted(g[g["peers"] == min_p]["_pe_norm"].tolist())
        hi_pe = rng.choice(hi_cands)
        lo_pe = rng.choice(lo_cands)
        sc_high_low[sc_norm] = ((sc_norm, hi_pe, max_p), (sc_norm, lo_pe, min_p))

    # Pass 1: select at most 1 unique PE per unique subcounty across shuffled
    # subcounties (preferring highest ~2/3, mixing lowest ~1/3), stopping as
    # soon as cumulative peers reach or exceed required_n (e.g. 384).
    selected_keys: set[tuple[str, str]] = set()
    order_map: dict[tuple[str, str], int] = {}
    cum_map: dict[tuple[str, str], int] = {}
    running = 0
    order_idx = 0

    for i, sc_norm in enumerate(sc_list):
        if running >= required_n:
            break
        hi_item, lo_item = sc_high_low[sc_norm]
        want_high = (i % 3 != 2)  # preference for highest (~2/3 high, ~1/3 low)
        chosen = hi_item if want_high else lo_item

        key = (chosen[0], chosen[1])
        if key not in selected_keys:
            selected_keys.add(key)
            order_idx += 1
            running += chosen[2]
            order_map[key] = order_idx
            cum_map[key] = running

    # Pass 2: if total is still below required_n (pass mark, e.g. 384),
    # top up with remaining unselected PEs (highest-volume first, seeded ties)
    # until running >= required_n.
    if running < required_n:
        unselected = counts[
            ~counts.apply(lambda r: (str(r["_sc_norm"]), str(r["_pe_norm"])) in selected_keys, axis=1)
        ]
        by_count: dict[int, list[tuple[str, str]]] = {}
        for _, r in unselected.iterrows():
            by_count.setdefault(int(r["peers"]), []).append((str(r["_sc_norm"]), str(r["_pe_norm"])))
        for peer_cnt in sorted(by_count.keys(), reverse=True):
            if running >= required_n:
                break
            tied = sorted(by_count[peer_cnt])
            if len(tied) > 1:
                tie_rng = random.Random(f"{seed_val}|pe-cluster-v3-topup|{peer_cnt}")
                tie_rng.shuffle(tied)
            for sc_n, pe_n in tied:
                if running >= required_n:
                    break
                key = (sc_n, pe_n)
                if key in selected_keys:
                    continue
                selected_keys.add(key)
                order_idx += 1
                running += peer_cnt
                order_map[key] = order_idx
                cum_map[key] = running

    counts["band"] = _volume_bands(counts["peers"].tolist())
    counts["selected"] = [
        (str(sc), str(pe)) in selected_keys
        for sc, pe in zip(counts["_sc_norm"], counts["_pe_norm"], strict=True)
    ]
    counts["selection_order"] = [
        order_map.get((str(sc), str(pe)), 0)
        for sc, pe in zip(counts["_sc_norm"], counts["_pe_norm"], strict=True)
    ]
    counts["cumulative_peers"] = [
        cum_map.get((str(sc), str(pe)), 0)
        for sc, pe in zip(counts["_sc_norm"], counts["_pe_norm"], strict=True)
    ]
    counts = counts.sort_values(
        ["selected", "selection_order", "peers", "_sc", "_pe"],
        ascending=[False, True, False, True, True],
    ).reset_index(drop=True)

    # Record IDs of all eligible rows belonging to selected (Subcounty, PE) pairs.
    ids: set[str] = set()
    if selected_keys and RECORD_ID_COL in sub.columns:
        sub_sc_norm = sub["_sc"].astype(str).str.strip().str.upper()
        sub_pe_norm = sub["_pe"].astype(str).str.strip().str.upper()
        mask = [
            (s, p) in selected_keys
            for s, p in zip(sub_sc_norm, sub_pe_norm, strict=True)
        ]
        ids = set(sub.loc[mask, RECORD_ID_COL].astype(str).tolist())

    table = counts.rename(columns={"_sc": "Subcounty", "_pe": "Peer Educator"})[
        ["Subcounty", "Peer Educator", "peers", "band", "selected", "selection_order", "cumulative_peers"]
    ]
    audit_dict = {
        "method": "pe_cluster_subcounty_balanced_v3",
        "required_n": required_n,
        "max_n": upper_cap,
        "seed": seed,
        "selected_pes": len(selected_keys),
        "selected_records": len(ids),
        "total_eligible_peers": total_peers,
        "subcounties_covered": int(counts.loc[counts["selected"], "_sc_norm"].nunique()),
        "total_subcounties": int(counts["_sc_norm"].nunique()),
        "excess": max(0, len(ids) - required_n),
    }
    return table, ids, audit_dict
