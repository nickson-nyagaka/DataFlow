"""Dataset-specific OS file locking and stale-lock recovery for Power BI publications."""

from __future__ import annotations

import ctypes
import json
import logging
import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from core.powerbi.config import PowerBIDataset, normalize_dataset

logger = logging.getLogger("dataflow.powerbi.locking")


class DatasetLockError(RuntimeError):
    """Raised when a dataset publication lock cannot be acquired."""

    def __init__(
        self,
        dataset: PowerBIDataset,
        lock_path: Path,
        message: str,
        owner_pid: int | None = None,
        publication_id: str | None = None,
    ) -> None:
        self.dataset = dataset
        self.lock_path = lock_path
        self.owner_pid = owner_pid
        self.publication_id = publication_id
        super().__init__(message)


def is_process_alive(pid: int) -> bool:
    """Checks whether an OS process with the given PID is currently running."""
    if pid <= 0:
        return False
    if sys.platform == "win32":
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        STILL_ACTIVE = 259
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
        if not handle:
            err = ctypes.get_last_error()
            # ERROR_ACCESS_DENIED (5) means process exists but is protected
            return err == 5
        try:
            exit_code = ctypes.c_ulong()
            if kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
                return exit_code.value == STILL_ACTIVE
            return False
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False


def _read_lock_payload(lock_path: Path) -> dict[str, Any] | None:
    """Reads JSON lock metadata safely; returns None if unreadable or malformed."""
    try:
        return json.loads(lock_path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _is_lock_stale(payload: dict[str, Any] | None, stale_lock_seconds: int) -> bool:
    """Determines whether an existing lockfile belongs to a dead or expired process."""
    if payload is None:
        return True

    owner_pid = payload.get("pid")
    if isinstance(owner_pid, int) and not is_process_alive(owner_pid):
        return True

    started_at_raw = payload.get("started_at")
    if isinstance(started_at_raw, str):
        try:
            started_at = datetime.fromisoformat(started_at_raw)
            if started_at.tzinfo is None:
                started_at = started_at.replace(tzinfo=UTC)
            age_seconds = (datetime.now(UTC) - started_at).total_seconds()
            if age_seconds > stale_lock_seconds:
                return True
        except ValueError:
            return True

    return False


class DatasetLock:
    """Exclusive per-dataset lock (KVP and AGYW are independent)."""

    def __init__(
        self,
        dataset: str,
        lock_path: Path,
        publication_id: str,
        operation: str = "publish",
        stale_lock_seconds: int = 300,
    ) -> None:
        self.dataset: PowerBIDataset = normalize_dataset(dataset)
        self.lock_path = Path(lock_path)
        self.publication_id = publication_id
        self.operation = operation
        self.stale_lock_seconds = stale_lock_seconds
        self._acquired = False

    def acquire(self) -> None:
        """Acquires the dataset lock atomically, recovering stale locks if safe."""
        self.lock_path.parent.mkdir(parents=True, exist_ok=True)
        for attempt in range(2):
            try:
                fd = os.open(
                    str(self.lock_path),
                    os.O_CREAT | os.O_EXCL | os.O_WRONLY,
                )
                try:
                    payload = {
                        "dataset": self.dataset,
                        "pid": os.getpid(),
                        "publication_id": self.publication_id,
                        "operation": self.operation,
                        "started_at": datetime.now(UTC).isoformat(),
                    }
                    os.write(fd, json.dumps(payload, indent=2).encode("utf-8"))
                finally:
                    os.close(fd)
                self._acquired = True
                return
            except FileExistsError as exc:
                existing = _read_lock_payload(self.lock_path)
                if attempt == 0 and _is_lock_stale(existing, self.stale_lock_seconds):
                    logger.warning(
                        "Recovering stale Power BI lock for %s (previous pub=%s, pid=%s)",
                        self.dataset,
                        existing.get("publication_id") if existing else "unknown",
                        existing.get("pid") if existing else "unknown",
                    )
                    try:
                        self.lock_path.unlink(missing_ok=True)
                        continue
                    except OSError:
                        pass

                owner_pid = existing.get("pid") if existing else None
                owner_pub = existing.get("publication_id") if existing else None
                raise DatasetLockError(
                    dataset=self.dataset,
                    lock_path=self.lock_path,
                    owner_pid=owner_pid if isinstance(owner_pid, int) else None,
                    publication_id=str(owner_pub) if owner_pub else None,
                    message=(
                        f"A {self.dataset} Power BI {existing.get('operation', 'publication') if existing else 'operation'} "
                        f"is already active (publication_id={owner_pub or 'unknown'})."
                    ),
                ) from exc

    def release(self) -> None:
        """Releases the dataset lock only if owned by this publication_id."""
        if not self._acquired:
            return
        try:
            existing = _read_lock_payload(self.lock_path)
            if existing is None or existing.get("publication_id") == self.publication_id:
                self.lock_path.unlink(missing_ok=True)
        finally:
            self._acquired = False

    def __enter__(self) -> DatasetLock:
        self.acquire()
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        self.release()
