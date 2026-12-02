"""Real vector gestures, metadata-driven USL output atlases, and window presentation orientation."""

import argparse
import ctypes as T
from pathlib import Path
import sys
import time
from unittest.mock import patch

PROJECT_ROOT = Path(__file__).resolve().parents[1]
ROOT = PROJECT_ROOT / "assets"
sys.path.insert(0, str(PROJECT_ROOT / "src"))
from app_paths import TOOLS_ROOT
sys.path.insert(0, str(TOOLS_ROOT / "graph-ui"))
from graph_editor import C, G, W, Editor
from PySide6.QtTest import QTest
import graph_document as D
import material_document as M
from node_values import components
from shader_graph import prepare_source, prepare_preview
from preview_widget import PreviewViewport


def wait(app, predicate, message, timeout=40):
    deadline = time.monotonic() + timeout
    while not predicate() and time.monotonic() < deadline:
        QTest.qWait(20)
    assert predicate(), message


def gpu(build, backend):
    folder = build / "artifacts/node-presentation" / backend
    folder.mkdir(parents=True, exist_ok=True)
    app = W.QApplication.instance() or W.QApplication([])
    widget = PreviewViewport()
    widget.resize(400, 300)
    widget.show()
    app.processEvents()
    graph = M.new()
    M.add_input(graph, "UnusedTime", "float", semantic="time")
    checker = M.add_node(graph, "checker_pattern")
    gradient = M.add_node(graph, "uv_gradient")
    targets = [(checker["id"], "value", "scalar"), (gradient["id"], "value", "color")]
    source = D.emit(graph, preview_targets=targets)[0]
    recipe = prepare_source(
        source, build, backend, folder / "atlas.usl", folder / "cache", mesh="Quad"
    )
    working = prepare_preview(
        graph,
        build,
        backend,
        folder / "material.usl",
        mesh="Suzanne",
        cache_dir=folder / "cache",
    )
    try:
        future = widget.configure(working, lambda: M.input_bytes(graph))
        widget.native.wait(future)
        app.processEvents()
        QTest.qWait(80)
        native = widget.native
        configurations = native.configurations
        pixels = native.thumbnails(recipe, (224, 112), M.input_bytes(graph))
        atlas = G.QImage(
            pixels, 224, 112, 224 * 4, G.QImage.Format.Format_RGBA8888
        ).copy()
        assert atlas.pixelColor(7, 7).red() < 5
        assert atlas.pixelColor(21, 7).red() > 250
        assert atlas.pixelColor(119, 7).green() < 30
        assert atlas.pixelColor(119, 105).green() > 220
        atlas.save(str(folder / "atlas.png"))
        assert native.configurations == configurations
        frames = native.frames
        with patch(
            "subprocess.run", side_effect=AssertionError("Camera compiled thumbnails")
        ), patch.object(
            native,
            "thumbnails",
            side_effect=AssertionError("Readback in the frame loop"),
        ):
            widget.yaw = 32
            wait(app, lambda: native.frames > frames, "Camera frame was not rendered")
        assert native.frames > frames and native.configurations == configurations
        widget.capture(folder / "suzanne.png")

        time_node = M.add_node(graph, "Input:UnusedTime")
        timed_targets = [
            (time_node["id"], "value", "scalar"),
            (gradient["id"], "value", "normal"),
            (gradient["id"], "value", "scalar"),
        ]
        timed_source = D.emit(graph, preview_targets=timed_targets)[0]
        timed = prepare_source(
            timed_source,
            build,
            backend,
            folder / "timed.usl",
            folder / "cache",
            mesh="Quad",
        )

        def timed_image(seconds):
            data = native.thumbnails(timed, (336, 112), M.input_bytes(graph, seconds))
            return G.QImage(
                data, 336, 112, 336 * 4, G.QImage.Format.Format_RGBA8888
            ).copy()

        with patch(
            "subprocess.run",
            side_effect=AssertionError("Time recompiled an output atlas"),
        ):
            first, second = timed_image(0.2), timed_image(0.8)
        assert abs(first.pixelColor(56, 56).red() - 51) <= 1
        assert abs(second.pixelColor(56, 56).red() - 204) <= 1
        assert abs(second.pixelColor(168, 56).blue() - 128) <= 1
        scalar = second.pixelColor(280, 56)
        assert scalar.red() == scalar.green() == scalar.blue()
        second.save(str(folder / "time-normal-scalar.png"))

        if backend == "OpenGL":
            # Offscreen capture alone cannot catch an inverted final swap. Read
            # the actual default framebuffer after presenting an asymmetric shader.
            post = ROOT / "res/shaders/post.usl"
            gradient_source = (
                post.read_text().split("def frag(")[0]
                + "def frag(input: Pixel) -> vec4:\n    return vec4(input.uv, 0.0, 1.0)\n"
            )
            screen = prepare_source(
                gradient_source,
                build,
                backend,
                folder / "orientation.usl",
                folder / "cache",
                post,
                mode=2,
            )
            future = widget.configure(screen)
            widget.native.wait(future)
            app.processEvents()
            QTest.qWait(100)
            frames = native.frames
            wait(app, lambda: native.frames >= frames + 2, "No orientation frame")
            presented = widget.grab().toImage()
            top = presented.pixelColor(10, 10)
            bottom = presented.pixelColor(10, presented.height() - 10)
            assert top.green() < 40 and bottom.green() > 215, (top.name(), bottom.name())
            print(
                "OpenGL Qt presentation orientation: top UV.y=0, bottom UV.y=1",
                flush=True,
            )
        print(
            backend
            + ": actual USL checker/gradient atlases, isolated thumbnail rendering and persistent material device passed",
            flush=True,
        )
    finally:
        widget.shutdown()
        widget.close()


def ui(build):
    app = W.QApplication.instance() or W.QApplication([])
    editor = Editor(
        argparse.Namespace(graph=None, code=None, build_dir=build, backend="OpenGL")
    )
    editor.live.setChecked(False)
    editor.show()
    app.processEvents()
    try:
        vector = next(
            n
            for n in editor.fn["nodes"]
            if n["op"] == "literal" and n["type"] == "vec4"
        )
        key = vector["id"]
        node = editor.items[key]
        editor.view.set_zoom(1)
        editor.view.centerOn(node)
        app.processEvents()
        revision = editor.shader_revision

        def click(rect, item=node):
            QTest.mouseClick(
                editor.view.viewport(),
                C.Qt.MouseButton.LeftButton,
                C.Qt.KeyboardModifier.NoModifier,
                editor.view.mapFromScene(item.mapToScene(rect.center())),
            )
            app.processEvents()

        click(node.expanders[0][0])
        assert len(node.fields) == 4 and node.height > 180
        assert (
            editor.shader_revision == revision
        ), "Expanding a vector triggered compilation"
        click(node.fields[1][0])
        spin = node.edit_proxy.widget()
        QTest.keyClick(spin, C.Qt.Key.Key_A, C.Qt.KeyboardModifier.ControlModifier)
        QTest.keyClicks(spin, "0.25")
        QTest.keyClick(spin, C.Qt.Key.Key_Return)
        app.processEvents()
        assert components(D.node_map(editor.fn)[key]["value"], "vec4")[1] == 0.25
        assert len(editor.fn["nodes"]) == 5, "Editing a number invoked graph shortcuts"
        editor.undo.undo()
        assert components(D.node_map(editor.fn)[key]["value"], "vec4")[1] == 0.65
        editor.undo.redo()
        assert components(D.node_map(editor.fn)[key]["value"], "vec4")[1] == 0.25
        graph_path = build / "artifacts/node-presentation/vector.material"
        M.save(editor.graph, graph_path)
        loaded = M.load(graph_path)
        assert D.node_map(D.function(loaded))[key]["ui"]["vector_expanded"]
        editor.add("transform_uv")
        transform = editor.items[editor.selected]
        metadata = editor.graph["library"]["transform_uv"]["meta"]
        original_preview = metadata.get("preview", "color")
        metadata["preview"] = {"mode": "off"}
        assert transform.preview_spec() is None
        metadata["preview"] = original_preview
        editor.view.centerOn(transform)
        app.processEvents()
        scale = next(row for row in transform.expanders if row[1] == 1)
        revision = editor.shader_revision
        click(scale[0], transform)
        assert len([f for f in transform.fields if f[1] == 1]) == 2
        assert editor.shader_revision == revision
        assert transform.inputs[2].pos().y() > transform.inputs[1].pos().y() + 50
        editor.frame(all_nodes=True)
        editor.render()
        wait(app, lambda: not editor.busy and not editor.pending and not editor.picture.configuring, editor.status.text())
        wait(
            app,
            lambda: editor.node_previews.atlases > 0,
            "No node previews: "
            + str([(n.data["id"], n.toolTip()) for n in editor.items.values()]),
        )
        assert sum(item.image is not None for item in editor.items.values()) >= 3
        folder = build / "artifacts/node-presentation"
        editor.grab().save(str(folder / "nodes.png"))
        count = editor.node_previews.compilations
        with patch(
            "subprocess.run", side_effect=AssertionError("Camera compiled nodes")
        ):
            editor.picture.yaw = 45
            editor.items[key].moveBy(10, 0)
            QTest.qWait(1100)
        assert editor.node_previews.compilations == count
        before = editor.snapshot()
        M.add_input(editor.graph, "Clock", "float", semantic="time")
        clock = M.add_node(editor.graph, "Input:Clock", (0, 350))
        editor.commit("Add animated input", before)
        editor.frame(all_nodes=True)
        editor.render()
        wait(
            app,
            lambda: editor.items[clock["id"]].image is not None,
            "Clock thumbnail did not render",
        )
        editor.time_started = time.monotonic()
        editor.animate.setChecked(True)
        wait(
            app,
            lambda: not editor.node_previews.busy
            and not editor.node_previews.timer.isActive(),
            "Animated atlas did not prepare",
        )
        count = editor.node_previews.compilations
        with patch(
            "subprocess.run",
            side_effect=AssertionError("Animated node preview recompiled"),
        ):
            QTest.qWait(550)
        assert editor.node_previews.compilations == count
        assert editor.items[clock["id"]].image.pixelColor(56, 56).red() > 50
        editor.animate.setChecked(False)
        editor.node_previews.enabled.setChecked(False)
        assert all(item.preview_rect is None for item in editor.items.values())
        editor.node_previews.enabled.setChecked(True)
        print(
            "Inline vector gestures, undo/redo, saved expansion state, real node thumbnails and camera reuse passed",
            flush=True,
        )
    finally:
        editor.undo.setClean()
        editor.close()
        app.processEvents()


if __name__ == "__main__":
    assert components("vec4(vec2(-1.0, 2.0), 3.0, 4.0)", "vec4") == [-1, 2, 3, 4]
    for invalid in ("vec4(1e999)", "vec4(__import__('os').getcwd())"):
        try:
            components(invalid, "vec4")
        except ValueError:
            pass
        else:
            raise AssertionError("Accepted an invalid numeric component")
    parser = argparse.ArgumentParser()
    parser.add_argument("--build-dir", type=Path, required=True)
    parser.add_argument("--backend", default="OpenGL")
    parser.add_argument("--ui", action="store_true")
    args = parser.parse_args()
    if args.ui:
        ui(args.build_dir.resolve())
    else:
        gpu(args.build_dir.resolve(), args.backend)
