# Phase 7 — M&E UAT Execution Pack

Scenario IDs preserved from Phase 3/5. For each: objective, preconditions,
user actions, expected, evidence, feedback questions, acceptance, failure
handling. Tester operates the app; developer does not lead.

## UAT-01 — Dataset upload & validation

- **Objective:** upload authorized register; verify recognition, counts,
  population ID, exclusions.
- **Preconditions:** authorized dataset; declared environment.
- **User actions:** open RDQA → upload file → select worksheet → review
  summary, population, field resolution, exclusions.
- **Expected:** correct counts; eligible/excluded distinguishable; dup-UIC
  policy applied; unsupported populations not silently accepted.
- **Evidence:** dataset ID, counts reconciliation, sanitized screenshot.
- **Feedback:** "Was it clear what was excluded and why?"
- **Acceptance:** dataset identifiable & correctly profiled.
- **Failure:** record where user got stuck; classify defect vs confusion.

## UAT-02 — Sample-size calculation

- **Objective:** verify `min(N, max(⌈10%N⌉,384))`, census <384,
  per-population independence.
- **User actions:** select population → inspect eligible N → read sizing
  preview → independently sanity-check the number.
- **Expected:** formula visible and correct; PWID regional rules shown
  separately (provisional pending D-04).
- **Feedback:** "Does the sizing explanation make sense to you?"
- **Acceptance:** user can explain the sample size.

## UAT-03 — Educator allocation & generation

- **Objective:** proportional PE allocation, reproducibility.
- **User actions:** generate sample → inspect strata/allocation →
  regenerate same seed → compare.
- **Expected:** allocation sums to n; capacity respected; same seed → same
  records; different seed may differ.
- **Feedback:** "Could you explain who gets how many records and why?"

## UAT-04 — Manual selection & draft recovery

- **Objective:** manual mode usability + draft recovery.
- **User actions:** reject generated → manual mode → filter, search,
  paginate, select → interrupt → restart → recover draft → confirm.
- **Expected:** full eligible frame; selections persist; draft restored
  unconfirmed; confirmation explicit.
- **Feedback:** "Would you trust a manual selection you made yesterday?"

## UAT-05 — Quarterly indicators

- **Objective:** 7 indicators, Q1/Q2, rep/ver, rates, GRAND TOTAL.
- **User actions:** pick quarter → calculate → inspect PE rows + GT →
  spot-check a number against source records.
- **Expected:** NSP only for PWID; rates = verified/reported; GT =
  aggregate recalc (not averaged).
- **Feedback:** "Do the percentages mean what you expect them to mean?"

## UAT-06 — Excel export

- **Objective:** workbook completeness/usability.
- **User actions:** export → open in Excel → inspect 4 sheets → check
  sample rows, indicator results, GT, metadata.
- **Expected:** all sheets present; numbers reconcile; opens cleanly.
- **Feedback:** "Could you use this workbook in a report as-is?"

## UAT-07 — Recovery & integrity

- **Objective:** interruption resilience (guided by coordinator).
- **User actions:** confirm sample → restart app → verify recovery offer →
  reload → confirm integrity; (coordinator demonstrates backup restore).
- **Expected:** confirmed sample recovers; hash verifies; draft (if any)
  restores unconfirmed.
- **Feedback:** "Would you feel safe closing the app mid-task?"

## UAT-08 — Privacy & access controls

- **Objective:** confirm declared deployment restrictions hold.
- **User actions:** observe who can reach the app; check no login exists;
  discuss export handling.
- **Expected:** localhost-only; single operator; exports treated as
  confidential; limitations understood.
- **Feedback:** "Do the access restrictions match how your team works?"

## Failure handling (all scenarios)

Record: step reached, expected vs actual, screenshot (sanitized), tester
quote, severity guess. Do NOT fix live — log as DF-06-xx candidate.
