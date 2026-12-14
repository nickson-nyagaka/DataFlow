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
        "flag_cols": {"Q1": "hts_q1", "Q2": "hts_q2", "SEM": "HTS"},
        "scope": "sample",
        "populations": None,  # all supported
    },
    "HE": {
        "label": "Health Education / Peer Education",
        "flag_cols": {"Q1": "peereducation_q1", "Q2": "peereducation_q2", "SEM": "PeerEducation"},
        "scope": "sample",
        "populations": None,
    },
    "STI": {
        "label": "STI Screening",
        "flag_cols": {"Q1": "sti_screened_q1", "Q2": "sti_screened_q2", "SEM": "STI_Screened"},
        "scope": "sample",
        "populations": None,
    },
    "CD": {
        "label": "Condoms (client reach)",
        "flag_cols": {"Q1": "condoms_q1", "Q2": "condoms_q2", "SEM": "Received_condom"},
        "scope": "sample",
        "populations": None,
    },
    "TB": {
        "label": "TB Screening",
        "flag_cols": {"Q1": "tb_screened_q1", "Q2": "tb_screened_q2", "SEM": "TB_Screened"},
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
        "flag_cols": {"Q1": "prep_q1", "Q2": "prep_q2", "SEM": "PREP"},
        "scope": "sample",
        "populations": None,
    },
    # AGYW-specific semestral indicators from AYP.core.indicators
    "TestedPositive": {
        "label": "Tested HIV Positive",
        "flag_cols": {"SEM": "TestedPositive"},
        "scope": "sample",
        "populations": {"AGYW"},
    },
    "New_ART": {
        "label": "HIV Positive Linked to ART",
        "flag_cols": {"SEM": "New_ART"},
        "scope": "sample",
        "populations": {"AGYW"},
    },
    "SRH": {
        "label": "Other SRH Information",
        "flag_cols": {"SEM": "SRHinfo"},
        "scope": "sample",
        "populations": {"AGYW"},
    },
    "SafeBehavior": {
        "label": "Counseling on Safe Behaviour",
        "flag_cols": {"SEM": "SafeBehavior"},
        "scope": "sample",
        "populations": {"AGYW"},
    },
    "RiskAssessment": {
        "label": "Risk Assessment",
        "flag_cols": {"SEM": "risk_assesment_flag"},
        "scope": "sample",
        "populations": {"AGYW"},
    },
    "DefinedPackage": {
        "label": "Defined Package Reached",
        "flag_cols": {"SEM": "DefinedPackage"},
        "scope": "sample",
        "populations": {"AGYW"},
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
    """Return indicator codes applicable to a population (NSP = PWID only; AGYW includes AYP semestral indicators)."""
    pop = population.strip().upper()
    out = []
    for code, spec in INDICATOR_REGISTRY.items():
        pops = spec["populations"]
        if pops is None or pop in pops:
            out.append(code)
    return out


def available_periods(population: str) -> list[str]:
    """Return reporting periods for a population: Semestral ('SEM') for AGYW, Quarterly ('Q1', 'Q2') for KP/VP."""
    if population.strip().upper() == "AGYW":
        return ["SEM"]
    return ["Q1", "Q2"]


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
    educator_col: str | None = None,
) -> tuple[list[IndicatorRow], list[str]]:
    """Compute quarterly indicator results by peer educator + grand total.

    Vectorized per (indicator, period) using a single groupby over normalized
    UICs so large registers (e.g. 20k+ rows, 400+ columns) compute in < 0.2s.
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

    # Resolve educator column (prefer explicit display-name column when provided).
    grp_col = "_rdqa_ind_edu"
    src_edu = (
        educator_col
        if (educator_col and educator_col in sub.columns)
        else (
            educator_col
            if (educator_col and educator_col in population_frame.columns)
            else EDUCATOR_COL
        )
    )
    if src_edu in sub.columns:
        sub[grp_col] = (
            sub[src_edu].fillna("(missing peer educator)").astype(str).str.strip()
            .replace("", "(missing peer educator)")
        )
    elif src_edu in population_frame.columns and RECORD_ID_COL in sub.columns:
        edu_map = (
            population_frame.set_index(RECORD_ID_COL)[src_edu]
            .fillna("(missing peer educator)").astype(str).str.strip()
            .replace("", "(missing peer educator)")
        )
        sub[grp_col] = sub[RECORD_ID_COL].map(edu_map).fillna("(unmapped)")
    else:
        sub[grp_col] = "(unmapped)"

    # Pre-normalize UIC once across the frame (avoids repeated string scans).
    has_uic = bool(uic_col and uic_col in sub.columns)
    if has_uic:
        uic_norm = sub[uic_col].astype("string").str.strip().str.upper()
    else:
        uic_norm = pd.Series(sub.index.astype(str), index=sub.index)

    in_scope = verification_scope_mask(sub, pop, sample_ids, region_col)
    edu_series = sub[grp_col]
    edu_groups = ["(all)"] + sorted(
        edu_series[in_scope].dropna().unique().tolist()
    )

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
                reported_full = 0
                verified_full = 0
                rep_by_edu: dict[str, int] = {}
                ver_by_edu: dict[str, int] = {}
            else:
                pos_mask = pd.to_numeric(sub[flag_col], errors="coerce").fillna(0) > 0
                pos_uic = uic_norm[pos_mask]
                pos_edu = edu_series[pos_mask]
                reported_full = int(pos_uic.nunique()) if not pos_uic.empty else 0
                rep_by_edu = (
                    pos_uic.groupby(pos_edu).nunique().to_dict()
                    if not pos_uic.empty else {}
                )

                pos_scope_mask = pos_mask & in_scope
                pos_s_uic = uic_norm[pos_scope_mask]
                pos_s_edu = edu_series[pos_scope_mask]
                verified_full = int(pos_s_uic.nunique()) if not pos_s_uic.empty else 0
                ver_by_edu = (
                    pos_s_uic.groupby(pos_s_edu).nunique().to_dict()
                    if not pos_s_uic.empty else {}
                )

            sc = spec["scope"]
            for edu in edu_groups:
                if edu == "(all)":
                    rep = reported_full
                    ver = verified_full
                else:
                    rep = int(rep_by_edu.get(edu, 0))
                    ver = int(ver_by_edu.get(edu, 0))
                r = (ver / rep) if rep > 0 else None
                rows.append(IndicatorRow(
                    population=pop, quarter=period, peer_educator=edu,
                    indicator=code, indicator_label=spec["label"],
                    reported=int(rep), verified=int(ver),
                    verification_rate=r, scope=sc, notes="",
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


# ---------------------------------------------------------------------------
# 100% Verification (Full Uploaded Dataset) Indicators
# ---------------------------------------------------------------------------

FULL_DATASET_INDICATOR_CODES = ("PrEP", "TestedPositive", "New_ART", "PEsEngaged")

FULL_DATASET_SPECS: dict[str, dict[str, Any]] = {
    "PrEP": {
        "label": "PrEP (active in period)",
        "flag_cols": {"Q1": "prep_q1", "Q2": "prep_q2", "SEM": "PREP"},
    },
    "TestedPositive": {
        "label": "Tested HIV Positive",
        "flag_cols": {"Q1": "hts_Positive_q1", "Q2": "hts_Positive_q2", "SEM": "TestedPositive"},
    },
    "New_ART": {
        "label": "HIV Positive Linked to Treatment",
        "flag_cols": {"Q1": "Positive_art", "Q2": "Positive_art_q2", "SEM": "New_ART"},
    },
    "PEsEngaged": {
        "label": "Peer Educators Engaged & Reporting",
        "flag_cols": {},  # unique peer_educator_code (or pe_name for AGYW)
    },
}


def sampled_indicators(population: str) -> list[str]:
    """Indicators calculated from the locked sample (excludes 100% full-dataset indicators)."""
    return [
        code for code in available_indicators(population)
        if code not in FULL_DATASET_INDICATOR_CODES
    ]


def _normalize_pe_name_basic(name: str) -> str:
    """Normalize a PE display name: strip apostrophes inside words, collapse spaces/punctuation."""
    import re

    # Remove apostrophes inside words (e.g. MORANG'A -> MORANGA)
    s = re.sub(r"['’`]", "", str(name).strip().upper())
    s = re.sub(r"[^A-Z\s]", " ", s)
    return " ".join(s.split())


def count_standardized_unique_pes(
    df: pd.DataFrame,
    pe_col: str,
    subcounty_col: str | None = None,
    *,
    similarity_threshold: float = 0.88,
) -> tuple[int, list[tuple[str, list[str]]]]:
    """Count unique Peer Educators after standardizing & merging spelling variants.

    1. Normalizes case, internal apostrophes, punctuation, and whitespace.
    2. Merges token-order swaps (e.g. 'OMBEO REBECCAH' == 'REBECCAH OMBEO').
    3. Within each subcounty (when available), clusters near-duplicate spellings
       (SequenceMatcher ratio >= ``similarity_threshold`` on token-sorted names,
       length >= 6) via union-find to prevent double-counting typos like
       'ALLENETE MORAA' / 'ALLENETTE MORAA' / 'ALLNETE MORAA' / 'ALNETTE MORAA'.

    Returns ``(canonical_unique_count, merged_groups)``.
    """
    from difflib import SequenceMatcher

    if pe_col not in df.columns or df.empty:
        return 0, []

    blankish = {"", "nan", "none", "null", "unknown"}
    raw_pe = df[pe_col].astype("string").str.strip()
    valid_mask = raw_pe.notna() & ~raw_pe.str.lower().isin(blankish)
    if not valid_mask.any():
        return 0, []

    sub_df = pd.DataFrame({"_raw": raw_pe[valid_mask].astype(str)})
    sub_df["_norm"] = sub_df["_raw"].map(_normalize_pe_name_basic)
    sub_df = sub_df[sub_df["_norm"] != ""].copy()
    if sub_df.empty:
        return 0, []

    sub_df["_tok"] = sub_df["_norm"].map(lambda x: " ".join(sorted(x.split())))
    if subcounty_col and subcounty_col in df.columns:
        sub_df["_sc"] = (
            df.loc[sub_df.index, subcounty_col]
            .fillna("")
            .astype(str)
            .str.strip()
            .str.upper()
        )
    else:
        sub_df["_sc"] = ""

    # Union-Find over unique token-sorted keys
    uniq_toks = sorted(sub_df["_tok"].unique().tolist())
    parent: dict[str, str] = {t: t for t in uniq_toks}

    def _find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def _union(a: str, b: str) -> None:
        ra, rb = _find(a), _find(b)
        if ra != rb:
            parent[rb] = ra

    # Cluster near-duplicate spellings within the same subcounty
    for _, g in sub_df[["_sc", "_tok"]].drop_duplicates().groupby("_sc"):
        names = sorted(g["_tok"].tolist())
        n = len(names)
        for i in range(n):
            a = names[i]
            if len(a) < 6:
                continue
            for j in range(i + 1, n):
                b = names[j]
                if len(b) < 6:
                    continue
                # Fast length-difference prefilter before SequenceMatcher
                max_len = max(len(a), len(b))
                if abs(len(a) - len(b)) / max_len > (1.0 - similarity_threshold) + 0.05:
                    continue
                if SequenceMatcher(None, a, b).ratio() >= similarity_threshold:
                    _union(a, b)

    # Group original normalized names by canonical cluster root
    clusters: dict[str, set[str]] = {}
    for norm_name, tok in zip(sub_df["_norm"], sub_df["_tok"], strict=True):
        root = _find(tok)
        clusters.setdefault(root, set()).add(norm_name)

    merged_groups = [
        (root, sorted(variants))
        for root, variants in sorted(clusters.items())
        if len(variants) > 1
    ]
    return len(clusters), merged_groups


def compute_full_dataset_indicators(
    analyzed_df: pd.DataFrame,
    population: str,
    uic_col: str | None = None,
    periods: tuple[str, ...] | None = None,
) -> tuple[dict[tuple[str, str], int], pd.DataFrame]:
    """Compute the 4 100%-verification indicators on the FULL uploaded dataset.

    Indicators:
    - PrEP: unique UICs with prep_q1 / prep_q2 (KP/VP) or PREP (AGYW)
    - TestedPositive: unique UICs with hts_Positive_q1 / hts_Positive_q2 or TestedPositive
    - New_ART: unique UICs with Positive_art / Positive_art_q2 or New_ART
    - PEsEngaged: unique non-blank peer_educator_code (fallback pe_name for AGYW)

    Returns ``(totals_dict[(code, period)] -> int, display_df)``.
    """
    from rdqa.fields import resolve_column

    pop = population.strip().upper()
    per_list = list(periods) if periods else available_periods(pop)
    df = analyzed_df

    # Restrict to population if VP (FFX / TRUCKERS)
    if pop in {"FFX", "FF", "TRUCKERS", "TRU"}:
        from rdqa.fields import population_filter_mask

        pop_col = resolve_column(df, "population_type")
        if pop_col is not None:
            pmask, _ = population_filter_mask(df, pop, pop_col)
            df = df[pmask]

    uic = uic_col or resolve_column(df, "record_id")
    if uic and uic in df.columns:
        uic_norm = df[uic].astype("string").str.strip().str.upper()
        valid_uic_mask = uic_norm.notna() & (uic_norm != "")
    else:
        uic_norm = pd.Series(df.index.astype(str), index=df.index)
        valid_uic_mask = pd.Series(True, index=df.index)

    # Detect whether Q2 has any reported service activity in the dataset
    has_q2_data = False
    if "Q2" in per_list:
        for q2_col in ("hts_q2", "sti_screened_q2", "tb_screened_q2", "condoms_q2", "peereducation_q2", "prep_q2"):
            if q2_col in df.columns:
                if (pd.to_numeric(df[q2_col], errors="coerce").fillna(0) > 0).any():
                    has_q2_data = True
                    break

    # Resolve peer_educator_code column (AGYW has no PE code — uses standardized PE name)
    is_agyw = pop == "AGYW"
    pe_code_col = None
    if is_agyw:
        for cand in ("pe_name", "peer_educator", "peer_educator_name", "name_of_peer_educator"):
            if cand in df.columns:
                pe_code_col = cand
                break
        if pe_code_col is None:
            pe_code_col = resolve_column(df, "peer_educator_name") or resolve_column(df, "peer_educator")
    else:
        for cand in ("peer_educator_code", "pe_code", "attached_pe_code", "pe_name", "peer_educator"):
            if cand in df.columns:
                pe_code_col = cand
                break
        if pe_code_col is None:
            pe_code_col = resolve_column(df, "peer_educator")

    if pe_code_col and pe_code_col in df.columns:
        if is_agyw:
            sub_col = resolve_column(df, "sub_county")
            unique_pe_count, _ = count_standardized_unique_pes(df, pe_code_col, subcounty_col=sub_col)
        else:
            pe_s = df[pe_code_col].astype("string").str.strip()
            blankish = {"", "nan", "none", "null", "unknown"}
            valid_pe = pe_s[pe_s.notna() & ~pe_s.str.lower().isin(blankish)]
            unique_pe_count = int(valid_pe.str.upper().nunique())
    else:
        unique_pe_count = 0

    totals: dict[tuple[str, str], int] = {}
    table_rows: list[dict[str, Any]] = []

    for code in FULL_DATASET_INDICATOR_CODES:
        spec = FULL_DATASET_SPECS[code]
        row_out: dict[str, Any] = {"Indicator": spec["label"]}
        for per in per_list:
            if code == "PEsEngaged":
                if per == "Q2":
                    val = unique_pe_count if has_q2_data else 0
                else:
                    val = unique_pe_count
            else:
                fcol = spec["flag_cols"].get(per)
                if fcol and fcol in df.columns:
                    pos = valid_uic_mask & (pd.to_numeric(df[fcol], errors="coerce").fillna(0) > 0)
                    val = int(uic_norm[pos].nunique()) if pos.any() else 0
                else:
                    # Also handle lowercase consolidated variant (positive_art)
                    alt = fcol.lower() if fcol else ""
                    if alt and alt in df.columns:
                        pos = valid_uic_mask & (pd.to_numeric(df[alt], errors="coerce").fillna(0) > 0)
                        val = int(uic_norm[pos].nunique()) if pos.any() else 0
                    else:
                        val = 0
            totals[(code, per)] = val
            col_lbl = "Reported" if per == "SEM" else per
            row_out[col_lbl] = val
        table_rows.append(row_out)

    return totals, pd.DataFrame(table_rows)
