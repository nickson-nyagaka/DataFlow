"""Capacity-constrained proportional allocation for RDQA stratified sampling.

Converts ideal proportional allocations a_i = n * N_i / N into integer
allocations that:
- sum exactly to the target n (or to total capacity if n is unreachable),
- never exceed any stratum's eligible capacity,
- preserve proportionality as closely as possible,
- are fully deterministic (stable tie-breaking).

Isolated behind ``allocate_proportional`` so the integer policy can be swapped
without touching the sampler. The largest-remainder + capacity-cap policy is
PROPOSED, not an approved owner decision — documented as such.
"""

from __future__ import annotations

import math
from collections.abc import Mapping

ALGORITHM_VERSION = "rdqa-allocation-v1 (capacity-constrained largest remainder)"


def allocate_proportional(strata_sizes: Mapping[str, int], target_n: int) -> dict[str, int]:
    """Allocate ``target_n`` samples across strata proportionally.

    Parameters
    ----------
    strata_sizes:
        Mapping of stratum key -> eligible record count (all >= 0).
    target_n:
        Desired total sample size.

    Returns
    -------
    dict[str, int]
        Stratum key -> integer allocation. Sum equals min(target_n, total
        capacity). Strata with zero capacity receive zero.
    """
    sizes = {str(k): int(v) for k, v in strata_sizes.items() if int(v) > 0}
    total_capacity = sum(sizes.values())
    n = min(int(target_n), total_capacity)
    if n <= 0 or not sizes:
        return dict.fromkeys(strata_sizes, 0)

    # 1. Ideal proportional shares and floor allocations.
    ideal = {k: n * sizes[k] / total_capacity for k in sizes}
    alloc = {k: math.floor(ideal[k]) for k in sizes}
    remainder = n - sum(alloc.values())

    # 2. Distribute leftover units by largest fractional remainder, skipping
    #    strata already at capacity. Deterministic tie-break: stratum key asc.
    order = sorted(sizes.keys(), key=lambda k: (-(ideal[k] - math.floor(ideal[k])), k))

    def _has_capacity(k: str) -> bool:
        return alloc[k] < sizes[k]

    # Pass 1: at most +1 per stratum (classic largest remainder, capacity-aware).
    for k in order:
        if remainder <= 0:
            break
        if _has_capacity(k):
            alloc[k] += 1
            remainder -= 1

    # Pass 2 (safety): if capacity constraints left a residual, top up
    # deterministically. In practice unreachable because remaining capacity
    # always >= remainder, but kept for absolute safety.
    while remainder > 0:
        progressed = False
        for k in order:
            if remainder <= 0:
                break
            if _has_capacity(k):
                alloc[k] += 1
                remainder -= 1
                progressed = True
        if not progressed:
            break

    # Include zero-capacity strata explicitly for a complete report.
    return {str(k): alloc.get(str(k), 0) for k in strata_sizes}


def allocation_shortfall(strata_sizes: Mapping[str, int], target_n: int) -> tuple[int, int]:
    """Return (target_n, achievable_n) for reporting shortfalls."""
    total = sum(int(v) for v in strata_sizes.values() if int(v) > 0)
    return int(target_n), min(int(target_n), total)
