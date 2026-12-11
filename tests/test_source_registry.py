# SPDX-License-Identifier: CC0-1.0

"""Tests for the source registry scaffolding tool.

The generator runs against a temporary directory tree patched
over the tool's path constants, so the real tree is never touched.
"""

import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from core.config import ROOT


def _registry_tool():
    path = ROOT / "tools" / "source_registry.py"
    spec = importlib.util.spec_from_file_location("source_registry", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class ModuleNameTest(unittest.TestCase):

    def setUp(self):
        self.tool = _registry_tool()

    def test_dashed_kind_maps_to_an_underscored_module(self):
        self.assertEqual(
            self.tool._module_name("grok-x-mcp-2026-12"),
            "grok_x_mcp_2026_12",
        )

    def test_existing_kinds_map_to_themselves(self):
        for kind in ("pacchi_search", "pacchi_timeline", "bilibili_feed"):
            self.assertEqual(self.tool._module_name(kind), kind)

    def test_unusable_kinds_map_to_none(self):
        for kind in ("2026-12", "has space", "class", "a.b"):
            self.assertIsNone(self.tool._module_name(kind), kind)


class AddConnectorTest(unittest.TestCase):

    def setUp(self):
        self.tool = _registry_tool()
        self.scratch = tempfile.TemporaryDirectory()
        self.addCleanup(self.scratch.cleanup)
        root = Path(self.scratch.name)
        self.dirs = {
            "ROOT": root,
            "ADAPTERS_DIR": root / "connectors",
            "TESTS_DIR": root / "tests",
            "FIXTURES_DIR": root / "tests" / "fixtures",
            "FLAGS_DIR": root / "flags" / "connectors",
        }
        for directory in self.dirs.values():
            if directory != root:
                directory.mkdir(parents=True, exist_ok=True)
        patcher = mock.patch.multiple(self.tool, **self.dirs)
        self.addCleanup(patcher.stop)
        patcher.start()

    def _assert_scaffold(self, module):
        connector = self.dirs["ADAPTERS_DIR"] / f"{module}.py"
        test = self.dirs["TESTS_DIR"] / f"test_connector_{module}.py"
        fixture = self.dirs["FIXTURES_DIR"] / f"{module}_records.json"
        flags = self.dirs["FLAGS_DIR"] / f"{module}.yaml"
        for path in (connector, test, fixture, flags):
            self.assertTrue(path.is_file(), path)
        compile(
            connector.read_text(encoding="utf-8"), str(connector), "exec"
        )
        self.assertIn(
            f"from connectors import {module}",
            test.read_text(encoding="utf-8"),
        )

    def test_add_connector_scaffolds_a_dashed_kind(self):
        self.assertEqual(self.tool.add_connector("throwaway-x-1"), 0)
        self._assert_scaffold("throwaway_x_1")
        # A second run refuses instead of overwriting the scaffold
        self.assertEqual(self.tool.add_connector("throwaway-x-1"), 1)

    def test_add_connector_scaffolds_an_existing_style_kind(self):
        self.assertEqual(self.tool.add_connector("throwaway_kind"), 0)
        self._assert_scaffold("throwaway_kind")

    def test_add_connector_refuses_an_unmappable_kind(self):
        self.assertEqual(self.tool.add_connector("2026-12"), 1)
        self.assertEqual(list(self.dirs["ADAPTERS_DIR"].iterdir()), [])


class GrokKindValidationTest(unittest.TestCase):

    def setUp(self):
        self.tool = _registry_tool()

    def test_grok_kind_requires_account_and_language(self):
        definition = {
            "kind": "grok-x-mcp-2026-12",
            "enabled": True,
            "account": "@StellaSoraEN",
        }
        errors = self.tool._validate_source("grok_en", definition)
        self.assertTrue(any("language" in e for e in errors), errors)
        complete = dict(definition, language="EN")
        self.assertEqual(self.tool._validate_source("grok_en", complete), [])


if __name__ == "__main__":
    unittest.main()
