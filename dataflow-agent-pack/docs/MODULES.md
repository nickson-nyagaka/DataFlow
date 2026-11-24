# Multi-Module Architecture & Population Isolation Guide

**Version:** 1.0.0  
**Repository:** `DataFlow`  
**Governing Standard:** `.agents/rule.md`, `docs/THEMING.md`

---

## 1. Architectural Philosophy

DATAFLOW was originally engineered for Kenya Key Populations (KP) cohorts: **FSW, MSM, PWID, TG, VP**.  
As the platform expands to support other priority populations—starting with **Adolescents and Young People (AYP / AGYW)**—it adheres to a strict **Zero Pollution Isolation Architecture**:

1. **Immutable Core:** Existing Key Population pipeline code (`core/`, `analytics/`, `reporting/`, `ui/`, `app.py`) is never altered or tangled with non-KP business rules.
2. **Top-Level Package Encapsulation:** Each non-KP population lives in its own top-level package (e.g. `AYP/`) containing its own configuration, ingestion, cleaning, data quality assurance, indicators, summary aggregation, reporting packages, and UI pages.
3. **Dual Entrypoints:**
   - `streamlit run app.py`: Launches standalone Key Populations directly with zero overhead and zero non-KP code loaded.
   - `streamlit run launcher.py`: Multi-module chooser at repository root enabling seamless navigation between KP and AYP.

---

## 2. Directory Layout & Boundaries

```
dataflow-agent-pack/
├── app.py                   # Standalone Key Populations entrypoint (untouched)
├── launcher.py              # Multi-Module Chooser & Gateway entrypoint
├── core/                    # KP core engines (Ingestion, Cleaning, DQA, Runner)
├── analytics/               # KP analytical cascade engines
├── reporting/               # KP reporting package builders
├── ui/                      # KP Streamlit workflow pages
├── docs/
│   ├── THEMING.md           # Universal Design System & Theming Specification
│   └── MODULES.md           # This document: Multi-Module Architecture Manual
└── AYP/                     # Fully standalone AYP / AGYW Package
    ├── __init__.py
    ├── config/              # ayp.yaml and typed Pydantic models
    ├── core/                # Normalizer, Ingestion, Cleaning, DQA, Indicators, Summary, Runner
    ├── analytics/           # Analytical aggregation & presentation adapters
    ├── reporting/           # Flat summary and AGYW multi-tier pivot Excel exporters
    ├── ui/                  # AYP-specific Streamlit workflow pages
    └── tests/               # Unit, layout parity, boundary, and snapshot tests
```

---

## 3. Shared Code Read-Only Allow-List

Non-KP modules are permitted to import **ONLY** presentation styling assets, containers, and universal workflow stage enums from the root codebase:

| Shared Module | Allowed Symbols | Purpose |
|---------------|-----------------|---------|
| `core/theme_tokens.py` | Named color tokens (`CHARCOAL_*`, `GREEN_*`, `ALERT_*`, etc.) | WCAG 2.1 AA compliant palette |
| `ui/theme.py` | `inject_theme`, `section_container`, `card_container`, `hero_html`, `footer_html`, `pill_html`, `badge_html`, `metric_card_accent_css`, `escape_text` | Universal component scaffolding |
| `analytics/visualizations/theme.py` | `apply_chart_theme`, `get_chart_color_sequence` | KRCS Plotly styling |
| `core/workflow_manager.py` | `WorkflowStage` enum only | Sequential stage progression |

### Prohibited Dependencies
Non-KP modules must **never** import from KP calculation or workflow modules:
- ❌ `core.cleaning`
- ❌ `core.validation`
- ❌ `core.runner`
- ❌ `core.template_validator`
- ❌ `core.ingestion`
- ❌ `analytics.engine`
- ❌ `analytics.display_summary`
- ❌ `reporting.package_builder`
- ❌ `ui.session` (must use local `AYP/ui/session.py` to prevent session key collisions)

---

## 4. Session State Isolation Protocol

To guarantee that switching between modules never causes cross-contamination:
1. **Module Prefixing:** All session state variables in non-KP modules must be prefixed with their module code (e.g. `ayp_workflow_stage`, `ayp_pipeline_result`, `ayp_int_tracker_bytes`).
2. **Global Application State:** Only `theme_mode` (Light / Dark) and `active_module` (`"KP"` or `"AYP"`) are shared across modules.
3. **Module Switching Teardown:** When the user switches modules via the launcher sidebar control, a safety confirmation dialog is shown. Upon confirmation, all in-memory keys of the active module are purged before reloading the new module.

---

## 5. Automated Guardrail Enforcement

Every isolated module includes automated CI tests:
- **AST Import Boundary Test (`test_boundary.py`):** Uses Python AST parsing to verify that every import in the module complies with the read-only allow-list. Any illegal import from KP engines fails immediately.
- **Helper Signature Snapshot Test (`test_snapshots.py`):** Asserts the exact inspectable signatures of shared UI helpers to prevent upstream breaking changes.
- **Theme Scanner (`scripts/check_theme.py`):** Recursively audits `AYP/` to ensure 0 literal hex colors exist outside `core/theme_tokens.py`.
