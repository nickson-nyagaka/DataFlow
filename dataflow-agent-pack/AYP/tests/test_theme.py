"""Theme token compliance test for AYP module."""

from pathlib import Path
import re


def test_no_inline_hex_in_ayp():
    ayp_root = Path(__file__).resolve().parent.parent
    hex_pattern = re.compile(r"#[0-9a-fA-F]{3,8}")
    violations = []

    # Exclude openpyxl color hex literals in exporters (standard openpyxl hex strings like '00B050')
    # but ensure no '#...' hex codes exist in ui/ or analytics/
    for py_file in (ayp_root / "ui").rglob("*.py"):
        with open(py_file, "r", encoding="utf-8") as f:
            for line_num, line in enumerate(f, start=1):
                clean_line = line.strip()
                matches = hex_pattern.findall(clean_line)
                if matches:
                    violations.append(f"{py_file.name}:{line_num} -> Found {matches} in: {clean_line}")

    for py_file in (ayp_root / "analytics").rglob("*.py"):
        with open(py_file, "r", encoding="utf-8") as f:
            for line_num, line in enumerate(f, start=1):
                clean_line = line.strip()
                matches = hex_pattern.findall(clean_line)
                if matches:
                    violations.append(f"{py_file.name}:{line_num} -> Found {matches} in: {clean_line}")

    assert not violations, f"Literal hex codes found in AYP presentation files:\n" + "\n".join(violations)
