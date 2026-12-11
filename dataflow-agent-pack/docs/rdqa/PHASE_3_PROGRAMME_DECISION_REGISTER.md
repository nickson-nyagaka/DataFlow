# DataFlow RDQA — Phase 3B Programme Decision Register

Inherited unresolved decisions from Phases 0–2, with Phase 3 status and
required actions. **No approval is claimed without evidence.** Where a
decision needs programme authority, a concise brief is included for the
responsible M&E/programme owner.

| ID | Decision | Current status | Business impact | Technical impact | Owner (role) | Evidence required | Phase 3 action |
|---|---|---|---|---|---|---|---|
| D-01 | AGYW master-sample sizing | **Blocked** — `compute_sample_size` returns `rule_kind="blocked"`; UI shows "not activated" | AGYW RDQA cannot run until sized | None — correctly gated | M&E Programme Manager | Written approval of master-sample rule | Remains blocked; brief below |
| D-02 | PWID LER/COR pooling | Not approved — regions sampled independently | Pooling would change per-region n | None — independent sizing implemented | M&E/RDQA lead | Written confirmation | Preserve separate; brief below |
| D-03 | PrEP "3rd and 5th month" restriction | Pending — template notes month restriction; implementation verifies all months in quarter | Over/under-verification of PrEP vs template intent | Would require period-subset flag columns or month filter in adapter | M&E Programme Manager | Confirmation whether month restriction applies to quarterly RDQA or only to a different reporting flow | Preserve current logic; brief below |
| D-04 | Template "(Nairobi and COR)" vs canonical LER/COR regions | **New in Phase 3** — template text says "Nairobi and COR"; implementation uses Region field → LER/COR groups | If "Nairobi" ≠ LER, wrong PWID regions get census vs sample | Region mapping table in `sizing.py` | M&E/RDQA lead + data steward | Region-code mapping sheet from programme | Flagged in audit; verify against real register region values |
| D-05 | HTS dual-row export ("# Sample of" + "# Total") | Open — implementation emits one HTS row per educator/period | Template reviewers may expect two rows | Additive export change only | M&E/RDQA lead | Template conformance review | Documented; brief below |
| D-06 | "verify at least 15 from MOH362" sub-check | Open — not separately enforced | Possible under-verification of facility-sourced HTS | Needs encounter-source field in register | Data steward | Register column inventory | Documented limitation |
| D-07 | Region normalization vocabulary | Pending — `normalize_region` handles LER/COR/other; real-register values not fully profiled | Miscoded regions change census/sample split | Mapping table update only | Data steward | Profile of `region` column on production registers | Profile during UAT dataset prep |
| D-08 | Canonical demographic field aliases | Requires validation — `fields.py` resolves by name variants; first-18-col boundary derived from schema | Wrong alias → wrong filters/educator strata | Alias table update only | Data steward | Column inventory per register type (KP/VP/AGYW) | Covered by Phase 3D field profiling |
| D-09 | Missing Peer Educator policy | Requires validation — blank educator → `"(missing peer educator)"` stratum | Stratum may absorb large share of sample | None — explicit stratum, visible in export | M&E/RDQA lead | Count of missing-educator rows on real registers | Documented; surfaced in export |
| D-10 | Manual draft recovery | **Resolved in Phase 3** — implemented + tested (see handoff) | Was: work lost on restart | Snapshot draft state added | — | Tests in `test_rdqa_persistence.py` / new draft tests | Implemented |
| D-11 | Per-user authorization | Open — no identity model exists | Shared deployment exposes client-level records | Requires auth layer (out of RDQA scope) | IT Security + Programme Director | Deployment model decision (3E) | Release gate documented |
| D-12 | Audit tamper protection | Accepted residual — detect-not-prevent; single-process append | Malicious local edit undetectable cryptographically | Would need external anchoring/WORM store | IT Security | Risk acceptance memo | Documented limitation |
| D-13 | Audit concurrency | Validated for deployment — single Streamlit process; threading lock + single-write records | Multi-process deployment would need file locking | None for current model | Infrastructure | Deployment topology confirmation | Documented assumption |
| D-14 | Backup/restore of `runtime/rdqa/` | **Executed in Phase 3F** — see verification doc | Was: unverified | None | Infrastructure | Restore exercise evidence | Executed; documented |

## Decision briefs (for programme authority)

### D-01 — AGYW master sample
> RDQA sampling for AGYW is blocked. To activate, the programme must approve a
> master-sample size rule (e.g., same 10%/min-384 as KP populations, or a
> different figure), confirm the stratifying field, and approve the indicator
> subset (AGYW template rows include MHMC, STI/TB at 50% verification, etc.).
> Until then the UI correctly refuses AGYW sampling.

### D-02 — PWID LER/COR pooling
> The template samples PWID at 10%/min-384 "for (Nairobi and COR)" and 100%
> elsewhere. Implementation treats LER and COR as **independent** domains
> (each gets its own 10%/384 floor). If the programme intends a **pooled**
> Nairobi+COR frame, sample sizes change. Please confirm independent vs pooled.

### D-03 — PrEP month restriction
> Template notes "(Sample the 3rd and 5th Month)" beside the PrEP indicator.
> Current implementation verifies PrEP across all months in the quarter using
> the existing `prep_q*` flags. Confirm whether the month restriction applies
> to this quarterly RDQA flow or to a separate monthly process.

### D-04 — "Nairobi and COR" region mapping
> Template text references "Nairobi and COR". Implementation maps the
> canonical Region field to LER/COR groups. Please confirm that "Nairobi"
> corresponds to the LER region group (or provide the official region-code
> list) so census-vs-sample assignment is correct.

### D-05 — HTS dual rows
> The template lists "# Sample of … HTS" (10%/384) and "# Total … HTS"
> (100% verification) as separate rows. Implementation currently reports a
> single HTS verification row per educator/period. Confirm whether the
> export must reproduce both template rows or whether the consolidated row
> (with scope metadata) is acceptable.

---

## Phase 4 update — evidence gathered (no approvals yet)

Phase 4A profiled the real register (`KVP_Register.csv`, 186,480 rows):
the `region` field contains exactly **LER (62,827), NRR (40,307), WKR
(37,951), COR (37,412), NER (7,983)** — there is **no literal "Nairobi"
value**. This sharpens D-04: the question is whether "Nairobi" in the
template maps to the **LER** code (most plausible — LER is the largest
region and plausibly the Nairobi metro group), or whether the template's
wording is stale and should read "LER and COR". Until answered, PWID
pilot outputs must be reviewed with the census/sample split shown
explicitly. **No rule changed.**

Status of all D-01…D-14: **still pending programme answers** — Phase 4
prepared briefs (§decision briefs above) and the stakeholder package;
no approver has responded yet. Decisions remain blocked, not assumed.
