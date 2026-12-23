
"""Shared Streamlit rendering helpers for TCS National Review and Regional Review."""

from __future__ import annotations

import hashlib
import html
import tempfile
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

from core.tcs.exporter import (
    build_tcs_cleaned_excel_bytes,
    build_tcs_dqa_excel_bytes,
    build_tcs_summary_excel_bytes,
)
from core.tcs.models import TCSAnalysisResult, TCSBatchValidationReport, TCSWorkflowMode
from ui.theme import card_container, section_container


def _tcs_table_palette() -> dict[str, str]:
    """Return official KRCS theme-token colors matching RDQA tables (light & dark mode)."""
    from core.theme_tokens import (
        CHARCOAL_50,
        CHARCOAL_100,
        CHARCOAL_200,
        CHARCOAL_300,
        CHARCOAL_600,
        CHARCOAL_700,
        CHARCOAL_800,
        CHARCOAL_900,
        COLOR_TEXT_SUCCESS_DARK,
        GREEN_100,
        GREEN_800,
        GREEN_950,
        WHITE,
    )

    is_dark = str(st.session_state.get("theme_mode", "light")).lower() == "dark"
    if is_dark:
        return {
            "hdr_fg": CHARCOAL_50,
            "hdr_bg": CHARCOAL_800,
            "hdr_border": CHARCOAL_600,
            "tot_bg": GREEN_950,
            "tot_fg": COLOR_TEXT_SUCCESS_DARK,
            "row_bg": CHARCOAL_900,
            "row_alt": CHARCOAL_800,
            "row_fg": CHARCOAL_50,
            "border": CHARCOAL_700,
        }
    return {
        "hdr_fg": CHARCOAL_900,
        "hdr_bg": CHARCOAL_100,
        "hdr_border": CHARCOAL_300,
        "tot_bg": GREEN_100,
        "tot_fg": GREEN_800,
        "row_bg": WHITE,
        "row_alt": CHARCOAL_50,
        "row_fg": CHARCOAL_900,
        "border": CHARCOAL_200,
    }


def render_tcs_html_table(
    data: pd.DataFrame | list[dict[str, Any]],
    *,
    max_height: int = 440,
    table_key: str,
) -> None:
    """Render a theme-aware HTML table matching RDQA Sampling styling with A- / A+ zoom controls."""
    df = pd.DataFrame(data) if isinstance(data, list) else data
    if df is None or df.empty:
        return

    fs_key = f"_tcs_font_size_{table_key}"
    if fs_key not in st.session_state:
        st.session_state[fs_key] = 16

    _c_sp, c_lbl, c_dec, c_inc = st.columns([7, 1.6, 0.7, 0.7])
    with c_lbl:
        st.caption(f"Font: **{st.session_state[fs_key]}px**")
    with c_dec:
        if st.button(
            "A−",
            key=f"tcs_fs_dec_{table_key}",
            help="Decrease table font size",
            disabled=st.session_state[fs_key] <= 12,
            use_container_width=True,
        ):
            st.session_state[fs_key] = max(12, st.session_state[fs_key] - 2)
            st.rerun()
    with c_inc:
        if st.button(
            "A+",
            key=f"tcs_fs_inc_{table_key}",
            help="Increase table font size",
            disabled=st.session_state[fs_key] >= 24,
            use_container_width=True,
        ):
            st.session_state[fs_key] = min(24, st.session_state[fs_key] + 2)
            st.rerun()

    cell_fs = int(st.session_state[fs_key])
    hdr_fs = cell_fs + 1
    p = _tcs_table_palette()
    num_cols = {c for c in df.columns if pd.api.types.is_numeric_dtype(df[c])}

    th_cells = []
    for col in df.columns:
        align = "right" if col in num_cols else "left"
        th_cells.append(
            f'<th style="position:sticky;top:0;z-index:2;text-align:{align};'
            f'padding:10px 14px;background:{p["hdr_bg"]};color:{p["hdr_fg"]};'
            f'font-weight:700;font-size:{hdr_fs}px;border-bottom:2px solid {p["hdr_border"]};'
            f'white-space:nowrap;">{html.escape(str(col))}</th>'
        )
    thead = f"<thead><tr>{''.join(th_cells)}</tr></thead>"

    body_rows = []
    for r_idx, (_, row) in enumerate(df.iterrows()):
        first_cell = str(row.iloc[0]).strip().upper() if len(row) > 0 else ""
        is_tot = first_cell in {"TOTAL", "GRAND TOTAL", "ALL"}
        bg = p["tot_bg"] if is_tot else (p["row_alt"] if r_idx % 2 else p["row_bg"])
        fg = p["tot_fg"] if is_tot else p["row_fg"]
        fw = "700" if is_tot else "400"
        tds = []
        for col in df.columns:
            val = row[col]
            align = "right" if col in num_cols else "left"
            if pd.isna(val):
                txt = ""
            elif isinstance(val, (int, float)) and not isinstance(val, bool):
                txt = f"{int(val):,}" if float(val).is_integer() else f"{val:,.2f}"
            else:
                txt = str(val)
            tds.append(
                f'<td style="text-align:{align};padding:8px 14px;'
                f'background:{bg};color:{fg};font-weight:{fw};font-size:{cell_fs}px;'
                f'border-bottom:1px solid {p["border"]};white-space:nowrap;">'
                f'{html.escape(txt)}</td>'
            )
        body_rows.append(f"<tr>{''.join(tds)}</tr>")

    table_html = (
        f'<div style="max-height:{max_height}px;overflow:auto;border:1px solid {p["border"]};'
        f'border-radius:8px;margin-bottom:0.75rem;">'
        f'<table style="width:100%;border-collapse:collapse;font-size:{cell_fs}px;">'
        f'{thead}<tbody>{"".join(body_rows)}</tbody></table></div>'
    )
    st.markdown(table_html, unsafe_allow_html=True)


def persist_tcs_uploads(uploaded_files: list[Any]) -> tuple[list[tuple[str, Path, int, str]], str]:
    """Persist uploaded TCS files to a session temp folder and return ``(records, fingerprint)``."""
    root = Path(tempfile.gettempdir()) / "dataflow_tcs_uploads"
    root.mkdir(parents=True, exist_ok=True)
    saved: list[tuple[str, Path, int, str]] = []
    fp_parts: list[str] = []
    for uf in uploaded_files:
        raw = uf.getvalue()
        fhash = hashlib.sha256(raw).hexdigest()
        ext = Path(uf.name).suffix.lower() or ".xlsb"
        dest = root / f"{fhash[:16]}{ext}"
        if not dest.exists():
            dest.write_bytes(raw)
        saved.append((uf.name, dest, len(raw), fhash))
        fp_parts.append(f"{uf.name}:{fhash[:12]}")
    return saved, "|".join(sorted(fp_parts))


def render_tcs_column_resolution_notices(report: TCSBatchValidationReport) -> None:
    """Display prominent auto-resolution notices for recovered unnamed & dropped alien columns."""
    rec_notes: list[str] = []
    alien_notes: list[str] = []
    for fr in report.file_results:
        if fr.period_plan and fr.period_plan.recovered_unnamed_cols:
            cols_txt = ", ".join(
                f"Col {c} → **{h}**" for c, h in fr.period_plan.recovered_unnamed_cols
            )
            rec_notes.append(f"- `{fr.file_name}`: {cols_txt}")
        if fr.period_plan and fr.period_plan.dropped_alien_cols:
            dropped = fr.period_plan.dropped_alien_cols
            preview = ", ".join(d.display_label() for d in dropped[:6])
            extra = f" (+{len(dropped) - 6} more)" if len(dropped) > 6 else ""
            alien_notes.append(f"- `{fr.file_name}` ({len(dropped)} dropped): {preview}{extra}")

    if rec_notes:
        st.info(
            "**Unnamed Required Columns Automatically Recovered:**\n\n"
            "The system detected required TCS column(s) with blank headers, verified their position "
            "and observations, and restored their official headers:\n" + "\n".join(rec_notes),
            icon="🛠️",
        )
    if alien_notes:
        st.info(
            "**Non-Template (Alien) Columns Automatically Dropped:**\n\n"
            + "\n".join(alien_notes),
            icon="🧹",
        )


def render_tcs_national_disagg_table(df: pd.DataFrame, *, table_key: str) -> None:
    """Render the 3-row grouped National Reached (Return to Care + Self TO) HTML table."""
    if df is None or df.empty:
        return

    fs_key = f"_tcs_font_size_{table_key}"
    if fs_key not in st.session_state:
        st.session_state[fs_key] = 15

    _c_sp, c_lbl, c_dec, c_inc = st.columns([7, 1.6, 0.7, 0.7])
    with c_lbl:
        st.caption(f"Font: **{st.session_state[fs_key]}px**")
    with c_dec:
        if st.button(
            "A−",
            key=f"tcs_fs_dec_{table_key}",
            disabled=st.session_state[fs_key] <= 12,
            use_container_width=True,
        ):
            st.session_state[fs_key] = max(12, st.session_state[fs_key] - 2)
            st.rerun()
    with c_inc:
        if st.button(
            "A+",
            key=f"tcs_fs_inc_{table_key}",
            disabled=st.session_state[fs_key] >= 24,
            use_container_width=True,
        ):
            st.session_state[fs_key] = min(24, st.session_state[fs_key] + 2)
            st.rerun()

    cell_fs = int(st.session_state[fs_key])
    hdr_fs = cell_fs
    p = _tcs_table_palette()
    th_base = (
        f'background:{p["hdr_bg"]};color:{p["hdr_fg"]};font-weight:700;'
        f'font-size:{hdr_fs}px;border:1px solid {p["hdr_border"]};padding:7px 10px;'
        f'text-align:center;white-space:nowrap;'
    )
    thead = (
        "<thead>"
        "<tr>"
        f'<th rowspan="3" style="{th_base}">No</th>'
        f'<th rowspan="3" style="{th_base}">Region</th>'
        f'<th rowspan="3" style="{th_base}">SR</th>'
        f'<th rowspan="3" style="{th_base}">County</th>'
        f'<th rowspan="3" style="{th_base}">Cummulative Cohort</th>'
        f'<th colspan="11" style="{th_base}">Reached (Return to Care + Self TO)</th>'
        f'<th rowspan="3" style="{th_base}">Cummulative Total</th>'
        "</tr>"
        "<tr>"
        f'<th colspan="2" style="{th_base}">GP</th>'
        f'<th colspan="2" style="{th_base}">AYP</th>'
        f'<th style="{th_base}">FSW</th>'
        f'<th style="{th_base}">MSM</th>'
        f'<th colspan="2" style="{th_base}">PWID</th>'
        f'<th style="{th_base}">PMTCT</th>'
        f'<th colspan="2" style="{th_base}">VP</th>'
        "</tr>"
        "<tr>"
        + "".join(
            f'<th style="{th_base}">{s}</th>'
            for s in (
                "Male", "Female", "Male", "Female", "Female", "Male",
                "Male", "Female", "Female", "Male", "Female",
            )
        )
        + "</tr></thead>"
    )

    col_order = [
        "No", "Region", "SR", "County", "Cummulative Cohort",
        "GP — Male", "GP — Female", "AYP — Male", "AYP — Female",
        "FSW — Female", "MSM — Male", "PWID — Male", "PWID — Female",
        "PMTCT — Female", "VP — Male", "VP — Female",
        "Cummulative Total",
    ]
    body_rows = []
    for r_idx, (_, row) in enumerate(df.iterrows()):
        is_tot = str(row.get("Region", "")).strip().upper() == "TOTAL"
        bg = p["tot_bg"] if is_tot else (p["row_alt"] if r_idx % 2 else p["row_bg"])
        fg = p["tot_fg"] if is_tot else p["row_fg"]
        tds = []
        for c_pos, col in enumerate(col_order):
            val = row.get(col, "")
            is_num = c_pos >= 4
            align = "right" if is_num else ("center" if c_pos == 0 else "left")
            fw = "700" if (is_tot or c_pos in (4, 16)) else "400"
            if is_num:
                try:
                    n_val = int(val)
                    txt = "-" if n_val == 0 else f"{n_val:,}"
                except (TypeError, ValueError):
                    txt = str(val)
            else:
                txt = "" if pd.isna(val) else str(val)
            tds.append(
                f'<td style="text-align:{align};padding:7px 10px;'
                f'background:{bg};color:{fg};font-weight:{fw};font-size:{cell_fs}px;'
                f'border:1px solid {p["border"]};white-space:nowrap;">'
                f'{html.escape(txt)}</td>'
            )
        body_rows.append(f"<tr>{''.join(tds)}</tr>")

    st.markdown(
        f'<div style="max-height:480px;overflow:auto;border:1px solid {p["border"]};'
        f'border-radius:8px;margin-bottom:0.75rem;">'
        f'<table style="width:100%;border-collapse:collapse;font-size:{cell_fs}px;">'
        f'{thead}<tbody>{"".join(body_rows)}</tbody></table></div>',
        unsafe_allow_html=True,
    )


def render_tcs_analysis_results(result: TCSAnalysisResult, *, key_prefix: str) -> None:
    """Render KPI cards, exact TCS Summary_<period> preview, supplementary tabs, and exports."""
    with section_container(f"sec_{key_prefix}_results"):
        st.subheader(f"📊 {result.context.summary_title}")

        if result.retention_halted_reason:
            st.warning(result.retention_halted_reason, icon="⚠️")
        else:
            st.success(
                f"**Retention Care-Status Month Used:** `{result.retention_month_used}` "
                f"(dynamically resolved from `{result.context.period_label}`).",
                icon="📅",
            )

        ret_rate = (
            (result.total_retention / result.total_rtbc * 100.0) if result.total_rtbc > 0 else 0.0
        )
        k1, k2, k3, k4 = st.columns(4)
        k1.metric("Line-Listed Clients", f"{result.total_linelisted:,}")
        k2.metric("Returned Back to Care (RTBC)", f"{result.total_rtbc:,}")
        k3.metric("Retained in Care", f"{result.total_retention:,}")
        k4.metric("Retention Rate (of RTBC)", f"{ret_rate:.1f}%")

        st.markdown(f"#### {result.context.summary_title}")
        render_tcs_html_table(result.summary_table, table_key=f"{key_prefix}_summary")

        if (
            result.context.mode == TCSWorkflowMode.NATIONAL
            and not result.national_disagg_summary.empty
        ):
            st.markdown("#### Reached (Return to Care + Self TO) by Typology & Sex")
            render_tcs_national_disagg_table(
                result.national_disagg_summary,
                table_key=f"{key_prefix}_nat_disagg",
            )

        # Supplementary notebook breakdowns
        t1, t2, t3, t4, t5 = st.tabs(
            [
                "Status by Typology",
                "Status by Region",
                "Final Outcome Breakdown",
                "By Age Group",
                f"DQA Exceptions ({len(result.dqa_exceptions_df):,})",
            ]
        )
        with t1:
            render_tcs_html_table(result.typology_status_summary, table_key=f"{key_prefix}_typ")
        with t2:
            render_tcs_html_table(result.region_status_summary, table_key=f"{key_prefix}_reg")
        with t3:
            render_tcs_html_table(result.outcome_breakdown, table_key=f"{key_prefix}_out")
        with t4:
            render_tcs_html_table(result.age_sex_summary, table_key=f"{key_prefix}_agesex")
        with t5:
            if not result.date_dqa_summary.empty:
                st.markdown("##### Date Logic Discrepancy Checks (ConsolidatedTCS Rules)")
                render_tcs_html_table(result.date_dqa_summary, table_key=f"{key_prefix}_date_dqa_sum")

            if result.dqa_exceptions_df.empty:
                st.success("No TCS data quality exceptions detected.", icon="✅")
            else:
                st.markdown("##### Flagged Client-Level DQA Exceptions")
                import re as _re

                def _msg_category(msg: str) -> str:
                    s = str(msg or "").strip()
                    # Strip client-specific dates/day counts like "(28/10/2026)" and "(+83 days)"
                    s = _re.sub(r"\s*\(\d{2}/\d{2}/\d{4}\)", "", s)
                    s = _re.sub(r"\s*\(\+[\d,]+\s+days?\)", "", s)
                    s = _re.sub(r"\s+in\s+[A-Za-z]+\s+\d{4}", "", s)
                    s = _re.sub(r"\s+'[^']*'", "", s)
                    s = _re.sub(r"\s+", " ", s).strip().rstrip(".")
                    return s or "Other"

                msg_cats = result.dqa_exceptions_df["Message"].map(_msg_category)
                cat_counts = msg_cats.value_counts()
                if len(cat_counts) > 1:
                    cat_options = ["All Messages"] + [
                        f"{cat} ({int(cnt):,})" for cat, cnt in cat_counts.items()
                    ]
                    cat_lookup = {
                        f"{cat} ({int(cnt):,})": cat for cat, cnt in cat_counts.items()
                    }
                    sel_msg = st.selectbox(
                        "Filter exceptions by Message",
                        options=cat_options,
                        index=0,
                        key=f"{key_prefix}_dqa_msg_filter",
                    )
                    view_dqa = (
                        result.dqa_exceptions_df
                        if sel_msg == "All Messages"
                        else result.dqa_exceptions_df[msg_cats == cat_lookup[sel_msg]]
                    )
                else:
                    view_dqa = result.dqa_exceptions_df
                render_tcs_html_table(view_dqa, table_key=f"{key_prefix}_dqa")

        for adv in result.advisories:
            st.caption(f"ℹ️ {adv}")

    # Export section (cached per run_id so UI reruns / A+ / A- never regenerate Excel bytes)
    exp_cache_key = f"_tcs_export_cache_{result.run_id}"
    if exp_cache_key not in st.session_state:
        st.session_state[exp_cache_key] = {
            "summary": build_tcs_summary_excel_bytes(result),
            "cleaned": build_tcs_cleaned_excel_bytes(result),
            "dqa": build_tcs_dqa_excel_bytes(result),
        }
    exp_bytes = st.session_state[exp_cache_key]

    with section_container(f"sec_{key_prefix}_exports"):
        st.subheader("📥 Export TCS Reports")
        dqa_filename = f"TCS DQA Exceptions_{result.context.period_label}.xlsx"
        c_sum, c_clean, c_dqa = st.columns(3)
        with c_sum:
            with card_container(f"card_{key_prefix}_exp_summary"):
                st.markdown(f"#### {result.context.summary_title}")
                st.caption(
                    "Exact `summary_table` format (`region`, `county`, `srname`, `typology`, "
                    "`linelisted`, `RTBC`, `Retention`) plus breakdown sheets."
                )
                st.download_button(
                    f"Download {result.context.summary_filename}",
                    data=exp_bytes["summary"],
                    file_name=result.context.summary_filename,
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    type="primary",
                    use_container_width=True,
                    key=f"{key_prefix}_dl_summary",
                )
        with c_clean:
            with card_container(f"card_{key_prefix}_exp_cleaned"):
                st.markdown("#### Cleaned TCS Dataset")
                st.caption(
                    "Official TCS template format (`DD/MM/YYYY` dates, duplicate CCC+DOB dropped, "
                    "Candara 10pt) plus DQA Exceptions sheet."
                )
                st.download_button(
                    f"Download {result.context.consolidated_filename}",
                    data=exp_bytes["cleaned"],
                    file_name=result.context.consolidated_filename,
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    use_container_width=True,
                    key=f"{key_prefix}_dl_cleaned",
                )
        with c_dqa:
            with card_container(f"card_{key_prefix}_exp_dqa"):
                st.markdown("#### DQA Exceptions Report")
                st.caption(
                    f"Standalone single-sheet Excel workbook (`DQA Exceptions`) with all "
                    f"{len(result.dqa_exceptions_df):,} flagged client-level exceptions "
                    "(Region, SR Name, CCC Number, Message)."
                )
                st.download_button(
                    f"Download {dqa_filename}",
                    data=exp_bytes["dqa"],
                    file_name=dqa_filename,
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    use_container_width=True,
                    key=f"{key_prefix}_dl_dqa",
                )
