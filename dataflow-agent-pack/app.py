"""DATAFLOW — Main Application Entrypoint.

Delegates directly to launcher.main() (the DATAFLOW Multi-Module Gateway)
using a standard thread-safe import so Streamlit Community Cloud deployments
configured with Main file path = dataflow-agent-pack/app.py launch cleanly
on the Multi-Module Gateway without runpy/sys.modules race conditions.
"""

from __future__ import annotations

from launcher import main

main()
