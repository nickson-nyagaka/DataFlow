# KP Consolidation Notebook Analysis (`reference/OPTMIZED_MERGING.ipynb`)

## 1. Purpose & Scope
This document records the cell-by-cell engineering analysis of `reference/OPTMIZED_MERGING.ipynb` (32 cells), which defines the authoritative Multi-Typology Key Populations (KP) consolidation and Defined Package calculation methodology across **FSW, MSM, PWID, TG, and VP** datasets.

---

## 2. Cell-by-Cell Workflow & Upstream Dependencies

| Cells | Phase | Exact Mechanism in `OPTMIZED_MERGING.ipynb` |
|---|---|---|
| **Cell 3** | Workbook Ingestion | Reads `Register` (or `MSM` sheet for MSM) and `KPLHIV` from all 5 typology workbooks using `skiprows=2, engine='calamine'`. |
| **Cell 5** | Header Normalization | Applies `pyjanitor.clean_names()` to all 10 DataFrames (`FSW`, `MSM`, `TG`, `PWID`, `VP` Registers and KPLHIV sheets). |
| **Cell 7 & 9** | Structural Alignment & Merge | Verifies every Register has **337 columns** and every KPLHIV sheet has **72 columns**. Aligns columns positionally (`FSW.columns = MSM.columns = TG.columns = VP.columns = PWID.columns`, and likewise across KPLHIV sheets) and concatenates via `pd.concat(..., axis=0, ignore_index=True)`. |
| **Cell 11 & 12** | Demographic Uppercasing & KPLHIV Rename | Uppercases Register demographic keys (`region`, `sr_name`, `county`, `sub_county`, `peer_educator_code`). Renames KPLHIV `program_uic` → `kp_vp_unique_identifier_code_` and `ccc_no_provided_by_art_centre_` → `ccc_number_nupi_n_a_10_digit_number_`. |
| **Cell 14 & 22** | SR & County Standardization | Applies deterministic `sr_name_map` (22 partner mappings e.g. `HAPA KENYA KWALE` → `HAPA KENYA`, `SAPTA *` → `SAPTA`, `NSA` → `NORTHSTAR ALLIANCE`, `MILDMAY KENYA` → `MIK`, `REACHOUT CENTRE TRUST-*` → `RCT`, `TWC *` → `TWC`) and `county_map` (`TANARIVER` → `TANA RIVER`, `TRANSNZOIA` → `TRANS NZOIA`, `TAITA-TAVETA` → `TAITA TAVETA`). |
| **Cell 16** | Age Grouping | Classifies `age` into `15-19`, `20-24`, `25+`, and `Below 15` (anything `<15` or `NaN`). |
| **Cell 17 & 18** | Typology Normalization | Preserves granular sub-typologies present inside source workbooks (`FSW`, `MSM`, `PWID`, `TG`, `VP`, `FFX`, `TRU`), normalizing `"Fisherfolk"` → `"FFX"`. |
| **Cell 19** | Core Indicator & Defined Package Engine | Evaluates all quarterly (`Q1 = cols[:3]`, `Q2 = cols[3:6]`) and semester (`SEM`) binary flags row-wise. |
| **Cell 22** | KPLHIV Viral Suppression | Parses `levels_copies_ml_` (`[<>]?ldl` → `'LDL'`, else numeric integer or `'UNKNOWN'`). Marks suppressed if `'LDL'` or `int < 1000`. Aggregates `Total_KPLHIV` (`nunique` of UIC) and `Suppressed` (`sum`) by `['region', 'sr_name', 'county', 'key_vulnerable_population_type']`. |
| **Cell 23 & 26** | 4-Key Summary Assembly | Aggregates Register indicators and `age_group_counts` across `['region', 'sr_name', 'county', 'key_vulnerable_population_type']`, merges `summary_KPLHIV` left, fills missing counts with `0`, and orders columns with `Total_KPLHIV` & `Suppressed` immediately after `HTS_Positive_Q2`. |
| **Cell 29** | Age × Sex Disaggregation | Standardizes `sex_m_f_` (`MALE` → `M`, `FEMALE` → `F`, `fillna('F')`) and forms `age_sex_group`. |

---

## 3. Complete Cell 19 Indicator & Defined Package Dependency Chain

1. **Column Selection (`get_cols` / `month_cols`)**:
   - Matches columns using `re.fullmatch(pattern, col)` and sorts by trailing integer suffix (`-1` when absent so Month 1 precedes `_1`..`_5`).
   - Strictly asserts `len(cols) == 6` (except `sti_treated` where `strict=False`) before slicing `[:3]` (Q1) and `[3:6]` (Q2).
2. **Row-Wise Helpers (`any_in`, `any_gt0`, `row_sum`)**:
   - Evaluates membership / positive numeric values **strictly row-wise** (`axis=1`) on the merged Register DataFrame.
3. **Upstream Binary Indicators**:
   - **PrEP**: `prep_q1`, `prep_q2` = `any_in(..., ['Initiated', 'Restart', 'Refill', 'Switched'])`; `prep_sem = (prep_q1 + prep_q2) >= 1`.
   - **HTS**: `hts_q1`, `hts_q2` = `any_in(..., ['Negative', 'Positive'])`; `hts_negative_*` = `['Negative']`; `hts_positive_*` = `['Positive']`.
     - **Important Notebook Behavior**: `hts_sem`, `hts_negative_sem`, and `hts_positive_sem` evaluate `((q1 > 0) & (q2 > 0)) | ((q1 == 0) & (q2 > 0))` (algebraically `q2 > 0`), whereas `hts_sem_any` evaluates `(hts_q1 > 0) | (hts_q2 > 0)`. Both columns are preserved faithfully in the consolidated summary.
   - **ART Outcome**: `activeart` (Q1) & `activeart_q2` (Q2) = `['Active']`.
   - **STI**: `sti_screened_*`, `sti_diagnosed_*`, `sti_treated_*` = `['Yes']`, `*_sem = (q1 + q2) >= 1`.
   - **Peer Education & RRC**: `peereducation_*`, `rrc_*` = `['Yes']`; `he_rrc_q1/q2 = (peereducation == 1) | (rrc == 1)`; `he_rrc_sem = (q1 + q2) >= 1`.
   - **TB Screening**: `tb_screened_*` = `['Yes']`, `tb_screened_sem = (q1 + q2) >= 1`.
   - **Condoms (All Typologies)**: `condoms_q1/q2 = any_gt0(...)`, `total_condoms_q1/q2 = row_sum(...)`, `total_condoms_sem = total_condoms_q1 + total_condoms_q2`.
   - **NSP (PWID-Only Gating)**:
     - `is_pwid = typology.eq('PWID')`.
     - `nsp_q1 = is_pwid & any_gt0(..., nsp_q1_cols)` (every non-PWID row forced to `0`).
     - `nsp_q2 = is_pwid & any_gt0(..., nsp_q2_cols)` (every non-PWID row forced to `0`).
     - `total_nsp_q1/q2` forced to `0` for non-PWID; `total_nsp_sem = total_nsp_q1 + total_nsp_q2`.
     - `nsp_met_q1 = (~is_pwid) | (nsp_q1 == 1)`; `nsp_met_q2 = (~is_pwid) | (nsp_q2 == 1)`.
   - **PLHIV & Linkage**:
     - `onart_q1/q2` = `['Yes']`; `positive_art = (testedpositive_q1 == 1) & (onart_q1 == 1)`.
     - `plhiv = any_in(hiv_q1_cols, ['Known positive'])` and `plhiv_q2 = any_in(hiv_q2_cols, ['Known positive'])` (exact case-sensitive `'Known positive'`).
4. **PLHIV Service & Defined Package**:
   - `plhivservice_q1 = (plhiv == 1) & (sti_screened_q1 == 1) & (condoms_q1 == 1) & (nsp_met_q1 == 1) & (he_rrc_q1 == 1) & (tb_screened_q1 == 1)`
   - `plhivservice_q2 = (plhiv_q2 == 1) & (sti_screened_q2 == 1) & (condoms_q2 == 1) & (nsp_met_q2 == 1) & (he_rrc_q2 == 1) & (tb_screened_q2 == 1)`
   - `definedpackage_q1 = ((hts_q1 == 1) & (nsp_met_q1 == 1) & (sti_screened_q1 == 1) & (tb_screened_q1 == 1) & (condoms_q1 == 1) & (he_rrc_q1 == 1)) | (plhivservice_q1 == 1)`
   - `definedpackage_q2 = ((hts_q2 == 1) & (nsp_met_q2 == 1) & (sti_screened_q2 == 1) & (tb_screened_q2 == 1) & (condoms_q2 == 1) & (he_rrc_q2 == 1)) | (plhivservice_q2 == 1)`
   - `definedpackage_sem = (definedpackage_q1 + definedpackage_q2) >= 1`

---

## 4. Differences Between Individual Mode and Consolidated Notebook Mode

| Dimension | Individual KP Mode (Protected) | Consolidated Mode (`OPTMIZED_MERGING.ipynb`) |
|---|---|---|
| **Input Scope** | Single typology workbook (`FSW`, `MSM`, `PWID`, `TG`, or `VP`) | Five workbooks (`FSW`, `MSM`, `PWID`, `TG`, `VP`) combined with 337/72 positional alignment |
| **PLHIV String Match** | Case-insensitive `'known positive'` matching in `analytics/hts.py` | Exact case-sensitive `'Known positive'` (`Cell 19` `any_in`) |
| **PWID NSP Rule** | Configurable via `config/populations/pwid.yaml` + `compat.legacy_comment_out_pwid_nsp` | Always enforced for `PWID` (`nsp_met_* = (~is_pwid) \| (nsp_* == 1)`); non-PWID NSP forced to `0` |
| **Viral Suppression** | `< 200 copies/ml` or `'LDL'` (`analytics/viral_load.py`) | `< 1000 copies/ml` or `'LDL'` (`Cell 22` `is_suppressed`) |
| **Summary Grain** | 3 keys: `county`, `sr_name`, `region` | 4 keys: `region`, `sr_name`, `county`, `key_vulnerable_population_type` |
| **HTS_SEM Column** | `HTS_SEM_ANY` / deduplicated semester testing | Keeps both `HTS_SEM` (`q2 > 0`) and `HTS_SEM_ANY` (`q1 \| q2`) |

> Because of these documented analytical differences (verified on real `PWID Register_September 2026.xlsb`: Individual = `18,259` vs Consolidated Notebook = `17,770`; and `TG Register.xlsb`: Individual Q1 = `2,775` vs Consolidated Notebook Q1 = `2,697`), **both calculation paths are kept strictly separated** so neither mode compromises the other.

