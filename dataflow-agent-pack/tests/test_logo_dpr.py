"""Playwright DPR and Color Scheme Verification Test for KRCS Navbar Logo.

Validates:
1. Device scale factors: 1x, 2x, 3x.
2. Color schemes: Light and Dark.
3. Screenshots .krcs-navbar-brand to logo_{scheme}_{dpr}x.png.
4. Verifies deploy button is completely hidden.
"""

from pathlib import Path
import pytest
from playwright.sync_api import sync_playwright

OUTPUT_DIR = Path("runtime/tests/dpr")
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
APP_URL = "http://127.0.0.1:8501"


@pytest.mark.parametrize("color_scheme", ["light", "dark"])
@pytest.mark.parametrize("dpr", [1, 2, 3])
def test_krcs_logo_dpr_and_theme(color_scheme: str, dpr: int):
    """Verifies that .krcs-navbar-brand renders crisp SVG at specified scale and theme."""
    with sync_playwright() as p:
        # Launch browser (prefer installed chromium, fallback to msedge if needed)
        try:
            browser = p.chromium.launch(headless=True)
        except Exception:
            browser = p.chromium.launch(channel="msedge", headless=True)

        context = browser.new_context(
            viewport={"width": 1280, "height": 800},
            device_scale_factor=dpr,
            color_scheme=color_scheme,
        )
        page = context.new_page()

        try:
            page.goto(APP_URL, wait_until="networkidle", timeout=15000)
        except Exception:
            # If server not running on 8501, try with domcontentloaded
            page.goto(APP_URL, wait_until="domcontentloaded", timeout=15000)

        # 1. Wait for navbar brand container
        logo_el = page.locator(".krcs-navbar-brand")
        logo_el.wait_for(state="visible", timeout=10000)

        # 1b. Switch theme if needed
        if color_scheme == "dark":
            dark_toggle = page.locator('button:has-text("Dark Mode")')
            if dark_toggle.count() > 0:
                dark_toggle.first.click()
                page.wait_for_timeout(1000)
                logo_el.wait_for(state="visible", timeout=10000)
        else:
            light_toggle = page.locator('button:has-text("Light Mode")')
            if light_toggle.count() > 0:
                light_toggle.first.click()
                page.wait_for_timeout(1000)
                logo_el.wait_for(state="visible", timeout=10000)

        # 2. Assert Deploy button is hidden across versions
        deploy_btn = page.locator(".stDeployButton, [data-testid='stAppDeployButton'], [data-testid='stDeployButton']")
        assert not deploy_btn.is_visible() or deploy_btn.count() == 0, "Deploy button must be hidden"

        # 3. Assert SVG element properties
        svg_el = page.locator(".krcs-navbar-brand .krcs-logo")
        assert svg_el.is_visible(), "KRCS SVG logo must be visible"

        # 4. Save screenshot of the logo container
        out_file = OUTPUT_DIR / f"logo_{color_scheme}_{dpr}x.png"
        logo_el.screenshot(path=str(out_file))

        # Also save to current directory per specification
        root_out = Path(f"logo_{color_scheme}_{dpr}x.png")
        logo_el.screenshot(path=str(root_out))

        assert out_file.exists() and out_file.stat().st_size > 0

        context.close()
        browser.close()
