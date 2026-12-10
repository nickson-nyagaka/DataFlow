"""Tests for Power BI embed URLs and desktop-launch gating."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from core.powerbi import (
    PowerBIEmbedConfig,
    extract_embed_url_from_secrets,
    is_desktop_launch_supported,
    parse_powerbi_embed_url,
    resolve_powerbi_embed_config,
)

_ROOT = Path(__file__).resolve().parents[2]

VALID_EMBED_URL = (
    "https://app.powerbi.com/reportEmbed"
    "?reportId=23cdc952-c62d-4a3f-bfeb-5686dd02a889"
    "&autoAuth=true"
    "&ctid=779f6460-664e-40e7-8cbc-5876f3892899"
    "&actionBarEnabled=true"
)


def test_missing_configuration_is_graceful() -> None:
    """Absent or empty secrets never raise and report a clear diagnostic."""
    secrets_cases = (
        None,
        {},
        {"powerbi": {}},
        {"powerbi": {"embed_url": "   "}},
    )
    for secrets in secrets_cases:
        cfg = resolve_powerbi_embed_config(secrets=secrets)
        assert isinstance(cfg, PowerBIEmbedConfig)
        assert cfg.configured is False
        assert cfg.embed_url is None
        assert cfg.diagnostic


def test_extract_embed_url_from_secrets_mapping() -> None:
    secrets = {"powerbi": {"embed_url": f"  {VALID_EMBED_URL}  "}}
    assert extract_embed_url_from_secrets(secrets) == VALID_EMBED_URL
    wrong_section = {"other": {"embed_url": VALID_EMBED_URL}}
    assert extract_embed_url_from_secrets(wrong_section) is None


def test_valid_embed_url_parses_metadata() -> None:
    cfg = parse_powerbi_embed_url(VALID_EMBED_URL)
    assert cfg.configured is True
    assert cfg.embed_url == VALID_EMBED_URL
    assert cfg.report_id == "23cdc952-c62d-4a3f-bfeb-5686dd02a889"
    assert cfg.tenant_id == "779f6460-664e-40e7-8cbc-5876f3892899"


def test_explicit_embed_url_takes_precedence_over_secrets() -> None:
    cfg = resolve_powerbi_embed_config(
        secrets={"powerbi": {"embed_url": "https://evil.example.com/x"}},
        embed_url=VALID_EMBED_URL,
    )
    assert cfg.configured is True
    assert cfg.embed_url == VALID_EMBED_URL


@pytest.mark.parametrize(
    "bad_url",
    [
        "http://app.powerbi.com/reportEmbed?reportId=x",  # not https
        # foreign host:
        "https://evil.example.com/reportEmbed?reportId=x",
        # not the reportEmbed path:
        "https://app.powerbi.com/groups/abc/reports/abc",
        "javascript:alert(1)",  # script scheme
        "not a url",
    ],
)
def test_rejects_non_powerbi_embed_urls(bad_url: str) -> None:
    cfg = parse_powerbi_embed_url(bad_url)
    assert cfg.configured is False
    assert cfg.embed_url is None
    assert cfg.diagnostic


def test_desktop_launch_support_is_windows_only(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("DATAFLOW_ENV", raising=False)
    monkeypatch.setattr(sys, "platform", "win32")
    assert is_desktop_launch_supported() is True
    monkeypatch.setattr(sys, "platform", "linux")
    assert is_desktop_launch_supported() is False


def test_embedded_dashboard_page_renders_without_exception() -> None:
    """The dashboard page must render cleanly whether or not secrets exist."""
    at = AppTest.from_file(
        str(_ROOT / "ui" / "powerbi_dashboard.py"), default_timeout=30
    )
    at.run()
    assert not at.exception
    # Either the "Open in Power BI" link renders (secrets set) or the
    # graceful configuration warning shows — never a crash.
    has_link = any("Open in Power BI" in b.label for b in at.link_button)
    assert at.warning or has_link


def test_env_var_fallback_when_secrets_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """POWERBI_EMBED_URL covers deployments without secrets configured."""
    monkeypatch.setenv("POWERBI_EMBED_URL", VALID_EMBED_URL)
    cfg = resolve_powerbi_embed_config(secrets=None)
    assert cfg.configured is True
    assert cfg.embed_url == VALID_EMBED_URL


def test_secrets_take_precedence_over_env_var(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("POWERBI_EMBED_URL", "https://evil.example.com/x")
    secrets = {"powerbi": {"embed_url": VALID_EMBED_URL}}
    cfg = resolve_powerbi_embed_config(secrets=secrets)
    assert cfg.configured is True
    assert cfg.embed_url == VALID_EMBED_URL


def test_powerbi_dashboard_page_is_never_locked() -> None:
    """The embedded dashboard must be reachable at every workflow stage."""
    from core.workflow_manager import WorkflowStage, can_access_page

    for stage in WorkflowStage:
        assert can_access_page("Power BI Dashboard", stage) is True


def test_app_and_launcher_register_powerbi_dashboard_page() -> None:
    """Both entry points register the embedded dashboard page."""
    for entry in ("app.py", "launcher.py"):
        src = (_ROOT / entry).read_text(encoding="utf-8")
        assert "ui/powerbi_dashboard.py" in src
        assert '"Reporting"' in src


def test_sidebar_lock_css_never_targets_powerbi_dashboard() -> None:
    """Regression: href*='dashboard' must not grey out powerbi_dashboard."""
    at = AppTest.from_file(str(_ROOT / "app.py"), default_timeout=30)
    at.run()
    assert not at.exception
    style_blocks = [m.value for m in at.markdown if "stSidebarNavLink" in (m.value or "")]
    assert style_blocks, "expected sidebar lock CSS to be injected at EMPTY stage"
    for block in style_blocks:
        for selector in block.split(","):
            if "powerbi_dashboard" in selector and ":not(" not in selector:
                pytest.fail(f"lock selector targets powerbi_dashboard: {selector}")


def test_app_starts_cleanly() -> None:
    at = AppTest.from_file(str(_ROOT / "app.py"), default_timeout=30)
    at.run()
    assert not at.exception


def test_desktop_launch_button_hidden_on_non_windows(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """On Linux/cloud the sidebar must not offer a desktop launch button."""
    monkeypatch.delenv("DATAFLOW_ENV", raising=False)
    monkeypatch.setattr(sys, "platform", "linux")
    at = AppTest.from_file(str(_ROOT / "app.py"), default_timeout=30)
    at.run()
    assert not at.exception
    sidebar_buttons = [b.label for b in at.sidebar.button]
    desktop_labels = [
        label for label in sidebar_buttons if "Open Power BI" in label
    ]
    assert not desktop_labels
