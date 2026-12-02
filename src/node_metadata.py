"""Validated declarative node presentation; USL signatures remain the source of port types."""

import copy
import re
import graph_document as D


def interface(metadata, params, return_type, structs):
    if "geometry" in metadata and type(metadata["geometry"]) is not bool:
        raise ValueError("Node geometry must be a boolean")
    for key in ("title", "category", "description"):
        if key in metadata and not isinstance(metadata[key], str):
            raise ValueError("Node " + key + " must be text")
    inputs = copy.deepcopy(params)
    fields = structs.get(return_type)
    outputs = (
        [dict(D.port(name, kind), field=name) for name, kind in fields.items()]
        if fields is not None
        else [D.port("value", return_type)] if return_type != "void" else []
    )
    if metadata.get("components") and return_type in ("vec2", "vec3", "vec4"):
        outputs.extend(dict(D.port(axis, "float"), field=axis) for axis in "xyzw"[:int(return_type[-1])])
    for key, ports in (("inputs", inputs), ("outputs", outputs)):
        labels = metadata.get(key, {})
        if not isinstance(labels, dict) or set(labels) - {p["name"] for p in ports}:
            raise ValueError("Node " + key + " labels must refer to declared ports")
        for port in ports:
            if port["name"] in labels:
                label = labels[port["name"]]
                if not isinstance(label, str) or not label.strip() or len(label) > 120:
                    raise ValueError(
                        "Port labels must be nonempty text (up to 120 characters)"
                    )
                port["label"] = label
    style = metadata.get("style", {})
    if not isinstance(style, dict) or set(style) - {
        "color",
        "width",
        "preview_size",
        "subtitle",
    }:
        raise ValueError("Unknown node style option")
    if "color" in style and (
        not isinstance(style["color"], str)
        or not re.fullmatch(r"#[0-9a-fA-F]{6}", style["color"])
    ):
        raise ValueError("Node style color must be #RRGGBB")
    for key, low, high in (("width", 220, 480), ("preview_size", 64, 256)):
        if key in style and (
            type(style[key]) is not int or not low <= style[key] <= high
        ):
            raise ValueError(
                f"Node style {key} must be an integer from {low} to {high}"
            )
    if "subtitle" in style and not isinstance(style["subtitle"], str):
        raise ValueError("Node subtitle must be text")
    return inputs, outputs
