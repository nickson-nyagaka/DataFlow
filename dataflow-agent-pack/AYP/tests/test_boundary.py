"""AST Import-Boundary Guardrail Test.

Enforces that NO file under AYP/ imports from KP modules outside the explicit allow-list.
"""

import ast
from pathlib import Path

ALLOW_LIST = {
    "core.theme_tokens",
    "ui.theme",
    "analytics.visualizations.theme",
    "core.workflow_manager",
}

PROHIBITED_PREFIXES = (
    "core.cleaning",
    "core.validation",
    "core.runner",
    "core.template_validator",
    "core.template_schema",
    "core.ingestion",
    "core.config_models",
    "analytics.engine",
    "analytics.display_summary",
    "reporting.package_builder",
    "ui.upload",
    "ui.processing",
    "ui.data_quality",
    "ui.dashboard",
    "ui.analytics",
    "ui.exports",
    "ui.session",
)


def test_ayp_import_boundaries():
    ayp_root = Path(__file__).resolve().parent.parent
    violations = []

    for py_file in ayp_root.rglob("*.py"):
        if "tests" in py_file.parts:
            continue
        with open(py_file, "r", encoding="utf-8") as f:
            try:
                tree = ast.parse(f.read(), filename=str(py_file))
            except Exception as e:
                violations.append(f"Failed to parse {py_file.name}: {e}")
                continue

        for node in ast.walk(tree):
            # Check 'import foo'
            if isinstance(node, ast.Import):
                for alias in node.names:
                    name = alias.name
                    for prohibited in PROHIBITED_PREFIXES:
                        if name == prohibited or name.startswith(prohibited + "."):
                            violations.append(f"{py_file.relative_to(ayp_root)}: illegal import '{name}'")

            # Check 'from foo import bar'
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                for prohibited in PROHIBITED_PREFIXES:
                    if mod == prohibited or mod.startswith(prohibited + "."):
                        violations.append(f"{py_file.relative_to(ayp_root)}: illegal 'from {mod} import ...'")

    assert not violations, f"Import boundary violations found in AYP:\n" + "\n".join(violations)
