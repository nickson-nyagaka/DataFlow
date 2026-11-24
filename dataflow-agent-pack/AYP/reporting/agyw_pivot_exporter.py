"""Excel exporter reproducing reference AGYW_KPI_Summary.xlsx layout.

Guarantees exact styling and parity with reference/AGYW_KPI_Summary.xlsx:
1. Sheet named 'Summary'.
2. Gridlines explicitly hidden (showGridLines = False).
3. Font: 'Candara' across all cells.
4. Two-tier header structure:
   - Row 1 (height 24): Merged group headers: DEMOGRAPHICS (00B050), Defined Package (0070C0),
     HTS (F79646), PREP (FCD5B5).
   - Row 2 (height 36): Sub-columns: Region, SR Name, County, 15-19_F, 20-24_F, Total across
     Defined Package, HTS, and PREP (Candara 10pt bold, center, wrap text).
5. Data rows (starting row 3):
   - Candara 11pt Regular (10pt bold for group totals).
   - Left-aligned text for Region, SR Name, County; centered for numeric columns.
   - Zebra striping with F2F2F2 on even rows.
   - Thin borders on all cells.
6. Total row at the bottom:
   - Merged cols 1 to 3 with label 'TOTAL', center-aligned.
   - Light green background (DDFCE2 / GREEN_100) and deep green bold values (1A592E / GREEN_900).
   - Dynamic '=SUM(col3:colLast)' formulas for all numeric columns.
7. Freeze panes at 'A3'.
"""

from __future__ import annotations

from pathlib import Path
import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
import pandas as pd

from core.theme_tokens import GREEN_100, GREEN_900


def export_agyw_pivot_summary_workbook(
    pivot_df: pd.DataFrame,
    output_path: str | Path,
) -> Path:
    """Exports the 2-cohort AGYW KPI pivot dataframe to an Excel file with exact reference formatting."""
    out_p = Path(output_path)
    out_p.parent.mkdir(parents=True, exist_ok=True)

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Summary"

    # Disable gridlines per reference
    ws.sheet_view.showGridLines = False

    num_data_rows = pivot_df.shape[0]

    font_name = "Candara"
    thin = Side(style="thin", color="B0B0B0")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    center = Alignment(horizontal="center", vertical="center", wrap_text=True)
    left_align = Alignment(horizontal="left", vertical="center")

    group_colors = {
        "DEMOGRAPHICS": "00B050",
        "Defined Package": "0070C0",
        "HTS": "F79646",
        "PREP": "FCD5B5",
    }

    # 1. Row 1: Merged Group Headers (Height 24)
    ws.row_dimensions[1].height = 24.0

    # DEMOGRAPHICS (Cols 1-3)
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=3)
    cell = ws.cell(row=1, column=1, value="DEMOGRAPHICS")
    cell.font = Font(name=font_name, size=11, bold=True, color="FFFFFF")
    cell.alignment = center
    dem_fill = PatternFill("solid", fgColor=group_colors["DEMOGRAPHICS"])
    for c in range(1, 4):
        ws.cell(row=1, column=c).border = border
        ws.cell(row=1, column=c).fill = dem_fill

    # Defined Package (Cols 4-6)
    ws.merge_cells(start_row=1, start_column=4, end_row=1, end_column=6)
    cell = ws.cell(row=1, column=4, value="Defined Package")
    cell.font = Font(name=font_name, size=11, bold=True, color="FFFFFF")
    cell.alignment = center
    dp_fill = PatternFill("solid", fgColor=group_colors["Defined Package"])
    for c in range(4, 7):
        ws.cell(row=1, column=c).border = border
        ws.cell(row=1, column=c).fill = dp_fill

    # HTS (Cols 7-9)
    ws.merge_cells(start_row=1, start_column=7, end_row=1, end_column=9)
    cell = ws.cell(row=1, column=7, value="HTS")
    cell.font = Font(name=font_name, size=11, bold=True, color="FFFFFF")
    cell.alignment = center
    hts_fill = PatternFill("solid", fgColor=group_colors["HTS"])
    for c in range(7, 10):
        ws.cell(row=1, column=c).border = border
        ws.cell(row=1, column=c).fill = hts_fill

    # PREP (Cols 10-12)
    ws.merge_cells(start_row=1, start_column=10, end_row=1, end_column=12)
    cell = ws.cell(row=1, column=10, value="PREP")
    cell.font = Font(name=font_name, size=11, bold=True, color="000000")
    cell.alignment = center
    prep_fill = PatternFill("solid", fgColor=group_colors["PREP"])
    for c in range(10, 13):
        ws.cell(row=1, column=c).border = border
        ws.cell(row=1, column=c).fill = prep_fill

    # 2. Row 2: Sub-columns (Height 36, 12 columns total)
    ws.row_dimensions[2].height = 36.0
    sub_headers = [
        ("Region", group_colors["DEMOGRAPHICS"]),
        ("SR Name", group_colors["DEMOGRAPHICS"]),
        ("County", group_colors["DEMOGRAPHICS"]),
        ("15-19_F", group_colors["Defined Package"]),
        ("20-24_F", group_colors["Defined Package"]),
        ("Total", group_colors["Defined Package"]),
        ("15-19_F", group_colors["HTS"]),
        ("20-24_F", group_colors["HTS"]),
        ("Total", group_colors["HTS"]),
        ("15-19_F", group_colors["PREP"]),
        ("20-24_F", group_colors["PREP"]),
        ("Total", group_colors["PREP"]),
    ]

    for c_idx, (sh, color_hex) in enumerate(sub_headers, start=1):
        cell = ws.cell(row=2, column=c_idx, value=sh)
        cell.font = Font(name=font_name, size=10, bold=True, color="000000")
        cell.fill = PatternFill("solid", fgColor=color_hex)
        cell.alignment = center
        cell.border = border

    # 3. Write data rows (starting row 3)
    for r_idx, row in enumerate(pivot_df.itertuples(index=False), start=3):
        is_even = (r_idx % 2 == 0)
        row_fill = PatternFill("solid", fgColor="F2F2F2") if is_even else None
        for c_idx, val in enumerate(row, start=1):
            cell = ws.cell(row=r_idx, column=c_idx, value=val)
            cell.font = Font(name=font_name, size=11, bold=False, color="000000")
            cell.border = border
            if row_fill:
                cell.fill = row_fill
            if c_idx <= 3:
                cell.alignment = left_align
            else:
                cell.alignment = center
            # Bold totals in data rows
            if c_idx in (6, 9, 12):
                cell.font = Font(name=font_name, size=10, bold=True)

    # 4. Write Total row with light green background and deep green values
    total_row_idx = num_data_rows + 3
    total_bg_hex = GREEN_100.replace("#", "")
    total_fg_hex = GREEN_900.replace("#", "")
    total_fill = PatternFill("solid", fgColor=total_bg_hex)
    total_font = Font(name=font_name, size=11, bold=True, color=total_fg_hex)

    ws.merge_cells(start_row=total_row_idx, start_column=1, end_row=total_row_idx, end_column=3)
    total_cell = ws.cell(row=total_row_idx, column=1, value="TOTAL")
    total_cell.font = total_font
    total_cell.alignment = center
    total_cell.fill = total_fill
    for c in range(1, 4):
        ws.cell(row=total_row_idx, column=c).border = border
        ws.cell(row=total_row_idx, column=c).fill = total_fill

    for c_idx in range(4, 13):
        col_letter = get_column_letter(c_idx)
        formula = f"=SUM({col_letter}3:{col_letter}{total_row_idx - 1})"
        cell = ws.cell(row=total_row_idx, column=c_idx, value=formula)
        cell.font = total_font
        cell.alignment = center
        cell.border = border
        cell.fill = total_fill

    # Set freeze panes at A3
    ws.freeze_panes = "A3"

    for c_idx in range(1, 13):
        col_letter = get_column_letter(c_idx)
        max_len = max(
            len(str(sub_headers[c_idx - 1][0])),
            *(len(str(ws.cell(r, c_idx).value or "")) for r in range(3, min(total_row_idx, 20)))
        )
        ws.column_dimensions[col_letter].width = max(max_len + 3, 11)

    wb.save(str(out_p))
    return out_p
