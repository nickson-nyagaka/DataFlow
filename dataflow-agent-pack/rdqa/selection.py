"""Reproducible random selection for RDQA samples.

Uses Python's ``random.Random`` seeded PRNG. Selection is performed per
stratum over a stably sorted list of record IDs, so results depend only on
(seed, stratum membership, record IDs, algorithm version) — never on
DataFrame row positions.
"""

from __future__ import annotations

import hashlib
import random
from collections.abc import Mapping, Sequence

import pandas as pd

SELECTION_ALGORITHM_VERSION = "rdqa-select-v1"


def stable_record_id(uic: object, row_fingerprint: object) -> str:
    """Build a stable, non-clinical record identifier.

    ``row_fingerprint`` should be a per-row content hash (e.g. from
    ``pandas.util.hash_pandas_object``) so IDs are independent of row order.
    """
    raw = f"{uic}|{row_fingerprint}"
    return "RDQ-" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16].upper()


def assign_record_ids(df: pd.DataFrame, uic_col: str) -> pd.Series:
    """Return a Series of stable record IDs aligned to ``df``'s index."""

    if uic_col not in df.columns:
        raise ValueError(f"UIC column '{uic_col}' not found for record ID assignment.")
    uic_norm = df[uic_col].astype("string").str.strip().str.upper()
    # Per-row content fingerprint independent of index/position.
    fp = pd.util.hash_pandas_object(df, index=False).astype(str)
    return pd.Series(
        [stable_record_id(u, f) for u, f in zip(uic_norm.fillna(""), fp, strict=True)],
        index=df.index,
        name="_rdqa_record_id",
    )


def select_within_strata(
    stratum_members: Mapping[str, Sequence[str]],
    allocations: Mapping[str, int],
    seed: int,
    algorithm_version: str = SELECTION_ALGORITHM_VERSION,
) -> dict[str, list[str]]:
    """Select records within each stratum using a seeded PRNG.

    ``stratum_members`` maps stratum key -> iterable of record IDs.
    ``allocations`` maps stratum key -> number to select.

    Returns stratum key -> sorted list of selected record IDs. Strata are
    processed in sorted-key order and member IDs are sorted before sampling,
    making the result fully deterministic for a given seed.
    """
    selected: dict[str, list[str]] = {}
    for key in sorted(stratum_members.keys()):
        members = sorted({str(m) for m in stratum_members[key]})
        k = min(int(allocations.get(key, 0)), len(members))
        if k <= 0:
            selected[key] = []
            continue
        # Per-stratum derived seed keeps stratum selections independent of
        # iteration order while remaining reproducible.
        stratum_rng = random.Random(
            f"{int(seed)}|{algorithm_version}|{key}"
        )
        picked = stratum_rng.sample(members, k)
        selected[key] = sorted(picked)
    return selected


def flatten_selection(selection: Mapping[str, Sequence[str]]) -> list[str]:
    """Flatten stratum -> ids mapping into one sorted ID list."""
    ids: list[str] = []
    for key in sorted(selection.keys()):
        ids.extend(selection[key])
    return sorted(ids)
