# DataFlow Theming & Design System Specification (KRCS Palette)

**Document Reference:** `docs/THEMING.md`  
**Standard Version:** 1.2.0 (Dual-Mode Light/Dark Architecture)  
**Governing Standard:** Kenya Red Cross Society (KRCS) Palette & Master Brief §11  
**Authority:** Single Source of Truth for all Streamlit UI components, styling, and charts in DataFlow.

---

## 1. Overview and Architecture

DataFlow operates on a deterministic dual-mode theming architecture (Light and Dark mode) designed specifically for clinical and monitoring & evaluation (M&E) workflows. The system guarantees high-contrast accessibility (WCAG 2.1 AA $\ge 4.5:1$) across all data visualizations, KPI cards, tables, and workflow states.

### 1.1 Architectural Flow Diagram

```mermaid
flowchart TD
    Config[".streamlit/config.toml (L12-18)<br/>Base Server Palette"] --> Session["app.py::with st.sidebar (L53-62)<br/>st.session_state['theme_mode']"]
    Session --> Toggle{"Active Theme<br/>Mode?"}
    
    Toggle -->|Light Mode (Default)| LightCSS["ui/theme.py::_THEME_CSS (L82)<br/>Neutral Canvas (#ffffff) + Green Rest Buttons + Light KRCS Alerts"]
    Toggle -->|Dark Mode| DarkCSS["ui/theme.py::_DARK_THEME_CSS (L863)<br/>Dark Canvas (#151413) + Card Surfaces (#21201e) + Dark KRCS Alerts"]
    
    LightCSS --> Inject["ui/theme.py::inject_theme() (L1389)<br/>Called ONCE at page top before widgets"]
    DarkCSS --> Inject
    
    Inject --> DOM["Streamlit DOM & BaseWeb Internals<br/>Scoped via .st-key-<name> containers"]
    
    PlotlyEngine["analytics/visualizations/theme.py::apply_chart_theme() (L143)<br/>Plotly 'krcs' Template (L82)"] --> PlotlyCanvas["Transparent Paper & Plot (rgba(0,0,0,0))<br/>Alpha Gridlines rgba(128,128,128,0.20)"]
    
    PlotlyCanvas --> VisualCanvas["Unified Page Presentation Canvas"]
    DOM --> VisualCanvas
```

### 1.2 Active Mode Determination & Session Persistence
* **Base Configuration:** [`.streamlit/config.toml::[theme]`](file:///d:/DataFlow/dataflow-agent-pack/.streamlit/config.toml#L12-L18) establishes the baseline server theme (`base = "light"`, `primaryColor = "#00a74e"`, `backgroundColor = "#ffffff"`, `secondaryBackgroundColor = "#f5f5f3"`, `textColor = "#21201e"`).
* **State Management:** The mode is determined by `st.session_state.get("theme_mode", "light")` in [`app.py::sidebar`](file:///d:/DataFlow/dataflow-agent-pack/app.py#L54) and [`ui/theme.py::inject_theme`](file:///d:/DataFlow/dataflow-agent-pack/ui/theme.py#L1394).
* **Sidebar Toggle:** A dedicated toggle button in [`app.py::sidebar`](file:///d:/DataFlow/dataflow-agent-pack/app.py#L59-L62) renders `☀️ Light Mode` (when dark) or `🌙 Dark Mode` (when light). Clicking the button flips `st.session_state["theme_mode"]` and issues `st.rerun()`.
* **Rerun Persistence:** Because Streamlit's `session_state` survives multi-page routing (`st.Page` / `st.switch_page`), the user's mode choice persists across every page transition and filter interaction.

### 1.3 Streamlit 1.67 Native Capabilities & Divergence Notice
* **Native 1.67 Config Sections:** Streamlit 1.67 introduces dual theme configuration sections in `config.toml`: `[theme.light]` and `[theme.dark]`.
* **Client Theme Inspection:** The active client theme is readable from Python via `st.context.theme.type` (`"light"` or `"dark"`).
* **Toggle Divergence Risk:**
  > [!IMPORTANT]
  > Streamlit's native hamburger menu ("Settings → Theme") controls Streamlit's frontend theme, whereas DataFlow's sidebar toggle sets `st.session_state["theme_mode"]`.
  > If a user manually changes the hamburger menu to "Dark" while `st.session_state["theme_mode"]` remains `"light"`, the app operates with base light styles. To prevent user confusion, our sidebar toggle is the primary, sanctioned control. Do not modify this architecture without stakeholder approval.

---

## 2. Complete Color Token Tables & WCAG AA Contrast Ratios

All tokens are defined as pure constants in [`core/theme_tokens.py`](file:///d:/DataFlow/dataflow-agent-pack/core/theme_tokens.py). **No hex colors may appear outside this module.**

### 2.1 Core Palette Tokens

| Token Name | Hex Code | Semantic Role in KRCS Design System | Citing Symbol |
| :--- | :--- | :--- | :--- |
| `CHARCOAL_50` | `#fafaf9` | Ultra-light background tint | `core/theme_tokens.py::CHARCOAL_50` (L16) |
| `CHARCOAL_100` | `#f5f5f3` | Dark mode body text & light secondary canvas | `core/theme_tokens.py::CHARCOAL_100` (L17) |
| `CHARCOAL_200` | `#e5e3e1` | Light mode divider lines & progress tracks | `core/theme_tokens.py::CHARCOAL_200` (L18) |
| `CHARCOAL_300` | `#d2d1cf` | Chart stem lines (lollipop stems) | `core/theme_tokens.py::CHARCOAL_300` (L19) |
| `CHARCOAL_400` | `#9e9d9a` | Dark mode muted text & chart category 5 | `core/theme_tokens.py::CHARCOAL_400` (L20) |
| `CHARCOAL_500` | `#6b6a68` | Light mode muted text (WCAG AA 5.40:1 compliant) | `core/theme_tokens.py::CHARCOAL_500` (L21) |
| `CHARCOAL_600` | `#484745` | Light mode secondary text & Male sex chart | `core/theme_tokens.py::CHARCOAL_600` (L22) |
| `CHARCOAL_700` | `#353432` | Chart category 2 & target reference lines | `core/theme_tokens.py::CHARCOAL_700` (L23) |
| `CHARCOAL_800` | `#21201e` | Dark mode card & container surface | `core/theme_tokens.py::CHARCOAL_800` (L24) |
| `CHARCOAL_900` | `#151413` | Light mode body text & Dark mode canvas | `core/theme_tokens.py::CHARCOAL_900` (L25) |
| `CHARCOAL_950` | `#0a0a09` | Maximum contrast dark emphasis | `core/theme_tokens.py::CHARCOAL_950` (L26) |
| `RED_50` | `#fef2f1` | Light mode error alert background surface | `core/theme_tokens.py::RED_50` (L29) |
| `RED_100` | `#fde2df` | Light error card tint | `core/theme_tokens.py::RED_100` (L30) |
| `RED_200` | `#fbcac5` | Age ramp low bracket | `core/theme_tokens.py::RED_200` (L31) |
| `RED_300` | `#f7a49d` | Light mode error border / Dark warning text | `core/theme_tokens.py::RED_300` (L32) |
| `RED_400` | `#f07069` | Dark mode negative delta text | `core/theme_tokens.py::RED_400` (L33) |
| `RED_500` | `#e54342` | Mid-spectrum alert accent | `core/theme_tokens.py::RED_500` (L34) |
| `RED_600` | `#d1232c` | Critical alert stripe & Clinical positive | `core/theme_tokens.py::RED_600` (L35) |
| `RED_700` | `#b01a23` | Light mode negative delta text | `core/theme_tokens.py::RED_700` (L36) |
| `RED_800` | `#931b1f` | Pressed state danger actions | `core/theme_tokens.py::RED_800` (L37) |
| `RED_900` | `#7a1d1e` | Deep cascade funnel stage 1 | `core/theme_tokens.py::RED_900` (L38) |
| `RED_950` | `#440c0c` | Sequential color scale high stop | `core/theme_tokens.py::RED_950` (L39) |
| `ROSE_100` | `#f9e4e4` | Light mode warning alert background surface | `core/theme_tokens.py::ROSE_100` (L42) |
| `ROSE_200` | `#f1cacc` | Warning chip border | `core/theme_tokens.py::ROSE_200` (L43) |
| `ROSE_300` | `#e59fa4` | Chart category 4 & Hero deco ring | `core/theme_tokens.py::ROSE_300` (L44) |
| `ROSE_400` | `#e07580` | Warning accent border (Replaces legacy amber) | `core/theme_tokens.py::ROSE_400` (L45) |
| `ROSE_500` | `#d85165` | Female sex disaggregation chart bar | `core/theme_tokens.py::ROSE_500` (L46) |
| `ROSE_600` | `#c63c54` | Deep rose indicator accent | `core/theme_tokens.py::ROSE_600` (L47) |
| `GREEN_100` | `#ddfce2` | Light mode success alert surface & delta tint | `core/theme_tokens.py::GREEN_100` (L50) |
| `GREEN_200` | `#bdf8c8` | Success chip border | `core/theme_tokens.py::GREEN_200` (L51) |
| `GREEN_500` | `#00c95f` | High-visibility accent stop | `core/theme_tokens.py::GREEN_500` (L52) |
| `GREEN_600` | `#00a74e` | PRIMARY BUTTON & ACTION ACCENT | `core/theme_tokens.py::GREEN_600` (L53) |
| `GREEN_700` | `#0a853e` | Button hover surface (WCAG AA 4.73:1 with white text) | `core/theme_tokens.py::GREEN_700` (L54) |
| `GREEN_800` | `#186b35` | Button active & Light positive delta text | `core/theme_tokens.py::GREEN_800` (L55) |
| `GREEN_900` | `#1a592e` | Clinical Linked to ART stage | `core/theme_tokens.py::GREEN_900` (L56) |
| `GREEN_950` | `#052e13` | Deep forest dark accent | `core/theme_tokens.py::GREEN_950` (L57) |
| `BLACK` | `#000000` | Maximum contrast text only | `core/theme_tokens.py::BLACK` (L60) |
| `WHITE` | `#ffffff` | Pure white text & light canvas | `core/theme_tokens.py::WHITE` (L61) |

---

### 2.2 Mathematical WCAG 2.1 AA Contrast Ratios (Minimum 4.5:1)

Contrast is evaluated using standard WCAG 2.1 relative luminance:
$$L = 0.2126 \times R_{\text{lin}} + 0.7152 \times G_{\text{lin}} + 0.0722 \times B_{\text{lin}}$$
$$\text{Contrast Ratio} = \frac{L_1 + 0.05}{L_2 + 0.05}$$

Every pair in the table below has been mathematically calculated and verified via [`scripts/check_theme.py`](file:///d:/DataFlow/dataflow-agent-pack/scripts/check_theme.py):

| UI Role & Pairing | Foreground | Background | Ratio | WCAG AA Status |
| :--- | :--- | :--- | :--- | :--- |
| **Light Mode: Body Text on Canvas** | `#151413` (`CHARCOAL_900`) | `#ffffff` (`WHITE`) | **18.40:1** | PASS (AAA) |
| **Light Mode: Headings on Canvas** | `#151413` (`CHARCOAL_900`) | `#ffffff` (`WHITE`) | **18.40:1** | PASS (AAA) |
| **Light Mode: Muted Text on Canvas** | `#6b6a68` (`CHARCOAL_500`) | `#ffffff` (`WHITE`) | **5.40:1** | PASS (AA) |
| **Light Mode: Secondary Text on Canvas**| `#484745` (`CHARCOAL_600`) | `#ffffff` (`WHITE`) | **9.28:1** | PASS (AAA) |
| **Light Mode: Card Body on Card Surface**| `#151413` (`CHARCOAL_900`) | `#f7f7f6` (Card tint) | **17.16:1** | PASS (AAA) |
| **Light Mode: Button Rest Text** | `#151413` (`CHARCOAL_900`) | `rgba(0,167,78,0.08)` | **17.10:1** | PASS (AAA) |
| **Light Mode: Button Hover Text** | `#ffffff` (`WHITE`) | `#0a853e` (`GREEN_700`) | **4.73:1** | PASS (AA) |
| **Light Mode: Button Active Text** | `#ffffff` (`WHITE`) | `#186b35` (`GREEN_800`) | **6.58:1** | PASS (AA) |
| **Light Mode: Positive Delta Text** | `#186b35` (`GREEN_800`) | `#ddfce2` (`GREEN_100`) | **5.98:1** | PASS (AA) |
| **Light Mode: Negative Delta Text** | `#b01a23` (`RED_700`) | `#fef2f1` (`RED_50`) | **6.36:1** | PASS (AA) |
| **Light Mode: Info Alert Text** | `#151413` (`CHARCOAL_900`) | `#eef9f2` (`ALERT_LIGHT_INFO_BG`) | **17.06:1** | PASS (AAA) |
| **Light Mode: Warning Alert Text** | `#151413` (`CHARCOAL_900`) | `#f9e4e4` (`ALERT_LIGHT_WARNING_BG`)| **15.11:1** | PASS (AAA) |
| **Light Mode: Success Alert Text** | `#151413` (`CHARCOAL_900`) | `#ddfce2` (`ALERT_LIGHT_SUCCESS_BG`)| **16.73:1** | PASS (AAA) |
| **Light Mode: Error Alert Text** | `#151413` (`CHARCOAL_900`) | `#fef2f1` (`ALERT_LIGHT_ERROR_BG`) | **16.81:1** | PASS (AAA) |
| **Dark Mode: Body Text on Canvas** | `#f5f5f3` (`CHARCOAL_100`) | `#151413` (`CHARCOAL_900`) | **16.86:1** | PASS (AAA) |
| **Dark Mode: Card Body on Card Surface**| `#f5f5f3` (`CHARCOAL_100`) | `#21201e` (`CHARCOAL_800`) | **14.91:1** | PASS (AAA) |
| **Dark Mode: Muted Text on Canvas** | `#9e9d9a` (`CHARCOAL_400`) | `#151413` (`CHARCOAL_900`) | **6.78:1** | PASS (AA) |
| **Dark Mode: Primary Button Text** | `#ffffff` (`WHITE`) | `#0a853e` (`GREEN_700`) | **4.73:1** | PASS (AA) |
| **Dark Mode: Secondary Button Text** | `#45e179` (`COLOR_TEXT_SUCCESS_DARK`)| `#21201e` (`CHARCOAL_800`) | **9.53:1** | PASS (AAA) |
| **Dark Mode: Positive Delta Text** | `#45e179` (`COLOR_TEXT_SUCCESS_DARK`)| `#21201e` (`CHARCOAL_800`) | **9.53:1** | PASS (AAA) |
| **Dark Mode: Negative Delta Text** | `#f07069` (`COLOR_TEXT_DANGER_DARK`)| `#21201e` (`CHARCOAL_800`) | **5.60:1** | PASS (AA) |
| **Dark Mode: Info Alert Text** | `#f5f5f3` (`CHARCOAL_100`) | `#17281d` (`ALERT_DARK_INFO_BG`) | **14.17:1** | PASS (AAA) |
| **Dark Mode: Warning Alert Text** | `#f5f5f3` (`CHARCOAL_100`) | `#2b181a` (`ALERT_DARK_WARNING_BG`)| **15.41:1** | PASS (AAA) |
| **Dark Mode: Success Alert Text** | `#f5f5f3` (`CHARCOAL_100`) | `#142a1b` (`ALERT_DARK_SUCCESS_BG`)| **13.97:1** | PASS (AAA) |
| **Dark Mode: Error Alert Text** | `#f5f5f3` (`CHARCOAL_100`) | `#331517` (`ALERT_DARK_ERROR_BG`) | **15.26:1** | PASS (AAA) |
| **Dark Mode: Code Console Text** | `#45e179` (`CODE_CONSOLE_DARK_TEXT`)| `#1a1918` (`CODE_CONSOLE_DARK_BG`) | **10.28:1** | PASS (AAA) |

---

## 3. CSS Strategy & Fragile Streamlit Internals

### 3.1 Scoping Hierarchy & Injection Protocol
1. **Single Master Injection:** Call `inject_theme()` exactly **ONCE** at the top of each page's render function ([`ui/theme.py::inject_theme`](file:///d:/DataFlow/dataflow-agent-pack/ui/theme.py#L1389)).
2. **Component Extra CSS:** If a page requires extra CSS (such as metric card left stripes), pass it to `inject_theme(extra_css=...)` or use `inject_scoped_css(css)` ([`ui/theme.py::inject_scoped_css`](file:///d:/DataFlow/dataflow-agent-pack/ui/theme.py#L1403)).
3. **Keyed Container Scoping:** All major page blocks must be wrapped in `section_container("key")` ([`ui/theme.py::section_container`](file:///d:/DataFlow/dataflow-agent-pack/ui/theme.py#L1412)). This automatically attaches `.st-key-<key>` to the container DOM, preventing style leakage across pages.

### 3.2 Streamlit Internals & Fragility Directory

| Streamlit DOM Selector | Targeted Component | Fragility Risk & Protection Strategy |
| :--- | :--- | :--- |
| `[data-testid="stAppViewContainer"]` | Main canvas background | **High.** Dual-targeted with `.stApp` and `body`. |
| `[data-testid="stSidebar"]` | Sidebar background & navigation | **High.** Styled with border-right and fallback text colors. |
| `[data-testid="stHeader"]` | Top menu bar | **Medium.** Translucent background prevents seam lines. |
| `[data-testid="stBaseButton-primary"]` | Primary KRCS Green buttons | **Medium.** Dual-targeted with `button[kind="primary"]` and `.stButton > button`. |
| `[data-testid="stBaseButton-secondary"]` | Secondary actions | **Medium.** Dual-targeted with `button[kind="secondary"]`. |
| `[data-testid="stMetric"]` | KPI Metric cards container | **High.** Borders, background, and radius attached here. |
| `[data-testid="stMetricDelta"]` | Delta pill badges | **Critical.** Must override BaseWeb delta styling to prevent blinding white washout. |
| `[data-testid="stAlert"]` | Outer alert container | **Critical.** Radius, shadow, and semantic borders attached here. |
| `[data-testid="stAlertContainer"]` | Inner Emotion alert box | **CRITICAL.** Must enforce `background-color: transparent !important` to eliminate blue/yellow leakage. |
| `[data-testid^="stAlertContent"]` | Semantic alert content | **High.** Targets `stAlertContentInfo`, `stAlertContentWarning`, etc. |
| `[data-testid="stProgress"]` | Progress bar component | **Medium.** Enforces solid KRCS Green fill. |
| `[data-testid="stDataFrame"]` | High-density data grid | **Medium.** Outer border and dark container styled; see Canvas note below. |
| `[data-baseweb="popover"]`, `[data-baseweb="menu"]` | Selectbox dropdown menus | **High.** Portaled to `<body>`; must be styled globally to prevent white-on-white text. |
| `[data-testid="stCodeBlock"]` | Code & execution consoles | **Medium.** Background set to `#1a1918` and text to `#45e179`. |

### 3.3 Canvas Rasterization Limitation (`st.dataframe`)
> [!NOTE]
> Streamlit's `st.dataframe` uses **Glide Data Grid**, which renders column headers, cells, and values onto an HTML5 `<canvas>` via JavaScript 2D rendering contexts.
> DOM CSS rules (`[data-testid="stDataFrame"]`) can control the outer container box, rounded borders, and scrollbars, but **cannot recolor cell pixels or text inside the canvas**. In Streamlit 1.67, cell colors are controlled via `.streamlit/config.toml::[theme.dataframe*]`.

---

## 4. UI Component Recipes

### 4.1 Page Hero Banner
```python
from ui.theme import hero_html
import streamlit as st

hero_markup = hero_html(
    title="Analytical <span>Processing</span>",
    subtitle="Ingestion, cleaning, clinical verification & reporting assembly.",
    badges=[("⚡ Ready to Execute", "neutral"), ("👥 Typology: FSW", "neutral"), ("🗓️ Period: Q1", "neutral")],
    eyebrow="PIPELINE EXECUTION ENGINE",
)
st.markdown(hero_markup, unsafe_allow_html=True)
```
* **Light & Dark Mode:** Uses dark gradient `#151413` → `#21201e` → `#440c0c` with abstract SVG rings in both modes by design.

### 4.2 Keyed Section & Card Containers
```python
from ui.theme import section_container, card_container
import streamlit as st

with section_container("analysis_section"):
    st.subheader("1. Detailed Performance")
    with card_container():
        st.write("Card content rendered here.")
```
* **Light Mode:** Semi-transparent neutral surface `rgba(128,128,128,0.07)` with `rgba(128,128,128,0.22)` border.
* **Dark Mode:** Solid `#21201e` (`CHARCOAL_800`) with `rgba(255,255,255,0.12)` border.

### 4.3 KPI Metric Cards with Scoped Left Stripes
```python
from core.theme_tokens import GREEN_600, CHARCOAL_600, RED_600
from ui.theme import inject_scoped_css, metric_card_accent_css, section_container
import streamlit as st

# Generate scoped CSS for the 3 columns
metric_css = metric_card_accent_css("kpi_section", [GREEN_600, CHARCOAL_600, RED_600])
inject_scoped_css(metric_css)

with section_container("kpi_section"):
    c1, c2, c3 = st.columns(3)
    with c1:
        st.metric("Total Clients", "1,250", delta="↑ 5.2%")
    with c2:
        st.metric("Screened", "1,180", delta="94.4%")
    with c3:
        st.metric("Exceptions", "12", delta="↓ 2", delta_color="inverse")
```

### 4.4 Status Badges & Pills
```python
from ui.theme import badge_html, pill_html
import streamlit as st

# Render individual badge or pill
st.markdown(badge_html("Verified", variant="ok"), unsafe_allow_html=True)
st.markdown(pill_html("Critical Action", variant="bad"), unsafe_allow_html=True)
```
* **Variants:** `ok` / `success` (Green), `warn` / `warning` (Rose), `bad` / `error` (Red), `neutral` / `info` (Charcoal).

### 4.5 Callout Alerts (Explicit Light & Dark Surfaces)
```python
import streamlit as st

st.info("ℹ️ Next Stage: Ingests register records, normalizes dates, and verifies DQA exceptions.")
st.warning("⚠️ Typology Mismatch detected: Selected PWID but file appears to be FSW.")
st.success("✅ Pre-flight verification passed successfully.")
st.error("❌ Critical exception detected: Facility code unmapped.")
```
* **Light Mode:** Explicit KRCS surfaces (`#eef9f2` Info, `#f9e4e4` Warning, `#ddfce2` Success, `#fef2f1` Error) with bold `#151413` text. Zero default Streamlit blue or yellow.
* **Dark Mode:** Deep dark surfaces (`#17281d` Info, `#2b181a` Warning, `#142a1b` Success, `#331517` Error) with `#f5f5f3` text and colored accent borders.

### 4.6 Action Buttons
```python
import streamlit as st

# Primary Action
if st.button("🚀 Run Automated Processing Pipeline", type="primary", use_container_width=True):
    pass

# Secondary Action
if st.button("⚡ Quick Load Sample Dataset", use_container_width=True):
    pass
```
* **Light Mode:** Subtle green background `rgba(0,167,78,0.08)` with bold black text `#151413` at rest. Transitions smoothly to solid KRCS Green (`#0a853e` / `#186b35`) with pure white text on hover.
* **Dark Mode:** Primary is solid vibrant green gradient with pure white text; Secondary has a green border with high-contrast `#45e179` text.

---

## 5. Chart Visualization Standards (Plotly 7.1.0 Engine)

All charts must use the registered `"krcs"` Plotly template registered in [`analytics/visualizations/theme.py`](file:///d:/DataFlow/dataflow-agent-pack/analytics/visualizations/theme.py).

### 5.1 Canonical Chart Builder Recipe
```python
import plotly.graph_objects as go
from core.theme_tokens import GREEN_600, WHITE
from analytics.visualizations.theme import apply_chart_theme, HEIGHT_STANDARD

def create_indicator_bar_chart(
    categories: list[str],
    values: list[float],
    title: str = "Indicator Performance (%)",
) -> go.Figure:
    """Creates a standardized Plotly horizontal bar chart adhering to the KRCS theme."""
    fig = go.Figure()
    fig.add_trace(
        go.Bar(
            y=categories,
            x=values,
            orientation="h",
            marker={"color": GREEN_600, "line": {"width": 0}},
            hovertemplate="<b>%{y}</b><br>Rate: %{x:.1f}%<extra></extra>",
            text=[f"{v:.1f}%" for v in values],
            textposition="inside",
            textfont={"size": 11, "color": WHITE},
        )
    )
    # apply_chart_theme enforces template="krcs", transparent BG, and responsive dimensions
    return apply_chart_theme(
        fig,
        height=HEIGHT_STANDARD,
        title=title,
        margin_left=100,
        margin_right=30,
    )
```

### 5.2 Semantic Chart Palettes
* **Clinical HTS Stages (`CHART_HTS_STAGES`):**
  - Tested: `#484745` (`CHARCOAL_600`)
  - Negative: `#00a74e` (`GREEN_600`)
  - Positive: `#d1232c` (`RED_600`)
  - Linked to ART: `#1a592e` (`GREEN_900`)
* **Cascade Funnel Stages (`CHART_CASCADE_STAGES`):**
  - Dark to light: `["#7a1d1e", "#b01a23", "#d1232c", "#f07069", "#f7a49d"]`
* **Sex Disaggregation (`CHART_SEX`):**
  - Male: `#484745` (`CHARCOAL_600`)
  - Female: `#d85165` (`ROSE_500`)
* **Categorical Series (`CHART_CATEGORICAL`):**
  - Max 6 series: `["#d1232c", "#353432", "#00a74e", "#e59fa4", "#9e9d9a", "#1a592e"]`

---

## 6. Canonical Page Skeleton

Every page in `ui/` must execute this exact sequential structure:

```python
"""DATAFLOW Example Page — Subsystem Description.

Primary Audience: <Target Persona>.
Primary Question: "<Key Operational Question>?"

Strictly adheres to Master Brief §11 and .agents/rule.md:
- Pure presentation layer: zero analytical calculations or data manipulation.
- Strict KRCS Design System compliance across Light and Dark modes.
"""

from __future__ import annotations

import html
import sys
from pathlib import Path

# 1. Path Normalization (Ensures project root takes precedence)
_ROOT = str(Path(__file__).resolve().parent.parent)
if sys.path and sys.path[0] != _ROOT:
    if _ROOT in sys.path:
        sys.path.remove(_ROOT)
    sys.path.insert(0, _ROOT)

import streamlit as st

from core.theme_tokens import CHARCOAL_600, GREEN_600, RED_600, ROSE_400
from core.workflow_manager import WorkflowStage
from ui.session import advance_workflow_stage, render_access_guard
from ui.theme import (
    card_container,
    escape_text,
    footer_html,
    hero_html,
    inject_scoped_css,
    inject_theme,
    metric_card_accent_css,
    section_container,
)


def render_example_page() -> None:
    """Renders the workflow page."""
    # 2. Header & Access Guard
    st.title("📊 Example Analysis")
    st.caption("Subsystem Subtitle — Descriptive workflow caption.")

    if not render_access_guard("Example Page"):
        return

    # 3. Theme Injection (Called ONCE per page at top)
    metric_accents = metric_card_accent_css("kpi_section", [GREEN_600, CHARCOAL_600, RED_600])
    inject_theme(extra_css=metric_accents)

    # 4. Page Hero Banner
    hero_markup = hero_html(
        title="Example Workflow <span>Subsystem</span>",
        subtitle="Operational summary and performance tracking for Key Population cohorts.",
        badges=[("⚡ Live Session", "neutral"), ("🛡️ Verified", "green")],
        eyebrow="ANALYTICAL ENGINE",
    )
    st.markdown(hero_markup, unsafe_allow_html=True)

    # 5. Keyed KPI Section
    with section_container("kpi_section"):
        st.subheader("1. Core Performance Indicators")
        c1, c2, c3 = st.columns(3)
        with c1:
            st.metric("Total Clients", "1,250", delta="↑ 5.2%")
        with c2:
            st.metric("Screened / Tested", "1,180", delta="94.4%")
        with c3:
            st.metric("Exceptions Detected", "12", delta="↓ 2", delta_color="inverse")

    # 6. Detailed Content Section
    with section_container("content_section"):
        st.subheader("2. Detailed Findings")
        with card_container():
            st.write("Card content rendered here with dual-mode styling.")

    # 7. Workflow Progression Section
    with section_container("next_section"):
        st.subheader("🏁 Next Workflow Step")
        st.caption("Review complete. Proceed to the next analytical phase.")
        col_info, col_btn = st.columns([2, 1])
        with col_info:
            st.info("ℹ️ Next step will generate validated export packages.")
        with col_btn:
            if st.button("🚀 Proceed to Exports ➡️", type="primary", use_container_width=True):
                advance_workflow_stage(WorkflowStage.PROCESSED)
                st.switch_page("ui/exports.py")

    # 8. Governance Footer
    st.markdown(footer_html(), unsafe_allow_html=True)


render_example_page()
```

---

## 7. Hard DOs and DON'Ts

### DO
1. **DO** call `inject_theme()` exactly once at the top of each page render function.
2. **DO** import all color tokens from `core/theme_tokens.py`.
3. **DO** scope custom CSS with `section_container("key")` and `.st-key-<key>`.
4. **DO** use `escape_text()` or `html.escape()` for any dynamic string rendered inside HTML.
5. **DO** apply `apply_chart_theme(fig, ...)` to every Plotly figure before displaying.
6. **DO** use KRCS Green (`#00a74e` / `#0a853e`) for all positive actions and progress bars.
7. **DO** verify in both Light Mode and Dark Mode before completing any task.

### DON'T
1. **DON'T** hard-code hex colors (`#[0-9a-fA-F]{3,8}`) anywhere outside `core/theme_tokens.py`.
2. **DON'T** use Blue, Violet, or Amber anywhere in UI or charts.
3. **DON'T** perform business calculations, dataframe aggregations, or formulas in `ui/` (Master Brief §11).
4. **DON'T** draw, mimic, or approximate the Red Cross or Red Crescent emblem. Only use abstract SVG geometry.
5. **DON'T** rely on red vs. green alone to convey information. Always include text labels, icons, or secondary cues.
6. **DON'T** remove or rename existing widget keys, element IDs, or `st.session_state` keys.
7. **DON'T** add new third-party dependencies.

---

## 8. Known Pitfalls & Historical Solutions

1. **Raw HTML Blocks Rendering on Screen:**
   - *Cause:* Passing indented multi-line HTML strings with 4 leading spaces caused Markdown parsers to interpret them as `<pre><code>`.
   - *Fix:* Stripped leading indentation in `ui/theme.py::hero_html` (L1478) and used `textwrap.dedent()`.
2. **Washed-Out White Alert Containers in Dark Mode:**
   - *Cause:* Streamlit's inner Emotion container `[data-testid="stAlertContainer"]` had default light backgrounds that leaked through.
   - *Fix:* Enforced `[data-testid="stAlertContainer"] { background: transparent !important; }` in `ui/theme.py::_DARK_THEME_CSS` (L1043).
3. **Light Mode Primary Button Text Contrast:**
   - *Cause:* Buttons at rest used white text on pale green backgrounds, failing WCAG AA (3.16:1).
   - *Fix:* Mandated bold black text (`#151413`) on subtle green surface at rest (17.10:1), and Green-700 (`#0a853e`) on hover with white text (4.73:1) in `ui/theme.py::_THEME_CSS` (L608-L660).
4. **Metric Delta Badges Blinding in Dark Mode:**
   - *Cause:* BaseWeb delta pill container defaulted to white background.
   - *Fix:* Styled `[data-testid="stMetricDelta"]` in `ui/theme.py::_DARK_THEME_CSS` (L990) with semi-transparent surfaces and green/red text accents.
5. **Python f-string Literal Brace Syntax Error:**
   - *Cause:* Single curly braces `{` and `}` in CSS strings within Python f-strings caused `NameError`.
   - *Fix:* Escaped all literal CSS braces as `{{` and `}}` in `ui/theme.py`.

---

## 9. Verification & Guardrail Tooling

The repository provides automated scripts to guarantee 100% theme compliance:

```bash
# 1. Run the static hex token & contrast audit
python scripts/check_theme.py

# 2. Run the headless dual-mode smoke test
python scripts/smoke_test_theme.py

# 3. Run full unit test suite
pytest tests/unit/test_ui.py tests/unit/test_visualizations.py

# 4. Verify bytecode compilation across all modules
python -m compileall -q .
```

---

## 10. Limitations & Supported Environments

* **Supported Streamlit Versions:** Minimum version 1.35.0 (Running in production on Streamlit 1.67.0).
* **Container Fallbacks:** Keyed containers in `ui/theme.py::section_container` (L1412) fall back to plain `st.container()` if `key` is unsupported.
* **Canvas Grid Limits:** Glide Data Grid (`st.dataframe`) cell rendering cannot be intercepted via DOM CSS. Grid theme styling is managed through `.streamlit/config.toml`.
