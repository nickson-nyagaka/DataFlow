# DataFlow–Power BI Recovery & Restoration

**Status:** Finalised Design (Awaiting Phase 1 Implementation Authorisation)

---

## 1. Crash-Safe Startup Recovery

Before any new publication, restoration, or status read trusts `Latest/<DATASET>_*`:
1. Inspect the tail of `PowerBI/Journal/<DATASET>_journal.jsonl`.
2. If the last transaction ended in `REPLACING_LATEST`, `VERIFYING_LATEST`, or `ROLLING_BACK` (e.g., due to unhandled exception, process kill, or Windows restart):
   - Do **not** expose `Latest/` as valid.
   - Automatically attempt rollback from the recorded `previous_publication_id` in `Historical/<DATASET>/`.
   - If rollback succeeds and SHA-256 verification passes, record `RECOVERED_FROM_CRASH` in the journal.
   - If rollback fails (e.g., file still locked), mark `Latest/` as `CORRUPTED_OR_INCOMPLETE` and block new publications until resolved.

---

## 2. Missing or Corrupted `Latest/` Recovery

If any expected file for `<DATASET>` in `Latest/` is missing, unreadable, or fails SHA-256 verification against `<DATASET>_manifest.json`:
1. **Block** new publications for `<DATASET>` until recovery completes.
2. Scan `PowerBI/Historical/<DATASET>/` in reverse chronological order.
3. For each candidate `<publication_id>`, validate:
   - Complete file set (`Register.csv`, `Summary.xlsx`, `<DATASET>_manifest.json`).
   - File readability (CSV/Excel parseable).
   - Exact SHA-256 match for every file.
   - Dataset identity and metadata consistency.
4. Restore the **entire** most recent valid historical version into `Latest/`, verify restored checksums, and log a `RECOVERY_RESTORE` journal entry.
5. Never mix files from different `<publication_id>` folders. If no valid historical version exists, halt and require manual intervention.

---

## 3. Manual Historical Restoration & Corrupted History Handling

- **Corrupted History:** Any historical folder failing completeness, readability, or SHA-256 checks is marked `Corrupted/Invalid`, excluded from restoration, and retained until retention cleanup removes it.
- **Manual Restoration Workflow:**
  1. User selects a valid historical `<publication_id>` and reviews its metadata/preview.
  2. User explicitly confirms restoration.
  3. System acquires `<DATASET>` lock, validates the selected historical version, archives the current valid `Latest/` (if valid), replaces `Latest/` with the selected historical set, verifies checksums, and logs `MANUAL_RESTORE`.
  4. On any failure during replacement, automatic rollback restores the previous `Latest/` set.
