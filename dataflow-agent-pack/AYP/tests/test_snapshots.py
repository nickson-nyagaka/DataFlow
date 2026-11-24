"""Signature Snapshot Test for Shared Allow-Listed Helpers.

Guarantees that public interfaces of shared helpers remain stable.
"""

import inspect
from core.workflow_manager import WorkflowStage
from ui.theme import (
    badge_html,
    card_container,
    escape_text,
    footer_html,
    hero_html,
    inject_theme,
    metric_card_accent_css,
    pill_html,
    section_container,
)
from analytics.visualizations.theme import apply_chart_theme


def test_shared_signatures():
    # 1. inject_theme
    sig = inspect.signature(inject_theme)
    assert "extra_css" in sig.parameters

    # 2. section_container & card_container
    sig_sec = inspect.signature(section_container)
    assert "key" in sig_sec.parameters

    sig_card = inspect.signature(card_container)
    assert "key" in sig_card.parameters

    # 3. hero_html
    sig_hero = inspect.signature(hero_html)
    for p in ["title", "subtitle", "badges", "eyebrow"]:
        assert p in sig_hero.parameters

    # 4. apply_chart_theme
    sig_chart = inspect.signature(apply_chart_theme)
    assert "fig" in sig_chart.parameters

    # 5. WorkflowStage enum members
    assert hasattr(WorkflowStage, "EMPTY")
    assert hasattr(WorkflowStage, "UPLOADED")
    assert hasattr(WorkflowStage, "PROCESSED")
    assert hasattr(WorkflowStage, "COMPLETED")
