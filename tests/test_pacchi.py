"""Verify how Pacchi fetches handle browser challenges and rate limits."""

import unittest
from unittest.mock import patch

from connectors import pacchi


class PacchiFetchTest(unittest.TestCase):

    def test_browser_challenge_stops_without_retry(self):
        url = "https://feed.example.invalid/account"
        body = b'<script id="anubis_challenge" type="application/json">{}</script>'
        for status in (200, 403, 429):
            with self.subTest(status=status):
                with patch.object(
                    pacchi, "_curl_once", return_value=(0, body, status)
                ) as fetch:
                    with self.assertRaisesRegex(
                        pacchi.PacchiError, "Anubis browser challenge"
                    ):
                        pacchi.curl_pacchi(url)
                    fetch.assert_called_once_with(url)

    def test_rate_limit_still_retries(self):
        url = "https://feed.example.invalid/account"
        responses = [(0, b"Too many requests", 429), (0, b"timeline", 200)]
        with (
            patch.object(pacchi, "_curl_once", side_effect=responses) as fetch,
            patch.object(pacchi.time, "sleep") as sleep,
        ):
            self.assertEqual(pacchi.curl_pacchi(url), b"timeline")
            self.assertEqual(fetch.call_count, 2)
            sleep.assert_called_once()
