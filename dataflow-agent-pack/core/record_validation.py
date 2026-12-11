"""Centralized client-record validation.

Applied at the ingestion/normalization boundary so blank worksheet rows and
formula/serial-only artifacts cannot enter cohort, KPLHIV, DQA or export
calculations, while genuine partial records remain available for DQA.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

import numpy as np
import pandas as pd

# Columns that cannot, on their own, establish a client record: serial/index
# fields and derived formula artifacts (age/duration counters).
NON_RECORD_COLUMN_TOKENS = {
    "",
    "s_n",
    "sn",
    "s_no",
    "sl_no",
    "serial_number",
    "row_no",
    "row_number",
    "age",
    "current_age",
    "age_group",
    "age_years",
    "duration_on_art",
    "duration_on_art_months",
    "months_on_art",
    "tca_months",
    "months_after_last_vl",
}

# Client-identifier column candidates (normalized tokens).
UIC_COLUMN_TOKENS = {
    "kp_vp_unique_identifier_code",
    "kp_vp_unique_identifier_code_",
    "program_uic",
    "uic",
    "client_uic",
    "unique_identifier_code",
}

# Core fields used only for the audit "partial record" statistic.
_CORE_TOKENS = {
    "register": {
        "county",
        "sr_name",
        "sex",
        "sex_m_f",
        "gender",
        "date_of_birth",
        "dob",
        "enrolment_date",
        "date_of_enrolment",
        "date_enrolled",
        "peer_educator_code",
        "pe_code",
    },
    "kplhiv": {
        "sr_name",
        "county",
        "sex",
        "sex_m_f",
        "gender",
        "date_of_birth",
        "dob",
        "date_enrolled",
        "enrolment_date",
        "date_of_enrolment",
        "population_type",
        "ccc_no",
        "client_ccc_number",
    },
}

_TOKEN_RE = re.compile(r"[^a-z0-9]+")


def _norm_token(name: object) -> str:
    if name is None:
        return ""
    return _TOKEN_RE.sub("_", str(name).strip().lower()).strip("_")


def _idx_for_tokens(norms: list[str], tokens: set[str]) -> list[int]:
    idx: list[int] = []
    for i, norm in enumerate(norms):
        for tok in tokens:
            if norm == tok or (tok and norm.startswith(f"{tok}_")):
                idx.append(i)
                break
    return idx


def _populated_matrix(df: pd.DataFrame) -> np.ndarray:
    """Boolean matrix (rows x cols) of meaningful non-blank cell values."""
    arr = np.array(df.notna(), dtype=bool, copy=True)
    for i in range(df.shape[1]):
        s = df.iloc[:, i]
        if pd.api.types.is_object_dtype(s) or pd.api.types.is_string_dtype(s):
            st = s.astype("string").str.strip()
            low = st.str.lower()
            valid = (st.ne("") & ~low.isin({"nan", "none", "nat", "<na>", "null"})).to_numpy()
            arr[:, i] = arr[:, i] & valid
    return arr


@dataclass(frozen=True)
class RecordValidationStats:
    rows_in: int
    valid_records: int
    blank_rows_excluded: int
    non_record_rows_excluded: int
    partial_records: int
    missing_uic_records: int
    duplicate_records: int = 0


def filter_client_records(
    df: pd.DataFrame, kind: str = "register"
) -> tuple[pd.DataFrame, RecordValidationStats]:
    """Exclude blank and serial/derived-artifact-only rows.

    Returns retained records plus audit statistics. Genuine partial records
    (including records missing UIC) are retained so downstream DQA can report
    them.
    """
    if df is None or df.empty:
        return (df if df is not None else pd.DataFrame()), RecordValidationStats(
            rows_in=0,
            valid_records=0,
            blank_rows_excluded=0,
            non_record_rows_excluded=0,
            partial_records=0,
            missing_uic_records=0,
        )

    rows_in = int(len(df))
    norms = [_norm_token(c) for c in df.columns]
    nonrecord_idx = {i for i, n in enumerate(norms) if n in NON_RECORD_COLUMN_TOKENS}
    qual_idx = [i for i in range(len(df.columns)) if i not in nonrecord_idx]

    pop = _populated_matrix(df)
    has_any = pop.any(axis=1)
    has_qual = pop[:, qual_idx].any(axis=1) if qual_idx else np.zeros(rows_in, dtype=bool)
    valid_mask = has_any & has_qual

    out = df.loc[valid_mask].copy()
    valid_records = int(len(out))
    pop_out = pop[valid_mask]

    uic_idx = _idx_for_tokens(norms, UIC_COLUMN_TOKENS)
    if uic_idx:
        uic_missing_mask = ~pop_out[:, uic_idx].any(axis=1)
        missing_uic = int(uic_missing_mask.sum())
    else:
        uic_missing_mask = np.ones(valid_records, dtype=bool)
        missing_uic = valid_records

    core_idx = _idx_for_tokens(norms, _CORE_TOKENS.get((kind or "register").lower(), _CORE_TOKENS["register"]))
    partial_mask = uic_missing_mask.copy()
    for i in core_idx:
        partial_mask |= ~pop_out[:, i]
    partial_records = int(partial_mask.sum())

    stats = RecordValidationStats(
        rows_in=rows_in,
        valid_records=valid_records,
        blank_rows_excluded=int((~has_any).sum()),
        non_record_rows_excluded=int((has_any & ~has_qual).sum()),
        partial_records=partial_records,
        missing_uic_records=missing_uic,
        duplicate_records=0,
    )
    return out, stats


def count_unique_client_ids(df: pd.DataFrame, kind: str = "register") -> int:
    """Count distinct non-missing client identifiers in a validated frame."""
    if df is None or df.empty:
        return 0
    norms = [_norm_token(c) for c in df.columns]
    uic_idx = _idx_for_tokens(norms, UIC_COLUMN_TOKENS)
    if not uic_idx:
        return 0
    pop = _populated_matrix(df)
    sub = df.iloc[:, uic_idx].astype("string").apply(lambda s: s.str.strip().str.upper())
    vals = sub.to_numpy(copy=True)
    pop_sub = pop[:, uic_idx]
    vals[~pop_sub] = ""
    unique = {v for row in vals for v in row if v != ""}
    return len(unique)
