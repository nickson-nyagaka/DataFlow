"""Crash-safe staged publication, verification, rollback, and startup recovery."""

from __future__ import annotations

import logging
import os
import shutil
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from core.config_models import PowerBISettings
from core.powerbi.config import DatasetPaths, PowerBIDataset, PowerBIPaths, normalize_dataset
from core.powerbi.locking import DatasetLock
from core.powerbi.metadata import (
    COMMIT_CRITICAL_STATES,
    JournalState,
    PublicationFileRecord,
    PublicationJournal,
    PublicationManifest,
    compute_file_sha256,
    verify_file_sha256,
)
from core.version import get_app_version_label

logger = logging.getLogger("dataflow.powerbi.publisher")


class PublicationError(RuntimeError):
    """Raised when a Power BI publication fails."""

    def __init__(
        self,
        message: str,
        dataset: PowerBIDataset,
        publication_id: str,
        rolled_back: bool = False,
        staging_dir: Path | None = None,
    ) -> None:
        self.dataset = dataset
        self.publication_id = publication_id
        self.rolled_back = rolled_back
        self.staging_dir = staging_dir
        super().__init__(message)


class PublicationFileLockError(PublicationError):
    """Raised when Power BI Desktop or another process locks a target file in Latest/."""

    def __init__(
        self,
        message: str,
        dataset: PowerBIDataset,
        publication_id: str,
        locked_file: Path,
        rolled_back: bool = False,
        staging_dir: Path | None = None,
    ) -> None:
        self.locked_file = locked_file
        super().__init__(
            message=message,
            dataset=dataset,
            publication_id=publication_id,
            rolled_back=rolled_back,
            staging_dir=staging_dir,
        )


@dataclass(frozen=True)
class PublicationResult:
    """Result of a verified, completed Power BI publication."""

    dataset: PowerBIDataset
    publication_id: str
    latest_files: tuple[Path, Path, Path]
    historical_dir: Path
    manifest: PublicationManifest
    previous_publication_id: str | None


@dataclass(frozen=True)
class RecoveryResult:
    """Result of startup crash recovery inspection."""

    dataset: PowerBIDataset
    recovered: bool
    action_taken: str
    restored_publication_id: str | None = None
    detail: str = ""


def _replace_file(src: Path, dst: Path) -> None:
    """Copies src into a temp file in dst's directory and replaces dst."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp_dst = dst.with_name(f".{dst.name}.{uuid.uuid4().hex[:8]}.tmp")
    try:
        shutil.copy2(src, tmp_dst)
        os.replace(tmp_dst, dst)
    finally:
        if tmp_dst.exists():
            try:
                tmp_dst.unlink()
            except OSError:
                pass


def _verify_file_set(
    reg_path: Path,
    sum_path: Path,
    man_path: Path,
    expected_dataset: PowerBIDataset,
) -> tuple[bool, PublicationManifest | None, str]:
    """Verifies completeness, manifest readability, and SHA-256s for a 3-file publication set."""
    for p in (reg_path, sum_path, man_path):
        if not p.is_file():
            return False, None, f"Missing file: {p.name}"

    try:
        manifest = PublicationManifest.from_file(man_path)
    except Exception as exc:
        return False, None, f"Unreadable manifest {man_path.name}: {exc}"

    if manifest.dataset != expected_dataset:
        return False, None, f"Manifest dataset mismatch: {manifest.dataset} != {expected_dataset}"

    if str(getattr(manifest, "artifact_kind", "published")).strip().lower() != "published":
        return False, None, f"Refusing non-published artifact kind: {manifest.artifact_kind!r}"

    reg_rec = manifest.files.get("register")
    sum_rec = manifest.files.get("summary")
    if reg_rec is None or sum_rec is None:
        return False, None, "Manifest missing register or summary file records"

    if not verify_file_sha256(reg_path, reg_rec.sha256):
        return False, None, f"Checksum mismatch for {reg_path.name}"
    if not verify_file_sha256(sum_path, sum_rec.sha256):
        return False, None, f"Checksum mismatch for {sum_path.name}"

    return True, manifest, "OK"


def _archive_file_set(
    src_reg: Path,
    src_sum: Path,
    src_man: Path,
    hist_pub_dir: Path,
    ds_paths: DatasetPaths,
) -> None:
    """Copies a complete publication set into Historical/<DATASET>/<publication_id>/ and verifies it."""
    hist_pub_dir.mkdir(parents=True, exist_ok=True)
    dst_reg = hist_pub_dir / ds_paths.latest_register.name
    dst_sum = hist_pub_dir / ds_paths.latest_summary.name
    dst_man = hist_pub_dir / ds_paths.latest_manifest.name

    _replace_file(src_reg, dst_reg)
    _replace_file(src_sum, dst_sum)
    _replace_file(src_man, dst_man)

    ok, _, reason = _verify_file_set(dst_reg, dst_sum, dst_man, ds_paths.dataset)
    if not ok:
        raise RuntimeError(f"Failed to verify archived historical snapshot: {reason}")


def _restore_latest_from_history(
    ds_paths: DatasetPaths,
    hist_pub_id: str,
    replacer: Callable[[Path, Path], None] = _replace_file,
) -> tuple[bool, Path | None, str]:
    """Restores Latest/ from a verified historical publication directory."""
    hist_dir = ds_paths.historical_dir / hist_pub_id
    h_reg = hist_dir / ds_paths.latest_register.name
    h_sum = hist_dir / ds_paths.latest_summary.name
    h_man = hist_dir / ds_paths.latest_manifest.name

    ok, _, reason = _verify_file_set(h_reg, h_sum, h_man, ds_paths.dataset)
    if not ok:
        return False, None, f"Historical snapshot {hist_pub_id} is invalid: {reason}"

    pairs = (
        (h_reg, ds_paths.latest_register),
        (h_sum, ds_paths.latest_summary),
        (h_man, ds_paths.latest_manifest),
    )
    for src, dst in pairs:
        try:
            replacer(src, dst)
        except OSError as exc:
            return False, dst, f"Failed to restore {dst.name}: {exc}"

    ok_latest, _, reason_latest = _verify_file_set(
        ds_paths.latest_register,
        ds_paths.latest_summary,
        ds_paths.latest_manifest,
        ds_paths.dataset,
    )
    if not ok_latest:
        return False, None, f"Restored Latest verification failed: {reason_latest}"
    return True, None, "Restored and verified"


def _remove_partial_latest(ds_paths: DatasetPaths) -> tuple[bool, Path | None, str]:
    """Removes partial Latest/ files when rolling back an initial (no-previous) publish."""
    for p in ds_paths.latest_files():
        if p.exists():
            try:
                p.unlink()
            except OSError as exc:
                return False, p, f"Failed to clean partial {p.name}: {exc}"
    return True, None, "Cleaned partial initial publication"


def recover_incomplete_publication(
    dataset: str,
    paths: PowerBIPaths,
    replacer: Callable[[Path, Path], None] = _replace_file,
) -> RecoveryResult:
    """Checks the dataset journal for an incomplete transaction and recovers Latest/ if needed."""
    ds = normalize_dataset(dataset)
    ds_paths = paths.for_dataset(ds)
    journal = PublicationJournal(ds, ds_paths.journal_file)

    last_entry = journal.latest_entry()
    if last_entry is None:
        return RecoveryResult(dataset=ds, recovered=False, action_taken="none", detail="Clean journal")

    if last_entry.state == JournalState.RECOVERY_REQUIRED:
        return RecoveryResult(
            dataset=ds,
            recovered=False,
            action_taken="blocked",
            detail=f"Unresolved previous recovery failure for {last_entry.publication_id}",
        )

    incomplete = journal.has_incomplete_transaction()
    if incomplete is None:
        return RecoveryResult(dataset=ds, recovered=False, action_taken="none", detail="Last transaction terminal")

    pub_id = incomplete.publication_id
    prev_id = incomplete.previous_publication_id

    if incomplete.state in COMMIT_CRITICAL_STATES:
        if prev_id:
            ok, locked_file, detail = _restore_latest_from_history(ds_paths, prev_id, replacer=replacer)
            if ok:
                journal.append(
                    publication_id=pub_id,
                    state=JournalState.RECOVERED_FROM_CRASH,
                    previous_publication_id=prev_id,
                    detail=f"Startup crash recovery restored {prev_id} from {incomplete.state}",
                )
                return RecoveryResult(
                    dataset=ds,
                    recovered=True,
                    action_taken="restored_previous",
                    restored_publication_id=prev_id,
                    detail=detail,
                )
            journal.append(
                publication_id=pub_id,
                state=JournalState.RECOVERY_REQUIRED,
                previous_publication_id=prev_id,
                locked_file=str(locked_file) if locked_file else None,
                detail=detail,
            )
            return RecoveryResult(
                dataset=ds,
                recovered=False,
                action_taken="recovery_failed",
                detail=detail,
            )

        ok, locked_file, detail = _remove_partial_latest(ds_paths)
        if ok:
            journal.append(
                publication_id=pub_id,
                state=JournalState.RECOVERED_FROM_CRASH,
                detail=f"Startup crash recovery cleaned partial initial publish from {incomplete.state}",
            )
            return RecoveryResult(
                dataset=ds,
                recovered=True,
                action_taken="cleaned_partial_initial",
                detail=detail,
            )
        journal.append(
            publication_id=pub_id,
            state=JournalState.RECOVERY_REQUIRED,
            locked_file=str(locked_file) if locked_file else None,
            detail=detail,
        )
        return RecoveryResult(dataset=ds, recovered=False, action_taken="recovery_failed", detail=detail)

    # Pre-commit interruption: Latest/ was not touched
    journal.append(
        publication_id=pub_id,
        state=JournalState.ABORTED_PRE_COMMIT,
        previous_publication_id=prev_id,
        detail=f"Aborted incomplete pre-commit transaction at {incomplete.state}",
    )
    return RecoveryResult(
        dataset=ds,
        recovered=True,
        action_taken="aborted_pre_commit",
        detail=f"Pre-commit state {incomplete.state} aborted cleanly",
    )


_DISALLOWED_DEFAULT_SOURCES: tuple[str, ...] = (
    "default",
    "template",
    "seed",
    "startup",
    "background",
    "bootstrap",
    "auto_copy",
)


def _is_disallowed_source_or_session(
    publication_source: str,
    session_id: str,
    is_default_template: bool,
) -> bool:
    if is_default_template:
        return True
    src_l = (publication_source or "").strip().lower()
    sess_l = (session_id or "").strip().lower()
    if any(tok in src_l for tok in _DISALLOWED_DEFAULT_SOURCES):
        return True
    if sess_l in ("", "default", "template", "seed", "default_template"):
        return True
    return False


def publish_staged_files(
    dataset: str,
    paths: PowerBIPaths,
    settings: PowerBISettings,
    population: str,
    reporting_period: str,
    reporting_year: int,
    source_processing_session_id: str,
    register_row_count: int,
    summary_dimensions: dict[str, int],
    indicator_count: int,
    stage_fn: Callable[[Path, Path, Path], None],
    validate_fn: Callable[[Path, Path], None] | None = None,
    application_version: str | None = None,
    mask_identifiers: bool = False,
    publication_id: str | None = None,
    replacer: Callable[[Path, Path], None] = _replace_file,
    allow_replace_existing: bool = True,
    publication_source: str = "authorized_pipeline_publication",
    replacement_reason: str | None = None,
    is_default_template: bool = False,
) -> PublicationResult:
    """Executes the full staged, locked, journaled publication workflow for a dataset.

    Args:
        dataset: 'KVP' or 'AGYW'.
        paths: Resolved PowerBIPaths.
        settings: PowerBISettings.
        stage_fn: Callable(staging_dir, staged_register_path, staged_summary_path) writing both files.
        validate_fn: Optional callable(staged_register_path, staged_summary_path) raising on invalid output.
        replacer: File replacement callable (injectable for lock/crash testing).
        allow_replace_existing: Must be True to replace an existing valid Latest/ publication.
        publication_source: Originating workflow identifier for audit provenance.
        replacement_reason: Human-readable reason logged on replacement.
        is_default_template: Guards against accidental writes of default/template datasets to Latest/.
    """
    ds = normalize_dataset(dataset)
    paths.ensure_directories()
    ds_paths = paths.for_dataset(ds)
    pub_id = publication_id or f"{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}_{uuid.uuid4().hex[:8]}"
    journal = PublicationJournal(ds, ds_paths.journal_file)

    if _is_disallowed_source_or_session(publication_source, source_processing_session_id, is_default_template):
        logger.warning(
            "Blocked unauthorized default/template write into %s Latest/ (source=%s, session=%s)",
            ds,
            publication_source,
            source_processing_session_id,
        )
        journal.append(
            publication_id=pub_id,
            state=JournalState.OVERWRITE_BLOCKED,
            operation="publish",
            detail=(
                f"Blocked default/template or invalid source '{publication_source}' "
                f"(session='{source_processing_session_id}')"
            ),
            extra={"source": publication_source},
        )
        raise PublicationError(
            f"Refusing to write default or template dataset into {ds} Latest/ "
            f"(source='{publication_source}').",
            dataset=ds,
            publication_id=pub_id,
            rolled_back=False,
        )

    with DatasetLock(
        dataset=ds,
        lock_path=ds_paths.lock_file,
        publication_id=pub_id,
        operation="publish",
        stale_lock_seconds=settings.stale_lock_seconds,
    ):
        recovery = recover_incomplete_publication(ds, paths, replacer=replacer)
        if recovery.action_taken in ("blocked", "recovery_failed"):
            raise PublicationError(
                f"Cannot publish {ds}: unresolved recovery state ({recovery.detail})",
                dataset=ds,
                publication_id=pub_id,
                rolled_back=False,
            )

        # Inspect current Latest/ before starting
        prev_ok, prev_manifest, prev_reason = _verify_latest_complete(
            ds_paths.latest_register,
            ds_paths.latest_summary,
            ds_paths.latest_manifest,
            ds,
        ) if any(p.exists() for p in ds_paths.latest_files()) else (False, None, "No existing Latest")

        if any(p.exists() for p in ds_paths.latest_files()) and not prev_ok:
            raise PublicationError(
                f"Cannot publish {ds}: existing Latest/ is corrupted or incomplete ({prev_reason}). "
                "Run recovery before publishing.",
                dataset=ds,
                publication_id=pub_id,
                rolled_back=False,
            )

        prev_pub_id = prev_manifest.publication_id if prev_manifest else None
        if prev_ok and prev_pub_id is not None and not allow_replace_existing:
            logger.warning(
                "Blocked unapproved overwrite of valid %s Latest/ (%s) from source=%s",
                ds,
                prev_pub_id,
                publication_source,
            )
            journal.append(
                publication_id=pub_id,
                state=JournalState.OVERWRITE_BLOCKED,
                operation="publish",
                previous_publication_id=prev_pub_id,
                detail=f"Blocked unapproved replacement of existing {ds} Latest/ ({prev_pub_id})",
                extra={"source": publication_source, "reason": replacement_reason or "unapproved"},
            )
            raise PublicationError(
                f"Replacing existing published {ds} Latest/ dataset ({prev_pub_id}) requires explicit approval.",
                dataset=ds,
                publication_id=pub_id,
                rolled_back=False,
            )

        resolved_reason = replacement_reason or (
            "user_approved_replacement" if prev_pub_id is not None else "initial_publication"
        )

        journal.append(
            publication_id=pub_id,
            state=JournalState.LOCK_ACQUIRED,
            previous_publication_id=prev_pub_id,
            detail=resolved_reason,
            extra={"source": publication_source},
        )

        staging_dir = ds_paths.staging_dir / pub_id
        staging_dir.mkdir(parents=True, exist_ok=True)
        staged_reg = staging_dir / ds_paths.latest_register.name
        staged_sum = staging_dir / ds_paths.latest_summary.name
        staged_man = staging_dir / ds_paths.latest_manifest.name

        try:
            journal.append(
                publication_id=pub_id,
                state=JournalState.STAGING,
                previous_publication_id=prev_pub_id,
            )
            stage_fn(staging_dir, staged_reg, staged_sum)

            if not staged_reg.is_file() or not staged_sum.is_file():
                raise PublicationError(
                    f"Staging did not produce expected files for {ds}.",
                    dataset=ds,
                    publication_id=pub_id,
                    staging_dir=staging_dir,
                )

            if validate_fn is not None:
                validate_fn(staged_reg, staged_sum)

            reg_sha = compute_file_sha256(staged_reg)
            sum_sha = compute_file_sha256(staged_sum)
            manifest = PublicationManifest(
                dataset=ds,
                population=population,
                reporting_period=reporting_period,
                reporting_year=reporting_year,
                publication_id=pub_id,
                source_processing_session_id=source_processing_session_id,
                validation_status="passed",
                application_version=application_version or get_app_version_label(),
                register_row_count=register_row_count,
                summary_dimensions=summary_dimensions,
                indicator_count=indicator_count,
                mask_identifiers=mask_identifiers,
                artifact_kind="published",
                publication_source=publication_source,
                replacement_reason=resolved_reason,
                approved_replacement=True,
                previous_publication_id=prev_pub_id,
                source_powerbi_root=str(paths.root.resolve()),
                files={
                    "register": PublicationFileRecord(
                        filename=staged_reg.name,
                        sha256=reg_sha,
                        size_bytes=staged_reg.stat().st_size,
                    ),
                    "summary": PublicationFileRecord(
                        filename=staged_sum.name,
                        sha256=sum_sha,
                        size_bytes=staged_sum.stat().st_size,
                    ),
                },
            )
            manifest.write_json(staged_man)

            journal.append(
                publication_id=pub_id,
                state=JournalState.VALIDATED,
                previous_publication_id=prev_pub_id,
            )
        except Exception as exc:
            journal.append(
                publication_id=pub_id,
                state=JournalState.ABORTED_PRE_COMMIT,
                previous_publication_id=prev_pub_id,
                detail=str(exc),
            )
            if isinstance(exc, PublicationError):
                raise
            raise PublicationError(
                f"Pre-commit validation/staging failed for {ds}: {exc}",
                dataset=ds,
                publication_id=pub_id,
                rolled_back=False,
                staging_dir=staging_dir,
            ) from exc

        # Archive previous Latest (if any) AND new validated set into Historical/
        hist_new_dir = ds_paths.historical_dir / pub_id
        try:
            journal.append(
                publication_id=pub_id,
                state=JournalState.ARCHIVING_PREVIOUS,
                previous_publication_id=prev_pub_id,
            )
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
            _archive_file_set(staged_reg, staged_sum, staged_man, hist_new_dir, ds_paths)
        except Exception as exc:
            journal.append(
                publication_id=pub_id,
                state=JournalState.ABORTED_PRE_COMMIT,
                previous_publication_id=prev_pub_id,
                detail=f"Historical archival failed before Latest replacement: {exc}",
            )
            raise PublicationError(
                f"Historical archival failed for {ds}: {exc}",
                dataset=ds,
                publication_id=pub_id,
                rolled_back=False,
                staging_dir=staging_dir,
            ) from exc

        # Commit phase: replace Latest/ files and verify
        journal.append(
            publication_id=pub_id,
            state=JournalState.REPLACING_LATEST,
            previous_publication_id=prev_pub_id,
        )

        pairs = (
            (staged_reg, ds_paths.latest_register),
            (staged_sum, ds_paths.latest_summary),
            (staged_man, ds_paths.latest_manifest),
        )
        for src, dst in pairs:
            try:
                replacer(src, dst)
            except (PermissionError, OSError) as exc:
                return _handle_commit_failure(
                    ds=ds,
                    ds_paths=ds_paths,
                    journal=journal,
                    pub_id=pub_id,
                    prev_pub_id=prev_pub_id,
                    staging_dir=staging_dir,
                    failed_file=dst,
                    error=exc,
                    replacer=replacer,
                )

        journal.append(
            publication_id=pub_id,
            state=JournalState.VERIFYING_LATEST,
            previous_publication_id=prev_pub_id,
        )
        ok_latest, _, verify_reason = _verify_latest_complete(
            ds_paths.latest_register,
            ds_paths.latest_summary,
            ds_paths.latest_manifest,
            ds,
        )
        if not ok_latest:
            return _handle_commit_failure(
                ds=ds,
                ds_paths=ds_paths,
                journal=journal,
                pub_id=pub_id,
                prev_pub_id=prev_pub_id,
                staging_dir=staging_dir,
                failed_file=ds_paths.latest_manifest,
                error=RuntimeError(verify_reason),
                replacer=replacer,
            )

        journal.append(
            publication_id=pub_id,
            state=JournalState.COMPLETED,
            previous_publication_id=prev_pub_id,
            detail=resolved_reason,
            extra={
                "source": publication_source,
                "reason": resolved_reason,
                "rows": register_row_count,
                "root": str(paths.root.resolve()),
            },
        )
        logger.info(
            "Published %s %s to Latest/ (%d rows, source=%s, reason=%s, prev=%s)",
            ds,
            pub_id,
            register_row_count,
            publication_source,
            resolved_reason,
            prev_pub_id,
        )
        shutil.rmtree(staging_dir, ignore_errors=True)

        return PublicationResult(
            dataset=ds,
            publication_id=pub_id,
            latest_files=ds_paths.latest_files(),
            historical_dir=hist_new_dir,
            manifest=manifest,
            previous_publication_id=prev_pub_id,
        )


def _handle_commit_failure(
    ds: PowerBIDataset,
    ds_paths: DatasetPaths,
    journal: PublicationJournal,
    pub_id: str,
    prev_pub_id: str | None,
    staging_dir: Path,
    failed_file: Path,
    error: Exception,
    replacer: Callable[[Path, Path], None],
) -> PublicationResult:
    """Rolls back Latest/ on replacement or verification failure and raises PublicationError."""
    journal.append(
        publication_id=pub_id,
        state=JournalState.ROLLING_BACK,
        previous_publication_id=prev_pub_id,
        locked_file=str(failed_file),
        detail=str(error),
    )

    if prev_pub_id is not None:
        rb_ok, rb_locked, rb_detail = _restore_latest_from_history(ds_paths, prev_pub_id, replacer=replacer)
    else:
        rb_ok, rb_locked, rb_detail = _remove_partial_latest(ds_paths)

    if rb_ok:
        journal.append(
            publication_id=pub_id,
            state=JournalState.ROLLED_BACK,
            previous_publication_id=prev_pub_id,
            locked_file=str(failed_file),
            detail=f"Rolled back cleanly after error on {failed_file.name}: {error}",
        )
    else:
        journal.append(
            publication_id=pub_id,
            state=JournalState.RECOVERY_REQUIRED,
            previous_publication_id=prev_pub_id,
            locked_file=str(rb_locked or failed_file),
            detail=f"Rollback failed: {rb_detail}",
        )

    if isinstance(error, PermissionError):
        raise PublicationFileLockError(
            message=(
                f"Cannot replace {failed_file.name} because it is locked by another application "
                f"(such as Power BI Desktop). Previous valid publication "
                f"{'was restored' if rb_ok else 'requires recovery'}. Staged files retained at {staging_dir}."
            ),
            dataset=ds,
            publication_id=pub_id,
            locked_file=failed_file,
            rolled_back=rb_ok,
            staging_dir=staging_dir,
        ) from error

    raise PublicationError(
        message=(
            f"Publication failed during Latest replacement ({failed_file.name}: {error}). "
            f"Rollback {'succeeded' if rb_ok else 'failed: ' + rb_detail}."
        ),
        dataset=ds,
        publication_id=pub_id,
        rolled_back=rb_ok,
        staging_dir=staging_dir,
    ) from error


def _verify_latest_complete(
    reg_path: Path,
    sum_path: Path,
    man_path: Path,
    dataset: PowerBIDataset,
) -> tuple[bool, PublicationManifest | None, str]:
    """Alias wrapper for verifying a Latest/ file set."""
    return _verify_file_set(reg_path, sum_path, man_path, dataset)
