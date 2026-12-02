"""Typed USL graph documents. Parsing never executes source; compilation remains uslc's job."""

import ast
import base64
import copy
import hashlib
import json
import math
from pathlib import Path
import re
import textwrap
import zlib

MAX_NODES = 4096
MARKER = "# ignis-graph-v2 "
TYPES = (
    "bool",
    "int",
    "uint",
    "float",
    "vec2",
    "vec3",
    "vec4",
    "mat3",
    "mat4",
    "ivec2",
    "ivec3",
    "ivec4",
    "uvec2",
    "uvec3",
    "uvec4",
)
BINARY = {
    ast.Add: "+",
    ast.Sub: "-",
    ast.Mult: "*",
    ast.Div: "/",
    ast.MatMult: "@",
    ast.Mod: "%",
    ast.Pow: "**",
    ast.BitAnd: "&",
    ast.BitOr: "|",
    ast.BitXor: "^",
    ast.LShift: "<<",
    ast.RShift: ">>",
}
BUILTINS = {
    "add": ("+", ["A", "B"], "vec4"),
    "subtract": ("-", ["A", "B"], "vec4"),
    "multiply": ("*", ["A", "B"], "vec4"),
    "divide": ("/", ["A", "B"], "vec4"),
    "mix": ("mix", ["A", "B", "Amount"], "vec4"),
    "clamp": ("clamp", ["Value", "Min", "Max"], "float"),
    "min": ("min", ["A", "B"], "float"),
    "max": ("max", ["A", "B"], "float"),
    "pow": ("pow", ["Value", "Power"], "float"),
    "sin": ("sin", ["Value"], "float"),
    "cos": ("cos", ["Value"], "float"),
    "fract": ("fract", ["Value"], "float"),
    "abs": ("abs", ["Value"], "float"),
    "normalize": ("normalize", ["Vector"], "vec3"),
    "length": ("length", ["Vector"], "float"),
    "dot": ("dot", ["A", "B"], "float"),
    "cross": ("cross", ["A", "B"], "vec3"),
    "smoothstep": ("smoothstep", ["Edge 0", "Edge 1", "Value"], "float"),
    "sample": ("sample", ["Texture", "Sampler", "UV"], "vec4"),
    "sampleLevel": ("sampleLevel", ["Texture", "Sampler", "UV", "LOD"], "vec4"),
    "reroute": ("", ["Value"], "vec4"),
}


def port(name, kind="float", default=None):
    p = {"name": name, "type": kind}
    if default is not None:
        p["default"] = default
    return p


def default_value(kind):
    if kind == "bool":
        return "False"
    if kind in ("int", "uint"):
        return "0"
    if kind == "float":
        return "0.0"
    if kind in TYPES:
        return kind + "(0.0)"
    return None


def annotation(value):
    if value is None:
        return "void"
    if isinstance(value, ast.BinOp) and isinstance(value.op, ast.MatMult):
        return annotation(value.left)
    return ast.unparse(value)


def source_segment(source, node):
    lines = source.splitlines()
    return textwrap.dedent("\n".join(lines[node.lineno - 1 : node.end_lineno]))


def split_module(source):
    """Preserve module declarations and decorators; isolate Python-compatible USL function syntax."""
    lines = source.splitlines()
    starts = []
    for i, line in enumerate(lines):
        if re.match(r"^def\s+\w+\s*\(", line):
            start = i
            while start and (
                lines[start - 1].startswith("@") or not lines[start - 1].strip()
            ):
                start -= 1
            starts.append((start, i))
    functions = []
    header = []
    cursor = 0
    for start, definition in starts:
        header.extend(lines[cursor:start])
        end = definition + 1
        balance = lines[definition].count("(") - lines[definition].count(")")
        while end < len(lines):
            line = lines[end]
            if line.strip() and not line.startswith((" ", "\t")) and balance <= 0:
                break
            balance += line.count("(") - line.count(")")
            end += 1
        block = "\n".join(lines[start:end]).strip()
        try:
            parsed = ast.parse(block)
        except SyntaxError as error:
            raise ValueError(
                f"USL function at line {start+error.lineno}: {error.msg}"
            ) from error
        fn = next((n for n in parsed.body if isinstance(n, ast.FunctionDef)), None)
        if fn is None:
            raise ValueError("Expected a USL function")
        functions.append((fn, block, start + 1))
        cursor = end
    header.extend(lines[cursor:])
    if not functions:
        raise ValueError(
            "No Python-style USL functions found. This editor requires def-style USL."
        )
    return "\n".join(header).strip() + "\n", functions


def header_types(header):
    structs = {}
    resources = {}
    current = None
    for line in header.splitlines():
        match = re.match(r"^(?:class|uniform)\s+(\w+)", line)
        if match:
            current = match[1]
            structs[current] = {}
            continue
        field = re.match(r"\s+(\w+)\s*:\s*([\w\[\]]+)", line)
        if field and current:
            structs[current][field[1]] = field[2]
            continue
        if line.strip() and not line.startswith(" "):
            current = None
        match = re.match(r"(texture2D|sampler|(?:rw)?storage<[^>]+>)\s+(\w+)", line)
        if match:
            resources[match[2]] = match[1]
    return structs, resources


def resolve_import(request, origin):
    request = request.strip().strip("\"'")
    relative = (
        request
        if "/" in request or request.endswith(".usl")
        else request.replace(".", "/") + ".usl"
    )
    candidate = Path(relative)
    if not candidate.is_absolute():
        candidate = Path(origin).parent / candidate
    return candidate.resolve()


def parse_usl(source, path=None, use_metadata=True):
    if len(source) > 8 * 1024 * 1024:
        raise ValueError("USL document exceeds 8 MiB")
    if use_metadata:
        for line in reversed(source.splitlines()):
            if line.startswith(MARKER):
                try:
                    encoded = line[len(MARKER) :]
                    if len(encoded) > 2 * 1024 * 1024:
                        raise ValueError("Graph metadata is too large")
                    decoder = zlib.decompressobj()
                    raw = decoder.decompress(
                        base64.b64decode(encoded, validate=True), 8 * 1024 * 1024
                    )
                    if not decoder.eof or decoder.unconsumed_tail:
                        raise ValueError("Graph metadata exceeds its size limit")
                    metadata = json.loads(raw)
                    plain = (
                        "\n".join(
                            l for l in source.splitlines() if not l.startswith(MARKER)
                        ).rstrip()
                        + "\n"
                    )
                    if hashlib.sha256(plain.encode()).hexdigest() == metadata.get(
                        "sha256"
                    ):
                        graph = metadata["graph"]
                        validate(graph)
                        graph["source_path"] = str(path or graph.get("source_path", ""))
                        return graph
                except (ValueError, KeyError, zlib.error, TypeError):
                    pass
                break
    source = (
        "\n".join(l for l in source.splitlines() if not l.startswith(MARKER)) + "\n"
    )
    header, functions = split_module(source)
    structs, resources = header_types(header)
    signatures = {
        fn.name: {
            "params": [port(p.arg, annotation(p.annotation)) for p in fn.args.args],
            "return_type": annotation(fn.returns),
        }
        for fn, _, _ in functions
    }
    libraries = {}
    visited = set()

    def imports(text, origin):
        for match in re.finditer(r"^import\s+(.+?)\s*$", text, re.M):
            target = resolve_import(match[1], origin)
            if target in visited or not target.is_file():
                continue
            visited.add(target)
            content = target.read_text(encoding="utf-8")
            h, items = split_module(content)
            imports(h, target)
            extra, _ = header_types(h)
            structs.update(extra)
            for fn, block, _ in items:
                sig = {
                    "params": [
                        port(p.arg, annotation(p.annotation)) for p in fn.args.args
                    ],
                    "return_type": annotation(fn.returns),
                    "source": block,
                    "path": str(target),
                }
                signatures[fn.name] = sig
                libraries[fn.name] = sig

    if path:
        imports(header, path)
    graph = {
        "version": 2,
        "kind": "usl_graph",
        "header": header,
        "source_path": str(path or ""),
        "functions": [],
        "library": libraries,
        "active": "frag" if "frag" in signatures else functions[0][0].name,
        "comments": [],
    }
    for fn, block, start in functions:
        builder = FunctionBuilder(fn, block, structs, resources, signatures)
        result = builder.build()
        result["source_line"] = start
        graph["functions"].append(result)
    auto_layout(graph)
    validate(graph)
    return graph


class FunctionBuilder:
    def __init__(self, fn, source, structs, resources, signatures):
        self.fn, self.source, self.structs, self.resources, self.signatures = (
            fn,
            source,
            structs,
            resources,
            signatures,
        )
        self.nodes = []
        self.env = {}
        self.types = {}
        self.sequence = []

    def add(self, op, title, kind, refs=(), names=(), **extra):
        key = f"{self.fn.name}_{len(self.nodes):04d}"
        inputs = [
            port(name, self.kind(ref), default_value(self.kind(ref)))
            for name, ref in zip(names, refs)
        ]
        node = {
            "id": key,
            "op": op,
            "title": title,
            "type": kind,
            "inputs": list(refs),
            "input_ports": inputs,
            "outputs": [port("value", kind)] if kind != "void" else [],
            "position": [0, 0],
            **extra,
        }
        self.nodes.append(node)
        return [key, "value"]

    def node(self, ref):
        return next(n for n in self.nodes if n["id"] == ref[0])

    def kind(self, ref):
        if ref is None:
            return "float"
        return next(
            (p["type"] for p in self.node(ref)["outputs"] if p["name"] == ref[1]),
            "auto",
        )

    def expression(self, e):
        if isinstance(e, ast.Name):
            if e.id in self.env:
                return self.env[e.id]
            return self.add(
                "reference",
                e.id,
                self.resources.get(e.id, e.id if e.id in self.structs else "auto"),
                expression=e.id,
            )
        if isinstance(e, ast.Constant):
            kind = (
                "bool"
                if isinstance(e.value, bool)
                else "int" if isinstance(e.value, int) else "float"
            )
            return self.add("literal", kind.title(), kind, value=ast.unparse(e))
        if isinstance(e, ast.Attribute):
            ref = self.expression(e.value)
            base = self.kind(ref)
            kind = self.structs.get(base, {}).get(e.attr)
            if not kind and re.fullmatch("[xyzwrgba]{1,4}", e.attr):
                kind = "float" if len(e.attr) == 1 else "vec" + str(len(e.attr))
            return self.add(
                "member", e.attr, kind or "auto", [ref], ["Value"], member=e.attr
            )
        if isinstance(e, ast.BinOp):
            refs = [self.expression(e.left), self.expression(e.right)]
            kind = self.kind(refs[0])
            right = self.kind(refs[1])
            if kind in ("int", "uint", "float") and right not in (
                "int",
                "uint",
                "float",
            ):
                kind = right
            if kind.startswith("mat"):
                kind = right if right.startswith(("vec", "mat")) else kind
            return self.add(
                "binary",
                BINARY[type(e.op)],
                kind,
                refs,
                ["A", "B"],
                operator=BINARY[type(e.op)],
            )
        if isinstance(e, ast.Call) and isinstance(e.func, ast.Name):
            name = e.func.id
            refs = [self.expression(a) for a in e.args]
            sig = self.signatures.get(name)
            kind = (
                sig["return_type"]
                if sig
                else (
                    name
                    if name in TYPES or name in self.structs
                    else (
                        "vec4"
                        if name in ("sample", "sampleLevel")
                        else (
                            "float"
                            if name in ("dot", "length", "distance")
                            else self.kind(refs[0]) if refs else "float"
                        )
                    )
                )
            )
            names = (
                [p["name"] for p in sig["params"]]
                if sig
                else ["Arg " + str(k + 1) for k in range(len(refs))]
            )
            ref = self.add("call", name, kind, refs, names, function=name)
            if sig:
                self.node(ref)["input_ports"] = copy.deepcopy(sig["params"])
            return ref
        if isinstance(e, ast.Subscript):
            a, b = self.expression(e.value), self.expression(e.slice)
            kind = self.kind(a)
            if "[" in kind:
                kind = kind.split("[")[0]
            elif kind.startswith("mat"):
                kind = "vec" + kind[-1]
            elif kind.startswith(("vec", "ivec", "uvec")):
                kind = (
                    "float"
                    if kind.startswith("vec")
                    else "uint" if kind.startswith("uvec") else "int"
                )
            elif "storage<" in kind:
                kind = kind.split("<")[1].rstrip(">")
            return self.add("index", "Index", kind, [a, b], ["Array", "Index"])
        if isinstance(e, ast.UnaryOp):
            ref = self.expression(e.operand)
            operator = {ast.USub: "-", ast.UAdd: "+", ast.Not: "not ", ast.Invert: "~"}[
                type(e.op)
            ]
            return self.add(
                "unary", operator, self.kind(ref), [ref], ["Value"], operator=operator
            )
        # Comparisons, booleans and uncommon expressions keep their exact expression with explicit dependencies.
        names = sorted(
            {
                n.id
                for n in ast.walk(e)
                if isinstance(n, ast.Name)
                and isinstance(n.ctx, ast.Load)
                and n.id in self.env
            }
        )
        refs = [self.env[name] for name in names]
        kind = "bool" if isinstance(e, (ast.Compare, ast.BoolOp)) else "auto"
        return self.add(
            "expression",
            "Expression",
            kind,
            refs,
            names,
            expression=ast.unparse(e),
            variables=names,
        )

    def build(self):
        for p in self.fn.args.args:
            kind = annotation(p.annotation)
            ref = self.add("parameter", p.arg, kind, name=p.arg)
            self.env[p.arg] = ref
            self.types[p.arg] = kind
        for statement in self.fn.body:
            if isinstance(statement, (ast.Assign, ast.AnnAssign)) and (
                (
                    isinstance(statement, ast.Assign)
                    and len(statement.targets) == 1
                    and isinstance(statement.targets[0], ast.Name)
                )
                or isinstance(statement, ast.AnnAssign)
                and isinstance(statement.target, ast.Name)
            ):
                name = (
                    statement.targets[0].id
                    if isinstance(statement, ast.Assign)
                    else statement.target.id
                )
                value = self.expression(statement.value)
                kind = (
                    annotation(statement.annotation)
                    if isinstance(statement, ast.AnnAssign)
                    else self.kind(value)
                )
                ref = self.add("assign", name, kind, [value], ["Value"], name=name)
                self.env[name] = ref
                self.types[name] = kind
                self.sequence.append(ref[0])
            elif isinstance(statement, ast.Return):
                refs = [self.expression(statement.value)] if statement.value else []
                ref = self.add(
                    "return",
                    "Return " + annotation(self.fn.returns),
                    "void",
                    refs,
                    ["Result"] if refs else [],
                )
                self.sequence.append(ref[0])
            elif isinstance(statement, ast.Pass):
                continue
            else:
                loads = {
                    n.id
                    for n in ast.walk(statement)
                    if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)
                }
                writes = {
                    n.id
                    for n in ast.walk(statement)
                    if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)
                }
                for n in ast.walk(statement):
                    targets = (
                        n.targets
                        if isinstance(n, ast.Assign)
                        else (
                            [n.target]
                            if isinstance(n, (ast.AnnAssign, ast.AugAssign))
                            else []
                        )
                    )
                    for t in targets:
                        while isinstance(t, (ast.Attribute, ast.Subscript)):
                            t = t.value
                        if isinstance(t, ast.Name):
                            writes.add(t.id)
                            loads.add(t.id)
                names = sorted(name for name in loads | writes if name in self.env)
                refs = [self.env[name] for name in names]
                ref = self.add(
                    "code",
                    type(statement).__name__,
                    "void",
                    refs,
                    names,
                    code=source_segment(self.source, statement),
                    variables=names,
                )
                node = self.node(ref)
                node["outputs"] = []
                for name in sorted(writes):
                    if name not in self.env:
                        continue
                    kind = self.kind(self.env[name])
                    node["outputs"].append(port(name, kind))
                    self.env[name] = [ref[0], name]
                self.sequence.append(ref[0])
        header = next(
            i
            for i, line in enumerate(self.source.splitlines())
            if line.startswith("def ")
        )
        signature = []
        balance = 0
        for line in self.source.splitlines()[header:]:
            signature.append(line)
            balance += line.count("(") - line.count(")")
            if balance == 0 and line.rstrip().endswith(":"):
                break
        decorators = "\n".join(self.source.splitlines()[:header])
        return {
            "name": self.fn.name,
            "params": copy.deepcopy(self.signatures[self.fn.name]["params"]),
            "return_type": annotation(self.fn.returns),
            "signature": "\n".join(signature),
            "decorators": decorators,
            "nodes": self.nodes,
            "sequence": self.sequence,
        }


def function(graph, name=None):
    return next(f for f in graph["functions"] if f["name"] == (name or graph["active"]))


def node_map(fn):
    return {n["id"]: n for n in fn["nodes"]}


def output_type(fn, ref):
    node = node_map(fn).get(ref[0])
    return (
        next((p["type"] for p in node["outputs"] if p["name"] == ref[1]), None)
        if node
        else None
    )


def compatible(a, b):
    return a == b or "auto" in (a, b) or a in ("int", "uint") and b == "float"


def ensure_vector_ports(node):
    """Upgrade vector constants with scalar sockets without changing their value."""
    if node["op"] != "literal" or node["type"] not in ("vec2", "vec3", "vec4"):
        return
    from node_values import components, expression
    try:
        values = components(node["value"], node["type"])
    except ValueError:
        return
    axes = "xyzw"[:len(values)]
    previous = dict(zip((p["name"] for p in node["input_ports"]), node["inputs"]))
    node["input_ports"] = [port(axis, "float", expression([v], "float")) for axis, v in zip(axes, values)]
    node["inputs"] = [previous.get(axis) for axis in axes]
    node["outputs"] = [port("value", node["type"])] + [dict(port(axis, "float"), field=axis) for axis in axes]


def validate(graph, strict=False):
    if (
        not isinstance(graph, dict)
        or graph.get("version") != 2
        or graph.get("kind") != "usl_graph"
    ):
        raise ValueError("Expected USL graph document version 2")
    if not isinstance(graph.get("functions"), list) or not graph["functions"]:
        raise ValueError("Graph needs a function")
    names = set()
    for fn in graph["functions"]:
        for node in fn["nodes"]:
            ensure_vector_ports(node)
        if not re.fullmatch(r"[A-Za-z_]\w*", fn.get("name", "")) or fn["name"] in names:
            raise ValueError("Function names must be unique identifiers")
        names.add(fn["name"])
        nodes = node_map(fn)
        if len(nodes) != len(fn["nodes"]) or len(nodes) > MAX_NODES:
            raise ValueError("Duplicate node IDs or node limit exceeded")
        state = {}
        reachable = set()

        def mark(key):
            if key in reachable or key not in nodes:
                return
            reachable.add(key)
            for ref in nodes[key]["inputs"]:
                if ref:
                    mark(ref[0])

        for key in fn["sequence"]:
            mark(key)

        def visit(key):
            if state.get(key) == 1:
                raise ValueError("Connection would create a graph cycle")
            if state.get(key) == 2:
                return
            state[key] = 1
            n = nodes[key]
            if len(n.get("inputs", [])) != len(n.get("input_ports", [])):
                raise ValueError(f"{key}: invalid input sockets")
            for index, ref in enumerate(n["inputs"]):
                if ref is None:
                    if (
                        strict
                        and key in reachable
                        and "default" not in n["input_ports"][index]
                    ):
                        raise ValueError(
                            f'{fn["name"]} / {n["title"]}: connect {n["input_ports"][index]["name"]}'
                        )
                    continue
                if not isinstance(ref, list) or len(ref) != 2 or ref[0] not in nodes:
                    raise ValueError(f"{key}: missing input node")
                kind = next(
                    (
                        p["type"]
                        for p in nodes[ref[0]]["outputs"]
                        if p["name"] == ref[1]
                    ),
                    None,
                )
                if kind is None:
                    raise ValueError(f"{key}: missing output socket")
                if not compatible(kind, n["input_ports"][index]["type"]):
                    raise ValueError(
                        f'Cannot connect {kind} to {n["input_ports"][index]["type"]}'
                    )
                visit(ref[0])
            state[key] = 2

        for n in fn["nodes"]:
            if not isinstance(n.get("id"), str) or not n["id"]:
                raise ValueError("Invalid node ID")
            if not all(
                isinstance(v, (int, float)) and math.isfinite(v)
                for v in n.get("position", [])
            ):
                raise ValueError("Invalid node position")
            visit(n["id"])
        if any(key not in nodes for key in fn["sequence"]):
            raise ValueError("Missing statement node")
    if graph.get("active") not in names:
        raise ValueError("Missing active function")


def connect(graph, source, destination, slot, source_port="value", fn_name=None):
    fn = function(graph, fn_name)
    for node in fn["nodes"]:
        ensure_vector_ports(node)
    nodes = node_map(fn)
    if (
        source not in nodes
        or destination not in nodes
        or not 0 <= slot < len(nodes[destination]["inputs"])
    ):
        raise ValueError("Connection socket does not exist")
    before = copy.deepcopy(nodes[destination]["inputs"][slot])
    nodes[destination]["inputs"][slot] = [source, source_port]
    try:
        validate(graph)
    except Exception:
        nodes[destination]["inputs"][slot] = before
        raise


def auto_layout(graph, fn_name=None):
    for fn in graph["functions"]:
        if fn_name and fn["name"] != fn_name:
            continue
        nodes = node_map(fn)
        depth = {}
        visiting = set()

        def level(key):
            if key in depth:
                return depth[key]
            if key in visiting:
                return 0
            visiting.add(key)
            value = max((level(r[0]) + 1 for r in nodes[key]["inputs"] if r), default=0)
            visiting.remove(key)
            depth[key] = value
            return value

        rows = {}
        for n in fn["nodes"]:
            column = level(n["id"])
            row = rows.get(column, 0)
            rows[column] = row + max(
                170, 95 + max(len(n["inputs"]), len(n["outputs"])) * 25
            )
            n["position"] = [column * 300, row]


def emit(graph, metadata=False, preview_targets=None):
    if preview_targets is not None and not 1 <= len(preview_targets) <= 64:
        raise ValueError("An output atlas requires 1..64 node outputs")
    validate(graph, strict=True)
    if "material" in graph:
        from material_document import compile_header

        header = compile_header(graph)
    else:
        header = graph["header"].strip()
    origin = graph.get("source_path")
    if origin:
        header = re.sub(
            r"^import\s+(.+?)\s*$",
            lambda m: 'import "' + resolve_import(m[1], origin).as_posix() + '"',
            header,
            flags=re.M,
        )
    result = [header, ""]
    line_count = header.count("\n") + 2
    line_nodes = {}
    for fn in graph["functions"]:
        if fn.get("decorators"):
            result.extend([fn["decorators"]])
            line_count += fn["decorators"].count("\n") + 1
        result.append(fn["signature"])
        line_count += fn["signature"].count("\n") + 1
        nodes = node_map(fn)
        emitted = set()
        symbols = {}
        counter = 0

        def line(text, key):
            nonlocal line_count
            result.append("    " + text)
            line_count += text.count("\n") + 1
            line_nodes[line_count] = (fn["name"], key)

        def visit(key):
            nonlocal counter
            if key in emitted:
                return
            n = nodes[key]
            values = []
            for ref, p in zip(n["inputs"], n["input_ports"]):
                if ref:
                    visit(ref[0])
                    value = symbols[(ref[0], ref[1])]
                else:
                    value = p.get("default")
                if value is None:
                    raise ValueError(f'{n["title"]}: disconnected required input')
                if (
                    ref
                    and next(
                        p["type"]
                        for p in nodes[ref[0]]["outputs"]
                        if p["name"] == ref[1]
                    )
                    != p["type"]
                    and p["type"] == "float"
                ):
                    value = f"float({value})"
                values.append(value)
            op = n["op"]
            expression = None
            if op in ("parameter", "reference"):
                symbols[(key, "value")] = n.get("name", n.get("expression"))
                emitted.add(key)
                return
            if op == "material_input":
                from material_document import input_expression

                symbols[(key, "value")] = input_expression(graph, n["input"])
                emitted.add(key)
                return
            if op == "literal":
                expression = (n["type"] + "(" + ", ".join(values) + ")"
                              if n["inputs"] and any(n["inputs"]) else n["value"])
            elif op == "image":
                from material_document import image_symbol

                expression = (
                    f'sample({image_symbol(n["image"])}, materialSampler, {values[0]})'
                )
            elif op == "sample_texture":
                expression = f"sample({values[0]}, materialSampler, {values[1]})"
            elif op == "binary":
                expression = f'({values[0]} {n["operator"]} {values[1]})'
            elif op == "unary":
                expression = f'({n["operator"]}{values[0]})'
            elif op == "call":
                expression = n["function"] + "(" + ", ".join(values) + ")"
            elif op == "member":
                expression = values[0] + "." + n["member"]
            elif op == "index":
                expression = values[0] + "[" + values[1] + "]"
            elif op == "reroute":
                expression = values[0]
            elif op == "expression":
                expression = n["expression"]
                for name, value in zip(n["variables"], values):
                    expression = re.sub(
                        r"\b" + re.escape(name) + r"\b", lambda _: value, expression
                    )
            elif op == "assign":
                line(n["name"] + " = " + values[0], key)
                expression = n["name"]
            elif op == "return":
                value = (
                    n["function"] + "(" + ", ".join(values) + ")"
                    if n.get("function")
                    else (values[0] if values else "")
                )
                line("return" + (" " + value if value else ""), key)
            elif op == "code":
                for name, value in zip(n["variables"], values):
                    line(name + " = " + value, key)
                for text in n["code"].splitlines():
                    line(text, key)
                for p in n["outputs"]:
                    name = f"ng_{counter}"
                    counter += 1
                    line(name + " = " + p["name"], key)
                    symbols[(key, p["name"])] = name
            else:
                raise ValueError("Unknown node operation: " + op)
            if expression is not None and "[" in n.get("type", ""):
                symbols[(key, "value")] = expression
                emitted.add(key)
                return
            if expression is not None and n.get("type") == "void":
                line(expression, key)
                expression = None
            if expression is not None:
                name = f"ng_{counter}"
                counter += 1
                line(name + " = " + expression, key)
                symbols[(key, "value")] = name
                for port in n["outputs"]:
                    if port.get("field"):
                        symbols[(key, port["name"])] = name + "." + port["field"]
            emitted.add(key)

        if preview_targets is not None and fn["name"] == "frag":
            # Render numeric node outputs in one atlas using the very same USL
            # dependency traversal as a material. No Python shader evaluation.
            columns = min(8, len(preview_targets))
            rows = (len(preview_targets) + columns - 1) // columns
            line(
                f"preview_cell = int(floor(input.uv.x * {columns}.0)) + int(floor(input.uv.y * {rows}.0)) * {columns}",
                "",
            )
            line(f"input.uv = fract(input.uv * vec2({columns}.0, {rows}.0))", "")
            for index, (key, port_name, mode) in enumerate(preview_targets):
                visit(key)
                value = symbols[(key, port_name)]
                kind = next(
                    p["type"] for p in nodes[key]["outputs"] if p["name"] == port_name
                )
                if kind in ("float", "int", "uint", "bool"):
                    value = f"vec4(vec3(float({value})), 1.0)"
                elif kind == "vec2":
                    value = f"vec4({value}, 0.0, 1.0)"
                elif kind == "vec3":
                    value = f"vec4({value}, 1.0)"
                elif kind != "vec4":
                    raise ValueError("Node preview requires a scalar or vector output")
                if mode == "scalar" and kind.startswith("vec"):
                    value = f"vec4(vec3(({value}).x), 1.0)"
                if mode == "normal":
                    value = f"vec4(({value}).rgb * 0.5 + vec3(0.5), 1.0)"
                line(f"if preview_cell == {index}:\n        return {value}", key)
            line("return vec4(0.0)", "")
        else:
            # Only contributing nodes are emitted; disconnected drafts stay editable.
            for key in fn["sequence"]:
                visit(key)
        if not fn["sequence"] and preview_targets is None:
            line(
                (
                    "return"
                    if fn["return_type"] == "void"
                    else "return "
                    + (default_value(fn["return_type"]) or fn["return_type"] + "()")
                ),
                "",
            )
        result.append("")
        line_count += 1
    source = "\n".join(result).rstrip() + "\n"
    if metadata:
        payload = {
            "sha256": hashlib.sha256(source.encode()).hexdigest(),
            "graph": graph,
        }
        source += (
            MARKER
            + base64.b64encode(
                zlib.compress(json.dumps(payload, separators=(",", ":")).encode())
            ).decode()
            + "\n"
        )
    return source, line_nodes


def load(path, legacy_generate=None):
    path = Path(path)
    if path.suffix.lower() == ".usl":
        return parse_usl(path.read_text(encoding="utf-8-sig"), path)
    graph = json.loads(path.read_text(encoding="utf-8-sig"))
    if graph.get("version") == 1:
        if legacy_generate is None:
            raise ValueError("Legacy graph importer unavailable")
        return parse_usl(legacy_generate(graph), path)
    validate(graph)
    return graph


def add_node(graph, operation, position=(0, 0), fn_name=None):
    fn = function(graph, fn_name)
    ids = node_map(fn)
    key = next(
        f'{fn["name"]}_new_{i}'
        for i in range(MAX_NODES + 1)
        if f'{fn["name"]}_new_{i}' not in ids
    )
    if len(ids) >= MAX_NODES:
        raise ValueError("Node limit reached")
    if operation in TYPES:
        node = {
            "op": "literal",
            "title": operation.title(),
            "type": operation,
            "value": default_value(operation),
            "inputs": [],
            "input_ports": [],
        }
    else:
        sig = next(
            (f for f in graph["functions"] if f["name"] == operation), None
        ) or graph.get("library", {}).get(operation)
        if sig:
            kind = sig["return_type"]
            ports = copy.deepcopy(sig["params"])
            node = {
                "op": "call",
                "title": operation,
                "type": kind,
                "function": operation,
                "input_ports": ports,
                "inputs": [None] * len(ports),
            }
        elif operation in BUILTINS:
            expression, names, kind = BUILTINS[operation]
            ports = [
                port(
                    name,
                    (
                        "float"
                        if name in ("Amount", "LOD")
                        else (
                            "vec4"
                            if operation
                            in ("add", "subtract", "multiply", "divide", "reroute")
                            else (
                                "vec2"
                                if name == "UV"
                                else (
                                    "texture2D"
                                    if name == "Texture"
                                    else (
                                        "sampler"
                                        if name == "Sampler"
                                        else (
                                            "vec3"
                                            if name in ("Vector", "A", "B")
                                            and operation
                                            in ("normalize", "dot", "cross", "length")
                                            else kind
                                        )
                                    )
                                )
                            )
                        )
                    ),
                    "0.5" if name == "Amount" else None,
                )
                for name in names
            ]
            for p in ports:
                if "default" not in p and default_value(p["type"]) is not None:
                    p["default"] = default_value(p["type"])
            node = {
                "op": (
                    "binary"
                    if expression in ("+", "-", "*", "/")
                    else "reroute" if operation == "reroute" else "call"
                ),
                "title": operation.title(),
                "type": kind,
                "operator": expression,
                "function": expression,
                "input_ports": ports,
                "inputs": [None] * len(ports),
            }
        else:
            raise ValueError("Unknown node type: " + operation)
    node.update(
        id=key,
        position=list(position),
        outputs=[port("value", node["type"])] if node["type"] != "void" else [],
    )
    if node["op"] == "call" and sig and "outputs" in sig:
        node["outputs"] = copy.deepcopy(sig["outputs"])
    fn["nodes"].append(node)
    return node
