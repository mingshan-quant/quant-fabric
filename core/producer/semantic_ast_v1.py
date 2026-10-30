"""Stable legacy semantic identity for the reviewed Python 3.11 strategy subset.

Field order/optional fields follow CPython v3.11.15 Parser/Python.asdl and
Lib/ast.py (Python License). No runtime ast.dump defaults are used. This is a
restricted compatibility encoder, not a new mechanism or an old trial re-key.
Unsupported syntax/nodes/fields must use a separately reviewed identity version.
Sources: https://github.com/python/cpython/blob/v3.11.15/Parser/Python.asdl
         https://github.com/python/cpython/blob/v3.11.15/Lib/ast.py
"""
import ast
import hashlib
import math

PROTOCOL = "LEGACY_SEMANTIC_AST_V1"
FIELDS = {
    "Module": ("body", "type_ignores"),
    "ClassDef": ("name", "bases", "keywords", "body", "decorator_list"),
    "FunctionDef": ("name", "args", "body", "decorator_list", "returns", "type_comment"),
    "AsyncFunctionDef": ("name", "args", "body", "decorator_list", "returns", "type_comment"),
    "arguments": ("posonlyargs", "args", "vararg", "kwonlyargs", "kw_defaults", "kwarg", "defaults"),
    "arg": ("arg", "annotation", "type_comment"),
    "Import": ("names",), "ImportFrom": ("module", "names", "level"), "alias": ("name", "asname"),
    "Assign": ("targets", "value", "type_comment"), "AnnAssign": ("target", "annotation", "value", "simple"),
    "Expr": ("value",), "Return": ("value",), "Pass": (),
    "Dict": ("keys", "values"), "List": ("elts", "ctx"), "Tuple": ("elts", "ctx"), "Set": ("elts",),
    "Constant": ("value", "kind"), "Name": ("id", "ctx"), "Attribute": ("value", "attr", "ctx"),
    "Subscript": ("value", "slice", "ctx"), "Slice": ("lower", "upper", "step"),
    "Call": ("func", "args", "keywords"), "keyword": ("arg", "value"),
    "BinOp": ("left", "op", "right"), "BoolOp": ("op", "values"), "UnaryOp": ("op", "operand"),
    "Compare": ("left", "ops", "comparators"),
}
for _operator in ("Load", "Store", "Del", "And", "Or", "Add", "Sub", "Mult", "MatMult", "Div", "Mod", "Pow",
                  "LShift", "RShift", "BitOr", "BitXor", "BitAnd", "FloorDiv", "Invert", "Not", "UAdd", "USub",
                  "Eq", "NotEq", "Lt", "LtE", "Gt", "GtE", "Is", "IsNot", "In", "NotIn"):
    FIELDS[_operator] = ()

# CPython 3.11's dump skips None only for these nullable class-default fields.
# Constant.value=None is required and therefore remains part of the identity.
OPTIONAL = {
    "FunctionDef": {"returns", "type_comment"}, "AsyncFunctionDef": {"returns", "type_comment"},
    "arguments": {"vararg", "kwarg"}, "arg": {"annotation", "type_comment"},
    "ImportFrom": {"module", "level"}, "alias": {"asname"}, "Assign": {"type_comment"},
    "AnnAssign": {"value"}, "Return": {"value"}, "Constant": {"kind"},
    "Slice": {"lower", "upper", "step"}, "keyword": {"arg"},
}


def legacy_dump(tree):
    count = 0
    def encode(node, depth=0):
        nonlocal count
        count += 1
        if count > 20000 or depth > 100:
            raise ValueError("semantic_ast_v1_bound")
        if isinstance(node, ast.AST):
            name = type(node).__name__
            fields = FIELDS.get(name)
            if fields is None or type(node) is not getattr(ast, name, None):
                raise ValueError("semantic_ast_v1_unsupported_node:" + name)
            actual = tuple(node._fields)
            if name in {"ClassDef", "FunctionDef", "AsyncFunctionDef"} and actual == fields + ("type_params",):
                params = getattr(node, "type_params", None)
                if type(params) is not list or params:
                    raise ValueError("semantic_ast_v1_nonempty_type_params")
            elif actual != fields:
                raise ValueError("semantic_ast_v1_unknown_fields:" + name)
            parts = []
            for field in fields:
                if not hasattr(node, field):
                    raise ValueError("semantic_ast_v1_missing_field:" + name + "." + field)
                value = getattr(node, field)
                if value is None and field in OPTIONAL.get(name, ()):
                    continue
                parts.append(field + "=" + encode(value, depth + 1))
            return name + "(" + ", ".join(parts) + ")"
        if type(node) is list:
            return "[" + ", ".join(encode(value, depth + 1) for value in node) + "]"
        if type(node) is str:
            if not node.isascii():
                raise ValueError("semantic_ast_v1_nonascii_value_requires_new_protocol")
        elif type(node) in (float, complex):
            if not (math.isfinite(node.real) and math.isfinite(node.imag)):
                raise ValueError("semantic_ast_v1_nonfinite_value")
        elif node is not None and node is not Ellipsis and type(node) not in (bytes, int, bool):
            raise ValueError("semantic_ast_v1_unsupported_value")
        return repr(node)
    result = encode(tree)
    if len(result.encode()) > 262144:
        raise ValueError("semantic_ast_v1_bound")
    return result


def semantic_hash(text):
    if type(text) is not str or len(text.encode()) > 50000:
        raise ValueError("semantic_ast_v1_source_bound")
    try:
        tree = ast.parse(text, feature_version=(3, 11))
    except (SyntaxError, ValueError) as exc:
        raise ValueError("semantic_ast_v1_unsupported_syntax") from exc
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            node.name = "FrozenStrategy"
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            if (node.body and isinstance(node.body[0], ast.Expr) and isinstance(node.body[0].value, ast.Constant)
                    and type(node.body[0].value.value) is str):
                node.body = node.body[1:]
    return hashlib.sha256(legacy_dump(tree).encode()).hexdigest()
