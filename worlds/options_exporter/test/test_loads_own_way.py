import unittest

from schema import Schema

from Options import ItemLinks, OptionDict

from ..value_schema import loads_own_way


class PlainOption(OptionDict):
    """Has neither a schema nor its own loading."""


class SchemaOption(OptionDict):
    """Has a schema, so the metaclass generates an `__init__`."""
    schema = Schema({str: int})


class InitOption(OptionDict):
    """Converts the value in `__init__`."""
    schema = Schema({str: int})

    def __init__(self, value: dict) -> None:
        super().__init__({key: int(item) for key, item in value.items()})


class InitWithoutSchemaOption(OptionDict):
    """Its `__init__` is not wrapped by the metaclass, because it has no schema."""

    def __init__(self, value: dict) -> None:
        super().__init__(dict(value))


class FromAnyOption(OptionDict):
    """Converts the value in `from_any`."""
    schema = Schema({str: int})

    @classmethod
    def from_any(cls, data: dict) -> "FromAnyOption":
        return cls({key: int(item) for key, item in data.items()})


class InheritedInitOption(InitOption):
    """Inherits the conversion, but has its own schema and therefore a generated `__init__`."""
    schema = Schema({str: int})


class InheritedFromAnyOption(FromAnyOption):
    """Inherits the conversion."""


class TestLoadsOwnWay(unittest.TestCase):
    def test_value_is_passed_on(self) -> None:
        for option in (OptionDict, ItemLinks, PlainOption, SchemaOption):
            with self.subTest(option=option.__name__):
                self.assertFalse(loads_own_way(option))

    def test_value_is_converted(self) -> None:
        for option in (InitOption, InitWithoutSchemaOption, FromAnyOption, InheritedInitOption,
                       InheritedFromAnyOption):
            with self.subTest(option=option.__name__):
                self.assertTrue(loads_own_way(option))
