# DataFlow RDQA — Phase 3G UAT Test Plan

**Status: PENDING programme-user execution.** Developer-side scenario
designer checks are noted, but UAT is **not** marked complete — it requires
actual M&E/RDQA users per Phase 3 acceptance criteria.

**Test environment:** `streamlit run app.py` in `dataflow-agent-pack`,
Python venv `.venv`, a processed KP/VP dataset (register + KPLHIV), and the
real RDQA template for comparison.

**Test personas:** M&E Officer / RDQA Reviewer (primary), Data Steward
(secondary, for field/alias questions).

---

## Scenario 1 — Dataset upload

| Field | Value |
|---|---|
| Preconditions | Clean venv; `runtime/` writable; supported register workbook |
| Steps | 1. Launch app → upload register → run pipeline to PROCESSED stage → open "RDQA Sampling" |
| Expected | File recognized; correct worksheet selection; analyzed-record count shown; population identified; validation summary visible; exclusions explained |
| Dev-side check | Page renders dataset summary without error on the 186k register |
| Result | ☐ Pass ☐ Fail — evidence: ____________ |

## Scenario 2 — Generated sample

| Field | Value |
|---|---|
| Preconditions | Scenario 1 complete |
| Steps | 1. Select population (e.g., FSW) → review sizing preview → set seed → Generate |
| Expected | n = min(N, max(⌈10%N⌉,384)); educator allocations proportional & ≤ capacity; sampled records displayed; seed/method/version shown; reproducible on same seed |
| Dev-side check | Engine tests cover all rules; PWID splits LER/COR/other correctly |
| Result | ☐ Pass ☐ Fail — evidence: ____________ |

## Scenario 3 — Manual sampling

| Field | Value |
|---|---|
| Preconditions | Generated sample exists → Reject → Manual mode |
| Steps | 1. Apply demographic filters → search → page through → select records across pages/filters → verify counts |
| Expected | Full eligible frame reachable; selections persist across pages/filters/search; per-educator counts correct; deviation vs required n warned; duplicate-UIC rows absent |
| Dev-side check | Pagination/selection-sync code reviewed; selection independent of visible page |
| Result | ☐ Pass ☐ Fail — evidence: ____________ |

## Scenario 4 — Sample confirmation

| Field | Value |
|---|---|
| Preconditions | Manual or generated sample under review |
| Steps | 1. Confirm & lock → note version ID → inspect audit log |
| Expected | New immutable version (RDQA-S00x); `sample_confirmed` audit event; sample_hash present; re-confirm creates a NEW version, never mutates |
| Dev-side check | Integrity + versioning unit-tested |
| Result | ☐ Pass ☐ Fail — evidence: ____________ |

## Scenario 5 — Quarterly calculations

| Field | Value |
|---|---|
| Preconditions | Confirmed sample |
| Steps | 1. Select indicators + Q1/Q2 → Calculate → inspect educator table + GRAND TOTAL |
| Expected | Only applicable indicators listed (NSP → PWID only); per-educator rows + GRAND TOTAL; rates = verified ÷ reported recomputed from aggregates; warnings surfaced for missing flag columns |
| Dev-side check | KAT tests + Phase 1 reconciliation (0 mismatches on real data) |
| Result | ☐ Pass ☐ Fail — evidence: ____________ |

## Scenario 6 — Excel export

| Field | Value |
|---|---|
| Preconditions | Calculations complete |
| Steps | 1. Generate export → open workbook → check 4 sheets → reconcile totals → check Audit Metadata |
| Expected | Sheets: Sampled Records / Sampling Summary / Quarterly Indicator Results / Audit Metadata; sample rows match confirmed version; indicator rows match screen; meta includes sample hash + calculation version |
| Dev-side check | Export reopen-verified; formula-injection guard active |
| Result | ☐ Pass ☐ Fail — evidence: ____________ |

## Scenario 7 — Interruption and recovery

| Field | Value |
|---|---|
| Preconditions | Confirmed sample + (optionally) in-progress manual draft |
| Steps | 1. Confirm sample → **restart the Streamlit app** → re-upload/re-process same dataset → open RDQA page → observe recovery; repeat with an unsaved manual draft |
| Expected | Confirmed sample restored with integrity verification + "Recovered" notice; manual draft restored as **unconfirmed** working state for the matching population; invalid draft IDs dropped with warning; no silent regeneration; no cross-session leakage |
| Dev-side check | Persistence + draft tests pass; restore drill executed (see verification doc) |
| Result | ☐ Pass ☐ Fail — evidence: ____________ |

## Scenario 8 — Data integrity and privacy

| Field | Value |
|---|---|
| Preconditions | Any stage |
| Steps | 1. Attempt invalid operations (empty selection confirm, tampered snapshot, formula-like text in fields) → inspect logs/audit |
| Expected | Clear errors; audit events recorded; no client identifiers in `runtime/audit/rdqa_log.jsonl`; exported text cells neutralized; temp filenames sanitized |
| Dev-side check | Security tests pass (10/10) |
| Result | ☐ Pass ☐ Fail — evidence: ____________ |

---

## Evidence log

| Test ID | Persona | Dataset | Date | Result | Defects | Retest |
|---|---|---|---|---|---|---|
| UAT-01 | | | | | | |
| UAT-02 | | | | | | |
| UAT-03 | | | | | | |
| UAT-04 | | | | | | |
| UAT-05 | | | | | | |
| UAT-06 | | | | | | |
| UAT-07 | | | | | | |
| UAT-08 | | | | | | |

**Sign-off:** ____________________  (M&E/RDQA lead)  Date: ________
