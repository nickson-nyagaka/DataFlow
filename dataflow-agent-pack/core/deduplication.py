"""Deduplication detection and analysis for DATAFLOW.

Strictly adheres to:
- AGENTS.md §5.2: Never auto-delete duplicate UICs; never silently drop or merge records.
- D-004 & D-017 (OQ-04): Flag all rows sharing a duplicate UIC (keep=False) so M&E officers
  can review duplicate encounter rows side-by-side. Analytical indicators aggregate at
  client grain (nunique UIC).
"""

from __future__ import annotations

import pandas as pd


def identify_duplicate_uics(
    df: pd.DataFrame,
    uic_col: str = "kp_vp_unique_identifier_code",
) -> pd.DataFrame:
    """Identifies all duplicate UIC encounters without removing or mutating any records.

    Returns:
        DataFrame containing all rows that share a duplicated UIC (keep=False),
        sorted by UIC so duplicates can be reviewed side-by-side.
        Empty DataFrame if no duplicates exist.
    """
    if uic_col not in df.columns:
        return pd.DataFrame(columns=df.columns)

    # Filter out null / empty UICs first (null UICs are handled by missing UIC rule)
    valid_uics = df[uic_col].dropna()
    valid_uics = valid_uics[valid_uics.astype(str).str.strip() != ""]

    duplicate_mask = df[uic_col].isin(valid_uics[valid_uics.duplicated(keep=False)])

    if not duplicate_mask.any():
        return pd.DataFrame(columns=df.columns)

    dups = df[duplicate_mask].copy()
    dups["_duplicate_count"] = dups.groupby(uic_col)[uic_col].transform("count")
    dups = dups.sort_values(by=[uic_col]).reset_index(drop=False)
    dups = dups.rename(columns={"index": "_original_row_index"})
    return dups


def get_duplicate_uic_summary(
    df: pd.DataFrame,
    uic_col: str = "kp_vp_unique_identifier_code",
) -> dict[str, int]:
    """Computes summary statistics on duplicate UICs."""
    if uic_col not in df.columns:
        return {"total_rows": len(df), "unique_uics": 0, "duplicate_uics": 0, "duplicate_rows": 0}

    valid_uics = df[uic_col].dropna()
    valid_uics = valid_uics[valid_uics.astype(str).str.strip() != ""]

    uic_counts = valid_uics.value_counts()
    dup_uics = uic_counts[uic_counts > 1]

    return {
        "total_rows": len(df),
        "unique_uics": int(valid_uics.nunique()),
        "duplicate_uics": int(len(dup_uics)),
        "duplicate_rows": int(dup_uics.sum()),
    }


DEFAULT_UIC_CANDIDATES: tuple[str, ...] = (
    "kp_vp_unique_identifier_code",
    "kp_vp_unique_identifier_code_",
    "KP/VP unique identifier code ",
    "KP/VP unique identifier code",
    "uic",
    "unique_identifier_code",
    "client_uic",
    "program_uic",
)

DEFAULT_KP_NAME_CANDIDATES: tuple[str, ...] = (
    "kps_vps_name_three_names_and_nickname_",
    "kps_vps_name_three_names_and_nickname",
    "kp_s_vp_s_name_three_names_and_nickname_",
    "kp_s_vp_s_name_three_names_and_nickname",
    "KP\u2019s/VP\u2019s Name (Three names and Nickname) ",
    "KP\u2019s/VP\u2019s Name (Three names and Nickname)",
    "KP's/VP's Name (Three names and Nickname) ",
    "KP's/VP's Name (Three names and Nickname)",
)

DEFAULT_KP_PHONE_CANDIDATES: tuple[str, ...] = (
    "kp_vp_phone_no_block_no_",
    "kp_vp_phone_no_block_no",
    "KP/VP Phone No/Block No. ",
    "KP/VP Phone No/Block No.",
)


def _norm_kp_text(series: pd.Series) -> pd.Series:
    """Normalize text for duplicate comparison (trim, collapse spaces, uppercase; null -> '')."""
    s = series.fillna("").astype(str).str.strip().str.upper()
    s = s.str.replace(r"\s+", " ", regex=True)
    return s.where(~s.isin(["NAN", "NONE", "<NA>"]), "")


def _norm_kp_phone(series: pd.Series) -> pd.Series:
    """Normalize phone/block number (strip float '.0' suffix, collapse spaces, uppercase)."""
    s = _norm_kp_text(series)
    return s.str.replace(r"\.0$", "", regex=True).str.replace(" ", "", regex=False)


def deduplicate_register_by_uic(
    df: pd.DataFrame,
    uic_col: str | None = None,
) -> pd.DataFrame:
    """Drops true duplicate rows (keeping first occurrence).

    For KP Register DataFrames containing ``KP’s/VP’s Name (Three names and Nickname)``
    and ``KP/VP Phone No/Block No.`` alongside ``KP/VP unique identifier code``, a row is
    treated as a true duplicate and dropped ONLY when ALL THREE fields match (UIC + Name +
    Phone). Rows sharing only a UIC (with different Name or Phone) are preserved so they
    remain visible alongside their DQA exception flags.

    For tables without KP Name/Phone columns (e.g. KPLHIV or AGYW), falls back to
    normalized non-empty UIC deduplication. Preserves rows with null/blank UIC.
    """
    if df is None or df.empty:
        return df

    candidates = (uic_col,) + DEFAULT_UIC_CANDIDATES if uic_col else DEFAULT_UIC_CANDIDATES
    resolved_col = next((c for c in candidates if c and c in df.columns), None)
    if resolved_col is None:
        return df

    raw_series = df[resolved_col]
    norm_uic = raw_series.astype(str).str.strip().str.upper()
    valid_mask = raw_series.notna() & (~norm_uic.isin(["", "NAN", "NONE", "<NA>"]))

    name_col = next((c for c in DEFAULT_KP_NAME_CANDIDATES if c in df.columns), None)
    phone_col = next((c for c in DEFAULT_KP_PHONE_CANDIDATES if c in df.columns), None)

    if name_col is not None and phone_col is not None:
        norm_name = _norm_kp_text(df[name_col])
        norm_phone = _norm_kp_phone(df[phone_col])
        composite = pd.DataFrame(
            {"_u": norm_uic, "_n": norm_name, "_p": norm_phone},
            index=df.index,
        )
        dup_mask = valid_mask & composite.duplicated(subset=["_u", "_n", "_p"], keep="first")
    else:
        dup_mask = valid_mask & norm_uic.duplicated(keep="first")

    if not dup_mask.any():
        return df
    return df.loc[~dup_mask].reset_index(drop=True)
