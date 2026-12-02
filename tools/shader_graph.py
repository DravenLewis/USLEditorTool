"""Compatibility launcher for src."""

from pathlib import Path
import runpy

_target = (
    Path(__file__).resolve().parents[1] / "src/shader_graph.py"
)
if __name__ == "__main__":
    runpy.run_path(str(_target), run_name="__main__")
else:
    globals().update(runpy.run_path(str(_target), run_name="shader_graph"))
