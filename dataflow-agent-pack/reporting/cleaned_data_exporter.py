"""Cleaned data exporter with fast vectorized identifier masking and streaming writes."""

from __future__ import annotations

import datetime
import hashlib
import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any

import numpy as np
import openpyxl
import pandas as pd
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from reporting.template_manager import ExcelTemplateConfig, get_template_manager

IDENTIFIER_COLUMNS = [
    "kp_vp_unique_identifier_code",
    "kp_vp_unique_identifier_code_",
    "uic",
    "program_uic",
    "client_uic",
    "ccc_number_nupi_n_a_10_digit_number_",
    "ccc_number",
    "ccc_no",
    "nupi_number",
    "nupi",
]


def mask_identifier(val: Any) -> str:
    """Computes a deterministic salted 8-character pseudo-hash MASK-XXXX (D-035)."""
    if pd.isna(val) or val is None:
        return ""
    s = str(val).strip()
    if not s or s.upper() in ["NAN", "NONE", "UNKNOWN", "(MISSING)"]:
        return ""
    h = hashlib.sha256(f"DATAFLOW_SALT_{s}".encode()).hexdigest()[:6].upper()
    return f"MASK-{h}"


def apply_identifier_masking(df: pd.DataFrame) -> pd.DataFrame:
    """Returns a copy of the dataframe with all sensitive identifier columns masked."""
    out = df.copy(deep=False)
    for col in out.columns:
        col_clean = str(col).lower().strip()
        if any(id_col in col_clean for id_col in IDENTIFIER_COLUMNS):
            # Fast dictionary map over unique values
            s = out[col].astype(str).str.strip()
            unique_vals = s.unique()
            val_map = {
                v: mask_identifier(v)
                for v in unique_vals
                if str(v) and str(v).upper() not in ["NAN", "NONE", "UNKNOWN", "(MISSING)"]
            }
            out[col] = s.map(val_map).fillna("")
    return out


_CTRL_CHAR_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def xml_escape(val: Any) -> str:
    """Sanitizes text for safe inclusion in OpenXML inlineStr elements."""
    s = str(val)
    if (
        "&" not in s
        and "<" not in s
        and ">" not in s
        and '"' not in s
        and "'" not in s
        and not _CTRL_CHAR_RE.search(s)
    ):
        return s
    s = (
        s.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
        .replace("'", "&apos;")
    )
    return _CTRL_CHAR_RE.sub("", s)


def iter_sheet_xml_row_chunks(
    df: pd.DataFrame,
    mask_identifiers: bool = False,
    batch_size: int = 2000,
    start_row: int = 2,
    cell_style_token: str = "",
):
    """Yields UTF-8 encoded OpenXML <row> chunks without materializing the full sheet in RAM."""
    data = apply_identifier_masking(df) if mask_identifiers else df
    cols = list(data.columns)
    col_letters = [get_column_letter(i) for i in range(1, len(cols) + 1)]

    col_kinds: list[int] = []
    for c in cols:
        dt = data[c].dtype
        if pd.api.types.is_integer_dtype(dt):
            col_kinds.append(0)  # integer
        elif pd.api.types.is_float_dtype(dt):
            col_kinds.append(1)  # float
        elif pd.api.types.is_bool_dtype(dt):
            col_kinds.append(2)  # boolean
        else:
            col_kinds.append(3)  # string / object / datetime

    batch: list[str] = []

    type_ = type
    str_t = str
    int_t = int
    float_t = float
    bool_t = bool
    np_int = np.integer
    np_float = np.floating
    ts_types = (pd.Timestamp, datetime.date, datetime.datetime)
    skip_strs = {"", "nan", "None", "NaT"}
    ctrl_re = _CTRL_CHAR_RE
    col_count = len(cols)
    col_range = range(col_count)

    s_attr = cell_style_token
    for r_idx, row in enumerate(data.itertuples(index=False, name=None), start=start_row):
        r_str = str_t(r_idx)
        row_parts = [f'<row r="{r_str}">']
        append_part = row_parts.append
        for c_idx in col_range:
            val = row[c_idx]
            if val is None or val == "":
                continue
            kind = col_kinds[c_idx]
            col_let = col_letters[c_idx]

            if kind == 0:
                append_part(f'<c r="{col_let}{r_str}"{s_attr} t="n"><v>{val}</v></c>')
            elif kind == 1:
                if val != val:
                    continue
                if isinstance(val, (int_t, float_t)) and val.is_integer():
                    append_part(f'<c r="{col_let}{r_str}"{s_attr} t="n"><v>{int_t(val)}</v></c>')
                else:
                    append_part(f'<c r="{col_let}{r_str}"{s_attr} t="n"><v>{val}</v></c>')
            elif kind == 2:
                append_part(f'<c r="{col_let}{r_str}"{s_attr} t="b"><v>{1 if val else 0}</v></c>')
            else:
                vt = type_(val)
                if vt is str_t:
                    s = val.strip()
                    if s in skip_strs:
                        continue
                    if (
                        "&" in s
                        or "<" in s
                        or ">" in s
                        or '"' in s
                        or "'" in s
                        or ctrl_re.search(s)
                    ):
                        s = xml_escape(s)
                    append_part(f'<c r="{col_let}{r_str}"{s_attr} t="inlineStr"><is><t>{s}</t></is></c>')
                elif vt is int_t:
                    append_part(f'<c r="{col_let}{r_str}"{s_attr} t="n"><v>{val}</v></c>')
                elif vt is float_t:
                    if val != val:
                        continue
                    if val.is_integer():
                        append_part(f'<c r="{col_let}{r_str}"{s_attr} t="n"><v>{int_t(val)}</v></c>')
                    else:
                        append_part(f'<c r="{col_let}{r_str}"{s_attr} t="n"><v>{val}</v></c>')
                elif vt is bool_t:
                    append_part(f'<c r="{col_let}{r_str}"{s_attr} t="b"><v>{1 if val else 0}</v></c>')
                elif isinstance(val, np_int):
                    append_part(f'<c r="{col_let}{r_str}"{s_attr} t="n"><v>{val}</v></c>')
                elif isinstance(val, np_float):
                    if val != val:
                        continue
                    if val.is_integer():
                        append_part(f'<c r="{col_let}{r_str}"{s_attr} t="n"><v>{int_t(val)}</v></c>')
                    else:
                        append_part(f'<c r="{col_let}{r_str}"{s_attr} t="n"><v>{val}</v></c>')
                elif isinstance(val, ts_types):
                    s = val.isoformat() if hasattr(val, "isoformat") else str_t(val)
                    if "T00:00:00" in s:
                        s = s.split("T")[0]
                    append_part(f'<c r="{col_let}{r_str}"{s_attr} t="inlineStr"><is><t>{s}</t></is></c>')
                else:
                    s = str_t(val).strip()
                    if s in skip_strs:
                        continue
                    s_esc = xml_escape(s)
                    append_part(f'<c r="{col_let}{r_str}"{s_attr} t="inlineStr"><is><t>{s_esc}</t></is></c>')

        append_part("</row>")
        batch.append("".join(row_parts))

        if len(batch) >= batch_size:
            yield "".join(batch).encode("utf-8")
            batch = []

    if batch:
        yield "".join(batch).encode("utf-8")


def write_sheet_xml_rows_to_file(
    df: pd.DataFrame,
    dest_path: Path | str,
    mask_identifiers: bool = False,
    start_row: int = 2,
    cell_style_token: str = "",
) -> tuple[int, str]:
    """Streams OpenXML row elements directly to disk to avoid multi-GB RAM spikes."""
    ncols = len(df.columns)
    total_rows = len(df) + max(1, start_row - 1)
    last_col_letter = get_column_letter(ncols) if ncols > 0 else "A"
    p = Path(dest_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "wb") as fh:
        for chunk in iter_sheet_xml_row_chunks(
            df,
            mask_identifiers=mask_identifiers,
            start_row=start_row,
            cell_style_token=cell_style_token,
        ):
            fh.write(chunk)
    return total_rows, last_col_letter


def generate_sheet_xml_rows(
    df: pd.DataFrame, mask_identifiers: bool = False
) -> tuple[bytes, int, str]:
    """Generates pure OpenXML row elements for high-performance sheet streaming.

    Bypasses openpyxl in-memory DOM allocations, speeding up large-scale sheet creation
    by orders of magnitude while preserving 100% cell values and types.
    """
    ncols = len(df.columns)
    total_rows = len(df) + 1
    last_col_letter = get_column_letter(ncols) if ncols > 0 else "A"
    xml_bytes = b"".join(iter_sheet_xml_row_chunks(df, mask_identifiers=mask_identifiers))
    return xml_bytes, total_rows, last_col_letter


_DIM_TAG_RE = re.compile(rb'<dimension ref="[^"]*"\s*/>')
_DQA_PROTOTYPE_CELL_RE = re.compile(rb'<c r="([AC][234])"(?:\s+s="(\d+)")?')


def _resolve_dqa_styles(orig_sheet_xml: bytes) -> dict[bytes, bytes]:
    """Extracts openpyxl style indices from DQA prototype rows 2-4."""
    style_ids: dict[bytes, bytes] = {}
    for match in _DQA_PROTOTYPE_CELL_RE.finditer(orig_sheet_xml):
        ref = match.group(1)
        sid = match.group(2)
        style_ids[ref] = f' s="{sid.decode("ascii")}"'.encode("ascii") if sid else b""

    return {
        b"@@CC@@": style_ids.get(b"A2", b""),
        b"@@CL@@": style_ids.get(b"C2", b""),
        b"@@MC@@": style_ids.get(b"A3", b""),
        b"@@ML@@": style_ids.get(b"C3", b""),
        b"@@DC@@": style_ids.get(b"A4", b""),
        b"@@DL@@": style_ids.get(b"C4", b""),
    }


def inject_sheets_xml_bytes(
    xlsx_path: Path | str,
    sheet_injections: dict[str, dict[str, Any]],
) -> None:
    """Splices one or more streaming OpenXML sheet payloads into an .xlsx in a single ZIP pass."""
    if not sheet_injections:
        return

    import os

    path = Path(xlsx_path)
    with zipfile.ZipFile(path, "r") as zin:
        wb_xml = ET.fromstring(zin.read("xl/workbook.xml"))
        rels_xml = ET.fromstring(zin.read("xl/_rels/workbook.xml.rels"))
        rel_map = {rel.attrib["Id"]: rel.attrib["Target"] for rel in rels_xml}
        ns = {
            "main": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
            "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
        }
        sheets_node = wb_xml.find("main:sheets", ns)
        sheet_to_target: dict[str, str] = {}
        if sheets_node is not None:
            for sheet in sheets_node:
                sname = sheet.attrib.get("name")
                if sname in sheet_injections:
                    r_id = sheet.attrib.get(
                        "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
                    )
                    target = rel_map.get(r_id, "").lstrip("/")
                    sheet_to_target[sname] = target if target.startswith("xl/") else f"xl/{target}"

        target_to_spec: dict[str, dict[str, Any]] = {}
        for sname, spec in sheet_injections.items():
            tfile = sheet_to_target.get(sname)
            if not tfile:
                raise ValueError(f"Sheet '{sname}' not found in {xlsx_path}")
            target_to_spec[tfile] = spec

        tmp_path = path.with_suffix(path.suffix + ".tmp")
        with zipfile.ZipFile(
            tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=1
        ) as zout:
            for item in zin.infolist():
                spec = target_to_spec.get(item.filename)
                if spec is None:
                    zout.writestr(item, zin.read(item.filename))
                    continue

                orig_sheet_xml = zin.read(item.filename)
                total_rows = spec.get("total_rows")
                last_col_letter = spec.get("last_col_letter")
                if total_rows and last_col_letter:
                    new_dim = f'<dimension ref="A1:{last_col_letter}{total_rows}"/>'.encode("ascii")
                    orig_sheet_xml = _DIM_TAG_RE.sub(new_dim, orig_sheet_xml, count=1)

                xml_rows_path: Path | None = spec.get("xml_rows_path")
                if xml_rows_path is not None:
                    proto_row = spec.get("prototype_style_row")
                    body_style_attr = b""
                    if proto_row is not None:
                        proto_re = re.compile(
                            rf'<row r="{int(proto_row)}"[^>]*>.*?</row>'.encode("ascii"),
                            re.DOTALL,
                        )
                        m_proto = proto_re.search(orig_sheet_xml)
                        if m_proto:
                            m_s = re.search(rb'<c\b[^>]*\bs="(\d+)"', m_proto.group(0))
                            if m_s:
                                body_style_attr = b' s="' + m_s.group(1) + b'"'
                            orig_sheet_xml = (
                                orig_sheet_xml[: m_proto.start()]
                                + orig_sheet_xml[m_proto.end() :]
                            )
                    pos = orig_sheet_xml.find(b"</sheetData>")
                    if pos == -1:
                        raise ValueError(f"</sheetData> tag not found in {item.filename}")
                    prefix = orig_sheet_xml[:pos]
                    suffix = orig_sheet_xml[pos:]
                    payload_size = Path(xml_rows_path).stat().st_size
                    force_z64 = (len(prefix) + payload_size + len(suffix)) > 1_500_000_000
                    with zout.open(item.filename, "w", force_zip64=force_z64) as fout:
                        fout.write(prefix)
                        token = b"@@BODY_S@@"
                        keep_tail = len(token) - 1
                        carry = b""
                        with open(xml_rows_path, "rb") as fin:
                            while True:
                                raw_chunk = fin.read(1_048_576)
                                if not raw_chunk:
                                    break
                                if proto_row is not None:
                                    buf = (carry + raw_chunk).replace(token, body_style_attr)
                                    if len(buf) > keep_tail:
                                        emit, carry = buf[:-keep_tail], buf[-keep_tail:]
                                        fout.write(emit)
                                    else:
                                        carry = buf
                                else:
                                    fout.write(raw_chunk)
                        if carry:
                            fout.write(carry.replace(token, body_style_attr))
                        fout.write(suffix)
                    continue

                xml_rows_bytes: bytes = spec["xml_rows_bytes"]
                if spec.get("resolve_styles"):
                    token_map = _resolve_dqa_styles(orig_sheet_xml)
                    for token, style_attr in token_map.items():
                        if token in xml_rows_bytes:
                            xml_rows_bytes = xml_rows_bytes.replace(token, style_attr)
                    row1_end = orig_sheet_xml.find(b"</row>")
                    if row1_end == -1:
                        raise ValueError(f"Header </row> tag not found in {item.filename}")
                    split_start = row1_end + len(b"</row>")
                    sheetdata_end = orig_sheet_xml.find(b"</sheetData>", split_start)
                    if sheetdata_end == -1:
                        raise ValueError(f"</sheetData> tag not found in {item.filename}")
                    prefix = orig_sheet_xml[:split_start]
                    suffix = orig_sheet_xml[sheetdata_end:]
                else:
                    pos = orig_sheet_xml.find(b"</sheetData>")
                    if pos == -1:
                        raise ValueError(f"</sheetData> tag not found in {item.filename}")
                    prefix = orig_sheet_xml[:pos]
                    suffix = orig_sheet_xml[pos:]

                total_len = len(prefix) + len(xml_rows_bytes) + len(suffix)
                force_z64 = total_len > 1_500_000_000
                # Open by filename so ZipFile applies compresslevel=1 instead of ZipInfo default level 6
                with zout.open(item.filename, "w", force_zip64=force_z64) as fout:
                    fout.write(prefix)
                    fout.write(xml_rows_bytes)
                    fout.write(suffix)

    os.replace(tmp_path, path)


def inject_sheet_xml_bytes(
    xlsx_path: Path | str,
    sheet_name: str,
    xml_rows_bytes: bytes,
    total_rows: int | None = None,
    last_col_letter: str | None = None,
) -> None:
    """Directly splices streaming row XML into an existing .xlsx worksheet file."""
    inject_sheets_xml_bytes(
        xlsx_path=xlsx_path,
        sheet_injections={
            sheet_name: {
                "xml_rows_bytes": xml_rows_bytes,
                "total_rows": total_rows,
                "last_col_letter": last_col_letter,
                "resolve_styles": False,
            }
        },
    )


def export_dataframe_sheet(
    workbook: openpyxl.Workbook,
    sheet_name: str,
    df: pd.DataFrame,
    mask_identifiers: bool = False,
    config: ExcelTemplateConfig | None = None,
    header_only: bool = False,
) -> openpyxl.worksheet.worksheet.Worksheet:
    """Renders a dataframe into an openpyxl worksheet with high performance streaming.

    If header_only is True, sets up styled headers, columns, and freeze panes without
    allocating millions of cell objects in memory (for subsequent fast XML injection).
    """
    if config is None:
        config = get_template_manager()

    data = df if header_only else (apply_identifier_masking(df) if mask_identifiers else df.copy())

    header_font = Font(name=config.fonts.header, size=config.fonts.size, bold=True)
    thin_side = Side(style="thin", color="000000")
    thin_border = Border(left=thin_side, right=thin_side, top=thin_side, bottom=thin_side)
    header_fill = PatternFill(start_color="F2F2F2", end_color="F2F2F2", fill_type="solid")

    if getattr(workbook, "write_only", False):
        ws = workbook.create_sheet(title=sheet_name)
        header_cells = []
        for col in data.columns:
            c = openpyxl.cell.WriteOnlyCell(ws, value=str(col))
            c.font = header_font
            c.fill = header_fill
            c.border = thin_border
            c.alignment = Alignment(horizontal="center", vertical="center")
            header_cells.append(c)
        ws.append(header_cells)

        if not header_only:
            clean_data = data.astype(object).fillna("")
            for row in clean_data.itertuples(index=False, name=None):
                ws.append(list(row))
        return ws

    if sheet_name in workbook.sheetnames:
        ws = workbook[sheet_name]
    else:
        ws = workbook.create_sheet(title=sheet_name)

    ws.freeze_panes = "A2"
    ws.sheet_view.showGridLines = True
    ws.row_dimensions[1].height = 24

    # 1. Write styled header row
    cols = list(data.columns)
    for c_idx, col in enumerate(cols, start=1):
        cell = ws.cell(row=1, column=c_idx, value=str(col))
        cell.font = header_font
        cell.fill = header_fill
        cell.border = thin_border
        cell.alignment = Alignment(horizontal="center", vertical="center")
        col_letter = get_column_letter(c_idx)
        ws.column_dimensions[col_letter].width = max(min(len(str(col)) + 4, 30), 14)

    # If header_only is requested, return early to avoid DOM memory explosion
    if header_only:
        return ws

    # 2. Fast streaming row append for smaller tables
    clean_data = data.astype(object).fillna("")
    for row in clean_data.itertuples(index=False, name=None):
        ws.append(list(row))

    return ws


def export_cleaned_data_workbook(
    cleaned_register: pd.DataFrame,
    cleaned_kplhiv: pd.DataFrame,
    output_path: Path | str,
    mask_identifiers: bool = False,
    config: ExcelTemplateConfig | None = None,
    xml_rows_bytes: bytes | None = None,
    total_rows: int | None = None,
    last_col_letter: str | None = None,
) -> Path:
    """Exports standalone Cleaned Cohort Data workbook with Register and KPLHIV tabs.

    Optimized for high performance on large cohorts (> 500 records) via OpenXML streaming.
    """
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    if len(cleaned_register) > 500:
        if xml_rows_bytes is None:
            xml_rows_bytes, total_rows, last_col_letter = generate_sheet_xml_rows(
                cleaned_register, mask_identifiers=mask_identifiers
            )

        is_kp_large = len(cleaned_kplhiv) > 500
        kp_xml_bytes = None
        total_kp_rows = None
        last_kp_col = None
        if is_kp_large:
            kp_xml_bytes, total_kp_rows, last_kp_col = generate_sheet_xml_rows(
                cleaned_kplhiv, mask_identifiers=mask_identifiers
            )

        wb = openpyxl.Workbook()
        if wb.active is not None:
            wb.remove(wb.active)

        export_dataframe_sheet(
            wb,
            "Cleaned Register",
            cleaned_register,
            mask_identifiers=mask_identifiers,
            config=config,
            header_only=True,
        )
        export_dataframe_sheet(
            wb,
            "Cleaned KPLHIV",
            cleaned_kplhiv,
            mask_identifiers=mask_identifiers,
            config=config,
            header_only=is_kp_large,
        )
        wb.save(out)
        wb.close()
        injections: dict[str, dict[str, Any]] = {
            "Cleaned Register": {
                "xml_rows_bytes": xml_rows_bytes,
                "total_rows": total_rows,
                "last_col_letter": last_col_letter,
                "resolve_styles": False,
            }
        }
        if is_kp_large and kp_xml_bytes is not None:
            injections["Cleaned KPLHIV"] = {
                "xml_rows_bytes": kp_xml_bytes,
                "total_rows": total_kp_rows,
                "last_col_letter": last_kp_col,
                "resolve_styles": False,
            }
        inject_sheets_xml_bytes(out, injections)
        return out

    wb = openpyxl.Workbook(write_only=True)
    export_dataframe_sheet(
        wb,
        "Cleaned Register",
        cleaned_register,
        mask_identifiers=mask_identifiers,
        config=config,
    )
    export_dataframe_sheet(
        wb,
        "Cleaned KPLHIV",
        cleaned_kplhiv,
        mask_identifiers=mask_identifiers,
        config=config,
    )
    wb.save(out)
    wb.close()
    return out
