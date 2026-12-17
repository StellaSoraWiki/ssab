# SPDX-License-Identifier: CC0-1.0

"""Validate the shipped flags files against the flags schemas.

Every flags file must match the key and type spec for its area in
core/flags_schema.py, so an unknown key or a wrong-typed value
fails the suite with the file and key named.
"""

import shutil
from pathlib import Path
import tempfile
import unittest

from core.config import ROOT
from core.flags_schema import validate_area, validate_flags

_VALID_NEWS = {
    "switches": {
        "dump": True,
        "extract": True,
        "generate": True,
        "upload": True,
    },
    "detail_pause_seconds": 1.0,
    "incremental_pages": 10,
    "list_page_size": 100,
    "banner_utc_offset": "-07:00",
}

_VALID_CONNECTOR = {
    "switches": {"poll": True},
    "spacing_seconds": 1.0,
    "transport_attempts": 3,
    "timeout_seconds": 60,
}


class ShippedFlagsSchemaTest(unittest.TestCase):

    def test_shipped_flags_match_their_schemas(self):
        self.assertEqual(validate_flags(ROOT), [])

    def test_a_broken_shipped_key_fails_validation(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            shutil.copytree(ROOT / "flags", root / "flags")
            path = root / "flags" / "sources" / "posts.yaml"
            with path.open("a", encoding="utf-8") as stream:
                stream.write("\nbogus_key: 1\n")
            errors = validate_flags(root)
        self.assertTrue(
            any(
                "flags/sources/posts.yaml" in error
                and "bogus_key" in error
                for error in errors
            ),
            errors,
        )


class FlagsSchemaRulesTest(unittest.TestCase):

    def test_valid_area_passes(self):
        self.assertEqual(validate_area("sources/news", _VALID_NEWS), [])

    def test_unknown_key_is_named(self):
        data = {**_VALID_NEWS, "bogus": 1}
        errors = validate_area("sources/news", data)
        self.assertEqual(len(errors), 1)
        self.assertIn("flags/sources/news.yaml", errors[0])
        self.assertIn("bogus", errors[0])

    def test_wrong_type_is_named(self):
        data = {**_VALID_NEWS, "list_page_size": "100"}
        errors = validate_area("sources/news", data)
        self.assertEqual(len(errors), 1)
        self.assertIn("list_page_size", errors[0])

    def test_missing_key_is_named(self):
        data = {key: value for key, value in _VALID_NEWS.items()
                if key != "list_page_size"}
        errors = validate_area("sources/news", data)
        self.assertEqual(len(errors), 1)
        self.assertIn("list_page_size", errors[0])

    def test_nested_key_is_named_with_its_path(self):
        data = {
            **_VALID_NEWS,
            "switches": {**_VALID_NEWS["switches"], "dump": "yes"},
        }
        errors = validate_area("sources/news", data)
        self.assertEqual(len(errors), 1)
        self.assertIn("switches.dump", errors[0])

    def test_boolean_is_not_an_integer(self):
        data = {**_VALID_NEWS, "list_page_size": True}
        errors = validate_area("sources/news", data)
        self.assertEqual(len(errors), 1)
        self.assertIn("list_page_size", errors[0])

    def test_sticker_map_value_type_is_named(self):
        import yaml

        with (ROOT / "flags" / "sources" / "stickers.yaml").open(
            encoding="utf-8"
        ) as stream:
            data = yaml.safe_load(stream)
        data["character_data_paths"] = {"EN": 1}
        errors = validate_area("sources/stickers", data)
        self.assertEqual(len(errors), 1)
        self.assertIn("character_data_paths.EN", errors[0])

    def test_area_without_a_schema_is_named(self):
        errors = validate_area("sources/unknown", {})
        self.assertEqual(len(errors), 1)
        self.assertIn("flags/sources/unknown.yaml", errors[0])

    def test_generated_connector_uses_the_generic_spec(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            module = root / "connectors" / "demo_feed.py"
            module.parent.mkdir(parents=True)
            module.write_text('"""Demo connector."""\n', encoding="utf-8")
            self.assertEqual(
                validate_area("connectors/demo_feed", _VALID_CONNECTOR,
                              root),
                [],
            )
            data = {**_VALID_CONNECTOR, "bogus": 1}
            errors = validate_area("connectors/demo_feed", data, root)
            self.assertEqual(len(errors), 1)
            self.assertIn("bogus", errors[0])


if __name__ == "__main__":
    unittest.main()
