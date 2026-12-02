"""Visual authoring for custom USL metadata, typed ports and nested node calls."""

import copy
from pathlib import Path
import re
import subprocess
import threading
import uuid

from PySide6 import QtCore as C, QtGui as G, QtWidgets as W
import graph_document as D
import node_definition as N


class NodeDesigner(W.QDialog):
    checked = C.Signal(object)

    def __init__(self, definition, path, source, entries, compiler, parent=None, path_factory=None):
        super().__init__(parent)
        self.setWindowTitle("Custom node editor")
        self.resize(1000, 740)
        self.setMinimumSize(780, 580)
        self.model = copy.deepcopy(definition)
        self.path, self.original_source = Path(path), source
        self.compiler = Path(compiler)
        self.path_factory = path_factory
        self.entries = [entry for entry in entries if Path(entry["path"]).resolve() != self.path.resolve()]
        self.calls = copy.deepcopy(definition["calls"])
        self.generated = None
        self.loading = True
        self.checking = self.closed = False
        layout = W.QVBoxLayout(self)
        introduction = W.QLabel("Configure the node's ports and appearance. Add existing nodes inside it, then choose which values to expose.")
        if definition.get("implementation"):
            introduction.setText(introduction.text() + " The existing implementation is preserved and available as Original result.")
        introduction.setWordWrap(True)
        layout.addWidget(introduction)
        self.tabs = W.QTabWidget()
        layout.addWidget(self.tabs, 1)

        general = W.QWidget()
        form = W.QFormLayout(general)
        self.title = W.QLineEdit(definition["title"])
        self.function_name = W.QLineEdit(definition["function"])
        self.function_name.setReadOnly(bool(source))
        self.category = W.QLineEdit(definition["category"])
        self.description = W.QPlainTextEdit(definition["description"])
        self.description.setMaximumHeight(100)
        self.color = W.QPushButton()
        self.color_value = definition["meta"].get("style", {}).get("color", "#9b6383" if definition["meta"].get("output") else "#9581bd")
        self.color.clicked.connect(self.choose_color)
        self.update_color()
        self.width = W.QSpinBox()
        self.width.setRange(220, 480)
        self.width.setValue(definition["meta"].get("style", {}).get("width", 300))
        self.subtitle = W.QLineEdit(definition["meta"].get("style", {}).get("subtitle", ""))
        self.preview_size = W.QSpinBox()
        self.preview_size.setRange(64, 256)
        self.preview_size.setValue(definition["meta"].get("style", {}).get("preview_size", 128))
        self.preview_mode = W.QComboBox()
        self.preview_mode.addItems(["color", "scalar", "normal", "off"])
        preview = definition["meta"].get("preview", "color")
        mode = preview.get("mode", "color") if isinstance(preview, dict) else preview
        self.preview_mode.setCurrentText("off" if mode in (False, "none") else "color" if mode is True else mode)
        self.preview_output = W.QComboBox()
        self.geometry = W.QCheckBox("Use surface geometry (normal, world position and view direction)")
        self.geometry.setChecked(definition["meta"].get("geometry", False))
        self.surface = W.QCheckBox("Make this a pink material output")
        self.surface.setChecked(definition["meta"].get("output", False))
        self.domain = W.QComboBox()
        self.domain.addItems(["unlit", "pbr"])
        self.domain.setCurrentText(definition["meta"].get("domain", "unlit"))
        self.components = W.QCheckBox("Expose X / Y / Z / W outputs for a vector result")
        self.components.setChecked(definition["meta"].get("components", False))
        for label, widget in [("Display name", self.title), ("Function name", self.function_name), ("Category", self.category),
                              ("Description", self.description), ("Header color", self.color), ("Node width", self.width),
                              ("Subtitle", self.subtitle), ("Preview", self.preview_mode), ("Preview output", self.preview_output),
                              ("Preview size", self.preview_size), ("", self.components), ("", self.geometry),
                              ("", self.surface), ("Surface domain", self.domain)]:
            form.addRow(label, widget)
        self.tabs.addTab(general, "Appearance")
        self.inputs = self.port_page("Inputs", ["Name", "Type", "Label", "Default (blank = required)"])
        self.outputs = self.port_page("Outputs", ["Name", "Type", "Label", "Value"])

        nested = W.QWidget()
        nested_layout = W.QVBoxLayout(nested)
        note = W.QLabel("Choose an existing custom or built-in node, add an instance, and bind its typed inputs. Later instances can use results from earlier instances.")
        note.setWordWrap(True)
        nested_layout.addWidget(note)
        add_row = W.QHBoxLayout()
        self.node_choice = W.QComboBox()
        self.node_choice.setMinimumContentsLength(28)
        self.node_choice.setSizeAdjustPolicy(W.QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.node_choice.setEditable(True)
        self.node_choice.setInsertPolicy(W.QComboBox.InsertPolicy.NoInsert)
        for entry in sorted(self.entries, key=lambda e: (e.get("category", ""), e["signature"]["meta"].get("title", e["function"]))):
            title = entry["signature"]["meta"].get("title", entry["function"])
            self.node_choice.addItem((entry.get("category") or "Custom") + " / " + title, entry)
        self.node_choice.completer().setFilterMode(C.Qt.MatchFlag.MatchContains)
        self.node_choice.completer().setCompletionMode(W.QCompleter.CompletionMode.PopupCompletion)
        add_row.addWidget(self.node_choice, 1)
        add_node = W.QPushButton("Add node")
        add_node.clicked.connect(self.add_call)
        add_row.addWidget(add_node)
        nested_layout.addLayout(add_row)
        splitter = W.QSplitter()
        self.call_list = W.QTreeWidget()
        self.call_list.setHeaderLabels(["Instance", "Node"])
        self.call_list.currentItemChanged.connect(self.select_call)
        splitter.addWidget(self.call_list)
        details = W.QWidget()
        self.call_form = W.QFormLayout(details)
        self.call_name = W.QLineEdit()
        self.call_name.editingFinished.connect(self.rename_call)
        self.call_form.addRow("Instance name", self.call_name)
        splitter.addWidget(details)
        nested_layout.addWidget(splitter, 1)
        tools = W.QHBoxLayout()
        for label, action in [("Move up", lambda: self.move_call(-1)), ("Move down", lambda: self.move_call(1)), ("Remove node", self.remove_call)]:
            button = W.QPushButton(label)
            button.clicked.connect(action)
            tools.addWidget(button)
        tools.addStretch()
        nested_layout.addLayout(tools)
        self.tabs.insertTab(2, nested, "Internal nodes")

        self.code = W.QPlainTextEdit()
        self.code.setReadOnly(True)
        self.code.setFont(G.QFont("Cascadia Code", 11))
        self.tabs.addTab(self.code, "Generated USL")
        self.status = W.QLabel()
        self.status.setWordWrap(True)
        self.status.setTextInteractionFlags(C.Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.status)
        self.buttons = W.QDialogButtonBox(W.QDialogButtonBox.StandardButton.Save | W.QDialogButtonBox.StandardButton.Cancel)
        self.buttons.button(W.QDialogButtonBox.StandardButton.Save).setText("Save node" if source else "Create node")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)
        self.timer = C.QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.refresh_preview)
        self.checked.connect(self.check_finished)
        for port in definition["inputs"]:
            self.add_port(self.inputs, port)
        for port in definition["outputs"]:
            self.add_port(self.outputs, port)
        for widget in (self.title, self.function_name, self.category, self.subtitle):
            widget.textChanged.connect(self.changed)
        self.description.textChanged.connect(self.changed)
        for widget in (self.width, self.preview_size):
            widget.valueChanged.connect(self.changed)
        for widget in (self.preview_mode, self.preview_output, self.domain):
            widget.currentIndexChanged.connect(self.changed)
        for widget in (self.geometry, self.surface, self.components):
            widget.toggled.connect(self.changed)
        self.loading = False
        if not source:
            self.title.textEdited.connect(self.title_edited)
            self.function_name.textChanged.connect(self.update_path)
        self.refresh_calls()
        self.refresh_preview()

    def title_edited(self, value):
        if not self.function_name.isModified():
            self.function_name.setText(N.new_definition(value)["function"])

    def update_path(self, name):
        if self.path_factory:
            try:
                N.identifier(name)
                self.path = self.path_factory(name)
                if not self.function_name.isModified() and self.path.stem != name:
                    self.function_name.setText(self.path.stem)
            except ValueError:
                pass

    def port_page(self, title, columns):
        page = W.QWidget()
        layout = W.QVBoxLayout(page)
        help_text = "Declare public inputs. Use a default value or leave it blank to require a connection." if title == "Inputs" else "Declare public outputs. Choose an input, an internal node's result, or enter a USL expression."
        label = W.QLabel(help_text)
        label.setWordWrap(True)
        layout.addWidget(label)
        table = W.QTableWidget(0, len(columns))
        table.setHorizontalHeaderLabels(columns)
        table.setSelectionBehavior(W.QAbstractItemView.SelectionBehavior.SelectRows)
        table.setSelectionMode(W.QAbstractItemView.SelectionMode.SingleSelection)
        table.horizontalHeader().setSectionResizeMode(W.QHeaderView.ResizeMode.Stretch)
        table.setColumnWidth(1, 95)
        table.itemChanged.connect(self.changed)
        layout.addWidget(table, 1)
        tools = W.QHBoxLayout()
        for label, action in [("Add " + title[:-1].lower(), lambda: self.add_port(table)),
                              ("Remove", lambda: self.remove_port(table)),
                              ("Move up", lambda: self.move_port(table, -1)), ("Move down", lambda: self.move_port(table, 1))]:
            button = W.QPushButton(label)
            button.clicked.connect(action)
            tools.addWidget(button)
        tools.addStretch()
        layout.addLayout(tools)
        self.tabs.addTab(page, title)
        return table

    def add_port(self, table, port=None):
        output = table is getattr(self, "outputs", None)
        if port is None:
            stem = "result" if output else "input_value"
            used = {table.item(i, 0).text() for i in range(table.rowCount())}
            name, index = stem, 2
            while name in used:
                name, index = stem + "_" + str(index), index + 1
            port = N.new_port(name, expression="0.0") if output else N.new_port(name, default="0.0")
        row = table.rowCount()
        table.insertRow(row)
        for column, value in ((0, port["name"]), (2, port["label"])):
            item = W.QTableWidgetItem(value)
            item.setData(C.Qt.ItemDataRole.UserRole, copy.deepcopy(port))
            table.setItem(row, column, item)
        kind = W.QComboBox()
        kind.addItems(N.TYPES)
        if kind.findText(port["type"]) < 0:
            kind.addItem(port["type"])
        kind.setCurrentText(port["type"])
        table.setCellWidget(row, 1, kind)
        if output:
            value = self.source_combo(port["type"], port.get("expression", "0.0"))
            table.setCellWidget(row, 3, value)
        else:
            table.setItem(row, 3, W.QTableWidgetItem(port.get("default") or ""))
        kind.currentTextChanged.connect(lambda value, t=table, k=kind: self.port_type_changed(t, k, value))
        table.selectRow(row)
        if not self.loading:
            self.changed()

    def port_type_changed(self, table, combo, kind):
        row = next((i for i in range(table.rowCount()) if table.cellWidget(i, 1) is combo), None)
        if row is None:
            return
        item = table.item(row, 0)
        port = item.data(C.Qt.ItemDataRole.UserRole)
        previous = port["type"]
        if table is self.inputs and table.item(row, 3).text() == D.default_value(previous):
            table.item(row, 3).setText(D.default_value(kind) or "")
        elif table is self.outputs and self.source_value(table.cellWidget(row, 3)) == D.default_value(previous):
            table.cellWidget(row, 3).setEditText(D.default_value(kind) or "")
        port["type"] = kind
        item.setData(C.Qt.ItemDataRole.UserRole, port)
        self.changed()

    def read_ports(self, table):
        result = []
        output = table is self.outputs
        for row in range(table.rowCount()):
            port = copy.deepcopy(table.item(row, 0).data(C.Qt.ItemDataRole.UserRole))
            port.update(name=table.item(row, 0).text().strip(), type=table.cellWidget(row, 1).currentText(), label=table.item(row, 2).text().strip())
            port["expression" if output else "default"] = self.source_value(table.cellWidget(row, 3)) if output else table.item(row, 3).text().strip() or None
            result.append(port)
        return result

    def remove_port(self, table):
        if table.currentRow() >= 0:
            table.removeRow(table.currentRow())
            self.changed()

    def move_port(self, table, offset):
        index = table.currentRow()
        if index < 0 or not 0 <= index + offset < table.rowCount():
            return
        ports = self.read_ports(table)
        ports[index], ports[index + offset] = ports[index + offset], ports[index]
        self.loading = True
        table.setRowCount(0)
        for port in ports:
            self.add_port(table, port)
        table.selectRow(index + offset)
        self.loading = False
        self.changed()

    def sources(self, kind, before=None):
        values = []
        if hasattr(self, "inputs"):
            for p in self.read_ports(self.inputs):
                if p["type"] == kind:
                    values.append(("Input / " + p["label"], p["name"]))
        impl = self.model.get("implementation")
        if impl:
            structured = impl["return_type"] not in N.TYPES and impl["return_type"] != "void"
            for p in impl["outputs"]:
                if p["type"] == kind:
                    values.append(("Original result / " + p["name"], "implementation." + p["name"] if structured else "implementation"))
        for call in self.calls:
            if before == call["id"]:
                break
            try:
                _, sig = N.resolve_call(call, self.path)
                for p in sig["outputs"]:
                    if p["type"] == kind:
                        value = call["name"] + "." + p["field"] if p.get("field") else call["name"]
                        values.append((call["name"] + " / " + p.get("label", p["name"]), value))
            except (ValueError, OSError):
                continue
        default = D.default_value(kind)
        if default is not None:
            values.append(("Zero / " + kind, default))
        return values

    def source_combo(self, kind, value, before=None):
        combo = W.QComboBox()
        combo.setEditable(True)
        combo.setInsertPolicy(W.QComboBox.InsertPolicy.NoInsert)
        for label, expression in self.sources(kind, before):
            combo.addItem(label, expression)
        index = combo.findData(value)
        if index >= 0:
            combo.setCurrentIndex(index)
        else:
            combo.setEditText(value or "")
        combo.currentTextChanged.connect(self.changed)
        return combo

    @staticmethod
    def source_value(combo):
        index = combo.currentIndex()
        return combo.itemData(index) if index >= 0 and combo.currentText() == combo.itemText(index) else combo.currentText().strip()

    def add_call(self):
        entry = self.node_choice.currentData()
        if not entry or self.node_choice.currentText() != self.node_choice.itemText(self.node_choice.currentIndex()):
            self.status.setText("Choose an existing node from the list.")
            return
        used = {c["name"] for c in self.calls} | {p["name"] for p in self.read_ports(self.inputs)}
        name, index = entry["function"] + "_1", 2
        while name in used:
            name, index = entry["function"] + "_" + str(index), index + 1
        sig = entry["signature"]
        ids = {p["name"]: p["id"] for p in sig["meta"].get("designer", {}).get("inputs", [])}
        arguments = {}
        inputs = self.read_ports(self.inputs)
        for p in sig["params"]:
            matching = next((i for i in inputs if i["name"] == p["name"] and i["type"] == p["type"]), None)
            arguments[ids.get(p["name"], p["name"])] = matching["name"] if matching else p.get("default") or D.default_value(p["type"]) or ""
        self.calls.append(dict(id=uuid.uuid4().hex, name=name, function=entry["function"], path=str(entry["path"]), arguments=arguments))
        self.refresh_calls(len(self.calls) - 1)
        self.changed()

    def refresh_calls(self, index=0):
        self.call_list.clear()
        for call in self.calls:
            item = W.QTreeWidgetItem(self.call_list, [call["name"], call["function"]])
            item.setData(0, C.Qt.ItemDataRole.UserRole, call["id"])
        self.call_list.setCurrentItem(self.call_list.topLevelItem(index))
        if not self.calls:
            self.select_call(None)

    def current_call(self):
        item = self.call_list.currentItem()
        return next((call for call in self.calls if item and call["id"] == item.data(0, C.Qt.ItemDataRole.UserRole)), None)

    def select_call(self, item, previous=None):
        while self.call_form.rowCount() > 1:
            self.call_form.removeRow(1)
        call = self.current_call()
        self.call_name.setEnabled(call is not None)
        self.call_name.setText(call["name"] if call else "")
        if not call:
            return
        try:
            _, sig = N.resolve_call(call, self.path)
            ids = {p["name"]: p["id"] for p in sig["meta"].get("designer", {}).get("inputs", [])}
            for p in sig["params"]:
                key = ids.get(p["name"], p["name"])
                value = call["arguments"].get(key, p.get("default"))
                combo = self.source_combo(p["type"], value, call["id"])
                combo.currentTextChanged.connect(lambda _, c=combo, k=key, entry=call: self.bind_argument(entry, k, c))
                self.call_form.addRow(p.get("label", p["name"]) + " / " + p["type"], combo)
        except (ValueError, OSError) as error:
            self.call_form.addRow(W.QLabel(str(error)))

    def bind_argument(self, call, key, combo):
        call["arguments"][key] = self.source_value(combo)

    def rename_call(self):
        call = self.current_call()
        if call:
            call["name"] = self.call_name.text().strip()
            self.call_list.currentItem().setText(0, call["name"])
            self.changed()

    def move_call(self, offset):
        call = self.current_call()
        if not call:
            return
        index = self.calls.index(call)
        if 0 <= index + offset < len(self.calls):
            self.calls[index], self.calls[index + offset] = self.calls[index + offset], self.calls[index]
            self.refresh_calls(index + offset)
            self.changed()

    def remove_call(self):
        call = self.current_call()
        if call:
            self.calls.remove(call)
            self.refresh_calls()
            self.changed()

    def choose_color(self):
        color = W.QColorDialog.getColor(G.QColor(self.color_value), self, "Node header color")
        if color.isValid():
            self.color_value = color.name()
            self.update_color()
            self.changed()

    def update_color(self):
        self.color.setText(self.color_value)
        self.color.setStyleSheet("background:" + self.color_value + "; color:white; padding:6px")

    def changed(self, *_):
        if not self.loading and not self.checking:
            self.timer.start(140)

    def definition(self):
        model = copy.deepcopy(self.model)
        model.update(function=self.function_name.text().strip(), title=self.title.text().strip(), category=self.category.text().strip(),
                     description=self.description.toPlainText().strip(), inputs=self.read_ports(self.inputs), outputs=self.read_ports(self.outputs), calls=copy.deepcopy(self.calls))
        model["meta"].update(style=dict(color=self.color_value, width=self.width.value(), preview_size=self.preview_size.value(), subtitle=self.subtitle.text()),
                             preview=dict(mode=self.preview_mode.currentText(), output=self.preview_output.currentData() or "value"),
                             geometry=self.geometry.isChecked(), components=self.components.isChecked())
        if self.surface.isChecked():
            model["meta"].update(output=True, domain=self.domain.currentText())
        else:
            model["meta"].pop("output", None)
            model["meta"].pop("domain", None)
        return model

    def refresh_preview(self):
        if self.closed:
            return
        try:
            self.loading = True
            previous = self.preview_output.currentData()
            previous_id = self.preview_output.currentData(int(C.Qt.ItemDataRole.UserRole) + 1)
            if previous is None:
                preview = self.model["meta"].get("preview", {})
                previous = preview.get("output") if isinstance(preview, dict) else None
            self.preview_output.clear()
            for p in self.read_ports(self.outputs):
                self.preview_output.addItem(p["label"], p["name"])
                self.preview_output.setItemData(self.preview_output.count() - 1, p["id"], int(C.Qt.ItemDataRole.UserRole) + 1)
            selected = self.preview_output.findData(previous_id, int(C.Qt.ItemDataRole.UserRole) + 1) if previous_id else -1
            self.preview_output.setCurrentIndex(max(0, selected if selected >= 0 else self.preview_output.findData(previous)))
            outputs = self.read_ports(self.outputs)
            vector_result = len(outputs) == 1 and outputs[0]["name"] == "value" and outputs[0]["type"] in ("vec2", "vec3", "vec4")
            self.components.setEnabled(vector_result)
            if not vector_result:
                self.components.setChecked(False)
            self.domain.setEnabled(self.surface.isChecked())
            self.preview_output.setEnabled(bool(outputs) and self.preview_mode.currentText() != "off")
            for row, p in enumerate(self.read_ports(self.outputs)):
                # Rebuild typed choices after inputs or internal calls change.
                combo = self.outputs.cellWidget(row, 3)
                value = self.source_value(combo)
                combo.blockSignals(True)
                combo.clear()
                for label, expr in self.sources(p["type"]):
                    combo.addItem(label, expr)
                selected = combo.findData(value)
                if selected >= 0:
                    combo.setCurrentIndex(selected)
                else:
                    combo.setEditText(value)
                combo.blockSignals(False)
            model = self.definition()
            if not self.original_source and any(e["function"] == model["function"] for e in self.entries):
                raise ValueError("A node with this function name already exists. Choose another function name.")
            generated = N.generate(model, self.original_source, self.path)
            self.code.setPlainText(generated)
            self.status.setStyleSheet("")
            self.status.setText("Ready. Saving checks the generated USL and updates matching nodes in the current material.")
            self.buttons.button(W.QDialogButtonBox.StandardButton.Save).setEnabled(True)
        except (ValueError, OSError, KeyError, TypeError) as error:
            self.status.setStyleSheet("color:#ed9ba7")
            self.status.setText(str(error))
            self.buttons.button(W.QDialogButtonBox.StandardButton.Save).setEnabled(False)
        finally:
            self.loading = False

    def accept(self):
        if self.checking:
            return
        self.refresh_preview()
        if not self.buttons.button(W.QDialogButtonBox.StandardButton.Save).isEnabled():
            return
        self.checking = True
        source = self.code.toPlainText()
        self.tabs.setEnabled(False)
        self.buttons.button(W.QDialogButtonBox.StandardButton.Save).setEnabled(False)
        self.status.setText("Checking generated USL…")
        def check():
            temporary = self.path.with_name(".ignis-node-" + uuid.uuid4().hex + ".usl")
            try:
                temporary.parent.mkdir(parents=True, exist_ok=True)
                temporary.write_text(source, encoding="utf-8")
                result = subprocess.run([str(self.compiler), str(temporary), "--check"], capture_output=True, text=True, timeout=30,
                                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                error = (result.stderr or result.stdout).strip() if result.returncode else None
            except Exception as failure:
                error = str(failure)
            finally:
                temporary.unlink(missing_ok=True)
            if not self.closed:
                self.checked.emit((source, error))
        threading.Thread(target=check, daemon=True).start()

    @C.Slot(object)
    def check_finished(self, result):
        if self.closed:
            return
        self.checking = False
        self.tabs.setEnabled(True)
        source, error = result
        if error:
            self.status.setStyleSheet("color:#ed9ba7")
            self.status.setText(error)
            self.buttons.button(W.QDialogButtonBox.StandardButton.Save).setEnabled(True)
            return
        self.generated = source
        self.model = N.load_definition(source, self.path, self.function_name.text().strip())
        self.closed = True
        self.timer.stop()
        W.QDialog.accept(self)

    def reject(self):
        self.closed = True
        self.timer.stop()
        super().reject()
