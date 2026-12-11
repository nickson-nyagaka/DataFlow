"""RDQA session/dataset-scoped persistence — file snapshots, no database.

Snapshots live under ``runtime/rdqa/<dataset_key>/`` where ``dataset_key`` is a
sanitized content hash of the source dataset (``input_file_hash``). Keying by
content — not ``session_id`` — is deliberate: ``session_id`` is regenerated on
every app restart, while the file hash is stable, so a confirmed sample can be
recovered after a server restart once the same dataset is re-uploaded and
reprocessed.

What is persisted (on sample confirmation):
- ``versions.json`` — every SampleVersion (drafts excluded, locked + superseded).
- ``sample_<version_id>.parquet`` — the exact confirmed sample rows.
- ``indicator_<version_id>.pkl`` — optional indicator result rows.
- ``state.json`` — population, mode, seed, manual selection IDs, timestamps.

What is NOT persisted: the full eligible frame or the analyzed register —
those require re-running the pipeline. Recovery therefore restores sample
membership, records, versions and prior calculation *results*; indicator
*recomputation* requires the analyzed register from a fresh pipeline run.

Integrity: each SampleVersion carries ``sample_hash`` (SHA-256 over canonical
version fields + sorted record IDs). Snapshots are verified on load; tampering
is detected, not prevented — the audit JSONL remains the accountability trail.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from rdqa.indicators import IndicatorRow
from rdqa.sampling import SampleVersion

RDQA_STORE_ROOT = Path("runtime/rdqa")
_SAFE_KEY = re.compile(r"[^A-Za-z0-9_-]+")


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


def dataset_key(file_hash: str) -> str:
    """Sanitize a dataset identity into a safe single directory name."""
    return _SAFE_KEY.sub("_", str(file_hash or "unknown"))[:64] or "unknown"


def session_dir(file_hash: str) -> Path:
    return RDQA_STORE_ROOT / dataset_key(file_hash)


def sample_hash(version: SampleVersion) -> str:
    """Deterministic integrity hash for a confirmed sample version.

    Covers identity + membership + method + algorithm. Does NOT include
    timestamps (they differ between draft and lock) or PII beyond the already
    pseudonymous record IDs.
    """
    canonical = {
        "version_id": version.version_id,
        "population": version.population,
        "method": version.method,
        "algorithm_version": version.algorithm_version,
        "frame_hash": version.frame_hash,
        "selected_ids": sorted(version.selected_ids),
    }
    payload = json.dumps(canonical, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def verify_sample_integrity(version: SampleVersion) -> bool:
    """Recompute ``sample_hash`` and compare with the stored value."""
    stored = version.sample_hash or ""
    if not stored:
        return False
    return sample_hash(version) == stored


def _version_to_dict(v: SampleVersion) -> dict[str, Any]:
    return asdict(v)


def _version_from_dict(d: dict[str, Any]) -> SampleVersion:
    return SampleVersion(**{k: val for k, val in d.items()
                            if k in SampleVersion.__dataclass_fields__})


def save_snapshot(
    file_hash: str,
    versions: list[SampleVersion],
    sample_frames: dict[str, pd.DataFrame],
    state: dict[str, Any],
    indicator_rows: dict[str, list[IndicatorRow]] | None = None,
) -> Path:
    """Persist confirmed sample versions + records for one dataset.

    ``versions``: all locked versions to retain (history preserved).
    ``sample_frames``: version_id -> exact sampled rows DataFrame.
    ``state``: small JSON-safe workflow state (population, mode, seed,
    manual_ids, timestamps, session_id).
    ``indicator_rows``: optional version_id -> IndicatorRow list (pickled).
    """
    out_dir = session_dir(file_hash)
    out_dir.mkdir(parents=True, exist_ok=True)

    versions_payload = [_version_to_dict(v) for v in versions]
    (out_dir / "versions.json").write_text(
        json.dumps(versions_payload, indent=2, default=str), encoding="utf-8"
    )

    for vid, frame in sample_frames.items():
        safe_vid = _SAFE_KEY.sub("_", str(vid))
        frame.to_parquet(out_dir / f"sample_{safe_vid}.parquet", index=False)

    for vid, rows in (indicator_rows or {}).items():
        safe_vid = _SAFE_KEY.sub("_", str(vid))
        pd.to_pickle(rows, out_dir / f"indicator_{safe_vid}.pkl")

    (out_dir / "state.json").write_text(
        json.dumps(state, indent=2, default=str), encoding="utf-8"
    )
    return out_dir


def load_snapshot(file_hash: str) -> dict[str, Any] | None:
    """Load a persisted snapshot for a dataset. Returns None if absent.

    Performs integrity verification on every loaded version; versions that
    fail are returned with ``integrity_ok=False`` — never silently accepted.
    """
    in_dir = session_dir(file_hash)
    versions_file = in_dir / "versions.json"
    if not versions_file.is_file():
        return None
    try:
        raw = json.loads(versions_file.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {"corrupt": True, "dir": str(in_dir)}

    versions: list[SampleVersion] = []
    for d in raw:
        try:
            versions.append(_version_from_dict(d))
        except (TypeError, KeyError):
            continue

    state_file = in_dir / "state.json"
    state = {}
    if state_file.is_file():
        try:
            state = json.loads(state_file.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            state = {}

    frames: dict[str, pd.DataFrame] = {}
    indicators: dict[str, list[IndicatorRow]] = {}
    for v in versions:
        safe_vid = _SAFE_KEY.sub("_", str(v.version_id))
        sp = in_dir / f"sample_{safe_vid}.parquet"
        if sp.is_file():
            try:
                frames[v.version_id] = pd.read_parquet(sp)
            except Exception:
                pass
        ip = in_dir / f"indicator_{safe_vid}.pkl"
        if ip.is_file():
            try:
                indicators[v.version_id] = pd.read_pickle(ip)
            except Exception:
                pass

    for v in versions:
        object.__setattr__(v, "_integrity_ok", verify_sample_integrity(v))

    return {
        "dir": str(in_dir),
        "versions": versions,
        "frames": frames,
        "indicators": indicators,
        "state": state,
        "corrupt": False,
    }


def _write_json_atomic(path: Path, payload: dict[str, Any]) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
    tmp.replace(path)


# ------------------------------------------------------- manual draft state
#
# A "draft" is unconfirmed working state (manual selection in progress). It is
# deliberately separate from confirmed SampleVersions: a draft can never be
# presented as a confirmed sample, is keyed to the same dataset content hash,
# and is cleared when any sample is confirmed or a new generation starts.

DRAFT_FILE = "manual_draft.json"


def save_manual_draft(
    file_hash: str,
    *,
    population: str,
    manual_ids: list[str] | set[str],
    filters: dict[str, Any] | None = None,
    seed: int | None = None,
    session_id: str = "",
) -> Path:
    """Persist the in-progress manual selection for one dataset."""
    out_dir = session_dir(file_hash)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / DRAFT_FILE
    now = _now_iso()
    created_at = now
    existing = load_manual_draft(file_hash)
    if existing and not existing.get("corrupt"):
        created_at = existing.get("created_at") or now
    payload = {
        "kind": "rdqa_manual_draft",
        "status": "draft",
        "population": population,
        "manual_ids": sorted(set(manual_ids)),
        "filters": filters or {},
        "seed": seed,
        "session_id": session_id,
        "created_at": created_at,
        "updated_at": now,
    }
    _write_json_atomic(path, payload)
    return path


def load_manual_draft(file_hash: str) -> dict[str, Any] | None:
    """Load the persisted manual draft. None if absent; ``corrupt`` flag if bad."""
    path = session_dir(file_hash) / DRAFT_FILE
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {"corrupt": True, "path": str(path)}
    if not isinstance(data, dict) or data.get("kind") != "rdqa_manual_draft":
        return {"corrupt": True, "path": str(path)}
    data.setdefault("manual_ids", [])
    return data


def clear_manual_draft(file_hash: str) -> None:
    path = session_dir(file_hash) / DRAFT_FILE
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass


def validate_draft_ids(
    draft: dict[str, Any], valid_ids: set[str]
) -> tuple[list[str], int]:
    """Split draft manual_ids into (valid, dropped_count) against a frame."""
    ids = [str(i) for i in draft.get("manual_ids") or []]
    kept = [i for i in ids if i in valid_ids]
    return kept, len(ids) - len(kept)


def clear_dataset_snapshot(file_hash: str) -> None:
    """Remove all persisted RDQA data for a dataset (New Session cleanup)."""
    import shutil

    d = session_dir(file_hash)
    if d.is_dir():
        shutil.rmtree(d, ignore_errors=True)


def clear_all_snapshots() -> int:
    """Remove the whole RDQA store. Returns number of dataset dirs removed."""
    import shutil

    if not RDQA_STORE_ROOT.is_dir():
        return 0
    count = 0
    for child in RDQA_STORE_ROOT.iterdir():
        if child.is_dir():
            shutil.rmtree(child, ignore_errors=True)
            count += 1
    return count


def stamp_sample_hash(version: SampleVersion) -> SampleVersion:
    """Return a copy of ``version`` with ``sample_hash`` populated."""
    v = SampleVersion(**{**version.__dict__})
    object.__setattr__(v, "sample_hash", sample_hash(v))
    return v
