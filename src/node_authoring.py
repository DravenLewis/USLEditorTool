"""Editor integration for visual custom-node authoring and interface migration."""

import copy
from pathlib import Path

from PySide6 import QtCore as C, QtGui as G, QtWidgets as W
import graph_document as D
import material_document as M
import node_definition as N
from node_designer import NodeDesigner


class DefinitionCommand(G.QUndoCommand):
    def __init__(self, editor, files, before, after):
        super().__init__("Edit custom node definition")
        self.editor, self.files = editor, files
        self.before, self.after = before, after
        self.first = True

    def apply(self, index, graph):
        for path, versions in self.files.items():
            path.write_text(versions[index], encoding="utf-8", newline="\n")
            self.editor.sync_node_buffer(path, versions[index])
        self.editor.graph = copy.deepcopy(graph)
        self.editor.refresh_custom_nodes()
        self.editor.refresh()
        self.editor.schedule()
        self.editor.title()

    def undo(self):
        self.apply(0, self.before)

    def redo(self):
        if self.first:
            self.first = False
        else:
            self.apply(1, self.after)


class NodeAuthoring:
    def reserve_custom_path(self, name):
        path = self.custom_library.new_path(name)
        reserved = {self.code_workspace.tabs.widget(i).path for i in range(self.code_workspace.tabs.count())}
        index, original = 2, path
        while path in reserved or path.exists():
            path = original.with_stem(original.stem + "_" + str(index))
            index += 1
        return path

    def node_entries(self):
        return list(self.custom_library.entries.values()) + list(self.builtin_library.entries.values())

    def create_function(self):
        definition = N.new_definition("Custom node")
        path = self.reserve_custom_path(definition["function"])
        definition["function"] = path.stem
        dialog = NodeDesigner(definition, path, "", self.node_entries(), self.code_workspace.compiler(), self,
                              path_factory=self.reserve_custom_path)
        if dialog.exec() == W.QDialog.DialogCode.Accepted:
            try:
                dialog.path.write_text(dialog.generated, encoding="utf-8", newline="\n")
                self.refresh_custom_nodes()
                self.open_code_path(dialog.path)
                self.status.setText("Created " + dialog.model["title"] + " under Custom/. Use Edit node interface to change its ports.")
            except (ValueError, OSError) as error:
                self.problem(str(error))

    def node_source(self, path):
        path = Path(path).resolve()
        for index in range(self.code_workspace.tabs.count()):
            buffer = self.code_workspace.tabs.widget(index)
            if buffer.path and buffer.path.resolve() == path:
                return buffer.toPlainText()
        return path.read_text(encoding="utf-8-sig")

    def sync_node_buffer(self, path, source):
        path = Path(path).resolve()
        for index in range(self.code_workspace.tabs.count()):
            buffer = self.code_workspace.tabs.widget(index)
            if buffer.path and buffer.path.resolve() == path:
                position = buffer.textCursor().position()
                buffer.setPlainText(source)
                cursor = buffer.textCursor()
                cursor.setPosition(min(position, len(source)))
                buffer.setTextCursor(cursor)
                buffer.document().setModified(False)

    def edit_current_node_definition(self):
        code = self.code_workspace.editor()
        if code is None or code.path is None:
            self.status.setText("Open a custom USL node first, or choose New > Custom node.")
            return
        try:
            source = code.toPlainText()
            _, definitions = D.split_module(source)
            candidates = [fn.name for fn, _, _ in definitions if fn.name not in ("vert", "frag", "compute") and not fn.name.startswith("ignis_impl_")]
            if not candidates:
                raise ValueError("This file contains shader stages. Open a reusable custom-node module to edit its interface.")
            current = code.textCursor().blockNumber()
            name = next((name for name in candidates if N.function_range(source, name)[1] <= current < N.function_range(source, name)[2]), None)
            if name is None and len(candidates) > 1:
                name, accepted = W.QInputDialog.getItem(self, "Edit node interface", "Function", candidates, 0, False)
                if not accepted:
                    return
            self.edit_node_definition(code.path, name or candidates[0])
        except (ValueError, OSError) as error:
            self.problem(str(error))

    def edit_node_definition(self, path, function):
        path = Path(path).resolve()
        try:
            source = self.node_source(path)
            definition = N.load_definition(source, path, function)
            dialog = NodeDesigner(definition, path, source, self.node_entries(), self.code_workspace.compiler(), self)
            if dialog.exec() == W.QDialog.DialogCode.Accepted:
                self.apply_node_definition(path, dialog.generated, definition, dialog.model)
        except (ValueError, OSError, KeyError) as error:
            self.problem(str(error))

    def edit_selected_node_definition(self, node):
        signature = self.graph.get("library", {}).get(node.get("function"))
        if signature:
            self.edit_node_definition(signature["path"], node["function"])

    def apply_node_definition(self, path, source, before_definition, after_definition):
        path = Path(path).resolve()
        original = path.read_text(encoding="utf-8-sig") if path.exists() else ""
        before = self.snapshot()
        files = {path: (original, source)}
        try:
            path.write_text(source, encoding="utf-8", newline="\n")
            self.regenerate_node_callers(files)
            count, disconnected = N.migrate_instances(self.graph, path, before_definition, after_definition)
        except Exception:
            for file, versions in files.items():
                file.write_text(versions[0], encoding="utf-8", newline="\n")
            self.graph = before
            raise
        for file, versions in files.items():
            self.sync_node_buffer(file, versions[1])
        self.refresh_custom_nodes()
        self.refresh()
        self.schedule()
        self.undo.push(DefinitionCommand(self, files, before, self.snapshot()))
        self.title()
        self.status.setText("Saved " + after_definition["title"] + f"; updated {count} node instance(s)" + (f"; disconnected {disconnected} incompatible or removed connection(s)" if disconnected else ""))

    def regenerate_node_callers(self, files):
        # Generated callers use stable port IDs, so reorder/rename edits in a
        # contained node can be reflected through nested custom modules too.
        candidates = {Path(e["path"]).resolve() for e in self.custom_library.entries.values()}
        while True:
            added = False
            for path in sorted(candidates - files.keys()):
                source = self.node_source(path)
                try:
                    _, functions = D.split_module(source)
                    updated = source
                    for function, _, _ in functions:
                        if function.name.startswith("ignis_impl_"):
                            continue
                        model = N.load_definition(updated, path, function.name)
                        if not any((path.parent / call["path"]).resolve() in files for call in model["calls"]):
                            continue
                        updated = N.generate(model, updated, path)
                    if updated != source:
                        files[path] = (path.read_text(encoding="utf-8-sig"), updated)
                        path.write_text(updated, encoding="utf-8", newline="\n")
                        added = True
                except (ValueError, OSError):
                    # An unfinished caller stays editable; its diagnostics are
                    # surfaced by the normal library/compiler validation path.
                    continue
            if not added:
                break
