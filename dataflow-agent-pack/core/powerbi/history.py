"""Publication history listing, integrity verification, retention, and restoration."""

from __future__ import annotations

import shutil
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import openpyxl
import pandas as pd

from core.config_models import PowerBISettings
from core.powerbi.config import DatasetPaths, PowerBIDataset, PowerBIPaths, normalize_dataset, resolve_powerbi_paths
from core.powerbi.locking import DatasetLock
from core.powerbi.metadata import (
    JournalEntry,
    JournalState,
    PublicationJournal,
    PublicationManifest,
)
from core.powerbi.publisher import (
    PublicationError,
    PublicationFileLockError,
    PublicationResult,
    RecoveryResult,
    _archive_file_set,
    _replace_file,
    _restore_latest_from_history,
    _verify_file_set,
)


@dataclass(frozen=True)
class HistoricalVersionRecord:
    """Integrity-checked summary of a single historical Power BI publication."""

    dataset: PowerBIDataset
    publication_id: str
    publication_timestamp: str
    reporting_period: str
    register_row_count: int | None
    validation_status: str
    onedrive_sync_status: str
    source_session_id: str
    integrity_valid: bool
    status_label: str  # "Valid" or "Corrupted/Invalid"
    integrity_detail: str
    is_current_latest: bool
    manifest: PublicationManifest | None = None


def _check_files_readable(reg_path: Path, sum_path: Path) -> tuple[bool, str]:
    """Verifies CSV and Excel files are structurally readable."""
    try:
        df = pd.read_csv(reg_path, encoding="utf-8", nrows=5)
        if df.empty:
            return False, f"{reg_path.name} has 0 rows"
    except Exception as exc:
        return False, f"{reg_path.name} unreadable: {exc}"

    try:
        wb = openpyxl.load_workbook(sum_path, read_only=True, data_only=False)
        try:
            if not wb.sheetnames:
                return False, f"{sum_path.name} has no worksheets"
        finally:
            wb.close()
    except Exception as exc:
        return False, f"{sum_path.name} unreadable: {exc}"

    return True, "OK"


_VERIFIED_HISTORY_CACHE: dict[
    tuple[str, int, int, int, int, int, int, bool],
    HistoricalVersionRecord,
] = {}


def _stat_pair(path: Path) -> tuple[int, int] | None:
    try:
        st = path.stat()
        return (st.st_size, st.st_mtime_ns)
    except OSError:
        return None


def verify_historical_version(
    dataset: str,
    publication_id: str,
    paths: PowerBIPaths,
    current_latest_pub_id: str | None = None,
) -> HistoricalVersionRecord:
    """Validates completeness, checksums, metadata consistency, and readability of a historical version."""
    ds = normalize_dataset(dataset)
    ds_paths = paths.for_dataset(ds)
    hist_dir = ds_paths.historical_dir / publication_id

    h_reg = hist_dir / ds_paths.latest_register.name
    h_sum = hist_dir / ds_paths.latest_summary.name
    h_man = hist_dir / ds_paths.latest_manifest.name

    is_latest = publication_id == current_latest_pub_id
    reg_st = _stat_pair(h_reg)
    sum_st = _stat_pair(h_sum)
    man_st = _stat_pair(h_man)
    cache_key: tuple[str, int, int, int, int, int, int, bool] | None = None
    if reg_st and sum_st and man_st:
        max_mtime_ns = max(reg_st[1], sum_st[1], man_st[1])
        # Only cache immutable versions older than 2s so rapid test mutations always re-verify SHA-256
        if time.time_ns() - max_mtime_ns > 2_000_000_000:
            cache_key = (
                str(hist_dir),
                reg_st[0],
                reg_st[1],
                sum_st[0],
                sum_st[1],
                man_st[0],
                man_st[1],
                is_latest,
            )
            cached = _VERIFIED_HISTORY_CACHE.get(cache_key)
            if cached is not None:
                return cached

    ok_set, manifest, reason = _verify_file_set(h_reg, h_sum, h_man, ds)
    if not ok_set or manifest is None:
        return HistoricalVersionRecord(
            dataset=ds,
            publication_id=publication_id,
            publication_timestamp=manifest.publication_timestamp if manifest else "",
            reporting_period=manifest.reporting_period if manifest else "",
            register_row_count=manifest.register_row_count if manifest else None,
            validation_status=manifest.validation_status if manifest else "failed",
            onedrive_sync_status=manifest.onedrive_sync.status if manifest else "unknown",
            source_session_id=manifest.source_processing_session_id if manifest else "",
            integrity_valid=False,
            status_label="Corrupted/Invalid",
            integrity_detail=reason,
            is_current_latest=(publication_id == current_latest_pub_id),
            manifest=manifest,
        )

    if manifest.publication_id != publication_id:
        return HistoricalVersionRecord(
            dataset=ds,
            publication_id=publication_id,
            publication_timestamp=manifest.publication_timestamp,
            reporting_period=manifest.reporting_period,
            register_row_count=manifest.register_row_count,
            validation_status=manifest.validation_status,
            onedrive_sync_status=manifest.onedrive_sync.status,
            source_session_id=manifest.source_processing_session_id,
            integrity_valid=False,
            status_label="Corrupted/Invalid",
            integrity_detail=f"Publication ID mismatch: folder '{publication_id}' != manifest '{manifest.publication_id}'",
            is_current_latest=(publication_id == current_latest_pub_id),
            manifest=manifest,
        )

    readable, read_reason = _check_files_readable(h_reg, h_sum)
    if not readable:
        return HistoricalVersionRecord(
            dataset=ds,
            publication_id=publication_id,
            publication_timestamp=manifest.publication_timestamp,
            reporting_period=manifest.reporting_period,
            register_row_count=manifest.register_row_count,
            validation_status=manifest.validation_status,
            onedrive_sync_status=manifest.onedrive_sync.status,
            source_session_id=manifest.source_processing_session_id,
            integrity_valid=False,
            status_label="Corrupted/Invalid",
            integrity_detail=read_reason,
            is_current_latest=(publication_id == current_latest_pub_id),
            manifest=manifest,
        )

    rec = HistoricalVersionRecord(
        dataset=ds,
        publication_id=publication_id,
        publication_timestamp=manifest.publication_timestamp,
        reporting_period=manifest.reporting_period,
        register_row_count=manifest.register_row_count,
        validation_status=manifest.validation_status,
        onedrive_sync_status=manifest.onedrive_sync.status,
        source_session_id=manifest.source_processing_session_id,
        integrity_valid=True,
        status_label="Valid",
        integrity_detail="Verified",
        is_current_latest=is_latest,
        manifest=manifest,
    )
    if cache_key is not None:
        if len(_VERIFIED_HISTORY_CACHE) > 64:
            _VERIFIED_HISTORY_CACHE.clear()
        _VERIFIED_HISTORY_CACHE[cache_key] = rec
    return rec


def list_historical_publications(
    dataset: str,
    paths: PowerBIPaths | None = None,
    settings_path: str | Path = "config/settings.yaml",
) -> list[HistoricalVersionRecord]:
    """Lists all historical publications for a dataset (newest first) with integrity verification."""
    if paths is None:
        paths, _ = resolve_powerbi_paths(settings_path=settings_path)
    ds = normalize_dataset(dataset)
    ds_paths = paths.for_dataset(ds)

    if not ds_paths.historical_dir.is_dir():
        return []

    current_latest_id: str | None = None
    if ds_paths.latest_manifest.is_file():
        try:
            current_latest_id = PublicationManifest.from_file(ds_paths.latest_manifest).publication_id
        except Exception:
            current_latest_id = None

    candidates = [p for p in ds_paths.historical_dir.iterdir() if p.is_dir()]
    records = [
        verify_historical_version(ds, d.name, paths, current_latest_pub_id=current_latest_id)
        for d in candidates
    ]
    records.sort(
        key=lambda r: (r.publication_timestamp or "", r.publication_id),
        reverse=True,
    )
    return records


def get_restoration_history(
    dataset: str,
    paths: PowerBIPaths | None = None,
    settings_path: str | Path = "config/settings.yaml",
) -> list[JournalEntry]:
    """Returns journal entries for manual restorations and crash/missing-Latest recoveries."""
    if paths is None:
        paths, _ = resolve_powerbi_paths(settings_path=settings_path)
    ds = normalize_dataset(dataset)
    ds_paths = paths.for_dataset(ds)
    journal = PublicationJournal(ds, ds_paths.journal_file)
    restore_states = {
        JournalState.MANUAL_RESTORE,
        JournalState.RECOVERY_RESTORE,
        JournalState.RECOVERED_FROM_CRASH,
        JournalState.ROLLED_BACK,
    }
    return [e for e in journal.read_entries() if e.state in restore_states]


def apply_retention_policy(
    dataset: str,
    paths: PowerBIPaths,
    retention_count: int,
    protect_publication_ids: set[str] | None = None,
) -> list[str]:
    """Prunes oldest historical folders beyond retention_count, never deleting protected IDs."""
    records = list_historical_publications(dataset, paths=paths)
    if len(records) <= retention_count:
        return []

    protected = set(protect_publication_ids or set())
    ds_paths = paths.for_dataset(normalize_dataset(dataset))
    removed: list[str] = []

    for rec in records[retention_count:]:
        if rec.is_current_latest or rec.publication_id in protected:
            continue
        target = ds_paths.historical_dir / rec.publication_id
        if target.is_dir():
            shutil.rmtree(target, ignore_errors=True)
            removed.append(rec.publication_id)
    return removed


def restore_historical_publication(
    dataset: str,
    publication_id: str,
    paths: PowerBIPaths | None = None,
    settings: PowerBISettings | None = None,
    settings_path: str | Path = "config/settings.yaml",
    replacer: Callable[[Path, Path], None] = _replace_file,
) -> PublicationResult:
    """Validates and restores a complete historical publication into Latest/ with rollback protection."""
    if paths is None or settings is None:
        resolved_paths, resolved_settings = resolve_powerbi_paths(settings_path=settings_path)
        paths = paths or resolved_paths
        settings = settings or resolved_settings

    ds = normalize_dataset(dataset)
    paths.ensure_directories()
    ds_paths = paths.for_dataset(ds)
    journal = PublicationJournal(ds, ds_paths.journal_file)

    with DatasetLock(
        dataset=ds,
        lock_path=ds_paths.lock_file,
        publication_id=f"restore_{publication_id}",
        operation="restore",
        stale_lock_seconds=settings.stale_lock_seconds,
    ):
        target_rec = verify_historical_version(ds, publication_id, paths)
        if not target_rec.integrity_valid or target_rec.manifest is None:
            raise PublicationError(
                f"Cannot restore {ds} version '{publication_id}': {target_rec.integrity_detail}",
                dataset=ds,
                publication_id=publication_id,
                rolled_back=False,
            )

        prev_ok, prev_manifest, _ = (
            _verify_file_set(
                ds_paths.latest_register,
                ds_paths.latest_summary,
                ds_paths.latest_manifest,
                ds,
            )
            if any(p.exists() for p in ds_paths.latest_files())
            else (False, None, "No existing Latest")
        )
        prev_pub_id = prev_manifest.publication_id if (prev_ok and prev_manifest) else None

        if prev_pub_id is not None:
            prev_hist_dir = ds_paths.historical_dir / prev_pub_id
            if not prev_hist_dir.exists():
                _archive_file_set(
                    ds_paths.latest_register,
                    ds_paths.latest_summary,
                    ds_paths.latest_manifest,
                    prev_hist_dir,
                    ds_paths,
                )

        ok, locked_file, detail = _restore_latest_from_history(
            ds_paths, publication_id, replacer=replacer
        )
        if not ok:
            rb_ok = False
            if prev_pub_id is not None:
                rb_ok, _, _ = _restore_latest_from_history(ds_paths, prev_pub_id, replacer=replacer)
            journal.append(
                publication_id=publication_id,
                state=JournalState.ROLLED_BACK if rb_ok else JournalState.RECOVERY_REQUIRED,
                operation="restore",
                previous_publication_id=prev_pub_id,
                locked_file=str(locked_file) if locked_file else None,
                detail=f"Restoration failed ({detail}); rollback={'ok' if rb_ok else 'failed'}",
            )
            if locked_file is not None:
                raise PublicationFileLockError(
                    message=f"Cannot restore {ds}: {detail}",
                    dataset=ds,
                    publication_id=publication_id,
                    locked_file=locked_file,
                    rolled_back=rb_ok,
                )
            raise PublicationError(
                message=f"Cannot restore {ds}: {detail}",
                dataset=ds,
                publication_id=publication_id,
                rolled_back=rb_ok,
            )

        journal.append(
            publication_id=publication_id,
            state=JournalState.MANUAL_RESTORE,
            operation="restore",
            previous_publication_id=prev_pub_id,
            detail=f"Manually restored {ds} publication {publication_id}",
        )

        return PublicationResult(
            dataset=ds,
            publication_id=publication_id,
            latest_files=ds_paths.latest_files(),
            historical_dir=ds_paths.historical_dir / publication_id,
            manifest=target_rec.manifest,
            previous_publication_id=prev_pub_id,
        )


def recover_missing_or_corrupted_latest(
    dataset: str,
    paths: PowerBIPaths | None = None,
    settings: PowerBISettings | None = None,
    settings_path: str | Path = "config/settings.yaml",
    replacer: Callable[[Path, Path], None] = _replace_file,
) -> RecoveryResult:
    """Recovers missing or corrupted Latest/ from the most recent valid complete historical version."""
    if paths is None or settings is None:
        resolved_paths, resolved_settings = resolve_powerbi_paths(settings_path=settings_path)
        paths = paths or resolved_paths
        settings = settings or resolved_settings

    ds = normalize_dataset(dataset)
    paths.ensure_directories()
    ds_paths = paths.for_dataset(ds)
    journal = PublicationJournal(ds, ds_paths.journal_file)

    with DatasetLock(
        dataset=ds,
        lock_path=ds_paths.lock_file,
        publication_id="recover_latest",
        operation="recover",
        stale_lock_seconds=settings.stale_lock_seconds,
    ):
        latest_ok, latest_manifest, latest_reason = _verify_file_set(
            ds_paths.latest_register,
            ds_paths.latest_summary,
            ds_paths.latest_manifest,
            ds,
        )
        if latest_ok and latest_manifest is not None:
            return RecoveryResult(
                dataset=ds,
                recovered=False,
                action_taken="already_valid",
                restored_publication_id=latest_manifest.publication_id,
                detail="Latest publication is intact and verified.",
            )

        records = list_historical_publications(ds, paths=paths)
        valid_candidates = [
            r
            for r in records
            if r.integrity_valid
            and r.manifest is not None
            and r.manifest.dataset == ds
            and str(getattr(r.manifest, "artifact_kind", "published")).strip().lower() == "published"
        ]
        if not valid_candidates:
            raise PublicationError(
                f"Latest {ds} is missing or corrupted ({latest_reason}), and no valid historical "
                "publication exists. Manual intervention required.",
                dataset=ds,
                publication_id="recover_latest",
                rolled_back=False,
            )

        chosen = valid_candidates[0]
        ok, _, detail = _restore_latest_from_history(
            ds_paths, chosen.publication_id, replacer=replacer
        )
        if not ok:
            raise PublicationError(
                f"Failed to recover Latest {ds} from {chosen.publication_id}: {detail}",
                dataset=ds,
                publication_id=chosen.publication_id,
                rolled_back=False,
            )

        journal.append(
            publication_id=chosen.publication_id,
            state=JournalState.RECOVERY_RESTORE,
            operation="recover",
            detail=f"Recovered missing/corrupted Latest ({latest_reason}) from {chosen.publication_id}",
            extra={"source": "history_recovery", "reason": latest_reason},
        )
        return RecoveryResult(
            dataset=ds,
            recovered=True,
            action_taken="recovered_from_history",
            restored_publication_id=chosen.publication_id,
            detail=f"Restored complete valid version {chosen.publication_id}",
        )
