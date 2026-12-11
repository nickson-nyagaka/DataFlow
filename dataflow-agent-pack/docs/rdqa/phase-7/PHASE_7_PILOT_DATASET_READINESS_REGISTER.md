# Phase 7 — Pilot Dataset Readiness Register

Priority: one **FSW or MSM** dataset first (unblocked by D-04). PWID
dataset needed only for PWID Gate 1.

| Dataset ID | Pop | Region | Period | Source/SR | Register date | Custodian | Sensitivity | Direct IDs? | De-identified? | Purpose | Users | Storage | Export restrictions | Retention | Auth date | Evidence | Status |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| _none submitted_ | | | | | | | | | | | | | | | | | PENDING_AUTHORIZATION |

## Required dataset specification (what custodian should supply)

- Population column present (`key_vulnerable_population_type` or
  equivalent) covering FSW or MSM.
- Peer Educator field, Region field, UIC/record-ID field, monthly
  indicator columns as in the standard register layout.
- One reporting quarter's worth of encounter data is sufficient for
  indicator verification; the frame itself is cumulative.
- **Prefer de-identified extract**: RDQA needs UIC-level rows for
  sampling, but pilot validation does not require names/contacts —
  confirm with custodian which identifier columns may be dropped.

## Authorization checklist (custodian confirms each)

- [ ] Source is an authorized programme register
- [ ] Purpose = controlled RDQA pilot UAT only
- [ ] Named authorized users recorded
- [ ] Storage location declared & access-restricted
- [ ] Export recipients defined
- [ ] Retention/deletion date set
- [ ] Approval evidence (signature/email) attached

## Status

**BLOCKED_PENDING_AUTHORIZED_DATASET** — request prepared in the
communication pack (Comm 3); awaiting custodian appointment (GB-01).
