"""Compatibility entry point; implementation lives in src."""

from pathlib import Path
import runpy

globals().update(
    runpy.run_path(
        str(
            Path(__file__).resolve().parents[1]
            / "src/setup_graph_editor.py"
        ),
        run_name="setup_graph_editor",
    )
)
