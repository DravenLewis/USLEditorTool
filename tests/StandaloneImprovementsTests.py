"""Real Qt gestures, serialized component wiring, editable built-ins and render-thread responsiveness."""

import argparse
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
from unittest.mock import patch

PROJECT_ROOT = Path(__file__).resolve().parents[1]
ROOT = PROJECT_ROOT / "assets"
sys.path.insert(0, str(PROJECT_ROOT / "src"))
from app_paths import TOOLS_ROOT
sys.path.insert(0, str(TOOLS_ROOT / "graph-ui"))
from graph_editor import C, G, W, Editor
from PySide6.QtTest import QTest
from builtin_nodes import BuiltinNodeLibrary
from code_editor import CodeEditor
from native_viewport import NativeViewport
from node_palette import MIME
from shader_graph import prepare_preview, prepare_source
import graph_document as D
import material_document as M


def wait(predicate, label, timeout=45):
    deadline = time.monotonic() + timeout
    while not predicate() and time.monotonic() < deadline:
        W.QApplication.processEvents()
        time.sleep(0.01)
    assert predicate(), label
    W.QApplication.processEvents()


def slow_renderer(connection, build, backend):
    # Delay inside the child, where the driver loads and builds its pipelines.
    from native_viewport import NativeViewport
    from renderer_process import run
    real = NativeViewport.configure
    def slow(native, recipe):
        time.sleep(0.8)
        return real(native, recipe)
    NativeViewport.configure = slow
    run(connection, build, backend)


def ui(build):
    app = W.QApplication.instance() or W.QApplication([])
    editor = Editor(argparse.Namespace(graph=None, code=None, build_dir=build, backend="OpenGL"))
    editor.live.setChecked(False)
    editor.node_previews.enabled.setChecked(False)
    editor.show()
    app.processEvents()
    folder = build / "artifacts/standalone-improvements"
    folder.mkdir(parents=True, exist_ok=True)
    try:
        assert not editor.builtin_library.errors, editor.builtin_library.errors
        assert len(editor.builtin_library.entries) >= 50
        assert all(not editor.palette.topLevelItem(i).isExpanded() for i in range(editor.palette.topLevelItemCount()))
        editor.search.setText("perlin")
        assert editor.palette.topLevelItemCount() and editor.palette.topLevelItem(0).isExpanded()
        editor.search.clear()
        assert all(not editor.palette.topLevelItem(i).isExpanded() for i in range(editor.palette.topLevelItemCount()))

        # Send Qt's actual drag/drop events to the canvas, at a known scene position.
        key = next(k for k, e in editor.builtin_library.entries.items() if e["function"] == "noise_texture")
        data = C.QMimeData()
        data.setData(MIME, key.encode())
        pos = C.QPoint(250, 180)
        scene = editor.view.mapToScene(pos)
        drag = G.QDragEnterEvent(pos, C.Qt.DropAction.CopyAction, data, C.Qt.MouseButton.LeftButton, C.Qt.KeyboardModifier.NoModifier)
        app.sendEvent(editor.view.viewport(), drag)
        assert drag.isAccepted()
        drop = G.QDropEvent(C.QPointF(pos), C.Qt.DropAction.CopyAction, data, C.Qt.MouseButton.LeftButton, C.Qt.KeyboardModifier.NoModifier)
        app.sendEvent(editor.view.viewport(), drop)
        node = editor.items[editor.selected]
        assert drop.isAccepted() and node.data["function"] == "noise_texture"
        assert (node.pos() - scene).manhattanLength() < 1
        assert editor.node_color(node.data) == "#9a803b"
        revision = editor.shader_revision
        menu = node.header_menu()
        menu.actions()[0].trigger()
        assert node.height == 36 and editor.shader_revision == revision
        node_id = node.data["id"]
        editor.undo.undo()
        node = editor.items[node_id]
        assert node.height > 36 and editor.shader_revision == revision
        node.header_menu().actions()[-1].trigger()
        assert node_id not in editor.items
        editor.undo.undo()
        assert node_id in editor.items

        # A pan changes the viewport marker, never the map's transform or location.
        editor.frame(all_nodes=True)
        transform = editor.minimap.mapping()
        overlay = editor.minimap.pos()
        center = editor.view.mapToScene(editor.view.viewport().rect().center())
        editor.view.centerOn(center + C.QPointF(1700, -900))
        assert editor.minimap.mapping() == transform and editor.minimap.pos() == overlay
        editor.frame(all_nodes=True)

        # Scalar wires into and out of expanded vector fields survive save/load.
        editor.add("vec4")
        vector = editor.items[editor.selected]
        vector.toggle("value")
        assert len(vector.inputs) == 4 and len(vector.outputs) == 5
        assert all(p.isVisible() for p in vector.inputs + vector.outputs)
        editor.add("float")
        scalar = editor.items[editor.selected]
        scalar.data["value"] = "0.37"
        D.connect(editor.graph, scalar.data["id"], vector.data["id"], 0)
        editor.add("compose_rgba")
        compose = editor.items[editor.selected]
        for i, axis in enumerate("xyzw"):
            D.connect(editor.graph, vector.data["id"], compose.data["id"], i, axis)
        out = next(n for n in editor.fn["nodes"] if n["op"] == "return")
        D.connect(editor.graph, compose.data["id"], out["id"], 0)
        path = folder / "components.material"
        M.save(editor.graph, path)
        restored = M.load(path)
        source = D.emit(restored)[0]
        assert ".x" in source and ".w" in source and "vec4(" in source
        generated = folder / "components.usl"
        generated.write_text(source)
        subprocess.run([str(build / "lib/usl/uslc.exe"), str(generated), "--check"], check=True, capture_output=True)

        with tempfile.TemporaryDirectory() as temporary:
            custom = Path(temporary) / "custom.usl"
            custom.write_text('module CustomColor\n# @color #a1b2c3\n# @node {"title":"Override"}\ndef override(value: float) -> float:\n    return value\n')
            assert M.read_library(custom)["override"]["meta"]["style"]["color"] == "#a1b2c3"

        editor.open_code_path(editor.builtin_library.directory / "procedural.usl")
        code = editor.code_workspace.editor()
        assert not code.isReadOnly()
        old_size = code.font().pointSizeF()
        QTest.keyClick(code, C.Qt.Key.Key_Plus, C.Qt.KeyboardModifier.ControlModifier)
        assert code.font().pointSizeF() > old_size
        QTest.keyClick(code, C.Qt.Key.Key_0, C.Qt.KeyboardModifier.ControlModifier)
        assert code.font().pointSizeF() == 13
        scratch = CodeEditor("def Frag(input: vec4) -> vec4:\n    return sin(0.5)\n" + "# line\n" * 250)
        scratch.resize(700, 450)
        scratch.show()
        app.processEvents()
        scratch.highlighter.rehighlight()
        formats = scratch.document().begin().layout().formats()
        fmt = next(f.format for f in formats if f.start <= 4 < f.start + f.length)
        assert fmt.fontWeight() == G.QFont.Weight.Bold and fmt.foreground().color().name() == "#f28db7"
        info = scratch.service.request("hover", scratch.toPlainText(), scratch.identity(), 1, 12)
        assert info and "sin(" in info["detail"]
        assert scratch.service.request("hover", scratch.toPlainText(), scratch.identity(), 1, 15)["detail"] == "0.5 : float"
        QTest.mouseClick(scratch.code_map, C.Qt.MouseButton.LeftButton, pos=C.QPoint(30, 350))
        assert scratch.firstVisibleBlock().blockNumber() > 100
        scratch.close()
        editor.grab().save(str(folder / "code.png"))
        editor.workspaces.setCurrentWidget(editor.view)
        editor.refresh(frame=True)
        editor.search.setText("noise")
        app.processEvents()
        editor.grab().save(str(folder / "graph.png"))
        print("Qt cards/drop, collapse/delete/undo, fixed overview, vector wiring/save/compiler, @color, code zoom/map/highlight/hover passed", flush=True)
    finally:
        for i in range(editor.code_workspace.tabs.count()):
            editor.code_workspace.tabs.widget(i).document().setModified(False)
        editor.undo.setClean()
        editor.close()


def gpu(build, backend):
    app = W.QApplication.instance() or W.QApplication([])
    catalog = BuiltinNodeLibrary()
    graph = M.new()
    targets = []
    for entry in catalog.entries.values():
        if entry["signature"]["meta"].get("output"):
            continue
        M.add_library(graph, entry["path"])
        node = M.add_node(graph, entry["function"])
        outputs = node["outputs"]
        if outputs and entry["signature"]["meta"].get("preview") != "off":
            targets.append((node["id"], outputs[0]["name"], "color"))
    folder = build / "artifacts/standalone-improvements" / backend
    folder.mkdir(parents=True, exist_ok=True)
    atlas = prepare_source(D.emit(graph, preview_targets=targets)[0], build, backend, folder / "builtins.usl", folder / "cache", mesh="Quad")
    recipe = prepare_preview(graph, build, backend, folder / "material.usl", cache_dir=folder / "cache", mesh="Sphere", lit=False)
    editor = Editor(argparse.Namespace(graph=None, code=None, build_dir=build, backend=backend))
    editor.live.setChecked(False)
    editor.node_previews.enabled.setChecked(False)
    editor.show()
    app.processEvents()
    try:
        ticks = []
        heartbeat = C.QTimer()
        heartbeat.setInterval(10)
        heartbeat.timeout.connect(lambda: ticks.append(time.monotonic()))
        heartbeat.start()
        with patch("renderer_process.run", slow_renderer):
            started = time.monotonic()
            future = editor.picture.configure(recipe, lambda: M.input_bytes(graph))
            assert time.monotonic() - started < 0.2, "GPU configuration blocked the GUI"
            assert editor.compile_spinner.timer.isActive()
            phase = editor.compile_spinner.phase
            tick_count = len(ticks)
            wait(lambda: len(ticks) >= tick_count + 12, "Qt heartbeat stopped during GPU compilation")
            assert not future.done() and editor.compile_spinner.phase != phase
            # Docking and resizing used to synchronously wait on the embedded HWND.
            started = time.monotonic()
            editor.preview_dock.setFloating(True)
            editor.preview_dock.resize(550, 480)
            editor.preview_dock.setFloating(False)
            assert time.monotonic() - started < 0.2, "Docking waited on a compiling renderer"
            wait(lambda: not editor.picture.configuring, "GPU configuration did not complete")
            future.result()
        wait(lambda: editor.picture.native.frames >= 3, "worker did not render frames")
        assert editor.picture.native.owner != threading.get_ident()
        import os
        assert editor.picture.native.device.process.pid != os.getpid()
        columns = min(8, len(targets))
        size = (columns * 80, ((len(targets) + columns - 1) // columns) * 80)
        pixels = editor.picture.native.thumbnails(atlas, size, M.input_bytes(graph))
        image = G.QImage(pixels, *size, size[0] * 4, G.QImage.Format.Format_RGBA8888).copy()
        image.save(str(folder / "builtins.png"))
        # Actual GPU noise must vary, and periodic noise must repeat at negative coordinates too.
        text = D.emit(graph)[0].split("def frag(")[0] + '''def frag(input: Pixel) -> vec4:
    position = input.uv * 5.0 - vec2(3.2, 4.7)
    a = tileable_perlin_2d(position, vec2(8.0))
    b = tileable_perlin_2d(position + vec2(8.0, -8.0), vec2(8.0))
    return vec4(0.5 + 0.5 * perlin_noise_2d(position), abs(a - b) * 100.0, fractal_noise(input.uv, 5.0, 5, 2.0, 0.5), 1.0)
'''
        noise = prepare_source(text, build, backend, folder / "noise.usl", folder / "cache", mesh="Quad")
        data = editor.picture.native.thumbnails(noise, (128, 128), M.input_bytes(graph))
        noise_image = G.QImage(data, 128, 128, 512, G.QImage.Format.Format_RGBA8888).copy()
        noise_image.save(str(folder / "noise.png"))
        colors = [noise_image.pixelColor(x, y) for y in range(128) for x in range(128)]
        assert max(c.red() for c in colors) - min(c.red() for c in colors) > 80
        assert max(c.green() for c in colors) <= 1, "Periodic noise has a seam"
        assert max(c.blue() for c in colors) - min(c.blue() for c in colors) > 30
        # A failed GPU child must be replaceable using the exact same recipe.
        worker = editor.picture.native
        previous = worker.device.process
        editor.picture.pause_native()
        previous.terminate()
        wait(lambda: not previous.is_alive(), "GPU child did not exit")
        future = editor.picture.configure(recipe, lambda: M.input_bytes(graph))
        wait(lambda: not editor.picture.configuring, "Refresh did not replace the failed GPU child")
        future.result()
        wait(lambda: worker.device.process.pid != previous.pid and worker.frames >= 2, "Replacement GPU child did not render")
        heartbeat.stop()
        print(f"{backend}: {len(targets)} built-ins, Perlin/fBM/periodicity, responsive spinner/docking during GPU loading and renderer crash/restart passed", flush=True)
    finally:
        editor.undo.setClean()
        editor.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--build-dir", type=Path, required=True)
    parser.add_argument("--backend", choices=["OpenGL", "Vulkan", "D3D12"])
    args = parser.parse_args()
    app = W.QApplication([])
    if args.backend:
        gpu(args.build_dir.resolve(), args.backend)
    else:
        ui(args.build_dir.resolve())
