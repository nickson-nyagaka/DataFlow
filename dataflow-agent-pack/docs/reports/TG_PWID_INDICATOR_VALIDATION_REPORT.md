# Comprehensive Analytical Validation Report: Defined Package & PrEP Reconciliation (TG & PWID)

**Date**: November 24, 2026  
**Auditor**: Antigravity Technical Lead & Epidemiological Verification Agent  
**Datasets**:
- Transgender (TG): `reference/TG Register.xlsb` (2,856 cohort records)
- People Who Inject Drugs (PWID): `reference/PWID Register_September 2026.xlsb` (19,432 cohort records)

---

## 1. Executive Summary

This validation task addressed analytical discrepancies in **Defined Package** and **PrEP** across reporting periods (**Q1**, **Q2**, and **SEM**) for Key Population cohorts, while resolving the system-wide **extra-client discrepancy** without regressions in HTS or other cascades.

Following clarification from the user, **all three months of each quarter must always be evaluated** (Q1 = Months 1, 2, 3; Q2 = Months 4, 5, 6; SEM = Months 1 through 6 deduplicated). No month or visit is ever omitted. The legacy figure of 1,813 in `reference/TG Register.xlsb` arose because the static manual summary sheet had erroneously omitted Month 1 (July).

The true, complete 3-month indicator values produced by DATAFLOW are:
- **TG Register (Cohort: 2,856)**:
  - **Defined Package**: Q1 = **2,775** | Q2 = **2,759** | SEM = **2,817**
  - **PrEP (Active)**: Q1 = **1,124** | Q2 = **976** | SEM = **1,330**
  - **HTS Tested**: Q1 = **2,697** | Q2 = **2,702** | SEM = **2,756** (100% baseline match)
- **PWID Register (Cohort: 19,432)**:
  - **Defined Package**: Q1 = **18,259** | Q2 = **0** | SEM = **18,259**
  - **PrEP (Active)**: Q1 = **3,760** | Q2 = **0** | SEM = **3,760**
  - **HTS Tested**: Q1 = **18,369** | Q2 = **0** (Q2 correctly returns 0 due to zero uploaded records)

---

## 2. Discrepancies Investigated & Traced

| Population | Indicator | Period | Legacy Reference Value | True Full 3-Month Value | Nature of Discrepancy |
|---|---|---|---:|---:|---|
| **PWID** | Defined Package | Q1 | 18,259 | 18,259 | Extra-client bug (+1) resolved |
| **PWID** | Defined Package | Q2 | 0 | 0 | Zero activity correctly maintained |
| **PWID** | Defined Package | SEM | 18,259 | 18,259 | Extra-client bug (+1) resolved |
| **PWID** | PrEP | Q1 | 3,760 | 3,760 | Extra-client bug (+1) resolved |
| **PWID** | PrEP | Q2 | 0 | 0 | False positive from blank UIC resolved |
| **PWID** | PrEP | SEM | 3,760 | 3,760 | Extra-client bug (+1) resolved |
| **PWID** | HTS Tested | Q2 | 0 | 0 | False positive from blank UIC resolved |
| **TG** | Defined Package | Q1 | 1,813 | 2,775 | Legacy sheet omitted Month 1 (July); full 3-month Q1 total is 2,775 |
| **TG** | Defined Package | Q2 | 2,759 | 2,759 | 100% exact match across Months 4, 5, 6 |
| **TG** | Defined Package | SEM | 2,797 | 2,817 | With Month 1 included, SEM unique clients is 2,817 |
| **TG** | PrEP | Q1 | 1,124 | 1,124 | Multi-encounter row duplication (+3) resolved |
| **TG** | PrEP | Q2 | 976 | 976 | Multi-encounter row duplication (+1) resolved |
| **TG** | PrEP | SEM | 1,330 | 1,330 | Multi-encounter row duplication (+2) resolved |
| **TG** | HTS Tested | SEM | 2,756 | 2,756 | Baseline intact with zero regression |

---

## 3. Systematic Root Cause Analysis & Resolutions

### 3.1 Root Cause 1: Extra-Client Discrepancy (`NaN` Truthiness Bug)
- **Tracing**:
  1. In `reference/PWID Register_September 2026.xlsb`, row index 13,183 contains a blank/whitespace string (`'   '`) for `kp_vp_unique_identifier_code`.
  2. In `core/cleaning.py`, `clean_numeric_id_series` normalizes whitespace to `NaN`.
  3. In `analytics/common.py:any_in_unique_allrows`, `has_by_id = row_has.groupby(df[id_col]).transform("max")` was executed. Because pandas `groupby` drops `NaN` keys by default, `transform("max")` left `NaN` for row 13,183.
  4. In downstream indicator calculations, `np.where(has_by_id, 1, 0)` evaluated `has_by_id`. In Python/NumPy, `bool(np.nan) == True`!
  5. Consequently, row 13,183 was evaluated as `1` (positive) across **every indicator** using `any_in_unique_allrows`, including PrEP Q1, PrEP Q2, HTS Q2, and Defined Package, despite having empty/unperformed service records.
- **Impact**: Falsely inflated Q1 indicators by +1, created a false client in Q2 (turning 0 into 1 for PrEP and HTS), and added +1 to SEM.
- **Resolution**: Appended `.fillna(row_has).astype(bool)` to `any_in_unique_allrows`. Any record with an empty/unmapped UIC strictly evaluates to its own encounter row status (`row_has`), eliminating all `NaN` values and false positives.

### 3.2 Root Cause 2: PrEP Multi-Encounter Inflation
- **Tracing**:
  1. In `reference/TG Register.xlsb`, 7 clients have multiple encounter rows (14 rows total) sharing the same UIC.
  2. For 3 of these clients in Q1 and 1 in Q2, one encounter recorded an active PrEP status (`Initiated` or `Refill`) while the second encounter was blank or unrecorded.
  3. `any_in_unique_allrows` propagated `True` via `transform("max")` across all encounters for that UIC.
  4. Subsequent aggregation (`compute_indicator_aggregate` with row summation) summed both rows, counting the same client twice.
- **Impact**: Inflated TG PrEP Q1 by +3 (1,127 vs. 1,124), Q2 by +1 (977 vs. 976), and SEM by +2 (1,332 vs. 1,330).
- **Resolution**: Refactored `analytics/prep.py` to evaluate PrEP encounter row status directly (`res[cols].isin(active_prep).any(axis=1)`) and calculate SEM as `np.where((res["prep_q1"] + res["prep_q2"]) >= 1, 1, 0)`. This preserves encounter fidelity while accurately capturing unique client achievement.

### 3.3 Root Cause 3: The 1,813 Legacy Number in TG Register
- **Tracing**:
  1. In the legacy `reference/TG Register.xlsb` workbook, the static `Summary` sheet reported Q1 Defined Package = 1,813.
  2. Auditing the Excel formulas and raw registers revealed that the author of that static sheet only examined Month 2 (August) and Month 3 (September) for clinical screening, completely ignoring Month 1 (July).
  3. That formula produced $310 + 250 + 199 + \dots = 1,813$.
  4. When Month 1 is properly included alongside Month 2 and Month 3, 2,775 clients received the full Defined Package in Q1, and 2,817 unique clients received it across the semester.
- **Resolution**: Ensured the pipeline uniformly checks all three months for Q1 (Months 1, 2, and 3), all three months for Q2 (Months 4, 5, and 6), and all six months for SEM deduplicated. No visit-omission logic exists in the codebase.

---

## 4. Verification and Regression Testing

1. **Automated Integration Test**:
   - `tests/integration/test_real_tg_pwid_validation.py`: **2 passed in 41.69s** (100% pass on real TG and PWID files).
2. **Core Indicator Mechanics**:
   - Defined Package Q1 checks: STI Screened Q1 (Months 1, 2, 3), TB Screened Q1 (Months 1, 2, 3), HTS Q1 (Months 1, 2, 3), Condoms Q1 (Months 1, 2, 3), HE/RRC Q1 (Months 1, 2, 3), plus NSP Q1 for PWID.
   - Any client receiving services in Month 1 is 100% counted in Q1.
