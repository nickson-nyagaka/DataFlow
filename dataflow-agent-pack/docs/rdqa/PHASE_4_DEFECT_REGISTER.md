# DataFlow RDQA — Phase 4H Defect Register

No defects have been raised yet — programme-user UAT has not been executed.
Developer-side testing (Phases 1–3, 99 tests) found and fixed defects already;
known non-defect limitations are tracked in the decision register.

| ID | Description | Class | Repro | Expected | Actual | Root cause | Proposed fix | Tests | Retest | Status |
|---|---|---|---|---|---|---|---|---|---|---|
| — | _none yet_ | | | | | | | | | |

## Pre-registered watch items (from readiness assessment — verify during UAT, not confirmed defects)

| Watch ID | Item | If confirmed → class |
|---|---|---|
| W-01 | PWID region split (LER/COR vs "Nairobi and COR") may mis-scope verification | High — programme decision D-04 |
| W-02 | HTS consolidated row vs template's two rows may fail template conformance | Medium — decision D-05 |
| W-03 | PrEP 3rd/5th-month note unimplemented may over-verify | Medium — decision D-03 |
| W-04 | "verify ≥15 from MOH362" not enforced may under-verify facility HTS | Medium — decision D-06 |
| W-05 | Manual draft restores IDs but not filter/search context | Low — enhancement |

## Rules for this register

- Only demonstrated defects get fixed; watch items stay open until UAT or a
  programme decision confirms them.
- Every fix: regression test + full RDQA suite + diff review + doc update.
- Programme-definition mismatches are decision-register items, not code
  defects, unless the code contradicts an approved rule.

---

## Phase 5 note

Defect tracking continues in `PHASE_5_DEFECT_REGISTER.md` (DF-05-xx IDs).
Watch items W-01…W-05 remain open pending programme decisions.
