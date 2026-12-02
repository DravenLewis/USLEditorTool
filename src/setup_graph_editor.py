"""Install the optional Qt graph workspace into the repository-local tool directory."""

from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from app_paths import TOOLS_ROOT
subprocess.run(
    [
        sys.executable,
        "-m",
        "pip",
        "install",
        "--target",
        str(TOOLS_ROOT / "graph-ui"),
        "-r",
        str(Path(__file__).with_name("requirements-graph-editor.txt")),
    ],
    check=True,
)
print("Material Studio is ready. Launch: python USLEditor.py")
