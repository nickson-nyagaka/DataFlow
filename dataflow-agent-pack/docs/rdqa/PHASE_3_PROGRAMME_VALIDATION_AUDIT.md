# DataFlow RDQA — Phase 3A Programme Validation Audit

**Baseline:** `b137ad5` (Phase 2 documentation commit), working tree clean.
**Verified commit chain:** `4df3f84` → `2136821` → `8695048` → `68f2a07` →
`363df23` → `6f41d63` → `b137ad5` — all present, linearly on `main`.
**Authoritative sources inspected directly:**
`reference/RDQA Template.xlsx` (3 sheets), `config/reporting/periods.yaml`,
`rdqa/` package, `ui/rdqa_sampling.py`, `analytics/` flag producers,
`core/periods.py` period resolution.

---

## 1. What the template actually requires

### 1.1 Workbook structure (verified by direct inspection)

| Sheet | Contents |
|---|---|
| `Data Sources` | Indicator catalogue: 102 numbered rows across FSW, MSM, PWID, TG, TCS, AGYW, FF, TRUCKERS, HRG, Commodities. Columns: `#`, indicator description, "Numbers Verified" source tool, "Numbers reported" source, sampling instruction (e.g. "10% or a minimum of 384", "100% verification", "Sample the 3rd and 5th Month" for PrEP). |
| `Data Verfication` *(sic — template typo preserved)* | Per-population sections listing the same indicators. Two quarter blocks: **D–F = "JULY - SEPT 2026"** (Numbers Verified / Numbers reported / Percentage) and **H–J** (second period block — title cell empty in this instance, structurally the Oct–Dec block). `G`/`K` = Remarks/Action. Header fields: Region, Implementing Partner, RDQA Period, County. |
| `Action Plan` | Weakness/gap → recommendation → responsible → timeline table (populated example rows present). |

### 1.2 Verification semantics (confirmed from template)

- **Numbers reported** = the programme-reported figure (denominator).
- **Numbers Verified** = figure confirmed against source records within the
  verification scope.
- **Percentage** = Verified ÷ Reported.
- Two period blocks per sheet = the two reporting quarters (Q1 Jul–Sep,
  Q2 Oct–Dec) — consistent with `periods.yaml` (`q1_months: jul-aug-sep`,
  `q2_months: oct-nov-dec`, `status: confirmed`, reporting_cycle Jul–Dec 2026).

### 1.3 Sampling instructions in template vs implementation

| Template instruction | Implementation | Status |
|---|---|---|
| "10% or a minimum of 384" (FSW/MSM/TG/FF/TRUCKERS all indicators incl. HTS-positive rows marked 100%) | `n = min(N, max(ceil(0.10N), 384))`, census below 384 | Implemented, tested |
| PWID: "10% or min 384 for (Nairobi and COR) but 100% verification" [for other regions] | LER/COR → pct rule independently; other regions → census | Implemented, tested |
| PrEP: "Sample the 3rd and 5th Month" | **Not implemented** — all quarters use the same flag columns; flagged as pending programme decision (D-03) | Blocked pending decision |
| "(verify atleast 15 from MOH362)" on HTS sample rows | Not separately implemented — the register already merges encounter sources; minimum-15 sub-check not enforced | Documented gap |
| Educator indicators (allocated/trained/engaged) | Out of approved 7-indicator scope | Documented, not implemented |
| "# Total … HTS" rows marked 100% verification vs "# Sample of … HTS" rows | Implementation produces ONE HTS row per educator/period with scope metadata; the dual-row template distinction is **not** reproduced | Documented discrepancy |

## 2. Traceability matrix — approved scope

| Template ref | Indicator | Populations | Template sampling | Implementation | Calculation source | Verification scope | Tests | Status |
|---|---|---|---|---|---|---|---|---|
| DS rows 1,14,42,72,83 (STI) | STI | FSW,MSM,TG,FF,TRU | 10%/384; PWID LER/COR + census elsewhere | `INDICATOR_REGISTRY["STI"]` → `sti_screened_q{1,2}` | `analytics` STI flag columns via `run_analytics` | sample ∪ PWID-census | `test_rdqa_indicators_export`, Phase 1 reconciliation (0 mismatches) | **Validated** |
| DS rows 2,15,43,73,84 (TB) | TB | same | same | `tb_screened_q{1,2}` | analytics TB flags | same | same | **Validated** |
| DS rows 3,16,44,74,85 (condoms) | CD | same | same | `condoms_q{1,2}` | analytics condom flags | same | same | **Validated** |
| DS rows 4,17,45,75,86 (peer ed) | HE | same | same | `peereducation_q{1,2}` | analytics peer-ed flags | same | same | **Validated** |
| DS rows 5/18/46/76/87 + 6/19/47/77/88 (HTS sample + total) | HTS | same | sample row: 10%/384; total row: 100% | `hts_q{1,2}` single row, scope=sample | analytics HTS flags | sample ∪ PWID-census | same | **Validated** — dual-row distinction documented, not reproduced |
| DS rows 7/20/48/77/88-adjacent (Positive), 8/21/49/78/89 (linked), 10/23/51/59/71 (KPLHIV active) | — | — | 100% | **Not implemented** — outside approved 7 | — | — | — | Out of scope (documented) |
| DS rows 9,22,50,79,90 (PrEP) | PrEP | same | 10%/384 **+ "3rd and 5th month"** | `prep_q{1,2}` | analytics PrEP flags | sample ∪ PWID-census | same | **Validated with caveat** — month restriction pending decision |
| DS rows 27–37 PWID block (NSP row 37) | NSP | PWID only | LER/COR 10%/384, others census | `nsp_q{1,2}`, `populations={"PWID"}` | analytics NSP flags | sample ∪ PWID-census | NSP PWID-only enforced + tested | **Validated** |
| DS rows 36 (PWID MAT), AGYW rows 60–71, TCS 55–59, HRG 94–98, Commodities 99–102 | — | — | various | **Not implemented** — excluded populations/indicators | — | — | — | Out of scope, preserved blocked |

## 3. Programme classification check (Section 3.2)

| Module | Populations | Implementation exposes |
|---|---|---|
| KP | FSW, MSM, PWID, TG | Yes — all four selectable |
| VP | FFX, Truckers | Yes — via `sampling_domains`/population options |
| AGYW | AGYW | **Blocked** — UI shows "not activated" + sizing rule returns `blocked` |
| TCS / HRG / Commodities | — | Not exposed anywhere in RDQA UI |

`_population_options` derives options from the actual dataset + approved list;
no excluded population is reachable.

## 4. Indicator engine provenance (re-verified)

All seven indicators map to flag columns produced by the existing
`analytics.engine.run_analytics` pipeline via `resolve_period_columns`:

| Code | Flag columns | Producer |
|---|---|---|
| HTS | `hts_q1`, `hts_q2` | analytics HTS module |
| HE | `peereducation_q1`, `peereducation_q2` | analytics peer-education module |
| STI | `sti_screened_q1`, `sti_screened_q2` | analytics STI module |
| CD | `condoms_q1`, `condoms_q2` | analytics condoms module |
| TB | `tb_screened_q1`, `tb_screened_q2` | analytics TB module |
| NSP | `nsp_q1`, `nsp_q2` | analytics NSP module (PWID-gated upstream) |
| PrEP | `prep_q1`, `prep_q2` | analytics PrEP module |

Phase 1 final verification independently recomputed every indicator×quarter
for TG and PWID straight from raw flags: **0 mismatches across 26
combinations**. Grain = unique UIC (`nunique`), quarterly attribution via
`periods.yaml` months, educator aggregation + GRAND TOTAL recomputed from
aggregates (rates never averaged).

## 5. Findings

### Already correct
- Sampling rule, PWID region split, census-below-384, educator-stratified
  proportional allocation, seeded reproducibility, stable record IDs,
  duplicate-UIC exclusion — all implemented and tested.
- Verification semantics match template columns (Verified / Reported /
  Percentage = verified ÷ reported).
- Two-quarter structure matches template's two period blocks and
  `periods.yaml`.
- Excluded populations/indicators remain unreachable.

### Technically incomplete / documented discrepancies
1. **HTS dual-row template structure** — template separates "# Sample of"
   (10%/384) from "# Total" (100% verification). Implementation emits one HTS
   row whose scope is sample∪census-regions. *Needs programme decision*: is a
   single consolidated HTS verification row acceptable, or must the export
   reproduce both rows? (Low effort to split if required.)
2. **PrEP "3rd and 5th month" sampling note** — template restricts PrEP
   verification months; implementation verifies all months in the quarter.
   Blocked on programme confirmation (decision D-03).
3. **"verify at least 15 from MOH362"** sub-requirement on HTS sample rows —
   not separately enforced; register-level encounter merge makes this a
   source-data question. Documented.
4. **In-progress manual selections** — Phase 2 left draft recovery
   unimplemented; Phase 3D closes this.
5. **No per-user authorization** — no identity model exists; release-gate
   decision required (Phase 3E/3F docs).

### Needs programme confirmation
- AGYW master-sample sizing (still blocked — correct).
- PrEP month restriction.
- Whether HTS needs dual-row export.
- PWID "Nairobi and COR" wording vs implemented LER/COR region groups —
  template says "(Nairobi and COR)"; implementation uses canonical Region
  field mapping to LER/COR. **Nairobi ≈ LER?** — requires programme
  confirmation that the template's informal "Nairobi" label maps to the
  LER region group (decision D-04).

### Must block release
- UAT by actual programme users (cannot be self-certified).
- Access-control decision if deployment is shared/networked.
- Backup/restore exercise evidence (Phase 3F — to be executed).

## 6. Prioritized implementation plan

1. **3D — Manual draft recovery** (only remaining functional gap with a
   safe in-architecture solution): persist draft manual selections to the
   existing snapshot store, integrity-checked, clearly unconfirmed.
2. **3C — Known-answer indicator validation**: synthetic multi-educator,
   multi-region, multi-quarter fixtures with hand-computed expectations,
   independent of the adapter code path.
3. **3F — Backup/restore exercise**: script the snapshot round-trip +
   re-export reconciliation on the real register.
4. **Docs**: decision register, UAT plan, user/admin guides, release
   checklist, handoff, final verification.
5. **No code changes** to sampling rules, indicator formulas, or approved
   scopes.
