"""Project, asset and native-runtime locations for source and portable launches."""

import json
import os
from pathlib import Path
import sys

FROZEN = getattr(sys, "frozen", False)
PROJECT_ROOT = Path(sys._MEIPASS) if FROZEN else Path(__file__).resolve().parents[1]
_configuration = PROJECT_ROOT / ".tools/engine.json"
CONFIG = json.loads(_configuration.read_text()) if not FROZEN and _configuration.is_file() else {}
ROOT = PROJECT_ROOT if FROZEN else PROJECT_ROOT / "assets"
LANGUAGE_ROOT = PROJECT_ROOT / "language"
TOOLS_ROOT = PROJECT_ROOT / ".tools" if FROZEN else Path(os.environ.get("USL_EDITOR_TOOLS_ROOT") or CONFIG.get("tools_root") or PROJECT_ROOT / ".tools")
COOKER = PROJECT_ROOT / "tools/cook_shaders.py"
DEFAULT_BUILD = ROOT if FROZEN else Path(os.environ.get("USL_EDITOR_BUILD_DIR") or CONFIG.get("build_dir") or PROJECT_ROOT / "build/native")


def compiler_executable(build):
    name = "uslc.exe" if sys.platform == "win32" else "uslc"
    if FROZEN:
        return ROOT / "lib/usl" / name
    compiler_build = Path(os.environ.get("USL_EDITOR_COMPILER_BUILD") or PROJECT_ROOT / "build/compiler")
    candidates = [compiler_build / name, Path(build) / "lib/usl" / name, Path(build) / name]
    return next((path for path in candidates if path.is_file()), candidates[0])


def user_directory():
    base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local"))
    path = base / "Ignis/USLEditor"
    path.mkdir(parents=True, exist_ok=True)
    return path


def settings_file():
    return (
        user_directory() / "settings.ini"
        if FROZEN
        else PROJECT_ROOT / ".tools/graph-studio-v2.ini"
    )


def preview_directory(build):
    return (
        user_directory() / "Cache/previews"
        if FROZEN
        else Path(build).resolve() / "artifacts/graph-studio"
    )


def custom_directory():
    path = user_directory() / "custom" if FROZEN else PROJECT_ROOT / "custom"
    path.mkdir(parents=True, exist_ok=True)
    return path
