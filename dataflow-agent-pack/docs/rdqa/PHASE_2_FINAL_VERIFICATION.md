# DataFlow RDQA — Phase 2 Final Verification

**Scope:** Operational hardening, session recovery, sample integrity, security,
audit integrity, performance — verified against commits `68f2a07`, `363df23`,
`6f41d63` plus this documentation commit.
**Baseline preserved:** Phase 1 functional baseline `8695048`; no approved
business rule was changed (sampling rule, PWID region rules, AGYW block,
allocation semantics, indicator set, indicator formulas all untouched).

---

## 1. Repository integrity

- Phase 1 baseline `8695048` is an ancestor of all Phase 2 commits.
- Working tree clean after final commit; all changes confined to `rdqa/`,
  `ui/rdqa_sampling.py`, `core/runner.py` (upload-path hardening only),
  `tests/unit/test_rdqa_*.py`, `tests/unit/test_rdqa_sampling.py`, and
  `docs/rdqa/`.
- No secrets, client datasets, or identifiable exports committed
  (`runtime/` is git-ignored; verified `git check-ignore`).

## 2. Test execution results

Final combined run (this verification):

| Suite | Result |
|---|---|
| `test_rdqa_sampling.py` | 37 pass (incl. `generate_sample_from_work` equivalence) |
| `test_rdqa_indicators_export.py` | 12 pass |
| `test_rdqa_ui.py` | 6 pass |
| `test_rdqa_persistence.py` | 12 pass |
| `test_rdqa_security.py` | 10 pass |
| `test_properties.py` | 4 pass (Hypothesis 6.170.15, per `requirements-dev.txt`) |
| **Total** | **81 pass, 0 fail** |

Related regression batch: `test_workflow_manager`, `test_ui`, `test_override`,
`test_logger`, `test_runtime_environment` — 68 pass.

## 3. Baseline failures (pre-existing, unchanged)

- `test_ingestion.py` ×2 — alias-resolution failures present at Phase 1
  baseline; re-run in Phase 2 shows identical failures, no new ones.
- `test_powerbi_kvp.py` ×5 — assertion/message drift (pre-existing).
- `test_phase1_compliance.py` ×1 — missing `docs/gates/PHASE_APPROVALS.md`.

## 4. Feature verification

### Session recovery (2B)

- Snapshot save/load roundtrip verified (`test_snapshot_roundtrip`).
- Tampered `versions.json` → `_integrity_ok=False`, version refused
  (`test_snapshot_detects_tampered_version`).
- Corrupt `versions.json` → `corrupt` flag, recovery skipped with warning.
- Per-dataset isolation: distinct `file_hash` → distinct snapshot dirs
  (`test_session_dirs_isolated_per_dataset`).
- Recovery path in UI is code-reviewed and unit-adjacent (persistence layer
  fully tested); full click-through recovery after a real restart is
  **implemented but not end-to-end tested** — requires interactive session.

### Sample integrity (2B/2C)

- `sample_hash` stamped at confirm for auto + manual paths; deterministic
  across identical inputs (`test_hash_deterministic`).
- Membership change → hash mismatch → `verify_sample_integrity` False
  (`test_hash_covers_membership`, `test_verify_sample_integrity_detects_tampering`).
- Integrity gate before calculation and before export (UI code path;
  refusal audited as `integrity_verification_failed`).

### Calculation traceability (2B)

- `calc_meta` persisted in snapshot `state.json` and surfaced in export
  Audit Metadata (`Calculation Version`, `Computed At`, `Sample Hash`).
- `calc_version_mismatch` detected and warned/audited at export.

### Security (2C)

- `safe_upload_name`: traversal, backslash, encoded-separator and empty-name
  cases tested; temp path can no longer escape `runtime/temporary/`.
- `_safe_cell`: `= + - @ TAB CR` prefixes neutralized on all exported text
  incl. pandas-3 `str` dtype; verified by reopening generated workbooks;
  numeric/date/boolean cells unchanged.
- Audit records carry `event_id`, `session_id`, `outcome`; concurrent
  4-thread × 50-event append produces 200 well-formed lines; malformed-line
  detection via `verify_log`; rotation preserves history within keep-limit.

### Performance (2D)

- `generate_sample_from_work` equivalence proven (ids, frame_hash,
  config_hash identical to `generate_sample`).
- Export write benchmark: 8,887×60 → ~1.9 s frame write, ~4.5 s workbook
  save, 2.4 MB output.

## 5. Acceptance criteria status

| # | Criterion | Status |
|---|---|---|
| 1 | Confirmed samples cannot be silently altered | Met — hash + verify gates |
| 2 | Sample/calculation version relationships verifiable | Met — calc_meta + export check |
| 3 | Session recovery documented and tested | Met (persistence tested; UI restart path implemented, E2E pending UAT) |
| 4 | User/session data isolation verified | Met at storage layer; no multi-user identity exists (documented) |
| 5 | Sensitive client info protected in logs/temp | Met — audit convention + tests; temp filenames sanitized |
| 6 | Authorization at service layer | **Partial** — no identity model exists; gap documented with recommendation |
| 7 | Audit failures detectable, not silent | Met — exceptions propagate; verify_log detects malformed lines |
| 8 | Manual sampling functional on full eligible set | Met — pagination/search unchanged, selection independent of page |
| 9 | Performance measured on representative data | Met — engine + export benchmarks above |
| 10 | Excel exports accurate/reproducible | Met — 81 tests incl. export reopen checks |
| 11 | Backup/recovery limits documented | Met — handoff §11 |
| 12 | Existing workflows pass regression | Met — baseline failures unchanged |
| 13 | Property tests executed | Met — 4 pass |
| 14 | Changes + results committed/documented | Met — this commit |

## 6. Defects found and fixed during Phase 2

1. **Export crash on list-valued cells** — fixed in Phase 1 verification (`8695048`).
2. **Stray blank row + off-by-one auto_filter** in `_write_frame` caused by
   `freeze_panes` creating a real cell — fixed in `6f41d63`.
3. **Formula-injection bypass via pandas-3 `str` dtype** — initial guard
   missed the new dtype; fixed before commit.
4. **Eager `getattr` default** in recovery filter would have recomputed
   integrity for every version — fixed.

## 7. Remaining limitations

- In-progress (unconfirmed) manual selections do not survive restart.
- Snapshot retention is manual; no purge policy implemented.
- No per-user authorization (requires identity model — business decision).
- Audit log detects but cannot prevent tampering; single-process append model.
- Large PWID census exports have no explicit size cap.
- Interactive UAT of the recovery UX is still recommended before production
  sign-off.
