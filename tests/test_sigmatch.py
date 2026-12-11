# SPDX-License-Identifier: CC0-1.0

"""Tests for the sigmatch scoring adapter."""

import json
import subprocess
import unittest
from unittest.mock import patch

from core.sigmatch import SigmatchError, score_candidates


class ScoreCandidatesTest(unittest.TestCase):
    """Verify request construction and worker response validation."""

    def setUp(self):
        self.candidates = [
            {"id": "first", "path": "/media/first.png"},
            {"id": "second", "path": "/media/second.gif"},
        ]

    @patch("core.sigmatch.subprocess.run")
    def test_sends_batch_and_returns_ordered_scores(self, run):
        run.return_value = subprocess.CompletedProcess(
            args=[],
            returncode=0,
            stdout=json.dumps(
                {"hash_size": 8, "scores": [
                    {"id": "first", "distance": 0},
                    {"id": "second", "distance": 13.5},
                ]}
            ),
            stderr="",
        )

        scores = score_candidates("sigmatch", 8, "/media/reference.png", self.candidates)

        self.assertEqual(
            scores,
            [{"id": "first", "distance": 0}, {"id": "second", "distance": 13.5}],
        )
        args, kwargs = run.call_args
        self.assertEqual(args[0], ["sigmatch", "score", "--hash-size", "8"])
        self.assertEqual(kwargs["timeout"], 120)
        self.assertEqual(
            json.loads(kwargs["input"]),
            {"reference": "/media/reference.png", "candidates": self.candidates},
        )

    @patch("core.sigmatch.subprocess.run")
    def test_rejects_worker_order_mismatch(self, run):
        run.return_value = subprocess.CompletedProcess(
            args=[],
            returncode=0,
            stdout=json.dumps(
                {"hash_size": 8, "scores": [
                    {"id": "second", "distance": 1},
                    {"id": "first", "distance": 2},
                ]}
            ),
            stderr="",
        )
        with self.assertRaisesRegex(SigmatchError, "order or ids"):
            score_candidates("sigmatch", 8, "reference", self.candidates)

    def test_rejects_invalid_hash_size_before_running(self):
        for hash_size in (8.0, True, False, -8, 64):
            with self.subTest(hash_size=hash_size):
                with patch("core.sigmatch.subprocess.run") as run:
                    with self.assertRaisesRegex(ValueError, "hash_size"):
                        score_candidates(
                            "sigmatch", hash_size, "reference", self.candidates
                        )
                    run.assert_not_called()

    @patch("core.sigmatch.subprocess.run")
    def test_rejects_invalid_distances_independently(self, run):
        for distance in (float("nan"), -1, 65, 10**400):
            with self.subTest(distance=distance):
                run.return_value = subprocess.CompletedProcess(
                    args=[],
                    returncode=0,
                    stdout=json.dumps(
                        {
                            "hash_size": 8,
                            "scores": [
                                {"id": "first", "distance": distance},
                                {"id": "second", "distance": 2},
                            ],
                        }
                    ),
                    stderr="",
                )
                with self.assertRaisesRegex(SigmatchError, "invalid distance"):
                    score_candidates("sigmatch", 8, "reference", self.candidates)

    def test_rejects_duplicate_candidate_ids_before_running(self):
        duplicate = [self.candidates[0], dict(self.candidates[0])]
        with patch("core.sigmatch.subprocess.run") as run:
            with self.assertRaisesRegex(ValueError, "unique"):
                score_candidates("sigmatch", 8, "reference", duplicate)
            run.assert_not_called()

    @patch("core.sigmatch.subprocess.run")
    def test_wraps_worker_failure(self, run):
        run.return_value = subprocess.CompletedProcess(
            args=[], returncode=2, stdout="", stderr="invalid arguments"
        )
        with self.assertRaisesRegex(SigmatchError, "invalid arguments"):
            score_candidates("sigmatch", 8, "reference", self.candidates)


if __name__ == "__main__":
    unittest.main()
