# RDQA Phase 1 — Implementation Handoff

**Status:** Implemented and unit/integration tested. Awaiting owner UAT.
**Scope:** Stratified sampling by Peer Educator, manual sample review, immutable
sample versioning, quarterly indicator verification, PE aggregation, Excel export.
**Audit baseline:** `docs/rdqa/PHASE_1_IMPLEMENTATION_AUDIT.md`

---

## 1. Executive summary

RDQA Phase 1 is implemented as a new `rdqa/` engine package plus a Streamlit page
(`ui/rdqa_sampling.py`) wired into the existing workflow navigation. It reuses the
processed pipeline output (`PipelineResult.cleaned_register` — cleaned + analyzed
register with analytics flag columns), applies the approved population-specific
sample-size rules, performs capacity-constrained proportional allocation across
Peer Educators, supports reproducible seeded random selection and a persistent
manual-selection mode, locks immutable versioned samples, computes quarterly
indicator results by reusing the analytics-produced flag columns, aggregates by
Peer Educator with a recomputed GRAND TOTAL row, and exports a 4-sheet Excel
workbook.

Unapproved decisions (AGYW sizing, PWID LER/COR pooling, PrEP month rules,
duplicate auto-resolution) were **not** implemented — they surface as explicit
blocked/warning states instead.

## 2. Implemented functionality

| Capability | Status |
|---|---|
| Dataset reuse from Upload → Processing pipeline | Implemented |
| Eligible-frame preparation (stable record IDs, UIC dedup exclusion, educator normalization) | Implemented |
| Population-specific sizing: 10%/min-384; PWID LER/COR vs other-region census; AGYW blocked | Implemented |
| Stratified proportional allocation by Peer Educator (largest remainder, capacity-capped, deterministic) | Implemented (algorithm PROPOSED, isolated in `rdqa/allocation.py`) |
| Seeded reproducible random selection | Implemented |
| Generated sample preview (metrics, allocation table, actual records) | Implemented |
| Manual selection over full eligible frame: demographic filters (first-18-col boundary derived from schema), search, pagination, per-record select/deselect, persistent state, per-educator counts, deviation warning | Implemented |
| Confirm & lock immutable versioned samples (new version per replacement) | Implemented |
| Quarterly indicator calculation (HTS, HE, STI, CD, TB, NSP[PWID-only], PrEP) reusing analytics flag columns | Implemented |
| Sample vs census verification scope (PWID non-LER/COR = census) | Implemented |
| Peer Educator aggregation + GRAND TOTAL (recomputed at frame grain, unique-UIC) | Implemented |
| 4-sheet Excel export (Sampled Records, Sampling Summary, Quarterly Indicator Results, Audit Metadata) | Implemented |
| JSONL audit events (no client PII) | Implemented |
| Streamlit session reset integration (`rdqa` state bucket) | Implemented |

## 3. Files created

- `rdqa/__init__.py`
- `rdqa/sizing.py` — sample-size rules per population/PWID region group
- `rdqa/allocation.py` — capacity-constrained proportional allocation
- `rdqa/selection.py` — seeded within-stratum random selection
- `rdqa/fields.py` — tolerant column resolution, demographic-column boundary, educator/population masks
- `rdqa/sampling.py` — frame prep, population filtering, `generate_sample`, `confirm_version`, `build_manual_version`, `SampleVersion`
- `rdqa/indicators.py` — indicator registry, verification-scope masks, PE + grand-total aggregation
- `rdqa/export.py` — openpyxl workbook builder/writer
- `rdqa/audit.py` — append-only JSONL event logger (OverrideManager-style)
- `ui/rdqa_sampling.py` — Streamlit page (orchestration/presentation only)
- `tests/unit/test_rdqa_sampling.py` — 36 tests
- `tests/unit/test_rdqa_indicators_export.py` — 11 tests
- `tests/unit/test_rdqa_ui.py` — 6 tests
- `docs/rdqa/PHASE_1_IMPLEMENTATION_AUDIT.md`
- `docs/rdqa/PHASE_1_IMPLEMENTATION_HANDOFF.md` (this file)

## 4. Files modified

- `app.py` — added `st.Page("ui/rdqa_sampling.py", ...)` to Workflow pages + locked-nav CSS selector list.
- `core/workflow_manager.py` — `WorkflowStage` gating: `"RDQA Sampling": WorkflowStage.PROCESSED`, preceding-stage label, page script path.
- `ui/session.py` — `"rdqa"` session-state bucket in `init_session_state()` and `reset_session()`.

**Note:** the page file is named `ui/rdqa_sampling.py` (not `ui/rdqa.py`) because
`ui/` is placed on `sys.path` when the page executes — a file named `ui/rdqa.py`
shadows the top-level `rdqa` package and breaks `import rdqa.*` (verified via
AppTest `ModuleNotFoundError: 'rdqa' is not a package`).

## 5. Sampling algorithm and allocation behaviour

- **Sizing** (`rdqa/sizing.py`): `n = min(N, max(ceil(0.10·N), 384))` for
  FSW/MSM/TGW/FFX/Truckers and PWID-in-{LER,COR}; `n = N` census for PWID in all
  other regions (missing region ⇒ census, conservative); AGYW returns a
  `blocked` rule and is never silently sized. 384 floor applies once per
  population (per PWID region group — LER and COR are computed independently,
  never pooled).
- **Stratification:** eligible records grouped by normalized educator key
  (`_rdqa_educator`); missing educator → `(missing peer educator)` stratum,
  visible and allocatable — no records silently dropped.
- **Allocation** (`rdqa/allocation.py`): ideal shares `a_i = n·N_i/N`, floor +
  largest-remainder distribution, capacity-capped, deterministic tie-break by
  stratum key. Sums exactly to `min(n, total capacity)`. Documented in-code as
  **PROPOSED** pending owner confirmation.
- **Selection** (`rdqa/selection.py`): `random.Random(seed)` per-stratum
  `sample()`; same seed + same frame ⇒ identical sample (tested).
- **Identity:** stable `_rdqa_record_id` derived from UIC + row-occurrence
  ordinal for unresolved-duplicate handling; unresolved duplicate-UIC groups are
  excluded from the frame with recorded reasons (no auto-resolution).
- **PWID domains** (`sampling_domains`): frame partitioned into LER / COR /
  OTHER_REGIONS groups; sizing and allocation run independently per group.

## 6. Existing indicator functions reused

RDQA does **not** reimplement formulas. `rdqa/indicators.py` maps each RDQA
indicator to the flag columns already produced on the analyzed register by the
existing analytics engines (`analytics/hts.py`, `he_rrc.py`, `sti.py`,
`condoms.py`, `tb.py`, `nsp.py`, `prep.py` via `analytics/engine`):

| RDQA indicator | Analyzed flag columns (per quarter) |
|---|---|
| HTS | `hts_q1`, `hts_q2` |
| HE | `peereducation_q1`, `peereducation_q2` |
| STI | `sti_screened_q1`, `sti_screened_q2` |
| CD | `condoms_q1`, `condoms_q2` |
| TB | `tb_screened_q1`, `tb_screened_q2` |
| NSP (PWID only) | `nsp_q1`, `nsp_q2` |
| PrEP | `prep_q1`, `prep_q2` |

Verified counts use unique-UIC grain (`nunique` on UIC among flagged records),
matching existing unique-client semantics. Missing flag columns produce a
warning and verified=0 — never a fabricated number.

## 7. Quarterly mapping

Quarters come from `config/reporting/periods.yaml` (reporting cycle Jul–Dec
2026): Q1 = first 3 monthly encounter columns, Q2 = last 3, resolved by
`core/periods.py::resolve_period_columns` inside the existing analytics run.
The RDQA indicator registry exposes the quarters present in the flag columns
(Q1, Q2); the UI quarter selector is derived from the registry, not hardcoded.

## 8. Manual sampling workflow

- "Reject generated sample and manually select records" switches to manual mode
  over the **full eligible frame** (generated sample set aside, not destroyed).
- Filters: multiselect on categorical demographic columns / contains-search on
  high-cardinality columns, derived from the first ≤18 non-indicator columns of
  the actual schema (`demographic_columns` — never position-assumed).
- Free-text search across the same columns; pagination (50/page) via
  `st.data_editor` checkbox column keyed by stable record ID.
- Selection state (`manual_ids: set[str]`) persists across pages, filters and
  sorting because it lives in `st.session_state["rdqa"]`, synced by record ID —
  never row position.
- Per-educator selected counts, live required-size comparison, deviation warning
  recorded into the locked version's notes + audit trail.
- Manual selections/deselections audited in aggregate (counts + delta) to avoid
  PII in logs.

## 9. Sample versioning and audit

- `SampleVersion` (dataclass in `rdqa/sampling.py`): version_id
  (`RDQA-S001…`), population, method (`auto`/`manual`), status
  (`draft`/`locked`), timestamps, seed, algorithm version, frame hash, config
  hash, eligible/required/actual counts, selected record IDs, per-group
  allocation, exclusions, sizing results, population info, source filename.
- `confirm_version` produces a locked copy; each confirmation gets a new
  version ID — confirmed samples are never mutated; replacements are new versions.
- Indicator selection never touches sample membership (independent code path).
- Audit events (`rdqa/audit.py`, JSONL at `runtime/audit/rdqa_log.jsonl`):
  `population_selected`, `eligible_frame_built`, `sampling_initiated`,
  `sample_generated`, `manual_sampling_initiated`, `manual_selection_changed`,
  `manual_sample_confirmed`, `sample_confirmed`, `indicator_calculation_initiated`,
  `indicator_calculation_completed`, `export_generated`.
- **Audit-framework note:** `core/audit.py` is ingestion reconciliation
  (SheetAudit/WorkbookAudit), not an event log; the codebase's event-log
  convention is the append-only JSONL used by `core/override.py`
  (`OverrideManager`). `RdqaAuditLogger` mirrors that convention exactly
  (timestamped JSONL, counts/hashes/IDs only, no client identifiers).

## 10. Excel export structure

`rdqa/export.py::write_rdqa_workbook` → `runtime/temporary/rdqa_<version>_<pop>.xlsx`:

1. **Sampled Records** — selected records, original columns + record ID,
   educator, sample version, method.
2. **Sampling Summary** — population, eligible, required, actual, per-educator
   eligible/allocation/selected, notes; GRAND TOTAL row.
3. **Quarterly Indicator Results** — population, quarter, educator, indicator,
   reported, verified, verification rate, scope, notes; GRAND TOTAL rows.
4. **Audit Metadata** — version, timestamps, algorithm, seed, method,
   population, source dataset, record counts, exclusions, calculation reference,
   period config.

Formatting: frozen headers, auto-filters, column widths, number formats.
Download via existing `ui/download_helpers.render_deferred_download_button`.

## 11. Test results

- `tests/unit/test_rdqa_sampling.py` — **36 passed** (sizing rules, census
  thresholds, per-population independence, stratification, allocation sums /
  capacity / determinism, seeded reproducibility, missing educator, PWID
  LER/COR vs census regions, AGYW blocked, duplicate-UIC exclusion,
  manual-version construction).
- `tests/unit/test_rdqa_indicators_export.py` — **11 passed** (NSP PWID-only,
  registry coverage, verified ⊆ reported, PWID census-region behaviour,
  missing-column warnings, results frame schema, workbook sheets/content,
  in-memory build).
- `tests/unit/test_rdqa_ui.py` — **6 passed** (page registration, PROCESSED
  gating, preceding-stage label, app.py wiring, session reset, AppTest
  empty-state render, app bootstrap).
- **Total RDQA: 53 passed, 0 failed.**
- `ruff check` on all new/modified files: **clean** (pre-existing lint in
  `app.py`/`ui/session.py` untouched).

## 12. Regression test results

- Real-data smoke test on `runtime/exports/PowerBI/Latest/KVP_Register.csv`
  (186,480 analyzed records): FSW 88,865→8,887; MSM 36,640→3,664; PWID
  19,431→2,554 split COR 1,181 / LER 695 / OTHER_REGIONS census 678; TG
  3,124→384; FFX 21,215→2,122; TRUCKERS 17,203→1,721 — all allocations sum to
  required N with sensible educator counts.
- Targeted regression (`test_ui.py`, `test_workflow_manager.py`,
  `test_ingestion.py`, `test_analytics.py`, `test_periods.py`, `test_dqa.py`):
  all pass **except 2 pre-existing `test_ingestion.py` failures**
  (`test_ambiguous_alias_raises_named_error_without_data`,
  `test_renamed_column_resolved_and_missing_required_column_structured_error`)
  which exercise `core/ingestion.py::resolve_column_aliases` — a file RDQA does
  not modify; failures reproduce on the pre-RDQA baseline.
- `test_ui.py`'s AST scan for indicator logic in `ui/` passes
  (`ui/rdqa_sampling.py` contains no groupby/agg/pivot calls).
- Full `tests/unit` sweep (benchmarks/perf/`test_properties.py` excluded —
  `hypothesis` is not installed in the venv, a pre-existing environment gap)
  is long-running on the 186k-row fixtures; interim result: no RDQA-attributable
  failures observed. Pre-existing suite defects are documented separately and
  were not touched per scope rules.

## 13. Known limitations

- **Manual selection audit granularity:** record-level select/deselect events
  are logged in aggregate (count + delta) to keep client identifiers out of the
  audit log; the full selection is preserved in the locked `SampleVersion`.
- **Sample preview caps** at 500 rows in the UI table (full set always in the
  export and version metadata).
- **"First 18 columns"** boundary is derived dynamically (first ≤18
  non-indicator columns); datasets whose demographics exceed 18 columns will
  filter on the leading 18 only, per the approved rule.
- **PWID region normalization** is strip+upper only; exotic region spellings
  fall into census (conservative), never into the sample rule.
- **AGYW** shows an explicit blocked state in the UI — by design.
- Allocation algorithm (largest remainder + capacity cap) is implemented and
  tested but remains **PROPOSED**, not owner-approved.

## 14. Unresolved programme decisions (not implemented)

- AGYW master-sample size / 50% proposal → UI shows blocked message.
- PWID LER/COR pooled sample → implemented as independent groups per approved
  rule; pooling not activated.
- PrEP "3rd and 5th month" restriction → not encoded; existing `prep_q*` flags
  used as-is.
- Automatic resolution of missing Peer Educator / duplicate UICs → exclusions
  recorded; manual authorized resolution path documented but not built.
- Alternative Region vocabulary → only canonical `region` field, normalized.

## 15. Operating instructions

1. `streamlit run app.py` → complete **Upload Data** and **Processing** as usual.
2. Open **RDQA Sampling** (unlocks at PROCESSED stage).
3. Review dataset summary → pick RDQA population (AGYW shows blocked notice).
4. Check sizing preview → set seed → **Generate stratified sample** → inspect
   metrics, allocation, and actual records.
5. Either **Confirm and lock sample**, or **Reject … manually select records** →
   filter/search/page, tick records, confirm manual sample.
6. Choose indicators + quarters → **Calculate indicator results** → review
   educator rows + GRAND TOTAL.
7. **Generate RDQA Excel export** → **Download RDQA workbook**.
8. Audit trail: `runtime/audit/rdqa_log.jsonl`; exports in `runtime/temporary/`.

## Evidence index

- Audit: `docs/rdqa/PHASE_1_IMPLEMENTATION_AUDIT.md`
- Engine: `rdqa/` (1,183 LOC), UI: `ui/rdqa_sampling.py` (579 LOC)
- Tests: `tests/unit/test_rdqa_*.py` — 53 tests, all passing
- Lint: `ruff check rdqa/ ui/rdqa_sampling.py tests/unit/test_rdqa_*.py` clean
