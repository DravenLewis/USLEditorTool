"""Canvas overlays: an overview with a draggable viewport and compact zoom controls."""

from PySide6 import QtCore as C, QtGui as G, QtWidgets as W


class MiniMap(W.QWidget):
    def __init__(self, editor):
        super().__init__(editor.view.viewport())
        self.editor = editor
        self.setFixedSize(220, 142)
        self.setStyleSheet("background:transparent")
        self.setCursor(C.Qt.CursorShape.OpenHandCursor)
        self.setToolTip("Graph overview · Drag to navigate · Wheel to zoom")
        self.opacity = 0.38
        self.hovered = False
        self.drag = None
        self.animation = C.QVariantAnimation(self)
        self.animation.setDuration(140)
        self.animation.valueChanged.connect(self.set_opacity)

    def set_opacity(self, value):
        self.opacity = value
        self.update()

    def fade(self, value):
        self.animation.stop()
        self.animation.setStartValue(self.opacity)
        self.animation.setEndValue(value)
        self.animation.start()

    def enterEvent(self, event):
        self.hovered = True
        self.fade(0.96)

    def leaveEvent(self, event):
        self.hovered = False
        if self.drag is None:
            self.fade(0.38)

    def mapping(self):
        # The map describes the graph, not the camera. Including the current
        # viewport here made the drawing slide and rescale while navigating.
        bounds = self.editor.graph_bounds.adjusted(-160, -160, 160, 160)
        area = C.QRectF(12, 27, self.width() - 24, self.height() - 39)
        scale = min(
            area.width() / max(bounds.width(), 1),
            area.height() / max(bounds.height(), 1),
        )
        offset = area.center() - bounds.center() * scale
        return bounds, scale, offset

    def paintEvent(self, event):
        p = G.QPainter(self)
        p.setRenderHint(G.QPainter.RenderHint.Antialiasing)
        p.setOpacity(self.opacity)
        p.setPen(G.QPen(G.QColor("#67717f"), 1))
        p.setBrush(G.QColor("#171b22"))
        p.drawRoundedRect(C.QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 7, 7)
        p.setFont(G.QFont("Segoe UI", 8))
        p.setPen(G.QColor("#bbc4d0"))
        p.drawText(12, 18, "OVERVIEW")
        _, scale, offset = self.mapping()
        p.setClipRect(C.QRectF(1, 26, self.width() - 2, self.height() - 27))
        p.save()
        p.translate(offset)
        p.scale(scale, scale)
        p.setPen(G.QPen(G.QColor("#7e8c9e"), 0))
        for edge in self.editor.edges:
            p.drawLine(edge.source.scenePos(), edge.dest.scenePos())
        p.setPen(C.Qt.PenStyle.NoPen)
        for node in self.editor.items.values():
            p.setBrush(G.QColor("#73c8bf" if node.isSelected() else "#818c9e"))
            p.drawRect(C.QRectF(node.pos(), C.QSizeF(node.width, node.height)))
        visible = self.editor.view.mapToScene(
            self.editor.view.viewport().rect()
        ).boundingRect()
        p.setBrush(G.QColor(107, 202, 203, 35))
        p.setPen(G.QPen(G.QColor("#8adbd1"), 1.5 / max(scale, 0.001)))
        p.drawRect(visible)
        p.restore()

    def mousePressEvent(self, event):
        if event.button() != C.Qt.MouseButton.LeftButton:
            return
        _, scale, offset = self.mapping()
        point = (event.position() - offset) / scale
        visible = self.editor.view.mapToScene(
            self.editor.view.viewport().rect()
        ).boundingRect()
        self.drag = (
            scale,
            offset,
            point - visible.center() if visible.contains(point) else C.QPointF(),
        )
        self.setCursor(C.Qt.CursorShape.ClosedHandCursor)
        self.mouseMoveEvent(event)

    def mouseMoveEvent(self, event):
        if self.drag is not None:
            scale, offset, delta = self.drag
            self.editor.view.centerOn((event.position() - offset) / scale - delta)
            self.update()
            event.accept()

    def mouseReleaseEvent(self, event):
        self.drag = None
        self.setCursor(C.Qt.CursorShape.OpenHandCursor)
        if not self.hovered:
            self.fade(0.38)

    def wheelEvent(self, event):
        self.editor.view.zoom(1.15 if event.angleDelta().y() > 0 else 1 / 1.15)
        event.accept()


class Navigation(W.QFrame):
    def __init__(self, editor):
        super().__init__(editor.view.viewport())
        self.setObjectName("canvasNavigation")
        self.setStyleSheet(
            "QFrame#canvasNavigation{background:#272c35;border:1px solid #444d5b;border-radius:5px} QToolButton{border:0;background:transparent;padding:5px;color:#dce3ee} QToolButton:hover{background:#465361}"
        )
        layout = W.QHBoxLayout(self)
        layout.setContentsMargins(4, 2, 4, 2)
        layout.setSpacing(2)
        for label, tip, callback in [
            ("Frame", "Frame all nodes (Home)", lambda: editor.frame(all_nodes=True)),
            ("−", "Zoom out", lambda: editor.view.zoom(1 / 1.15)),
            ("100%", "Reset zoom", lambda: editor.view.set_zoom(1.0)),
            ("+", "Zoom in", lambda: editor.view.zoom(1.15)),
        ]:
            button = W.QToolButton()
            button.setText(label)
            button.setToolTip(tip)
            button.clicked.connect(callback)
            layout.addWidget(button)
            if label == "100%":
                editor.zoom_label = button
        self.adjustSize()
