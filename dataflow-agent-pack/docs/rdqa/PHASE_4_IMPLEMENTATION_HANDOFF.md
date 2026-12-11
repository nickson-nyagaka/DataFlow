# DataFlow RDQA — Phase 4 Implementation Handoff

## Executive summary

Phase 4 moved RDQA from "technically complete, pending UAT" to "ready for
controlled programme pilot." **No application code was changed** — Phase 4
was governance, evidence-gathering, and preparation, which is the correct
scope: the system needed programme evidence, not more features.

## Deliverables (all in `docs/rdqa/`)

| Doc | Status |
|---|---|
| PHASE_4_PILOT_READINESS_ASSESSMENT.md | ✅ executed — app verified, real register profiled, 1 Medium finding (D-04 region), no Critical/High |
| PHASE_4_CONTROLLED_PILOT_PLAN.md | ✅ 2-wave plan; Wave 1 = FSW+MSM+PWID |
| PHASE_4_STAKEHOLDER_BRIEF.md | ✅ honest limitations included |
| PHASE_4_DEMONSTRATION_GUIDE.md | ✅ 9-step ~45-min sequence |
| PHASE_4_UAT_FEEDBACK_FORM.md | ✅ blank — awaits real testers |
| PHASE_4_PILOT_RECONCILIATION_REPORT.md | ⏳ technical evidence recorded; programme rows pending datasets |
| PHASE_4_DEPLOYMENT_AND_ACCESS_DECISION.md | ✅ options matrix + single-operator controls + release gate |
| PHASE_4_DEFECT_REGISTER.md | ✅ empty defect table + 5 pre-registered watch items |
| PHASE_4_RELEASE_ACCEPTANCE.md | ✅ **Outcome A conditional** — not B |
| Phase 3 decision register | ✅ updated with Phase 4 evidence (region profile) |

## Key evidence produced this phase

- Real register profile: 186,480 × 418; region codes {LER, NRR, WKR, COR,
  NER}; **no "Nairobi" literal** → sharpens decision D-04.
- App import smoke test clean; 99 RDQA+property tests re-verified passing.
- Deployment/access analysis: no authZ → single-operator-only acceptable;
  shared/network = blocker.

## Status distinctions (per prompt requirements)

- **Implemented & tested:** everything from Phases 1–3 (unchanged).
- **Technically verified:** app startup, test suite, restore drill.
- **Programme-validated:** ❌ none yet — requires real users.
- **UAT:** ⏳ pending — materials ready, no users executed.
- **Blocked by programme decision:** AGYW (D-01), PWID regions (D-04),
  PrEP months (D-03), HTS rows (D-05), MOH362 (D-06), auth/deployment.
- **Not implemented:** out-of-scope template indicators (educator,
  commodities, treatment-linkage) — documented, awaiting scope decision.

## Outstanding items & owners

| Item | Owner needed | Evidence required |
|---|---|---|
| Pilot datasets + authorization | Data custodian | Completed §4.3 register per dataset |
| UAT execution | M&E officer(s) | Completed feedback forms |
| D-04 region mapping | Programme/M&E authority | Written confirmation of Nairobi↔LER or official region list |
| D-01, D-03, D-05, D-06 | Programme authority | Answers to decision briefs |
| Deployment model + custodian | Programme management | Signed deployment decision |
| Programme acceptance | Authorized signatory | Recorded approval |

## Release recommendation

**Controlled pilot only (Outcome A, conditional).** Do not represent this
as production-ready. The single highest-value next action is getting D-04
answered, because it gates whether PWID pilot numbers can be trusted.
