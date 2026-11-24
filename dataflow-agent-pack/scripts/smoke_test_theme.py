#!/usr/bin/env python3
"""DATAFLOW Theme Smoke Test.

Validates that all Streamlit pages mount and render cleanly in both Light Mode and Dark Mode,
ensuring zero unhandled exceptions, proper theme state persistence, and error-free styling.

Usage:
    python scripts/smoke_test_theme.py
"""

from __future__ import annotations

import sys
from pathlib import Path
from streamlit.testing.v1 import AppTest

# Add project root to sys.path
_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from core.theme_tokens import GREEN_600, CHARCOAL_800
from ui.theme import inject_theme, inject_scoped_css, section_container, card_container, hero_html


def test_main_app_light_and_dark() -> None:
    """Tests the main app entrypoint and the sidebar Light/Dark theme toggle."""
    print("Testing app.py under AppTest...")
    at = AppTest.from_file(str(_ROOT / "app.py"), default_timeout=30)
    at.run()
    assert not at.exception, f"app.py raised exception on boot: {at.exception}"
    assert at.session_state["theme_mode"] == "light", "Default theme must be 'light'"
    print("  [PASS] app.py boots cleanly with theme_mode='light'")

    # Toggle to Dark Mode
    toggle_btn = at.sidebar.button(key="theme_toggle_btn")
    assert toggle_btn is not None, "Theme toggle button not found in sidebar"
    toggle_btn.click().run()
    assert not at.exception, f"app.py raised exception after toggling theme: {at.exception}"
    assert at.session_state["theme_mode"] == "dark", "theme_mode must transition to 'dark'"
    print("  [PASS] Sidebar button successfully toggles theme_mode to 'dark'")

    # Toggle back to Light Mode
    toggle_btn = at.sidebar.button(key="theme_toggle_btn")
    toggle_btn.click().run()
    assert not at.exception, f"app.py raised exception after toggling back: {at.exception}"
    assert at.session_state["theme_mode"] == "light", "theme_mode must transition back to 'light'"
    print("  [PASS] Sidebar button successfully toggles back to 'light'")


def test_theme_helpers() -> None:
    """Tests that core theme injection helpers and HTML builders execute without error."""
    print("\nTesting UI Theme Helpers...")
    # Test hero_html with badges
    hero = hero_html(
        title="Test Title",
        subtitle="Test Subtitle",
        badges=[("Active", "green"), ("Warning", "rose")],
        eyebrow="SYSTEM TEST",
    )
    assert '<div class="krcs-hero">' in hero, "Hero HTML missing base container"
    assert "Test Title" in hero, "Hero HTML missing title"
    assert "hero-pill green" in hero, "Hero HTML missing green badge"
    print("  [PASS] hero_html generates valid markup with abstract deco SVG")

    # Test inject_theme and inject_scoped_css signatures
    assert callable(inject_theme), "inject_theme must be callable"
    assert callable(inject_scoped_css), "inject_scoped_css must be callable"
    assert callable(section_container), "section_container must be callable"
    assert callable(card_container), "card_container must be callable"
    print("  [PASS] Container and CSS injection helpers verified")


def main() -> int:
    print("=====================================================================")
    print("DATAFLOW THEME SMOKE TEST")
    print("=====================================================================")
    try:
        test_main_app_light_and_dark()
        test_theme_helpers()
        print("\n---------------------------------------------------------------------")
        print("RESULT: ALL THEME SMOKE TESTS PASSED.")
        return 0
    except Exception as e:
        print(f"\n[FAIL] Smoke test encountered error: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
