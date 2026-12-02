"""A cached code silhouette with a draggable visible-line marker."""

import re
from PySide6 import QtCore as C, QtGui as G, QtWidgets as W


class CodeMap(W.QWidget):
    width_hint = 112

    def __init__(self, editor):
        super().__init__(editor)
        self.editor = editor
        self.cache = None
        self.setCursor(C.Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Code overview · Click or drag to navigate")
        editor.textChanged.connect(self.invalidate)

    def invalidate(self):
        self.cache = None
        self.update()

    def mapping(self):
        return min(3.0, max(1, self.height() - 8) / max(1, self.editor.blockCount()))

    def paintEvent(self, event):
        p = G.QPainter(self)
        p.fillRect(self.rect(), G.QColor("#171e28"))
        step = self.mapping()
        if self.cache is None or self.cache.size() != self.size():
            self.cache = G.QPixmap(self.size())
            self.cache.fill(C.Qt.GlobalColor.transparent)
            ink = G.QPainter(self.cache)
            block = self.editor.document().begin()
            while block.isValid():
                y = 4 + block.blockNumber() * step
                text = block.text().expandtabs(4)
                ink.setPen(C.Qt.PenStyle.NoPen)
                ink.setBrush(G.QColor("#70859b" if text.lstrip().startswith("#") else "#91acbd"))
                for token in re.finditer(r"\S+", text[:160]):
                    x = 6 + token.start() * 1.25
                    if x >= self.width() - 4:
                        break
                    ink.drawRect(C.QRectF(x, y, min(len(token[0]) * 1.25, self.width() - 4 - x), max(0.5, step * 0.6)))
                block = block.next()
            ink.end()
        p.drawPixmap(0, 0, self.cache)
        first = self.editor.firstVisibleBlock().blockNumber()
        lines = max(1, self.editor.viewport().height() / self.editor.fontMetrics().lineSpacing())
        marker = C.QRectF(1, 4 + first * step, self.width() - 2, max(5, lines * step))
        p.setPen(G.QPen(G.QColor("#739dba"), 1))
        p.setBrush(G.QColor(115, 157, 186, 35))
        p.drawRect(marker)

    def navigate(self, event):
        lines = self.editor.viewport().height() / self.editor.fontMetrics().lineSpacing()
        self.editor.verticalScrollBar().setValue(round((event.position().y() - 4) / self.mapping() - lines / 2))
        event.accept()

    def mousePressEvent(self, event):
        if event.button() == C.Qt.MouseButton.LeftButton:
            self.navigate(event)

    def mouseMoveEvent(self, event):
        if event.buttons() & C.Qt.MouseButton.LeftButton:
            self.navigate(event)

    def wheelEvent(self, event):
        self.editor.verticalScrollBar().setValue(self.editor.verticalScrollBar().value() - round(event.angleDelta().y() / 8))
        event.accept()
