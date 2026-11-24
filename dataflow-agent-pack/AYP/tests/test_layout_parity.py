"""Layout parity tests comparing generated exports against reference formatting."""

from pathlib import Path
import openpyxl
import pandas as pd
from AYP.reporting.agyw_pivot_exporter import export_agyw_pivot_summary_workbook
from AYP.reporting.flat_summary_exporter import export_ayp_flat_summary_workbook
from core.theme_tokens import GREEN_100, GREEN_900


def test_ayp_flat_summary_layout_parity(tmp_path):
    # Dummy flat summary matching 25 columns
    cols = [
        "County", "SR Name", "Region", "TotalCohort", "TotalPE",
        "15-19", "20-24", "25+",
        "HTS", "PREP", "DefinedPackage",
        "New_ART", "Current_On_ART", "TestedPositive", "TestedNegative", "TotalPositive",
        "STI_Screened", "TB_Screened", "SRHinfo", "SafeBehavior", "PeerEducation", "Received_condom",
        "Total_PLHIV", "ONART", "Suppressed", "Contacted", "Visited"
    ]
    dummy_data = [
        ["KAJIADO", "GEM", "LER", 5922, 90, 4102, 1820, 0, 5922, 300, 5922, 2, 0, 2, 5920, 2, 5922, 5922, 5922, 5922, 5922, 259, 96, 96, 80, 96, 1],
        ["KISII", "DMVV", "WKR", 13667, 295, 9610, 4057, 0, 13526, 2550, 13543, 9, 15, 10, 13516, 27, 13667, 13667, 13667, 13667, 13667, 298, 105, 105, 30, 105, 86],
    ]
    df = pd.DataFrame(dummy_data, columns=cols)

    gen_path = tmp_path / "Summary_AGYW.xlsx"
    export_ayp_flat_summary_workbook(df, gen_path)

    gen_wb = openpyxl.load_workbook(str(gen_path), data_only=False)
    gen_ws = gen_wb["Sheet1"]

    # Verify gridlines hidden
    assert gen_ws.sheet_view.showGridLines is False

    # Verify dimensions: 2 header rows + 2 data rows + 1 total row = 5 rows
    assert gen_ws.max_column == len(cols)
    assert gen_ws.max_row == 5

    # Verify Row 1 high-level grouping headers
    assert gen_ws.cell(1, 1).value == "DEMOGRAPHICS"
    assert gen_ws.cell(1, 4).value == "INT_TRACKER SUMMARY"
    assert gen_ws.cell(1, 23).value == "PLHIV SUMMARY"

    # Verify Row 2 sub-headers
    for c in range(1, len(cols) + 1):
        assert gen_ws.cell(2, c).value == cols[c - 1]
        assert gen_ws.cell(2, c).font.name == "Candara"

    # Verify Total row (Row 5) formula and green theme styling
    assert gen_ws.cell(5, 1).value == "TOTAL"
    assert gen_ws.cell(5, 4).value == "=SUM(D3:D4)"

    total_cell = gen_ws.cell(5, 4)
    # Check green fill and Candara font
    expected_bg = GREEN_100.replace("#", "").lower()
    expected_fg = GREEN_900.replace("#", "").lower()
    assert str(total_cell.fill.fgColor.rgb).lower().endswith(expected_bg)
    assert str(total_cell.font.color.rgb).lower().endswith(expected_fg)
    assert total_cell.font.bold is True
    assert total_cell.font.name == "Candara"

    # Verify strictly NO freeze panes
    assert gen_ws.freeze_panes is None or gen_ws.freeze_panes == "A1"


def test_agyw_pivot_layout_parity(tmp_path):
    # Dummy dataframe with 2 rows matching 12 columns
    dummy_data = [
        ["LER", "DEK", "MACHAKOS", 2067, 8637, 10704, 2040, 8623, 10663, 12, 132, 144],
        ["LER", "GEM", "KAJIADO", 4102, 1820, 5922, 4102, 1820, 5922, 157, 143, 300],
    ]
    cols = [
        "Region", "SR Name", "County",
        "DefinedPackage_15-19_F", "DefinedPackage_20-24_F", "DefinedPackage_Total",
        "HTS_15-19_F", "HTS_20-24_F", "HTS_Total",
        "PREP_15-19_F", "PREP_20-24_F", "PREP_Total",
    ]
    df = pd.DataFrame(dummy_data, columns=cols)

    gen_path = tmp_path / "AGYW_KPI_Summary.xlsx"
    export_agyw_pivot_summary_workbook(df, gen_path)

    gen_wb = openpyxl.load_workbook(str(gen_path), data_only=False)
    gen_ws = gen_wb["Summary"]

    # Verify gridlines hidden
    assert gen_ws.sheet_view.showGridLines is False

    # Verify sheet name and dimensions
    assert gen_ws.title == "Summary"
    assert gen_ws.max_column == 12
    assert gen_ws.max_row == 5  # 2 header + 2 data + 1 total

    # Verify Row 1 merged headers
    assert gen_ws.cell(1, 1).value == "DEMOGRAPHICS"
    assert gen_ws.cell(1, 4).value == "Defined Package"
    assert gen_ws.cell(1, 7).value == "HTS"
    assert gen_ws.cell(1, 10).value == "PREP"

    # Verify Row 2 sub-columns & Candara font
    assert gen_ws.cell(2, 4).value == "15-19_F"
    assert gen_ws.cell(2, 5).value == "20-24_F"
    assert gen_ws.cell(2, 6).value == "Total"
    assert gen_ws.cell(2, 4).font.name == "Candara"

    # Verify Total formula on row 5
    assert gen_ws.cell(5, 1).value == "TOTAL"
    assert gen_ws.cell(5, 4).value == "=SUM(D3:D4)"

    # Verify total row green styling and Candara font
    expected_bg = GREEN_100.replace("#", "").lower()
    expected_fg = GREEN_900.replace("#", "").lower()
    assert str(gen_ws.cell(5, 4).fill.fgColor.rgb).lower().endswith(expected_bg)
    assert str(gen_ws.cell(5, 4).font.color.rgb).lower().endswith(expected_fg)
    assert gen_ws.cell(5, 4).font.name == "Candara"

    # Verify Freeze panes at A3
    assert gen_ws.freeze_panes == "A3"
