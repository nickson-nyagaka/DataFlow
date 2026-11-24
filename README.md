# DATAFLOW — Automated HIV Cohort Data Management & Reporting System
### Kenya Red Cross Society (KRCS) &bull; Global Fund HIV/TB Project

[![Python 3.11+](https://img.shields.io/badge/python-3.11%20%7C%203.12%20%7C%203.13%20%7C%203.14-blue.svg)](https://www.python.org/downloads/)
[![Environment: 100% Localhost](https://img.shields.io/badge/environment-100%25%20Localhost%20%2F%20Air--Gapped-success.svg)]()
[![Privacy: Kenya DPA 2019](https://img.shields.io/badge/privacy-Kenya%20DPA%202019%20Compliant-green.svg)]()
[![Framework: Streamlit 1.67](https://img.shields.io/badge/framework-Streamlit%201.67-FF4B4B.svg)](https://streamlit.io/)
[![UI: KRCS Design System](https://img.shields.io/badge/branding-Kenya%20Red%20Cross%20Society-E01A22.svg)]()

---

## Overview

**DATAFLOW** is an automated, privacy-preserving, high-throughput data processing and reporting platform built for the **Kenya Red Cross Society (KRCS)** Principal Recipient (PR) Monitoring & Evaluation (M&E) teams. 

Designed specifically for field and national reporting under the Global Fund HIV/TB grant, DATAFLOW ingests raw, messy cohort workbooks, executes automated schema mapping and Data Quality Assurance (DQA) validations, computes 48+ standardized national indicators across dynamic reporting cycles (Quarter 1, Quarter 2, and Semester), and exports pixel-perfect, formula-verified Excel report packages matching national reporting templates.

> **Strict 100% Localhost Execution:** DATAFLOW operates **entirely offline** on your local machine. It connects to **no external cloud servers, databases, or analytics services**. All patient data, national identifiers, and clinical records are processed strictly in-memory on your computer in full compliance with the **Kenya Data Protection Act (2019)**.

---

## Key Capabilities

- **Dual-Module Architecture:** Unified platform gateway supporting both **Key Populations (KP)** (FSW, MSM, PWID, TG, VP) and **Adolescents & Young People (AYP / AGYW)** (Integrated Tracker & AYPLHIV).
- **100% Offline & Air-Gapped:** Binds strictly to loopback (`127.0.0.1:8501`). Telemetry, usage tracking, and outbound network sockets are blocked.
- **Dynamic Period Switching:** Upload complete 6-month registers without splitting files; dynamically filter analytics and export reports by **Quarter 1 (Q1)**, **Quarter 2 (Q2)**, or full **Semester (SEM)**.
- **Strict Deduplication & Cohort Integrity:** Accurately calculates unique client achievements across periods (e.g. clients who received services across multiple quarters are deduplicated at the semester level).
- **Clinical Cascade Derivation:**
  - **Defined Package:** Full evaluation of clinical screening (STI, TB), commodities (condoms, lubricants, needles/syringes), and HTS/PLHIV qualification.
  - **PrEP Continuum:** PrEP Screening $\rightarrow$ Eligibility $\rightarrow$ New Initiations $\rightarrow$ Re-initiations $\rightarrow$ Continuations (1, 3, 6-month).
  - **HTS & ART:** Testing cascades, positivity yields, and ART linkage pathways.
  - **Harm Reduction (PWID):** Syringe/needle distribution (NSP) and client deduplication.
  - **Viral Load:** Viral suppression, Low-Level Viremia (LLV), and suppressed rates.
- **Automated DQA & Exception Reports:** Instant checks for 12 critical and major data quality anomalies (e.g., negative clients on ART, positive clients without ART, PrEP prescribed to positive clients, missing identifiers). Generates downloadable DQA exception registers.
- **Cryptographic Supervisory Overrides:** Allows authorized M&E supervisors to grant HMAC-SHA256 authenticated, time-stamped exemptions for documented field anomalies without modifying raw data.
- **Pixel-Perfect Reporting Packages:** Exports official PR-standard multi-tab Excel workbooks (`.xlsx`) and consolidated ZIP archives with embedded Excel formulas, age $\times$ sex disaggregations, and optional salted client masking (`MASK-XXXX`).
- **Kenya Red Cross Branding:** Built-in KRCS design system with sharp, resolution-independent vector branding that automatically adapts to both Light and Dark modes.

---

## Quickstart for New Users (Cloning the Repository)

### 1. Prerequisites

Before running DATAFLOW, ensure your computer has:
- **Operating System:** Windows 10, Windows 11, or Windows Server (macOS and Linux also supported).
- **Python:** Python **3.11**, **3.12**, **3.13**, or **3.14** (64-bit recommended).
  - *Important during Python installation:* Make sure to check the box **"Add python.exe to PATH"**.
- **Git:** Installed on your computer ([Download Git](https://git-scm.com/)).

---

### 2. Clone the Repository

Open your terminal (PowerShell, Command Prompt, or Git Bash) and run:

```bash
git clone https://github.com/nickson-nyagaka/DataFlow.git
cd DataFlow
```

---

### 3. One-Click Launch (Windows — Recommended)

In the cloned `DataFlow` root directory, simply double-click one of the companion batch launchers:

| Launcher File | What It Launches | Best For |
|---|---|---|
| **`run_launcher.bat`** *(Recommended)* | **DATAFLOW Multi-Module Gateway** | Allows choosing between **Key Populations (KP)** and **Adolescents & Young People (AYP)**. |
| **`run_dataflow.bat`** | **Key Populations (KP) Module** | Boots directly into the Key Populations data pipeline and analytics dashboard. |

#### What Happens Automatically on First Launch:
1. **Verifies Python:** Checks that Python 3.11+ is installed on your system PATH.
2. **Creates Virtual Environment:** Automatically creates an isolated `.venv` inside `dataflow-agent-pack/`.
3. **Installs Dependencies:** Upgrades `pip` and installs all pinned packages from `requirements.txt`.
4. **Port Availability Check:** Confirms port `8501` is free (or provides an interactive prompt to resolve conflicts).
5. **Launches App & Opens Browser:** Starts Streamlit bound strictly to `127.0.0.1:8501` and opens your default browser automatically.

---

### 4. Manual CLI Launch (Windows / macOS / Linux)

If you prefer to set up and launch manually via the terminal:

```bash
# 1. Navigate to the core agent pack folder
cd dataflow-agent-pack

# 2. Create Python virtual environment
python -m venv .venv

# 3. Activate the virtual environment
# On Windows (PowerShell):
.\.venv\Scripts\Activate.ps1
# On Windows (Command Prompt):
.\.venv\Scripts\activate.bat
# On macOS / Linux:
source .venv/bin/activate

# 4. Install production dependencies
pip install --upgrade pip
pip install -r requirements.txt

# 5. Launch the Streamlit Gateway
streamlit run launcher.py --server.address=127.0.0.1 --server.port=8501 --browser.gatherUsageStats=false
```

Once running, access the application in your browser at:
👉 **`http://127.0.0.1:8501`**

---

## Application Workflow

```mermaid
flowchart LR
    A["Raw Register (.xlsx / .xlsb / .csv)"] --> B["1. Upload & Schema Detection"]
    B --> C["2. Ingestion & Demographic Cleaning"]
    C --> D["3. DQA Validation & Rule Engines"]
    D --> E["4. Indicator Analytics & Period Slicing (Q1, Q2, SEM)"]
    E --> F["5. Interactive Cascades (PrEP, HTS, Defined Pkg)"]
    F --> G["6. Pixel-Perfect Excel & ZIP Export Package"]
```

1. **Gateway Module Selection:** Choose between **Key Populations** or **AYP / AGYW**.
2. **Upload Data:** Upload the raw consolidated monthly/quarterly register (`.xlsx`, `.xlsb`, `.xlsm`, or `.csv`). Select the target population and initial reporting period mode.
3. **Processing:** The automated pipeline executes ingestion, demographic normalization, DQA checks, indicator derivation, and reporting cache generation.
4. **Data Quality Assurance (DQA):** Inspect validation findings. View critical errors, major anomalies, and minor warnings. Download the DQA exceptions workbook.
5. **Analytics & Dashboards:** Filter data dynamically by Q1, Q2, or SEM. Analyze performance metrics across counties, implementing partners, and peer educators.
6. **Export Reports:** Download individual workbooks or the complete consolidated ZIP package:
   - `01_Summary_<POP>_<PERIOD>.xlsx`
   - `02_Cleaned_Data_<POP>.xlsx` (with optional `MASK-XXXX` identifier masking)
   - `03_DQA_Exceptions_<POP>.xlsx`
   - `04_Age_Sex_Disaggregation_<POP>.xlsx`
   - `DATAFLOW_Master_<POP>_<PERIOD>.xlsx`
   - `DATAFLOW_Package_<POP>_<PERIOD>.zip`
7. **Diagnostics:** Generate sanitized, zero-PII diagnostic bundles from the About page for technical troubleshooting.

---

## Repository Structure

```
DataFlow/                                 <-- Project Root (Git Repository)
├── README.md                             <-- User & Deployment Guide (This File)
├── run_launcher.bat                      <-- 1-Click Windows Gateway Launcher (KP + AYP)
├── run_dataflow.bat                      <-- 1-Click Windows Direct KP Launcher
│
└── dataflow-agent-pack/                  <-- Application Package
    ├── launcher.py                       <-- Streamlit Multi-Module Gateway entry point
    ├── app.py                            <-- Streamlit KP standalone entry point
    ├── run_launcher.bat / .ps1           <-- Gateway bootstrap automation scripts
    ├── run_dataflow.bat / .ps1           <-- KP bootstrap automation scripts
    ├── requirements.txt                  <-- Production dependencies
    ├── requirements-dev.txt              <-- Testing and linting dependencies
    │
    ├── assets/                           <-- Branding and static assets
    │   └── krcs_60_years.svg             <-- Official KRCS 60 Years responsive vector logo
    │
    ├── core/                             <-- Core ETL & Validation Engines
    │   ├── ingestion.py                  <-- Multi-format register parser & skiprows resolution
    │   ├── cleaning.py                   <-- Demographic trimming, date coercions, UIC handling
    │   ├── validation.py                 <-- 12 DQA rule engines and severity classifications
    │   ├── runner.py                     <-- Pipeline orchestrator and SHA-256 caching
    │   ├── override.py                   <-- Supervisor HMAC token and exemption manager
    │   └── diagnostics.py                <-- Zero-PII diagnostic bundle generator
    │
    ├── analytics/                        <-- Indicator Calculation Engines
    │   ├── engine.py                     <-- Cascade coordination & period aggregation
    │   ├── defined_package.py            <-- Routine screening & commodities pathways
    │   ├── prep.py                       <-- PrEP screening, eligibility, new, and continuations
    │   ├── hts.py / art.py               <-- Testing, positivity, and linkage cascades
    │   ├── tb.py / sti.py                <-- Clinical screening and treatment cascades
    │   ├── condoms.py / nsp.py           <-- Commodity distributions & client deduplication
    │   └── viral_load.py                 <-- Viral suppression and LLV categorizations
    │
    ├── reporting/                        <-- Report Generation Engines
    │   ├── template_manager.py           <-- YAML visual styles, KRCS palettes, openpyxl fonts
    │   ├── excel_exporter.py             <-- Summary & Age x Sex disaggregation sheets
    │   ├── cleaned_data_exporter.py      <-- Streaming cleaned data workbooks
    │   ├── dqa_exporter.py               <-- Formatted DQA exceptions reports
    │   └── package_builder.py            <-- Master workbook & ZIP package assembler
    │
    ├── ui/                               <-- Streamlit Presentation Layer
    │   ├── theme.py                      <-- KRCS theme engine, CSS injection, navbar brand
    │   ├── dashboard.py / upload.py      <-- Workflow and analytical views
    │   ├── processing.py / data_quality.py<-- Pipeline status & DQA interfaces
    │   └── analytics.py / exports.py     <-- Interactive graphs and export downloads
    │
    ├── AYP/                              <-- Adolescents & Young People Submodule
    │   ├── analytics/                    <-- Integrated Tracker & AYPLHIV calculation engines
    │   ├── core/ / ui/ / reporting/      <-- AYP ingestion, UI views, and disaggregated exports
    │
    ├── config/                           <-- Declarative YAML Configurations
    │   ├── populations/                  <-- fsw.yaml, msm.yaml, pwid.yaml, tg.yaml, vp.yaml
    │   ├── reporting/                    <-- excel_templates.yaml (fonts, borders, colors)
    │   └── periods.yaml                  <-- Period definitions & column mappings
    │
    └── tests/                            <-- Automated Test Suite
        ├── unit/                         <-- Unit tests for indicators, DQA, and parsers
        ├── integration/                  <-- Pipeline regression and network isolation tests
        └── test_logo_dpr.py              <-- Playwright DPR & visual navbar verification tests
```

---

## Data Privacy & Kenya DPA 2019 Compliance

DATAFLOW is specifically engineered to comply with the **Kenya Data Protection Act (2019)** for handling sensitive healthcare information:

1. **Zero External Sockets:** Outbound socket connections are strictly intercepted and blocked (`tests/integration/test_network_isolation.py`). No telemetry, crash data, or analytics leave the computer.
2. **Localhost Loopback Only:** The web interface binds exclusively to `127.0.0.1:8501`. It cannot be discovered or accessed across external or public networks.
3. **In-Memory Transformation:** Raw registers, client names, national ID numbers, and patient UICs are held in temporary memory during processing and are never stored in external databases.
4. **Deterministic Pseudonymization:** Cleaned datasets can be exported with client identifiers masked using HMAC-SHA256 (`MASK-XXXX`), allowing secondary program review without exposing identity.
5. **Sanitized Support Diagnostics:** Diagnostic bundles automatically redact client UICs, CCC numbers, NUPIs, and Peer Educator identifiers using regular expression redaction before bundling system logs.

---

## Testing & Quality Assurance

To run the automated test suite locally:

```powershell
cd dataflow-agent-pack

# Run complete test suite (unit and integration)
.\.venv\Scripts\pytest -v

# Run network isolation verification (verifies zero outbound network connections)
.\.venv\Scripts\pytest tests/integration/test_network_isolation.py -v

# Run high-DPI logo and theme verification tests (Playwright)
.\.venv\Scripts\pytest tests/test_logo_dpr.py -v
```

---

## Troubleshooting & FAQ

### 1. "Python was not found" or "python is not recognized"
- **Solution:** Ensure Python 3.11+ is installed from [python.org](https://www.python.org/downloads/). During installation, make sure to check **"Add python.exe to PATH"**.

### 2. "Port 8501 Conflict Detected"
- **Cause:** Another Streamlit process or application is already using port 8501.
- **Solution:** The PowerShell launcher will detect the conflicting process and offer to close it, or you can specify a different port:
  ```powershell
  .\run_launcher.ps1 -Port 8502
  ```

### 3. "Running Scripts is Disabled on this System" (PowerShell Execution Policy)
- **Solution:** Use `run_launcher.bat` (which automatically bypasses execution restrictions safely for that session), or run:
  ```powershell
  Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
  .\run_launcher.ps1
  ```

---

## Support & Governance

DATAFLOW is maintained under the Kenya Red Cross Society (KRCS) Global Fund HIV/TB Key Populations and AYP Program.

For technical assistance, bug reports, or indicator specification inquiries, contact your designated Regional M&E Specialist or the National PR M&E Unit.
