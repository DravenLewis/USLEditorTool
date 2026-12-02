"""Debounced USL output atlases: one worker compile and one Core readback per graph edit."""

import math
from pathlib import Path
import subprocess
import threading
import time

from PySide6 import QtCore as C, QtGui as G
import graph_document as D
import material_document as M
from app_paths import preview_directory


class NodePreviewManager(C.QObject):
    ready = C.Signal(object)
    tile_size = 112
    limit = 64

    def __init__(self, editor):
        super().__init__(editor)
        self.editor = editor
        self.images = {}
        self.image_revisions = {}
        self.generation = 0
        self.busy = False
        self.reading = False
        self.closed = False
        self.pending = None
        self.last_result = None
        self.last_update = 0
        self.last_targets = []
        self.compilations = self.atlases = 0
        self.timer = C.QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.prepare)
        self.ready.connect(self.apply)
        self.resume = C.QTimer(self)
        self.resume.setInterval(200)
        self.resume.timeout.connect(self.flush)
        self.enabled = G.QAction("Node output previews", editor)
        self.enabled.setCheckable(True)
        self.enabled.setChecked(True)
        self.enabled.toggled.connect(self.set_enabled)
        editor.view_menu.addAction(self.enabled)
        self.invalidate()

    def set_enabled(self, *_):
        for item in self.editor.items.values():
            item.relayout()
        self.editor.update_edges()
        self.editor.update_graph_bounds()
        self.invalidate()

    def targets(self):
        if (
            not self.enabled.isChecked()
            or "material" not in self.editor.graph
            or self.editor.graph["active"] != "frag"
        ):
            return []
        visible = self.editor.view.mapToScene(
            self.editor.view.viewport().rect()
        ).boundingRect()
        candidates = [
            item
            for item in self.editor.items.values()
            if item.preview_open()
            and (item.isSelected() or item.sceneBoundingRect().intersects(visible))
        ]
        candidates.sort(key=lambda item: not item.isSelected())
        return [item.preview_spec() for item in candidates[: self.limit]]

    def targets_changed(self):
        if self.targets() != self.last_targets:
            self.invalidate()

    def invalidate(self, *_):
        if self.closed:
            return
        self.generation += 1
        self.pending = None
        self.resume.stop()
        self.last_targets = self.targets()
        self.timer.start(850)

    def prepare(self):
        if self.closed:
            return
        if self.busy:
            self.timer.start(200)
            return
        targets = self.targets()
        if not targets:
            return
        backend = self.editor.backend.currentText()
        revision = self.editor.shader_revision
        if not self.editor.animate.isChecked() and all(
            self.image_revisions.get(key) == (revision, backend, port, mode)
            for key, port, mode in targets
        ):
            return
        self.busy = True
        self.editor.update_compile_indicator()
        generation, graph = self.generation, self.editor.snapshot()
        build = Path(self.editor.args.build_dir).resolve()
        directory = preview_directory(build) / f"{id(self.editor):x}/node-previews"

        def worker():
            try:
                from shader_graph import prepare_source

                source = D.emit(graph, preview_targets=targets)[0]
                recipe = prepare_source(
                    source,
                    build,
                    backend,
                    directory / "atlas.usl",
                    directory / "cache",
                    mesh="Quad",
                )
                result = (generation, targets, graph, recipe, None)
            except subprocess.CalledProcessError as error:
                result = (
                    generation,
                    targets,
                    graph,
                    None,
                    (error.stderr or "") + (error.stdout or ""),
                )
            except Exception as error:
                result = (generation, targets, graph, None, str(error))
            if not self.closed:
                self.ready.emit(result)

        self.compilations += 1
        threading.Thread(target=worker, daemon=True).start()

    def apply(self, result):
        self.busy = False
        self.editor.update_compile_indicator()
        if self.closed or result[0] != self.generation:
            return
        if result[-1]:
            for key, *_ in result[1]:
                item = self.editor.items.get(key)
                if item:
                    item.preview_error = "Preview unavailable"
                    item.setToolTip(result[-1])
                    item.update()
            return
        self.pending = result
        self.flush()

    def flush(self):
        if not self.pending or self.closed:
            self.resume.stop()
            return
        generation, targets, graph, recipe, _ = self.pending
        native = self.editor.picture.native
        if native is None or self.editor.busy or self.editor.picture.configuring or self.reading or native.backend != recipe["backend"]:
            self.resume.start()
            return
        self.pending = None
        self.resume.stop()
        if generation != self.generation:
            return
        columns = min(8, len(targets))
        rows = math.ceil(len(targets) / columns)
        size = (columns * self.tile_size, rows * self.tile_size)
        self.reading = True
        self.editor.update_compile_indicator()
        revision = self.editor.shader_revision

        def finished(pixels, error):
            self.reading = False
            self.editor.update_compile_indicator()
            if self.closed or generation != self.generation:
                return
            self.apply_atlas(pixels, error, result=(generation, targets, graph, recipe, None), size=size, columns=columns, revision=revision)

        try:
            native.thumbnails_async(recipe, size, M.input_bytes(graph, self.editor.preview_seconds), finished)
        except Exception as error:
            finished(None, error)

    def apply_atlas(self, pixels, error, result, size, columns, revision):
        generation, targets, graph, recipe, _ = result
        try:
            if error:
                raise error
            atlas = G.QImage(
                pixels, *size, size[0] * 4, G.QImage.Format.Format_RGBA8888
            ).copy()
            for index, (key, port, mode) in enumerate(targets):
                image = atlas.copy(
                    (index % columns) * self.tile_size,
                    (index // columns) * self.tile_size,
                    self.tile_size,
                    self.tile_size,
                )
                self.images[key] = image
                self.image_revisions[key] = (
                    revision,
                    recipe["backend"],
                    port,
                    mode,
                )
                item = self.editor.items.get(key)
                if item:
                    item.image = image
                    item.preview_error = ""
                    item.update()
            self.atlases += 1
            self.last_result = (generation, targets, graph, recipe, None)
            self.last_update = time.monotonic()
        except Exception as error:
            for key, *_ in targets:
                item = self.editor.items.get(key)
                if item:
                    item.preview_error = "Preview unavailable"
                    item.setToolTip(str(error))
                    item.update()

    def animate(self):
        if (
            self.closed
            or not self.last_result
            or self.last_result[0] != self.generation
        ):
            return
        if time.monotonic() - self.last_update >= 0.25 and not self.busy:
            self.pending = self.last_result
            self.flush()

    def shutdown(self):
        self.closed = True
        self.timer.stop()
        self.resume.stop()
        self.pending = None
