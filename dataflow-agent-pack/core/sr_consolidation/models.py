"""Data models, constants, and workflow states for Regional Review (KP Multi-SR Consolidation)."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any

import pandas as pd

# Approved dropdown options (Section 3 of approved plan)
REPORTING_PERIOD_OPTIONS: tuple[str, ...] = (
    "July–December",
    "January–June",
)

PERIOD_FILE_TAGS: dict[str, str] = {
    "July–December": "Jul-Dec 2026",
    "January–June": "Jan-Jun 2027",
}

PERIOD_MONTHS: dict[str, tuple[int, ...]] = {
    "July–December": (7, 8, 9, 10, 11, 12),
    "January–June": (1, 2, 3, 4, 5, 6),
}

MONTH_NAMES: dict[int, str] = {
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

REGION_OPTIONS: tuple[str, ...] = ("NRR", "NER", "WKR", "LER", "COR")

REGION_ALIASES: dict[str, set[str]] = {
    "NRR": {"NRR", "NORTH RIFT", "NORTH RIFT REGION"},
    "NER": {"NER", "NORTH EASTERN", "NORTH EASTERN REGION", "NORTH-EASTERN"},
    "WKR": {"WKR", "WEST KENYA", "WEST KENYA REGION", "WESTERN", "WESTERN REGION"},
    "LER": {"LER", "LOWER EASTERN", "LOWER EASTERN REGION"},
    "COR": {"COR", "COAST", "COAST REGION"},
}

TYPOLOGY_OPTIONS: tuple[str, ...] = (
    "FSW",
    "MSM",
    "TG",
    "PWID",
    "FFX",
    "TRUCKERS",
    "AGYW",
    "TCS",
)

# Disabled/deferred typologies (visible in selector, blocked from processing)
DEFERRED_TYPOLOGIES: frozenset[str] = frozenset({"AGYW", "TCS"})

# Approved typology aliases for Key/Vulnerable population Type column
TYPOLOGY_ALIASES: dict[str, set[str]] = {
    "FSW": {"FSW", "FEMALE SEX WORKER", "FEMALE SEX WORKERS"},
    "MSM": {"MSM", "MEN WHO HAVE SEX WITH MEN"},
    "TG": {"TG", "TRANSGENDER", "TRANS GENDER", "TGW", "TGM", "TRANSGENDER WOMEN", "TRANSGENDER MEN"},
    "PWID": {"PWID", "PEOPLE WHO INJECT DRUGS", "IDU"},
    "FFX": {"FFX", "FISHERFOLK", "FISHER FOLK", "FF"},
    "TRUCKERS": {"TRUCKERS", "TRUCKER", "TRUCK DRIVERS", "TRUCK DRIVER", "LDTD", "TRU"},
}

# Canonical population config mapping (FFX and TRUCKERS use vp.yaml)
TYPOLOGY_TO_POPULATION_CONFIG: dict[str, str] = {
    "FSW": "FSW",
    "MSM": "MSM",
    "TG": "TG",
    "PWID": "PWID",
    "FFX": "VP",
    "TRUCKERS": "VP",
}

EXCEL_FORMULA_ERRORS: frozenset[str] = frozenset(
    {"#REF!", "#N/A", "#VALUE!", "#NAME?", "#DIV/0!", "#NUM!", "#NULL!", "#GETTING_DATA"}
)

EXPECTED_SR_REGISTER_COLS = 655
EXPECTED_CANONICAL_REGISTER_COLS = 337
EXPECTED_KPLHIV_COLS = 72
EXPECTED_FIXED_COLS = 19
EXPECTED_ENCOUNTER_BLOCK_COLS = 53


class SRWorkflowState(StrEnum):
    """Explicit progressive workflow states for Regional Review."""

    CONTEXT_SELECTED = "CONTEXT_SELECTED"
    FILES_UPLOADED = "FILES_UPLOADED"
    FILES_VALIDATED = "FILES_VALIDATED"
    PERIOD_TRANSFORMED = "PERIOD_TRANSFORMED"
    CONSOLIDATION_PREVIEWED = "CONSOLIDATION_PREVIEWED"
    CONSOLIDATED = "CONSOLIDATED"
    PROCESSED = "PROCESSED"
    EXPORTED = "EXPORTED"


@dataclass(frozen=True)
class SRConsolidationContext:
    """Immutable user-selected consolidation context."""

    reporting_period: str  # "July–December" or "January–June"
    region: str  # "NRR", "NER", "WKR", "LER", "COR"
    typology: str  # "FSW", "MSM", "TG", "PWID", "FFX", "TRUCKERS", "AGYW", "TCS"

    @property
    def population_config_code(self) -> str:
        """Target config/populations/<code.lower()>.yaml for downstream pipeline."""
        return TYPOLOGY_TO_POPULATION_CONFIG.get(self.typology.upper(), self.typology.upper())

    @property
    def period_file_tag(self) -> str:
        return PERIOD_FILE_TAGS.get(self.reporting_period, self.reporting_period)

    @property
    def export_filename(self) -> str:
        """Approved period-stamped filename: e.g. 'NRR FSW Jul-Dec 2026.xlsx'."""
        return f"{self.region} {self.typology} {self.period_file_tag}.xlsx"

    @property
    def is_supported(self) -> bool:
        return self.typology.upper() not in DEFERRED_TYPOLOGIES


@dataclass
class WorkbookHeaderMap:
    """Lightweight metadata extracted from Rows 1-3 of an SR workbook."""

    file_name: str
    sheet_names: list[str]
    register_sheet: str | None
    kplhiv_sheet: str | None
    register_max_col: int = 0
    kplhiv_max_col: int = 0
    reg_row1: list[Any] = field(default_factory=list)
    reg_row2: list[Any] = field(default_factory=list)
    reg_row3: list[str] = field(default_factory=list)
    kplhiv_row3: list[str] = field(default_factory=list)
    reg_unnamed_samples: dict[int, list[Any]] = field(default_factory=dict)
    kplhiv_unnamed_samples: dict[int, list[Any]] = field(default_factory=dict)
    merged_ranges_count: int = 0


@dataclass
class MonthBlock:
    """Resolved contiguous 53-column monthly encounter block."""

    month_num: int  # 1..12
    month_name: str  # "July", etc.
    col_indices_0based: list[int]  # 0-based column positions in source Register
    raw_headers: list[str]
    row1_year: int | None = None
    row2_year: int | None = None

    @property
    def width(self) -> int:
        return len(self.col_indices_0based)


@dataclass(frozen=True)
class DroppedAlienColumn:
    """Single non-template (unnamed or extra named) column dropped during SR resolution."""

    col_1based: int
    header: str
    location: str  # e.g. "Register (Fixed)", "Register (July)", "Register (Trailing)", "KPLHIV"

    def display_label(self) -> str:
        return f"Col {self.col_1based} '{self.header}' [{self.location}]"


@dataclass
class KplhivColumnPlan:
    """Resolved 71 canonical non-Region column positions for the mandatory KPLHIV worksheet."""

    col_indices_0based: list[int]  # 71 canonical KPLHIV columns (excluding S/N or Region)
    source_has_serial_col: bool
    source_has_region_col: bool
    dropped_alien_cols: list[DroppedAlienColumn] = field(default_factory=list)
    recovered_unnamed_cols: list[tuple[int, str]] = field(default_factory=list)
    advisories: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    @property
    def is_valid(self) -> bool:
        return len(self.errors) == 0 and len(self.col_indices_0based) == EXPECTED_KPLHIV_COLS - 1


@dataclass
class PeriodSelectionPlan:
    """Result of resolving 12 monthly blocks and selecting the 6 target-period blocks."""

    fixed_col_indices_0based: list[int]  # 18 fixed demographic cols (excluding S No. / Region)
    source_has_serial_col: bool
    source_has_region_col: bool
    source_region_col_0based: int | None
    all_month_blocks: list[MonthBlock]
    selected_blocks: list[MonthBlock]
    removed_blocks: list[MonthBlock]
    dropped_alien_cols: list[DroppedAlienColumn] = field(default_factory=list)
    recovered_unnamed_cols: list[tuple[int, str]] = field(default_factory=list)
    advisories: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    @property
    def is_valid(self) -> bool:
        return len(self.errors) == 0 and len(self.selected_blocks) == 6

    @property
    def output_column_count(self) -> int:
        return 1 + len(self.fixed_col_indices_0based) + sum(b.width for b in self.selected_blocks)


@dataclass
class ValidationIssue:
    """Single actionable validation failure for an SR file."""

    file_name: str
    check_name: str
    expected: str
    actual: str
    corrective_action: str
    severity: str = "CRITICAL"  # "CRITICAL" or "ADVISORY"


@dataclass
class SRFileValidationResult:
    """Independent validation outcome for one uploaded SR workbook."""

    file_name: str
    file_sha256: str
    file_size_bytes: int
    passed: bool
    sr_names_detected: list[str] = field(default_factory=list)
    source_register_cols: int = 0
    source_kplhiv_cols: int = 0
    raw_register_rows: int = 0
    valid_register_rows: int = 0
    excluded_register_rows: int = 0
    valid_kplhiv_rows: int = 0
    typologies_detected: list[str] = field(default_factory=list)
    period_plan: PeriodSelectionPlan | None = None
    kplhiv_plan: KplhivColumnPlan | None = None
    issues: list[ValidationIssue] = field(default_factory=list)
    advisories: list[str] = field(default_factory=list)
    header_map: WorkbookHeaderMap | None = None

    @property
    def total_dropped_alien_cols(self) -> int:
        reg_n = len(self.period_plan.dropped_alien_cols) if self.period_plan else 0
        kp_n = len(self.kplhiv_plan.dropped_alien_cols) if self.kplhiv_plan else 0
        return reg_n + kp_n

    @property
    def total_recovered_unnamed_cols(self) -> int:
        reg_n = len(self.period_plan.recovered_unnamed_cols) if self.period_plan else 0
        kp_n = len(self.kplhiv_plan.recovered_unnamed_cols) if self.kplhiv_plan else 0
        return reg_n + kp_n


@dataclass
class SRBatchValidationReport:
    """All-or-nothing batch validation gate result."""

    context: SRConsolidationContext
    all_passed: bool
    file_results: list[SRFileValidationResult] = field(default_factory=list)
    batch_issues: list[ValidationIssue] = field(default_factory=list)

    @property
    def blocking_issues(self) -> list[ValidationIssue]:
        out: list[ValidationIssue] = []
        for fr in self.file_results:
            out.extend(i for i in fr.issues if i.severity == "CRITICAL")
        out.extend(i for i in self.batch_issues if i.severity == "CRITICAL")
        return out


@dataclass
class SRReconciliationRow:
    """Per-SR audit & reconciliation summary row (zero PII)."""

    file_name: str
    file_sha256: str
    sr_name: str
    raw_register_rows: int
    valid_register_rows: int
    excluded_register_rows: int
    within_sr_duplicate_uics_dropped: int
    cross_sr_duplicate_uics_dropped: int
    demographic_conflicts: int
    final_register_rows: int
    valid_kplhiv_rows: int
    final_kplhiv_rows: int
    register_kplhiv_uic_gaps: int
    unparseable_date_cells: int
    validation_status: str = "PASS"
    consolidation_status: str = "CONSOLIDATED"


@dataclass
class SRConsolidationResult:
    """Complete output of Multi-SR consolidation before/after pipeline handoff."""

    context: SRConsolidationContext
    batch_id: str
    timestamp_utc: str
    consolidated_register: pd.DataFrame  # Canonical 337 columns (KP_TEMPLATE headers)
    consolidated_kplhiv: pd.DataFrame  # Canonical 72 columns (KP_TEMPLATE headers)
    reconciliation_rows: list[SRReconciliationRow]
    dqa_gap_rows: pd.DataFrame  # Dropped duplicate UICs, conflicts, unparseable dates, Register<->KPLHIV gaps
    advisories: list[str] = field(default_factory=list)
    exported_workbook_path: Path | None = None
    audit_json_path: Path | None = None

    def reconciliation_df(self) -> pd.DataFrame:
        rows = [
            {
                "SR Name": r.sr_name,
                "Source File": r.file_name,
                "Raw Rows": r.raw_register_rows,
                "Valid Rows": r.valid_register_rows,
                "Excluded (Blank/Artifact)": r.excluded_register_rows,
                "Within-SR Dup UICs Dropped": r.within_sr_duplicate_uics_dropped,
                "Cross-SR Dup UICs Dropped": r.cross_sr_duplicate_uics_dropped,
                "Demographic Conflicts": r.demographic_conflicts,
                "Final Register Rows": r.final_register_rows,
                "Final KPLHIV Rows": r.final_kplhiv_rows,
                "Reg↔KPLHIV UIC Gaps": r.register_kplhiv_uic_gaps,
                "Unparseable Dates": r.unparseable_date_cells,
            }
            for r in self.reconciliation_rows
        ]
        return pd.DataFrame(rows)
