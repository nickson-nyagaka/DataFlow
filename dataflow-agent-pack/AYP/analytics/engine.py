"""Analytics Engine for AYP module."""

from __future__ import annotations

import pandas as pd


def compute_demographic_pyramid_data(df: pd.DataFrame) -> pd.DataFrame:
    """Computes age-sex disaggregated counts for the demographic pyramid."""
    if "age_group" not in df.columns or "sex_standard" not in df.columns:
        return pd.DataFrame(columns=["age_group", "sex", "count"])

    counts = (
        df.groupby(["age_group", "sex_standard"], as_index=False)
        .size()
        .rename(columns={"sex_standard": "sex", "size": "count"})
    )
    return counts
