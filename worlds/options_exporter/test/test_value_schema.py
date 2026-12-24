import json
import unittest
from collections import OrderedDict

from schema import And, Const, Forbidden, Hook, Literal, Optional, Or, Regex, Schema, Use

from Options import ItemLinks

from ..value_schema import value_schema

STR = {"type": "type", "name": "str"}
INT = {"type": "type", "name": "int"}


def literal(value):
    return {"type": "literal", "value": value}


class CustomValidator:
    def validate(self, data):
        return data


class BrokenRepr:
    def __repr__(self):
        raise ValueError


class TestValueSchema(unittest.TestCase):
    def assert_opaque(self, node, transforms: bool) -> None:
        result = value_schema(node)
        self.assertEqual(result["type"], "opaque")
        self.assertIs(result["transforms"], transforms)
        self.assertNotIn("0x", result["repr"])

    def test_types_and_literals(self) -> None:
        for kind, name in ((str, "str"), (bool, "bool"), (object, "object"), (type(None), "none")):
            self.assertEqual(value_schema(kind), {"type": "type", "name": name})
        for value in ("Dry", 3, 1.5, True, None):
            self.assertEqual(value_schema(value), literal(value))
        self.assertEqual(value_schema(Literal("x", description="text")), literal("x"))
        self.assertEqual(value_schema(len), {"type": "non_empty"})

    def test_wrappers_are_transparent(self) -> None:
        self.assertEqual(value_schema(Schema(Const(str))), STR)

    def test_containers(self) -> None:
        self.assertEqual(value_schema([int, str]), {"type": "list", "container": "list", "items": [INT, STR]})
        self.assertEqual(value_schema((str,)), {"type": "list", "container": "tuple", "items": [STR]})
        self.assertEqual(value_schema(frozenset({"b", "c", "a"})), {
            "type": "list", "container": "frozenset", "items": [literal("a"), literal("b"), literal("c")]})

    def test_dict(self) -> None:
        entries = [
            {"key": literal("b"), "optional": False, "value": STR},
            {"key": literal("a"), "optional": True, "value": INT},
        ]
        for kind in (dict, OrderedDict):
            self.assertEqual(value_schema(kind([("b", str), (Optional("a"), int)])),
                             {"type": "dict", "entries": entries, "extra_keys": False})

    def test_extra_keys(self) -> None:
        nested = value_schema(Schema([{"a": {"b": int}}], ignore_extra_keys=True))["items"][0]
        self.assertTrue(nested["extra_keys"])
        self.assertTrue(nested["entries"][0]["value"]["extra_keys"])
        # a schema inside another one only follows its own setting
        self.assertFalse(value_schema(Schema(Schema({"a": int}), ignore_extra_keys=True))["extra_keys"])
        self.assertTrue(value_schema(And({"a": int}, ignore_extra_keys=True))["members"][0]["extra_keys"])

    def test_error(self) -> None:
        self.assertEqual(value_schema(Schema(Or(int, None, error="inner"))),
                         {"type": "or", "members": [INT, literal(None)], "error": "inner"})
        self.assertEqual(value_schema(Schema(str, error="text")), {**STR, "error": "text"})

    def test_opaque(self) -> None:
        for node in (lambda value: True, Regex("a+"), list[str], CustomValidator, float("nan"), float("inf")):
            with self.subTest(node=node):
                self.assert_opaque(node, False)
        for node in (Use(int), CustomValidator(), {Forbidden("a"): object}, {"b": int, Hook("a"): object}):
            with self.subTest(node=node):
                self.assert_opaque(node, True)

    def test_opaque_keeps_neighbours(self) -> None:
        for broken in (lambda value: value > 0, BrokenRepr()):
            members = value_schema(And(int, broken, len))["members"]
            self.assertEqual(members[0], INT)
            self.assertEqual(members[1]["type"], "opaque")
            self.assertEqual(members[2], {"type": "non_empty"})

    def test_recursive_schema(self) -> None:
        items: list = [str]
        schema = Schema(items)
        items.append(schema)
        self.assert_opaque(schema, True)

    def test_item_links(self) -> None:
        result = value_schema(ItemLinks.schema)
        self.assertNotIn('"opaque"', json.dumps(result))
        entries = {entry["key"]["value"]: entry for entry in result["items"][0]["entries"]}
        self.assertEqual(entries["name"], {
            "key": literal("name"), "optional": False,
            "value": {"type": "and", "members": [STR, {"type": "non_empty"}]}})
        self.assertEqual(entries["link_replacement"], {
            "key": literal("link_replacement"), "optional": True,
            "value": {"type": "or", "members": [literal(None), {"type": "type", "name": "bool"}]}})
