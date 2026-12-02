"""Small animated busy indicator, painted by Qt independently of Core."""

from PySide6 import QtCore as C, QtGui as G, QtWidgets as W


class BusyIndicator(W.QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(22, 22)
        self.phase = 0
        self.timer = C.QTimer(self)
        self.timer.setInterval(70)
        self.timer.timeout.connect(self.advance)
        self.hide()
        self.setToolTip("Compiling material and preparing GPU previews")

    def set_busy(self, busy):
        self.setVisible(busy)
        self.timer.start() if busy else self.timer.stop()

    def advance(self):
        self.phase = (self.phase + 1) % 12
        self.update()

    def paintEvent(self, event):
        p = G.QPainter(self)
        p.setRenderHint(G.QPainter.RenderHint.Antialiasing)
        p.translate(self.rect().center())
        for i in range(12):
            p.save()
            p.rotate(i * 30)
            tint = G.QColor("#8ed7da")
            tint.setAlpha(45 + ((i - self.phase) % 12) * 18)
            p.setPen(G.QPen(tint, 2, C.Qt.PenStyle.SolidLine, C.Qt.PenCapStyle.RoundCap))
            p.drawLine(C.QPointF(0, -6), C.QPointF(0, -9))
            p.restore()
