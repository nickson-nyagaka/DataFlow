# DataFlow Design System & Theming Rule — Kenya Red Cross Society (KRCS) Palette

Apply to EVERY Streamlit page, widget, and chart in this repository.
The complete developer reference and architectural manual is documented in `docs/THEMING.md`.
`docs/THEMING.md` is AUTHORITATIVE. Before creating or modifying any UI component, read it.
Any change to theme code, tokens, CSS, or helpers MUST update `docs/THEMING.md` in the same task.

## 1. Quick Task Index
- New Page: See `docs/THEMING.md §6` (Canonical Page Boilerplate Skeleton).
- New Section / Container: See `docs/THEMING.md §4.2` (Keyed Section & Card Containers).
- New Metric KPI Card: See `docs/THEMING.md §4.3` (Metric Cards with Scoped Stripes).
- New Chart: See `docs/THEMING.md §5` (Plotly 'krcs' Template & Chart Builders).
- New Alert / Notice: See `docs/THEMING.md §4.5` (Dual-Mode Semantic Alerts).
- Colors & Tokens: See `docs/THEMING.md §2` (Palette Tokens & WCAG AA Ratios). NEVER hard-code colors.

## 2. Core Theming Laws
1. PALETTE RESTRICTIONS: Pure KRCS Palette (Charcoal, Red, Rose, Green, Black, White). ZERO Blue, ZERO Violet, ZERO Amber. Rose-400 replaces amber. All tokens defined in `core/theme_tokens.py`.
2. BUTTONS & ACTIONS: All action and primary buttons are KRCS GREEN (`#00a74e` / `#0a853e`), NOT red. Red is reserved strictly for destructive actions, clinical positives, or critical errors.
3. LIGHT MODE BUTTON CONTRAST: Light mode buttons must have bold black text (`#151413`) on subtle green surface at rest (17.10:1), smoothly transitioning to Green-700 (`#0a853e`) with pure white text on hover (4.73:1).
4. EXPLICIT LIGHT-MODE ALERTS: Never allow default Streamlit blue or yellow alert surfaces. Info uses `#eef9f2`, Warning uses `#f9e4e4` (Rose), Success uses `#ddfce2`, and Error uses `#fef2f1`, all with `#151413` text (>= 15:1 contrast).
5. DARK MODE SURFACES: Dark mode alerts use high-contrast surfaces (`#17281d`, `#2b181a`, `#142a1b`, `#331517`) with `#f5f5f3` text and colored accent stripes. Inner Emotion container backgrounds must stay `transparent !important`.
6. TRANSPARENT PLOTLY CHARTS: All Plotly charts must use `template="krcs"` with transparent paper and plot backgrounds (`rgba(0,0,0,0)`), standard font stack, and alpha gridlines (`rgba(128,128,128,0.20)`).
7. SINGLE INJECTION PROTOCOL: Call `inject_theme()` exactly ONCE per page render function at the very top before any widgets render. For section-specific styles, pass `extra_css` or call `inject_scoped_css()`.

## 3. Hard Constraints
- Presentation layer only. NO analytical calculations, groupby, or formulas in `ui/` (Master Brief §11, decisions D-040/D-041). Display formatting is fine.
- Do NOT draw or imitate the Red Cross / Red Crescent emblem. Abstract geometric shapes only. If an approved logo exists, load it from a file.
- Escape all user and dynamic text rendered inside HTML strings using `escape_text()` or `html.escape()`.
- Colour-blind safety: Red vs. green must never be the ONLY differentiator. Always add text labels, icons, or secondary visual cues.
- Do NOT remove or rename any existing element, widget key, session-state key, function, or import. Restyle only.
- Scope CSS with keyed containers (`section_container(key)`) and fall back gracefully on Streamlit < 1.39 (`try/except TypeError`).
- No new third-party dependencies.

## 4. Mandatory New-Feature Checklist
Before completing ANY UI task, the agent must verify:
- [ ] Theme injected once at the top of the page render function via `inject_theme()`.
- [ ] Containers scoped with `section_container("key")` or `card_container()`.
- [ ] Tested in BOTH Light Mode and Dark Mode via sidebar toggle (`☀️ / 🌙`).
- [ ] Contrast verified $\ge 4.5:1$ (WCAG AA) for all text and badges in both modes.
- [ ] Buttons use KRCS Green actions with high-contrast text (`#151413` at rest, `#ffffff` on hover).
- [ ] Plotly charts use `template="krcs"` and `apply_chart_theme(fig, ...)`.
- [ ] No hardcoded hex values outside `core/theme_tokens.py`.
- [ ] Run `python scripts/check_theme.py` -> 0 violations.
- [ ] Run `python scripts/smoke_test_theme.py` -> 0 violations.
- [ ] `compileall` and `pytest` pass with 0 errors.

## 5. Multi-Module Boundary Isolation
- **Strict Isolation:** Standalone population modules (such as `AYP/`) must reside in their own top-level directory and maintain complete operational independence from Key Populations (`KP`).
- **Read-Only Allow-List:** Non-KP modules may import ONLY shared visual design assets and enums: `core/theme_tokens.py`, `ui/theme.py`, `analytics/visualizations/theme.py`, and `core/workflow_manager.py` (`WorkflowStage`).
- **Zero Pollution:** Never import KP data cleaning, validation, runner, ingestion, or reporting modules into another population module. Reimplement utilities locally if needed.
- **Session State Isolation:** All non-KP session state keys must be prefixed (e.g. `ayp_*`). Switching modules resets and purges uncommitted module session data.
- **Entrypoints:** `app.py` remains the pure standalone entrypoint for Key Populations. `launcher.py` provides the multi-module chooser at the repository root.

http://127.0.0.1:8501
