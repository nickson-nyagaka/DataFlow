"""Reporting package builder assembling multi-tab workbooks and ZIP packages."""

from __future__ import annotations

import hashlib
import json
import zipfile
import zlib
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import openpyxl
import pandas as pd
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

from analytics.demographics import compute_kpi_demographic_summary
from core.deduplication import deduplicate_register_by_uic
from core.version import get_app_version_label
from reporting.cleaned_data_exporter import (
    export_dataframe_sheet,
    generate_sheet_xml_rows,
    inject_sheets_xml_bytes,
    write_sheet_xml_rows_to_file,
)
from reporting.dqa_exporter import export_dqa_exceptions_sheet, generate_dqa_xml_rows
from reporting.excel_exporter import export_age_sex_disaggregation_sheet, export_summary_sheet
from reporting.summary_builder import build_export_summary
from reporting.template_exporter import (
    DEFAULT_KP_TEMPLATE,
    copy_template_sheet_headers,
    export_kp_cleaned_workbook,
    normalize_export_dates,
    project_kp_dataframe_to_template,
)
from reporting.template_manager import ExcelTemplateConfig, get_template_manager


def export_run_metadata_sheet(
    workbook: openpyxl.Workbook,
    sheet_name: str,
    population: str,
    period_mode: str,
    input_file_hash: str = "N/A",
    config_hash: str = "N/A",
    mask_identifiers: bool = False,
    provisional_indicators: list[str] | None = None,
    compat_state: dict[str, Any] | None = None,
    config: ExcelTemplateConfig | None = None,
) -> openpyxl.worksheet.worksheet.Worksheet:
    """Renders the Run Metadata sheet with audit trails and confidentiality notice (D-031)."""
    if config is None:
        config = get_template_manager()

    if sheet_name in workbook.sheetnames:
        ws = workbook[sheet_name]
    else:
        ws = workbook.create_sheet(title=sheet_name)

    header_font = Font(name=config.fonts.header, size=config.fonts.size, bold=True)
    body_font = Font(name=config.fonts.body, size=config.fonts.size, bold=False)
    bold_body_font = Font(name=config.fonts.body, size=config.fonts.size, bold=True)
    thin_side = Side(style="thin", color="000000")
    thin_border = Border(left=thin_side, right=thin_side, top=thin_side, bottom=thin_side)
    header_fill = PatternFill(start_color="D9D9D9", end_color="D9D9D9", fill_type="solid")
    notice_fill = PatternFill(start_color="FFF2CC", end_color="FFF2CC", fill_type="solid")

    ws.freeze_panes = "A2"
    ws.sheet_view.showGridLines = True
    ws.column_dimensions["A"].width = 32
    ws.column_dimensions["B"].width = 70

    # Headers
    ws.cell(row=1, column=1, value="Audit Parameter").font = header_font
    ws.cell(row=1, column=1).fill = header_fill
    ws.cell(row=1, column=1).border = thin_border

    ws.cell(row=1, column=2, value="System Value").font = header_font
    ws.cell(row=1, column=2).fill = header_fill
    ws.cell(row=1, column=2).border = thin_border
    ws.row_dimensions[1].height = 24

    timestamp = datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S UTC")
    prov_str = (
        ", ".join(provisional_indicators)
        if provisional_indicators
        else "None (All indicators verified)"
    )
    compat_str = (
        ", ".join(f"{k}={v}" for k, v in compat_state.items())
        if compat_state
        else "Standard Production (Legacy switches OFF)"
    )

    metadata_items = [
        ("Application Version", get_app_version_label()),
        ("Execution Timestamp", timestamp),
        ("Target Population", population.upper()),
        ("Reporting Period", period_mode.upper()),
        ("Source Input File SHA-256", input_file_hash),
        ("Effective Configuration SHA-256", config_hash),
        (
            "Identifier Masking Applied",
            "True"
            if mask_identifiers
            else "False (Full identifiers included for clinical follow-up)",
        ),
        ("Provisional Indicators", prov_str),
        ("Compatibility Engine State", compat_str),
    ]

    r_idx = 2
    for param, val in metadata_items:
        ws.row_dimensions[r_idx].height = 20
        c1 = ws.cell(row=r_idx, column=1, value=param)
        c1.font = bold_body_font
        c1.border = thin_border

        c2 = ws.cell(row=r_idx, column=2, value=str(val))
        c2.font = body_font
        c2.border = thin_border
        r_idx += 1

    # Prominent Confidentiality Notice per D-031
    ws.row_dimensions[r_idx].height = 10
    r_idx += 1

    ws.merge_cells(start_row=r_idx, start_column=1, end_row=r_idx + 1, end_column=2)
    notice_text = (
        "CONFIDENTIAL MEDICAL INFORMATION: This report contains sensitive HIV Key Population cohort data. "
        "UICs and CCC numbers are preserved strictly for authorized Sub-Recipient clinical follow-up and linkage to care. "
        "Unauthorized redistribution is strictly prohibited under national data protection regulations."
    )
    notice_cell = ws.cell(row=r_idx, column=1, value=notice_text)
    notice_cell.font = Font(name=config.fonts.body, size=10, bold=True, color="C00000")
    notice_cell.fill = notice_fill
    notice_cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)

    for r in range(r_idx, r_idx + 2):
        for c in range(1, 3):
            ws.cell(row=r, column=c).border = thin_border
            ws.cell(row=r, column=c).fill = notice_fill

    return ws


def export_cleaning_log_sheet(
    workbook: openpyxl.Workbook,
    sheet_name: str,
    cleaning_audit_df: pd.DataFrame | None = None,
    config: ExcelTemplateConfig | None = None,
) -> openpyxl.worksheet.worksheet.Worksheet:
    """Renders the Cleaning Log audit sheet."""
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

    ws.freeze_panes = "A2"
    ws.sheet_view.showGridLines = True
    ws.row_dimensions[1].height = 24

    cols = ["Rule ID", "Description", "Columns Affected", "Records Affected", "Status"]
    col_widths = {1: 16, 2: 40, 3: 28, 4: 18, 5: 14}

    for c_idx, col in enumerate(cols, start=1):
        c = ws.cell(row=1, column=c_idx, value=col)
        c.font = header_font
        c.fill = header_fill
        c.border = thin_border
        c.alignment = Alignment(horizontal="center", vertical="center")
        ws.column_dimensions[openpyxl.utils.get_column_letter(c_idx)].width = col_widths.get(
            c_idx, 20
        )

    if cleaning_audit_df is None or cleaning_audit_df.empty:
        ws.cell(row=2, column=1, value="CLN-000").font = body_font
        ws.cell(
            row=2,
            column=2,
            value="Standard ingestion cleaning (whitespace trim, case normalisation)",
        ).font = body_font
        ws.cell(row=2, column=3, value="All demographic columns").font = body_font
        ws.cell(row=2, column=4, value="All rows").font = body_font
        ws.cell(row=2, column=5, value="APPLIED").font = body_font
        for c in range(1, 6):
            ws.cell(row=2, column=c).border = thin_border
        return ws

    for r_idx, (_, row) in enumerate(cleaning_audit_df.iterrows(), start=2):
        ws.row_dimensions[r_idx].height = 18
        for c_idx, col in enumerate(cols, start=1):
            val = row.get(col.lower().replace(" ", "_"), row.get(col, ""))
            c = ws.cell(row=r_idx, column=c_idx, value=str(val))
            c.font = body_font
            c.border = thin_border
            c.alignment = Alignment(
                horizontal="center" if c_idx in [1, 4, 5] else "left", vertical="center"
            )

    return ws


def _frame_cache_signature(df: pd.DataFrame | None) -> str:
    """Computes a fast deterministic fingerprint for static workbook cache validation."""
    if df is None or df.empty:
        return "empty"
    cols = ",".join(str(c) for c in df.columns)
    sev_col = next((c for c in ("severity", "Severity") if c in df.columns), None)
    sev_sig = (
        json.dumps(df[sev_col].astype(str).value_counts().to_dict(), sort_keys=True)
        if sev_col is not None
        else ""
    )
    sample_head = df.head(3).astype(str).to_json(orient="values")
    sample_tail = df.tail(3).astype(str).to_json(orient="values")
    raw = f"{df.shape}|{cols}|{sev_sig}|{sample_head}|{sample_tail}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def _load_xml_cache(
    static_cache_dir: Path | None,
    cache_prefix: str,
    meta_match: dict[str, Any],
) -> tuple[bytes, int, str] | None:
    """Loads cached OpenXML row bytes from .static_cache when metadata matches."""
    if static_cache_dir is None:
        return None
    xml_file = static_cache_dir / f"{cache_prefix}_rows.xml.zlib"
    meta_file = static_cache_dir / f"{cache_prefix}_meta.json"
    if not (xml_file.is_file() and meta_file.is_file()):
        return None
    try:
        meta = json.loads(meta_file.read_text(encoding="utf-8"))
        if all(meta.get(k) == v for k, v in meta_match.items()):
            total = meta.get("total_rows", meta.get("total_reg_rows"))
            last_col = meta.get("last_col", meta.get("last_reg_col"))
            if total is not None and last_col:
                return zlib.decompress(xml_file.read_bytes()), int(total), str(last_col)
    except Exception:
        return None
    return None


def _save_xml_cache(
    static_cache_dir: Path | None,
    cache_prefix: str,
    meta_match: dict[str, Any],
    xml_bytes: bytes,
    total_rows: int,
    last_col: str,
) -> None:
    """Persists compressed OpenXML row bytes and metadata to .static_cache."""
    if static_cache_dir is None:
        return
    xml_file = static_cache_dir / f"{cache_prefix}_rows.xml.zlib"
    meta_file = static_cache_dir / f"{cache_prefix}_meta.json"
    try:
        static_cache_dir.mkdir(parents=True, exist_ok=True)
        xml_file.write_bytes(zlib.compress(xml_bytes, level=1))
        meta_file.write_text(
            json.dumps({**meta_match, "total_rows": total_rows, "last_col": last_col}),
            encoding="utf-8",
        )
    except OSError:
        pass


def build_reporting_package(
    cleaned_register: pd.DataFrame,
    cleaned_kplhiv: pd.DataFrame,
    population: str,
    period_mode: str = "SEM",
    dqa_exceptions_df: pd.DataFrame | None = None,
    cleaning_audit_df: pd.DataFrame | None = None,
    output_dir: Path | str = "runtime/exports",
    mask_identifiers: bool = False,
    input_file_hash: str = "N/A",
    config_hash: str = "N/A",
    compat_state: dict[str, Any] | None = None,
    provisional_indicators: list[str] | None = None,
    extra_sheets: dict[str, pd.DataFrame] | None = None,
    precomputed_summary: pd.DataFrame | None = None,
    precomputed_kpi: pd.DataFrame | None = None,
    reuse_static_workbooks: bool = False,
    progress_callback: Any = None,
    file_label: str | None = None,
) -> dict[str, Path]:
    """
    Builds both the master multi-tab Excel workbook and the modular ZIP package (D-033).

    Returns a dict with paths to:
    - 'master_workbook': Path to master all-in-one .xlsx
    - 'zip_package': Path to .zip package containing modular workbooks
    """
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    pop_str = population.upper()
    file_tag = file_label.strip().upper() if file_label and file_label.strip() else pop_str
    period_str = period_mode.upper()
    manager = get_template_manager()
    layout = manager.get_layout_for(population, period_mode)
    sheet_name = manager.get_sheet_name_for(population, period_mode)

    # 1. Build summary and KPI DataFrames (reusing precomputed results when available)
    if precomputed_summary is not None:
        summary_df = precomputed_summary
    else:
        summary_df = build_export_summary(
            cleaned_register=cleaned_register,
            cleaned_kplhiv=cleaned_kplhiv,
            population=population,
            period_mode=period_mode,
            layout_spec=layout,
        )

    resolved_kpi = (
        precomputed_kpi
        if precomputed_kpi is not None
        else (
            compute_kpi_demographic_summary(
                cleaned_register, population=pop_str, period_mode=period_str
            )
            if period_str in ["SEM", "Q1", "Q2"]
            else None
        )
    )

    if progress_callback:
        progress_callback(45.0, "Streaming cleaned cohort & DQA OpenXML rows for workbooks...")

    static_key = ""
    if input_file_hash and input_file_hash != "N/A":
        static_key = hashlib.sha256(
            f"{input_file_hash}:{config_hash}:{file_tag}:{mask_identifiers}:dedup_v2".encode()
        ).hexdigest()[:16]

    static_cache_dir = out_dir / ".static_cache" / static_key if static_key else None
    base_meta = {
        "input_file_hash": input_file_hash,
        "config_hash": config_hash,
        "population": pop_str,
        "file_tag": file_tag,
        "mask_identifiers": mask_identifiers,
    }

    register_xml_bytes: bytes | None = None
    register_xml_path: Path | None = None
    total_reg_rows: int | None = None
    last_reg_col: str | None = None
    is_large = len(cleaned_register) > 500
    export_register = cleaned_register

    # Stream very large registers (>10k rows) directly to a temp XML file on disk so
    # Stage 5 never allocates a 1+ GB in-memory XML string (prevents OOM on 1 GB cloud).
    stream_register_to_disk = len(cleaned_register) > 10_000

    if is_large and not stream_register_to_disk:
        cached_reg = _load_xml_cache(static_cache_dir, "register", base_meta)
        if cached_reg is not None:
            register_xml_bytes, total_reg_rows, last_reg_col = cached_reg
            is_large = total_reg_rows > 501

    if register_xml_bytes is None and register_xml_path is None:
        export_register = normalize_export_dates(deduplicate_register_by_uic(cleaned_register))
        is_large = len(export_register) > 500
        if is_large:
            if len(export_register) > 10_000:
                register_xml_path = out_dir / f".stream_reg_{file_tag}.xml"
                total_reg_rows, last_reg_col = write_sheet_xml_rows_to_file(
                    export_register, register_xml_path, mask_identifiers=mask_identifiers
                )
            else:
                register_xml_bytes, total_reg_rows, last_reg_col = generate_sheet_xml_rows(
                    export_register, mask_identifiers=mask_identifiers
                )
                _save_xml_cache(
                    static_cache_dir,
                    "register",
                    base_meta,
                    register_xml_bytes,
                    total_reg_rows,
                    last_reg_col,
                )

    export_kplhiv = (
        normalize_export_dates(deduplicate_register_by_uic(cleaned_kplhiv))
        if cleaned_kplhiv is not None
        else cleaned_kplhiv
    )
    kp_xml_bytes: bytes | None = None
    total_kp_rows: int | None = None
    last_kp_col: str | None = None
    is_kp_large = export_kplhiv is not None and len(export_kplhiv) > 500
    if is_kp_large:
        kp_meta = {**base_meta, "kp_sig": _frame_cache_signature(export_kplhiv)}
        cached_kp = _load_xml_cache(static_cache_dir, "kplhiv", kp_meta)
        if cached_kp is not None:
            kp_xml_bytes, total_kp_rows, last_kp_col = cached_kp
        else:
            kp_xml_bytes, total_kp_rows, last_kp_col = generate_sheet_xml_rows(
                export_kplhiv, mask_identifiers=mask_identifiers
            )
            _save_xml_cache(
                static_cache_dir,
                "kplhiv",
                kp_meta,
                kp_xml_bytes,
                total_kp_rows,
                last_kp_col,
            )

    dqa_xml_bytes: bytes | None = None
    total_dqa_rows: int | None = None
    last_dqa_col: str | None = None
    is_dqa_large = dqa_exceptions_df is not None and len(dqa_exceptions_df) > 200
    if is_dqa_large and dqa_exceptions_df is not None:
        dqa_meta = {**base_meta, "dqa_sig": _frame_cache_signature(dqa_exceptions_df)}
        cached_dqa = _load_xml_cache(static_cache_dir, "dqa", dqa_meta)
        if cached_dqa is not None:
            dqa_xml_bytes, total_dqa_rows, last_dqa_col = cached_dqa
        else:
            dqa_xml_bytes, total_dqa_rows, last_dqa_col = generate_dqa_xml_rows(
                dqa_exceptions_df
            )
            _save_xml_cache(
                static_cache_dir,
                "dqa",
                dqa_meta,
                dqa_xml_bytes,
                total_dqa_rows,
                last_dqa_col,
            )

    # 2. Build Master Multi-Tab Workbook
    master_wb = openpyxl.Workbook()
    default_sheet = master_wb.active
    if default_sheet is not None:
        master_wb.remove(default_sheet)

    # Tab 1: Summary
    export_summary_sheet(master_wb, sheet_name, summary_df, layout, config=manager)

    # Tab 2: Cleaned Register (official KP_TEMPLATE.xlsx layout when schema matches)
    master_reg_tpl_xml: Path | None = None
    master_kp_tpl_xml: Path | None = None
    master_reg_tpl_spec: dict[str, Any] | None = None
    master_kp_tpl_spec: dict[str, Any] | None = None

    use_kp_tpl_master = False
    if DEFAULT_KP_TEMPLATE.is_file() and export_register is not None and len(export_register.columns) >= 10:
        tpl_reg_hdrs = copy_template_sheet_headers(
            master_wb, "Cleaned Register", DEFAULT_KP_TEMPLATE, "Register", 3
        )
        if tpl_reg_hdrs is not None:
            proj_reg, reg_matched = project_kp_dataframe_to_template(
                export_register,
                tpl_reg_hdrs,
                is_kp_register=True,
                mask_identifiers=mask_identifiers,
                deduplicate_uic=True,
            )
            if reg_matched >= 10:
                use_kp_tpl_master = True
                from reporting.template_exporter import _autofit_template_sheet

                _autofit_template_sheet(master_wb["Cleaned Register"], 3, proj_reg)
                master_reg_tpl_xml = out_dir / f".master_reg_tpl_{file_tag}.xml"
                m_reg_rows, m_reg_col = write_sheet_xml_rows_to_file(
                    proj_reg,
                    master_reg_tpl_xml,
                    mask_identifiers=False,
                    start_row=4,
                    cell_style_token="@@BODY_S@@",
                )
                master_reg_tpl_spec = {
                    "xml_rows_path": master_reg_tpl_xml,
                    "total_rows": m_reg_rows,
                    "last_col_letter": m_reg_col,
                    "resolve_styles": False,
                    "prototype_style_row": 4,
                }
            else:
                del master_wb["Cleaned Register"]

    if not use_kp_tpl_master:
        export_dataframe_sheet(
            master_wb,
            "Cleaned Register",
            export_register,
            mask_identifiers=mask_identifiers,
            config=manager,
            header_only=is_large,
        )

    # Tab 3: Cleaned KPLHIV (official KP_TEMPLATE.xlsx layout when schema matches)
    use_kp_kplhiv_tpl = False
    if use_kp_tpl_master and DEFAULT_KP_TEMPLATE.is_file():
        tpl_kp_hdrs = copy_template_sheet_headers(
            master_wb, "Cleaned KPLHIV", DEFAULT_KP_TEMPLATE, "KPLHIV", 3
        )
        if tpl_kp_hdrs is not None:
            use_kp_kplhiv_tpl = True
            if export_kplhiv is not None and not export_kplhiv.empty:
                proj_kp, _ = project_kp_dataframe_to_template(
                    export_kplhiv,
                    tpl_kp_hdrs,
                    is_kp_register=False,
                    mask_identifiers=mask_identifiers,
                    deduplicate_uic=True,
                )
                from reporting.template_exporter import _autofit_template_sheet

                _autofit_template_sheet(master_wb["Cleaned KPLHIV"], 3, proj_kp)
                master_kp_tpl_xml = out_dir / f".master_kp_tpl_{file_tag}.xml"
                m_kp_rows, m_kp_col = write_sheet_xml_rows_to_file(
                    proj_kp,
                    master_kp_tpl_xml,
                    mask_identifiers=False,
                    start_row=4,
                    cell_style_token="@@BODY_S@@",
                )
                master_kp_tpl_spec = {
                    "xml_rows_path": master_kp_tpl_xml,
                    "total_rows": m_kp_rows,
                    "last_col_letter": m_kp_col,
                    "resolve_styles": False,
                    "prototype_style_row": 4,
                }
            else:
                # Empty KPLHIV sheet: remove prototype row so only Rows 1-3 headers remain
                master_wb["Cleaned KPLHIV"].delete_rows(4, 1)

    if not use_kp_kplhiv_tpl:
        export_dataframe_sheet(
            master_wb,
            "Cleaned KPLHIV",
            export_kplhiv,
            mask_identifiers=mask_identifiers,
            config=manager,
            header_only=is_kp_large,
        )

    # Tab 4: DQA Exceptions
    export_dqa_exceptions_sheet(
        master_wb,
        "DQA Exceptions",
        exceptions_df=dqa_exceptions_df,
        config=manager,
        header_only=is_dqa_large,
    )

    # Tab 5: KPI Age x Sex Disaggregation (notebook Cell 84)
    kpi_tab_name = "KPI" if pop_str == "TG" else "KPI_Disaggregation"
    export_age_sex_disaggregation_sheet(
        master_wb,
        kpi_tab_name,
        cleaned_register,
        population=pop_str,
        period_mode=period_str,
        config=manager,
        precomputed_kpi=resolved_kpi,
    )

    if extra_sheets:
        for extra_name, extra_df in extra_sheets.items():
            if isinstance(extra_df, pd.DataFrame) and not extra_df.empty:
                export_dataframe_sheet(
                    master_wb,
                    extra_name[:31],
                    extra_df,
                    mask_identifiers=False,
                    config=manager,
                )

    master_path = out_dir / f"DATAFLOW_Master_{file_tag}_{period_mode.upper()}.xlsx"
    master_wb.save(master_path)
    master_wb.close()
    del master_wb

    # 3. Build Modular Workbooks for ZIP Package
    summary_only_path = out_dir / f"01_Summary_{file_tag}_{period_str}.xlsx"
    summary_wb = openpyxl.Workbook()
    if summary_wb.active is not None:
        summary_wb.remove(summary_wb.active)
    export_summary_sheet(summary_wb, sheet_name, summary_df, layout, config=manager)
    summary_wb.save(summary_only_path)
    summary_wb.close()
    del summary_wb

    def _static_artifact_valid(artifact_path: Path) -> bool:
        if not (reuse_static_workbooks and artifact_path.is_file()):
            return False
        if not static_key:
            return True
        meta_path = artifact_path.with_suffix(artifact_path.suffix + ".meta.json")
        if not meta_path.is_file():
            return False
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            return meta.get("static_key") == static_key
        except Exception:
            return False

    def _write_static_meta(artifact_path: Path) -> None:
        if not static_key:
            return
        try:
            meta_path = artifact_path.with_suffix(artifact_path.suffix + ".meta.json")
            meta_path.write_text(json.dumps({"static_key": static_key}), encoding="utf-8")
        except OSError:
            pass

    master_injections: dict[str, dict[str, Any]] = {}
    if master_reg_tpl_spec is not None:
        master_injections["Cleaned Register"] = master_reg_tpl_spec
    elif is_large and (register_xml_bytes is not None or register_xml_path is not None):
        reg_spec: dict[str, Any] = {
            "total_rows": total_reg_rows,
            "last_col_letter": last_reg_col,
            "resolve_styles": False,
        }
        if register_xml_path is not None:
            reg_spec["xml_rows_path"] = register_xml_path
        else:
            reg_spec["xml_rows_bytes"] = register_xml_bytes
        master_injections["Cleaned Register"] = reg_spec
    if master_kp_tpl_spec is not None:
        master_injections["Cleaned KPLHIV"] = master_kp_tpl_spec
    elif is_kp_large and kp_xml_bytes is not None:
        master_injections["Cleaned KPLHIV"] = {
            "xml_rows_bytes": kp_xml_bytes,
            "total_rows": total_kp_rows,
            "last_col_letter": last_kp_col,
            "resolve_styles": False,
        }
    if is_dqa_large and dqa_xml_bytes is not None:
        master_injections["DQA Exceptions"] = {
            "xml_rows_bytes": dqa_xml_bytes,
            "total_rows": total_dqa_rows,
            "last_col_letter": last_dqa_col,
            "resolve_styles": True,
        }

    cleaned_data_path = out_dir / f"02_Cleaned_Data_{file_tag}.xlsx"
    reuse_cleaned = _static_artifact_valid(cleaned_data_path)
    cleaned_injections: dict[str, dict[str, Any]] = {}
    if not reuse_cleaned:
        wrote_kp_tpl = export_kp_cleaned_workbook(
            cleaned_data_path,
            export_register,
            export_kplhiv,
            mask_identifiers=mask_identifiers,
            deduplicate_uic=True,
        )
        if wrote_kp_tpl:
            _write_static_meta(cleaned_data_path)
        elif (is_large and (register_xml_bytes is not None or register_xml_path is not None)) or (
            is_kp_large and kp_xml_bytes is not None
        ):
            cleaned_wb = openpyxl.Workbook()
            if cleaned_wb.active is not None:
                cleaned_wb.remove(cleaned_wb.active)
            export_dataframe_sheet(
                cleaned_wb,
                "Cleaned Register",
                export_register,
                mask_identifiers=mask_identifiers,
                config=manager,
                header_only=is_large,
            )
            export_dataframe_sheet(
                cleaned_wb,
                "Cleaned KPLHIV",
                export_kplhiv,
                mask_identifiers=mask_identifiers,
                config=manager,
                header_only=is_kp_large,
            )
            cleaned_wb.save(cleaned_data_path)
            cleaned_wb.close()
            del cleaned_wb
            if is_large and (register_xml_bytes is not None or register_xml_path is not None):
                cleaned_injections["Cleaned Register"] = master_injections["Cleaned Register"]
            if is_kp_large and kp_xml_bytes is not None:
                cleaned_injections["Cleaned KPLHIV"] = master_injections["Cleaned KPLHIV"]
        else:
            cleaned_wb = openpyxl.Workbook(write_only=True)
            export_dataframe_sheet(
                cleaned_wb,
                "Cleaned Register",
                export_register,
                mask_identifiers=mask_identifiers,
                config=manager,
            )
            export_dataframe_sheet(
                cleaned_wb,
                "Cleaned KPLHIV",
                export_kplhiv,
                mask_identifiers=mask_identifiers,
                config=manager,
            )
            cleaned_wb.save(cleaned_data_path)
            cleaned_wb.close()
            del cleaned_wb
            _write_static_meta(cleaned_data_path)

    dqa_path = out_dir / f"03_DQA_Exceptions_{file_tag}.xlsx"
    reuse_dqa = _static_artifact_valid(dqa_path)
    dqa_injections: dict[str, dict[str, Any]] = {}
    if not reuse_dqa:
        dqa_wb = openpyxl.Workbook()
        if dqa_wb.active is not None:
            dqa_wb.remove(dqa_wb.active)
        export_dqa_exceptions_sheet(
            dqa_wb,
            "DQA Exceptions",
            exceptions_df=dqa_exceptions_df,
            config=manager,
            header_only=is_dqa_large,
        )
        dqa_wb.save(dqa_path)
        dqa_wb.close()
        del dqa_wb
        if is_dqa_large and dqa_xml_bytes is not None:
            dqa_injections["DQA Exceptions"] = master_injections["DQA Exceptions"]
        else:
            _write_static_meta(dqa_path)

    pending_jobs: list[tuple[Path, dict[str, dict[str, Any]]]] = []
    if master_injections:
        pending_jobs.append((master_path, master_injections))
    if cleaned_injections:
        pending_jobs.append((cleaned_data_path, cleaned_injections))
    if dqa_injections:
        pending_jobs.append((dqa_path, dqa_injections))

    if pending_jobs:
        try:
            if len(pending_jobs) == 1:
                target_p, inj_spec = pending_jobs[0]
                inject_sheets_xml_bytes(target_p, inj_spec)
            else:
                from concurrent.futures import ThreadPoolExecutor

                with ThreadPoolExecutor(max_workers=len(pending_jobs)) as pool:
                    futures = [
                        pool.submit(inject_sheets_xml_bytes, target_p, inj_spec)
                        for target_p, inj_spec in pending_jobs
                    ]
                    for fut in futures:
                        fut.result()
        finally:
            for _tmp_xml in (register_xml_path, master_reg_tpl_xml, master_kp_tpl_xml):
                if _tmp_xml is not None:
                    try:
                        _tmp_xml.unlink(missing_ok=True)
                    except OSError:
                        pass

        if cleaned_injections:
            _write_static_meta(cleaned_data_path)
        if dqa_injections:
            _write_static_meta(dqa_path)

    del register_xml_bytes, kp_xml_bytes, dqa_xml_bytes

    # Standalone Age x Sex Disaggregation workbook per D-039
    disagg_path: Path | None = None
    if period_str in ["SEM", "Q1", "Q2"]:
        disagg_path = out_dir / f"04_Age_Sex_Disaggregation_{file_tag}_{period_str}.xlsx"
        disagg_wb = openpyxl.Workbook()
        if disagg_wb.active is not None:
            disagg_wb.remove(disagg_wb.active)
        disagg_sheet_name = "KPI" if pop_str == "TG" else "Age_Sex_Disaggregation"
        export_age_sex_disaggregation_sheet(
            disagg_wb,
            disagg_sheet_name,
            cleaned_register,
            population=pop_str,
            period_mode=period_str,
            config=manager,
            precomputed_kpi=resolved_kpi,
        )
        disagg_wb.save(disagg_path)
        disagg_wb.close()
        del disagg_wb

    # 4. Assemble ZIP Package
    if progress_callback:
        progress_callback(85.0, "Compressing modular reporting files into ZIP archive...")
    zip_path = out_dir / f"DATAFLOW_Package_{file_tag}_{period_str}.zip"
    zip_compression = zipfile.ZIP_STORED if is_large else zipfile.ZIP_DEFLATED
    extra_wb_path: Path | None = None
    if extra_sheets and pop_str == "CONSOLIDATED":
        extra_wb_path = out_dir / f"05_Consolidation_Audit_{file_tag}_{period_str}.xlsx"
        extra_wb = openpyxl.Workbook()
        if extra_wb.active is not None:
            extra_wb.remove(extra_wb.active)
        for extra_name, extra_df in extra_sheets.items():
            if isinstance(extra_df, pd.DataFrame) and not extra_df.empty:
                export_dataframe_sheet(
                    extra_wb,
                    extra_name[:31],
                    extra_df,
                    mask_identifiers=False,
                    config=manager,
                )
        extra_wb.save(extra_wb_path)
        extra_wb.close()
        del extra_wb

    with zipfile.ZipFile(zip_path, "w", compression=zip_compression) as zf:
        zf.write(master_path, arcname=master_path.name)
        zf.write(summary_only_path, arcname=summary_only_path.name)
        zf.write(cleaned_data_path, arcname=cleaned_data_path.name)
        zf.write(dqa_path, arcname=dqa_path.name)
        if disagg_path and disagg_path.exists():
            zf.write(disagg_path, arcname=disagg_path.name)
        if extra_wb_path and extra_wb_path.exists():
            zf.write(extra_wb_path, arcname=extra_wb_path.name)

    res_paths = {
        "master_workbook": master_path,
        "summary_workbook": summary_only_path,
        "cleaned_data_workbook": cleaned_data_path,
        "dqa_workbook": dqa_path,
        "disaggregation_workbook": disagg_path if disagg_path else master_path,
        "zip_package": zip_path,
    }
    if extra_wb_path and extra_wb_path.exists():
        res_paths["consolidation_audit_workbook"] = extra_wb_path
    return res_paths
