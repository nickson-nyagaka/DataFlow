"""OneDrive destination detection, local-first mirroring, and Shell sync verification."""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from core.config_models import PowerBISettings
from core.powerbi.config import PowerBIDataset, PowerBIPaths, normalize_dataset, resolve_powerbi_paths
from core.powerbi.metadata import OneDriveSyncRecord, PublicationManifest

logger = logging.getLogger("dataflow.powerbi.onedrive")

SYNC_STATUS_PENDING = "pending"
SYNC_STATUS_SYNCED = "synced"
SYNC_STATUS_FAILED = "failed"
SYNC_STATUS_UNKNOWN = "unknown"


@dataclass(frozen=True)
class OneDriveDestination:
    """Resolved OneDrive destination and detection source."""

    root_dir: Path | None
    mirror_dir: Path | None
    source: str  # "manual_override", "registry", "env", "unavailable"
    usable: bool
    diagnostic: str = ""


@dataclass(frozen=True)
class ShellSyncProbeResult:
    """Raw Windows Shell sync state for a single mirrored file."""

    availability_status: str
    storage_provider_state_hex: str
    inferred_state: str  # "synced", "pending", "failed", "unknown"


def detect_onedrive_root() -> tuple[Path | None, str]:
    """Detects the local Personal OneDrive sync root on Windows without hardcoding paths."""
    if sys.platform == "win32":
        try:
            import winreg

            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\OneDrive\Accounts\Personal",
            ) as key:
                val, _ = winreg.QueryValueEx(key, "UserFolder")
                if val and Path(val).is_dir():
                    return Path(val), "registry"
        except OSError:
            pass

    for env_key in ("OneDriveConsumer", "OneDrive"):
        env_val = os.environ.get(env_key)
        if env_val and Path(env_val).is_dir():
            return Path(env_val), "env"

    return None, "unavailable"


def resolve_onedrive_destination(settings: PowerBISettings) -> OneDriveDestination:
    """Resolves the OneDrive mirror directory from manual override or auto-detection."""
    override = (settings.onedrive_override_path or "").strip()
    if override:
        p = Path(override)
        if p.is_dir():
            mirror = p / "DataFlow_PowerBI"
            return OneDriveDestination(
                root_dir=p,
                mirror_dir=mirror,
                source="manual_override",
                usable=True,
                diagnostic=f"Using manual OneDrive override: {p}",
            )
        return OneDriveDestination(
            root_dir=p,
            mirror_dir=None,
            source="manual_override",
            usable=False,
            diagnostic=f"Configured OneDrive override path does not exist: {p}",
        )

    root, source = detect_onedrive_root()
    if root is not None:
        return OneDriveDestination(
            root_dir=root,
            mirror_dir=root / "DataFlow_PowerBI",
            source=source,
            usable=True,
            diagnostic=f"Auto-detected OneDrive via {source}: {root}",
        )

    return OneDriveDestination(
        root_dir=None,
        mirror_dir=None,
        source="unavailable",
        usable=False,
        diagnostic="OneDrive sync directory not detected; local publication remains active.",
    )


def is_onedrive_running() -> bool:
    """Checks whether OneDrive.exe is currently running on Windows."""
    if sys.platform != "win32":
        return False
    try:
        proc = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq OneDrive.exe", "/NH"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        return "OneDrive.exe" in (proc.stdout or "")
    except Exception:
        return False


def query_shell_sync_status(file_path: str | Path) -> ShellSyncProbeResult:
    """Queries Windows Shell Property Store for OneDrive sync state (never infers from existence)."""
    p = Path(file_path)
    if sys.platform != "win32" or not p.is_file():
        return ShellSyncProbeResult("", "", SYNC_STATUS_UNKNOWN)

    ps_script = (
        "$p = [System.IO.Path]::GetFullPath($env:DF_TARGET_PATH); "
        "$shell = New-Object -ComObject Shell.Application; "
        "$folder = $shell.Namespace([System.IO.Path]::GetDirectoryName($p)); "
        "if (-not $folder) { Write-Output '|||'; exit 0 }; "
        "$item = $folder.ParseName([System.IO.Path]::GetFileName($p)); "
        "if (-not $item) { Write-Output '|||'; exit 0 }; "
        "$avail = $folder.GetDetailsOf($item, 311); "
        "$state = $folder.GetDetailsOf($item, 312); "
        "Write-Output ($avail + '|||' + $state)"
    )
    try:
        env = dict(os.environ)
        env["DF_TARGET_PATH"] = str(p)
        proc = subprocess.run(
            ["powershell.exe", "-NoProfile", "-Command", ps_script],
            capture_output=True,
            text=True,
            timeout=8,
            env=env,
            check=False,
        )
        raw = (proc.stdout or "").strip()
        if "|||" not in raw:
            return ShellSyncProbeResult("", "", SYNC_STATUS_UNKNOWN)
        avail, state_hex = raw.split("|||", 1)
        avail_l = avail.strip().lower()
        if not avail_l and not state_hex.strip():
            return ShellSyncProbeResult(avail.strip(), state_hex.strip(), SYNC_STATUS_UNKNOWN)
        if any(k in avail_l for k in ("error", "unable", "excluded")):
            inferred = SYNC_STATUS_FAILED
        elif any(k in avail_l for k in ("sync pending", "syncing", "pending")):
            inferred = SYNC_STATUS_PENDING
        elif any(k in avail_l for k in ("available on this device", "always available", "available when online")):
            inferred = SYNC_STATUS_SYNCED
        else:
            inferred = SYNC_STATUS_PENDING
        return ShellSyncProbeResult(avail.strip(), state_hex.strip(), inferred)
    except Exception:
        return ShellSyncProbeResult("", "", SYNC_STATUS_UNKNOWN)


def check_files_sync_status(
    mirrored_files: list[Path],
    process_running_fn: Callable[[], bool] = is_onedrive_running,
    shell_probe_fn: Callable[[Path], ShellSyncProbeResult] = query_shell_sync_status,
) -> OneDriveSyncRecord:
    """Evaluates overall OneDrive sync status across mirrored files."""
    now_iso = datetime.now(UTC).isoformat()
    if not mirrored_files:
        return OneDriveSyncRecord(
            status=SYNC_STATUS_UNKNOWN,
            last_checked=now_iso,
            diagnostic="No mirrored OneDrive files to check.",
        )

    if not process_running_fn():
        return OneDriveSyncRecord(
            status=SYNC_STATUS_FAILED,
            last_checked=now_iso,
            diagnostic="OneDrive Desktop (OneDrive.exe) is not running or is paused.",
        )

    states: list[str] = []
    details: list[str] = []
    for fpath in mirrored_files:
        probe = shell_probe_fn(fpath)
        states.append(probe.inferred_state)
        details.append(f"{fpath.name}:{probe.inferred_state}({probe.availability_status or 'n/a'})")

    if any(s == SYNC_STATUS_FAILED for s in states):
        overall = SYNC_STATUS_FAILED
    elif all(s == SYNC_STATUS_SYNCED for s in states):
        overall = SYNC_STATUS_SYNCED
    elif any(s == SYNC_STATUS_PENDING for s in states):
        overall = SYNC_STATUS_PENDING
    else:
        overall = SYNC_STATUS_UNKNOWN

    return OneDriveSyncRecord(
        status=overall,
        last_checked=now_iso,
        diagnostic="; ".join(details),
    )


def sync_publication_to_onedrive(
    dataset: str,
    paths: PowerBIPaths,
    settings: PowerBISettings,
    max_polls: int = 2,
    process_running_fn: Callable[[], bool] = is_onedrive_running,
    shell_probe_fn: Callable[[Path], ShellSyncProbeResult] = query_shell_sync_status,
) -> OneDriveSyncRecord:
    """Copies Latest/ dataset files to OneDrive mirror and checks sync status.

    Never raises or invalidates local publication if OneDrive is offline or unavailable.
    """
    ds: PowerBIDataset = normalize_dataset(dataset)
    ds_paths = paths.for_dataset(ds)
    now_iso = datetime.now(UTC).isoformat()

    dest = resolve_onedrive_destination(settings)
    if not dest.usable or dest.mirror_dir is None:
        record = OneDriveSyncRecord(
            status=SYNC_STATUS_FAILED if dest.source == "manual_override" else SYNC_STATUS_UNKNOWN,
            last_checked=now_iso,
            diagnostic=dest.diagnostic,
        )
        _update_manifest_sync(ds_paths.latest_manifest, record)
        return record

    target_dir = dest.mirror_dir / "Latest"
    mirrored: list[Path] = []
    try:
        target_dir.mkdir(parents=True, exist_ok=True)
        for src in (ds_paths.latest_register, ds_paths.latest_summary):
            if src.is_file():
                dst = target_dir / src.name
                shutil.copy2(src, dst)
                mirrored.append(dst)
    except OSError as exc:
        record = OneDriveSyncRecord(
            status=SYNC_STATUS_FAILED,
            last_checked=datetime.now(UTC).isoformat(),
            diagnostic=f"Failed to copy to OneDrive directory ({target_dir}): {exc}",
        )
        _update_manifest_sync(ds_paths.latest_manifest, record)
        return record

    record = OneDriveSyncRecord(status=SYNC_STATUS_PENDING, last_checked=now_iso, diagnostic="Initial check")
    for attempt in range(max(1, max_polls)):
        record = check_files_sync_status(
            mirrored,
            process_running_fn=process_running_fn,
            shell_probe_fn=shell_probe_fn,
        )
        if record.status in (SYNC_STATUS_SYNCED, SYNC_STATUS_FAILED):
            break
        if attempt + 1 < max_polls:
            time.sleep(min(settings.onedrive_poll_interval_seconds, 2.0))

    _update_manifest_sync(ds_paths.latest_manifest, record)
    return record


def recheck_onedrive_sync(
    dataset: str,
    paths: PowerBIPaths | None = None,
    settings: PowerBISettings | None = None,
    settings_path: str | Path = "config/settings.yaml",
    process_running_fn: Callable[[], bool] = is_onedrive_running,
    shell_probe_fn: Callable[[Path], ShellSyncProbeResult] = query_shell_sync_status,
) -> OneDriveSyncRecord:
    """Rechecks OneDrive sync status for an already-published dataset."""
    if paths is None or settings is None:
        resolved_paths, resolved_settings = resolve_powerbi_paths(settings_path=settings_path)
        paths = paths or resolved_paths
        settings = settings or resolved_settings

    ds = normalize_dataset(dataset)
    ds_paths = paths.for_dataset(ds)
    dest = resolve_onedrive_destination(settings)
    if not dest.usable or dest.mirror_dir is None:
        record = OneDriveSyncRecord(
            status=SYNC_STATUS_UNKNOWN,
            last_checked=datetime.now(UTC).isoformat(),
            diagnostic=dest.diagnostic,
        )
        _update_manifest_sync(ds_paths.latest_manifest, record)
        return record

    target_dir = dest.mirror_dir / "Latest"
    mirrored = [
        target_dir / ds_paths.latest_register.name,
        target_dir / ds_paths.latest_summary.name,
    ]
    existing = [p for p in mirrored if p.is_file()]
    if not existing:
        record = OneDriveSyncRecord(
            status=SYNC_STATUS_PENDING,
            last_checked=datetime.now(UTC).isoformat(),
            diagnostic="Mirrored files not yet present in OneDrive folder.",
        )
    else:
        record = check_files_sync_status(
            existing,
            process_running_fn=process_running_fn,
            shell_probe_fn=shell_probe_fn,
        )
    _update_manifest_sync(ds_paths.latest_manifest, record)
    return record


def _update_manifest_sync(manifest_path: Path, record: OneDriveSyncRecord) -> None:
    """Updates onedrive_sync field in Latest/<DATASET>_manifest.json if present."""
    if not manifest_path.is_file():
        return
    try:
        manifest = PublicationManifest.from_file(manifest_path)
        manifest.onedrive_sync = record
        manifest.write_json(manifest_path)
    except Exception as exc:
        logger.warning("Could not update OneDrive sync metadata in %s: %s", manifest_path.name, exc)
