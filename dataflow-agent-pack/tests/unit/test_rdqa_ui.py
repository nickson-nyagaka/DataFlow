"""UI-level tests for the RDQA page (Phase 1C workflow coverage).

Covers: access gating, empty-state render, session-state reset, and that the
page is registered in navigation/workflow maps. Deep interaction tests live in
the engine unit tests (tests/unit/test_rdqa_*.py).
"""

from __future__ import annotations

from pathlib import Path

from streamlit.testing.v1 import AppTest

from core.workflow_manager import PAGE_SCRIPT_PATHS
from ui.session import get_active_pipeline_result  # noqa: F401 - sanity import

PROJECT_ROOT = Path(__file__).resolve().parents[2]
UI_RDQA = str(PROJECT_ROOT / "ui" / "rdqa_sampling.py")
APP_PY = str(PROJECT_ROOT / "app.py")


def ui_path(filename: str) -> str:
    return str(PROJECT_ROOT / "ui" / filename)


class TestRdqaRegistration:
    def test_page_registered_in_script_map(self):
        assert PAGE_SCRIPT_PATHS["RDQA Sampling"] == "ui/rdqa_sampling.py"

    def test_page_independent_of_workflow_stage(self):
        # RDQA Sampling is an independent workflow — accessible at any stage.
        from core.workflow_manager import WorkflowStage, can_access_page

        assert can_access_page("RDQA Sampling", WorkflowStage.EMPTY) is True
        assert can_access_page("RDQA Sampling", WorkflowStage.PROCESSED) is True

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
        """Page renders onboarding (typology selection) with no session state."""
        at = AppTest.from_file(UI_RDQA, default_timeout=30)
        at.run()
        assert not at.exception
        keys = {b.key for b in at.button}
        assert "rdqa_typ_FSW" in keys
        assert "rdqa_typ_MSM" in keys
        assert "rdqa_typ_PWID" in keys
        assert "rdqa_typ_FFX" in keys
        assert "rdqa_typ_TRUCKERS" in keys
        # No upload widget before typology selection.
        assert len(at.file_uploader) == 0

    def test_typology_before_upload(self):
        """Selecting a typology reveals the dataset uploader."""
        at = AppTest.from_file(UI_RDQA, default_timeout=30)
        at.run()
        at.button(key="rdqa_typ_FSW").click()
        at.run()
        assert not at.exception
        assert len(at.file_uploader) == 1
        assert at.file_uploader[0].key == "rdqa_dataset_upload"

    def test_excluded_typologies_not_offered(self):
        """AGYW blocked; TCS/HRG/Commodities never presented."""
        at = AppTest.from_file(UI_RDQA, default_timeout=30)
        at.run()
        labels = " ".join(b.label for b in at.button).upper()
        assert "AGYW" in labels  # shown but disabled
        for excluded in ("TCS", "HRG", "COMMODIT"):
            assert excluded not in labels

    def test_agyw_button_disabled(self):
        at = AppTest.from_file(UI_RDQA, default_timeout=30)
        at.run()
        agyw = [b for b in at.button if "AGYW" in b.label]
        assert agyw and agyw[0].disabled

    def test_independent_state_namespaced_and_reset(self):
        """rdqa_dataset state exists, is namespaced, and reset_session clears it."""
        src = Path(ui_path("session.py")).read_text(encoding="utf-8")
        assert '"rdqa_dataset"' in src
        # Reset must clear both buckets.
        assert src.count('st.session_state["rdqa') >= 2

    def test_rdqa_nav_section_above_reporting(self):
        """app.py declares an RDQA nav section before the Reporting section."""
        src = Path(APP_PY).read_text(encoding="utf-8")
        assert '"RDQA"' in src
        assert src.index('"RDQA"') < src.index('"Reporting"')
        assert "RDQA Sampling" in src
        assert "ui/rdqa_sampling.py" in src

    def test_rdqa_ungated_in_workflow_rules(self):
        """RDQA Sampling must not be workflow-stage gated or CSS-locked."""
        src = Path(APP_PY).read_text(encoding="utf-8")
        rules_block = src[src.index("workflow_page_rules"):]
        assert '("RDQA Sampling", "rdqa")' not in rules_block

    def test_launcher_offers_rdqa_module(self):
        """launcher.py root page shows an RDQA launch card above Reporting nav."""
        launcher = PROJECT_ROOT / "launcher.py"
        at = AppTest.from_file(str(launcher), default_timeout=60)
        at.run()
        assert not at.exception
        assert any("RDQA" in b.label for b in at.button)

    def test_launcher_rdqa_module_renders_typologies(self):
        """Launching the RDQA module shows typology selection, no exceptions."""
        launcher = PROJECT_ROOT / "launcher.py"
        at = AppTest.from_file(str(launcher), default_timeout=60)
        at.run()
        btn = next(b for b in at.button if "RDQA" in b.label)
        btn.click()
        at.run()
        assert not at.exception
        assert at.session_state.get("active_module") == "RDQA"
        keys = {b.key for b in at.button}
        for t in ("rdqa_typ_FSW", "rdqa_typ_MSM", "rdqa_typ_PWID",
                  "rdqa_typ_TG", "rdqa_typ_FFX", "rdqa_typ_TRUCKERS"):
            assert t in keys

    def test_app_bootstrap_still_clean(self):
        """app.py navigation render unaffected by the new page entry."""
        at = AppTest.from_file(APP_PY, default_timeout=30)
        at.run()
        assert not at.exception
