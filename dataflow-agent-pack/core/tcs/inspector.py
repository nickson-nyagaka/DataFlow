"""Lightweight workbook inspector for TCS (Treatment Care and Support) trackers.

Dynamically locates the Register header row (typically Row 6) and month-banner row
(typically Row 5), reads genuine Excel date values (e.g. datetime.date(2027, 2, 1)
displayed as 'Feb-27') as well as textual month labels, and samples observations for
any unnamed header columns without loading large workbooks into an openpyxl DOM.
"""

from __future__ import annotations

import datetime
import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any

from core.ingestion import normalize_token
from core.tcs.models import TCSHeaderMap

_CELL_REF_RE = re.compile(r"^([A-Z]+)(\d+)$")
_UNNAMED_HDR_RE = re.compile(r"^unnamed(?:\s*[:._-]\s*\d+)?$", re.IGNORECASE)
_NS_MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_NS_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"

_SAMPLE_MAX_ROW = 250
_SAMPLE_MAX_VALS = 50

# Textual month patterns: "Feb-27", "Feb 2027", "February 2027", "2027-02", "01-02-2027"
_MONTH_MAP: dict[str, int] = {
    "jan": 1, "january": 1,
    "feb": 2, "february": 2,
    "mar": 3, "march": 3,
    "apr": 4, "april": 4,
    "may": 5,
    "jun": 6, "june": 6,
    "jul": 7, "july": 7,
    "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10,
    "nov": 11, "november": 11,
    "dec": 12, "december": 12,
}
_TEXT_MON_YR_RE = re.compile(
    r"^\s*([A-Za-z]{3,9})[\s\-_/]+(\d{2,4})\s*$"
)
_TEXT_YR_MON_RE = re.compile(
    r"^\s*(20\d{2})[\s\-_/]+(\d{1,2})(?:[\s\-_/]+\d{1,2})?\s*$"
)
_TEXT_DMY_RE = re.compile(
    r"^\s*(\d{1,2})[\-/](\d{1,2})[\-/](20\d{2})\s*$"
)


def parse_month_header_value(val: Any) -> tuple[int, int] | None:
    """Parse an Excel month-banner cell into ``(year, month_1to12)`` or ``None``.

    Handles:
    - Genuine ``datetime.date`` / ``datetime.datetime`` (e.g. ``2027-02-01`` displayed as ``Feb-27``).
    - Excel numeric serial dates (``35000..65000``).
    - Textual month labels (``Feb-27``, ``Feb 2027``, ``February 2027``, ``2027-02``, ``01-02-2027``).
    """
    if val is None:
        return None
    if isinstance(val, (datetime.datetime, datetime.date)):
        if 2000 <= val.year <= 2099:
            return int(val.year), int(val.month)
        return None

    # Excel serial date stored as int/float or numeric string
    try:
        num = float(val)
        if 35000.0 <= num <= 65000.0:
            d = datetime.date(1899, 12, 30) + datetime.timedelta(days=int(num))
            return int(d.year), int(d.month)
    except (TypeError, ValueError):
        pass

    s = str(val).strip()
    if not s:
        return None

    # "Feb-27", "Feb 2027", "February-2027"
    m = _TEXT_MON_YR_RE.match(s)
    if m:
        mon_num = _MONTH_MAP.get(m.group(1).lower())
        if mon_num is not None:
            yr = int(m.group(2))
            if yr < 100:
                yr += 2000
            if 2000 <= yr <= 2099:
                return yr, mon_num

    # "2027-02" or "2027-02-01"
    m2 = _TEXT_YR_MON_RE.match(s)
    if m2:
        yr, mon = int(m2.group(1)), int(m2.group(2))
        if 1 <= mon <= 12:
            return yr, mon

    # "01-02-2027" or "01/02/2027" (DD-MM-YYYY)
    m3 = _TEXT_DMY_RE.match(s)
    if m3:
        mon, yr = int(m3.group(2)), int(m3.group(3))
        if 1 <= mon <= 12:
            return yr, mon

    return None


def _col_letters_to_idx(letters: str) -> int:
    idx = 0
    for ch in letters:
        idx = idx * 26 + (ord(ch) - ord("A") + 1)
    return idx


def _parse_range_ref(ref: str) -> tuple[int, int, int, int] | None:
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


def _detect_tcs_register_sheet(sheet_names: list[str]) -> str | None:
    preferred = {"register", "tcs_register", "tcs", "retention_tracker", "defaulter_tracing"}
    for s in sheet_names:
        if normalize_token(s) in preferred:
            return s
    # Fallback: pick first sheet not named Source / Instructions / Summary
    skip = {"source", "instructions", "instruction", "summary", "readme"}
    for s in sheet_names:
        if normalize_token(s) not in skip:
            return s
    return sheet_names[0] if sheet_names else None


def _detect_header_row_0based(top_rows: list[list[Any]]) -> int:
    """Locate the 0-based row index containing TCS Register column headers (typically Row 6 -> idx 5)."""
    anchors = ("ccc_number", "final_outcome", "plhiv_status_in_care", "missed_appointment")
    best_idx = 5 if len(top_rows) > 5 else max(0, len(top_rows) - 1)
    best_score = -1
    for r_idx, row in enumerate(top_rows[:10]):
        score = 0
        for val in row:
            tok = normalize_token(str(val or ""))
            if any(a in tok for a in anchors):
                score += 1
        if score > best_score:
            best_score = score
            best_idx = r_idx
    return best_idx


def _extract_sr_banner(top_rows: list[list[Any]], header_idx: int) -> str:
    """Extract SR Name from Row 3 banner ('SR NAME:' -> adjacent cell) if present."""
    for r_idx in range(min(header_idx, len(top_rows))):
        row = top_rows[r_idx]
        for c_idx, v in enumerate(row):
            if "sr name" in str(v or "").strip().lower():
                for nxt in range(c_idx + 1, min(c_idx + 5, len(row))):
                    cand = str(row[nxt] or "").strip()
                    if cand:
                        return cand
    return ""


def _forward_fill_month_row(month_vals: list[Any]) -> tuple[list[Any], list[tuple[int, int]]]:
    """Forward-fill Row 5 month banners from the first parseable month column."""
    out = list(month_vals)
    first_m_idx = next((i for i, v in enumerate(out) if parse_month_header_value(v) is not None), len(out))
    last_val: Any = None
    seen_ym: list[tuple[int, int]] = []
    seen_set: set[tuple[int, int]] = set()
    for i in range(first_m_idx, len(out)):
        parsed = parse_month_header_value(out[i])
        if parsed is not None:
            last_val = out[i]
            if parsed not in seen_set:
                seen_set.add(parsed)
                seen_ym.append(parsed)
        elif last_val is not None and (out[i] is None or str(out[i]).strip() == ""):
            out[i] = last_val
    return out, seen_ym


def _collect_unnamed_samples(header_row: list[str], data_rows: list[list[Any]]) -> dict[int, list[Any]]:
    unnamed_idxs = [
        i for i, h in enumerate(header_row) if not h.strip() or _UNNAMED_HDR_RE.match(h.strip())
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


def _inspect_xlsx(file_path: Path) -> TCSHeaderMap:
    """Fast low-RAM XML inspector for .xlsx/.xlsm TCS workbooks."""
    with zipfile.ZipFile(file_path, "r") as zf:
        wb_xml = ET.fromstring(zf.read("xl/workbook.xml"))
        rels_xml = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
        rel_map = {rel.attrib["Id"]: rel.attrib["Target"] for rel in rels_xml}

        shared_strings: list[str] = []
        if "xl/sharedStrings.xml" in zf.namelist():
            ss_root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in ss_root.findall(f"{{{_NS_MAIN}}}si"):
                shared_strings.append("".join(t.text or "" for t in si.iter(f"{{{_NS_MAIN}}}t")))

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

        reg_sheet = _detect_tcs_register_sheet(sheet_names)
        if not reg_sheet or sheet_targets.get(reg_sheet, "") not in zf.namelist():
            return TCSHeaderMap(
                file_name=file_path.name,
                sheet_names=sheet_names,
                register_sheet=reg_sheet,
            )

        rows_by_num: dict[int, dict[int, Any]] = {}
        merges: list[tuple[int, int, int, int]] = []
        max_col = 0

        def _extract_val(c_el: ET.Element) -> Any:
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
            return v_el.text if v_el is not None else None

        with zf.open(sheet_targets[reg_sheet]) as fh:
            for _ev, elem in ET.iterparse(fh, events=("end",)):
                tag = elem.tag
                if tag == f"{{{_NS_MAIN}}}row":
                    r_num = int(elem.attrib.get("r", "0") or 0)
                    if 1 <= r_num <= _SAMPLE_MAX_ROW:
                        row_dict: dict[int, Any] = {}
                        for c_el in elem.findall(f"{{{_NS_MAIN}}}c"):
                            m = _CELL_REF_RE.match(c_el.attrib.get("r", ""))
                            if not m:
                                continue
                            c_idx = _col_letters_to_idx(m.group(1))
                            if r_num <= 10:
                                max_col = max(max_col, c_idx)
                            val = _extract_val(c_el)
                            if val is not None:
                                row_dict[c_idx] = val
                        if r_num <= 10 or row_dict:
                            rows_by_num[r_num] = row_dict
                    elem.clear()
                elif tag == f"{{{_NS_MAIN}}}mergeCell":
                    rng = _parse_range_ref(elem.attrib.get("ref", ""))
                    if rng is not None and rng[0] <= 10:
                        merges.append(rng)
                        max_col = max(max_col, rng[3])
                    elem.clear()

        # Propagate top-left merged values across Rows 1..10
        for min_r, max_r, min_c, max_c in merges:
            top_val = rows_by_num.get(min_r, {}).get(min_c)
            if top_val is None:
                continue
            for rr in range(min_r, min(max_r, 10) + 1):
                rows_by_num.setdefault(rr, {})
                for cc in range(min_c, max_c + 1):
                    rows_by_num[rr].setdefault(cc, top_val)

        top_rows = [
            [rows_by_num.get(r, {}).get(c) for c in range(1, max_col + 1)]
            for r in range(1, 11)
        ]
        hdr_idx = _detect_header_row_0based(top_rows)
        mon_idx = max(0, hdr_idx - 1)
        hdr_1based = hdr_idx + 1
        mon_1based = mon_idx + 1

        hdr_dict = rows_by_num.get(hdr_1based, {})
        last_hdr = max(
            (c for c, v in hdr_dict.items() if v is not None and str(v).strip() != ""),
            default=max_col,
        )
        raw_hdrs = [
            str(hdr_dict.get(c)) if hdr_dict.get(c) is not None else ""
            for c in range(1, last_hdr + 1)
        ]
        raw_mon = [rows_by_num.get(mon_1based, {}).get(c) for c in range(1, last_hdr + 1)]
        filled_mon, detected_ym = _forward_fill_month_row(raw_mon)

        # Sample unnamed columns from rows below header
        data_rows = [
            [rows_by_num.get(r, {}).get(c) for c in range(1, last_hdr + 1)]
            for r in range(hdr_1based + 1, _SAMPLE_MAX_ROW + 1)
            if r in rows_by_num
        ]
        samples = _collect_unnamed_samples(raw_hdrs, data_rows)

        return TCSHeaderMap(
            file_name=file_path.name,
            sheet_names=sheet_names,
            register_sheet=reg_sheet,
            header_row_1based=hdr_1based,
            month_row_1based=mon_1based,
            max_col=last_hdr,
            month_row=filled_mon,
            header_row=raw_hdrs,
            sr_banner_name=_extract_sr_banner(top_rows, hdr_idx),
            unnamed_samples=samples,
            detected_month_years=detected_ym,
        )


def _inspect_calamine(file_path: Path) -> TCSHeaderMap:
    """Fast inspector for .xlsb / .xls TCS workbooks via python-calamine."""
    from python_calamine import CalamineWorkbook

    wb = CalamineWorkbook.from_path(str(file_path))
    sheet_names = list(wb.sheet_names)
    reg_sheet = _detect_tcs_register_sheet(sheet_names)
    if not reg_sheet:
        return TCSHeaderMap(
            file_name=file_path.name,
            sheet_names=sheet_names,
            register_sheet=None,
        )

    all_rows = wb.get_sheet_by_name(reg_sheet).to_python(skip_empty_area=False)
    top_rows = all_rows[:10]
    hdr_idx = _detect_header_row_0based(top_rows)
    mon_idx = max(0, hdr_idx - 1)

    hdr_row_raw = all_rows[hdr_idx] if hdr_idx < len(all_rows) else []
    mon_row_raw = all_rows[mon_idx] if mon_idx < len(all_rows) else []
    last_hdr = max(
        (i + 1 for i, v in enumerate(hdr_row_raw) if v is not None and str(v).strip() != ""),
        default=len(hdr_row_raw),
    )
    raw_hdrs = [
        str(hdr_row_raw[i]) if i < len(hdr_row_raw) and hdr_row_raw[i] is not None else ""
        for i in range(last_hdr)
    ]
    raw_mon = [mon_row_raw[i] if i < len(mon_row_raw) else None for i in range(last_hdr)]
    filled_mon, detected_ym = _forward_fill_month_row(raw_mon)
    samples = _collect_unnamed_samples(raw_hdrs, all_rows[hdr_idx + 1 : _SAMPLE_MAX_ROW])

    return TCSHeaderMap(
        file_name=file_path.name,
        sheet_names=sheet_names,
        register_sheet=reg_sheet,
        header_row_1based=hdr_idx + 1,
        month_row_1based=mon_idx + 1,
        max_col=last_hdr,
        month_row=filled_mon,
        header_row=raw_hdrs,
        sr_banner_name=_extract_sr_banner(top_rows, hdr_idx),
        unnamed_samples=samples,
        detected_month_years=detected_ym,
    )


def inspect_tcs_workbook(file_path: str | Path) -> TCSHeaderMap:
    """Inspect a TCS workbook (.xlsb/.xlsx/.xlsm/.xls) and return its header & month map."""
    p = Path(file_path)
    if p.suffix.lower() in {".xlsx", ".xlsm"}:
        return _inspect_xlsx(p)
    return _inspect_calamine(p)
