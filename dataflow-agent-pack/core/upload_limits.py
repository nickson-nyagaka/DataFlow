"""Upload file-size guardrails to prevent Out-Of-Memory (OOM) crashes on Cloud.

Streamlit Community Cloud enforces a ~1 GB container RAM limit. Highly compressed
Excel Binary workbooks (.xlsb) expand 50-100x in memory, so a 58 MB .xlsb register
exceeds available Cloud RAM and triggers an immediate SIGKILL crash.

This module checks uploaded file sizes *before* reading/ingesting bytes so users
receive an actionable message explaining how to reduce the file size instead of
crashing the server.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from core.environment import is_cloud_environment

# Safe defaults calibrated against Streamlit Community Cloud's ~1 GB RAM cap:
# - 19.6 MB .xlsb (88,865 x 337 FSW register) peaks at ~816 MB RAM with streaming.
# - Anything > 20 MB .xlsb (or > 25 MB .xlsx/.csv) risks an OOM kill on Cloud.
CLOUD_MAX_XLSB_MB = 20.0
CLOUD_MAX_OTHER_MB = 25.0
CLOUD_MAX_TOTAL_MB = 30.0
LOCAL_MAX_UPLOAD_MB = 150.0

UPLOAD_LIMIT_CAPTION = "Upload limit: **20 MB** online | **150 MB** localhost"


def _env_float(name: str, default: float, env: Mapping[str, str] | None = None) -> float:
    src = env if env is not None else os.environ
    raw = src.get(name, "")
    try:
        val = float(raw)
        return val if val > 0 else default
    except (TypeError, ValueError):
        return default


def get_max_upload_mb(
    file_name: str = "",
    *,
    env: Mapping[str, str] | None = None,
) -> float:
    """Return the maximum safe single-file upload size in MB for the active environment."""
    if not is_cloud_environment(env):
        return _env_float("DATAFLOW_LOCAL_MAX_UPLOAD_MB", LOCAL_MAX_UPLOAD_MB, env)
    ext = Path(str(file_name)).suffix.lower()
    if ext == ".xlsb":
        return _env_float("DATAFLOW_CLOUD_MAX_XLSB_MB", CLOUD_MAX_XLSB_MB, env)
    return _env_float("DATAFLOW_CLOUD_MAX_UPLOAD_MB", CLOUD_MAX_OTHER_MB, env)


def get_max_total_upload_mb(*, env: Mapping[str, str] | None = None) -> float:
    """Return the maximum safe combined multi-file upload size in MB."""
    if not is_cloud_environment(env):
        return _env_float("DATAFLOW_LOCAL_MAX_TOTAL_MB", LOCAL_MAX_UPLOAD_MB * 3, env)
    return _env_float("DATAFLOW_CLOUD_MAX_TOTAL_MB", CLOUD_MAX_TOTAL_MB, env)


def get_widget_max_upload_mb(*, env: Mapping[str, str] | None = None) -> int:
    """Integer MB cap for Streamlit's ``st.file_uploader(..., max_upload_size=...)``.

    Returns 20 MB on Streamlit Cloud and 150 MB on local desktop so the browser
    upload widget itself displays the accurate limit and rejects oversized files
    client-side before transferring them to the server.
    """
    if not is_cloud_environment(env):
        return max(1, int(_env_float("DATAFLOW_LOCAL_MAX_UPLOAD_MB", LOCAL_MAX_UPLOAD_MB, env)))
    return max(1, int(_env_float("DATAFLOW_CLOUD_MAX_XLSB_MB", CLOUD_MAX_XLSB_MB, env)))


def uploaded_file_size_bytes(uploaded_file: Any) -> int:
    """Return uploaded file size in bytes without reading its full payload when possible."""
    size = getattr(uploaded_file, "size", None)
    if isinstance(size, (int, float)) and size >= 0:
        return int(size)
    # Fallback for io.BytesIO sample buffers
    getbuffer = getattr(uploaded_file, "getbuffer", None)
    if callable(getbuffer):
        try:
            return int(getbuffer().nbytes)
        except Exception:
            pass
    getvalue = getattr(uploaded_file, "getvalue", None)
    if callable(getvalue):
        return len(getvalue())
    return 0


def validate_upload_size(
    file_name: str,
    size_bytes: int,
    *,
    env: Mapping[str, str] | None = None,
) -> tuple[bool, str]:
    """Validate that a single uploaded file is within safe memory limits.

    Returns ``(is_valid, error_markdown)``.
    """
    size_mb = size_bytes / (1024 * 1024)
    limit_mb = get_max_upload_mb(file_name, env=env)
    if size_mb <= limit_mb:
        return True, ""

    ext = Path(str(file_name)).suffix.lower() or "workbook"
    env_label = "Streamlit Cloud" if is_cloud_environment(env) else "this environment"
    msg = (
        f"**File Too Large for {env_label} (`{file_name}` — {size_mb:.1f} MB)**\n\n"
        f"The maximum supported file size for `{ext}` files on {env_label} is "
        f"**{limit_mb:.0f} MB** to prevent out-of-memory crashes.\n\n"
        "**How to reduce your file size without losing data:**\n"
        "1. **Save as Excel Binary Workbook (`.xlsb`)**: in Excel click *File → Save As → Excel Binary Workbook (`*.xlsb`)* (often cuts `.xlsx` size by 50–75%).\n"
        "2. **Delete empty 'ghost' rows below the last record**: press `Ctrl + End` — if Excel jumps far below your last client row, select all blank rows below it, right-click → *Delete*, and save.\n"
        "3. **Convert formulas to values**: copy the data range and use *Paste Special → Values*.\n"
        "4. **Clear Conditional Formatting & excess formatting**: *Home → Conditional Formatting → Clear Rules from Entire Sheet*.\n"
        "5. **Remove PivotTable caches, embedded charts, images, comments, and extra worksheets** not required by DataFlow.\n"
        "6. **Split the register** by Region, County, or Implementing Partner (SR) into smaller files "
        f"(each under **{limit_mb:.0f} MB**), or run the full national register on **local desktop DataFlow** (150 MB limit)."
    )
    return False, msg


def validate_total_upload_size(
    files: list[tuple[str, int]],
    *,
    env: Mapping[str, str] | None = None,
) -> tuple[bool, str]:
    """Validate combined size of multiple uploaded workbooks (Consolidated / Multi-Module)."""
    total_mb = sum(max(0, int(sz)) for _, sz in files) / (1024 * 1024)
    limit_mb = get_max_total_upload_mb(env=env)
    if total_mb <= limit_mb:
        return True, ""

    env_label = "Streamlit Cloud" if is_cloud_environment(env) else "this environment"
    msg = (
        f"**Combined Upload Size Too Large for {env_label} ({total_mb:.1f} MB across {len(files)} files)**\n\n"
        f"The maximum combined upload size on {env_label} is **{limit_mb:.0f} MB** to prevent "
        "out-of-memory crashes.\n\n"
        "**How to proceed safely:**\n"
        "1. Process cohorts in **smaller batches** (or one typology at a time).\n"
        "2. Split large registers by Region, County, or Implementing Partner (SR) before uploading."
    )
    return False, msg
