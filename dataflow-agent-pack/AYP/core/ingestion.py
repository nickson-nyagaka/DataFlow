"""Multi-format workbook ingestion for AYP Trackers.

Reads Integrated Tracker ('Int_Tracker') and optional AYPLHIV Tracker ('AYPLHIV').
Zero dependencies on KP ingestion modules.
"""

from __future__ import annotations

import hashlib
import io
from pathlib import Path
from typing import Any

import pandas as pd

from AYP.config.models import AYPConfig, load_ayp_config
from AYP.core.normalizer import clean_names


def compute_hash(data: bytes | str | Path) -> str:
    """Computes SHA-256 digest of file bytes or path."""
    if isinstance(data, (str, Path)):
        p = Path(data)
        if not p.exists():
            return hashlib.sha256(str(data).encode("utf-8")).hexdigest()
        with open(p, "rb") as f:
            return hashlib.sha256(f.read()).hexdigest()
    elif isinstance(data, bytes):
        return hashlib.sha256(data).hexdigest()
    return ""


def read_worksheet(
    file_source: bytes | str | Path,
    sheet_name: str,
    skiprows: int = 0,
) -> pd.DataFrame:
    """Reads a worksheet safely using Calamine engine with openpyxl fallback."""
    # Convert bytes to BytesIO if necessary
    target: Any
    if isinstance(file_source, bytes):
        target = io.BytesIO(file_source)
    else:
        target = Path(file_source)

    try:
        # 1. Fast read via Calamine
        return pd.read_excel(
            target,
            sheet_name=sheet_name,
            skiprows=skiprows,
            header=0,
            engine="calamine",
        )
    except Exception:
        # Reset pointer if BytesIO
        if isinstance(target, io.BytesIO):
            target.seek(0)
        # 2. Fallback to openpyxl
        return pd.read_excel(
            target,
            sheet_name=sheet_name,
            skiprows=skiprows,
            header=0,
            engine="openpyxl",
        )


def ingest_ayp_trackers(
    int_tracker_source: bytes | str | Path,
    ayplhiv_source: bytes | str | Path | None = None,
    config: AYPConfig | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame | None, dict[str, Any]]:
    """Ingests AYP Integrated Tracker and optional AYPLHIV tracker.

    Returns:
        (int_df_raw, ayplhiv_df_raw_or_None, metadata_dict)
    """
    if config is None:
        config = load_ayp_config()

    spec_int = config.trackers.integrated_tracker
    spec_plhiv = config.trackers.ayplhiv_tracker

    # 1. Ingest Integrated Tracker
    int_df = read_worksheet(
        int_tracker_source,
        sheet_name=spec_int.sheet_name,
        skiprows=spec_int.skiprows,
    )
    int_df = clean_names(int_df)

    metadata: dict[str, Any] = {
        "int_tracker_rows": len(int_df),
        "int_tracker_hash": compute_hash(int_tracker_source),
        "ayplhiv_provided": False,
        "ayplhiv_rows": 0,
        "ayplhiv_hash": None,
    }

    # 2. Ingest AYPLHIV if provided
    ayplhiv_df: pd.DataFrame | None = None
    if ayplhiv_source is not None:
        try:
            ayplhiv_df = read_worksheet(
                ayplhiv_source,
                sheet_name=spec_plhiv.sheet_name,
                skiprows=spec_plhiv.skiprows,
            )
            ayplhiv_df = clean_names(ayplhiv_df)
            metadata["ayplhiv_provided"] = True
            metadata["ayplhiv_rows"] = len(ayplhiv_df)
            metadata["ayplhiv_hash"] = compute_hash(ayplhiv_source)
        except Exception:
            ayplhiv_df = None

    return int_df, ayplhiv_df, metadata
