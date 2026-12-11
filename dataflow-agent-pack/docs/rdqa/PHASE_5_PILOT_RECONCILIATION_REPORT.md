# RDQA Phase 5 — Pilot Reconciliation Report

**Status: developer-side reconciliation executed on the project register;
programme-authoritative reconciliation PENDING authorized pilot datasets.**

## Dataset

`KVP_Register.csv` — 186,480 rows × 418 cols, analyzed register export.
Not a custodian-authorized pilot dataset; results are technical evidence.

## Frame reconciliation (UAT-01/02)

| Metric | Value |
|---|---|
| Source rows | 186,480 |
| Prepared frame rows | 186,478 |
| Exclusions | missing_uic = 2; duplicate_uic_unresolved = 0 |
| Duplicate UIC groups | 0 |
| UIC column | `kp_vp_unique_identifier_code` |
| Region column | `region` |

## Sampling reconciliation (all populations, seed=42)

| Pop | Eligible N | Required n | Actual n | Educators | Alloc OK | Capacity OK | Same-seed repro |
|---|---|---|---|---|---|---|---|
| FSW | 88,865 | 8,887 | 8,887 | 1,079 | ✅ | ✅ | ✅ |
| MSM | 36,640 | 3,664 | 3,664 | 887 | ✅ | ✅ | ✅ |
| PWID | 19,431 | 2,554 | 2,554 | 421 | ✅ | ✅ | ✅ |
| TG | 3,124 | 384 | 384 | 87 | ✅ | ✅ | ✅ |
| FFX | 21,215 | 2,122 | 2,122 | 217 | ✅ | ✅ | ✅ |
| TRUCKERS | 17,203 | 1,721 | 1,721 | 285 | ✅ | ✅ | ✅ |

- TG different-seed selection diverges ✅; AGYW blocked (n=0, rule_kind=blocked) ✅.

### PWID regional detail (D-04 relevant)

| Region group | Rule | Eligible | Required |
|---|---|---|---|
| COR | 10%/min-384 | 11,807 | 1,181 |
| LER | 10%/min-384 | 6,946 | 695 |
| OTHER_REGIONS | census | 678 | 678 |

If the programme confirms "Nairobi" ≠ LER, the OTHER_REGIONS census pool and
the LER sample size both change — **PWID numbers are provisional until D-04.**

## Indicator reconciliation (UAT-05, independent pandas recomputation)

| Pop | Indicator rows | Quarters | Independent checks | Mismatches | Educator verified>reported |
|---|---|---|---|---|---|
| TG | 1,056 | Q1+Q2 | 12 | **0** | 0 |
| PWID | 5,908 | Q1+Q2 | 14 | **0** | 0 |

Verification rates recalculated independently — all match; GRAND TOTAL rows
present per indicator/quarter (12 for TG).

## Export reconciliation (UAT-06, TG)

- 4 sheets present; Sampled Records = 384 data rows = confirmed sample;
  Quarterly Indicator Results = 1,056 rows = computed rows; Audit Metadata
  present; workbook reopens cleanly; all sampled rates recalc correctly.

## Programme reconciliation — pending

Compare against authoritative programme records when custodian supplies
pilot datasets (register template in `PHASE_4_CONTROLLED_PILOT_PLAN.md` §4.3).
No programme records were available or fabricated.

## Defects/mismatches found

None in sampling or indicators. One tooling defect (DF-05-01, verification
script off-by-one) — fixed; see Phase 5 defect register.
