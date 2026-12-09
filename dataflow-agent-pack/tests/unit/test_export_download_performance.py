"""Regression tests verifying deferred export downloads and Power BI fragment isolation."""

from __future__ import annotations

import ast
import builtins
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest
from streamlit.runtime.media_file_manager import MediaFileManager
from streamlit.runtime.memory_media_file_storage import MemoryMediaFileStorage
from streamlit.testing.v1 import AppTest

from core.workflow_manager import WorkflowStage
from ui.download_helpers import (
    XLSX_MIME,
    ZIP_MIME,
    deferred_file_reader,
    existing_file_path,
    format_file_size,
)

_ROOT = Path(__file__).resolve().parents[2]


def _make_mock_kvp_result(export_files: dict[str, Path]) -> SimpleNamespace:
    reg = pd.DataFrame(
        {
            "uic": ["UIC001", "UIC002"],
            "region": ["Nairobi", "Nairobi"],
            "county": ["Nairobi", "Nairobi"],
            "sr_name": ["SR-A", "SR-A"],
            "typology": ["FSW", "FSW"],
            "age": [22, 26],
            "sex": ["F", "F"],
            "hts_q1": [1, 0],
            "hts_q2": [0, 1],
            "hts_sem": [1, 1],
            "hiv_status": ["Negative", "Positive"],
        }
    )
    summary_df = pd.DataFrame(
        {
            "Region": ["Nairobi"],
            "County": ["Nairobi"],
            "SR_Name": ["SR-A"],
            "TotalCohort": [2],
            "HTS_SEM": [2],
        }
    )
    kpi_df = pd.DataFrame(
        {
            "Typology": ["FSW"],
            "Age_Group": ["20-24"],
            "Count": [2],
        }
    )
    dqa_results = SimpleNamespace(
        has_critical=False,
        severity_counts={"Critical": 0, "Major": 0, "Minor": 0},
        total_exceptions=0,
        exceptions_df=pd.DataFrame(),
        get_critical_counts=lambda: {},
    )
    return SimpleNamespace(
        population="FSW",
        period_mode="SEM",
        input_file_hash="hash_kvp_perf_001",
        config_hash="cfg_kvp_perf_001",
        cleaned_register=reg,
        cleaned_kplhiv=reg.iloc[1:2].copy(),
        summary_df=summary_df,
        kpi_df=kpi_df,
        display_analytics={"total_cohort": 2, "typology_breakdown": []},
        package_paths={k: str(v) for k, v in export_files.items()},
        dqa_results=dqa_results,
        total_cohort=2,
        active_kplhiv=1,
    )


def _make_mock_agyw_result(export_files: dict[str, Path]) -> SimpleNamespace:
    reg = pd.DataFrame(
        {
            "uic": ["AYP001", "AYP002"],
            "county": ["Mombasa", "Mombasa"],
            "sr_name": ["SR-B", "SR-B"],
            "region": ["Coast", "Coast"],
            "age": [17, 21],
        }
    )
    return SimpleNamespace(
        cleaned_register=reg,
        cleaned_kplhiv=reg.iloc[0:1].copy(),
        cleaned_int_tracker=reg,
        flat_summary_df=pd.DataFrame({"county": ["Mombasa"], "TotalCohort": [2]}),
        package_paths=export_files,
        dqa_results=SimpleNamespace(has_critical=False, total_exceptions=0),
        period_mode="SEM",
        total_cohort=2,
        int_tracker_hash="hash_agyw_perf_001",
        source_file_hash="hash_agyw_perf_001",
        config_hash="cfg_agyw_perf_001",
        summary_df=pd.DataFrame({"county": ["Mombasa"], "TotalCohort": [2]}),
    )


def _track_reads_under(root_dir: Path, monkeypatch: pytest.MonkeyPatch) -> list[Path]:
    """Record any ``Path.read_bytes`` or ``open()`` access inside ``root_dir``."""
    reads: list[Path] = []
    target_root = root_dir.resolve()
    orig_read_bytes = Path.read_bytes
    orig_open = builtins.open

    def _is_under_root(path_obj: object) -> Path | None:
        if isinstance(path_obj, (str, Path)):
            resolved = Path(path_obj).resolve()
            if resolved == target_root or target_root in resolved.parents:
                return resolved
        return None

    def _spy_read_bytes(self: Path) -> bytes:
        matched = _is_under_root(self)
        if matched is not None:
            reads.append(matched)
        return orig_read_bytes(self)

    def _spy_open(file, mode="r", *args, **kwargs):
        matched = _is_under_root(file)
        if matched is not None and ("r" in mode or "+" in mode):
            reads.append(matched)
        return orig_open(file, mode, *args, **kwargs)

    monkeypatch.setattr(Path, "read_bytes", _spy_read_bytes)
    monkeypatch.setattr(builtins, "open", _spy_open)
    return reads


def test_deferred_file_reader_reads_lazily_and_releases_handle(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Creating a deferred reader must not open or read disk; clicking reads & closes handle."""
    artifact = tmp_path / "large_master.xlsx"
    payload = b"PK\x03\x04SYNTHETIC_MASTER_WORKBOOK_BYTES" * 1024
    artifact.write_bytes(payload)

    reads = _track_reads_under(tmp_path, monkeypatch)
    reader = deferred_file_reader(artifact)
    assert reads == []

    loaded = reader()
    assert loaded == payload
    assert reads == [artifact.resolve()]

    # Handle must already be closed on Windows so deletion succeeds immediately.
    artifact.unlink()
    assert not artifact.exists()
    with pytest.raises(FileNotFoundError):
        reader()


def test_format_file_size_uses_stat_only(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """File size labels must rely purely on stat() without opening files."""
    small = tmp_path / "small.bin"
    medium = tmp_path / "medium.bin"
    large = tmp_path / "large.bin"
    small.write_bytes(b"a" * 500)
    medium.write_bytes(b"b" * 2048)
    large.write_bytes(b"c" * (2 * 1024 * 1024))

    reads = _track_reads_under(tmp_path, monkeypatch)
    assert format_file_size(small) == "500 B"
    assert format_file_size(medium) == "2.0 KB"
    assert format_file_size(large) == "2.0 MB"
    assert format_file_size(tmp_path / "missing.bin") == ""
    assert format_file_size(None) == ""
    assert existing_file_path(small) == small
    assert existing_file_path(tmp_path / "missing.bin") is None
    assert reads == []


def test_media_file_manager_execute_deferred_reads_only_requested_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Streamlit MediaFileManager reads only the specific file whose deferred ID is executed."""
    master = tmp_path / "DATAFLOW_Master_CONSOLIDATED_SEM.xlsx"
    bundle = tmp_path / "DATAFLOW_Package_CONSOLIDATED_SEM.zip"
    master_bytes = b"MASTER_XLSX_CONTENT"
    bundle_bytes = b"ZIP_ARCHIVE_CONTENT"
    master.write_bytes(master_bytes)
    bundle.write_bytes(bundle_bytes)

    reads = _track_reads_under(tmp_path, monkeypatch)
    storage = MemoryMediaFileStorage("/_stcore/media")
    mgr = MediaFileManager(storage)
    monkeypatch.setattr(
        "streamlit.runtime.media_file_manager._get_session_id",
        lambda: "test-session-1",
    )

    master_id = mgr.add_deferred(
        deferred_file_reader(master),
        XLSX_MIME,
        "coord-master",
        file_name=master.name,
        element_id="elem-master",
    )
    _zip_id = mgr.add_deferred(
        deferred_file_reader(bundle),
        ZIP_MIME,
        "coord-zip",
        file_name=bundle.name,
        element_id="elem-zip",
    )

    assert reads == []
    url = mgr.execute_deferred(master_id)
    assert url
    assert reads == [master.resolve()]
    actual_id = url.rsplit("/", 1)[-1].split(".")[0]
    assert storage._files_by_id[actual_id].content == master_bytes


def test_kvp_exports_page_performs_zero_eager_reads(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Rendering ui/exports.py must not read any export workbook or ZIP bytes from disk."""
    export_files = {
        "master_workbook": tmp_path / "DATAFLOW_Master_FSW_SEM.xlsx",
        "zip_package": tmp_path / "DATAFLOW_Package_FSW_SEM.zip",
        "summary_workbook": tmp_path / "01_Summary_FSW_SEM.xlsx",
        "disaggregation_workbook": tmp_path / "03_Disaggregations_FSW_SEM.xlsx",
        "cleaned_data_workbook": tmp_path / "02_Cleaned_Data_FSW.xlsx",
        "dqa_workbook": tmp_path / "04_DQA_Exceptions_FSW.xlsx",
    }
    for path in export_files.values():
        path.write_bytes(b"SYNTHETIC_EXPORT_BYTES")

    reads = _track_reads_under(tmp_path, monkeypatch)
    at = AppTest.from_file(str(_ROOT / "ui" / "exports.py"), default_timeout=20)
    at.session_state["workflow_stage"] = WorkflowStage.ANALYTICS_VIEWED
    at.session_state["pipeline_result"] = _make_mock_kvp_result(export_files)
    at.session_state["block_on_critical"] = True
    at.session_state["mask_identifiers"] = False
    at.run()

    assert not at.exception
    assert reads == []
    labels = [b.label for b in at.download_button]
    assert any("Master Excel Package" in label for label in labels)
    assert any("Modular ZIP Archive" in label for label in labels)
    assert any("Service Summary" in label for label in labels)
    assert any("Disaggregations" in label for label in labels)
    assert any("DQA Exceptions" in label for label in labels)
    assert any("Cleaned Register" in label for label in labels)


def test_ayp_exports_page_performs_zero_eager_reads(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Rendering AYP/ui/exports.py must not read AGYW export deliverables eagerly."""
    export_files = {
        "flat_summary": tmp_path / "Summary_AGYW.xlsx",
        "dqa_exceptions": tmp_path / "AYP_DQA_Exceptions.xlsx",
        "agyw_pivot": tmp_path / "AGYW_KPI_Summary.xlsx",
        "master_zip": tmp_path / "AYP_Master_Reporting_Package.zip",
    }
    for path in export_files.values():
        path.write_bytes(b"SYNTHETIC_AGYW_EXPORT_BYTES")

    reads = _track_reads_under(tmp_path, monkeypatch)
    at = AppTest.from_file(str(_ROOT / "AYP" / "ui" / "exports.py"), default_timeout=20)
    at.session_state["ayp_workflow_stage"] = WorkflowStage.ANALYTICS_VIEWED
    at.session_state["ayp_pipeline_result"] = _make_mock_agyw_result(export_files)
    at.run()

    assert not at.exception
    assert reads == []
    labels = [b.label for b in at.download_button]
    assert any("Summary_AGYW" in label for label in labels)
    assert any("DQA Exceptions" in label for label in labels)
    assert any("AGYW_KPI_Summary" in label for label in labels)
    assert any("Master ZIP Bundle" in label for label in labels)


def test_export_pages_avoid_eager_reads_and_nested_fragments() -> None:
    """Verify AST guarantees: no eager file reads in export UIs and unnested fragments."""
    for rel_path in (
        Path("ui/exports.py"),
        Path("AYP/ui/exports.py"),
        Path("ui/powerbi_widgets.py"),
    ):
        source = (_ROOT / rel_path).read_text(encoding="utf-8")
        tree = ast.parse(source)
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute) and node.attr == "read_bytes":
                pytest.fail(f"{rel_path} still calls .read_bytes() eagerly (line {node.lineno})")
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "open":
                pytest.fail(f"{rel_path} still calls open() directly (line {node.lineno})")

    widgets_source = (_ROOT / "ui" / "powerbi_widgets.py").read_text(encoding="utf-8")
    widgets_tree = ast.parse(widgets_source)
    fragment_fns: set[str] = set()
    fn_calls: dict[str, set[str]] = {}
    for node in ast.walk(widgets_tree):
        if isinstance(node, ast.FunctionDef):
            decorators = {
                ast.unparse(dec) for dec in node.decorator_list
            }
            if any(d.endswith("fragment") for d in decorators):
                fragment_fns.add(node.name)
            called = set()
            for child in ast.walk(node):
                if isinstance(child, ast.Call) and isinstance(child.func, ast.Name):
                    called.add(child.func.id)
            fn_calls[node.name] = called

    assert "_render_powerbi_publish_fragment" in fragment_fns
    assert "_render_powerbi_targets_fragment" in fragment_fns
    assert "_render_powerbi_history_fragment" in fragment_fns
    for frag_name in fragment_fns:
        nested = fragment_fns & fn_calls.get(frag_name, set())
        assert not nested, f"Fragment {frag_name} must not call nested fragments: {nested}"
