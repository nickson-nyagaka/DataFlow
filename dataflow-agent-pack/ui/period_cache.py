"""Content-aware session caching helpers for period and filter switching in Streamlit UI.

Contains zero analytical/indicator formulas (all calculations delegate to analytics/ and reporting/).
"""

from __future__ import annotations

from typing import Any

import pandas as pd
import streamlit as st

from analytics.demographics import compute_kpi_demographic_summary
from analytics.display_summary import compute_display_analytics
from core.record_validation import count_unique_client_ids
from reporting.summary_builder import build_export_summary

_CACHE_PREFIXES: tuple[str, ...] = (
    "_summary_",
    "_kpi_",
    "_disp_",
    "_geo_",
    "_cascades_",
    "_export_bundle_",
    "_export_summary_wb_",
)


def clear_period_caches() -> None:
    """Removes all period, geo-filter, display, and export bundle caches from session_state."""
    for key in list(st.session_state.keys()):
        if any(str(key).startswith(pfx) for pfx in _CACHE_PREFIXES):
            del st.session_state[key]


def result_fingerprint(res: Any) -> str:
    """Builds a content- and config-aware cache identity for a PipelineResult."""
    return (
        f"{getattr(res, 'input_file_hash', '')}_"
        f"{getattr(res, 'config_hash', '')}_"
        f"{getattr(res, 'timestamp', '')}_"
        f"{getattr(res, 'total_cohort', 0)}_"
        f"{getattr(res, 'active_kplhiv', 0)}"
    )


def _match_column(df: pd.DataFrame | None, *names: str) -> str | None:
    if df is None:
        return None
    col_lut = {str(c).lower().replace(" ", "_"): c for c in df.columns}
    for n in names:
        k = n.lower().replace(" ", "_")
        if k in col_lut:
            return col_lut[k]
    return None


def filter_df_by_geo(
    df: pd.DataFrame | None,
    selected_region: str = "All Regions",
    selected_county: str = "All Counties",
    selected_sr: str = "All Sub-Recipients",
    selected_typology: str = "All Typologies",
) -> pd.DataFrame | None:
    """Filters a DataFrame by active Region/County/SR/Typology selections."""
    if df is None or df.empty:
        return df

    mask = pd.Series(True, index=df.index)
    filtered_any = False

    reg_c = _match_column(df, "region", "REGION")
    if reg_c and selected_region != "All Regions":
        mask &= df[reg_c].astype(str).str.strip().str.upper() == selected_region.strip().upper()
        filtered_any = True

    county_c = _match_column(df, "county", "COUNTY")
    if county_c and selected_county != "All Counties":
        mask &= df[county_c].astype(str).str.strip().str.upper() == selected_county.strip().upper()
        filtered_any = True

    sr_c = _match_column(df, "sr_name", "SR_NAME", "SR Name", "sub_recipient", "sr")
    if sr_c and selected_sr != "All Sub-Recipients":
        mask &= df[sr_c].astype(str).str.strip().str.upper() == selected_sr.strip().upper()
        filtered_any = True

    typ_c = _match_column(df, "key_vulnerable_population_type", "population_type")
    if typ_c and selected_typology != "All Typologies":
        mask &= df[typ_c].astype(str).str.strip().str.upper() == selected_typology.strip().upper()
        filtered_any = True

    return df.loc[mask] if filtered_any else df


def get_cached_filtered_frames(
    res: Any,
    selected_region: str = "All Regions",
    selected_county: str = "All Counties",
    selected_sr: str = "All Sub-Recipients",
    selected_typology: str = "All Typologies",
) -> tuple[pd.DataFrame | None, pd.DataFrame | None]:
    """Returns cached geo-filtered (cleaned_register, cleaned_kplhiv) without rescanning 186k rows."""
    is_filtered = (
        selected_region != "All Regions"
        or selected_county != "All Counties"
        or selected_sr != "All Sub-Recipients"
        or selected_typology != "All Typologies"
    )
    if not is_filtered:
        return res.cleaned_register, res.cleaned_kplhiv

    fp = result_fingerprint(res)
    cache_key = (
        f"_geo_{fp}_{selected_region}_{selected_county}_{selected_sr}_{selected_typology}"
    )
    if cache_key in st.session_state:
        return st.session_state[cache_key]

    # Bound stored geo-filtered DataFrames in session_state to prevent memory bloat
    geo_keys = [k for k in st.session_state if str(k).startswith("_geo_")]
    if len(geo_keys) >= 4:
        for old_k in geo_keys[:-3]:
            del st.session_state[old_k]

    f_reg = filter_df_by_geo(
        res.cleaned_register, selected_region, selected_county, selected_sr, selected_typology
    )
    f_kp = filter_df_by_geo(
        res.cleaned_kplhiv, selected_region, selected_county, selected_sr, selected_typology
    )
    st.session_state[cache_key] = (f_reg, f_kp)
    return f_reg, f_kp


def get_cached_period_summary(res: Any, period_mode: str) -> pd.DataFrame:
    """Retrieves or computes the period-specific standardized summary DataFrame."""
    fp = result_fingerprint(res)
    pop = res.population
    period = period_mode.upper()
    cache_key = f"_summary_{fp}_{pop}_{period}"
    if cache_key in st.session_state:
        return st.session_state[cache_key]

    if period == (res.period_mode or "SEM").upper() and res.summary_df is not None:
        summary_df = res.summary_df
    else:
        summary_df = build_export_summary(
            cleaned_register=res.cleaned_register,
            cleaned_kplhiv=res.cleaned_kplhiv,
            population=pop,
            period_mode=period,
            precomputed_analytics=getattr(res, "precomputed_analytics", None),
        )
    st.session_state[cache_key] = summary_df
    return summary_df


def get_cached_period_kpi(res: Any, period_mode: str) -> pd.DataFrame:
    """Retrieves or computes the period-specific KPI Age x Sex demographic DataFrame."""
    fp = result_fingerprint(res)
    pop = res.population
    period = period_mode.upper()
    cache_key = f"_kpi_{fp}_{pop}_{period}"
    if cache_key in st.session_state:
        return st.session_state[cache_key]

    kpi_df = compute_kpi_demographic_summary(
        res.cleaned_register,
        population=pop,
        period_mode=period,
    )
    st.session_state[cache_key] = kpi_df
    return kpi_df


def get_cached_display_analytics(
    res: Any,
    period_mode: str,
    filtered_summary: pd.DataFrame,
    filtered_reg: pd.DataFrame | None,
    filtered_kp: pd.DataFrame | None,
    filtered_kpi: pd.DataFrame,
    filtered_total_cohort: int,
    filtered_active_kplhiv: int,
    selected_region: str = "All Regions",
    selected_county: str = "All Counties",
    selected_sr: str = "All Sub-Recipients",
    selected_typology: str = "All Typologies",
) -> dict[str, Any]:
    """Retrieves or computes presentation analytics keyed by content hash, period, and filters."""
    fp = result_fingerprint(res)
    period = period_mode.upper()
    cache_key = (
        f"_disp_{fp}_{res.population}_{period}_"
        f"{selected_region}_{selected_county}_{selected_sr}_{selected_typology}"
    )
    if cache_key in st.session_state:
        return st.session_state[cache_key]

    disp_keys = [k for k in st.session_state if str(k).startswith("_disp_")]
    if len(disp_keys) >= 12:
        for old_k in disp_keys[:-11]:
            del st.session_state[old_k]

    disp = compute_display_analytics(
        summary_df=filtered_summary,
        reg_analyzed=filtered_reg,
        kp_analyzed=filtered_kp,
        population=res.population,
        period_mode=period,
        total_cohort=filtered_total_cohort,
        active_kplhiv=filtered_active_kplhiv,
        kpi_summary_df=filtered_kpi,
        dqa_results=res.dqa_results,
    )
    st.session_state[cache_key] = disp
    return disp
