"""Qt presentation and camera controls for an isolated Core GPU renderer."""

from concurrent.futures import Future
from PySide6 import QtCore as C, QtGui as G, QtWidgets as W
from render_worker import RenderWorker


class PreviewViewport(W.QWidget):
    cameraChanged = C.Signal(float, float, float)
    failed = C.Signal(str)
    frameRendered = C.Signal(object)
    configured = C.Signal(object, object)
    configuringChanged = C.Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(256, 256)
        self.setObjectName("preview")
        self.yaw, self.pitch, self.distance = 25.0, 18.0, 3.6
        self.drag = None
        self.native = None
        self.container = None
        self.image = G.QImage()
        self.recipe = None
        self.input_provider = lambda: b""
        self.seconds = 0.0
        self.configuration_id = 0
        self.configuring = False
        self.suspended = False
        self.exposure, self.vignette = 1.0, 0.15
        self.layout = W.QVBoxLayout(self)
        self.layout.setContentsMargins(0, 0, 0, 0)
        self.placeholder = W.QLabel("Preview a shader with Core")
        self.placeholder.setAlignment(C.Qt.AlignmentFlag.AlignCenter)
        self.layout.addWidget(self.placeholder)
        self.timer = C.QTimer(self)
        self.timer.setTimerType(C.Qt.TimerType.PreciseTimer)
        self.timer.setInterval(33)
        self.timer.timeout.connect(self.draw_frame)
        self.setToolTip("Drag to orbit / Wheel to zoom / Double-click to reset")
        self.setCursor(C.Qt.CursorShape.OpenHandCursor)

    def configure(self, recipe, input_provider=None):
        if (self.native is not None and self.recipe is not None and not self.configuring
                and self.native.device is not None and not self.native.device.broken and self.native.device.process.is_alive()
                and recipe.get("key") is not None and recipe["key"] == self.recipe.get("key")):
            # Camera/uniform edits and repeated Preview actions reuse the current
            # pipelines. Refresh the input provider even when source is identical.
            self.recipe = recipe
            self.input_provider = input_provider or (lambda: b"")
            future = Future()
            future.set_result(recipe)
            self.configured.emit(recipe, None)
            return future
        if self.native is None:
            self.native = RenderWorker(self)
            self.container = self
            self.placeholder.hide()
        self.configuration_id += 1
        request = self.configuration_id
        self.configuring = True
        self.configuringChanged.emit()

        def finished(value, error):
            if request != self.configuration_id:
                return
            self.configuring = False
            self.configuringChanged.emit()
            if error is None:
                self.recipe = recipe
                self.input_provider = input_provider or (lambda: b"")
                self.timer.start()
                self.draw_frame()
            self.configured.emit(recipe, error)

        return self.native.configure(recipe, 0, (self.width(), self.height()), finished)

    def draw_frame(self):
        if self.native is None or self.recipe is None or self.configuring or self.suspended or not self.isVisible():
            return
        size = self.container.size()
        ratio = self.container.devicePixelRatioF()
        extent = (round(size.width() * ratio), round(size.height() * ratio))
        if max(extent) > 2048:
            scale = 2048 / max(extent)
            extent = tuple(max(1, round(value * scale)) for value in extent)
        if min(extent) <= 0:
            return
        try:
            state = ((size.width(), size.height()), extent, (self.yaw, self.pitch, self.distance), self.input_provider(), self.exposure, self.vignette, self.seconds)
            self.native.frame(state, self.frame_finished)
        except Exception as error:
            self.timer.stop()
            self.failed.emit(str(error))

    def frame_finished(self, result, error):
        if error:
            self.timer.stop()
            self.failed.emit(str(error))
            return
        # Camera input belongs to Qt. An older in-flight frame must not roll
        # back a more recent drag or wheel event when its pixels arrive.
        width, height = result[2]
        self.image = G.QImage(result[3], width, height, width * 4, G.QImage.Format.Format_RGBA8888).copy()
        self.update()
        if self.native and self.native.frames % 30 == 0:
            self.frameRendered.emit(result[1])

    def hideEvent(self, event):
        self.pause_native()
        super().hideEvent(event)

    def pause_native(self):
        self.timer.stop()

    def showEvent(self, event):
        super().showEvent(event)
        if self.recipe is not None and not self.configuring and not self.suspended:
            self.timer.start()

    def shutdown(self):
        self.timer.stop()
        self.configuration_id += 1
        self.configuring = False
        if self.native is not None:
            self.native.close()
            self.native = None
        self.container = None
        self.image = G.QImage()
        self.recipe = None
        self.placeholder.show()
        self.update()

    def paintEvent(self, event):
        painter = G.QPainter(self)
        painter.fillRect(self.rect(), G.QColor("#161d27"))
        if not self.image.isNull():
            painter.drawImage(self.rect(), self.image)

    def capture(self, path):
        if self.native is None:
            raise RuntimeError("No active Core viewport")
        self.native.capture(path)

    def reset(self):
        self.yaw = 25.0
        self.pitch = 18.0
        self.distance = 3.6
        self.cameraChanged.emit(self.yaw, self.pitch, self.distance)

    def mousePressEvent(self, event):
        if event.button() == C.Qt.MouseButton.LeftButton:
            self.drag = event.position()
            self.setCursor(C.Qt.CursorShape.ClosedHandCursor)
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self.drag is not None:
            delta = event.position() - self.drag
            self.drag = event.position()
            self.yaw = (self.yaw - delta.x() * 0.65) % 360
            self.pitch = max(-85, min(85, self.pitch + delta.y() * 0.55))
            self.cameraChanged.emit(self.yaw, self.pitch, self.distance)
            event.accept()
        else:
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        self.drag = None
        self.setCursor(C.Qt.CursorShape.OpenHandCursor)
        event.accept()

    def wheelEvent(self, event):
        self.distance = max(
            1.8,
            min(12, self.distance * (0.88 if event.angleDelta().y() > 0 else 1 / 0.88)),
        )
        self.cameraChanged.emit(self.yaw, self.pitch, self.distance)
        event.accept()

    def mouseDoubleClickEvent(self, event):
        self.reset()
        event.accept()


class PreviewDock(W.QDockWidget):
    """Pause frame requests while Qt moves the preview between dock containers."""

    def __init__(self, title, parent, viewport):
        super().__init__(title, parent)
        self.viewport = viewport

    def setFloating(self, floating):
        was_suspended = self.viewport.suspended
        self.viewport.suspended = True
        try:
            self.viewport.pause_native()
            super().setFloating(floating)
        finally:
            self.viewport.suspended = was_suspended
            if self.viewport.isVisible() and self.viewport.recipe and not was_suspended:
                self.viewport.timer.start()
