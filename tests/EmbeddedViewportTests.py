"""Exercise the in-process Core viewport, real scene post passes and last-good shader reloads."""

import argparse
from pathlib import Path
import statistics
import sys
from unittest.mock import patch
import time

PROJECT_ROOT = Path(__file__).resolve().parents[1]
ROOT = PROJECT_ROOT / "assets"
sys.path.insert(0, str(PROJECT_ROOT / "src"))
from app_paths import TOOLS_ROOT
sys.path.insert(0, str(TOOLS_ROOT / "graph-ui"))
from PySide6 import QtWidgets as W
from PySide6.QtTest import QTest
import material_document as M
from shader_graph import prepare_preview, prepare_source
from preview_widget import PreviewViewport


def configure(widget, *args):
    future = widget.configure(*args)
    try:
        result = widget.native.wait(future)
        W.QApplication.processEvents()
        wait_frames(widget)
        return result
    finally:
        W.QApplication.processEvents()


def wait_frames(widget, count=2):
    target = widget.native.frames + count
    deadline = time.monotonic() + 5
    while widget.native.frames < target and time.monotonic() < deadline:
        QTest.qWait(20)
    assert widget.native.frames >= target, "Core did not render the updated frame state"


def run(build, backend):
    folder = build / "artifacts/embedded" / backend
    folder.mkdir(parents=True, exist_ok=True)
    app = W.QApplication.instance() or W.QApplication([])
    widget = PreviewViewport()
    widget.resize(480, 320)
    widget.show()
    errors = []
    widget.failed.connect(errors.append)
    app.processEvents()
    graph = M.load(ROOT / "res/materials/Principled.material")
    recipe = prepare_preview(
        graph,
        build,
        backend,
        folder / "surface.png",
        "Sphere",
        cache_dir=folder / "cache",
    )
    source = ROOT / "res/shaders/post.usl"
    post = prepare_source(
        source.read_text(),
        build,
        backend,
        folder / "post.png",
        folder / "cache",
        source,
        mode=1,
    )
    screen = prepare_source(
        source.read_text(),
        build,
        backend,
        folder / "screen.png",
        folder / "cache",
        source,
        mode=2,
    )
    forward = ROOT / "res/shaders/forward.usl"
    scene = prepare_source(
        forward.read_text(),
        build,
        backend,
        folder / "scene.png",
        folder / "cache",
        forward,
        mode=3,
    )
    incompatible = prepare_source(
        (ROOT / "res/shaders/textured.usl").read_text(),
        build,
        backend,
        folder / "incompatible.png",
        folder / "cache",
        ROOT / "res/shaders/textured.usl",
        mode=1,
    )
    changed = prepare_source(
        source.read_text().replace("color = sample", "color = 0.2 * sample"),
        build,
        backend,
        folder / "edited.png",
        folder / "cache",
        source,
        mode=1,
    )
    timed = prepare_source(
        source.read_text().split("def frag(")[0]
        + "def frag(input: Pixel) -> vec4:\n    return vec4(fract(Settings.values.z), 0.0, 0.0, 1.0)\n",
        build,
        backend,
        folder / "timed.png",
        folder / "cache",
        source,
        mode=1,
    )
    try:
        configure(widget, recipe, lambda: M.input_bytes(graph))
        QTest.qWait(120)
        handle = widget.native.handle
        window_id = widget.native.window_id.value
        count = widget.native.configurations
        before = widget.native.frames
        cpu, gpu = [], []
        # No render subprocess or compiler, no per-frame snapshots, and no shader reconfiguration.
        with patch(
            "subprocess.run", side_effect=AssertionError("Compiler in render loop")
        ), patch(
            "subprocess.Popen",
            side_effect=AssertionError("Render subprocess in embedded viewport"),
        ), patch.object(
            widget, "capture", side_effect=AssertionError("Readback in render loop")
        ):
            for yaw in (35, 45, 55, 65, 75):
                widget.yaw = yaw
                QTest.qWait(100)
                stats = widget.native.stats()
                cpu.append(stats["cpu_ms"])
                if stats["gpu_ms"] >= 0:
                    gpu.append(stats["gpu_ms"])
        wait_frames(widget, 3)
        assert widget.native.frames > before + 3
        assert widget.native.configurations == count
        assert widget.native.window_id.value == window_id
        widget.capture(folder / "surface.png")
        widget.resize(640, 420)
        wait_frames(widget)
        widget.capture(folder / "resized.png")
        png = (folder / "resized.png").read_bytes()
        assert (
            int.from_bytes(png[16:20], "big"),
            int.from_bytes(png[20:24], "big"),
        ) == (640, 420)
        configure(widget, post)
        QTest.qWait(120)
        assert widget.native.handle == handle
        assert (
            widget.native.stats()["draws"] >= 6
        ), "Post shader did not run over the Core scene"
        widget.capture(folder / "post.png")
        baseline = (folder / "post.png").read_bytes()
        widget.exposure = 0.2
        QTest.qWait(70)
        widget.capture(folder / "exposure.png")
        assert (folder / "exposure.png").read_bytes() != baseline
        widget.exposure = 1
        configure(widget, changed)
        QTest.qWait(70)
        widget.capture(folder / "edited.png")
        assert (folder / "edited.png").read_bytes() != baseline
        assert widget.native.handle == handle, "Shader reload rebuilt the Core device"
        working = widget.recipe
        try:
            configure(widget, incompatible)
        except RuntimeError as error:
            assert "post" in str(error).lower()
        else:
            raise AssertionError("Incompatible shader was accepted")
        assert widget.recipe is working
        QTest.qWait(70)
        widget.capture(folder / "retained.png")
        assert (folder / "retained.png").read_bytes() == (
            folder / "edited.png"
        ).read_bytes(), "Failed reload changed the last working shader"
        configure(widget, timed)
        time_configs = widget.native.configurations
        widget.seconds = 0.1
        wait_frames(widget)
        widget.capture(folder / "time0.png")
        widget.seconds = 0.8
        wait_frames(widget)
        widget.capture(folder / "time1.png")
        assert (folder / "time0.png").read_bytes() != (
            folder / "time1.png"
        ).read_bytes()
        assert (
            widget.native.configurations == time_configs
        ), "Post time values recompiled the shader"
        # This program deliberately omits image/sampler use; reflection must allow their removal.
        configure(widget, screen)
        QTest.qWait(70)
        widget.capture(folder / "screen.png")
        assert widget.native.stats()["draws"] == 1
        configure(widget, scene)
        QTest.qWait(70)
        widget.capture(folder / "scene.png")
        assert widget.native.stats()["draws"] >= 6
        assert not errors, errors
        print(
            f"{backend}: Core frames median {statistics.median(cpu):.3f} ms CPU / {statistics.median(gpu) if gpu else -1:.3f} ms GPU; isolated rendering, resize, HDR post, fullscreen, forward shader, reload rollback and shutdown passed",
            flush=True,
        )
    finally:
        widget.shutdown()
        widget.close()
        # Force destruction now to exercise native child-window ownership, not just interpreter exit.
        import shiboken6

        shiboken6.delete(widget)
        app.processEvents()


def editor_contract(build):
    from graph_editor import Editor

    args = argparse.Namespace(graph=None, build_dir=build, backend="OpenGL", code=None)
    app = W.QApplication.instance() or W.QApplication([])
    editor = Editor(args)
    editor.live.setChecked(False)
    editor.show()
    app.processEvents()

    def wait():
        deadline = time.monotonic() + 30
        while (editor.busy or editor.pending or editor.picture.configuring) and time.monotonic() < deadline:
            QTest.qWait(20)
        assert not editor.busy and not editor.pending and not editor.picture.configuring, editor.status.text()

    path = ROOT / "res/shaders/post.usl"
    original = path.read_text()
    try:
        editor.open_code_path(path)
        code = editor.code_workspace.editor()
        code.setPlainText(original.replace("color = sample", "color = 0.6 * sample"))
        editor.code_workspace.previewRequested.emit()
        wait()
        assert editor.preview_mode.currentIndex() == 1
        assert (
            editor.picture.recipe and editor.picture.recipe["mode"] == 1
        ), editor.status.text()
        native = editor.picture.native
        handle = native.handle
        frames = native.frames
        configurations = native.configurations
        code.setPlainText("shader Invalid\ndef frag(\n")
        editor.render()
        wait()
        QTest.qWait(50)
        assert native.frames > frames and native.configurations == configurations
        assert (
            editor.preview_state.text() == "Needs attention"
            or editor.diagnostics.topLevelItemCount() > 0
        )
        code.setPlainText((ROOT / "res/shaders/textured.usl").read_text())
        editor.render()
        editor.render()  # A second request must drain even when native layout validation fails.
        wait()
        assert native.configurations == configurations and native.frames > frames
        code.setPlainText(original)
        editor.render()
        wait()
        assert native.handle == handle
        editor.preview_dock.setFloating(True)
        editor.preview_dock.resize(560, 620)
        QTest.qWait(150)
        assert editor.picture.timer.isActive()
        editor.picture.capture(build / "artifacts/embedded/editor-post.png")
        editor.preview_dock.setFloating(False)
        QTest.qWait(100)
        assert native.handle == handle and native.frames > frames
        assert path.read_text() == original, "Preview overwrote source on disk"
        print(
            "Editor previews unsaved post source; compile errors retain the live scene; docking and resize preserve the Core device",
            flush=True,
        )
    finally:
        for index in range(editor.code_workspace.tabs.count()):
            editor.code_workspace.tabs.widget(index).document().setModified(False)
        editor.undo.setClean()
        editor.close()
        import shiboken6

        shiboken6.delete(editor)
        app.processEvents()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--build-dir", type=Path, required=True)
    parser.add_argument("--backend", default="OpenGL")
    parser.add_argument("--editor", action="store_true")
    args = parser.parse_args()
    run(args.build_dir.resolve(), args.backend)
    if args.editor:
        editor_contract(args.build_dir.resolve())
