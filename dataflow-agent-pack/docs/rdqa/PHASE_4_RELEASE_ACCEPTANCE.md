# DataFlow RDQA — Phase 4I Release Acceptance

## Decision: **Outcome A — Approved for controlled pilot** (conditional)

Not Outcome B. Programme-user UAT has **not** been executed; programme
decisions D-01…D-14 remain unanswered; the deployment/access model is
undeclared. No release acceptance is claimed beyond controlled pilot.

## Outcome A conditions — status

| Condition | Status |
|---|---|
| Technical baseline verified | ✅ HEAD `09345d1`→Phase 4 docs; 99 tests pass; app imports cleanly |
| Pilot environment prepared | ✅ pilot plan, dataset register template, readiness assessment |
| Data authorization confirmed | ⏳ **pending** — custodian must authorize pilot datasets |
| Critical defects absent | ✅ none identified in readiness assessment |
| Deployment restrictions documented | ✅ `PHASE_4_DEPLOYMENT_AND_ACCESS_DECISION.md` — single-operator model with controls, or blocker if shared |
| Stakeholder engagement package ready | ✅ brief, demo guide, feedback form |
| UAT materials ready | ✅ Phase 3 plan preserved + Phase 4 feedback form |
| Backup/restore demonstrated | ✅ Phase 3F drill, byte-identical re-export |

## What must happen before Outcome B (operational deployment)

1. Pilot wave 1 executed by real M&E users (FSW + MSM + PWID) with
   authorized datasets; all UAT-01…UAT-08 recorded.
2. **D-04 answered** (Nairobi↔LER mapping) — blocks trustworthy PWID
   results; highest priority.
3. D-03, D-05, D-06 interpreted (PrEP months, HTS dual rows, MOH362).
4. D-01 AGYW decision (or AGYW stays blocked — acceptable).
5. Deployment model declared; if shared/networked → auth model required
   first (release blocker).
6. Pilot reconciliation report completed; differences dispositioned.
7. Zero unresolved Critical/High defects.
8. Programme sign-off recorded (names/dates — not fabricated here).

## What would force Outcome C

- Material calculation discrepancy found in pilot.
- PWID deployed with wrong region mapping (if D-04 shows LER ≠ Nairobi).
- Shared/network deployment attempted without auth model.
- Failed recovery or integrity check in real use.
- Programme rejects methodology or outputs.

## Current classification

**PENDING PILOT → conditional Outcome A granted for controlled
demonstration and Pilot Wave 1 only**, subject to: authorized datasets,
declared single-operator (or approved) deployment, D-04 answered before
PWID results are relied upon, and all UAT executed by real users.
