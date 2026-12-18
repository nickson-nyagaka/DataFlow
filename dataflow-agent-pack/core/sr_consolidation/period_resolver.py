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
    EXPECTED_KPLHIV_COLS,
    MONTH_NAMES,
    PERIOD_MONTHS,
    TYPOLOGY_ALIASES,
    DroppedAlienColumn,
    KplhivColumnPlan,
    MonthBlock,
    PeriodSelectionPlan,
    WorkbookHeaderMap,
)
from core.template_schema import (
    KPLHIV_HEADERS,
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
_UNNAMED_HEADER_RE = re.compile(r"^unnamed(?:\s*[:._-]\s*\d+)?$", re.IGNORECASE)

_SERIAL_COL_TOKENS = frozenset({"s_no", "sno", "s_n", "sn", "serial_no", "serial_number"})
_REGION_COL_TOKENS = frozenset({"region", "region_name"})

# Canonical 18 fixed demographic headers (Cols 2..19 of KP_TEMPLATE.xlsx)
_CANONICAL_18_FIXED = list(REGISTER_DEMOGRAPHIC_HEADERS[1:])
_CANONICAL_53_ENCOUNTER = list(REGISTER_ENCOUNTER_HEADERS)
_CANONICAL_71_KPLHIV = list(KPLHIV_HEADERS[1:])


def _is_unnamed_header(raw: Any) -> bool:
    """Return True when a Row 3 header is blank, whitespace-only, or pandas 'Unnamed: N'."""
    s = str(raw or "").strip()
    return (not s) or bool(_UNNAMED_HEADER_RE.match(s))


def _canonical_header_key(raw: str) -> str:
    """Normalize a header applying known benign spelling equivalences."""
    low = re.sub(r"\s+", " ", str(raw or "").replace("\u2019", "'").strip().lower())
    low = _HEADER_EQUIVALENCE_MAP.get(low, low)
    return normalize_token(low)


def _kplhiv_header_key(raw: str) -> str:
    """Normalize a KPLHIV Row 3 header, tolerating NFM3 year updates (e.g. June2024 vs June2026)."""
    low = re.sub(r"\s+", " ", str(raw or "").replace("\u2019", "'").strip().lower())
    low = re.sub(r"202\d", "202x", low)
    return normalize_token(low)


_CANONICAL_18_FIXED_KEYS = [_canonical_header_key(h) for h in _CANONICAL_18_FIXED]
_CANONICAL_18_FIXED_KEY_SET = frozenset(_CANONICAL_18_FIXED_KEYS)
_CANONICAL_53_ENCOUNTER_KEYS = [_canonical_header_key(h) for h in _CANONICAL_53_ENCOUNTER]
_CANONICAL_53_ENCOUNTER_KEY_SET = frozenset(_CANONICAL_53_ENCOUNTER_KEYS)
_CANONICAL_71_KPLHIV_KEYS = [_kplhiv_header_key(h) for h in _CANONICAL_71_KPLHIV]
_CANONICAL_71_KPLHIV_KEY_SET = frozenset(_CANONICAL_71_KPLHIV_KEYS)

_ALL_KNOWN_TYPOLOGY_TOKENS: frozenset[str] = frozenset(
    {alias.strip().upper() for aliases in TYPOLOGY_ALIASES.values() for alias in aliases}
    | {"VP", "AGYW", "AYP", "TCS", "KVP"}
)
_SEX_TOKENS: frozenset[str] = frozenset(
    {"M", "F", "MALE", "FEMALE", "T", "TG", "TGW", "TGM", "TRANSGENDER", "INTERSEX", "OTHER"}
)
_YN_RESULT_TOKENS: frozenset[str] = frozenset(
    {
        "Y",
        "N",
        "YES",
        "NO",
        "NA",
        "N/A",
        "ND",
        "P",
        "POS",
        "NEG",
        "POSITIVE",
        "NEGATIVE",
        "R",
        "REFERRED",
        "S",
        "O",
        "C",
        "STARTED",
        "ONGOING",
        "COMPLETED",
    }
)
_DATE_STR_RE = re.compile(r"^\d{1,4}[/\-.]\d{1,2}[/\-.]\d{1,4}(?:\s+\d{1,2}:\d{2}(?::\d{2})?)?$")


def _looks_like_date_value(val: Any) -> bool:
    if isinstance(val, (datetime.datetime, datetime.date)):
        return True
    s = str(val or "").strip()
    if not s:
        return False
    if _DATE_STR_RE.match(s):
        return True
    try:
        num = float(s)
        return 10000.0 <= num <= 65000.0
    except ValueError:
        return False


def _score_unnamed_column_for_slot(
    canonical_header: str,
    canonical_key: str,
    samples: list[Any],
    *,
    exact_1to1_gap: bool,
) -> int:
    """Score how well an unnamed column's observations match a missing canonical slot.

    Returns:
      +2 : strong content signature match (e.g., FSW/MSM/PWID in Typology, M/F in Sex, dates in DOB)
      +1 : non-empty observations present for a generic text/ID column
       0 : empty sample (e.g., sparse optional column) in an exact 1-to-1 positional gap
      -1 : observations actively contradict the expected column type (do NOT recover)
    """
    cleaned = [str(v).strip() for v in samples if v is not None and str(v).strip() != ""]
    low_hdr = canonical_header.lower()

    # 1. Typology columns (Register 'Key/Vulnerable population Type' or KPLHIV 'Population Type')
    if "population_type" in canonical_key or "typology" in canonical_key:
        if not cleaned:
            return -1  # Typology is mandatory; an all-blank unnamed col is not a valid Typology col
        hits = sum(1 for v in cleaned if " ".join(v.upper().split()) in _ALL_KNOWN_TYPOLOGY_TOKENS)
        return 2 if (hits / len(cleaned)) >= 0.5 else -1

    # 2. Sex columns
    if canonical_key.startswith("sex"):
        if not cleaned:
            return 0 if exact_1to1_gap else -1
        hits = sum(1 for v in cleaned if v.upper() in _SEX_TOKENS)
        return 2 if (hits / len(cleaned)) >= 0.5 else -1

    # 3. Date columns (DOB, Date of enrolment, Date Initiated, TCA, EDD, etc.)
    if any(tok in low_hdr for tok in ("date", "dob", "dd/mm/yyyy", "edd", "tca")):
        if not cleaned:
            return 0 if exact_1to1_gap else -1
        non_na = [v for v in cleaned if v.upper() not in {"NA", "N/A", "NONE", "-"}]
        if not non_na:
            return 0 if exact_1to1_gap else -1
        hits = sum(1 for v in samples if v is not None and _looks_like_date_value(v))
        return 2 if (hits / len(non_na)) >= 0.5 else -1

    # 4. Age columns
    if canonical_key in {"age", "current_age"}:
        if not cleaned:
            return 0 if exact_1to1_gap else -1
        hits = 0
        for v in cleaned:
            try:
                num = float(v)
                if 0.0 <= num <= 120.0:
                    hits += 1
            except ValueError:
                pass
        return 2 if (hits / len(cleaned)) >= 0.5 else -1

    # 5. Yes/No / screening result encounter columns
    if any(tok in low_hdr for tok in ("(y/n", "(y / n", "(p/n", "(p/ n")):
        if not cleaned:
            return 0 if exact_1to1_gap else -1
        hits = sum(1 for v in cleaned if v.upper() in _YN_RESULT_TOKENS)
        return 2 if (hits / len(cleaned)) >= 0.5 else -1

    # 6. Numeric quantity columns
    if any(tok in low_hdr for tok in ("indicate number", "copies/ml", "cd4 count")):
        if not cleaned:
            return 0 if exact_1to1_gap else -1
        hits = 0
        for v in cleaned:
            if v.upper() in {"NA", "N/A", "LDL", "<20", "<40", "<50", "<200"}:
                hits += 1
                continue
            try:
                float(v.replace(",", ""))
                hits += 1
            except ValueError:
                pass
        return 2 if (hits / len(cleaned)) >= 0.5 else -1

    # 7. Generic text/ID columns (SR Name, County, Sub-County, UIC, PE Name, Remarks, etc.)
    if cleaned:
        return 1
    return 0 if exact_1to1_gap else -1


def _align_canonical_section(
    candidate_indices: list[int],
    row3_headers: list[str],
    canonical_headers: list[str],
    canonical_keys: list[str],
    key_fn: Any,
    unnamed_samples: dict[int, list[Any]],
    location_label: str,
) -> tuple[list[int | None], list[DroppedAlienColumn], list[tuple[int, str]]]:
    """Align source columns to canonical slots, recovering unnamed required columns by slot+observations.

    Returns ``(slot_to_col, dropped_aliens, recovered_unnamed)``.
    """
    key_set = frozenset(canonical_keys)
    named_canonical: list[tuple[int, str]] = []
    unnamed_candidates: list[int] = []
    dropped_aliens: list[DroppedAlienColumn] = []

    for c_idx in candidate_indices:
        raw_h = row3_headers[c_idx] if c_idx < len(row3_headers) else ""
        if _is_unnamed_header(raw_h):
            unnamed_candidates.append(c_idx)
            continue
        k = key_fn(raw_h)
        if k not in key_set:
            dropped_aliens.append(
                DroppedAlienColumn(
                    col_1based=c_idx + 1,
                    header=str(raw_h).strip(),
                    location=location_label,
                )
            )
            continue
        named_canonical.append((c_idx, k))

    # Optimal ordered alignment (LCS DP) between canonical_keys (M) and named_canonical (N)
    m = len(canonical_keys)
    n = len(named_canonical)
    dp = [[0] * (n + 1) for _ in range(m + 1)]
    for i in range(m - 1, -1, -1):
        ck = canonical_keys[i]
        for j in range(n - 1, -1, -1):
            if ck == named_canonical[j][1]:
                dp[i][j] = 1 + dp[i + 1][j + 1]
            else:
                dp[i][j] = dp[i + 1][j] if dp[i + 1][j] >= dp[i][j + 1] else dp[i][j + 1]

    slot_to_col: list[int | None] = [None] * m
    matched_named_cols: set[int] = set()
    i = j = 0
    while i < m and j < n:
        if canonical_keys[i] == named_canonical[j][1] and dp[i][j] == 1 + dp[i + 1][j + 1]:
            slot_to_col[i] = named_canonical[j][0]
            matched_named_cols.add(named_canonical[j][0])
            i += 1
            j += 1
        elif dp[i + 1][j] >= dp[i][j + 1]:
            i += 1
        else:
            j += 1

    # Recover any missing canonical slots from unnamed columns sitting in the exact positional gap
    recovered_unnamed: list[tuple[int, str]] = []
    used_unnamed: set[int] = set()
    pos = 0
    while pos < m:
        if slot_to_col[pos] is not None:
            pos += 1
            continue
        gap_start = pos
        while pos < m and slot_to_col[pos] is None:
            pos += 1
        gap_end = pos  # exclusive
        left_bound = slot_to_col[gap_start - 1] if gap_start > 0 else -1
        right_bound = slot_to_col[gap_end] if gap_end < m else 10**9
        assert left_bound is not None and right_bound is not None

        gap_cands = [
            c for c in unnamed_candidates if left_bound < c < right_bound and c not in used_unnamed
        ]
        if not gap_cands:
            continue

        gap_len = gap_end - gap_start
        exact_1to1 = len(gap_cands) == gap_len
        cursor_min = left_bound
        for slot_idx in range(gap_start, gap_end):
            avail = [c for c in gap_cands if c > cursor_min and c not in used_unnamed]
            if not avail:
                break
            best_c: int | None = None
            best_score = -1
            for c in avail:
                sc = _score_unnamed_column_for_slot(
                    canonical_headers[slot_idx],
                    canonical_keys[slot_idx],
                    unnamed_samples.get(c, []),
                    exact_1to1_gap=exact_1to1,
                )
                if sc > best_score:
                    best_score = sc
                    best_c = c
            if best_c is not None and best_score >= 0:
                slot_to_col[slot_idx] = best_c
                used_unnamed.add(best_c)
                cursor_min = best_c
                recovered_unnamed.append((best_c + 1, canonical_headers[slot_idx].strip()))

    # Any remaining unnamed columns were NOT needed for any canonical slot -> drop as alien
    for c_idx in unnamed_candidates:
        if c_idx not in used_unnamed:
            dropped_aliens.append(
                DroppedAlienColumn(col_1based=c_idx + 1, header="(Unnamed)", location=location_label)
            )

    return slot_to_col, dropped_aliens, recovered_unnamed


def _format_alien_advisory(sheet_label: str, dropped: list[DroppedAlienColumn]) -> str:
    preview = ", ".join(d.display_label() for d in dropped[:6])
    extra = f" (+{len(dropped) - 6} more)" if len(dropped) > 6 else ""
    return f"Dropped {len(dropped)} alien/non-template column(s) from {sheet_label}: {preview}{extra}."


def _format_recovered_advisory(sheet_label: str, recovered: list[tuple[int, str]]) -> str:
    preview = ", ".join(f"Col {c} -> '{h}'" for c, h in recovered[:6])
    extra = f" (+{len(recovered) - 6} more)" if len(recovered) > 6 else ""
    return (
        f"Recovered {len(recovered)} unnamed required column(s) in {sheet_label} "
        f"(verified by position & observations): {preview}{extra}."
    )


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

    # Inspect Col 0 (S No. vs Region), align the 18 fixed demographic columns in exact
    # canonical order, recover any unnamed required column verified by observations,
    # and drop remaining unnamed/non-template alien columns.
    source_has_serial_col = False
    source_has_region_col = False
    source_region_col_0based: int | None = None
    fixed_candidates: list[int] = []
    dropped_alien_cols: list[DroppedAlienColumn] = []
    recovered_unnamed_cols: list[tuple[int, str]] = []

    for c_idx in fixed_raw_indices:
        raw_h = header_map.reg_row3[c_idx]
        if not _is_unnamed_header(raw_h):
            tok = normalize_token(raw_h)
            if tok in _SERIAL_COL_TOKENS and not source_has_serial_col:
                source_has_serial_col = True
                continue
            if tok in _REGION_COL_TOKENS and not source_has_region_col:
                source_has_region_col = True
                source_region_col_0based = c_idx
                continue
        fixed_candidates.append(c_idx)

    fixed_slots, fixed_dropped, fixed_recovered = _align_canonical_section(
        fixed_candidates,
        header_map.reg_row3,
        _CANONICAL_18_FIXED,
        _CANONICAL_18_FIXED_KEYS,
        _canonical_header_key,
        header_map.reg_unnamed_samples,
        "Register (Fixed)",
    )
    dropped_alien_cols.extend(fixed_dropped)
    recovered_unnamed_cols.extend(fixed_recovered)

    missing_fixed = [
        _CANONICAL_18_FIXED[pos].strip() for pos, c in enumerate(fixed_slots) if c is None
    ]
    if missing_fixed:
        errors.append(
            f"Expected 18 fixed demographic/enrolment columns (after S No./Region), "
            f"found {len(_CANONICAL_18_FIXED) - len(missing_fixed)} "
            f"(missing: {', '.join(missing_fixed[:5])})."
        )
        fixed_18_indices = [c for c in fixed_slots if c is not None]
    else:
        fixed_18_indices = [c for c in fixed_slots if c is not None]

    # 3. Group contiguous monthly blocks, keeping unnamed columns that carry a month banner
    # so unnamed required encounter columns can be recovered inside their block, while
    # dropping unmerged alien/trailing columns (col_month is None) before grouping.
    encounter_stream: list[int] = []
    for c_idx in range(first_month_col, n_cols):
        raw_h = header_map.reg_row3[c_idx]
        m_num = col_month[c_idx]
        if m_num is None:
            is_alien = _is_unnamed_header(raw_h) or (
                _canonical_header_key(raw_h) not in _CANONICAL_53_ENCOUNTER_KEY_SET
            )
            if is_alien:
                dropped_alien_cols.append(
                    DroppedAlienColumn(
                        col_1based=c_idx + 1,
                        header="(Unnamed)" if _is_unnamed_header(raw_h) else str(raw_h).strip(),
                        location="Register (Trailing/Unassigned)",
                    )
                )
                continue
        encounter_stream.append(c_idx)

    all_blocks: list[MonthBlock] = []
    pos_i = 0
    while pos_i < len(encounter_stream):
        c_idx = encounter_stream[pos_i]
        m_num = col_month[c_idx]
        if m_num is None:
            # Canonical encounter column with no month banner -> structural defect
            errors.append(
                f"Column {c_idx + 1} ('{header_map.reg_row3[c_idx]}') has no month label in Row 1 or Row 2."
            )
            pos_i += 1
            continue
        col_slice: list[int] = []
        while pos_i < len(encounter_stream) and col_month[encounter_stream[pos_i]] == m_num:
            col_slice.append(encounter_stream[pos_i])
            pos_i += 1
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

        # 6. Align each selected block to exact 53 canonical encounter columns
        #    (recovering unnamed required encounter columns & dropping alien columns).
        expected_cycle_year = 2026 if reporting_period == "July–December" else 2027
        stale_year_notes: list[str] = []
        for blk in selected_blocks:
            enc_slots, enc_dropped, enc_recovered = _align_canonical_section(
                blk.col_indices_0based,
                header_map.reg_row3,
                _CANONICAL_53_ENCOUNTER,
                _CANONICAL_53_ENCOUNTER_KEYS,
                _canonical_header_key,
                header_map.reg_unnamed_samples,
                f"Register ({blk.month_name})",
            )
            dropped_alien_cols.extend(enc_dropped)
            recovered_unnamed_cols.extend(
                (col_1b, f"{blk.month_name}: {hdr}") for col_1b, hdr in enc_recovered
            )
            missing_enc = [
                _CANONICAL_53_ENCOUNTER[pos].strip() for pos, c in enumerate(enc_slots) if c is None
            ]
            if missing_enc:
                errors.append(
                    f"Month '{blk.month_name}' has {EXPECTED_ENCOUNTER_BLOCK_COLS - len(missing_enc)} "
                    f"canonical encounter columns; expected {EXPECTED_ENCOUNTER_BLOCK_COLS} "
                    f"(missing: {', '.join(missing_enc[:4])})."
                )
                continue

            resolved_cols = [c for c in enc_slots if c is not None]
            blk.col_indices_0based = resolved_cols
            blk.raw_headers = [header_map.reg_row3[c] for c in resolved_cols]

            # Log stale template years as non-blocking advisories (confirmed in KP_SR_TEMPLATE.xlsx)
            if blk.row2_year is not None and blk.row2_year != expected_cycle_year:
                stale_year_notes.append(f"{blk.month_name} (Row 2 says {blk.row2_year})")
            elif blk.row1_year is not None and blk.row1_year != expected_cycle_year:
                stale_year_notes.append(f"{blk.month_name} (Row 1 says {blk.row1_year})")

        # Also capture any trailing alien columns that were forward-filled into the last removed month
        for blk in removed_blocks:
            for c_idx in blk.col_indices_0based:
                raw_h = header_map.reg_row3[c_idx]
                if _is_unnamed_header(raw_h) or (
                    _canonical_header_key(raw_h) not in _CANONICAL_53_ENCOUNTER_KEY_SET
                ):
                    dropped_alien_cols.append(
                        DroppedAlienColumn(
                            col_1based=c_idx + 1,
                            header="(Unnamed)" if _is_unnamed_header(raw_h) else str(raw_h).strip(),
                            location=f"Register ({blk.month_name}/Trailing)",
                        )
                    )

        if stale_year_notes:
            advisories.append(
                f"Template header year note (non-blocking — matched by calendar month): "
                f"{', '.join(stale_year_notes)}."
            )

    if recovered_unnamed_cols:
        advisories.append(_format_recovered_advisory("Register", recovered_unnamed_cols))
    if dropped_alien_cols:
        advisories.append(_format_alien_advisory("Register", dropped_alien_cols))

    return PeriodSelectionPlan(
        fixed_col_indices_0based=fixed_18_indices,
        source_has_serial_col=source_has_serial_col,
        source_has_region_col=source_has_region_col,
        source_region_col_0based=source_region_col_0based,
        all_month_blocks=all_blocks,
        selected_blocks=selected_blocks,
        removed_blocks=removed_blocks,
        dropped_alien_cols=dropped_alien_cols,
        recovered_unnamed_cols=recovered_unnamed_cols,
        advisories=advisories,
        errors=errors,
    )


def resolve_kplhiv_columns(header_map: WorkbookHeaderMap) -> KplhivColumnPlan:
    """Resolve the 71 canonical non-Region columns on KPLHIV, recovering unnamed required cols & dropping aliens.

    - Skips the leading 'S/N' or 'Region' column (replaced with canonical 'Region' on transform).
    - Recovers unnamed required columns when verified by positional slot and data observations.
    - Automatically drops any remaining unnamed ('', 'Unnamed: N') or non-template named columns
      inserted anywhere in KPLHIV (mid-sheet or trailing) and records them as advisories.
    - Strictly validates that all 71 canonical KPLHIV columns exist in exact canonical order.
    """
    errors: list[str] = []
    advisories: list[str] = []

    source_has_serial_col = False
    source_has_region_col = False
    kp_candidates: list[int] = []

    for c_idx, raw_h in enumerate(header_map.kplhiv_row3):
        if not kp_candidates and not _is_unnamed_header(raw_h):
            tok = normalize_token(raw_h)
            if tok in _SERIAL_COL_TOKENS and not source_has_serial_col:
                source_has_serial_col = True
                continue
            if tok in _REGION_COL_TOKENS and not source_has_region_col:
                source_has_region_col = True
                continue
        kp_candidates.append(c_idx)

    kp_slots, dropped_alien_cols, recovered_unnamed_cols = _align_canonical_section(
        kp_candidates,
        header_map.kplhiv_row3,
        _CANONICAL_71_KPLHIV,
        _CANONICAL_71_KPLHIV_KEYS,
        _kplhiv_header_key,
        header_map.kplhiv_unnamed_samples,
        "KPLHIV",
    )

    expected_data_cols = EXPECTED_KPLHIV_COLS - 1
    missing_kp = [
        _CANONICAL_71_KPLHIV[pos].strip() for pos, c in enumerate(kp_slots) if c is None
    ]
    if missing_kp:
        errors.append(
            f"Expected {expected_data_cols} canonical KPLHIV columns (after S/N or Region), "
            f"found {expected_data_cols - len(missing_kp)} "
            f"(missing: {', '.join(missing_kp[:5])})."
        )
    kept_indices = [c for c in kp_slots if c is not None]

    if recovered_unnamed_cols:
        advisories.append(_format_recovered_advisory("KPLHIV", recovered_unnamed_cols))
    if dropped_alien_cols:
        advisories.append(_format_alien_advisory("KPLHIV", dropped_alien_cols))

    return KplhivColumnPlan(
        col_indices_0based=kept_indices,
        source_has_serial_col=source_has_serial_col,
        source_has_region_col=source_has_region_col,
        dropped_alien_cols=dropped_alien_cols,
        recovered_unnamed_cols=recovered_unnamed_cols,
        advisories=advisories,
        errors=errors,
    )
