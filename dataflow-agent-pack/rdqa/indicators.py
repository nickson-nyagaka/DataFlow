"""RDQA quarterly indicator calculation — adapters over existing engines.

Reuses the flag columns already produced by ``analytics.engine.run_analytics``
on ``PipelineResult.cleaned_register``. No indicator formulas are duplicated:
each RDQA indicator maps to existing per-client flag columns.

Verification scope (approved distinction):
- Sample-based indicators verify the locked master sample.
- Census (100%) indicators verify the full eligible frame.
- PWID records outside LER/COR are census for ALL indicators (region rule).

Verified counts use unique-client (nunique UIC) grain.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pandas as pd

from rdqa.sampling import EDUCATOR_COL, RECORD_ID_COL
from rdqa.sizing import PWID_SAMPLE_REGIONS, normalize_region

# RDQA indicator registry. flag_col maps quarter -> analyzed-frame column.
# scope: "sample" = verify within locked sample; "census" = verify full frame.
INDICATOR_REGISTRY: dict[str, dict[str, Any]] = {
    "HTS": {
        "label": "HIV Testing Services (clients tested)",
        "flag_cols": {"Q1": "hts_q1", "Q2": "hts_q2"},
        "scope": "sample",
        "populations": None,  # all supported
    },
    "HE": {
        "label": "Health Education / Peer Education",
        "flag_cols": {"Q1": "peereducation_q1", "Q2": "peereducation_q2"},
        "scope": "sample",
        "populations": None,
    },
    "STI": {
        "label": "STI Screening",
        "flag_cols": {"Q1": "sti_screened_q1", "Q2": "sti_screened_q2"},
        "scope": "sample",
        "populations": None,
    },
    "CD": {
        "label": "Condoms (client reach)",
        "flag_cols": {"Q1": "condoms_q1", "Q2": "condoms_q2"},
        "scope": "sample",
        "populations": None,
    },
    "TB": {
        "label": "TB Screening",
        "flag_cols": {"Q1": "tb_screened_q1", "Q2": "tb_screened_q2"},
        "scope": "sample",
        "populations": None,
    },
    "NSP": {
        "label": "NSP Kits (client reach)",
        "flag_cols": {"Q1": "nsp_q1", "Q2": "nsp_q2"},
        "scope": "sample",
        "populations": {"PWID"},
    },
    "PrEP": {
        "label": "PrEP (active in period)",
        "flag_cols": {"Q1": "prep_q1", "Q2": "prep_q2"},
        "scope": "sample",
        "populations": None,
    },
}

GRAND_TOTAL_LABEL = "GRAND TOTAL"


@dataclass
class IndicatorRow:
    population: str
    quarter: str
    peer_educator: str
    indicator: str
    indicator_label: str
    reported: int
    verified: int
    verification_rate: float | None
    scope: str
    notes: str = ""


def available_indicators(population: str) -> list[str]:
    """Return indicator codes applicable to a population (NSP = PWID only)."""
    pop = population.strip().upper()
    out = []
    for code, spec in INDICATOR_REGISTRY.items():
        pops = spec["populations"]
        if pops is None or pop in pops:
            out.append(code)
    return out


def _census_mask(df: pd.DataFrame, population: str, region_col: str | None) -> pd.Series:
    """Records verified by census rather than sample (PWID non-LER/COR)."""
    if population.strip().upper() != "PWID" or region_col is None or region_col not in df.columns:
        return pd.Series(False, index=df.index)
    regs = df[region_col].map(normalize_region)
    return ~regs.isin(PWID_SAMPLE_REGIONS)


def verification_scope_mask(
    df: pd.DataFrame,
    population: str,
    sample_ids: set[str],
    region_col: str | None,
) -> pd.Series:
    """Boolean mask: records inside the verification population.

    Census-scope records (PWID outside LER/COR) are always in scope;
    all other records must be in the locked sample AND the indicator's
    declared scope must include them. For sample-scope indicators the
    verification population is the eligible portion of the locked sample.
    """
    if RECORD_ID_COL in df.columns:
        in_sample = df[RECORD_ID_COL].isin(sample_ids)
    else:
        in_sample = pd.Series(False, index=df.index)
    census = _census_mask(df, population, region_col)
    return in_sample | census


def _nunique_uic_flag(df: pd.DataFrame, flag_col: str, uic_col: str | None) -> int:
    if flag_col not in df.columns or df.empty:
        return 0
    pos = df[df[flag_col].fillna(0).astype(float) > 0]
    if pos.empty:
        return 0
    if uic_col and uic_col in pos.columns:
        return int(pos[uic_col].astype("string").str.strip().str.upper().nunique())
    return int(len(pos))


def compute_indicator_results(
    analyzed_df: pd.DataFrame,
    population_frame: pd.DataFrame,
    sample_ids: set[str],
    population: str,
    uic_col: str | None,
    region_col: str | None,
    indicators: list[str] | None = None,
    periods: tuple[str, ...] = ("Q1", "Q2"),
) -> tuple[list[IndicatorRow], list[str]]:
    """Compute quarterly indicator results by peer educator + grand total.

    Parameters
    ----------
    analyzed_df:
        Full analyzed register (contains indicator flag columns). Population
        filtering is applied internally via ``population_frame``'s record IDs.
    population_frame:
        The eligible frame rows (post population mask + exclusions) carrying
        ``_rdqa_record_id`` and ``_rdqa_educator``.
    sample_ids:
        Locked sample record IDs.
    """
    pop = population.strip().upper()
    warnings: list[str] = []
    if RECORD_ID_COL in population_frame.columns:
        frame_ids = set(population_frame[RECORD_ID_COL].tolist())
    else:
        frame_ids = set()
    # Restrict analyzed frame to population-eligible records via record IDs.
    if RECORD_ID_COL in analyzed_df.columns:
        sub = analyzed_df[analyzed_df[RECORD_ID_COL].isin(frame_ids)].copy()
    else:
        sub = analyzed_df.copy()
        warnings.append("Record IDs unavailable; indicator frame falls back to full dataset.")

    # Attach educator + census info from population_frame.
    if EDUCATOR_COL in population_frame.columns:
        edu_map = population_frame.set_index(RECORD_ID_COL)[EDUCATOR_COL]
    else:
        edu_map = pd.Series(dtype=object)
    if EDUCATOR_COL not in sub.columns:
        if RECORD_ID_COL in sub.columns:
            sub[EDUCATOR_COL] = sub[RECORD_ID_COL].map(edu_map).fillna("(unmapped)")
        else:
            sub[EDUCATOR_COL] = "(unmapped)"

    in_scope = verification_scope_mask(sub, pop, sample_ids, region_col)
    sub_scope = sub[in_scope]

    codes = indicators or available_indicators(pop)
    rows: list[IndicatorRow] = []

    for code in codes:
        spec = INDICATOR_REGISTRY.get(code)
        if spec is None:
            warnings.append(f"Unknown indicator '{code}' skipped.")
            continue
        pops = spec["populations"]
        if pops is not None and pop not in pops:
            warnings.append(f"{code} not applicable to {pop}; skipped.")
            continue
        for period in periods:
            flag_col = spec["flag_cols"].get(period)
            if flag_col is None:
                warnings.append(f"No {period} mapping for {code}; skipped.")
                continue
            if flag_col not in sub.columns:
                warnings.append(
                    f"Indicator column '{flag_col}' missing from analyzed frame; "
                    f"{code} {period} reported as 0 with note."
                )
            # Reported = unique clients flagged in full population frame.
            reported_full = _nunique_uic_flag(sub, flag_col, uic_col)
            # Verified = unique clients flagged inside verification scope.
            verified = _nunique_uic_flag(sub_scope, flag_col, uic_col)

            # Per-educator breakdown.
            edu_groups = ["(all)"] + sorted(
                g for g in sub_scope[EDUCATOR_COL].dropna().unique().tolist()
            )
            for edu in edu_groups:
                if edu == "(all)":
                    rep = reported_full
                    ver = verified
                    sc = spec["scope"]
                    note = ""
                else:
                    mask_e = sub[EDUCATOR_COL] == edu
                    rep = _nunique_uic_flag(sub[mask_e], flag_col, uic_col)
                    scoped = sub_scope[sub_scope[EDUCATOR_COL] == edu]
                    ver = _nunique_uic_flag(scoped, flag_col, uic_col)
                    sc = spec["scope"]
                    note = ""
                r = (ver / rep) if rep > 0 else None
                rows.append(IndicatorRow(
                    population=pop, quarter=period, peer_educator=edu,
                    indicator=code, indicator_label=spec["label"],
                    reported=int(rep), verified=int(ver),
                    verification_rate=r, scope=sc, notes=note,
                ))
    return rows, warnings


def results_to_frame(rows: list[IndicatorRow]) -> pd.DataFrame:
    """Convert IndicatorRow list to a display/export DataFrame."""
    data = [
        {
            "Population": r.population,
            "Quarter": r.quarter,
            "Peer Educator": r.peer_educator,
            "Indicator": r.indicator,
            "Indicator Label": r.indicator_label,
            "Reported": r.reported,
            "Verified": r.verified,
            "Verification Rate": r.verification_rate,
            "Scope": r.scope,
            "Notes": r.notes,
        }
        for r in rows
    ]
    columns = [
        "Population", "Quarter", "Peer Educator", "Indicator",
        "Indicator Label", "Reported", "Verified", "Verification Rate",
        "Scope", "Notes",
    ]
    if not data:
        return pd.DataFrame(columns=columns)
    return pd.DataFrame(data, columns=columns)
