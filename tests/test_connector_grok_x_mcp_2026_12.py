# SPDX-License-Identifier: CC0-1.0

"""Contract tests for the grok_x_mcp_2026_12 connector.

The fixture is a raw dump file in the format the connector reads;
the tests copy it into a temporary inbox so they run offline.
"""

import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest import mock

from connectors import grok_x_mcp_2026_12 as connector

FIXTURE = (
    Path(__file__).resolve().parent
    / "fixtures"
    / "grok_x_mcp_2026_12_sample.txt"
)
EN_POST = "2129048126455439653"
JP_POST = "2129138709685821488"


class GrokXMcp202612ContractTest(unittest.TestCase):

    def setUp(self):
        self.inbox = tempfile.TemporaryDirectory()
        self.addCleanup(self.inbox.cleanup)
        shutil.copy(FIXTURE, Path(self.inbox.name) / "grok-x-sample.txt")
        self.source = {
            "kind": "grok-x-mcp-2026-12",
            "account": "@StellaSoraEN",
            "language": "EN",
            "endpoint": self.inbox.name,
        }

    def test_poll_emits_new_records_and_tracks_state(self):
        records, state = connector.poll("grok_en", self.source, {})
        self.assertEqual([r["post_id"] for r in records], [EN_POST])
        self.assertEqual(state["seen_ids"], [EN_POST])
        self.assertEqual(records[0]["format"], "grok-x-mcp-2026-12")
        self.assertIn("Main Post:", records[0]["raw_text"])

    def test_poll_skips_records_the_state_already_knows(self):
        _, state = connector.poll("grok_en", self.source, {})
        records, next_state = connector.poll("grok_en", self.source, state)
        self.assertEqual(records, [])
        self.assertEqual(next_state, state)

    def test_poll_streams_records_through_on_record(self):
        streamed = []
        records, _ = connector.poll(
            "grok_en", self.source, {}, on_record=streamed.append
        )
        self.assertEqual(records, [])
        self.assertEqual([r["post_id"] for r in streamed], [EN_POST])

    def test_poll_reads_only_the_source_account(self):
        source = dict(self.source, account="@StellaSoraJP", language="JP")
        records, _ = connector.poll("grok_jp", source, {})
        self.assertEqual([r["post_id"] for r in records], [JP_POST])

    def test_poll_reads_the_inbox_from_the_environment(self):
        source = {
            "kind": "grok-x-mcp-2026-12",
            "account": "@StellaSoraEN",
            "language": "EN",
        }
        with mock.patch.dict(
            os.environ, {connector.INBOX_ENV: self.inbox.name}
        ):
            records, _ = connector.poll("grok_en", source, {})
        self.assertEqual([r["post_id"] for r in records], [EN_POST])

    def test_poll_without_an_inbox_raises(self):
        source = {"account": "@StellaSoraEN", "language": "EN"}
        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(RuntimeError):
                connector.poll("grok_en", source, {})
        missing = dict(self.source, endpoint="/nonexistent-inbox")
        with self.assertRaises(RuntimeError):
            connector.poll("grok_en", missing, {})


if __name__ == "__main__":
    unittest.main()
