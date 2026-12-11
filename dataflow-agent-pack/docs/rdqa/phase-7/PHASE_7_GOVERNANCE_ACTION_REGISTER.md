# Phase 7 — Governance Action Register (GB-01…GB-09)

All statuses honest: nothing closed without evidence. `REQUEST_PREPARED`
means a draft exists; `REQUEST_SENT` requires confirmed transmission —
none sent yet.

| Action ID | Blocker | Required action | Responsible role | Supporting | Required evidence | Dependency | Status | Due | Closure | Release impact |
|---|---|---|---|---|---|---|---|---|---|---|
| GB-01 | No data custodian | Appoint pilot data custodian | Programme owner / M&E lead | — | Name, designation, unit, responsibilities, appointment confirmation | Management decision | ACTION_REQUIRED | — | — | Gate 2,5 |
| GB-02 | No M&E tester | Assign ≥1 M&E officer for Wave 1 UAT | M&E leadership | Coordinator | Name/ID, population, availability, participation confirmation | GB-01 optional | ACTION_REQUIRED | — | — | Gate 4 |
| GB-03 | No decision-maker | Identify authorized methodology decision-maker | Programme leadership | — | Designation + decision authority confirmation | — | ACTION_REQUIRED | — | — | Gate 3 |
| GB-04 | No technical custodian | Name technical custodian for pilot env | IT / programme mgmt | — | Name, env + backup + escalation responsibility | — | ACTION_REQUIRED | — | — | Gate 5 |
| GB-05 | No approver | Identify programme approver | Programme leadership | — | Name/designation + acceptance authority | — | ACTION_REQUIRED | — | — | Gate 6 |
| GB-06 | No authorized dataset | Custodian authorizes FSW or MSM pilot dataset | Data custodian (GB-01) | Tester | Completed authorization register entry w/ approval evidence | GB-01 | BLOCKED (awaiting custodian) | — | — | Gate 2 → UAT |
| GB-07 | Methodology decisions pending | Obtain written answers D-01/03/04/05/06 (+relevant others) | Decision-maker (GB-03) | — | Documented responses in decision register | GB-03 | REQUEST_PREPARED (clarification pack ready; not sent) | — | — | Gate 3 (D-04→PWID Gate 2) |
| GB-08 | Deployment undeclared | Complete + accept deployment declaration | Technical custodian + custodian | — | Signed declaration form | GB-04 | REQUEST_PREPARED (form ready) | — | — | Gate 5 |
| GB-09 | No programme acceptance | Approver records pilot acceptance decision | Programme approver (GB-05) | All evidence | Signed acceptance report w/ scope | GB-02,06,07,08 | BLOCKED | — | — | Gate 6 |

## Parallelizable now (no dependencies)

GB-01, GB-02, GB-03, GB-04, GB-05 are independent appointments — can all
be requested simultaneously via the communication pack.
GB-07 request can be sent as soon as GB-03 is named (the *content* is
ready now).

## What "closed" will look like

Each row closes only with the evidence column satisfied and a date
recorded. Template existence ≠ closure.
