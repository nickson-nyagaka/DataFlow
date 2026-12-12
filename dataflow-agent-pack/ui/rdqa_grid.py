"""AG Grid spreadsheet view for RDQA manual verification.

Renders the full eligible register in an Excel-like grid: per-column
filters (typed by dtype), multi-sort, global search, checkbox row
selection, pagination/virtual scrolling. Selection state lives in
``state["manual_ids"]`` keyed on stable ``_rdqa_record_id`` values — never
row positions — and is synced from the grid's ``selectionChanged`` events.
"""

from __future__ import annotations

from typing import Any

import pandas as pd

from rdqa.sampling import RECORD_ID_COL

try:
    from st_aggrid import (
        AgGrid,
        DataReturnMode,
        GridOptionsBuilder,
        GridUpdateMode,
    )

    _AGGRID_AVAILABLE = True
except Exception:  # pragma: no cover - dependency optional at import time
    AgGrid = None  # type: ignore[assignment]
    DataReturnMode = None  # type: ignore[assignment]
    GridOptionsBuilder = None  # type: ignore[assignment]
    GridUpdateMode = None  # type: ignore[assignment]
    _AGGRID_AVAILABLE = False

PAGE_SIZE = 200
GRID_HEIGHT = 560

_SET_FILTER_MAX_UNIQUE = 500


def aggrid_available() -> bool:
    return _AGGRID_AVAILABLE


def _column_filter_map(df: pd.DataFrame) -> dict[str, str]:
    """Per-column AG Grid filter type inferred from dtype.

    Text-like columns with a manageable number of distinct values get a
    set filter (checkbox list of observed values, like Excel's filter
    dropdown); high-cardinality text gets a contains-text filter.
    """
    out: dict[str, str] = {}
    for col in df.columns:
        series = df[col]
        dt = str(series.dtype)
        if any(t in dt for t in ("int", "float", "double", "decimal")):
            out[str(col)] = "agNumberColumnFilter"
        elif "datetime" in dt or "date" in dt:
            out[str(col)] = "agDateColumnFilter"
        else:
            try:
                nunique = int(series.nunique(dropna=True))
            except Exception:
                nunique = _SET_FILTER_MAX_UNIQUE + 1
            out[str(col)] = (
                "agSetColumnFilter"
                if nunique <= _SET_FILTER_MAX_UNIQUE
                else "agTextColumnFilter"
            )
    return out


def build_grid_options(
    df: pd.DataFrame, preselected: list[dict[str, Any]] | None = None
) -> dict[str, Any]:
    """Grid options: typed column filters, multi-sort, checkbox selection,
    pagination, side bar (column visibility), search."""
    gb = GridOptionsBuilder.from_dataframe(df)
    gb.configure_selection(
        selection_mode="multiple",
        use_checkbox=True,
        header_checkbox=True,
        header_checkbox_filtered_only=True,
        pre_selected_rows=preselected or [],
    )
    gb.configure_pagination(
        enabled=True, paginationAutoPageSize=False,
        paginationPageSize=PAGE_SIZE,
    )
    try:
        gb.configure_side_bar(filters_panel=True, columns_panel=True)
    except Exception:
        pass
    opts = gb.build()

    # Typed filters per column; strip per-column checkbox flags — row
    # selection is rendered by a dedicated pinned checkbox column instead
    # of inside a data column.
    fmap = _column_filter_map(df)
    for col_def in opts.get("columnDefs", []):
        field = str(col_def.get("field", ""))
        col_def["filter"] = fmap.get(field, "agTextColumnFilter")
        col_def["sortable"] = True
        col_def.pop("checkboxSelection", None)
        col_def.pop("headerCheckboxSelection", None)
        col_def.pop("headerCheckboxSelectionFilteredOnly", None)
        if field == RECORD_ID_COL:
            col_def["hide"] = True
            col_def["suppressColumnsToolPanel"] = True
    # Dedicated selection column (UI chrome, not a dataset column).
    opts["columnDefs"].insert(0, {
        "colId": "_rdqa_select",
        "headerName": "",
        "width": 46,
        "minWidth": 46,
        "maxWidth": 46,
        "pinned": "left",
        "sortable": False,
        "filter": False,
        "resizable": False,
        "suppressColumnsToolPanel": True,
        "suppressMenu": True,
        "checkboxSelection": True,
        "headerCheckboxSelection": True,
        "headerCheckboxSelectionFilteredOnly": True,
    })
    opts.setdefault("defaultColDef", {})["resizable"] = True
    opts["defaultColDef"]["minWidth"] = 80
    return opts


def grid_display_frame(eligible: pd.DataFrame) -> pd.DataFrame:
    """Columns shown in the grid: every original source column plus the
    hidden record-id used for stable selection identity. Helper columns
    other than the id are excluded from display."""
    keep = [c for c in eligible.columns if not str(c).startswith("_") or c == RECORD_ID_COL]
    # Put the hidden id first for convenience; order of visible columns
    # follows the source frame.
    return eligible[keep].copy()


def preselected_rows(manual_ids: set[str]) -> list[dict[str, Any]]:
    """Row stubs used to restore checkbox state after grid recreation."""
    return [{RECORD_ID_COL: rid} for rid in sorted(manual_ids)]


def selected_ids_from_response(response: Any) -> set[str] | None:
    """Extract stable record IDs from an AgGrid response, or None when the
    response carries no selection payload (non-selection rerun)."""
    if response is None:
        return None
    rows = getattr(response, "selected_rows", None)
    if rows is None:
        return None
    ids: set[str] = set()
    for r in rows:
        if isinstance(r, dict) and RECORD_ID_COL in r:
            ids.add(str(r[RECORD_ID_COL]))
        elif isinstance(r, pd.Series) and RECORD_ID_COL in r.index:
            ids.add(str(r[RECORD_ID_COL]))
    return ids
