"""A broker thread queues work to an isolated Core renderer; Qt never waits on GPU work."""

from concurrent.futures import Future
import ctypes
import queue
import threading
import time

from PySide6 import QtCore as C
from renderer_process import RemoteViewport


class RenderWorker(C.QObject):
    completed = C.Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.backend = None
        self.handle = None
        self.window_id = ctypes.c_size_t()
        self.frames = self.configurations = 0
        self.owner = None
        self.last_stats = {}
        self.closed = False
        self.commands = queue.Queue()
        self.frame_lock = threading.Lock()
        self.latest_frame = None
        self.frame_queued = False
        self.device = None
        self.completed.connect(self.dispatch)
        self.thread = threading.Thread(target=self.run, name="Core viewport", daemon=True)
        self.thread.start()

    @C.Slot(object)
    def dispatch(self, result):
        callback, value, error = result
        if callback and not self.closed:
            callback(value, error)

    def submit(self, operation, callback=None):
        future = Future()
        if self.closed:
            future.set_exception(RuntimeError("The Core viewport is closed"))
        else:
            self.commands.put((operation, future, callback))
        return future

    def sync_state(self):
        native = self.device
        if native:
            self.handle, self.window_id = native.handle, native.window_id
            self.backend = native.backend
            self.frames, self.configurations = native.frames, native.configurations

    def run(self):
        self.owner = threading.get_ident()
        try:
            while True:
                command = self.commands.get()
                if command is None:
                    break
                operation, future, callback = command
                try:
                    value = operation(self.device)
                    self.sync_state()
                except Exception as error:
                    self.sync_state()
                    future.set_exception(error)
                    if not self.closed:
                        self.completed.emit((callback, None, error))
                else:
                    future.set_result(value)
                    if not self.closed:
                        self.completed.emit((callback, value, None))
        finally:
            if self.device:
                self.device.close()
            self.device = None
            self.handle = None

    def configure(self, recipe, host, logical_size, callback):
        def configure(_):
            if self.device is None or self.device.backend != recipe["backend"] or self.device.broken or not self.device.process.is_alive():
                if self.device:
                    self.device.close()
                self.device = None
                self.device = RemoteViewport(recipe["build"], recipe["backend"])
            self.device.configure(recipe)
            return recipe

        return self.submit(configure, callback)

    def frame(self, state, callback):
        # Keep one latest frame while a pipeline is loading, rather than building
        # an unbounded queue of old cameras and window sizes.
        with self.frame_lock:
            self.latest_frame = state
            if self.frame_queued or self.closed:
                return
            self.frame_queued = True

        def render(native):
            with self.frame_lock:
                values, self.latest_frame = self.latest_frame, None
            logical, extent, camera, inputs, exposure, vignette, seconds = values
            try:
                native.resize(*logical)
                camera = native.render(extent, camera, inputs, exposure, vignette, seconds)
                self.last_stats = native.stats()
                return camera, self.last_stats, native.extent, native.pixels
            finally:
                with self.frame_lock:
                    self.frame_queued = False

        self.submit(render, callback)

    def thumbnails_async(self, recipe, size, inputs, callback):
        return self.submit(lambda native: native.thumbnails(recipe, size, inputs), callback)

    def stats(self):
        return self.last_stats.copy()

    def call(self, operation):
        """Explicit capture/test operation; keep Qt events alive while waiting."""
        return self.wait(self.submit(operation))

    def wait(self, future, timeout=120):
        deadline = time.monotonic() + timeout
        loop = C.QEventLoop()
        timer = C.QTimer()
        timer.setInterval(10)

        def poll():
            if future.done() or time.monotonic() >= deadline:
                loop.quit()

        timer.timeout.connect(poll)
        timer.start()
        if not future.done():
            loop.exec()
        timer.stop()
        return future.result(timeout=0)

    def thumbnails(self, recipe, size, inputs=b""):
        return self.call(lambda native: native.thumbnails(recipe, size, inputs))

    def quiesce(self):
        """Qt owns the presentation widget; hiding or docking needs no GPU barrier."""
        pass

    def capture(self, path):
        return self.call(lambda native: native.capture(path))

    def close(self):
        if self.closed:
            return
        self.closed = True
        # No more frames or readbacks may be submitted after this sentinel.
        self.commands.put(None)
        # A wedged driver must not prevent the editor from closing or replacing
        # a preview. Only this editor's disposable child process is terminated.
        if self.device and self.device.process.is_alive():
            self.device.process.terminate()
