"""Tests for the AG Grid wrapper used in RDQA manual verification."""

import pandas as pd

from rdqa.sampling import RECORD_ID_COL
from ui.rdqa_grid import (
    _column_filter_map,
    build_grid_options,
    grid_display_frame,
    preselected_rows,
    selected_ids_from_response,
)


def _eligible():
    return pd.DataFrame(
        {
            "Sub County": ["A", "B", "A"],
            "Peer Educator": ["P1", "P2", "P1"],
            "Age": [25, 30, 41],
            "Gender": ["F", "M", "F"],
            "Reg Date": pd.to_datetime(
                ["2024-01-01", "2024-02-01", "2024-03-01"]
            ),
            RECORD_ID_COL: ["r1", "r2", "r3"],
            "_rdqa_educator": ["P1", "P2", "P1"],
            "_rdqa_exclusion_reason": ["", "", ""],
        }
    )


def test_grid_display_frame_original_columns_plus_hidden_id():
    g = grid_display_frame(_eligible())
    assert "Sub County" in g.columns and "Age" in g.columns
    assert RECORD_ID_COL in g.columns
    # other helper columns excluded
    assert "_rdqa_educator" not in g.columns
    assert "_rdqa_exclusion_reason" not in g.columns
    assert len(g) == 3  # all eligible records accessible


def test_column_filter_map_typed():
    fmap = _column_filter_map(_eligible())
    assert fmap["Age"] == "agNumberColumnFilter"
    assert fmap["Reg Date"] == "agDateColumnFilter"
    # low-cardinality text -> set filter (observed values checklist)
    assert fmap["Gender"] == "agSetColumnFilter"
    assert fmap["Peer Educator"] == "agSetColumnFilter"
    # high-cardinality text -> contains filter
    big = _eligible()
    big["UIC"] = [f"U{i}" for i in range(len(big))]
    big = pd.concat(
        [big.assign(UIC=[f"U{j}" for j in range(i * 3, i * 3 + 3)])
         for i in range(200)],
        ignore_index=True,
    )  # 600 unique UICs > 500 threshold
    assert _column_filter_map(big)["UIC"] == "agTextColumnFilter"


def test_grid_options_filters_selection_pagination():
    opts = build_grid_options(grid_display_frame(_eligible()))
    defs = {
        c.get("field", c.get("colId")): c for c in opts["columnDefs"]
    }
    assert defs["Age"]["filter"] == "agNumberColumnFilter"
    assert defs[RECORD_ID_COL]["hide"] is True
    assert opts["pagination"] is True or opts.get("paginationPageSize") == 200
    sel = opts.get("rowSelection")
    assert sel in ("multiple", "multiRow") or (
        isinstance(sel, dict) and sel.get("mode") in ("multiRow", "multiple")
    )
    # dedicated selection column, no checkboxes inside data columns
    checked = [
        c["field"] if "field" in c else c.get("colId")
        for c in opts["columnDefs"] if c.get("checkboxSelection")
    ]
    assert checked == ["_rdqa_select"]
    data_cols = [c for c in opts["columnDefs"] if c.get("field")]
    assert all("checkboxSelection" not in c for c in data_cols)


def test_preselected_and_id_extraction():
    pre = preselected_rows({"r1", "r3"})
    assert {p[RECORD_ID_COL] for p in pre} == {"r1", "r3"}

    class R:
        selected_rows = [{RECORD_ID_COL: "r1"}, {RECORD_ID_COL: "r2"}]

    assert selected_ids_from_response(R()) == {"r1", "r2"}
    assert selected_ids_from_response(None) is None

    class Empty:
        selected_rows = None

    assert selected_ids_from_response(Empty()) is None
