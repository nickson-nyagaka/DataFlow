"""Dynamic reporting-period & column resolution for TCS workbooks.

Key capabilities:
- Resolves genuine Excel date month headers (e.g. 2027-02-01 displayed as 'Feb-27')
  and textual month headers without hardcoded column positions.
- Handles SR datasets that omit the 'Region' column (populates from user-selected Region).
- Tolerates verified real-world template quirks (e.g., 'Adherence support Provided', 'TCA',
  or stray dates typed in non-critical Row 6 header cells within a 9-column monthly block).
- Drops alien/non-template columns (unnamed or extra named) and recovers unnamed required
  columns when verified by positional slot and sampled data observations.
"""

from __future__ import annotations

import datetime
import re
from typing import Any

from core.ingestion import normalize_token
from core.tcs.inspector import parse_month_header_value
from core.tcs.models import (
    EXPECTED_TCS_MONTHLY_BLOCK_COLS,
    TCS_MONTH_NAMES,
    TCS_MONTHLY_FIELD_LABELS,
    TCS_PERIOD_MONTHS,
    TCSDroppedAlienColumn,
    TCSHeaderMap,
    TCSMonthBlock,
    TCSPeriodPlan,
)

_UNNAMED_RE = re.compile(r"^unnamed(?:\s*[:._-]\s*\d+)?$", re.IGNORECASE)
_SERIAL_TOKENS = frozenset({"s_no", "sno", "s_n", "sn", "serial_no", "serial_number"})

# Canonical fixed fields (in template order). 'region' is optional in SR submissions.
FIXED_FIELD_SPECS: tuple[tuple[str, str, tuple[str, ...], bool], ...] = (
    # (canonical_key, display_label, token_match_substrings, required_in_source)
    ("region", "Region", ("region",), False),
    ("sr_name", "SR Name", ("sr_name", "sub_recipient"), True),
    ("county", "County", ("county",), True),
    ("sub_county", "Sub-County", ("sub_county", "subcounty"), True),
    ("health_facility", "Health Facility", ("health_facility", "facility"), True),
    ("focal_person_name", "Name of Community Tracing Focal Person", ("focal_person", "tracing_focal"), False),
    ("ccc_number", "CCC Number (10 digits)", ("ccc_number", "ccc_no", "ccc"), True),
    ("nupi", "Unique Patient Number (NUPI)", ("nupi", "unique_patient"), False),
    ("date_of_birth", "Date of Birth (ddmmyyyy)", ("date_of_birth", "dob"), True),
    ("age_yrs", "Age (Yrs)", ("age_yrs", "age"), True),
    ("sex", "Sex (M/F)", ("sex_m_f", "sex", "gender"), True),
    ("phone_contact", "Phone Contact", ("phone_contact", "phone"), False),
    ("date_of_enrolment_on_art", "Date of enrolment on ART", ("date_of_enrolment", "enrolment_on_art", "enrollment_on_art"), True),
    ("typology", "Typology", ("typology", "population_type"), True),
    ("disability", "Disability (Yes/No)", ("disability_yes_no", "disability"), False),
    ("nature_of_disability", "Nature of Disability", ("nature_of_disability",), False),
    ("missed_appointment_date", "Missed Appointment Date", ("missed_appointment_date",), True),
    ("tracing_date_m1", "Date of Community Tracing (1st)", ("date_of_community_tracing",), False),
    ("tracing_outcome_m1", "Tracing outcome (1st)", ("tracing_outcome",), False),
    ("tracing_date_m2", "Date of Community Tracing (2nd)", ("date_of_community_tracing",), False),
    ("tracing_outcome_m2", "Tracing outcome (2nd)", ("tracing_outcome",), False),
    ("tracing_date_m3", "Date of Community Tracing (3rd)", ("date_of_community_tracing",), False),
    ("tracing_outcome_m3", "Tracing outcome (3rd)", ("tracing_outcome",), False),
    ("final_outcome", "Final Outcome", ("final_outcome",), True),
    ("linked_facility", "Linked Facility", ("linked_facility",), False),
    ("date_received_linked_facility", "Date Received at linked facility", ("date_received_at_linked", "date_received"), False),
    ("reason_for_missed_appointment", "Reason for missed appointment", ("reason_for_missed",), False),
)

# Monthly block field matcher tokens (9 slots per month)
MONTHLY_SLOT_PATTERNS: tuple[tuple[str, ...], ...] = (
    ("date_returned_into_care", "date_returned"),  # +0
    ("reached",),  # +1
    ("treatment_literacy",),  # +2
    ("adherence_support",),  # +3
    ("attended_support_group", "support_group"),  # +4
    ("psychosocial_support", "psychosocial"),  # +5
    ("plhiv_status_in_care", "status_in_care"),  # +6
    ("tca_date", "tca"),  # +7
    ("remarks", "comments"),  # +8
)

_KNOWN_TCS_TYPOLOGIES = frozenset({"AYP", "GP", "PMTCT", "KP", "FSW", "MSM", "PWID", "TG", "VP", "AGYW", "GENERAL POPULATION"})
_KNOWN_FINAL_OUTCOMES = frozenset({"returned to care", "return to care", "rtc", "on follow up", "self to", "dead", "ltfu", "lost to follow up", "still in care at ccc", "other"})
_KNOWN_SEX = frozenset({"M", "F", "MALE", "FEMALE"})
_DATE_STR_RE = re.compile(r"^\d{1,4}[/\-.]\d{1,2}[/\-.]\d{1,4}")


def _is_unnamed(raw: Any) -> bool:
    s = str(raw or "").strip()
    return (not s) or bool(_UNNAMED_RE.match(s))


def _match_fixed_field(raw_h: str, already_matched: set[str]) -> str | None:
    """Match a Row 6 fixed header to its canonical field key (disambiguating repeated tracing cols)."""
    tok = normalize_token(raw_h)
    if not tok:
        return None
    # Disambiguate sub_county before county, nature_of_disability before disability, linked_facility before health_facility
    if "sub_county" in tok or "subcounty" in tok:
        return "sub_county"
    if tok == "county":
        return "county"
    if "nature_of_disability" in tok:
        return "nature_of_disability"
    if "disability" in tok:
        return "disability"
    if "linked_facility" in tok and "date" not in tok:
        return "linked_facility"
    if "health_facility" in tok or tok == "facility":
        return "health_facility"
    if "date_received" in tok:
        return "date_received_linked_facility"
    if "date_of_community_tracing" in tok:
        for k in ("tracing_date_m1", "tracing_date_m2", "tracing_date_m3"):
            if k not in already_matched:
                return k
        return None
    if "tracing_outcome" in tok:
        for k in ("tracing_outcome_m1", "tracing_outcome_m2", "tracing_outcome_m3"):
            if k not in already_matched:
                return k
        return None

    for key, _lbl, patterns, _req in FIXED_FIELD_SPECS:
        if key in already_matched:
            continue
        if key in {
            "sub_county", "county", "nature_of_disability", "disability",
            "linked_facility", "health_facility", "date_received_linked_facility",
            "tracing_date_m1", "tracing_date_m2", "tracing_date_m3",
            "tracing_outcome_m1", "tracing_outcome_m2", "tracing_outcome_m3",
        }:
            continue
        for pat in patterns:
            if pat == tok or tok.startswith(f"{pat}_") or (len(pat) >= 4 and pat in tok):
                return key
    return None


def _score_unnamed_fixed(field_key: str, samples: list[Any], exact_1to1: bool) -> int:
    cleaned = [str(v).strip() for v in samples if v is not None and str(v).strip() != ""]
    if field_key == "typology":
        if not cleaned:
            return -1
        hits = sum(1 for v in cleaned if v.upper() in _KNOWN_TCS_TYPOLOGIES)
        return 2 if hits / len(cleaned) >= 0.5 else -1
    if field_key == "final_outcome":
        if not cleaned:
            return -1
        hits = sum(1 for v in cleaned if v.lower() in _KNOWN_FINAL_OUTCOMES)
        return 2 if hits / len(cleaned) >= 0.5 else -1
    if field_key == "sex":
        if not cleaned:
            return 0 if exact_1to1 else -1
        hits = sum(1 for v in cleaned if v.upper() in _KNOWN_SEX)
        return 2 if hits / len(cleaned) >= 0.5 else -1
    if field_key in {"date_of_birth", "date_of_enrolment_on_art", "missed_appointment_date"}:
        if not cleaned:
            return 0 if exact_1to1 else -1
        hits = sum(
            1
            for v in samples
            if isinstance(v, (datetime.date, datetime.datetime))
            or _DATE_STR_RE.match(str(v or "").strip())
        )
        return 2 if hits / len(cleaned) >= 0.5 else -1
    if field_key == "age_yrs":
        if not cleaned:
            return 0 if exact_1to1 else -1
        hits = 0
        for v in cleaned:
            try:
                if 0 <= float(v) <= 120:
                    hits += 1
            except ValueError:
                pass
        return 2 if hits / len(cleaned) >= 0.5 else -1
    if cleaned:
        return 1
    return 0 if exact_1to1 else -1


def _match_monthly_slot(raw_h: str) -> int | None:
    tok = normalize_token(raw_h)
    if not tok:
        return None
    for slot_idx, pats in enumerate(MONTHLY_SLOT_PATTERNS):
        for pat in pats:
            if pat == tok or (len(pat) >= 4 and pat in tok):
                return slot_idx
    return None


def detect_available_periods(header_map: TCSHeaderMap) -> dict[str, list[int]]:
    """Return available reporting years per half-year period detected in ``header_map``."""
    by_period: dict[str, set[int]] = {"July–December": set(), "January–June": set()}
    for yr, mon in header_map.detected_month_years:
        if mon in TCS_PERIOD_MONTHS["July–December"]:
            by_period["July–December"].add(yr)
        elif mon in TCS_PERIOD_MONTHS["January–June"]:
            by_period["January–June"].add(yr)
    return {k: sorted(v) for k, v in by_period.items()}


def resolve_tcs_period_plan(
    header_map: TCSHeaderMap,
    reporting_period: str,
    reporting_year: int | None = None,
) -> TCSPeriodPlan:
    """Resolve fixed TCS columns and selected-period 9-column monthly blocks."""
    errors: list[str] = []
    advisories: list[str] = []
    dropped_aliens: list[TCSDroppedAlienColumn] = []
    recovered_unnamed: list[tuple[int, str]] = []

    if reporting_period not in TCS_PERIOD_MONTHS:
        return TCSPeriodPlan(
            fixed_col_map={},
            source_has_region_col=False,
            all_month_blocks=[],
            selected_blocks=[],
            removed_blocks=[],
            errors=[f"Unsupported reporting period '{reporting_period}'."],
        )

    n_cols = len(header_map.header_row)
    if n_cols < 20:
        return TCSPeriodPlan(
            fixed_col_map={},
            source_has_region_col=False,
            all_month_blocks=[],
            selected_blocks=[],
            removed_blocks=[],
            errors=[f"Register sheet has only {n_cols} columns; expected TCS fixed + monthly columns."],
        )

    # 1. Classify columns by Row 5 month banner
    col_ym: list[tuple[int, int] | None] = [
        parse_month_header_value(header_map.month_row[i]) if i < len(header_map.month_row) else None
        for i in range(n_cols)
    ]
    first_month_col = next((i for i, ym in enumerate(col_ym) if ym is not None), n_cols)
    if first_month_col == n_cols:
        return TCSPeriodPlan(
            fixed_col_map={},
            source_has_region_col=False,
            all_month_blocks=[],
            selected_blocks=[],
            removed_blocks=[],
            errors=[
                f"No monthly date headers found on Row {header_map.month_row_1based} of '{header_map.register_sheet}'."
            ],
        )

    # 2. Match fixed columns (0 .. first_month_col - 1), recovering unnamed required cols & dropping aliens
    fixed_map: dict[str, int | None] = {spec[0]: None for spec in FIXED_FIELD_SPECS}
    matched_keys: set[str] = set()
    unnamed_fixed: list[int] = []

    for c_idx in range(first_month_col):
        raw_h = header_map.header_row[c_idx]
        if _is_unnamed(raw_h):
            unnamed_fixed.append(c_idx)
            continue
        tok = normalize_token(raw_h)
        if tok in _SERIAL_TOKENS:
            continue
        fkey = _match_fixed_field(raw_h, matched_keys)
        if fkey is not None:
            fixed_map[fkey] = c_idx
            matched_keys.add(fkey)
        else:
            dropped_aliens.append(
                TCSDroppedAlienColumn(col_1based=c_idx + 1, header=raw_h.strip(), location="Register (Fixed)")
            )

    # Attempt observation-verified recovery for any missing required fixed columns
    spec_keys = [s[0] for s in FIXED_FIELD_SPECS]
    spec_labels = {s[0]: s[1] for s in FIXED_FIELD_SPECS}
    spec_required = {s[0]: s[3] for s in FIXED_FIELD_SPECS}
    used_unnamed: set[int] = set()

    for idx_s, fkey in enumerate(spec_keys):
        if fixed_map[fkey] is not None or not spec_required[fkey]:
            continue
        # Find nearest matched neighbors to bound the positional gap
        left_b = -1
        for prev_i in range(idx_s - 1, -1, -1):
            if fixed_map[spec_keys[prev_i]] is not None:
                left_b = int(fixed_map[spec_keys[prev_i]])  # type: ignore[arg-type]
                break
        right_b = first_month_col
        for next_i in range(idx_s + 1, len(spec_keys)):
            if fixed_map[spec_keys[next_i]] is not None:
                right_b = int(fixed_map[spec_keys[next_i]])  # type: ignore[arg-type]
                break
        cands = [c for c in unnamed_fixed if left_b < c < right_b and c not in used_unnamed]
        if not cands:
            continue
        best_c: int | None = None
        best_sc = -1
        for c in cands:
            sc = _score_unnamed_fixed(fkey, header_map.unnamed_samples.get(c, []), exact_1to1=(len(cands) == 1))
            if sc > best_sc:
                best_sc = sc
                best_c = c
        if best_c is not None and best_sc >= 0:
            fixed_map[fkey] = best_c
            used_unnamed.add(best_c)
            recovered_unnamed.append((best_c + 1, spec_labels[fkey]))

    for c in unnamed_fixed:
        if c not in used_unnamed:
            dropped_aliens.append(
                TCSDroppedAlienColumn(col_1based=c + 1, header="(Unnamed)", location="Register (Fixed)")
            )

    missing_req_fixed = [
        spec_labels[k] for k in spec_keys if spec_required[k] and fixed_map[k] is None
    ]
    if missing_req_fixed:
        errors.append(
            f"Missing required TCS fixed column(s): {', '.join(missing_req_fixed)}."
        )

    source_has_region = fixed_map["region"] is not None
    if not source_has_region:
        advisories.append(
            "Source SR workbook has no 'Region' column — will populate 'Region' from the selected Region."
        )

    # 3. Group contiguous monthly blocks from first_month_col .. n_cols
    all_blocks: list[TCSMonthBlock] = []
    idx = first_month_col
    while idx < n_cols:
        ym = col_ym[idx]
        if ym is None:
            raw_h = header_map.header_row[idx]
            dropped_aliens.append(
                TCSDroppedAlienColumn(
                    col_1based=idx + 1,
                    header="(Unnamed)" if _is_unnamed(raw_h) else raw_h.strip(),
                    location="Register (Unassigned/Trailing)",
                )
            )
            idx += 1
            continue
        start = idx
        while idx < n_cols and col_ym[idx] == ym:
            idx += 1
        raw_slice = list(range(start, idx))
        yr, mon = ym
        mon_name = TCS_MONTH_NAMES[mon]

        # Align the 9 monthly fields inside this block, tolerating verified template quirks
        # (e.g., stray date typed in M9/M11 Row 6 header) and dropping extra trailing alien cols.
        slot_cols: list[int | None] = [None] * EXPECTED_TCS_MONTHLY_BLOCK_COLS
        unmatched_in_block: list[int] = []
        for c_i in raw_slice:
            slot = _match_monthly_slot(header_map.header_row[c_i])
            if slot is not None and slot_cols[slot] is None:
                slot_cols[slot] = c_i
            else:
                unmatched_in_block.append(c_i)

        # Fill any missing slot (e.g., stray date typed in Row 6 or blank header) positionally
        # if an unmatched column sits strictly between its matched slot neighbors.
        used_unmatched: set[int] = set()
        for s_i in range(EXPECTED_TCS_MONTHLY_BLOCK_COLS):
            if slot_cols[s_i] is not None:
                continue
            lb = slot_cols[s_i - 1] if s_i > 0 and slot_cols[s_i - 1] is not None else (start - 1)
            rb = slot_cols[s_i + 1] if s_i + 1 < EXPECTED_TCS_MONTHLY_BLOCK_COLS and slot_cols[s_i + 1] is not None else idx
            cands = [c for c in unmatched_in_block if lb < c < rb and c not in used_unmatched]
            if len(cands) == 1:
                c_rec = cands[0]
                slot_cols[s_i] = c_rec
                used_unmatched.add(c_rec)
                raw_hdr_txt = header_map.header_row[c_rec].strip()
                if _is_unnamed(raw_hdr_txt):
                    recovered_unnamed.append((c_rec + 1, f"{mon_name} {yr}: {TCS_MONTHLY_FIELD_LABELS[s_i]}"))
                else:
                    advisories.append(
                        f"Normalized quirky header Col {c_rec + 1} ('{raw_hdr_txt}') in {mon_name} {yr} "
                        f"as '{TCS_MONTHLY_FIELD_LABELS[s_i]}'."
                    )

        for c_extra in unmatched_in_block:
            if c_extra not in used_unmatched:
                raw_h = header_map.header_row[c_extra]
                dropped_aliens.append(
                    TCSDroppedAlienColumn(
                        col_1based=c_extra + 1,
                        header="(Unnamed)" if _is_unnamed(raw_h) else raw_h.strip(),
                        location=f"Register ({mon_name} {yr})",
                    )
                )

        if all(c is not None for c in slot_cols):
            resolved_9 = [int(c) for c in slot_cols if c is not None]
            all_blocks.append(
                TCSMonthBlock(
                    year=yr,
                    month_num=mon,
                    month_name=mon_name,
                    col_indices_0based=resolved_9,
                    raw_headers=[header_map.header_row[c] for c in resolved_9],
                    source_header_raw=header_map.month_row[start],
                )
            )
        else:
            missing_m = [
                TCS_MONTHLY_FIELD_LABELS[s_i]
                for s_i, c in enumerate(slot_cols)
                if c is None
            ]
            # Only error if this month belongs to the selected reporting period
            if mon in TCS_PERIOD_MONTHS[reporting_period]:
                errors.append(
                    f"Month '{mon_name} {yr}' is missing required column(s): {', '.join(missing_m)}."
                )

    # 4. Filter blocks for the selected reporting period & validate year / duplicates / coverage
    target_months = TCS_PERIOD_MONTHS[reporting_period]
    period_blocks = [b for b in all_blocks if b.month_num in target_months]
    detected_years = sorted({b.year for b in period_blocks})

    if not detected_years:
        errors.append(
            f"No monthly columns found for '{reporting_period}'. "
            f"Detected months in workbook: {', '.join(b.label for b in all_blocks) or 'None'}."
        )
        selected_blocks: list[TCSMonthBlock] = []
        removed_blocks = list(all_blocks)
    else:
        if reporting_year is not None:
            if reporting_year not in detected_years:
                errors.append(
                    f"Requested year {reporting_year} not found for '{reporting_period}' "
                    f"(available year(s): {', '.join(str(y) for y in detected_years)})."
                )
            target_yr = reporting_year
        elif len(detected_years) > 1:
            errors.append(
                f"Multiple reporting years detected for '{reporting_period}': "
                f"{', '.join(str(y) for y in detected_years)}. Please select a specific year."
            )
            target_yr = detected_years[0]
        else:
            target_yr = detected_years[0]

        yr_blocks = [b for b in period_blocks if b.year == target_yr]
        by_mon: dict[int, list[TCSMonthBlock]] = {}
        for b in yr_blocks:
            by_mon.setdefault(b.month_num, []).append(b)

        dup_mons = [TCS_MONTH_NAMES[m] for m, blks in by_mon.items() if len(blks) > 1]
        if dup_mons:
            errors.append(
                f"Duplicate monthly block(s) in '{reporting_period} {target_yr}': {', '.join(dup_mons)}."
            )

        missing_mons = [TCS_MONTH_NAMES[m] for m in target_months if m not in by_mon]
        if missing_mons:
            advisories.append(
                f"Partial period coverage in '{reporting_period} {target_yr}': "
                f"missing month block(s) {', '.join(missing_mons)}."
            )

        selected_blocks = [by_mon[m][0] for m in target_months if m in by_mon and len(by_mon[m]) == 1]
        sel_keys = {(b.year, b.month_num) for b in selected_blocks}
        removed_blocks = [b for b in all_blocks if (b.year, b.month_num) not in sel_keys]

    if recovered_unnamed:
        preview = ", ".join(f"Col {c} → '{h}'" for c, h in recovered_unnamed[:6])
        advisories.append(f"Recovered {len(recovered_unnamed)} unnamed required column(s): {preview}.")
    if dropped_aliens:
        preview = ", ".join(d.display_label() for d in dropped_aliens[:6])
        extra = f" (+{len(dropped_aliens) - 6} more)" if len(dropped_aliens) > 6 else ""
        advisories.append(f"Dropped {len(dropped_aliens)} alien/non-template column(s): {preview}{extra}.")

    return TCSPeriodPlan(
        fixed_col_map=fixed_map,
        source_has_region_col=source_has_region,
        all_month_blocks=all_blocks,
        selected_blocks=selected_blocks,
        removed_blocks=removed_blocks,
        detected_years_for_period=detected_years,
        dropped_alien_cols=dropped_aliens,
        recovered_unnamed_cols=recovered_unnamed,
        advisories=advisories,
        errors=errors,
    )
