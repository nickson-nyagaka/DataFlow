# RDQA Phase 1 — Implementation Audit

Pre-implementation audit of the existing DataFlow codebase for the approved RDQA
stratified-sampling and quarterly-indicator workflow. Read-only findings; no
application code was modified to produce this document.

## 1. Existing architecture and relevant files

| Concern | Location | Notes |
|---|---|---|
| App entry / navigation | `app.py` | `st.navigation` over `ui/*.py` pages grouped Workflow / Reporting / System |
| Workflow gating | `core/workflow_manager.py` | `WorkflowStage` ranks, `_PAGE_REQUIRED_STAGE`, `PAGE_SCRIPT_PATHS` |
| Session state | `ui/session.py` | `init_session_state`, `reset_session`, `get_active_pipeline_result` |
| Pipeline runner | `core/runner.py` | `run_full_pipeline` → `PipelineResult` (incl. `cleaned_register` = **analyzed** frame with indicator flag columns) |
| Ingestion | `core/ingestion.py` | multi-format, sheet detection, `resolve_column_aliases`, `DEFAULT_REGISTER_ALIASES` |
| Template schema | `core/template_schema.py` | `REGISTER_DEMOGRAPHIC_HEADERS` (19 cols incl. Region, SR Name, County, Sub-County, Ward, Hotspot, KP/VP name, phone, UIC, Key/Vulnerable population Type, DOB, Age, Sex, first contact, enrolment, HIV status, CCC, Peer Educator, Peer Educator Code); encounter blocks 53 cols × ≤6 |
| Cleaning | `core/cleaning.py` | non-mutating; canonical ID cols cleaned; `sr_name` → "Unknown"; dates → YYYY-MM-DD |
| Record validation | `core/record_validation.py` | `filter_client_records`, `count_unique_client_ids` |
| Dedup detection | `core/deduplication.py` | `identify_duplicate_uics` (flags all rows of duplicated UIC, keeps nothing dropped), `get_duplicate_uic_summary` |
| Periods | `core/periods.py`, `config/reporting/periods.yaml`, `core/population_rules.py` | Q1 = Jul–Sep (3 cols), Q2 = Oct–Dec (3 cols), SEM = 6; `resolve_period_columns` slices matched encounter columns into Q1/Q2/SEM by position |
| Analytics | `analytics/engine.py` + per-indicator modules | see §2 |
| KPLHIV | `analytics/kplhiv.py`, `core/ingestion.py` (KPLHIV sheet) | `process_kplhiv_frame`, `compute_kplhiv_summary` |
| AYP/AGYW | `AYP/` package | separate module; Int_Tracker + AYPLHIV trackers (`AYP/config/ayp.yaml`) |
| Audit | `core/audit.py` (`SheetAudit`, `WorkbookAudit.compute_frame_hash`), `core/override.py` (`OverrideManager`, JSONL audit pattern) | |
| Exports | `reporting/excel_exporter.py`, `package_builder.py`, `cleaned_data_exporter.py`, `dqa_exporter.py`; `ui/download_helpers.py` (deferred download via `st.download_button(data=callable)`) | openpyxl conventions |

## 2. Indicator calculation functions — inputs/outputs

All indicator engines are **per-row flag producers** on the cleaned register.
Each resolves its monthly encounter columns via `resolve_period_columns`
(regex family pattern → first 3 = Q1, next 3 = Q2, first 6 = SEM), then emits
`<indicator>_<period>` columns of 0/1 (or counts for commodity totals).

| Indicator | Function | Flag columns (per quarter) | Semantics |
|---|---|---|---|
| HTS | `analytics/hts.py::compute_hts_indicators` | `hts_q1/q2`, `hts_Negative_q1/q2`, `hts_Positive_q1/q2`, `hts_sem`, `hts_sem_any` | client tested = any of P/N/ND/NA? — actually `any_in_unique_allrows(cols, ["Negative","Positive"])`; Negative/Positive sub-counts separate |
| HE (peer education + RRC) | `analytics/he_rrc.py::compute_he_rrc_indicators` | `peereducation_q1/q2/sem`, `rrc_q1/q2`, `he_rrc_q1/q2` | peer-education "Yes" any month in quarter; `he_rrc` = PE OR RRC composite |
| STI | `analytics/sti.py::compute_sti_indicators` | `sti_screened_q1/q2/sem`, `sti_diagnosed_*`, `sti_treated_*` | screened = "Yes"; diagnosed/treated separate flags |
| CD (condoms) | `analytics/condoms.py::compute_condom_indicators` | `condoms_q1/q2/sem` (client reach >0), `total_condoms_q1/q2/sem` (sum of counts) | numeric coercion; reach flag vs commodity total |
| TB | `analytics/tb.py::compute_tb_indicators` | `tb_screened_q1/q2/sem` | screened = "Yes" |
| NSP | `analytics/nsp.py::compute_nsp_indicators` | `nsp_q1/q2/sem` (reach), `total_nsp_*` (sums) | PWID-oriented; gated by `compat.legacy_comment_out_pwid_nsp` in pipeline? — verify: engine calls it unconditionally; population gating is via `defined_package` config/reporting |
| PrEP | `analytics/prep.py::compute_prep_indicators` | `prep_q1/q2`, `prep_refill_*`, `prep_initiate_*`, `prep_restart_*`, `prep_switched_*`, `prep_disc_*`, `prep_sem` | active statuses = Initiated/Restart/Switched/Refill variants |

**Aggregation semantics:** `analytics/common.py::any_in_unique_allrows` propagates a
client's event across **all rows sharing the same UIC** (client grain).
`compute_indicator_aggregate(..., legacy_row_sum=...)` chooses row-sum vs
unique-UIC counting; production `config/compat.yaml` sets
`legacy_row_sum_flags: true` (row sums in `build_register_summary`).

**Quarter mapping:** not calendar-derived — `resolve_period_columns` takes the
first `q1_columns_count` (3) matched encounter columns as Q1 and the next 3 as
Q2, per `config/reporting/periods.yaml` (`reporting_cycle: Jul-Dec 2026`).

**Dedup/missing handling:** `deduplicate_register_by_uic` exists but is **not**
applied in the main pipeline; duplicate UICs are flagged by DQA
(`core/validation.py`) and indicators aggregate at client grain via
`any_in_unique_allrows`. Missing values → flags 0; invalid dates → NaT.

**Peer Educator aggregation:** `build_register_summary` groups by
county/sr_name/region only — **no existing per-educator aggregation**. Educator
field on the analyzed frame: `peer_educator_code` (canonical, cleaned of `.0`);
the raw "Peer Educator" name column, when present in a real template file,
survives under its original header (unmapped columns keep raw names).

**Population field:** individual-mode datasets carry the session `population`
(FSW/MSM/PWID/TG/VP). VP files additionally carry a raw
`Key/Vulnerable population Type ` column (values like FFX/TRU) used by
consolidation (`key_vulnerable_population_type`).

## 3. Existing quarterly period definitions

`config/reporting/periods.yaml`: Q1 = columns 1–3 of each encounter family
(Jul–Sep), Q2 = columns 4–6 (Oct–Dec), SEM = all 6. `PERIOD_RULES` in
`core/population_rules.py` mirrors this. **Reuse `resolve_period_columns`
indirectly via the existing analytics engines — RDQA must not re-slice columns.**

## 4. Peer Educator and population field mappings (verified on real run)

Ran `ingest_workbook` + `clean_register_frame` + `run_analytics` on
`samples/Sample_FSW_Cohort.xlsx`: analyzed frame = 208 columns; canonical demo
columns present: `kp_vp_unique_identifier_code`, `county`, `region`, `sr_name`,
`age`, `sex_m_f_`, `date_of_birth_dd_mm_yyyy_`, `date_of_enrolment`,
`peer_educator_code`, `hiv_status_at_enrollment`,
`ccc_number_nupi_n_a_10_digit_number_`. Indicator flag columns appended.

**Gaps confirmed:**
- `ward`, `sub_county`, `hotspot_name`, `key_vulnerable_population_type`,
  peer-educator *name* are **not** canonicalized in individual mode — they
  survive only under raw template header names when present (e.g.
  `"Sub-County"`, `"Ward "`, `"Key/Vulnerable population Type "`). RDQA needs a
  tolerant field resolver over canonical + raw-header candidates.
- The synthetic sample lacks several template demo columns entirely; real KP
  template files (19 demo cols) will expose them under raw names.

## 5. Validation and duplicate-handling behaviour

- `filter_client_records` drops only no-content/formula-artifact rows at
  ingestion; partial records retained.
- Duplicates: never auto-removed in pipeline. `identify_duplicate_uics` flags
  all rows of a duplicated UIC. RDQA approved policy: unresolved duplicate
  groups are **excluded from the sampling frame** with recorded reason;
  groups preserved for authorized manual resolution (resolution UI out of
  Phase-1 scope — flagged as limitation).
- Missing `peer_educator_code` → DQA `missing_pe_code` exception; for sampling,
  records without educator are placed in an explicit `(missing)` stratum —
  visible, never silently dropped.

## 6. Export patterns

openpyxl workbooks written under `runtime/` then downloaded via
`ui/download_helpers.render_deferred_download_button` (deferred `data=callable`).
RDQA exporter will follow the same write-then-defer pattern; existing exporters
untouched.

## 7. Integration points

- **Data source:** `st.session_state["pipeline_result"].cleaned_register`
  (analyzed frame) via `ui.session.get_active_pipeline_result()` — gives all
  indicator flags for free. Population from `st.session_state["population"]`;
  VP sub-population from the raw pop-type column.
- **Navigation:** add `st.Page("ui/rdqa.py", ...)` — new "RDQA" group or
  appended to Workflow; gate on `WorkflowStage.ANALYTICS_VIEWED` (requires
  processed data) or a dedicated stage. Minimal edits to `app.py`,
  `core/workflow_manager.py`, `ui/session.py`.
- **Audit:** JSONL append at `runtime/audit/rdqa_log.jsonl` mirroring
  `OverrideManager` conventions; reuse `WorkbookAudit.compute_frame_hash`.

## 8. Risks and dependencies

| Risk | Mitigation |
|---|---|
| Raw-header field names vary across partner workbooks | Tolerant resolver with candidate lists + manual column pickers in UI |
| `legacy_row_sum_flags: true` in prod compat | RDQA verified counts computed at **unique-UIC grain** explicitly (`nunique`), documented divergence from summary row-sums |
| One row per client assumption | UIC-grain aggregation throughout; duplicate UIC groups excluded anyway |
| VP pop-type column absent in some files | Warn + block FFX/Truckers selection until mapped |
| Large frames in session state | Store IDs/metadata only; reference `pipeline_result` frame |
| PWID region vocabulary | Normalize (strip/upper); unmatched regions → census group + warning, never guessed |
| AGYW master sample unresolved | AGYW option shown as **blocked** with reason; no sampling activated |

## 9. Proposed implementation file structure

```
rdqa/
  __init__.py
  fields.py        # tolerant column resolution (educator, region, pop-type, UIC, demographics)
  sizing.py        # per-population/per-region-group sample-size rules (10%/384, census, AGYW blocked)
  allocation.py    # capacity-constrained largest-remainder integer allocation (isolated, swappable)
  selection.py     # seeded reproducible selection (random.Random(seed) per stratum, stable record IDs)
  sampling.py      # frame prep, duplicate exclusion, SamplingConfig/SampleVersion models, orchestrate generate
  indicators.py    # indicator registry → existing analytics flag columns; scope (sample vs census); PE aggregation; grand total
  export.py        # openpyxl RDQA workbook (4 sheets)
  audit.py         # RDQA JSONL event logger
ui/
  rdqa.py          # Streamlit page: upload-status → population → generate → preview → manual → confirm → indicators → export
config/rdqa/
  sampling_rules.yaml   # population rules + indicator scope map + unresolved-decision flags
tests/unit/test_rdqa_*.py, tests/integration/test_rdqa_*.py
docs/rdqa/PHASE_1_IMPLEMENTATION_AUDIT.md (this file), PHASE_1_IMPLEMENTATION_HANDOFF.md
```

## 10. Unresolved dependencies carried into implementation

- AGYW master-sample sizing — **blocked**, UI shows reason.
- PWID LER/COR pooling — **not pooled**; LER, COR, and other-region groups sized independently (conservative reading of "do not pool without approval").
- PrEP month restriction — **not implemented**; existing `prep_*` quarterly flags used as-is.
- Duplicate manual-resolution workflow — exclusion + preserved groups only.
- Region normalization vocabulary — strip/upper only; unmatched → census + warning.
