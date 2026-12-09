"""Shared deferred file download helpers for DataFlow Streamlit UI pages.

Uses Streamlit's native deferred ``data=callable`` contract so rendering pages
with large workbooks or ZIP archives performs zero eager disk reads or hashing;
bytes are loaded only for the single file a user explicitly clicks to download.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import streamlit as st

XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
ZIP_MIME = "application/zip"


def deferred_file_reader(path: str | Path) -> Callable[[], bytes]:
    """Return a zero-arg callable that reads ``path`` only when download starts."""
    target = Path(path)

    def _read_bytes() -> bytes:
        if not target.is_file():
            raise FileNotFoundError(f"Export file is no longer available on disk: {target}")
        return target.read_bytes()

    return _read_bytes


def existing_file_path(path: str | Path | None) -> Path | None:
    """Return a resolved ``Path`` when ``path`` points to an existing regular file."""
    if not path:
        return None
    candidate = Path(path)
    return candidate if candidate.is_file() else None


def format_file_size(path: str | Path | None) -> str:
    """Return a compact human-readable file size using ``stat()`` only."""
    target = existing_file_path(path)
    if target is None:
        return ""
    size_bytes = target.stat().st_size
    if size_bytes < 1024:
        return f"{size_bytes} B"
    if size_bytes < 1024 * 1024:
        return f"{size_bytes / 1024:.1f} KB"
    return f"{size_bytes / (1024 * 1024):.1f} MB"


def render_deferred_download_button(
    *,
    label: str,
    file_path: str | Path,
    file_name: str | None = None,
    mime: str = XLSX_MIME,
    key: str | None = None,
    button_type: str = "secondary",
    help_text: str | None = None,
    use_container_width: bool = True,
) -> bool:
    """Render an ``st.download_button`` backed by a deferred disk reader."""
    target = Path(file_path)
    return st.download_button(
        label=label,
        data=deferred_file_reader(target),
        file_name=file_name or target.name,
        mime=mime,
        disabled=False,
        type=button_type,
        key=key,
        help=help_text,
        use_container_width=use_container_width,
        on_click="ignore",
    )


def render_component_download_slot(
    *,
    primary_path: Path | None,
    primary_label: str,
    primary_key: str,
    fallback_master_path: Path | None,
    fallback_label: str,
    fallback_file_name: str,
    fallback_key: str,
    unavailable_label: str,
    unavailable_key: str,
) -> None:
    """Render a standalone download, Master-workbook fallback, or disabled state."""
    if primary_path is not None:
        render_deferred_download_button(
            label=primary_label,
            file_path=primary_path,
            file_name=primary_path.name,
            key=primary_key,
        )
    elif fallback_master_path is not None:
        render_deferred_download_button(
            label=fallback_label,
            file_path=fallback_master_path,
            file_name=fallback_file_name,
            key=fallback_key,
        )
    else:
        st.button(
            unavailable_label,
            disabled=True,
            key=unavailable_key,
            use_container_width=True,
        )
