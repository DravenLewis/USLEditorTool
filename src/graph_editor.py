"""Ignis Material Studio: typed source-preserving node workspace with Core GPU previews."""

import copy
import json
import math
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import queue
import re
import subprocess
import threading
import time

from app_paths import FROZEN, ROOT, TOOLS_ROOT, custom_directory, preview_directory, settings_file, compiler_executable

LOCAL_QT = TOOLS_ROOT / "graph-ui"
if LOCAL_QT.is_dir():
    sys.path.insert(0, str(LOCAL_QT))
from PySide6 import QtCore as C, QtGui as G, QtWidgets as W
import graph_document as D
import material_document as M
from material_controls import MaterialControls
from node_palette import NodePalette, MIME, TINT_ROLE, category_color
from busy_indicator import BusyIndicator
from node_authoring import NodeAuthoring

COLORS = {
    "float": "#8ad390",
    "int": "#72c8bb",
    "uint": "#72c8bb",
    "bool": "#d88289",
    "vec2": "#70b5e5",
    "vec3": "#d9b56b",
    "vec4": "#ad93e9",
    "mat4": "#7e9ac8",
    "texture2D": "#dc9b73",
    "sampler": "#c99a78",
    "auto": "#a1abb8",
    "void": "#d78bb8",
}


def save_location(relative):
    if FROZEN:
        return (
            Path(
                C.QStandardPaths.writableLocation(
                    C.QStandardPaths.StandardLocation.DocumentsLocation
                )
            )
            / Path(relative).name
        )
    return ROOT / relative


def color(kind):
    return G.QColor(COLORS.get(kind, "#92a6bd"))


def curve(a, b):
    path = G.QPainterPath(a)
    distance = max(70, abs(b.x() - a.x()) * 0.5)
    path.cubicTo(a + C.QPointF(distance, 0), b - C.QPointF(distance, 0), b)
    return path


def category(n):
    return (
        "#9b6383"
        if n["op"] == "return"
        else (
            "#966d49"
            if n["op"] == "code"
            else (
                "#546e95"
                if n["op"] in ("parameter", "reference", "member")
                else (
                    "#536f60"
                    if n["op"] == "literal"
                    else "#67608b" if n["op"] == "call" else "#48777c"
                )
            )
        )
    )


class Highlighter(G.QSyntaxHighlighter):
    def highlightBlock(self, text):
        for pattern, tint in [
            (
                r"\b(def|return|if|elif|else|for|while|in|break|continue|discard|shader|module|uniform|class|import)\b",
                "#bc9de8",
            ),
            (
                r"\b(float|int|uint|bool|vec[234]|mat[34]|sampler|texture2D|True|False)\b",
                "#7fcac2",
            ),
            (r"\b\d+(?:\.\d+)?\b", "#e1b77b"),
            (r"#.*$", "#74869a"),
        ]:
            fmt = G.QTextCharFormat()
            fmt.setForeground(G.QColor(tint))
            for m in re.finditer(pattern, text):
                self.setFormat(m.start(), len(m[0]), fmt)


class Pin(W.QGraphicsItem):
    def __init__(self, node, index, output):
        super().__init__(node)
        self.node, self.index, self.output = node, index, output
        self.setAcceptHoverEvents(True)
        self.hover = False
        self.setZValue(3)
        p = node.data["outputs" if output else "input_ports"][index]
        self.kind = p["type"]
        self.name = p["name"]
        self.setToolTip(
            f"{p.get('label', self.name)} : {self.kind}\nDrag to connect. Drag an input into empty space to break it.\nAlt-click disconnects."
        )
        self.setCursor(C.Qt.CursorShape.CrossCursor)
        self.setPos(node.pin_position(index, output))

    def boundingRect(self):
        return C.QRectF(-10, -10, 20, 20)

    def paint(self, p, *_):
        if (
            W.QStyleOptionGraphicsItem.levelOfDetailFromTransform(p.worldTransform())
            < 0.28
        ):
            return
        tint = color(self.kind)
        p.setPen(G.QPen(tint, 2))
        p.setBrush(
            tint
            if self.output or self.node.data["inputs"][self.index]
            else G.QColor("#202733")
        )
        p.drawEllipse(C.QPointF(0, 0), 7 if self.hover else 5, 7 if self.hover else 5)

    def hoverEnterEvent(self, e):
        self.hover = True
        self.update()

    def hoverLeaveEvent(self, e):
        self.hover = False
        self.update()

    def mousePressEvent(self, e):
        if e.button() == C.Qt.MouseButton.LeftButton:
            self.scene().editor.start_wire(
                self,
                e.scenePos(),
                bool(e.modifiers() & C.Qt.KeyboardModifier.AltModifier),
            )
            e.accept()

    def mouseMoveEvent(self, e):
        self.scene().editor.move_wire(e.scenePos())
        e.accept()

    def mouseReleaseEvent(self, e):
        self.scene().editor.finish_wire(e.scenePos())
        e.accept()


from node_item import Node


class Wire(W.QGraphicsPathItem):
    def __init__(self, editor, source, dest, index):
        super().__init__()
        self.editor, self.source, self.dest, self.index = editor, source, dest, index
        self.setZValue(0)
        self.setFlag(W.QGraphicsItem.GraphicsItemFlag.ItemIsSelectable)
        self.setPen(G.QPen(color(source.kind), 2))
        self.update_path()
        self.setToolTip("Alt-click to disconnect / Double-click for a reroute")

    def update_path(self):
        self.setPath(curve(self.source.scenePos(), self.dest.scenePos()))

    def shape(self):
        stroker = G.QPainterPathStroker()
        stroker.setWidth(14)
        return stroker.createStroke(self.path())

    def mousePressEvent(self, e):
        if e.modifiers() & C.Qt.KeyboardModifier.AltModifier:
            self.editor.disconnect(self.dest.node.data["id"], self.index)
            e.accept()
        else:
            super().mousePressEvent(e)

    def mouseDoubleClickEvent(self, e):
        self.editor.reroute(self, e.scenePos())
        e.accept()


class GraphView(W.QGraphicsView):
    def __init__(self, editor):
        super().__init__()
        self.editor = editor
        self.setScene(W.QGraphicsScene(self))
        self.scene().editor = editor
        self.setRenderHints(
            G.QPainter.RenderHint.Antialiasing | G.QPainter.RenderHint.TextAntialiasing
        )
        self.setViewportUpdateMode(
            W.QGraphicsView.ViewportUpdateMode.BoundingRectViewportUpdate
        )
        self.setDragMode(W.QGraphicsView.DragMode.RubberBandDrag)
        self.setTransformationAnchor(W.QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setBackgroundBrush(G.QColor("#1b1d22"))
        self.setFrameShape(W.QFrame.Shape.NoFrame)
        self.setAcceptDrops(True)
        self.pan = None
        self.space_pan = False
        self.horizontalScrollBar().valueChanged.connect(self.navigation_changed)
        self.verticalScrollBar().valueChanged.connect(self.navigation_changed)
        self.setHorizontalScrollBarPolicy(C.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(C.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

    def navigation_changed(self, *_):
        if hasattr(self.editor, "minimap"):
            self.editor.minimap.update()
            self.editor.zoom_label.setText(f"{self.transform().m11()*100:.0f}%")
            if hasattr(self.editor, "node_previews"):
                self.editor.node_previews.targets_changed()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.anchor_overlays()

    def scrollContentsBy(self, dx, dy):
        super().scrollContentsBy(dx, dy)
        # QGraphicsView scrolls child widgets with its viewport contents too.
        # Re-anchor overlays after that scroll, not only after a resize.
        self.anchor_overlays()

    def anchor_overlays(self):
        if hasattr(self.editor, "navigation"):
            self.editor.minimap.move(
                16,
                max(12, self.viewport().height() - self.editor.minimap.height() - 16),
            )
            self.editor.navigation.move(
                max(12, self.viewport().width() - self.editor.navigation.width() - 16),
                max(
                    12, self.viewport().height() - self.editor.navigation.height() - 16
                ),
            )
            self.navigation_changed()

    def set_zoom(self, value):
        center = self.mapToScene(self.viewport().rect().center())
        self.resetTransform()
        value = max(0.08, min(2.5, value))
        self.scale(value, value)
        self.centerOn(center)
        self.navigation_changed()

    def zoom(self, factor):
        self.set_zoom(self.transform().m11() * factor)

    def drawBackground(self, p, r):
        p.fillRect(r, G.QColor("#1b1d22"))
        spacing = 32 if self.transform().m11() > 0.45 else 128
        p.setPen(G.QPen(G.QColor("#292c32"), 0))
        left = math.floor(r.left() / spacing) * spacing
        top = math.floor(r.top() / spacing) * spacing
        for x in range(int(left), int(r.right()) + spacing, spacing):
            p.drawLine(C.QLineF(x, r.top(), x, r.bottom()))
        for y in range(int(top), int(r.bottom()) + spacing, spacing):
            p.drawLine(C.QLineF(r.left(), y, r.right(), y))

    def wheelEvent(self, e):
        scale = self.transform().m11()
        factor = 1.15 if e.angleDelta().y() > 0 else 1 / 1.15
        if 0.08 <= scale * factor <= 2.5:
            self.scale(factor, factor)
        self.navigation_changed()
        e.accept()

    def mousePressEvent(self, e):
        if e.button() == C.Qt.MouseButton.MiddleButton or (
            self.space_pan and e.button() == C.Qt.MouseButton.LeftButton
        ):
            self.pan = e.position()
            self.setCursor(C.Qt.CursorShape.ClosedHandCursor)
            e.accept()
        else:
            super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self.pan is not None:
            delta = e.position() - self.pan
            self.pan = e.position()
            self.horizontalScrollBar().setValue(
                self.horizontalScrollBar().value() - int(delta.x())
            )
            self.verticalScrollBar().setValue(
                self.verticalScrollBar().value() - int(delta.y())
            )
            e.accept()
        else:
            super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        if self.pan is not None:
            self.pan = None
            self.unsetCursor()
            e.accept()
        else:
            super().mouseReleaseEvent(e)

    def contextMenuEvent(self, e):
        item = self.itemAt(e.pos())
        if isinstance(item, Node) and item.mapFromScene(self.mapToScene(e.pos())).y() <= 36:
            item.header_menu().exec(e.globalPos())
            e.accept()
            return
        self.editor.palette_menu(e.globalPos(), self.mapToScene(e.pos()))

    def dragEnterEvent(self, event):
        if event.mimeData().hasFormat(MIME):
            event.setDropAction(C.Qt.DropAction.CopyAction)
            event.accept()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        self.dragEnterEvent(event)

    def dropEvent(self, event):
        if not event.mimeData().hasFormat(MIME):
            event.ignore()
            return
        operation = bytes(event.mimeData().data(MIME)).decode("utf-8")
        self.editor.add(operation, self.mapToScene(event.position().toPoint()))
        event.setDropAction(C.Qt.DropAction.CopyAction)
        event.accept()

    def keyPressEvent(self, e):
        if isinstance(self.scene().focusItem(), W.QGraphicsProxyWidget):
            super().keyPressEvent(e)
            return
        if e.key() == C.Qt.Key.Key_Space:
            self.space_pan = True
            self.setCursor(C.Qt.CursorShape.OpenHandCursor)
            e.accept()
        elif e.key() == C.Qt.Key.Key_Escape:
            self.editor.cancel_wire()
            e.accept()
        elif e.key() == C.Qt.Key.Key_Delete:
            self.editor.delete_selected()
            e.accept()
        elif e.key() == C.Qt.Key.Key_F:
            self.editor.frame()
            e.accept()
        elif e.key() == C.Qt.Key.Key_Home:
            self.editor.frame(all_nodes=True)
            e.accept()
        elif e.key() == C.Qt.Key.Key_Tab:
            self.editor.palette_menu(
                self.mapToGlobal(self.viewport().rect().center()),
                self.mapToScene(self.viewport().rect().center()),
            )
            e.accept()
        else:
            super().keyPressEvent(e)

    def keyReleaseEvent(self, event):
        if event.key() == C.Qt.Key.Key_Space:
            self.space_pan = False
            if self.pan is None:
                self.unsetCursor()
        else:
            super().keyReleaseEvent(event)

    def focusOutEvent(self, event):
        self.space_pan = False
        self.pan = None
        self.unsetCursor()
        super().focusOutEvent(event)


class SnapshotCommand(G.QUndoCommand):
    def __init__(self, editor, label, before, after, skip_first=False, shader=True):
        super().__init__(label)
        self.editor, self.before, self.after, self.skip = (
            editor,
            before,
            after,
            skip_first,
        )
        self.shader = shader

    def undo(self):
        self.editor.restore(self.before, shader=self.shader)

    def redo(self):
        if self.skip:
            self.skip = False
        else:
            self.editor.restore(self.after, shader=self.shader)


from graph_navigation import MiniMap, Navigation


class MoveNodesCommand(G.QUndoCommand):
    def __init__(self, editor, before, after):
        super().__init__("Move nodes")
        self.editor, self.before, self.after = editor, before, after
        self.first = True

    def apply(self, positions):
        for key, pos in positions.items():
            if key in self.editor.items:
                self.editor.items[key].setPos(*pos)
        self.editor.update_graph_bounds()

    def undo(self):
        self.apply(self.before)

    def redo(self):
        if self.first:
            self.first = False
        else:
            self.apply(self.after)


class Editor(NodeAuthoring, MaterialControls, W.QMainWindow):
    def __init__(self, args):
        super().__init__()
        self.args = args
        from custom_nodes import CustomNodeLibrary
        from builtin_nodes import BuiltinNodeLibrary

        self.builtin_library = BuiltinNodeLibrary(getattr(args, "builtin_dir", None))
        self.custom_library = CustomNodeLibrary(
            getattr(args, "custom_dir", None) or custom_directory()
        )
        self.palette_expanded = set()
        self.palette_query = ""
        self.path = Path(args.graph) if args.graph else None
        self.graph = (
            self.load_document(self.path) if self.path else self.default_document()
        )
        self.items = {}
        self.edges = []
        self.wire = None
        self.ghost = None
        self.move_before = None
        self.loading = False
        self.jobs = queue.Queue()
        self.busy = False
        self.pending = False
        self.revision = 0
        self.closed = False
        self.generation = 0
        self.shader_revision = 0
        self.prepared_revision = -1
        self.preview_recipe = None
        self.preview_graph = None
        self.preview_seconds = 0.0
        self.request_shaders = {}
        self.pending_compile = False
        self.time_started = time.monotonic()
        self.edge_index = {}
        self.graph_bounds = C.QRectF(0, 0, 1, 1)
        self.bounds_timer = C.QTimer(self)
        self.bounds_timer.setSingleShot(True)
        self.bounds_timer.timeout.connect(self.update_graph_bounds)
        self.selected = None
        self.line_nodes = {}
        self.undo = G.QUndoStack(self)
        self.undo.setUndoLimit(100)
        self.undo.cleanChanged.connect(self.title)
        self.settings = C.QSettings(str(settings_file()), C.QSettings.Format.IniFormat)
        self.setWindowIcon(G.QIcon(str(ROOT / "icon.png")))
        self.resize(1540, 940)
        self.setMinimumSize(1050, 680)
        self.view = GraphView(self)
        self.workspaces = W.QTabWidget()
        self.workspaces.addTab(self.view, "Material graph")
        self.setCentralWidget(self.workspaces)
        self.view.scene().selectionChanged.connect(self.selection_changed)
        self.build_ui()
        self.style()
        self.refresh()
        from node_previews import NodePreviewManager

        self.node_previews = NodePreviewManager(self)
        self.undo.setClean()
        self.title()
        if self.settings.value("geometry"):
            self.restoreGeometry(self.settings.value("geometry"))
        if self.settings.value("state"):
            self.restoreState(self.settings.value("state"))
        self.timer = C.QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.timer.start(16)
        self.preview_timer = C.QTimer(self)
        self.preview_timer.setSingleShot(True)
        self.preview_timer.timeout.connect(self.render)
        self.live.toggled.connect(self.live_changed)
        self.watcher = C.QFileSystemWatcher(self)
        self.watcher.fileChanged.connect(
            lambda _: C.QTimer.singleShot(150, self.reload_library)
        )
        self.custom_watcher = C.QFileSystemWatcher(self)
        self.custom_timer = C.QTimer(self)
        self.custom_timer.setSingleShot(True)
        self.custom_timer.setInterval(180)
        self.custom_timer.timeout.connect(self.refresh_custom_nodes)
        self.custom_watcher.fileChanged.connect(lambda _: self.custom_timer.start())
        self.custom_watcher.directoryChanged.connect(
            lambda _: self.custom_timer.start()
        )
        self.watch_custom_nodes()
        self.watch_libraries()
        self.animation_timer = C.QTimer(self)
        self.animation_timer.timeout.connect(self.animate_preview)
        self.animation_timer.start(33)
        if getattr(args, "code", None):
            C.QTimer.singleShot(50, lambda: self.open_code_path(args.code))
        C.QTimer.singleShot(100, lambda: self.frame(all_nodes=True))
        C.QTimer.singleShot(
            350,
            lambda: (
                self.render() if not self.closed and self.live.isChecked() else None
            ),
        )

    @staticmethod
    def default_document():
        return M.new()

    @staticmethod
    def load_document(path):
        if path.suffix.lower() != ".usl":
            data = json.loads(path.read_text(encoding="utf-8-sig"))
            if data.get("format") == M.FORMAT:
                return M.load(path)
        from shader_graph import generate

        return D.load(path, generate)

    @property
    def fn(self):
        return D.function(self.graph)

    def snapshot(self):
        return copy.deepcopy(self.graph)

    def title(self, *_):
        self.setWindowTitle(
            f'{"● " if not self.undo.isClean() else ""}{self.path.name if self.path else "Untitled material"} — Ignis Material Studio'
        )

    def dock(self, title, name, widget, area):
        if name == "preview":
            from preview_widget import PreviewDock
            dock = PreviewDock(title, self, self.picture)
        else:
            dock = W.QDockWidget(title, self)
        dock.setObjectName(name)
        dock.setWidget(widget)
        self.addDockWidget(area, dock)
        self.view_menu.addAction(dock.toggleViewAction())
        return dock

    def action(self, menu, label, callback, shortcut=None):
        action = G.QAction(label, self)
        action.triggered.connect(callback)
        if shortcut:
            action.setShortcut(G.QKeySequence(shortcut))
        menu.addAction(action)
        return action

    def build_ui(self):
        file = self.menuBar().addMenu("File")
        edit = self.menuBar().addMenu("Edit")
        self.view_menu = self.menuBar().addMenu("View")
        graph = self.menuBar().addMenu("Graph")
        help_menu = self.menuBar().addMenu("Help")
        for label, callback, key in [
            ("New material", self.new, "Ctrl+N"),
            ("Open material…", self.open, "Ctrl+O"),
            ("Save", self.save_current_document, "Ctrl+S"),
            ("Save as…", self.save_as, "Ctrl+Shift+S"),
            ("Export USL…", self.export, "Ctrl+E"),
        ]:
            self.action(file, label, callback, key)
        file.addSeparator()
        self.action(file, "Close", self.close, "Alt+F4")
        edit.addAction(self.undo.createUndoAction(self, "Undo"))
        edit.actions()[-1].setShortcut(G.QKeySequence.StandardKey.Undo)
        edit.addAction(self.undo.createRedoAction(self, "Redo"))
        edit.actions()[-1].setShortcut(G.QKeySequence.StandardKey.Redo)
        for label, callback, key in [
            ("Copy", self.copy, "Ctrl+C"),
            ("Paste", self.paste, "Ctrl+V"),
            ("Duplicate", self.duplicate, "Ctrl+D"),
            ("Delete", self.delete_selected, "Delete"),
            ("Select all", self.select_all, "Ctrl+A"),
        ]:
            self.action(edit, label, callback, key)
        self.action(graph, "Auto arrange function", self.arrange, "Shift+A")
        self.action(graph, "Frame selected / all", self.frame, "F")
        self.action(graph, "Create custom node…", self.create_function, "Ctrl+Shift+F")
        self.action(graph, "Open custom node folder", self.open_custom_folder)
        self.action(graph, "Edit built-in USL library...", self.open_builtin_sources)
        self.action(graph, "Import USL node library...", self.import_library)
        self.action(graph, "Reload node libraries", self.reload_library)
        self.action(graph, "Compile and preview", self.preview_current, "F5")
        self.action(graph, "Compile module", self.compile_module, "F7")
        self.action(file, "Edit USL source...", self.open_code, "Ctrl+Shift+O")
        self.action(file, "New USL module", self.new_code, "Ctrl+Alt+N")
        self.action(help_menu, "Controls", self.help)
        toolbar = self.addToolBar("Workspace")
        toolbar.setObjectName("workspace-toolbar")
        toolbar.setMovable(False)
        brand = W.QLabel("  IGNIS / MATERIAL STUDIO   ")
        brand.setObjectName("brand")
        toolbar.addWidget(brand)
        toolbar.addSeparator()
        for title, callback in [("Save", self.save_current_document)]:
            button = W.QPushButton(title)
            button.clicked.connect(callback)
            toolbar.addWidget(button)
        toolbar.addSeparator()
        self.function_box = W.QComboBox()
        self.function_box.setMinimumWidth(180)
        self.function_box.currentTextChanged.connect(self.switch_function)
        self.function_action = toolbar.addWidget(self.function_box)
        spacer = W.QWidget()
        spacer.setSizePolicy(
            W.QSizePolicy.Policy.Expanding, W.QSizePolicy.Policy.Preferred
        )
        toolbar.addWidget(spacer)
        self.live = W.QCheckBox("Auto compile")
        self.live.setChecked(True)
        toolbar.addWidget(self.live)
        self.compile_button = W.QPushButton("Preview")
        self.compile_button.setObjectName("primary")
        self.compile_button.clicked.connect(self.preview_current)
        toolbar.addWidget(self.compile_button)
        library = W.QWidget()
        outer = W.QVBoxLayout(library)
        outer.setContentsMargins(6, 6, 6, 6)
        self.library_tabs = W.QTabWidget()
        outer.addWidget(self.library_tabs)
        inputs_page = W.QWidget()
        inputs_layout = W.QVBoxLayout(inputs_page)
        input_header = W.QHBoxLayout()
        input_header.addWidget(W.QLabel("Material inputs"), 1)
        add_input = W.QToolButton()
        add_input.setText("+")
        add_input.setToolTip("Define a named material input")
        add_input.clicked.connect(self.create_input)
        input_header.addWidget(add_input)
        inputs_layout.addLayout(input_header)
        self.input_list = W.QTreeWidget()
        self.input_list.setHeaderLabels(["Name", "Type"])
        self.input_list.itemClicked.connect(self.inspect_input)
        self.input_list.itemDoubleClicked.connect(
            lambda item, _: self.add(
                "Input:" + item.data(0, C.Qt.ItemDataRole.UserRole)
            )
        )
        inputs_layout.addWidget(self.input_list)
        hint = W.QLabel(
            "Double-click an input to read it in the graph. Select it to edit its preview value."
        )
        hint.setWordWrap(True)
        inputs_layout.addWidget(hint)
        self.library_tabs.addTab(inputs_page, "Inputs")
        nodes_page = W.QWidget()
        layout = W.QVBoxLayout(nodes_page)
        layout.setContentsMargins(6, 6, 6, 6)
        self.library_tabs.addTab(nodes_page, "Nodes")
        self.library_tabs.setCurrentWidget(nodes_page)
        self.search = W.QLineEdit()
        self.search.setPlaceholderText("Search nodes and functions…")
        self.search.textChanged.connect(self.populate_palette)
        layout.addWidget(self.search)
        builtin_button = W.QPushButton("Edit built-in USL library…")
        builtin_button.setToolTip("Open the editable USL source for built-in nodes. Save to refresh the library.")
        builtin_button.clicked.connect(self.open_builtin_sources)
        layout.addWidget(builtin_button)
        self.palette = NodePalette()
        self.palette.setHeaderHidden(True)
        self.palette.itemDoubleClicked.connect(
            lambda item, _: (
                self.add(item.data(0, C.Qt.ItemDataRole.UserRole))
                if item.data(0, C.Qt.ItemDataRole.UserRole)
                else None
            )
        )
        self.palette.setContextMenuPolicy(C.Qt.ContextMenuPolicy.CustomContextMenu)
        self.palette.customContextMenuRequested.connect(self.custom_node_menu)
        layout.addWidget(self.palette)
        self.outline_label = W.QLabel("MODULE FUNCTIONS")
        self.outline_label.setObjectName("section")
        layout.addWidget(self.outline_label)
        self.outline = W.QTreeWidget()
        self.outline.setHeaderHidden(True)
        self.outline.setMaximumHeight(74)
        self.outline.itemClicked.connect(
            lambda item, _: self.switch_function(item.text(0))
        )
        layout.addWidget(self.outline)
        resources = W.QWidget()
        layout = W.QVBoxLayout(resources)
        self.library_tabs.addTab(resources, "Resources")
        self.assets = W.QTreeWidget()
        self.assets.setHeaderLabels(["Material dependencies"])
        self.assets.setMinimumHeight(120)
        self.assets.itemDoubleClicked.connect(self.asset_activated)
        self.assets.itemClicked.connect(self.inspect_asset)
        layout.addWidget(self.assets)
        asset_buttons = W.QHBoxLayout()
        layout.addLayout(asset_buttons)
        for text, callback in [
            ("Image +", self.import_image),
            ("USL +", self.import_library),
            ("Remove", self.remove_asset),
        ]:
            button = W.QPushButton(text)
            button.clicked.connect(callback)
            asset_buttons.addWidget(button)
        self.library_dock = self.dock(
            "Nodes / resources",
            "library",
            library,
            C.Qt.DockWidgetArea.LeftDockWidgetArea,
        )
        inspector = W.QWidget()
        right = W.QVBoxLayout(inspector)
        right.setContentsMargins(14, 12, 14, 12)
        self.inspector_title = W.QLabel("Selection")
        self.inspector_title.setObjectName("section")
        right.addWidget(self.inspector_title)
        self.properties = W.QFormLayout()
        right.addLayout(self.properties)
        right.addStretch()
        scroll = W.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(W.QFrame.Shape.NoFrame)
        scroll.setWidget(inspector)
        self.inspector_dock = self.dock(
            "Inspector", "details", scroll, C.Qt.DockWidgetArea.RightDockWidgetArea
        )
        preview = W.QWidget()
        layout = W.QVBoxLayout(preview)
        layout.setContentsMargins(12, 12, 12, 12)
        controls = W.QHBoxLayout()
        self.backend = W.QComboBox()
        self.backend.addItems(["OpenGL", "Vulkan", "D3D12"])
        self.backend.setCurrentText(getattr(self.args, "backend", "OpenGL"))
        self.backend.currentTextChanged.connect(lambda _: self.schedule())
        controls.addWidget(self.backend)
        self.preview_state = W.QLabel("Ready")
        self.compile_spinner = BusyIndicator()
        controls.addWidget(self.compile_spinner)
        controls.addWidget(self.preview_state)
        layout.addLayout(controls)
        self.preview_mode = W.QComboBox()
        self.preview_mode.addItems(
            [
                "Material graph",
                "Post-process shader",
                "Fullscreen shader",
                "Scene material shader",
                "Surface shader",
            ]
        )
        self.preview_mode.currentIndexChanged.connect(self.preview_mode_changed)
        layout.addWidget(self.preview_mode)
        mesh_controls = W.QHBoxLayout()
        self.mesh = W.QComboBox()
        self.mesh.addItems(["Quad", "Plane", "Cube", "Sphere", "Torus", "Suzanne"])
        self.mesh.setCurrentText(str(self.settings.value("previewMesh", "Sphere")))
        self.mesh.currentTextChanged.connect(self.preview_changed)
        mesh_controls.addWidget(self.mesh)
        self.preview_lit = W.QCheckBox("Studio light")
        self.preview_lit.setChecked(True)
        self.preview_lit.toggled.connect(self.preview_changed)
        mesh_controls.addWidget(self.preview_lit)
        reset = W.QPushButton("Reset")
        reset.clicked.connect(lambda: self.picture.reset())
        mesh_controls.addWidget(reset)
        layout.addLayout(mesh_controls)
        self.animate = W.QCheckBox("Animate time inputs")
        self.animate.setChecked(False)
        self.animate.toggled.connect(
            lambda enabled: self.node_previews.invalidate() if enabled else None
        )
        layout.addWidget(self.animate)
        self.post_controls = W.QWidget()
        post_controls = W.QFormLayout(self.post_controls)
        post_controls.setContentsMargins(0, 0, 0, 0)
        self.exposure = W.QDoubleSpinBox()
        self.exposure.setRange(0.05, 16)
        self.exposure.setValue(1)
        self.exposure.setSingleStep(0.1)
        self.vignette = W.QDoubleSpinBox()
        self.vignette.setRange(0, 2)
        self.vignette.setValue(0.15)
        self.vignette.setSingleStep(0.05)
        post_controls.addRow("Exposure", self.exposure)
        post_controls.addRow("Vignette", self.vignette)
        layout.addWidget(self.post_controls)
        self.post_controls.hide()
        self.exposure.valueChanged.connect(
            lambda value: setattr(self.picture, "exposure", value)
        )
        self.vignette.valueChanged.connect(
            lambda value: setattr(self.picture, "vignette", value)
        )
        from preview_widget import PreviewViewport

        self.picture = PreviewViewport()
        self.picture.cameraChanged.connect(self.camera_changed)
        self.picture.failed.connect(self.problem)
        self.picture.frameRendered.connect(self.viewport_stats)
        self.picture.configuringChanged.connect(self.update_compile_indicator)
        self.picture.configured.connect(self.viewport_configured)
        layout.addWidget(self.picture)
        self.preview_note = W.QLabel(
            "Drag to orbit · Scroll to zoom\nDouble-click to reset the camera"
        )
        self.preview_note.setWordWrap(True)
        layout.addWidget(self.preview_note)
        self.preview_dock = self.dock(
            "Core viewport",
            "preview",
            preview,
            C.Qt.DockWidgetArea.RightDockWidgetArea,
        )
        self.splitDockWidget(
            self.inspector_dock, self.preview_dock, C.Qt.Orientation.Vertical
        )
        self.source = W.QPlainTextEdit()
        self.source.setReadOnly(True)
        self.source.setFont(G.QFont("Cascadia Code", 10))
        self.highlighter = Highlighter(self.source.document())
        source_dock = self.dock(
            "Generated USL",
            "source",
            self.source,
            C.Qt.DockWidgetArea.BottomDockWidgetArea,
        )
        self.diagnostics = W.QTreeWidget()
        self.diagnostics.setHeaderLabels(["State / location", "Message"])
        self.diagnostics.setColumnWidth(0, 180)
        self.diagnostics.itemDoubleClicked.connect(self.focus_diagnostic)
        diagnostics_dock = self.dock(
            "Diagnostics",
            "diagnostics",
            self.diagnostics,
            C.Qt.DockWidgetArea.BottomDockWidgetArea,
        )
        self.diagnostics_dock = diagnostics_dock
        self.tabifyDockWidget(source_dock, diagnostics_dock)
        source_dock.hide()
        diagnostics_dock.hide()
        self.resizeDocks(
            [source_dock, diagnostics_dock], [175, 175], C.Qt.Orientation.Vertical
        )
        from code_editor import CodeWorkspace

        self.code_workspace = CodeWorkspace(self.args.build_dir, self)
        self.code_workspace.customNodeRequested.connect(self.create_function)
        self.code_workspace.nodeInterfaceRequested.connect(self.edit_current_node_definition)
        self.code_workspace.saved.connect(self.code_saved)
        self.code_workspace.useLibrary.connect(self.use_code_library)
        self.code_workspace.previewRequested.connect(self.preview_code)
        self.code_workspace.buffersChanged.connect(self.code_preview_changed)
        self.code_workspace.tabs.currentChanged.connect(self.code_preview_changed)
        self.workspaces.addTab(self.code_workspace, "USL code")
        self.status = W.QLabel("Ready")
        self.statusBar().addWidget(self.status, 1)
        self.minimap = MiniMap(self)
        self.navigation = Navigation(self)
        self.minimap.show()
        self.navigation.show()
        self.statusBar().addPermanentWidget(
            W.QLabel("  MMB pan · Wheel zoom · F frame · Tab add  ")
        )
        self.resizeDocks(
            [self.library_dock, self.inspector_dock],
            [235, 305],
            C.Qt.Orientation.Horizontal,
        )

    def style(self):
        W.QApplication.setStyle("Fusion")
        self.setStyleSheet(
            """QMainWindow,QWidget{background:#25282e;color:#d8e0eb;font-family:"Segoe UI";font-size:12px} QMenuBar,QMenu,QToolBar{background:#202227} QToolBar{spacing:7px;padding:9px;border-bottom:1px solid #364252} QDockWidget{font-weight:600} QDockWidget::title{background:#30343b;padding:9px} QLineEdit,QPlainTextEdit,QTreeWidget,QComboBox{background:#1d2026;border:1px solid #394658;border-radius:4px;padding:6px;selection-background-color:#37636d} QPushButton{background:#363c45;border:1px solid #505963;border-radius:4px;padding:7px 12px} QPushButton:hover{background:#3a5061;border-color:#78b6bd} QPushButton:disabled{color:#6e7b8c} QPushButton#primary{background:#306c73;border-color:#62a6ad} QLabel#brand{color:#9bd8d4;font-weight:700;font-size:13px} QLabel#section{color:#9db8cb;font-size:11px;font-weight:700;padding-top:10px} QLabel#preview{background:#121923;border:1px solid #3a4759;border-radius:5px} QStatusBar{background:#17202b;border-top:1px solid #354153} QTreeWidget::item{padding:4px} QTreeWidget::item:selected{background:#365c68} QScrollBar{background:#1c2430;width:11px;height:11px} QScrollBar::handle{background:#465368;min-height:25px} QTabBar::tab{background:#30343b;padding:8px 18px} QTabBar::tab:selected{background:#3a4b5b}"""
        )

    def refresh(self, frame=False):
        self.loading = True
        self.mesh.setEnabled("material" in self.graph)
        self.function_action.setVisible("material" not in self.graph)
        self.outline_label.setVisible("material" not in self.graph)
        self.outline.setVisible("material" not in self.graph)
        self.library_tabs.setTabEnabled(0, "material" in self.graph)
        self.preview_lit.setEnabled(
            "material" not in self.graph or not M.is_pbr(self.graph)
        )
        self.preview_lit.setToolTip(
            "Adds lighting to Unlit previews. Surface programs define their own PBR lighting."
        )
        if "material" not in self.graph:
            self.mesh.setCurrentText("Quad")
        self.cancel_wire(restore=False)
        self.selected = None
        self.items = {}
        self.edges = []
        self.edge_index = {}
        self.view.scene().clear()
        self.function_box.blockSignals(True)
        self.function_box.clear()
        self.function_box.addItems([f["name"] for f in self.graph["functions"]])
        self.function_box.setCurrentText(self.graph["active"])
        self.function_box.blockSignals(False)
        self.outline.clear()
        for fn in self.graph["functions"]:
            W.QTreeWidgetItem(self.outline, [fn["name"]])
        for data in self.fn["nodes"]:
            item = Node(self, data)
            self.items[data["id"]] = item
            self.view.scene().addItem(item)
        for dest in self.fn["nodes"]:
            for index, ref in enumerate(dest["inputs"]):
                if not ref:
                    continue
                src = self.items[ref[0]]
                output = next((p for p in src.outputs if p.name == ref[1]), None)
                if output:
                    edge = Wire(
                        self, output, self.items[dest["id"]].inputs[index], index
                    )
                    self.view.scene().addItem(edge)
                    self.edges.append(edge)
                    self.edge_index.setdefault(src.data["id"], []).append(edge)
                    self.edge_index.setdefault(dest["id"], []).append(edge)
        self.update_graph_bounds()
        self.populate_palette()
        self.populate_assets()
        self.populate_inputs()
        self.watch_libraries()
        self.loading = False
        self.selection_changed()
        self.update_source()
        self.minimap.update()
        self.title()
        if hasattr(self, "node_previews"):
            self.node_previews.targets_changed()
        if frame:
            self.frame(all_nodes=True)

    def restore(self, state, shader=True):
        self.graph = copy.deepcopy(state)
        self.refresh()
        if shader:
            self.schedule()

    def commit(self, label, before, redraw=True, shader=True):
        after = self.snapshot()
        if before == after:
            return
        self.undo.push(
            SnapshotCommand(self, label, before, after, skip_first=True, shader=shader)
        )
        if redraw:
            self.refresh()
        else:
            self.update_source()
        self.minimap.update()
        if shader:
            self.schedule()
        self.title()

    def schedule(self):
        self.shader_revision += 1
        self.generation += 1
        if hasattr(self, "node_previews"):
            self.node_previews.invalidate()
        if self.live.isChecked():
            self.preview_timer.start(550)

    def update_source(self):
        try:
            self.generated, self.line_nodes = D.emit(self.graph)
            self.source.setPlainText(self.generated)
        except ValueError as e:
            self.source.setPlainText(str(e))
            self.status.setText(str(e))

    def update_edges(self, key=None):
        for edge in self.edge_index.get(key, []) if key is not None else self.edges:
            edge.update_path()
        if not self.bounds_timer.isActive():
            self.bounds_timer.start(32)

    def update_graph_bounds(self):
        bounds = C.QRectF()
        for node in self.items.values():
            bounds = bounds.united(
                C.QRectF(node.pos(), C.QSizeF(node.width, node.height))
            )
        self.graph_bounds = bounds if not bounds.isEmpty() else C.QRectF(0, 0, 1, 1)
        visible = self.view.mapToScene(self.view.viewport().rect()).boundingRect()
        self.view.setSceneRect(
            self.graph_bounds.united(visible).adjusted(-2400, -2400, 2400, 2400)
        )
        if hasattr(self, "minimap"):
            self.minimap.update()

    def switch_function(self, name):
        if (
            self.loading
            or name not in [f["name"] for f in self.graph["functions"]]
            or name == self.graph["active"]
        ):
            return
        self.graph["active"] = name
        self.refresh(frame=True)

    def populate_palette(self, *_):
        query = self.search.text().lower()
        if not self.palette_query:
            iterator = W.QTreeWidgetItemIterator(self.palette)
            self.palette_expanded = set()
            while iterator.value():
                item = iterator.value()
                if item.isExpanded():
                    self.palette_expanded.add(item.text(0))
                iterator += 1
        self.palette_query = query
        self.palette.clear()
        groups = {
            "Values": list(D.TYPES[:8]),
            "Math / vector": list(D.BUILTINS),
            "Custom functions": [
                f["name"]
                for f in self.graph["functions"]
                if f["name"] not in ("vert", "frag", "compute")
            ],
            "Imported functions": list(self.graph.get("library", {})),
        }
        if "material" in self.graph:
            groups = {
                "Inputs": ["Input:" + i["id"] for i in M.material_inputs(self.graph)],
                "Coordinates": ["UV"],
                "Textures": ["Sample Texture2D"],
                "Material images": [
                    "Image:" + i["id"] for i in self.graph["material"]["images"]
                ],
                **groups,
            }
        groups.pop("Imported functions", None)
        for name, sig in self.graph.get("library", {}).items():
            if self.custom_library.contains(sig["path"]) or self.builtin_library.contains(sig["path"]):
                continue
            if sig.get("meta", {}).get("embedded"):
                continue
            groups.setdefault(
                "USL / " + sig.get("meta", {}).get("category", "Custom"), []
            ).append(name)
        for key, entry in self.builtin_library.entries.items():
            if entry["signature"]["meta"].get("embedded"):
                continue
            groups.setdefault(entry["category"] or "Built-ins", []).append(key)
        for title, values in groups.items():
            matches = [
                name
                for name in values
                if query in (name + " " + self.node_title(name) + " " + title).lower()
            ]
            if not matches:
                continue
            parent = W.QTreeWidgetItem(self.palette, [title])
            parent.setForeground(0, G.QColor("#8fa8be"))
            for name in matches:
                item = W.QTreeWidgetItem(parent, [self.node_title(name)])
                item.setData(0, C.Qt.ItemDataRole.UserRole, name)
                item.setData(0, TINT_ROLE, self.operation_color(name, title))
                entry = self.builtin_library.entries.get(name)
                sig = entry["signature"] if entry else self.graph.get("library", {}).get(name, {})
                item.setToolTip(
                    0,
                    sig.get("meta", {}).get("description", self.node_title(name))
                    + ("\n" + sig.get("source", "").split("\n")[0] + "\nRight-click to edit USL source" if sig else "\nDrag onto the graph to add"),
                )
            parent.setExpanded(bool(query) or title in self.palette_expanded)
        self.populate_custom_palette(query)

    def populate_custom_palette(self, query):
        root = W.QTreeWidgetItem(self.palette, ["Custom/"])
        root.setToolTip(0, str(self.custom_library.directory))
        root.setExpanded(bool(query) or "Custom/" in self.palette_expanded)
        groups = {"": root}
        if not query:
            create = W.QTreeWidgetItem(root, ["Create custom node…"])
            create.setData(0, C.Qt.ItemDataRole.UserRole, "CustomCreate")
        for key, entry in self.custom_library.entries.items():
            signature = entry["signature"]
            title = signature["meta"].get("title", entry["function"])
            if (
                query
                not in (
                    title + " " + entry["function"] + " " + entry["category"]
                ).lower()
            ):
                continue
            parts = [
                p
                for p in entry["category"].replace("\\", "/").split("/")
                if p and p != "."
            ]
            parent, category = root, ""
            for part in parts:
                category = (category + "/" + part).strip("/")
                if category not in groups:
                    groups[category] = W.QTreeWidgetItem(parent, [part])
                    groups[category].setExpanded(bool(query) or part in self.palette_expanded)
                parent = groups[category]
            item = W.QTreeWidgetItem(parent, [title])
            item.setData(0, C.Qt.ItemDataRole.UserRole, key)
            item.setData(0, TINT_ROLE, signature["meta"].get("style", {}).get("color", "#9581bd"))
            item.setToolTip(
                0,
                signature["meta"].get("description", "")
                + "\n"
                + str(entry["path"])
                + "\nRight-click to edit this node",
            )
        for path, message in self.custom_library.errors.items():
            if query and query not in (path + message).lower():
                continue
            item = W.QTreeWidgetItem(root, [Path(path).name + " — needs attention"])
            item.setForeground(0, G.QColor("#de8290"))
            item.setToolTip(0, message)
            item.setData(0, C.Qt.ItemDataRole.UserRole, "CustomEdit:" + path)

    def watch_custom_nodes(self):
        if not hasattr(self, "custom_watcher"):
            return
        paths = self.custom_watcher.files() + self.custom_watcher.directories()
        if paths:
            self.custom_watcher.removePaths(paths)
        directories = [self.builtin_library.directory, self.custom_library.directory] + [
            p
            for p in self.custom_library.directory.rglob("*")
            if p.is_dir() and not p.name.startswith(".")
        ]
        directories += [p for p in self.builtin_library.directory.rglob("*") if p.is_dir()]
        files = [Path(p) for p in self.custom_library.fingerprints.keys() | self.builtin_library.fingerprints.keys() if Path(p).is_file()]
        self.custom_watcher.addPaths([str(p) for p in directories + files])

    def refresh_custom_nodes(self):
        self.custom_timer.stop()
        changed = self.custom_library.scan()
        builtin_changed = self.builtin_library.scan()
        self.watch_custom_nodes()
        self.populate_palette()
        linked = set(self.graph.get("library_files", [])) | {
            s["path"] for s in self.graph.get("library", {}).values()
        }
        if (changed or builtin_changed) and linked.intersection(self.custom_library.changed_files | self.builtin_library.changed_files):
            self.reload_library()

    def open_builtin_sources(self):
        paths = sorted(self.builtin_library.directory.rglob("*.usl"))
        labels = [p.relative_to(self.builtin_library.directory).as_posix() for p in paths]
        selected, ok = W.QInputDialog.getItem(self, "Built-in USL source", "Choose a module to edit (Ctrl+S refreshes its nodes):", labels, 0, False)
        if ok and selected:
            self.open_code_path(self.builtin_library.directory / selected)

    def operation_color(self, operation, group=""):
        entry = self.custom_library.entries.get(operation) or self.builtin_library.entries.get(operation)
        if entry:
            return entry["signature"]["meta"].get("style", {}).get("color", "#9581bd" if operation.startswith("Custom:") else category_color(entry["category"]))
        if operation in ("sample", "sampleLevel", "Sample Texture2D") or operation.startswith("Image:"):
            return category_color("Textures")
        if group == "Custom functions":
            return "#9581bd"
        return category_color(group.removeprefix("USL / "))

    def node_color(self, node):
        sig = self.graph.get("library", {}).get(node.get("function"), {})
        meta = sig.get("meta", {})
        if meta.get("style", {}).get("color"):
            return meta["style"]["color"]
        if node["op"] == "return":
            return category_color("Output")
        if sig and (self.custom_library.contains(sig["path"]) or not self.builtin_library.contains(sig["path"])):
            return "#9581bd"
        if sig:
            return category_color(meta.get("category", "Math"))
        if node["op"] == "call" and any(f["name"] == node.get("function") for f in self.graph["functions"]):
            return "#9581bd"
        if node["op"] in ("image", "sample_texture") or node.get("function") in ("sample", "sampleLevel"):
            return category_color("Textures")
        if node["op"] in ("reference", "parameter", "member", "material_input"):
            return category_color("Inputs")
        return category_color("Math")

    def open_custom_folder(self):
        G.QDesktopServices.openUrl(
            C.QUrl.fromLocalFile(str(self.custom_library.directory))
        )

    def custom_node_menu(self, pos):
        item = self.palette.itemAt(pos)
        operation = item.data(0, C.Qt.ItemDataRole.UserRole) if item else None
        menu = W.QMenu(self)
        entry = self.custom_library.entries.get(operation) or self.builtin_library.entries.get(operation)
        if entry:
            menu.addAction("Add node", lambda: self.add(operation))
            menu.addAction("Edit node interface…", lambda: self.edit_node_definition(entry["path"], entry["function"]))
            menu.addAction(
                "Edit node in USL code", lambda: self.open_code_path(entry["path"])
            )
            menu.addSeparator()
        elif operation in self.graph.get("library", {}):
            path = Path(self.graph["library"][operation]["path"])
            menu.addAction("Edit node in USL code", lambda: self.open_code_path(path))
        elif operation and operation.startswith("CustomEdit:"):
            menu.addAction("Edit node in USL code", lambda: self.add(operation))
        menu.addAction("Create custom node…", self.create_function)
        menu.addAction("Open custom folder", self.open_custom_folder)
        menu.addAction("Refresh custom nodes", self.refresh_custom_nodes)
        menu.exec(self.palette.viewport().mapToGlobal(pos))

    def palette_menu(self, global_pos, scene_pos):
        menu = W.QMenu(self)
        search = W.QLineEdit()
        search.setPlaceholderText("Search nodes…")
        widget = W.QWidgetAction(menu)
        widget.setDefaultWidget(search)
        menu.addAction(widget)
        actions = []
        for name in (
            (
                ["UV", "Sample Texture2D"]
                + ["Input:" + i["id"] for i in M.material_inputs(self.graph)]
                + ["Image:" + i["id"] for i in self.graph["material"]["images"]]
                if "material" in self.graph
                else []
            )
            + list(D.TYPES[:8])
            + list(D.BUILTINS)
            + [
                f["name"]
                for f in self.graph["functions"]
                if f["name"] not in ("vert", "frag", "compute")
            ]
            + [
                name
                for name, sig in self.graph.get("library", {}).items()
                if not sig.get("meta", {}).get("embedded")
                and not self.custom_library.contains(sig["path"])
                and not self.builtin_library.contains(sig["path"])
            ]
            + list(self.custom_library.entries)
            + [key for key, entry in self.builtin_library.entries.items() if not entry["signature"]["meta"].get("embedded")]
        ):
            action = menu.addAction(self.node_title(name))
            action.triggered.connect(
                lambda checked=False, n=name: self.add(n, scene_pos)
            )
            actions.append(action)
        search.textChanged.connect(
            lambda text: [
                a.setVisible(text.lower() in a.text().lower()) for a in actions
            ]
        )
        search.setFocus()
        menu.exec(global_pos)

    def add(self, operation, position=None):
        if not operation:
            return
        if operation == "CustomCreate":
            self.create_function()
            return
        if operation.startswith("CustomEdit:"):
            self.open_code_path(Path(operation[len("CustomEdit:") :]))
            return
        before = self.snapshot()
        point = position or self.view.mapToScene(self.view.viewport().rect().center())
        if operation in self.custom_library.entries or operation in self.builtin_library.entries:
            entry = self.custom_library.entries.get(operation) or self.builtin_library.entries[operation]
            if "material" not in self.graph:
                self.status.setText("Open a material to use custom library nodes.")
                return
            try:
                M.add_library(self.graph, entry["path"])
                if entry["signature"]["meta"].get("output"):
                    node = M.add_output(self.graph, entry["function"], (point.x(), point.y()))
                    self.graph["active"] = "frag"
                else:
                    node = M.add_node(
                        self.graph, entry["function"], (point.x(), point.y())
                    )
                self.commit("Add library node", before)
                self.items[node["id"]].setSelected(True)
            except (ValueError, OSError) as error:
                self.graph = before
                self.refresh()
                self.problem(str(error))
            return
        if "material" in self.graph and operation in M.output_definitions(self.graph):
            node = M.add_output(self.graph, operation, (point.x(), point.y()))
        else:
            node = (M.add_node if "material" in self.graph else D.add_node)(
                self.graph, operation, (point.x(), point.y())
            )
        self.commit("Add " + operation, before)
        self.items[node["id"]].setSelected(True)

    def frame(self, all_nodes=False):
        selected = [
            item for item in self.view.scene().selectedItems() if isinstance(item, Node)
        ]
        items = list(self.items.values()) if all_nodes or not selected else selected
        if not items:
            return
        bounds = items[0].sceneBoundingRect()
        for item in items[1:]:
            bounds = bounds.united(item.sceneBoundingRect())
        self.view.fitInView(
            bounds.adjusted(-80, -80, 80, 80), C.Qt.AspectRatioMode.KeepAspectRatio
        )
        if self.view.transform().m11() > 1.2:
            self.view.resetTransform()
            self.view.centerOn(bounds.center())
        self.zoom_label.setText(f"{self.view.transform().m11()*100:.0f}%")
        self.minimap.update()

    def arrange(self):
        before = self.snapshot()
        D.auto_layout(self.graph, self.graph["active"])
        after = {n["id"]: list(n["position"]) for n in self.fn["nodes"]}
        old = {n["id"]: list(n["position"]) for n in D.function(before)["nodes"]}
        for key, pos in after.items():
            self.items[key].setPos(*pos)
        self.undo.push(MoveNodesCommand(self, old, after))
        self.update_graph_bounds()
        self.frame(all_nodes=True)

    def pin_at(self, pos):
        return next(
            (
                i
                for i in self.view.scene().items(
                    C.QRectF(pos - C.QPointF(9, 9), C.QSizeF(18, 18))
                )
                if isinstance(i, Pin)
            ),
            None,
        )

    def start_wire(self, pin, pos, alternate=False):
        self.cancel_wire()
        before = self.snapshot()
        if alternate:
            if pin.output:
                for n in self.fn["nodes"]:
                    n["inputs"] = [
                        None if ref == [pin.node.data["id"], pin.name] else ref
                        for ref in n["inputs"]
                    ]
            else:
                pin.node.data["inputs"][pin.index] = None
            self.commit("Disconnect socket", before)
            return
        if pin.output:
            source = [pin.node.data["id"], pin.name]
            origin = None
        else:
            source = copy.deepcopy(pin.node.data["inputs"][pin.index])
            origin = (pin.node.data["id"], pin.index)
            if source:
                pin.node.data["inputs"][pin.index] = None
        self.wire = {
            "source": source,
            "origin": origin,
            "start": pin.scenePos(),
            "before": before,
        }
        self.ghost = W.QGraphicsPathItem()
        self.ghost.setPen(G.QPen(G.QColor("#d5e4eb"), 2, C.Qt.PenStyle.DashLine))
        self.ghost.setZValue(10)
        self.view.scene().addItem(self.ghost)
        for edge in self.edges:
            if (
                origin
                and edge.dest.node.data["id"] == origin[0]
                and edge.index == origin[1]
            ):
                edge.hide()
        self.move_wire(pos)
        self.status.setText(
            "Drop on a compatible socket. Empty canvas breaks an existing input. Escape restores it."
        )

    def move_wire(self, pos):
        if not self.wire:
            return
        start = self.wire["start"]
        source = self.wire["source"]
        if source:
            item = self.items[source[0]]
            start = next(p.scenePos() for p in item.outputs if p.name == source[1])
        self.ghost.setPath(curve(start, pos) if source else curve(pos, start))

    def finish_wire(self, pos):
        if not self.wire:
            return
        wire = self.wire
        pin = self.pin_at(pos)
        self.wire = None
        if self.ghost:
            self.view.scene().removeItem(self.ghost)
            self.ghost = None
        try:
            if pin:
                if wire["source"] and not pin.output:
                    D.connect(
                        self.graph,
                        wire["source"][0],
                        pin.node.data["id"],
                        pin.index,
                        wire["source"][1],
                    )
                elif not wire["source"] and pin.output and wire["origin"]:
                    D.connect(
                        self.graph,
                        pin.node.data["id"],
                        wire["origin"][0],
                        wire["origin"][1],
                        pin.name,
                    )
                else:
                    raise ValueError("Connect an output to an input")
            self.commit(
                "Reconnect sockets" if pin else "Break connection", wire["before"]
            )
            self.refresh()
            self.status.setText("Connected" if pin else "Connection removed")
        except ValueError as error:
            self.graph = wire["before"]
            self.refresh()
            self.status.setText(str(error))

    def cancel_wire(self, restore=True):
        if self.wire and restore:
            before = self.wire["before"]
            self.wire = None
            self.graph = before
            self.refresh()
            return
        self.wire = None
        if self.ghost:
            try:
                self.view.scene().removeItem(self.ghost)
            except RuntimeError:
                pass
        self.ghost = None
        for edge in self.edges:
            edge.show()

    def disconnect(self, key, slot):
        before = self.snapshot()
        D.node_map(self.fn)[key]["inputs"][slot] = None
        self.commit("Break connection", before)

    def reroute(self, edge, pos):
        before = self.snapshot()
        source = edge.dest.node.data["inputs"][edge.index]
        key = edge.dest.node.data["id"]
        slot = edge.index
        node = D.add_node(self.graph, "reroute", (pos.x(), pos.y()))
        kind = D.output_type(self.fn, source)
        node["type"] = kind
        node["input_ports"][0]["type"] = kind
        node["outputs"][0]["type"] = kind
        node["inputs"][0] = source
        node["input_ports"][0]["default"] = D.default_value(kind)
        D.connect(self.graph, node["id"], key, slot)
        self.commit("Insert reroute", before)

    def selection_changed(self):
        if self.loading:
            return
        selected = [i for i in self.view.scene().selectedItems() if isinstance(i, Node)]
        self.selected = selected[0].data["id"] if selected else None
        while self.properties.rowCount():
            self.properties.removeRow(0)
        self.inspector_title.setText(
            f"{len(selected)} NODES SELECTED"
            if len(selected) > 1
            else (
                "NODE DETAILS"
                if selected
                else (
                    "MATERIAL"
                    if "material" in self.graph
                    else "FUNCTION / " + self.graph["active"]
                )
            )
        )
        if not selected:
            if "material" in self.graph:
                name = W.QLineEdit(self.graph["material"]["meta"]["name"])
                name.editingFinished.connect(
                    lambda: self.material_property("name", name.text())
                )
                self.properties.addRow("Material", name)
                self.properties.addRow("Surface", self.output_choice())
                description = W.QLineEdit(
                    self.graph["material"]["meta"].get("description", "")
                )
                description.editingFinished.connect(
                    lambda: self.material_property("description", description.text())
                )
                self.properties.addRow("Description", description)
            else:
                self.properties.addRow("Nodes", W.QLabel(str(len(self.fn["nodes"]))))
                self.properties.addRow("Returns", W.QLabel(self.fn["return_type"]))
            return
        n = selected[0].data
        label = W.QLineEdit(n.get("label", n["title"]))
        label.editingFinished.connect(
            lambda: self.change_property(n["id"], "label", label.text())
        )
        self.properties.addRow("Title", label)
        self.properties.addRow("Type", W.QLabel(n["type"]))
        self.properties.addRow("Operation", W.QLabel(n["op"].replace("_", " ").title()))
        if n["op"] == "return" and "material" in self.graph:
            self.properties.addRow("Surface", self.output_choice(n["id"]))
            active = W.QCheckBox("Active surface output")
            active.setChecked(M.active_output(self.graph)["id"] == n["id"])
            active.setEnabled(not active.isChecked())
            active.clicked.connect(lambda: self.activate_output(n["id"]))
            self.properties.addRow(active)
        if n["op"] == "material_input":
            choice = W.QComboBox()
            for item in M.material_inputs(self.graph):
                choice.addItem(item["name"] + " / " + item["type"], item["id"])
            choice.setCurrentIndex(choice.findData(n["input"]))
            choice.currentIndexChanged.connect(
                lambda _: self.retarget_input(n["id"], choice.currentData())
            )
            self.properties.addRow("Read input", choice)
            self.properties.addRow(
                W.QLabel("Select its definition in Inputs to edit its value.")
            )
        if n["op"] == "image":
            choice = W.QComboBox()
            choice.addItems([i["id"] for i in self.graph["material"]["images"]])
            choice.setCurrentText(n["image"])
            choice.currentTextChanged.connect(
                lambda key: self.change_property(n["id"], "image", key)
            )
            self.properties.addRow("Image", choice)
            asset = next(
                i for i in self.graph["material"]["images"] if i["id"] == n["image"]
            )
            srgb = W.QCheckBox("sRGB color image")
            srgb.setChecked(asset["color_space"] == "srgb")
            srgb.toggled.connect(
                lambda enabled: self.change_image_space(asset["id"], enabled)
            )
            self.properties.addRow(srgb)
        if n["op"] == "literal":
            value = W.QLineEdit(str(n["value"]))
            value.editingFinished.connect(
                lambda: self.change_property(n["id"], "value", value.text())
            )
            self.properties.addRow("Value", value)
            if n["type"] == "vec4":
                button = W.QPushButton("Choose color…")
                button.clicked.connect(lambda: self.choose_color(n["id"]))
                self.properties.addRow(button)
        if n["op"] == "member":
            field = W.QLineEdit(n["member"])
            field.editingFinished.connect(
                lambda: self.change_property(n["id"], "member", field.text())
            )
            self.properties.addRow("Field / swizzle", field)
        for index, p in enumerate(n["input_ports"]):
            if n["inputs"][index]:
                self.properties.addRow(
                    p.get("label", p["name"]), W.QLabel("● " + p["type"] + " connected")
                )
            elif "default" in p:
                entry = W.QLineEdit(str(p["default"]))
                entry.editingFinished.connect(
                    lambda i=index, e=entry: self.change_default(n["id"], i, e.text())
                )
                self.properties.addRow(p.get("label", p["name"]), entry)
            else:
                self.properties.addRow(
                    p.get("label", p["name"]), W.QLabel("○ " + p["type"] + " required")
                )
        if n["op"] != "parameter":
            if n.get("function") in self.graph.get("library", {}):
                interface = W.QPushButton("Edit node interface…")
                interface.clicked.connect(lambda: self.edit_selected_node_definition(n))
                self.properties.addRow(interface)
            button = W.QPushButton(
                "Inspect source block" if n["op"] == "code" else "Edit USL function"
            )
            button.clicked.connect(lambda: self.inspect_code(n))
            self.properties.addRow(button)

    def change_property(self, key, field, value):
        n = D.node_map(self.fn).get(key)
        if not n or n.get(field) == value:
            return
        if not value.strip():
            self.status.setText("A value cannot be empty")
            return
        before = self.snapshot()
        n[field] = value
        self.commit("Edit " + field, before)

    def change_default(self, key, index, value):
        before = self.snapshot()
        D.node_map(self.fn)[key]["input_ports"][index]["default"] = value
        self.commit("Edit input default", before)

    def choose_color(self, key):
        chosen = W.QColorDialog.getColor(
            G.QColor("#ffffff"),
            self,
            "Constant color",
            W.QColorDialog.ColorDialogOption.ShowAlphaChannel,
        )
        if chosen.isValid():
            self.change_property(
                key,
                "value",
                f"vec4({chosen.redF():.6f}, {chosen.greenF():.6f}, {chosen.blueF():.6f}, {chosen.alphaF():.6f})",
            )

    def selected_ids(self):
        return {
            i.data["id"]
            for i in self.view.scene().selectedItems()
            if isinstance(i, Node)
        }

    def select_all(self):
        for item in self.items.values():
            item.setSelected(True)

    def delete_selected(self):
        ids = self.selected_ids()
        wires = [i for i in self.view.scene().selectedItems() if isinstance(i, Wire)]
        if not ids and not wires:
            return
        if any(
            (n["op"] == "parameter" or n["op"] == "return" and "material" not in self.graph) and n["id"] in ids
            for n in self.fn["nodes"]
        ):
            self.status.setText(
                "Function parameters and function returns cannot be deleted."
            )
            return
        if "material" in self.graph and not any(n["id"] not in ids for n in M.output_nodes(self.graph)):
            self.status.setText("Keep at least one pink surface output. Add another output before deleting this one.")
            return
        before = self.snapshot()
        for wire in wires:
            wire.dest.node.data["inputs"][wire.index] = None
        self.fn["nodes"] = [n for n in self.fn["nodes"] if n["id"] not in ids]
        self.fn["sequence"] = [key for key in self.fn["sequence"] if key not in ids]
        if "material" in self.graph:
            M.activate_output(self.graph, M.active_output(self.graph)["id"])
        for n in self.fn["nodes"]:
            n["inputs"] = [
                None if ref and ref[0] in ids else ref for ref in n["inputs"]
            ]
        self.commit("Delete nodes", before)

    def copy(self):
        ids = self.selected_ids()
        W.QApplication.clipboard().setText(
            json.dumps(
                {
                    "ignis_clipboard": 2,
                    "nodes": [n for n in self.fn["nodes"] if n["id"] in ids],
                }
            )
        )

    def paste(self):
        before = self.snapshot()
        try:
            data = json.loads(W.QApplication.clipboard().text())
            assert data.get("ignis_clipboard") == 2
            eligible = [
                n for n in data["nodes"] if n["op"] not in ("parameter", "return")
            ]
            mapping = {
                n["id"]: f'{self.graph["active"]}_paste_{time.time_ns()}_{i}'
                for i, n in enumerate(eligible)
            }
            added = []
            for n in copy.deepcopy(eligible):
                old = n["id"]
                n["id"] = mapping[old]
                n["inputs"] = [
                    [mapping[r[0]], r[1]] if r and r[0] in mapping else None
                    for r in n["inputs"]
                ]
                n["position"] = [n["position"][0] + 40, n["position"][1] + 40]
                self.fn["nodes"].append(n)
                added.append(n["id"])
            D.validate(self.graph)
            self.commit("Paste nodes", before)
            for key in added:
                self.items[key].setSelected(True)
        except (ValueError, KeyError, AssertionError, TypeError) as e:
            self.graph = before
            self.status.setText("Invalid node clipboard: " + str(e))

    def duplicate(self):
        self.copy()
        self.paste()

    def inspect_code(self, node):
        if node["op"] == "call" or node["op"] == "return" and node.get("function"):
            name = node["function"]
            if any(f["name"] == name for f in self.graph["functions"]):
                self.switch_function(name)
                return
            imported = self.graph.get("library", {}).get(name)
            if imported:
                path = Path(imported["path"])
                try:
                    text = path.read_text(encoding="utf-8-sig")
                except OSError as error:
                    self.problem(str(error))
                    return
                line = next(
                    (
                        i
                        for i, l in enumerate(text.splitlines())
                        if l.startswith("def " + name + "(")
                    ),
                    0,
                )
                self.open_code_path(path, line)
                return
        if node["op"] == "code":
            text = self.code_dialog("Source block · " + node["title"], node["code"])
            if text is not None:
                self.change_property(node["id"], "code", text)
        else:
            before = self.snapshot()
            try:
                if node["op"] == "return" and "material" in self.graph:
                    entry = self.builtin_library.source_for("unlit_surface")
                    if entry is None:
                        raise ValueError("The Unlit Surface USL module is missing")
                    M.add_library(self.graph, entry["path"])
                    M.set_output(self.graph, "unlit_surface", node["id"])
                    path = Path(entry["path"])
                else:
                    from embedded_nodes import expose_source
                    path = expose_source(self.graph, node, self.builtin_library.directory)
                self.commit("Expose embedded USL source", before)
                self.builtin_library.scan()
                self.open_code_path(path)
            except (ValueError, OSError) as error:
                self.graph = before
                self.refresh()
                self.problem(str(error))

    def code_dialog(self, title, source, readonly=False):
        dialog = W.QDialog(self)
        dialog.setWindowTitle(title)
        dialog.resize(760, 530)
        layout = W.QVBoxLayout(dialog)
        from code_editor import CodeEditor

        editor = CodeEditor(
            source,
            path=(
                M.base(self.graph) / "custom_nodes.usl"
                if "material" in self.graph
                else None
            ),
        )
        editor.setReadOnly(readonly)
        editor.setFont(G.QFont("Cascadia Code", 11))

        layout.addWidget(editor)
        buttons = W.QDialogButtonBox(
            W.QDialogButtonBox.StandardButton.Close
            if readonly
            else W.QDialogButtonBox.StandardButton.Save
            | W.QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        return (
            editor.toPlainText()
            if dialog.exec() == W.QDialog.DialogCode.Accepted
            else None
        )

    def watch_libraries(self):
        if not hasattr(self, "watcher"):
            return
        files = self.watcher.files()
        if files:
            self.watcher.removePaths(files)
        paths = sorted(
            {
                path
                for path in self.graph.get("library_files", [])
                if Path(path).is_file()
            }
            | {
                sig["path"]
                for sig in self.graph.get("library", {}).values()
                if Path(sig["path"]).is_file()
            }
        )
        if paths:
            self.watcher.addPaths(paths)

    def node_title(self, name):
        if name in self.builtin_library.entries:
            entry = self.builtin_library.entries[name]
            return entry["signature"]["meta"].get("title", entry["function"])
        if name in self.custom_library.entries:
            entry = self.custom_library.entries[name]
            return entry["signature"]["meta"].get("title", entry["function"])
        if name.startswith("Input:") and "material" in self.graph:
            item = M.find_input(self.graph, name.split(":", 1)[1])
            return item["name"] + " (" + item["type"] + ")"
        return (
            self.graph.get("library", {})
            .get(name, {})
            .get("meta", {})
            .get("title", name)
        )

    def material_property(self, key, value):
        before = self.snapshot()
        self.graph["material"]["meta"][key] = value
        self.commit("Edit material", before)

    def populate_assets(self):
        self.assets.clear()
        for kind, entries in [
            ("image", self.graph.get("material", {}).get("images", [])),
            ("usl", self.graph.get("material", {}).get("usl", [])),
        ]:
            for entry in entries:
                item = W.QTreeWidgetItem(
                    self.assets,
                    [
                        (
                            ("Image / " + entry["id"])
                            if kind == "image"
                            else "USL / " + Path(entry["path"]).name
                        )
                    ],
                )
                item.setToolTip(0, entry["path"])
                item.setData(
                    0,
                    C.Qt.ItemDataRole.UserRole,
                    (kind, entry.get("id", entry["path"])),
                )

    def change_image_space(self, key, enabled):
        before = self.snapshot()
        next(i for i in self.graph["material"]["images"] if i["id"] == key)[
            "color_space"
        ] = ("srgb" if enabled else "linear")
        self.commit("Image color space", before)

    def inspect_asset(self, item, _):
        kind, key = item.data(0, C.Qt.ItemDataRole.UserRole)
        entry = next(
            i
            for i in self.graph["material"]["images" if kind == "image" else "usl"]
            if i.get("id", i["path"]) == key
        )
        self.view.scene().clearSelection()
        while self.properties.rowCount():
            self.properties.removeRow(0)
        self.inspector_title.setText(
            "IMAGE REFERENCE" if kind == "image" else "USL NODE LIBRARY"
        )
        label = W.QLabel(entry["path"])
        label.setWordWrap(True)
        self.properties.addRow("Path", label)
        button = W.QPushButton("Relink reference...")
        button.clicked.connect(lambda: self.relink_asset(kind, key))
        self.properties.addRow(button)
        if kind == "image":
            srgb = W.QCheckBox("sRGB color image")
            srgb.setChecked(entry["color_space"] == "srgb")
            srgb.toggled.connect(lambda checked: self.change_image_space(key, checked))
            self.properties.addRow(srgb)

    def relink_asset(self, kind, key):
        path, _ = W.QFileDialog.getOpenFileName(
            self,
            "Relink dependency",
            str(M.base(self.graph)),
            (
                "USL (*.usl)"
                if kind == "usl"
                else "Images (*.png *.jpg *.jpeg *.bmp *.tga)"
            ),
        )
        if not path:
            return
        before = self.snapshot()
        entry = next(
            i
            for i in self.graph["material"]["images" if kind == "image" else "usl"]
            if i.get("id", i["path"]) == key
        )
        entry["path"] = M.relative(path, M.base(self.graph))
        try:
            if kind == "usl":
                M.refresh_library(self.graph)
            self.commit("Relink dependency", before)
        except (ValueError, OSError) as e:
            self.graph = before
            self.problem(str(e))

    def import_library(self):
        if "material" not in self.graph:
            return
        path, _ = W.QFileDialog.getOpenFileName(
            self,
            "Import USL node library",
            str(M.base(self.graph)),
            "USL node libraries (*.usl)",
        )
        if path:
            before = self.snapshot()
            try:
                M.add_library(self.graph, path)
                self.commit("Import node library", before)
            except (ValueError, OSError) as e:
                W.QMessageBox.warning(self, "Node library", str(e))

    def reload_library(self):
        if "material" not in self.graph:
            return
        try:
            M.refresh_library(self.graph)
            self.refresh()
            self.schedule()
        except (ValueError, OSError) as error:
            # Preserve existing calls while making updated definitions available for repair.
            self.refresh()
            self.problem(str(error))

    def import_image(self):
        if "material" not in self.graph:
            return
        paths, _ = W.QFileDialog.getOpenFileNames(
            self,
            "Reference material images",
            str(M.base(self.graph)),
            "Images (*.png *.jpg *.jpeg *.bmp *.tga)",
        )
        before = self.snapshot()
        try:
            for path in paths:
                M.add_image(self.graph, path)
            self.commit("Reference images", before)
        except (ValueError, OSError) as e:
            self.graph = before
            W.QMessageBox.warning(self, "Image", str(e))

    def asset_activated(self, item, _):
        kind, key = item.data(0, C.Qt.ItemDataRole.UserRole)
        if kind == "image":
            self.add("Image:" + key)
        else:
            path = M.resolve(self.graph, key)
            if not path.is_file():
                self.relink_asset(kind, key)
                return
            self.open_code_path(path)

    def remove_asset(self):
        item = self.assets.currentItem()
        if not item:
            return
        kind, key = item.data(0, C.Qt.ItemDataRole.UserRole)
        before = self.snapshot()
        m = self.graph["material"]
        if kind == "image":
            if any(
                i["type"] == "texture2D" and i["value"] == key
                for i in M.material_inputs(self.graph)
            ):
                self.status.setText(
                    "Relink material inputs using this image before removing it."
                )
                return
            if any(
                n.get("image") == key
                for f in self.graph["functions"]
                for n in f["nodes"]
            ):
                self.status.setText(
                    "Delete image sample nodes before removing their image reference."
                )
                return
            m["images"] = [i for i in m["images"] if i["id"] != key]
        else:
            used = {
                n.get("function") for f in self.graph["functions"] for n in f["nodes"]
            }
            try:
                names = M.read_library(M.resolve(self.graph, key))
            except (ValueError, OSError):
                names = used
            if used.intersection(names):
                self.status.setText(
                    "Delete calls to this library before removing its reference."
                )
                return
            m["usl"] = [i for i in m["usl"] if i["path"] != key]
            M.refresh_library(self.graph)
        self.commit("Remove dependency", before)

    def new_custom_node(self, name):
        try:
            path = self.custom_library.new_path(name)
            # Also reserve names of unsaved custom buffers in this editor.
            reserved = {
                self.code_workspace.tabs.widget(i).path
                for i in range(self.code_workspace.tabs.count())
            }
            index = 2
            original = path
            while path in reserved or path.exists():
                path = original.with_stem(original.stem + "_" + str(index))
                index += 1
            code = self.code_workspace.add_editor(
                self.custom_library.template(path, name), path
            )
            code.document().setModified(True)
            self.workspaces.setCurrentWidget(self.code_workspace)
            code.setFocus()
            self.status.setText(
                "Use Edit node interface for ports and appearance; Ctrl+S publishes under Custom/."
            )
            return code
        except (ValueError, OSError) as error:
            self.problem(str(error))

    def safe_to_replace(self):
        if self.undo.isClean():
            return True
        choice = W.QMessageBox.question(
            self,
            "Unsaved graph",
            "Save your changes before continuing?",
            W.QMessageBox.StandardButton.Save
            | W.QMessageBox.StandardButton.Discard
            | W.QMessageBox.StandardButton.Cancel,
        )
        if choice == W.QMessageBox.StandardButton.Cancel:
            return False
        return self.save() if choice == W.QMessageBox.StandardButton.Save else True

    def new(self):
        if self.safe_to_replace():
            self.graph = self.default_document()
            self.path = None
            self.undo.clear()
            self.refresh(frame=True)
            self.schedule()

    def open(self):
        if not self.safe_to_replace():
            return
        path, _ = W.QFileDialog.getOpenFileName(
            self,
            "Open material",
            str(self.path.parent if self.path else ROOT / "res/materials"),
            "Materials (*.material *.json);;USL source import (*.usl);;All files (*)",
        )
        if path:
            try:
                self.graph = self.load_document(Path(path))
                self.path = Path(path)
                self.undo.clear()
                self.refresh(frame=True)
                self.schedule()
                self.status.setText("Loaded " + path)
                for error in self.graph.get("dependency_errors", []):
                    self.problem(error)
            except (ValueError, OSError) as e:
                W.QMessageBox.warning(self, "Open failed", str(e))

    def save_current_document(self):
        if self.workspaces.currentWidget() is self.code_workspace:
            return self.code_workspace.save_file()
        return self.save()

    def save(self):
        if not self.path:
            return self.save_as()
        try:
            D.validate(self.graph)
            if "material" in self.graph and self.path.suffix.lower() != ".usl":
                M.save(self.graph, self.path)
                self.undo.setClean()
                self.title()
                self.status.setText("Saved " + str(self.path))
                return True
            text = (
                D.emit(self.graph, metadata=True)[0]
                if self.path.suffix.lower() == ".usl"
                else json.dumps(self.graph, indent=2) + "\n"
            )
            temporary = self.path.with_name(self.path.name + ".tmp")
            temporary.write_text(text, encoding="utf-8", newline="\n")
            temporary.replace(self.path)
            self.undo.setClean()
            self.status.setText("Saved " + str(self.path))
            return True
        except (ValueError, OSError) as e:
            W.QMessageBox.warning(self, "Save failed", str(e))
            return False

    def save_as(self):
        material = "material" in self.graph
        path, _ = W.QFileDialog.getSaveFileName(
            self,
            "Save material" if material else "Save imported USL graph",
            str(
                self.path
                or save_location(
                    "res/materials/Untitled.material"
                    if material
                    else "res/shaders/Untitled.usl"
                )
            ),
            (
                "Ignis material (*.material);;Graph document (*.json)"
                if material
                else "USL with graph layout (*.usl);;Graph document (*.json)"
            ),
        )
        if not path:
            return False
        previous = self.path
        self.path = Path(path)
        if self.save():
            self.title()
            return True
        self.path = previous
        return False

    def export(self):
        path, _ = W.QFileDialog.getSaveFileName(
            self,
            "Export USL",
            str(
                self.path.with_suffix(".usl")
                if self.path
                else save_location("res/materials/material.usl")
            ),
            "USL shader (*.usl)",
        )
        if path:
            try:
                Path(path).write_text(
                    D.emit(self.graph, metadata=True)[0], encoding="utf-8", newline="\n"
                )
                self.status.setText("Exported " + path)
            except (ValueError, OSError) as e:
                W.QMessageBox.warning(self, "Export failed", str(e))

    def code_saved(self, path):
        if self.builtin_library.contains(path):
            self.refresh_custom_nodes()
            return
        if self.custom_library.contains(path):
            self.refresh_custom_nodes()
            keys = {
                key
                for key, entry in self.custom_library.entries.items()
                if entry["path"] == Path(path).resolve()
            }
            iterator = W.QTreeWidgetItemIterator(self.palette)
            while iterator.value():
                item = iterator.value()
                if item.data(0, C.Qt.ItemDataRole.UserRole) in keys:
                    self.palette.scrollToItem(item)
                    break
                iterator += 1
            return
        if "material" in self.graph:
            self.reload_library()
        elif Path(self.graph.get("source_path", "")).resolve() == Path(path).resolve():
            if not self.undo.isClean():
                self.problem(
                    "USL saved. Reopen it to rebuild the graph after saving pending graph edits."
                )
                return
            before = self.snapshot()
            try:
                self.graph = D.parse_usl(
                    Path(path).read_text(encoding="utf-8-sig"), path, use_metadata=False
                )
                self.commit("Rebuild source graph", before)
            except ValueError as error:
                self.problem(str(error))

    def open_code_path(self, path, line=0):
        self.workspaces.setCurrentWidget(self.code_workspace)
        self.code_workspace.open_file(path, line)

    def open_code(self):
        path, _ = W.QFileDialog.getOpenFileName(
            self, "Edit USL source", str(ROOT / "res/usl"), "USL source (*.usl)"
        )
        if path:
            self.open_code_path(path)

    def new_code(self):
        self.workspaces.setCurrentWidget(self.code_workspace)
        self.code_workspace.new_file().setFocus()

    def use_code_library(self, path):
        if "material" not in self.graph:
            self.problem("Open a material before importing node libraries.")
            return
        before = self.snapshot()
        try:
            M.add_library(self.graph, path)
            self.commit("Use USL node library", before)
        except (ValueError, OSError) as error:
            self.problem(str(error))

    def live_changed(self, enabled):
        if enabled:
            self.schedule()
        else:
            self.preview_timer.stop()

    def preview_changed(self, *_):
        if not hasattr(self, "preview_timer") or self.loading:
            return
        self.schedule()
        self.preview_timer.start(16)

    def camera_changed(self, *_):
        # The native viewport keeps drawing. Camera input does not enter the compiler queue.
        self.generation += 1

    def viewport_stats(self, stats):
        self.preview_state.setText(
            f"{stats['cpu_ms']:.2f} ms CPU / {stats['gpu_ms']:.2f} ms GPU"
        )

    def animate_preview(self):
        if self.closed:
            return
        if self.animate.isChecked():
            self.preview_seconds = time.monotonic() - self.time_started
        self.picture.seconds = self.preview_seconds
        if self.animate.isChecked():
            self.node_previews.animate()

    def preview_mode_changed(self, index):
        if not hasattr(self, "code_workspace"):
            return
        self.post_controls.setVisible(index in (1, 2))
        if index:
            self.workspaces.setCurrentWidget(self.code_workspace)
            if self.code_workspace.editor() is None:
                name = (
                    "forward.usl"
                    if index == 3
                    else "textured.usl" if index == 4 else "post.usl"
                )
                self.code_workspace.open_file(ROOT / "res/shaders" / name)
        else:
            self.workspaces.setCurrentWidget(self.view)
        self.schedule()
        self.render()

    def preview_current(self, *_):
        if (
            self.workspaces.currentWidget() is self.code_workspace
            and self.preview_mode.currentIndex() == 0
        ):
            self.preview_code()
        else:
            self.render()

    def preview_code(self):
        code = self.code_workspace.editor()
        if code is None:
            return
        if self.preview_mode.currentIndex() == 0:
            source = code.toPlainText()
            self.preview_mode.setCurrentIndex(
                4
                if "uniform Draw(" in source
                else 3 if "uniform Scene(" in source else 1
            )
        else:
            self.schedule()
            self.render()

    def code_preview_changed(self):
        if hasattr(self, "preview_mode") and self.preview_mode.currentIndex():
            self.schedule()

    def compile_module(self):
        if self.workspaces.currentWidget() is self.code_workspace:
            self.code_workspace.check()
        else:
            self.render(compile_only=True)

    def render(self, compile_only=False):
        if self.closed:
            return
        self.preview_timer.stop()
        if self.busy:
            self.pending = True
            self.pending_compile = self.pending_compile or compile_only
            return
        mode_index = self.preview_mode.currentIndex()
        code = self.code_workspace.editor() if mode_index else None
        if mode_index and code is None:
            self.problem(
                "Open a USL shader in the code workspace before previewing it."
            )
            return
        self.busy = True
        self.update_compile_indicator()
        self.pending = False
        self.revision += 1
        revision = self.generation
        self.request_shaders[revision] = self.shader_revision
        backend = self.backend.currentText()
        directory = preview_directory(self.args.build_dir) / f"{id(self):x}"
        directory.mkdir(parents=True, exist_ok=True)
        self.compile_button.setEnabled(False)
        self.preview_state.setText("Preparing shader")
        self.diagnostics.clear()
        graph = self.snapshot() if not mode_index else None
        text = code.toPlainText() if code is not None else None
        origin = code.identity() if code is not None else None
        mesh, lit = self.mesh.currentText(), self.preview_lit.isChecked()
        destination = directory / "compiled.usl"
        build = Path(self.args.build_dir).resolve()

        def work():
            try:
                if compile_only:
                    path = directory / "check.usl"
                    path.write_text(D.emit(graph)[0], encoding="utf-8")
                    subprocess.run(
                        [
                            str(compiler_executable(build)),
                            str(path),
                            "--check",
                        ],
                        capture_output=True,
                        text=True,
                        check=True,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                    )
                    result = (
                        None,
                        "Module compiled successfully",
                        revision,
                        True,
                        backend,
                    )
                else:
                    from shader_graph import prepare_preview, prepare_source

                    if graph is not None:
                        if "material" in graph:
                            M.validate(graph, files=True)
                        recipe = prepare_preview(
                            graph,
                            build,
                            backend,
                            destination,
                            mesh if "material" in graph else "Quad",
                            lit,
                            directory / "compiled-cache",
                        )
                    else:
                        recipe = prepare_source(
                            text,
                            build,
                            backend,
                            destination,
                            directory / "compiled-cache",
                            origin,
                            mesh,
                            [0, 1, 2, 3, 0][mode_index],
                        )
                    recipe["graph"] = graph
                    result = (
                        recipe,
                        "Core viewport / " + backend,
                        revision,
                        True,
                        backend,
                    )
                self.jobs.put(result)
            except subprocess.CalledProcessError as error:
                self.jobs.put(
                    (
                        None,
                        (error.stderr or "") + "\n" + (error.stdout or ""),
                        revision,
                        False,
                        backend,
                    )
                )
            except Exception as error:
                self.jobs.put((None, str(error), revision, False, backend))

        threading.Thread(target=work, daemon=True).start()

    def update_compile_indicator(self):
        manager = getattr(self, "node_previews", None)
        active = self.busy or self.picture.configuring or bool(manager and (manager.busy or manager.reading))
        self.compile_spinner.set_busy(active)

    def viewport_configured(self, recipe, error):
        if self.closed:
            return
        if error:
            self.problem(str(error))
        else:
            self.preview_graph = recipe.get("graph")
            self.preview_recipe = recipe
            self.preview_state.setText("Core / " + recipe["backend"])
        self.update_compile_indicator()

    def problem(self, message):
        self.diagnostics_dock.show()
        self.diagnostics_dock.raise_()
        self.preview_state.setText("Needs attention")
        self.status.setText(
            message.splitlines()[-1] if message.strip() else "Compilation failed"
        )
        item = W.QTreeWidgetItem(self.diagnostics, ["Error", message.strip()])
        match = re.search(r":(\d+):\d+:", message)
        if match:
            location = self.line_nodes.get(int(match[1]))
            if location:
                item.setText(0, location[0])
                item.setData(0, C.Qt.ItemDataRole.UserRole, location)
        self.diagnostics.resizeColumnToContents(1)

    def focus_diagnostic(self, item, _):
        location = item.data(0, C.Qt.ItemDataRole.UserRole)
        if location:
            self.switch_function(location[0])
            node = self.items.get(location[1])
            self.view.scene().clearSelection()
            if node:
                node.setSelected(True)
                self.frame()

    def poll(self):
        try:
            path, message, revision, success, backend = self.jobs.get_nowait()
            self.busy = False
            self.update_compile_indicator()
            self.compile_button.setEnabled(True)
            shader_matches = (
                self.request_shaders.pop(revision, None) == self.shader_revision
            )
            if revision != self.generation and not shader_matches:
                if self.pending or self.live.isChecked():
                    self.pending = False
                    self.render()
                return
            if success:
                if path:
                    try:
                        candidate_graph = path.get("graph")
                        provider = (
                            (
                                lambda g=candidate_graph: M.input_bytes(
                                    g, self.preview_seconds
                                )
                            )
                            if candidate_graph is not None
                            and "material" in candidate_graph
                            else None
                        )
                        self.preview_state.setText("Preparing GPU material")
                        self.picture.configure(path, provider)
                    except Exception as error:
                        self.problem(str(error))
                        if self.pending:
                            self.pending = False
                            compile_only, self.pending_compile = (
                                self.pending_compile,
                                False,
                            )
                            self.render(compile_only=compile_only)
                        return
                else:
                    self.preview_state.setText("Compiled")
                self.status.setText(message.replace("\n", " · "))
                W.QTreeWidgetItem(self.diagnostics, ["Success", message])
            else:
                self.problem(message)
            if self.pending:
                self.pending = False
                compile_only, self.pending_compile = self.pending_compile, False
                self.render(compile_only=compile_only)
        except queue.Empty:
            pass

    def closeEvent(self, e):
        if not self.code_workspace.confirm_close():
            e.ignore()
            return
        if not self.safe_to_replace():
            e.ignore()
            return
        self.closed = True
        self.node_previews.shutdown()
        self.custom_timer.stop()
        self.picture.shutdown()
        self.animation_timer.stop()
        self.bounds_timer.stop()
        self.settings.setValue("previewMesh", self.mesh.currentText())
        self.settings.setValue("geometry", self.saveGeometry())
        self.settings.setValue("state", self.saveState())
        self.timer.stop()
        self.preview_timer.stop()
        e.accept()

    def help(self):
        W.QMessageBox.information(
            self,
            "USL Studio controls",
            "Drag output → input to connect.\nDrag a connected input into empty space to disconnect.\nAlt-click a socket or wire to break it. Escape cancels.\nDouble-click a wire to insert a reroute.\nMiddle mouse pans; wheel zooms around the cursor.\nF frames selected nodes; Home frames the function.\nTab or right-click opens the node search.\nCtrl+D duplicates; Ctrl+Z / Ctrl+Y undo and redo.\nDouble-click a custom call to inspect its USL source.\nUse Graph > Create custom node for the visual node editor. Edit node interface configures ports, metadata and internal custom-node calls. Custom nodes persist in the custom folder.\nMaterials save the graph and relative image / USL references.\nSelect a dependency to relink it or set image color space.\nUSL exports carry layout metadata; external edits reconstruct the tree.\nMaterials can save incomplete drafts.",
        )


def run(args):
    app = W.QApplication.instance() or W.QApplication(sys.argv[:1])
    app.setApplicationName("Ignis Material Studio")
    app.setOrganizationName("Ignis")
    if sys.platform == "win32":
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
            "Ignis.USL.MaterialStudio"
        )
    app.setWindowIcon(G.QIcon(str(ROOT / "icon.png")))
    editor = Editor(args)
    editor.show()
    return app.exec()
