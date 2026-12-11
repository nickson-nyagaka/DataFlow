# RDQA Demonstration Guide (≈30–45 min)

Audience: M&E officers / RMEALs. Presenter: developer or data-quality lead.
Use an authorized, preferably de-identified dataset.

## 1. Introduce (5 min)

- Show `PHASE_4_STAKEHOLDER_BRIEF.md` slides/printout.
- State the goal: verify sampling + indicators produce numbers the programme
  can trust, in the template format.

## 2. Upload (3 min)

- Open DataFlow → RDQA page → upload the register.
- Point out: file recognized, worksheet selected, record count, validation
  summary, excluded records (e.g., duplicate UIC groups).

## 3. Population & sizing (5 min)

- Select population (e.g., FSW).
- Show the sizing preview: eligible N, `min(N, max(⌈10%N⌉, 384))`,
  census explanation if N < 384.
- Show Peer Educator strata counts and proportional allocation preview.
- **Say aloud:** "the minimum 384 applies per population, independently."

## 4. Generate sample (3 min)

- Click generate. Show sampled records table.
- Show metadata: seed, version, counts.
- Optional: regenerate to demonstrate reproducibility (same seed → same
  sample when filters unchanged).

## 5. Manual selection (5 min)

- Switch to manual mode.
- Demonstrate: demographic filters, search, pagination, selections persist
  across pages/filters, selected count.
- **Demo draft recovery (optional):** select some records, refresh/restart
  the app, return — draft restored for the same population + dataset, and
  clearly labelled as unconfirmed.
- Confirm: manual sample becomes a new immutable version; deviations
  reported.

## 6. Indicators (8 min)

- Pick quarter (Q1 Jul–Sep or Q2 Oct–Dec).
- Show available indicators: HTS, HE, STI, CD, TB, NSP (PWID only), PrEP.
- Run calculation. Show Peer Educator summary + GRAND TOTAL.
- Explain: verified ÷ reported = verification rate; GRAND TOTAL is
  recalculated from aggregates, not averaged.
- For PWID: show LER/COR sample regions vs census regions — **flag that the
  region mapping is pending programme confirmation (D-04)**.

## 7. Export (3 min)

- Download workbook. Open it: 4 sheets — sampled records, indicator
  results, Peer Educator summaries, GRAND TOTAL + audit metadata.
- Show source-traceability metadata (dataset hash, version, quarter, seed).

## 8. Audit & recovery (3 min)

- Show audit events recorded (anonymized).
- Show confirmed sample recovery after restart; integrity hash check.
- State backup/restore drill already passed (Phase 3F).

## 9. Collect feedback (5 min)

- Hand out `PHASE_4_UAT_FEEDBACK_FORM.md`.
- Capture: what worked, what didn't, whether numbers matched expectations,
  severity, recommendations.

## Talking points / honesty notes

- Do NOT claim per-user security — it's a controlled single-operator tool.
- Do NOT present synthetic data as real programme evidence.
- Mark anything unclear as "pending programme decision", not "bug" or "ok".
