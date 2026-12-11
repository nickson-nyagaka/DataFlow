# Phase 6 — Risk & Blocker Register

Risks ≠ blockers: a risk is a possibility; a blocker is an active gate
failure. Both tracked; release impact noted.

| ID | Type | Description | Probability | Impact | Severity | Affected | Mitigation | Owner role | Required evidence | Status | Release impact |
|---|---|---|---|---|---|---|---|---|---|---|---|
| R-01 | BLOCKER | No programme-user UAT evidence | certain (currently) | high | High | all | Recruit testers + authorized dataset | UAT coordinator | Completed feedback forms | ACTIVE BLOCKER | Gate 4 fails |
| R-02 | BLOCKER | No authorized pilot dataset | certain | high | High | all | Custodian authorization | Data custodian | Signed authorization register | ACTIVE BLOCKER | Gate 2 fails |
| R-03 | BLOCKER | D-04 unresolved (Nairobi↔LER) | certain | high (PWID only) | High | PWID regional | Written programme answer | Decision-maker | Documented response | ACTIVE BLOCKER (PWID Gate 2) | PWID regional acceptance blocked |
| R-04 | BLOCKER | Other decisions pending (D-01,03,05,06,…) | certain | medium | Medium | per-population | Decision briefs sent | Decision-maker | Register updates | ACTIVE | Methodology gate partial |
| R-05 | BLOCKER | No deployment declaration/custodian | certain | high | High | all | Complete declaration form | Programme mgmt + IT | Signed declaration | ACTIVE BLOCKER | Gate 5 fails |
| R-06 | BLOCKER | No programme sign-off | certain | high | High | all | Acceptance report after gates | Approver | Signed acceptance | ACTIVE BLOCKER | Gate 6 fails |
| R-07 | RISK | No per-user authZ | certain | high if shared | High | deployment | Single-operator controls; auth architecture if shared | IT/technical | Deployment declaration | ACTIVE RISK | Blocks shared deployment |
| R-08 | RISK | Register used in dev testing ≠ authorized; accidental pilot use of unauthorized data | medium | high | High | all | Authorization gate enforced in process | Coordinator | Register status checks | MITIGATED by process | — |
| R-09 | RISK | Client-level data in exports/screenshots leaks | low-medium | high | Medium | all | Custodian-controlled export handling; no client data in docs | All | Handling procedure in declaration | OPEN | Gate 5 |
| R-10 | RISK | PWID results circulated as approved before D-04 | medium | high | High | PWID | Label provisional; exclude from reporting | Coordinator | Clear labeling | MITIGATED by policy | — |

## Blocker summary

Gates 2, 4, 5, 6 currently **fail/pending** due to missing people, data and
signatures — not due to software. Gate 1 (technical) and Gate 3 partial
(D-04 blocks PWID only) are the only evidence-backed passes.
