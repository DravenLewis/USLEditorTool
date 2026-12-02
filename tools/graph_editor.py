"""Compatibility entry point; implementation lives in src."""

from pathlib import Path
import runpy

globals().update(
    runpy.run_path(
        str(
            Path(__file__).resolve().parents[1]
            / "src/graph_editor.py"
        ),
        run_name="graph_editor",
    )
)
