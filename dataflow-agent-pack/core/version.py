"""Centralized application version helpers for DATAFLOW.

Provides a single source of truth for displaying and tagging the current
application version (e.g., ``1.0.6`` / ``v1.0.6``) across KP, AYP, Excel
run metadata, Power BI manifests, and UI footers.
"""

from __future__ import annotations

from pathlib import Path
from typing import Final

import yaml

APP_VERSION: Final[str] = "1.0.6"
_DEFAULT_SETTINGS_PATH: Final[Path] = (
    Path(__file__).resolve().parent.parent / "config" / "settings.yaml"
)


def _normalize_version(raw: object) -> str:
    """Normalize a raw version value by stripping whitespace and leading 'v'."""
    text = str(raw or "").strip()
    if text.lower().startswith("v"):
        text = text[1:].strip()
    return text


def get_app_version(settings_path: Path | None = None) -> str:
    """Return the active semantic application version (without leading 'v').

    Reads ``version`` from ``config/settings.yaml`` when present and valid,
    falling back to :data:`APP_VERSION`.
    """
    target = settings_path if settings_path is not None else _DEFAULT_SETTINGS_PATH
    try:
        if target.exists():
            payload = yaml.safe_load(target.read_text(encoding="utf-8")) or {}
            if isinstance(payload, dict):
                candidate = _normalize_version(payload.get("version"))
                if candidate:
                    return candidate
    except Exception:
        pass
    return APP_VERSION


def get_version_tag(settings_path: Path | None = None) -> str:
    """Return the canonical Git-style version tag (e.g., ``'v1.0.6'``)."""
    return f"v{get_app_version(settings_path)}"


def get_app_version_label(settings_path: Path | None = None) -> str:
    """Return the prefixed application version label (e.g., ``'DATAFLOW v1.0.6'``)."""
    return f"DATAFLOW {get_version_tag(settings_path)}"
