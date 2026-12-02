"""A persistent native preview process. Camera frames reuse GPU resources and cooked shaders."""

import json
from pathlib import Path
import queue
import subprocess
import threading
import time


class PreviewSession:
    def __init__(self):
        self.process = None
        self.key = None
        self.frames = queue.Queue()
        self.starts = 0
        self.closed = False

    def stop(self):
        process, self.process = self.process, None
        self.key = None
        if process and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                process.kill()

    def close(self):
        self.closed = True
        self.stop()

    def render(self, recipe, destination, camera, inputs=b""):
        if self.closed:
            raise RuntimeError("Preview session closed")
        start = time.perf_counter()
        destination = Path(destination).resolve()
        Path(str(recipe["bundle"]) + ".inputs.bin").write_bytes(inputs)
        key = recipe["key"]
        yaw, pitch, distance = (
            camera.get(k, default)
            for k, default in (("yaw", 25), ("pitch", 18), ("distance", 3.6))
        )
        if self.key != key or not self.process or self.process.poll() is not None:
            self.stop()
            self.frames = queue.Queue()
            frames = self.frames
            self.process = subprocess.Popen(
                [
                    str(recipe["runtime"]),
                    "--backend",
                    recipe["backend"],
                    "--shader-preview",
                    str(recipe["bundle"]),
                    "--preview-server",
                    "--preview-mesh",
                    recipe["mesh"],
                    "--preview-yaw",
                    str(yaw),
                    "--preview-pitch",
                    str(pitch),
                    "--preview-distance",
                    str(distance),
                    "--output",
                    str(destination),
                ],
                cwd=recipe["build"],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            process = self.process

            def read_frames():
                messages = []
                for line in process.stdout:
                    if line.strip() == "ignis-frame-ready":
                        frames.put((True, ""))
                    else:
                        messages.append(line)
                        messages = messages[-40:]
                frames.put((False, "".join(messages)))

            threading.Thread(target=read_frames, daemon=True).start()
            self.key = key
            self.starts += 1
        else:
            self.process.stdin.write(
                f"frame {yaw} {pitch} {distance} {json.dumps(destination.as_posix())}\n"
            )
            self.process.stdin.flush()
        try:
            success, message = self.frames.get(timeout=30)
        except queue.Empty:
            self.stop()
            raise RuntimeError("Native preview timed out")
        if not success:
            self.stop()
            raise RuntimeError(message or "Native preview stopped")
        return f'USL preview: {recipe["backend"]}, mesh={recipe["mesh"]}, {(time.perf_counter() - start) * 1000:.0f} ms (GPU session)'
