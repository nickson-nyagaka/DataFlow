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
) -> tuple[pd.DataFrame, set[str], dict[str, Any]]:
    """Volume-balanced random PE selection per subcounty.

    Within each subcounty, PEs are shuffled within volume bands (low/mid/
    high) and dealt round-robin across bands — so high- and low-volume
    educators are both represented and the draw is not biased to big PEs.
    Subcounty quotas are proportional to subcounty peer totals; selection
    stops once the running total of selected peers reaches ``required_n``.

    Returns (selection_table, record_ids, audit_dict). The table has one
    row per subcounty x PE with peers, band, selected flag; a synthetic
    TOTAL row is appended by the caller for display.
    """
    edu_col = name_col or EDUCATOR_COL

    sub = eligible.copy()
    if subcounty_col and subcounty_col in sub.columns:
        sub["_sc"] = _clean_key(sub[subcounty_col], MISSING_SUBCOUNTY_LABEL)
    else:
        sub["_sc"] = MISSING_SUBCOUNTY_LABEL
    sub["_pe"] = _clean_key(sub[edu_col], MISSING_EDUCATOR_LABEL)

    counts = (
        sub.groupby(["_sc", "_pe"], dropna=False)
        .size().rename("peers").reset_index()
    )
    counts["peers"] = counts["peers"].astype(int)
    total_peers = int(counts["peers"].sum())
    if total_peers == 0 or required_n <= 0:
        return counts.assign(selected=False, band=-1)[
            ["_sc", "_pe", "peers", "band", "selected"]
        ].rename(columns={"_sc": "Subcounty", "_pe": "Peer Educator"}), set(), {
            "required_n": required_n, "selected_pes": 0, "selected_records": 0,
        }

    # Proportional subcounty quotas (largest remainder), at least 1 PE-worth
    # where the subcounty has PEs and quota > 0.
    sub_totals = counts.groupby("_sc")["peers"].sum()
    raw = {s: required_n * t / total_peers for s, t in sub_totals.items()}
    quotas = {s: max(1, int(v)) for s, v in raw.items()}
    # distribute leftover to largest fractional parts
    leftover = required_n - sum(quotas.values())
    fracs = sorted(raw, key=lambda s: raw[s] - int(raw[s]), reverse=True)
    i = 0
    while leftover > 0 and fracs:
        quotas[fracs[i % len(fracs)]] += 1
        leftover -= 1
        i += 1

    selected_keys: set[tuple[str, str]] = set()
    running = 0
    for sc in sorted(sub_totals.index):
        if running >= required_n:
            break
        g = counts[counts["_sc"] == sc].copy()
        g["band"] = _volume_bands(g["peers"].tolist())
        # shuffle within each band, then deal round-robin low->high
        band_queues = {}
        for b in sorted(g["band"].unique()):
            rows = g[g["band"] == b].sample(frac=1.0, random_state=seed)
            band_queues[b] = list(rows["_pe"])
        quota = min(quotas.get(sc, 1), len(g))
        picked = 0
        order = sorted(band_queues)  # low band first -> balances volume
        while picked < quota and any(band_queues.values()):
            for b in order:
                if band_queues[b] and picked < quota:
                    pe = band_queues[b].pop(0)
                    selected_keys.add((sc, pe))
                    picked += 1
                    running += int(
                        g.loc[g["_pe"] == pe, "peers"].iloc[0]
                    )
                    if running >= required_n:
                        break
            if running >= required_n:
                break

    # Band per PE within its subcounty (0=low .. 2=high).
    counts["band"] = counts.groupby("_sc")["peers"].transform(
        lambda s: pd.Series(_volume_bands(s.tolist()), index=s.index)
    )
    counts["selected"] = [
        (sc, pe) in selected_keys for sc, pe in zip(counts["_sc"], counts["_pe"], strict=True)
    ]

    # Record IDs of all eligible rows belonging to selected PEs — keyed on
    # the (subcounty, PE-name) pair using the name column directly.
    ids: set[str] = set()
    if selected_keys:
        mask = [
            (str(s), str(p)) in selected_keys
            for s, p in zip(sub["_sc"], sub["_pe"], strict=True)
        ]
        ids = set(sub.loc[mask, RECORD_ID_COL].astype(str).tolist())

    table = counts.rename(columns={"_sc": "Subcounty", "_pe": "Peer Educator"})[
        ["Subcounty", "Peer Educator", "peers", "band", "selected"]
    ]
    audit_dict = {
        "method": "pe_cluster_volume_balanced_v1",
        "required_n": required_n,
        "seed": seed,
        "selected_pes": len(selected_keys),
        "selected_records": len(ids),
        "total_eligible_peers": total_peers,
    }
    return table, ids, audit_dict
