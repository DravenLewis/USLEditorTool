"""Material interfaces, live GPU reuse, accurate diagnostics and canvas navigation regressions."""

import argparse
import copy
import json
from pathlib import Path
import statistics
import struct
import subprocess
import sys
import time
from unittest.mock import patch

PROJECT_ROOT = Path(__file__).resolve().parents[1]
ROOT = PROJECT_ROOT / "assets"
sys.path.insert(0, str(PROJECT_ROOT / "src"))
import material_document as M
import graph_document as D
from shader_graph import prepare_preview
from preview_session import PreviewSession


def contracts(build, backend):
    folder = build / "artifacts/material-studio" / backend
    folder.mkdir(parents=True, exist_ok=True)
    graph = M.new()
    M.add_input(graph, "Time", "vec1", semantic="time")
    M.add_input(graph, "Albedo", "vec3", [0.12, 0.45, 0.8])
    M.add_input(graph, "Image", "texture2D", graph["material"]["images"][0]["id"])
    M.add_input(graph, "Counter", "uint", 4294967295)
    assert struct.unpack_from("<I", M.input_bytes(graph), 32)[0] == 4294967295
    M.set_output(graph, "principled_bsdf")
    albedo = M.add_node(graph, "Input:Albedo")
    output = next(n for n in D.function(graph)["nodes"] if n["op"] == "return")
    D.connect(graph, albedo["id"], output["id"], 0)
    source, locations = D.emit(graph)
    lines = source.splitlines()
    for line, (_, key) in locations.items():
        assert lines[line - 1].startswith("    "), (line, lines[line - 1], key)
    output_line = next(
        line for line, (_, key) in locations.items() if key == output["id"]
    )
    assert "return principled_bsdf(" in lines[output_line - 1]
    M.save(graph, folder / "Principled.material")
    loaded = M.load(folder / "Principled.material")
    assert D.emit(loaded)[0] == source
    assert loaded["material"]["inputs"] == graph["material"]["inputs"]
    assert D.emit(D.parse_usl(D.emit(graph, metadata=True)[0]))[0] == source
    recipe = prepare_preview(
        graph,
        build,
        backend,
        folder / "initial.png",
        "Sphere",
        cache_dir=folder / "cache",
    )
    # Even preparing a shader again must avoid all compiler subprocesses on a valid cache hit.
    with patch(
        "subprocess.run", side_effect=AssertionError("Compiler ran on a cache hit")
    ):
        assert (
            prepare_preview(
                graph,
                build,
                backend,
                folder / "cached.png",
                "Sphere",
                cache_dir=folder / "cache",
            )["key"]
            == recipe["key"]
        )
    session = PreviewSession()
    try:
        session.render(recipe, folder / "initial.png", {}, M.input_bytes(graph))
        original = (folder / "initial.png").read_bytes()
        samples = []
        with patch(
            "subprocess.run", side_effect=AssertionError("Camera invoked compiler")
        ):
            for yaw in (35, 45, 55, 65, 75):
                begin = time.perf_counter()
                session.render(
                    recipe, folder / "orbit.png", {"yaw": yaw}, M.input_bytes(graph)
                )
                samples.append((time.perf_counter() - begin) * 1000)
        assert session.starts == 1, "Camera restarted GPU process"
        assert (folder / "orbit.png").read_bytes() != original
        M.find_input(graph, "Albedo")["value"] = [0.8, 0.05, 0.03]
        session.render(recipe, folder / "red.png", {}, M.input_bytes(graph))
        assert (
            folder / "red.png"
        ).read_bytes() != original, "Uniform value did not change material"
        assert D.emit(graph)[0] == source, "Value edits changed shader source"
        assert session.starts == 1
        print(
            f"{backend}: persistent camera median {statistics.median(samples):.1f} ms; one GPU session; no camera compiler calls",
            flush=True,
        )
    finally:
        session.close()
    # Texture input nodes feed the normal typed sample node.
    M.set_output(graph)
    texture = M.add_node(graph, "Input:Image")
    sample = M.add_node(graph, "Sample Texture2D")
    D.connect(graph, texture["id"], sample["id"], 0)
    D.connect(graph, sample["id"], output["id"], 0)
    recipe = prepare_preview(
        graph, build, backend, folder / "sample.png", "Quad", cache_dir=folder / "cache"
    )
    with PreviewScope() as session:
        session.render(recipe, folder / "sample.png", {}, M.input_bytes(graph))
    # Time is a runtime input, so changing it must affect pixels without changing source.
    M.set_output(graph, "principled_bsdf")
    timer = M.add_node(graph, "Input:Time")
    D.connect(graph, timer["id"], output["id"], 2)
    recipe = prepare_preview(
        graph,
        build,
        backend,
        folder / "time0.png",
        "Sphere",
        cache_dir=folder / "cache",
    )
    with PreviewScope() as session:
        session.render(recipe, folder / "time0.png", {}, M.input_bytes(graph, 0))
        session.render(recipe, folder / "time1.png", {}, M.input_bytes(graph, 1))
        assert (folder / "time0.png").read_bytes() != (
            folder / "time1.png"
        ).read_bytes()
        assert session.starts == 1
    print(
        "Named scalar/vector/texture/time inputs, output signature, GPU value updates, source roundtrip and diagnostics passed",
        flush=True,
    )


class PreviewScope(PreviewSession):
    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


def ui(build):
    from graph_editor import C, W, Editor
    from PySide6.QtTest import QTest

    args = argparse.Namespace(graph=None, build_dir=build, backend="OpenGL", code=None)
    app = W.QApplication.instance() or W.QApplication([])
    editor = Editor(args)
    editor.live.setChecked(False)
    editor.show()
    QTest.qWait(150)
    editor.preview_timer.stop()
    editor.frame(all_nodes=True)
    try:
        assert editor.minimap.parent() is editor.view.viewport()
        assert editor.minimap.x() < 30
        assert editor.minimap.y() > editor.view.viewport().height() / 2
        assert editor.navigation.x() > editor.view.viewport().width() / 2
        zoom = editor.view.transform().m11()
        editor.view.zoom(1.15)
        assert editor.view.transform().m11() > zoom
        center = editor.view.mapToScene(editor.view.viewport().rect().center())
        QTest.mousePress(
            editor.minimap, C.Qt.MouseButton.LeftButton, pos=C.QPoint(40, 60)
        )
        QTest.mouseMove(editor.minimap, C.QPoint(90, 90), 20)
        QTest.mouseRelease(
            editor.minimap, C.Qt.MouseButton.LeftButton, pos=C.QPoint(90, 90)
        )
        assert editor.view.mapToScene(editor.view.viewport().rect().center()) != center
        editor.frame(all_nodes=True)
        node = next(iter(editor.items.values()))
        start = editor.view.mapFromScene(node.pos() + C.QPointF(90, 16))
        before = list(node.data["position"])
        generation = editor.generation
        original_source = editor.generated
        viewport = editor.view.viewport()
        QTest.mousePress(viewport, C.Qt.MouseButton.LeftButton, pos=start)
        QTest.mouseMove(viewport, start + C.QPoint(50, 30), 30)
        QTest.mouseRelease(
            viewport, C.Qt.MouseButton.LeftButton, pos=start + C.QPoint(50, 30)
        )
        assert node.data["position"] != before
        assert editor.generation == generation and editor.generated == original_source
        editor.undo.undo()
        assert node.data["position"] == before and editor.generation == generation
        editor.undo.redo()
        assert node.data["position"] != before and editor.generation == generation
        editor.change_output("principled_bsdf")
        M.add_input(editor.graph, "Tint", "vec3", [0.3, 0.5, 0.8])
        M.add_input(editor.graph, "Scalar", "float", 0.3)
        input_node = M.add_node(editor.graph, "Input:Tint")
        output = next(n for n in editor.fn["nodes"] if n["op"] == "return")
        D.connect(editor.graph, input_node["id"], output["id"], 0)
        editor.refresh()
        editor.retarget_input(input_node["id"], "Scalar")
        assert (
            D.node_map(editor.fn)[input_node["id"]]["input"] == "Tint"
        ), "Incompatible input retarget was accepted"
        editor.edit_input("Tint", "[1, 2]", parse=True)
        assert M.find_input(editor.graph, "Tint")["value"] == [0.3, 0.5, 0.8]
        assert (
            editor.items[input_node["id"]].data
            is D.node_map(editor.fn)[input_node["id"]]
        ), "Rejected edits detached scene nodes from the document"
        editor.graph = M.load(ROOT / "res/materials/Principled.material")
        editor.refresh()
        editor.schedule()
        editor.render()
        deadline = time.monotonic() + 30
        while (editor.busy or editor.picture.configuring) and time.monotonic() < deadline:
            QTest.qWait(20)
        assert editor.picture.recipe, editor.status.text()
        viewport_handle = editor.picture.native.handle
        configurations = editor.picture.native.configurations
        editor.picture.yaw += 45
        editor.camera_changed()
        editor.render()
        while (editor.busy or editor.picture.configuring) and time.monotonic() < deadline:
            QTest.qWait(20)
        assert editor.picture.native.handle == viewport_handle
        assert editor.picture.native.configurations == configurations
        editor.diagnostics_dock.hide()
        editor.library_tabs.setCurrentIndex(0)
        editor.frame(all_nodes=True)
        editor.view.scene().clearSelection()
        app.processEvents()
        editor.grab().save(str(build / "artifacts/material-studio/workspace.png"))
        print(
            "Canvas overview placement/dragging, zoom, layout-only move/undo/redo and output selection passed",
            flush=True,
        )
    finally:
        editor.undo.setClean()
        editor.close()
        app.processEvents()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--build-dir", type=Path, required=True)
    parser.add_argument("--backend", default="OpenGL")
    parser.add_argument("--ui", action="store_true")
    args = parser.parse_args()
    try:
        contracts(args.build_dir.resolve(), args.backend)
        if args.ui:
            ui(args.build_dir.resolve())
    except subprocess.CalledProcessError as error:
        print(error.stdout or "")
        print(error.stderr or "")
        raise
