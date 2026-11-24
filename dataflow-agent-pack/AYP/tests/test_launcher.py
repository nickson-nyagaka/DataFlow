"""AppTest smoke tests for launcher.py gateway and module isolation."""

from pathlib import Path
from streamlit.testing.v1 import AppTest
from core.workflow_manager import WorkflowStage

LAUNCHER_PATH = str(Path(__file__).resolve().parent.parent.parent / "launcher.py")


def test_launcher_chooser_boot():
    at = AppTest.from_file(LAUNCHER_PATH, default_timeout=30)
    at.run()
    assert not at.exception, f"Launcher boot exceptions: {at.exception}"
    assert at.session_state["active_module"] is None
    # Both launch buttons exist on screen
    assert len(at.button) >= 2


def test_launcher_select_ayp_and_switch():
    at = AppTest.from_file(LAUNCHER_PATH, default_timeout=30)
    at.run()
    # Click Launch AYP button (key="btn_launch_ayp")
    at.button(key="btn_launch_ayp").click().run()
    assert at.session_state["active_module"] == "AYP"
    assert "ayp_workflow_stage" in at.session_state
    assert at.session_state["ayp_workflow_stage"] == WorkflowStage.EMPTY

    # Switch module confirmation
    at.button(key="ayp_btn_switch_module").click().run()
    assert at.session_state.get("ayp_confirm_switch_module") is True

    # Confirm switch
    at.button(key="ayp_btn_confirm_switch").click().run()
    assert at.session_state["active_module"] is None


def test_launcher_select_kp():
    at = AppTest.from_file(LAUNCHER_PATH, default_timeout=30)
    at.run()
    # Click Launch KP button (key="btn_launch_kp")
    at.button(key="btn_launch_kp").click().run()
    assert at.session_state["active_module"] == "KP"
    assert "workflow_stage" in at.session_state
