"""How Open WebUI sees the tool, using the stand-in in owui_standin.py."""

import inspect
import unittest

from tests.helpers import ROOT, TreeCase, tool_module
from tests.owui_standin import get_functions_from_tool, parse_frontmatter, tool_spec

SOURCE = (ROOT / "tool.py").read_text(encoding="utf-8")


class Frontmatter(unittest.TestCase):
    def test_required_fields(self):
        meta = parse_frontmatter(SOURCE)
        for key in ("title", "author", "description", "version", "required_open_webui_version", "requirements", "license"):
            self.assertIn(key, meta)
        self.assertEqual(meta["version"], "1.0.0")
        self.assertEqual(meta["requirements"], "regex")
        self.assertTrue(SOURCE.startswith('"""\n'), "the header must start with \"\"\" on its own line")


class Specs(unittest.TestCase):
    def setUp(self):
        self.tool = tool_module.Tools()
        self.specs = {s["name"]: s for s in (tool_spec(f) for f in get_functions_from_tool(self.tool))}

    def test_exactly_four_tools(self):
        self.assertEqual(sorted(self.specs), ["files_find", "files_list", "files_read", "files_search"])

    def test_all_public_methods_are_async(self):
        for name in self.specs:
            self.assertTrue(inspect.iscoroutinefunction(getattr(self.tool, name)), name)

    def test_reserved_arguments_are_hidden(self):
        for spec in self.specs.values():
            for prop in spec["parameters"]["properties"]:
                self.assertFalse(prop.startswith("__"), (spec["name"], prop))

    def test_every_parameter_is_described(self):
        for spec in self.specs.values():
            self.assertGreater(len(spec["description"]), 40, spec["name"])
            self.assertNotIn(":param", spec["description"])
            for prop, schema in spec["parameters"]["properties"].items():
                self.assertTrue(schema.get("description"), (spec["name"], prop))

    def test_types_and_required(self):
        s = self.specs["files_search"]["parameters"]
        self.assertEqual(s["required"], ["query"])
        self.assertEqual(s["properties"]["regex"]["type"], "boolean")
        self.assertEqual(s["properties"]["max_results"]["type"], "integer")
        self.assertEqual(self.specs["files_read"]["parameters"]["required"], ["path"])
        self.assertEqual(self.specs["files_list"]["parameters"]["required"], [])
        self.assertEqual(self.specs["files_find"]["parameters"]["required"], ["pattern"])


class ValvesAndState(TreeCase):
    def test_valves_build_from_saved_values(self):
        v = self.tool.Valves(**{"ROOTS": "/x", "ADMIN_ONLY": False, "MAX_OUTPUT_CHARS": 1000})
        self.assertFalse(v.ADMIN_ONLY)
        self.assertEqual(self.tool.Valves().ROOTS, "")
        self.assertTrue(self.tool.Valves().ADMIN_ONLY)

    def test_no_state_between_calls(self):
        # One instance serves every user: two calls must not affect each other.
        self.call("files_list", path="docs/guide")
        out = self.call("files_read", path="docs/readme.md")
        self.assertIn("Hello world", out)
        before = set(vars(self.tool))
        self.call("files_search", query="x")
        self.assertEqual(set(vars(self.tool)), before)

    def test_model_style_arguments(self):
        # Models sometimes send numbers and booleans as strings.
        out = self.call("files_search", query="TODO", regex="false", context_lines="0", max_results="5")
        self.assertIn("TODO", out)
