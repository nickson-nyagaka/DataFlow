"""Tests for Power BI Desktop (.pbix) resolution, security guards, and UI launchers."""

from __future__ import annotations

import ast
import os
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from core.config_models import PowerBISettings
from core.powerbi import (
    DashboardLaunchResult,
    open_powerbi_dashboard,
    resolve_dashboard_pbix_path,
    validate_dashboard_pbix_setting,
)

_ROOT = Path(__file__).resolve().parents[2]


def test_core_powerbi_dashboard_has_zero_streamlit_imports() -> None:
    """Enforce AGENTS.md architecture rule: core/powerbi must never import Streamlit."""
    src = (_ROOT / "core" / "powerbi" / "dashboard.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert not alias.name.startswith("streamlit")
        elif isinstance(node, ast.ImportFrom):
            assert not (node.module or "").startswith("streamlit")


def test_resolves_real_root_pbix_dashboard() -> None:
    """Default project settings resolve the real root KPI DASHBOARD.pbix file."""
    resolution = resolve_dashboard_pbix_path(settings_path=_ROOT / "config" / "settings.yaml")
    assert resolution.exists is True
    assert resolution.pbix_path == (_ROOT / "KPI DASHBOARD.pbix").resolve()
    assert resolution.source in {"configured", "root_default"}
    assert resolution.size_bytes and resolution.size_bytes > 0


def test_auto_discovers_root_pbix_and_ignores_reference_dir(tmp_path: Path) -> None:
    """When unconfigured, auto-discovery finds *.pbix only in root and never descends into subdirs."""
    ref_dir = tmp_path / "reference"
    ref_dir.mkdir()
    (ref_dir / "KPI DASHBOARD.pbix").write_bytes(b"ref_only")

    missing = resolve_dashboard_pbix_path(
        powerbi_settings=PowerBISettings(dashboard_pbix_path=None),
        project_root=tmp_path,
    )
    assert missing.exists is False
    assert missing.source == "missing"

    root_custom = tmp_path / "CustomReport.pbix"
    root_custom.write_bytes(b"custom_pbix_bytes")
    discovered = resolve_dashboard_pbix_path(
        powerbi_settings=PowerBISettings(dashboard_pbix_path=None),
        project_root=tmp_path,
    )
    assert discovered.exists is True
    assert discovered.source == "root_discovered"
    assert discovered.pbix_path == root_custom.resolve()


def test_rejects_disallowed_file_extensions(tmp_path: Path) -> None:
    """Executables/scripts must never be accepted or launched via Power BI settings."""
    evil_bat = tmp_path / "launch_me.bat"
    evil_bat.write_text("@echo off\n", encoding="utf-8")

    is_valid, _, err = validate_dashboard_pbix_setting(str(evil_bat), project_root=tmp_path)
    assert is_valid is False
    assert ".pbix" in err

    res = resolve_dashboard_pbix_path(
        powerbi_settings=PowerBISettings(dashboard_pbix_path="launch_me.bat"),
        project_root=tmp_path,
    )
    assert res.exists is False
    assert res.source == "invalid_extension"

    launched: list[str] = []
    outcome = open_powerbi_dashboard(pbix_path=evil_bat, starter=launched.append)
    assert outcome.launched is False
    assert launched == []


def test_open_powerbi_dashboard_invokes_starter_cleanly(tmp_path: Path) -> None:
    """Valid .pbix launches via starter callback and returns refresh instructions."""
    pbix = tmp_path / "KPI DASHBOARD.pbix"
    pbix.write_bytes(b"PBIX_HEADER")

    launched_targets: list[str] = []
    res = open_powerbi_dashboard(
        powerbi_settings=PowerBISettings(dashboard_pbix_path="KPI DASHBOARD.pbix"),
        project_root=tmp_path,
        starter=launched_targets.append,
    )
    assert res.launched is True
    assert res.pbix_path == pbix.resolve()
    assert launched_targets == [str(pbix.resolve())]
    assert "Refresh" in res.message


def test_open_powerbi_dashboard_handles_os_errors_and_non_windows(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Missing file association (WinError 1155) and non-Windows hosts fail gracefully."""
    pbix = tmp_path / "KPI DASHBOARD.pbix"
    pbix.write_bytes(b"PBIX_HEADER")

    def _raise_no_assoc(_path: str) -> None:
        err = OSError("No application is associated")
        err.winerror = 1155  # type: ignore[attr-defined]
        raise err

    assoc_res = open_powerbi_dashboard(pbix_path=pbix, starter=_raise_no_assoc)
    assert assoc_res.launched is False
    assert assoc_res.error is not None and ".pbix" in assoc_res.error

    monkeypatch.setattr("core.powerbi.dashboard.sys.platform", "linux")
    monkeypatch.delattr(os, "startfile", raising=False)
    linux_res = open_powerbi_dashboard(pbix_path=pbix)
    assert linux_res.launched is False
    assert "Windows" in linux_res.message


def test_gateway_app_and_configuration_render_open_powerbi_button(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Gateway, app.py sidebar, and Configuration expose Open Power BI Dashboard controls cleanly."""
    launched_paths: list[str] = []

    def _fake_open_dashboard(**kwargs) -> DashboardLaunchResult:
        p = Path(kwargs.get("pbix_path") or (_ROOT / "KPI DASHBOARD.pbix"))
        launched_paths.append(str(p))
        return DashboardLaunchResult(
            launched=True,
            pbix_path=p,
            message=f"Opened '{p.name}' in Power BI Desktop.",
        )

    monkeypatch.setattr("ui.powerbi_widgets.open_powerbi_dashboard", _fake_open_dashboard)

    # 1. Gateway (launcher.py)
    at_launcher = AppTest.from_file(str(_ROOT / "launcher.py"), default_timeout=20)
    at_launcher.run()
    assert not at_launcher.exception
    gateway_btns = [b for b in at_launcher.button if "Open Power BI Dashboard" in b.label]
    assert len(gateway_btns) == 1
    assert not gateway_btns[0].disabled
    gateway_btns[0].click().run()
    assert not at_launcher.exception
    assert len(launched_paths) == 1
    assert Path(launched_paths[0]).name == "KPI DASHBOARD.pbix"
    assert any("Opened 'KPI DASHBOARD.pbix'" in s.value for s in at_launcher.success)

    # 2. Standalone app.py sidebar
    at_app = AppTest.from_file(str(_ROOT / "app.py"), default_timeout=20)
    at_app.run()
    assert not at_app.exception
    sidebar_btns = [b for b in at_app.sidebar.button if "Open Power BI Dashboard" in b.label]
    assert len(sidebar_btns) == 1
    assert not sidebar_btns[0].disabled

    # 3. Configuration page (includes PBIX path text input and test launch button)
    at_cfg = AppTest.from_file(str(_ROOT / "ui" / "configuration.py"), default_timeout=20)
    at_cfg.run()
    assert not at_cfg.exception
    assert any("Power BI Dashboard Workbook" in t.label for t in at_cfg.text_input)
    assert any("Open Power BI Dashboard" in b.label for b in at_cfg.button)
