import unittest
from datetime import date

import yaml

from .. import default_to_json


class Messages:
    """Not iterable, but has a YAML representer, so templates show it as a list."""
    def __init__(self, *items):
        self.items = items


yaml.add_representer(Messages, lambda dumper, data: dumper.represent_list(
    [text if weight == 1 else {text: weight} for text, weight in data.items]))


class IterableDefault:
    def __iter__(self):
        return iter(("b", "a"))


class Opaque:
    pass


class TestDefaultToJson(unittest.TestCase):
    def test_plain_values_unchanged(self) -> None:
        for value in (None, True, 5, 1.5, "random", ["b", "a"], {"a": [1, {"b": None}]}, {1: 2}):
            with self.subTest(value=value):
                self.assertEqual(default_to_json(value), value)

    def test_iterables_become_lists(self) -> None:
        self.assertEqual(default_to_json(("b", "a")), ["b", "a"])
        self.assertEqual(default_to_json(IterableDefault()), ["b", "a"])

    def test_sets_are_sorted(self) -> None:
        self.assertEqual(default_to_json(frozenset({"b", "a"})), ["a", "b"])
        self.assertEqual(default_to_json({"b": 1, "a": 2}.keys()), ["a", "b"])
        self.assertEqual(default_to_json({"b", 1}), [1, "b"])

    def test_yaml_representer_is_used(self) -> None:
        messages = Messages(("it's", 1), ("1", 4))
        expected = ["it's", {"1": 4}]
        self.assertEqual(default_to_json(messages), expected)
        self.assertEqual(default_to_json({"nested": [messages]}), {"nested": [expected]})

    def test_unconvertible_values_raise(self) -> None:
        for value in (Opaque(), Opaque, [Opaque()], {"a": Opaque()}, {("a", "b"): 1}, date(2000, 1, 1), len):
            with self.subTest(value=value):
                with self.assertRaises(Exception):
                    default_to_json(value)
