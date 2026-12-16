"""Month-block detection and period selection for 655-column KP SR Register workbooks.

Resolves reporting months strictly from expanded Row 1 + Row 2 banner metadata
(never hardcoded column positions or pandas duplicate suffixes), cross-checks
Row 1 vs Row 2 month agreement, tolerates stale template years (e.g. 2024/2025)
with non-blocking advisories, and validates all 53 encounter fields in exact
canonical order inside every selected monthly block.
"""

from __future__ import annotations

import datetime
import re
from typing import Any

from core.consolidation import _HEADER_EQUIVALENCE_MAP
from core.ingestion import normalize_token
from core.sr_consolidation.models import (
    EXPECTED_ENCOUNTER_BLOCK_COLS,
    MONTH_NAMES,
    PERIOD_MONTHS,
    MonthBlock,
    PeriodSelectionPlan,
    WorkbookHeaderMap,
)
from core.template_schema import (
    REGISTER_DEMOGRAPHIC_HEADERS,
    REGISTER_ENCOUNTER_HEADERS,
)

# Full & abbreviated month tokens ordered longest-first
_MONTH_TOKEN_PATTERNS: list[tuple[re.Pattern[str], int]] = [
    (re.compile(r"\bJANUARY\b|\bJAN\b", re.IGNORECASE), 1),
    (re.compile(r"\bFEBRUARY\b|\bFEB\b", re.IGNORECASE), 2),
    (re.compile(r"\bMARCH\b|\bMAR\b", re.IGNORECASE), 3),
    (re.compile(r"\bAPRIL\b|\bAPR\b", re.IGNORECASE), 4),
    (re.compile(r"\bMAY\b", re.IGNORECASE), 5),
    (re.compile(r"\bJUNE\b|\bJUN\b", re.IGNORECASE), 6),
    (re.compile(r"\bJULY\b|\bJUL\b", re.IGNORECASE), 7),
    (re.compile(r"\bAUGUST\b|\bAUG\b", re.IGNORECASE), 8),
    (re.compile(r"\bSEPTEMBER\b|\bSEPT\b|\bSEP\b", re.IGNORECASE), 9),
    (re.compile(r"\bOCTOBER\b|\bOCT\b", re.IGNORECASE), 10),
    (re.compile(r"\bNOVEMBER\b|\bNOV\b", re.IGNORECASE), 11),
    (re.compile(r"\bDECEMBER\b|\bDEC\b", re.IGNORECASE), 12),
]

_YEAR_RE = re.compile(r"\b(20\d{2})\b")

_SERIAL_COL_TOKENS = frozenset({"s_no", "sno", "s_n", "sn", "serial_no", "serial_number"})
_REGION_COL_TOKENS = frozenset({"region", "region_name"})

# Canonical 18 fixed demographic headers (Cols 2..19 of KP_TEMPLATE.xlsx)
_CANONICAL_18_FIXED = list(REGISTER_DEMOGRAPHIC_HEADERS[1:])
_CANONICAL_53_ENCOUNTER = list(REGISTER_ENCOUNTER_HEADERS)


def _canonical_header_key(raw: str) -> str:
    """Normalize a header applying known benign spelling equivalences."""
    low = re.sub(r"\s+", " ", str(raw or "").replace("\u2019", "'").strip().lower())
    low = _HEADER_EQUIVALENCE_MAP.get(low, low)
    return normalize_token(low)


_CANONICAL_18_FIXED_KEYS = [_canonical_header_key(h) for h in _CANONICAL_18_FIXED]
_CANONICAL_53_ENCOUNTER_KEYS = [_canonical_header_key(h) for h in _CANONICAL_53_ENCOUNTER]


def _extract_month_and_year(val: Any) -> tuple[int | None, int | None]:
    """Extract (month_num 1..12, year or None) from a Row 1 or Row 2 cell value."""
    if val is None:
        return None, None
    if isinstance(val, (datetime.datetime, datetime.date)):
        return int(val.month), int(val.year)
    s = str(val).strip()
    if not s:
        return None, None
    m_year = _YEAR_RE.search(s)
    year = int(m_year.group(1)) if m_year else None
    for pat, m_num in _MONTH_TOKEN_PATTERNS:
        if pat.search(s):
            return m_num, year
    return None, year


def resolve_period_selection(
    header_map: WorkbookHeaderMap,
    reporting_period: str,
) -> PeriodSelectionPlan:
    """Resolve fixed demographic columns and monthly encounter blocks for ``reporting_period``.

    Strictly validates:
    - Fixed demographic columns (S No. or Region + 18 canonical fixed fields).
    - No Row 1 vs Row 2 month ambiguity on any encounter column.
    - All 6 target-period months present exactly once as contiguous 53-column blocks.
    - Exact 53-field encounter header order inside every selected monthly block.
    """
    errors: list[str] = []
    advisories: list[str] = []

    if reporting_period not in PERIOD_MONTHS:
        return PeriodSelectionPlan(
            fixed_col_indices_0based=[],
            source_has_serial_col=False,
            source_has_region_col=False,
            source_region_col_0based=None,
            all_month_blocks=[],
            selected_blocks=[],
            removed_blocks=[],
            errors=[f"Unsupported reporting period '{reporting_period}'. Expected one of {list(PERIOD_MONTHS)}."],
        )

    n_cols = len(header_map.reg_row3)
    if n_cols < 19:
        return PeriodSelectionPlan(
            fixed_col_indices_0based=[],
            source_has_serial_col=False,
            source_has_region_col=False,
            source_region_col_0based=None,
            all_month_blocks=[],
            selected_blocks=[],
            removed_blocks=[],
            errors=[f"Register sheet has only {n_cols} columns; expected at least 19 fixed + monthly encounter columns."],
        )

    # 1. Classify every column as either fixed (no month banner) or belonging to a calendar month
    col_month: list[int | None] = [None] * n_cols
    col_r1_year: list[int | None] = [None] * n_cols
    col_r2_year: list[int | None] = [None] * n_cols
    ambiguous_cols: list[str] = []

    for c_idx in range(n_cols):
        r1_val = header_map.reg_row1[c_idx] if c_idx < len(header_map.reg_row1) else None
        r2_val = header_map.reg_row2[c_idx] if c_idx < len(header_map.reg_row2) else None
        m1, y1 = _extract_month_and_year(r1_val)
        m2, y2 = _extract_month_and_year(r2_val)

        if m1 is not None and m2 is not None and m1 != m2:
            ambiguous_cols.append(
                f"Col {c_idx + 1} ('{header_map.reg_row3[c_idx]}'): Row 1={MONTH_NAMES[m1]} vs Row 2={MONTH_NAMES[m2]}"
            )
            continue

        resolved_m = m2 if m2 is not None else m1
        col_month[c_idx] = resolved_m
        col_r1_year[c_idx] = y1
        col_r2_year[c_idx] = y2

    if ambiguous_cols:
        errors.append(
            f"Ambiguous month labels between Row 1 and Row 2 at {len(ambiguous_cols)} column(s): "
            + "; ".join(ambiguous_cols[:5])
        )

    # 2. Identify fixed columns (all leading columns before the first monthly column)
    first_month_col = next((i for i, m in enumerate(col_month) if m is not None), n_cols)
    fixed_raw_indices = list(range(first_month_col))

    # Inspect Col 0 (S No. vs Region) and verify the 18 fixed demographic columns
    source_has_serial_col = False
    source_has_region_col = False
    source_region_col_0based: int | None = None
    fixed_18_indices: list[int] = []

    for c_idx in fixed_raw_indices:
        tok = normalize_token(header_map.reg_row3[c_idx])
        if tok in _SERIAL_COL_TOKENS:
            source_has_serial_col = True
            continue
        if tok in _REGION_COL_TOKENS:
            source_has_region_col = True
            source_region_col_0based = c_idx
            continue
        fixed_18_indices.append(c_idx)

    if len(fixed_18_indices) != len(_CANONICAL_18_FIXED):
        errors.append(
            f"Expected 18 fixed demographic/enrolment columns (after S No./Region), "
            f"found {len(fixed_18_indices)}."
        )
    else:
        fixed_mismatches = []
        for pos, c_idx in enumerate(fixed_18_indices):
            actual_key = _canonical_header_key(header_map.reg_row3[c_idx])
            expected_key = _CANONICAL_18_FIXED_KEYS[pos]
            if actual_key != expected_key:
                fixed_mismatches.append(
                    f"Slot {pos + 2}: expected '{_CANONICAL_18_FIXED[pos].strip()}', "
                    f"found '{header_map.reg_row3[c_idx].strip()}'"
                )
        if fixed_mismatches:
            errors.append(
                "Fixed demographic column mismatch: " + "; ".join(fixed_mismatches[:5])
            )

    # 3. Group contiguous runs of columns sharing the same calendar month
    all_blocks: list[MonthBlock] = []
    idx = first_month_col
    while idx < n_cols:
        m_num = col_month[idx]
        if m_num is None:
            # Non-month column appearing AFTER monthly blocks started -> structural defect
            errors.append(
                f"Column {idx + 1} ('{header_map.reg_row3[idx]}') has no month label in Row 1 or Row 2."
            )
            idx += 1
            continue
        start = idx
        while idx < n_cols and col_month[idx] == m_num:
            idx += 1
        col_slice = list(range(start, idx))
        raw_hdrs = [header_map.reg_row3[c] for c in col_slice]
        r1_yr = next((col_r1_year[c] for c in col_slice if col_r1_year[c] is not None), None)
        r2_yr = next((col_r2_year[c] for c in col_slice if col_r2_year[c] is not None), None)
        all_blocks.append(
            MonthBlock(
                month_num=m_num,
                month_name=MONTH_NAMES[m_num],
                col_indices_0based=col_slice,
                raw_headers=raw_hdrs,
                row1_year=r1_yr,
                row2_year=r2_yr,
            )
        )

    # 4. Detect duplicate or split months across the entire sheet
    month_counts: dict[int, list[MonthBlock]] = {}
    for blk in all_blocks:
        month_counts.setdefault(blk.month_num, []).append(blk)

    dup_months = [MONTH_NAMES[m] for m, blks in month_counts.items() if len(blks) > 1]
    if dup_months:
        errors.append(
            f"Duplicate or split monthly encounter block(s) detected: {', '.join(dup_months)}."
        )

    # 5. Select the 6 months for the chosen reporting period
    required_months = PERIOD_MONTHS[reporting_period]
    missing_months = [MONTH_NAMES[m] for m in required_months if m not in month_counts]
    if missing_months:
        errors.append(
            f"Missing required month block(s) for '{reporting_period}': {', '.join(missing_months)}."
        )

    selected_blocks: list[MonthBlock] = []
    removed_blocks: list[MonthBlock] = []

    if not missing_months and not dup_months:
        for m in required_months:
            blk = month_counts[m][0]
            selected_blocks.append(blk)
        req_set = set(required_months)
        removed_blocks = [b for b in all_blocks if b.month_num not in req_set]

        # 6. Validate exact 53-column width & canonical encounter field order in each selected block
        expected_cycle_year = 2026 if reporting_period == "July–December" else 2027
        stale_year_notes: list[str] = []
        for blk in selected_blocks:
            if blk.width != EXPECTED_ENCOUNTER_BLOCK_COLS:
                errors.append(
                    f"Month '{blk.month_name}' has {blk.width} columns; expected exactly "
                    f"{EXPECTED_ENCOUNTER_BLOCK_COLS}."
                )
                continue
            bad_fields = []
            for pos, raw_h in enumerate(blk.raw_headers):
                if _canonical_header_key(raw_h) != _CANONICAL_53_ENCOUNTER_KEYS[pos]:
                    bad_fields.append(
                        f"#{pos + 1} expected '{_CANONICAL_53_ENCOUNTER[pos].strip()}', found '{raw_h.strip()}'"
                    )
            if bad_fields:
                errors.append(
                    f"Month '{blk.month_name}' encounter column mismatch: " + "; ".join(bad_fields[:4])
                )

            # Log stale template years as non-blocking advisories (confirmed in KP_SR_TEMPLATE.xlsx)
            if blk.row2_year is not None and blk.row2_year != expected_cycle_year:
                stale_year_notes.append(f"{blk.month_name} (Row 2 says {blk.row2_year})")
            elif blk.row1_year is not None and blk.row1_year != expected_cycle_year:
                stale_year_notes.append(f"{blk.month_name} (Row 1 says {blk.row1_year})")

        if stale_year_notes:
            advisories.append(
                f"Template header year note (non-blocking — matched by calendar month): "
                f"{', '.join(stale_year_notes)}."
            )

    return PeriodSelectionPlan(
        fixed_col_indices_0based=fixed_18_indices,
        source_has_serial_col=source_has_serial_col,
        source_has_region_col=source_has_region_col,
        source_region_col_0based=source_region_col_0based,
        all_month_blocks=all_blocks,
        selected_blocks=selected_blocks,
        removed_blocks=removed_blocks,
        advisories=advisories,
        errors=errors,
    )
