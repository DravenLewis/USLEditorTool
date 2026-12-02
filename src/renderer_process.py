"""A disposable GPU process. Only the broker thread waits for its replies."""

import ctypes
import multiprocessing


def run(connection, build, backend):
    from native_viewport import NativeViewport
    native = None
    try:
        native = NativeViewport(build, backend)
        connection.send((True, (native.handle, native.window_id.value)))
        while True:
            operation, args = connection.recv()
            if operation == "close":
                break
            try:
                value = getattr(native, operation)(*args)
                connection.send((True, value))
            except Exception as error:
                connection.send((False, str(error)))
    except (EOFError, BrokenPipeError, OSError):
        pass
    except Exception as error:
        try:
            connection.send((False, str(error)))
        except (EOFError, BrokenPipeError, OSError):
            pass
    finally:
        if native:
            native.close()
        connection.close()


class RemoteViewport:
    def __init__(self, build, backend):
        context = multiprocessing.get_context("spawn")
        self.connection, child = context.Pipe()
        self.process = context.Process(target=run, args=(child, str(build), backend), daemon=True, name="Ignis GPU preview")
        self.process.start()
        child.close()
        self.backend = backend
        self.broken = False
        self.frames = self.configurations = 0
        self.last_stats = {}
        self.pixels = b""
        try:
            self.handle, window = self.receive()
            self.window_id = ctypes.c_size_t(window)
        except Exception:
            self.close()
            raise

    def receive(self, timeout=90):
        if not self.connection.poll(timeout):
            self.broken = True
            self.process.terminate()
            raise RuntimeError("The GPU preview stopped responding. Refresh the preview to restart it.")
        try:
            ok, value = self.connection.recv()
        except (EOFError, OSError) as error:
            self.broken = True
            raise RuntimeError("The GPU preview process exited. Refresh the preview to restart it.") from error
        if not ok:
            raise RuntimeError(value)
        return value

    def request(self, operation, *args):
        try:
            self.connection.send((operation, args))
        except (BrokenPipeError, EOFError, OSError) as error:
            self.broken = True
            raise RuntimeError("The GPU preview process exited. Refresh the preview to restart it.") from error
        return self.receive()

    def configure(self, recipe):
        self.request("configure", recipe)
        self.configurations += 1

    def resize(self, *size):
        # Rendering targets are sized explicitly; the hidden device window stays hidden.
        pass

    def render(self, size, camera, inputs=b"", exposure=1, vignette=0.15, seconds=0):
        camera, self.pixels, self.last_stats = self.request("render_pixels", size, camera, inputs, exposure, vignette, seconds)
        self.frames += 1
        self.extent = size
        return camera

    def stats(self):
        return self.last_stats.copy()

    def thumbnails(self, recipe, size, inputs=b""):
        return self.request("thumbnails", recipe, size, inputs)

    def capture(self, path):
        return self.request("capture", str(path))

    def close(self):
        if self.process.is_alive():
            try:
                self.connection.send(("close", ()))
            except (EOFError, BrokenPipeError, OSError):
                pass
            self.process.join(timeout=2)
            if self.process.is_alive():
                self.process.terminate()
                self.process.join(timeout=2)
        self.connection.close()
        self.handle = None
