"""Pure local column name normalizer reproducing pyjanitor.clean_names behavior.

Zero external dependencies (no pyjanitor). Converts column names to snake_case,
preserving specific legacy notebook tokens and deduplicating collisions (_1, _2, ...).
"""

from __future__ import annotations

import re
import pandas as pd


def clean_column_name(col_name: str) -> str:
    """Normalizes a single column name to snake_case matching pyjanitor."""
    if not isinstance(col_name, str):
        col_name = str(col_name)

    # 1. Strip outer whitespace and convert to lowercase
    s = col_name.strip().lower()

    # 2. Replace characters not alphanumeric or # with underscore
    s = re.sub(r"[^\w#]+", "_", s)

    # 3. Collapse multiple consecutive underscores into one
    s = re.sub(r"_+", "_", s)

    # 4. Strip leading underscore
    s = s.lstrip("_")

    # 5. Handle trailing underscore: pyjanitor keeps trailing underscore
    # if it arose from a trailing parenthesis/symbol, e.g. 'Date of Birth (dd/mm/yyyy)'
    # -> 'date_of_birth_dd_mm_yyyy_'
    if col_name.strip().endswith((")", "]", "}", ".", "/", "-")):
        if not s.endswith("_"):
            s = s + "_"
    else:
        s = s.rstrip("_")

    return s


def clean_names(df: pd.DataFrame) -> pd.DataFrame:
    """Normalizes DataFrame column names to standardized snake_case, deduplicating collisions."""
    df_copy = df.copy()
    cleaned_cols: list[str] = []
    seen: dict[str, int] = {}

    for c in df_copy.columns:
        base = clean_column_name(c)
        if base in seen:
            seen[base] += 1
            cleaned_cols.append(f"{base}_{seen[base]}")
        else:
            seen[base] = 0
            cleaned_cols.append(base)

    df_copy.columns = cleaned_cols
    return df_copy
