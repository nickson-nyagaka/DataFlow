# RDQA Sampling — Implementation Handoff

Audience: engineer/agent taking over RDQA development (e.g. Antigravity).
Last updated: 2026-12-14, HEAD `14f829f` on `main`.

## 1. What RDQA is

Rapid Data Quality Assessment: programme-level verification sampling for Key
Populations (FSW, MSM, PWID, TG), Vulnerable Populations (FFX, Truckers) and
AGYW. Flow: upload register → validate → analyse Peer Educator (PE)
distribution per subcounty → propose/select PEs → sample their peer records →
confirm (lock) sample → calculate quarterly service indicators → export.

## 2. Entry points

- `launcher.py` — root gateway; RDQA is a module card → `active_module="RDQA"`.
- `app.py` — KP-only pages; RDQA section also present for parity.
- `ui/rdqa_sampling.py` — the entire RDQA page (~1300 lines). Page entrypoint
  is `render_rdqa_page()` at module bottom.
- Run: `run_dataflow.bat` / `run_launcher.bat` → `launcher.py` (Streamlit 1.67).

## 3. Module map

### Backend engine — `rdqa/` (pure pandas, no Streamlit)

| File | Role |
|---|---|
| `fields.py` | Column resolution by logical field (`record_id`, `peer_educator`, `peer_educator_name`, `region`, `sub_county`, `population_type`…) via token aliases; `demographic_columns()` for filters. |
| `sampling.py` | `prepare_frame` (adds `_rdqa_record_id`, `_rdqa_educator`, `_rdqa_exclusion_reason`; excludes missing/duplicate UIC), `apply_population_and_filters` → eligible frame, `generate_sample_from_work` (stratified random by PE, seed-reproducible), `build_manual_version`, `confirm_version` (immutability), `verify_sample_integrity`. |
| `sizing.py` | Approved sample-size rules: FSW/MSM/TG/FFX/TRUCKERS `n=min(N,max(ceil(10%N),384))`; PWID same rule per region group (LER/COR pct, others census); **AGYW = 50% of cohort** (recently activated). |
| `pe_selection.py` | PE-level analysis: `pe_distribution` (per-subcounty PE peer counts, rank, HIGHEST/LOWEST/BOTH boundary, ties disclosed), `subcounty_summary`, `sample_peer_educators` (**cluster sampler**: volume-band-stratified random PE draw per subcounty, whole-PE cohorts → record IDs, seed-reproducible), `pe_display_name_column` (PE **names**, not codes), `pe_selection_audit`. |
| `indicators.py` | `INDICATOR_REGISTRY` (HTS, HE, STI, CD(condoms), TB, NSP[PWID], PrEP) mapping to `run_analytics` flag columns (`hts_q1`, `condoms_q1`, `nsp_q1`, `sti_screened_q1`, `tb_screened_q1`, `prep_q1`, `peereducation_q1`); `compute_indicator_results` → per-PE + grand-total rows (Reported = full-population unique-UIC flags; Verified = inside verification scope). |
| `export.py` | `write_rdqa_workbook` (4-sheet: Sampled Records / Sampling Summary / Quarterly Indicator Results / Audit Metadata), `write_sampled_dataset` (**original columns only** — strips `_`-prefixed helpers), `write_pe_summary_workbook`, formula-injection sanitisation. |
| `persistence.py` | Snapshots + manual drafts keyed by dataset `input_file_hash`; `validate_draft_ids`, `verify_sample_integrity`. |
| `audit.py` | JSONL audit logger (`runtime/audit/rdqa_log.jsonl`). |

### UI layer

| File | Role |
|---|---|
| `ui/rdqa_sampling.py` | Page: typology onboarding → own upload (`run_full_pipeline`) → validation summary → sampling → review/manual → confirm → PE summary + indicators pivot → export. State namespaced `st.session_state["rdqa"]` via `_state()`; dataset state `st.session_state["rdqa_dataset"]`. |
| `ui/rdqa_grid.py` | AG Grid wrapper (`st_aggrid` 1.2.1.post2, AG Grid v32.2.1): typed per-column filters (set-filter ≤500 uniques, number, date, text), multi-sort, dedicated `_rdqa_select` checkbox column, pagination 200/page, sidebar panels, global search. `build_grid_options`, `grid_display_frame` (original cols + hidden `_rdqa_record_id`), `selected_ids_from_response`. |

## 4. Workflow (as built)

1. **Typology cards** — FSW/MSM/PWID/TG, FFX/Truckers; AGYW shown disabled
   (sizing rule exists but no `config/populations/agyw.yaml` → pipeline can't
   ingest it yet). TCS/HRG/Commodities never offered.
2. **Upload** — own `file_uploader` → `run_full_pipeline` → validation
   (missing UIC, duplicate UIC groups, exclusions, eligible counts).
3. **Sampling step** — step caption shows stage; "Generate stratified sample"
   (auto, record-level stratified by PE) or "Reject…manually select".
4. **Manual mode** — collapsed "PE summary by subcounty" expander (optional);
   "Propose PE-based sample" → review table (Subcounty | PE name | records |
   volume band | TOTAL row vs required n) → "Use this PE sample"; then the
   **AG Grid** of the full eligible register for tick-level adjustment;
   selections persist in `manual_ids` across filters/sorts/pages/draft
   recovery; "Confirm and lock manual sample" → `build_manual_version` +
   `confirm_version`.
5. **Locked** — "Sampled Peer Educators" table (subcounty | PE name | records
   | TOTAL), collapsible sampled-dataset view, indicator multiselects +
   "Calculate indicator results" (integrity check → `compute_indicator_results`
   on `state["work"]` flags), detail table + **reach pivot** (PE × Quarter ×
   Indicator, **Reported** counts, TOTAL margins).
6. **Export** — RDQA workbook + PE summary + original-column sampled dataset.

## 5. Key design decisions / invariants

- **Sampling unit is the PE cluster**: once a PE is selected, ALL their
  eligible records enter the sample (user-confirmed requirement).
- **PE identity = (subcounty, PE name)** — names, not codes
  (`pe_display_name_column`).
- **Volume balance**: PEs banded low/mid/high by peer count per subcounty,
  round-robin deal — not biased to high-volume educators; ties disclosed.
- **Original columns preserved**: sampled dataset export strips only
  `_`-prefixed RDQA helpers; column order/names/values untouched.
- **Confirmed samples immutable**: `confirm_version` + integrity hash;
  changes require a new version.
- **Selection state ≠ grid state**: `manual_ids` (stable `_rdqa_record_id`)
  is authoritative; grid is display-only sync via `selectionChanged`.
  Programmatic changes (PE-apply, draft restore, clear) bump
  `state["_grid_nonce"]` to recreate the grid.

## 6. Tests & commands

- Env: `.venv` (Python 3.14/3.15 mixed pycache — delete `__pycache__` dirs if
  stale-import errors appear). Deps pinned in `requirements.txt`
  (`streamlit==1.67.0`, `streamlit-aggrid==1.2.1.post2`).
- Run RDQA suite:
  `.venv/Scripts/python.exe -m pytest tests/unit/test_rdqa_*.py -x -q`
  (~118 tests: sampling, pe_selection, grid, ui, persistence, indicators,
  security, export/kat).
- Lint: `.venv/Scripts/python.exe -m ruff check <files>` (project line length
  is longer than IDE flake8's 79 — IDE warnings on >79 chars are cosmetic).

## 7. Known gaps / open issues

- **Indicator calculation performance**: `compute_indicator_results` loops
  indicators × periods × educators with boolean masks — slow on large frames.
  Logic is correct (reuses `run_analytics` flags) but unprofiled on the real
  TG file; user reported slowness/possible missing flag columns on their
  upload path — needs a live debug session.
- **AGYW**: sizing rule = 50%, but no pipeline population config → typology
  still gated. Needs `config/populations/agyw.yaml` + population plumbing.
- **AG Grid selection restore** (`pre_selected_rows`) is best-effort.
- **PE selection not in persisted draft JSON** — record IDs are; PE set is
  session-scoped.
- **400+ column grids** are heavy; pagination helps but first render on the
  full register may be slow.
- No browser screenshots yet — AppTest verifies structure, visual QA pending.
- Governance: programme-user UAT still 0/8; Outcome A (controlled pilot)
  remains the release classification — see `docs/rdqa/phase-6|7/`.

## 8. Governance docs

`docs/rdqa/` — phases 1–5 flat; `phase-6/` acceptance framework; `phase-7/`
mobilization pack (decision register D-01…D-14, UAT plan, stakeholder comms).
