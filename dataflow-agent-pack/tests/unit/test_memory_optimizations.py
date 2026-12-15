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


def test_upload_size_guard_blocks_58mb_fsw_on_cloud_and_allows_safe_files() -> None:
    from core.upload_limits import (
        get_widget_max_upload_mb,
        validate_total_upload_size,
        validate_upload_size,
    )

    cloud_env = {"DATAFLOW_ENV": "cloud"}
    local_env = {"DATAFLOW_ENV": "local"}

    assert get_widget_max_upload_mb(env=cloud_env) == 20
    assert get_widget_max_upload_mb(env=local_env) == 150

    # 58 MB FSW .xlsb must be blocked on Cloud with actionable message
    ok, msg = validate_upload_size("FSW_National.xlsb", 58 * 1024 * 1024, env=cloud_env)
    assert not ok
    assert "58.0 MB" in msg
    assert "20 MB" in msg
    assert "Split the register" in msg

    # 19.6 MB FSW .xlsb is allowed on Cloud (within 20 MB cap)
    ok_19, msg_19 = validate_upload_size("FSW.xlsb", int(19.6 * 1024 * 1024), env=cloud_env)
    assert ok_19 and msg_19 == ""

    # 26 MB .xlsx is blocked on Cloud (25 MB cap), 22 MB .xlsx allowed
    ok_26, _ = validate_upload_size("FSW.xlsx", 26 * 1024 * 1024, env=cloud_env)
    assert not ok_26
    ok_22, _ = validate_upload_size("FSW.xlsx", 22 * 1024 * 1024, env=cloud_env)
    assert ok_22

    # 58 MB FSW .xlsb is allowed on Local Windows desktop (150 MB cap)
    ok_loc, _ = validate_upload_size("FSW_National.xlsb", 58 * 1024 * 1024, env=local_env)
    assert ok_loc

    # Multi-file combined upload > 30 MB blocked on Cloud
    ok_tot, msg_tot = validate_total_upload_size(
        [("FSW.xlsb", 18 * 1024 * 1024), ("PWID.xlsb", 15 * 1024 * 1024)],
        env=cloud_env,
    )
    assert not ok_tot
    assert "33.0 MB" in msg_tot
    assert "30 MB" in msg_tot
