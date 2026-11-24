"""Data Quality Assurance (DQA) Engine for AYP Trackers.

Implements clinical integrity, age cutoff, and completeness audit rules.
Zero dependencies on KP validation modules.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import numpy as np
import pandas as pd


@dataclass
class AYPDQARule:
    rule_id: str
    severity: str  # Critical, Major, Minor
    description: str
    remediation_hint: str


AYP_RULES = {
    "AYP_ARTPREP": AYPDQARule(
        rule_id="AYP_ARTPREP",
        severity="Critical",
        description="Client is recorded on PrEP while documented as HIV Positive or Known Positive.",
        remediation_hint="Verify clinical HIV status and discontinue PrEP immediately if confirmed positive.",
    ),
    "AYP_ART_NEGATIVE": AYPDQARule(
        rule_id="AYP_ART_NEGATIVE",
        severity="Critical",
        description="Client is documented initiated on ART while HIV Negative or Previously Negative.",
        remediation_hint="Review clinical encounter; reconcile HIV test result and ART initiation records.",
    ),
    "AYP_UNMAPPED_PREP": AYPDQARule(
        rule_id="AYP_UNMAPPED_PREP",
        severity="Major",
        description="PrEP status value does not match standard options ('N-new', 'C- continuing', 'R- refill').",
        remediation_hint="Standardize PrEP status to official reporting vocabulary.",
    ),
    "AYP_MISSING_CORE": AYPDQARule(
        rule_id="AYP_MISSING_CORE",
        severity="Major",
        description="Missing essential demographic or registration data (Age, Sex, Enrolment Date, Region, SR Name, County).",
        remediation_hint="Complete client profile in primary encounter register.",
    ),
    "AYP_MISSING_DATE_OF_BIRTH_MM_DD_YY_": AYPDQARule(
        rule_id="AYP_MISSING_DATE_OF_BIRTH_MM_DD_YY_",
        severity="Major",
        description="Missing Date of Birth in date_of_birth_mm_dd_yy_.",
        remediation_hint="Document client birth date in date_of_birth_mm_dd_yy_ column.",
    ),
    "AYP_INVALID_AGE": AYPDQARule(
        rule_id="AYP_INVALID_AGE",
        severity="Major",
        description="Client age is outside the AYP target eligibility bracket (strictly >=15 and <=25).",
        remediation_hint="Audit client birth date; verify eligibility under AYP cohort guidelines.",
    ),
    "AYP_MISSING_PE": AYPDQARule(
        rule_id="AYP_MISSING_PE",
        severity="Minor",
        description="Missing Peer Educator (PE) name.",
        remediation_hint="Assign or document supervising Peer Educator for cohort tracking.",
    ),
}


@dataclass
class AYPDQAResult:
    exceptions_df: pd.DataFrame
    rule_counts: dict[str, int]
    total_exceptions: int
    critical_count: int
    major_count: int
    minor_count: int


def run_ayp_dqa(df: pd.DataFrame) -> AYPDQAResult:
    """Executes clinical and structural DQA validation across the cleaned Integrated Tracker."""
    exceptions: list[dict] = []
    rule_counts = {r: 0 for r in AYP_RULES}

    for idx, row in df.iterrows():
        # 1. ARTPREP (Critical): On PrEP while positive
        raw_prep = row.get("prep_status")
        prep_status = "" if pd.isnull(raw_prep) else str(raw_prep).strip()
        if prep_status.lower() in ["", "nan", "none", "null", "n/a", "nat"]:
            prep_status = ""

        hiv_res = str(row.get("hiv_results", "")).strip().capitalize()
        hiv_enrol = str(row.get("hiv_status_at_enrolment", "")).strip().capitalize()
        is_pos = hiv_res in ["Positive", "Known positive"] or hiv_enrol in ["Positive", "Known positive"]
        is_on_prep = bool(prep_status) and any(
            p in prep_status.lower() for p in [
                "n-new", "n- new", "c- continuing", "c-continuing",
                "r- restart", "r-restart", "r- refill", "r-refill"
            ]
        )

        if is_pos and is_on_prep:
            rule_counts["AYP_ARTPREP"] += 1
            exceptions.append({
                "row_index": idx + 3,  # 1-based row index in Excel
                "sr_name": row.get("sr_name", ""),
                "county": row.get("county", ""),
                "rule_id": "AYP_ARTPREP",
                "severity": "Critical",
                "problem": f"Client on PrEP ('{prep_status}') but documented HIV Positive ('{hiv_res}').",
                "remediation": AYP_RULES["AYP_ARTPREP"].remediation_hint,
            })

        # 2. ART_NEGATIVE (Critical): Initiated on ART while negative
        art_init = str(row.get("art_initiated", "")).strip().capitalize()
        is_neg = hiv_res in ["Negative", "Previously negative"] or hiv_enrol in ["Negative", "Previously negative"]
        if is_neg and art_init in ["Yes", "On art"]:
            rule_counts["AYP_ART_NEGATIVE"] += 1
            exceptions.append({
                "row_index": idx + 3,
                "sr_name": row.get("sr_name", ""),
                "county": row.get("county", ""),
                "rule_id": "AYP_ART_NEGATIVE",
                "severity": "Critical",
                "problem": f"Initiated on ART ('{art_init}') but documented HIV Negative ('{hiv_res}').",
                "remediation": AYP_RULES["AYP_ART_NEGATIVE"].remediation_hint,
            })

        # 3. UNMAPPED_PREP (Major): Unmapped prep_status
        # Note: 'nan' / None / empty string is valid (client not on PrEP) and must not be flagged
        valid_prep_options = [
            "n-new", "n- new", "c- continuing", "c-continuing",
            "r- refill", "r-refill", "r- restart", "r-restart"
        ]
        if prep_status and prep_status.lower() not in valid_prep_options:
            rule_counts["AYP_UNMAPPED_PREP"] += 1
            exceptions.append({
                "row_index": idx + 3,
                "sr_name": row.get("sr_name", ""),
                "county": row.get("county", ""),
                "rule_id": "AYP_UNMAPPED_PREP",
                "severity": "Major",
                "problem": f"Unmapped PrEP status: '{prep_status}'.",
                "remediation": AYP_RULES["AYP_UNMAPPED_PREP"].remediation_hint,
            })

        # 4. MISSING_CORE (Major): Missing age, sex, date_of_enrolment, region, sr_name, county
        missing_fields = []
        for fld in ["region", "county", "sr_name", "sex", "date_of_enrolment"]:
            val = row.get(fld)
            if pd.isnull(val) or str(val).strip() in ["", "nan", "None", "Please select.."]:
                missing_fields.append(fld)
        
        # Check age
        if pd.isnull(row.get("age_numeric")):
            missing_fields.append("age")

        if missing_fields:
            rule_counts["AYP_MISSING_CORE"] += 1
            exceptions.append({
                "row_index": idx + 3,
                "sr_name": row.get("sr_name", ""),
                "county": row.get("county", ""),
                "rule_id": "AYP_MISSING_CORE",
                "severity": "Major",
                "problem": f"Missing core fields: {', '.join(missing_fields)}.",
                "remediation": AYP_RULES["AYP_MISSING_CORE"].remediation_hint,
            })

        # 4b. Dedicated Date of Birth check on date_of_birth_mm_dd_yy_
        dob = None
        for k in [
            "date_of_birth_mm_dd_yy_", "date_of_birth_mm_dd_yy",
            "date_of_birth_dd_mm_yyyy_", "date_of_birth_dd_mm_yyyy",
            "date_of_birth_dd_mm_yy_", "date_of_birth_dd_mm_yy",
            "date_of_birth_mm_dd_yyyy_", "date_of_birth_mm_dd_yyyy",
            "date_of_birth", "dob", "dob_mm_dd_yy_", "dob_dd_mm_yyyy_",
            "birth_date", "client_date_of_birth"
        ]:
            if k in row and pd.notnull(row[k]) and str(row[k]).strip() not in ["", "nan", "None"]:
                dob = row[k]
                break

        if dob is None:
            for col in row.index:
                if ("birth" in str(col).lower() or "dob" in str(col).lower()) and pd.notnull(row[col]) and str(row[col]).strip() not in ["", "nan", "None"]:
                    dob = row[col]
                    break

        if pd.isnull(dob) or str(dob).strip() in ["", "nan", "None"]:
            rule_counts["AYP_MISSING_DATE_OF_BIRTH_MM_DD_YY_"] += 1
            exceptions.append({
                "row_index": idx + 3,
                "sr_name": row.get("sr_name", ""),
                "county": row.get("county", ""),
                "rule_id": "AYP_MISSING_DATE_OF_BIRTH_MM_DD_YY_",
                "severity": "Major",
                "problem": "Missing date_of_birth_mm_dd_yy_.",
                "remediation": AYP_RULES["AYP_MISSING_DATE_OF_BIRTH_MM_DD_YY_"].remediation_hint,
            })

        # 5. INVALID_AGE (Major): Strictly >= 15 and <= 25
        age_num = row.get("age_numeric")
        if pd.notnull(age_num):
            if age_num < 15 or age_num > 25:
                rule_counts["AYP_INVALID_AGE"] += 1
                exceptions.append({
                    "row_index": idx + 3,
                    "sr_name": row.get("sr_name", ""),
                    "county": row.get("county", ""),
                    "rule_id": "AYP_INVALID_AGE",
                    "severity": "Major",
                    "problem": f"Age {age_num} is outside target AYP bracket (must be between 15 and 25).",
                    "remediation": AYP_RULES["AYP_INVALID_AGE"].remediation_hint,
                })

        # 6. MISSING_PE (Minor): Missing Peer Educator name
        pe = str(row.get("pe_name", "")).strip()
        if not pe or pe.lower() in ["nan", "none", "please select.."]:
            rule_counts["AYP_MISSING_PE"] += 1
            exceptions.append({
                "row_index": idx + 3,
                "sr_name": row.get("sr_name", ""),
                "county": row.get("county", ""),
                "rule_id": "AYP_MISSING_PE",
                "severity": "Minor",
                "problem": "Missing Peer Educator (PE) name.",
                "remediation": AYP_RULES["AYP_MISSING_PE"].remediation_hint,
            })

    exc_df = pd.DataFrame(exceptions) if exceptions else pd.DataFrame(
        columns=["row_index", "sr_name", "county", "rule_id", "severity", "problem", "remediation"]
    )

    crit = sum(rule_counts.get(k, 0) for k, r in AYP_RULES.items() if r.severity == "Critical")
    maj = sum(rule_counts.get(k, 0) for k, r in AYP_RULES.items() if r.severity == "Major")
    minr = sum(rule_counts.get(k, 0) for k, r in AYP_RULES.items() if r.severity == "Minor")

    return AYPDQAResult(
        exceptions_df=exc_df,
        rule_counts=rule_counts,
        total_exceptions=len(exceptions),
        critical_count=crit,
        major_count=maj,
        minor_count=minr,
    )
