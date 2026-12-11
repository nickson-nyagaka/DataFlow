"""RDQA audit event logger — append-only JSONL, mirrors OverrideManager style.

Stores event metadata only (counts, hashes, IDs of versions) — never raw
client identifiers or row-level PII.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


class RdqaAuditLogger:
    """Append-only JSONL audit trail for RDQA workflow events."""

    def __init__(self, audit_log_path: Path | str = "runtime/audit/rdqa_log.jsonl") -> None:
        self.audit_log_path = Path(audit_log_path)
        self.audit_log_path.parent.mkdir(parents=True, exist_ok=True)

    def log(self, event: str, **fields: Any) -> None:
        record = {
            "timestamp": datetime.now(UTC).isoformat(),
            "event": event,
            **{k: v for k, v in fields.items() if v is not None},
        }
        with open(self.audit_log_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(record, default=str) + "\n")
