"""Unit tests for RDQA quarterly indicators and Excel export (Phase 1D/1E)."""

from __future__ import annotations

import pandas as pd
from openpyxl import load_workbook

from rdqa.export import build_rdqa_workbook, write_rdqa_workbook
from rdqa.fields import demographic_columns, resolve_column
from rdqa.indicators import (
    available_indicators,
    compute_indicator_results,
    results_to_frame,
)
from rdqa.sampling import (
    RECORD_ID_COL,
    apply_population_and_filters,
    prepare_frame,
)


def make_analyzed(n: int = 600, educators=("PE1", "PE2", "PE3")) -> pd.DataFrame:
    """Synthetic analyzed register with indicator flag columns."""
    rows = []
    for i in range(n):
        edu = educators[i % len(educators)]
        region = "LER" if i % 10 else "North Eastern"
        rows.append({
            "kp_vp_unique_identifier_code": f"U{i:05d}",
            "peer_educator_code": edu,
            "region": region,
            "county": "Test",
            "sr_name": "SR1",
            # Q1 flags (cols 1-3 family simulated by direct flags)
            "hts_q1": 1 if i % 3 == 0 else 0,
            "hts_q2": 1 if i % 4 == 0 else 0,
            "peereducation_q1": 1 if i % 2 == 0 else 0,
            "peereducation_q2": 0,
            "sti_screened_q1": 1 if i % 5 == 0 else 0,
            "sti_screened_q2": 0,
            "condoms_q1": 1 if i % 6 == 0 else 0,
            "condoms_q2": 0,
            "tb_screened_q1": 1 if i % 7 == 0 else 0,
            "tb_screened_q2": 0,
            "nsp_q1": 1 if i % 8 == 0 else 0,
            "nsp_q2": 0,
            "prep_q1": 1 if i % 9 == 0 else 0,
            "prep_q2": 0,
        })
    return pd.DataFrame(rows)


class TestFields:
    def test_resolve_columns(self):
        df = pd.DataFrame({"peer_educator_code": [1], "region": [1],
                           "Sub-County": [1], "Ward ": [1]})
        assert resolve_column(df, "peer_educator") == "peer_educator_code"
        assert resolve_column(df, "sub_county") == "Sub-County"
        assert resolve_column(df, "ward") == "Ward "

    def test_demographic_columns_stop_at_encounter(self):
        df = pd.DataFrame({c: [1] for c in [
            "kp_vp_unique_identifier_code", "county", "region", "sr_name",
            "age", "sex_m_f_", "received_peer_education_y_n_1", "hts_q1",
        ]})
        cols = demographic_columns(df)
        assert "received_peer_education_y_n_1" not in cols
        assert cols[0] == "kp_vp_unique_identifier_code"


class TestIndicators:
    def _setup(self, population="FSW"):
        analyzed = make_analyzed()
        work, _ = prepare_frame(analyzed, population)
        eligible, applied = apply_population_and_filters(work, population)
        return analyzed, work, eligible

    def test_nsp_pwid_only(self):
        assert "NSP" in available_indicators("PWID")
        assert "NSP" not in available_indicators("FSW")
        assert "NSP" not in available_indicators("FFX")

    def test_all_seven_available_kp(self):
        for p in ["FSW", "MSM", "TG", "PWID"]:
            assert set(available_indicators(p)) >= {"HTS", "HE", "STI", "CD", "TB", "PrEP"}

    def test_results_structure(self):
        _, work, eligible = self._setup()
        ids = set(eligible[RECORD_ID_COL].head(100))
        rows, warnings = compute_indicator_results(
            analyzed_df=work, population_frame=eligible, sample_ids=ids,
            population="FSW", uic_col="kp_vp_unique_identifier_code",
            region_col="region", indicators=["HTS"], periods=("Q1",),
        )
        assert warnings == []
        # 3 educators + (all) row
        educators = {r.peer_educator for r in rows}
        assert "(all)" in educators
        assert len(rows) == 4
        for r in rows:
            assert 0 <= r.verified <= r.reported or r.reported == 0

    def test_verified_within_sample_only(self):
        _, work, eligible = self._setup()
        # Sample = first 10 records only -> verified <= reported*small
        ids = set(eligible[RECORD_ID_COL].head(10))
        rows, _ = compute_indicator_results(
            analyzed_df=work, population_frame=eligible, sample_ids=ids,
            population="FSW", uic_col="kp_vp_unique_identifier_code",
            region_col="region", indicators=["HTS"], periods=("Q1",),
        )
        grand = [r for r in rows if r.peer_educator == "(all)"][0]
        # reported = full frame HTS Q1 positives; verified = only within 10 sampled
        assert grand.verified <= grand.reported
        assert grand.verified <= 10

    def test_pwid_census_regions_in_scope(self):
        # PWID: non-LER/COR regions are census -> verified == reported for them.
        analyzed = make_analyzed()
        analyzed["region"] = analyzed["region"].map(
            lambda r: "LER" if r == "LER" else "North Eastern"
        )
        work, _ = prepare_frame(analyzed, "PWID")
        eligible, _ = apply_population_and_filters(work, "PWID")
        # Empty sample -> only census regions verified.
        rows, _ = compute_indicator_results(
            analyzed_df=work, population_frame=eligible, sample_ids=set(),
            population="PWID", uic_col="kp_vp_unique_identifier_code",
            region_col="region", indicators=["HTS"], periods=("Q1",),
        )
        grand = [r for r in rows if r.peer_educator == "(all)"][0]
        # North Eastern = ~540 rows (i%10!=0 -> 540), hts_q1 flag i%3==0
        assert grand.verified > 0
        assert grand.verified < grand.reported  # LER part not verified (empty sample)

    def test_missing_flag_column_warns_not_fabricates(self):
        analyzed = make_analyzed().drop(columns=["hts_q1"])
        work, _ = prepare_frame(analyzed, "FSW")
        eligible, _ = apply_population_and_filters(work, "FSW")
        ids = set(eligible[RECORD_ID_COL].head(50))
        rows, warnings = compute_indicator_results(
            analyzed_df=work, population_frame=eligible, sample_ids=ids,
            population="FSW", uic_col="kp_vp_unique_identifier_code",
            region_col="region", indicators=["HTS"], periods=("Q1",),
        )
        assert any("hts_q1" in w for w in warnings)
        assert all(r.verified == 0 for r in rows)

    def test_results_to_frame_columns(self):
        df = results_to_frame([])
        assert list(df.columns) == [
            "Population", "Quarter", "Peer Educator", "Indicator",
            "Indicator Label", "Reported", "Verified", "Verification Rate",
            "Scope", "Notes",
        ]


class TestExport:
    def _version(self):
        from rdqa.sampling import SampleVersion
        return SampleVersion(
            version_id="RDQA-S001", population="FSW", method="auto",
            status="locked", created_at="2026-12-11T00:00:00+00:00",
            confirmed_at="2026-12-11T00:01:00+00:00", seed=42,
            algorithm_version="test", frame_hash="abc123", config_hash="cfg",
            eligible_count=500, required_n=384, actual_n=50,
            selected_ids=[f"ID{i}" for i in range(50)],
            allocation={"ALL": {"PE1": 30, "PE2": 20}},
            exclusions={"missing_uic": 2}, sizing_results=[],
            population_info={}, source_file_name="test.xlsx",
        )

    def test_workbook_sheets_and_content(self, tmp_path):
        analyzed = make_analyzed(50)
        work, _ = prepare_frame(analyzed, "FSW")
        eligible, _ = apply_population_and_filters(work, "FSW")
        sample = eligible.head(20).copy()
        version = self._version()
        rows, _ = compute_indicator_results(
            analyzed_df=work, population_frame=eligible,
            sample_ids=set(sample[RECORD_ID_COL]),
            population="FSW", uic_col="kp_vp_unique_identifier_code",
            region_col="region", indicators=["HTS"], periods=("Q1",),
        )
        out = write_rdqa_workbook(
            tmp_path / "rdqa.xlsx", sample, version, rows, {},
            {"Sample Version": "RDQA-S001"},
            display_columns=["kp_vp_unique_identifier_code", "peer_educator_code"],
        )
        wb = load_workbook(out)
        assert wb.sheetnames == [
            "Sampled Records", "Sampling Summary",
            "Quarterly Indicator Results", "Audit Metadata",
        ]
        ws1 = wb["Sampled Records"]
        assert ws1.max_row >= 21  # header + 20 rows
        ws3 = wb["Quarterly Indicator Results"]
        assert "GRAND TOTAL" in {c.value for row in ws3.iter_rows() for c in row}

    def test_build_workbook_in_memory(self):
        sample = pd.DataFrame({"a": [1, 2], "_rdqa_record_id": ["X", "Y"]})
        wb = build_rdqa_workbook(sample, self._version(), [], {}, {"k": "v"})
        assert "Sampled Records" in wb.sheetnames

    def test_sizing_results_with_list_notes_export(self, tmp_path):
        """Regression: sizing_results notes are lists — must serialize, not crash."""
        version = self._version()
        object.__setattr__(version, "sizing_results", [{
            "group": "ALL", "region_group": None, "eligible": 500,
            "required_n": 384, "rule_kind": "pct_min", "rule_text": "10% or minimum 384",
            "notes": ["Minimum 384 applied (10% = 50)."], "domain_note": "",
        }])
        sample = pd.DataFrame({"a": [1], "_rdqa_record_id": ["X"]})
        out = write_rdqa_workbook(
            tmp_path / "rdqa.xlsx", sample, version, [], {}, {"k": "v"},
        )
        wb = load_workbook(out)
        ws2 = wb["Sampling Summary"]
        texts = [str(c.value) for row in ws2.iter_rows() for c in row if c.value]
        assert any("Minimum 384 applied" in t for t in texts)
