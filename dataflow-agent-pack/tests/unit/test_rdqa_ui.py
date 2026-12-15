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
        app_src = Path(APP_PY).read_text(encoding="utf-8")
        assert "from launcher import main" in app_src
        src = (PROJECT_ROOT / "launcher.py").read_text(encoding="utf-8")
        assert "RDQA Sampling" in src
        assert "ui/rdqa_sampling.py" in src

    def test_reset_session_clears_rdqa_state(self):
        # ui/session.py must reset the rdqa bucket, widget keys, and disk snapshots on New Session.
        src = Path(ui_path("session.py")).read_text(encoding="utf-8")
        assert '"rdqa"' in src or "'rdqa'" in src
        assert "clear_all_snapshots" in src
        assert 'startswith("rdqa_")' in src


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
        """AGYW enabled; TCS/HRG/Commodities never presented."""
        at = AppTest.from_file(UI_RDQA, default_timeout=30)
        at.run()
        labels = " ".join(b.label for b in at.button).upper()
        assert "AGYW" in labels
        for excluded in ("TCS", "HRG", "COMMODIT"):
            assert excluded not in labels

    def test_agyw_button_enabled_and_opens_uploader(self):
        at = AppTest.from_file(UI_RDQA, default_timeout=30)
        at.run()
        agyw = [b for b in at.button if b.key == "rdqa_typ_AGYW"]
        assert agyw and not agyw[0].disabled
        agyw[0].click()
        at.run()
        assert not at.exception
        assert len(at.file_uploader) == 1
        assert at.file_uploader[0].key == "rdqa_dataset_upload"

    def test_independent_state_namespaced_and_reset(self):
        """rdqa_dataset state exists, is namespaced, and reset_session clears it."""
        src = Path(ui_path("session.py")).read_text(encoding="utf-8")
        assert '"rdqa_dataset"' in src
        # Reset must clear both buckets.
        assert src.count('st.session_state["rdqa') >= 2

    def test_rdqa_nav_section_above_reporting(self):
        """launcher.py (and app.py via delegation) declares an RDQA nav section before Reporting."""
        src = (PROJECT_ROOT / "launcher.py").read_text(encoding="utf-8")
        assert '"RDQA"' in src
        assert src.index('"RDQA"') < src.index('"Reporting"')
        assert "RDQA Sampling" in src
        assert "ui/rdqa_sampling.py" in src

    def test_rdqa_ungated_in_workflow_rules(self):
        """RDQA Sampling must not be workflow-stage gated or CSS-locked."""
        src = (PROJECT_ROOT / "launcher.py").read_text(encoding="utf-8")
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


class TestRdqaSequentialWorkflow:
    def _mock_result(self):
        from types import SimpleNamespace

        import pandas as pd

        rows = []
        for sc, pe, n in [("SubA", "Alice", 20), ("SubB", "Bob", 15)]:
            for i in range(n):
                rows.append({
                    "kp_vp_unique_identifier_code": f"U{sc}{i:03d}",
                    "Sub-County": sc,
                    "Peer Educator": pe,
                    "hts_q1": 1 if i % 2 == 0 else 0,
                    "hts_q2": 0,
                })
        df = pd.DataFrame(rows)
        return SimpleNamespace(
            cleaned_register=df,
            population="TG",
            period_mode="SEM",
            input_file_name="TG_Test.xlsx",
            input_file_hash="testhash123456",
            total_cohort=len(df),
            total_dqa_exceptions=0,
            critical_dqa_count=0,
        )

    def test_sequential_unlock_and_no_rdqa_record_id_exposed(self, tmp_path, monkeypatch):
        from rdqa import persistence as _pers

        monkeypatch.setattr(_pers, "RDQA_STORE_ROOT", tmp_path / "rdqa_store")
        at = AppTest.from_file(UI_RDQA, default_timeout=30)
        at.session_state["rdqa_dataset"] = {
            "typology": "TG",
            "result": self._mock_result(),
            "file_name": "TG_Test.xlsx",
            "file_hash": "testhash123456",
        }
        at.run()
        assert not at.exception

        # Before generation: Generate Stratified Sample present, Reject & Calc hidden
        btn_keys = {b.key for b in at.button}
        assert "rdqa_generate" in btn_keys
        assert "rdqa_manual_btn" not in btn_keys
        assert "rdqa_calc" not in btn_keys
        assert "rdqa_calc_locked" not in btn_keys
        # Random seed is internal only — no user-facing seed input
        assert all(n.key != "rdqa_seed" for n in at.number_input)
        assert isinstance(at.session_state["rdqa"]["seed"], int)
        # No PE table before generation
        assert len(at.dataframe) == 0

        # Click Generate Stratified Sample
        at.button(key="rdqa_generate").click()
        at.run()
        assert not at.exception
        btn_keys = {b.key for b in at.button}
        assert "rdqa_confirm" in btn_keys
        assert "rdqa_manual_btn" in btn_keys
        # PE table shown with Subcounty, Peer Educator, Sampled Peers; no _rdqa_record_id
        for df_el in at.dataframe:
            assert "_rdqa_record_id" not in df_el.value.columns
        md_all = "\n".join(m.value for m in at.markdown)
        assert "Subcounty" in md_all
        assert "Peer Educator" in md_all
        assert "Sampled Peers" in md_all
        assert "_rdqa_record_id" not in md_all

        # Approve sample -> unlocks Indicator Calculation
        at.button(key="rdqa_confirm").click()
        at.run()
        assert not at.exception
        btn_keys = {b.key for b in at.button}
        assert "rdqa_calc" in btn_keys
        for df_el in at.dataframe:
            assert "_rdqa_record_id" not in df_el.value.columns

        # Regenerating sample invalidates downstream locked state & indicators
        at.button(key="rdqa_generate").click()
        at.run()
        assert not at.exception
        assert at.session_state["rdqa"]["locked"] is None
        assert at.session_state["rdqa"]["indicator_rows"] == []

        # Reject -> opens manual verification with Subcounty Pivot Table pre-checked
        at.button(key="rdqa_manual_btn").click()
        at.run()
        assert not at.exception
        assert at.session_state["rdqa"]["mode"] == "manual"
        assert any(r.key == "rdqa_manual_view" for r in at.radio)
        assert any(b.key == "rdqa_apply_subcounty_pivot" for b in at.button)
