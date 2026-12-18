"""Lightweight workbook header and merged-cell inspector for SR consolidation.

Reads ONLY Rows 1-3 and merged-cell metadata without loading tens of thousands of
data rows into an openpyxl DOM, keeping peak RAM tiny on Streamlit Cloud.
Supports both .xlsx/.xlsm (XML + openpyxl metadata) and .xlsb/.xls (calamine).
"""

from __future__ import annotations

import datetime
import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any

from core.ingestion import normalize_token
from core.sr_consolidation.models import WorkbookHeaderMap

_CELL_REF_RE = re.compile(r"^([A-Z]+)(\d+)$")
_UNNAMED_HDR_RE = re.compile(r"^unnamed(?:\s*[:._-]\s*\d+)?$", re.IGNORECASE)
_SAMPLE_MAX_ROW = 250
_SAMPLE_MAX_VALS = 50
_MONTH_HINT_RE = re.compile(
    r"\b(?:JAN(?:UARY)?|FEB(?:RUARY)?|MAR(?:CH)?|APR(?:IL)?|MAY|JUN(?:E)?|"
    r"JUL(?:Y)?|AUG(?:UST)?|SEP(?:T|TEMBER)?|OCT(?:OBER)?|NOV(?:EMBER)?|DEC(?:EMBER)?)\b",
    re.IGNORECASE,
)
_NS_MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_NS_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


def _col_letters_to_idx(letters: str) -> int:
    """Convert Excel column letters ('A' -> 1, 'Z' -> 26, 'AA' -> 27)."""
    idx = 0
    for ch in letters:
        idx = idx * 26 + (ord(ch) - ord("A") + 1)
    return idx


def _parse_range_ref(ref: str) -> tuple[int, int, int, int] | None:
    """Parse 'T1:BT1' -> (min_row, max_row, min_col, max_col) 1-based."""
    parts = ref.split(":")
    if len(parts) != 2:
        return None
    m1 = _CELL_REF_RE.match(parts[0].strip().upper())
    m2 = _CELL_REF_RE.match(parts[1].strip().upper())
    if not m1 or not m2:
        return None
    return (
        int(m1.group(2)),
        int(m2.group(2)),
        _col_letters_to_idx(m1.group(1)),
        _col_letters_to_idx(m2.group(1)),
    )


def _excel_serial_to_date(val: Any) -> Any:
    """Convert numeric Excel serial dates (in Row 1 month banners) to datetime.date."""
    if isinstance(val, (datetime.datetime, datetime.date)):
        return val
    try:
        num = float(val)
        if 35000 <= num <= 65000:
            return datetime.date(1899, 12, 30) + datetime.timedelta(days=int(num))
    except (TypeError, ValueError):
        pass
    return val


def _detect_sheet(sheet_names: list[str], aliases: tuple[str, ...]) -> str | None:
    norm_aliases = {normalize_token(a) for a in aliases}
    for s in sheet_names:
        if normalize_token(s) in norm_aliases:
            return s
    return None


def _inspect_xlsx_xml(file_path: Path) -> WorkbookHeaderMap:
    """Ultra-fast, low-RAM XML parser for .xlsx/.xlsm Rows 1-3 + <mergeCells>."""
    with zipfile.ZipFile(file_path, "r") as zf:
        wb_xml = ET.fromstring(zf.read("xl/workbook.xml"))
        rels_xml = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
        rel_map = {rel.attrib["Id"]: rel.attrib["Target"] for rel in rels_xml}

        # Shared strings table (needed to resolve 's' cell types in Rows 1-3)
        shared_strings: list[str] = []
        if "xl/sharedStrings.xml" in zf.namelist():
            ss_root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in ss_root.findall(f"{{{_NS_MAIN}}}si"):
                texts = [t.text or "" for t in si.iter(f"{{{_NS_MAIN}}}t")]
                shared_strings.append("".join(texts))

        sheet_names: list[str] = []
        sheet_targets: dict[str, str] = {}
        sheets_node = wb_xml.find(f"{{{_NS_MAIN}}}sheets")
        if sheets_node is not None:
            for sh in sheets_node:
                name = sh.attrib.get("name", "")
                rid = sh.attrib.get(f"{{{_NS_REL}}}id", "")
                target = rel_map.get(rid, "").lstrip("/")
                if target and not target.startswith("xl/"):
                    target = f"xl/{target}"
                sheet_names.append(name)
                sheet_targets[name] = target

        reg_sheet = _detect_sheet(sheet_names, ("Register", "KP_Register", "Cohort_Register"))
        kp_sheet = _detect_sheet(sheet_names, ("KPLHIV", "KP_PLHIV", "PLHIV", "KPLHIV_Register"))

        def _read_top_rows(
            target: str,
        ) -> tuple[dict[int, dict[int, Any]], list[tuple[int, int, int, int]], int, dict[int, list[Any]]]:
            rows_map: dict[int, dict[int, Any]] = {1: {}, 2: {}, 3: {}}
            merges: list[tuple[int, int, int, int]] = []
            max_col = 0
            unnamed_1based: set[int] = set()
            unnamed_computed = False
            samples_0based: dict[int, list[Any]] = {}
            if not target or target not in zf.namelist():
                return rows_map, merges, max_col, samples_0based

            def _extract_cell_val(c_el: ET.Element, r_num: int) -> Any:
                c_type = c_el.attrib.get("t", "")
                if c_type == "s":
                    v_el = c_el.find(f"{{{_NS_MAIN}}}v")
                    if v_el is not None and v_el.text is not None:
                        s_idx = int(v_el.text)
                        if 0 <= s_idx < len(shared_strings):
                            return shared_strings[s_idx]
                    return None
                if c_type == "inlineStr":
                    return "".join(t.text or "" for t in c_el.iter(f"{{{_NS_MAIN}}}t"))
                if c_type == "str":
                    v_el = c_el.find(f"{{{_NS_MAIN}}}v")
                    return v_el.text if v_el is not None else None
                v_el = c_el.find(f"{{{_NS_MAIN}}}v")
                if v_el is not None and v_el.text is not None:
                    return _excel_serial_to_date(v_el.text) if r_num == 1 else v_el.text
                return None

            # Stream XML with iterparse so even a 50k-row sheet uses < 5 MB RAM
            with zf.open(target) as fh:
                for _event, elem in ET.iterparse(fh, events=("end",)):
                    tag = elem.tag
                    if tag == f"{{{_NS_MAIN}}}row":
                        r_num = int(elem.attrib.get("r", "0") or 0)
                        if r_num in (1, 2, 3):
                            for c_el in elem.findall(f"{{{_NS_MAIN}}}c"):
                                ref = c_el.attrib.get("r", "")
                                m = _CELL_REF_RE.match(ref)
                                if not m:
                                    continue
                                col_idx = _col_letters_to_idx(m.group(1))
                                max_col = max(max_col, col_idx)
                                val = _extract_cell_val(c_el, r_num)
                                if val is not None:
                                    rows_map[r_num][col_idx] = val
                        elif 4 <= r_num <= _SAMPLE_MAX_ROW:
                            if not unnamed_computed:
                                unnamed_computed = True
                                last_r3 = max(
                                    (c for c, v in rows_map[3].items() if v is not None and str(v).strip() != ""),
                                    default=max_col,
                                )
                                for c_i in range(1, last_r3 + 1):
                                    hdr_v = str(rows_map[3].get(c_i) or "").strip()
                                    if not hdr_v or _UNNAMED_HDR_RE.match(hdr_v):
                                        unnamed_1based.add(c_i)
                            if unnamed_1based:
                                for c_el in elem.findall(f"{{{_NS_MAIN}}}c"):
                                    ref = c_el.attrib.get("r", "")
                                    m = _CELL_REF_RE.match(ref)
                                    if not m:
                                        continue
                                    col_idx = _col_letters_to_idx(m.group(1))
                                    if col_idx not in unnamed_1based:
                                        continue
                                    bucket = samples_0based.setdefault(col_idx - 1, [])
                                    if len(bucket) >= _SAMPLE_MAX_VALS:
                                        continue
                                    val = _extract_cell_val(c_el, r_num)
                                    if val is not None and str(val).strip() != "":
                                        bucket.append(val)
                        elem.clear()
                    elif tag == f"{{{_NS_MAIN}}}mergeCell":
                        rng = _parse_range_ref(elem.attrib.get("ref", ""))
                        if rng is not None and rng[0] <= 3:
                            merges.append(rng)
                            max_col = max(max_col, rng[3])
                        elem.clear()
            return rows_map, merges, max_col, samples_0based

        reg_r1: list[Any] = []
        reg_r2: list[Any] = []
        reg_r3: list[str] = []
        reg_max_col = 0
        merged_count = 0
        reg_samples: dict[int, list[Any]] = {}

        if reg_sheet:
            rows_map, merges, reg_max_col, reg_samples = _read_top_rows(sheet_targets[reg_sheet])
            merged_count = len(merges)
            # Propagate merged cell top-left values across every cell in rows 1-3
            for min_r, max_r, min_c, max_c in merges:
                top_val = rows_map.get(min_r, {}).get(min_c)
                if top_val is None:
                    continue
                for rr in range(min_r, min(max_r, 3) + 1):
                    for cc in range(min_c, max_c + 1):
                        rows_map[rr].setdefault(cc, top_val)

            # Trim trailing completely empty columns beyond last Row 3 header
            last_hdr = max(
                (c for c, v in rows_map[3].items() if v is not None and str(v).strip() != ""),
                default=reg_max_col,
            )
            reg_max_col = last_hdr
            reg_r1_raw = [rows_map[1].get(c) for c in range(1, reg_max_col + 1)]
            reg_r2_raw = [rows_map[2].get(c) for c in range(1, reg_max_col + 1)]
            # Forward-fill unmerged Row 1 / Row 2 month banners starting at the first
            # encounter month column (handles Paste-Special->Values or shifted merges).
            first_m_idx = _find_first_month_col(reg_r1_raw, reg_r2_raw)
            reg_r1 = _forward_fill_row(reg_r1_raw, start_col_0based=first_m_idx)
            reg_r2 = _forward_fill_row(reg_r2_raw, start_col_0based=first_m_idx)
            reg_r3 = [
                str(rows_map[3].get(c)) if rows_map[3].get(c) is not None else ""
                for c in range(1, reg_max_col + 1)
            ]

        kp_r3: list[str] = []
        kp_max_col = 0
        kp_samples: dict[int, list[Any]] = {}
        if kp_sheet:
            kp_rows, _kp_merges, kp_max_col, kp_samples = _read_top_rows(sheet_targets[kp_sheet])
            last_kp_hdr = max(
                (c for c, v in kp_rows[3].items() if v is not None and str(v).strip() != ""),
                default=kp_max_col,
            )
            kp_max_col = last_kp_hdr
            kp_r3 = [
                str(kp_rows[3].get(c)) if kp_rows[3].get(c) is not None else ""
                for c in range(1, kp_max_col + 1)
            ]

        return WorkbookHeaderMap(
            file_name=file_path.name,
            sheet_names=sheet_names,
            register_sheet=reg_sheet,
            kplhiv_sheet=kp_sheet,
            register_max_col=reg_max_col,
            kplhiv_max_col=kp_max_col,
            reg_row1=reg_r1,
            reg_row2=reg_r2,
            reg_row3=reg_r3,
            kplhiv_row3=kp_r3,
            reg_unnamed_samples=reg_samples,
            kplhiv_unnamed_samples=kp_samples,
            merged_ranges_count=merged_count,
        )


def _has_month_hint(val: Any) -> bool:
    if isinstance(val, (datetime.datetime, datetime.date)):
        return True
    if val is None:
        return False
    return bool(_MONTH_HINT_RE.search(str(val)))


def _find_first_month_col(r1: list[Any], r2: list[Any]) -> int:
    """Locate the 0-based index of the first column carrying a month banner in Row 1 or Row 2."""
    n = max(len(r1), len(r2))
    for i in range(n):
        v1 = r1[i] if i < len(r1) else None
        v2 = r2[i] if i < len(r2) else None
        if _has_month_hint(v1) or _has_month_hint(v2):
            return i
    return n


def _forward_fill_row(vals: list[Any], start_col_0based: int = 19) -> list[Any]:
    """Forward-fill non-empty banner values across merged/unmerged spans."""
    out = list(vals)
    last_val: Any = None
    for idx in range(start_col_0based, len(out)):
        v = out[idx]
        if v is not None and str(v).strip() != "":
            last_val = v
        elif last_val is not None:
            out[idx] = last_val
    return out


def _inspect_binary_workbook(file_path: Path) -> WorkbookHeaderMap:
    """Read Rows 1-3 of .xlsb / .xls workbooks without loading full data."""
    ext = file_path.suffix.lower()
    sheet_names: list[str] = []
    reg_r1: list[Any] = []
    reg_r2: list[Any] = []
    reg_r3: list[str] = []
    kp_r3: list[str] = []
    reg_samples: dict[int, list[Any]] = {}
    kp_samples: dict[int, list[Any]] = {}

    def _collect_unnamed_samples_from_rows(
        row3_hdrs: list[str], data_rows: list[list[Any]]
    ) -> dict[int, list[Any]]:
        unnamed_idxs = [
            i for i, h in enumerate(row3_hdrs) if not h.strip() or _UNNAMED_HDR_RE.match(h.strip())
        ]
        if not unnamed_idxs:
            return {}
        out: dict[int, list[Any]] = {i: [] for i in unnamed_idxs}
        for row in data_rows:
            for ci in unnamed_idxs:
                if len(out[ci]) >= _SAMPLE_MAX_VALS or ci >= len(row):
                    continue
                v = row[ci]
                if v is not None and str(v).strip() != "":
                    out[ci].append(v)
        return out

    if ext == ".xlsb":
        from pyxlsb import open_workbook

        with open_workbook(str(file_path)) as wb:
            sheet_names = list(wb.sheets)
            reg_sheet = _detect_sheet(sheet_names, ("Register", "KP_Register", "Cohort_Register"))
            kp_sheet = _detect_sheet(sheet_names, ("KPLHIV", "KP_PLHIV", "PLHIV", "KPLHIV_Register"))

            if reg_sheet:
                top3: list[list[Any]] = []
                sample_rows: list[list[Any]] = []
                unnamed_reg_idxs: list[int] = []
                with wb.get_sheet(reg_sheet) as sh:
                    for idx, row in enumerate(sh.rows()):
                        if idx < 3:
                            top3.append([c.v for c in row])
                            if idx == 2:
                                max_c_tmp = max(
                                    (i + 1 for i, v in enumerate(top3[2]) if v is not None and str(v).strip() != ""),
                                    default=len(top3[2]),
                                )
                                unnamed_reg_idxs = [
                                    i
                                    for i in range(max_c_tmp)
                                    if i >= len(top3[2])
                                    or top3[2][i] is None
                                    or not str(top3[2][i]).strip()
                                    or _UNNAMED_HDR_RE.match(str(top3[2][i]).strip())
                                ]
                                if not unnamed_reg_idxs:
                                    break
                        elif idx <= _SAMPLE_MAX_ROW:
                            sample_rows.append([c.v for c in row])
                        else:
                            break
                while len(top3) < 3:
                    top3.append([])
                max_c = max(
                    (i + 1 for i, v in enumerate(top3[2]) if v is not None and str(v).strip() != ""),
                    default=len(top3[2]),
                )
                r1_raw = [_excel_serial_to_date(top3[0][i] if i < len(top3[0]) else None) for i in range(max_c)]
                r2_raw = [top3[1][i] if i < len(top3[1]) else None for i in range(max_c)]
                first_m_idx = _find_first_month_col(r1_raw, r2_raw)
                reg_r1 = _forward_fill_row(r1_raw, start_col_0based=first_m_idx)
                reg_r2 = _forward_fill_row(r2_raw, start_col_0based=first_m_idx)
                reg_r3 = [str(top3[2][i]) if i < len(top3[2]) and top3[2][i] is not None else "" for i in range(max_c)]
                if sample_rows:
                    reg_samples = _collect_unnamed_samples_from_rows(reg_r3, sample_rows)

            if kp_sheet:
                kp_top3: list[list[Any]] = []
                kp_sample_rows: list[list[Any]] = []
                with wb.get_sheet(kp_sheet) as sh:
                    for idx, row in enumerate(sh.rows()):
                        if idx < 3:
                            kp_top3.append([c.v for c in row])
                            if idx == 2:
                                max_k_tmp = max(
                                    (i + 1 for i, v in enumerate(kp_top3[2]) if v is not None and str(v).strip() != ""),
                                    default=len(kp_top3[2]),
                                )
                                has_un = any(
                                    i >= len(kp_top3[2])
                                    or kp_top3[2][i] is None
                                    or not str(kp_top3[2][i]).strip()
                                    or _UNNAMED_HDR_RE.match(str(kp_top3[2][i]).strip())
                                    for i in range(max_k_tmp)
                                )
                                if not has_un:
                                    break
                        elif idx <= _SAMPLE_MAX_ROW:
                            kp_sample_rows.append([c.v for c in row])
                        else:
                            break
                if len(kp_top3) >= 3:
                    max_k = max(
                        (i + 1 for i, v in enumerate(kp_top3[2]) if v is not None and str(v).strip() != ""),
                        default=len(kp_top3[2]),
                    )
                    kp_r3 = [
                        str(kp_top3[2][i]) if i < len(kp_top3[2]) and kp_top3[2][i] is not None else ""
                        for i in range(max_k)
                    ]
                    if kp_sample_rows:
                        kp_samples = _collect_unnamed_samples_from_rows(kp_r3, kp_sample_rows)
    else:
        from python_calamine import CalamineWorkbook

        wb = CalamineWorkbook.from_path(str(file_path))
        sheet_names = list(wb.sheet_names)
        reg_sheet = _detect_sheet(sheet_names, ("Register", "KP_Register", "Cohort_Register"))
        kp_sheet = _detect_sheet(sheet_names, ("KPLHIV", "KP_PLHIV", "PLHIV", "KPLHIV_Register"))
        if reg_sheet:
            all_rows = wb.get_sheet_by_name(reg_sheet).to_python(skip_empty_area=False)
            rows = all_rows[:3]
            while len(rows) < 3:
                rows.append([])
            max_c = max(
                (i + 1 for i, v in enumerate(rows[2]) if v is not None and str(v).strip() != ""),
                default=len(rows[2]),
            )
            r1_raw = [_excel_serial_to_date(rows[0][i] if i < len(rows[0]) else None) for i in range(max_c)]
            r2_raw = [rows[1][i] if i < len(rows[1]) else None for i in range(max_c)]
            first_m_idx = _find_first_month_col(r1_raw, r2_raw)
            reg_r1 = _forward_fill_row(r1_raw, start_col_0based=first_m_idx)
            reg_r2 = _forward_fill_row(r2_raw, start_col_0based=first_m_idx)
            reg_r3 = [str(rows[2][i]) if i < len(rows[2]) and rows[2][i] is not None else "" for i in range(max_c)]
            reg_samples = _collect_unnamed_samples_from_rows(reg_r3, all_rows[3:_SAMPLE_MAX_ROW])
        if kp_sheet:
            all_kp_rows = wb.get_sheet_by_name(kp_sheet).to_python(skip_empty_area=False)
            kp_rows = all_kp_rows[:3]
            if len(kp_rows) >= 3:
                max_k = max(
                    (i + 1 for i, v in enumerate(kp_rows[2]) if v is not None and str(v).strip() != ""),
                    default=len(kp_rows[2]),
                )
                kp_r3 = [
                    str(kp_rows[2][i]) if i < len(kp_rows[2]) and kp_rows[2][i] is not None else ""
                    for i in range(max_k)
                ]
                kp_samples = _collect_unnamed_samples_from_rows(kp_r3, all_kp_rows[3:_SAMPLE_MAX_ROW])

    return WorkbookHeaderMap(
        file_name=file_path.name,
        sheet_names=sheet_names,
        register_sheet=reg_sheet,
        kplhiv_sheet=kp_sheet,
        register_max_col=len(reg_r3),
        kplhiv_max_col=len(kp_r3),
        reg_row1=reg_r1,
        reg_row2=reg_r2,
        reg_row3=reg_r3,
        kplhiv_row3=kp_r3,
        reg_unnamed_samples=reg_samples,
        kplhiv_unnamed_samples=kp_samples,
        merged_ranges_count=0,
    )


def inspect_sr_workbook_headers(file_path: str | Path) -> WorkbookHeaderMap:
    """Inspect Rows 1-3 and merged-cell headers of an SR workbook (.xlsx/.xlsm/.xlsb/.xls)."""
    p = Path(file_path)
    ext = p.suffix.lower()
    if ext in {".xlsx", ".xlsm"}:
        return _inspect_xlsx_xml(p)
    return _inspect_binary_workbook(p)
