# SPDX-License-Identifier: CC0-1.0

"""Tests for the grok-x-mcp-2026-12 format parser.

Fixtures are blocks carved from one real dump; the golden test
parses the archived dump in the data area and checks the record
count per account.
"""

from pathlib import Path
import unittest

from core.config import ROOT
from pipelines.posts import grok_x_mcp_2026_12 as parser

FIXTURES = Path(__file__).resolve().parent / "fixtures"
ARCHIVE = ROOT / "data" / "grok_raw" / "2026-12-05_19.21.48.txt"
RECORD_KEYS = {
    "format",
    "post_id",
    "conversation_id",
    "account",
    "author",
    "timestamp",
    "type",
    "content",
    "content_truncated",
    "media",
    "quoted_post_id",
    "quoted_text",
}


def _fixture(name):
    path = FIXTURES / f"grok_x_mcp_2026_12_{name}.txt"
    return path.read_text(encoding="utf-8")


def _only_record(name):
    records, errors = parser.parse_blocks(_fixture(name))
    if errors or len(records) != 1:
        raise AssertionError(f"{name}: records={records} errors={errors}")
    return records[0]


class GrokParseGoldenTest(unittest.TestCase):

    def test_archived_dump_parses_to_unique_records(self):
        text = ARCHIVE.read_text(encoding="utf-8")
        blocks = list(parser.frame_blocks(text))
        self.assertEqual(len(blocks), 59)
        records, errors = parser.parse_blocks(text)
        self.assertEqual(errors, [])
        self.assertEqual(len(records), 56)
        per_account = {}
        for record in records:
            account = record["account"]
            per_account[account] = per_account.get(account, 0) + 1
        self.assertEqual(
            per_account,
            {"@StellaSoraEN": 19, "@StellaSoraJP": 19, "@StellaSoraKR": 18},
        )
        for record in records:
            self.assertEqual(record["format"], "grok-x-mcp-2026-12")
            self.assertEqual(set(record), RECORD_KEYS)
            self.assertTrue(record["timestamp"].endswith("+00:00"))


class GrokParseFixtureTest(unittest.TestCase):

    def test_original_post_fields(self):
        records, errors = parser.parse_blocks(_fixture("sample"))
        self.assertEqual(errors, [])
        record = next(r for r in records if r["account"] == "@StellaSoraEN")
        self.assertEqual(record["post_id"], "2129048126455439653")
        self.assertEqual(record["conversation_id"], "2129048126455439653")
        self.assertEqual(record["account"], "@StellaSoraEN")
        self.assertEqual(record["author"], "Stella Sora")
        self.assertEqual(record["timestamp"], "2026-12-05T03:00:03+00:00")
        self.assertEqual(record["type"], "original")
        self.assertFalse(record["content_truncated"])
        self.assertEqual(
            record["content"],
            "✧Event Celebration: Sweetness Brewing, Rich as Wine\n"
            "\n"
            "We are only Petal Bloom when we are all together~ Hope "
            "the peaceful days never end.\n"
            "\n"
            "Redemption Code for Version 2.2: KAEDE\n"
            "\n"
            "#StellaSora #Yostar",
        )
        self.assertEqual(
            record["media"],
            [
                {
                    "type": "photo",
                    "url": "https://pbs.twimg.com/media/HYsCCphaUAAaUxk.jpg",
                }
            ],
        )
        self.assertIsNone(record["quoted_post_id"])
        self.assertEqual(record["quoted_text"], "")

    def test_quote_post_keeps_the_quoted_post_nested(self):
        record = _only_record("quote")
        self.assertEqual(record["type"], "quote")
        self.assertEqual(record["quoted_post_id"], "2128052803696566311")
        self.assertIn("【💿ロスレコピックアップ開催💿】", record["quoted_text"])
        self.assertTrue(
            record["content"].startswith("【💿ロスレコピックアップ開催中💿】")
        )
        # The quoted post's media is not the quoting post's media
        self.assertEqual(record["media"], [])

    def test_repost_is_flagged_and_its_truncation_noted(self):
        record = _only_record("repost")
        self.assertEqual(record["type"], "repost")
        self.assertTrue(record["content"].startswith("RT @eeo_store:"))
        self.assertTrue(record["content_truncated"])
        self.assertTrue(record["content"].endswith("…"))

    def test_thread_reply_is_a_reply(self):
        record = _only_record("thread_reply")
        self.assertEqual(record["type"], "reply")
        self.assertEqual(record["post_id"], "2127598990279815635")
        self.assertEqual(record["conversation_id"], "2127598566160072812")
        self.assertIn("youtube.com/watch?v=7fKLgvSfmTU", record["content"])

    def test_no_media_line_means_no_media(self):
        record = _only_record("no_media")
        self.assertEqual(record["media"], [])

    def test_multi_media_post_keeps_every_item(self):
        record = _only_record("multi_media")
        self.assertEqual(len(record["media"]), 4)
        self.assertTrue(
            all(item["type"] == "photo" for item in record["media"])
        )
        self.assertEqual(
            record["media"][0]["url"],
            "https://pbs.twimg.com/media/HYxVP8daEAAd6aP.jpg",
        )

    def test_duplicate_blocks_parse_to_one_record(self):
        records, errors = parser.parse_blocks(_fixture("duplicate"))
        self.assertEqual(errors, [])
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["post_id"], "2128052804639953098")

    def test_a_bad_block_is_reported_and_the_batch_continues(self):
        text = _fixture("thread_reply") + (
            "\nMain Post:\n"
            "- Author: Stella Sora - @StellaSoraEN\n"
            "- Timestamp: Tue, 01 Dec 2026 03:00:01 GMT\n"
            "- Content: no identifier on this block\n"
        )
        records, errors = parser.parse_blocks(text)
        self.assertEqual(len(records), 1)
        self.assertEqual(len(errors), 1)
        self.assertIn("post_id", errors[0]["error"])

    def test_parse_block_raises_naming_the_missing_field(self):
        with self.assertRaises(ValueError) as caught:
            parser.parse_block("Main Post:\n- Content: nothing else\n")
        self.assertIn("post_id", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
