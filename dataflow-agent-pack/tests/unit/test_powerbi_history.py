"""Phase 6 unit and integration tests for historical integrity, retention, restoration, and recovery."""

from __future__ import annotations

from pathlib import Path

import pytest

from core.config_models import PowerBISettings
from core.powerbi import (
    JournalState,
    PublicationError,
    PublicationFileLockError,
    PublicationManifest,
    apply_retention_policy,
    get_restoration_history,
    list_historical_publications,
    publish_staged_files,
    recover_missing_or_corrupted_latest,
    resolve_powerbi_paths,
    restore_historical_publication,
)
from core.powerbi.publisher import _replace_file


def _make_xlsx_bytes(label: str) -> bytes:
    import io
    import openpyxl

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "CONSOLIDATED_Summary"
    ws.append([label])
    buf = io.BytesIO()
    wb.save(buf)
    wb.close()
    return buf.getvalue()


def _publish_n(paths, settings, pub_id: str, reg_text: str, sum_bytes: bytes | None = None) -> None:
    actual_sum = sum_bytes if sum_bytes is not None else _make_xlsx_bytes(pub_id)

    def _stage(_s: Path, r: Path, x: Path) -> None:
        r.write_text(reg_text, encoding="utf-8")
        x.write_bytes(actual_sum)

    publish_staged_files(
        dataset="KVP",
        paths=paths,
        settings=settings,
        population="Consolidated KVP",
        reporting_period="SEM",
        reporting_year=2026,
        source_processing_session_id=f"sess_{pub_id}",
        register_row_count=2,
        summary_dimensions={"rows": 1, "columns": 5},
        indicator_count=5,
        stage_fn=_stage,
        publication_id=pub_id,
    )


def test_list_history_excludes_corrupted_version_from_restoration(tmp_path: Path) -> None:
    settings = PowerBISettings()
    paths, _ = resolve_powerbi_paths(export_dir=tmp_path, powerbi_settings=settings)
    _publish_n(paths, settings, "pub_1", "c1\nv1\n")
    _publish_n(paths, settings, "pub_2", "c1\nv2\n")

    # Tamper with pub_1 in Historical so its checksum fails
    ds_paths = paths.for_dataset("KVP")
    (ds_paths.historical_dir / "pub_1" / "KVP_Register.csv").write_text("tampered\n", encoding="utf-8")

    records = list_historical_publications("KVP", paths=paths)
    by_id = {r.publication_id: r for r in records}
    assert by_id["pub_1"].integrity_valid is False
    assert by_id["pub_1"].status_label == "Corrupted/Invalid"
    assert by_id["pub_2"].integrity_valid is True
    assert by_id["pub_2"].is_current_latest is True

    with pytest.raises(PublicationError):
        restore_historical_publication("KVP", "pub_1", paths=paths, settings=settings)


def test_manual_restoration_and_rollback_on_lock(tmp_path: Path) -> None:
    settings = PowerBISettings()
    paths, _ = resolve_powerbi_paths(export_dir=tmp_path, powerbi_settings=settings)
    _publish_n(paths, settings, "pub_1", "c1\nv1\n")
    _publish_n(paths, settings, "pub_2", "c1\nv2\n")

    ds_paths = paths.for_dataset("KVP")

    # 1. Failed restore (Summary locked) rolls back to pub_2
    def _locking_replacer(src: Path, dst: Path) -> None:
        if dst.name == "KVP_Summary.xlsx" and "pub_1" in str(src):
            raise PermissionError("Power BI lock")
        _replace_file(src, dst)

    with pytest.raises(PublicationFileLockError) as exc_info:
        restore_historical_publication(
            "KVP", "pub_1", paths=paths, settings=settings, replacer=_locking_replacer
        )
    assert exc_info.value.rolled_back is True
    assert PublicationManifest.from_file(ds_paths.latest_manifest).publication_id == "pub_2"

    # 2. Successful restore to pub_1
    res = restore_historical_publication("KVP", "pub_1", paths=paths, settings=settings)
    assert res.publication_id == "pub_1"
    assert ds_paths.latest_register.read_text(encoding="utf-8") == "c1\nv1\n"
    assert PublicationManifest.from_file(ds_paths.latest_manifest).publication_id == "pub_1"

    restorations = get_restoration_history("KVP", paths=paths)
    assert any(e.state == JournalState.MANUAL_RESTORE and e.publication_id == "pub_1" for e in restorations)


def test_missing_or_corrupted_latest_recovers_from_next_valid_history(tmp_path: Path) -> None:
    settings = PowerBISettings()
    paths, _ = resolve_powerbi_paths(export_dir=tmp_path, powerbi_settings=settings)
    sum_v1 = _make_xlsx_bytes("v1")
    _publish_n(paths, settings, "20260101T000001Z_a", "c1\nv1\n", sum_v1)
    _publish_n(paths, settings, "20260101T000002Z_b", "c1\nv2\n")

    ds_paths = paths.for_dataset("KVP")
    # Corrupt Latest AND corrupt the newest historical version (b)
    ds_paths.latest_register.unlink()
    (ds_paths.historical_dir / "20260101T000002Z_b" / "KVP_Summary.xlsx").unlink()

    rec = recover_missing_or_corrupted_latest("KVP", paths=paths, settings=settings)
    assert rec.recovered is True
    assert rec.restored_publication_id == "20260101T000001Z_a"
    assert ds_paths.latest_register.read_text(encoding="utf-8") == "c1\nv1\n"
    assert ds_paths.latest_summary.read_bytes() == sum_v1


def test_retention_policy_prunes_oldest_while_protecting_latest(tmp_path: Path) -> None:
    settings = PowerBISettings()
    paths, _ = resolve_powerbi_paths(export_dir=tmp_path, powerbi_settings=settings)
    _publish_n(paths, settings, "20260101T000001Z_1", "c1\n1\n")
    _publish_n(paths, settings, "20260101T000002Z_2", "c1\n2\n")
    _publish_n(paths, settings, "20260101T000003Z_3", "c1\n3\n")

    removed = apply_retention_policy("KVP", paths=paths, retention_count=2)
    assert removed == ["20260101T000001Z_1"]
    remaining = {r.publication_id for r in list_historical_publications("KVP", paths=paths)}
    assert remaining == {"20260101T000002Z_2", "20260101T000003Z_3"}
