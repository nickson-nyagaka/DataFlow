"""Assembles the complete AYP Reporting Package bundle.

Exports:
1. Summary_AGYW.xlsx (Flat master summary with all indicators)
2. AGYW_KPI_Summary.xlsx (2-cohort KPI pivot: Defined Package, HTS, PREP)
3. AYP_DQA_Exceptions.xlsx (Clinical integrity & DQA findings)
4. AYP_Master_Reporting_Package.zip
"""

from __future__ import annotations

import datetime
from pathlib import Path
import zipfile
import pandas as pd

from AYP.core.dqa import AYPDQAResult
from AYP.reporting.agyw_pivot_exporter import export_agyw_pivot_summary_workbook
from AYP.reporting.flat_summary_exporter import export_ayp_flat_summary_workbook


def build_ayp_reporting_package(
    flat_summary: pd.DataFrame,
    agyw_pivot: pd.DataFrame,
    dqa_results: AYPDQAResult,
    int_clean: pd.DataFrame,
    plhiv_clean: pd.DataFrame | None = None,
    int_tracker_name: str = "Integrated_Tracker.xlsx",
    output_dir: str | Path = "runtime/exports",
) -> dict[str, Path]:
    """Generates all standalone workbooks and consolidated zip bundle for AYP."""
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    paths: dict[str, Path] = {}

    # 1. Summary_AGYW.xlsx (Flat master summary)
    flat_path = out_dir / f"Summary_AGYW_{timestamp}.xlsx"
    export_ayp_flat_summary_workbook(flat_summary, flat_path)
    paths["flat_summary"] = flat_path

    # 2. AGYW_KPI_Summary.xlsx (2-cohort KPI pivot)
    pivot_path = out_dir / f"AGYW_KPI_Summary_{timestamp}.xlsx"
    export_agyw_pivot_summary_workbook(agyw_pivot, pivot_path)
    paths["agyw_pivot"] = pivot_path

    # 3. DQA Exceptions
    dqa_path = out_dir / f"AYP_DQA_Exceptions_{timestamp}.xlsx"
    with pd.ExcelWriter(str(dqa_path), engine="openpyxl") as writer:
        dqa_results.exceptions_df.to_excel(writer, sheet_name="Exceptions", index=False)
    paths["dqa_exceptions"] = dqa_path

    # 4. Consolidated ZIP
    zip_path = out_dir / f"AYP_Master_Reporting_Package_{timestamp}.zip"
    with zipfile.ZipFile(str(zip_path), "w", zipfile.ZIP_DEFLATED) as zf:
        zf.write(flat_path, arcname="Summary_AGYW.xlsx")
        zf.write(pivot_path, arcname="AGYW_KPI_Summary.xlsx")
        zf.write(dqa_path, arcname="AYP_DQA_Exceptions.xlsx")
    paths["master_zip"] = zip_path

    return paths
