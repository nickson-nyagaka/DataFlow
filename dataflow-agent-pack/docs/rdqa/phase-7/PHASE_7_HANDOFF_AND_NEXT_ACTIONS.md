# Phase 7 — Handoff & Next Actions

## State achieved

**State 1 — Mobilization complete, pilot awaiting execution.**
State 2 (executed pilot) was not reachable: it requires named people,
authorized data, written decisions and signatures — none exist yet, and
none were fabricated.

## Deliverables (14 docs, `docs/rdqa/phase-7/`)

Baseline audit · governance action register (GB-01…09) · stakeholder
mobilization register · engagement pack · dataset readiness register ·
decision closure register · pilot protocol · M&E UAT execution pack ·
deployment readiness · action/schedule register (A-01…14) · stakeholder
communication pack (5 ready drafts, unsent) · gate/risk tracker ·
final mobilization report · this handoff.

## The single next action

**Programme leadership sends Communication 1** (in
`PHASE_7_STAKEHOLDER_COMMUNICATION_PACK.md`) requesting the five role
appointments. Everything else cascades from named people:

- Custodian named → dataset authorization (Comm 3) → Gate 2
- Tester named → UAT scheduling → Gate 4
- Decision-maker named → Comm 2 answers → Gate 3 (D-04 → PWID Gate 2)
- Tech custodian → declaration (Comm 4) → Gate 5
- Approver → Comm 5 → Gate 6

## What developers can still do without stakeholders

- Nothing further is needed code-wise. If real UAT later surfaces a
  defect, it gets a DF-06-xx ID and a separately approved fix task.
- Keep `runtime/rdqa_verification_report.json` as the technical baseline;
  re-run `runtime/rdqa_verify.py` only if code or data changes.

## Watch items

- Do not let the Phase 5 dev-register results be cited as pilot evidence.
- Do not label PWID regional outputs programme-approved before D-04.
- Do not upgrade release classification without gate evidence.

## Outcome

**Outcome A — controlled pilot, conditional — remains in effect.**
RDQA is ready to enter controlled use the moment the organization names
its people and authorizes its data.
