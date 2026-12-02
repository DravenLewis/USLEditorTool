"""Painted graph nodes with lazy inline editors and collapsible GPU output previews."""

from PySide6 import QtCore as C, QtGui as G, QtWidgets as W
import graph_document as D
from node_values import components, expression


class Node(W.QGraphicsItem):
    width = 284

    def __init__(self, editor, data):
        super().__init__()
        from graph_editor import Pin

        self.editor, self.data = editor, data
        D.ensure_vector_ports(data)
        self.metadata = (
            editor.graph.get("library", {})
            .get(data.get("function"), {})
            .get("meta", {})
        )
        self.style = self.metadata.get("style", {})
        self.width = self.style.get("width", type(self).width)
        self.fields, self.expanders = [], []
        self.image = None
        self.preview_error = "Compile the material to start node previews"
        self.edit_proxy = None
        self.inputs, self.outputs = [], []
        self.height = 118
        self.setFlags(
            self.GraphicsItemFlag.ItemIsMovable
            | self.GraphicsItemFlag.ItemIsSelectable
            | self.GraphicsItemFlag.ItemSendsGeometryChanges
        )
        self.setCacheMode(self.CacheMode.DeviceCoordinateCache)
        self.setPos(*data["position"])
        self.setZValue(1)
        self.relayout()
        self.inputs = [Pin(self, i, False) for i in range(len(data["inputs"]))]
        self.outputs = [Pin(self, i, True) for i in range(len(data["outputs"]))]
        self.relayout()
        self.setToolTip(
            self.metadata.get("description")
            or data.get("code")
            or f'{data["op"]} / {data["type"]}'
        )
        manager = getattr(editor, "node_previews", None)
        if manager:
            self.image = manager.images.get(data["id"])

    def preview_spec(self):
        if self.data["op"] in ("literal", "return", "parameter", "code"):
            return None
        metadata = (
            self.editor.graph.get("library", {})
            .get(self.data.get("function"), {})
            .get("meta", {})
        )
        spec = metadata.get("preview", "color")
        if spec in (False, "off", "none"):
            return None
        if isinstance(spec, str):
            spec = {"mode": spec}
        elif spec is True:
            spec = {}
        if spec.get("mode", "color") in ("off", "none"):
            return None
        numeric = [
            p
            for p in self.data["outputs"]
            if p["type"] in ("float", "int", "uint", "bool", "vec2", "vec3", "vec4")
        ]
        port = spec.get("output", numeric[0]["name"] if numeric else "value")
        if not any(
            p["name"] == port
            and p["type"] in ("float", "int", "uint", "bool", "vec2", "vec3", "vec4")
            for p in self.data["outputs"]
        ):
            return None
        return self.data["id"], port, spec.get("mode", "color")

    def preview_open(self):
        if self.data.get("ui", {}).get("collapsed", False):
            return False
        manager = getattr(self.editor, "node_previews", None)
        if manager and not manager.enabled.isChecked():
            return False
        return self.preview_spec() and self.data.get("ui", {}).get("preview", True)

    def pin_position(self, index, output):
        if self.data.get("ui", {}).get("collapsed", False):
            count = len(self.data["outputs" if output else "inputs"])
            return C.QPointF(18 + (self.width - 36) * (index + 1) / (count + 1), 36 if output else 0)
        return C.QPointF(
            self.width if output else 0,
            self.output_rows[index] if output else self.input_rows[index],
        )

    def add_value(self, target, kind, value, y, label, expanded):
        try:
            values = components(value, kind)
        except ValueError:
            return y + 28
        if len(values) > 1:
            self.expanders.append(
                (
                    C.QRectF(12, y - 12, self.width - 30, 25),
                    target,
                    label,
                    values,
                    expanded,
                )
            )
            y += 28
            if not expanded:
                return y
        for index, number in enumerate(values):
            rect = C.QRectF(
                76 if len(values) > 1 else 110,
                y - 12,
                self.width - (96 if len(values) > 1 else 130),
                24,
            )
            self.fields.append(
                (rect, target, kind, index, "XYZW"[index] if len(values) > 1 else label)
            )
            y += 28
        return y

    def relayout(self):
        self.prepareGeometryChange()
        self.fields, self.expanders, self.input_rows = [], [], []
        self.output_rows = [70 + i * 25 for i in range(len(self.data["outputs"]))]
        y = 70 + max(1, len(self.output_rows)) * 25
        ui = self.data.get("ui", {})
        if self.data["op"] == "literal":
            kind = self.data["type"]
            if kind in ("vec2", "vec3", "vec4"):
                y = self.add_value(
                    "value",
                    kind,
                    self.data["value"],
                    70,
                    "Vector " + kind[-1],
                    ui.get("vector_expanded", False),
                )
            elif kind in ("float", "int", "uint"):
                y = self.add_value(
                    "value", kind, self.data["value"], 70, "Value", False
                )
        for index, port in enumerate(self.data["input_ports"]):
            if self.data["op"] == "literal" and self.data["type"] in ("vec2", "vec3", "vec4"):
                expanded = ui.get("vector_expanded", False)
                self.input_rows.append(98 + index * 28 if expanded else 70 + index * 7)
                self.output_rows[index + 1] = self.input_rows[-1]
                continue
            self.input_rows.append(y)
            if self.data["inputs"][index] is None and "default" in port:
                y = self.add_value(
                    index,
                    port["type"],
                    port["default"],
                    y,
                    port.get("label", port["name"].replace("_", " ").capitalize()),
                    index in ui.get("expanded_inputs", []),
                )
            else:
                y += 28
        self.preview_header = None
        self.preview_rect = None
        if self.preview_spec():
            self.preview_header = C.QRectF(12, y - 8, self.width - 24, 23)
            y += 23
            if self.preview_open():
                size = min(self.width - 24, self.style.get("preview_size", 112))
                self.preview_rect = C.QRectF((self.width - size) / 2, y, size, size)
                y += size + 8
        self.height = max(105, y + 9)
        collapsed = ui.get("collapsed", False)
        if collapsed:
            self.height = 36
            self.fields, self.expanders = [], []
            self.preview_header = self.preview_rect = None
        for index, pin in enumerate(self.inputs):
            pin.setPos(self.pin_position(index, False))
            pin.setVisible(collapsed or self.data["op"] != "literal" or ui.get("vector_expanded", False) or bool(self.data["inputs"][index]))
        for index, pin in enumerate(self.outputs):
            pin.setPos(self.pin_position(index, True))
            connected = any(ref == [self.data["id"], pin.name] for n in self.editor.fn["nodes"] for ref in n["inputs"])
            pin.setVisible(index == 0 or collapsed or self.data["op"] != "literal" or ui.get("vector_expanded", False) or connected)
        self.update()

    def boundingRect(self):
        return C.QRectF(-12, -6, self.width + 24, self.height + 18)

    def value_for(self, target):
        return (
            self.data["value"]
            if target == "value"
            else self.data["input_ports"][target]["default"]
        )

    def paint(self, p, option, widget=None):
        from graph_editor import color

        p.setRenderHint(G.QPainter.RenderHint.Antialiasing)
        r = C.QRectF(0, 0, self.width, self.height)
        p.setPen(C.Qt.PenStyle.NoPen)
        p.setBrush(G.QColor(0, 0, 0, 65))
        p.drawRoundedRect(r.translated(3, 5), 7, 7)
        p.setBrush(G.QColor("#2b2e35"))
        p.setPen(
            G.QPen(
                G.QColor("#74d3d0" if self.isSelected() else "#414d5d"),
                2 if self.isSelected() else 1,
            )
        )
        p.drawRoundedRect(r, 7, 7)
        p.save()
        clip = G.QPainterPath()
        clip.addRoundedRect(r, 7, 7)
        p.setClipPath(clip)
        p.fillRect(
            C.QRectF(0, 0, self.width, 36),
            G.QColor(self.editor.node_color(self.data)),
        )
        p.restore()
        p.setFont(G.QFont("Segoe UI", 10, G.QFont.Weight.DemiBold))
        p.setPen(G.QColor("#f0f3f8"))
        title = self.data.get("label") or self.data["title"]
        if self.data["op"] == "return" and "material" in self.editor.graph:
            import material_document as M
            if M.active_output(self.editor.graph)["id"] == self.data["id"]:
                title += "  / Active"
        if (
            self.data["op"] == "literal"
            and self.data["type"].startswith("vec")
            and not self.data.get("label")
        ):
            title = "Vector " + self.data["type"][-1]
        p.drawText(
            C.QRectF(29, 3, self.width - 39, 31), C.Qt.AlignmentFlag.AlignVCenter, title
        )
        p.drawText(C.QRectF(10, 3, 16, 31), C.Qt.AlignmentFlag.AlignVCenter,
                   "▸" if self.data.get("ui", {}).get("collapsed", False) else "▾")
        if self.data.get("ui", {}).get("collapsed", False):
            return
        if (
            W.QStyleOptionGraphicsItem.levelOfDetailFromTransform(p.worldTransform())
            < 0.35
        ):
            return
        p.setFont(G.QFont("Segoe UI", 8))
        p.setPen(G.QColor("#9caec1"))
        p.drawText(
            12,
            51,
            self.style.get(
                "subtitle",
                self.data["type"] + " / " + self.data["op"].replace("_", " "),
            ),
        )
        vector_literal = self.data["op"] == "literal" and self.data["type"].startswith(
            "vec"
        )
        for index, port in enumerate(self.data["outputs"]):
            if vector_literal or self.data["op"] == "literal":
                continue
            p.setPen(color(port["type"]))
            p.drawText(
                C.QRectF(125, self.output_rows[index] - 11, self.width - 138, 22),
                C.Qt.AlignmentFlag.AlignRight | C.Qt.AlignmentFlag.AlignVCenter,
                port.get(
                    "label", port["type"] if port["name"] == "value" else port["name"]
                ),
            )
        expanded_targets = {target for _, target, *_ in self.expanders}
        field_targets = {target for _, target, *_ in self.fields}
        for index, port in enumerate(self.data["input_ports"]):
            if vector_literal:
                continue
            if index not in expanded_targets and index not in field_targets:
                p.setPen(G.QColor("#d3dbe5"))
                p.drawText(
                    13,
                    self.input_rows[index] + 4,
                    port.get("label", port["name"].replace("_", " ").capitalize()),
                )
                if self.data["inputs"][index] is None:
                    p.setPen(G.QColor("#8896a6"))
                    p.drawText(
                        115,
                        self.input_rows[index] + 4,
                        str(port.get("default", port["type"]))[:20],
                    )
        for rect, target, label, values, expanded in self.expanders:
            p.setPen(G.QColor("#d3dbe5"))
            p.drawText(
                rect.adjusted(0, 0, -20, 0),
                C.Qt.AlignmentFlag.AlignVCenter,
                label + " (" + ", ".join("xyzw"[: len(values)]) + ")",
            )
            p.drawText(
                rect.adjusted(rect.width() - 16, 0, 0, 0),
                C.Qt.AlignmentFlag.AlignVCenter,
                "▴" if expanded else "▾",
            )
        for rect, target, kind, index, label in self.fields:
            p.setPen(G.QColor("#c5d1dd"))
            p.drawText(
                C.QRectF(
                    24 if kind.startswith("vec") else 13, rect.y(), rect.x() - 28, 24
                ),
                C.Qt.AlignmentFlag.AlignVCenter,
                label,
            )
            p.setBrush(G.QColor("#20242b"))
            p.setPen(G.QPen(G.QColor("#465262")))
            p.drawRoundedRect(rect, 3, 3)
            value = components(self.value_for(target), kind)[index]
            p.setPen(G.QColor("#e4eaf1"))
            p.drawText(
                rect.adjusted(6, 0, -6, 0),
                C.Qt.AlignmentFlag.AlignRight | C.Qt.AlignmentFlag.AlignVCenter,
                format(value, ".7g"),
            )
        if self.data["op"] == "literal" and not self.fields and not self.expanders:
            p.setPen(color(self.data["type"]))
            p.drawText(13, 74, str(self.data["value"])[:35])
        if self.preview_header:
            p.setPen(G.QColor("#9daebe"))
            p.drawText(
                self.preview_header,
                C.Qt.AlignmentFlag.AlignVCenter,
                ("▾  " if self.preview_open() else "▸  ") + "Output preview",
            )
        if self.preview_rect:
            p.save()
            p.setClipRect(self.preview_rect)
            for y in range(0, int(self.preview_rect.height()), 8):
                for x in range(0, int(self.preview_rect.width()), 8):
                    p.fillRect(
                        self.preview_rect.x() + x,
                        self.preview_rect.y() + y,
                        8,
                        8,
                        G.QColor("#22262d" if (x + y) // 8 % 2 else "#303640"),
                    )
            if self.image is not None:
                p.drawImage(self.preview_rect, self.image)
            else:
                p.setPen(G.QColor("#8899aa"))
                p.drawText(
                    self.preview_rect.adjusted(5, 5, -5, -5),
                    C.Qt.AlignmentFlag.AlignCenter | C.Qt.TextFlag.TextWordWrap,
                    (
                        "Preview pending"
                        if not self.preview_error
                        else self.preview_error[:70]
                    ),
                )
            p.restore()

    def toggle(self, target):
        before = self.editor.snapshot()
        ui = self.data.setdefault("ui", {})
        if target == "value":
            ui["vector_expanded"] = not ui.get("vector_expanded", False)
        elif target == "preview":
            ui["preview"] = not ui.get("preview", True)
        elif target == "collapsed":
            ui["collapsed"] = not ui.get("collapsed", False)
        else:
            expanded = set(ui.get("expanded_inputs", []))
            expanded.symmetric_difference_update({target})
            ui["expanded_inputs"] = sorted(expanded)
        self.relayout()
        self.editor.update_edges(self.data["id"])
        self.editor.update_graph_bounds()
        self.editor.commit("Toggle node details", before, redraw=False, shader=False)
        if target == "preview":
            self.editor.node_previews.invalidate()

    def edit_number(self, field):
        if self.edit_proxy:
            return
        rect, target, kind, index, _ = field
        values = components(self.value_for(target), kind)
        spin = W.QDoubleSpinBox()
        spin.setDecimals(6)
        spin.setRange(
            0 if kind == "uint" else -1e12, 4294967295 if kind == "uint" else 1e12
        )
        if kind in ("int", "uint"):
            spin.setDecimals(0)
            if kind == "int":
                spin.setRange(-2147483648, 2147483647)
        spin.setValue(values[index])
        spin.setSingleStep(0.1 if kind.startswith("vec") or kind == "float" else 1)
        spin.setFrame(False)
        spin.setStyleSheet(
            "QDoubleSpinBox { background: #18232b; color: #e8f4ff; selection-background-color: #416776; }"
        )
        spin.setButtonSymbols(W.QAbstractSpinBox.ButtonSymbols.NoButtons)
        proxy = W.QGraphicsProxyWidget(self)
        self.edit_proxy = proxy
        proxy.setWidget(spin)
        proxy.setGeometry(rect)
        proxy.setZValue(10)
        done = False

        def finish():
            nonlocal done
            if done:
                return
            done = True
            number = spin.value()
            self.edit_proxy = None
            proxy.hide()
            proxy.deleteLater()
            if number != values[index]:
                before = self.editor.snapshot()
                values[index] = number
                value = expression(values, kind)
                if target == "value":
                    self.data["value"] = value
                    D.ensure_vector_ports(self.data)
                else:
                    self.data["input_ports"][target]["default"] = value
                self.editor.commit(
                    (
                        "Edit vector component"
                        if kind.startswith("vec")
                        else "Edit node value"
                    ),
                    before,
                    redraw=False,
                )
                self.editor.selection_changed()
                self.update()

        spin.editingFinished.connect(finish)
        spin.setFocus(C.Qt.FocusReason.MouseFocusReason)
        spin.selectAll()

    def mousePressEvent(self, event):
        if event.button() == C.Qt.MouseButton.LeftButton:
            if C.QRectF(0, 0, 28, 36).contains(event.pos()):
                self.toggle("collapsed")
                event.accept()
                return
            for rect, target, *_ in self.expanders:
                if rect.contains(event.pos()):
                    self.toggle(target)
                    event.accept()
                    return
            if self.preview_header and self.preview_header.contains(event.pos()):
                self.toggle("preview")
                event.accept()
                return
            for field in self.fields:
                if field[0].contains(event.pos()):
                    self.edit_number(field)
                    event.accept()
                    return
        super().mousePressEvent(event)
        if event.button() == C.Qt.MouseButton.LeftButton:
            self.editor.move_before = {
                item.data["id"]: list(item.data["position"])
                for item in self.scene().selectedItems()
                if isinstance(item, Node)
            }

    def mouseReleaseEvent(self, event):
        super().mouseReleaseEvent(event)
        if self.editor.move_before:
            from graph_editor import MoveNodesCommand

            before = self.editor.move_before
            after = {
                key: list(self.editor.items[key].data["position"]) for key in before
            }
            if before != after:
                self.editor.undo.push(MoveNodesCommand(self.editor, before, after))
                self.editor.update_graph_bounds()
            self.editor.move_before = None

    def mouseDoubleClickEvent(self, event):
        if event.pos().y() <= 36:
            self.toggle("collapsed")
            event.accept()
            return
        if not any(field[0].contains(event.pos()) for field in self.fields):
            self.editor.inspect_code(self.data)
        event.accept()

    def header_menu(self):
        menu = W.QMenu(self.editor)
        menu.addAction("Expand node" if self.data.get("ui", {}).get("collapsed") else "Collapse node",
                       lambda: self.toggle("collapsed"))
        menu.addAction("Edit USL source", lambda: self.editor.inspect_code(self.data))
        if self.data.get("function") in self.editor.graph.get("library", {}):
            menu.addAction("Edit node interface…", lambda: self.editor.edit_selected_node_definition(self.data))
        material_output = self.data["op"] == "return" and "material" in self.editor.graph
        if material_output:
            import material_document as M
            active = menu.addAction("Set active output", lambda: self.editor.activate_output(self.data["id"]))
            active.setCheckable(True)
            active.setChecked(M.active_output(self.editor.graph)["id"] == self.data["id"])
            active.setEnabled(not active.isChecked())
            surfaces = menu.addMenu("Change surface")
            surfaces.addAction("Unlit Color", lambda: self.editor.change_output("", self.data["id"]))
            for name, sig in self.editor.available_outputs().items():
                surfaces.addAction(sig["meta"].get("title", name), lambda checked=False, name=name: self.editor.change_output(name, self.data["id"]))
        delete = menu.addAction("Delete node", self.delete_from_menu)
        delete.setEnabled(self.data["op"] not in ("return", "parameter") or material_output and len(M.output_nodes(self.editor.graph)) > 1)
        return menu

    def delete_from_menu(self):
        self.scene().clearSelection()
        self.setSelected(True)
        self.editor.delete_selected()

    def itemChange(self, change, value):
        if change == self.GraphicsItemChange.ItemPositionHasChanged:
            self.data["position"] = [value.x(), value.y()]
            if hasattr(self.editor, "edges"):
                self.editor.update_edges(self.data["id"])
        return super().itemChange(change, value)
