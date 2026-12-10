"""Desktop launcher and path resolution for DataFlow Power BI workbooks (.pbix/.pbit).

Pure-Python module with zero Streamlit dependencies. Designed for local Windows
operation where DataFlow and Power BI Desktop run on the same workstation.
"""

from __future__ import annotations

import logging
import os
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from core.config_models import PowerBISettings
from core.environment import DataFlowEnvironment, get_dataflow_environment
from core.powerbi.config import resolve_powerbi_paths

logger = logging.getLogger("dataflow.powerbi.dashboard")

DEFAULT_DASHBOARD_FILENAME = "KPI DASHBOARD.pbix"
ALLOWED_DASHBOARD_EXTENSIONS: frozenset[str] = frozenset({".pbix", ".pbit"})
_PROJECT_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class DashboardResolution:
    """Resolved Power BI Desktop workbook path and discovery source."""

    pbix_path: Path | None
    exists: bool
    source: str  # "configured", "root_default", "root_discovered", "invalid_extension", "missing"
    diagnostic: str = ""
    size_bytes: int | None = None


@dataclass(frozen=True)
class DashboardLaunchResult:
    """Result of attempting to open a Power BI workbook in Power BI Desktop."""

    launched: bool
    pbix_path: Path | None
    message: str
    error: str | None = None


def _resolve_root(project_root: str | Path | None) -> Path:
    return Path(project_root).resolve() if project_root is not None else _PROJECT_ROOT


def _resolve_settings_file(settings_path: str | Path, root: Path) -> Path:
    candidate = Path(settings_path)
    if candidate.exists() or candidate.is_absolute():
        return candidate
    rooted = root / candidate
    return rooted if rooted.exists() else candidate


def validate_dashboard_pbix_setting(
    raw_path: str | None,
    project_root: str | Path | None = None,
) -> tuple[bool, str | None, str]:
    """Validate an optional configured dashboard path before persisting settings.

    Returns ``(is_valid, cleaned_setting_value, error_message)``.
    """
    cleaned = (raw_path or "").strip() or None
    if cleaned is None:
        return True, None, ""

    root = _resolve_root(project_root)
    candidate = Path(cleaned)
    resolved = candidate if candidate.is_absolute() else (root / candidate).resolve()
    if resolved.suffix.lower() not in ALLOWED_DASHBOARD_EXTENSIONS:
        return (
            False,
            cleaned,
            f"Unsupported Power BI file extension '{resolved.suffix}'. Expected .pbix or .pbit.",
        )
    if not resolved.is_file():
        return (
            False,
            cleaned,
            f"Power BI dashboard file does not exist at `{resolved}`.",
        )
    return True, cleaned, ""


def resolve_dashboard_pbix_path(
    powerbi_settings: PowerBISettings | None = None,
    settings_path: str | Path = "config/settings.yaml",
    project_root: str | Path | None = None,
) -> DashboardResolution:
    """Resolve the Power BI Desktop workbook from config or project root discovery."""
    root = _resolve_root(project_root)

    if powerbi_settings is None:
        resolved_settings_path = _resolve_settings_file(settings_path, root)
        _, settings = resolve_powerbi_paths(settings_path=resolved_settings_path)
    else:
        settings = powerbi_settings

    configured_raw = (settings.dashboard_pbix_path or "").strip()
    if configured_raw:
        candidate = Path(configured_raw)
        target = candidate if candidate.is_absolute() else (root / candidate).resolve()
        if target.suffix.lower() not in ALLOWED_DASHBOARD_EXTENSIONS:
            return DashboardResolution(
                pbix_path=None,
                exists=False,
                source="invalid_extension",
                diagnostic=(
                    f"Configured Power BI dashboard '{configured_raw}' has unsupported extension "
                    f"'{target.suffix}'. Only .pbix and .pbit files are allowed."
                ),
            )
        if target.is_file():
            return DashboardResolution(
                pbix_path=target,
                exists=True,
                source="configured",
                diagnostic=f"Configured Power BI dashboard ready: {target.name}",
                size_bytes=target.stat().st_size,
            )
        return DashboardResolution(
            pbix_path=target,
            exists=False,
            source="missing",
            diagnostic=f"Configured Power BI dashboard not found at: {target}",
        )

    default_root_file = (root / DEFAULT_DASHBOARD_FILENAME).resolve()
    if default_root_file.is_file():
        return DashboardResolution(
            pbix_path=default_root_file,
            exists=True,
            source="root_default",
            diagnostic=f"Detected root Power BI dashboard: {default_root_file.name}",
            size_bytes=default_root_file.stat().st_size,
        )

    root_pbix_candidates = sorted(
        p.resolve() for p in root.glob("*.pbix") if p.is_file()
    )
    if root_pbix_candidates:
        chosen = root_pbix_candidates[0]
        return DashboardResolution(
            pbix_path=chosen,
            exists=True,
            source="root_discovered",
            diagnostic=f"Detected root Power BI dashboard: {chosen.name}",
            size_bytes=chosen.stat().st_size,
        )

    return DashboardResolution(
        pbix_path=default_root_file,
        exists=False,
        source="missing",
        diagnostic=f"No Power BI dashboard (.pbix) found in project root ({root}).",
    )


def is_desktop_launch_supported() -> bool:
    """True only in local Windows deployments where Power BI Desktop can launch.

    Requires both ``DATAFLOW_ENV=local`` (or the Windows platform default) and
    a Windows host. Cloud/Linux deployments must never attempt ``os.startfile``;
    they should use the embedded Power BI Service dashboard instead.
    """
    return (
        get_dataflow_environment() is DataFlowEnvironment.LOCAL
        and sys.platform.startswith("win")
    )


def open_powerbi_dashboard(
    pbix_path: str | Path | None = None,
    powerbi_settings: PowerBISettings | None = None,
    settings_path: str | Path = "config/settings.yaml",
    project_root: str | Path | None = None,
    starter: Callable[[str], None] | None = None,
) -> DashboardLaunchResult:
    """Open the configured or root Power BI workbook in Power BI Desktop."""
    root = _resolve_root(project_root)

    if pbix_path is not None:
        candidate = Path(pbix_path)
        target = candidate if candidate.is_absolute() else (root / candidate).resolve()
        if target.suffix.lower() not in ALLOWED_DASHBOARD_EXTENSIONS:
            return DashboardLaunchResult(
                launched=False,
                pbix_path=None,
                message="Invalid Power BI dashboard file type.",
                error=f"Unsupported extension '{target.suffix}'. Expected .pbix or .pbit.",
            )
        if not target.is_file():
            return DashboardLaunchResult(
                launched=False,
                pbix_path=target,
                message="Power BI dashboard file was not found.",
                error=f"File does not exist: {target}",
            )
    else:
        resolution = resolve_dashboard_pbix_path(
            powerbi_settings=powerbi_settings,
            settings_path=settings_path,
            project_root=project_root,
        )
        if not resolution.exists or resolution.pbix_path is None:
            return DashboardLaunchResult(
                launched=False,
                pbix_path=resolution.pbix_path,
                message="Power BI dashboard file could not be resolved.",
                error=resolution.diagnostic,
            )
        target = resolution.pbix_path.resolve()

    launch_fn = starter or getattr(os, "startfile", None)
    if launch_fn is None or (starter is None and not is_desktop_launch_supported()):
        return DashboardLaunchResult(
            launched=False,
            pbix_path=target,
            message="Automatic desktop launch is only supported on local Windows deployments.",
            error=f"Open '{target}' manually in Power BI Desktop.",
        )

    try:
        launch_fn(str(target))
    except OSError as exc:
        if getattr(exc, "winerror", None) == 1155:
            err_msg = (
                "No application is associated with .pbix files on this PC. "
                "Please install Microsoft Power BI Desktop and associate .pbix files."
            )
        else:
            err_msg = str(exc)
        logger.warning("Failed to launch Power BI dashboard %s: %s", target, err_msg)
        return DashboardLaunchResult(
            launched=False,
            pbix_path=target,
            message=f"Failed to open '{target.name}' in Power BI Desktop.",
            error=err_msg,
        )

    logger.info("Launched Power BI dashboard in Desktop: %s", target)
    return DashboardLaunchResult(
        launched=True,
        pbix_path=target,
        message=(
            f"Opened '{target.name}' in Power BI Desktop. Click Home -> Refresh inside Power BI "
            "to load the latest published data, and close Power BI Desktop before publishing new exports."
        ),
    )
