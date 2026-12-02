"""Exercise Qt's real pointer/keyboard gestures, document actions, undo and native GPU previews."""

import argparse
import copy
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from graph_editor import C, G, W, Editor, Node
from PySide6.QtTest import QTest
import graph_document as D
import material_document as M


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--build-dir", type=Path, required=True)
    args = parser.parse_args()
    args.build_dir = args.build_dir.resolve()
    args.graph = None
    args.backend = "Vulkan"
    app = W.QApplication.instance() or W.QApplication([])
    editor = Editor(args)
    editor.live.setChecked(False)
    editor.show()
    app.processEvents()
    editor.frame(all_nodes=True)
    directory = args.build_dir / "artifacts/graph-editor"
    directory.mkdir(parents=True, exist_ok=True)

    def gesture(source, destination):
        viewport = editor.view.viewport()
        start = editor.view.mapFromScene(source)
        end = editor.view.mapFromScene(destination)
        QTest.mousePress(
            viewport,
            C.Qt.MouseButton.LeftButton,
            C.Qt.KeyboardModifier.NoModifier,
            start,
        )
        QTest.mouseMove(viewport, end, 30)
        QTest.mouseRelease(
            viewport, C.Qt.MouseButton.LeftButton, C.Qt.KeyboardModifier.NoModifier, end
        )
        app.processEvents()

    try:
        fn = D.function(editor.graph)
        tint = next(n for n in fn["nodes"] if n["op"] == "literal")
        mix = next(n for n in fn["nodes"] if n.get("function") == "tint_color_node")
        original = copy.deepcopy(mix["inputs"][1])
        key = mix["id"]
        tintkey = tint["id"]
        # Dragging an existing input off its node must break it; Undo restores the exact edge.
        gesture(
            editor.items[key].inputs[1].scenePos(),
            editor.view.mapToScene(
                editor.view.viewport().rect().bottomRight() - C.QPoint(30, 30)
            ),
        )
        assert (
            D.node_map(editor.fn)[key]["inputs"][1] is None
        ), "Dragging input off canvas did not disconnect"
        editor.undo.undo()
        assert D.node_map(editor.fn)[key]["inputs"][1] == original
        editor.undo.redo()
        assert D.node_map(editor.fn)[key]["inputs"][1] is None
        gesture(
            editor.items[tintkey].outputs[0].scenePos(),
            editor.items[key].inputs[1].scenePos(),
        )
        assert D.node_map(editor.fn)[key]["inputs"][1] == original
        # Escape cancels a pending reconnection and restores live item/document references.
        pin = editor.items[key].inputs[1]
        editor.start_wire(pin, pin.scenePos())
        editor.view.setFocus()
        QTest.keyClick(editor.view, C.Qt.Key.Key_Escape)
        app.processEvents()
        assert editor.items[key].data is D.node_map(editor.fn)[key]
        assert editor.items[key].data["inputs"][1] == original
        # Socket types reject a float -> RGBA edit without mutating the previous graph.
        editor.add("float")
        scalar = editor.selected
        editor.frame(all_nodes=True)
        before = editor.snapshot()
        gesture(
            editor.items[scalar].outputs[0].scenePos(),
            editor.items[key].inputs[1].scenePos(),
        )
        assert editor.graph == before
        editor.items[scalar].setSelected(False)
        editor.items[tintkey].setSelected(True)
        editor.copy()
        count = len(editor.fn["nodes"])
        editor.paste()
        assert len(editor.fn["nodes"]) == count + 1
        pasted = editor.selected_ids()
        assert pasted
        editor.delete_selected()
        editor.undo.undo()
        editor.undo.redo()
        editor.change_property(tintkey, "value", "vec4(0.2, 0.4, 0.6, 1.0)")
        assert D.node_map(editor.fn)[tintkey]["value"] == "vec4(0.2, 0.4, 0.6, 1.0)"
        editor.path = directory / "Widget Test.material"
        assert editor.save()
        assert M.load(editor.path)["material"]["images"]
        assert editor.undo.isClean()
        # Native file watching refreshes definitions while preserving calls that need repair.
        library = directory / "Live Nodes.usl"
        library.write_text(
            "module LiveNodes\ndef live_node(value: float) -> vec4:\n    return vec4(value)\n",
            encoding="utf-8",
        )
        M.add_library(editor.graph, library)
        custom = M.add_node(editor.graph, "live_node")
        custom_id = custom["id"]
        editor.refresh()
        library.write_text(
            "module LiveNodes\ndef live_node(value: vec4) -> vec4:\n    return value\n",
            encoding="utf-8",
        )
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            app.processEvents()
            QTest.qWait(30)
            if editor.graph["library"]["live_node"]["params"][0]["type"] == "vec4":
                break
        assert (
            editor.graph["library"]["live_node"]["params"][0]["type"] == "vec4"
        ), "USL file watcher did not refresh the palette"
        assert (
            D.node_map(editor.fn)[custom_id]["input_ports"][0]["type"] == "float"
        ), "Library reload silently changed an existing call"
        editor.graph = editor.default_document()
        editor.refresh(frame=True)
        editor.undo.clear()
        # An older preview finishing after an edit must not replace the final edited material.
        editor.render()
        tintkey = next(n["id"] for n in editor.fn["nodes"] if n["op"] == "literal")
        editor.change_property(tintkey, "value", "vec4(0.2, 0.4, 0.6, 1.0)")
        editor.render()
        deadline = time.monotonic() + 40
        while time.monotonic() < deadline:
            app.processEvents()
            QTest.qWait(20)
            if (not editor.busy and not editor.pending and not editor.picture.configuring
                    and editor.picture.recipe and editor.picture.native.frames > 0):
                break
        assert not editor.busy and not editor.pending, "GPU preview did not complete"
        assert editor.picture.recipe, editor.status.text()
        assert "Vulkan" in editor.status.text(), editor.status.text()
        assert editor.picture.native.frames > 0
        editor.view.scene().clearSelection()
        editor.frame(all_nodes=True)
        app.processEvents()
        editor.grab().save(str(directory / "material-studio.png"))
        print(
            "Qt pointer wiring, disconnect/reconnect, Escape, types, undo, clipboard, material save, and asynchronous native preview passed"
        )
    finally:
        editor.undo.setClean()
        editor.closed = True
        editor.close()
        app.processEvents()


if __name__ == "__main__":
    main()
