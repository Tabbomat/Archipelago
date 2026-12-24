import json
import os
import unittest
from contextlib import chdir
from dataclasses import make_dataclass
from tempfile import TemporaryDirectory
from unittest.mock import patch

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


class TestExport(unittest.TestCase):
    def test_unconvertible_default_is_marked(self) -> None:
        with patch.dict(AutoWorldRegister.world_types, clear=True):
            class ExportTestWorld(World):
                game = "Options Exporter Test"
                item_name_to_id = {}
                location_name_to_id = {}
                options_dataclass = make_dataclass("ExportTestOptions", [
                    ("convertible", ConvertibleOption),
                    ("unconvertible", UnconvertibleOption),
                ], bases=(PerGameCommonOptions,))

            with TemporaryDirectory() as temp_dir, chdir(temp_dir):
                with self.assertLogs(level="WARNING") as logs:
                    export_apworld_options()
                with open(os.path.join(temp_dir, "apworld_options.json"), encoding="utf-8") as f:
                    options = json.load(f)[ExportTestWorld.game]["options"]

        self.assertEqual(options["convertible"]["default"], ["b", "a"])
        self.assertNotIn("unconvertible_default", options["convertible"])
        self.assertIsNone(options["unconvertible"]["default"])
        self.assertEqual(options["unconvertible"]["unconvertible_default"], f"{__name__}.Opaque")
        self.assertEqual(len(logs.output), 1)
