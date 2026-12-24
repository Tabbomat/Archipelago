"""Translates schemas of the `schema` library into a tree of plain JSON nodes."""
import json
import math
import re
from typing import Any

from schema import And, Const, Hook, Literal, Optional, Or, Regex, Schema

Node = dict[str, Any]

TYPE_NAMES = {str: "str", int: "int", float: "float", bool: "bool", list: "list", tuple: "tuple", dict: "dict",
              set: "set", frozenset: "frozenset", object: "object", type(None): "none"}


def value_schema(schema: Any) -> Node:
    """Translate a schema. If that fails, for example because it is recursive, the result is a single opaque node."""
    try:
        return _translate(schema)
    except Exception:
        return opaque(schema, True)


def loads_own_way(option: type) -> bool:
    """Whether a class converts the player's value itself before its schema validates it."""
    for cls in option.mro():
        if cls.__module__ == "Options":  # Archipelago's own classes pass the value on unchanged
            return False
        # AssembleOptions generates a `meta__init__` for classes that have a schema but no `__init__`
        init = getattr(cls.__dict__.get("__init__"), "__name__", "meta__init__")
        if "from_any" in cls.__dict__ or init != "meta__init__":
            return True
    return False


def _translate(node: Any, extra_keys: bool = False) -> Node:
    kind = type(node)
    if kind in (Schema, Const):
        return _with_error(_translate(node.schema, node.ignore_extra_keys), node)
    if kind in (And, Or):
        members = [_translate(arg, node._ignore_extra_keys) for arg in node.args]
        return _with_error({"type": "and" if kind is And else "or", "members": members}, node)
    if kind is Literal:
        return _translate(node.schema)
    if kind in (list, tuple, set, frozenset):
        items = [_translate(item, extra_keys) for item in node]
        if kind in (set, frozenset):
            items.sort(key=json.dumps)  # the iteration order changes between runs
        return {"type": "list", "container": kind.__name__, "items": items}
    if isinstance(node, dict):
        if any(isinstance(key, Hook) for key in node):  # also Forbidden: runs code or rejects keys
            return opaque(node, True)
        entries = []
        for key, value in node.items():
            optional = isinstance(key, Optional)
            entries.append({
                "key": _translate(key.schema if optional else key),
                "optional": optional,
                "value": _translate(value, extra_keys),
            })
        return {"type": "dict", "entries": entries, "extra_keys": extra_keys}
    if isinstance(node, type) and node in TYPE_NAMES:
        return {"type": "type", "name": TYPE_NAMES[node]}
    if node is len:
        return {"type": "non_empty"}
    if node is None or kind in (str, int, bool) or (kind is float and math.isfinite(node)):
        return {"type": "literal", "value": node}
    # `validate` may return another value (Use, custom validators). Classes and plain callables only accept or reject.
    return opaque(node, hasattr(node, "validate") and not isinstance(node, type) and kind is not Regex)


def opaque(node: Any, transforms: bool) -> Node:
    """Describe something that can't be translated, and whether it may change the value."""
    try:
        text = repr(node)
    except Exception:
        text = f"<{type(node).__module__}.{type(node).__qualname__} object>"
    # object addresses change on every run
    return {"type": "opaque", "repr": re.sub(r" at 0x[0-9A-Fa-f]+", "", text), "transforms": transforms}


def _with_error(result: Node, node: Any) -> Node:
    if isinstance(node._error, str):
        result["error"] = node._error
    return result
