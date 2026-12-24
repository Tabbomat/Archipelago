import json
import os
import unittest
from contextlib import chdir
from dataclasses import make_dataclass
from tempfile import TemporaryDirectory
from unittest.mock import patch

from schema import And, Schema

from Options import OptionList, PerGameCommonOptions
from worlds.AutoWorld import AutoWorldRegister, World

from .. import export_apworld_options


class Opaque:
    pass


class ConvertibleOption(OptionList):
    """Has a default that can be exported."""
    default = ("b", "a")


class UnconvertibleOption(OptionList):
    """Has a default that cannot be exported."""
    default = Opaque()


class SchemaOption(OptionList):
    """Has a schema, and a class variable that collides with the exported field."""
    schema = Schema([And(str, len)])
    value_schema = "class variable"


class InheritedSchemaOption(SchemaOption):
    """Inherits its schema."""


class ConvertingOption(SchemaOption):
    """Converts the value before the inherited schema validates it."""

    @classmethod
    def from_any(cls, data: str) -> "ConvertingOption":
        return cls(data.split(","))


class CollidingOption(OptionList):
    """Has no schema, only a class variable that collides with the exported field."""
    value_schema = "class variable"


class TestExport(unittest.TestCase):
    def export(self, **option_classes: type) -> dict:
        """Export a single world with the given options, and return its exported options."""
        with patch.dict(AutoWorldRegister.world_types, clear=True):
            class ExportTestWorld(World):
                game = "Options Exporter Test"
                item_name_to_id = {}
                location_name_to_id = {}
                options_dataclass = make_dataclass("ExportTestOptions", list(option_classes.items()),
                                                   bases=(PerGameCommonOptions,))

            with TemporaryDirectory() as temp_dir, chdir(temp_dir):
                export_apworld_options()
                with open(os.path.join(temp_dir, "apworld_options.json"), encoding="utf-8") as f:
                    return json.load(f)[ExportTestWorld.game]["options"]

    def test_unconvertible_default_is_marked(self) -> None:
        with self.assertLogs(level="WARNING") as logs:
            options = self.export(convertible=ConvertibleOption, unconvertible=UnconvertibleOption)

        self.assertEqual(options["convertible"]["default"], ["b", "a"])
        self.assertNotIn("unconvertible_default", options["convertible"])
        self.assertIsNone(options["unconvertible"]["default"])
        self.assertEqual(options["unconvertible"]["unconvertible_default"], f"{__name__}.Opaque")
        self.assertEqual(len(logs.output), 1)

    def test_value_schema(self) -> None:
        options = self.export(own=SchemaOption, inherited=InheritedSchemaOption, colliding=CollidingOption)

        expected = {"type": "list", "container": "list", "items": [
            {"type": "and", "members": [{"type": "type", "name": "str"}, {"type": "non_empty"}]}]}
        self.assertEqual(options["own"]["value_schema"], expected)
        self.assertEqual(options["own"]["schema"], repr(SchemaOption.schema))
        self.assertEqual(options["inherited"]["value_schema"], expected)
        for name, option in options.items():
            self.assertEqual("value_schema" in option, "schema" in option, name)
        self.assertNotIn("value_schema", options["colliding"])

    def test_value_schema_of_converted_value_is_opaque(self) -> None:
        option = self.export(converting=ConvertingOption)["converting"]

        self.assertEqual(option["value_schema"],
                         {"type": "opaque", "repr": repr(SchemaOption.schema), "transforms": True})
        self.assertEqual(option["schema"], repr(SchemaOption.schema))
