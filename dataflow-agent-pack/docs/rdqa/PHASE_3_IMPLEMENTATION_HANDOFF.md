# DataFlow RDQA — Phase 3 Implementation Handoff

**Baseline:** `b137ad5` (Phase 2 docs). **Phase 3 commits:** `ca06c50`
(3A/3B/3D) + documentation commit (this file).
**Release classification: PENDING UAT** — technical gates pass; programme-
user acceptance testing has not been executed and cannot be self-certified.

---

## 1. Executive summary

Phase 3 validated the RDQA implementation against the authoritative template
and programme rules, closed the last functional gap (manual-draft recovery),
executed a backup/restore drill, and produced the full operational
documentation set. No approved business rule, sampling rule, indicator
formula, or population scope was changed.

## 2. Programme validation results

- Template inspected directly: 3 sheets (`Data Sources`, `Data Verfication`
  [sic], `Action Plan`), 102 indicator rows, two quarter blocks matching
  `periods.yaml` (Q1 Jul–Sep, Q2 Oct–Dec), Verified/Reported/Percentage
  semantics — **implementation semantics match** (verified ÷ reported,
  aggregate-recomputed rates).
- Full traceability matrix produced (3A audit §2): every approved indicator
  maps to template rows, implementation component, calculation source, and
  test evidence.
- Module classification preserved: KP (FSW/MSM/PWID/TG), VP (FFX/Truckers)
  active; AGYW blocked; TCS/HRG/Commodities unreachable.

## 3. Template-to-code traceability

See `PHASE_3_PROGRAMME_VALIDATION_AUDIT.md` §2. Summary: 7 approved
indicators implemented and validated; ~20 template rows documented as
out-of-scope (educator indicators, HIV-positive/linked/active-ART, PWID
MAT, AGYW set, TCS/HRG/Commodities).

## 4. Indicator reconciliation

- Phase 1: independent recomputation on the 186k register — 0 mismatches
  (26 indicator×quarter combinations, TG + PWID).
- Phase 3C: 11 new known-answer tests (`test_rdqa_indicators_kat.py`) with
  hand-computed expectations via an independent pandas path — multi-educator
  splits, PWID census-vs-sample regions, duplicate-UIC grain, Q1/Q2
  independence, zero-denominator convention, NSP gating, GRAND TOTAL
  recomputation (not averaged). **All pass.**

## 5. Sampling validation

Rules unchanged and re-verified by the existing suite (38 sampling tests):
10%/min-384, census <384, independent populations, PWID LER/COR split +
other-region census, proportional capacity-constrained allocation,
seeded reproducibility, stable IDs, duplicate-UIC exclusion, AGYW block.

## 6. Manual draft recovery — IMPLEMENTED AND TESTED

Closes the Phase 2 documented gap:

- `manual_draft.json` per dataset hash: population, sorted record IDs,
  filters, seed, session, created/updated timestamps, `status="draft"`.
- Restored only into fresh sessions, only for the matching population,
  IDs validated against the rebuilt eligible frame (invalid dropped +
  warned). Never auto-confirmed; cannot attach to a different population.
- Cleared on any sample confirmation or new generation; superseded drafts
  cannot mutate confirmed versions.
- Audit events: `manual_draft_saved/cleared/restored/ids_dropped/corrupt/failed`.
- 7 new tests in `test_rdqa_persistence.py::TestManualDraft`.

## 7. Access-control assessment (3E)

- DataFlow has **no user identity/role model**; `render_access_guard` is a
  page gate, not authorization. Full matrix + release gate documented in
  `RDQA_ADMINISTRATOR_GUIDE.md` §Security and decision D-11.
- **Release rule:** single-operator controlled workstation = acceptable
  with documented restrictions; shared/network deployment with identifiable
  client data = **blocker** until authN/Z exists.

## 8. Backup and restore evidence (3F)

Executed drill (`runtime/rdqa_restore_drill.py`, scratch — git-ignored):
generate → confirm → calculate → snapshot → file-copy backup → delete store
→ restore → integrity verify → re-export.

**Result: PASSED** — restored sample hash identical, frames/indicator
rows/draft recovered, re-exported workbook signature **byte-identical** to
the original, tamper detection verified. Procedures documented in the
Administrator Guide.

## 9. UAT results

`PHASE_3_UAT_TEST_PLAN.md` created with 8 scenarios and evidence log.
**User execution: PENDING** — no programme users were available; nothing
was fabricated. Developer-side expectations are noted per scenario.

## 10. Known limitations

- Unconfirmed drafts restore only for their recorded population; if the
  user never selects it, the draft stays dormant on disk.
- Draft does not persist demographic filter/search context (record IDs
  only) — documented.
- HTS dual-row template structure not reproduced (decision D-05).
- PrEP month restriction not implemented (decision D-03).
- "verify ≥15 from MOH362" sub-check not separately enforced (D-06).
- Region vocabulary "Nairobi"↔LER mapping needs programme confirmation (D-04).
- No automatic snapshot purge; retention is an ops decision.

## 11. Outstanding programme decisions

D-01 AGYW sizing (blocked), D-02 PWID pooling, D-03 PrEP months, D-04
region mapping, D-05 HTS dual rows, D-06 MOH362 sub-check, D-07/D-08/D-09
vocabulary/aliases/educator-missing policy, D-11 authZ, D-12 audit
 tamper-resistance acceptance, D-13 concurrency assumption. Full register:
`PHASE_3_PROGRAMME_DECISION_REGISTER.md`.

## 12. Deployment requirements

See Administrator Guide: writable `runtime/`, backup of `runtime/rdqa/` +
`runtime/audit/`, single-process Streamlit, quarterly config from
`periods.yaml`, retention policy decision, access restrictions per §7.

## 13. Release recommendation

**PENDING UAT.** All technical acceptance criteria are met or documented;
the two genuine release gates are (a) programme-user UAT execution and
(b) the access-control decision if deployment is shared/networked.

## 14. Test results

- RDQA + property suite: **99 tests, 0 failures**
  (sampling 38, indicators_export 12, indicators_kat 11, ui 6,
  persistence 19, security 10, properties 4).
- Related regression batch earlier this phase: 68 pass.
- Baseline failures unchanged: 2 ingestion, 5 powerbi_kvp,
  1 phase1_compliance (pre-existing, unrelated).
- `ruff check` clean on all changed files.

## 15. Commit hash

Phase 3 code commit: **`ca06c50`**. Documentation commit: see `git log`
(tip of `main` at handoff).

## Status legend

- **Implemented and tested:** draft recovery, integrity, audit, security,
  performance, KAT indicator tests.
- **Programme-validated:** sampling rules, indicator semantics, template
  mapping, period config.
- **Technically verified:** restore drill, export reconciliation, regression.
- **UAT completed:** NO — pending.
- **Blocked by programme decision:** AGYW, PrEP months, HTS dual-row,
  region mapping, pooling.
- **Blocked by infrastructure/business:** per-user authZ (deployment model).
- **Not implemented:** excluded indicators/populations (by design).
