# SPDX-License-Identifier: CC0-1.0

"""Tests for the SMP hunt's registry-derived search map.

The hunt pages Pacchi searches to exhaustion (a backfill), which
the runtime's incremental poll cannot express; its search
definitions, though, come from the same registry sources the
tracker polls, grouped by series label.
"""

import importlib
import os
import unittest
from unittest import mock

_ENV = {
    "PACCHI_BASE": "https://pacchi.example.invalid",
    "X_ACCOUNT_EN": "en_account",
    "X_ACCOUNT_JP": "jp_account",
    "X_ACCOUNT_KR": "kr_account",
    "BILIBILI_ACCOUNT": "cn_account",
}


class SmpHuntSearchesTest(unittest.TestCase):
    def test_searches_come_from_the_registry(self):
        with mock.patch.dict(os.environ, _ENV):
            hunt = importlib.import_module(
                "pipelines.posts.smp.smp_step2_hunt"
            )
            hunt = importlib.reload(hunt)
        self.assertEqual(
            set(hunt.SEARCHES),
            {
                "nova_manga",
                "nova_doodles",
                "misti",
                "trekker_tidbits",
                "client_observation",
                "nova_combined_kr",
                "stickers",
            },
        )
        self.assertEqual(hunt.SEARCHES["nova_manga"]["EN"], ["Nova Manga"])
        self.assertEqual(
            hunt.SEARCHES["misti"]["KR"],
            [
                "미스티인 취재 일기",
                "미스티의 취재 일기",
                "미스티 취재 일기",
                "취재 일기",
            ],
        )
        self.assertEqual(
            hunt.SEARCHES["client_observation"],
            {"EN": ["Client Observation Report"]},
        )


if __name__ == "__main__":
    unittest.main()
