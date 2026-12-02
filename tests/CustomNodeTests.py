"""Persistent custom catalogs, code authoring, live labels/styles, and multi-output USL rendering."""

import argparse
import faulthandler
import json
from pathlib import Path
import sys
import tempfile
import time
from unittest.mock import patch

PROJECT_ROOT = Path(__file__).resolve().parents[1]
ROOT = PROJECT_ROOT / "assets"
sys.path.insert(0, str(PROJECT_ROOT / "src"))
from app_paths import TOOLS_ROOT
sys.path.insert(0, str(TOOLS_ROOT / "graph-ui"))
from graph_editor import C, G, W, Editor
from PySide6.QtTest import QTest
import material_document as M
import graph_document as D
from custom_nodes import CustomNodeLibrary
from shader_graph import prepare_source
from native_viewport import NativeViewport

MULTI = """module CustomMultiOutput
class CustomChannels:
    color: vec4
    mask: float

# @node {"title":"Custom Channels","category":"Color/Channels","inputs":{"tint":"Base Color"},"outputs":{"color":"RGBA","mask":"Mask"},"defaults":{"tint":"vec4(0.2, 0.4, 0.8, 1.0)"},"preview":{"mode":"color","output":"color"},"style":{"color":"#375a98","width":340,"preview_size":144,"subtitle":"Two outputs"}}
def custom_channels(tint: vec4) -> CustomChannels:
    result = CustomChannels()
    result.color = tint
    result.mask = tint.r
    return result
"""


def wait(predicate, label, timeout=40):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        QTest.qWait(20)
        if predicate():
            return
    raise AssertionError(label)


def entry_items(editor):
    found = {}
    iterator = W.QTreeWidgetItemIterator(editor.palette)
    while iterator.value():
        item = iterator.value()
        data = item.data(0, C.Qt.ItemDataRole.UserRole)
        if data in editor.custom_library.entries:
            found[data] = item
        iterator += 1
    return found


def run(build, backend):
    app = W.QApplication.instance() or W.QApplication([])
    folder = build / "artifacts/custom-nodes" / backend
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="Ignis custom nodes ") as temporary:
        directory = Path(temporary) / "custom"
        args = argparse.Namespace(
            graph=None,
            code=None,
            build_dir=build,
            backend=backend,
            custom_dir=directory,
        )
        editor = Editor(args)
        editor.live.setChecked(False)
        editor.show()
        editor.activateWindow()
        assert QTest.qWaitForWindowActive(editor)
        app.processEvents()
        reopened = None
        native = None
        watchdog = C.QTimer(editor)
        watchdog.setSingleShot(True)

        def diagnose_stall():
            modal = app.activeModalWidget()
            print("Custom node test stalled; modal:", modal, flush=True)
            if modal:
                print(
                    modal.windowTitle(),
                    [w.text() for w in modal.findChildren(W.QLabel)],
                    flush=True,
                )
                modal.grab().save(str(folder / "stalled-dialog.png"))
            editor.grab().save(str(folder / "stalled-editor.png"))
            faulthandler.dump_traceback()

        watchdog.timeout.connect(diagnose_stall)
        watchdog.start(25000)
        try:
            assert any(
                editor.palette.topLevelItem(i).text(0) == "Custom/"
                for i in range(editor.palette.topLevelItemCount())
            )
            # Exercise the actual visual creation form and normal Ctrl+S.
            menu = editor.code_workspace.findChild(W.QToolButton).menu()
            from node_designer import NodeDesigner
            def create_node():
                dialog = app.activeModalWidget()
                assert isinstance(dialog, NodeDesigner)
                dialog.title.setText("Personal Tint")
                dialog.function_name.setText("Personal_Tint")
                dialog.accept()
            C.QTimer.singleShot(0, create_node)
            menu.actions()[0].trigger()
            code = editor.code_workspace.editor()
            path = code.path
            assert path.parent == directory.resolve() and not code.document().isModified()
            QTest.keyClick(code, C.Qt.Key.Key_S, C.Qt.KeyboardModifier.ControlModifier)
            app.processEvents()
            assert path.is_file() and not code.document().isModified()
            assert len(entry_items(editor)) == 1
            key = next(iter(entry_items(editor)))
            editor.workspaces.setCurrentWidget(editor.view)
            item = entry_items(editor)[key]
            editor.palette.scrollToItem(item)
            app.processEvents()
            QTest.mouseClick(
                editor.palette.viewport(),
                C.Qt.MouseButton.LeftButton,
                C.Qt.KeyboardModifier.NoModifier,
                editor.palette.visualItemRect(item).center(),
            )
            QTest.mouseDClick(
                editor.palette.viewport(),
                C.Qt.MouseButton.LeftButton,
                C.Qt.KeyboardModifier.NoModifier,
                editor.palette.visualItemRect(item).center(),
            )
            app.processEvents()
            assert editor.selected is not None, (
                editor.status.text(),
                editor.palette.isVisible(),
                editor.palette.visualItemRect(item),
            )
            node = editor.items[editor.selected]
            node_id = node.data["id"]
            assert node.data["input_ports"][1]["label"] == "Strength"
            assert node.data["outputs"][0]["label"] == "Result"
            assert node.width == 300 and node.preview_rect.width() == 128
            assert any(
                M.resolve(editor.graph, d["path"]) == path
                for d in editor.graph["material"]["usl"]
            )
            # Label and appearance edits preserve IDs, ports, connections and local defaults.
            uv = next(n for n in editor.fn["nodes"] if n["op"] == "literal")
            D.connect(editor.graph, uv["id"], node_id, 0)
            link = list(node.data["inputs"][0])
            editor.open_code_path(path)
            code = editor.code_workspace.editor()
            code.setPlainText(
                code.toPlainText()
                .replace('"Strength"', '"Gain"')
                .replace('"width":300', '"width":360')
            )
            assert editor.save_current_document(), (editor.workspaces.currentIndex(), editor.code_workspace.editor(), editor.status.text(), editor.code_workspace.status.text())
            app.processEvents()
            node = editor.items[node_id]
            assert node.width == 360 and node.data["inputs"][0] == link
            assert node.data["input_ports"][1]["label"] == "Gain"
            material = folder / "Custom.material"
            M.save(editor.graph, material)
            assert (
                D.node_map(D.function(M.load(material)))[node_id]["inputs"][0] == link
            )

            nested = directory / "Procedural"
            nested.mkdir()
            multi = nested / "channels.usl"
            multi.write_text(MULTI, encoding="utf-8")
            wait(
                lambda: any(
                    v["function"] == "custom_channels"
                    for v in editor.custom_library.entries.values()
                ),
                "Nested custom file was not discovered",
            )
            multi_key = next(
                k
                for k, v in editor.custom_library.entries.items()
                if v["function"] == "custom_channels"
            )
            editor.add(multi_key)
            channels = editor.items[editor.selected]
            assert [
                (p["name"], p["type"], p["label"]) for p in channels.data["outputs"]
            ] == [("color", "vec4", "RGBA"), ("mask", "float", "Mask")]
            output = next(n for n in editor.fn["nodes"] if n["op"] == "return")
            D.connect(editor.graph, channels.data["id"], output["id"], 0, "color")
            original_source = D.emit(editor.graph)[0]
            M.save(editor.graph, folder / "Multi.material")
            assert D.emit(M.load(folder / "Multi.material"))[0] == original_source
            targets = [
                (channels.data["id"], "color", "color"),
                (channels.data["id"], "mask", "scalar"),
            ]
            source = D.emit(editor.graph, preview_targets=targets)[0]
            recipe = prepare_source(
                source,
                build,
                backend,
                folder / "outputs.usl",
                folder / "cache",
                mesh="Quad",
            )
            native = NativeViewport(build, backend)
            pixels = native.thumbnails(recipe, (224, 112))
            image = G.QImage(
                pixels, 224, 112, 224 * 4, G.QImage.Format.Format_RGBA8888
            ).copy()
            rgba = image.pixelColor(56, 56)
            mask = image.pixelColor(168, 56)
            assert abs(rgba.red() - 51) <= 1 and abs(rgba.blue() - 204) <= 1
            assert (
                abs(mask.red() - 51) <= 1 and mask.red() == mask.green() == mask.blue()
            )
            image.save(str(folder / "custom-outputs.png"))
            native.close()
            native = None

            # Invalid drafts remain editable on disk and surface as catalog errors.
            bad = directory / "broken.usl"
            bad.write_text("module Broken\ndef broken(\n", encoding="utf-8")
            wait(
                lambda: str(bad.resolve()) in editor.custom_library.errors,
                "Invalid custom file lacked diagnostics",
            )
            assert multi_key in entry_items(editor)
            bad.write_text(
                'module Fixed\n# @node {"title":"Fixed Node"}\ndef fixed(value: float) -> float:\n    return value\n',
                encoding="utf-8",
            )
            wait(
                lambda: any(
                    e["function"] == "fixed"
                    for e in editor.custom_library.entries.values()
                ),
                "Corrected node did not reappear",
            )
            assert str(bad.resolve()) not in editor.custom_library.errors
            restart = CustomNodeLibrary(directory)
            assert set(restart.entries) == set(editor.custom_library.entries)
            reopened = Editor(args)
            reopened.live.setChecked(False)
            assert set(reopened.custom_library.entries) == set(restart.entries)
            assert not any(
                n.get("function") == "custom_channels" for n in reopened.fn["nodes"]
            )
            editor.workspaces.setCurrentWidget(editor.view)
            editor.frame(all_nodes=True)
            editor.render()
            wait(
                lambda: not editor.busy and not editor.pending and not editor.picture.configuring,
                "Custom material did not compile",
            )
            assert editor.picture.recipe, editor.status.text()
            wait(
                lambda: channels.data["id"] in editor.node_previews.images,
                "Custom output thumbnail did not render in the graph",
            )
            app.processEvents()
            editor.grab().save(str(folder / "custom-library.png"))
            print(
                backend
                + ": code-editor authoring, automatic Custom/ discovery, live labels/style, multi-output GPU pixels, draft recovery and restart persistence passed",
                flush=True,
            )
        finally:
            watchdog.stop()
            if native:
                native.close()
            for current in (reopened, editor):
                if current:
                    for i in range(current.code_workspace.tabs.count()):
                        current.code_workspace.tabs.widget(i).document().setModified(
                            False
                        )
                    current.undo.setClean()
                    current.close()
            app.processEvents()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--build-dir", type=Path, required=True)
    parser.add_argument("--backend", default="OpenGL")
    args = parser.parse_args()
    run(args.build_dir.resolve(), args.backend)
