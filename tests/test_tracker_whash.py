# SPDX-License-Identifier: CC0-1.0

"""Tests for the tracker's wHash scoring paths."""

import copy
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from pipelines.posts.tracker import tracker_main


class FakePublisher:
    """Stand-in publisher that records planned file uploads."""

    def __init__(self):
        self.upload_calls = []

    def apply_file_uploads(self, items):
        items = list(items)
        self.upload_calls.append(items)
        return {item.file: "dry-run" for item in items}

    def apply_page_edits(self, items):
        return [True] * len(list(items))

    def purge(self):
        pass


class TrackerWhashTest(unittest.TestCase):

    def test_scores_extracted_video_frames(self):
        post = {"id": "example", "videos": ["https://example.invalid/video.mp4"]}
        with (
            mock.patch.object(tracker_main, "curl_cached", return_value="video.mp4"),
            mock.patch.object(tracker_main, "frame_path", return_value="candidate.png"),
            mock.patch.object(
                tracker_main, "_score_paths", return_value=[{"distance": 3}]
            ) as score,
        ):
            result = tracker_main.score_vs_en(post, "reference.png", is_video=True)

        score.assert_called_once_with("reference.png", ["candidate.png"])
        self.assertEqual(result, (3, post["videos"][0], False))

    def test_selects_gif_thresholds_from_media_content(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "image"
            path.write_bytes(b"GIF89a")
            post = {
                "id": "example",
                "images": ["https://example.invalid/image"],
                "videos": [],
                "date_utc": "",
                "timestamp_ms": 0,
                "text": "",
            }
            with (
                mock.patch.object(tracker_main, "_img_path", return_value=str(path)),
                mock.patch.object(
                    tracker_main, "_score_paths", return_value=[{"distance": 40}]
                ),
            ):
                verdict, post_id = tracker_main.match_counterpart(
                    {"timestamp_ms": 0}, "JP", [post], False, str(path)
                )

        self.assertEqual(post_id, post["id"])
        self.assertEqual(verdict["confidence"], "medium")

    def test_scores_late_counterpart_against_saved_still_reference(self):
        post = {
            "id": "123",
            "date_utc": "",
            "timestamp_ms": 100,
            "text": "",
            "images": ["https://example.invalid/jp.png"],
            "videos": [],
            "url": "https://example.invalid/post",
        }
        en_records = {
            "456": {
                "timestamp_ms": 100,
                "series": "Nova Manga",
                "is_video": False,
                "image_url": "https://example.invalid/en.png",
                "row_id": "row",
            },
        }
        pool = {lang: [post] if lang == "JP" else [] for lang in tracker_main.LANGS}
        switches = {
            **tracker_main._SWITCHES,
            "timeline": True,
            "search": False,
        }
        publisher = FakePublisher()
        with mock.patch.multiple(
            tracker_main,
            DRY=True,
            REPORT=copy.deepcopy(tracker_main.REPORT),
            _SWITCHES=switches,
            _BILIBILI={**tracker_main._BILIBILI, "poll_enabled": False},
            load_summaries=mock.Mock(return_value={}),
            load_pool_files=mock.Mock(return_value=({}, {}, {})),
            fetch_pools=mock.Mock(return_value=({"123"}, set())),
            build_pool=mock.Mock(return_value=pool),
            build_index=mock.Mock(return_value=(set(), en_records, {}, {}, {})),
            classify_post=mock.Mock(return_value="Nova Manga"),
            _img_path=mock.Mock(side_effect=["en.png", "jp.png"]),
            _is_gif=mock.Mock(return_value=False),
            _score_paths=mock.Mock(return_value=[{"distance": 0}]),
            load_json=mock.Mock(
                return_value={
                    "renames_check": [{"row_id": "row", "target": "Preview EN.png"}]
                }
            ),
            live_text=mock.Mock(return_value=""),
            Publisher=mock.Mock(return_value=publisher),
            save_records=mock.Mock(),
            log=mock.Mock(),
        ):
            self.assertEqual(tracker_main.main([]), 0)
            tracker_main._score_paths.assert_called_once_with("en.png", ["jp.png"])
        self.assertEqual(len(publisher.upload_calls), 1)
        (item,) = publisher.upload_calls[0]
        self.assertEqual(
            (item.file, item.source_url),
            ("Preview JP.png", post["images"][0]),
        )


if __name__ == "__main__":
    unittest.main()
