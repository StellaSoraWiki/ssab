# SPDX-License-Identifier: CC0-1.0

"""Google Drive connector parsing tests."""

import unittest

from connectors import google_drive

_FOLDER_VIEW = """
<div class="flip-entry" id="entry-abc123_-XYZ">
  <div class="flip-entry-title">Kaede &amp; Chaton 1.png</div>
</div>
<div class="flip-entry" id="entry-def456">
  <div class="flip-entry-title">  Minerva 2.png </div>
</div>
"""


class FileIdFromUrlTest(unittest.TestCase):
    def test_folder_url(self):
        self.assertEqual(
            google_drive.file_id_from_url(
                "https://drive.google.com/drive/folders/abc123"
                "?usp=sharing"
            ),
            "abc123",
        )

    def test_file_url(self):
        self.assertEqual(
            google_drive.file_id_from_url(
                "https://drive.google.com/file/d/xyz789/view"
            ),
            "xyz789",
        )

    def test_download_url(self):
        self.assertEqual(
            google_drive.file_id_from_url(
                "https://drive.usercontent.google.com/download"
                "?id=abc123&export=download"
            ),
            "abc123",
        )

    def test_url_without_id_raises(self):
        with self.assertRaises(RuntimeError):
            google_drive.file_id_from_url("https://drive.google.com/")


class ParseFolderViewTest(unittest.TestCase):
    def test_entries_keep_order_and_unescape_names(self):
        self.assertEqual(
            google_drive.parse_folder_view(_FOLDER_VIEW),
            [
                {"id": "abc123_-XYZ", "name": "Kaede & Chaton 1.png"},
                {"id": "def456", "name": "Minerva 2.png"},
            ],
        )

    def test_bytes_document(self):
        entries = google_drive.parse_folder_view(
            _FOLDER_VIEW.encode("utf-8")
        )
        self.assertEqual(len(entries), 2)

    def test_empty_view_raises(self):
        with self.assertRaises(RuntimeError):
            google_drive.parse_folder_view("<html>sign in</html>")


if __name__ == "__main__":
    unittest.main()
