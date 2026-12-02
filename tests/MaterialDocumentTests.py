"""Material ownership, USL node libraries, topology, and source-preserving imports."""

import argparse
import copy
import json
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import graph_document as D
import material_document as M
from shader_graph import DEFAULT, generate, preview


def rejects(callback, word):
    try:
        callback()
    except (ValueError, OSError) as e:
        assert word.lower() in str(e).lower(), str(e)
    else:
        raise AssertionError("Expected rejection: " + word)


def contracts(build, backend=None):
    folder = build / "artifacts/material-tests"
    folder.mkdir(parents=True, exist_ok=True)
    g = M.new()
    original = D.emit(g)[0]
    M.save(g, folder / "first.material")
    loaded = M.load(folder / "first.material")
    assert D.emit(loaded)[0] == original
    data = json.loads((folder / "first.material").read_text())
    assert data["format"] == "ignis.material" and data["images"] and data["usl"]
    assert "library" not in data["graph"]
    # Save As rebases references; dependencies remain external and resolve to the same files.
    M.save(loaded, folder / "nested/second.material")
    again = M.load(folder / "nested/second.material")
    assert D.emit(again)[0] == original
    assert M.resolve(g, g["material"]["images"][0]["path"]) == M.resolve(
        again, again["material"]["images"][0]["path"]
    )
    src = D.emit(g, metadata=True)[0]
    restored = D.parse_usl(src, folder / "export.usl")
    assert restored["material"] == g["material"]
    # Editing exported source invalidates embedded layout instead of restoring stale behavior.
    changed = src.replace("0.65, 0.2", "0.35, 0.8")
    assert "material" not in D.parse_usl(changed, folder / "export.usl")
    library = folder / "custom.usl"
    library.write_text(
        'module CustomNodes\n# @node {"title":"Loop Tint","category":"Color"}\ndef loop_tint(color: vec4, amount: float) -> vec4:\n    result = color\n    for i in range(3):\n        if amount > 0.0:\n            result = result * amount\n    return result\n',
        encoding="utf-8",
    )
    M.add_library(g, library)
    assert g["library"]["loop_tint"]["meta"]["title"] == "Loop Tint"
    node = M.add_node(g, "loop_tint")
    assert node["type"] == "vec4" and node["input_ports"][1]["type"] == "float"
    fn = D.function(g)
    out = next(n for n in fn["nodes"] if n["op"] == "return")
    D.connect(g, node["id"], out["id"], 0)
    node["input_ports"][0]["default"] = "vec4(1.0)"
    node["input_ports"][1]["default"] = "0.5"
    before = copy.deepcopy(g)
    rejects(lambda: D.connect(g, out["id"], node["id"], 0), "socket")
    assert g == before
    rejectnode = M.add_node(g, "float")
    rejects(lambda: D.connect(g, rejectnode["id"], out["id"], 0), "Cannot connect")
    # A disconnected draft with a required resource socket remains saveable and is not compiled.
    D.add_node(g, "sample")
    D.emit(g)
    M.save(g, folder / "custom.material")
    g = M.load(folder / "custom.material")
    assert "for i in range(3)" in g["library"]["loop_tint"]["source"]
    sample = M.add_node(g, "Image:" + g["material"]["images"][0]["id"])
    rejects(lambda: D.connect(g, sample["id"], sample["id"], 0), "Cannot connect")
    reroute = D.add_node(g, "reroute")
    D.connect(g, reroute["id"], node["id"], 0)
    rejects(lambda: D.connect(g, node["id"], reroute["id"], 0), "cycle")
    library.write_text(
        library.read_text().replace("amount: float", "amount: vec4"), encoding="utf-8"
    )
    rejects(lambda: M.refresh_library(g), "signature changed")
    library.write_text(
        library.read_text().replace("amount: vec4", "amount: float"), encoding="utf-8"
    )
    M.refresh_library(g)
    # A missing library must leave the material openable for dependency relinking.
    repair = folder / "repair.material"
    M.save(g, repair)
    saved = library.read_text()
    library.unlink()
    broken = M.load(repair)
    assert broken.get("dependency_errors")
    assert D.function(broken)["nodes"]
    rejects(lambda: M.validate(broken, files=True), "Missing USL")
    library.write_text(saved, encoding="utf-8")
    # A relocated complete project resolves its dependencies from the new material location.
    portable = folder / "portable"
    portable.mkdir(exist_ok=True)
    import shutil

    shutil.copyfile(M.ROOT / "res/textures/reference.png", portable / "image.png")
    shutil.copyfile(library, portable / "nodes.usl")
    portable_graph = M.new()
    portable_graph["material"]["images"][0]["path"] = str(portable / "image.png")
    portable_graph["material"]["usl"] = [
        {"path": str(M.ROOT / "res/usl/nodes/material.usl")},
        {"path": str(portable / "nodes.usl")},
    ]
    M.save(portable_graph, portable / "Moved.material")
    moved = folder / "moved"
    shutil.copytree(portable, moved, dirs_exist_ok=True)
    relocated = M.load(moved / "Moved.material")
    assert (
        M.resolve(relocated, relocated["material"]["images"][0]["path"])
        == moved / "image.png"
    )
    # All shipped shaders and language examples compile after reconstruction, including mutable blocks.
    uslc = build / "lib/usl/uslc.exe"
    for path in list((M.ROOT / "res/shaders").glob("*.usl")) + list(
        (Path(__file__).resolve().parents[1] / "lib/usl/examples").glob("*.usl")
    ):
        graph = D.parse_usl(path.read_text(encoding="utf-8-sig"), path)
        source = D.emit(graph)[0]
        target = folder / (path.stem + "-imported.usl")
        target.write_text(source, encoding="utf-8")
        subprocess.run(
            [str(uslc), str(target), "--check"],
            check=True,
            capture_output=True,
            text=True,
        )
    # Add a second image and a call from a user-defined USL module to the live output.
    g = M.new()
    second = M.add_image(g, M.ROOT / "res/textures/reference.png", False)
    tex = M.add_node(g, "Image:" + second["id"])
    blend = M.add_node(g, "blend_colors")
    fn = D.function(g)
    out = next(n for n in fn["nodes"] if n["op"] == "return")
    D.connect(g, out["inputs"][0][0], blend["id"], 0)
    D.connect(g, tex["id"], blend["id"], 1)
    blend["input_ports"][2]["default"] = "0.5"
    D.connect(g, blend["id"], out["id"], 0)
    M.add_library(g, library)
    loop = M.add_node(g, "loop_tint")
    D.connect(g, blend["id"], loop["id"], 0)
    loop["input_ports"][1]["default"] = "0.8"
    D.connect(g, loop["id"], out["id"], 0)
    M.save(g, folder / "MultiImage.material")
    source = D.emit(g)[0]
    assert "binding=2" in source and "loop_tint(" in source
    target = folder / "multi.usl"
    target.write_text(source, encoding="utf-8")
    subprocess.run(
        [str(uslc), str(target), "--check"], check=True, capture_output=True, text=True
    )
    if backend:
        print(preview(g, build, backend, folder / (backend + ".png")))
        # Compare actual GPU output before and after parsing a loop/branch helper into nodes.
        raw = generate(copy.deepcopy(DEFAULT))
        start = raw.index("def frag(")
        helper = library.read_text().split("\n", 1)[1]
        raw = raw[:start] + helper + "\n" + raw[start:]
        raw = raw.replace(
            "return node_2 * input.color", "return loop_tint(node_2, 0.8) * input.color"
        )
        assert "return loop_tint(node_2, 0.8)" in raw
        rebuilt = D.parse_usl(raw)
        blocknodes = [
            n for f in rebuilt["functions"] for n in f["nodes"] if n["op"] == "code"
        ]
        assert any("for i in range(3)" in n["code"] for n in blocknodes)
        unmodified = D.parse_usl(
            "module Baseline\ndef unused() -> float:\n    return 0.0\n"
        )
        unmodified["header"] = raw
        print(preview(unmodified, build, backend, folder / (backend + "-source.png")))
        print(preview(rebuilt, build, backend, folder / (backend + "-rebuilt.png")))
        assert (folder / (backend + "-source.png")).read_bytes() == (
            folder / (backend + "-rebuilt.png")
        ).read_bytes(), "USL import changed loop/branch behavior"
    print(
        "Material documents, references, USL libraries, imports and GPU contracts passed"
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--build-dir", type=Path, required=True)
    parser.add_argument("--backend")
    args = parser.parse_args()
    contracts(args.build_dir.resolve(), args.backend)


if __name__ == "__main__":
    main()
