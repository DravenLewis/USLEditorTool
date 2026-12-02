"""Owning-thread ctypes bridge to Core, used by the isolated preview process."""

import ctypes as T
import os
from pathlib import Path
import sys
import threading

_libraries = {}


def library(build):
    build = Path(build).resolve()
    if build in _libraries:
        return _libraries[build]
    suffix = (
        ".dll"
        if sys.platform == "win32"
        else ".dylib" if sys.platform == "darwin" else ".so"
    )
    path = build / ("IgnisViewport" + suffix)
    if not path.is_file():
        raise RuntimeError(
            "Build the native viewport first: cmake --build "
            + str(build)
            + " --target IgnisViewport"
        )
    directory = os.add_dll_directory(str(build)) if sys.platform == "win32" else None
    api = T.CDLL(str(path))
    signatures = {
        "api_version": (T.c_uint, []),
        "error": (T.c_char_p, []),
        "pump": (None, [T.c_void_p]),
        "idle": (None, [T.c_void_p, T.c_size_t, T.c_size_t]),
        "create": (T.c_void_p, [T.c_char_p, T.c_char_p, T.POINTER(T.c_size_t)]),
        "destroy": (None, [T.c_void_p]),
        "embed": (T.c_int, [T.c_void_p, T.c_size_t]),
        "resize": (T.c_int, [T.c_void_p, T.c_uint, T.c_uint]),
        "configure": (T.c_int, [T.c_void_p, T.c_char_p, T.c_char_p, T.c_uint]),
        "render": (
            T.c_int,
            [
                T.c_void_p,
                T.c_uint,
                T.c_uint,
                T.POINTER(T.c_float),
                T.c_void_p,
                T.c_size_t,
            ],
        ),
        "capture": (T.c_int, [T.c_void_p, T.c_char_p]),
        "frame": (T.c_int, [T.c_void_p, T.c_uint, T.c_uint, T.POINTER(T.c_float),
                            T.c_void_p, T.c_size_t, T.c_void_p, T.c_size_t]),
        "stats": (T.c_int, [T.c_void_p, T.POINTER(T.c_double)]),
        "thumbnails": (
            T.c_int,
            [
                T.c_void_p,
                T.c_char_p,
                T.c_uint,
                T.c_uint,
                T.c_void_p,
                T.c_size_t,
                T.c_void_p,
                T.c_size_t,
            ],
        ),
    }
    for name, (result, args) in signatures.items():
        function = getattr(api, "ignis_viewport_" + name)
        function.restype, function.argtypes = result, args
    if api.ignis_viewport_api_version() != 4:
        raise RuntimeError(
            "Native viewport API version mismatch; rebuild IgnisViewport"
        )
    api._directory = directory
    _libraries[build] = api
    return api


class NativeViewport:
    def __init__(self, build, backend):
        self.api = library(build)
        self.owner = threading.get_ident()
        self.window_id = T.c_size_t()
        self.handle = self.api.ignis_viewport_create(
            backend.encode(),
            str(Path(build).resolve() / "res").encode("utf-8"),
            T.byref(self.window_id),
        )
        self.check(self.handle)
        self.backend = backend
        self.configurations = 0
        self.frames = 0

    def check(self, result):
        if threading.get_ident() != self.owner:
            raise RuntimeError(
                "Core viewport calls must stay on their owning render thread"
            )
        if not result:
            raise RuntimeError(
                self.api.ignis_viewport_error().decode("utf-8", errors="replace")
            )

    def require_owner(self):
        if threading.get_ident() != self.owner:
            raise RuntimeError(
                "Core viewport calls must stay on their owning render thread"
            )
        if not self.handle:
            raise RuntimeError("The Core viewport is closed")

    def configure(self, recipe):
        self.require_owner()
        self.check(
            self.api.ignis_viewport_configure(
                self.handle,
                str(recipe["bundle"]).encode("utf-8"),
                recipe["mesh"].encode(),
                recipe.get("mode", 0),
            )
        )
        self.configurations += 1

    def pump(self):
        self.require_owner()
        self.api.ignis_viewport_pump(self.handle)

    def idle(self, wake, ready):
        self.require_owner()
        self.api.ignis_viewport_idle(self.handle, wake, ready)

    def embed(self, parent):
        self.require_owner()
        self.check(self.api.ignis_viewport_embed(self.handle, parent))

    def resize(self, width, height):
        self.require_owner()
        self.check(self.api.ignis_viewport_resize(self.handle, width, height))

    def render(self, size, camera, inputs=b"", exposure=1, vignette=0.15, seconds=0):
        self.require_owner()
        values = (T.c_float * 6)(*camera, exposure, vignette, seconds)
        data = T.create_string_buffer(inputs) if inputs else None
        self.check(
            self.api.ignis_viewport_render(
                self.handle, *size, values, data, len(inputs)
            )
        )
        self.frames += 1
        return tuple(values[:3])

    def stats(self):
        self.require_owner()
        values = (T.c_double * 5)()
        self.check(self.api.ignis_viewport_stats(self.handle, values))
        return dict(
            zip(("cpu_ms", "gpu_ms", "draws", "triangles", "submission"), values)
        )

    def render_pixels(self, size, camera, inputs=b"", exposure=1, vignette=0.15, seconds=0):
        self.require_owner()
        values = (T.c_float * 6)(*camera, exposure, vignette, seconds)
        pixels = (T.c_ubyte * (size[0] * size[1] * 4))()
        data = T.create_string_buffer(inputs) if inputs else None
        self.check(self.api.ignis_viewport_frame(self.handle, *size, values, data, len(inputs), pixels, len(pixels)))
        self.frames += 1
        return tuple(values[:3]), bytes(pixels), self.stats()

    def thumbnails(self, recipe, size, inputs=b""):
        self.require_owner()
        width, height = size
        pixels = (T.c_ubyte * (width * height * 4))()
        data = T.create_string_buffer(inputs) if inputs else None
        self.check(
            self.api.ignis_viewport_thumbnails(
                self.handle,
                str(recipe["bundle"]).encode("utf-8"),
                width,
                height,
                data,
                len(inputs),
                pixels,
                len(pixels),
            )
        )
        return bytes(pixels)

    def capture(self, path):
        self.require_owner()
        self.check(
            self.api.ignis_viewport_capture(self.handle, str(path).encode("utf-8"))
        )

    def close(self):
        if self.handle:
            self.require_owner()
            self.api.ignis_viewport_destroy(self.handle)
            self.handle = None
