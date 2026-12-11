# Phase 7 — Stakeholder Engagement Pack

One-page brief to send to M&E leadership / programme authority when
mobilization begins. Honest status throughout.

## RDQA pilot — overview for programme stakeholders

**What it is:** A module inside DataFlow that draws a random sample of
eligible client records per population per quarter, lets an M&E officer
verify indicator values against source records, and produces a
verification-rate report in the approved RDQA template format.

**Technical status:** Verified. Sampling rules, Peer Educator allocation,
all 7 indicators (HTS, HE, STI, CD, TB, NSP-PWID-only, PrEP), quarterly
calculations, Excel export, sample integrity and backup/restore have all
been tested — including a full run on a real 186,480-record register with
zero calculation mismatches.

**What is NOT done:** No programme officer has used it yet. No dataset
has been formally authorized for pilot use. Several methodology questions
await your written answers. It is **not approved for operational
production use** — only a controlled pilot.

## Proposed Wave 1 scope

FSW + MSM (standard sampling) first; PWID follows a two-stage track —
general workflow testing can proceed, but its regional sampling results
stay provisional until you confirm whether the template's "Nairobi"
means the register's **LER** region.

## Known limitations (please read)

- No per-user login — single-operator workstation only for now.
- AGYW sampling is blocked pending your sizing decision.
- Some template rows (educator indicators, commodities) aren't
  implemented — confirm if needed.
- PrEP "3rd/5th month" and "verify ≥15 from MOH362" need your
  interpretation.

## What we need from you

1. Name the five pilot roles (custodian, tester, decision-maker, tech
   custodian, approver).
2. Authorize one FSW or MSM dataset (de-identified preferred).
3. Answer the methodology questions (one-page decision brief attached).
4. Confirm the deployment model (single workstation vs shared).
5. Schedule ~2 hours of M&E officer time for UAT.

## Acceptance criteria for the pilot

- All 8 UAT scenarios executed by a real M&E officer.
- Sample sizes match the approved formula independently verified.
- Indicator results reconcile with programme records.
- Workbook usable in reporting.
- No unresolved Critical/High defects.
- Your written sign-off on the defined scope.
