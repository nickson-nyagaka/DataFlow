#!/usr/bin/env python3
"""DATAFLOW Theme & Design System Guardrail Script.

Validates that:
1. All color tokens and hex strings are strictly defined in core/theme_tokens.py.
   Zero literal hex colors (#[0-9a-fA-F]{3,8}) are allowed in ui/ or analytics/visualizations/.
2. Relative luminance and contrast ratios for all core text/surface pairings exceed
   WCAG 2.1 AA requirement (>= 4.5:1) in both Light and Dark modes.

Usage:
    python scripts/check_theme.py
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

# Add project root to sys.path
_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from core.theme_tokens import (
    ALERT_DARK_ERROR_BG,
    ALERT_DARK_INFO_BG,
    ALERT_DARK_SUCCESS_BG,
    ALERT_DARK_TEXT,
    ALERT_DARK_WARNING_BG,
    ALERT_LIGHT_ERROR_BG,
    ALERT_LIGHT_INFO_BG,
    ALERT_LIGHT_SUCCESS_BG,
    ALERT_LIGHT_TEXT,
    ALERT_LIGHT_WARNING_BG,
    CHARCOAL_100,
    CHARCOAL_400,
    CHARCOAL_500,
    CHARCOAL_600,
    CHARCOAL_800,
    CHARCOAL_900,
    COLOR_BUTTON_HOVER_BG,
    COLOR_DELTA_NEGATIVE_LIGHT,
    COLOR_DELTA_POSITIVE_LIGHT,
    COLOR_TEXT_DANGER_DARK,
    COLOR_TEXT_SUCCESS_DARK,
    GREEN_100,
    GREEN_700,
    GREEN_800,
    RED_50,
    RED_700,
    WHITE,
)


def _srgb_to_lin(val: int) -> float:
    v = val / 255.0
    return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4


def _luminance(hex_str: str) -> float:
    h = hex_str.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    r = int(h[0:2], 16)
    g = int(h[2:4], 16)
    b = int(h[4:6], 16)
    return 0.2126 * _srgb_to_lin(r) + 0.7152 * _srgb_to_lin(g) + 0.0722 * _srgb_to_lin(b)


def contrast_ratio(hex1: str, hex2: str) -> float:
    l1 = _luminance(hex1)
    l2 = _luminance(hex2)
    return (max(l1, l2) + 0.05) / (min(l1, l2) + 0.05)


def check_no_inline_hex(root_dir: Path) -> list[str]:
    """Scans presentation directories to ensure zero hex codes exist outside theme_tokens.py."""
    violations: list[str] = []
    target_dirs = [root_dir / "ui", root_dir / "analytics" / "visualizations", root_dir / "AYP"]
    hex_pattern = re.compile(r"#[0-9a-fA-F]{3,8}")

    for tdir in target_dirs:
        if not tdir.exists():
            continue
        for py_file in tdir.rglob("*.py"):
            with open(py_file, "r", encoding="utf-8") as f:
                for line_num, line in enumerate(f, start=1):
                    # Skip comments that do not contain styling
                    clean_line = line.strip()
                    matches = hex_pattern.findall(clean_line)
                    if matches:
                        violations.append(
                            f"{py_file.relative_to(root_dir)}:{line_num} -> Found {matches} in: {clean_line}"
                        )
    return violations


def check_contrast_ratios() -> list[str]:
    """Validates that all essential text/surface pairings exceed WCAG AA 4.5:1."""
    failures: list[str] = []
    test_pairs = [
        ("Light Mode Body Text on Canvas", CHARCOAL_900, WHITE, 4.5),
        ("Light Mode Muted Text on Canvas", CHARCOAL_500, WHITE, 4.5),
        ("Light Mode Secondary Text on Canvas", CHARCOAL_600, WHITE, 4.5),
        ("Light Mode Button Hover (White on Green 700)", WHITE, GREEN_700, 4.5),
        ("Light Mode Button Active (White on Green 800)", WHITE, GREEN_800, 4.5),
        ("Light Mode Positive Delta on Tint", COLOR_DELTA_POSITIVE_LIGHT, GREEN_100, 4.5),
        ("Light Mode Negative Delta on Tint", COLOR_DELTA_NEGATIVE_LIGHT, RED_50, 4.5),
        ("Light Mode Info Alert Text on Info Surface", ALERT_LIGHT_TEXT, ALERT_LIGHT_INFO_BG, 4.5),
        ("Light Mode Warning Alert Text on Warning Surface", ALERT_LIGHT_TEXT, ALERT_LIGHT_WARNING_BG, 4.5),
        ("Light Mode Success Alert Text on Success Surface", ALERT_LIGHT_TEXT, ALERT_LIGHT_SUCCESS_BG, 4.5),
        ("Light Mode Error Alert Text on Error Surface", ALERT_LIGHT_TEXT, ALERT_LIGHT_ERROR_BG, 4.5),
        ("Dark Mode Body Text on Canvas", CHARCOAL_100, CHARCOAL_900, 4.5),
        ("Dark Mode Card Text on Card Surface", CHARCOAL_100, CHARCOAL_800, 4.5),
        ("Dark Mode Muted Text on Canvas", CHARCOAL_400, CHARCOAL_900, 4.5),
        ("Dark Mode Positive Delta on Dark Card", COLOR_TEXT_SUCCESS_DARK, CHARCOAL_800, 4.5),
        ("Dark Mode Negative Delta on Dark Card", COLOR_TEXT_DANGER_DARK, CHARCOAL_800, 4.5),
        ("Dark Mode Info Alert Text on Info Surface", ALERT_DARK_TEXT, ALERT_DARK_INFO_BG, 4.5),
        ("Dark Mode Warning Alert Text on Warning Surface", ALERT_DARK_TEXT, ALERT_DARK_WARNING_BG, 4.5),
        ("Dark Mode Success Alert Text on Success Surface", ALERT_DARK_TEXT, ALERT_DARK_SUCCESS_BG, 4.5),
        ("Dark Mode Error Alert Text on Error Surface", ALERT_DARK_TEXT, ALERT_DARK_ERROR_BG, 4.5),
    ]

    for label, fg, bg, threshold in test_pairs:
        ratio = contrast_ratio(fg, bg)
        if ratio < threshold:
            failures.append(
                f"CONTRAST FAILURE: {label} ({fg} on {bg}) = {ratio:.2f}:1 (Required >= {threshold}:1)"
            )
        else:
            print(f"  [OK] {label:50} -> {ratio:5.2f}:1 (>= {threshold}:1)")
    return failures


def main() -> int:
    print("=====================================================================")
    print("DATAFLOW DESIGN SYSTEM & THEME TOKENS AUDIT")
    print("=====================================================================")

    print("\n1. Scanning for unmanaged hex codes outside core/theme_tokens.py...")
    hex_violations = check_no_inline_hex(_ROOT)
    if hex_violations:
        print(f"  [FAIL] Found {len(hex_violations)} unmanaged inline hex colors:")
        for v in hex_violations:
            print(f"    - {v}")
    else:
        print("  [PASS] Zero inline hex codes found outside core/theme_tokens.py.")

    print("\n2. Checking WCAG 2.1 AA Contrast Ratios (Threshold: >= 4.5:1)...")
    contrast_violations = check_contrast_ratios()
    if contrast_violations:
        print(f"  [FAIL] Found {len(contrast_violations)} contrast ratio violations:")
        for v in contrast_violations:
            print(f"    - {v}")
    else:
        print("  [PASS] All evaluated text/surface pairs exceed WCAG AA 4.5:1.")

    print("\n---------------------------------------------------------------------")
    if hex_violations or contrast_violations:
        print("RESULT: THEME AUDIT FAILED.")
        return 1

    print("RESULT: THEME AUDIT PASSED (100% COMPLIANT).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
