"""Tolerant column resolution for RDQA sampling fields.

The analyzed register canonicalizes core demographics but leaves template
columns such as Sub-County, Ward, Hotspot, Key/Vulnerable population Type and
Peer Educator (name) under their raw headers. This module resolves fields by
normalized-token matching across canonical and raw-header candidates.
"""

from __future__ import annotations

from typing import Any

import pandas as pd

from core.ingestion import normalize_token

# Candidate normalized tokens per logical field, in priority order.
FIELD_CANDIDATES: dict[str, tuple[str, ...]] = {
    "record_id": (
        "kp_vp_unique_identifier_code",
        "uic",
        "program_uic",
        "client_uic",
        "unique_identifier_code",
        "unique_identifier",
        "ayp_uic",
        "agyw_uic",
        "client_id",
        "unique_id",
        "unique_code",
        "client_code",
        "ayp_id",
        "agyw_id",
        "name_of_peer_ayp",
        "name_of_client",
        "peer_name",
        "client_name",
        "ccc_number",
    ),
    "peer_educator": (
        "peer_educator_code",
        "pe_code",
        "peer_educator",
        "attached_pe_code",
        "pe_name",
        "name_of_peer_educator",
    ),
    "peer_educator_name": (
        "peer_educator_name",
        "peer_educator",
        "pe_name",
        "name_of_peer_educator",
    ),
    "region": ("region", "region_name", "province", "zone"),
    "county": ("county",),
    "sr_name": ("sr_name", "sub_recipient", "implementing_partner"),
    "population_type": (
        "key_vulnerable_population_type",
        "population_type",
        "typology",
    ),
    "sub_county": ("sub_county", "sub_county_name"),
    "ward": ("ward", "ward_name"),
    "hotspot": ("hotspot_name", "hotspot"),
}

# Indicator/output columns produced by analytics engines — excluded from the
# demographic filter set used by manual sampling review.
INDICATOR_OUTPUT_PREFIXES = (
    "hts_",
    "prep_",
    "sti_",
    "tb_",
    "condoms_",
    "nsp_",
    "peereducation_",
    "rrc_",
    "he_rrc_",
    "definedpackage_",
    "total_condoms_",
    "total_nsp_",
    "plhiv",
    "onart_",
    "positive_art",
)

MISSING_EDUCATOR_LABEL = "(missing peer educator)"


def _norm_col(name: Any) -> str:
    return normalize_token(name)


def resolve_column(df: pd.DataFrame, field: str) -> str | None:
    """Return the actual column name for a logical field, or None."""
    candidates = FIELD_CANDIDATES.get(field, ())
    norm_map = {_norm_col(c): c for c in df.columns}
    for cand in candidates:
        hit = norm_map.get(_norm_col(cand))
        if hit is not None:
            return hit
    return None


def resolve_columns(df: pd.DataFrame, fields: list[str]) -> dict[str, str | None]:
    return {f: resolve_column(df, f) for f in fields}


def demographic_columns(df: pd.DataFrame, limit: int = 18) -> list[str]:
    """Return the leading demographic/filter columns for manual review.

    Encounter indicator columns carry a trailing ``_<n>`` visit suffix and
    analytics outputs are known indicator names; everything else up to the
    first indicator column is treated as demographic. Never assumes a fixed
    position — derives the boundary from the actual frame.
    """
    import re

    cols: list[str] = []
    for c in df.columns:
        if c.startswith("_"):
            continue
        if re.search(r"_\d+$", str(c)):
            break
        low = str(c).lower()
        if any(low.startswith(p) for p in INDICATOR_OUTPUT_PREFIXES):
            break
        if low in {"total", "grand total"}:
            break
        cols.append(c)
        if len(cols) >= limit:
            break
    return cols


def educator_key_series(df: pd.DataFrame, educator_col: str | None) -> pd.Series:
    """Return a normalized educator key per row; missing -> MISSING_EDUCATOR_LABEL."""
    if educator_col is None or educator_col not in df.columns:
        return pd.Series(MISSING_EDUCATOR_LABEL, index=df.index, dtype="object")
    s = df[educator_col].astype("string").str.strip()
    blankish = ["", "nan", "none", "unknown"]
    s = s.mask(s.isna() | s.str.lower().isin(blankish), MISSING_EDUCATOR_LABEL)
    return s.fillna(MISSING_EDUCATOR_LABEL).astype(str)


def population_filter_mask(
    df: pd.DataFrame,
    rdqa_population: str,
    pop_type_col: str | None,
) -> tuple[pd.Series, dict[str, Any]]:
    """Return boolean mask selecting records for the requested RDQA population.

    For FFX / Truckers the Key/Vulnerable population Type column is required.
    For KP typologies the dataset population is assumed homogeneous (individual
    mode) unless a pop-type column exists, in which case it is honoured.
    """
    info: dict[str, Any] = {"method": "dataset_population", "unmatched": 0}
    target = rdqa_population.strip().upper()

    if target in {"FFX", "FF", "FFX/TRU"} or target == "TRUCKERS" or target == "TRU":
        if pop_type_col is None:
            raise ValueError(
                f"Population '{rdqa_population}' requires a population-type column "
                "(e.g. 'Key/Vulnerable population Type') which was not found."
            )
        vals = df[pop_type_col].astype("string").str.strip().str.upper()
        if target in {"FFX", "FF"}:
            mask = vals.str.contains("FF", na=False) & ~vals.str.contains("TRU", na=False)
        else:
            mask = vals.str.contains("TRU", na=False) | vals.str.contains("TRUCK", na=False)
        info["method"] = "population_type_column"
        info["pop_type_column"] = pop_type_col
        return mask.fillna(False), info

    # KP typology or generic: if a pop-type column exists, match tokens;
    # otherwise treat the whole dataset as the requested population.
    if pop_type_col is not None:
        vals = df[pop_type_col].astype("string").str.strip().str.upper()
        mask = vals == target
        matched = int(mask.sum())
        info["method"] = "population_type_column"
        info["pop_type_column"] = pop_type_col
        info["unmatched"] = int(len(df) - matched)
        return mask.fillna(False), info

    info["unmatched"] = 0
    return pd.Series(True, index=df.index), info
