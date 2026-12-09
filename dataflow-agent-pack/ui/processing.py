"""DATAFLOW Processing Page — Automated Analytical Pipeline Execution.

Primary Audience: Monitoring & Evaluation (M&E) Specialists, Data Officers, Lead Analysts.
Primary Question: "How is the automated analytical pipeline executing, are all stages progressing reliably, and what are the completion timings?"

Strictly adheres to Master Brief §7, §8, §9, §10, Decisions D-040/D-041, and .agents/rule.md:
- Presentation layer only (Zero analytical calculations).
- Pure KRCS design system palette (Charcoal, Red, Rose, Green).
- Real-time event-driven execution monitoring for all five analytical stages.
- Mathematically normalized overall pipeline progress.
- Strict workflow gating: transitions to PROCESSED and unlocks Data Quality review.
"""

from __future__ import annotations

import html
import re
import sys
import time
import traceback
from pathlib import Path
from typing import Any

# Ensure project root takes precedence in sys.path
_ROOT = str(Path(__file__).resolve().parent.parent)
if sys.path and sys.path[0] != _ROOT:
    if _ROOT in sys.path:
        sys.path.remove(_ROOT)
    sys.path.insert(0, _ROOT)

import importlib
import plotly.graph_objects as go  # noqa: E402
import streamlit as st  # noqa: E402

import core.theme_tokens  # noqa: E402
if not hasattr(core.theme_tokens, "CHART_PALETTE_12"):
    importlib.reload(core.theme_tokens)

from core.exceptions import ProcessingStageError  # noqa: E402
from core.runner import run_full_pipeline  # noqa: E402
from core.theme_tokens import (  # noqa: E402
    CHARCOAL_100,
    CHARCOAL_400,
    CHARCOAL_600,
    CHARCOAL_800,
    CHART_LOLLIPOP_MARKER,
    CHART_LOLLIPOP_STEM,
    GREEN_600,
    PROGRESS_GRADIENT_STOP,
    RED_600,
    ROSE_400,
    WHITE,
)

CHART_PALETTE_12 = getattr(
    core.theme_tokens,
    "CHART_PALETTE_12",
    getattr(core.theme_tokens, "CHART_CATEGORICAL", []),
)
from core.workflow_manager import WorkflowStage  # noqa: E402
from ui.session import (  # noqa: E402
    advance_workflow_stage,
    render_access_guard,
)
from ui.theme import (  # noqa: E402
    badge_html,
    badges_html,
    card_container,
    escape_text,
    footer_html,
    hero_html,
    inject_theme,
    metric_card_accent_css,
    pill_html,
    section_container,
)

_section_container = section_container
_card_container = card_container
_esc = escape_text


def _timings_figure(timings: dict) -> go.Figure:
    """Compact lollipop chart of stage execution times using Plotly 'krcs' template."""
    stages = [str(k).title() for k in timings.keys()]
    secs = [float(v) for v in timings.values()]
    import plotly.io as pio

    tpl = "krcs" if "krcs" in pio.templates else "plotly_white"
    is_dark = st.session_state.get("theme_mode", "light") == "dark"
    font_color = CHARCOAL_100 if is_dark else CHARCOAL_800

    fig = go.Figure()
    for stg, val in zip(stages, secs):
        fig.add_trace(
            go.Scatter(
                x=[0, val],
                y=[stg, stg],
                mode="lines",
                line=dict(color=CHART_LOLLIPOP_STEM, width=2.5),
                hoverinfo="none",
                showlegend=False,
            )
        )

    fig.add_trace(
        go.Scatter(
            x=secs,
            y=stages,
            mode="markers+text",
            marker=dict(
                color=CHART_LOLLIPOP_MARKER,
                size=14,
                line=dict(color=WHITE, width=2),
            ),
            text=[f"{v:.3f}s" for v in secs],
            textposition="middle right",
            textfont=dict(size=12, color=font_color, family="Inter, Segoe UI, Roboto, sans-serif"),
            cliponaxis=False,
            hovertemplate="<b>%{y}</b><br>%{x:.3f}s<extra></extra>",
            showlegend=False,
        )
    )

    max_x = max(secs) if secs else 1.0
    fig.update_layout(
        template=tpl,
        height=max(220, 46 * len(stages) + 60),
        margin=dict(l=10, r=60, t=10, b=10),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family="Inter, Segoe UI, Roboto, sans-serif", size=13, color=font_color),
        showlegend=False,
    )
    fig.update_xaxes(
        range=[0, max(max_x * 1.28, 0.05)],
        ticksuffix="s",
        rangemode="tozero",
        showgrid=False,
        zeroline=False,
    )
    fig.update_yaxes(autorange="reversed", showgrid=False, zeroline=False)
    return fig


def render_processing() -> None:
    # Dynamic metric card accents for job_cards and proc_cards
    job_accents = metric_card_accent_css("job_cards", [RED_600, CHARCOAL_600])
    proc_accents = metric_card_accent_css("proc_cards", [RED_600, CHARCOAL_600, ROSE_400, GREEN_600])
    stage_progress_css = f"""
    .st-key-granular_stages [data-testid="stProgressBarTrack"],
    div[class*="st-key-stage_container_"] [data-testid="stProgressBarTrack"] {{
        background: rgba(128, 128, 128, 0.16) !important;
        border-radius: 999px !important;
        height: 12px !important;
        overflow: hidden !important;
    }}
    .st-key-granular_stages [data-testid="stProgressBarTrack"] > div,
    div[class*="st-key-stage_container_"] [data-testid="stProgressBarTrack"] > div {{
        background: linear-gradient(90deg, {GREEN_600}, {PROGRESS_GRADIENT_STOP}) !important;
        background-color: {GREEN_600} !important;
        border-radius: 999px !important;
        transition: transform 0.3s ease, width 0.3s ease !important;
    }}
    .st-key-granular_stages [data-testid="stProgress"] [data-testid="stMarkdownContainer"] p,
    div[class*="st-key-stage_container_"] [data-testid="stProgress"] [data-testid="stMarkdownContainer"] p {{
        font-size: 0.86rem !important;
        font-weight: 700 !important;
        background: transparent !important;
        margin-bottom: 5px !important;
    }}
    """
    inject_theme(extra_css=f"{job_accents}\n{proc_accents}\n{stage_progress_css}")

    st.title("⚙️ Automated Pipeline Processing")
    st.caption("Analytical Execution Engine — automated ingestion, cleaning, data quality assurance, and reporting.")

    # Guard check
    if not render_access_guard("Processing"):
        return

    # 1. Resolve active session context and uploaded file
    file_bytes = st.session_state.get("uploaded_file_bytes")
    file_name = st.session_state.get("uploaded_file_name", "cohort_register.xlsx")
    file_hash = st.session_state.get("uploaded_file_hash", "")
    population = st.session_state.get("population")
    period_mode = st.session_state.get("period_mode")
    mask_ident = st.session_state.get("mask_identifiers", False)
    kp_mode = st.session_state.get("kp_processing_mode", "INDIVIDUAL")
    cons_uploads = st.session_state.get("consolidated_uploads") or {}
    from core.consolidation import (
        CONSOLIDATION_TYPOLOGIES,
        MIN_CONSOLIDATION_TYPOLOGIES,
        resolve_active_consolidation_typologies,
    )

    selected_cons_typs = st.session_state.get("consolidated_selected_typologies")
    if kp_mode == "CONSOLIDATED":
        active_cons_typs = (
            [
                t
                for t in CONSOLIDATION_TYPOLOGIES
                if t in {str(x).strip().upper() for x in selected_cons_typs}
            ]
            if selected_cons_typs
            else resolve_active_consolidation_typologies(cons_uploads)
        )
        active_cons_uploads = {
            t: cons_uploads[t]
            for t in active_cons_typs
            if t in cons_uploads and cons_uploads[t] and cons_uploads[t][1]
        }
        has_consolidated = (
            len(active_cons_typs) >= MIN_CONSOLIDATION_TYPOLOGIES
            and len(active_cons_uploads) == len(active_cons_typs)
        )
    else:
        active_cons_typs = []
        active_cons_uploads = {}
        has_consolidated = False

    prior_result = st.session_state.get("pipeline_result")
    if prior_result is not None:
        prior_pop = str(getattr(prior_result, "population", "") or "").upper()
        prior_hash = str(getattr(prior_result, "input_file_hash", "") or "")
        invalidate_prior = False
        if has_consolidated:
            import hashlib

            h_cons = hashlib.sha256()
            for typ in active_cons_typs:
                _, fbytes = active_cons_uploads[typ]
                h_cons.update(typ.encode("utf-8"))
                h_cons.update(hashlib.sha256(fbytes).hexdigest().encode("utf-8"))
            cons_hash = h_cons.hexdigest()
            if prior_pop != "CONSOLIDATED" or prior_hash != cons_hash:
                invalidate_prior = True
        else:
            if prior_pop == "CONSOLIDATED" or (file_hash and prior_hash and prior_hash != file_hash):
                invalidate_prior = True

        if invalidate_prior:
            prior_result = None
            st.session_state["pipeline_result"] = None
            st.session_state["activity_logs"] = []
            st.session_state["stage_timings"] = {}
            st.session_state["overall_progress"] = 0.0

    if has_consolidated:
        population = "CONSOLIDATED"
        file_name = "CONSOLIDATED_KP (" + ", ".join(active_cons_typs) + ")"

    if not population:
        for p_cand in ["PWID", "MSM", "TG", "VP", "FSW"]:
            if re.search(rf"(?:^|[\s_\-.\(\)\[\]]){p_cand}(?:$|[\s_\-.\(\)\[\]])", file_name.upper()):
                population = p_cand
                break
    if not population:
        population = "FSW"

    if not period_mode:
        period_mode = "SEM"

    if not file_bytes and not has_consolidated and not prior_result:
        st.warning(
            "**No active cohort register found in memory.** Please return to the Upload page to upload a workbook.",
            icon="⚠️",
        )
        if st.button("⬅️ Go to Upload Data", type="primary"):
            st.switch_page("ui/upload.py")
        return

    # 2. Executive Hero Banner
    is_done = prior_result is not None
    status_text = "Completed & Verified" if is_done else "Ready to Execute"
    status_variant = "green" if is_done else "charcoal"

    hero_badges = [
        (f"⚡ {status_text}", status_variant),
        (f"👥 Typology: {population}", "charcoal"),
        (f"🗓️ Period: {period_mode}", "charcoal"),
        (f"🔒 Masking: {'Active' if mask_ident else 'Unmasked'}", "rose" if not mask_ident else "green"),
    ]

    st.markdown(
        hero_html(
            title="Automated Analytical Pipeline Processing",
            subtitle=f"Workbook: {file_name} — Ingestion, cleaning, clinical verification & reporting assembly.",
            badges=hero_badges,
            eyebrow="PIPELINE EXECUTION ENGINE",
            compact=True,
        ),
        unsafe_allow_html=True,
    )

    # 3. Job Specification Cards
    with _section_container("job_cards"):
        j1, j2 = st.columns(2)
        j1.metric("Target Population", population, delta="Typology")
        j2.metric("Reporting Period", period_mode, delta="Standard")

    st.markdown("<div style='height: 12px;'></div>", unsafe_allow_html=True)

    # 4. Action Controls Container
    with st.container(border=True):
        start_run = False
        force_run = False

        if prior_result:
            col_btn, col_force = st.columns([1, 1])
            with col_btn:
                if st.button("🔄 Re-run Processing Pipeline", type="primary", use_container_width=True):
                    start_run = True
                    force_run = True
            with col_force:
                if st.button("⚡ Instant Reload from Cache", use_container_width=True):
                    start_run = True
                    force_run = False
        else:
            if st.button("🚀 Run Automated Processing Pipeline", type="primary", use_container_width=True):
                start_run = True
                force_run = True

    st.markdown("<div style='height: 12px;'></div>", unsafe_allow_html=True)

    # 5. Live Background System Activity Console
    st.markdown("### 🖥️ System Background Activity & Execution Console")
    console_placeholder = st.empty()
    activity_logs: list[str] = (
        st.session_state.get("activity_logs", []) if prior_result is not None else []
    )
    if not activity_logs:
        if prior_result:
            activity_logs = [
                f"[{time.strftime('%H:%M:%S')}] [SYSTEM] Active verified pipeline result loaded: {prior_result.input_file_name} ({prior_result.population}).",
                f"[{time.strftime('%H:%M:%S')}] [SYSTEM] Cohort clients: {prior_result.total_cohort:,} | Active KPLHIV: {prior_result.active_kplhiv:,}.",
                f"[{time.strftime('%H:%M:%S')}] [SYSTEM] DQA exceptions: {prior_result.total_dqa_exceptions:,} ({prior_result.critical_dqa_count} Critical).",
                f"[{time.strftime('%H:%M:%S')}] [SYSTEM] All 5 analytical stages verified in {prior_result.duration_seconds:.2f}s.",
            ]
        else:
            activity_logs = [
                f"[{time.strftime('%H:%M:%S')}] [SYSTEM] Engine ready for {population} ({period_mode}) cohort register.",
                f"[{time.strftime('%H:%M:%S')}] [SYSTEM] Source workbook: {file_name}.",
                f"[{time.strftime('%H:%M:%S')}] [SYSTEM] Ready to execute analytical pipeline stages...",
            ]
    console_placeholder.code("\n".join(activity_logs), language="bash")

    st.markdown("<div style='height: 12px;'></div>", unsafe_allow_html=True)

    # 6. Pipeline Execution Progress Ribbons
    st.markdown("### 📊 Pipeline Stage Execution Ribbons")

    overall_container = st.container()
    stages_container = st.container(key="granular_stages")

    stage_meta = [
        ("ingestion", "📥 Stage 1: Workbook Ingestion", "Reading register & KPLHIV tracking worksheets"),
        ("cleaning", "🧹 Stage 2: Data Cleaning & Normalization", "Vectorized cleaning, date standardisation & normalized geography"),
        ("dqa", "🛡️ Stage 3: Data Quality Assessment (DQA)", "Evaluating demographic, clinical, and commodity validation rules"),
        ("analytics", "📈 Stage 4: Analytical Calculations", "Calculating cascade indicators, summary tables & age/sex disaggregations"),
        ("reporting", "📦 Stage 5: Reporting Package Assembly", "Assembling Master Multi-Tab Excel Workbook & Modular ZIP packages"),
    ]

    with overall_container:
        st.markdown("##### ⏱️ Overall Pipeline Progress")
        if prior_result:
            total_m = prior_result.duration_seconds / 60.0
            total_s = prior_result.duration_seconds
            overall_txt = f"Overall Pipeline Progress: 100% COMPLETED ✅ • Total Time: {total_m:.2f} min ({total_s:.2f}s)"
            overall_progress_bar = st.progress(1.0, text=overall_txt)
            overall_status_text = st.empty()
            overall_status_text.markdown(f"**Progress:** `100% COMPLETED` ✅ • Total Time: **{total_m:.2f} min** ({total_s:.2f}s)")
        else:
            overall_progress_bar = st.progress(0.0, text="Overall Pipeline Progress: 0% PENDING • ⏱️ 0.00s")
            overall_status_text = st.empty()
            overall_status_text.markdown("**Progress:** `0% PENDING`")

    stages_timings_dict = {}
    if prior_result and hasattr(prior_result, "stage_timings") and prior_result.stage_timings:
        stages_timings_dict = prior_result.stage_timings
    elif "stage_timings" in st.session_state:
        stages_timings_dict = st.session_state["stage_timings"]

    stage_placeholders: dict[str, dict[str, Any]] = {}
    with stages_container:
        for s_id, title, desc in stage_meta:
            exp = st.container(key=f"stage_container_{s_id}")
            with exp:
                header_slot = st.empty()
                dur_s = stages_timings_dict.get(s_id, 0.0)
                dur_m = dur_s / 60.0
                if dur_s > 0 or prior_result:
                    stage_txt = f"100% COMPLETED • ⏱️ {dur_m:.2f} min ({dur_s:.2f}s)"
                    pbar_slot = st.progress(1.0, text=stage_txt)
                    header_slot.markdown(f"**{title}** — :green[COMPLETED] (`100%`) • ⏱️ **{dur_m:.2f} min** ({dur_s:.2f}s)")
                    details_slot = st.empty()
                    details_slot.caption(f"✓ Execution completed in **{dur_m:.2f} minutes** ({dur_s:.2f} seconds) — {desc}")
                else:
                    stage_txt = "0% PENDING • ⏱️ 0.00s"
                    pbar_slot = st.progress(0.0, text=stage_txt)
                    header_slot.markdown(f"**{title}** — `:gray[PENDING]`")
                    details_slot = st.empty()
                    details_slot.caption(f"Waiting to execute: {desc}")

                st.markdown("---")
                stage_placeholders[s_id] = {
                    "header": header_slot,
                    "bar": pbar_slot,
                    "details": details_slot,
                    "title": title,
                }

    # 7. Pipeline Execution Callback & Handler
    if start_run or force_run:
        advance_workflow_stage(WorkflowStage.PROCESSING)

        activity_logs = []
        pipeline_t0 = time.perf_counter()
        stage_start_times = {}
        current_stage_progress = {}

        def log_event(message: str) -> None:
            entry = f"[{time.strftime('%H:%M:%S')}] {message}"
            activity_logs.append(entry)
            console_placeholder.code("\n".join(activity_logs), language="bash")

        def stage_callback(
            stage_id: str,
            status: str,
            progress: float,
            message: str,
            detail: str | None = None,
        ) -> None:
            if stage_id in stage_placeholders:
                p_info = stage_placeholders[stage_id]
                title = p_info["title"]
                header_slot = p_info["header"]
                bar_slot = p_info["bar"]
                details_slot = p_info["details"]

                clean_msg = message
                m_match = re.search(r"\(([\d.]+)m?\s*\|\s*([\d.]+)s\)", message)
                if m_match:
                    clean_msg = re.sub(r"\(([\d.]+)m?\s*\|\s*([\d.]+)s\)", "", message).strip()

                if status == "running":
                    if stage_id not in stage_start_times:
                        stage_start_times[stage_id] = time.perf_counter()
                    target_p = min(max(progress, 0.0), 1.0)
                    prev_p = current_stage_progress.get(stage_id, 0.0)

                    # Smooth animated glide from prev_p to target_p
                    substeps = max(3, int(abs(target_p - prev_p) * 20))
                    for step_idx in range(1, substeps + 1):
                        cur_p = prev_p + (target_p - prev_p) * (step_idx / substeps)
                        elapsed_s = time.perf_counter() - stage_start_times[stage_id]
                        time_str = f"{elapsed_s / 60.0:.2f} min ({elapsed_s:.2f}s)" if elapsed_s >= 60 else f"{elapsed_s:.2f}s"
                        pct = int(cur_p * 100)
                        bar_label = f"{pct}% • ⏱️ {time_str} • {clean_msg}"
                        bar_slot.progress(cur_p, text=bar_label)
                        time.sleep(0.04)

                    current_stage_progress[stage_id] = target_p
                    elapsed_s = time.perf_counter() - stage_start_times[stage_id]
                    time_str = f"{elapsed_s / 60.0:.2f} min ({elapsed_s:.2f}s)" if elapsed_s >= 60 else f"{elapsed_s:.2f}s"
                    pct = int(target_p * 100)
                    header_slot.markdown(f"**{title}** — :orange[IN PROGRESS] (`{pct}%`) • ⏱️ **{time_str}**")
                    details_slot.info(f"{clean_msg}")
                    log_event(f"[{stage_id.upper()}] IN PROGRESS ({pct}% | {time_str}): {clean_msg}")

                elif status == "completed":
                    prev_p = current_stage_progress.get(stage_id, 0.0)
                    if prev_p < 1.0:
                        substeps = max(3, int((1.0 - prev_p) * 15))
                        for step_idx in range(1, substeps + 1):
                            cur_p = prev_p + (1.0 - prev_p) * (step_idx / substeps)
                            elapsed_s = time.perf_counter() - stage_start_times.get(stage_id, time.perf_counter())
                            time_str = f"{elapsed_s:.2f}s"
                            bar_slot.progress(cur_p, text=f"{int(cur_p * 100)}% • ⏱️ {time_str} • Finalizing...")
                            time.sleep(0.03)

                    current_stage_progress[stage_id] = 1.0
                    dur_s = float(detail) if (detail is not None and isinstance(detail, (int, float))) else (time.perf_counter() - stage_start_times.get(stage_id, time.perf_counter()))
                    dur_m = dur_s / 60.0
                    dur_txt = f"⏱️ **{dur_m:.2f} min** ({dur_s:.2f}s)"
                    bar_label = f"100% COMPLETED • ⏱️ {dur_m:.2f} min ({dur_s:.2f}s)"
                    bar_slot.progress(1.0, text=bar_label)
                    header_slot.markdown(f"**{title}** — :green[COMPLETED] (`100%`) • {dur_txt}")
                    details_slot.success(f"{clean_msg} • {dur_txt}")
                    log_event(f"[{stage_id.upper()}] COMPLETED • {dur_txt}: {clean_msg}")

                elif status == "failed":
                    bar_slot.progress(min(max(progress, 0.0), 1.0), text=f"FAILED at {int(progress * 100)}%")
                    header_slot.markdown(f"**{title}** — :red[FAILED]")
                    details_slot.error(f"{clean_msg}")
                    log_event(f"[{stage_id.upper()}] FAILED: {clean_msg}")

        prev_overall = [0.0]

        def overall_callback(progress: float, message: str) -> None:
            target_p = min(max(progress, 0.0), 1.0)
            old_p = prev_overall[0]
            substeps = max(1, int(abs(target_p - old_p) * 15))
            for s in range(1, substeps + 1):
                cur_p = old_p + (target_p - old_p) * (s / substeps)
                overall_elapsed = time.perf_counter() - pipeline_t0
                overall_m = overall_elapsed / 60.0
                time_str = f"{overall_m:.2f} min ({overall_elapsed:.2f}s)" if overall_elapsed >= 60 else f"{overall_elapsed:.2f}s"
                pct = int(cur_p * 100)
                overall_progress_bar.progress(cur_p, text=f"Overall Pipeline Progress: {pct}% • ⏱️ {time_str} • {message}")
                overall_status_text.markdown(f"**Overall Progress:** `{pct}%` • ⏱️ **{time_str}** • {message}")
                time.sleep(0.02)
            prev_overall[0] = target_p

        try:
            if has_consolidated:
                from core.runner import run_consolidated_pipeline

                log_event(
                    f"[PIPELINE] Initiating Consolidated Multi-Typology KP execution ({', '.join(active_cons_typs)})..."
                )
                result = run_consolidated_pipeline(
                    files_by_typology=active_cons_uploads,
                    selected_typologies=active_cons_typs,
                    period_mode=period_mode,
                    mask_identifiers=mask_ident,
                    stage_callback=stage_callback,
                    overall_callback=overall_callback,
                    force_rerun=force_run,
                )
                st.session_state["consolidation_audit"] = result.consolidation_audit
            else:
                log_event(f"[PIPELINE] Initiating execution for {population} cohort register...")
                result = run_full_pipeline(
                    file_source=file_bytes,
                    file_bytes=file_bytes,
                    file_name=file_name,
                    population=population,
                    period_mode=period_mode,
                    mask_identifiers=mask_ident,
                    stage_callback=stage_callback,
                    overall_callback=overall_callback,
                    force_rerun=force_run,
                )

            # Store in session state
            st.session_state["pipeline_result"] = result
            st.session_state["stage_timings"] = result.stage_timings
            st.session_state["overall_progress"] = 100.0
            st.session_state["activity_logs"] = activity_logs

            # Update ribbons immediately with exact timings
            for s_id, p in stage_placeholders.items():
                dur_s = result.stage_timings.get(s_id, 0.0)
                dur_m = dur_s / 60.0
                final_txt = f"100% COMPLETED • ⏱️ {dur_m:.2f} min ({dur_s:.2f}s)"
                p["bar"].progress(1.0, text=final_txt)
                p["header"].markdown(f"**{p['title']}** — :green[COMPLETED] (`100%`) • ⏱️ **{dur_m:.2f} min** ({dur_s:.2f}s)")
                p["details"].caption(f"✓ Execution completed in **{dur_m:.2f} minutes** ({dur_s:.2f} seconds)")

            total_mins = result.duration_seconds / 60.0
            final_overall_txt = f"Overall Pipeline Progress: 100% COMPLETED ✅ • Total Time: {total_mins:.2f} min ({result.duration_seconds:.2f}s)"
            overall_progress_bar.progress(1.0, text=final_overall_txt)
            overall_status_text.markdown(f"**Progress:** `100% COMPLETED` ✅ • Total Time: **{total_mins:.2f} min** ({result.duration_seconds:.2f}s)")

            # Advance workflow stage
            advance_workflow_stage(WorkflowStage.PROCESSED)

            log_event(f"[PIPELINE] Execution successful in {result.duration_seconds:.2f}s.")
            st.toast("🎉 Pipeline Execution Complete!", icon="✅")
            st.rerun()

        except ProcessingStageError as pse:
            log_event(f"[ERROR] Stage {pse.stage} failed: {pse.message}")
            with stages_container:
                st.error(
                    f"**Processing Error in Stage {pse.stage}:** {pse.message}\n\n"
                    f"**Suggested Resolution:** {pse.remediation or 'Please check workbook integrity and try again.'}",
                    icon="❌",
                )
                if pse.technical_detail:
                    with st.expander("🛠️ Technical Diagnostics", expanded=False):
                        st.code(pse.technical_detail, language="text")

            err_col1, err_col2 = st.columns(2)
            with err_col1:
                if st.button("⬅️ Return to Upload & Replace Workbook", type="primary", use_container_width=True):
                    advance_workflow_stage(WorkflowStage.EMPTY)
                    st.switch_page("ui/upload.py")
            with err_col2:
                if st.button("🔄 Retry Processing", use_container_width=True):
                    st.rerun()
            return

        except Exception as e:
            log_event(f"[FATAL] Unhandled execution exception: {e}")
            with stages_container:
                st.error(
                    f"**Unexpected Processing Error:** {e}\n\nPlease verify that the file is not corrupted and matches the template structure.",
                    icon="❌",
                )
                with st.expander("🛠️ Technical Diagnostic Details (for Developers)", expanded=False):
                    st.code(traceback.format_exc(), language="text")

            err_col1, err_col2 = st.columns(2)
            with err_col1:
                if st.button("⬅️ Return to Upload & Replace Workbook", type="primary", use_container_width=True):
                    advance_workflow_stage(WorkflowStage.EMPTY)
                    st.switch_page("ui/upload.py")
            with err_col2:
                if st.button("🔄 Retry Processing", use_container_width=True):
                    st.rerun()
            return

    # 7. Render Processing Summary & Quality Gate
    current_stage = st.session_state.get("workflow_stage", WorkflowStage.EMPTY)
    result = st.session_state.get("pipeline_result")
    if result is not None and file_hash and getattr(result, "input_file_hash", "") and getattr(result, "input_file_hash", "") != file_hash:
        result = None

    if result is not None and current_stage not in (WorkflowStage.EMPTY, WorkflowStage.UPLOADED, WorkflowStage.PROCESSING):
        st.markdown("<div style='height: 16px;'></div>", unsafe_allow_html=True)
        st.subheader("🎉 Processing Summary & Quality Gate")
        st.caption("Consolidated analytical output statistics ready for supervisory data quality review.")

        with _section_container("proc_cards"):
            m1, m2, m3, m4 = st.columns(4)
            m1.metric("Cohort Clients", f"{result.total_cohort:,}", help="Total deduplicated clients in registered cohort.")
            m2.metric("Active KPLHIV", f"{result.active_kplhiv:,}", help="Known positive clients active on ART.")
            m3.metric(
                "DQA Exceptions",
                f"{result.total_dqa_exceptions:,}",
                delta=f"{result.critical_dqa_count} Critical" if result.critical_dqa_count > 0 else "Clean",
                delta_color="inverse" if result.critical_dqa_count > 0 else "normal",
                help="Data quality assurance exceptions found.",
            )
            total_m = result.duration_seconds / 60.0
            m4.metric("Execution Duration", f"{total_m:.2f} min", delta=f"{result.duration_seconds:.2f}s", help="Wall-clock execution duration.")

        with st.expander("⏱️ Granular Stage Timings & Performance Breakdown", expanded=True):
            col_meta, col_chart = st.columns([1, 1])
            with col_meta:
                st.markdown("#### Stage Timings")
                stage_display_names = {
                    "ingestion": "Stage 1: Ingestion",
                    "cleaning": "Stage 2: Cleaning",
                    "dqa": "Stage 3: DQA",
                    "analytics": "Stage 4: Analytics",
                    "reporting": "Stage 5: Reporting",
                }
                for stg, duration in result.stage_timings.items():
                    mins = duration / 60.0
                    label = stage_display_names.get(stg, stg.title())
                    st.write(f"• **{label}:** `{mins:.2f} min` ({duration:.3f}s)")
            with col_chart:
                if result.stage_timings:
                    st.plotly_chart(_timings_figure(result.stage_timings), use_container_width=True, config={"displayModeBar": False})

        # 8. Workflow Progression — Proceed to Data Quality Review
        with _section_container("next_section"):
            st.subheader("🏁 Next Workflow Step")
            st.caption("Pipeline execution complete. Proceed to supervisory Data Quality Assurance (DQA) review.")

            col_inf, col_btn = st.columns([2, 1])
            with col_inf:
                st.info("Next Stage: Review clinical exceptions, missing demographics, and validation rules in Data Quality.")
            with col_btn:
                if st.button("🛡️ Proceed to Data Quality Review ➡️", type="primary", use_container_width=True):
                    st.switch_page("ui/data_quality.py")

    # Standard KRCS Footer
    st.markdown(footer_html(), unsafe_allow_html=True)


render_processing()
