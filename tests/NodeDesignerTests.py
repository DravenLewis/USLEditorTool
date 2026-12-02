"""Actual custom-node forms, nested USL calls, interface migration and GPU results."""

import argparse
import copy
from pathlib import Path
import subprocess
import sys
import tempfile
import time

PROJECT_ROOT = Path(__file__).resolve().parents[1]
ROOT = PROJECT_ROOT / "assets"
sys.path.insert(0, str(PROJECT_ROOT / "src"))
from app_paths import TOOLS_ROOT
sys.path.insert(0, str(TOOLS_ROOT / "graph-ui"))
from graph_editor import C, G, W, Editor
from node_designer import NodeDesigner
import node_definition as N
import material_document as M
import graph_document as D
from native_viewport import NativeViewport
from shader_graph import prepare_source


def wait(predicate, message, timeout=40):
    deadline = time.monotonic() + timeout
    while not predicate() and time.monotonic() < deadline:
        W.QApplication.processEvents()
        time.sleep(0.01)
    assert predicate(), message
    W.QApplication.processEvents()


def exercise(build, backend):
    app = W.QApplication([])
    folder = build / "artifacts/node-designer" / backend
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="Ignis visual nodes ") as temporary:
        directory = Path(temporary)
        child_path = directory / "channels.usl"
        original = '''module Channels
class ChannelsResult:
    color: vec4
    mask: float
# @color #375a98
# @node {"title":"Channels","category":"Color","inputs":{"tint":"Tint"},"defaults":{"tint":"vec4(0.2, 0.4, 0.8, 1.0)"},"outputs":{"color":"Color","mask":"Mask"}}
def channels(tint: vec4) -> ChannelsResult:
    result = ChannelsResult()
    result.color = tint
    result.mask = tint.r
    return result
'''
        child_path.write_text(original)
        editor = Editor(argparse.Namespace(graph=None, code=None, build_dir=build, backend=backend, custom_dir=directory))
        editor.live.setChecked(False)
        editor.node_previews.enabled.setChecked(False)
        editor.show()
        app.processEvents()
        native = None
        try:
            errors = []
            def create_form():
                try:
                    dialog = app.activeModalWidget()
                    assert isinstance(dialog, NodeDesigner)
                    dialog.title.setText("Layered color")
                    dialog.function_name.setText("layered_color")
                    dialog.inputs.item(0, 0).setText("tint")
                    dialog.inputs.item(0, 3).setText("vec4(0.2, 0.4, 0.8, 1.0)")
                    dialog.inputs.removeRow(1)
                    index = next(i for i in range(dialog.node_choice.count()) if dialog.node_choice.itemData(i)["function"] == "channels")
                    dialog.node_choice.setCurrentIndex(index)
                    dialog.add_call()
                    call = dialog.calls[0]
                    dialog.outputs.item(0, 0).setText("color")
                    dialog.outputs.cellWidget(0, 3).setEditText(call["name"] + ".color")
                    dialog.add_port(dialog.outputs, N.new_port("mask", "float", "Mask", expression=call["name"] + ".mask"))
                    dialog.refresh_preview()
                    dialog.tabs.setCurrentIndex(2)
                    dialog.grab().save(str(folder / "create.png"))
                    dialog.checked.connect(lambda result: (errors.append(result[1]), dialog.reject()) if result[1] else None)
                    dialog.accept()
                except Exception as error:
                    errors.append(str(error))
                    app.activeModalWidget().reject()
            C.QTimer.singleShot(0, create_form)
            # Use the real New > Custom node action.
            editor.code_workspace.findChild(W.QToolButton).menu().actions()[0].trigger()
            assert not errors, errors
            parent_path = directory / "layered_color.usl"
            assert parent_path.is_file(), editor.status.text()
            parent = N.load_definition(parent_path.read_text(), parent_path, "layered_color")
            assert len(parent["outputs"]) == 2 and len(parent["calls"]) == 1
            assert parent["calls"][0]["arguments"]["tint"] == "tint"
            assert not editor.code_workspace.editor().document().isModified()
            key = next(k for k, e in editor.custom_library.entries.items() if e["function"] == "layered_color")
            editor.add(key)
            node_id = editor.selected
            node = editor.items[node_id].data
            out = M.active_output(editor.graph)
            D.connect(editor.graph, node_id, out["id"], 0, "color")
            literal = next(n for n in editor.fn["nodes"] if n["op"] == "literal" and n["type"] == "vec4")
            D.connect(editor.graph, literal["id"], node_id, 0)
            older_material = folder / "before-interface-edit.material"
            M.save(editor.graph, older_material)

            # Rename/reorder ports in the form. Existing wires track stable IDs.
            def edit_form():
                dialog = app.activeModalWidget()
                try:
                    assert isinstance(dialog, NodeDesigner)
                    dialog.inputs.item(0, 0).setText("base_color")
                    dialog.inputs.item(0, 2).setText("Base Color")
                    dialog.outputs.item(0, 0).setText("rgba")
                    dialog.outputs.item(0, 2).setText("RGBA")
                    dialog.outputs.selectRow(1)
                    dialog.move_port(dialog.outputs, -1)
                    dialog.color_value = "#ad93e9"
                    dialog.update_color()
                    dialog.refresh_preview()
                    dialog.tabs.setCurrentIndex(3)
                    dialog.grab().save(str(folder / "edit.png"))
                    dialog.checked.connect(lambda result: (errors.append(result[1]), dialog.reject()) if result[1] else None)
                    dialog.accept()
                except Exception as error:
                    errors.append(str(error))
                    dialog.reject()
            C.QTimer.singleShot(0, edit_form)
            editor.edit_node_definition(parent_path, "layered_color")
            assert not errors, errors
            node = editor.items[node_id].data
            assert node["input_ports"][0]["name"] == "base_color" and node["inputs"][0] == [literal["id"], "value"]
            assert M.active_output(editor.graph)["inputs"][0] == [node_id, "rgba"]
            assert [p["name"] for p in node["outputs"]] == ["mask", "rgba"]
            assert "layered_color(base_color: vec4)" in parent_path.read_text()
            assert "channels(base_color)" in parent_path.read_text()
            assert M.read_library(parent_path)["layered_color"]["meta"]["preview"]["output"] == "rgba"
            reopened = M.load(older_material)
            reopened_node = D.node_map(D.function(reopened))[node_id]
            assert reopened_node["input_ports"][0]["name"] == "base_color"
            assert reopened_node["inputs"][0] == [literal["id"], "value"]
            assert M.active_output(reopened)["inputs"][0] == [node_id, "rgba"]
            editor.undo.undo()
            assert editor.items[node_id].data["input_ports"][0]["name"] == "tint"
            assert M.active_output(editor.graph)["inputs"][0] == [node_id, "color"]
            editor.undo.redo()
            assert M.active_output(editor.graph)["inputs"][0] == [node_id, "rgba"]

            # An existing handwritten node keeps its body in a private helper.
            child_before = N.load_definition(original, child_path, "channels")
            child_after = copy.deepcopy(child_before)
            child_after["inputs"][0]["name"] = "base"
            child_after["outputs"][0]["name"] = "rgba"
            child_after["meta"]["style"]["color"] = "#aa77dd"
            rewritten = N.generate(child_after, original, child_path)
            editor.apply_node_definition(child_path, rewritten, child_before, N.load_definition(rewritten, child_path, "channels"))
            assert "result.mask = tint.r" in child_path.read_text()
            assert child_path.read_text().count("def ignis_impl_channels(") == 1
            assert "channels_1.rgba" in parent_path.read_text()
            assert M.read_library(child_path)["channels"]["meta"]["style"]["color"] == "#aa77dd"
            editor.undo.undo()
            assert child_path.read_text() == original and "channels_1.color" in parent_path.read_text()
            editor.undo.redo()
            source = D.emit(editor.graph)[0]
            checked = subprocess.run([str(build / "lib/usl/uslc.exe"), str(parent_path), "--check"], capture_output=True, text=True)
            assert checked.returncode == 0, checked.stderr
            material = folder / "layered.material"
            M.save(editor.graph, material)
            assert D.emit(M.load(material))[0] == source

            # A recursive composition and an invalid expression cannot be saved.
            invalid = N.load_definition(parent_path.read_text(), parent_path, "layered_color")
            invalid["calls"][0]["path"] = str(parent_path)
            try:
                N.generate(invalid, parent_path.read_text(), parent_path)
            except ValueError as error:
                assert "itself" in str(error)
            else:
                raise AssertionError("Recursive node composition accepted")
            invalid = N.load_definition(parent_path.read_text(), parent_path, "layered_color")
            invalid["outputs"][0]["expression"] = "missing_name"
            dialog = NodeDesigner(invalid, parent_path, parent_path.read_text(), editor.node_entries(), editor.code_workspace.compiler(), editor)
            dialog.show()
            before_file = parent_path.read_text()
            dialog.accept()
            wait(lambda: not dialog.checking, "Invalid generated code check did not finish")
            assert dialog.generated is None and "missing_name" in dialog.status.text()
            dialog.reject()
            assert parent_path.read_text() == before_file

            # Text edits made after visual authoring remain the implementation.
            manual = N.new_definition("manual")
            manual_path = directory / "manual.usl"
            manual_source = N.generate(manual, "", manual_path).replace("return color * amount", "return color * amount * 0.5")
            manual_model = N.load_definition(manual_source, manual_path, "manual")
            manual_model["inputs"][0]["name"] = "base"
            preserved = N.generate(manual_model, manual_source, manual_path)
            assert "return color * amount * 0.5" in preserved
            assert "ignis_impl_manual(base, amount)" in preserved

            # Render real composed outputs with defaults through the selected GPU.
            graph = M.new()
            M.add_library(graph, parent_path)
            composed = M.add_node(graph, "layered_color")
            targets = [(composed["id"], "rgba", "color"), (composed["id"], "mask", "scalar")]
            recipe = prepare_source(D.emit(graph, preview_targets=targets)[0], build, backend, folder / "nested.usl", folder / "cache", mesh="Quad")
            native = NativeViewport(build, backend)
            pixels = native.thumbnails(recipe, (224, 112))
            image = G.QImage(pixels, 224, 112, 896, G.QImage.Format.Format_RGBA8888).copy()
            rgba, mask = image.pixelColor(56, 56), image.pixelColor(168, 56)
            assert abs(rgba.red() - 51) <= 1 and abs(rgba.blue() - 204) <= 1, rgba.name()
            assert abs(mask.red() - 51) <= 1 and mask.red() == mask.green() == mask.blue(), mask.name()
            image.save(str(folder / "nested.png"))
            print(backend + ": visual create/edit, nested custom calls, typed ports, preserved handwritten body, live wire migration, dependent regeneration, undo/redo, compiler validation and GPU outputs passed", flush=True)
        finally:
            if native:
                native.close()
            for i in range(editor.code_workspace.tabs.count()):
                editor.code_workspace.tabs.widget(i).document().setModified(False)
            editor.undo.setClean()
            editor.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--build-dir", type=Path, required=True)
    parser.add_argument("--backend", default="OpenGL")
    args = parser.parse_args()
    exercise(args.build_dir.resolve(), args.backend)
