# DataFlow RDQA — Phase 4C Stakeholder Brief

## What RDQA is and why

RDQA (Rapid Data Quality Assessment) verifies programme reporting: for each
population and quarter, it **samples eligible client records**, verifies
indicator values against source documentation, and produces a
**verification-rate report** per Peer Educator and in total — in the format
of the approved RDQA template.

## What it does

1. **Upload** a register (Excel/CSV).
2. **Select population** — only populations with approved sampling rules are
   offered (FSW, MSM, PWID, TG, FFX, Truckers). AGYW is deliberately blocked.
3. **Generate or manually select** a sample:
   - Standard rule: `min(N, max(⌈10% N⌉, 384))`, census below 384.
   - PWID: 10%/384 independently for LER and COR regions; census elsewhere.
   - Stratified proportionally across Peer Educators; reproducible seed.
   - Manual mode lets you pick specific records; your draft is saved and can
     be recovered after a restart.
4. **Confirm** the sample — creates an immutable version with an integrity
   hash.
5. **Calculate indicators** for a quarter (Q1 Jul–Sep / Q2 Oct–Dec):
   HTS, HE, STI, CD, TB, NSP (PWID only), PrEP — computed with the existing
   DataFlow analytics engines.
6. **Export** a 4-sheet Excel workbook: sampled records, indicator results,
   Peer Educator summaries with verification rates, GRAND TOTAL, audit
   metadata.

## What programme users are asked to validate

- Sample sizes match the approved methodology.
- Peer Educator allocations are correct and explainable.
- Selected records are the right records.
- Indicator numbers match what the programme expects.
- Verification percentages are interpretable.
- The Excel output is usable in reporting.
- Warnings/errors/exclusions are clear.

## Current limitations (be honest about these)

- **No per-user login.** Anyone with access to the running app can do
  anything. Acceptable only on a controlled single-operator deployment;
  shared/network deployment requires an auth decision first.
- **AGYW** sampling is blocked pending a sizing decision.
- **Some template rows are not implemented** (educator indicators,
  commodities, treatment-linkage rows) — documented in the decision
  register; confirm whether they're needed.
- **PWID region naming**: template says "Nairobi and COR"; the register uses
  region codes (LER, NRR, WKR, COR, NER). We need your confirmation of the
  intended mapping **before PWID pilot results are trusted**.
- PrEP "3rd/5th month" note and "verify ≥15 from MOH362" are not yet
  operationalized — pending your interpretation.
- Audit log detects tampering but isn't tamper-proof.

## What we need from you

- Run the UAT scenarios with real (or authorized de-identified) datasets.
- Answer the open decisions in the decision register.
- Confirm the deployment model (single operator vs shared).
- Sign off pilot wave reviews.
