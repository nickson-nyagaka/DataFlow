"""Shared TCS cleaning, DQA date checks, RTBC, dynamic latest-month Retention, and summary_table engine.

Reused identically by both National Review and Regional Review so every summary figure
matches the documented methodology in ConsolidatedTCS.ipynb with zero drift.
"""

from __future__ import annotations

import hashlib
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from core.ingestion import load_sheet_frame
from core.tcs.models import (
    TCS_BLANK_LIKE_TOKENS,
    TCS_MONTHLY_FIELD_KEYS,
    TCS_RTBC_NORMALIZED_VALUES,
    TCS_STATUS_MAP,
    TCS_VALID_STATUS_CATEGORIES,
    TCSAnalysisResult,
    TCSContext,
    TCSHeaderMap,
    TCSMonthBlock,
    TCSPeriodPlan,
    TCSReconciliationRow,
)
from core.tcs.period_resolver import FIXED_FIELD_SPECS
from reporting.template_exporter import format_date_ddmmyyyy_value

_FIXED_DATE_COLS: frozenset[str] = frozenset(
    {
        "date_of_birth",
        "date_of_enrolment_on_art",
        "missed_appointment_date",
        "tracing_date_m1",
        "tracing_date_m2",
        "tracing_date_m3",
        "date_received_linked_facility",
    }
)
_MONTHLY_DATE_PREFIXES: tuple[str, ...] = ("date_returned_into_care__", "tca_date__")


def mask_ccc_for_audit(ccc: str) -> str:
    """Deterministic anonymized CCC token for audit/DQA logs (zero raw PII)."""
    s = str(ccc or "").strip().upper()
    if not s or s in {"NAN", "NONE", "<NA>"}:
        return "(MISSING)"
    h = hashlib.sha256(f"DATAFLOW_TCS_AUDIT_{s}".encode()).hexdigest()[:8].upper()
    return f"CCC-{h}"


def _norm_str(val: Any) -> str:
    if val is None or pd.isna(val):
        return ""
    s = str(val).strip()
    if s.lower() in {"nan", "none", "nat", "<na>"}:
        return ""
    return s


def _normalize_status_token(val: Any) -> str:
    """Normalize a PLHIV Status in Care value into Active/Defaulter/Dead/TO or ''."""
    s = _norm_str(val).lower()
    if not s or s in TCS_BLANK_LIKE_TOKENS:
        return ""
    return TCS_STATUS_MAP.get(s, "")


def _is_tcs_date_col(col: str) -> bool:
    return col in _FIXED_DATE_COLS or col.startswith(_MONTHLY_DATE_PREFIXES)


def _parse_dmy_series(s: pd.Series) -> pd.Series:
    return pd.to_datetime(s, format="%d/%m/%Y", errors="coerce")


def extract_canonical_tcs_frame(
    file_path: str | Path,
    header_map: TCSHeaderMap,
    period_plan: TCSPeriodPlan,
    *,
    region_override: str | None = None,
) -> tuple[pd.DataFrame, int, int]:
    """Load and project a TCS Register into canonical fixed + selected-period monthly columns.

    - Inserts 'region' populated with ``region_override`` if the SR file omits Region
      (or enforces ``region_override`` when provided in Regional Review).
    - Standardizes all date columns to ``DD/MM/YYYY``.
    - Filters out blank-CCC template rows (matching ConsolidatedTCS.ipynb Cell 6).

    Returns ``(canonical_df, raw_rows_in, blank_ccc_excluded)``.
    """
    if not period_plan.is_valid:
        raise ValueError("Invalid TCS period plan: " + "; ".join(period_plan.errors))
    if not header_map.register_sheet:
        raise ValueError(f"Register worksheet not found in '{header_map.file_name}'.")

    raw_df, rows_in, dropped_empty = load_sheet_frame(
        Path(file_path),
        header_map.register_sheet,
        skiprows=max(0, header_map.header_row_1based - 1),
    )

    n_rows = len(raw_df)
    n_src = raw_df.shape[1]
    empty_s = pd.Series([""] * n_rows, index=raw_df.index, dtype="object")

    cols: dict[str, pd.Series] = {}
    for fkey, _lbl, _pats, _req in FIXED_FIELD_SPECS:
        src_idx = period_plan.fixed_col_map.get(fkey)
        if fkey == "region":
            if region_override:
                cols["region"] = pd.Series([region_override.upper()] * n_rows, index=raw_df.index, dtype="object")
            elif src_idx is not None and src_idx < n_src:
                cols["region"] = raw_df.iloc[:, src_idx]
            else:
                cols["region"] = empty_s
        else:
            cols[fkey] = raw_df.iloc[:, src_idx] if (src_idx is not None and src_idx < n_src) else empty_s

    # Project selected-period monthly blocks with unambiguous YYYY_MM suffixes
    for blk in period_plan.selected_blocks:
        for slot_i, f_prefix in enumerate(TCS_MONTHLY_FIELD_KEYS):
            col_name = f"{f_prefix}__{blk.short_key}"
            src_idx = blk.col_indices_0based[slot_i]
            cols[col_name] = raw_df.iloc[:, src_idx] if src_idx < n_src else empty_s

    df = pd.DataFrame(cols, index=raw_df.index)

    # Filter blank CCC rows (matching Cell 6: drop NaN or '')
    ccc_clean = df["ccc_number"].map(_norm_str)
    valid_mask = ccc_clean.ne("")
    blank_ccc_in_frame = int((~valid_mask).sum())
    df = df.loc[valid_mask].reset_index(drop=True)

    # Strip whitespace & standardize date columns to DD/MM/YYYY
    for col in df.columns:
        if _is_tcs_date_col(col):
            df[col] = df[col].map(lambda v: format_date_ddmmyyyy_value(v) or _norm_str(v))
        else:
            df[col] = df[col].map(_norm_str)

    # Uppercase key grouping/ID columns (matching Cell 22)
    for col in ("region", "sr_name", "county", "typology", "sub_county", "sex", "ccc_number"):
        if col in df.columns:
            df[col] = df[col].str.upper()

    # Fallback SR Name from Row 3 banner if sr_name column is empty
    if header_map.sr_banner_name and (df["sr_name"] == "").all():
        df["sr_name"] = header_map.sr_banner_name.strip().upper()

    total_excluded = int(dropped_empty + blank_ccc_in_frame)
    return df, int(rows_in), total_excluded


def deduplicate_tcs_ccc_dob(
    df: pd.DataFrame,
    *,
    source_file: str = "",
) -> tuple[pd.DataFrame, int, int, list[dict[str, Any]]]:
    """Drop duplicate rows matching BOTH ``ccc_number`` AND ``date_of_birth`` (DD/MM/YYYY).

    If two rows share the same ``ccc_number`` with DIFFERENT ``date_of_birth``,
    preserve both rows and flag a Critical ``TCS_CCC_DOB_CONFLICT`` DQA record.

    Returns ``(dedup_df, dropped_dups_count, conflicts_count, dqa_rows)``.
    """
    if df.empty:
        return df.copy(), 0, 0, []

    seen_ccc: dict[str, set[str]] = {}
    keep_mask: list[bool] = []
    dropped_dups = 0
    conflicts = 0
    dqa_rows: list[dict[str, Any]] = []

    for idx in range(len(df)):
        ccc = _norm_str(df.at[idx, "ccc_number"]).upper()
        dob = _norm_str(df.at[idx, "date_of_birth"])
        sr = _norm_str(df.at[idx, "sr_name"])
        reg = _norm_str(df.at[idx, "region"])

        if ccc not in seen_ccc:
            seen_ccc[ccc] = {dob}
            keep_mask.append(True)
        elif dob in seen_ccc[ccc]:
            dropped_dups += 1
            keep_mask.append(False)
            dqa_rows.append(
                {
                    "Region": reg,
                    "SR Name": sr,
                    "CCC Number": ccc,
                    "Message": "Duplicate client row (matching CCC Number and Date of Birth) dropped.",
                }
            )
        else:
            conflicts += 1
            seen_ccc[ccc].add(dob)
            keep_mask.append(True)
            dqa_rows.append(
                {
                    "Region": reg,
                    "SR Name": sr,
                    "CCC Number": ccc,
                    "Message": "Duplicate CCC Number with conflicting Date of Birth detected — manual review required.",
                }
            )

    return df.loc[keep_mask].reset_index(drop=True), dropped_dups, conflicts, dqa_rows


def _resolve_latest_populated_month(
    df: pd.DataFrame,
    selected_blocks: list[TCSMonthBlock],
) -> tuple[TCSMonthBlock | None, int, list[str]]:
    """Find the latest month in ``selected_blocks`` with >= 1 valid PLHIV Status in Care value."""
    advisories: list[str] = []
    if df.empty or not selected_blocks:
        return None, 0, advisories

    ordered = sorted(selected_blocks, key=lambda b: (b.year, b.month_num), reverse=True)
    for blk in ordered:
        col = f"plhiv_status_in_care__{blk.short_key}"
        if col not in df.columns:
            continue
        norm_s = df[col].map(_normalize_status_token)
        valid_count = int(norm_s.ne("").sum())
        if valid_count > 0:
            cov_pct = (valid_count / len(df)) * 100.0
            if cov_pct < 5.0 and len(df) >= 20:
                advisories.append(
                    f"Low care-status coverage in latest populated month '{blk.label}': "
                    f"{valid_count:,}/{len(df):,} ({cov_pct:.1f}%) clients have a valid status."
                )
            return blk, valid_count, advisories

    return None, 0, advisories


def run_tcs_analysis(
    canonical_df: pd.DataFrame,
    selected_blocks: list[TCSMonthBlock],
    ctx: TCSContext,
    *,
    prior_dqa_rows: pd.DataFrame | None = None,
    reconciliation_rows: list[TCSReconciliationRow] | None = None,
    advisories: list[str] | None = None,
    source_files: list[dict[str, Any]] | None = None,
    already_deduplicated: bool = False,
) -> TCSAnalysisResult:
    """Execute the complete TCS analytical pipeline (exact ConsolidatedTCS.ipynb parity)."""
    all_advisories = list(advisories or [])
    dqa_list: list[dict[str, Any]] = []
    if prior_dqa_rows is not None and not prior_dqa_rows.empty:
        dqa_list.extend(prior_dqa_rows.to_dict(orient="records"))

    df = canonical_df.copy()
    dropped_dups = 0
    if not already_deduplicated:
        src_name = source_files[0].get("file_name", "") if source_files else ""
        df, dropped_dups, _conf, dup_dqa = deduplicate_tcs_ccc_dob(df, source_file=src_name)
        dqa_list.extend(dup_dqa)

    # 1. Age group derivation (exact Cell 25 thresholds)
    age_num = pd.to_numeric(df["age_yrs"], errors="coerce")
    df["age_group"] = age_num.apply(
        lambda x: (
            "Below 15"
            if x < 15
            else ("15-19" if 15 <= x <= 19 else ("20-24" if 20 <= x <= 24 else "Above 25+"))
        )
        if pd.notnull(x)
        else "Unknown"
    )

    # 2. DQA Date Logic Checks (Cells 14, 16, 18, 21 of ConsolidatedTCS.ipynb)
    dob_dt = _parse_dmy_series(df["date_of_birth"])
    enr_dt = _parse_dmy_series(df["date_of_enrolment_on_art"])
    miss_dt = _parse_dmy_series(df["missed_appointment_date"])

    def _flag_date_rule(
        mask: pd.Series,
        left_label: str,
        left_dt: pd.Series,
        right_label: str,
        right_dt: pd.Series,
        context_suffix: str = "",
    ) -> int:
        count = 0
        for idx in df.index[mask.fillna(False)]:
            l_val = left_dt.at[idx]
            r_val = right_dt.at[idx]
            l_str = l_val.strftime("%d/%m/%Y") if pd.notna(l_val) else ""
            r_str = r_val.strftime("%d/%m/%Y") if pd.notna(r_val) else ""
            diff_days = int((l_val - r_val).days) if (pd.notna(l_val) and pd.notna(r_val)) else 0
            day_word = "day" if diff_days == 1 else "days"
            ctx_part = f" in {context_suffix}" if context_suffix else ""
            dqa_list.append(
                {
                    "Region": df.at[idx, "region"],
                    "SR Name": df.at[idx, "sr_name"],
                    "CCC Number": _norm_str(df.at[idx, "ccc_number"]),
                    "Message": (
                        f"{left_label} ({l_str}) is after {right_label} ({r_str})"
                        f"{ctx_part} (+{diff_days:,} {day_word})."
                    ),
                }
            )
            count += 1
        return count

    cnt_enr_gt_miss = _flag_date_rule(
        enr_dt > miss_dt,
        "Date of enrolment on ART",
        enr_dt,
        "Missed Appointment Date",
        miss_dt,
    )
    cnt_dob_gt_enr = _flag_date_rule(
        dob_dt > enr_dt,
        "Date of Birth",
        dob_dt,
        "Date of enrolment on ART",
        enr_dt,
    )

    cnt_enr_gt_ret = 0
    cnt_ret_gt_tca = 0
    for blk in selected_blocks:
        ret_col = f"date_returned_into_care__{blk.short_key}"
        tca_col = f"tca_date__{blk.short_key}"
        if ret_col in df.columns:
            ret_dt = _parse_dmy_series(df[ret_col])
            cnt_enr_gt_ret += _flag_date_rule(
                enr_dt > ret_dt,
                "Date of enrolment on ART",
                enr_dt,
                "Date Returned into care",
                ret_dt,
                context_suffix=blk.label,
            )
            if tca_col in df.columns:
                tca_dt = _parse_dmy_series(df[tca_col])
                cnt_ret_gt_tca += _flag_date_rule(
                    ret_dt > tca_dt,
                    "Date Returned into care",
                    ret_dt,
                    "TCA Date",
                    tca_dt,
                    context_suffix=blk.label,
                )

    date_dqa_summary = pd.DataFrame(
        [
            {
                "Date Discrepancy Check": "Date of Enrolment on ART > Missed Appointment Date",
                "Flagged Records": cnt_enr_gt_miss,
                "Status": "✅ Pass" if cnt_enr_gt_miss == 0 else f"⚠️ {cnt_enr_gt_miss:,} Flagged",
            },
            {
                "Date Discrepancy Check": "Date of Birth > Date of Enrolment on ART",
                "Flagged Records": cnt_dob_gt_enr,
                "Status": "✅ Pass" if cnt_dob_gt_enr == 0 else f"⚠️ {cnt_dob_gt_enr:,} Flagged",
            },
            {
                "Date Discrepancy Check": "Date of Enrolment on ART > Date Returned into Care",
                "Flagged Records": cnt_enr_gt_ret,
                "Status": "✅ Pass" if cnt_enr_gt_ret == 0 else f"⚠️ {cnt_enr_gt_ret:,} Flagged",
            },
            {
                "Date Discrepancy Check": "Date Returned into Care > TCA Date",
                "Flagged Records": cnt_ret_gt_tca,
                "Status": "✅ Pass" if cnt_ret_gt_tca == 0 else f"⚠️ {cnt_ret_gt_tca:,} Flagged",
            },
        ]
    )

    # 3. Returned Back to Care (RTBC) — Cell 40 logic
    final_out_norm = df["final_outcome"].map(lambda v: _norm_str(v).lower())
    non_exact_rtbc = final_out_norm.isin({"return to care", "rtc"})
    if non_exact_rtbc.any():
        all_advisories.append(
            f"Normalized {int(non_exact_rtbc.sum()):,} benign Final Outcome variant(s) ('Return To Care'/'RTC') to 'Returned to Care'."
        )
    df["_rtbc_flag"] = final_out_norm.isin(TCS_RTBC_NORMALIZED_VALUES).astype(int)

    # Flag unexpected/blank Final Outcome values in DQA
    blank_fo = final_out_norm.eq("")
    if blank_fo.any():
        for idx in df.index[blank_fo][:200]:
            dqa_list.append(
                {
                    "Region": df.at[idx, "region"],
                    "SR Name": df.at[idx, "sr_name"],
                    "CCC Number": _norm_str(df.at[idx, "ccc_number"]),
                    "Message": "Final Outcome is blank.",
                }
            )

    # 4. Dynamic Latest-Populated-Month Retention (per-SR aware for multi-SR Regional Review)
    sr_retention_months: dict[str, str | None] = {}
    effective_status = pd.Series([""] * len(df), index=df.index, dtype="object")
    unique_srs = sorted(df["sr_name"].unique().tolist())

    if len(unique_srs) <= 1:
        latest_blk, _cnt, mon_advs = _resolve_latest_populated_month(df, selected_blocks)
        all_advisories.extend(mon_advs)
        sr_key = unique_srs[0] if unique_srs else "(All)"
        sr_retention_months[sr_key] = latest_blk.label if latest_blk else None
        if latest_blk is not None:
            st_col = f"plhiv_status_in_care__{latest_blk.short_key}"
            effective_status = df[st_col].map(_normalize_status_token)
            # Flag unrecognized non-blank status strings
            raw_st = df[st_col].map(lambda v: _norm_str(v).lower())
            unrec_mask = (~raw_st.isin(TCS_BLANK_LIKE_TOKENS)) & effective_status.eq("")
            for idx in df.index[unrec_mask][:200]:
                dqa_list.append(
                    {
                        "Region": df.at[idx, "region"],
                        "SR Name": df.at[idx, "sr_name"],
                        "CCC Number": _norm_str(df.at[idx, "ccc_number"]),
                        "Message": f"Unrecognized PLHIV Status in Care ({latest_blk.label}): '{df.at[idx, st_col]}'.",
                    }
                )
    else:
        for sr in unique_srs:
            sr_mask = df["sr_name"] == sr
            sr_sub = df.loc[sr_mask]
            sr_blk, _cnt, mon_advs = _resolve_latest_populated_month(sr_sub, selected_blocks)
            for a in mon_advs:
                all_advisories.append(f"[{sr}] {a}")
            sr_retention_months[sr] = sr_blk.label if sr_blk else None
            if sr_blk is not None:
                st_col = f"plhiv_status_in_care__{sr_blk.short_key}"
                effective_status.loc[sr_mask] = sr_sub[st_col].map(_normalize_status_token)

    populated_months_set = {m for m in sr_retention_months.values() if m is not None}
    retention_halted_reason: str | None = None
    if not populated_months_set:
        retention_month_used = None
        retention_halted_reason = (
            f"No valid populated 'PLHIV Status in Care' month was found within '{ctx.period_label}'. "
            "Retention calculation was halted (earlier reporting periods are never used as fallback)."
        )
        all_advisories.append(retention_halted_reason)
    elif len(populated_months_set) == 1:
        retention_month_used = next(iter(populated_months_set))
    else:
        retention_month_used = "Per-SR latest month (" + ", ".join(
            f"{sr}: {m or 'None'}" for sr, m in sr_retention_months.items()
        ) + ")"

    df["_effective_status"] = effective_status
    df["_retention_flag"] = (effective_status == "Active").astype(int)

    # 5. Build exact summary_table (Cell 40 parity)
    grp_cols = ["region", "sr_name", "typology", "county"]
    for gc_col in grp_cols:
        df[gc_col] = df[gc_col].replace({"": "UNKNOWN"}).fillna("UNKNOWN")

    line_listed = (
        df.loc[df["ccc_number"].ne("")]
        .groupby(grp_cols, dropna=False)["ccc_number"]
        .nunique()
        .reset_index(name="line_listed")
    )

    summary_table = (
        df.groupby(grp_cols, dropna=False, as_index=False)
        .agg(
            RBTC=("_rtbc_flag", "sum"),
            Retention=("_retention_flag", "sum"),
        )
        .sort_values(grp_cols)
        .reset_index(drop=True)
    )
    summary_table = summary_table.merge(line_listed, on=grp_cols, how="left")
    summary_table["line_listed"] = summary_table["line_listed"].fillna(0).astype(int)

    total_ll = int(summary_table["line_listed"].sum())
    total_rtbc = int(summary_table["RBTC"].sum())
    total_ret = int(summary_table["Retention"].sum())

    total_row = pd.DataFrame(
        [
            {
                "region": "TOTAL",
                "sr_name": "",
                "typology": "",
                "county": "",
                "RBTC": total_rtbc,
                "Retention": total_ret,
                "line_listed": total_ll,
            }
        ]
    )
    summary_table = pd.concat([summary_table, total_row], ignore_index=True)
    summary_table = summary_table.rename(
        columns={"sr_name": "srname", "line_listed": "linelisted", "RBTC": "RTBC"}
    )
    summary_table = summary_table[
        ["region", "county", "srname", "typology", "linelisted", "RTBC", "Retention"]
    ]

    # 6. Supplementary Notebook Tables (Cells 25, 30, 34, 37)
    def _build_status_breakdown(dim_col: str) -> pd.DataFrame:
        ll = df.groupby(dim_col, dropna=False)["ccc_number"].nunique().reset_index(name="line_listed")
        ct = pd.crosstab(df[dim_col], df["_effective_status"])
        for cat in TCS_VALID_STATUS_CATEGORIES:
            if cat not in ct.columns:
                ct[cat] = 0
        ct = ct[list(TCS_VALID_STATUS_CATEGORIES)].reset_index()
        merged = pd.merge(ll, ct, how="outer", on=dim_col).fillna(0)
        for c in ["line_listed", *TCS_VALID_STATUS_CATEGORIES]:
            merged[c] = merged[c].astype(int)
        merged["Total"] = merged[list(TCS_VALID_STATUS_CATEGORIES)].sum(axis=1)
        merged = merged.sort_values(dim_col).reset_index(drop=True)
        tot = {dim_col: "ALL", "line_listed": int(merged["line_listed"].sum())}
        for c in [*TCS_VALID_STATUS_CATEGORIES, "Total"]:
            tot[c] = int(merged[c].sum())
        return pd.concat([merged, pd.DataFrame([tot])], ignore_index=True)

    typology_status = _build_status_breakdown("typology")
    region_status = _build_status_breakdown("region")

    outcome_breakdown = (
        df.groupby(["region", "sr_name"])["final_outcome"]
        .value_counts()
        .unstack(fill_value=0)
        .reset_index()
    )

    # Age group breakdown with linelisted, RTBC, and Retention (logical age order)
    age_order = {"Below 15": 0, "15-19": 1, "20-24": 2, "Above 25+": 3, "Unknown": 4}
    age_ll = (
        df.loc[df["ccc_number"].ne("")]
        .groupby("age_group", dropna=False)["ccc_number"]
        .nunique()
        .reset_index(name="linelisted")
    )
    age_summary = (
        df.groupby("age_group", dropna=False, as_index=False)
        .agg(RTBC=("_rtbc_flag", "sum"), Retention=("_retention_flag", "sum"))
        .merge(age_ll, on="age_group", how="left")
    )
    age_summary["linelisted"] = age_summary["linelisted"].fillna(0).astype(int)
    age_summary["_ord"] = age_summary["age_group"].map(lambda v: age_order.get(v, 99))
    age_summary = (
        age_summary.sort_values(["_ord", "age_group"])
        .drop(columns=["_ord"])
        .reset_index(drop=True)[["age_group", "linelisted", "RTBC", "Retention"]]
    )
    age_total = pd.DataFrame(
        [
            {
                "age_group": "TOTAL",
                "linelisted": int(age_summary["linelisted"].sum()),
                "RTBC": int(age_summary["RTBC"].sum()),
                "Retention": int(age_summary["Retention"].sum()),
            }
        ]
    )
    age_sex = pd.concat([age_summary, age_total], ignore_index=True)

    # 7. National Disaggregated Summary: Reached (Return to Care + Self TO) by Typology x Sex
    # Exact formula parity with reference TCS SUMMARY sheet
    _reached_outcomes = TCS_RTBC_NORMALIZED_VALUES | {"self to", "self-to", "sto"}
    reached_mask = final_out_norm.isin(_reached_outcomes)
    sex_u = df["sex"].map(lambda v: _norm_str(v).upper())
    sex_short = sex_u.map(lambda v: "M" if v in {"M", "MALE"} else ("F" if v in {"F", "FEMALE"} else v))
    typ_u = df["typology"].map(lambda v: _norm_str(v).upper())

    disagg_specs: list[tuple[str, str, str]] = [
        ("GP — Male", "GP", "M"),
        ("GP — Female", "GP", "F"),
        ("AYP — Male", "AYP", "M"),
        ("AYP — Female", "AYP", "F"),
        ("FSW — Female", "FSW", "F"),
        ("MSM — Male", "MSM", "M"),
        ("PWID — Male", "PWID", "M"),
        ("PWID — Female", "PWID", "F"),
        ("PMTCT — Female", "PMTCT", "F"),
        ("VP — Male", "VP", "M"),
        ("VP — Female", "VP", "F"),
    ]
    disagg_work = pd.DataFrame(
        {
            "Region": df["region"],
            "SR": df["sr_name"],
            "County": df["county"],
        },
        index=df.index,
    )
    for col_lbl, t_code, s_code in disagg_specs:
        disagg_work[col_lbl] = (reached_mask & (typ_u == t_code) & (sex_short == s_code)).astype(int)

    reached_only_cols = [c for c, _, _ in disagg_specs]
    disagg_grp = (
        disagg_work.groupby(["Region", "SR", "County"], dropna=False, as_index=False)[reached_only_cols]
        .sum()
        .sort_values(["SR", "County", "Region"])
        .reset_index(drop=True)
    )
    disagg_grp.insert(0, "No", range(1, len(disagg_grp) + 1))

    tot_disagg: dict[str, Any] = {"No": "", "Region": "TOTAL", "SR": "", "County": ""}
    for nc in reached_only_cols:
        tot_disagg[nc] = int(disagg_grp[nc].sum())
    national_disagg_summary = pd.concat(
        [disagg_grp, pd.DataFrame([tot_disagg])], ignore_index=True
    )

    dqa_df = (
        pd.DataFrame(dqa_list)[["Region", "SR Name", "CCC Number", "Message"]]
        if dqa_list
        else pd.DataFrame(columns=["Region", "SR Name", "CCC Number", "Message"])
    )

    # Strip internal helper flags from cleaned_df before returning
    cleaned_out = df.drop(columns=["_rtbc_flag", "_retention_flag", "_effective_status"], errors="ignore")

    return TCSAnalysisResult(
        context=ctx,
        run_id=f"TCS_{uuid.uuid4().hex[:10].upper()}",
        timestamp_utc=datetime.now(UTC).isoformat(),
        cleaned_df=cleaned_out,
        summary_table=summary_table,
        typology_status_summary=typology_status,
        region_status_summary=region_status,
        outcome_breakdown=outcome_breakdown,
        age_sex_summary=age_sex,
        dqa_exceptions_df=dqa_df,
        date_dqa_summary=date_dqa_summary,
        national_disagg_summary=national_disagg_summary,
        retention_month_used=retention_month_used,
        sr_retention_months=sr_retention_months,
        retention_halted_reason=retention_halted_reason,
        total_linelisted=total_ll,
        total_rtbc=total_rtbc,
        total_retention=total_ret,
        dropped_duplicates_count=dropped_dups,
        advisories=all_advisories,
        reconciliation_rows=list(reconciliation_rows or []),
        source_files=list(source_files or []),
    )
