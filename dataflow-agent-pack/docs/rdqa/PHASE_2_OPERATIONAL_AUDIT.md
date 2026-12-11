# RDQA Phase 2 — Operational Risk Audit

**Date:** 2026-12-11 · **Baseline:** `8695048` (Phase 1 verified) · **Mode:** audit only — no application code changed.

Evidence was gathered by reading the actual implementation (`rdqa/`,
`ui/rdqa_sampling.py`, `ui/session.py`, `core/runner.py`, `core/override.py`,
`ui/upload.py`, `ui/download_helpers.py`, `reporting/`, `.streamlit/`,
`core/powerbi/`) — not from documentation alone.

---

## 1. Architecture & deployment assumptions

- Single-process Streamlit app bound to **127.0.0.1:8501**
  (`.streamlit/config.toml`: `headless`, `enableCORS=false`,
  `enableXsrfProtection=true`, `maxUploadSize=200` MB, usage stats off).
- Effectively a **single-user, localhost deployment**. There is no reverse
  proxy, no multi-user identity, no database.
- Heavy state lives in `st.session_state` (in-memory, per browser session).
- Module-level caches: `_PIPELINE_CACHE` dict in `core/runner.py`,
  `st.cache_data`/`st.cache_resource` in `ui/powerbi_widgets.py`/`ui/theme.py`,
  `ui/period_cache.py`.
- Persistence = filesystem only: `runtime/temporary/` (uploads, exports),
  `runtime/audit/*.jsonl`, `runtime/run_metadata.json`, `runtime/exports/`.

## 2. Authentication & authorization model

**Finding A-1 — No user identity or role model exists (High, documented gap).**
Evidence: repo-wide search finds no login/auth/role code; the only access
control is `check_page_access()` workflow-stage gating in `ui/session.py`
(procedural ordering, not authorization). Mitigating context: localhost
binding means only the machine operator can reach the app. The spec forbids
inventing a role model — so the honest Phase 2 position is: **authorization =
localhost deployment + workflow gating**, documented as an infrastructure
decision for any future networked deployment. Service-layer enforcement is
therefore limited to what exists: page guards + state validation. No new auth
framework will be introduced (constraint §2.13).

## 3. Session-state lifecycle

`st.session_state` keys initialized in `init_session_state()`; RDQA keeps a
nested `state["rdqa"]` dict (population, work frame, eligible frame, sample,
versions, locked version, manual_ids, indicator_rows, demo_cols, domains,
sizing_preview).

| Event | What survives today |
|---|---|
| Streamlit rerun (widget interaction) | Everything — state is server-side per session |
| Page navigation (`st.switch_page`) | Everything — same session |
| Browser refresh (F5) | Everything — Streamlit reattaches the same session |
| Browser tab close / idle timeout | **Everything lost** (new session on return) |
| Server/app restart | **Everything lost** — `pipeline_result`, `work`, `eligible`, `sample_df`, `versions`, `manual_ids`, `indicator_rows` are all in-memory |
| "New Session" button | Everything wiped **plus `runtime/temporary/` purged globally** (see F-3) |

**Finding B-1 — Confirmed samples are not recoverable after restart (Critical for operations).**
A locked `SampleVersion` (IDs, seed, hashes, allocation) survives only in
`st.session_state["rdqa"]["versions"]`. The audit JSONL records events but not
the membership snapshot. After restart the user must re-upload, re-run the
pipeline, and regenerate — and a *regenerated* sample with the same seed on the
same frame would match, but nothing guarantees the frame is identical, and the
previous confirmation's audit linkage is effectively orphaned.
**Smallest safe fix:** persist per-session RDQA snapshots under
`runtime/rdqa/<session_id>/` — version metadata JSON + selected record IDs +
sampled-record rows (parquet or pickled DataFrame) — written at confirm time,
loaded opportunistically on page render when the session key matches. This is
file-based, matches existing storage architecture, needs no DB, and does not
claim tamper-proofing. Indicator *recomputation* still requires the analyzed
register (only available via pipeline re-run) — document that limitation;
the snapshot preserves membership + records for review/export, not re-derivation.

**Finding B-2 — `context_key` reset can discard in-progress work silently (Medium).**
`_reset_for_context` wipes RDQA state whenever `input_file_hash|population`
changes. Correct for dataset changes, but a pipeline re-run producing a new
hash (e.g., reprocessing) silently discards a locked sample. Recovery snapshot
(B-1) mitigates; also surface a warning before reset when `locked` exists.

## 4. Sample persistence & recovery behaviour

- `SampleVersion` is an in-memory dataclass; `confirm_version` appends to
  `state["versions"]` — immutable in-session ✓.
- No snapshot of `sample_df` rows is written anywhere; export is the only
  materialization, into shared `runtime/temporary/`.
- `frame_hash`/`config_hash` exist and are deterministic — good foundation for
  B-1 snapshots and §5.2 integrity checks.

## 5. Audit-log implementation

`rdqa/audit.py::RdqaAuditLogger` — append-only JSONL at
`runtime/audit/rdqa_log.jsonl`; mirrors `core/override.py` convention.
Events emitted by `ui/rdqa_sampling.py`: population_selected,
eligible_frame_built, sampling_initiated, sample_generated, sample_rejected,
manual_sampling_initiated, manual_selection_changed (aggregate only),
manual_sample_confirmed, sample_confirmed, sample_superseded,
indicator_calculation_initiated/completed/failed, export_generated,
export_failed. **No client identifiers logged** ✓ (verified: only counts,
version IDs, population, file name).

**Finding E-1 — Audit write failures are silent-swallowed? (verify → partially false).**
`log()` opens the file per event; an `OSError` propagates → the UI action fails
visibly (good). However events logged *before* the action (e.g.
`sampling_initiated`) can't be un-written if the action then fails — acceptable.
Real gaps: **no event_id, no session_id, no outcome field, no fsync, no
rotation, no malformed-line detection, no concurrent-write guard**. Two
Streamlit sessions appending simultaneously could interleave a line (small
writes are usually atomic but not guaranteed on all platforms).
**Fix (small):** add `event_id` (uuid), `session_id` (from
`st.session_state["session_id"]` — pass through), `outcome`, keep single-line
`write()`; add a `verify_log()` helper that reports malformed lines; document
that JSONL is *detectable-but-not-tamper-proof*.

**Finding E-2 — Missing audit events vs spec list (Low).**
Dataset upload/validation events belong to the upload pipeline (out of RDQA
scope); "record selected/deselected" is intentionally aggregate-only (PII);
"integrity verification failure" event doesn't exist yet — add when §5.2 lands.

## 6. File storage & cleanup

- `runtime/temporary/` is a **single shared directory** for all sessions:
  uploads (`upload_<hash10>_<user_file_name>`), RDQA exports
  (`rdqa_<version>_<pop>.xlsx`), DQA exports.
- `purge_temporary_storage()` deletes **everything** in the dir on "New
  Session" — including files belonging to *other* open sessions and any
  not-yet-downloaded RDQA exports.

**Finding F-1 — Unsanitized user filename in temp path (High — path traversal).**
`core/runner.py:196` writes `temp_dir / f"upload_{file_hash[:10]}_{file_name}"`
with the raw uploaded `file_name`. A crafted name containing `..`/path
separators could escape `runtime/temporary/` (Streamlit normally sends a
basename, but this is not guaranteed at the API layer). **Fix:** sanitize to
`Path(file_name).name` and strip separators before joining — narrow, testable.
Note: this is shared pipeline code; the fix is a one-line hardening, not an
RDQA behaviour change.

**Finding F-2 — Shared temp dir + global purge (Medium).**
New Session in tab A deletes tab B's uploads/exports mid-workflow.
Localhost single-user makes this low-likelihood but real for multi-tab use.
**Fix options:** (a) namespace temp files per session_id and purge only own
prefix — requires touching shared upload/export naming (medium blast radius);
(b) document limitation. Recommend (b) for Phase 2 unless owner confirms
multi-tab use; RDQA export filenames already embed version_id (collision-safe).

**Finding F-3 — No file-size limit beyond Streamlit's 200 MB config; no upload
extension re-check server-side beyond content sniffing** — `validate_uploaded_bytes`
checks extension + parses workbook headers. Reasonable; document 200 MB cap.

**Finding F-4 — Excel formula injection in RDQA export (Medium).**
`rdqa/export.py::_write_frame` writes raw values via openpyxl; a text cell
beginning `=`, `+`, `-`, `@` becomes a live formula when the workbook is opened
(e.g., a client name or remark starting with `=`). Existing exporters use
openpyxl similarly (same exposure) — out of scope to change them, but RDQA's
exporter is ours to harden: prefix such strings with `'` (preserves display,
blocks execution) while leaving numbers/dates untouched. Narrow fix + test.

## 7. Secrets & configuration

- `.streamlit/secrets.toml` is git-ignored; `secrets.example.toml` documents
  only a Power BI embed URL — **no credentials/tokens stored** ✓.
- OneDrive resolution uses env vars / Windows registry for the *folder path*
  only (`core/powerbi/onedrive.py`) — no secrets ✓.
- No hardcoded credentials found. RDQA adds none.

## 8. Performance baseline (measured, 186,480-row register)

Measured during Phase 1 verification (`runtime/rdqa_verify.py`):

| Operation | Observed |
|---|---|
| `prepare_frame` (record IDs via `hash_pandas_object` on 186k×418) | ~20–30 s; called **twice** per generate in UI path (once for `state["work"]`, once inside `generate_sample`) |
| `generate_sample` per population (incl. internal re-prepare) | several seconds–~1 min each; ×6 populations ≈ minutes |
| Indicator calc (TG: 87 educators, 6 inds × 2 q) | seconds |
| Indicator calc (PWID: 421 educators, 7 inds × 2 q = 5,908 rows) | ~1 min |
| Indicator calc (FSW: ~1,079 educators × 14 combos ≈ 15k nunique ops) | **estimated minutes — needs measurement; likely the biggest UI latency** |
| Export (TG, 384 rows × ~20 cols) | fast; FSW-scale (8,887 rows) cell-by-cell `ws.cell` writes will be slow (openpyxl ~10–50k cells/s → ~1–3 min) |
| Manual filtering | per-rerun `astype("string")` on ≤18 cols × eligible rows — noticeable but tolerable at 88k rows |

**Finding P-1 — `generate_sample` re-prepares the frame (Medium).**
UI already holds `state["work"]`; `generate_sample(df)` internally calls
`prepare_frame` again (~20–30 s wasted + duplicate memory). **Fix:** extract
`_generate_from_work(work, ...)` core; `generate_sample` = prepare + delegate;
UI calls the work-level entry point. Same outputs, ~30 s saved per generation.

**Finding P-2 — Indicator educator loop is O(indicators×periods×educators) with
full-frame boolean masks (Medium).** `compute_indicator_results` recomputes
`sub[EDUCATOR_COL] == edu` per educator **per indicator-period** (~15k mask
passes for FSW). **Fix:** group `sub`/`sub_scope` by educator **once** into a
dict of index lists; per indicator-period only filter flag>0 within each
group. Same math, ~14× fewer frame scans. Must re-run the 0-mismatch
reconciliation after change.

**Finding P-3 — Export writes cells one-by-one via `iterrows` (Low–Medium).**
`_write_frame` → `ws.cell()` per value. **Fix:** batch `ws.append(list(row))`
after type coercion — same output, much faster. Apply formula-injection
sanitization in the same pass (F-4).

**Finding P-4 — Memory: `work` (full copy), `eligible` (full copy), `sample_df`
(full 418-col copy) coexist in session (Medium).** At 186k×418 this is
multi-GB. **Candidate:** trim `eligible`/`sample_df` to required columns
(record id, educator, region, pop-type, demo cols, flag cols needed downstream).
Deferred — needs care because export reads `sample_df` display columns and
`compute_indicator_results` reads `work` not `eligible`. Implement only if
measured memory is a problem; document otherwise.

## 9. Backup & recovery

Artifacts today:

| Artifact | Location | Survives restart? | Backup? |
|---|---|---|---|
| Uploaded source bytes | `runtime/temporary/upload_*` | File yes, linkage no | No |
| `pipeline_result` (analyzed register) | memory only | **No** | No |
| Sample versions + membership | memory only | **No** | No |
| Indicator results | memory only | **No** | No |
| RDQA exports | `runtime/temporary/rdqa_*.xlsx` | File yes | No |
| Audit JSONL | `runtime/audit/` | Yes | No |
| `run_metadata.json` | `runtime/` | Yes | No |

`runtime/` is 5.4 GB on this machine (mostly Power BI historical exports).
**Finding G-1 — No backup mechanism exists anywhere (High, infrastructure
decision).** Phase 2 will *document* artifact inventory + propose the
`runtime/rdqa/<session>/` snapshot approach (B-1) which doubles as the minimal
recovery artefact; true backup/rotation is an infra decision for the owner.

## 10. Security & privacy risk summary

| ID | Severity | Finding | Phase-2 action |
|---|---|---|---|
| A-1 | High (gap) | No identity/roles — localhost-only deployment | Document; no new auth (constraint) |
| B-1 | Critical | Confirmed samples unrecoverable after restart | Implement file snapshot (§4.1) |
| F-1 | High | Unsanitized filename → path traversal in `core/runner.py` | Sanitize `Path(file_name).name` + test |
| F-4 | Medium | Excel formula injection in RDQA export | Sanitize text cells + test |
| F-2 | Medium | Shared temp dir; global purge affects other sessions | Document; optional session-namespacing deferred |
| E-1 | Medium | Audit lacks event_id/session_id/outcome/rotation/malformed detection | Harden `RdqaAuditLogger` + tests |
| P-1..P-4 | Medium/Low | Perf: double prepare, O(n×e) indicator loop, cell-wise export, memory | Measure → narrow fixes |
| B-2 | Medium | Context reset silently discards locked sample | Warn + snapshot recovery |

## 11. Operational failure scenarios

1. **Server restart mid-review** → all RDQA state lost (B-1). Snapshot fixes
   membership/metadata; indicator recalc needs pipeline re-run (documented).
2. **Two tabs, one hits New Session** → other's temp files deleted (F-2).
3. **Audit disk full / permission error** → `log()` raises → action fails
   visibly ✓ but earlier events in same action remain (acceptable; document).
4. **Malformed JSONL line** (crash mid-write) → currently undetected; add
   `verify_log()` (E-1).
5. **Export of 8,887-row FSW sample** → slow but works; batching (P-3) helps.
6. **Concurrent indicator calc + export click** → Streamlit serializes reruns;
   export sig check prevents stale exports ✓.
7. **`eligible` empty / all educators missing** → handled with warnings ✓.

## 12. Recommended implementation plan (prioritized)

**2B — Recovery & integrity**
1. `rdqa/persistence.py`: per-session snapshot write/read
   (`runtime/rdqa/<session_id>/versions.json` + `sample_<vid>.parquet` or
   pickled frame); write on confirm; load on page init when hash matches;
   clear on reset_session. Tests: snapshot round-trip, tamper detection,
   session isolation.
2. Sample integrity hash (§5.2): `sample_hash = sha256(canonical(selected_ids
   sorted) + population + version_id + method + algorithm_version)` stored on
   `SampleVersion`; verify before export/indicator calc; audit
   `integrity_verification_failed` on mismatch. Deterministic, no PII.
3. Calculation traceability (§5.3): stamp `indicator_rows` with
   `{version_id, frame_hash, config_hash, calculated_at}`; export meta already
   carries version — assert match before export (§5.4).
4. Warn before `_reset_for_context` discards a locked sample (B-2).

**2C — Security & audit**
5. F-1 filename sanitization in `core/runner.py` (+ test).
6. F-4 formula-injection guard in `rdqa/export.py` (+ test).
7. Audit hardening: event_id, session_id, outcome, fsync, `verify_log()`,
   rotation note (+ tests for malformed-line detection, schema).
8. Session-isolation test: two session_state contexts can't see each other's
   `rdqa` bucket or snapshot dirs.

**2D — Performance**
9. Benchmark script (`runtime/rdqa_bench.py`): time prepare/generate/indicator/
   export/manual-filter on the 186k register; record baseline.
10. P-1: `_generate_from_work` refactor (UI passes `state["work"]`).
11. P-2: educator groupby-once optimization in `compute_indicator_results`;
    re-run 0-mismatch reconciliation.
12. P-3: `ws.append` batching + formula guard in `_write_frame`.
13. Hypothesis: `pip install -r requirements-dev.txt` (already declares
    `hypothesis==6.170.15`) → run `test_properties.py`.

**2E — Backup/recovery docs**: artifact inventory table (§9) into handoff;
recovery procedure for snapshots; retention = until New Session / manual
deletion (document).

**Deferred / needs owner decision:**
- True auth/RBAC (A-1) — infrastructure decision.
- Backup/rotation infrastructure (G-1) — infrastructure decision.
- Session-namespaced temp dirs (F-2) — only if multi-tab use confirmed.
- eligible/sample_df column trimming (P-4) — only if memory proves problematic.

## 13. Blockers

None technical. A-1/G-1/F-2 are documented gaps awaiting infrastructure
decisions, not Phase-2 code blockers.
