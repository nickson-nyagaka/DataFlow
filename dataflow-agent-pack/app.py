"""DATAFLOW — Main Application Entrypoint.

Delegates directly to launcher.py (the DATAFLOW Multi-Module Gateway) so
deployments configured with Main file path = dataflow-agent-pack/app.py
(such as Streamlit Community Cloud) launch on the Multi-Module Gateway
screen (Key Populations, AYP/AGYW, RDQA Sampling, Power BI Dashboard).
"""

from __future__ import annotations

import runpy
from pathlib import Path

runpy.run_path(
    str(Path(__file__).resolve().with_name("launcher.py")),
    run_name="__main__",
)
