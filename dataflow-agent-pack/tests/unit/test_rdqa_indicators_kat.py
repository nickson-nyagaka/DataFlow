"""Phase 3C: known-answer indicator validation.

Builds synthetic population/analytical frames with hand-set flag columns and
compares ``compute_indicator_results`` against expectations computed with
plain pandas operations (an independent path from the adapter internals).

Scenarios: multiple educators, PWID census-vs-sample regions, duplicate UICs,
Q1/Q2 separation, NSP population gating, zero-denominator rates, GRAND TOTAL
recomputation from aggregates.
"""

from __future__ import annotations

import pandas as pd
import pytest

from rdqa.indicators import (
    available_indicators,
    compute_indicator_results,
    results_to_frame,
)
from rdqa.sampling import EDUCATOR_COL, RECORD_ID_COL

FLAG_COLS = [
    "hts_q1", "hts_q2", "peereducation_q1", "peereducation_q2",
    "sti_screened_q1", "sti_screened_q2", "condoms_q1", "condoms_q2",
    "tb_screened_q1", "tb_screened_q2", "nsp_q1", "nsp_q2",
    "prep_q1", "prep_q2",
]


def _frames(rows: list[dict]) -> tuple[pd.DataFrame, pd.DataFrame]:
    """rows: {rid, edu, region, uic, <flag>: 0/1}. Returns (pop_frame, analyzed)."""
    pop_frame = pd.DataFrame({
        RECORD_ID_COL: [r["rid"] for r in rows],
        EDUCATOR_COL: [r["edu"] for r in rows],
    })
    data = {
        RECORD_ID_COL: [r["rid"] for r in rows],
        "uic": [r["uic"] for r in rows],
        "region": [r.get("region", "") for r in rows],
    }
    for f in FLAG_COLS:
        data[f] = [r.get(f, 0) for r in rows]
    return pop_frame, pd.DataFrame(data)


def _row(**kw):
    base = {"rid": "", "edu": "PE1", "region": "", "uic": ""}
    base.update(kw)
    return base


# NOTE: compute_indicator_results emits the grand-total row under the
# peer_educator value "(all)", which results_to_frame displays as-is; the
# export layer renames it to GRAND TOTAL. Tests address it via ALL.
ALL = "(all)"


def _get(rows_out, indicator, quarter, educator=ALL):
    for r in rows_out:
        if (r.indicator == indicator and r.quarter == quarter
                and r.peer_educator == educator):
            return r
    raise AssertionError(f"row not found: {indicator} {quarter} {educator}")


class TestKnownAnswerFSW:
    def _setup(self):
        rows = [
            _row(rid="R1", edu="PE1", uic="U1", hts_q1=1),
            _row(rid="R2", edu="PE1", uic="U2", hts_q1=1),
            _row(rid="R3", edu="PE1", uic="U3", hts_q1=0),
            _row(rid="R4", edu="PE2", uic="U4", hts_q1=1),
            _row(rid="R5", edu="PE2", uic="U5", hts_q1=0),
        ]
        pop, ana = _frames(rows)
        # Sample: one flagged client per educator.
        sample_ids = {"R1", "R4"}
        return pop, ana, sample_ids

    def test_reported_is_full_population_flagged(self):
        pop, ana, ids = self._setup()
        rows, warns = compute_indicator_results(
            ana, pop, ids, "FSW", uic_col="uic", region_col="region",
            indicators=["HTS"], periods=("Q1",))
        gt = _get(rows, "HTS", "Q1")
        # Reported = unique UICs flagged in the WHOLE eligible frame: U1,U2,U4.
        assert gt.reported == 3
        assert gt.peer_educator == ALL

    def test_verified_is_flagged_within_sample(self):
        pop, ana, ids = self._setup()
        rows, _ = compute_indicator_results(
            ana, pop, ids, "FSW", uic_col="uic", region_col="region",
            indicators=["HTS"], periods=("Q1",))
        gt = _get(rows, "HTS", "Q1")
        # Verified = flagged AND in sample: U1 (R1), U4 (R4). U2 flagged but
        # not sampled -> not verified.
        assert gt.verified == 2
        assert gt.verification_rate == pytest.approx(2 / 3)

    def test_per_educator_breakdown(self):
        pop, ana, ids = self._setup()
        rows, _ = compute_indicator_results(
            ana, pop, ids, "FSW", uic_col="uic", region_col="region",
            indicators=["HTS"], periods=("Q1",))
        pe1 = _get(rows, "HTS", "Q1", educator="PE1")
        pe2 = _get(rows, "HTS", "Q1", educator="PE2")
        # PE1: reported U1,U2 = 2; verified U1 = 1.
        assert (pe1.reported, pe1.verified) == (2, 1)
        # PE2: reported U4 = 1; verified U4 = 1.
        assert (pe2.reported, pe2.verified) == (1, 1)

    def test_grand_total_rate_recomputed_not_averaged(self):
        pop, ana, ids = self._setup()
        rows, _ = compute_indicator_results(
            ana, pop, ids, "FSW", uic_col="uic", region_col="region",
            indicators=["HTS"], periods=("Q1",))
        gt = _get(rows, "HTS", "Q1")
        # 2/3 aggregate — NOT the mean of educator rates (0.5 and 1.0 -> 0.75).
        assert gt.verification_rate == pytest.approx(2 / 3)


class TestKnownAnswerPWIDRegions:
    def test_census_region_verified_without_sample(self):
        rows = [
            # LER -> sample scope
            _row(rid="L1", edu="PE1", region="LER", uic="UL1", nsp_q1=1),
            _row(rid="L2", edu="PE1", region="LER", uic="UL2", nsp_q1=1),
            # OTHER region -> census scope
            _row(rid="O1", edu="PE2", region="North Eastern", uic="UO1", nsp_q1=1),
            _row(rid="O2", edu="PE2", region="North Eastern", uic="UO2", nsp_q1=1),
        ]
        pop, ana = _frames(rows)
        # Sample contains only the two LER records; census region NOT sampled.
        sample_ids = {"L1", "L2"}
        out, _ = compute_indicator_results(
            ana, pop, sample_ids, "PWID", uic_col="uic", region_col="region",
            indicators=["NSP"], periods=("Q1",))
        gt = _get(out, "NSP", "Q1")
        # Reported: all 4 flagged. Verified: L1,L2 (sampled) + O1,O2 (census) = 4.
        assert gt.reported == 4
        assert gt.verified == 4
        assert gt.verification_rate == pytest.approx(1.0)
        assert gt.scope == "sample"  # registry scope label; census handled by mask

    def test_ler_unsampled_flagged_not_verified(self):
        rows = [
            _row(rid="L1", edu="PE1", region="LER", uic="UL1", nsp_q1=1),
            _row(rid="L2", edu="PE1", region="LER", uic="UL2", nsp_q1=1),
        ]
        pop, ana = _frames(rows)
        out, _ = compute_indicator_results(
            ana, pop, set(), "PWID", uic_col="uic", region_col="region",
            indicators=["NSP"], periods=("Q1",))
        gt = _get(out, "NSP", "Q1")
        assert gt.reported == 2
        assert gt.verified == 0  # LER is sample-scope; empty sample -> 0 verified
        assert gt.verification_rate is None or gt.verification_rate == 0


class TestKnownAnswerGrainAndQuarters:
    def test_duplicate_uic_counts_once(self):
        rows = [
            # Same UIC, two encounter rows (different months/blocks).
            _row(rid="R1", edu="PE1", uic="U1", hts_q1=1),
            _row(rid="R2", edu="PE1", uic="U1", hts_q1=1),
            _row(rid="R3", edu="PE1", uic="U2", hts_q1=1),
        ]
        pop, ana = _frames(rows)
        out, _ = compute_indicator_results(
            ana, pop, {"R1", "R2", "R3"}, "FSW", uic_col="uic",
            region_col="region", indicators=["HTS"], periods=("Q1",))
        gt = _get(out, "HTS", "Q1")
        # U1 duplicated across rows -> unique-client grain: 2 not 3.
        assert gt.reported == 2
        assert gt.verified == 2

    def test_quarters_are_independent(self):
        rows = [
            _row(rid="R1", edu="PE1", uic="U1", hts_q1=1, hts_q2=0),
            _row(rid="R2", edu="PE1", uic="U2", hts_q1=0, hts_q2=1),
        ]
        pop, ana = _frames(rows)
        out, _ = compute_indicator_results(
            ana, pop, {"R1", "R2"}, "FSW", uic_col="uic", region_col="region",
            indicators=["HTS"], periods=("Q1", "Q2"))
        q1 = _get(out, "HTS", "Q1")
        q2 = _get(out, "HTS", "Q2")
        assert (q1.reported, q1.verified) == (1, 1)   # only U1 in Q1
        assert (q2.reported, q2.verified) == (1, 1)   # only U2 in Q2

    def test_zero_denominator_rate_is_none(self):
        rows = [_row(rid="R1", edu="PE1", uic="U1", hts_q1=0)]
        pop, ana = _frames(rows)
        out, _ = compute_indicator_results(
            ana, pop, {"R1"}, "FSW", uic_col="uic", region_col="region",
            indicators=["HTS"], periods=("Q1",))
        gt = _get(out, "HTS", "Q1")
        assert gt.reported == 0 and gt.verified == 0
        assert gt.verification_rate is None

    def test_nsp_gated_to_pwid(self):
        assert "NSP" in available_indicators("PWID")
        assert "NSP" not in available_indicators("FSW")
        assert "NSP" not in available_indicators("MSM")
        rows = [_row(rid="R1", edu="PE1", uic="U1", nsp_q1=1)]
        pop, ana = _frames(rows)
        out, warns = compute_indicator_results(
            ana, pop, {"R1"}, "FSW", uic_col="uic", region_col="region",
            indicators=["NSP"], periods=("Q1",))
        assert out == []
        assert any("not applicable" in w for w in warns)

    def test_results_to_frame_columns(self):
        rows = [_row(rid="R1", edu="PE1", uic="U1", hts_q1=1)]
        pop, ana = _frames(rows)
        out, _ = compute_indicator_results(
            ana, pop, {"R1"}, "FSW", uic_col="uic", region_col="region",
            indicators=["HTS"], periods=("Q1",))
        df = results_to_frame(out)
        assert list(df.columns) == [
            "Population", "Quarter", "Peer Educator", "Indicator",
            "Indicator Label", "Reported", "Verified", "Verification Rate",
            "Scope", "Notes",
        ]
