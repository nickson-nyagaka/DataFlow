"""Runtime environment detection for DATAFLOW deployments.

Two deployment modes are supported:

- ``local``  — Windows workstation running DataFlow with Power BI Desktop,
  local dataset publication, OneDrive sync, and .pbix management.
- ``cloud``  — Streamlit Cloud / Linux deployment. Power BI surfaces are
  view-only (embedded Service report); no desktop launch, no local file or
  publication management.

Resolution order:
1. ``DATAFLOW_ENV`` environment variable
   (``local`` or ``cloud``, case-insensitive).
2. Platform fallback: Windows → ``local``, anything else → ``cloud``.

Unknown ``DATAFLOW_ENV`` values are ignored so existing deployments are never
broken by a typo; the platform default still applies.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Mapping
from enum import StrEnum
from typing import Any

ENV_VAR_NAME = "DATAFLOW_ENV"


class DataFlowEnvironment(StrEnum):
    """Supported DATAFLOW runtime environments."""

    LOCAL = "local"
    CLOUD = "cloud"


def _coerce_env_map(env: Mapping[str, str] | None) -> Mapping[str, str]:
    return env if env is not None else os.environ


def get_dataflow_environment(
    env: Mapping[str, str] | None = None,
) -> DataFlowEnvironment:
    """Resolves the active runtime environment.

    ``env`` may be injected for tests; defaults to ``os.environ``.
    """
    raw = _coerce_env_map(env).get(ENV_VAR_NAME, "")
    normalized = raw.strip().lower() if isinstance(raw, str) else ""
    if normalized == DataFlowEnvironment.LOCAL.value:
        return DataFlowEnvironment.LOCAL
    if normalized == DataFlowEnvironment.CLOUD.value:
        return DataFlowEnvironment.CLOUD
    # Unset or unrecognized value: fall back to platform detection.
    if sys.platform.startswith("win"):
        return DataFlowEnvironment.LOCAL
    return DataFlowEnvironment.CLOUD


def is_local_environment(env: Mapping[str, str] | None = None) -> bool:
    """True when running in a local Windows-style deployment."""
    return get_dataflow_environment(env) is DataFlowEnvironment.LOCAL


def is_cloud_environment(env: Mapping[str, str] | None = None) -> bool:
    """True when running in a cloud/Linux deployment (view-only Power BI)."""
    return get_dataflow_environment(env) is DataFlowEnvironment.CLOUD


def get_environment_diagnostics(
    env: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Non-sensitive diagnostics on how the environment was resolved."""
    source_env = _coerce_env_map(env)
    raw = source_env.get(ENV_VAR_NAME)
    resolved = get_dataflow_environment(env)
    if isinstance(raw, str) and raw.strip().lower() in (
        DataFlowEnvironment.LOCAL.value,
        DataFlowEnvironment.CLOUD.value,
    ):
        source = f"env:{ENV_VAR_NAME}"
    else:
        source = "platform_default"
    return {
        "environment": resolved.value,
        "source": source,
        "platform": sys.platform,
    }
