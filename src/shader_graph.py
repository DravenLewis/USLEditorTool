"""USL standalone code and material editor with native Core previews."""

import argparse
import copy
import json
import math
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import subprocess

from app_paths import DEFAULT_BUILD, FROZEN, ROOT, COOKER, TOOLS_ROOT, compiler_executable

ARITY = {"color": 0, "uv": 0, "texture": 0, "add": 2, "multiply": 2, "mix": 2}
DEFAULT = {
    "version": 1,
    "output": "result",
    "nodes": [
        {"id": "image", "op": "texture", "inputs": [], "position": [45, 80]},
        {
            "id": "tint",
            "op": "color",
            "value": [1, 0.65, 0.2, 1],
            "inputs": [],
            "position": [45, 250],
        },
        {
            "id": "result",
            "op": "multiply",
            "inputs": ["image", "tint"],
            "position": [330, 130],
        },
    ],
}


def number(value):
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
    ):
        raise ValueError("Parameters must be finite numbers")
    return format(float(value), ".9f")


def generate(graph):
    """Validate every node, including disconnected nodes, before generating typed USL."""
    if isinstance(graph, dict) and graph.get("version") == 2:
        from graph_document import emit

        return emit(graph)[0]
    if (
        not isinstance(graph, dict)
        or graph.get("version") != 1
        or not isinstance(graph.get("nodes"), list)
    ):
        raise ValueError("Expected material graph version 1")
    if not 1 <= len(graph["nodes"]) <= 128:
        raise ValueError("A graph requires 1..128 nodes")
    nodes = {}
    for node in graph["nodes"]:
        if not isinstance(node, dict):
            raise ValueError("Every graph node must be an object")
        key = node.get("id")
        if not isinstance(key, str) or not key or key in nodes:
            raise ValueError("Node IDs must be unique nonempty strings")
        if (
            not isinstance(node.get("op"), str)
            or node["op"] not in ARITY
            or not isinstance(node.get("inputs"), list)
        ):
            raise ValueError(f"Unknown operation or missing inputs: {key}")
        if len(node["inputs"]) != ARITY[node["op"]]:
            raise ValueError(f"{key}: wrong number of input connections")
        if node["op"] == "color":
            if not isinstance(node.get("value"), list) or len(node["value"]) != 4:
                raise ValueError(f"{key}: color needs four RGBA values")
            for v in node["value"]:
                number(v)
        if node["op"] == "mix":
            number(node.get("amount", 0.5))
        position = node.get("position", [0, 0])
        if not isinstance(position, list) or len(position) != 2:
            raise ValueError(f"{key}: invalid canvas position")
        for v in position:
            number(v)
        nodes[key] = node
    if not isinstance(graph.get("output"), str) or graph["output"] not in nodes:
        raise ValueError("Choose an existing node as the material output")
    state, names, lines = {}, {}, []

    def visit(key):
        if not isinstance(key, str) or key not in nodes:
            raise ValueError(f"Missing input node: {key}")
        if state.get(key) == 1:
            raise ValueError(f"Graph cycle at {key}")
        if state.get(key) == 2:
            return names[key]
        state[key] = 1
        node = nodes[key]
        inputs = [visit(i) for i in node["inputs"]]
        op = node["op"]
        if op == "color":
            expression = "vec4(" + ", ".join(number(v) for v in node["value"]) + ")"
        elif op == "texture":
            expression = "sample(imageTexture, imageSampler, input.uv)"
        elif op == "uv":
            expression = "vec4(input.uv, 0.0, 1.0)"
        elif op == "mix":
            expression = (
                f'mix({inputs[0]}, {inputs[1]}, {number(node.get("amount", .5))})'
            )
        else:
            expression = f'{inputs[0]} {"+" if op == "add" else "*"} {inputs[1]}'
        name = f"node_{len(names)}"
        names[key] = name
        lines.append(f"    {name} = {expression}")
        state[key] = 2
        return name

    # Sorted IDs make generated sources independent of JSON node ordering.
    for key in sorted(nodes):
        visit(key)
    template = (ROOT / "res/shaders/textured.usl").read_text()
    template = template.replace("shader Textured", "shader GraphMaterial")
    template = template.replace('import "common/color.usl"\n', "")
    template = template.replace(
        "tint_color(input.color, Draw.tint)", "input.color * Draw.tint"
    )
    template = template[: template.index("def frag(")]
    return (
        template
        + "def frag(input: Pixel) -> vec4:\n"
        + "\n".join(lines)
        + f'\n    return {names[graph["output"]]} * input.color\n'
    )


def connect(graph, source, destination, slot):
    nodes = {node["id"]: node for node in graph["nodes"]}
    if source not in nodes or destination not in nodes:
        raise ValueError("Connection endpoints must exist")
    if not 0 <= slot < len(nodes[destination]["inputs"]):
        raise ValueError("Input socket does not exist")
    visited = set()

    def depends(key):
        if key == destination:
            return True
        if key not in nodes or key in visited:
            return False
        visited.add(key)
        return any(depends(parent) for parent in nodes[key]["inputs"])

    if depends(source):
        raise ValueError("Connection would create a graph cycle")
    nodes[destination]["inputs"][slot] = source


def prepare_source(
    shader_source,
    build,
    backend,
    destination,
    cache_dir=None,
    origin=None,
    mesh="Sphere",
    mode=0,
):
    import re
    from graph_document import resolve_import

    origin = Path(origin or ROOT / "material.usl").resolve()
    shader_source = re.sub(
        r"^import\s+(.+?)\s*$",
        lambda match: 'import "' + resolve_import(match[1], origin).as_posix() + '"',
        shader_source,
        flags=re.M,
    )
    destination = Path(destination).resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    import hashlib
    import re

    executable = ".exe" if sys.platform == "win32" else ""
    build = Path(build).resolve()
    uslc = compiler_executable(build)
    dependencies = {}

    def imports(text, origin):
        from graph_document import resolve_import

        for match in re.finditer(r"^import\s+(.+?)\s*$", text, re.M):
            path = resolve_import(match[1], origin)
            if str(path) not in dependencies:
                data = path.read_bytes()
                dependencies[str(path)] = hashlib.sha256(data).hexdigest()
                imports(data.decode("utf-8-sig"), path)

    imports(shader_source, ROOT / "material.usl")
    # Include the compiler and all cooking tools in the cache identity.
    for tool in (
        uslc,
        COOKER,
        TOOLS_ROOT / "dxc/bin/x64/dxc.exe",
        TOOLS_ROOT / "spirv-cross-local-build/spirv-cross.exe",
    ):
        stat = tool.stat()
        dependencies[str(tool)] = [stat.st_size, stat.st_mtime_ns]
    digest = hashlib.sha256(
        (shader_source + json.dumps(dependencies, sort_keys=True)).encode()
    ).hexdigest()
    if cache_dir:

        directory = Path(cache_dir) / digest
        directory.mkdir(parents=True, exist_ok=True)
        source = directory / "material.usl"
    else:
        source = destination.with_suffix(".usl")
    source.write_text(shader_source, encoding="utf-8")
    bundle = source.with_suffix("")
    stamp = source.with_suffix(".ready")
    expected = [
        Path(f"{bundle}.{stage}.{suffix}")
        for stage in ("vert", "frag")
        for suffix in ("glsl", "spv", "dxil")
    ]
    if not (
        stamp.is_file()
        and stamp.read_text() == digest
        and Path(str(bundle) + ".json").is_file()
        and all(p.is_file() for p in expected)
    ):
        if FROZEN:
            # sys.executable is the editor EXE in a bundle, not a Python interpreter.
            # Execute our bundled cooker on this worker; only the native shader tools
            # run as child processes, preserving their captured compiler diagnostics.
            import runpy

            cooker = runpy.run_path(str(COOKER))
            cooker["cook"](source, bundle, uslc)
        else:
            subprocess.run(
                [
                    sys.executable,
                    str(COOKER),
                    "--source",
                    str(source),
                    "--output",
                    str(bundle),
                    "--uslc",
                    str(uslc),
                ],
                check=True,
                capture_output=True,
                text=True,
                env=dict(os.environ, USL_TOOLS_DIR=str(TOOLS_ROOT)),
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        stamp.write_text(digest)
    return {
        "bundle": bundle,
        "runtime": build / ("IgnisRuntime" + executable),
        "build": build,
        "backend": backend,
        "mesh": mesh,
        "mode": mode,
        "key": (digest, backend, mesh, mode),
    }


def prepare_preview(
    graph,
    build,
    backend,
    destination,
    mesh="Quad",
    lit=True,
    cache_dir=None,
):
    destination = Path(destination).resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    if mesh != "Quad" and "material" not in graph:
        raise ValueError("3D previews require an Ignis material document")
    if mesh not in ("Quad", "Plane", "Cube", "Sphere", "Torus", "Suzanne"):
        raise ValueError("Unknown preview mesh: " + mesh)
    if mesh == "Quad":
        shader_source = generate(graph)
    else:
        from material_document import preview_source

        shader_source = preview_source(graph, lit)
    recipe = prepare_source(
        shader_source, build, backend, destination, cache_dir, mesh=mesh
    )
    source = Path(str(recipe["bundle"]) + ".usl")
    sidecar = source.with_suffix(".assets.txt")
    if sidecar.exists():
        sidecar.unlink()
    if "material" in graph:
        from material_document import asset_manifest

        manifest = asset_manifest(graph)
        source.with_suffix(".assets.txt").write_text(
            "ignis-preview 1\n"
            + "".join(
                str(i["binding"])
                + " "
                + str(int(i["srgb"]))
                + " "
                + json.dumps(Path(i["path"]).as_posix())
                + "\n"
                for i in manifest["images"]
            ),
            encoding="utf-8",
        )
    assets = (
        [
            (i["binding"], i["path"], i["srgb"], Path(i["path"]).stat().st_mtime_ns)
            for i in manifest["images"]
        ]
        if "material" in graph
        else []
    )
    recipe["key"] = (*recipe["key"], json.dumps(assets))
    return recipe


def preview(
    graph,
    build,
    backend,
    destination,
    mesh="Quad",
    camera=None,
    lit=True,
    cache_dir=None,
):
    recipe = prepare_preview(graph, build, backend, destination, mesh, lit, cache_dir)
    if "material" in graph:
        from material_document import input_bytes

        Path(str(recipe["bundle"]) + ".inputs.bin").write_bytes(input_bytes(graph))
    camera = camera or {}
    result = subprocess.run(
        [
            str(recipe["runtime"]),
            "--backend",
            backend,
            "--shader-preview",
            str(recipe["bundle"]),
            "--output",
            str(destination),
            "--preview-mesh",
            mesh,
            "--preview-yaw",
            str((camera or {}).get("yaw", 25)),
            "--preview-pitch",
            str((camera or {}).get("pitch", 18)),
            "--preview-distance",
            str((camera or {}).get("distance", 3.6)),
        ],
        cwd=recipe["build"],
        check=True,
        capture_output=True,
        text=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    return result.stdout


def Editor(args):
    from graph_editor import Editor as Studio

    return Studio(args)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("graph", type=Path, nargs="?")
    parser.add_argument("--build-dir", type=Path, default=DEFAULT_BUILD)
    parser.add_argument("--export", type=Path)
    parser.add_argument("--preview", type=Path)
    parser.add_argument(
        "--preview-mesh",
        choices=["Quad", "Plane", "Cube", "Sphere", "Torus", "Suzanne"],
        default="Quad",
    )
    parser.add_argument("--code", type=Path)
    parser.add_argument(
        "--backend", choices=["OpenGL", "Vulkan", "D3D12"], default="OpenGL"
    )
    args = parser.parse_args()
    args.build_dir = args.build_dir.resolve()
    if args.export or args.preview:
        if args.graph and args.graph.suffix.lower() == ".usl":
            from graph_document import parse_usl

            graph = parse_usl(
                args.graph.read_text(encoding="utf-8-sig"), args.graph.resolve()
            )
        else:
            data = (
                json.loads(args.graph.read_text(encoding="utf-8-sig"))
                if args.graph
                else DEFAULT
            )
            if data.get("format") == "ignis.material":
                from material_document import load

                graph = load(args.graph)
            else:
                graph = data
        if args.export:
            args.export.parent.mkdir(parents=True, exist_ok=True)
            if graph.get("version") == 2:
                from graph_document import emit

                exported = emit(graph, metadata=True)[0]
            else:
                exported = generate(graph)
            args.export.write_text(exported, encoding="utf-8")
        if args.preview:
            print(
                preview(
                    graph,
                    args.build_dir,
                    args.backend,
                    args.preview,
                    mesh=args.preview_mesh,
                )
            )
    else:
        try:
            from graph_editor import run

            return run(args)
        except ModuleNotFoundError as error:
            raise SystemExit(
                "Graph UI dependencies are missing. Run: python tools/setup_graph_editor.py"
            ) from error


if __name__ == "__main__":
    main()
