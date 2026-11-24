"""AYP Module - Stage 2: Automated Processing Pipeline Page.

Primary Audience: Monitoring & Evaluation (M&E) Specialists, Data Officers, Lead Analysts.
Primary Question: "How is the automated AYP analytical pipeline executing, are all stages progressing reliably in real-time, and what are the completion timings?"

Strictly follows the unified Kenya Red Cross Society design system:
- Presentation layer only (Zero analytical calculations).
- Pure KRCS design system palette (Charcoal, Red, Rose, Green).
- Real-time event-driven execution monitoring for all five analytical stages.
- Live background activity terminal console.
- Smooth animated progress ribbons with elapsed minutes and seconds.
- Plotly stage timings breakdown chart.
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
_ROOT = str(Path(__file__).resolve().parent.parent.parent)
if sys.path and sys.path[0] != _ROOT:
    if _ROOT in sys.path:
        sys.path.remove(_ROOT)
    sys.path.insert(0, _ROOT)

import plotly.graph_objects as go  # noqa: E402
import streamlit as st  # noqa: E402

from AYP.core.runner import run_ayp_pipeline  # noqa: E402
from AYP.ui.session import (  # noqa: E402
    ayp_advance_workflow_stage,
    ayp_render_access_guard,
)
from core.theme_tokens import (  # noqa: E402
    CHARCOAL_100,
    CHARCOAL_400,
    CHARCOAL_600,
    CHARCOAL_800,
    CHART_PALETTE_12,
    GREEN_600,
    PROGRESS_GRADIENT_STOP,
    RED_600,
    ROSE_400,
)
from core.workflow_manager import WorkflowStage  # noqa: E402
from ui.theme import (  # noqa: E402
    badge_html,
    card_container,
    escape_text,
    footer_html,
    hero_html,
    inject_theme,
    metric_card_accent_css,
    section_container,
)

_section_container = section_container
_card_container = card_container
_esc = escape_text


def _timings_figure(timings: dict) -> go.Figure:
    """Compact horizontal bar chart of stage execution times using Plotly 'krcs' template."""
    stages = [str(k).title() for k in timings.keys()]
    secs = list(timings.values())
    colors = [CHART_PALETTE_12[i % len(CHART_PALETTE_12)] for i in range(len(stages))]
    fig = go.Figure(
        go.Bar(
            y=stages,
            x=secs,
            orientation="h",
            marker=dict(color=colors, cornerradius=4, line=dict(width=0)),
            text=[f"{v:.3f}s" for v in secs],
            textposition="outside",
            cliponaxis=False,
            hovertemplate="<b>%{y}</b><br>%{x:.3f}s<extra></extra>",
        )
    )
    import plotly.io as pio
    tpl = "krcs" if "krcs" in pio.templates else "plotly_white"
    is_dark = st.session_state.get("theme_mode", "light") == "dark"
    font_color = CHARCOAL_100 if is_dark else CHARCOAL_800
    fig.update_layout(
        template=tpl,
        height=max(220, 46 * len(stages) + 60),
        margin=dict(l=10, r=50, t=10, b=10),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family="Inter, Segoe UI, Roboto, sans-serif", size=13, color=font_color),
        showlegend=False,
        bargap=0.35,
    )
    fig.update_xaxes(showgrid=False, zeroline=False)
    fig.update_yaxes(autorange="reversed", showgrid=False, zeroline=False)
    return fig


def render_ayp_processing() -> None:
    # Dynamic metric card accents for job_cards and proc_cards
    job_accents = metric_card_accent_css("sec_ayp_job_cards", [RED_600, CHARCOAL_600])
    proc_accents = metric_card_accent_css("sec_ayp_proc_cards", [RED_600, CHARCOAL_600, ROSE_400, GREEN_600])
    stage_progress_css = f"""
    .st-key-ayp_granular_stages [data-testid="stProgressBarTrack"],
    div[class*="st-key-ayp_stage_container_"] [data-testid="stProgressBarTrack"] {{
        background: rgba(128, 128, 128, 0.16) !important;
        border-radius: 999px !important;
        height: 12px !important;
        overflow: hidden !important;
    }}
    .st-key-ayp_granular_stages [data-testid="stProgressBarTrack"] > div,
    div[class*="st-key-ayp_stage_container_"] [data-testid="stProgressBarTrack"] > div {{
        background: linear-gradient(90deg, {GREEN_600}, {PROGRESS_GRADIENT_STOP}) !important;
        background-color: {GREEN_600} !important;
        border-radius: 999px !important;
        transition: transform 0.3s ease, width 0.3s ease !important;
    }}
    .st-key-ayp_granular_stages [data-testid="stProgress"] [data-testid="stMarkdownContainer"] p,
    div[class*="st-key-ayp_stage_container_"] [data-testid="stProgress"] [data-testid="stMarkdownContainer"] p {{
        font-size: 0.86rem !important;
        font-weight: 700 !important;
        background: transparent !important;
        margin-bottom: 5px !important;
    }}
    """
    inject_theme(extra_css=f"{job_accents}\n{proc_accents}\n{stage_progress_css}")

    st.title("⚙️ Automated AYP Pipeline Processing")
    st.caption("AYP Analytical Execution Engine — automated tracker ingestion, vectorized cleaning")

    # Guard check
    if not ayp_render_access_guard("Processing"):
        return

    # 1. Resolve active session context and uploaded files
    int_bytes = st.session_state.get("ayp_int_tracker_bytes")
    int_name = st.session_state.get("ayp_int_tracker_name", "Integrated_Tracker.xlsx")
    int_hash = st.session_state.get("ayp_int_tracker_hash", "")
    plhiv_bytes = st.session_state.get("ayp_ayplhiv_bytes")
    plhiv_name = st.session_state.get("ayp_ayplhiv_name")
    plhiv_hash = st.session_state.get("ayp_ayplhiv_hash")

    prior_result = st.session_state.get("ayp_pipeline_result")
    if prior_result is not None and int_hash and getattr(prior_result, "int_tracker_hash", "") and getattr(prior_result, "int_tracker_hash", "") != int_hash:
        prior_result = None

    if not int_bytes and not prior_result:
        st.warning(
            "**No active AYP Integrated Tracker found in memory.** Please return to the Upload page to upload your cohort tracker.",
            icon="⚠️",
        )
        if st.button("⬅️ Go to Upload Data", type="primary", key="ayp_goto_upload_btn"):
            st.switch_page("AYP/ui/upload.py")
        return

    # 2. Executive Hero Banner
    is_done = prior_result is not None
    status_text = "Completed & Verified" if is_done else "Ready to Execute"
    status_variant = "green" if is_done else "charcoal"

    hero_badges = [
        (f"⚡ {status_text}", status_variant),
        ("👥 Typology: AYP / AGYW", "charcoal"),
        ("🗓️ Period: SEM", "charcoal"),
        (f"🩺 AYPLHIV: {'Attached' if plhiv_bytes or (prior_result and prior_result.cleaned_ayplhiv is not None) else 'Not Attached'}", "green" if (plhiv_bytes or (prior_result and prior_result.cleaned_ayplhiv is not None)) else "rose"),
    ]

    subtitle_str = f"Integrated Tracker: {int_name}" + (f" & AYPLHIV Tracker: {plhiv_name}" if plhiv_name else "") + " — Ingestion, vectorized cleaning, clinical DQA audit & summary compilation."

    st.markdown(
        hero_html(
            title="Automated AYP Pipeline Processing",
            subtitle=subtitle_str,
            badges=hero_badges,
            eyebrow="PIPELINE EXECUTION ENGINE",
            compact=True,
        ),
        unsafe_allow_html=True,
    )

    # 3. Job Specification Cards
    with _section_container("sec_ayp_job_cards"):
        j1, j2 = st.columns(2)
        j1.metric("Target Cohort", "AYP / AGYW", delta="Adolescents & Young People")
        j2.metric("Reporting Period", "SEM", delta="Standard GF Period")

    st.markdown("<div style='height: 12px;'></div>", unsafe_allow_html=True)

    # 4. Action Controls Container
    with st.container(border=True):
        start_run = False
        force_run = False

        if prior_result:
            col_btn, col_force = st.columns([1, 1])
            with col_btn:
                if st.button("🔄 Re-run Processing Pipeline", type="primary", use_container_width=True, key="ayp_rerun_btn"):
                    start_run = True
                    force_run = True
            with col_force:
                if st.button("⚡ Instant Reload from Cache", use_container_width=True, key="ayp_reload_cache_btn"):
                    start_run = True
                    force_run = False
        else:
            if st.button("🚀 Run Automated Processing Pipeline", type="primary", use_container_width=True, key="ayp_run_full_btn"):
                start_run = True
                force_run = True

    st.markdown("<div style='height: 12px;'></div>", unsafe_allow_html=True)

    # 5. Live Background System Activity Console
    st.markdown("### 🖥️ System Background Activity & Execution Console")
    console_placeholder = st.empty()
    activity_logs: list[str] = st.session_state.get("ayp_activity_logs", [])
    if not activity_logs:
        if prior_result:
            total_dur = sum(prior_result.stage_timings.values())
            activity_logs = [
                f"[{time.strftime('%H:%M:%S')}] [SYSTEM] Active verified AYP pipeline result loaded: {prior_result.int_tracker_name}.",
                f"[{time.strftime('%H:%M:%S')}] [SYSTEM] Cohort clients: {prior_result.total_cohort:,} | Active PLHIV: {prior_result.active_plhiv:,}.",
                f"[{time.strftime('%H:%M:%S')}] [SYSTEM] DQA exceptions: {prior_result.total_dqa_exceptions:,} ({prior_result.critical_dqa_count} Critical, {prior_result.major_dqa_count} Major).",
                f"[{time.strftime('%H:%M:%S')}] [SYSTEM] All 5 analytical stages completed in {total_dur:.2f}s.",
            ]
        else:
            activity_logs = [
                f"[{time.strftime('%H:%M:%S')}] [SYSTEM] AYP Execution Engine initialized.",
                f"[{time.strftime('%H:%M:%S')}] [SYSTEM] Integrated Tracker: {int_name}.",
                f"[{time.strftime('%H:%M:%S')}] [SYSTEM] AYPLHIV Tracker: {plhiv_name or 'None (Integrated Tracker Only)'}.",
                f"[{time.strftime('%H:%M:%S')}] [SYSTEM] Ready to execute analytical pipeline stages...",
            ]
    console_placeholder.code("\n".join(activity_logs), language="bash")

    st.markdown("<div style='height: 12px;'></div>", unsafe_allow_html=True)

    # 6. Pipeline Execution Progress Ribbons
    st.markdown("### 📊 Pipeline Stage Execution Ribbons")

    overall_container = st.container()
    stages_container = st.container(key="ayp_granular_stages")

    stage_meta = [
        ("ingestion", "📥 Stage 1: Workbook Ingestion", "Reading Integrated Tracker and optional AYPLHIV worksheets"),
        ("cleaning", "🧹 Stage 2: Data Cleaning & Normalization", "Standardizing dates, geographic names, SR names, and clinical status"),
        ("dqa", "🛡️ Stage 3: Data Quality Assessment (DQA)", "Evaluating demographic validity, clinical consistency, and cascade audit rules"),
        ("analytics", "📈 Stage 4: Analytical Calculations", "Computing Master Summary AGYW, AGYW KPI pivot summary, and cascade indicators"),
        ("reporting", "📦 Stage 5: Reporting Package Assembly", "Compiling Summary_AGYW.xlsx, AGYW_KPI_Summary.xlsx, and modular package"),
    ]

    total_prior_dur = sum(prior_result.stage_timings.values()) if prior_result else 0.0

    with overall_container:
        st.markdown("##### ⏱️ Overall Pipeline Progress")
        if prior_result:
            total_m = total_prior_dur / 60.0
            total_s = total_prior_dur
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
    elif "ayp_stage_timings" in st.session_state:
        stages_timings_dict = st.session_state["ayp_stage_timings"]

    stage_placeholders: dict[str, dict[str, Any]] = {}
    with stages_container:
        for s_id, title, desc in stage_meta:
            exp = st.container(key=f"ayp_stage_container_{s_id}")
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
        ayp_advance_workflow_stage(WorkflowStage.PROCESSING)

        activity_logs = []
        pipeline_t0 = time.perf_counter()
        stage_start_times: dict[str, float] = {}
        current_stage_progress: dict[str, float] = {}

        def log_event(message: str) -> None:
            entry = f"[{time.strftime('%H:%M:%S')}] {message}"
            activity_logs.append(entry)
            console_placeholder.code("\n".join(activity_logs), language="bash")

        stage_weights = {
            "ingestion": (0.0, 0.20),
            "cleaning": (0.20, 0.40),
            "dqa": (0.40, 0.60),
            "analytics": (0.60, 0.80),
            "reporting": (0.80, 1.00),
        }

        def stage_callback(
            stage_id: str,
            status: str,
            pct: float,
            op: str,
            dur: float = 0.0,
        ) -> None:
            norm_p = pct / 100.0 if pct > 1.0 else pct
            norm_p = min(max(norm_p, 0.0), 1.0)

            # Overall progress calculation
            w_start, w_end = stage_weights.get(stage_id, (0.0, 1.0))
            overall_p = min(max(w_start + norm_p * (w_end - w_start), 0.0), 1.0)
            overall_elapsed = time.perf_counter() - pipeline_t0
            overall_m = overall_elapsed / 60.0
            time_str_ov = f"{overall_m:.2f} min ({overall_elapsed:.2f}s)" if overall_elapsed >= 60 else f"{overall_elapsed:.2f}s"
            pct_int = int(overall_p * 100)
            overall_progress_bar.progress(overall_p, text=f"Overall Pipeline Progress: {pct_int}% • ⏱️ {time_str_ov} • {op}")
            overall_status_text.markdown(f"**Overall Progress:** `{pct_int}%` • ⏱️ **{time_str_ov}** • {op}")

            if stage_id in stage_placeholders:
                p_info = stage_placeholders[stage_id]
                title = p_info["title"]
                header_slot = p_info["header"]
                bar_slot = p_info["bar"]
                details_slot = p_info["details"]

                if status == "running":
                    if stage_id not in stage_start_times:
                        stage_start_times[stage_id] = time.perf_counter()

                    prev_p = current_stage_progress.get(stage_id, 0.0)
                    target_p = norm_p

                    # Smooth animated glide from prev_p to target_p
                    substeps = max(2, int(abs(target_p - prev_p) * 15))
                    for step_idx in range(1, substeps + 1):
                        cur_p = prev_p + (target_p - prev_p) * (step_idx / substeps)
                        elapsed_s = time.perf_counter() - stage_start_times[stage_id]
                        time_str = f"{elapsed_s / 60.0:.2f} min ({elapsed_s:.2f}s)" if elapsed_s >= 60 else f"{elapsed_s:.2f}s"
                        bar_label = f"{int(cur_p * 100)}% • ⏱️ {time_str} • {op}"
                        bar_slot.progress(cur_p, text=bar_label)
                        time.sleep(0.02)

                    current_stage_progress[stage_id] = target_p
                    elapsed_s = time.perf_counter() - stage_start_times[stage_id]
                    time_str = f"{elapsed_s / 60.0:.2f} min ({elapsed_s:.2f}s)" if elapsed_s >= 60 else f"{elapsed_s:.2f}s"
                    pct_val = int(target_p * 100)
                    header_slot.markdown(f"**{title}** — :orange[IN PROGRESS] (`{pct_val}%`) • ⏱️ **{time_str}**")
                    details_slot.info(f"{op}")
                    log_event(f"[{stage_id.upper()}] IN PROGRESS ({pct_val}% | {time_str}): {op}")

                elif status == "completed":
                    current_stage_progress[stage_id] = 1.0
                    dur_s = float(dur) if dur > 0 else (time.perf_counter() - stage_start_times.get(stage_id, time.perf_counter()))
                    dur_m = dur_s / 60.0
                    dur_txt = f"⏱️ **{dur_m:.2f} min** ({dur_s:.2f}s)"
                    bar_label = f"100% COMPLETED • ⏱️ {dur_m:.2f} min ({dur_s:.2f}s)"
                    bar_slot.progress(1.0, text=bar_label)
                    header_slot.markdown(f"**{title}** — :green[COMPLETED] (`100%`) • {dur_txt}")
                    details_slot.success(f"{op} • {dur_txt}")
                    log_event(f"[{stage_id.upper()}] COMPLETED • {dur_txt}: {op}")

                elif status == "failed":
                    bar_slot.progress(norm_p, text=f"FAILED at {int(norm_p * 100)}%")
                    header_slot.markdown(f"**{title}** — :red[FAILED]")
                    details_slot.error(f"{op}")
                    log_event(f"[{stage_id.upper()}] FAILED: {op}")

        try:
            log_event("[PIPELINE] Initiating AYP automated analytical execution...")
            result = run_ayp_pipeline(
                int_tracker_source=int_bytes,
                int_tracker_name=int_name,
                ayplhiv_source=plhiv_bytes,
                ayplhiv_tracker_name=plhiv_name,
                population="AYP",
                period_mode="SEM",
                mask_identifiers=st.session_state.get("ayp_mask_identifiers", False),
                force_rerun=force_run,
                stage_callback=stage_callback,
            )

            # Store in session state
            st.session_state["ayp_pipeline_result"] = result
            st.session_state["ayp_stage_timings"] = result.stage_timings
            st.session_state["ayp_overall_progress"] = 100.0
            st.session_state["ayp_activity_logs"] = activity_logs

            # Update ribbons immediately with exact timings
            for s_id, p in stage_placeholders.items():
                dur_s = result.stage_timings.get(s_id, 0.0)
                dur_m = dur_s / 60.0
                final_txt = f"100% COMPLETED • ⏱️ {dur_m:.2f} min ({dur_s:.2f}s)"
                p["bar"].progress(1.0, text=final_txt)
                p["header"].markdown(f"**{p['title']}** — :green[COMPLETED] (`100%`) • ⏱️ **{dur_m:.2f} min** ({dur_s:.2f}s)")
                p["details"].caption(f"✓ Execution completed in **{dur_m:.2f} minutes** ({dur_s:.2f} seconds)")

            total_dur_calc = sum(result.stage_timings.values())
            total_mins = total_dur_calc / 60.0
            final_overall_txt = f"Overall Pipeline Progress: 100% COMPLETED ✅ • Total Time: {total_mins:.2f} min ({total_dur_calc:.2f}s)"
            overall_progress_bar.progress(1.0, text=final_overall_txt)
            overall_status_text.markdown(f"**Progress:** `100% COMPLETED` ✅ • Total Time: **{total_mins:.2f} min** ({total_dur_calc:.2f}s)")

            # Advance workflow stage
            ayp_advance_workflow_stage(WorkflowStage.PROCESSED)

            log_event(f"[PIPELINE] Execution successful in {total_dur_calc:.2f}s.")
            st.toast("🎉 AYP Pipeline Execution Complete!", icon="✅")
            st.rerun()

        except Exception as e:
            log_event(f"[FATAL] Unhandled execution exception: {e}")
            with stages_container:
                st.error(
                    f"**Processing Error:** {e}\n\nPlease verify that the uploaded tracker is not corrupted and conforms to the AYP template specifications.",
                    icon="❌",
                )
                with st.expander("🛠️ Technical Diagnostics", expanded=False):
                    st.code(traceback.format_exc(), language="text")

            err_col1, err_col2 = st.columns(2)
            with err_col1:
                if st.button("⬅️ Return to Upload & Replace Tracker", type="primary", use_container_width=True, key="ayp_err_upload_btn"):
                    ayp_advance_workflow_stage(WorkflowStage.EMPTY)
                    st.switch_page("AYP/ui/upload.py")
            with err_col2:
                if st.button("🔄 Retry Processing", use_container_width=True, key="ayp_err_retry_btn"):
                    st.rerun()
            return

    # 8. Render Processing Summary & Quality Gate
    current_stage = st.session_state.get("ayp_workflow_stage", WorkflowStage.EMPTY)
    result = st.session_state.get("ayp_pipeline_result")
    if result is not None and int_hash and getattr(result, "int_tracker_hash", "") and getattr(result, "int_tracker_hash", "") != int_hash:
        result = None

    if result is not None and current_stage not in (WorkflowStage.EMPTY, WorkflowStage.UPLOADED, WorkflowStage.PROCESSING):
        st.markdown("<div style='height: 16px;'></div>", unsafe_allow_html=True)
        st.subheader("🎉 Processing Summary & Quality Gate")
        st.caption("Consolidated analytical output statistics ready for supervisory data quality review.")

        total_exec_s = sum(result.stage_timings.values())
        total_exec_m = total_exec_s / 60.0

        with _section_container("sec_ayp_proc_cards"):
            m1, m2, m3, m4 = st.columns(4)
            m1.metric("Cohort Clients", f"{result.total_cohort:,}", help="Total registered AYP cohort clients.")
            m2.metric("Active PLHIV", f"{result.active_plhiv:,}", help="Known positive AYPLHIV clients active on care.")
            m3.metric(
                "DQA Exceptions",
                f"{result.total_dqa_exceptions:,}",
                delta=f"{result.critical_dqa_count} Critical" if result.critical_dqa_count > 0 else "Clean",
                delta_color="inverse" if result.critical_dqa_count > 0 else "normal",
                help="Data quality assurance exceptions found.",
            )
            m4.metric("Execution Duration", f"{total_exec_m:.2f} min", delta=f"{total_exec_s:.2f}s", help="Wall-clock execution duration across all 5 stages.")

        with st.expander("⏱️ Granular Stage Timings & Performance Breakdown", expanded=True):
            col_meta, col_chart = st.columns([1, 1])
            with col_meta:
                st.markdown("#### Stage Timings")
                stage_display_names = {
                    "ingestion": "Stage 1: Ingestion",
                    "cleaning": "Stage 2: Cleaning",
                    "dqa": "Stage 3: DQA Audit",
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

        # 9. Workflow Progression — Proceed to Data Quality Review
        with _section_container("next_section"):
            st.subheader("🏁 Next Workflow Step")
            st.caption("Pipeline execution complete. Proceed to supervisory Data Quality Assurance (DQA) review.")

            col_inf, col_btn = st.columns([2, 1])
            with col_inf:
                st.info("Next Stage: Review clinical exceptions, missing demographics, and validation rules in Data Quality.")
            with col_btn:
                if st.button("🛡️ Proceed to Data Quality Review ➡️", type="primary", use_container_width=True, key="ayp_goto_dqa_flow_btn"):
                    st.switch_page("AYP/ui/data_quality.py")

    # Standard KRCS Footer
    st.markdown(footer_html(), unsafe_allow_html=True)


render_ayp_processing()
