"""Release-bundle integration check, invoked by tools/package_usl_editor.py."""

import argparse
import json
from pathlib import Path
import time
import traceback

from app_paths import FROZEN, ROOT, DEFAULT_BUILD, settings_file, preview_directory


def main(argv):
    parser = argparse.ArgumentParser()
    parser.add_argument("report", type=Path)
    parser.add_argument("--backend", default="OpenGL")
    args = parser.parse_args(argv)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    result = {
        "ok": False,
        "frozen": FROZEN,
        "assets": str(ROOT),
        "backend": args.backend,
    }
    editor = None
    try:
        from graph_editor import C, W, Editor

        app = W.QApplication([])
        editor = Editor(
            argparse.Namespace(
                graph=None, code=None, build_dir=DEFAULT_BUILD, backend=args.backend
            )
        )
        editor.live.setChecked(False)
        editor.show()
        errors = []
        editor.picture.failed.connect(errors.append)

        def wait(predicate, label, timeout=40):
            deadline = time.monotonic() + timeout
            while not predicate():
                if time.monotonic() > deadline:
                    raise RuntimeError(label + ": " + editor.status.text())
                app.processEvents()
                time.sleep(0.01)
            app.processEvents()
            assert not errors, errors

        from custom_nodes import CustomNodeLibrary
        assert len(editor.builtin_library.entries) >= 50, editor.builtin_library.errors
        noise_entry = next(k for k, e in editor.builtin_library.entries.items() if e["function"] == "noise_texture")
        editor.add(noise_entry)
        result["builtin_nodes"] = len(editor.builtin_library.entries)
        result["builtin_directory"] = str(editor.builtin_library.directory)

        code = editor.new_custom_node("Package Custom")
        custom_path = code.path
        assert editor.save_current_document()
        custom_key = next(
            key
            for key, entry in editor.custom_library.entries.items()
            if entry["path"] == custom_path
        )
        editor.add(custom_key)
        custom_node = editor.items[editor.selected]
        assert (
            custom_node.width == 300
            and custom_node.data["input_ports"][1]["label"] == "Strength"
        )
        assert custom_key in CustomNodeLibrary(editor.custom_library.directory).entries
        result["custom_directory"] = str(editor.custom_library.directory)
        result["custom_nodes"] = len(editor.custom_library.entries)
        # Exercise the visual editor and a nested custom function in the frozen
        # app, not only its programmatic text-buffer creation helper.
        import node_definition as N
        from node_designer import NodeDesigner
        composite_path = editor.reserve_custom_path("Package_Composite")
        model = N.new_definition("Package Composite")
        model["function"] = composite_path.stem
        designer = NodeDesigner(model, composite_path, "", editor.node_entries(), editor.code_workspace.compiler(), editor)
        designer.show()
        index = next(i for i in range(designer.node_choice.count()) if designer.node_choice.itemData(i)["path"] == custom_path)
        designer.node_choice.setCurrentIndex(index)
        designer.add_call()
        designer.outputs.cellWidget(0, 3).setEditText(designer.calls[0]["name"])
        designer.accept()
        wait(lambda: not designer.checking, "visual node compiler check")
        assert designer.generated, designer.status.text()
        composite_path.write_text(designer.generated, encoding="utf-8")
        editor.refresh_custom_nodes()
        composite_key = next(k for k, e in editor.custom_library.entries.items() if e["path"] == composite_path)
        editor.add(composite_key)
        result["visual_node_designer"] = result["nested_custom_nodes"] = True
        editor.workspaces.setCurrentWidget(editor.view)
        editor.frame(all_nodes=True)
        editor.render()
        wait(lambda: not editor.busy and not editor.pending and not editor.picture.configuring, "material compilation")
        assert editor.picture.recipe, editor.status.text()
        native = editor.picture.native
        wait(lambda: native.frames >= 5, "Core material frames")
        editor.picture.capture(args.report.with_suffix(".material.png"))
        result["material_frames"] = native.frames
        editor.preview_dock.setFloating(True)
        floating_frames = native.frames
        wait(lambda: native.frames >= floating_frames + 2, "floating Core viewport")
        editor.preview_dock.setFloating(False)
        docked_frames = native.frames
        wait(lambda: native.frames >= docked_frames + 2, "reattached Core viewport")
        result["docking"] = True
        # Exercise the frozen modules and the same native device used for node
        # output atlases, rather than verifying only the main material viewport.
        wait(lambda: editor.node_previews.atlases > 0, "node output atlas")
        assert sum(item.image is not None for item in editor.items.values()) >= 3
        vector = next(
            item
            for item in editor.items.values()
            if item.data["op"] == "literal" and item.data["type"] == "vec4"
        )
        revision = editor.shader_revision
        vector.toggle("value")
        assert len(vector.fields) == 4 and editor.shader_revision == revision
        result["node_atlases"] = editor.node_previews.atlases

        import graph_document as D
        import material_document as M
        assert {"principled_bsdf", "unlit_surface"} <= set(editor.available_outputs())
        # Shipped material references resolve to writable USL, not bundled copies.
        linked = M.load(ROOT / "res/materials/Principled.material")
        assert editor.builtin_library.contains(linked["library"]["principled_bsdf"]["path"])
        key = next(k for k, e in editor.builtin_library.entries.items() if e["function"] == "principled_bsdf")
        editor.add(key)
        assert len(M.output_nodes(editor.graph)) == 2 and M.is_pbr(editor.graph)
        editor.delete_selected()
        assert len(M.output_nodes(editor.graph)) == 1
        editor.inspect_code(vector.data)
        assert editor.code_workspace.editor().path.is_file()
        assert D.node_map(editor.fn)[vector.data["id"]]["op"] == "call"
        assert editor.builtin_library.contains(editor.code_workspace.editor().path)
        result["editable_embedded_source"] = result["surface_outputs"] = True
        result["renderer_pid"] = native.device.process.pid

        # Verify the bundled language service, compiler, source imports, DXC and
        # SPIRV-Cross by checking and previewing an unsaved post-process buffer.
        editor.open_code_path(ROOT / "res/shaders/post.usl")
        code = editor.code_workspace.editor()
        original = code.toPlainText()
        code.setPlainText(original.replace("color = sample", "color = 0.6 * sample"))
        editor.code_workspace.check()
        wait(lambda: not editor.code_workspace.checking, "source check")
        assert (
            editor.code_workspace.status.text() == "USL check passed"
        ), editor.code_workspace.status.text()
        editor.code_workspace.previewRequested.emit()
        wait(lambda: not editor.busy and not editor.pending and not editor.picture.configuring, "post compilation")
        assert editor.picture.recipe["mode"] == 1, editor.status.text()
        assert editor.picture.native is native, "Post preview replaced the Core device"
        frames, configurations = native.frames, native.configurations
        wait(lambda: native.frames >= frames + 5, "Core post frames")
        editor.picture.capture(args.report.with_suffix(".post.png"))
        code.setPlainText("shader Invalid\ndef frag(\n")
        editor.render()
        wait(
            lambda: not editor.busy and not editor.pending and not editor.picture.configuring, "invalid source diagnostics"
        )
        assert native.configurations == configurations
        assert editor.diagnostics.topLevelItemCount(), "Missing compiler diagnostics"
        assert native.frames > frames
        assert (ROOT / "res/shaders/post.usl").read_text() == original
        assert editor.view.scene().items(), "Empty node graph"
        result.update(
            ok=True,
            post_frames=native.frames,
            settings=str(settings_file()),
            cache=str(preview_directory(DEFAULT_BUILD)),
        )
        # Include the normal window chrome and graph in the release QA artifact.
        editor.grab().save(str(args.report.with_suffix(".editor.png")))
    except Exception:
        result["error"] = traceback.format_exc()
    finally:
        if editor is not None:
            for index in range(editor.code_workspace.tabs.count()):
                editor.code_workspace.tabs.widget(index).document().setModified(False)
            editor.undo.setClean()
            editor.close()
            import shiboken6

            shiboken6.delete(editor)
        args.report.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return 0 if result["ok"] else 1
