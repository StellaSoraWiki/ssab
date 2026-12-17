# SPDX-License-Identifier: CC0-1.0

"""Fan-kit connector parsing tests."""

import unittest
from unittest import mock

from connectors import fankit

_PAGE = {
    "code": 0,
    "data": {
        "count": 2,
        "rows": [
            {
                "id": 200,
                "title": "Pack 2",
                "memeImage": ["https://example.invalid/2a.png"],
                "memeDownload": "https://example.invalid/pack2.zip",
            },
            {
                "id": 100,
                "title": "Pack 1",
                "memeImage": [],
                "memeDownload": "https://example.invalid/pack1.zip",
            },
        ],
    },
}


class ParsePackPageTest(unittest.TestCase):
    def test_rows_are_normalized(self):
        count, rows = fankit.parse_pack_page(_PAGE)
        self.assertEqual(count, 2)
        self.assertEqual(
            rows[0],
            {
                "id": 200,
                "title": "Pack 2",
                "download_url": "https://example.invalid/pack2.zip",
                "image_urls": ["https://example.invalid/2a.png"],
            },
        )

    def test_api_error_raises(self):
        with self.assertRaises(RuntimeError):
            fankit.parse_pack_page({"code": 1, "message": "nope"})


class ListPacksTest(unittest.TestCase):
    def test_pages_until_count_is_reached(self):
        pages = [
            {"code": 0, "data": {"count": 2, "rows": _PAGE["data"]["rows"][:1]}},
            {"code": 0, "data": {"count": 2, "rows": _PAGE["data"]["rows"][1:]}},
        ]
        responses = []
        for page in pages:
            response = mock.Mock()
            response.json.return_value = page
            responses.append(response)
        with mock.patch.object(
            fankit, "_get", side_effect=responses
        ) as get:
            packs = fankit.list_packs("https://example.invalid/")
        self.assertEqual([pack["id"] for pack in packs], [200, 100])
        self.assertEqual(get.call_count, 2)
        self.assertEqual(
            get.call_args_list[0].args[0],
            "https://example.invalid/api/resource/meme",
        )


if __name__ == "__main__":
    unittest.main()
