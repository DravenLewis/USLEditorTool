"""Safe, small constant parser for node fields; shader expressions remain USL source."""

import ast
import math


def components(expression, kind):
    count = int(kind[-1]) if kind in ("vec2", "vec3", "vec4") else 1

    def read(node):
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            return [float(node.value)]
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
            values = read(node.operand)
            return [-v for v in values] if isinstance(node.op, ast.USub) else values
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id in ("vec2", "vec3", "vec4")
            and not node.keywords
        ):
            values = [v for arg in node.args for v in read(arg)]
            size = int(node.func.id[-1])
            if len(values) == 1:
                values *= size
            if len(values) == size:
                return values
        raise ValueError("Use a numeric constant to edit components")

    try:
        values = read(ast.parse(str(expression), mode="eval").body)
    except (SyntaxError, TypeError, RecursionError) as error:
        raise ValueError("Not a numeric constant") from error
    if len(values) != count or not all(math.isfinite(v) for v in values):
        raise ValueError("Expected finite components")
    return values


def expression(values, kind):
    values = [format(v, ".9g") for v in values]
    values = [v if any(c in v for c in ".eE") else v + ".0" for v in values]
    if kind in ("int", "uint"):
        return str(int(float(values[0])))
    return kind + "(" + ", ".join(values) + ")" if kind.startswith("vec") else values[0]
