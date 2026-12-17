# SPDX-License-Identifier: CC0-1.0

"""Sticker pack fetch, manifest, and store tests."""

import io
from pathlib import Path
import tempfile
import unittest
import zipfile

from PIL import Image

from pipelines.stickers import fetch, manifest, store


def _png(color):
    buffer = io.BytesIO()
    Image.new("RGB", (8, 8), color).save(buffer, "PNG")
    return buffer.getvalue()


def _archive(entries):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, data in entries:
            archive.writestr(name, data)
    return buffer.getvalue()


_MANIFEST = {
    "pack": "99",
    "title": "Example",
    "sources": {
        "EN": {"drive_file_id": "en-id"},
        "KR": {"drive_folder_id": "kr-id"},
    },
    "stickers": [],
}
_SOURCES = {
    "EN": {"kind": "google_drive", "language": "EN"},
    "KR": {"kind": "google_drive", "language": "KR"},
}


class ManifestTest(unittest.TestCase):
    def test_shipped_pack18_manifest_loads(self):
        loaded = manifest.load_manifest(18)
        self.assertEqual(loaded["pack"], "18")
        self.assertEqual(
            loaded["sources"]["JP"], {"fankit_pack": 23}
        )
        self.assertEqual(len(loaded["stickers"]), 16)
        self.assertEqual(
            loaded["stickers"][11],
            {
                "character": "Chaton",
                "id": 4,
                "categories": ["Chaton", "Kasimira"],
            },
        )
        self.assertEqual(loaded["stickers"][15]["character"], "Minova")

    def test_unknown_pack_raises(self):
        with self.assertRaises(RuntimeError):
            manifest.load_manifest("no-such-pack")

    def test_sticker_row_needs_character_and_id(self):
        with self.assertRaises(ValueError):
            manifest.validate_manifest(
                {"pack": "1", "stickers": [{"id": 1}]}
            )


class UnpackArchiveTest(unittest.TestCase):
    def test_images_only_in_natural_order(self):
        data = _archive(
            [
                ("pack/10.png", _png("red")),
                ("pack/2.png", _png("green")),
                ("pack/Thumbs.db", b"junk"),
            ]
        )
        entries = fetch.unpack_archive(data)
        self.assertEqual(
            [entry["name"] for entry in entries], ["2.png", "10.png"]
        )

    def test_unreadable_archive_raises(self):
        with self.assertRaises(RuntimeError):
            fetch.unpack_archive(b"not an archive")


class FetchPackTest(unittest.TestCase):
    def test_fetch_records_files_sheets_and_exceptions(self):
        en_archive = _archive(
            [
                ("pack/01.png", _png("red")),
                ("pack/02.png", _png("green")),
            ]
        )

        def adapter(definition, locator):
            if "drive_file_id" in locator:
                return {
                    "archive": {"name": "pack.zip", "data": en_archive}
                }
            return {
                "files": [
                    {"name": "b.png", "data": _png("blue")},
                    {"name": "a.png", "data": _png("red")},
                    {"name": "notes.txt", "data": b"junk"},
                ]
            }

        with tempfile.TemporaryDirectory() as directory:
            data_dir = Path(directory)
            report = fetch.fetch_pack(
                _MANIFEST,
                _SOURCES,
                {"google_drive": adapter},
                data_dir=data_dir,
            )
            self.assertEqual(
                [row["name"] for row in report["files"]["EN"]],
                ["01.png", "02.png"],
            )
            self.assertEqual(
                [row["name"] for row in report["files"]["KR"]],
                ["a.png", "b.png"],
            )
            # JP has no locator in the manifest and CN has no
            # declared channel; both report instead of guessing
            self.assertTrue(
                any(item.startswith("JP:") for item in report["exceptions"])
            )
            self.assertTrue(
                any(item.startswith("CN:") for item in report["exceptions"])
            )
            self.assertTrue(report["sheets"]["EN"].exists())
            self.assertTrue(
                (data_dir / "sticker_raw" / "pack99-en.zip").exists()
            )
            recorded = store.load_pack("99", data_dir=data_dir)
            self.assertEqual(recorded["title"], "Example")
            self.assertEqual(len(recorded["files"]["EN"]), 2)
            self.assertEqual(
                recorded["archives"]["EN"]["name"], "pack99-en.zip"
            )
            self.assertNotIn("KR", recorded["archives"])

    def test_failed_language_reports_and_others_continue(self):
        def adapter(definition, locator):
            if "drive_file_id" in locator:
                raise RuntimeError("not public")
            return {"files": [{"name": "a.png", "data": _png("red")}]}

        with tempfile.TemporaryDirectory() as directory:
            report = fetch.fetch_pack(
                _MANIFEST,
                _SOURCES,
                {"google_drive": adapter},
                data_dir=Path(directory),
            )
        self.assertNotIn("EN", report["files"])
        self.assertIn("KR", report["files"])
        self.assertTrue(
            any("not public" in item for item in report["exceptions"])
        )


if __name__ == "__main__":
    unittest.main()
