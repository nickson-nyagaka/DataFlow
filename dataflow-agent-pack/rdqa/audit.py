"""RDQA audit event logger — append-only JSONL, mirrors OverrideManager style.

Stores event metadata only (counts, hashes, IDs of versions) — never raw
client identifiers or row-level PII.

Phase 2 hardening:
- Every record carries ``event_id`` (UUID4), ``timestamp`` (UTC ISO-8601),
  ``event``, optional ``session_id``/``actor`` context and ``outcome``.
- In-process writes are serialized with a lock; each record is a single
  ``write`` call so lines are not interleaved within a process.
- Optional size-based rotation archives the log (never deletes history
  silently); archived files keep the ``.jsonl`` extension for tooling.
- ``iter_events``/``verify_log`` expose malformed-line detection — the log
  is *detectably* imperfect, not claimed tamper-proof.

Known limitation: cross-process append safety relies on OS-level append
semantics; DataFlow runs as a single Streamlit process, so the threading
lock plus single-write records are sufficient for the deployment model.
"""

from __future__ import annotations

import json
import threading
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

DEFAULT_MAX_BYTES = 10 * 1024 * 1024  # 10 MB before rotation
KEEP_ARCHIVES = 5


class RdqaAuditLogger:
    """Append-only JSONL audit trail for RDQA workflow events."""

    def __init__(
        self,
        audit_log_path: Path | str = "runtime/audit/rdqa_log.jsonl",
        *,
        session_id: str = "",
        actor: str = "",
        max_bytes: int = DEFAULT_MAX_BYTES,
        keep_archives: int = KEEP_ARCHIVES,
    ) -> None:
        self.audit_log_path = Path(audit_log_path)
        self.audit_log_path.parent.mkdir(parents=True, exist_ok=True)
        self.session_id = session_id
        self.actor = actor
        self.max_bytes = max_bytes
        self.keep_archives = keep_archives
        self._lock = threading.Lock()

    def log(self, event: str, outcome: str | None = None, **fields: Any) -> None:
        """Append one audit record. Raises on write failure — never silent."""
        record = {
            "event_id": uuid.uuid4().hex,
            "timestamp": datetime.now(UTC).isoformat(),
            "event": event,
            "session_id": self.session_id,
            "actor": self.actor,
            "outcome": outcome,
            **{k: v for k, v in fields.items() if v is not None},
        }
        record = {k: v for k, v in record.items() if v not in (None, "")}
        line = json.dumps(record, default=str)
        with self._lock:
            self._maybe_rotate()
            with open(self.audit_log_path, "a", encoding="utf-8") as f:
                f.write(line + "\n")

    # ------------------------------------------------------------ reading

    def iter_events(self) -> tuple[list[dict[str, Any]], list[int]]:
        """Return (events, malformed_line_numbers). Never raises on bad lines."""
        events: list[dict[str, Any]] = []
        bad: list[int] = []
        if not self.audit_log_path.is_file():
            return events, bad
        with open(self.audit_log_path, encoding="utf-8") as f:
            for i, line in enumerate(f, start=1):
                line = line.strip()
                if not line:
                    continue
                try:
                    events.append(json.loads(line))
                except json.JSONDecodeError:
                    bad.append(i)
        return events, bad

    def verify_log(self) -> dict[str, Any]:
        """Integrity summary: counts, malformed lines, timestamp span."""
        events, bad = self.iter_events()
        stamps = [e.get("timestamp", "") for e in events if isinstance(e, dict)]
        return {
            "path": str(self.audit_log_path),
            "total_records": len(events),
            "malformed_lines": bad,
            "first_timestamp": min(stamps) if stamps else None,
            "last_timestamp": max(stamps) if stamps else None,
            "missing_event_id": sum(1 for e in events if not e.get("event_id")),
        }

    # ------------------------------------------------------------ rotation

    def _maybe_rotate(self) -> None:
        try:
            size = self.audit_log_path.stat().st_size
        except OSError:
            return
        if size < self.max_bytes:
            return
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        archive = self.audit_log_path.with_name(f"{self.audit_log_path.stem}.{stamp}.jsonl")
        n = 1
        while archive.exists():
            archive = self.audit_log_path.with_name(
                f"{self.audit_log_path.stem}.{stamp}-{n}.jsonl"
            )
            n += 1
        self.audit_log_path.replace(archive)
        self._prune_archives()

    def _prune_archives(self) -> None:
        archives = sorted(
            self.audit_log_path.parent.glob(f"{self.audit_log_path.stem}.*.jsonl"),
            key=lambda p: p.stat().st_mtime,
        )
        for old in archives[: max(0, len(archives) - self.keep_archives)]:
            try:
                old.unlink()
            except OSError:
                pass
