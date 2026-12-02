"""Embedded USL editing and multiple material outputs, through the actual editor actions."""

import argparse
import copy
from pathlib import Path
import subprocess
import sys
import tempfile

PROJECT_ROOT = Path(__file__).resolve().parents[1]
ROOT = PROJECT_ROOT / "assets"
sys.path.insert(0, str(PROJECT_ROOT / "src"))
from app_paths import TOOLS_ROOT
sys.path.insert(0, str(TOOLS_ROOT / "graph-ui"))
from graph_editor import C, W, Editor
import graph_document as D
import material_document as M
from embedded_nodes import expose_source


def run(build):
    app = W.QApplication([])
    editor = Editor(argparse.Namespace(graph=None, code=None, build_dir=build, backend="OpenGL"))
    editor.live.setChecked(False)
    editor.node_previews.enabled.setChecked(False)
    editor.show()
    app.processEvents()
    try:
        # The picker discovers outputs even when a material imports no output module.
        assert {"principled_bsdf", "unlit_surface"} <= set(editor.available_outputs())
        original = M.active_output(editor.graph)
        editor.change_output("principled_bsdf", original["id"])
        original = M.active_output(editor.graph)
        assert {"albedo", "normal", "metallic", "roughness", "emission", "alpha"} <= {p["name"] for p in original["input_ports"]}
        assert M.is_pbr(editor.graph)
        key = next(k for k, e in editor.builtin_library.entries.items() if e["function"] == "unlit_surface")
        editor.add(key)
        second = M.active_output(editor.graph)
        assert len(M.output_nodes(editor.graph)) == 2 and not M.is_pbr(editor.graph)
        source = D.emit(editor.graph)[0]
        assert "return unlit_surface(" in source and "return principled_bsdf(" not in source
        editor.activate_output(original["id"])
        assert M.is_pbr(editor.graph)
        editor.view.scene().clearSelection()
        editor.items[original["id"]].setSelected(True)
        editor.delete_selected()
        assert len(M.output_nodes(editor.graph)) == 1 and M.active_output(editor.graph)["id"] == second["id"]
        editor.view.scene().clearSelection()
        editor.items[second["id"]].setSelected(True)
        editor.delete_selected()
        assert len(M.output_nodes(editor.graph)) == 1 and "at least one" in editor.status.text()
        editor.undo.undo()
        assert len(M.output_nodes(editor.graph)) == 2 and M.active_output(editor.graph)["id"] == original["id"]

        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            material = folder / "outputs.material"
            M.save(editor.graph, material)
            restored = M.load(material)
            assert len(M.output_nodes(restored)) == 2 and M.is_pbr(restored)
            editor.activate_output(second["id"])
            editor.builtin_library.directory = folder / "builtins"
            editor.add("vec4")
            vector = editor.items[editor.selected].data
            editor.add("float")
            scalar = editor.items[editor.selected].data
            scalar["value"] = "0.37"
            D.connect(editor.graph, scalar["id"], vector["id"], 0)
            D.connect(editor.graph, vector["id"], second["id"], 0)
            editor.inspect_code(vector)
            vector = editor.items[vector["id"]].data
            assert vector["op"] == "call" and vector["inputs"][0] == [scalar["id"], "value"]
            assert {p["name"] for p in vector["outputs"]} == {"value", "x", "y", "z", "w"}
            code = editor.code_workspace.editor()
            assert not code.isReadOnly()
            code.setPlainText(code.toPlainText().replace("return vec4(p_0, p_1, p_2, p_3)", "return vec4(p_0 * 0.5, p_1, p_2, p_3)"))
            assert editor.save_current_document(), (editor.workspaces.currentIndex(), editor.code_workspace.editor(), editor.status.text(), editor.code_workspace.status.text())
            assert "p_0 * 0.5" in code.path.read_text()
            assert vector["function"] in M.read_library(code.path)
            if sys.platform == "win32":
                # Simulate a compiler holding a source read handle during Save.
                import ctypes
                from ctypes import wintypes
                import threading
                kernel = ctypes.WinDLL("kernel32", use_last_error=True)
                kernel.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                                              wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
                kernel.CreateFileW.restype = wintypes.HANDLE
                kernel.CloseHandle.argtypes = [wintypes.HANDLE]
                handle = kernel.CreateFileW(str(code.path), 0x80000000, 3, None, 3, 0x80, None)
                assert handle != wintypes.HANDLE(-1).value, ctypes.get_last_error()
                release = threading.Timer(0.05, kernel.CloseHandle, args=[handle])
                release.start()
                try:
                    assert editor.save_current_document(), "Save failed while a compiler briefly held the source"
                finally:
                    release.join()
            # Every embedded primitive has a real implementation, including
            # texture sampling and scalar/vector constructors.
            M.add_input(editor.graph, "SourceTexture", "texture2D", editor.graph["material"]["images"][0]["id"])
            for operation in (*D.BUILTINS, "float", "vec2", "vec3", "vec4", "UV", "Sample Texture2D", "Input:SourceTexture", "Image:" + editor.graph["material"]["images"][0]["id"]):
                node = M.add_node(editor.graph, operation)
                expose_source(editor.graph, node, folder / "builtins")
                assert node["op"] == "call" and node["function"] in editor.graph["library"]
            # The final image wrapper exercises resource arguments in emitted
            # code, rather than merely checking unused helper declarations.
            D.connect(editor.graph, node["id"], second["id"], 0)
            generated = folder / "edited.usl"
            generated.write_text(D.emit(editor.graph)[0])
            checked = subprocess.run([str(build / "lib/usl/uslc.exe"), str(generated), "--check"], capture_output=True, text=True)
            assert checked.returncode == 0, checked.stderr + checked.stdout
            from shader_graph import prepare_source
            prepare_source(generated.read_text(), build, "OpenGL", folder / "cooked.usl", folder / "cache", generated, mesh="Quad")
            M.save(editor.graph, material)
            loaded = M.load(material)
            assert D.emit(loaded)[0] == D.emit(editor.graph)[0]
        print("Editable embedded USL, preserved vector connections, output discovery/add/change/activate/delete/undo/save/load and compiler checks passed", flush=True)
    finally:
        for i in range(editor.code_workspace.tabs.count()):
            editor.code_workspace.tabs.widget(i).document().setModified(False)
        editor.undo.setClean()
        editor.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--build-dir", type=Path, required=True)
    run(parser.parse_args().build_dir.resolve())
