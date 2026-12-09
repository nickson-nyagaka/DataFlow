"""DQA exceptions exporter formatting validation results into openpyxl worksheets."""

from __future__ import annotations

from pathlib import Path

import openpyxl
import pandas as pd
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from reporting.cleaned_data_exporter import inject_sheets_xml_bytes, xml_escape
from reporting.template_manager import ExcelTemplateConfig, get_template_manager

DQA_COLUMNS = [
    "Rule ID",
    "Severity",
    "UIC",
    "County",
    "Sub-Recipient",
    "Offending Columns",
    "Suggested Action",
]

_DQA_COL_MAP = {
    "rule_id": "Rule ID",
    "severity": "Severity",
    "uic": "UIC",
    "county": "County",
    "sr_name": "Sub-Recipient",
    "offending_columns": "Offending Columns",
    "suggested_action": "Suggested Action",
}


def _normalize_dqa_frame(exceptions_df: pd.DataFrame) -> pd.DataFrame:
    """Normalizes exception DataFrame columns to DQA_COLUMNS order."""
    df = exceptions_df.rename(columns=_DQA_COL_MAP)
    out = pd.DataFrame(index=df.index)
    for col in DQA_COLUMNS:
        out[col] = df[col] if col in df.columns else ""
    return out


def _format_dqa_cell_value(val: object) -> str:
    """Formats a single DQA exception cell matching openpyxl exporter semantics."""
    if isinstance(val, (list, tuple, set)):
        return ", ".join(str(x) for x in val)
    if val is None or pd.isna(val):
        return ""
    return str(val)


def generate_dqa_xml_rows(exceptions_df: pd.DataFrame) -> tuple[bytes, int, str]:
    """Generates OpenXML row bytes with style placeholder tokens for fast DQA sheet streaming."""
    df = _normalize_dqa_frame(exceptions_df)
    total_rows = len(df) + 1
    col_letters = ["A", "B", "C", "D", "E", "F", "G"]
    fmt = _format_dqa_cell_value
    esc = xml_escape

    chunks: list[str] = []
    batch: list[str] = []
    for r_idx, row in enumerate(df.itertuples(index=False, name=None), start=2):
        sev_val = str(row[1] or "").upper()
        if "CRITICAL" in sev_val:
            c_tok, l_tok = "@@CC@@", "@@CL@@"
        elif "MAJOR" in sev_val:
            c_tok, l_tok = "@@MC@@", "@@ML@@"
        else:
            c_tok, l_tok = "@@DC@@", "@@DL@@"

        parts = [f'<row r="{r_idx}" ht="20" customHeight="1">']
        for c_idx in range(7):
            tok = c_tok if c_idx < 2 else l_tok
            val_esc = esc(fmt(row[c_idx]))
            if val_esc:
                parts.append(
                    f'<c r="{col_letters[c_idx]}{r_idx}"{tok} t="inlineStr"><is><t>{val_esc}</t></is></c>'
                )
            else:
                parts.append(f'<c r="{col_letters[c_idx]}{r_idx}"{tok}/>')
        parts.append("</row>")
        batch.append("".join(parts))
        if len(batch) >= 2000:
            chunks.append("".join(batch))
            batch = []

    if batch:
        chunks.append("".join(batch))

    return "".join(chunks).encode("utf-8"), total_rows, "G"


def export_dqa_exceptions_sheet(
    workbook: openpyxl.Workbook,
    sheet_name: str,
    exceptions_df: pd.DataFrame | None = None,
    config: ExcelTemplateConfig | None = None,
    header_only: bool = False,
) -> openpyxl.worksheet.worksheet.Worksheet:
    """
    Renders DQA exceptions table into an openpyxl sheet.

    If exceptions_df is None or empty (0 exceptions), emits standard 7 column headers
    with an informational banner row per D-034:
    'No data quality exceptions detected. All records passed validation.'

    When header_only=True on non-empty tables, emits styled headers and 3 prototype
    rows (Critical/Major/Default) so OpenXML streaming can resolve exact styles.
    """
    if config is None:
        config = get_template_manager()

    if sheet_name in workbook.sheetnames:
        ws = workbook[sheet_name]
    else:
        ws = workbook.create_sheet(title=sheet_name)

    header_font = Font(name=config.fonts.header, size=config.fonts.size, bold=True)
    body_font = Font(name=config.fonts.body, size=config.fonts.size, bold=False)
    thin_side = Side(style="thin", color="000000")
    thin_border = Border(left=thin_side, right=thin_side, top=thin_side, bottom=thin_side)
    header_fill = PatternFill(start_color="D9D9D9", end_color="D9D9D9", fill_type="solid")
    clean_fill = PatternFill(start_color="E2EFDA", end_color="E2EFDA", fill_type="solid")
    critical_fill = PatternFill(start_color="FCE4D6", end_color="FCE4D6", fill_type="solid")
    major_fill = PatternFill(start_color="FFF2CC", end_color="FFF2CC", fill_type="solid")
    align_center = Alignment(horizontal="center", vertical="center")
    align_left = Alignment(horizontal="left", vertical="center")

    ws.freeze_panes = "A2"
    ws.sheet_view.showGridLines = True
    ws.row_dimensions[1].height = 24

    # Write Headers
    col_widths = {1: 18, 2: 12, 3: 20, 4: 18, 5: 22, 6: 28, 7: 35}
    for c_idx, col_name in enumerate(DQA_COLUMNS, start=1):
        cell = ws.cell(row=1, column=c_idx, value=col_name)
        cell.font = header_font
        cell.fill = header_fill
        cell.border = thin_border
        cell.alignment = align_center
        ws.column_dimensions[get_column_letter(c_idx)].width = col_widths.get(c_idx, 16)

    # Empty / Zero exceptions condition (D-034)
    if exceptions_df is None or exceptions_df.empty:
        ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=len(DQA_COLUMNS))
        info_cell = ws.cell(
            row=2,
            column=1,
            value="No data quality exceptions detected. All records passed validation.",
        )
        info_cell.font = Font(name=config.fonts.body, size=11, bold=True, color="385723")
        info_cell.fill = clean_fill
        info_cell.alignment = align_center
        for c in range(1, len(DQA_COLUMNS) + 1):
            ws.cell(row=2, column=c).border = thin_border
        ws.row_dimensions[2].height = 24
        return ws

    if header_only:
        proto_rows = [
            (2, critical_fill),
            (3, major_fill),
            (4, None),
        ]
        for r_idx, row_fill in proto_rows:
            ws.row_dimensions[r_idx].height = 20
            for c_idx, align in ((1, align_center), (3, align_left)):
                pcell = ws.cell(row=r_idx, column=c_idx, value="")
                pcell.font = body_font
                pcell.border = thin_border
                if row_fill is not None:
                    pcell.fill = row_fill
                pcell.alignment = align
        return ws

    df = _normalize_dqa_frame(exceptions_df)
    fmt = _format_dqa_cell_value

    # Populate exception rows without pandas iterrows overhead
    for r_idx, row in enumerate(df.itertuples(index=False, name=None), start=2):
        ws.row_dimensions[r_idx].height = 20
        severity_val = str(row[1] or "").upper()
        if "CRITICAL" in severity_val:
            row_fill = critical_fill
        elif "MAJOR" in severity_val:
            row_fill = major_fill
        else:
            row_fill = None

        for c_idx in range(1, 8):
            cell = ws.cell(row=r_idx, column=c_idx, value=fmt(row[c_idx - 1]))
            cell.font = body_font
            cell.border = thin_border
            if row_fill is not None:
                cell.fill = row_fill
            cell.alignment = align_center if c_idx <= 2 else align_left

    return ws


def export_dqa_exceptions_workbook(
    exceptions_df: pd.DataFrame | None,
    output_path: Path | str,
    config: ExcelTemplateConfig | None = None,
    xml_rows_bytes: bytes | None = None,
    total_rows: int | None = None,
    last_col_letter: str | None = None,
) -> Path:
    """Exports standalone DQA exceptions workbook, streaming large tables via OpenXML."""
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    is_large = exceptions_df is not None and len(exceptions_df) > 200

    wb = openpyxl.Workbook()
    default_sheet = wb.active
    if default_sheet is not None:
        wb.remove(default_sheet)

    export_dqa_exceptions_sheet(
        wb,
        "DQA_Exceptions",
        exceptions_df=exceptions_df,
        config=config,
        header_only=is_large,
    )
    wb.save(out)
    wb.close()

    if is_large and exceptions_df is not None:
        if xml_rows_bytes is None:
            xml_rows_bytes, total_rows, last_col_letter = generate_dqa_xml_rows(exceptions_df)
        inject_sheets_xml_bytes(
            out,
            {
                "DQA_Exceptions": {
                    "xml_rows_bytes": xml_rows_bytes,
                    "total_rows": total_rows,
                    "last_col_letter": last_col_letter,
                    "resolve_styles": True,
                }
            },
        )
    return out
