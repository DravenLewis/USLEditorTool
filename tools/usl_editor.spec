# Windows x64 portable application. Invoked by package_usl_editor.py after staging Core.
import os
from pathlib import Path

root = Path(SPECPATH).parent
stage = Path(os.environ["IGNIS_EDITOR_PACKAGE_STAGE"])
standalone = root / "src"
qt = Path(os.environ["USL_EDITOR_QT_DIR"])

a = Analysis(
    [str(standalone / "frozen_entry.py")],
    pathex=[str(standalone), str(qt)],
    binaries=[
        (str(path), str(path.relative_to(stage).parent))
        for path in stage.rglob("*")
        if path.suffix.lower() in (".exe", ".dll")
    ],
    datas=[
        (str(stage / "res"), "res"),
        (str(root / "assets/icon.png"), "."),
        (str(root / "tools/cook_shaders.py"), "tools"),
        (str(root / "language"), "language"),
        (str(stage / "licenses"), "licenses"),
    ],
    hiddenimports=[],
    hookspath=[],
    runtime_hooks=[],
    excludes=["tkinter", "unittest", "numpy", "PIL"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="USLEditor",
    debug=False,
    strip=False,
    upx=False,
    console=False,
    icon=str(stage / "USLEditor.ico"),
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False,
               name=os.environ.get("IGNIS_EDITOR_PACKAGE_NAME", "USLEditor"))
