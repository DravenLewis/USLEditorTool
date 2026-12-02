"""Round-trip visual node definitions into ordinary USL modules."""

import ast
import copy
import hashlib
import json
import keyword
from pathlib import Path
import re
import uuid

import graph_document as D
import material_document as M

TYPES = tuple(dict.fromkeys((*D.TYPES, "sampler", "texture2D")))


def body_hash(function):
    return hashlib.sha256(ast.dump(function, include_attributes=False).encode()).hexdigest()


def identifier(value):
    if not re.fullmatch(r"[A-Za-z_]\w*", value, re.ASCII) or keyword.iskeyword(value) or value in {"module", "shader", "uniform", "texture2D", "sampler"}:
        raise ValueError("Use a unique identifier containing letters, digits and underscores: " + value)
    return value


def new_port(name, kind="float", label=None, **extra):
    return dict(id=uuid.uuid4().hex, name=name, type=kind, label=label or name.replace("_", " ").title(), **extra)


def new_definition(name):
    function = re.sub(r"[^A-Za-z0-9_]", "_", name.strip()).strip("_") or "custom_node"
    if function[0].isdigit():
        function = "node_" + function
    return dict(function=function, title=name, category="Color", description="", inputs=[
        new_port("color", "vec4", "Color", default="vec4(1.0)"),
        new_port("amount", "float", "Strength", default="1.0"),
    ], outputs=[new_port("value", "vec4", "Result", expression="color * amount")], calls=[],
        meta={"style": {"color": "#9581bd", "width": 300, "preview_size": 128, "subtitle": ""},
              "preview": {"mode": "color", "output": "value"}}, implementation=None)


def function_range(source, function):
    lines = source.splitlines(keepends=True)
    start = next((i for i, line in enumerate(lines) if re.match(r"^def\s+" + re.escape(function) + r"\s*\(", line)), None)
    if start is None:
        raise ValueError("Function not found: " + function)
    end = start + 1
    balance = lines[start].count("(") - lines[start].count(")")
    while end < len(lines):
        line = lines[end]
        if line.strip() and not line.startswith((" ", "\t")) and balance <= 0:
            break
        balance += line.count("(") - line.count(")")
        end += 1
    return lines, start, end


def load_definition(source, path, function):
    # Read the buffer itself; do not discard unsaved source changes in an open tab.
    header, functions = D.split_module(source)
    parsed = next((item for item in functions if item[0].name == function), None)
    if parsed is None:
        raise ValueError("Function not found: " + function)
    fn = parsed[0]
    lines, start, end = function_range(source, function)
    meta, color = {}, None
    index = start - 1
    while index >= 0 and (not lines[index].strip() or lines[index].lstrip().startswith("#")):
        line = lines[index].strip()
        if line.startswith("# @node "):
            meta = json.loads(line[8:])
        elif line.startswith("# @color "):
            color = line[9:].strip()
        index -= 1
    meta = copy.deepcopy(meta)
    if color:
        meta.setdefault("style", {})["color"] = color
    saved = meta.pop("designer", {})
    handwritten = bool(saved.get("body_hash") and saved["body_hash"] != body_hash(fn))
    ids_in = {p["name"]: p["id"] for p in saved.get("inputs", [])}
    ids_out = {p["name"]: p["id"] for p in saved.get("outputs", [])}
    defaults = meta.get("defaults", {})
    inputs = [dict(new_port(p.arg, D.annotation(p.annotation), meta.get("inputs", {}).get(p.arg),
                            default=defaults.get(p.arg, D.default_value(D.annotation(p.annotation)))),
                   id=ids_in.get(p.arg, p.arg)) for p in fn.args.args]
    result = D.annotation(fn.returns)
    structs, _ = D.header_types(header)
    ports = list(structs[result].items()) if result in structs else ([] if result == "void" else [("value", result)])
    expressions = {p["name"]: p.get("expression", "") for p in saved.get("outputs", [])}
    implementation = saved.get("implementation")
    if not saved or handwritten:
        # The original body keeps its own parameter names and return structure.
        # A wrapper adapts its results to the newly configured public interface.
        implementation = {"function": "ignis_impl_" + function, "inputs": copy.deepcopy(inputs),
                          "return_type": result, "outputs": [dict(name=n, type=t) for n, t in ports]}
        while re.search(r"^def\s+" + re.escape(implementation["function"]) + r"\s*\(", source, re.M):
            implementation["function"] += "_original"
        if result == "IgnisNode_" + function + "_Outputs":
            implementation["copy_result"] = dict(old=result, new=implementation["function"] + "_Result", fields=structs[result])
        expressions = {}
    outputs = [dict(new_port(n, t, meta.get("outputs", {}).get(n),
                            expression=expressions.get(n, "implementation." + n if result in structs else "implementation")),
                    id=ids_out.get(n, n)) for n, t in ports]
    return dict(function=function, title=meta.get("title", function), category=meta.get("category", "Custom"),
                description=meta.get("description", ""), inputs=inputs, outputs=outputs,
                calls=[] if handwritten else copy.deepcopy(saved.get("calls", [])), meta=meta, implementation=implementation)


def resolve_call(call, path):
    dependency = Path(call["path"])
    if not dependency.is_absolute():
        dependency = Path(path).parent / dependency
    dependency = dependency.resolve()
    if dependency == Path(path).resolve():
        raise ValueError("A node cannot contain itself or another function from its own module")
    library = M.read_library(dependency)
    sig = library.get(call["function"])
    if sig is None:
        raise ValueError("Nested node is missing: " + call["function"])
    dependencies = set()
    M.read_library(dependency, dependencies=dependencies)
    if str(Path(path).resolve()) in dependencies:
        raise ValueError("Nested nodes cannot create a circular module dependency")
    return dependency, sig


def expression(value, label):
    if not isinstance(value, str) or not value.strip() or "\n" in value or "\r" in value:
        raise ValueError("Choose a value for " + label)
    try:
        ast.parse(value, mode="eval")
    except SyntaxError as error:
        raise ValueError(label + ": " + error.msg) from error
    return value.strip()


def rename_expression(value, names):
    if not value or not names:
        return value
    class Rename(ast.NodeTransformer):
        def visit_Name(self, node):
            return ast.copy_location(ast.Name(id=names.get(node.id, node.id), ctx=node.ctx), node)
    try:
        return ast.unparse(Rename().visit(ast.parse(value, mode="eval")).body)
    except SyntaxError:
        return value


def remap_call_expression(value, alias, previous, current):
    if not value or not previous:
        return value
    by_id = {p["id"]: p for p in current}
    fields = {p.get("field"): by_id[p["id"]] for p in previous if p["id"] in by_id}
    def reference(port):
        base = ast.Name(id=alias, ctx=ast.Load())
        return ast.Attribute(value=base, attr=port["field"], ctx=ast.Load()) if port.get("field") else base
    class Remap(ast.NodeTransformer):
        def visit_Attribute(self, node):
            if isinstance(node.value, ast.Name) and node.value.id == alias and node.attr in fields:
                return ast.copy_location(reference(fields[node.attr]), node)
            return self.generic_visit(node)
        def visit_Name(self, node):
            if node.id == alias and None in fields:
                return ast.copy_location(reference(fields[None]), node)
            return node
    try:
        return ast.unparse(Remap().visit(ast.parse(value, mode="eval")).body)
    except SyntaxError:
        return value


def generate(definition, source, path):
    model = copy.deepcopy(definition)
    if source:
        previous = load_definition(source, path, model["function"])
        old_names = {p["id"]: p["name"] for p in previous["inputs"] + previous["calls"]}
        renames = {old_names[p["id"]]: p["name"] for p in model["inputs"] + model["calls"] if p["id"] in old_names and old_names[p["id"]] != p["name"]}
        for port in model["outputs"]:
            port["expression"] = rename_expression(port["expression"], renames)
        for call in model["calls"]:
            call["arguments"] = {key: rename_expression(value, renames) for key, value in call["arguments"].items()}
    name = identifier(model["function"])
    if name in TYPES:
        raise ValueError("The function name must be different from a USL type")
    if not model["title"].strip():
        raise ValueError("Give the node a display name")
    names = set()
    for p in model["inputs"]:
        identifier(p["name"])
        if p["name"] in names or p["name"] in ("implementation", "node_result"):
            raise ValueError("Duplicate or reserved input: " + p["name"])
        names.add(p["name"])
        if p.get("default") is not None:
            expression(p["default"], p["label"] + " default")
    out_names = set()
    for p in model["outputs"]:
        identifier(p["name"])
        if p["name"] in out_names:
            raise ValueError("Duplicate output: " + p["name"])
        out_names.add(p["name"])
        expression(p["expression"], p["label"])
    body, imports = [], []
    impl = model.get("implementation")
    if impl:
        args = []
        for old in impl["inputs"]:
            current = next((p for p in model["inputs"] if p["id"] == old["id"]), None)
            if current:
                value = current["name"]
                if current["type"] != old["type"]:
                    value = old["type"] + "(" + value + ")"
            else:
                value = old.get("default") or D.default_value(old["type"])
                if value is None:
                    raise ValueError("The original implementation still requires input " + old["label"])
            args.append(value)
        call = impl["function"] + "(" + ", ".join(args) + ")"
        body.append(("implementation = " if impl["return_type"] != "void" else "") + call)
        names.add("implementation")
    for call in model["calls"]:
        alias = identifier(call["name"])
        if alias in names or alias in ("implementation", "node_result"):
            raise ValueError("Nested node names must be unique: " + alias)
        names.add(alias)
        dependency, sig = resolve_call(call, path)
        imports.append(dependency)
        output_ids = {p["name"]: p["id"] for p in sig.get("meta", {}).get("designer", {}).get("outputs", [])}
        call_outputs = [dict(p, id=output_ids.get(p["name"], p["name"])) for p in sig["outputs"]]
        for port in model["outputs"]:
            port["expression"] = remap_call_expression(port["expression"], alias, call.get("outputs"), call_outputs)
        for consumer in model["calls"]:
            consumer["arguments"] = {key: remap_call_expression(value, alias, call.get("outputs"), call_outputs) for key, value in consumer["arguments"].items()}
        call["outputs"] = call_outputs
        args = []
        port_ids = {p["name"]: p["id"] for p in sig.get("meta", {}).get("designer", {}).get("inputs", [])}
        for p in sig["params"]:
            key = port_ids.get(p["name"], p["name"])
            value = call["arguments"].get(key, p.get("default") or D.default_value(p["type"]))
            args.append(expression(value, alias + " / " + p.get("label", p["name"])))
            call["arguments"][key] = value
        body.append((alias + " = " if sig["return_type"] != "void" else "") + call["function"] + "(" + ", ".join(args) + ")")
        call["path"] = M.relative(dependency, Path(path).parent)

    outputs = model["outputs"]
    structured = len(outputs) > 1 or len(outputs) == 1 and outputs[0]["name"] != "value"
    result = "IgnisNode_" + name + "_Outputs" if structured else outputs[0]["type"] if outputs else "void"
    if model["meta"].get("output") and (structured or result != "vec4"):
        raise ValueError("A surface output needs one vec4 output named value")
    if structured:
        body.append("node_result = " + result + "()")
        body.extend("node_result." + p["name"] + " = " + p["expression"] for p in outputs)
        body.append("return node_result")
    else:
        body.append("return" + (" " + outputs[0]["expression"] if outputs else ""))
    meta = copy.deepcopy(model["meta"])
    meta.update(title=model["title"], category=model["category"], description=model["description"],
                inputs={p["name"]: p["label"] for p in model["inputs"]}, outputs={p["name"]: p["label"] for p in outputs},
                defaults={p["name"]: p.get("default") for p in model["inputs"]},
                designer=dict(version=1, inputs=[{k: p[k] for k in ("id", "name")} for p in model["inputs"]],
                              outputs=[{k: p[k] for k in ("id", "name", "expression")} for p in outputs],
                              calls=model["calls"], implementation=impl))
    if not outputs:
        meta["preview"] = "off"
    elif isinstance(meta.get("preview"), dict) and meta["preview"].get("output") not in out_names:
        meta["preview"]["output"] = outputs[0]["name"]
    from node_metadata import interface
    interface(meta, [D.port(p["name"], p["type"], p.get("default")) for p in model["inputs"]], result,
              {result: {p["name"]: p["type"] for p in outputs}} if structured else {})
    function_source = "def " + name + "(" + ", ".join(p["name"] + ": " + p["type"] for p in model["inputs"]) + ") -> " + result + ":\n"
    function_source += "".join("    " + line + "\n" for line in body)
    meta["designer"]["body_hash"] = body_hash(ast.parse(function_source).body[0])
    generated = "# @node " + json.dumps(meta, separators=(",", ":")) + "\n" + function_source

    if source:
        lines, start, end = function_range(source, name)
        helper = ""
        if impl and not re.search(r"^def\s+" + re.escape(impl["function"]) + r"\s*\(", source, re.M):
            helper = re.sub(r"^(def\s+)" + re.escape(name) + r"(?=\s*\()", lambda m: m[1] + impl["function"], "".join(lines[start:end])) + "\n"
            if impl.get("copy_result"):
                clone = impl["copy_result"]
                helper = re.sub(r"\b" + re.escape(clone["old"]) + r"\b", clone["new"], helper)
                helper = "class " + clone["new"] + ":\n" + "".join("    " + n + ": " + t + "\n" for n, t in clone["fields"].items()) + "\n" + helper
        # Replace only this function's directives; retain ordinary documentation.
        prefix = start
        while prefix and (not lines[prefix - 1].strip() or lines[prefix - 1].lstrip().startswith("#")):
            prefix -= 1
        comments = [line for line in lines[prefix:start] if not line.strip().startswith(("# @node ", "# @color "))]
        source = "".join(lines[:prefix] + comments) + helper + generated + "\n" + "".join(lines[end:])
    else:
        source = "module Custom_" + name + "\n\n" + generated
    # Only the designer's private result structure is regenerated.
    class_name = "IgnisNode_" + name + "_Outputs"
    source = re.sub(r"^class " + re.escape(class_name) + r":\n(?:[ \t]+[^\n]*\n|\n)*", "", source, flags=re.M)
    additions = []
    for dependency in dict.fromkeys(imports):
        existing = [D.resolve_import(m[1], path) for m in re.finditer(r"^import\s+(.+?)\s*$", source, re.M)]
        if dependency not in existing:
            additions.append('import "' + M.relative(dependency, Path(path).parent) + '"\n')
    if structured:
        additions.append("class " + class_name + ":\n" + "".join("    " + p["name"] + ": " + p["type"] + "\n" for p in outputs) + "\n")
    lines = source.splitlines(keepends=True)
    position = 1 if lines and re.match(r"^(module|shader)\b", lines[0]) else 0
    source = "".join(lines[:position]).rstrip("\n") + "\n\n" + "".join(additions) + "".join(lines[position:]).lstrip("\n")
    return source


def migrate_instances(graph, path, before, after):
    """Retain compatible sockets by stable ID, including renamed public ports."""
    old_in = {p["name"]: p for p in before["inputs"]}
    old_out = {p["name"]: p for p in before["outputs"]}
    new_out = {p["id"]: p for p in after["outputs"]}
    target = Path(path).resolve()
    changed, disconnected = 0, 0
    sig = M.read_library(target)[after["function"]]
    for fn in graph["functions"]:
        affected = set()
        for node in fn["nodes"]:
            previous = graph.get("library", {}).get(node.get("function"), {})
            if node.get("function") != before["function"] or Path(previous.get("path", ".")).resolve() != target:
                continue
            affected.add(node["id"])
            by_id = {old_in[p["name"]]["id"]: (p, ref) for p, ref in zip(node["input_ports"], node["inputs"]) if p["name"] in old_in}
            ports, refs = [], []
            for declared, model in zip(sig["params"], after["inputs"]):
                port, ref = copy.deepcopy(declared), None
                old = by_id.get(model["id"])
                if old and old[0]["type"] == model["type"]:
                    ref = old[1]
                    if old[0].get("default") != next((p.get("default") for p in before["inputs"] if p["id"] == model["id"]), None):
                        if "default" in old[0]:
                            port["default"] = old[0]["default"]
                ports.append(port)
                refs.append(ref)
            disconnected += sum(bool(ref) for p, ref in zip(node["input_ports"], node["inputs"])) - sum(bool(ref) for ref in refs)
            node.update(input_ports=ports, inputs=refs, title=after["title"], function=after["function"])
            if node["op"] == "call":
                node.update(type=sig["return_type"], outputs=copy.deepcopy(sig["outputs"]))
            changed += 1
        for node in fn["nodes"]:
            for index, ref in enumerate(node["inputs"]):
                if not ref or ref[0] not in affected:
                    continue
                old = old_out.get(ref[1])
                new = new_out.get(old["id"]) if old else None
                if new and new["type"] == old["type"]:
                    ref[1] = new["name"]
                elif ref[1] not in {p["name"] for p in sig["outputs"]} or old:
                    node["inputs"][index] = None
                    disconnected += 1
    if "material" in graph:
        M.refresh_library(graph)
    return changed, disconnected
