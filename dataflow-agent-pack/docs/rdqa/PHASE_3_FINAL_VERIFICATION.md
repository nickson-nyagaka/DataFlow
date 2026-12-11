# DataFlow RDQA — Phase 3 Final Verification

**Baseline:** `b137ad5`. **Phase 3 commits:** `ca06c50` (implementation +
3A/3B docs) and the documentation commit containing this file.
**Classification: PENDING UAT** — all technical criteria verified; programme-
user UAT not executed.

---

## 1. Repository integrity

- Commit chain verified: `4df3f84 → 2136821 → 8695048 → 68f2a07 → 363df23 →
  6f41d63 → b137ad5 → ca06c50 → <docs commit>` on `main`.
- Phase 3 code changes confined to: `rdqa/persistence.py`,
  `ui/rdqa_sampling.py`, `tests/unit/test_rdqa_persistence.py`,
  `tests/unit/test_rdqa_indicators_kat.py` (new), `docs/rdqa/*`.
- No business rules, sampling rules, indicator formulas, or population
  scopes changed. No client data or secrets committed (`runtime/` ignored).

## 2. Test execution

Final suite run (this verification):

| Suite | Tests | Result |
|---|---|---|
| test_rdqa_sampling | 38 | pass |
| test_rdqa_indicators_export | 12 | pass |
| test_rdqa_indicators_kat | 11 | pass |
| test_rdqa_ui | 6 | pass |
| test_rdqa_persistence | 19 | pass |
| test_rdqa_security | 10 | pass |
| test_properties (Hypothesis) | 4 | pass |
| **Total** | **99** | **0 failures** |

Baseline failures unchanged (pre-existing, unrelated): 2× test_ingestion,
5× test_powerbi_kvp, 1× test_phase1_compliance.

## 3. Phase 3A — Programme validation audit

- Template structure verified by direct openpyxl inspection (not docs):
  sheets, 102 indicator rows, two quarter blocks (D–F "JULY - SEPT 2026",
  H–J second block), Remarks columns, Action Plan sheet.
- Semantics confirmed: Numbers Verified / Numbers reported / Percentage =
  verified ÷ reported — matches `IndicatorRow` fields.
- Traceability matrix: `PHASE_3_PROGRAMME_VALIDATION_AUDIT.md` §2.
- Discrepancies documented: HTS dual-row, PrEP month note, MOH362-15
  sub-check, "Nairobi"↔LER wording — all in decision register, none silently
  resolved.

## 4. Phase 3B — Decision register

`PHASE_3_PROGRAMME_DECISION_REGISTER.md`: D-01…D-14 with status, impact,
evidence required, and decision briefs. D-10 (draft recovery) and D-14
(backup/restore) moved to resolved-with-evidence; D-11 remains an open
release gate; AGYW stays blocked.

## 5. Phase 3C — Indicator validation

- 11 known-answer tests, independent pandas expectation path:
  - Reported = unique-UIC flagged in full eligible frame (denominator).
  - Verified = flagged ∩ (sample ∪ PWID-census regions).
  - Per-educator breakdown correct; GRAND TOTAL = aggregate recompute
    (2/3 ≠ mean of educator rates — explicitly tested).
  - Duplicate UICs counted once (unique-client grain).
  - Q1/Q2 flags independent; zero denominator → rate None.
  - NSP gated to PWID (`available_indicators` + skipped-with-warning).
  - PWID census region verified without sampling (rate 1.0 case).
- Real-register reconciliation from Phase 1 remains valid (0 mismatches);
  indicator code untouched in Phase 3.

## 6. Phase 3D — Sampling/demographic validation

- Sampling suite unchanged and green (38 tests): sizing, PWID regions,
  allocation capacity, reproducibility, exclusions, AGYW block.
- Field resolution uses actual schema (`fields.py` name variants +
  first-18-col boundary derived from data, not hardcoded) — reviewed;
  alias vocabulary profiling recorded as decision D-08 for UAT datasets.

## 7. Phase 3E — Manual draft recovery

- Implemented in `rdqa/persistence.py` + `ui/rdqa_sampling.py`:
  `manual_draft.json` per dataset hash; restore gated to fresh session +
  matching population; ID validation against rebuilt eligible frame;
  cleared on confirm/generate; audit events throughout.
- Tests (7 new): roundtrip, timestamp preservation, per-dataset isolation,
  clear, corrupt handling, ID validation, no-version-leak.
- Cannot attach to different population (population stored + enforced);
  cannot become confirmed (draft kind ≠ SampleVersion; tested).

## 8. Phase 3F — Access-control assessment

- No identity model exists — documented, not invented.
- Access-control matrix + release gate in Administrator Guide;
  decision D-11 open. Single-operator deployment acceptable with
  documented restrictions; shared/network = release blocker.

## 9. Phase 3G — Backup/restore exercise

Executed `runtime/rdqa_restore_drill.py`:

```
[drill] confirmed RDQA-S001: n=624 required=624
[drill] indicator rows=56 warnings=0
[drill] snapshot saved + backed up
[drill] working store deleted (simulated loss)
[drill] restored from backup
[drill] integrity OK, frames/indicators/draft restored
[drill] restored workbook sig=f8f2862aaf12ee8d — IDENTICAL
[drill] tamper detection verified
[drill] DRILL PASSED
```

Backup scope, procedures, retention, and limitations documented in
`RDQA_ADMINISTRATOR_GUIDE.md`.

## 10. Phase 3H — UAT

`PHASE_3_UAT_TEST_PLAN.md` delivered: 8 scenarios, personas, preconditions,
expected results, evidence log, sign-off block. **User execution pending —
explicitly not claimed.**

## 11. Phase 3I — Usability review

Reviewed against the M&E-officer checklist: dataset/population/eligible/
exclusion/sizing/allocation/record-level/mode/confirmed/quarter/
indicators/rate/version visibility — all surfaces already present from
Phase 1+2; Phase 3 added draft-restore messaging and integrity warnings.
No decorative changes made.

## 12. Documentation delivered

- `PHASE_3_PROGRAMME_VALIDATION_AUDIT.md`
- `PHASE_3_PROGRAMME_DECISION_REGISTER.md`
- `PHASE_3_UAT_TEST_PLAN.md`
- `RDQA_USER_GUIDE.md`
- `RDQA_ADMINISTRATOR_GUIDE.md`
- `RDQA_RELEASE_CHECKLIST.md`
- `PHASE_3_IMPLEMENTATION_HANDOFF.md`
- `PHASE_3_FINAL_VERIFICATION.md` (this file)

## 13. Release readiness assessment

| Gate | Status |
|---|---|
| Requirements mapped to implementation | ✅ |
| 7 indicators validated | ✅ (KAT + Phase 1 reconciliation) |
| Sampling independently validated | ✅ |
| Educator allocations reconcile | ✅ |
| Quarterly calcs + GRAND TOTAL reconcile | ✅ |
| Template discrepancies documented | ✅ |
| Unapproved decisions blocked | ✅ |
| Draft recovery implemented+tested | ✅ |
| Confirmed sample integrity | ✅ |
| Backup/restore demonstrated | ✅ drill PASSED |
| Security limits assessed | ✅ documented; authZ = open gate |
| Deployment model documented | ✅ pending owner declaration |
| **UAT by programme users** | ⛔ **PENDING** |
| User/admin docs complete | ✅ |
| Regression + baseline failures classified | ✅ |
| Changes committed/documented | ✅ |

## 14. Acceptance criteria scorecard

17 criteria: 14 met, 1 partially met (access-control — assessed, gate
documented, implementation awaits deployment decision), 2 pending
(UAT execution; deployment-model declaration). **Phase 3 release
consideration: PENDING UAT** per criterion 14.

## 15. Defects found in Phase 3

None in shipped code. Test-authoring defects fixed during development
(test fixture signature, grand-total row key, dtype coverage) — no
production-code changes were needed beyond the draft-recovery feature.

## 16. Remaining risks

- UAT may surface usability defects not visible to developers.
- Region vocabulary (D-04/D-07) and demographic aliases (D-08) need
  real-register profiling during UAT.
- Snapshot retention policy undecided (ops).
- Audit log remains detect-not-prevent (accepted residual, D-12).
