# DataFlow–Power BI Publication Workflow

**Status:** Finalised Design (Awaiting Phase 1 Implementation Authorisation)

---

## 1. Concurrency & Dataset Locking

- **Rule:** Maximum 1 active publication (or restoration) per dataset (`KVP`, `AGYW`). `KVP` and `AGYW` may execute concurrently.
- **Mechanism:** Backend OS-level lockfile (`PowerBI/Journal/locks/<DATASET>.lock`) containing `pid`, `publication_id`, `started_at`, and `operation`.
- **Stale Lock Recovery:** If a lockfile exists, check whether the owning `pid` is still alive and whether the lock age exceeds the stale threshold; if dead/stale, transition the incomplete journal entry to recovery before acquiring the lock.

---

## 2. Staged Publication State Machine

Windows file replacements across multiple files (`Register.csv`, `Summary.xlsx`, `manifest.json`) are **not** multi-file atomic. The publisher therefore uses an append-only JSONL journal (`PowerBI/Journal/<DATASET>_journal.jsonl`) with explicit states:

1. `LOCK_ACQUIRED` — Dataset lock acquired; startup recovery check passed (no unresolved dirty state in `Latest/`).
2. `STAGING` — Register CSV, Summary Excel, and manifest generated into `PowerBI/Staging/<DATASET>/<publication_id>/`.
3. `VALIDATED` — Individual Register, Summary, and cross-file session/checksum checks passed.
4. `ARCHIVING_PREVIOUS` — Existing valid `Latest/` files for `<DATASET>` copied into `PowerBI/Historical/<DATASET>/<prev_publication_id>/` (if `Latest/` exists and is not already archived).
5. `REPLACING_LATEST` — Staged files moved/replaced into `Latest/` one by one using `os.replace` / temp-swap. Any `PermissionError` (e.g., Power BI Desktop lock) immediately halts replacement and records the locked filename.
6. `VERIFYING_LATEST` — Every expected file in `Latest/` is verified for existence, readability, and exact SHA-256 match against the new manifest.
7. `COMPLETED` — Publication marked successful; staging directory cleaned; lock released.

### Failure Transitions
- Failure in `STAGING` / `VALIDATED`: Transition to `ABORTED_PRE_COMMIT`. `Latest/` is untouched.
- Failure in `REPLACING_LATEST` / `VERIFYING_LATEST`: Transition to `ROLLING_BACK` → restore previous valid complete set from `Historical/<DATASET>/<prev_publication_id>/` → verify restored SHA-256s → `ROLLED_BACK` (or `RECOVERY_REQUIRED` if rollback itself is blocked by a file lock).
