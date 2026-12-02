"""Compact category-colored cards and typed drag payloads for the node library."""

from PySide6 import QtCore as C, QtGui as G, QtWidgets as W

MIME = "application/x-ignis-node"
TINT_ROLE = int(C.Qt.ItemDataRole.UserRole) + 1
CATEGORY_COLORS = {
    "math": "#477653", "values": "#477653", "textures": "#9a803b",
    "texture": "#9a803b", "material images": "#9a803b", "procedural": "#9a803b",
    "color": "#896044", "coordinates": "#476e91", "inputs": "#476e91",
    "vector": "#477653", "shading": "#426f7d", "output": "#9b6383",
    "custom": "#9581bd",
}


def category_color(category):
    key = category.lower().split("/")[0].strip()
    return CATEGORY_COLORS.get(key, "#64778b")


class CardDelegate(W.QStyledItemDelegate):
    def paint(self, painter, option, index):
        if not index.data(C.Qt.ItemDataRole.UserRole):
            return super().paint(painter, option, index)
        painter.save()
        painter.setRenderHint(G.QPainter.RenderHint.Antialiasing)
        tint = G.QColor(index.data(TINT_ROLE) or "#64778b")
        rect = C.QRectF(option.rect).adjusted(2, 3, -5, -3)
        active = option.state & (W.QStyle.StateFlag.State_Selected | W.QStyle.StateFlag.State_MouseOver)
        painter.setBrush(tint.darker(170 if active else 220))
        painter.setPen(G.QPen(tint.lighter(125) if active else tint, 1))
        painter.drawRoundedRect(rect, 3, 3)
        painter.fillRect(rect.adjusted(0, 4, -rect.width() + 3, -4), tint)
        painter.setFont(option.font)
        painter.setPen(G.QColor("#e2e8f0"))
        painter.drawText(rect.adjusted(12, 0, -7, 0), C.Qt.AlignmentFlag.AlignVCenter,
                         option.fontMetrics.elidedText(str(index.data()), C.Qt.TextElideMode.ElideRight, int(rect.width() - 19)))
        painter.restore()

    def sizeHint(self, option, index):
        size = super().sizeHint(option, index)
        size.setHeight(34 if index.data(C.Qt.ItemDataRole.UserRole) else 29)
        return size


class NodePalette(W.QTreeWidget):
    def __init__(self):
        super().__init__()
        self.setItemDelegate(CardDelegate(self))
        self.setMouseTracking(True)
        self.setDragEnabled(True)
        self.setDragDropMode(W.QAbstractItemView.DragDropMode.DragOnly)

    def startDrag(self, supported):
        item = self.currentItem()
        operation = item.data(0, C.Qt.ItemDataRole.UserRole) if item else None
        if not operation or operation == "CustomCreate" or operation.startswith("CustomEdit:"):
            return
        data = C.QMimeData()
        data.setData(MIME, operation.encode("utf-8"))
        drag = G.QDrag(self)
        drag.setMimeData(data)
        rect = self.visualItemRect(item)
        drag.setPixmap(self.viewport().grab(rect))
        drag.setHotSpot(C.QPoint(14, rect.height() // 2))
        drag.exec(C.Qt.DropAction.CopyAction)
