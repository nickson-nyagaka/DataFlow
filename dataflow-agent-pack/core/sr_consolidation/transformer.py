"""Period-aware 655->337 Register and 72->72 KPLHIV transformer for SR workbooks."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from core.ingestion import load_sheet_frame
from core.record_validation import filter_client_records
from core.sr_consolidation.models import (
    EXPECTED_CANONICAL_REGISTER_COLS,
    TYPOLOGY_ALIASES,
    KplhivColumnPlan,
    PeriodSelectionPlan,
    SRConsolidationContext,
    WorkbookHeaderMap,
)
from core.sr_consolidation.period_resolver import resolve_kplhiv_columns
from core.template_schema import (
    KPLHIV_HEADERS,
    REGISTER_DEMOGRAPHIC_HEADERS,
    REGISTER_ENCOUNTER_HEADERS,
)

CANONICAL_337_REGISTER_HEADERS: list[str] = list(REGISTER_DEMOGRAPHIC_HEADERS) + (
    list(REGISTER_ENCOUNTER_HEADERS) * 6
)

_SERIAL_TOKENS = frozenset({"s_no", "sno", "s_n", "sn", "serial_no", "serial_number"})
_REGION_TOKENS = frozenset({"region", "region_name"})

# Reverse alias lookup: uppercase raw label -> canonical typology code (e.g. "FISHERFOLK" -> "FFX")
_ALIAS_TO_CANONICAL_TYPOLOGY: dict[str, str] = {
    alias.strip().upper(): canon
    for canon, aliases in TYPOLOGY_ALIASES.items()
    for alias in aliases
}


def normalize_typology_label(val: object) -> str:
    """Normalize a raw Key/Vulnerable population Type value (e.g. 'Fisherfolk' -> 'FFX')."""
    if val is None or pd.isna(val):
        return ""
    s = " ".join(str(val).strip().split()).upper()
    if not s or s in {"NAN", "NONE", "<NA>"}:
        return ""
    return _ALIAS_TO_CANONICAL_TYPOLOGY.get(s, s)


def transform_sr_register(
    file_path: str | Path,
    header_map: WorkbookHeaderMap,
    period_plan: PeriodSelectionPlan,
    ctx: SRConsolidationContext,
) -> tuple[pd.DataFrame, int, int]:
    """Transform a 655-col SR Register into the canonical 337-col KP_TEMPLATE Register.

    - Retains only the 18 fixed demographic/enrolment fields and the 6 selected-period
      53-column monthly encounter blocks (drops 'S No.' and the 6 unselected months).
    - Inserts 'Region' at Column 1 populated with ``ctx.region``.
    - Normalizes typology aliases (e.g. 'Fisherfolk' -> 'FFX').
    - Filters blank / serial-only / formula-only artifact rows via ``filter_client_records``.

    Returns: ``(canonical_337_df, raw_rows_in, excluded_rows)``.
    """
    if not period_plan.is_valid:
        raise ValueError(
            "Cannot transform Register with invalid period plan: " + "; ".join(period_plan.errors)
        )
    if not header_map.register_sheet:
        raise ValueError(f"Register worksheet not found in '{header_map.file_name}'.")

    raw_df, rows_in, dropped_empty = load_sheet_frame(
        Path(file_path), header_map.register_sheet, skiprows=2
    )

    # Select exact 0-based column positions: 18 fixed + 6 * 53 selected-period cols = 336
    selected_indices: list[int] = list(period_plan.fixed_col_indices_0based)
    for blk in period_plan.selected_blocks:
        selected_indices.extend(blk.col_indices_0based)

    if len(selected_indices) != EXPECTED_CANONICAL_REGISTER_COLS - 1:
        raise ValueError(
            f"Expected {EXPECTED_CANONICAL_REGISTER_COLS - 1} non-Region columns, "
            f"resolved {len(selected_indices)}."
        )

    # Guard against shorter ragged frames by padding missing trailing cols with None
    n_src = raw_df.shape[1]
    cols_dict: dict[str, pd.Series] = {
        "__c0": pd.Series([ctx.region] * len(raw_df), index=raw_df.index, dtype="object")
    }
    empty_s = pd.Series([None] * len(raw_df), index=raw_df.index, dtype="object")
    for out_pos, src_idx in enumerate(selected_indices, start=1):
        cols_dict[f"__c{out_pos}"] = raw_df.iloc[:, src_idx] if src_idx < n_src else empty_s

    out_df = pd.DataFrame(cols_dict, index=raw_df.index)
    out_df.columns = list(CANONICAL_337_REGISTER_HEADERS)

    # Exclude blank, serial-only, and formula-only artifact rows
    filtered_df, val_stats = filter_client_records(out_df, kind="register")
    filtered_df = filtered_df.reset_index(drop=True)

    # Normalize typology aliases (e.g., Fisherfolk -> FFX)
    typ_col = REGISTER_DEMOGRAPHIC_HEADERS[9]  # 'Key/Vulnerable population Type '
    if typ_col in filtered_df.columns and not filtered_df.empty:
        filtered_df[typ_col] = filtered_df[typ_col].map(
            lambda v: normalize_typology_label(v) or v
        )

    excluded = int(dropped_empty + val_stats.blank_rows_excluded + val_stats.non_record_rows_excluded)
    return filtered_df, int(rows_in), excluded


def transform_sr_kplhiv(
    file_path: str | Path,
    header_map: WorkbookHeaderMap,
    ctx: SRConsolidationContext,
    kplhiv_plan: KplhivColumnPlan | None = None,
) -> tuple[pd.DataFrame, int, int]:
    """Transform an SR KPLHIV sheet into the canonical 72-col KP_TEMPLATE KPLHIV.

    - Drops 'S/N' at Column 1 (or replaces existing 'Region') and inserts 'Region' = ``ctx.region``.
    - Drops any unnamed or non-template alien columns via ``kplhiv_plan`` so mid-sheet helper
      columns never shift canonical columns.
    - Retains Columns 2..72 in exact canonical order (including all 12 monthly ART monitoring cols).
    - Filters blank / non-record artifact rows via ``filter_client_records(..., kind='kplhiv')``.

    Returns: ``(canonical_72_df, raw_rows_in, excluded_rows)``.
    """
    if not header_map.kplhiv_sheet:
        raise ValueError(f"Mandatory KPLHIV worksheet not found in '{header_map.file_name}'.")

    plan = kplhiv_plan if kplhiv_plan is not None else resolve_kplhiv_columns(header_map)
    if not plan.is_valid:
        raise ValueError(
            "Cannot transform KPLHIV with invalid column plan: " + "; ".join(plan.errors)
        )

    raw_df, rows_in, dropped_empty = load_sheet_frame(
        Path(file_path), header_map.kplhiv_sheet, skiprows=2
    )

    n_src = raw_df.shape[1]
    cols_dict: dict[str, pd.Series] = {
        "__k0": pd.Series([ctx.region] * len(raw_df), index=raw_df.index, dtype="object")
    }
    empty_s = pd.Series([None] * len(raw_df), index=raw_df.index, dtype="object")
    for out_pos, src_idx in enumerate(plan.col_indices_0based, start=1):
        cols_dict[f"__k{out_pos}"] = raw_df.iloc[:, src_idx] if src_idx < n_src else empty_s

    out_df = pd.DataFrame(cols_dict, index=raw_df.index)
    out_df.columns = list(KPLHIV_HEADERS)

    filtered_df, val_stats = filter_client_records(out_df, kind="kplhiv")
    filtered_df = filtered_df.reset_index(drop=True)
    excluded = int(dropped_empty + val_stats.blank_rows_excluded + val_stats.non_record_rows_excluded)
    return filtered_df, int(rows_in), excluded
