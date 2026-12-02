"""Qt editing gestures and the exact VS Code language engine used by the standalone app."""

import argparse
from pathlib import Path
import sys
import time

PROJECT_ROOT = Path(__file__).resolve().parents[1]
ROOT = PROJECT_ROOT / "assets"
sys.path.insert(0, str(PROJECT_ROOT / "src"))
from graph_editor import C, G, W, Editor
from code_editor import CodeEditor
from language_service import LanguageService
from PySide6.QtTest import QTest


def wait_until(app, predicate, seconds=10):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        app.processEvents()
        QTest.qWait(20)
        if predicate():
            return
    raise AssertionError("Asynchronous editor action timed out")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--build-dir", type=Path, required=True)
    args = parser.parse_args()
    args.build_dir = args.build_dir.resolve()
    args.graph = None
    args.backend = "Vulkan"
    args.code = None
    app = W.QApplication.instance() or W.QApplication([])
    service = LanguageService()
    directory = args.build_dir / "artifacts/standalone-editor"
    directory.mkdir(parents=True, exist_ok=True)
    helper = directory / "helper.usl"
    helper.write_text(
        "module Helpers\ndef imported_tint(value: vec4) -> vec4:\n    return value\n",
        encoding="utf-8",
    )
    text = 'module Main\nimport "helper.usl"\nuniform Draw(binding=0):\n    tint: vec4\ndef work(color: vec4) -> vec4:\n    local = imported_tint(color)\n    return local.'
    items = service.complete(text, directory / "main.usl", 6, len("    return local."))
    assert {"rgb", "rgba", "a"} <= {i["name"] for i in items}
    members = service.complete(
        text.replace("return local.", "return Draw."),
        directory / "main.usl",
        6,
        len("    return Draw."),
    )
    assert [i["name"] for i in members] == ["tint"]
    symbols = service.complete(
        text.replace("return local.", "return imported_"),
        directory / "main.usl",
        6,
        len("    return imported_"),
    )
    assert symbols[0]["name"] == "imported_tint"
    assert service.complete("# local.", directory / "main.usl", 0, 8) == []
    imports = service.complete('import "hel', directory / "main.usl", 0, 11)
    assert any(i["name"] == "helper.usl" for i in imports)
    hint = service.request(
        "signature",
        "module Main\ndef f() -> float:\n    return sin(",
        directory / "main.usl",
        2,
        len("    return sin("),
    )
    assert "sin(" in hint["detail"]
    service.buffers[str(helper)] = (
        "module Helpers\ndef new_unsaved(value: vec4) -> vec4:\n    return value\n"
    )
    items = service.complete(
        'module Main\nimport "helper.usl"\ndef f() -> vec4:\n    return new_',
        directory / "main.usl",
        3,
        len("    return new_"),
    )
    assert any(i["name"] == "new_unsaved" for i in items)
    editor = Editor(args)
    editor.live.setChecked(False)
    editor.show()
    app.processEvents()
    workspace = editor.code_workspace
    path = directory / "editable.usl"
    path.write_text(
        "module Editable\ndef edit_node(color: vec4) -> vec4:\n    return color\n",
        encoding="utf-8",
    )
    editor.open_code_path(path)
    code = workspace.editor()
    try:
        cursor = code.textCursor()
        cursor.movePosition(G.QTextCursor.MoveOperation.End)
        code.setTextCursor(cursor)
        QTest.keyClicks(code, "# saved")
        QTest.keyClick(code, C.Qt.Key.Key_S, C.Qt.KeyboardModifier.ControlModifier)
        app.processEvents()
        assert "# saved" in path.read_text()
        assert not code.document().isModified()
        assert editor.path is None, "Code Save triggered material Save"
        code.setPlainText(
            "module Editable\ndef edit_node(color: vec4) -> vec4:\n    return color."
        )
        cursor = code.textCursor()
        cursor.movePosition(G.QTextCursor.MoveOperation.End)
        code.setTextCursor(cursor)
        code.setFocus()
        QTest.keyClick(code, C.Qt.Key.Key_Space, C.Qt.KeyboardModifier.ControlModifier)
        app.processEvents()
        assert code.popup.popup().isVisible()
        label = next(
            label
            for label in code.popup.model().stringList()
            if label.startswith("rgba ")
        )
        code.insert_completion(label)
        assert code.toPlainText().endswith("color.rgba")
        code.setPlainText("module Editable\ndef edit_node(color: vec4) -> vec4:")
        cursor = code.textCursor()
        cursor.movePosition(G.QTextCursor.MoveOperation.End)
        code.setTextCursor(cursor)
        QTest.keyClick(code, C.Qt.Key.Key_Return)
        QTest.keyClicks(code, "return color")
        assert code.toPlainText().endswith("\n    return color")
        QTest.keyClick(code, C.Qt.Key.Key_Z, C.Qt.KeyboardModifier.ControlModifier)
        assert (
            code.toPlainText()
            != "module Editable\ndef edit_node(color: vec4) -> vec4:\n    return color"
        ), "Code undo was stolen by graph Undo"
        code.setPlainText(
            "module Editable\ndef edit_node(color: vec4) -> vec4:\n    return color\n"
        )
        code.document().setModified(False)
        workspace.check()
        # Formatting can change the Qt revision while the compiler is working.
        code.highlighter.rehighlight()
        wait_until(app, lambda: not workspace.checking)
        assert workspace.status.text() == "USL check passed", workspace.status.text()
        workspace.check()
        code.insertPlainText("# changed while checking\n")
        wait_until(app, lambda: not workspace.checking)
        assert workspace.status.text() == "Buffer changed during check. Press F7 again."
        code.setPlainText(
            "module Editable\ndef edit_node(color: vec4) -> vec4:\n    return absent_name\n"
        )
        workspace.check()
        wait_until(app, lambda: not workspace.checking)
        assert workspace.status.text() == "USL check failed"
        assert 2 in code.errors
        assert workspace.diagnostics.topLevelItemCount() > 0
        code.setPlainText(
            "module Editable\ndef edit_node(color: vec4) -> vec4:\n    return color\n"
        )
        workspace.save_file()
        workspace.use_in_material()
        assert "edit_node" in editor.graph["library"]
        editor.add("edit_node")
        assert any(n.get("function") == "edit_node" for n in editor.fn["nodes"])
        # Orbit and zoom controls update the camera and invalidate the pending preview generation.
        editor.workspaces.setCurrentWidget(editor.view)
        editor.mesh.setCurrentText("Suzanne")
        editor.preview_timer.stop()
        generation = editor.generation
        start = C.QPoint(100, 100)
        end = C.QPoint(150, 125)
        QTest.mousePress(
            editor.picture,
            C.Qt.MouseButton.LeftButton,
            C.Qt.KeyboardModifier.NoModifier,
            start,
        )
        QTest.mouseMove(editor.picture, end, 30)
        QTest.mouseRelease(
            editor.picture,
            C.Qt.MouseButton.LeftButton,
            C.Qt.KeyboardModifier.NoModifier,
            end,
        )
        assert editor.generation > generation
        assert editor.picture.yaw != 25
        editor.picture.reset()
        assert editor.picture.yaw == 25 and editor.picture.pitch == 18
        editor.preview_timer.stop()
        editor.workspaces.setCurrentWidget(workspace)
        code.setFocus()
        app.processEvents()
        editor.grab().save(str(directory / "code-editor.png"))
        print(
            "Shared VS Code imports, scope, members, swizzles, signatures, unsaved buffers; Qt completions, indentation, shortcuts, diagnostics, library authoring and orbit passed"
        )
    finally:
        for i in range(workspace.tabs.count()):
            workspace.tabs.widget(i).document().setModified(False)
        editor.undo.setClean()
        editor.closed = True
        editor.close()
        app.processEvents()


if __name__ == "__main__":
    main()
