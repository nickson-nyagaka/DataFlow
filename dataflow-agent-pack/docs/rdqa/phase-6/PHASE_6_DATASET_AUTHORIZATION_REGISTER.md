# Phase 6 — Dataset Authorization Register

The `KVP_Register.csv` used in Phase 5 developer testing is **NOT**
authorized for pilot use — technical testing ≠ authorization.

## Register

| Dataset ID | Population | Region | Period | Source/SR | Custodian | Sensitivity | Direct IDs? | De-identification | Authorized purpose | Authorized users | Storage | Export restrictions | Retention | Auth date | Evidence | Status |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| _none submitted_ | | | | | | | | | | | | | | | | PENDING_AUTHORIZATION |

## Authorization template (for custodian completion)

Copy per dataset:

```
Dataset ID: RDQA-P1-<POP>-<YYYYQ#>
Population / Region / Reporting period:
Source organization / SR / register date:
Data custodian (name, role):
Sensitivity classification:
Contains direct identifiers?  yes / no
De-identified extract required?  yes / no
Authorized purpose: controlled RDQA pilot UAT only
Authorized users: <named M&E testers>
Approved storage location:
Export restrictions (who may receive workbooks):
Retention (delete after pilot? date?):
Authorization date + approval evidence (signature/email ref):
Status: PENDING_AUTHORIZATION → AUTHORIZED_FOR_CONTROLLED_PILOT
```

## Pilot execution impact

**Wave 1 FSW/MSM are BLOCKED_PENDING_AUTHORIZED_DATASET.**
PWID Gate 1 additionally needs an authorized dataset; Gate 2 needs D-04.
No pilot scenario can be marked `PROGRAMME_USER_UAT` until a dataset is
authorized and a real tester executes it.
