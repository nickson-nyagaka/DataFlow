"""Publication manifests, SHA-256 integrity checks, and crash-safe publication journal."""

from __future__ import annotations

import hashlib
import json
import os
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from core.powerbi.config import PowerBIDataset
from core.version import get_app_version_label

_CHUNK_SIZE = 65536


def compute_file_sha256(path: str | Path) -> str:
    """Computes the lowercase hex SHA-256 digest of a file."""
    p = Path(path)
    hasher = hashlib.sha256()
    with open(p, "rb") as f:
        while chunk := f.read(_CHUNK_SIZE):
            hasher.update(chunk)
    return hasher.hexdigest()


def verify_file_sha256(path: str | Path, expected_sha256: str) -> bool:
    """Returns True iff the file exists and its SHA-256 matches expected_sha256."""
    p = Path(path)
    if not p.is_file():
        return False
    try:
        return compute_file_sha256(p) == expected_sha256.strip().lower()
    except OSError:
        return False


class PublicationFileRecord(BaseModel):
    """Integrity record for a single published file."""

    filename: str
    sha256: str
    size_bytes: int = Field(ge=0)


class OneDriveSyncRecord(BaseModel):
    """OneDrive cloud synchronisation status tracked independently of local publish."""

    status: str = "pending"
    last_checked: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())
    diagnostic: str = ""


class PublicationManifest(BaseModel):
    """Independent per-dataset publication manifest (KVP_manifest.json or AGYW_manifest.json)."""

    schema_version: str = "1.0"
    dataset: PowerBIDataset
    population: str
    reporting_period: str = "SEM"
    reporting_year: int
    publication_id: str
    publication_timestamp: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())
    source_processing_session_id: str
    validation_status: str = "passed"
    application_version: str = Field(default_factory=get_app_version_label)
    register_row_count: int = Field(ge=0)
    summary_dimensions: dict[str, int] = Field(default_factory=dict)
    indicator_count: int = Field(default=0, ge=0)
    mask_identifiers: bool = False
    artifact_kind: str = "published"
    publication_source: str = "authorized_pipeline_publication"
    replacement_reason: str = "initial_publication"
    approved_replacement: bool = True
    previous_publication_id: str | None = None
    source_powerbi_root: str = ""
    files: dict[str, PublicationFileRecord] = Field(default_factory=dict)
    onedrive_sync: OneDriveSyncRecord = Field(default_factory=OneDriveSyncRecord)

    def write_json(self, path: str | Path) -> Path:
        """Writes the manifest atomically to disk with UTF-8 encoding."""
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(p.suffix + ".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(self.model_dump_json(indent=2))
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, p)
        return p

    @classmethod
    def from_file(cls, path: str | Path) -> PublicationManifest:
        """Loads and validates a manifest JSON file."""
        p = Path(path)
        raw = p.read_text(encoding="utf-8")
        return cls.model_validate_json(raw)


class JournalState(StrEnum):
    """Explicit transaction states for the crash-safe publication journal."""

    LOCK_ACQUIRED = "LOCK_ACQUIRED"
    STAGING = "STAGING"
    VALIDATED = "VALIDATED"
    ARCHIVING_PREVIOUS = "ARCHIVING_PREVIOUS"
    REPLACING_LATEST = "REPLACING_LATEST"
    VERIFYING_LATEST = "VERIFYING_LATEST"
    COMPLETED = "COMPLETED"
    ABORTED_PRE_COMMIT = "ABORTED_PRE_COMMIT"
    ROLLING_BACK = "ROLLING_BACK"
    ROLLED_BACK = "ROLLED_BACK"
    RECOVERED_FROM_CRASH = "RECOVERED_FROM_CRASH"
    RECOVERY_REQUIRED = "RECOVERY_REQUIRED"
    MANUAL_RESTORE = "MANUAL_RESTORE"
    RECOVERY_RESTORE = "RECOVERY_RESTORE"
    OVERWRITE_BLOCKED = "OVERWRITE_BLOCKED"


TERMINAL_STATES: frozenset[JournalState] = frozenset(
    {
        JournalState.COMPLETED,
        JournalState.ABORTED_PRE_COMMIT,
        JournalState.ROLLED_BACK,
        JournalState.RECOVERED_FROM_CRASH,
        JournalState.RECOVERY_REQUIRED,
        JournalState.MANUAL_RESTORE,
        JournalState.RECOVERY_RESTORE,
        JournalState.OVERWRITE_BLOCKED,
    }
)

COMMIT_CRITICAL_STATES: frozenset[JournalState] = frozenset(
    {
        JournalState.REPLACING_LATEST,
        JournalState.VERIFYING_LATEST,
        JournalState.ROLLING_BACK,
    }
)


class JournalEntry(BaseModel):
    """Single append-only event in a dataset's publication journal."""

    timestamp: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())
    dataset: PowerBIDataset
    publication_id: str
    operation: str = "publish"
    state: JournalState
    previous_publication_id: str | None = None
    locked_file: str | None = None
    detail: str = ""
    extra: dict[str, Any] = Field(default_factory=dict)


class PublicationJournal:
    """Append-only JSONL journal for per-dataset crash recovery and auditability."""

    def __init__(self, dataset: PowerBIDataset, journal_path: str | Path) -> None:
        self.dataset = dataset
        self.journal_path = Path(journal_path)

    def append(
        self,
        publication_id: str,
        state: JournalState,
        operation: str = "publish",
        previous_publication_id: str | None = None,
        locked_file: str | None = None,
        detail: str = "",
        extra: dict[str, Any] | None = None,
    ) -> JournalEntry:
        """Appends a journal entry and fsyncs to disk."""
        self.journal_path.parent.mkdir(parents=True, exist_ok=True)
        entry = JournalEntry(
            dataset=self.dataset,
            publication_id=publication_id,
            operation=operation,
            state=state,
            previous_publication_id=previous_publication_id,
            locked_file=locked_file,
            detail=detail,
            extra=extra or {},
        )
        with open(self.journal_path, "a", encoding="utf-8") as f:
            f.write(entry.model_dump_json() + "\n")
            f.flush()
            os.fsync(f.fileno())
        return entry

    def read_entries(self) -> list[JournalEntry]:
        """Reads all valid entries from the journal file."""
        if not self.journal_path.is_file():
            return []
        entries: list[JournalEntry] = []
        with open(self.journal_path, encoding="utf-8") as f:
            for line in f:
                stripped = line.strip()
                if not stripped:
                    continue
                try:
                    entries.append(JournalEntry.model_validate_json(stripped))
                except Exception:
                    # Ignore a partially flushed trailing line after a hard power loss
                    continue
        return entries

    def latest_entry(self) -> JournalEntry | None:
        """Returns the most recent journal entry, or None if empty."""
        entries = self.read_entries()
        return entries[-1] if entries else None

    def latest_transaction_entries(self) -> list[JournalEntry]:
        """Returns all entries belonging to the most recent publication_id."""
        entries = self.read_entries()
        if not entries:
            return []
        last_pub_id = entries[-1].publication_id
        return [e for e in entries if e.publication_id == last_pub_id]

    def has_incomplete_transaction(self) -> JournalEntry | None:
        """Returns the last entry if the latest transaction did not reach a terminal state."""
        last = self.latest_entry()
        if last is None:
            return None
        if last.state not in TERMINAL_STATES:
            return last
        return None
