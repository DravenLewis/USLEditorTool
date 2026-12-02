"""Material documents own graphs and dependency references; USL modules own reusable nodes."""

import copy
import hashlib
import json
import math
import os
import struct
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import re
import graph_document as D

from app_paths import ROOT

FORMAT = "ignis.material"
INPUT_TYPES = ("float", "vec2", "vec3", "vec4", "int", "uint", "bool", "texture2D")


def material_inputs(graph):
    return graph["material"].setdefault("inputs", [])


def find_input(graph, key):
    item = next((i for i in material_inputs(graph) if i["id"] == key), None)
    if item is None:
        raise ValueError("Unknown material input: " + key)
    return item


def add_input(graph, name, kind="float", value=None, semantic="value"):
    if kind == "vec1":
        kind = "float"
    if kind not in INPUT_TYPES or not re.fullmatch(r"[A-Za-z_]\w*", name, re.ASCII):
        raise ValueError("Use an identifier and a supported input type")
    if any(i["id"] == name for i in material_inputs(graph)):
        raise ValueError("Material input already exists: " + name)
    if len(material_inputs(graph)) >= 64:
        raise ValueError("A material supports up to 64 named inputs")
    if semantic not in ("value", "time") or semantic == "time" and kind != "float":
        raise ValueError("Time inputs must be float (Vector1)")
    if value is None:
        value = (
            ""
            if kind == "texture2D"
            else [0.0] * int(kind[-1]) if kind.startswith("vec") else 0.0
        )
    item = {
        "id": name,
        "name": name,
        "type": kind,
        "value": value,
        "semantic": semantic,
    }
    material_inputs(graph).append(item)
    try:
        validate_inputs(graph)
    except Exception:
        material_inputs(graph).remove(item)
        raise
    return item


def validate_inputs(graph):
    seen = set()
    for item in material_inputs(graph):
        key, kind = item["id"], item["type"]
        if (
            key in seen
            or not re.fullmatch(r"[A-Za-z_]\w*", key, re.ASCII)
            or kind not in INPUT_TYPES
        ):
            raise ValueError("Invalid or duplicate material input: " + key)
        seen.add(key)
        if kind == "texture2D":
            if item["value"] and not any(
                i["id"] == item["value"] for i in graph["material"]["images"]
            ):
                raise ValueError("Unknown image for input " + key)
        else:
            values = (
                item["value"] if isinstance(item["value"], list) else [item["value"]]
            )
            count = int(kind[-1]) if kind.startswith("vec") else 1
            if len(values) != count or any(
                not isinstance(v, (int, float))
                or not math.isfinite(v)
                or abs(v) > 3.4e38
                for v in values
            ):
                raise ValueError("Expected finite numeric values for input " + key)
            if kind in ("int", "uint") and any(
                v != int(v)
                or not (
                    -2147483648 <= v <= 2147483647
                    if kind == "int"
                    else 0 <= v <= 4294967295
                )
                for v in values
            ):
                raise ValueError("Integer input is outside its type range: " + key)
        if (
            item.get("semantic", "value") not in ("value", "time")
            or item.get("semantic") == "time"
            and kind != "float"
        ):
            raise ValueError("Time inputs must be float")
    if len(seen) > 64:
        raise ValueError("A material supports up to 64 named inputs")


def input_expression(graph, key):
    item = find_input(graph, key)
    kind = item["type"]
    if kind == "texture2D":
        if not item["value"]:
            raise ValueError("Choose an image for input " + key)
        return image_symbol(item["value"])
    expression = "MaterialInputs.p_" + key
    if kind == "vec4":
        return expression
    if kind.startswith("vec"):
        return expression + "." + "xyzw"[: int(kind[-1])]
    expression += ".x"
    return "bool(" + expression + ")" if kind == "bool" else expression


def input_bytes(graph, seconds=0.0):
    result = bytearray()
    for item in material_inputs(graph):
        if item["type"] == "texture2D":
            continue
        value = seconds if item.get("semantic") == "time" else item["value"]
        values = value if isinstance(value, list) else [value]
        code = "i" if item["type"] == "int" else "I" if item["type"] == "uint" else "f"
        values = [int(v) for v in values] if code != "f" else values
        result.extend(struct.pack("<4" + code, *(values + [0] * (4 - len(values)))))
    return bytes(result)


def output_definitions(graph):
    return {
        name: sig
        for name, sig in graph.get("library", {}).items()
        if sig.get("meta", {}).get("output")
    }


def is_pbr(graph):
    out = active_output(graph)
    return graph.get("library", {}).get(out.get("function"), {}).get("meta", {}).get("domain") == "pbr"


def output_nodes(graph):
    return [n for n in D.function(graph, "frag")["nodes"] if n["op"] == "return"]


def active_output(graph):
    outputs = output_nodes(graph)
    if not outputs:
        raise ValueError("A material must have at least one surface output")
    sequence = D.function(graph, "frag")["sequence"]
    return next((n for n in outputs if n["id"] in sequence), outputs[0])


def activate_output(graph, node_id):
    outputs = output_nodes(graph)
    if not any(n["id"] == node_id for n in outputs):
        raise ValueError("Unknown material output")
    fn = D.function(graph, "frag")
    ids = {n["id"] for n in outputs}
    fn["sequence"] = [key for key in fn["sequence"] if key not in ids] + [node_id]
    graph["material"]["meta"]["domain"] = "pbr" if is_pbr(graph) else "unlit"


def add_output(graph, function=None, position=(0, 0)):
    fn = D.function(graph, "frag")
    ids = {n["id"] for n in fn["nodes"]}
    index = 1
    while "surface_output_" + str(index) in ids:
        index += 1
    out = dict(id="surface_output_" + str(index), op="return", type="void",
               title="Unlit Output", inputs=[], input_ports=[], outputs=[], position=list(position))
    fn["nodes"].append(out)
    set_output(graph, function, out["id"])
    activate_output(graph, out["id"])
    return out


def set_output(graph, function=None, node_id=None):
    """Output sockets come from a USL signature. Preserve connections by name and type."""
    fn = D.function(graph, "frag")
    out = next((n for n in output_nodes(graph) if n["id"] == node_id), None) if node_id else active_output(graph)
    if out is None:
        raise ValueError("Unknown material output")
    previous = {
        (p["name"].casefold(), p["type"]): ref for p, ref in zip(out["input_ports"], out["inputs"])
    }
    if function:
        sig = output_definitions(graph).get(function)
        if sig is None or sig["return_type"] != "vec4":
            raise ValueError("Material outputs must be USL functions returning vec4")
        out["input_ports"] = copy.deepcopy(sig["params"])
        out["function"] = function
        out["title"] = sig["meta"].get("title", function)
    else:
        out["input_ports"] = [D.port("Color", "vec4", "vec4(1.0)")]
        out.pop("function", None)
        out["title"] = "Unlit Output"
    out["inputs"] = [previous.get((p["name"].casefold(), p["type"])) for p in out["input_ports"]]
    graph["material"]["meta"]["domain"] = "pbr" if is_pbr(graph) else "unlit"
    return out


HEADER = """shader IgnisMaterial
{imports}
uniform Draw(binding=0):
    transform: mat4
    tint: vec4
{resources}
class Vertex:
    position: vec3 @location(0)
    uv: vec2 @location(1)
    color: vec4 @location(2)
class Pixel:
    position: vec4 @position
    uv: vec2 @location(0)
    color: vec4 @location(1)
def vert(input: Vertex) -> Pixel:
    result = Pixel()
    result.position = Draw.transform @ vec4(input.position, 1.0)
    result.uv = input.uv
    result.color = input.color * Draw.tint
    return result
"""


def base(graph):
    return (
        Path(
            graph.get("material", {}).get("document_path")
            or ROOT / "res/materials/Untitled.material"
        )
        .resolve()
        .parent
    )


def resolve(graph, path):
    p = Path(path)
    resolved = p.resolve() if p.is_absolute() else (base(graph) / p).resolve()
    # Packaged materials may still reference the shipped modules. Always edit
    # and import their persistent, writable counterparts in a portable install.
    from app_paths import FROZEN
    bundled = (ROOT / "res/usl/nodes").resolve()
    if FROZEN and resolved.is_relative_to(bundled):
        from builtin_nodes import builtin_directory
        return (builtin_directory() / resolved.relative_to(bundled)).resolve()
    return resolved


def relative(path, directory):
    try:
        return Path(os.path.relpath(Path(path).resolve(), directory)).as_posix()
    except ValueError:
        return Path(path).resolve().as_posix()


def identifier(value):
    result = re.sub(r"[^A-Za-z0-9_]", "_", value)
    return ("image_" + result) if not result or result[0].isdigit() else result


def image_symbol(key):
    return "img_" + identifier(key)


def read_library(path, visited=None, dependencies=None):
    path = Path(path).resolve()
    visited = set() if visited is None else visited
    if path in visited:
        return {}
    visited.add(path)
    if dependencies is not None:
        dependencies.add(str(path))
    if not path.is_file():
        raise ValueError("Missing USL node library: " + str(path))
    source = path.read_text(encoding="utf-8-sig")
    header, functions = D.split_module(source)
    result = {}
    for m in re.finditer(r"^import\s+(.+?)\s*$", header, re.M):
        imported = read_library(D.resolve_import(m[1], path), visited, dependencies)
        for name, sig in imported.items():
            if name in result and result[name]["path"] != sig["path"]:
                raise ValueError("Conflicting node definition: " + name)
            result[name] = sig
    lines = source.splitlines()
    structs, _ = D.header_types(header)
    for fn, block, start in functions:
        if fn.name in ("vert", "frag", "compute"):
            continue
        if fn.name in result:
            raise ValueError("Duplicate USL function: " + fn.name)
        metadata = {}
        exposed = False
        header_color = None
        # An annotation belongs to the next definition, with optional blank lines.
        definition = next(
            i
            for i in range(max(0, start - 1), len(lines))
            if lines[i].startswith("def " + fn.name + "(")
        )
        i = definition - 1
        while i >= 0 and (not lines[i].strip() or lines[i].lstrip().startswith("#")):
            if lines[i].strip().startswith("# @color ") and header_color is None:
                header_color = lines[i].strip()[9:].strip()
            if lines[i].strip().startswith("# @node ") and not exposed:
                exposed = True
                metadata = json.loads(lines[i].strip()[8:])
                if not isinstance(metadata, dict):
                    raise ValueError("Node metadata must be an object: " + fn.name)
                preview = metadata.get("preview", "color")
                if isinstance(preview, dict):
                    if set(preview) - {"mode", "output"} or not isinstance(
                        preview.get("output", "value"), str
                    ):
                        raise ValueError("Invalid preview options: " + fn.name)
                    preview = preview.get("mode", "color")
                    if not isinstance(preview, str):
                        raise ValueError("Preview mode must be a string: " + fn.name)
                if not isinstance(preview, (bool, str)):
                    raise ValueError("Invalid node preview: " + fn.name)
                if preview not in (
                    True,
                    False,
                    "color",
                    "scalar",
                    "normal",
                    "off",
                    "none",
                ):
                    raise ValueError("Unknown node preview mode: " + fn.name)
            i -= 1
        if header_color is not None:
            if not isinstance(metadata.get("style", {}), dict):
                raise ValueError("Node style must be an object: " + fn.name)
            metadata.setdefault("style", {})["color"] = header_color
        defaults = metadata.get("defaults", {})
        if (
            not isinstance(defaults, dict)
            or set(defaults) - {p.arg for p in fn.args.args}
            or any(v is not None and not isinstance(v, str) for v in defaults.values())
        ):
            raise ValueError(
                "Node defaults must map declared input names to USL expression strings or null: "
                + fn.name
            )
        params = [
            D.port(
                p.arg,
                D.annotation(p.annotation),
                defaults.get(p.arg, D.default_value(D.annotation(p.annotation))),
            )
            for p in fn.args.args
        ]
        from node_metadata import interface

        params, outputs = interface(metadata, params, D.annotation(fn.returns), structs)
        designer = metadata.get("designer", {})
        if not isinstance(designer, dict):
            raise ValueError("Node editor metadata must be an object: " + fn.name)
        if isinstance(designer, dict) and designer.get("version") == 1:
            for key, ports in (("inputs", params), ("outputs", outputs)):
                saved = designer.get(key, [])
                if not isinstance(saved, list) or any(not isinstance(p, dict) or not isinstance(p.get("id"), str) or not isinstance(p.get("name"), str) for p in saved):
                    raise ValueError("Invalid node editor port identities: " + fn.name)
                identities = {p["name"]: p["id"] for p in saved}
                if len(identities) != len(saved) or len({p["id"] for p in saved}) != len(saved) or set(identities) - {p["name"] for p in ports}:
                    raise ValueError("Node editor ports no longer match the USL signature: " + fn.name)
                for p in ports:
                    if p["name"] in identities:
                        p["id"] = identities[p["name"]]
        result[fn.name] = {
            "params": params,
            "outputs": outputs,
            "node": exposed,
            "return_type": D.annotation(fn.returns),
            "source": block,
            "path": str(path),
            "meta": metadata,
        }
    return result


def refresh_library(graph):
    material = graph["material"]
    library = {}
    signatures = {}
    dependencies = set()
    for dep in material["usl"]:
        path = resolve(graph, dep["path"])
        items = read_library(path, dependencies=dependencies)
        for name, sig in items.items():
            if name in library and library[name]["path"] != sig["path"]:
                raise ValueError("Conflicting node definition: " + name)
            library[name] = sig
        signatures[str(path)] = hashlib.sha256(path.read_bytes()).hexdigest()
    graph["library"] = library
    graph["library_files"] = sorted(dependencies)
    material["meta"]["dependency_hashes"] = signatures
    for fn in graph["functions"]:
        remapped_outputs = {}
        for n in fn["nodes"]:
            if n["op"] not in ("call", "return") or n.get("function") not in library:
                continue
            sig = library[n["function"]]
            if sig.get("meta", {}).get("designer", {}).get("version") == 1 and all("id" in p for p in sig["params"]):
                # Stable identities travel with saved graph sockets. A visual
                # rename/reorder can then survive reopening another material.
                previous = {p.get("id", p["name"]): (p, ref) for p, ref in zip(n["input_ports"], n["inputs"])}
                ports, refs = copy.deepcopy(sig["params"]), []
                for p in ports:
                    old = previous.get(p["id"])
                    refs.append(old[1] if old and old[0]["type"] == p["type"] else None)
                    if old and old[0]["type"] == p["type"] and "default" in old[0]:
                        p["default"] = old[0]["default"]
                n["input_ports"], n["inputs"] = ports, refs
                if n["op"] == "call":
                    new_outputs = {p.get("id", p["name"]): p for p in sig["outputs"]}
                    remapped_outputs[n["id"]] = {
                        p["name"]: (new_outputs[p.get("id", p["name"])]["name"] if p.get("id", p["name"]) in new_outputs
                                    and new_outputs[p.get("id", p["name"])]["type"] == p["type"] else None)
                        for p in n["outputs"]
                    }
                    n["type"], n["outputs"] = sig["return_type"], copy.deepcopy(sig["outputs"])
            if [(p["name"], p["type"]) for p in n["input_ports"]] != [
                (p["name"], p["type"]) for p in sig["params"]
            ] or (n["type"] if n["op"] == "call" else "vec4") != sig["return_type"]:
                raise ValueError(
                    "USL signature changed for "
                    + n["function"]
                    + ". Update its node connections before compiling."
                )
            if n["op"] == "call" and [
                (p["name"], p["type"], p.get("field")) for p in n["outputs"]
            ] != [(p["name"], p["type"], p.get("field")) for p in sig["outputs"]]:
                raise ValueError(
                    "USL outputs changed for "
                    + n["function"]
                    + ". Replace its node and reconnect the affected ports."
                )
            for port, declared in zip(n["input_ports"], sig["params"]):
                port.pop("label", None)
                if "label" in declared:
                    port["label"] = declared["label"]
            if n["op"] == "call":
                n["outputs"] = copy.deepcopy(sig["outputs"])
            n["title"] = sig["meta"].get("title", n["function"])
        for n in fn["nodes"]:
            for index, ref in enumerate(n["inputs"]):
                if ref and ref[0] in remapped_outputs:
                    mapped = remapped_outputs[ref[0]].get(ref[1])
                    n["inputs"][index] = [ref[0], mapped] if mapped is not None else None
    graph.pop("dependency_errors", None)
    return library


def add_library(graph, path):
    path = resolve(graph, path)
    request = relative(path, base(graph))
    before = copy.deepcopy(graph)
    try:
        if not any(
            resolve(graph, d["path"]) == Path(path).resolve()
            for d in graph["material"]["usl"]
        ):
            graph["material"]["usl"].append({"path": request})
        refresh_library(graph)
    except Exception:
        graph.clear()
        graph.update(before)
        raise


def add_image(graph, path, srgb=True):
    path = Path(path).resolve()
    if not path.is_file():
        raise ValueError("Missing image: " + str(path))
    images = graph["material"]["images"]
    if len(images) >= 14:
        raise ValueError("The portable material supports up to 14 images")
    key = identifier(path.stem)
    original = key
    i = 2
    while any(d["id"] == key for d in images):
        key = original + "_" + str(i)
        i += 1
    entry = {
        "id": key,
        "path": relative(path, base(graph)),
        "color_space": "srgb" if srgb else "linear",
    }
    images.append(entry)
    return entry


def add_node(graph, operation, position=(0, 0)):
    if operation.startswith("Input:"):
        item = find_input(graph, operation.split(":", 1)[1])
        n = D.add_node(graph, "float", position)
        n.update(
            op="material_input",
            title=item["name"],
            type=item["type"],
            input=item["id"],
            outputs=[D.port("value", item["type"])],
        )
        n.pop("value")
        return n
    if operation == "Sample Texture2D":
        n = D.add_node(graph, "vec4", position)
        n.update(
            op="sample_texture",
            title=operation,
            inputs=[None, None],
            input_ports=[
                D.port("Texture", "texture2D"),
                D.port("UV", "vec2", "input.uv"),
            ],
        )
        n.pop("value")
        return n
    if operation == "UV":
        n = D.add_node(graph, "vec2", position)
        n.update(op="reference", title="Texture Coordinates", expression="input.uv")
        n.pop("value")
        return n
    if operation.startswith("Image:"):
        key = operation.split(":", 1)[1]
        if not any(i["id"] == key for i in graph["material"]["images"]):
            raise ValueError("Unknown material image: " + key)
        n = D.add_node(graph, "vec4", position)
        n.update(
            op="image",
            title="Sample / " + key,
            image=key,
            inputs=[None],
            input_ports=[D.port("UV", "vec2", "input.uv")],
        )
        n.pop("value")
        return n
    n = D.add_node(graph, operation, position)
    if n["op"] == "call" and operation in graph["library"]:
        n["title"] = graph["library"][operation].get("meta", {}).get("title", operation)
    return n


def new():
    graph = D.parse_usl(
        HEADER.format(resources="", imports="")
        + "\ndef frag(input: Pixel) -> vec4:\n    return vec4(1.0)\n"
    )
    graph["functions"] = [f for f in graph["functions"] if f["name"] == "frag"]
    fn = D.function(graph)
    fn["nodes"] = []
    fn["sequence"] = []
    graph["material"] = {
        "document_path": str(ROOT / "res/materials/Untitled.material"),
        "meta": {
            "name": "Untitled material",
            "domain": "unlit",
            "description": "",
            "source_policy": "expressions-and-calls; preserve-control-flow-source",
            "schema": 1,
        },
        "images": [],
        "inputs": [],
        "usl": [],
    }
    from builtin_nodes import builtin_directory
    add_library(graph, builtin_directory() / "material.usl")
    add_library(graph, builtin_directory() / "outputs.usl")
    image = add_image(graph, ROOT / "res/textures/reference.png", False)
    uv = add_node(graph, "UV", (0, 20))
    tex = add_node(graph, "Image:" + image["id"], (300, 20))
    tint = add_node(graph, "vec4", (300, 350))
    tint["value"] = "vec4(1.0, 0.65, 0.2, 1.0)"
    mix = add_node(graph, "tint_color_node", (600, 20))
    out = {
        "id": "material_output",
        "op": "return",
        "title": "Material Output",
        "type": "void",
        "inputs": [[mix["id"], "value"]],
        "input_ports": [D.port("Color", "vec4", "vec4(0.0)")],
        "outputs": [],
        "position": [930, 20],
    }
    fn["nodes"].append(out)
    fn["sequence"] = [out["id"]]
    D.connect(graph, uv["id"], tex["id"], 0)
    D.connect(graph, tex["id"], mix["id"], 0)
    D.connect(graph, tint["id"], mix["id"], 1)
    return graph


def compile_header(graph):
    m = graph["material"]
    validate_inputs(graph)
    seen = set()
    lines = []
    numeric = [i for i in material_inputs(graph) if i["type"] != "texture2D"]
    geometry = requires_geometry(graph)
    limit = 12 if geometry else 13 if numeric else 14
    if len(m["images"]) > limit:
        raise ValueError(
            f"Too many material images (maximum {limit} for this interface)"
        )
    for slot, image in enumerate(m["images"], 1):
        key = image["id"]
        if key in seen or identifier(key) != key:
            raise ValueError("Image IDs must be unique identifiers")
        seen.add(key)
        lines.append(f"texture2D {image_symbol(key)}(binding={slot})")
    if seen:
        lines.append("sampler materialSampler(binding=15)")
    if numeric:
        lines.append(
            "uniform MaterialInputs(binding=14):\n"
            + "\n".join(
                "    p_"
                + i["id"]
                + ": "
                + (
                    "ivec4"
                    if i["type"] == "int"
                    else "uvec4" if i["type"] == "uint" else "vec4"
                )
                for i in numeric
            )
        )
    if geometry:
        lines.append("uniform MaterialScene(binding=13):\n    eye: vec4")
    for fn in graph["functions"]:
        for n in fn["nodes"]:
            if n["op"] == "image" and n["image"] not in seen:
                raise ValueError("Missing image dependency: " + n["image"])
            if (
                n["op"] == "material_input"
                and find_input(graph, n["input"])["type"] != n["type"]
            ):
                raise ValueError(
                    "Input type changed; repair the input node: " + n["input"]
                )
            if (
                n["op"] == "call"
                and n["function"] in graph.get("library", {})
                and not Path(graph["library"][n["function"]]["path"]).is_file()
            ):
                raise ValueError("Missing USL dependency for " + n["function"])
    imports = [
        'import "' + resolve(graph, d["path"]).as_posix() + '"' for d in m["usl"]
    ]
    meta = {k: v for k, v in m["meta"].items() if k != "dependency_hashes"}
    header = HEADER
    if geometry:
        header = header.replace(
            "    color: vec4 @location(2)",
            "    color: vec4 @location(2)\n    normal: vec3 @location(3)",
        )
        header = header.replace(
            "    color: vec4 @location(1)",
            "    color: vec4 @location(1)\n    normal: vec3 @location(2)\n    worldPosition: vec3 @location(3)",
        )
        header = header.replace(
            "    result.color = input.color * Draw.tint",
            "    result.color = input.color * Draw.tint\n    result.normal = input.normal\n    result.worldPosition = input.position",
        )
    return (
        "# ignis-material "
        + json.dumps(meta, separators=(",", ":"))
        + "\n"
        + header.format(resources="\n".join(lines), imports="\n".join(imports))
    )


def validate(graph, files=False):
    D.validate(graph)
    outputs = output_nodes(graph)
    if not outputs or sum(n["id"] in D.function(graph, "frag")["sequence"] for n in outputs) != 1:
        raise ValueError("A material needs exactly one active surface output")
    if graph["material"]["meta"].get("domain") not in ("unlit", "pbr"):
        raise ValueError("Unsupported material domain")
    compile_header(graph)
    if files:
        for image in graph["material"]["images"]:
            if image.get("color_space") not in ("srgb", "linear"):
                raise ValueError("Unknown image color space")
            if not resolve(graph, image["path"]).is_file():
                raise ValueError(
                    "Missing material image: " + str(resolve(graph, image["path"]))
                )
        refresh_library(graph)


def save(graph, path):
    path = Path(path).resolve()
    state = copy.deepcopy(graph)
    m = state["material"]
    for entry in m["images"] + m["usl"]:
        entry["path"] = relative(resolve(graph, entry["path"]), path.parent)
    m["document_path"] = str(path)
    validate(state)
    # Dependency source is owned by USL files, never duplicated into a material.
    document = {
        "format": FORMAT,
        "version": 1,
        "meta": m["meta"],
        "images": m["images"],
        "inputs": m.get("inputs", []),
        "usl": m["usl"],
        "graph": {
            k: v
            for k, v in state.items()
            if k
            not in (
                "material",
                "library",
                "library_files",
                "header",
                "source_path",
                "dependency_errors",
            )
        },
    }
    document["meta"].pop("dependency_hashes", None)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(
        json.dumps(document, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    temp.replace(path)
    graph["material"] = m


def load(path):
    path = Path(path).resolve()
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if data.get("format") != FORMAT or data.get("version") != 1:
        raise ValueError("Expected ignis.material version 1")
    graph = data["graph"]
    graph["material"] = {
        "document_path": str(path),
        "meta": data["meta"],
        "images": data["images"],
        "inputs": data.get("inputs", []),
        "usl": data["usl"],
    }
    graph["header"] = ""
    graph["source_path"] = ""
    try:
        refresh_library(graph)
        if not output_definitions(graph):
            add_library(graph, ROOT / "res/usl/nodes/outputs.usl")
    except (ValueError, OSError) as error:
        # Keep the graph editable so missing paths/signature changes can be repaired.
        graph.setdefault("library", {})
        graph["dependency_errors"] = [str(error)]
    validate(graph)
    return graph


def asset_manifest(graph):
    validate(graph, files=True)
    return {
        "format": "ignis.preview",
        "version": 1,
        "images": [
            {
                "binding": i,
                "path": str(resolve(graph, image["path"])),
                "srgb": image["color_space"] == "srgb",
            }
            for i, image in enumerate(graph["material"]["images"], 1)
        ],
    }


def requires_geometry(graph):
    return is_pbr(graph) or any(
        graph.get("library", {}).get(n.get("function"), {}).get("meta", {}).get("geometry", False)
        for fn in graph["functions"] for n in fn["nodes"]
    )


def preview_source(graph, lit=True):
    """Add preview-only normals and lighting; the saved/exported material remains unchanged."""
    source = D.emit(graph)[0]
    if is_pbr(graph):
        return source
    geometry = requires_geometry(graph)
    if not geometry:
        source = _preview_normals(source)
    helper = "ignis_preview_color"
    names = set(graph.get("library", {})) | {f["name"] for f in graph["functions"]}
    while helper in names:
        helper += "_"
    source = source.replace("def frag(", "def " + helper + "(", 1)
    source += "\ndef frag(input: Pixel) -> vec4:\n    base = " + helper + "(input)\n"
    if lit:
        normal = "input.normal" if geometry else "input.previewNormal"
        source += "    normal = normalize(" + normal + ")\n    key = max(dot(normal, normalize(vec3(-0.45, 0.7, 0.9))), 0.0)\n    fill = max(dot(normal, normalize(vec3(0.65, 0.2, -0.6))), 0.0)\n    light = 0.24 + 0.68 * key + 0.22 * fill\n    return vec4(base.rgb * light, base.a)\n"
    else:
        source += "    return base\n"
    return source


def _preview_normals(source):
    source = source.replace(
        "    color: vec4 @location(2)",
        "    color: vec4 @location(2)\n    previewNormal: vec3 @location(3)",
        1,
    )
    source = source.replace(
        "    color: vec4 @location(1)",
        "    color: vec4 @location(1)\n    previewNormal: vec3 @location(2)",
        1,
    )
    source = source.replace(
        "    result.color = input.color * Draw.tint",
        "    result.color = input.color * Draw.tint\n    result.previewNormal = input.previewNormal",
        1,
    )
    return source
