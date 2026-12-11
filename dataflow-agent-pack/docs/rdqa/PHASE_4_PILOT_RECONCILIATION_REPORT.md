# DataFlow RDQA — Phase 4F Pilot Output Reconciliation Report

**Status: PENDING programme-user execution.** This report records what can be
reconciled technically now, and defines exactly what must be reconciled when
pilot datasets run. Nothing here is fabricated programme evidence.

## 4F.1 Technical reconciliation already executed (developer-side)

| Check | Result | Evidence |
|---|---|---|
| Full workflow on synthetic fixture | generate → confirm → calc → export consistent | `test_rdqa_*.py`, 99 tests pass |
| Known-answer indicator reconciliation | 11 KAT tests: independent pandas path vs engine — all pass | `test_rdqa_indicators_kat.py` |
| Backup → delete → restore → re-export | workbook signature **byte-identical** | `runtime/rdqa_restore_drill.py` (Phase 3F) |
| Tamper detection | modified parquet → integrity refusal verified | restore drill + tests |
| Real-register schema profile | 186,480 rows × 418 cols; region ∈ {LER, NRR, WKR, COR, NER}; no "Nairobi" literal | pandas profile, this phase |
| Sampling rules | census <384; 10%/384 min; PWID LER/COR vs others; stratified proportional | `test_rdqa_sampling.py`, property tests |

## 4F.2 Programme reconciliation — pending pilot datasets

For each pilot dataset (see `PHASE_4_CONTROLLED_PILOT_PLAN.md` §4.3), record
in the table below **after** execution:

| Dataset ID | Pop | Quarter | Source N | Eligible N | Excluded | Dup-UIC groups | Expected n | Actual n | PE count | HTS rep/ver | HE rep/ver | STI rep/ver | CD rep/ver | TB rep/ver | NSP rep/ver | PrEP rep/ver | GT ver% | Mismatches |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| _pending_ | | | | | | | | | | | | | | | | | | |

## 4F.3 Reconciliation rules

- Compare **system output vs authoritative programme records** where
  available; where unavailable, compare vs an independent calculation
  (the KAT method) and classify residual differences.
- Classify every difference: sampling-expected / source-data issue /
  programme-definition / calculation defect / template interpretation.
- Never alter source data or expected values to force a match.
- Grand Total must equal aggregate verified ÷ aggregate reported — never an
  average of Peer Educator percentages.

## 4F.4 Preliminary observations from developer-side runs

- HTS export shows one consolidated row where the template has "# Sample of"
  and "# Total" rows — pending decision D-05; verify programme expectation.
- PWID region mapping (LER/COR vs "Nairobi and COR") is the highest-risk
  open item — see decision D-04 and readiness finding P-01.
- No calculation defects were found in Phases 2–3 testing; treat any pilot
  mismatch as suspect-data or definition issue until proven otherwise.
