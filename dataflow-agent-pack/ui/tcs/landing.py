"""TCS (Treatment Care and Support) landing page — National Review vs Regional Review."""

from __future__ import annotations

import streamlit as st

from ui.theme import card_container, footer_html, hero_html, inject_theme, section_container


def render_tcs_landing() -> None:
    inject_theme()

    st.markdown(
        hero_html(
            title="Treatment Care and Support (TCS)",
            subtitle="HIV Defaulter Tracing, Returned-to-Care (RTBC), and Dynamic Latest-Month PLHIV Retention Analytics",
            eyebrow="TREATMENT CARE AND SUPPORT MODULE",
            badges=[
                ("🏥 Kenya Red Cross Society", "red"),
                ("📅 Excel-Date Period Detection", "green"),
                ("📈 Dynamic Latest-Month Retention", "charcoal"),
                ("🔄 National & Regional Workflows", "green"),
            ],
        ),
        unsafe_allow_html=True,
    )

    with section_container("sec_tcs_workflow_chooser"):
        st.subheader("Select TCS Review Workflow")
        st.caption("Choose National Review for a single consolidated workbook, or Regional Review to consolidate multiple SR submissions.")

        col_nat, col_reg = st.columns(2, gap="medium")

        with col_nat:
            with card_container("card_tcs_national"):
                st.markdown(
                    """
                    <div class="df-gateway-card-body" style="min-height: 260px;">
                        <div class="df-gateway-card-title">🇰🇪 National Review</div>
                        <p class="df-gateway-card-sub"><strong>Single Consolidated TCS Workbook</strong></p>
                        <ul class="df-gateway-card-list">
                            <li>Upload a TCS workbook (<code>.xlsb</code> / <code>.xlsx</code>) and auto-detect Excel month-date headers.</li>
                            <li>Select <strong>January–June</strong> or <strong>July–December</strong> with year derived from actual workbook dates.</li>
                            <li>Applies exact <code>ConsolidatedTCS.ipynb</code> cleaning, DQA date checks, and <code>summary_table</code> rules.</li>
                            <li>Exports <code>TCS Summary_&lt;period&gt;.xlsx</code> and cleaned dataset (<code>DD/MM/YYYY</code>).</li>
                        </ul>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
                if st.button(
                    "Open National Review ➡️",
                    type="primary",
                    use_container_width=True,
                    key="btn_tcs_open_national",
                ):
                    st.switch_page("ui/tcs/national_review.py")

        with col_reg:
            with card_container("card_tcs_regional"):
                st.markdown(
                    """
                    <div class="df-gateway-card-body" style="min-height: 260px;">
                        <div class="df-gateway-card-title">🌍 Regional Review (Multi-SR Consolidation)</div>
                        <p class="df-gateway-card-sub"><strong>Consolidate Multiple SR TCS Submissions</strong></p>
                        <ul class="df-gateway-card-list">
                            <li>Select Region (<code>COR</code>, <code>LER</code>, <code>NRR</code>, <code>NER</code>, <code>WKR</code>) — auto-populated onto SR files lacking a Region column.</li>
                            <li>Upload multiple SR trackers with independent per-SR validation and all-or-nothing gating.</li>
                            <li>Drops duplicate CCC + DOB records, flags CCC/DOB conflicts, and reconciles every SR.</li>
                            <li>Runs the shared TCS engine to generate <code>TCS Summary_&lt;period&gt;.xlsx</code>.</li>
                        </ul>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
                if st.button(
                    "Open Regional Review ➡️",
                    type="primary",
                    use_container_width=True,
                    key="btn_tcs_open_regional",
                ):
                    st.switch_page("ui/tcs/regional_review.py")

    st.markdown(footer_html(), unsafe_allow_html=True)


render_tcs_landing()
