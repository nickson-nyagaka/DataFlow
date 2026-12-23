"""Data models, constants, and workflow states for the TCS (Treatment Care and Support) module."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any

import pandas as pd

TCS_REPORTING_PERIOD_OPTIONS: tuple[str, ...] = (
    "July–December",
    "January–June",
)

TCS_PERIOD_MONTHS: dict[str, tuple[int, ...]] = {
    "July–December": (7, 8, 9, 10, 11, 12),
    "January–June": (1, 2, 3, 4, 5, 6),
}

TCS_MONTH_NAMES: dict[int, str] = {
    1: "January",
    2: "February",
    3: "March",
    4: "April",
    5: "May",
    6: "June",
    7: "July",
    8: "August",
    9: "September",
    10: "October",
    11: "November",
    12: "December",
}

TCS_REGION_OPTIONS: tuple[str, ...] = ("COR", "LER", "NRR", "NER", "WKR")

TCS_REGION_ALIASES: dict[str, set[str]] = {
    "COR": {"COR", "COAST", "COAST REGION"},
    "LER": {"LER", "LOWER EASTERN", "LOWER EASTERN REGION"},
    "NRR": {"NRR", "NORTH RIFT", "NORTH RIFT REGION"},
    "NER": {"NER", "NORTH EASTERN", "NORTH EASTERN REGION", "NORTH-EASTERN"},
    "WKR": {"WKR", "WEST KENYA", "WEST KENYA REGION", "WESTERN", "WESTERN REGION"},
}

# Canonical 16 fixed demographic headers (Region is optional in raw SR files and inserted if absent)
TCS_DEMOGRAPHIC_HEADERS: tuple[str, ...] = (
    "Region",
    "SR Name",
    "County",
    "Sub-County",
    "Health Facility",
    "Name of Community Tracing Focal Person",
    "CCC Number (10 digits)",
    "Unique Patient\nNumber (NUPI)",
    "Date of Birth (ddmmyyyy)",
    "Age\n(Yrs)",
    "Sex (M/F)",
    "Phone Contact",
    "Date of enrolment on ART",
    "Typology",
    "Disability (Yes/No)",
    "Nature of Disability",
)

# Canonical 11 fixed defaulter tracing headers (Cols 17..27 in TCS conphak.xlsb)
TCS_TRACING_HEADERS: tuple[str, ...] = (
    "Missed Appointment Date (dd/mm/yyyy)",
    "Date of Community Tracing (dd/mm/yyyy)",
    "Tracing outcome \n1. Returned to Care, 2. On follow Up, 3. Self TO, 4. Dead\n",
    "Date of Community Tracing (dd/mm/yyyy)",
    "Tracing outcome \n1. Returned to Care, 2. On follow Up, 3. Self TO, 4. Dead 5. N/A",
    "Date of Community Tracing (dd/mm/yyyy)",
    "Tracing outcome \n1. Returned to Care, 2. Self TO, 3. LTFU 4.Dead 5. N/A",
    "Final Outcome",
    "Linked Facility ( those RTC and STO)",
    "Date Received at linked facility (dd/mm/yyyy)",
    "Reason for missed appointment",
)

# Canonical 9 repeating monthly Retention Tracker field labels
TCS_MONTHLY_FIELD_LABELS: tuple[str, ...] = (
    "Date Returned into care (dd/mm/yyyy)",
    "Reached (Yes/No)",
    "Treatment Literacy",
    "Adherence support",
    "Attended Support Group Sessions.",
    "Offered Psychosocial Support(Yes/No)",
    "PLHIV Status in Care",
    "TCA Date (dd/mm/yyyy)",
    "Remarks",
)

TCS_MONTHLY_FIELD_KEYS: tuple[str, ...] = (
    "date_returned_into_care",
    "reached",
    "treatment_literacy",
    "adherence_support",
    "attended_support_group",
    "offered_psychosocial_support",
    "plhiv_status_in_care",
    "tca_date",
    "remarks",
)

EXPECTED_TCS_MONTHLY_BLOCK_COLS = 9

# Normalized PLHIV Status in Care mapping (matching ConsolidatedTCS.ipynb Cells 33, 37, 40)
TCS_STATUS_MAP: dict[str, str] = {
    "active": "Active",
    "yes": "Active",
    "defaulter": "Defaulter",
    "def": "Defaulter",
    "dead": "Dead",
    "died": "Dead",
    "to": "TO",
    "t o": "TO",
    "t.o": "TO",
    "transfer out": "TO",
    "transferred out": "TO",
    "self to": "TO",
}

TCS_VALID_STATUS_CATEGORIES: tuple[str, ...] = ("Active", "Defaulter", "Dead", "TO")

# Returned-to-care normalized Final Outcome values
TCS_RTBC_NORMALIZED_VALUES: frozenset[str] = frozenset(
    {"returned to care", "return to care", "rtc"}
)

TCS_BLANK_LIKE_TOKENS: frozenset[str] = frozenset(
    {"", "nan", "none", "nat", "<na>", "n/a", "na", "-"}
)


class TCSWorkflowMode(StrEnum):
    NATIONAL = "NATIONAL"
    REGIONAL = "REGIONAL"


@dataclass(frozen=True)
class TCSContext:
    """Immutable reporting context bound to a TCS National or Regional session."""

    mode: TCSWorkflowMode
    reporting_period: str  # "July–December" or "January–June"
    reporting_year: int  # Determined from actual workbook Excel date headers
    region: str | None = None  # Required in Regional Review (COR/LER/NRR/NER/WKR)

    @property
    def period_label(self) -> str:
        prefix = "Jul-Dec" if self.reporting_period == "July–December" else "Jan-Jun"
        return f"{prefix} {self.reporting_year}"

    @property
    def summary_title(self) -> str:
        """Approved exact summary name: e.g. 'TCS Summary_Jan-Jun 2027'."""
        return f"TCS Summary_{self.period_label}"

    @property
    def summary_filename(self) -> str:
        return f"{self.summary_title}.xlsx"

    @property
    def consolidated_filename(self) -> str:
        if self.region:
            return f"{self.region} TCS Consolidated_{self.period_label}.xlsx"
        return f"TCS Cleaned_{self.period_label}.xlsx"


@dataclass(frozen=True)
class TCSDroppedAlienColumn:
    """Non-template (unnamed or extra named) column dropped during TCS alignment."""

    col_1based: int
    header: str
    location: str

    def display_label(self) -> str:
        return f"Col {self.col_1based} '{self.header}' [{self.location}]"


@dataclass
class TCSMonthBlock:
    """Resolved 9-column monthly Retention Tracker block."""

    year: int
    month_num: int  # 1..12
    month_name: str  # "November", etc.
    col_indices_0based: list[int]  # 9 0-based column indices in source Register
    raw_headers: list[str]
    source_header_raw: Any = None

    @property
    def label(self) -> str:
        return f"{self.month_name} {self.year}"

    @property
    def short_key(self) -> str:
        return f"{self.year}_{self.month_num:02d}"

    @property
    def status_col_0based(self) -> int:
        """0-based index of 'PLHIV Status in Care' (offset +6)."""
        return self.col_indices_0based[6]

    @property
    def date_returned_col_0based(self) -> int:
        return self.col_indices_0based[0]

    @property
    def tca_col_0based(self) -> int:
        return self.col_indices_0based[7]


@dataclass
class TCSHeaderMap:
    """Lightweight metadata extracted from the top rows of a TCS workbook."""

    file_name: str
    sheet_names: list[str]
    register_sheet: str | None
    header_row_1based: int = 6
    month_row_1based: int = 5
    max_col: int = 0
    month_row: list[Any] = field(default_factory=list)
    header_row: list[str] = field(default_factory=list)
    sr_banner_name: str = ""
    unnamed_samples: dict[int, list[Any]] = field(default_factory=dict)
    detected_month_years: list[tuple[int, int]] = field(default_factory=list)


@dataclass
class TCSPeriodPlan:
    """Resolved fixed columns and selected-period monthly blocks for one TCS workbook."""

    # Map canonical fixed field name -> 0-based col index (region may be None if absent in SR file)
    fixed_col_map: dict[str, int | None]
    source_has_region_col: bool
    all_month_blocks: list[TCSMonthBlock]
    selected_blocks: list[TCSMonthBlock]
    removed_blocks: list[TCSMonthBlock]
    detected_years_for_period: list[int] = field(default_factory=list)
    dropped_alien_cols: list[TCSDroppedAlienColumn] = field(default_factory=list)
    recovered_unnamed_cols: list[tuple[int, str]] = field(default_factory=list)
    advisories: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    @property
    def is_valid(self) -> bool:
        return len(self.errors) == 0 and len(self.selected_blocks) > 0


@dataclass
class TCSValidationIssue:
    """Actionable validation failure for a TCS workbook or batch."""

    file_name: str
    check_name: str
    expected: str
    actual: str
    corrective_action: str
    severity: str = "CRITICAL"


@dataclass
class TCSFileValidationResult:
    """Independent validation outcome for a single uploaded TCS workbook."""

    file_name: str
    file_sha256: str
    file_size_bytes: int
    passed: bool
    sr_names_detected: list[str] = field(default_factory=list)
    regions_detected: list[str] = field(default_factory=list)
    source_cols: int = 0
    raw_rows: int = 0
    valid_ccc_rows: int = 0
    blank_ccc_rows_excluded: int = 0
    duplicate_ccc_dob_rows: int = 0
    ccc_dob_conflict_rows: int = 0
    latest_populated_month: str | None = None
    header_map: TCSHeaderMap | None = None
    period_plan: TCSPeriodPlan | None = None
    extracted_df: pd.DataFrame | None = None
    issues: list[TCSValidationIssue] = field(default_factory=list)
    advisories: list[str] = field(default_factory=list)

    @property
    def total_dropped_alien_cols(self) -> int:
        return len(self.period_plan.dropped_alien_cols) if self.period_plan else 0

    @property
    def total_recovered_unnamed_cols(self) -> int:
        return len(self.period_plan.recovered_unnamed_cols) if self.period_plan else 0


@dataclass
class TCSBatchValidationReport:
    """All-or-nothing validation gate for Regional Review (or single-file National Review)."""

    context: TCSContext
    all_passed: bool
    file_results: list[TCSFileValidationResult] = field(default_factory=list)
    batch_issues: list[TCSValidationIssue] = field(default_factory=list)

    @property
    def blocking_issues(self) -> list[TCSValidationIssue]:
        out: list[TCSValidationIssue] = []
        for fr in self.file_results:
            out.extend(i for i in fr.issues if i.severity == "CRITICAL")
        out.extend(i for i in self.batch_issues if i.severity == "CRITICAL")
        return out


@dataclass
class TCSReconciliationRow:
    """Per-SR audit & reconciliation summary row (zero PII)."""

    file_name: str
    file_sha256: str
    sr_name: str
    raw_rows: int
    blank_ccc_excluded: int
    valid_ccc_rows: int
    within_sr_dup_dropped: int
    cross_sr_dup_dropped: int
    ccc_dob_conflicts: int
    final_rows: int
    latest_populated_month: str | None


@dataclass
class TCSConsolidationResult:
    """Output of Regional Multi-SR TCS consolidation."""

    context: TCSContext
    batch_id: str
    timestamp_utc: str
    consolidated_df: pd.DataFrame  # Canonical TCS columns (no internal provenance columns)
    selected_blocks: list[TCSMonthBlock]
    reconciliation_rows: list[TCSReconciliationRow]
    dqa_gap_rows: pd.DataFrame
    advisories: list[str] = field(default_factory=list)

    def reconciliation_df(self) -> pd.DataFrame:
        return pd.DataFrame(
            [
                {
                    "SR Name": r.sr_name,
                    "Source File": r.file_name,
                    "Raw Rows": r.raw_rows,
                    "Blank CCC Excluded": r.blank_ccc_excluded,
                    "Valid CCC Rows": r.valid_ccc_rows,
                    "Within-SR Dup (CCC+DOB) Dropped": r.within_sr_dup_dropped,
                    "Cross-SR Dup (CCC+DOB) Dropped": r.cross_sr_dup_dropped,
                    "CCC/DOB Conflicts": r.ccc_dob_conflicts,
                    "Final Consolidated Rows": r.final_rows,
                    "Latest Status Month": r.latest_populated_month or "None",
                }
                for r in self.reconciliation_rows
            ]
        )


@dataclass
class TCSAnalysisResult:
    """Complete analytical output matching ConsolidatedTCS.ipynb methodology."""

    context: TCSContext
    run_id: str
    timestamp_utc: str
    cleaned_df: pd.DataFrame
    summary_table: pd.DataFrame  # Exact columns: region, county, srname, typology, linelisted, RTBC, Retention
    typology_status_summary: pd.DataFrame
    region_status_summary: pd.DataFrame
    outcome_breakdown: pd.DataFrame
    age_sex_summary: pd.DataFrame
    dqa_exceptions_df: pd.DataFrame
    date_dqa_summary: pd.DataFrame = field(default_factory=pd.DataFrame)
    national_disagg_summary: pd.DataFrame = field(default_factory=pd.DataFrame)
    retention_month_used: str | None = None  # e.g. "November 2026" or "Per-SR (see breakdown)"
    sr_retention_months: dict[str, str | None] = field(default_factory=dict)
    retention_halted_reason: str | None = None
    total_linelisted: int = 0
    total_rtbc: int = 0
    total_retention: int = 0
    dropped_duplicates_count: int = 0
    advisories: list[str] = field(default_factory=list)
    reconciliation_rows: list[TCSReconciliationRow] = field(default_factory=list)
    source_files: list[dict[str, Any]] = field(default_factory=list)
    exported_summary_path: Path | None = None
    audit_json_path: Path | None = None
