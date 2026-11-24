"""Display analytics builder for AYP presentation layer."""

from __future__ import annotations

from typing import Any
import pandas as pd


def build_ayp_display_analytics(
    int_clean: pd.DataFrame,
    plhiv_clean: pd.DataFrame | None,
    flat_summary: pd.DataFrame,
    agyw_pivot: pd.DataFrame,
) -> dict[str, Any]:
    """Generates pre-computed presentation metrics for UI."""
    total_cohort = len(int_clean)
    active_plhiv = len(plhiv_clean["ccc_number"].unique()) if plhiv_clean is not None and not plhiv_clean.empty else 0

    return {
        "total_cohort": total_cohort,
        "active_plhiv": active_plhiv,
        "hts_tested": int(int_clean.get("HTS_sem", pd.Series(0)).sum()),
        "total_positive": int(int_clean.get("TotalPositive", pd.Series(0)).sum()),
        "known_positive": int(int_clean.get("Known_Positives", pd.Series(0)).sum()),
        "prep_initiated": int(int_clean.get("InitiatedPrep", pd.Series(0)).sum()),
        "defined_package": int(int_clean.get("DefinedPackage", pd.Series(0)).sum()),
        "condoms_clients_reached": int(int_clean.get("Received_condom", pd.Series(0)).sum()),
        "condoms_distributed": int(int_clean.get("condoms_issued_qty", pd.Series(0)).sum()),
        "sti_screened": int(int_clean.get("STI_Screened", pd.Series(0)).sum()),
        "tb_screened": int(int_clean.get("TB_Screened", pd.Series(0)).sum()),
        "srh_info": int(int_clean.get("SRHinfo", pd.Series(0)).sum()),
        "peer_education": int(int_clean.get("PeerEducation", pd.Series(0)).sum()),
        "safe_behavior": int(int_clean.get("SafeBehavior", pd.Series(0)).sum()),
        "on_art": int(int_clean.get("ON_ART", pd.Series(0)).sum()),
        "plhiv_on_art": int(plhiv_clean.get("ONART", pd.Series(0)).sum()) if plhiv_clean is not None else 0,
        "suppressed": int(plhiv_clean.get("Suppressed", pd.Series(0)).sum()) if plhiv_clean is not None else 0,
    }
