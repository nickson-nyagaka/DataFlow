"""UI-level tests for the RDQA page (Phase 1C workflow coverage).

Covers: access gating, empty-state render, session-state reset, and that the
page is registered in navigation/workflow maps. Deep interaction tests live in
the engine unit tests (tests/unit/test_rdqa_*.py).
"""

from __future__ import annotations

from pathlib import Path

from streamlit.testing.v1 import AppTest

from core.workflow_manager import (
    PAGE_SCRIPT_PATHS,
    get_required_preceding_stage,
)
from ui.session import check_page_access

PROJECT_ROOT = Path(__file__).resolve().parents[2]
UI_RDQA = str(PROJECT_ROOT / "ui" / "rdqa_sampling.py")
APP_PY = str(PROJECT_ROOT / "app.py")


def ui_path(filename: str) -> str:
    return str(PROJECT_ROOT / "ui" / filename)


class TestRdqaRegistration:
    def test_page_registered_in_script_map(self):
        assert PAGE_SCRIPT_PATHS["RDQA Sampling"] == "ui/rdqa_sampling.py"

    def test_page_gated_at_processed_stage(self):
        # Without a processed pipeline result, access must be denied.
        assert check_page_access("RDQA Sampling") is False
        assert get_required_preceding_stage("RDQA Sampling") == "Data Quality review"

    def test_app_navigation_includes_rdqa(self):
        src = Path(APP_PY).read_text(encoding="utf-8")
        assert "RDQA Sampling" in src
        assert "ui/rdqa_sampling.py" in src

    def test_reset_session_clears_rdqa_state(self):
        # ui/session.py must reset the rdqa bucket on New Session.
        src = Path(ui_path("session.py")).read_text(encoding="utf-8")
        assert '"rdqa"' in src or "'rdqa'" in src


class TestRdqaPageRender:
    def test_rdqa_page_empty_state(self):
        """Page renders cleanly with no session state; access guard warns."""
        at = AppTest.from_file(UI_RDQA, default_timeout=30)
        at.run()
        assert not at.exception
        assert any(
            "locked" in w.value.lower() or "no processed" in w.value.lower()
            for w in at.warning
        )

    def test_app_bootstrap_still_clean(self):
        """app.py navigation render unaffected by the new page entry."""
        at = AppTest.from_file(APP_PY, default_timeout=30)
        at.run()
        assert not at.exception
