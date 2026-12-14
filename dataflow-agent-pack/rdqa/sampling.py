"""RDQA sampling orchestration: frame preparation, sample generation,
versioning, and confirmation.

Approved scope only:
- Stratified random sampling by Peer Educator, proportional allocation.
- PWID region-group rules (LER/COR percentage; other regions census).
- Duplicate-UIC groups and missing identifiers excluded from the frame with
  recorded reasons; groups preserved for authorized manual resolution.
- AGYW blocked (unresolved master-sample sizing).
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal

import pandas as pd

from rdqa.allocation import ALGORITHM_VERSION as ALLOCATION_VERSION
from rdqa.allocation import allocate_proportional
from rdqa.fields import (
    educator_key_series,
    population_filter_mask,
    resolve_columns,
)
from rdqa.selection import (
    SELECTION_ALGORITHM_VERSION,
    assign_record_ids,
    flatten_selection,
    select_within_strata,
)
from rdqa.sizing import compute_sample_size, pwid_region_group

RECORD_ID_COL = "_rdqa_record_id"
EDUCATOR_COL = "_rdqa_educator"
SAMPLE_STATUS_COL = "_rdqa_sample_status"

RDQA_ALGORITHM_VERSION = f"{SELECTION_ALGORITHM_VERSION}+{ALLOCATION_VERSION}"


@dataclass
class SamplingConfig:
    """User-facing sampling configuration for one sample version."""

    population: str
    seed: int
    filters: dict[str, list[str]] = field(default_factory=dict)
    strata_column: str = "peer_educator"
    method: Literal["auto", "manual"] = "auto"


@dataclass
class SampleVersion:
    """Immutable-ish record of one sample generation/confirmation."""

    version_id: str
    population: str
    method: str
    status: str  # draft | locked | superseded
    created_at: str
    confirmed_at: str | None
    seed: int | None
    algorithm_version: str
    frame_hash: str
    config_hash: str
    eligible_count: int
    required_n: int
    actual_n: int
    selected_ids: list[str]
    allocation: dict[str, dict[str, int]]  # group -> educator -> n
    exclusions: dict[str, int]
    sizing_results: list[dict[str, Any]]
    population_info: dict[str, Any]
    source_file_name: str = ""
    notes: list[str] = field(default_factory=list)
    sample_hash: str = ""  # SHA-256 integrity hash, stamped at confirm time


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


def _hash_frame_ids(ids: list[str]) -> str:
    return hashlib.sha256("|".join(sorted(ids)).encode("utf-8")).hexdigest()


def _hash_config(config: dict[str, Any]) -> str:
    return hashlib.sha256(
        json.dumps(config, sort_keys=True, default=str).encode("utf-8")
    ).hexdigest()[:16]


def next_version_id(existing: list[SampleVersion]) -> str:
    return f"RDQA-S{len(existing) + 1:03d}"


def prepare_frame(
    df: pd.DataFrame,
    population: str,
    uic_col: str | None = None,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Build the RDQA working frame from an analyzed register.

    Returns (working_df, report). The working frame is a *copy* with
    ``_rdqa_record_id``, ``_rdqa_educator`` and ``_rdqa_exclusion_reason``
    columns; the source frame is never mutated.

    Exclusions (all recorded):
    - missing/blank UIC -> 'missing_uic'
    - duplicated UIC (unresolved group) -> 'duplicate_uic_unresolved'
    - not matching requested population -> handled before this call via mask;
      rows failing the population mask are 'not_in_population'
    """
    work = df.copy()
    resolved = resolve_columns(work, ["record_id", "peer_educator", "region", "population_type"])
    uic = uic_col or resolved["record_id"]
    report: dict[str, Any] = {
        "resolved_columns": resolved,
        "uic_column": uic,
        "exclusions": {},
        "duplicate_groups": [],
        "educator_column": resolved["peer_educator"],
        "region_column": resolved["region"],
        "population_type_column": resolved["population_type"],
    }
    if uic is None:
        raise ValueError("No client identifier column could be resolved for RDQA sampling.")

    # Stable record IDs (requires non-null UIC; blanks get placeholder then excluded)
    work[RECORD_ID_COL] = assign_record_ids(work.fillna({uic: ""}), uic_col=uic)
    work[EDUCATOR_COL] = educator_key_series(work, resolved["peer_educator"])
    work["_rdqa_exclusion_reason"] = ""

    uic_norm = work[uic].astype("string").str.strip().str.upper()
    missing_uic = uic_norm.isna() | (uic_norm == "")
    report["exclusions"]["missing_uic"] = int(missing_uic.sum())

    # Duplicate UIC groups (unresolved) — flag every row sharing the UIC.
    valid_uic = ~missing_uic
    dup_uic_values = set(
        uic_norm[valid_uic][uic_norm[valid_uic].duplicated(keep=False)].unique().tolist()
    )
    is_dup = valid_uic & uic_norm.isin(dup_uic_values)
    report["exclusions"]["duplicate_uic_unresolved"] = int(is_dup.sum())
    report["duplicate_groups"] = sorted(dup_uic_values)[:500]  # cap stored detail
    report["duplicate_uic_count"] = len(dup_uic_values)

    reasons = pd.Series("", index=work.index, dtype="object")
    reasons = reasons.mask(missing_uic, "missing_uic")
    reasons = reasons.mask(is_dup & (reasons == ""), "duplicate_uic_unresolved")
    work["_rdqa_exclusion_reason"] = reasons
    return work, report


def apply_population_and_filters(
    work: pd.DataFrame,
    population: str,
    filters: dict[str, list[str]] | None = None,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Return (eligible_df, info): population mask + user filters + exclusions applied."""
    resolved = resolve_columns(work, ["population_type"])
    pop_mask, pop_info = population_filter_mask(work, population, resolved["population_type"])

    eligible = work[pop_mask & (work["_rdqa_exclusion_reason"] == "")].copy()
    not_pop = int((~pop_mask).sum())
    excluded = int((work["_rdqa_exclusion_reason"] != "").sum())

    applied: dict[str, Any] = {"population": population, "population_info": pop_info,
                              "rows_not_in_population": not_pop,
                              "rows_excluded_prior": excluded}

    if filters:
        for col, vals in filters.items():
            if col not in eligible.columns or not vals:
                continue
            wanted = {str(v) for v in vals}
            mask = eligible[col].astype("string").str.strip().isin(wanted)
            eligible = eligible[mask.fillna(False)]
            applied.setdefault("filters_applied", {})[col] = sorted(wanted)

    return eligible, applied


def sampling_domains(
    population: str,
    eligible: pd.DataFrame,
    region_col: str | None,
) -> list[dict[str, Any]]:
    """Partition the eligible frame into sampling domains (PWID region groups)."""
    pop = population.strip().upper()
    if pop == "PWID":
        if region_col is None or region_col not in eligible.columns:
            # Missing region column -> all census (conservative).
            return [{"group": "ALL_REGIONS",
                     "mask": pd.Series(True, index=eligible.index),
                     "region_group": "OTHER_REGIONS",
                     "note": "region column missing; census applied"}]
        groups = eligible[region_col].map(lambda v: pwid_region_group(v))
        domains = []
        for g in sorted(groups.unique()):
            domains.append({
                "group": g,
                "mask": groups == g,
                "region_group": g,
                "note": "",
            })
        return domains
    return [{"group": "ALL", "mask": pd.Series(True, index=eligible.index),
             "region_group": None, "note": ""}]


def generate_sample(
    df: pd.DataFrame,
    population: str,
    seed: int,
    filters: dict[str, list[str]] | None = None,
    source_file_name: str = "",
) -> tuple[pd.DataFrame, SampleVersion, dict[str, Any]]:
    """Generate a stratified sample. Returns (sample_df, version_draft, report)."""
    pop = population.strip().upper()
    work, prep_report = prepare_frame(df, pop)
    return generate_sample_from_work(
        work, pop, seed, filters=filters,
        source_file_name=source_file_name, prep_report=prep_report,
    )


def generate_sample_from_work(
    work: pd.DataFrame,
    population: str,
    seed: int,
    filters: dict[str, list[str]] | None = None,
    source_file_name: str = "",
    prep_report: dict[str, Any] | None = None,
) -> tuple[pd.DataFrame, SampleVersion, dict[str, Any]]:
    """Generate a sample from an already-prepared working frame.

    ``work`` must be the output of :func:`prepare_frame` (contains
    ``_rdqa_record_id``, ``_rdqa_educator``, ``_rdqa_exclusion_reason``).
    Passing ``prep_report`` avoids recomputing exclusion metadata; when
    omitted it is derived from the frame's exclusion-reason column.
    """
    pop = population.strip().upper()
    if prep_report is None:
        excl = (
            work["_rdqa_exclusion_reason"].value_counts().to_dict()
            if "_rdqa_exclusion_reason" in work.columns else {}
        )
        prep_report = {"exclusions": {k: int(v) for k, v in excl.items() if k}}
    resolved = resolve_columns(work, ["region"])
    region_col = resolved["region"]

    eligible, applied = apply_population_and_filters(work, pop, filters)

    domains = sampling_domains(pop, eligible, region_col)

    sizing_results: list[dict[str, Any]] = []
    all_selected_ids: list[str] = []
    allocation_report: dict[str, dict[str, int]] = {}
    notes: list[str] = []

    for domain in domains:
        dom_df = eligible[domain["mask"]]
        region_group = domain["region_group"]
        size = compute_sample_size(pop, len(dom_df), region_group=region_group)
        sizing_results.append({
            "group": domain["group"],
            "region_group": region_group,
            "eligible": size.eligible_count,
            "required_n": size.required_n,
            "rule_kind": size.rule_kind,
            "rule_text": size.rule_text,
            "notes": size.notes,
            "domain_note": domain.get("note", ""),
        })
        if size.rule_kind == "blocked":
            notes.extend(size.notes)
            continue

        # Stratify by educator within the domain — single groupby pass.
        grouped = {
            str(k): g for k, g in dom_df.groupby(EDUCATOR_COL, sort=True)
        }
        strata_sizes = {str(k): len(g) for k, g in grouped.items()}
        alloc = allocate_proportional(strata_sizes, size.required_n)
        allocation_report[domain["group"]] = {str(k): int(v) for k, v in alloc.items()}

        members = {
            k: g[RECORD_ID_COL].tolist() for k, g in grouped.items()
        }
        picked = select_within_strata(members, alloc, seed=seed)
        ids = flatten_selection(picked)
        all_selected_ids.extend(ids)

        n_educators = len([k for k, v in alloc.items() if v > 0])
        if size.required_n < len(strata_sizes):
            notes.append(
                f"Group '{domain['group']}': required sample {size.required_n} is smaller "
                f"than the number of peer educators ({len(strata_sizes)}); "
                f"only {n_educators} educator(s) can be represented."
            )

    all_selected_ids = sorted(set(all_selected_ids))
    id_set = set(all_selected_ids)

    sample_mask = eligible[RECORD_ID_COL].isin(id_set)
    sample_df = eligible[sample_mask].copy()
    sample_df[SAMPLE_STATUS_COL] = "selected"

    frame_ids = sorted(eligible[RECORD_ID_COL].tolist())
    frame_hash = _hash_frame_ids(frame_ids)
    config_hash = _hash_config({
        "population": pop, "seed": int(seed), "filters": filters or {},
        "strata": "peer_educator", "algo": RDQA_ALGORITHM_VERSION,
    })

    version = SampleVersion(
        version_id="",  # assigned by caller via next_version_id
        population=pop,
        method="auto",
        status="draft",
        created_at=_now_iso(),
        confirmed_at=None,
        seed=int(seed),
        algorithm_version=RDQA_ALGORITHM_VERSION,
        frame_hash=frame_hash,
        config_hash=config_hash,
        eligible_count=len(eligible),
        required_n=sum(s["required_n"] for s in sizing_results),
        actual_n=len(sample_df),
        selected_ids=all_selected_ids,
        allocation=allocation_report,
        exclusions={
            **prep_report["exclusions"],
            "rows_not_in_population": applied["rows_not_in_population"],
            "rows_excluded_prior": applied["rows_excluded_prior"],
        },
        sizing_results=sizing_results,
        population_info=applied.get("population_info", {}),
        source_file_name=source_file_name,
        notes=notes,
    )

    report = {
        "prepare": prep_report,
        "applied": applied,
        "domains": domains,
        "sizing_results": sizing_results,
        "allocation": allocation_report,
        "notes": notes,
        "eligible_count": len(eligible),
        "frame_hash": frame_hash,
    }
    return sample_df, version, report


def generate_pe_cluster_sample_from_work(
    work: pd.DataFrame,
    population: str,
    seed: int,
    filters: dict[str, list[str]] | None = None,
    source_file_name: str = "",
    prep_report: dict[str, Any] | None = None,
) -> tuple[pd.DataFrame, SampleVersion, dict[str, Any]]:
    """Generate a sample using sample-size-driven complete-cohort PE selection.

    Respects population rules and PWID regional domains: within each domain
    the fewest practical complete PE cohorts (keyed by ``(Subcounty, PE Name)``)
    are selected from highest eligible unique-UIC volume downward until the
    domain's required sample size is met or exceeded.
    """
    from rdqa.pe_selection import pe_display_name_column, sample_peer_educators

    pop = population.strip().upper()
    if prep_report is None:
        excl = (
            work["_rdqa_exclusion_reason"].value_counts().to_dict()
            if "_rdqa_exclusion_reason" in work.columns else {}
        )
        prep_report = {"exclusions": {k: int(v) for k, v in excl.items() if k}}

    resolved = resolve_columns(work, ["record_id", "sub_county"])
    uic_col = resolved["record_id"]
    sub_col = resolved["sub_county"]
    name_col = pe_display_name_column(work)

    eligible, applied = apply_population_and_filters(work, pop, filters)
    n_elig = len(eligible)

    # Approved PE-cluster sizing rule (KP, VP, PWID, AGYW):
    # minimum 384 (100% census if N <= 384); when N > 384 target >= 384 and < 10%.
    required_n = min(n_elig, 384)
    max_n = max(required_n, int(0.10 * n_elig))
    rule_text = (
        "100% verification (census)" if n_elig <= 384
        else "Minimum 384 (target < 10% of cohort, all subcounties)"
    )

    sizing_results: list[dict[str, Any]] = [{
        "group": "ALL",
        "region_group": None,
        "eligible": n_elig,
        "required_n": required_n,
        "rule_kind": "census" if n_elig <= 384 else "pct_min",
        "rule_text": rule_text,
        "notes": [],
        "domain_note": "",
    }]
    notes: list[str] = []

    tbl, ids, _ = sample_peer_educators(
        eligible, sub_col, name_col, required_n,
        seed=seed, uic_col=uic_col, max_n=max_n,
    )
    all_selected_ids = sorted(set(ids))
    id_set = set(all_selected_ids)
    sel_tbl = tbl[tbl["selected"]].copy()
    allocation_report: dict[str, dict[str, int]] = {
        "ALL": {
            f"{r['Subcounty']} | {r['Peer Educator']}": int(r["peers"])
            for _, r in sel_tbl.iterrows()
        }
    }
    sample_df = eligible[eligible[RECORD_ID_COL].isin(id_set)].copy()
    sample_df[SAMPLE_STATUS_COL] = "selected"
    pe_table = sel_tbl.reset_index(drop=True)

    frame_ids = sorted(eligible[RECORD_ID_COL].tolist())
    frame_hash = _hash_frame_ids(frame_ids)
    config_hash = _hash_config({
        "population": pop, "seed": int(seed), "filters": filters or {},
        "strata": "pe_cluster_subcounty", "algo": "pe-cluster-v3",
    })

    version = SampleVersion(
        version_id="",
        population=pop,
        method="auto",
        status="draft",
        created_at=_now_iso(),
        confirmed_at=None,
        seed=int(seed),
        algorithm_version="pe-cluster-v3",
        frame_hash=frame_hash,
        config_hash=config_hash,
        eligible_count=n_elig,
        required_n=required_n,
        actual_n=len(sample_df),
        selected_ids=all_selected_ids,
        allocation=allocation_report,
        exclusions={
            **prep_report["exclusions"],
            "rows_not_in_population": applied["rows_not_in_population"],
            "rows_excluded_prior": applied["rows_excluded_prior"],
        },
        sizing_results=sizing_results,
        population_info=applied.get("population_info", {}),
        source_file_name=source_file_name,
        notes=notes,
    )

    report = {
        "prepare": prep_report,
        "applied": applied,
        "domains": [{"group": "ALL", "mask": pd.Series(True, index=eligible.index),
                     "region_group": None, "note": ""}],
        "sizing_results": sizing_results,
        "allocation": allocation_report,
        "pe_table": pe_table,
        "notes": notes,
        "eligible_count": n_elig,
        "frame_hash": frame_hash,
    }
    return sample_df, version, report


def confirm_version(version: SampleVersion, existing: list[SampleVersion]) -> SampleVersion:
    """Return a locked copy of a draft version with confirmation metadata."""
    from rdqa.persistence import sample_hash

    locked = SampleVersion(**{**version.__dict__})
    locked.version_id = next_version_id(existing)
    locked.status = "locked"
    locked.confirmed_at = _now_iso()
    locked.sample_hash = sample_hash(locked)
    return locked


def build_manual_version(
    selected_ids: list[str],
    eligible: pd.DataFrame,
    population: str,
    seed: int | None,
    sizing_results: list[dict[str, Any]],
    prep_report: dict[str, Any],
    applied: dict[str, Any],
    source_file_name: str = "",
    notes: list[str] | None = None,
) -> tuple[pd.DataFrame, SampleVersion]:
    """Create a manual-method SampleVersion from user-selected record IDs."""
    id_set = set(selected_ids)
    sample_df = eligible[eligible[RECORD_ID_COL].isin(id_set)].copy()
    sample_df[SAMPLE_STATUS_COL] = "selected"

    frame_ids = sorted(eligible[RECORD_ID_COL].tolist())
    version = SampleVersion(
        version_id="",
        population=population.strip().upper(),
        method="manual",
        status="draft",
        created_at=_now_iso(),
        confirmed_at=None,
        seed=seed,
        algorithm_version="rdqa-manual-v1",
        frame_hash=_hash_frame_ids(frame_ids),
        config_hash=_hash_config({"population": population, "method": "manual",
                                  "ids": sorted(id_set)}),
        eligible_count=len(eligible),
        required_n=sum(s["required_n"] for s in sizing_results),
        actual_n=len(sample_df),
        selected_ids=sorted(id_set),
        allocation={},
        exclusions={
            **prep_report.get("exclusions", {}),
            "rows_not_in_population": applied.get("rows_not_in_population", 0),
            "rows_excluded_prior": applied.get("rows_excluded_prior", 0),
        },
        sizing_results=sizing_results,
        population_info=applied.get("population_info", {}),
        source_file_name=source_file_name,
        notes=notes or [],
    )
    return sample_df, version
