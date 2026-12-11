# DataFlow RDQA — Phase 2 Implementation Handoff

**Baseline:** Phase 1 verified at `8695048`
**Phase 2 commits:** `68f2a07` (2B), `363df23` (2C), `6f41d63` (2D) + this documentation commit
**Status:** Implemented and unit-tested; UI recovery path implemented, partially exercised by tests (Streamlit AppTest coverage is render-level, not full click-through)

---

## 1. Executive summary

Phase 2 hardened the RDQA workflow for operational use without changing any
approved business rule. The headline changes:

- **Confirmed samples now survive application restarts.** Snapshots are
  persisted per dataset (keyed by content hash) under `runtime/rdqa/` and
  offered for recovery when the same dataset is reprocessed.
- **Sample integrity is verifiable.** Every locked `SampleVersion` carries a
  SHA-256 `sample_hash` over version identity + sorted record IDs; tampering
  is detected on load, before calculation, and before export.
- **Calculation → sample → export traceability** via `calc_meta`
  (version/frame/config/sample hashes, indicators, periods, timestamp).
- **Audit log hardened**: event UUIDs, session context, outcomes, rotation,
  malformed-line detection.
- **Security fixes**: upload filename sanitization (path traversal),
  spreadsheet formula-injection guard on all exported text cells.
- **Performance**: sample generation reuses the prepared work frame; Excel
  export switched from per-cell writes to `ws.append` (~10x faster on
  realistic samples).

## 2. Initial operational findings

See `PHASE_2_OPERATIONAL_AUDIT.md` (committed in `68f2a07`). Critical/High
findings addressed: ephemeral session state (H1), no sample integrity (H2),
no calculation traceability (H3), audit log weaknesses (H4), filename
traversal + formula injection (M5/M6).

## 3. Changes implemented

### 3.1 Session recovery and resilience (Phase 2B)

| Change | File | Detail |
|---|---|---|
| Dataset-scoped snapshot store | `rdqa/persistence.py` (new) | `runtime/rdqa/<dataset_key>/` containing `versions.json`, `sample_<vid>.parquet`, `indicator_<vid>.pkl`, `state.json`. Keyed by `input_file_hash` (content), not `session_id`, so recovery survives restarts. |
| Integrity-verified recovery | `ui/rdqa_sampling.py` | On page load, if the dataset has a snapshot and the session has no RDQA state, versions are integrity-checked and the latest locked sample is restored (membership, frames, manual IDs, mode, seed, indicator results, calc_meta). Corrupt snapshots and failed versions are refused with audit events. |
| Frame-hash cross-check | `ui/rdqa_sampling.py` | After rebuild, the eligible frame's ID hash is compared to the locked version's `frame_hash`; mismatch → warning + `frame_hash_mismatch` audit event. |
| Context-reset warning | `ui/rdqa_sampling.py` | Switching datasets/session warns that in-progress work is session-scoped while confirmed samples remain recoverable from the snapshot. |
| Lifecycle state matrix | — | Rerun/navigation: full `st.session_state` persistence (unchanged). Restart: confirmed samples + results recoverable; **in-progress manual selections are NOT persisted** (documented limitation). |

### 3.2 Sample integrity and lifecycle (Phase 2B/C)

- `SampleVersion.sample_hash`: SHA-256 over `{version_id, population, method,
  algorithm_version, frame_hash, sorted selected_ids}` — stamped by
  `confirm_version` (covers auto and manual paths). Deterministic,
  canonical JSON, no timestamps, no PII beyond pseudonymous record IDs.
- `verify_sample_integrity(version)` enforced before indicator calculation
  and before export; failures log `integrity_verification_failed` and refuse.
- Replacement samples create new versions (`next_version_id`); earlier
  versions are retained in snapshots (history preserved).
- `calc_meta` records `version_id`, `population`, `frame_hash`,
  `config_hash`, `sample_hash`, indicators, periods, `computed_at`, and the
  calculation method. Export refuses/warns on `calc_version_mismatch`.

### 3.3 Security and file handling (Phase 2C)

- `core/runner.py::safe_upload_name()`: uploaded filenames are reduced to a
  safe basename (no separators, `..` collapsed, unsafe chars → `_`) before
  use in `runtime/temporary/upload_<hash>_<name>`.
- `rdqa/export.py::_safe_cell()`: any string starting with `= + - @ TAB CR`
  is prefixed with `'` on every text cell — headers, record values,
  sizing/allocation tables, metric and audit-metadata values. Numerics,
  dates and booleans untouched. Guard covers pandas-3 `str` dtype.
- Audit log contains no client identifiers (convention enforced by call
  sites passing only counts/hashes/IDs; regression test documents it).

### 3.4 Audit integrity (Phase 2E)

`RdqaAuditLogger` now writes records with `event_id` (UUID4), `timestamp`
(UTC ISO-8601), `event`, `session_id`, `actor`, `outcome`, plus event fields.
Writes are serialized by a threading lock, one record per `write()`.
Size-based rotation (10 MB default, 5 archives kept) preserves history.
`iter_events()`/`verify_log()` report malformed line numbers — the log is
detectably imperfect, not claimed tamper-proof. Write failures propagate
(visible), never silently succeed.

### 3.5 Performance (Phase 2D)

- `generate_sample_from_work(work, ...)`: skips re-running `prepare_frame`
  (record-ID assignment + duplicate detection over ~186k rows) on every
  generation; the UI already builds the work frame once per context.
  `generate_sample()` remains as the self-contained wrapper; an equivalence
  test proves identical `selected_ids`/`frame_hash`/`config_hash`.
- Educator stratification: one `groupby` pass per domain instead of two.
- `_write_frame`: `itertuples` + `ws.append` instead of `iterrows` +
  per-cell `ws.cell`; sanitization only on string columns; NaN→None in one
  pass for numeric columns. Benchmark: 8,887×60 → ~2 s write, ~4.5 s save,
  2.4 MB (previously per-cell Python, roughly an order of magnitude slower).
- Fixed a latent defect found while optimizing: `freeze_panes` created a
  real cell that shifted `ws.append` rows (stray blank row + off-by-one
  auto_filter range — also corrected).

## 4. Files created

- `rdqa/persistence.py` — snapshot store, integrity hash/verify, rotation-free JSON/parquet/pickle IO
- `tests/unit/test_rdqa_persistence.py` — 12 tests
- `tests/unit/test_rdqa_security.py` — 10 tests
- `docs/rdqa/PHASE_2_OPERATIONAL_AUDIT.md`
- `docs/rdqa/PHASE_2_IMPLEMENTATION_HANDOFF.md` (this file)
- `docs/rdqa/PHASE_2_FINAL_VERIFICATION.md`

## 5. Files modified

- `rdqa/sampling.py` — `sample_hash` field, `confirm_version` stamping,
  `generate_sample_from_work`, single-pass groupby
- `rdqa/audit.py` — hardened logger (above)
- `rdqa/export.py` — `_safe_cell` guard + fast `_write_frame`
- `core/runner.py` — `safe_upload_name` + sanitized temp path
- `ui/rdqa_sampling.py` — recovery block, `_persist_snapshot`, integrity
  gates, `calc_meta`, outcome-tagged audit calls, session-bound logger
- `tests/unit/test_rdqa_sampling.py` — +1 equivalence test

## 6. Session recovery behaviour (summary)

| Event | Survives? | Mechanism |
|---|---|---|
| Streamlit rerun / widget interaction | Yes | `st.session_state["rdqa"]` |
| Page navigation | Yes | same session state |
| Browser refresh | Yes | same server session |
| App/server restart | Confirmed samples, versions, frames, indicator results, calc_meta, manual IDs at last confirm | `runtime/rdqa/<file_hash>/` snapshot, integrity-verified on load |
| In-progress manual selection (unconfirmed) | **No** — session-scoped only | documented limitation |
| Different dataset | Isolated | snapshot keyed by `input_file_hash`; session state reset per context |

Session isolation: Streamlit gives each browser session its own
`session_state`; snapshots are keyed by dataset content hash, so two users
processing the *same* file share the snapshot directory — this is intended
(recovery), and both see identical confirmed samples. Different files →
different directories (tested).

## 7. Sample integrity protections

- Immutable confirmed membership: hash covers sorted `selected_ids`;
  post-confirm mutation is detected by `verify_sample_integrity`.
- Integrity enforced at three points: snapshot load, pre-calculation, pre-export.
- Hashes do not replace the audit trail; `runtime/audit/rdqa_log.jsonl`
  remains the accountability record.

## 8. Security and authorization controls

- Implemented: filename sanitization, formula-injection guard, audit
  session context, no-PII audit convention, git-ignored runtime store.
- **Gap (documented, not implemented):** DataFlow has no user identity/role
  model. `render_access_guard` is a page-level gate, not per-action
  authorization. Recommended smallest safe step: a single configured
  "rdqa_operator" flag in app config checked in `render_rdqa_page` —
  requires an owner decision on roles; left as a business decision.
- Secrets: none introduced; no credentials in code or logs.

## 9. Audit improvements

Events now emitted (all with `event_id`/`session_id`/`outcome` where
applicable): `population_selected`, `sampling_initiated`, `sample_generated`,
`sample_rejected`, `sample_confirmed`, `manual_sample_confirmed`,
`sample_superseded`, `manual_selection_changed`, `manual_sampling_initiated`,
`indicator_calculation_initiated/completed/failed`, `export_generated/failed`,
`integrity_verification_failed`, `frame_hash_mismatch`, `calc_version_mismatch`,
`sample_recovered`, `snapshot_saved/failed`, `eligible_frame_built`.

## 10. Performance measurements

| Operation | Before | After |
|---|---|---|
| Sample generation | `prepare_frame` re-run per generation (~full-register pass) | work frame reused; single groupby per domain |
| Excel `_write_frame` | iterrows + per-cell `ws.cell` | itertuples + `ws.append`; 8,887×60 ≈ 2 s write / 4.5 s save |

Baseline suite runtime on the 186k register was not re-measured end-to-end
(UI-driven); the engine-level improvements above are the measured deltas.

## 11. Backup and recovery capabilities

| Artifact | Location | Persists restart? | Backup need |
|---|---|---|---|
| Source uploads | `runtime/temporary/` | Session-scoped | Re-upload; not RDQA-owned |
| Analyzed register | pipeline result (session) | No | Re-run pipeline |
| Confirmed samples + frames | `runtime/rdqa/<hash>/` | **Yes** | Include `runtime/rdqa/` in host backups; contains register rows → same protection as source data |
| Indicator results | `runtime/rdqa/<hash>/indicator_*.pkl` | Yes | same |
| Audit log | `runtime/audit/rdqa_log.jsonl` (+archives) | Yes | Include in backups; append-only |
| Excel exports | user download / `runtime/exports/` | File persists | Standard export retention |

**Retention:** snapshots are kept until `runtime/` is cleaned or
`clear_dataset_snapshot`/`clear_all_snapshots` is invoked. No automatic
purge — recommend an operational cleanup policy (e.g., purge snapshots older
than N days) as an infrastructure decision.

## 12. User workflow validation

Not fully executed (requires interactive Streamlit session). Implemented and
unit-covered: gating, recovery offer, integrity gates, export consistency,
context-reset warning. Recommended UAT checklist is in the verification doc.

## 13. Test results

- RDQA suite: **77 tests pass** (36 sampling +1 new, 12 export, 6 UI,
  12 persistence, 10 security) — see `PHASE_2_FINAL_VERIFICATION.md`.
- Related regression batch (workflow_manager, ui, override, logger,
  runtime_environment): 68 pass.
- `test_ingestion.py`: same 2 pre-existing baseline failures, no new.
- `test_properties.py`: **now executed** — Hypothesis 6.170.15 installed per
  `requirements-dev.txt` pin; 4 property tests pass.

## 14. Regression results

Unchanged baseline failures (pre-existing, unrelated):
- `test_ingestion.py` ×2 (alias resolution)
- `test_powerbi_kvp.py` ×5 (assertion/message drift)
- `test_phase1_compliance.py` ×1 (missing `docs/gates/PHASE_APPROVALS.md`)

## 15. Remaining risks

- In-progress manual selections lost on restart (session-scoped by design).
- Snapshot store grows unbounded without a purge policy.
- No per-user authorization (no identity model exists).
- Audit log is append-only JSONL — detectable corruption, not tamper-proof;
  no external anchoring.
- Cross-process audit appends rely on single-process deployment.
- PWID census-region exports can be very large; export has no explicit
  resource cap (fails on OS limits, not gracefully sized).

## 16. Operational deployment instructions

1. Deploy as today (`streamlit run app.py`); no new services or dependencies
   (Hypothesis is dev-only, already pinned in `requirements-dev.txt`).
2. Ensure `runtime/` is writable and included in host-level backup if RDQA
   recovery is required.
3. Optional env override for snapshot location:
   `DATAFLOW_RDQA_STORE` is not implemented — root is `runtime/rdqa/`
   relative to CWD (same convention as other runtime paths).
4. Monitor `runtime/audit/rdqa_log.jsonl` size; rotation is automatic at 10 MB.
