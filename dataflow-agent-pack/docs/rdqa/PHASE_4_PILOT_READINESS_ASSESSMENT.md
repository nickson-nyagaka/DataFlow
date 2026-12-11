# DataFlow RDQA — Phase 4A Pilot Readiness Assessment

**Baseline verified:** HEAD `09345d1`, clean tree, Phase 3 docs present,
99 RDQA+property tests passing (re-run this phase).
**Verdict: READY for controlled demonstration/pilot** — no Critical or High
findings; Medium/Low items documented for UAT attention.

## Verification evidence (executed this phase)

| Check | Result | Evidence |
|---|---|---|
| App import/startup | ✅ `import app` clean (Streamlit bare-mode warnings only, expected) | this session |
| RDQA test suite | ✅ 99 tests, 0 failures | pytest run |
| Register profile | ✅ real `KVP_Register.csv`: 186,480 rows × 418 cols; `region` ∈ {LER 62,827; NRR 40,307; WKR 37,951; COR 37,412; NER 7,983} — **no literal "Nairobi" value exists** | pandas profile |
| Template vs code | ✅ semantics match (Phase 3A audit) | docs |
| Persistence/recovery | ✅ snapshot + draft drill PASSED (Phase 3F) | `runtime/rdqa_restore_drill.py` output |
| Audit log | ✅ hardened logger, rotation, verify_log | tests |
| Export | ✅ 4 sheets, injection guard, fast writer | tests |

## Findings

| ID | Severity | Finding | Pilot impact | Action |
|---|---|---|---|---|
| P-01 | Medium | Real register has **no "Nairobi" region value** — codes are LER/NRR/WKR/COR/NER. Template says "Nairobi and COR". If LER ≠ Nairobi, PWID sample/census split may be wrong. | Could mis-scope PWID verification | **Do not pilot PWID region split until D-04 answered**; run PWID pilot with census-region outputs reviewed manually |
| P-02 | Medium | HTS exported as one row; template has "# Sample of" + "# Total" rows | Template conformance question during UAT | Show users the consolidated row + scope column; decision D-05 |
| P-03 | Low | PrEP month restriction unimplemented | Possible over-verification vs template note | Decision D-03; flag in UAT |
| P-04 | Low | "verify ≥15 from MOH362" not separately enforced | Possible under-verification of facility-sourced HTS | Decision D-06 |
| P-05 | Low | No per-user authZ | Only acceptable on controlled single-operator deployment | Deployment decision doc (4G) |
| P-06 | Low | In-progress draft restores IDs only, not filters/search context | Minor UX limitation on recovery | Documented |
| P-07 | Info | AGYW/TCS/HRG/Commodities correctly unreachable | None | By design |

## Defects interfering with pilot

**None identified.** No code changes required for pilot readiness.

## Pilot prerequisites checklist

- [ ] Authorized dataset(s) per pilot plan (de-identified preferred initially)
- [ ] Deployment model declared (single-operator vs shared) — see 4G doc
- [ ] D-04 region mapping answered **before PWID pilot** (or PWID pilot run
      with manual census/scope review)
- [ ] Programme users scheduled for UAT scenarios
- [ ] `runtime/` backup target confirmed
