# DataFlow RDQA — Release Checklist

Release is **not approved** until every gate below is satisfied or
explicitly waived in writing by the programme owner.

## A. Technical readiness

- [ ] `pip install -r requirements.txt` + `requirements-dev.txt` (Hypothesis) clean on target host
- [ ] `streamlit run app.py` starts; RDQA Sampling page reachable after PROCESSED stage
- [ ] `runtime/`, `runtime/temporary/`, `runtime/rdqa/`, `runtime/audit/` writable by service account
- [ ] Excel export produces all 4 sheets on a real dataset
- [ ] Restart recovery verified on target host (snapshot + draft)
- [ ] Graceful shutdown/startup behaviour observed

## B. Programme validation

- [ ] All 7 approved indicators mapped to template rows (traceability matrix in 3A audit)
- [ ] Indicator reconciliation evidence attached (Phase 1 + Phase 3C KAT tests)
- [ ] Sampling rules independently validated (unit + real-register evidence)
- [ ] Template discrepancies documented and dispositioned (D-04/D-05/D-06)
- [ ] Unapproved decisions remain blocked (AGYW, TCS/HRG/Commodities, excluded indicators)
- [ ] `periods.yaml` is the single quarter source — confirmed

## C. Security & data protection

- [ ] Deployment model declared (single-operator workstation vs shared/network)
- [ ] If shared/networked: authentication + authorization **implemented** — otherwise **RELEASE BLOCKED**
- [ ] If single-operator: physical/OS/network restrictions documented + custodian named
- [ ] `runtime/` excluded from version control and covered by access-controlled backup
- [ ] No client identifiers in audit log (verified by inspection)
- [ ] Export files handled per data-handling policy
- [ ] No secrets in code/config; no sensitive test data committed

## D. Backup & recovery

- [ ] Backup scope defined (`runtime/rdqa/`, `runtime/audit/`)
- [ ] Restore drill executed and evidence filed (Phase 3F drill PASSED)
- [ ] Restore procedure documented in Administrator Guide
- [ ] Retention policy for snapshots decided

## E. UAT

- [ ] `PHASE_3_UAT_TEST_PLAN.md` executed by **actual programme users**
- [ ] All 8 scenarios recorded with evidence; defects triaged & retested
- [ ] OR release explicitly classified **PENDING UAT**

## F. Documentation

- [ ] `RDQA_USER_GUIDE.md` reviewed by an M&E officer for comprehensibility
- [ ] `RDQA_ADMINISTRATOR_GUIDE.md` reviewed by the operator
- [ ] Decision register current; open decisions have owners + dates
- [ ] Audit log location and handling communicated to custodian

## G. Regression

- [ ] Full `tests/unit` suite executed; results recorded
- [ ] Baseline failures (2 ingestion, 5 powerbi_kvp, 1 phase1_compliance) unchanged or explained
- [ ] `test_properties.py` (Hypothesis) passing
- [ ] All RDQA tests passing (sampling, indicators, export, UI, persistence, security, KAT)
- [ ] `ruff check` clean on changed files

## H. Sign-off

| Role | Name | Decision | Date |
|---|---|---|---|
| M&E / RDQA programme lead | | ☐ Approve ☐ Conditional ☐ Reject | |
| IT/Security | | ☐ Approve ☐ Conditional ☐ Reject | |
| Release manager | | ☐ Approve ☐ Conditional ☐ Reject | |

**Release classification options:**
- **Approved for operational use** — all gates satisfied.
- **Approved pending UAT** — technical gates pass; programme-user UAT scheduled.
- **Blocked** — any critical gate failed (e.g., shared deployment without authZ).
