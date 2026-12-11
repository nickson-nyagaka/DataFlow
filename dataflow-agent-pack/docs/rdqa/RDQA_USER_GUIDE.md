# DataFlow RDQA — User Guide

For M&E officers and RDQA reviewers. Assumes the DataFlow pipeline has
already processed a register to the **Processed / Data Quality** stage.

## 1. Opening RDQA

1. Launch the app (`streamlit run app.py`).
2. In the left navigation, open **RDQA Sampling** (Workflow group). It
   unlocks after Processing/Data Quality completes.

## 2. Uploading / selecting a dataset

RDQA works on the **currently processed dataset** — upload and run the
pipeline first if needed. The page shows: source file name, analyzed record
count, population, and processing stage. If the wrong dataset is loaded,
re-run the pipeline with the correct file.

## 3. Selecting a population

Pick the RDQA population from the dropdown (FSW, MSM, PWID, TG, FFX,
Truckers — derived from the dataset). **AGYW is intentionally blocked**
pending a programme decision; TCS/HRG/Commodities are out of scope.

The page then shows the **eligible population**: how many records qualify,
and why others were excluded (missing UIC, unresolved duplicate UIC,
not-in-population, user filters).

## 4. Reviewing the sizing preview

The sizing table shows, per sampling domain (PWID splits by region):

- Eligible records in the domain
- Required sample size `n = min(N, max(⌈10%N⌉, 384))` — or census where N < 384
- The rule text applied

PWID note: LER and COR regions are sized **independently**; all other
regions are verified by **census** (100%).

## 5. Generating the sample

1. Set the **random seed** (record it — same seed reproduces the sample).
2. Click **Generate sample**.
3. The engine stratifies by **Peer Educator**, allocates the required n
   proportionally (never exceeding an educator's eligible count), and picks
   randomly within each educator.

## 6. Inspecting sampled records

The sampled-records table shows the actual selected rows with a stable
`Record ID` (`RDQ-…` hash — not the client UIC). Review before confirming.

## 7. Switching to manual sampling

Click **Reject / manual selection**. The full eligible frame becomes
available — pagination never limits the frame, only the view.

## 8. Filtering and selecting records (manual mode)

- **Demographic filters**: dropdowns for categorical fields (≤60 distinct
  values), text-contains for high-cardinality fields. Only fields present in
  your dataset are shown.
- **Search**: substring match across demographic columns.
- **Pagination**: page through results; selections persist across pages,
  filters, and searches.
- Check the **Select** box per record; the header shows the running total.
- Per-educator selected counts are shown in an expander.
- If your total deviates from the required n, a warning explains the
  deviation — it is recorded, not blocked.

Selections are saved automatically as an **unconfirmed draft** — they
survive restarts but are never treated as a confirmed sample.

## 9. Confirming the sample

Click **Confirm and lock**. This creates an immutable version
(`RDQA-S001`, `RDQA-S002`, …). Re-confirming or superseding always creates a
**new** version — earlier versions are never modified. The sample's
integrity hash is recorded at this point.

## 10. Calculating quarterly indicators

With a locked sample, choose indicators and quarters (Q1 = Jul–Sep,
Q2 = Oct–Dec per the reporting configuration), then **Calculate**.

- Indicators: HTS, HE (peer education), STI, CD (condoms), TB, NSP
  (PWID only), PrEP.
- Each indicator×quarter×educator row shows **Reported** (flagged clients
  in the full eligible population), **Verified** (flagged clients inside
  the verification scope = your sample, plus census regions for PWID), and
  **Verification Rate** = Verified ÷ Reported.
- PWID records outside LER/COR are verified by census and count as verified
  even though they were not sampled.

## 11. Interpreting Peer Educator summaries

Each educator gets a row per indicator×quarter. Low rates usually mean the
educator's sampled clients had fewer verified encounters — check the
sample composition before drawing conclusions.

## 12. Interpreting GRAND TOTAL

The `(all)`/GRAND TOTAL row recomputes Verified and Reported from the
aggregate counts — the percentage is **not** an average of educator rates.
Compare it against the template's population-level rows.

## 13. Downloading Excel results

**Generate RDQA Excel export** produces a 4-sheet workbook:

1. **Sampled Records** — the exact confirmed sample rows.
2. **Sampling Summary** — sizing, allocation, exclusions, hashes.
3. **Quarterly Indicator Results** — all educator rows + GRAND TOTAL.
4. **Audit Metadata** — version, seed, hashes, calculation version,
   timestamps, period configuration.

The export always reflects the **confirmed** version used for calculation;
if results belong to a different version you are warned before download.

## 14. Recovering interrupted workflows

- **Rerun/navigation/refresh**: nothing is lost (session state persists).
- **App restart**: re-upload and re-process the **same file** — the page
  offers to restore the confirmed sample(s) for that dataset, after
  integrity verification. An **unconfirmed manual draft** is restored into
  manual mode for its population, with invalid IDs dropped and a clear
  "draft, not confirmed" notice.
- If recovery says a snapshot is corrupt or integrity fails, regenerate —
  do not work around it.

## 15. Understanding warnings and errors

| Message | Meaning |
|---|---|
| "frame hash mismatch" | Rebuilt eligible frame differs from snapshot — verify the dataset before relying on the recovered sample |
| "integrity verification failed" | Stored sample was altered — refused; regenerate |
| "calc_version_mismatch" | On-screen results belong to another sample version — excluded from export |
| "AGYW sampling is not activated" | Programme decision pending — by design |
| "duplicate UIC" exclusions | Unresolved duplicate client IDs excluded pending authorized resolution |
| "snapshot could not be persisted" | Check `runtime/` writability; workflow continues but restart recovery unavailable |
