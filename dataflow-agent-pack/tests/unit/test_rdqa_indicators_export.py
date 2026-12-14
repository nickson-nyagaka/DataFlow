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

    def test_agyw_semestral_indicators_from_ayp_engine(self):
        """AGYW uses semestral ('SEM') period and AYP.core.indicators columns."""
        from AYP.core.indicators import calculate_int_tracker_indicators
        from rdqa.indicators import available_indicators, available_periods

        assert available_periods("AGYW") == ["SEM"]
        assert available_periods("TG") == ["Q1", "Q2"]
        agyw_inds = available_indicators("AGYW")
        assert "DefinedPackage" in agyw_inds and "SRH" in agyw_inds and "NSP" not in agyw_inds

        raw = pd.DataFrame([
            {
                "uic": "A1", "sub_county": "SC1", "pe_name": "Jane Doe",
                "prep_status": "N- new", "tested_for_hiv": "Yes", "hiv_results": "Negative",
                "art_initiated": "", "provided_with_peer_education": "Yes",
                "provided_other_srh_information": "Yes", "counseling_on_safe_behaviour": "Yes",
                "sti_screening": "Yes", "tb_screened": "Yes", "risk_assesment": "Yes",
                "number_of_condoms_issued": 10,
            },
            {
                "uic": "A2", "sub_county": "SC1", "pe_name": "Jane Doe",
                "prep_status": "", "tested_for_hiv": "Yes", "hiv_results": "Positive",
                "art_initiated": "Yes", "provided_with_peer_education": "Yes",
                "provided_other_srh_information": "No", "counseling_on_safe_behaviour": "No",
                "sti_screening": "No", "tb_screened": "No", "risk_assesment": "No",
                "number_of_condoms_issued": 0,
            },
        ])
        ind_df = calculate_int_tracker_indicators(raw)
        work, _ = prepare_frame(ind_df, "AGYW")
        rows, warns = compute_indicator_results(
            analyzed_df=work,
            population_frame=work,
            sample_ids=set(work["_rdqa_record_id"]),
            population="AGYW",
            uic_col="uic",
            region_col=None,
            indicators=agyw_inds,
            periods=("SEM",),
            educator_col="pe_name",
        )
        assert not warns
        by_ind = {r.indicator: r.reported for r in rows if r.peer_educator == "Jane Doe"}
        assert by_ind["HTS"] == 2
        assert by_ind["TestedPositive"] == 1
        assert by_ind["New_ART"] == 1
        assert by_ind["PrEP"] == 1
        assert by_ind["CD"] == 1
        assert by_ind["DefinedPackage"] == 1

    def test_fill_rdqa_template_kp_and_agyw_and_master_zip(self, tmp_path):
        """fill_rdqa_template writes KP Q1/Q2 & AGYW SEM (Col E & I), clears metadata, preserves formulas."""
        import zipfile

        from rdqa.export import (
            DEFAULT_RDQA_TEMPLATE,
            build_master_rdqa_zip,
            fill_rdqa_template,
            write_indicator_pivot_workbook,
        )
        from rdqa.indicators import IndicatorRow

        if not DEFAULT_RDQA_TEMPLATE.is_file():
            return

        tg_rows = [
            IndicatorRow("TG", "Q1", "PE A", "STI", "STI", 40, 40, 1.0, "sample"),
            IndicatorRow("TG", "Q1", "PE B", "STI", "STI", 35, 35, 1.0, "sample"),
            IndicatorRow("TG", "Q2", "PE A", "STI", "STI", 12, 12, 1.0, "sample"),
            IndicatorRow("TG", "Q1", "PE A", "HTS", "HTS", 50, 50, 1.0, "sample"),
            IndicatorRow("TG", "Q1", "(all)", "STI", "STI", 999, 75, 0.08, "sample"),
        ]
        agyw_rows = [
            IndicatorRow("AGYW", "SEM", "Jane", "HE", "HE", 120, 120, 1.0, "sample"),
            IndicatorRow("AGYW", "SEM", "Mary", "HE", "HE", 80, 80, 1.0, "sample"),
            IndicatorRow("AGYW", "SEM", "Jane", "CD", "CD", 45, 45, 1.0, "sample"),
            IndicatorRow("AGYW", "SEM", "Jane", "HTS", "HTS", 110, 110, 1.0, "sample"),
            IndicatorRow("AGYW", "SEM", "(all)", "HE", "HE", 5000, 200, 0.04, "sample"),
        ]

        out_tpl = tmp_path / "RDQA_Template_Filled.xlsx"
        fill_rdqa_template(out_tpl, {"TG": tg_rows, "AGYW": agyw_rows})
        wb = load_workbook(out_tpl, data_only=False)
        ws = wb["Data Verfication"]

        # Existing template metadata & percentage formulas preserved untouched
        orig_wb = load_workbook(DEFAULT_RDQA_TEMPLATE, data_only=False)
        assert ws["D1"].value == orig_wb["Data Verfication"]["D1"].value
        assert str(ws.cell(50, 6).value).startswith("=")
        # TG STI = row 50 -> Col E (Q1) = 40+35=75 (not 999), Col I (Q2) = 12
        assert ws.cell(50, 5).value == 75
        assert ws.cell(50, 9).value == 12
        # TG HTS = row 54 -> Col E (Q1) = 50
        assert ws.cell(54, 5).value == 50
        # AGYW HE = row 71 -> Col E & Col I both = 120+80=200
        assert ws.cell(71, 5).value == 200
        assert ws.cell(71, 9).value == 200
        # AGYW CD = row 72 -> Col E & Col I both = 45
        assert ws.cell(72, 5).value == 45
        assert ws.cell(72, 9).value == 45
        # AGYW HTS = row 75 -> Col E & Col I both = 110
        assert ws.cell(75, 5).value == 110
        assert ws.cell(75, 9).value == 110
        # Percentage formulas intact
        assert str(ws.cell(50, 6).value).startswith("=")

        # Master ZIP package combines filled template + per-module indicator workbooks
        tg_ind_xlsx = write_indicator_pivot_workbook(tmp_path / "tg_ind.xlsx", tg_rows, "TG")
        agyw_ind_xlsx = write_indicator_pivot_workbook(tmp_path / "agyw_ind.xlsx", agyw_rows, "AGYW")
        zip_out = build_master_rdqa_zip(
            tmp_path / "master.zip",
            {
                "TG": {"indicator_rows": tg_rows, "indicator_workbook_path": tg_ind_xlsx},
                "AGYW": {"indicator_rows": agyw_rows, "indicator_workbook_path": agyw_ind_xlsx},
            },
        )
        with zipfile.ZipFile(zip_out) as zf:
            names = set(zf.namelist())
            assert "RDQA_Template_Filled.xlsx" in names
            assert "TG/TG_Indicator_Results.xlsx" in names
            assert "AGYW/AGYW_Indicator_Results.xlsx" in names

    def test_full_dataset_100pct_indicators_and_template_overlay(self, tmp_path):
        """PrEP, TestedPositive, New_ART, and unique peer_educator_code use 100% of uploaded dataset."""
        from rdqa.export import DEFAULT_RDQA_TEMPLATE, fill_rdqa_template
        from rdqa.indicators import compute_full_dataset_indicators

        df = pd.DataFrame([
            {"kp_vp_unique_identifier_code": "U1", "peer_educator_code": "PE01", "prep_q1": 1, "prep_q2": 0, "hts_Positive_q1": 1, "hts_Positive_q2": 0, "Positive_art": 1, "Positive_art_q2": 0},
            {"kp_vp_unique_identifier_code": "U2", "peer_educator_code": "PE01", "prep_q1": 1, "prep_q2": 0, "hts_Positive_q1": 0, "hts_Positive_q2": 0, "Positive_art": 0, "Positive_art_q2": 0},
            {"kp_vp_unique_identifier_code": "U3", "peer_educator_code": "PE02", "prep_q1": 0, "prep_q2": 0, "hts_Positive_q1": 1, "hts_Positive_q2": 0, "Positive_art": 0, "Positive_art_q2": 0},
            {"kp_vp_unique_identifier_code": "U4", "peer_educator_code": "PE03", "prep_q1": 1, "prep_q2": 0, "hts_Positive_q1": 0, "hts_Positive_q2": 0, "Positive_art": 0, "Positive_art_q2": 0},
        ])
        totals, tbl = compute_full_dataset_indicators(df, "TG")
        assert totals[("PrEP", "Q1")] == 3
        assert totals[("TestedPositive", "Q1")] == 2
        assert totals[("New_ART", "Q1")] == 1
        assert totals[("PEsEngaged", "Q1")] == 3
        assert totals[("PEsEngaged", "Q2")] == 0  # no Q2 data
        assert len(tbl) == 4

        if DEFAULT_RDQA_TEMPLATE.is_file():
            out = tmp_path / "tpl_full.xlsx"
            fill_rdqa_template(out, {}, module_full_indicators={"TG": totals})
            wb = load_workbook(out, data_only=False)
            ws = wb["Data Verfication"]
            assert ws.cell(58, 5).value == 3  # TG PrEP Q1
            assert ws.cell(56, 5).value == 2  # TG TestedPositive Q1
            assert ws.cell(57, 5).value == 1  # TG Positive Linked Q1
            assert ws.cell(62, 5).value == 3  # TG PEs Engaged Q1

    def test_agyw_standardized_pe_name_deduplication(self):
        """AGYW merges case, punctuation, word-order, and typo PE name variants within subcounty."""
        from rdqa.indicators import count_standardized_unique_pes

        df = pd.DataFrame([
            {"sub_county": "KITUTU CHACHE SOUTH", "pe_name": "ALLENETE MORAA"},
            {"sub_county": "KITUTU CHACHE SOUTH", "pe_name": "ALLENETTE MORAA"},
            {"sub_county": "KITUTU CHACHE SOUTH", "pe_name": "ALLNETE MORAA"},
            {"sub_county": "KITUTU CHACHE SOUTH", "pe_name": "ALNETTE MORAA"},
            {"sub_county": "BOMACHOGE BORABU", "pe_name": "OMBEO REBECCAH"},
            {"sub_county": "BOMACHOGE BORABU", "pe_name": "REBECCAH OMBEO"},
            {"sub_county": "KITUTU CHACHE SOUTH", "pe_name": "DINAH MORANG'A"},
            {"sub_county": "KITUTU CHACHE SOUTH", "pe_name": "DINNAH MORANGA"},
            {"sub_county": "BOBASI", "pe_name": "JANE WANJIKU"},
        ])
        cnt, merged = count_standardized_unique_pes(df, "pe_name", subcounty_col="sub_county")
        # 9 raw strings collapse into 4 unique canonical PEs
        assert cnt == 4
        assert len(merged) == 3

    def test_rdqa_template_header_metadata_and_partner_filename(self, tmp_path):
        """rdqa_template_filename names file RDQA_<Partner>.xlsx and validates strict Region/Period format."""
        from rdqa.export import (
            DEFAULT_RDQA_TEMPLATE,
            RDQA_PERIOD_OPTIONS,
            RDQA_REGION_OPTIONS,
            fill_rdqa_template,
            rdqa_template_filename,
            validate_rdqa_header_metadata,
        )

        assert RDQA_REGION_OPTIONS == (
            "West Kenya Region",
            "North Rift Region",
            "North Eastern Region",
            "Coast Region",
            "Lower Eastern Region",
        )
        assert RDQA_PERIOD_OPTIONS == (
            "Jul-Dec 2026",
            "Jan-Jun 2027",
            "Jul-Dec 2027",
        )

        assert rdqa_template_filename("HWWK") == "RDQA_HWWK.xlsx"
        assert rdqa_template_filename("KRCS Coast") == "RDQA_KRCS_Coast.xlsx"
        valid_meta = {
            "region": "North Eastern Region",
            "implementing_partner": "HWWK",
            "rdqa_period": "Jan-Jun 2026",
            "county": "Nakuru",
        }
        assert validate_rdqa_header_metadata(valid_meta) == []
        for reg in (
            "West Kenya Region",
            "North Rift Region",
            "North Eastern Region",
            "Coast Region",
            "Lower Eastern Region",
        ):
            assert validate_rdqa_header_metadata({**valid_meta, "region": reg}) == []
        # Reject invalid Region / Period formats
        bad_region = {**valid_meta, "region": "north eastern"}
        assert any("Region" in e for e in validate_rdqa_header_metadata(bad_region))
        bad_period = {**valid_meta, "rdqa_period": "January - June 2026"}
        assert any("RDQA Period" in e for e in validate_rdqa_header_metadata(bad_period))

        if not DEFAULT_RDQA_TEMPLATE.is_file():
            return
        out = tmp_path / rdqa_template_filename(valid_meta["implementing_partner"])
        fill_rdqa_template(out, {}, header_metadata=valid_meta)
        wb = load_workbook(out, data_only=False)
        ws = wb["Data Verfication"]
        assert ws["D1"].value == "North Eastern Region"
        assert ws["D2"].value == "HWWK"
        assert ws["H1"].value == "Jan-Jun 2026"
        assert ws["H2"].value == "Nakuru"
        assert wb["Data Sources"]["D2"].value == "HWWK"
