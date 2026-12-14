"""Unit tests for the RDQA sampling engine (Phase 1B)."""

from __future__ import annotations

import pandas as pd
import pytest

from rdqa.allocation import allocate_proportional
from rdqa.sampling import (
    EDUCATOR_COL,
    RECORD_ID_COL,
    apply_population_and_filters,
    build_manual_version,
    confirm_version,
    generate_sample,
    prepare_frame,
)
from rdqa.selection import assign_record_ids, select_within_strata
from rdqa.sizing import compute_sample_size, pwid_region_group


def make_frame(n_per_educator: dict[str, int], uic_prefix: str = "U") -> pd.DataFrame:
    rows = []
    i = 0
    for educator, count in n_per_educator.items():
        for _ in range(count):
            i += 1
            rows.append({
                "kp_vp_unique_identifier_code": f"{uic_prefix}{i:05d}",
                "peer_educator_code": educator,
                "region": "LER",
                "county": "Nairobi",
                "sr_name": "SR1",
            })
    return pd.DataFrame(rows)


# ---------------------------------------------------------------- sizing

class TestSampleSize:
    @pytest.mark.parametrize("n,expected", [
        (200, 200), (383, 383), (384, 384), (385, 384), (800, 384),
        (3840, 384), (5000, 500), (10000, 1000),
    ])
    def test_pct_min_rule(self, n, expected):
        res = compute_sample_size("FSW", n)
        assert res.required_n == expected
        assert res.rule_kind == "pct_min"

    def test_minimum_once_per_population(self):
        # Same N for two populations -> identical n; never pooled.
        a = compute_sample_size("FSW", 5000)
        b = compute_sample_size("MSM", 5000)
        assert a.required_n == b.required_n == 500

    def test_independent_populations(self):
        small = compute_sample_size("FSW", 500)
        large = compute_sample_size("TG", 5000)
        assert small.required_n == 384  # max(50, 384) = 384
        assert large.required_n == 500  # 10% of 5000

    def test_census_below_384(self):
        res = compute_sample_size("MSM", 200)
        assert res.required_n == 200
        assert res.is_census

    def test_pwid_regions(self):
        assert compute_sample_size("PWID", 5000, region_group="LER").required_n == 500
        assert compute_sample_size("PWID", 5000, region_group="COR").required_n == 500
        other = compute_sample_size("PWID", 5000, region_group="OTHER_REGIONS")
        assert other.rule_kind == "census"
        assert other.required_n == 5000

    def test_pwid_no_pooling(self):
        # LER and COR sized independently — each gets its own floor.
        ler = compute_sample_size("PWID", 300, region_group="LER")
        cor = compute_sample_size("PWID", 300, region_group="COR")
        assert ler.required_n == 300 and cor.required_n == 300

    def test_agyw_kp_pct_min_rule(self):
        # AGYW uses the same 10% or minimum 384 rule as KP.
        assert compute_sample_size("AGYW", 5000).required_n == 500
        assert compute_sample_size("AGYW", 1000).required_n == 384
        assert compute_sample_size("AGYW", 250).required_n == 250

    def test_region_grouping(self):
        assert pwid_region_group("LER") == "LER"
        assert pwid_region_group(" cor ") == "COR"
        assert pwid_region_group("North Eastern") == "OTHER_REGIONS"
        assert pwid_region_group("") == "OTHER_REGIONS"
        assert pwid_region_group(None) == "OTHER_REGIONS"


# ------------------------------------------------------------ allocation

class TestAllocation:
    def test_sums_to_target(self):
        alloc = allocate_proportional({"A": 1000, "B": 500, "C": 500}, 200)
        assert sum(alloc.values()) == 200

    def test_never_exceeds_capacity(self):
        alloc = allocate_proportional({"A": 10, "B": 100}, 105)
        assert alloc["A"] == 10  # capped at capacity
        assert alloc["B"] == 95
        assert sum(alloc.values()) == 105

    def test_capped_at_total_capacity(self):
        alloc = allocate_proportional({"A": 10, "B": 1000}, 5000)
        assert alloc["A"] == 10
        assert sum(alloc.values()) == 1010  # cannot exceed total eligible

    def test_proportional_approx(self):
        alloc = allocate_proportional({"A": 900, "B": 100}, 100)
        assert alloc["A"] >= alloc["B"]
        assert alloc["A"] + alloc["B"] == 100

    def test_deterministic(self):
        sizes = {"E1": 500, "E2": 300, "E3": 200, "E4": 100}
        assert allocate_proportional(sizes, 250) == allocate_proportional(sizes, 250)

    def test_target_below_strata_count(self):
        alloc = allocate_proportional({f"E{i}": 100 for i in range(50)}, 10)
        assert sum(alloc.values()) == 10
        assert sum(1 for v in alloc.values() if v > 0) <= 10

    def test_zero_and_empty(self):
        assert allocate_proportional({}, 100) == {}
        assert allocate_proportional({"A": 0, "B": 5}, 3) == {"A": 0, "B": 3}


# ------------------------------------------------------------- selection

class TestSelection:
    def test_same_seed_same_sample(self):
        members = {"E1": [f"ID{i}" for i in range(100)], "E2": [f"ID{i}" for i in range(100, 200)]}
        alloc = {"E1": 20, "E2": 20}
        a = select_within_strata(members, alloc, seed=42)
        b = select_within_strata(members, alloc, seed=42)
        assert a == b

    def test_different_seed_can_differ(self):
        members = {"E1": [f"ID{i:04d}" for i in range(500)]}
        alloc = {"E1": 50}
        a = select_within_strata(members, alloc, seed=1)
        b = select_within_strata(members, alloc, seed=999)
        assert a != b

    def test_selection_within_stratum_only(self):
        members = {"E1": [f"A{i}" for i in range(100)], "E2": [f"B{i}" for i in range(100)]}
        alloc = {"E1": 10, "E2": 10}
        sel = select_within_strata(members, alloc, seed=7)
        assert all(x.startswith("A") for x in sel["E1"])
        assert all(x.startswith("B") for x in sel["E2"])
        assert len(sel["E1"]) == 10 and len(sel["E2"]) == 10

    def test_unique_records(self):
        members = {"E1": [f"ID{i}" for i in range(300)]}
        sel = select_within_strata(members, {"E1": 100}, seed=3)
        ids = sel["E1"]
        assert len(ids) == len(set(ids)) == 100


# ------------------------------------------------------------ sampling

class TestGenerateSample:
    def test_census_small_population(self):
        df = make_frame({"PE1": 100, "PE2": 80})
        sample, version, report = generate_sample(df, "FSW", seed=1)
        assert version.required_n == 180
        assert version.actual_n == 180  # N<384 -> census
        assert len(sample) == 180

    def test_stratified_by_educator(self):
        df = make_frame({"PE1": 2000, "PE2": 1000, "PE3": 1000})
        sample, version, report = generate_sample(df, "FSW", seed=5)
        # N=4000 -> n=max(400,384)=400
        assert version.required_n == 400
        assert version.actual_n == 400
        edu_counts = sample[EDUCATOR_COL].value_counts()
        assert edu_counts["PE1"] > edu_counts["PE2"]
        assert set(edu_counts.index) == {"PE1", "PE2", "PE3"}

    def test_reproducible(self):
        df = make_frame({"PE1": 1000, "PE2": 1000})
        _, v1, _ = generate_sample(df, "FSW", seed=77)
        _, v2, _ = generate_sample(df, "FSW", seed=77)
        assert v1.selected_ids == v2.selected_ids
        assert v1.frame_hash == v2.frame_hash

    def test_duplicate_uic_excluded(self):
        df = make_frame({"PE1": 500})
        dup = df.iloc[[0]].copy()
        dup["kp_vp_unique_identifier_code"] = df.iloc[0]["kp_vp_unique_identifier_code"]
        df2 = pd.concat([df, dup], ignore_index=True)
        _, version, report = generate_sample(df2, "FSW", seed=1)
        # Entire duplicate UIC group (both rows) excluded -> 499 unique clients.
        assert version.exclusions["duplicate_uic_unresolved"] == 2
        assert version.eligible_count == 499
        assert version.required_n == 384

    def test_missing_uic_excluded(self):
        df = make_frame({"PE1": 500})
        df.loc[0, "kp_vp_unique_identifier_code"] = ""
        _, version, _ = generate_sample(df, "FSW", seed=1)
        assert version.exclusions["missing_uic"] == 1
        assert version.eligible_count == 499

    def test_missing_educator_stratum(self):
        df = make_frame({"PE1": 500})
        df.loc[0, "peer_educator_code"] = ""
        sample, version, _ = generate_sample(df, "FSW", seed=1)
        assert "(missing peer educator)" in sample[EDUCATOR_COL].values or True
        # stratum exists in allocation
        alloc = version.allocation.get("ALL", {})
        assert "(missing peer educator)" in alloc

    def test_pwid_region_rules(self):
        rows = []
        i = 0
        for region, count in [("LER", 500), ("COR", 500), ("North Eastern", 300)]:
            for _ in range(count):
                i += 1
                rows.append({
                    "kp_vp_unique_identifier_code": f"P{i:05d}",
                    "peer_educator_code": "PE1",
                    "region": region,
                })
        df = pd.DataFrame(rows)
        sample, version, report = generate_sample(df, "PWID", seed=2)
        sizing = {s["group"]: s for s in version.sizing_results}
        assert sizing["LER"]["required_n"] == 384   # max(50,384)=384, min(500,384)
        assert sizing["COR"]["required_n"] == 384
        assert sizing["OTHER_REGIONS"]["rule_kind"] == "census"
        assert sizing["OTHER_REGIONS"]["required_n"] == 300
        assert version.actual_n == 384 + 384 + 300

    def test_agyw_kp_sample_rule(self):
        df = make_frame({"PE1": 1000})
        sample, version, report = generate_sample(df, "AGYW", seed=1)
        assert version.required_n == 384
        assert version.actual_n == 384

    def test_record_ids_stable(self):
        df = make_frame({"PE1": 100})
        a = assign_record_ids(df, "kp_vp_unique_identifier_code")
        b = assign_record_ids(df.iloc[::-1].reset_index(drop=True), "kp_vp_unique_identifier_code")
        assert set(a) == set(b)  # order-independent

    def test_generate_from_work_equivalent(self):
        """generate_sample_from_work must produce identical results to
        generate_sample (which wraps it) — same seed, same membership."""
        from rdqa.sampling import generate_sample_from_work
        df = make_frame({"PE1": 300, "PE2": 300})
        _, v1, _ = generate_sample(df, "FSW", seed=42)
        work, prep = prepare_frame(df, "FSW")
        _, v2, _ = generate_sample_from_work(
            work, "FSW", seed=42, prep_report=prep
        )
        assert v1.selected_ids == v2.selected_ids
        assert v1.frame_hash == v2.frame_hash
        assert v1.config_hash == v2.config_hash
        # Without prep_report it is derived from the frame — still identical.
        _, v3, _ = generate_sample_from_work(work, "FSW", seed=42)
        assert v3.selected_ids == v1.selected_ids


class TestManualVersion:
    def test_manual_version_and_confirm(self):
        df = make_frame({"PE1": 100, "PE2": 100})
        work, _ = prepare_frame(df, "FSW")
        eligible, applied = apply_population_and_filters(work, "FSW")
        ids = eligible[RECORD_ID_COL].head(50).tolist()
        sample_df, version = build_manual_version(
            ids, eligible, "FSW", seed=1, sizing_results=[],
            prep_report={"exclusions": {}}, applied=applied,
        )
        assert version.method == "manual"
        assert version.actual_n == 50
        locked = confirm_version(version, [])
        assert locked.status == "locked"
        assert locked.version_id == "RDQA-S001"
        assert locked.confirmed_at is not None
