"""RDQA sample-size rules.

Approved rules (Phase 0/1):
- FSW, MSM, TG, FFX, Truckers: n = min(N, max(ceil(0.10*N), 384))
- PWID: region-dependent — LER and COR use the 10%/384 rule independently
  (LER and COR are NOT pooled; pooling was never approved), all other
  regions are census (n = N).
- AGYW: master-sample sizing is an unresolved programme decision — sampling
  is blocked, never silently activated.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Literal

RuleKind = Literal["pct_min", "census", "blocked"]

PCT_MIN_RULE = ("pct_min", 0.10, 384)
CENSUS_RULE = ("census",)
BLOCKED_RULE = ("blocked",)

# Population -> rule. PWID is resolved per region group at runtime.
POPULATION_RULES: dict[str, tuple] = {
    "FSW": PCT_MIN_RULE,
    "MSM": PCT_MIN_RULE,
    "TG": PCT_MIN_RULE,
    "PWID": PCT_MIN_RULE,  # default; overridden per region group
    "FFX": PCT_MIN_RULE,
    "TRUCKERS": PCT_MIN_RULE,
    "TRU": PCT_MIN_RULE,
    "AGYW": BLOCKED_RULE,
}

# Normalized region tokens that receive the percentage rule for PWID.
PWID_SAMPLE_REGIONS = {"LER", "COR"}


@dataclass(frozen=True)
class SampleSizeResult:
    """Outcome of a sample-size calculation for one sampling domain."""

    population: str
    group_label: str
    eligible_count: int
    required_n: int
    rule_kind: RuleKind
    rule_text: str
    notes: list[str] = field(default_factory=list)

    @property
    def is_census(self) -> bool:
        return (
            self.rule_kind == "census"
            or self.required_n >= self.eligible_count
        )


def normalize_region(value: object) -> str:
    """Normalize a region value for rule matching (strip/upper only)."""
    return str(value).strip().upper() if value is not None else ""


def pwid_region_group(region_value: object) -> str:
    """Return the PWID sampling group for a region value.

    'LER'/'COR' (normalized) get the percentage rule; everything else —
    including missing/blank regions — is census, conservatively.
    """
    norm = normalize_region(region_value)
    if norm in PWID_SAMPLE_REGIONS:
        return norm
    return "OTHER_REGIONS"


def resolve_rule(population: str, region_group: str | None = None) -> tuple:
    """Resolve the applicable rule tuple for a population.

    ``region_group`` only matters for PWID (LER/COR vs other regions).
    """
    pop = population.strip().upper()
    if pop == "PWID" and region_group is not None:
        if region_group in PWID_SAMPLE_REGIONS:
            return PCT_MIN_RULE
        return CENSUS_RULE
    return POPULATION_RULES.get(pop, BLOCKED_RULE)


def compute_sample_size(
    population: str,
    eligible_count: int,
    region_group: str | None = None,
) -> SampleSizeResult:
    """Compute the required sample size for one sampling domain."""
    pop = population.strip().upper()
    rule = resolve_rule(pop, region_group)
    group_label = region_group or "ALL"

    if rule[0] == "blocked":
        return SampleSizeResult(
            population=pop,
            group_label=group_label,
            eligible_count=eligible_count,
            required_n=0,
            rule_kind="blocked",
            rule_text="UNRESOLVED — master-sample sizing not approved",
            notes=[
                "AGYW master-sample sizing is a pending programme decision; "
                "no sampling rule has been activated."
            ],
        )

    if rule[0] == "census" or eligible_count <= 0:
        n = eligible_count if eligible_count > 0 else 0
        return SampleSizeResult(
            population=pop,
            group_label=group_label,
            eligible_count=eligible_count,
            required_n=n,
            rule_kind="census" if eligible_count > 0 else "census",
            rule_text="100% verification (census)",
            notes=[] if eligible_count > 0 else ["No eligible records."],
        )

    # pct_min rule: n = min(N, max(ceil(0.10*N), 384))
    _, pct, minimum = rule
    ideal = math.ceil(pct * eligible_count)
    n = min(eligible_count, max(ideal, minimum))
    notes: list[str] = []
    if eligible_count < minimum:
        notes.append(
            f"Eligible population ({eligible_count}) below minimum "
            f"{minimum}; census applied."
        )
    elif ideal >= minimum:
        notes.append(f"10% of eligible ({ideal}) exceeds minimum {minimum}.")
    else:
        notes.append(f"Minimum {minimum} applied (10% = {ideal}).")
    return SampleSizeResult(
        population=pop,
        group_label=group_label,
        eligible_count=eligible_count,
        required_n=n,
        rule_kind="pct_min",
        rule_text=f"{int(pct * 100)}% or minimum {minimum}",
        notes=notes,
    )
