"""Phase 1 unit and integration tests for core.powerbi publication foundation."""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from core.config_models import PowerBISettings, load_settings_config
from core.powerbi import (
    DatasetLock,
    DatasetLockError,
    JournalState,
    PublicationError,
    PublicationFileLockError,
    PublicationJournal,
    PublicationManifest,
    compute_file_sha256,
    publish_staged_files,
    recover_incomplete_publication,
    resolve_powerbi_paths,
    verify_file_sha256,
)
from core.powerbi.publisher import _replace_file


def _make_stage_fn(reg_content: str, sum_content: bytes):
    def _stage(_staging_dir: Path, reg_path: Path, sum_path: Path) -> None:
        reg_path.write_text(reg_content, encoding="utf-8")
        sum_path.write_bytes(sum_content)

    return _stage


def test_settings_config_loads_powerbi_defaults(tmp_path: Path) -> None:
    cfg_path = Path("config/settings.yaml")
    if cfg_path.exists():
        cfg = load_settings_config(cfg_path)
        assert cfg.powerbi.output_subdir == "PowerBI"
        assert cfg.powerbi.historical_retention_count >= 1

    paths, pbi_cfg = resolve_powerbi_paths(
        export_dir=tmp_path,
        powerbi_settings=PowerBISettings(),
    )
    paths.ensure_directories()
    assert paths.latest.is_dir()
    assert (paths.historical / "KVP").is_dir()
    assert (paths.historical / "AGYW").is_dir()
    assert paths.targets_templates.is_dir()


def test_independent_dataset_locks_and_duplicate_rejection(tmp_path: Path) -> None:
    paths, _ = resolve_powerbi_paths(export_dir=tmp_path, powerbi_settings=PowerBISettings())
    paths.ensure_directories()
    kvp_lock = paths.for_dataset("KVP").lock_file
    agyw_lock = paths.for_dataset("AGYW").lock_file

    with DatasetLock("KVP", kvp_lock, publication_id="kvp-1"):
        # AGYW can acquire lock concurrently with KVP
        with DatasetLock("AGYW", agyw_lock, publication_id="agyw-1"):
            assert kvp_lock.exists()
            assert agyw_lock.exists()

            # Duplicate KVP lock must fail
            with pytest.raises(DatasetLockError) as exc_info:
                DatasetLock("KVP", kvp_lock, publication_id="kvp-2").acquire()
            assert exc_info.value.dataset == "KVP"

    assert not kvp_lock.exists()
    assert not agyw_lock.exists()


def test_stale_lock_recovery_for_dead_pid_and_expired_timestamp(tmp_path: Path) -> None:
    paths, _ = resolve_powerbi_paths(export_dir=tmp_path, powerbi_settings=PowerBISettings())
    paths.ensure_directories()
    kvp_lock = paths.for_dataset("KVP").lock_file

    # 1. Dead PID lock
    kvp_lock.write_text(
        json.dumps(
            {
                "dataset": "KVP",
                "pid": 99999999,
                "publication_id": "dead-pub",
                "operation": "publish",
                "started_at": datetime.now(UTC).isoformat(),
            }
        ),
        encoding="utf-8",
    )
    with DatasetLock("KVP", kvp_lock, publication_id="new-pub-1"):
        payload = json.loads(kvp_lock.read_text(encoding="utf-8"))
        assert payload["publication_id"] == "new-pub-1"

    # 2. Expired timestamp even if PID is alive
    kvp_lock.write_text(
        json.dumps(
            {
                "dataset": "KVP",
                "pid": os.getpid(),
                "publication_id": "old-pub",
                "operation": "publish",
                "started_at": (datetime.now(UTC) - timedelta(seconds=600)).isoformat(),
            }
        ),
        encoding="utf-8",
    )
    with DatasetLock("KVP", kvp_lock, publication_id="new-pub-2", stale_lock_seconds=60):
        payload = json.loads(kvp_lock.read_text(encoding="utf-8"))
        assert payload["publication_id"] == "new-pub-2"


def test_publish_staged_files_creates_verified_latest_and_history(tmp_path: Path) -> None:
    settings = PowerBISettings()
    paths, _ = resolve_powerbi_paths(export_dir=tmp_path, powerbi_settings=settings)

    res = publish_staged_files(
        dataset="KVP",
        paths=paths,
        settings=settings,
        population="Consolidated KVP",
        reporting_period="SEM",
        reporting_year=2026,
        source_processing_session_id="sess-001",
        register_row_count=10,
        summary_dimensions={"rows": 3, "columns": 52},
        indicator_count=40,
        stage_fn=_make_stage_fn("col1,col2\na,b\n", b"PK\x03\x04summary_v1"),
        publication_id="pub_v1",
    )

    ds_paths = paths.for_dataset("KVP")
    assert res.publication_id == "pub_v1"
    assert ds_paths.latest_register.read_text(encoding="utf-8") == "col1,col2\na,b\n"
    assert ds_paths.latest_summary.read_bytes() == b"PK\x03\x04summary_v1"

    manifest = PublicationManifest.from_file(ds_paths.latest_manifest)
    assert verify_file_sha256(ds_paths.latest_register, manifest.files["register"].sha256)
    assert verify_file_sha256(ds_paths.latest_summary, manifest.files["summary"].sha256)
    assert (ds_paths.historical_dir / "pub_v1" / "KVP_manifest.json").is_file()
    assert not (ds_paths.staging_dir / "pub_v1").exists()

    journal = PublicationJournal("KVP", ds_paths.journal_file)
    assert journal.latest_entry().state == JournalState.COMPLETED


def test_pre_commit_validation_failure_preserves_previous_latest(tmp_path: Path) -> None:
    settings = PowerBISettings()
    paths, _ = resolve_powerbi_paths(export_dir=tmp_path, powerbi_settings=settings)

    publish_staged_files(
        dataset="KVP",
        paths=paths,
        settings=settings,
        population="Consolidated KVP",
        reporting_period="SEM",
        reporting_year=2026,
        source_processing_session_id="sess-v1",
        register_row_count=5,
        summary_dimensions={"rows": 2, "columns": 10},
        indicator_count=10,
        stage_fn=_make_stage_fn("v1\n", b"v1_excel"),
        publication_id="pub_v1",
    )

    def _fail_validation(_reg: Path, _sum: Path) -> None:
        raise ValueError("Schema mismatch in staged Register")

    with pytest.raises(PublicationError):
        publish_staged_files(
            dataset="KVP",
            paths=paths,
            settings=settings,
            population="Consolidated KVP",
            reporting_period="SEM",
            reporting_year=2026,
            source_processing_session_id="sess-v2",
            register_row_count=5,
            summary_dimensions={"rows": 2, "columns": 10},
            indicator_count=10,
            stage_fn=_make_stage_fn("v2_bad\n", b"v2_excel"),
            validate_fn=_fail_validation,
            publication_id="pub_v2",
        )

    ds_paths = paths.for_dataset("KVP")
    assert ds_paths.latest_register.read_text(encoding="utf-8") == "v1\n"
    assert ds_paths.latest_summary.read_bytes() == b"v1_excel"
    assert PublicationManifest.from_file(ds_paths.latest_manifest).publication_id == "pub_v1"
    assert PublicationJournal("KVP", ds_paths.journal_file).latest_entry().state == JournalState.ABORTED_PRE_COMMIT


def test_file_lock_during_replacement_rolls_back_to_complete_previous_version(tmp_path: Path) -> None:
    settings = PowerBISettings()
    paths, _ = resolve_powerbi_paths(export_dir=tmp_path, powerbi_settings=settings)

    publish_staged_files(
        dataset="AGYW",
        paths=paths,
        settings=settings,
        population="AGYW",
        reporting_period="SEM",
        reporting_year=2026,
        source_processing_session_id="agyw-v1",
        register_row_count=10,
        summary_dimensions={"rows": 4, "columns": 27},
        indicator_count=20,
        stage_fn=_make_stage_fn("agyw_v1\n", b"agyw_sum_v1"),
        publication_id="agyw_pub_1",
    )

    def _locking_replacer(src: Path, dst: Path) -> None:
        # Lock AGYW_Summary.xlsx on the forward v2 write, allow rollback writes
        if dst.name == "AGYW_Summary.xlsx" and "agyw_pub_2" in str(src):
            raise PermissionError("Locked by Power BI Desktop")
        _replace_file(src, dst)

    with pytest.raises(PublicationFileLockError) as exc_info:
        publish_staged_files(
            dataset="AGYW",
            paths=paths,
            settings=settings,
            population="AGYW",
            reporting_period="SEM",
            reporting_year=2026,
            source_processing_session_id="agyw-v2",
            register_row_count=12,
            summary_dimensions={"rows": 4, "columns": 27},
            indicator_count=20,
            stage_fn=_make_stage_fn("agyw_v2\n", b"agyw_sum_v2"),
            publication_id="agyw_pub_2",
            replacer=_locking_replacer,
        )

    assert exc_info.value.locked_file.name == "AGYW_Summary.xlsx"
    assert exc_info.value.rolled_back is True
    assert exc_info.value.staging_dir is not None and exc_info.value.staging_dir.exists()

    # Latest/ must contain complete v1 (never mixed v2 register + v1 summary)
    ds_paths = paths.for_dataset("AGYW")
    assert ds_paths.latest_register.read_text(encoding="utf-8") == "agyw_v1\n"
    assert ds_paths.latest_summary.read_bytes() == b"agyw_sum_v1"
    assert PublicationManifest.from_file(ds_paths.latest_manifest).publication_id == "agyw_pub_1"
    assert PublicationJournal("AGYW", ds_paths.journal_file).latest_entry().state == JournalState.ROLLED_BACK


def test_crash_recovery_restores_previous_version_after_mid_replace_crash(tmp_path: Path) -> None:
    settings = PowerBISettings()
    paths, _ = resolve_powerbi_paths(export_dir=tmp_path, powerbi_settings=settings)

    publish_staged_files(
        dataset="KVP",
        paths=paths,
        settings=settings,
        population="Consolidated KVP",
        reporting_period="SEM",
        reporting_year=2026,
        source_processing_session_id="sess-1",
        register_row_count=5,
        summary_dimensions={"rows": 2, "columns": 10},
        indicator_count=10,
        stage_fn=_make_stage_fn("kvp_v1\n", b"kvp_sum_v1"),
        publication_id="kvp_pub_1",
    )

    ds_paths = paths.for_dataset("KVP")
    # Simulate process crash mid-way through REPLACING_LATEST for kvp_pub_2:
    # Register was overwritten with partial/v2 bytes, Summary & Manifest are still v1
    ds_paths.latest_register.write_text("kvp_v2_partial_crash\n", encoding="utf-8")
    journal = PublicationJournal("KVP", ds_paths.journal_file)
    journal.append(
        publication_id="kvp_pub_2",
        state=JournalState.REPLACING_LATEST,
        previous_publication_id="kvp_pub_1",
        detail="Simulated crash before summary replacement",
    )

    rec = recover_incomplete_publication("KVP", paths)
    assert rec.recovered is True
    assert rec.action_taken == "restored_previous"
    assert rec.restored_publication_id == "kvp_pub_1"
    assert ds_paths.latest_register.read_text(encoding="utf-8") == "kvp_v1\n"
    assert ds_paths.latest_summary.read_bytes() == b"kvp_sum_v1"
    assert compute_file_sha256(ds_paths.latest_register) == PublicationManifest.from_file(
        ds_paths.latest_manifest
    ).files["register"].sha256
    assert journal.latest_entry().state == JournalState.RECOVERED_FROM_CRASH
