# Developer Guide: Adding a Population Module to DATAFLOW

**Document Version:** 1.0.0  
**Repository:** `DataFlow`  
**Governing Standard:** `.agents/rule.md`, `docs/THEMING.md`, `docs/MODULES.md`

---

## 1. Architectural Philosophy

DATAFLOW enforces a strict **Zero-Pollution Isolated Module Architecture**.  
When adding a new health population module (e.g. OVC, DREAMS, Prison Populations):
- **Never modify existing population code.** Key Populations (`KP`) and other existing modules remain 100% byte-for-byte immutable.
- **Top-Level Package Encapsulation:** Every new population module resides in its own root directory (e.g. `NEW_POP/`) with its own configuration, core calculation engines, analytical aggregators, report builders, UI pages, and test suite.
- **Single Universal Entry Gateway:** Multi-module access is managed through `launcher.py`, which routes users between independent modules without cross-module session leakage.

---

## 2. Step-by-Step Blueprint: Using AYP as the Worked Reference

### Step 1: Directory Scaffolding
Create the package structure:
```
NEW_POP/
├── __init__.py
├── config/
│   ├── __init__.py
│   ├── new_pop.yaml          # Declarative tracker & indicator definitions
│   └── models.py             # Typed Pydantic v2 configuration models
├── core/
│   ├── __init__.py
│   ├── normalizer.py         # Local column snake_casing (no external dependencies)
│   ├── ingestion.py          # Calamine multi-format file readers
│   ├── cleaning.py           # Vectorized data cleaning & PII masking
│   ├── dqa.py                # Clinical integrity & demographic rules
│   ├── indicators.py         # Coverage indicator formulas
│   ├── summary.py            # Summary aggregations
│   ├── validator.py          # Pre-flight workbook concordance validator
│   └── runner.py             # 5-stage pipeline runner with SHA-256 caching
├── analytics/
│   ├── __init__.py
│   ├── engine.py             # Analytical calculations
│   └── display_adapter.py    # Pre-computed presentation metrics for UI
├── reporting/
│   ├── __init__.py
│   ├── flat_summary_exporter.py # Excel exporter with =SUM() formulas
│   └── package_builder.py    # ZIP & multi-workbook packaging
├── ui/
│   ├── __init__.py
│   ├── session.py            # Session state machine (prefixed keys only)
│   ├── upload.py             # Stage 1: Upload & Pre-Flight
│   ├── processing.py         # Stage 2: Pipeline execution
│   ├── data_quality.py       # Stage 3: DQA review
│   ├── dashboard.py          # Stage 4: Executive dashboard
│   ├── analytics.py          # Stage 5: Drill-downs & filters
│   └── exports.py            # Stage 6: Report downloads
└── tests/
    ├── __init__.py
    ├── conftest.py           # Synthetic data fixtures
    ├── test_boundary.py      # AST import-boundary enforcement test
    ├── test_snapshots.py     # Signature snapshot test of shared helpers
    └── test_layout_parity.py # Openpyxl reference comparison test
```

### Step 2: Declarative Configuration (`config/`)
Define all sheet aliases, expected header rows, skiprows, required column tokens, and indicator lists in `new_pop.yaml`.  
Validate using Pydantic in `models.py`:
```python
from pydantic import BaseModel, Field

class TrackerSpec(BaseModel):
    sheet_name: str
    header_row: int
    skiprows: int
    required_columns: list[str] = Field(default_factory=list)
```

### Step 3: Column Normalization & Ingestion (`core/normalizer.py`, `core/ingestion.py`)
1. Implement local `clean_names` without adding third-party dependencies (`pyjanitor`):
   - Lowercase string conversion.
   - Alphanumeric + `#` preservation.
   - Punctuation to underscores with collapse (`_+` $\to$ `_`).
   - Preserve specific source quirks (such as trailing underscores on parentheses).
2. Use Calamine engine via `pandas.read_excel(..., engine="calamine")` for fast loading with `openpyxl` fallback.

### Step 4: Pure Vectorized Cleaning & PII Masking (`core/cleaning.py`)
- Clean string columns, strip whitespace, and standardize vocabulary case.
- Parse dates using `pd.to_datetime(..., dayfirst=True, errors="coerce")`.
- Enforce **Decision D-035**: Mask names (`***MASKED***`) and client IDs in presentation layers.

### Step 5: Population-Specific DQA Rules (`core/dqa.py`)
Define rules with severity levels (**Critical**, **Major**, **Minor**):
- *Critical:* Clinical contradictions (e.g., on prevention while positive, on ART while negative).
- *Major:* Missing core demographics (Age, Sex, Region, County, Enrollment Date).
- *Minor:* Missing peer educator or non-critical metadata.
Emit an `exceptions_df` containing 1-based Excel row indices and actionable remediation hints.

### Step 6: Coverage Indicators & Summaries (`core/indicators.py`, `core/summary.py`)
- Compute indicator columns using pure vectorized Pandas / NumPy operations.
- Group by geographic hierarchy (`Region`, `County`, `Sub-Recipient`).
- Keep calculations out of `ui/` (Master Brief §11).

### Step 7: Excel Export Parity (`reporting/`)
Use `openpyxl` to reproduce official reference layouts:
- Create exact header structures, merged cell ranges, fill colors, and font weights.
- Total rows must emit dynamic Excel formulas (e.g. `=SUM(D2:D<last>)`) rather than static numbers.

### Step 8: Read-Only Session Isolation (`ui/session.py`)
1. **Prefix Every Session Key:** Use `new_pop_*` for all session keys.
2. **Access Guard & Sequential Progression:** Implement `new_pop_render_access_guard` and `new_pop_advance_workflow_stage` pointing to `NEW_POP/ui/` script paths.
3. **New Session Teardown:** Provide `new_pop_reset_session()` that clears only `new_pop_*` keys.

### Step 9: Gateway Registration (`launcher.py`)
Add the module card to `launcher.py`:
```python
with col2:
    with card_container("card_choose_new_pop"):
        st.markdown("### 🌸 New Population Name")
        if st.button("Launch New Module ➡️", type="primary", use_container_width=True):
            st.session_state["active_module"] = "NEW_POP"
            st.rerun()
```
And define the page navigation dictionary when `active_module == "NEW_POP"`.

### Step 10: Automated Guardrail & Boundary Verification
Every module must pass:
1. `test_boundary.py`: Verifies zero imports from KP engines.
2. `test_snapshots.py`: Asserts stability of shared helpers.
3. `test_layout_parity.py`: Cell-by-cell openpyxl check against target Excel workbooks.
4. `python scripts/check_theme.py`: Asserts 0 unmanaged hex codes and WCAG AA $\ge 4.5:1$ contrast.
5. Golden Regression Gate: Proves existing KP outputs remain 100% bit-for-bit identical.
