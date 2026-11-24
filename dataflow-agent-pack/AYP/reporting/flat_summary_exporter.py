"""Excel exporter reproducing reference Summary_AGYW.xlsx layout.

Guarantees exact styling and parity with reference/Summary_AGYW.xlsx:
1. Sheet named 'Sheet1'.
2. Gridlines explicitly hidden (showGridLines = False).
3. Font: 'Candara' across all cells (headers, subheaders, data, total row).
4. Row 1: High-level section headers:
   - Merged A1:C1: 'DEMOGRAPHICS'
   - Merged D1:{last_int_col}1: 'INT_TRACKER SUMMARY'
   - Merged {first_plhiv_col}1:{last_col}1: 'PLHIV SUMMARY' (when AYPLHIV present)
5. Row 2: Indicator subheaders (height 32, bold, centered, thin border B0B0B0, group fills).
6. Data rows (starting row 3):
   - Candara 11pt Regular.
   - Left-aligned text for County, SR Name, Region; centered for numeric columns.
   - Zebra striping with F2F2F2 on even rows.
   - Thin borders on all cells.
7. Total row at the bottom:
   - Merged cols 1 to 3 with label 'TOTAL', center-aligned.
   - Light green background (DDFCE2 / GREEN_100) and deep green bold values (1A592E / GREEN_900).
   - Dynamic '=SUM(col3:colLast)' formulas for all numeric columns.
8. Strictly NO freeze panes (matching reference).
"""

from __future__ import annotations

from pathlib import Path
import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
import pandas as pd

from core.theme_tokens import GREEN_100, GREEN_900


def export_ayp_flat_summary_workbook(
    summary_df: pd.DataFrame,
    output_path: str | Path,
) -> Path:
    """Exports the flat summary dataframe to an Excel file (Summary_AGYW.xlsx) with exact reference styling."""
    out_p = Path(output_path)
    out_p.parent.mkdir(parents=True, exist_ok=True)

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Sheet1"

    # Disable gridlines per reference
    ws.sheet_view.showGridLines = False

    num_cols = summary_df.shape[1]
    num_data_rows = summary_df.shape[0]
    headers = list(summary_df.columns)

    # Styles
    font_name = "Candara"
    thin = Side(style="thin", color="B0B0B0")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    center = Alignment(horizontal="center", vertical="center")
    left_align = Alignment(horizontal="left", vertical="center")

    group_font = Font(name=font_name, size=11, bold=True, color="000000")
    sub_font = Font(name=font_name, size=11, bold=True, color="000000")
    data_font = Font(name=font_name, size=11, bold=False, color="000000")

    # Determine groupings
    # Demographic columns: County, SR Name, Region (Cols 1-3)
    # Int Tracker columns: Cols 4 up to before PLHIV columns
    plhiv_cols = {"Total_PLHIV", "ONART", "Suppressed", "Contacted", "Visited"}
    int_col_end = num_cols
    has_plhiv = False
    for idx, h in enumerate(headers, start=1):
        if h in plhiv_cols:
            int_col_end = idx - 1
            has_plhiv = True
            break

    # 1. Write Row 1: Section Group Headers
    # DEMOGRAPHICS (Cols 1 to 3)
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=3)
    dem_cell = ws.cell(row=1, column=1, value="DEMOGRAPHICS")
    dem_cell.font = group_font
    dem_cell.alignment = center
    dem_fill = PatternFill("solid", fgColor="B8CCE4")
    for c in range(1, 4):
        ws.cell(row=1, column=c).border = border
        ws.cell(row=1, column=c).fill = dem_fill

    # INT_TRACKER SUMMARY (Cols 4 to int_col_end)
    if int_col_end >= 4:
        ws.merge_cells(start_row=1, start_column=4, end_row=1, end_column=int_col_end)
        int_cell = ws.cell(row=1, column=4, value="INT_TRACKER SUMMARY")
        int_cell.font = group_font
        int_cell.alignment = center
        int_fill = PatternFill("solid", fgColor="CCC0DA")
        for c in range(4, int_col_end + 1):
            ws.cell(row=1, column=c).border = border
            ws.cell(row=1, column=c).fill = int_fill

    # PLHIV SUMMARY (Cols int_col_end + 1 to num_cols)
    if has_plhiv and int_col_end < num_cols:
        ws.merge_cells(start_row=1, start_column=int_col_end + 1, end_row=1, end_column=num_cols)
        plhiv_cell = ws.cell(row=1, column=int_col_end + 1, value="PLHIV SUMMARY")
        plhiv_cell.font = Font(name=font_name, size=11, bold=True, color="FFFFFF")
        plhiv_cell.alignment = center
        plhiv_fill = PatternFill("solid", fgColor="00B050")
        for c in range(int_col_end + 1, num_cols + 1):
            ws.cell(row=1, column=c).border = border
            ws.cell(row=1, column=c).fill = plhiv_fill

    # 2. Write Row 2: Sub-headers
    ws.row_dimensions[2].height = 32.0

    fill_dem = PatternFill("solid", fgColor="FBFBF8")
    fill_cohort = PatternFill("solid", fgColor="E5B8B7")
    fill_green = PatternFill("solid", fgColor="92D050")
    fill_art = PatternFill("solid", fgColor="B6DDE8")
    fill_gray = PatternFill("solid", fgColor="D9D9D9")
    fill_plhiv = PatternFill("solid", fgColor="00B050")

    for col_idx, h in enumerate(headers, start=1):
        cell = ws.cell(row=2, column=col_idx, value=h)
        cell.font = sub_font
        cell.alignment = center
        cell.border = border

        # Assign reference color fills based on indicator groupings
        if col_idx <= 3:
            cell.fill = fill_dem
        elif h in {"TotalCohort", "TotalPE", "15-19", "20-24", "25+", "Below_15"}:
            cell.fill = fill_cohort
        elif h in {"HTS", "PREP", "DefinedPackage"}:
            cell.fill = fill_green
        elif h in {"New_ART", "Current_On_ART", "TestedPositive", "TestedNegative", "TotalPositive"}:
            cell.fill = fill_art
        elif h in {"STI_Screened", "TB_Screened", "SRHinfo", "SafeBehavior", "PeerEducation", "Received_condom"}:
            cell.fill = fill_gray
        elif h in plhiv_cols:
            cell.fill = fill_plhiv
            cell.font = Font(name=font_name, size=11, bold=True, color="FFFFFF")
        else:
            cell.fill = fill_gray

    # 3. Write data rows (starting row 3)
    for r_idx, row in enumerate(summary_df.itertuples(index=False), start=3):
        is_even = (r_idx % 2 == 0)
        row_fill = PatternFill("solid", fgColor="F2F2F2") if is_even else None
        for c_idx, val in enumerate(row, start=1):
            cell = ws.cell(row=r_idx, column=c_idx, value=val)
            cell.font = data_font
            cell.border = border
            if row_fill:
                cell.fill = row_fill
            if c_idx <= 3:
                cell.alignment = left_align
            else:
                cell.alignment = center

    # 4. Write Total row with light green background and deep green values
    total_row_idx = num_data_rows + 3
    total_bg_hex = GREEN_100.replace("#", "")
    total_fg_hex = GREEN_900.replace("#", "")
    total_fill = PatternFill("solid", fgColor=total_bg_hex)
    total_font = Font(name=font_name, size=11, bold=True, color=total_fg_hex)

    # Merge A:C for TOTAL label
    ws.merge_cells(start_row=total_row_idx, start_column=1, end_row=total_row_idx, end_column=3)
    total_cell = ws.cell(row=total_row_idx, column=1, value="TOTAL")
    total_cell.font = total_font
    total_cell.alignment = center
    total_cell.fill = total_fill
    for c in range(1, 4):
        ws.cell(row=total_row_idx, column=c).border = border
        ws.cell(row=total_row_idx, column=c).fill = total_fill

    # Write dynamic formulas for numeric columns (Cols 4 to num_cols)
    for c_idx in range(4, num_cols + 1):
        col_letter = get_column_letter(c_idx)
        formula = f"=SUM({col_letter}3:{col_letter}{total_row_idx - 1})"
        cell = ws.cell(row=total_row_idx, column=c_idx, value=formula)
        cell.font = total_font
        cell.alignment = center
        cell.border = border
        cell.fill = total_fill

    # Auto-adjust column widths
    for c_idx in range(1, num_cols + 1):
        col_letter = get_column_letter(c_idx)
        max_len = max(
            len(str(headers[c_idx - 1])),
            *(len(str(ws.cell(r, c_idx).value or "")) for r in range(2, min(total_row_idx, 20)))
        )
        ws.column_dimensions[col_letter].width = max(max_len + 3, 12)

    # Strictly NO freeze panes per reference
    wb.save(str(out_p))
    return out_p
