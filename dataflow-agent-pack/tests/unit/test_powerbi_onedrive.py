"""Phase 5 unit and integration tests for OneDrive detection and sync monitoring."""

from __future__ import annotations

from pathlib import Path

from core.config_models import PowerBISettings
from core.powerbi import (
    SYNC_STATUS_FAILED,
    SYNC_STATUS_PENDING,
    SYNC_STATUS_SYNCED,
    SYNC_STATUS_UNKNOWN,
    PublicationManifest,
    ShellSyncProbeResult,
    check_files_sync_status,
    publish_kvp_pipeline_result,
    recheck_onedrive_sync,
    resolve_onedrive_destination,
    resolve_powerbi_paths,
    sync_publication_to_onedrive,
)
from tests.unit.test_powerbi_kvp import _make_mock_kvp_result


def test_resolve_onedrive_destination_manual_override(tmp_path: Path) -> None:
    valid_dir = tmp_path / "CustomOneDrive"
    valid_dir.mkdir()
    dest = resolve_onedrive_destination(PowerBISettings(onedrive_override_path=str(valid_dir)))
    assert dest.usable is True
    assert dest.source == "manual_override"
    assert dest.mirror_dir == valid_dir / "DataFlow_PowerBI"

    missing_dest = resolve_onedrive_destination(
        PowerBISettings(onedrive_override_path=str(tmp_path / "DoesNotExist"))
    )
    assert missing_dest.usable is False
    assert missing_dest.source == "manual_override"


def test_sync_status_never_inferred_from_file_existence(tmp_path: Path) -> None:
    f = tmp_path / "KVP_Register.csv"
    f.write_text("a,b\n1,2\n", encoding="utf-8")

    # 1. OneDrive stopped -> failed even though file exists
    rec_stopped = check_files_sync_status(
        [f],
        process_running_fn=lambda: False,
        shell_probe_fn=lambda _p: ShellSyncProbeResult("Available on this device", "", SYNC_STATUS_SYNCED),
    )
    assert rec_stopped.status == SYNC_STATUS_FAILED

    # 2. Shell reports unknown -> unknown (not synced)
    rec_unknown = check_files_sync_status(
        [f],
        process_running_fn=lambda: True,
        shell_probe_fn=lambda _p: ShellSyncProbeResult("", "", SYNC_STATUS_UNKNOWN),
    )
    assert rec_unknown.status == SYNC_STATUS_UNKNOWN

    # 3. Shell reports pending -> pending
    rec_pending = check_files_sync_status(
        [f],
        process_running_fn=lambda: True,
        shell_probe_fn=lambda _p: ShellSyncProbeResult("Sync pending", "", SYNC_STATUS_PENDING),
    )
    assert rec_pending.status == SYNC_STATUS_PENDING

    # 4. Shell reports synced -> synced
    rec_synced = check_files_sync_status(
        [f],
        process_running_fn=lambda: True,
        shell_probe_fn=lambda _p: ShellSyncProbeResult("Available on this device", "", SYNC_STATUS_SYNCED),
    )
    assert rec_synced.status == SYNC_STATUS_SYNCED


def test_local_publish_succeeds_when_onedrive_offline_and_rechecks_later(tmp_path: Path) -> None:
    export_dir = tmp_path / "exports"
    od_dir = tmp_path / "OneDriveMock"
    od_dir.mkdir()
    settings = PowerBISettings(onedrive_override_path=str(od_dir), onedrive_poll_interval_seconds=0.1)
    paths, _ = resolve_powerbi_paths(export_dir=export_dir, powerbi_settings=settings)

    # Local publish succeeds even when OneDrive is unavailable/offline
    kvp_res = _make_mock_kvp_result()
    pub = publish_kvp_pipeline_result(kvp_res, paths=paths, settings=settings)
    assert pub.latest_files[0].is_file()

    # Simulate sync with OneDrive paused -> Failed in manifest, Latest still valid
    rec_fail = sync_publication_to_onedrive(
        "KVP",
        paths=paths,
        settings=settings,
        max_polls=1,
        process_running_fn=lambda: False,
    )
    assert rec_fail.status == SYNC_STATUS_FAILED
    assert (od_dir / "DataFlow_PowerBI" / "Latest" / "KVP_Register.csv").is_file()
    manifest = PublicationManifest.from_file(paths.for_dataset("KVP").latest_manifest)
    assert manifest.onedrive_sync.status == SYNC_STATUS_FAILED

    # Simulate OneDrive resuming and completing sync -> recheck updates manifest to synced
    rec_ok = recheck_onedrive_sync(
        "KVP",
        paths=paths,
        settings=settings,
        process_running_fn=lambda: True,
        shell_probe_fn=lambda _p: ShellSyncProbeResult("Available on this device", "", SYNC_STATUS_SYNCED),
    )
    assert rec_ok.status == SYNC_STATUS_SYNCED
    manifest_after = PublicationManifest.from_file(paths.for_dataset("KVP").latest_manifest)
    assert manifest_after.onedrive_sync.status == SYNC_STATUS_SYNCED
