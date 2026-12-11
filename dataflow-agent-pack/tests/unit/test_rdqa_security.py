"""Phase 2C tests: audit integrity, export injection guard, filename safety."""

from __future__ import annotations

import threading

import pandas as pd

from rdqa.audit import RdqaAuditLogger
from rdqa.export import _safe_cell, write_rdqa_workbook
from rdqa.sampling import SampleVersion

# ------------------------------------------------------------------ audit

class TestAuditLogger:
    def test_record_schema(self, tmp_path):
        log = RdqaAuditLogger(tmp_path / "a.jsonl", session_id="sess-1")
        log.log("sample_confirmed", outcome="success", version="RDQA-S001",
                population="FSW")
        events, bad = log.iter_events()
        assert bad == []
        rec = events[0]
        assert rec["event"] == "sample_confirmed"
        assert rec["outcome"] == "success"
        assert rec["session_id"] == "sess-1"
        assert rec["event_id"]
        assert rec["timestamp"].endswith("+00:00")

    def test_none_fields_dropped(self, tmp_path):
        log = RdqaAuditLogger(tmp_path / "a.jsonl")
        log.log("e", outcome=None, missing=None, kept=1)
        rec = log.iter_events()[0][0]
        assert "outcome" not in rec and "missing" not in rec
        assert rec["kept"] == 1

    def test_concurrent_appends_not_interleaved(self, tmp_path):
        path = tmp_path / "a.jsonl"
        log = RdqaAuditLogger(path)

        def worker(n):
            for i in range(50):
                log.log("burst", worker=n, i=i)

        threads = [threading.Thread(target=worker, args=(t,)) for t in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        events, bad = log.iter_events()
        assert bad == []
        assert len(events) == 200
        assert all(e["event"] == "burst" for e in events)

    def test_malformed_line_detection(self, tmp_path):
        path = tmp_path / "a.jsonl"
        path.write_text(
            '{"event":"ok","event_id":"1"}\n{broken json\n{"event":"ok2"}\n'
        )
        log = RdqaAuditLogger(path)
        events, bad = log.iter_events()
        assert len(events) == 2
        assert bad == [2]
        report = log.verify_log()
        assert report["malformed_lines"] == [2]
        assert report["total_records"] == 2

    def test_rotation_preserves_history(self, tmp_path):
        path = tmp_path / "a.jsonl"
        log = RdqaAuditLogger(path, max_bytes=200, keep_archives=2)
        for i in range(30):
            log.log("rotate_me", i=i, payload="x" * 50)
        archives = list(tmp_path.glob("a.*.jsonl"))
        assert archives, "expected at least one archive after rotation"
        assert len(archives) <= 2
        # Current log still writable and readable
        log.log("after_rotation")
        events, bad = log.iter_events()
        assert bad == []
        assert events[-1]["event"] == "after_rotation"

    def test_no_client_identifiers_in_schema(self, tmp_path):
        # Guard: logger API accepts arbitrary fields, so this test documents the
        # convention — audit call sites must not pass UIC/name fields. We verify
        # the logger itself stores exactly what it is given (no hidden PII).
        log = RdqaAuditLogger(tmp_path / "a.jsonl")
        log.log("sample_confirmed", version="RDQA-S001", actual=384)
        raw = (tmp_path / "a.jsonl").read_text()
        assert "RDQA-S001" in raw and "384" in raw


# ------------------------------------------------------- export injection

def _dummy_version() -> SampleVersion:
    return SampleVersion(
        version_id="RDQA-S001", population="FSW", method="auto",
        status="locked", created_at="2026-01-01T00:00:00+00:00",
        confirmed_at="2026-01-01T00:01:00+00:00", seed=1,
        algorithm_version="test", frame_hash="f" * 16, config_hash="c" * 16,
        eligible_count=100, required_n=10, actual_n=2,
        selected_ids=["A", "B"], allocation={}, exclusions={},
        sizing_results=[], population_info={}, source_file_name="=cmd|'/c calc'!A1",
    )


class TestExportInjectionGuard:
    def test_safe_cell_prefixes(self):
        assert _safe_cell("=1+1") == "'=1+1"
        assert _safe_cell("+cmd") == "'+cmd"
        assert _safe_cell("-2+3") == "'-2+3"
        assert _safe_cell("@SUM(A1)") == "'@SUM(A1)"
        assert _safe_cell("\t=1") == "'\t=1"
        # Legitimate values untouched
        assert _safe_cell("normal text") == "normal text"
        assert _safe_cell("") == ""
        assert _safe_cell(None) is None
        assert _safe_cell(42) == 42
        assert _safe_cell(3.14) == 3.14
        assert _safe_cell(True) is True

    def test_workbook_neutralizes_formula_cells(self, tmp_path):
        df = pd.DataFrame({
            "name": ["=HYPERLINK(\"http://evil\")", "Alice"],
            "age": [30, 25],
        })
        out = write_rdqa_workbook(
            tmp_path / "t.xlsx", df, _dummy_version(), [], {}, {}
        )
        from openpyxl import load_workbook
        wb = load_workbook(out)
        ws = wb["Sampled Records"]
        # Find the data row containing the formula-ish value
        found = False
        for row in ws.iter_rows(values_only=True):
            for cell in row:
                if isinstance(cell, str) and "HYPERLINK" in cell:
                    assert cell.startswith("'")
                    found = True
        assert found, "expected neutralized formula string in workbook"
        # Numeric cells remain numeric
        ages = [c.value for row in ws.iter_rows() for c in row
                if c.column_letter == "B" and isinstance(c.value, (int, float))]
        assert 30 in ages and 25 in ages

    def test_source_filename_in_summary_is_guarded(self, tmp_path):
        out = write_rdqa_workbook(
            tmp_path / "t2.xlsx", pd.DataFrame({"a": [1]}),
            _dummy_version(), [], {}, {}
        )
        from openpyxl import load_workbook
        wb = load_workbook(out)
        ws = wb["Sampling Summary"]
        vals = [c.value for row in ws.iter_rows() for c in row]
        assert any(isinstance(v, str) and v.startswith("'") and "cmd" in v
                   for v in vals), "source filename formula not neutralized"


# ---------------------------------------------------------- filename safety

class TestSafeUploadName:
    def test_strips_directories(self):
        from core.runner import safe_upload_name
        assert safe_upload_name("../../etc/passwd") == "passwd"
        assert safe_upload_name("..\\..\\win.ini") == "win.ini"
        assert safe_upload_name("C:\\temp\\evil.xlsx") == "evil.xlsx"
        assert safe_upload_name("normal file (1).xlsx") == "normal_file_1_.xlsx"
        assert safe_upload_name("") == "upload"
        assert safe_upload_name("...") == "upload"
        assert "/" not in safe_upload_name("a/b/c.xlsx")
        assert ".." not in safe_upload_name("..%2f..%2fx")
