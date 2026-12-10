"""Power BI Service embedded-report URL resolution and validation.

Pure-Python module with zero Streamlit dependencies. The embed URL is a
viewer link (not a credential), but it is still resolved through Streamlit
secrets so it can be rotated per environment without code changes.

Resolution order:
1. ``powerbi.embed_url`` in Streamlit secrets.
2. ``POWERBI_EMBED_URL`` environment variable (Streamlit Cloud env vars).
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any
from urllib.parse import parse_qs, urlparse

EMBED_URL_ENV_VAR = "POWERBI_EMBED_URL"

ALLOWED_EMBED_HOST = "app.powerbi.com"
EMBED_PATH_PREFIX = "/reportEmbed"


@dataclass(frozen=True)
class PowerBIEmbedConfig:
    """Resolved Power BI Service embed configuration for the KPI dashboard."""

    embed_url: str | None
    report_id: str | None
    tenant_id: str | None
    configured: bool
    diagnostic: str = ""


def _mapping_get(source: Any, key: str) -> Any:
    """Best-effort key lookup across dict/AttrDict-like secrets objects."""
    if source is None:
        return None
    try:
        return source.get(key)
    except Exception:
        return getattr(source, key, None)


def extract_embed_url_from_secrets(secrets: Any) -> str | None:
    """Extracts ``powerbi.embed_url`` from a Streamlit secrets mapping."""
    powerbi_section = _mapping_get(secrets, "powerbi")
    raw = _mapping_get(powerbi_section, "embed_url")
    if isinstance(raw, str) and raw.strip():
        return raw.strip()
    return None


def parse_powerbi_embed_url(raw_url: str | None) -> PowerBIEmbedConfig:
    """Validates a Power BI Service embed URL and extracts report metadata.

    Only ``https://app.powerbi.com/reportEmbed`` URLs are accepted so the
    iframe can never be pointed at an arbitrary or insecure origin.
    """
    cleaned = (raw_url or "").strip()
    if not cleaned:
        return PowerBIEmbedConfig(
            embed_url=None,
            report_id=None,
            tenant_id=None,
            configured=False,
            diagnostic="Power BI embed URL is not configured.",
        )

    try:
        parsed = urlparse(cleaned)
    except ValueError as exc:
        return PowerBIEmbedConfig(
            embed_url=None,
            report_id=None,
            tenant_id=None,
            configured=False,
            diagnostic=f"Power BI embed URL is malformed: {exc}",
        )

    host = (parsed.hostname or "").lower()
    if (
        parsed.scheme != "https"
        or host != ALLOWED_EMBED_HOST
        or not parsed.path.startswith(EMBED_PATH_PREFIX)
    ):
        return PowerBIEmbedConfig(
            embed_url=None,
            report_id=None,
            tenant_id=None,
            configured=False,
            diagnostic=(
                "Power BI embed URL must be an "
                f"https://{ALLOWED_EMBED_HOST}{EMBED_PATH_PREFIX} URL."
            ),
        )

    query = parse_qs(parsed.query)

    def _first(key: str) -> str | None:
        values = query.get(key)
        return values[0] if values else None

    return PowerBIEmbedConfig(
        embed_url=cleaned,
        report_id=_first("reportId"),
        tenant_id=_first("ctid"),
        configured=True,
        diagnostic="Power BI Service embed URL configured.",
    )


def resolve_powerbi_embed_config(
    secrets: Any = None,
    embed_url: str | None = None,
) -> PowerBIEmbedConfig:
    """Resolves embed config from an explicit URL, secrets, or env var."""
    raw = embed_url
    if raw is None:
        raw = extract_embed_url_from_secrets(secrets)
    if raw is None:
        env_val = os.environ.get(EMBED_URL_ENV_VAR)
        if isinstance(env_val, str) and env_val.strip():
            raw = env_val.strip()
    return parse_powerbi_embed_url(raw)
