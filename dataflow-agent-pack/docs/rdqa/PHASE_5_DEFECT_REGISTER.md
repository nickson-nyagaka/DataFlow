# RDQA Phase 5 — Defect Register

Carries forward `PHASE_4_DEFECT_REGISTER.md` (empty defect table + watch
items W-01…W-05 preserved there). New defects this phase get DF-05-xx IDs.
Lifecycle: OPEN → TRIAGED → APPROVED_FOR_FIX → IMPLEMENTED → RETESTED →
CLOSED (or DEFERRED_WITH_REASON).

## Defects

| ID | UAT | Pop | Description | Severity | Root cause | Status | Fix | Retest |
|---|---|---|---|---|---|---|---|---|
| DF-05-01 | UAT-06 (dev) | TG | `runtime/rdqa_verify.py` export check crashed (`TypeError: str/int`) and miscounted data rows by 1 | Low | Script assumed 2 header rows (actual 3: title/blank/header) and didn't type-guard numerator | **CLOSED** | Guard added + `-3` offset; arithmetic re-verified against workbook (384 & 1,056 rows match) | Manual re-verification of produced workbook ✅ |

## Watch items (from Phase 4 — still unconfirmed, not defects)

| Watch | Item | Trigger to defect/decision |
|---|---|---|
| W-01 | PWID region split | Programme answer to D-04 |
| W-02 | HTS consolidated vs dual rows | Programme answer to D-05 |
| W-03 | PrEP month restriction | Programme answer to D-03 |
| W-04 | MOH362 ≥15 verification | Programme answer to D-06 |
| W-05 | Draft restores IDs not filter context | Enhancement if users complain |

## Rules

- Only demonstrated defects fixed; all fixes got regression coverage or
  manual re-verification (DF-05-01 was test tooling, verified against the
  produced workbook).
- Programme-definition disagreements route to the decision register, not
  the defect register.
