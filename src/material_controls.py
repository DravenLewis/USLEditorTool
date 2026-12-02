"""Material blackboard and output inspector behavior shared by the standalone workspace.

The host supplies the document, undo/commit hooks, selection form and resource widgets.
Shader generation and type validation remain in material_document / graph_document.
"""

import json
from PySide6 import QtCore as C, QtWidgets as W
import graph_document as D
import material_document as M


class MaterialControls:
    def available_outputs(self):
        outputs = M.output_definitions(self.graph).copy()
        for entry in (*self.builtin_library.entries.values(), *self.custom_library.entries.values()):
            if entry["signature"].get("meta", {}).get("output"):
                outputs[entry["function"]] = entry["signature"]
        return outputs

    def output_choice(self, node_id=None):
        choice = W.QComboBox()
        choice.addItem("Unlit Color", "")
        for name, sig in self.available_outputs().items():
            choice.addItem(sig["meta"].get("title", name), name)
        out = next((n for n in M.output_nodes(self.graph) if n["id"] == node_id), M.active_output(self.graph))
        choice.setCurrentIndex(max(0, choice.findData(out.get("function", ""))))
        choice.currentIndexChanged.connect(
            lambda _: self.change_output(choice.currentData(), out["id"])
        )
        return choice

    def change_output(self, name, node_id=None):
        before = self.snapshot()
        try:
            if name:
                sig = self.available_outputs()[name]
                M.add_library(self.graph, sig["path"])
            M.set_output(self.graph, name or None, node_id)
            self.commit("Change surface output", before)
        except ValueError as error:
            self.graph = before
            self.refresh()
            self.problem(str(error))

    def activate_output(self, node_id):
        before = self.snapshot()
        M.activate_output(self.graph, node_id)
        self.commit("Activate surface output", before)

    def populate_inputs(self):
        self.input_list.clear()
        for entry in self.graph.get("material", {}).get("inputs", []):
            item = W.QTreeWidgetItem(
                self.input_list,
                [
                    entry["name"],
                    "Vector1" if entry["type"] == "float" else entry["type"],
                ],
            )
            item.setData(0, C.Qt.ItemDataRole.UserRole, entry["id"])
        self.input_list.resizeColumnToContents(0)

    def create_input(self):
        if "material" not in self.graph:
            return
        dialog = W.QDialog(self)
        dialog.setWindowTitle("Define material input")
        form = W.QFormLayout(dialog)
        name = W.QLineEdit("Time")
        kind = W.QComboBox()
        for value in M.INPUT_TYPES:
            kind.addItem("Vector1 (float)" if value == "float" else value, value)
        semantic = W.QComboBox()
        semantic.addItems(["Value", "Time (seconds)"])
        form.addRow("Name", name)
        form.addRow("Type", kind)
        form.addRow("Source", semantic)
        buttons = W.QDialogButtonBox(
            W.QDialogButtonBox.StandardButton.Ok
            | W.QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        if dialog.exec() != W.QDialog.DialogCode.Accepted:
            return
        before = self.snapshot()
        try:
            M.add_input(
                self.graph,
                name.text().strip(),
                kind.currentData(),
                semantic="time" if semantic.currentIndex() else "value",
            )
            self.commit("Define material input", before)
            self.library_tabs.setCurrentIndex(0)
        except ValueError as error:
            self.graph = before
            self.refresh()
            self.problem(str(error))

    def inspect_input(self, item, _=0):
        key = item.data(0, C.Qt.ItemDataRole.UserRole)
        entry = M.find_input(self.graph, key)
        self.view.scene().clearSelection()
        while self.properties.rowCount():
            self.properties.removeRow(0)
        self.inspector_title.setText("MATERIAL INPUT")
        name = W.QLineEdit(entry["name"])
        name.editingFinished.connect(
            lambda: self.edit_input(key, name.text().strip(), field="name")
        )
        self.properties.addRow("Name", name)
        self.properties.addRow("ID", W.QLabel(entry["id"]))
        self.properties.addRow("Type", W.QLabel(entry["type"]))
        if entry["type"] == "texture2D":
            value = W.QComboBox()
            value.addItem("Choose image...", "")
            for image in self.graph["material"]["images"]:
                value.addItem(image["id"], image["id"])
            value.setCurrentIndex(max(0, value.findData(entry["value"])))
            value.currentIndexChanged.connect(
                lambda _: self.edit_input(key, value.currentData())
            )
        else:
            value = W.QLineEdit(json.dumps(entry["value"]))
            value.editingFinished.connect(
                lambda: self.edit_input(key, value.text(), parse=True)
            )
        self.properties.addRow("Preview value", value)
        if entry["type"] == "float":
            source = W.QComboBox()
            source.addItems(["Value", "Time (seconds)"])
            source.setCurrentIndex(1 if entry.get("semantic") == "time" else 0)
            source.currentIndexChanged.connect(
                lambda index: self.edit_input(
                    key, "time" if index else "value", field="semantic"
                )
            )
            self.properties.addRow("Source", source)
        remove = W.QPushButton("Remove input")
        remove.clicked.connect(lambda: self.remove_input(key))
        self.properties.addRow(remove)

    def edit_input(self, key, value, parse=False, field="value"):
        before = self.snapshot()
        try:
            if field == "name" and not value:
                raise ValueError("Input names cannot be empty")
            M.find_input(self.graph, key)[field] = json.loads(value) if parse else value
            if field == "name":
                for fn in self.graph["functions"]:
                    for node in fn["nodes"]:
                        if node.get("input") == key:
                            node["title"] = value
            M.validate_inputs(self.graph)
            self.commit("Edit material input", before)
        except (ValueError, TypeError) as error:
            self.graph = before
            self.refresh()
            self.problem(str(error))

    def retarget_input(self, key, input_id):
        before = self.snapshot()
        try:
            entry = M.find_input(self.graph, input_id)
            node = D.node_map(self.fn)[key]
            node.update(
                input=input_id,
                title=entry["name"],
                type=entry["type"],
                outputs=[D.port("value", entry["type"])],
            )
            D.validate(self.graph)
            self.commit("Select material input", before)
        except ValueError as error:
            self.graph = before
            self.refresh()
            self.problem(str(error))

    def remove_input(self, key):
        if any(
            n.get("input") == key for f in self.graph["functions"] for n in f["nodes"]
        ):
            self.status.setText(
                "Remove nodes reading this input before removing its definition."
            )
            return
        before = self.snapshot()
        self.graph["material"]["inputs"] = [
            i for i in M.material_inputs(self.graph) if i["id"] != key
        ]
        self.commit("Remove material input", before)
