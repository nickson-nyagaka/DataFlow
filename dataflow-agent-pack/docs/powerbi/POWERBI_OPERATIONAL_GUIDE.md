# DataFlow–Power BI Operational Guide

## 1. Publishing Datasets

1. Launch DataFlow via `run_launcher.bat`.
2. **Consolidated KVP:** Select **Key Populations (KP)** → **Consolidated** mode (all 5 typologies: FSW, MSM, PWID, TG, VP) → process with **SEM** period → navigate to **Export Reports** → **4. Publish to Power BI** → confirm replacement if `Latest` exists → click **Publish Consolidated KVP to Power BI**.
3. **AGYW:** Select **Adolescents & Young People (AYP / AGYW)** → process cohort → navigate to **Export Reports** → **Publish to Power BI** → click **Publish AGYW to Power BI**.

Outputs are written to `runtime/exports/PowerBI/Latest/`:
- `KVP_Register.csv`, `KVP_Summary.xlsx`, `KVP_manifest.json`
- `AGYW_Register.csv`, `AGYW_Summary.xlsx`, `AGYW_manifest.json`

## 2. Managing Programme Targets

1. Navigate to **Export Reports → Publish to Power BI → Power BI Dashboard Targets** (or **Configuration**, under KP for `KVP_Targets.xlsx`, or AYP for `AGYW_Targets.xlsx`).
2. Download the approved template (`KVP_Targets_Template.xlsx` / `AGYW_Targets_Template.xlsx`, sourced from `reference/TARGETS KVP.xlsx` and `reference/TARGETS AGYW.xlsx`).
3. Populate targets preserving the exact 7-column schema (`region`, `county`, `sr_name`, `key_vulnerable_population_type_`, `DP_Target`, `HTS_Target`, `PrEP_Target`) on sheet `kvp_tag` (KVP) or `AGYW TAG` (AGYW).
4. Upload and click **Validate & Replace Active Targets**. Valid uploads replace the active file in `runtime/exports/PowerBI/Targets/` immediately and mirror to OneDrive `DataFlow_PowerBI/Targets/` when available; invalid uploads are rejected without altering the active file.

## 3. Power BI Desktop Manual Refresh & Source Path Verification

*(Required manual check when Power BI Desktop is installed on the operator's workstation:)*
1. Open `reference/KPI DASHBOARD.pbix` in **Power BI Desktop**.
2. Go to **Home → Transform data → Data source settings** (or **Transform data → Advanced Editor**) and verify/update the local source paths for:
   - `KVP` → `<DataFlow>\runtime\exports\PowerBI\Latest\KVP_Register.csv`
   - `KVP SUMMARY` → `<DataFlow>\runtime\exports\PowerBI\Latest\KVP_Summary.xlsx` (sheet `CONSOLIDATED_Summary`)
   - `KVP TARGETS` → `<DataFlow>\runtime\exports\PowerBI\Targets\KVP_Targets.xlsx` (sheet `kvp_tag`)
   - `AGYW` → `<DataFlow>\runtime\exports\PowerBI\Latest\AGYW_Register.csv`
   - `AGYW SUMMARY` → `<DataFlow>\runtime\exports\PowerBI\Latest\AGYW_Summary.xlsx` (sheet `Sheet1`)
   - `AGYW TARGETS` → `<DataFlow>\runtime\exports\PowerBI\Targets\AGYW_Targets.xlsx` (sheet `AGYW TAG`)
3. Click **Refresh** on the Home ribbon and verify all visuals on both `KVP` and `AGYW` pages load without errors.
4. **File Lock Note:** Close Power BI Desktop (or wait for refresh completion) before publishing a new version from DataFlow. If a file is locked, DataFlow automatically rolls back `Latest/` and preserves staged files for retry.

## 4. Recovery & Restoration

- Use **Publication History & Recovery** on the Export Reports page to inspect past versions, recheck OneDrive sync, recover a missing/corrupted `Latest/` from valid history, or restore a previous valid version.

## 5. Deployment Environments (DATAFLOW_ENV)

DataFlow detects the runtime environment to separate local management from cloud viewing:

- `DATAFLOW_ENV=local` — full functionality: Power BI Desktop launch, dataset publication, targets upload, OneDrive sync, and configuration panels.
- `DATAFLOW_ENV=cloud` — view-only: the embedded Power BI Service report (**Reporting → Power BI Dashboard**) is available; all PBIX management, publication, targets, history, and filesystem-path controls are hidden.
- **Default (unset):** Windows → `local`; Linux/other → `cloud`. Unrecognised values fall back to the platform default, so a typo never breaks a deployment.

For Streamlit Cloud, set `DATAFLOW_ENV=cloud` in the app's environment variables (optional — the Linux platform default already resolves to `cloud`) and configure the embed URL either as the `[powerbi] embed_url` secret under *App settings → Secrets* or as the `POWERBI_EMBED_URL` environment variable (secrets take precedence). Never commit `.streamlit/secrets.toml`.
