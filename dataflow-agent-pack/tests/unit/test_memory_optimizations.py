"""Tests for streaming XLSB ingestion, inplace cleaning, and bounded pipeline cache."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from core.cleaning import clean_register_frame
from core.config_models import load_population_config
from core.ingestion import (
    _dedupe_excel_headers,
    _load_xlsb_streaming,
    _xlsb_cell_to_str,
    detect_header_skiprows,
    load_sheet_frame,
)
from core.runner import (
    _MAX_PIPELINE_CACHE_ENTRIES,
    _PIPELINE_CACHE,
    _store_pipeline_cache,
    clear_pipeline_cache,
)

FIXTURES_DIR = Path(__file__).resolve().parents[1] / "synthetic" / "fixtures"


def test_xlsb_streaming_matches_calamine_exactly(monkeypatch) -> None:
    """Streaming pyxlsb + PyArrow must match calamine shape, columns, and values identically."""
    xlsb_path = FIXTURES_DIR / "synthetic_fsw.xlsb"
    assert xlsb_path.exists()
    cfg = load_population_config("FSW")
    skiprows = detect_header_skiprows(xlsb_path, "Register", fallback_skiprows=cfg.header_skiprows)

    monkeypatch.setenv("DATAFLOW_XLSB_STREAM_MB", "999")
    df_cal, rows_cal, drop_cal = load_sheet_frame(xlsb_path, "Register", skiprows)

    df_stream, rows_stream, drop_stream = _load_xlsb_streaming(xlsb_path, "Register", skiprows)

    assert df_cal.shape == df_stream.shape
    assert list(df_cal.columns) == list(df_stream.columns)
    assert rows_cal == rows_stream
    assert drop_cal == drop_stream

    for col in df_cal.columns:
        a = df_cal[col].fillna("").astype(str).str.strip().tolist()
        b = df_stream[col].fillna("").astype(str).str.strip().tolist()
        assert a == b, f"Mismatch in column {col!r}"


def test_xlsb_cell_and_header_helpers() -> None:
    assert _xlsb_cell_to_str(None) is None
    assert _xlsb_cell_to_str("") is None
    assert _xlsb_cell_to_str(45123.0) == "45123"
    assert _xlsb_cell_to_str(12.5) == "12.5"
    assert _xlsb_cell_to_str("00123") == "00123"
    assert _dedupe_excel_headers(["A", "B", "A", "A"]) == ["A", "B", "A.1", "A.2"]


def test_clean_register_frame_inplace_matches_copy() -> None:
    df = pd.DataFrame(
        {
            "kp_vp_unique_identifier_code": [" 00123.0 ", "00456"],
            "sr_name": [None, " Partner  One "],
            "date_of_enrolment": ["15/01/2025", "2025-02-20"],
            "age": ["24", "invalid"],
        }
    )
    out_copy = clean_register_frame(df, inplace=False)
    out_inplace = clean_register_frame(df.copy(), inplace=True)
    pd.testing.assert_frame_equal(out_copy, out_inplace)


def test_pipeline_cache_is_lru_bounded() -> None:
    clear_pipeline_cache()
    try:
        for idx in range(_MAX_PIPELINE_CACHE_ENTRIES + 2):
            _store_pipeline_cache((f"h{idx}", "cfg", "FSW", "SEM"), f"res_{idx}")  # type: ignore[arg-type]
        assert len(_PIPELINE_CACHE) == _MAX_PIPELINE_CACHE_ENTRIES
        # Most recent key must be retained
        last_key = (f"h{_MAX_PIPELINE_CACHE_ENTRIES + 1}", "cfg", "FSW", "SEM")
        assert last_key in _PIPELINE_CACHE
    finally:
        clear_pipeline_cache()
