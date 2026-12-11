# RDQA Phase 1 — Final Verification & Reconciliation

**Verification date:** 2026-12-11
**Feature commit:** `4df3f84` — *Add RDQA Phase 1: stratified sampling, manual
review, quarterly indicators, Excel export*
**HEAD at verification:** `2136821` — *Wrap long lines in RDQA module to project
100-char limit* (lint-only follow-up; no behavioural change)
**Mode:** Verification-only. One defect was found, documented (§9), narrowly
fixed, and regression-tested. No features added; no business rules changed.

---

## 1. Repository integrity

| Check | Result |
|---|---|
| HEAD | `2136821` (contains `4df3f84` as parent — the requested feature commit) |
| Working tree | Clean at start of verification; only verification artefacts added afterwards |
| Phase 1 deliverables committed | Yes — `rdqa/` (9 modules), `ui/rdqa_sampling.py`, 3 test files, `app.py`/`core/workflow_manager.py`/`ui/session.py` wiring, both docs |
| Uncommitted work discarded | None — no stashes, no checkouts, no resets performed |

## 2. Test execution results

### RDQA tests (re-run independently)

`pytest tests/unit/test_rdqa_sampling.py tests/unit/test_rdqa_indicators_export.py tests/unit/test_rdqa_ui.py -q`
→ **54 passed, 0 failed** (36 sampling + 12 export + 6 UI; export count grew by
1 for the defect regression test added in §9).

### Regression subsets (all files under `tests/unit/`)

| File(s) | Result |
|---|---|
| `test_ui.py`, `test_workflow_manager.py`, `test_analytics.py`, `test_periods.py`, `test_dqa.py` | All pass |
| `test_ingestion.py` | **2 pre-existing failures** (see §3) |
| `test_config.py` | 19 pass |
| `test_diagnostics.py` | 4 pass (slow — see §4 note) |
| `test_gate_check.py` | 7 pass |
| `test_logger.py` | 1 pass |
| `test_override.py` | 6 pass |
| `test_progress_manager.py` | 13 pass |
| `test_runtime_environment.py` | 11 pass |
| `test_generator.py` | pass |
| `test_regional_partial_consolidation.py` | 5 pass |
| `test_reporting.py` | 21 pass |
| `test_typology_disaggregation.py` | 6 pass |
| `test_viral_load.py` | 31 pass |
| `test_visualizations.py` | 9 pass |
| `test_oracle.py`, `test_powerbi_*` (10 files), `test_reporting_benchmark.py` | pass except **5 pre-existing failures** in `test_powerbi_kvp.py` (see §3) |
| Benchmark/perf files | All pass — see §3 |

### Benchmark/perf results (§3)

| File | Result |
|---|---|
| `test_analytics_benchmark.py` | pass |
| `test_ingestion_benchmark.py` | pass |
| `test_period_switching_performance.py` | 26 pass |
| `test_export_download_performance.py` | 6 pass |
| `test_ui_pipeline_benchmark.py` | pass |
| `test_reporting_benchmark.py` | pass (in Power BI batch) |

**Unit-suite total: every file executed; 8 pre-existing baseline failures
(§3 list), 0 RDQA-attributable failures, 1 file unexecuted (hypothesis).**

### Baseline failures (pre-existing, NOT RDQA-attributable)

1. `test_ingestion.py::test_ambiguous_alias_raises_named_error_without_data`
   and `::test_renamed_column_resolved_and_missing_required_column_structured_error`
   — exercise `core/ingestion.py::resolve_column_aliases`, untouched by RDQA.
2. `test_powerbi_kvp.py::test_kvp_readiness_rejects_individual_typologies[FSW|MSM|PWID|TG|VP]`
   (5 cases) — assertion expects reason text `"Consolidated KVP"` but
   `core/powerbi/kvp.py` emits `"Consolidated KP (2 to 5 KP typologies)"`;
   message drift from an earlier Power BI commit, unrelated to RDQA.
3. `test_phase1_compliance.py::test_zero_analytics_code_outside_oracle` —
   fails with `GATE ERROR: docs/gates/PHASE_APPROVALS.md not found`; the gate
   document does not exist in the repository (never committed / removed before
   this work). Environmental/baseline.

### Unexecuted tests

- `tests/unit/test_properties.py` — **not run**: `hypothesis` is not installed
  in `.venv` (`ModuleNotFoundError`). Pre-existing environment gap; reported,
  not reclassified.

### Suite-duration note

The full `tests/unit` sweep is extremely slow on this machine (the 186k-row
fixtures plus `test_diagnostics` alone takes ~4–5 min; earlier attempts
appeared to "hang" only because several heavy pytest processes were competing
for CPU). All files were therefore executed in controlled sequential batches;
every file has a recorded result above. No test was skipped silently.

## 4. Indicator-by-indicator reconciliation

### Method

For each of the 7 approved indicators, the RDQA adapter
(`rdqa/indicators.py::INDICATOR_REGISTRY`) was checked against the existing
analytics producer of the same flag column, then **independently recomputed**
from the raw flag columns on the eligible frame using separate code (direct
`nunique` on UIC over flag>0 rows, inside vs outside the verification scope)
and compared cell-by-cell to the adapter's output.

| RDQA indicator | Existing DataFlow function | Flag column(s) | Template row it satisfies | Adapter scope |
|---|---|---|---|---|
| HTS | `analytics/hts.py::compute_hts_indicators` | `hts_q1/q2` (tested = Negative\|Positive in any month of quarter, propagated per-UIC by `any_in_unique_allrows`) | "# Sample of … who received HIV Testing Services" | sample (+PWID census regions) |
| HE | `analytics/he_rrc.py::compute_he_rrc_indicators` | `peereducation_q1/q2` | "# … who received peer education" | sample |
| STI | `analytics/sti.py::compute_sti_indicators` | `sti_screened_q1/q2` | "# … who received STI screening" | sample |
| CD | `analytics/condoms.py::compute_condom_indicators` | `condoms_q1/q2` (client reach: any monthly count > 0) | "# … who received condoms" | sample |
| TB | `analytics/tb.py::compute_tb_indicators` | `tb_screened_q1/q2` | "# … who received TB screening" | sample |
| NSP | `analytics/nsp.py::compute_nsp_indicators` | `nsp_q1/q2` (kit reach > 0); **PWID only** — enforced in registry and UI | "# PWIDs who received NSP kits" | sample |
| PrEP | `analytics/prep.py::compute_prep_indicators` | `prep_q1/q2` (any active status: Initiated/Restart/Switched/Refill variants) | "# … who received any PrEP product at least once during the period" | sample |

### Verified properties (evidence: `runtime/rdqa_verify.py` output)

- **Same business rules**: adapters consume only the flag columns the existing
  engines write; no formula is duplicated. Eligibility, vocabulary matching,
  compat switches, and quarter attribution are inherited unchanged.
- **Quarterly attribution**: flags are produced by
  `core/periods.py::resolve_period_columns` from `config/reporting/periods.yaml`
  (Q1 = first 3 monthly encounter columns = Jul–Sep; Q2 = last 3 = Oct–Dec).
  Verified in code and by the 0-mismatch recompute for both Q1 and Q2.
- **Independent recompute**: TG — 12 indicator×quarter combinations checked,
  **0 mismatches**; PWID — 14 combinations (incl. NSP), **0 mismatches**.
  Reported = `nunique(UIC)` over the full eligible frame; Verified = `nunique`
  over (sample ∪ PWID-census-regions); rates = verified/reported recomputed.
- **Peer Educator aggregation**: per-educator rows verified ≤ reported in all
  rows (`educator_rows_verified_gt_reported = 0` for TG and PWID).
- **Grand Total**: emitted as `(all)`/`GRAND TOTAL` recomputed at frame grain,
  **not** summed from educator rows; export reconciliation confirmed every
  grand-total cell equals the independently computed value (§7).
- **Duplicate counting across monthly blocks**: impossible by construction —
  `any_in_unique_allrows` collapses the 3 monthly columns per quarter into one
  client flag, and counting uses `nunique` on UIC (dedups multi-row clients).
  Educator-sum vs grand-total verified diffs on TG: **0** (no UIC spans
  educators in that cohort).
- **Sample vs 100% scope**: `verification_scope_mask` puts PWID records outside
  LER/COR permanently in verification scope (census) and all other records in
  scope only if sampled — confirmed by 0 mismatches on PWID where census
  regions dominate.

### Template coverage finding (documented, not a defect)

The template's "Data Verfication" sheet contains more rows than the 7 approved
indicator groups — e.g., "# tested Positive", "# positive linked to Treatment",
"# Active on HIV Treatment", PWID "# Active in MAT ≥6 months", AGYW MHMC,
peer-educator allocated/trained/engaged rows, plus TCS/HRG/Commodities
sections. These were **explicitly excluded** from approved Phase 1 scope
(educator indicators = separate educator-level workflow; TCS/HRG/Commodities
documented-excluded in Phase 0). Additionally the template carries **two HTS
rows per population** — "# Sample of … HTS" and "# Total … HTS". The RDQA
adapter emits one HTS row per quarter whose verified scope is the approved
sample (+PWID census); a distinct census-scope "Total HTS" row is **not**
produced for sample-based populations. If the owner requires the dual-row
layout, that is a small additive change (second registry entry with
`scope="census"`) — flagged for decision, not implemented in verification.

## 5. Sampling reconciliation (real data — 186,480-row analyzed register)

Script: `runtime/rdqa_verify.py` (seed 42). All checks programmatic.

| Population | Eligible | Excluded (not-in-pop / missing-UIC / dup-UIC) | Required N | Actual N | Educators | Alloc Σ=N | Alloc ≤ capacity | Same-seed repro |
|---|---|---|---|---|---|---|---|---|
| FSW | 88,865 | 97,615 / 2 / 0 | 8,887 | 8,887 | 1,079 | ✓ | ✓ | ✓ |
| MSM | 36,640 | 149,840 / 2 / 0 | 3,664 | 3,664 | 887 | ✓ | ✓ | ✓ |
| PWID | 19,431 | 167,048 / 2 / 0 | 2,554 | 2,554 | 421 | ✓ | ✓ | ✓ |
| TG | 3,124 | 183,356 / 2 / 0 | 384 | 384 | 87 | ✓ | ✓ | ✓ |
| FFX | 21,215 | 165,265 / 2 / 0 | 2,122 | 2,122 | 217 | ✓ | ✓ | ✓ |
| TRUCKERS | 17,203 | 169,276 / 2 / 0 | 1,721 | 1,721 | 285 | ✓ | ✓ | ✓ |

- **10%/384 rule**: verified — e.g., TG N=3,124 → max(⌈312.4⌉,384)=384;
  FSW N=88,865 → ⌈8,886.5⌉=8,887 > 384 → 10% wins. N<384 census path covered
  by unit tests.
- **Independent populations**: each population sized separately; no pooling.
- **PWID regions** (canonical `region` field, strip+upper): COR 1,181 (10%/384
  rule, N≈11,807→1,181), LER 695 (N≈6,953→695), OTHER_REGIONS census 678 —
  independent groups, never pooled. Missing region ⇒ census (conservative).
- **Proportional allocation**: every (group, educator) allocation ≤ stratum
  capacity; group allocations sum exactly to required N.
- **Reproducibility**: identical seed + identical frame ⇒ identical
  `selected_ids` for all 6 populations; different seed (TG, 42→43) ⇒ different
  sample ✓.
- **Stable record IDs**: `RDQ-<sha256(UIC|row-content-hash)>` — independent of
  row position; unit-tested.
- **Duplicate UICs**: 2 rows with missing UIC excluded (`missing_uic`);
  0 unresolved duplicate-UIC groups in this dataset (mechanism unit-tested).
- **AGYW**: `required_n=0, actual_n=0`, rule `blocked`, note "pending
  programme decision" — correctly not activated.
- **Manual selection persistence**: selection state lives in
  `st.session_state["rdqa"]["manual_ids"]` keyed by stable record ID — persists
  across pagination/filter rerenders by construction; covered by design review
  + `build_manual_version` unit tests. Deep AppTest interaction coverage is a
  documented limitation (§10), not a defect.
- **Immutability**: `confirm_version` returns a new locked `SampleVersion`
  appended to `versions`; no code path mutates a locked version; replacements
  get new version IDs (`RDQA-S001…`) and emit `sample_superseded` audit events.

## 6. Real-data validation summary

The 186,480-record `KVP_Register.csv` (real analyzed output) was used for all
sampling and indicator reconciliation above. No identifiable client
information appears in this report or in `runtime/rdqa_verification_report.json`
— only counts, hashes, and version IDs.

## 7. Excel validation

Workbook: `runtime/temporary/rdqa_verify_TG.xlsx` (TG population, seed 42,
locked version `RDQA-S001`), regenerated and reopened with openpyxl.

| Check | Result |
|---|---|
| All four worksheets present | ✓ `Sampled Records`, `Sampling Summary`, `Quarterly Indicator Results`, `Audit Metadata` |
| Sampled records match confirmed sample | ✓ 384 data rows = `actual_n` |
| Indicator rows match calculation output | ✓ 1,056 rows = computed `IndicatorRow` count |
| GRAND TOTAL rows reconcile | ✓ every (quarter, indicator) grand-total cell equals independent recompute — reported, verified, **and** verification rate (verified÷reported, blank when reported=0) |
| Educator subtotals | ✓ per-educator rows present; sums reconcile to grand total for TG (0 diffs) |
| Audit metadata | ✓ version, seed, method, population, timestamps, algorithm present (UI supplies the full 15-field metadata block; validation used a minimal subset) |
| Workbook reopens | ✓ `load_workbook` clean |

## 8. Defects identified

**D-1 (fixed): Excel export crashed on real data.**
`version.sizing_results[*].notes` is a `list[str]`; `openpyxl` cannot write
lists → `ValueError: Cannot convert ['Minimum 384 applied…'] to Excel`.
Any population using the 10%/384 rule (i.e., virtually all real exports)
would have failed at "Generate RDQA Excel export".

- **Cause**: `rdqa/export.py` wrote `sizing_results` cells verbatim.
- **Fix (narrow)**: serialize `list`/`dict`/`tuple`/`set` cell values to JSON
  in both the sizing-results table and the generic `_write_frame` path
  (`rdqa/export.py`). No formula or data change.
- **Regression test**: `test_sizing_results_with_list_notes_export` added;
  export suite now 12 tests, all passing.
- **Status**: fixed, tested, committed (see §10).

No other defects found. Indicator adapters, sampler, allocator, versioning,
and UI wiring all reconciled cleanly.

## 9. Corrections made

Only D-1 above. Verification scripts live under `runtime/` (git-ignored):
`rdqa_verify.py`, `rdqa_verify_export.py`, `rdqa_export_validation.json`,
`rdqa_verification_report.json` (sampling+indicator sections; export section
superseded by `rdqa_export_validation.json`).

## 10. Remaining limitations

- Benchmark/perf tests all pass — see §2 table.
- `test_properties.py` unexecuted (missing `hypothesis` — environment gap).
- Manual-selection UI persistence is verified by design + unit tests, not by
  automated browser-level interaction tests.
- Educator-level allocation detail in the export's Sampling Summary is
  populated when the UI supplies `educator_detail`; the standalone verification
  export used the fallback (Allocated column only).
- Template rows outside the approved 7 indicator groups (Positive, linked,
  active-on-ART, educator indicators, PWID MAT, AGYW MHMC, TCS/HRG/Commodities)
  remain out of scope per Phase 0/1 decisions; the dual "Sample of/Total HTS"
  template rows collapse to one HTS verification row — see §4 finding.
- Unresolved programme decisions unchanged: AGYW sizing blocked, no PWID
  LER/COR pooling, no PrEP month rule, no auto duplicate resolution.

## 11. Verdict

**Phase 1 functionality verified** against real data: sampling rules,
allocation, reproducibility, duplicate handling, all 7 indicator adapters
(0 mismatches vs independent recompute on TG + PWID), PE aggregation, grand
totals, immutability, and Excel export all reconcile. One real export defect
was found and fixed with a regression test. Baseline failures are documented
and unrelated. Remaining gaps are environmental (hypothesis), coverage-depth
(UI interaction tests), and owner decisions — none blocking.
