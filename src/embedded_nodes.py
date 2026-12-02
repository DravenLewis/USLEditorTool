"""Expose native graph operations as ordinary, editable USL functions."""

import copy
import hashlib
import json
from pathlib import Path
import re

import graph_document as D
import material_document as M


def expose_source(graph, node, directory):
    D.ensure_vector_ports(node)
    ports = copy.deepcopy(node["input_ports"])
    refs = copy.deepcopy(node["inputs"])
    op = node["op"]
    kind = node["type"]
    if op == "literal" and not ports:
        ports = [D.port("value", kind, node["value"])]
        refs = [None]
    elif op in ("reference", "material_input"):
        value = M.input_expression(graph, node["input"]) if op == "material_input" else node.get("expression", node.get("name"))
        ports, refs = [D.port("value", kind, value)], [None]
    elif op == "image":
        ports.insert(0, D.port("texture", "texture2D", M.image_symbol(node["image"])))
        refs.insert(0, None)
        ports.insert(1, D.port("sampler_state", "sampler", "materialSampler"))
        refs.insert(1, None)
    elif op == "sample_texture":
        ports.insert(1, D.port("sampler_state", "sampler", "materialSampler"))
        refs.insert(1, None)

    # Identifiers belong to USL; display labels can retain spaces and capitalization.
    labels = {}
    for index, port in enumerate(ports):
        label = port.get("label", port["name"])
        port["name"] = "p_" + str(index)
        labels[port["name"]] = label
    args = [p["name"] for p in ports]
    if op == "literal":
        expression = kind + "(" + ", ".join(args) + ")" if kind in ("vec2", "vec3", "vec4") else args[0]
    elif op in ("reference", "material_input", "reroute", "assign"):
        expression = args[0]
    elif op == "binary":
        expression = f"({args[0]} {node['operator']} {args[1]})"
    elif op == "unary":
        expression = f"({node['operator']}{args[0]})"
    elif op in ("image", "sample_texture"):
        expression = "sample(" + ", ".join(args) + ")"
    elif op == "call":
        expression = node["function"] + "(" + ", ".join(args) + ")"
    elif op == "member":
        expression = args[0] + "." + node["member"]
    elif op == "index":
        expression = args[0] + "[" + args[1] + "]"
    elif op == "expression":
        expression = node["expression"]
        for variable, value in zip(node["variables"], args):
            expression = re.sub(r"\b" + re.escape(variable) + r"\b", value, expression)
    else:
        raise ValueError("This node has no standalone expression to expose")

    shape = [kind, [(p["name"], p["type"]) for p in ports], expression, node["outputs"]]
    suffix = hashlib.sha256(json.dumps(shape, sort_keys=True).encode()).hexdigest()[:12]
    name = "embedded_" + re.sub(r"\W+", "_", node["title"].lower()) + "_" + suffix
    path = Path(directory) / "embedded" / (name + ".usl")
    category = ("Values" if op == "literal" else "Textures" if op in ("image", "sample_texture") or node.get("function") in ("sample", "sampleLevel")
                else "Inputs" if op in ("reference", "material_input", "parameter", "member") else "Math")
    meta = {"title": node["title"], "category": category, "embedded": True,
            "inputs": labels,
            "defaults": {p["name"]: p["default"] for p in ports if "default" in p}}
    if any(p.get("field") in "xyzw" for p in node["outputs"] if p.get("field")):
        meta["components"] = True
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("module Embedded_" + suffix + "\n\n"
                        "# Editable USL implementation of an embedded graph operation.\n"
                        "# Changes apply to every node using this function.\n"
                        "# @node " + json.dumps(meta, separators=(",", ":")) + "\n"
                        "def " + name + "(" + ", ".join(p["name"] + ": " + p["type"] for p in ports) + ") -> " + kind + ":\n"
                        "    return " + expression + "\n", encoding="utf-8")
    if "material" in graph:
        M.add_library(graph, path)
    else:
        graph["header"] += '\nimport "' + path.resolve().as_posix() + '"\n'
        graph.setdefault("library", {}).update(M.read_library(path))
    sig = graph["library"][name]
    if [(p["name"], p["type"]) for p in sig["params"]] != [(p["name"], p["type"]) for p in ports]:
        raise ValueError("The edited embedded function has a different signature; keep its input and output types")
    node.update(op="call", function=name, input_ports=ports, inputs=refs,
                outputs=copy.deepcopy(sig["outputs"]))
    return path
