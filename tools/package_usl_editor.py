"""Build and verify a portable Windows USL Editor; the result needs no Python install.

Usage: python tools/package_usl_editor.py --build-dir build/Release
"""

import argparse
import importlib.metadata
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
CONFIG_FILE = ROOT / ".tools/engine.json"
CONFIG = json.loads(CONFIG_FILE.read_text()) if CONFIG_FILE.is_file() else {}
ENGINE = Path(CONFIG.get("engine_root", ROOT.parent / "Ignis"))
ENGINE_TOOLS = Path(CONFIG.get("tools_root", ENGINE / ".tools"))
PACKAGER = ENGINE_TOOLS / "editor-packager"
QT = ENGINE_TOOLS / "graph-ui"


def run(command, **kwargs):
    subprocess.run([str(item) for item in command], check=True, **kwargs)


def reset_directory(path, parent):
    # These are generated assets only. Never remove a caller-selected build directory.
    path, parent = path.resolve(), parent.resolve()
    if path == parent or not path.is_relative_to(parent):
        raise ValueError(f"Refusing to remove {path}; expected a child of {parent}")
    if path.exists():
        shutil.rmtree(path)
    path.mkdir(parents=True)


def copy(source, stage, relative):
    target = stage / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, target)


def ensure_tools():
    sys.path.insert(0, str(PACKAGER))
    try:
        ready = importlib.metadata.version("pyinstaller") == "6.22.3"
    except importlib.metadata.PackageNotFoundError:
        ready = False
    if not ready:
        run(
            [
                sys.executable,
                "-m",
                "pip",
                "install",
                "--upgrade",
                "--target",
                PACKAGER,
                "-r",
                ROOT / "tools/requirements-editor-package.txt",
            ]
        )
    if not (QT / "PySide6/QtWidgets.pyd").is_file():
        run([sys.executable, ROOT / "tools/setup_graph_editor.py"])


def stage_assets(build, stage, compiler_build):
    shutil.copytree(ROOT / "assets/res", stage / "res", dirs_exist_ok=True)
    shutil.copytree(build / "res", stage / "res", dirs_exist_ok=True)
    for name in (
        "IgnisViewport.dll",
        "IgnisRuntime.exe",
        "SDL3.dll",
        "libgcc_s_seh-1.dll",
        "libstdc++-6.dll",
        "libwinpthread-1.dll",
    ):
        copy(build / name, stage, name)
    copy(compiler_build / "uslc.exe", stage, "lib/usl/uslc.exe")
    copy(
        compiler_build / "libUSLBackendHLSL.dll", stage, "lib/usl/libUSLBackendHLSL.dll"
    )
    for name in ("dxc.exe", "dxcompiler.dll", "dxil.dll"):
        copy(ENGINE_TOOLS / "dxc/bin/x64" / name, stage, ".tools/dxc/bin/x64/" + name)
    copy(
        ENGINE_TOOLS / "spirv-cross-local-build/spirv-cross.exe",
        stage,
        ".tools/spirv-cross-local-build/spirv-cross.exe",
    )
    # Optional release Agility runtime; the development validation layer is excluded.
    if (build / "D3D12/D3D12Core.dll").is_file():
        copy(build / "D3D12/D3D12Core.dll", stage, "D3D12/D3D12Core.dll")

    licenses = stage / "licenses"
    licenses.mkdir()
    notices = [
        (Path(sys.base_prefix) / "LICENSE.txt", "Python.txt"),
        (ENGINE / "lib/SDL3/LICENSE.txt", "SDL3.txt"),
        (ENGINE / "lib/dearimgui/LICENSE.txt", "DearImGui.txt"),
        (ENGINE / "lib/glm/copying.txt", "GLM.txt"),
        (ROOT / "assets/res/usl/nodes/LICENSE.webgl-noise.txt", "webgl-noise.txt"),
        (ENGINE_TOOLS / "spirv-cross-source/LICENSE", "SPIRV-Cross.txt"),
        (ENGINE_TOOLS / "JoltPhysics-5.3.0/LICENSE", "JoltPhysics.txt"),
    ]
    notices.extend(
        (path, "DXC/" + path.name) for path in (ENGINE_TOOLS / "dxc").glob("LICENSE*")
    )
    for source, target in notices:
        if source.is_file():
            copy(source, stage, "licenses/" + target)
    for folder in QT.glob("*.dist-info/licenses"):
        shutil.copytree(folder, licenses / folder.parent.name, dirs_exist_ok=True)

    # ICO supports PNG payloads. Reuse Qt to resize the existing logo, keeping
    # packaging independent of globally installed image libraries.
    sys.path.insert(0, str(QT))
    from PySide6.QtCore import QByteArray, QBuffer, QIODevice, Qt
    from PySide6.QtGui import QImage

    icon = QImage(str(ROOT / "assets/icon.png"))
    if icon.isNull():
        raise RuntimeError("Cannot read the application icon")
    sizes = [16, 24, 32, 48, 64, 128, 256]
    entries, images = [], []
    offset = 6 + 16 * len(sizes)
    for size in sizes:
        image = icon.scaled(
            size,
            size,
            Qt.AspectRatioMode.IgnoreAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        data = QByteArray()
        buffer = QBuffer(data)
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        if not image.save(buffer, "PNG"):
            raise RuntimeError("Cannot encode the application icon")
        payload = bytes(data)
        entries.append(
            struct.pack(
                "<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(payload), offset
            )
        )
        images.append(payload)
        offset += len(payload)
    (stage / "USLEditor.ico").write_bytes(
        struct.pack("<HHH", 0, 1, len(sizes)) + b"".join(entries + images)
    )


def verify_bundle(bundle, build):
    # Relocate the entire application and remove Python, MinGW and repo tools from
    # PATH. Testing only beside the build can conceal missing DLLs and source paths.
    reports = build / "artifacts/package"
    reports.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="Ignis portable editor ") as temporary:
        location = Path(temporary)
        relocated = location / "USLEditor"
        shutil.copytree(bundle, relocated)
        env = os.environ.copy()
        windows = Path(env.get("SystemRoot", "C:/Windows"))
        env["PATH"] = os.pathsep.join([str(windows / "System32"), str(windows)])
        env["LOCALAPPDATA"] = str(location / "User data")
        for key in list(env):
            if key.upper().startswith(("PYTHON", "PYSIDE", "QT_", "QML_", "_PYI")):
                env.pop(key)
        configuration = (build / "CMakeCache.txt").read_text()
        backends = [
            backend
            for backend in ("OpenGL", "Vulkan", "D3D12")
            if f"IGNIS_{backend.upper()}:BOOL=ON" in configuration
        ]
        if not backends:
            raise RuntimeError("No configured graphics backends to verify")
        for backend in backends:
            report = reports / (backend + ".json")
            report.unlink(missing_ok=True)
            result = subprocess.run(
                [
                    str(relocated / "USLEditor.exe"),
                    "--package-smoke-test",
                    str(report),
                    "--backend",
                    backend,
                ],
                cwd=location,
                env=env,
                timeout=150,
            )
            if not report.is_file():
                raise RuntimeError(
                    f"{backend}: packaged editor exited {result.returncode} without a report"
                )
            evidence = json.loads(report.read_text(encoding="utf-8"))
            if (
                result.returncode
                or not evidence.get("ok")
                or not evidence.get("frozen")
            ):
                raise RuntimeError(json.dumps(evidence, indent=2))
            print(
                f"{backend}: relocated EXE saved/discovered custom nodes, checked source, rendered Core material/post and retained the last working shader",
                flush=True,
            )
        log = location / "User data/Ignis/USLEditor/editor.log"
        if log.exists():
            shutil.copy2(log, reports / "editor.log")


def main():
    global ENGINE, ENGINE_TOOLS, PACKAGER, QT
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine-root", type=Path, default=ENGINE)
    parser.add_argument("--build-dir", type=Path)
    parser.add_argument("--compiler-build", type=Path, default=ROOT / "build/compiler")
    parser.add_argument(
        "--output-dir",
        type=Path,
        help="Portable application folder; defaults to <engine-root>/tools/usleditor",
    )
    parser.add_argument(
        "--skip-build",
        action="store_true",
        help="Use existing native binaries and cooked resources",
    )
    parser.add_argument(
        "--skip-verify", action="store_true", help="Skip the GPU integration checks"
    )
    args = parser.parse_args()
    ENGINE = args.engine_root.resolve()
    ENGINE_TOOLS = ENGINE / ".tools"
    PACKAGER, QT = ENGINE_TOOLS / "editor-packager", ENGINE_TOOLS / "graph-ui"
    if sys.platform != "win32" or sys.maxsize <= 2**32:
        parser.error("Build the Windows x64 package using 64-bit Python on Windows")
    build = (args.build_dir or ENGINE / "build/Release").resolve()
    compiler_build = args.compiler_build.resolve()
    bundle = args.output_dir.resolve() if args.output_dir else ENGINE / "tools/usleditor"
    if bundle == build or bundle == ROOT or not bundle.name:
        parser.error("Choose a separate portable application folder")
    if bundle.exists() and not (bundle / "USLEditor.exe").is_file():
        parser.error(
            "Refusing to replace an existing folder that is not a USL Editor package"
        )
    if not (build / "CMakeCache.txt").is_file():
        parser.error(f"Configure a Release CMake build first: {build}")
    ensure_tools()
    cmake = shutil.which("cmake")
    if not cmake:
        for line in (build / "CMakeCache.txt").read_text().splitlines():
            if line.startswith("CMAKE_COMMAND:INTERNAL="):
                cmake = line.split("=", 1)[1]
                break
    cmake = cmake or "cmake"
    # The editor owns its compiler dependency; do not silently package the
    # consuming engine's potentially different USL version.
    if not (ROOT / "lib/usl/CMakeLists.txt").is_file():
        parser.error("Initialize the compiler: git submodule update --init --recursive")
    run([cmake, "-S", ROOT / "lib/usl", "-B", compiler_build, "-G", "Ninja", "-DCMAKE_BUILD_TYPE=Release", "-DUSL_BUILD_TESTS=OFF"])
    run([cmake, "--build", compiler_build, "--target", "uslc", "USLBackendHLSL"])
    if not args.skip_build:
        run([cmake, "-S", ENGINE, "-B", build, "-DIGNIS_USL_EDITOR_SOURCE=" + str(ROOT)])
        run(
            [
                cmake or "cmake",
                "--build",
                build,
                "--target",
                "IgnisViewport",
                "IgnisRuntime",
                "uslc",
                "USLBackendHLSL",
            ]
        )
    work = build / "editor-package-work"
    stage = work / "assets"
    reset_directory(stage, build)
    stage_assets(build, stage, compiler_build)
    env = os.environ.copy()
    env["PYTHONPATH"] = os.pathsep.join([str(PACKAGER), str(QT)])
    env["IGNIS_EDITOR_PACKAGE_STAGE"] = str(stage)
    env["IGNIS_EDITOR_PACKAGE_NAME"] = bundle.name
    env["USL_EDITOR_QT_DIR"] = str(QT)
    run(
        [
            sys.executable,
            "-m",
            "PyInstaller",
            "--noconfirm",
            "--distpath",
            bundle.parent,
            "--workpath",
            work / "freeze",
            ROOT / "tools/usl_editor.spec",
        ],
        env=env,
        cwd=ROOT,
    )
    if (stage / "D3D12/D3D12Core.dll").is_file():
        copy(stage / "D3D12/D3D12Core.dll", bundle, "D3D12/D3D12Core.dll")
    (bundle / "Read me.txt").write_text(
        "Ignis USL Editor (Windows x64)\n\n"
        "Double-click USLEditor.exe. Python is included.\n"
        "Keep USLEditor.exe and _internal together; move or copy this entire folder.\n"
        "Open .material or .usl documents from File > Open.\n"
        "Create reusable nodes in USL code > New > Custom node; Ctrl+S adds them to Custom/.\n"
        "Custom nodes: %LOCALAPPDATA%\\Ignis\\USLEditor\\custom (kept across app upgrades).\n"
        "Settings, shader caches and editor.log: %LOCALAPPDATA%\\Ignis\\USLEditor\n"
        "Third-party notices are in _internal\\licenses.\n",
        encoding="utf-8",
    )
    if not args.skip_verify:
        verify_bundle(bundle, build)
    archive = shutil.make_archive(
        str(bundle.parent / (bundle.name + "-Windows-x64")),
        "zip",
        bundle.parent,
        bundle.name,
    )
    print(f"Ready: {bundle / 'USLEditor.exe'}\nPortable ZIP: {archive}", flush=True)


if __name__ == "__main__":
    main()
