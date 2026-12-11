# Phase 7 — Stakeholder Communication Pack

**DRAFTS ONLY — none sent.** Sending requires an authorized channel and
confirmed delivery; statuses stay `REQUEST_PREPARED` until then.
Each is concise, states real status, makes specific asks, invents no
approvals.

---

## Comm 1 — To: M&E leadership

**Subject:** RDQA controlled pilot — need five role appointments + one dataset

The RDQA module in DataFlow is technically verified (sampling, 7
indicators, quarterly calculations, Excel export, recovery — all tested,
zero calculation mismatches on a real register).

**It is not yet programme-accepted.** Before a controlled pilot we need:

1. A **data custodian** to authorize one FSW or MSM dataset
   (de-identified preferred).
2. At least one **M&E officer** to execute ~8 test scenarios (~2 hrs).
3. A **programme decision-maker** for five methodology questions
   (one-page brief attached separately).
4. A **technical custodian** to confirm the deployment is a single
   localhost workstation.
5. A **programme approver** to receive the final acceptance decision.

Wave 1 = FSW + MSM; PWID follows a two-stage track pending one region
clarification. AGYW and TCS/HRG/Commodities remain out of scope.

Please advise who can fill these roles and whether the pilot can be
scheduled. Happy to walk any stakeholder through the engagement pack.

---

## Comm 2 — To: Programme decision-maker (methodology authority)

**Subject:** RDQA methodology — five questions needing written answers

RDQA's calculations follow the approved template, but five points need
your written interpretation before programme sign-off:

1. **D-04 (most important):** The template says PWID sampling applies to
   "Nairobi and COR." Our register's region field contains LER, NRR, WKR,
   COR, NER — no "Nairobi." **Does "Nairobi" mean LER?** (This changes
   which PWID records get sampled vs fully verified.)
2. **D-01:** What master-sample size should AGYW use? (Currently
   blocked.)
3. **D-03:** The template notes PrEP should sample "the 3rd and 5th
   Month" — does that restrict quarterly verification?
4. **D-05:** The template has two HTS rows ("# Sample of" and "# Total");
   we export one consolidated row — is that acceptable?
5. **D-06:** What does "verify ≥15 from MOH362" require?

Written answers (even brief emails) let us close these and unblock the
pilot. No answer = the related outputs stay marked provisional.

---

## Comm 3 — To: Data custodian

**Subject:** Dataset authorization request — RDQA pilot (FSW or MSM)

Please authorize one pilot dataset for controlled RDQA validation:

- **Population:** FSW or MSM (one is enough to start)
- **Contents:** the standard register layout (population type, Peer
  Educator, region, UIC, monthly indicator columns)
- **Preferred:** de-identified extract (names/contacts can likely be
  dropped — RDQA needs record-level rows, not identities)
- **Use:** controlled pilot UAT only; stored in the declared controlled
  location; exports go only to named recipients; retention per your rule

The authorization register is ready — just confirm purpose, users,
storage, export restrictions and retention, and sign.

---

## Comm 4 — To: Technical custodian / IT

**Subject:** RDQA pilot environment — declaration needed

RDQA has no per-user login. For the pilot it must run as:

- `streamlit run app.py` on **one workstation, localhost only**
  (no network sharing, no `0.0.0.0`, no reverse proxy)
- A **dedicated OS account** (non-admin) for the operator
- `runtime/` folder restricted to operator + backup custodian
- Backups of `runtime/rdqa/` + audit logs per the admin guide
- Exports treated as confidential (they contain client-level sampled rows)

Please confirm this model is feasible and name who holds backup +
incident-escalation responsibility.

---

## Comm 5 — To: Programme approver

**Subject:** RDQA pilot — acceptance authority confirmation

When pilot evidence is complete (UAT results, reconciliation, defect
disposition), the programme needs an authorized approver to record the
acceptance decision for the defined scope (Wave 1 populations).

Please confirm: who holds this authority, what evidence they require,
and whether the acceptance criteria in the engagement pack are suitable.

---

## Send-status log

| Comm | Prepared | Sent | Channel | Confirmation |
|---|---|---|---|---|
| 1–5 | ✅ this phase | **NOT SENT** | — | — |
