"""Phase 7 end-to-end integration and compliance tests for Power BI integration."""

from __future__ import annotations

import ast
import io
from pathlib import Path

import openpyxl
import pytest

from core.config_models import PowerBISettings
from core.powerbi import (
    TARGETS_REQUIRED_COLUMNS,
    JournalState,
    PublicationFileLockError,
    PublicationJournal,
    PublicationManifest,
    TargetsValidationError,
    publish_agyw_pipeline_result,
    publish_kvp_pipeline_result,
    recover_incomplete_publication,
    recover_missing_or_corrupted_latest,
    resolve_powerbi_paths,
    upload_targets_workbook,
)
from tests.unit.test_powerbi_agyw import _make_mock_agyw_result
from tests.unit.test_powerbi_kvp import _make_mock_kvp_result


def _targets_bytes(sheet: str, row: list) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = sheet
    ws.append(list(TARGETS_REQUIRED_COLUMNS))
    ws.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    wb.close()
    return buf.getvalue()


def test_core_powerbi_has_no_streamlit_imports() -> None:
    """Enforces AGENTS.md layer separation: core/powerbi must never import streamlit."""
    powerbi_dir = Path("core/powerbi")
    for py_file in powerbi_dir.glob("*.py"):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert not alias.name.startswith("streamlit"), f"{py_file} imports streamlit"
            elif isinstance(node, ast.ImportFrom) and node.module:
                assert not node.module.startswith("streamlit"), f"{py_file} imports from streamlit"


def test_e2e_powerbi_lifecycle_publish_targets_crash_recovery(tmp_path: Path) -> None:
    export_dir = tmp_path / "exports"
    od_dir = tmp_path / "OneDrive"
    od_dir.mkdir()
    settings = PowerBISettings(onedrive_override_path=str(od_dir), onedrive_poll_interval_seconds=0.1)
    paths, _ = resolve_powerbi_paths(export_dir=export_dir, powerbi_settings=settings)

    # 1. Publish KVP and AGYW independently
    kvp_res = _make_mock_kvp_result()
    agyw_res = _make_mock_agyw_result()
    pub_kvp = publish_kvp_pipeline_result(kvp_res, paths=paths, settings=settings)
    pub_agyw = publish_agyw_pipeline_result(agyw_res, paths=paths, settings=settings)

    assert pub_kvp.manifest.dataset == "KVP"
    assert pub_agyw.manifest.dataset == "AGYW"
    assert (od_dir / "DataFlow_PowerBI" / "Latest" / "KVP_Register.csv").is_file()
    assert (od_dir / "DataFlow_PowerBI" / "Latest" / "AGYW_Register.csv").is_file()

    # 2. Targets upload (valid + invalid preservation)
    upload_targets_workbook(
        "KVP",
        _targets_bytes("kvp_tag", ["LER", "KAJIADO", "HOYMAS", "MSM", 100, 90, 40]),
        paths=paths,
    )
    upload_targets_workbook(
        "AGYW",
        _targets_bytes("AGYW TAG", ["NRR", "TURKANA", "AICHM", "AGYW", 500, 450, 100]),
        paths=paths,
    )
    with pytest.raises(TargetsValidationError):
        upload_targets_workbook("KVP", _targets_bytes("wrong", ["LER", "KAJIADO", "HOYMAS", "MSM", 1, 1, 1]), paths=paths)

    # 3. Simulated crash mid-replace on KVP -> startup recovery restores pub_kvp
    kvp_paths = paths.for_dataset("KVP")
    kvp_paths.latest_register.write_text("corrupted_partial_crash\n", encoding="utf-8")
    journal = PublicationJournal("KVP", kvp_paths.journal_file)
    journal.append(
        publication_id="crashed_pub",
        state=JournalState.REPLACING_LATEST,
        previous_publication_id=pub_kvp.publication_id,
    )
    rec = recover_incomplete_publication("KVP", paths)
    assert rec.recovered is True
    assert rec.restored_publication_id == pub_kvp.publication_id
    assert PublicationManifest.from_file(kvp_paths.latest_manifest).publication_id == pub_kvp.publication_id

    # 4. Simulated missing Latest on AGYW -> complete-version recovery restores pub_agyw
    agyw_paths = paths.for_dataset("AGYW")
    agyw_paths.latest_summary.unlink()
    rec_agyw = recover_missing_or_corrupted_latest("AGYW", paths=paths, settings=settings)
    assert rec_agyw.recovered is True
    assert rec_agyw.restored_publication_id == pub_agyw.publication_id
    assert agyw_paths.latest_summary.is_file()
