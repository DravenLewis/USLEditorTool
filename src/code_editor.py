"""USL code editing with the VS Code extension's language intelligence."""

import json
import html
from pathlib import Path
import re
import sys
import subprocess
import threading
import time
import uuid
from graph_editor import C, G, W, ROOT, save_location
from app_paths import FROZEN, LANGUAGE_ROOT, preview_directory, compiler_executable
from language_service import LanguageService
from code_map import CodeMap


def replace_source_file(temporary, path):
    # A compiler or filesystem watcher can briefly hold a Windows read handle
    # without delete sharing. Keep atomic saves, allowing that reader to finish.
    delays = iter((0.01, 0.025, 0.05, 0.1, 0.2))
    while True:
        try:
            temporary.replace(path)
            return
        except PermissionError as error:
            delay = next(delays, None)
            if sys.platform != "win32" or error.winerror not in (5, 32, 33) or delay is None:
                raise
            time.sleep(delay)


class USLHighlight(G.QSyntaxHighlighter):
    def __init__(self, document, service):
        super().__init__(document)
        self.words = service.evaluate(
            "({keywords:catalog.keywords,types:catalog.types,builtins:[...catalog.builtins.keys()]})"
        )

    def highlightBlock(self, text):
        rules = [
            (r"\b(?:" + "|".join(self.words["keywords"]) + r")\b", "#bd9ee5"),
            (r"\b(?:" + "|".join(self.words["types"]) + r")\b", "#75c9be"),
            (r"\b(?:" + "|".join(self.words["builtins"]) + r")\b", "#e1bf83"),
            (r"\b\d+(?:\.\d+)?\b", "#dba779"),
            (r'"[^"\n]*"', "#b6cc92"),
            (r"#.*$", "#70859b"),
        ]
        # Stage entry points have their own emphasis, including the capitalized
        # spelling while authoring (the compiler uses lowercase stage names).
        rules.insert(3, (r"\b(?:frag|vert|compute)\b(?=\s*\()", "#f28db7"))
        for pattern, tint in rules:
            fmt = G.QTextCharFormat()
            fmt.setForeground(G.QColor(tint))
            if tint == "#f28db7":
                fmt.setFontWeight(G.QFont.Weight.Bold)
            for m in re.finditer(pattern, text, re.I if tint == "#f28db7" else 0):
                self.setFormat(m.start(), len(m[0]), fmt)


class Gutter(W.QWidget):
    def __init__(self, editor):
        super().__init__(editor)
        self.editor = editor

    def sizeHint(self):
        return C.QSize(self.editor.gutter_width(), 0)

    def paintEvent(self, event):
        self.editor.paint_gutter(event)


class CodeEditor(W.QPlainTextEdit):
    saveRequested = C.Signal()
    checkRequested = C.Signal()
    definitionRequested = C.Signal(object)

    def __init__(self, text="", path=None, service=None, parent=None):
        super().__init__(parent)
        self.path = Path(path).resolve() if path else None
        self.service = service or LanguageService()
        self.setPlainText(text)
        self.document().setModified(False)
        self.setFont(G.QFont("Cascadia Code", 13))
        self.setStyleSheet('QPlainTextEdit { font-family: "Cascadia Code"; font-size: 13pt; }')
        self.setTabStopDistance(self.fontMetrics().horizontalAdvance(" ") * 4)
        self.setLineWrapMode(W.QPlainTextEdit.LineWrapMode.NoWrap)
        self.gutter = Gutter(self)
        self.code_map = CodeMap(self)
        self.blockCountChanged.connect(self.update_gutter_width)
        self.updateRequest.connect(self.update_gutter)
        self.cursorPositionChanged.connect(self.current_line)
        self.update_gutter_width()
        self.highlighter = USLHighlight(self.document(), self.service)
        self.errors = []
        self.completion_items = []
        self.popup = W.QCompleter(self)
        self.popup.setWidget(self)
        self.popup.setCompletionMode(
            W.QCompleter.CompletionMode.UnfilteredPopupCompletion
        )
        self.popup.setModel(C.QStringListModel(self))
        self.popup.activated[str].connect(self.insert_completion)
        self.suggest_timer = C.QTimer(self)
        self.suggest_timer.setSingleShot(True)
        self.suggest_timer.timeout.connect(self.suggest)
        self.current_line()

    def identity(self):
        return self.path or ROOT / "res/materials/Untitled.usl"

    def gutter_width(self):
        return 18 + self.fontMetrics().horizontalAdvance("9") * max(
            2, len(str(self.blockCount()))
        )

    def update_gutter_width(self, *_):
        self.setViewportMargins(self.gutter_width(), 0, self.code_map.width_hint, 0)
        self.layout_helpers()

    def update_gutter(self, rect, dy):
        self.code_map.update()
        if dy:
            self.gutter.scroll(0, dy)
        else:
            self.gutter.update(0, rect.y(), self.gutter.width(), rect.height())
        if rect.contains(self.viewport().rect()):
            self.update_gutter_width()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.layout_helpers()

    def layout_helpers(self):
        r = self.contentsRect()
        self.gutter.setGeometry(
            C.QRect(r.left(), r.top(), self.gutter_width(), r.height())
        )
        self.code_map.setGeometry(C.QRect(self.viewport().geometry().right() + 1, r.top(), self.code_map.width_hint, self.viewport().height()))
        self.code_map.update()

    def change_zoom(self, delta=0, reset=False):
        font = self.font()
        font.setPointSizeF(13 if reset else max(8, min(32, font.pointSizeF() + delta)))
        self.setFont(font)
        self.setStyleSheet(f'QPlainTextEdit {{ font-family: "Cascadia Code"; font-size: {font.pointSizeF()}pt; }}')
        self.setTabStopDistance(self.fontMetrics().horizontalAdvance(" ") * 4)
        self.update_gutter_width()
        r = self.contentsRect()
        self.gutter.setGeometry(r.left(), r.top(), self.gutter_width(), r.height())
        self.code_map.update()

    def wheelEvent(self, event):
        if event.modifiers() & C.Qt.KeyboardModifier.ControlModifier:
            if event.angleDelta().y():
                self.change_zoom(1 if event.angleDelta().y() > 0 else -1)
            event.accept()
        else:
            super().wheelEvent(event)

    def hover_info(self, point):
        cursor = self.cursorForPosition(point)
        return self.service.request("hover", self.toPlainText(), self.identity(), cursor.blockNumber(), cursor.positionInBlock())

    def viewportEvent(self, event):
        if event.type() == C.QEvent.Type.ToolTip:
            try:
                info = self.hover_info(event.pos())
            except (ValueError, OSError):
                info = None
            if info:
                detail = html.escape(info.get("detail") or info.get("name", ""))
                doc = html.escape(info.get("documentation", "")).replace("\n", "<br>")
                W.QToolTip.showText(event.globalPos(), f"<b>{detail}</b><br>{doc}", self)
            else:
                W.QToolTip.hideText()
            event.accept()
            return True
        return super().viewportEvent(event)

    def paint_gutter(self, event):
        painter = G.QPainter(self.gutter)
        painter.fillRect(event.rect(), G.QColor("#171e28"))
        block = self.firstVisibleBlock()
        number = block.blockNumber()
        top = int(
            self.blockBoundingGeometry(block).translated(self.contentOffset()).top()
        )
        while block.isValid() and top <= event.rect().bottom():
            height = int(self.blockBoundingRect(block).height())
            if block.isVisible() and top + height >= event.rect().top():
                painter.setPen(
                    G.QColor("#de8290" if number in self.errors else "#6f8197")
                )
                painter.drawText(
                    0,
                    top,
                    self.gutter.width() - 9,
                    height,
                    C.Qt.AlignmentFlag.AlignRight,
                    str(number + 1),
                )
            top += height
            block = block.next()
            number += 1

    def current_line(self):
        selection = W.QTextEdit.ExtraSelection()
        selection.format.setBackground(G.QColor("#263344"))
        selection.format.setProperty(G.QTextFormat.Property.FullWidthSelection, True)
        selection.cursor = self.textCursor()
        selection.cursor.clearSelection()
        selections = [selection]
        for row in self.errors:
            block = self.document().findBlockByNumber(row)
            if not block.isValid():
                continue
            item = W.QTextEdit.ExtraSelection()
            item.cursor = G.QTextCursor(block)
            item.cursor.select(G.QTextCursor.SelectionType.LineUnderCursor)
            item.format.setUnderlineColor(G.QColor("#ed8796"))
            item.format.setUnderlineStyle(
                G.QTextCharFormat.UnderlineStyle.WaveUnderline
            )
            selections.append(item)
        self.setExtraSelections(selections)
        self.gutter.update()

    def event(self, event):
        if event.type() == C.QEvent.Type.ShortcutOverride:
            control = bool(event.modifiers() & C.Qt.KeyboardModifier.ControlModifier)
            if (
                control
                and event.key()
                in (
                    C.Qt.Key.Key_S,
                    C.Qt.Key.Key_Space,
                    C.Qt.Key.Key_Slash,
                    C.Qt.Key.Key_C,
                    C.Qt.Key.Key_X,
                    C.Qt.Key.Key_V,
                    C.Qt.Key.Key_A,
                    C.Qt.Key.Key_Z,
                    C.Qt.Key.Key_Y,
                    C.Qt.Key.Key_F,
                    C.Qt.Key.Key_D,
                    C.Qt.Key.Key_Plus, C.Qt.Key.Key_Equal,
                    C.Qt.Key.Key_Minus, C.Qt.Key.Key_0,
                )
            ) or event.key() in (
                C.Qt.Key.Key_F7,
                C.Qt.Key.Key_F12,
                C.Qt.Key.Key_Delete,
            ):
                event.accept()
                return True
        return super().event(event)

    def suggest(self, explicit=False):
        if self.isReadOnly():
            return
        cursor = self.textCursor()
        self.service.buffers[str(self.identity())] = self.toPlainText()
        try:
            self.completion_items = self.service.complete(
                self.toPlainText(),
                self.identity(),
                cursor.blockNumber(),
                cursor.positionInBlock(),
            )
        except (ValueError, OSError):
            self.completion_items = []
        prefix = cursor.block().text()[: cursor.positionInBlock()]
        partial = (re.search(r"[\w-]*$", prefix) or [""])[0]
        snippets = json.loads(
            (LANGUAGE_ROOT / "usl.json").read_text(
                encoding="utf-8"
            )
        )
        if explicit or partial.startswith("usl-"):
            for title, item in snippets.items():
                if item["prefix"].startswith(partial):
                    body = "\n".join(item["body"])
                    defaults = {}
                    body = re.sub(
                        r"\$\{(\d+):([^}]+)\}",
                        lambda m: defaults.setdefault(m[1], m[2]),
                        body,
                    )
                    body = re.sub(
                        r"\$\{(\d+)\}", lambda m: defaults.get(m[1], ""), body
                    )
                    body = re.sub(r"\$\d+", "", body)
                    self.completion_items.append(
                        {
                            "name": item["prefix"],
                            "kind": "snippet",
                            "insert": body,
                            "detail": item.get("description", title),
                            "replace_length": len(partial),
                        }
                    )
        if not self.completion_items:
            self.popup.popup().hide()
            return
        labels = [
            i["name"] + "   " + i.get("detail", i.get("kind", ""))
            for i in self.completion_items
        ]
        self.popup.model().setStringList(labels)
        self.popup.popup().setCurrentIndex(self.popup.model().index(0, 0))
        r = self.cursorRect()
        r.setWidth(min(700, max(340, self.popup.popup().sizeHintForColumn(0) + 30)))
        self.popup.complete(r)

    def insert_completion(self, label):
        index = next(
            (
                i
                for i in range(len(self.completion_items))
                if label == self.popup.model().stringList()[i]
            ),
            None,
        )
        if index is None:
            return
        item = self.completion_items[index]
        cursor = self.textCursor()
        prefix = cursor.block().text()[: cursor.positionInBlock()]
        length = item.get(
            "replace_length", len((re.search(r"\w*$", prefix) or [""])[0])
        )
        cursor.movePosition(
            G.QTextCursor.MoveOperation.Left, G.QTextCursor.MoveMode.KeepAnchor, length
        )
        start = cursor.selectionStart()
        text = item.get("insert", item["name"])
        cursor.insertText(text)
        if item.get("params"):
            first = text.find("(") + 1
            cursor.setPosition(start + first)
            cursor.movePosition(
                G.QTextCursor.MoveOperation.Right,
                G.QTextCursor.MoveMode.KeepAnchor,
                len(item["params"][0]["name"]),
            )
        self.setTextCursor(cursor)
        self.popup.popup().hide()

    def indent_selection(self, unindent=False):
        cursor = self.textCursor()
        if not cursor.hasSelection() and not unindent:
            self.insertPlainText(" " * (4 - cursor.positionInBlock() % 4))
            return
        start = self.document().findBlock(cursor.selectionStart())
        end = self.document().findBlock(
            max(cursor.selectionStart(), cursor.selectionEnd() - 1)
        )
        edit = G.QTextCursor(self.document())
        edit.beginEditBlock()
        block = start
        while block.isValid():
            edit.setPosition(block.position())
            if unindent:
                count = min(4, len(block.text()) - len(block.text().lstrip(" ")))
                edit.movePosition(
                    G.QTextCursor.MoveOperation.Right,
                    G.QTextCursor.MoveMode.KeepAnchor,
                    count,
                )
                edit.removeSelectedText()
            else:
                edit.insertText("    ")
            if block == end:
                break
            block = block.next()
        edit.endEditBlock()

    def keyPressEvent(self, event):
        key = event.key()
        control = bool(event.modifiers() & C.Qt.KeyboardModifier.ControlModifier)
        if control and key in (C.Qt.Key.Key_Plus, C.Qt.Key.Key_Equal, C.Qt.Key.Key_Minus, C.Qt.Key.Key_0):
            self.change_zoom(-1 if key == C.Qt.Key.Key_Minus else 1, reset=key == C.Qt.Key.Key_0)
            event.accept()
            return
        if self.popup.popup().isVisible() and key in (
            C.Qt.Key.Key_Enter,
            C.Qt.Key.Key_Return,
            C.Qt.Key.Key_Tab,
            C.Qt.Key.Key_Backtab,
            C.Qt.Key.Key_Escape,
        ):
            event.ignore()
            return
        if control and key == C.Qt.Key.Key_Space:
            self.suggest(True)
            return
        if control and key == C.Qt.Key.Key_S:
            self.saveRequested.emit()
            return
        if control and key == C.Qt.Key.Key_F:
            query, ok = W.QInputDialog.getText(self, "Find in USL", "Text:")
            if ok and query and not self.find(query):
                c = self.textCursor()
                c.movePosition(G.QTextCursor.MoveOperation.Start)
                self.setTextCursor(c)
                self.find(query)
            return
        if control and key == C.Qt.Key.Key_D:
            c = self.textCursor()
            text = c.block().text()
            c.movePosition(G.QTextCursor.MoveOperation.EndOfBlock)
            c.insertText("\n" + text)
            self.setTextCursor(c)
            return
        if key == C.Qt.Key.Key_F7:
            self.checkRequested.emit()
            return
        if key == C.Qt.Key.Key_F12:
            c = self.textCursor()
            s = self.service.request(
                "definition",
                self.toPlainText(),
                self.identity(),
                c.blockNumber(),
                c.positionInBlock(),
            )
            if s:
                self.definitionRequested.emit(s)
            return
        if control and key == C.Qt.Key.Key_Slash:
            c = self.textCursor()
            c.movePosition(G.QTextCursor.MoveOperation.StartOfBlock)
            line = c.block().text()
            indent = len(line) - len(line.lstrip())
            c.movePosition(
                G.QTextCursor.MoveOperation.Right,
                G.QTextCursor.MoveMode.MoveAnchor,
                indent,
            )
            if line.lstrip().startswith("#"):
                c.movePosition(
                    G.QTextCursor.MoveOperation.Right,
                    G.QTextCursor.MoveMode.KeepAnchor,
                    2 if line.lstrip().startswith("# ") else 1,
                )
                c.removeSelectedText()
            else:
                c.insertText("# ")
            return
        if key in (C.Qt.Key.Key_Tab, C.Qt.Key.Key_Backtab):
            self.indent_selection(
                key == C.Qt.Key.Key_Backtab
                or bool(event.modifiers() & C.Qt.KeyboardModifier.ShiftModifier)
            )
            return
        if key in (C.Qt.Key.Key_Return, C.Qt.Key.Key_Enter):
            c = self.textCursor()
            prefix = c.block().text()[: c.positionInBlock()]
            indent = re.match(r"\s*", prefix)[0]
            self.insertPlainText(
                "\n" + indent + ("    " if prefix.rstrip().endswith(":") else "")
            )
            return
        char = event.text()
        pairs = {"(": ")", "[": "]", '"': '"'}
        c = self.textCursor()
        if (
            char
            and char in (")", "]", '"')
            and not c.hasSelection()
            and self.toPlainText()[c.position() : c.position() + 1] == char
        ):
            c.movePosition(G.QTextCursor.MoveOperation.Right)
            self.setTextCursor(c)
        elif not control and char in pairs:
            selected = c.selectedText()
            c.insertText(char + selected + pairs[char])
            c.movePosition(G.QTextCursor.MoveOperation.Left)
            self.setTextCursor(c)
        elif (
            char
            and char in (")", "]", '"')
            and not c.hasSelection()
            and self.toPlainText()[c.position() : c.position() + 1] == char
        ):
            c.movePosition(G.QTextCursor.MoveOperation.Right)
            self.setTextCursor(c)
        else:
            super().keyPressEvent(event)
        if char == "(":
            c = self.textCursor()
            hint = self.service.request(
                "signature",
                self.toPlainText(),
                self.identity(),
                c.blockNumber(),
                c.positionInBlock(),
            )
            if hint:
                W.QToolTip.showText(
                    self.mapToGlobal(self.cursorRect().bottomRight()),
                    hint.get("detail", ""),
                    self,
                )
        if char and (char.isalnum() or char in "._@-") and not control:
            self.suggest_timer.start(120)
        elif char:
            self.popup.popup().hide()


class CodeWorkspace(W.QWidget):
    saved = C.Signal(str)
    useLibrary = C.Signal(str)
    checked = C.Signal(object)
    previewRequested = C.Signal()
    buffersChanged = C.Signal()
    customNodeRequested = C.Signal()
    nodeInterfaceRequested = C.Signal()

    def __init__(self, build_dir, parent=None):
        super().__init__(parent)
        self.build_dir = Path(build_dir).resolve()
        self.service = LanguageService()
        self.checking = False
        layout = W.QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        bar = W.QHBoxLayout()
        layout.addLayout(bar)
        new = W.QToolButton()
        new.setText("New")
        new.setPopupMode(W.QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = W.QMenu(new)
        menu.addAction("Custom node…", self.customNodeRequested.emit)
        menu.addAction("USL module", self.new_file)
        new.setMenu(menu)
        bar.addWidget(new)
        for label, callback in [
            ("Open USL", self.open_dialog),
            ("Save", self.save_file),
            ("Check / F7", self.check),
            ("Preview", self.previewRequested.emit),
            ("Use in material", self.use_in_material),
            ("Edit node interface", self.nodeInterfaceRequested.emit),
        ]:
            button = W.QPushButton(label)
            button.clicked.connect(callback)
            bar.addWidget(button)
        bar.addStretch()
        self.status = W.QLabel("Ctrl+Space suggestions / F12 definition / Ctrl+S save")
        bar.addWidget(self.status)
        self.tabs = W.QTabWidget()
        self.tabs.setTabsClosable(True)
        self.tabs.tabCloseRequested.connect(self.close_tab)
        layout.addWidget(self.tabs, 1)
        self.diagnostics = W.QTreeWidget()
        self.diagnostics.setHeaderLabels(["Location", "USL diagnostic"])
        self.diagnostics.setMaximumHeight(110)
        self.diagnostics.itemDoubleClicked.connect(self.focus_error)
        layout.addWidget(self.diagnostics)
        self.checked.connect(self.check_finished)

    def editor(self):
        return self.tabs.currentWidget()

    def buffers_changed(self):
        buffers = {
            str(self.tabs.widget(i).identity()): self.tabs.widget(i).toPlainText()
            for i in range(self.tabs.count())
        }
        if buffers != self.service.buffers:
            self.service.buffers = buffers
            self.buffersChanged.emit()

    def add_editor(self, text, path=None):
        editor = CodeEditor(text, path, self.service)
        index = self.tabs.addTab(editor, Path(path).name if path else "Untitled.usl")
        self.tabs.setCurrentIndex(index)
        self.tabs.setTabToolTip(index, str(path) if path else "Unsaved USL module")
        editor.document().modificationChanged.connect(
            lambda _: self.update_title(editor)
        )
        editor.textChanged.connect(self.buffers_changed)
        editor.saveRequested.connect(self.save_file)
        editor.checkRequested.connect(self.check)
        editor.definitionRequested.connect(self.open_definition)
        self.buffers_changed()
        return editor

    def update_title(self, editor):
        index = self.tabs.indexOf(editor)
        if index >= 0:
            self.tabs.setTabText(
                index,
                ("* " if editor.document().isModified() else "")
                + (editor.path.name if editor.path else "Untitled.usl"),
            )

    def new_file(self):
        return self.add_editor(
            "module CustomNodes\n\ndef new_node(value: vec4) -> vec4:\n    return value\n"
        )

    def open_dialog(self):
        path, _ = W.QFileDialog.getOpenFileName(
            self, "Edit USL", str(ROOT / "res/usl"), "USL source (*.usl)"
        )
        if path:
            self.open_file(path)

    def open_file(self, path, line=0, column=0):
        path = Path(path).resolve()
        editor = next(
            (
                self.tabs.widget(i)
                for i in range(self.tabs.count())
                if self.tabs.widget(i).path == path
            ),
            None,
        )
        if editor is None:
            try:
                editor = self.add_editor(path.read_text(encoding="utf-8-sig"), path)
            except OSError as error:
                W.QMessageBox.warning(self, "Open source", str(error))
                return
        self.tabs.setCurrentWidget(editor)
        cursor = editor.textCursor()
        cursor.setPosition(
            editor.document()
            .findBlockByNumber(max(0, min(line, editor.blockCount() - 1)))
            .position()
        )
        cursor.movePosition(
            G.QTextCursor.MoveOperation.Right,
            G.QTextCursor.MoveMode.MoveAnchor,
            max(0, column),
        )
        editor.setTextCursor(cursor)
        editor.centerCursor()
        editor.setFocus()
        return editor

    def open_definition(self, symbol):
        if symbol.get("file"):
            self.open_file(
                symbol["file"], symbol.get("line", 0), symbol.get("column", 0)
            )

    def save_file(self):
        editor = self.editor()
        if editor is None:
            return False
        path = editor.path
        if path is None:
            name, _ = W.QFileDialog.getSaveFileName(
                self,
                "Save USL module",
                str(save_location("res/usl/custom_nodes.usl")),
                "USL source (*.usl)",
            )
            if not name:
                return False
            path = Path(name).resolve()
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            temp = path.with_name(path.name + ".tmp")
            temp.write_text(editor.toPlainText(), encoding="utf-8", newline="\n")
            replace_source_file(temp, path)
            editor.path = path
            editor.document().setModified(False)
            self.update_title(editor)
            self.buffers_changed()
            self.status.setText("Saved " + path.name)
            self.saved.emit(str(path))
            return True
        except OSError as error:
            W.QMessageBox.warning(self, "Save USL", str(error))
            return False

    def confirm_editor(self, editor):
        if not editor.document().isModified():
            return True
        result = W.QMessageBox.question(
            self,
            "Unsaved USL",
            f'Save changes to {editor.path.name if editor.path else "Untitled.usl"}?',
            W.QMessageBox.StandardButton.Save
            | W.QMessageBox.StandardButton.Discard
            | W.QMessageBox.StandardButton.Cancel,
        )
        if result == W.QMessageBox.StandardButton.Cancel:
            return False
        if result == W.QMessageBox.StandardButton.Save:
            self.tabs.setCurrentWidget(editor)
            return self.save_file()
        return True

    def close_tab(self, index):
        editor = self.tabs.widget(index)
        if self.confirm_editor(editor):
            self.tabs.removeTab(index)
            editor.deleteLater()
            self.buffers_changed()

    def confirm_close(self):
        return all(
            self.confirm_editor(self.tabs.widget(i)) for i in range(self.tabs.count())
        )

    def use_in_material(self):
        editor = self.editor()
        if editor is None:
            return
        if editor.path is None or editor.document().isModified():
            if not self.save_file():
                return
        self.useLibrary.emit(str(editor.path))

    def compiler(self):
        return compiler_executable(self.build_dir)

    def check(self):
        editor = self.editor()
        if editor is None or self.checking:
            return
        self.checking = True
        source = editor.toPlainText()
        identity = editor.identity()
        self.status.setText("Checking current buffer with uslc...")
        self.diagnostics.clear()

        def worker():
            temporary = identity.with_name(
                "." + identity.stem + ".ignis-check-" + uuid.uuid4().hex + ".usl"
            )
            if FROZEN:
                temporary = preview_directory(self.build_dir) / temporary.name
            try:
                temporary.parent.mkdir(parents=True, exist_ok=True)
                temporary.write_text(source, encoding="utf-8")
                result = subprocess.run(
                    [
                        str(self.compiler()),
                        str(temporary),
                        "--check",
                        "-I",
                        str(identity.parent),
                    ],
                    capture_output=True,
                    text=True,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                output = result.stderr + "\n" + result.stdout
                output = output.replace(str(temporary), str(identity)).replace(
                    temporary.as_posix(), identity.as_posix()
                )
                self.checked.emit((editor, source, result.returncode, output))
            except Exception as error:
                self.checked.emit((editor, source, 1, str(error)))
            finally:
                temporary.unlink(missing_ok=True)

        threading.Thread(target=worker, daemon=True).start()

    def check_finished(self, result):
        editor, source, code, output = result
        self.checking = False
        if self.tabs.indexOf(editor) < 0:
            return
        # Syntax highlighting can increment QTextDocument's revision without a
        # source edit. Only changed text invalidates the compiler result.
        if editor.toPlainText() != source:
            self.status.setText("Buffer changed during check. Press F7 again.")
            return
        diagnostics = (
            self.service.evaluate(
                "language.parseDiagnostic(" + json.dumps(output) + ")"
            )
            or []
        )
        editor.errors = []
        for diagnostic in diagnostics:
            item = W.QTreeWidgetItem(
                self.diagnostics,
                [
                    Path(diagnostic["file"]).name + ":" + str(diagnostic["line"] + 1),
                    diagnostic["message"],
                ],
            )
            item.setData(0, C.Qt.ItemDataRole.UserRole, diagnostic)
            if Path(diagnostic["file"]).resolve() == editor.identity():
                editor.errors.append(diagnostic["line"])
        editor.current_line()
        self.diagnostics.resizeColumnToContents(0)
        self.status.setText("USL check passed" if code == 0 else "USL check failed")
        if code and not diagnostics:
            W.QTreeWidgetItem(self.diagnostics, ["Compiler", output.strip()])

    def focus_error(self, item, _):
        d = item.data(0, C.Qt.ItemDataRole.UserRole)
        if d:
            self.open_file(d["file"], d["line"], d["column"])
