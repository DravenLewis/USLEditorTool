"""Render every preview primitive through each native backend, including Blender's Suzanne."""

import argparse
import copy
import hashlib
import json
from pathlib import Path
import subprocess
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]
ROOT = PROJECT_ROOT / "assets"
sys.path.insert(0, str(PROJECT_ROOT / "src"))
import material_document as M
import graph_document as D
from shader_graph import preview


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--build-dir", type=Path, required=True)
    parser.add_argument("--backend")
    parser.add_argument("--compare-tool", type=Path)
    args = parser.parse_args()
    build = args.build_dir.resolve()
    if args.compare_tool:
        for mesh in ["Plane", "Cube", "Sphere", "Torus", "Suzanne"]:
            print("3D parity: " + mesh, flush=True)
            subprocess.run(
                [
                    str(args.compare_tool.resolve()),
                    "--compare-images",
                    *[
                        str(build / "artifacts/preview-3d" / backend / (mesh + ".png"))
                        for backend in ["OpenGL", "Vulkan", "D3D12"]
                    ],
                ],
                check=True,
            )
        return
    directory = build / "artifacts/preview-3d" / args.backend
    directory.mkdir(parents=True, exist_ok=True)
    provenance = json.loads((ROOT / "res/models/preview/SOURCE.json").read_text())
    graph = M.new()
    source = D.emit(graph)[0]
    hashes = set()
    for mesh in ["Plane", "Cube", "Sphere", "Torus", "Suzanne"]:
        fixture = ROOT / "res/models/preview" / provenance["meshes"][mesh]["file"]
        assert (
            hashlib.sha256(fixture.read_bytes()).hexdigest()
            == provenance["meshes"][mesh]["sha256"]
        )
        path = directory / (mesh + ".png")
        message = preview(
            graph, build, args.backend, path, mesh=mesh, cache_dir=directory / "cache"
        )
        print(message.strip())
        assert "mesh=" + mesh in message
        data = path.read_bytes()
        assert data[:8] == b"\x89PNG\r\n\x1a\n"
        assert (
            int.from_bytes(data[16:20], "big") == 256
            and int.from_bytes(data[20:24], "big") == 256
        )
        assert len(data) > 500
        hashes.add(hashlib.sha256(data).hexdigest())
    assert len(hashes) == 5, "Different primitives produced the same preview"
    assert (
        provenance["meshes"]["Suzanne"]["triangles"] > 10000
    ), "Expected Blender subdivided Suzanne"
    print(
        preview(
            graph,
            build,
            args.backend,
            directory / "Cube-orbit.png",
            mesh="Cube",
            camera={"yaw": 75, "pitch": 35, "distance": 3.2},
            cache_dir=directory / "cache",
        )
    )
    assert (directory / "Cube-orbit.png").read_bytes() != (
        directory / "Cube.png"
    ).read_bytes(), "Camera orbit did not affect the preview"
    print(
        preview(
            graph,
            build,
            args.backend,
            directory / "Suzanne-unlit.png",
            mesh="Suzanne",
            lit=False,
            cache_dir=directory / "cache",
        )
    )
    assert (directory / "Suzanne-unlit.png").read_bytes() != (
        directory / "Suzanne.png"
    ).read_bytes(), "Studio lighting did not affect the preview"
    assert D.emit(graph)[0] == source, "Preview lighting altered the material source"
    print(
        "3D mesh, depth, orbit, lighting, material preservation and Blender provenance passed: "
        + args.backend
    )


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as error:
        print(error.stdout or "")
        print(error.stderr or "")
        raise
