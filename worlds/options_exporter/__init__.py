import json
import logging
import os
import types
from collections.abc import KeysView, Mapping, Set, ValuesView, ItemsView
from typing import Any

import yaml

import Utils
from worlds.AutoWorld import World
from worlds.LauncherComponents import Component, components, Type
from .value_schema import loads_own_way, opaque, value_schema


class APWorldEncoder(json.JSONEncoder):
    """
    Custom JSON Encoder to handle Python sets, frozensets, and other
    non-serializable types commonly found in Archipelago options.
    """

    def default(self, obj):
        # Convert most iterables (but not strings) into lists
        if isinstance(obj, (set, frozenset, KeysView, ValuesView, ItemsView)):
            return sorted(obj)
        if hasattr(obj, '__name__'):
            return obj.__name__
        try:
            return super().default(obj)
        except TypeError:
            # Ultimate fallback to string representation to prevent crashes
            return str(obj)


def default_to_json(value: Any) -> Any:
    """
    Convert an option default to the JSON value matching what Archipelago's template generator writes for it.

    Like the template, iterables become lists and other objects are dumped as YAML, which honors representers
    registered by worlds for their own classes. Raises an exception if there is no plain data equivalent.
    """
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, Mapping):
        for key in value:
            if key is not None and not isinstance(key, (bool, int, float, str)):
                raise TypeError(f"{type(key).__name__} is not a valid JSON key")
        return {key: default_to_json(item) for key, item in value.items()}
    if isinstance(value, (Set, ValuesView)):
        # no meaningful order, so sort for reproducible exports
        try:
            value = sorted(value)
        except TypeError:
            value = sorted(value, key=str)
    try:
        items = list(value)
    except TypeError:
        # safe_load rejects the python-specific tags that yaml.dump falls back to for unknown classes
        loaded = yaml.safe_load(yaml.dump(value))
        json.dumps(loaded)  # YAML has types that JSON lacks, such as dates
        return loaded
    return [default_to_json(item) for item in items]


class OptionsExporterWorld(World):
    """Dummy world to allow the options exporter to be packaged as an .apworld."""
    game = "Options Exporter"
    hidden = True
    item_name_to_id = {}
    location_name_to_id = {}


def export_apworld_options(*args):
    """
    Scans all loaded worlds, extracts their options,
    and exports them to a JSON file silently.
    """
    from worlds.AutoWorld import AutoWorldRegister

    logging.basicConfig(level=logging.INFO)
    logging.info("Scanning installed APWorlds for options...")

    all_data: dict[str, dict[str, Any]] = {"_metadata": {
        "ap_version": str(Utils.__version__),
        "exporter_version": "0.0.0"
    }}

    # Iterate over all registered worlds
    for world_name, world_class in sorted(AutoWorldRegister.world_types.items(), key=lambda item: item[0].casefold()):
        if world_class.hidden:
            if world_name == OptionsExporterWorld.game:
                all_data["_metadata"]["exporter_version"] = OptionsExporterWorld.world_version.as_simple_string()
            continue

        world_options = {}
        world_groups = []

        # New worlds should use dataclasses for defining options
        if hasattr(world_class, "options_dataclass"):
            # Create a reverse map to easily find option names by their class
            class_to_name = {
                opt_class: name
                for name, opt_class in world_class.options_dataclass.type_hints.items()
            }

            for name, option in world_class.options_dataclass.type_hints.items():
                try:
                    is_removed = False
                    # Dynamically get the inheritance chain
                    parent_classes = []
                    mro = option.mro()
                    # Skip removed options
                    if mro[0].__name__ == "Removed":
                        continue

                    for cls in mro[1:]:  # Skip index 0 (the class itself)
                        if cls.__name__ == "Removed":
                            is_removed = True
                            break
                        parent_classes.append(cls.__name__)
                        if cls.__name__ == "Option":
                            break  # Stop once we reach the base Option class

                    if is_removed:
                        continue

                    # Extract relevant class variables
                    class_vars = {}
                    for cls in mro:
                        for key, value in cls.__dict__.items():
                            # Filter out private attributes
                            if key.startswith("_"):
                                continue

                            # Filter out methods etc
                            if isinstance(value, (types.FunctionType, property, classmethod, staticmethod)) \
                                    or hasattr(value, "__get__") or "classproperty" in type(value).__name__.lower():
                                # try to get the actual value if possible
                                # if value is for example a property, this resolves the property to get a primitive value
                                try:
                                    resolved = getattr(option, key)
                                    if callable(resolved) or hasattr(resolved, "__get__"):
                                        continue
                                except Exception:
                                    continue
                                # continue with other filtering
                                value = resolved

                            # Filter out unnecessary class variables
                            if any(key.startswith(prefix) for prefix in ("option_", "alias_")):
                                continue
                            if key in ("name_lookup", "rich_text_doc", "display_name", "auto_display_name",
                                       "verify_item_name", "verify_location_name", "cull_zeroes"):
                                continue
                            if key in ("options", "aliases") and value == {}:
                                continue
                            if cls.__name__ == "Sc2ItemDict" and key == "valid_keys":
                                continue

                            # There is a typo in alttp menuspeed
                            if key == "options":
                                for k, v in value.items():
                                    if isinstance(v, tuple) and len(v) == 1 and isinstance(v[0], int):
                                        value[k] = v[0]

                            # sometimes, valid_keys are not proper keys, but the entire dictionary
                            if key == "valid_keys" and isinstance(value, dict):
                                value = sorted(value.keys())

                            # Only add it if a child class hasn't already overridden it
                            if key not in class_vars:
                                class_vars[key] = value
                        if cls.__name__ == "Option":
                            break

                    opt_data = {
                        "name": getattr(option, "display_name", name),
                        "description": option.__doc__.strip(),
                        "class_name": mro[0].__name__,
                        "parent_classes": parent_classes
                    }

                    if "default" in class_vars:
                        try:
                            class_vars["default"] = default_to_json(class_vars["default"])
                        except Exception as ex:
                            logging.warning("Cannot convert default of option %s (%s): %s", world_name, name, ex)
                            # null alone could be a real default, so mark it and name the type that was not convertible
                            default_type = type(class_vars["default"])
                            class_vars["default"] = None
                            class_vars["unconvertible_default"] = f"{default_type.__module__}.{default_type.__qualname__}"

                    # add class variables
                    opt_data.update(class_vars)
                    # set last, so that a class variable can't replace it
                    if "schema" in class_vars:
                        schema = class_vars["schema"]
                        # a schema that validates a converted value doesn't describe what players write
                        opt_data["value_schema"] = opaque(schema, True) if loads_own_way(option) \
                            else value_schema(schema)
                    else:
                        opt_data.pop("value_schema", None)
                    world_options[name] = opt_data

                except AttributeError:
                    logging.warning("Skipping option %s (%s)" % (world_name, name))

            # Extract option groups
            if hasattr(world_class, "web") and getattr(world_class.web, "option_groups", None):
                for group in world_class.web.option_groups:
                    group_data = {
                        "name": group.name,
                        "start_collapsed": getattr(group, "start_collapsed", False),
                        "options": []
                    }
                    # Map the classes in the group back to their dictionary keys
                    for opt_class in group.options:
                        if opt_class in class_to_name:
                            group_data["options"].append(class_to_name[opt_class])

                    world_groups.append(group_data)

        else:
            # TODO: Fallback for worlds using traditional dictionaries (if needed)
            continue

        # Bundle the flat options and the groups together per world
        module_parts = world_class.__module__.split(".")
        all_data[world_name] = {
            # module name below "worlds." (== top-level folder inside the .apworld)
            "world_id": module_parts[1] if module_parts[0] == "worlds" and len(module_parts) > 1 else module_parts[0],
            # absolute path of the .apworld, None for worlds loaded from a folder
            "zip_path": str(world_class.zip_path.resolve()) if world_class.zip_path else None,
            "options": world_options,
            "option_groups": world_groups,
        }

        world_version = world_class.world_version.as_simple_string()
        if world_version != "0.0.0":
            all_data[world_name]["world_version"] = world_version

    # Export to a JSON file in the root Archipelago directory
    output_file = os.path.join(os.getcwd(), "apworld_options.json")
    with open(output_file, "w", encoding="utf-8") as f:
        json.dump(all_data, f, indent=2, cls=APWorldEncoder)

    logging.info(f"Options successfully exported to: {output_file}")


# Register the tool as a new component in the Archipelago Launcher
components.append(
    Component(
        display_name="Export APWorld Options",
        func=export_apworld_options,
        description="Export options of all APWorlds",
        component_type=Type.TOOL
    )
)
