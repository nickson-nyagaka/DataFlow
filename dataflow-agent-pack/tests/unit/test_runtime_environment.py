"""Tests for DATAFLOW runtime environment detection and Power BI gating."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from core.environment import (
    ENV_VAR_NAME,
    DataFlowEnvironment,
    get_dataflow_environment,
    get_environment_diagnostics,
    is_cloud_environment,
    is_local_environment,
)
from core.powerbi import is_desktop_launch_supported

_ROOT = Path(__file__).resolve().parents[2]


def test_env_var_local_and_cloud(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(ENV_VAR_NAME, "local")
    assert get_dataflow_environment() is DataFlowEnvironment.LOCAL
    assert is_local_environment() is True
    assert is_cloud_environment() is False

    monkeypatch.setenv(ENV_VAR_NAME, "CLOUD")
    assert get_dataflow_environment() is DataFlowEnvironment.CLOUD
    assert is_cloud_environment() is True
    assert is_local_environment() is False


def _cfg_app() -> AppTest:
    return AppTest.from_file(
        str(_ROOT / "ui" / "configuration.py"), default_timeout=30
    )


def test_platform_default_windows_is_local(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv(ENV_VAR_NAME, raising=False)
    monkeypatch.setattr(sys, "platform", "win32")
    assert get_dataflow_environment() is DataFlowEnvironment.LOCAL


def test_platform_default_linux_is_cloud(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv(ENV_VAR_NAME, raising=False)
    monkeypatch.setattr(sys, "platform", "linux")
    assert get_dataflow_environment() is DataFlowEnvironment.CLOUD


def test_unknown_env_value_falls_back_to_platform(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A typo in DATAFLOW_ENV must never break an existing deployment."""
    monkeypatch.setenv(ENV_VAR_NAME, "prod")
    monkeypatch.setattr(sys, "platform", "linux")
    assert get_dataflow_environment() is DataFlowEnvironment.CLOUD
    monkeypatch.setattr(sys, "platform", "win32")
    assert get_dataflow_environment() is DataFlowEnvironment.LOCAL


def test_environment_diagnostics_reports_source(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(ENV_VAR_NAME, "cloud")
    diag = get_environment_diagnostics()
    assert diag["environment"] == "cloud"
    assert diag["source"] == f"env:{ENV_VAR_NAME}"

    monkeypatch.delenv(ENV_VAR_NAME, raising=False)
    diag = get_environment_diagnostics()
    assert diag["source"] == "platform_default"


def test_desktop_launch_requires_local_env_and_windows(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv(ENV_VAR_NAME, raising=False)
    monkeypatch.setattr(sys, "platform", "win32")
    assert is_desktop_launch_supported() is True

    # Cloud override on Windows still disables desktop launch.
    monkeypatch.setenv(ENV_VAR_NAME, "cloud")
    assert is_desktop_launch_supported() is False

    # Local override on Linux cannot launch desktop either.
    monkeypatch.setenv(ENV_VAR_NAME, "local")
    monkeypatch.setattr(sys, "platform", "linux")
    assert is_desktop_launch_supported() is False


def test_cloud_env_hides_powerbi_management_on_configuration_page(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """DATAFLOW_ENV=cloud must remove PBIX/OneDrive management controls."""
    monkeypatch.setenv(ENV_VAR_NAME, "cloud")
    at = _cfg_app()
    at.run()
    assert not at.exception
    subs = [s.value or "" for s in at.subheader]
    assert not any("Power BI Integration" in s for s in subs)
    assert not any("Power BI Dashboard Targets" in s for s in subs)
    assert not any("Publish" in b.label for b in at.button)


def test_local_env_keeps_powerbi_management_on_configuration_page(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(ENV_VAR_NAME, "local")
    at = _cfg_app()
    at.run()
    assert not at.exception
    assert any("Power BI Integration" in (s.value or "") for s in at.subheader)


def test_cloud_env_gateway_shows_view_only_card(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Launcher gateway must not offer desktop launch or publish controls."""
    monkeypatch.setenv(ENV_VAR_NAME, "cloud")
    at = AppTest.from_file(str(_ROOT / "launcher.py"), default_timeout=30)
    at.run()
    assert not at.exception
    all_labels = [b.label for b in at.button]
    all_labels += [b.label for b in at.sidebar.button]
    assert not any("Open Power BI Dashboard" in label for label in all_labels)
    assert not any("Publish" in label for label in all_labels)


def test_configuration_page_resolves_config_from_repo_root_cwd(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Regression: Streamlit Cloud runs with cwd=repo root, not package."""
    monkeypatch.chdir(_ROOT.parent)
    at = _cfg_app()
    at.run()
    assert not at.exception
    assert not any("not found" in (w.value or "") for w in at.warning)


def test_secrets_toml_is_git_ignored() -> None:
    """Streamlit secrets must never be committable."""
    for gitignore in (_ROOT / ".gitignore", _ROOT.parent / ".gitignore"):
        if gitignore.exists():
            content = gitignore.read_text(encoding="utf-8")
            assert "secrets.toml" in content
