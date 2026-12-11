# SPDX-License-Identifier: CC0-1.0

"""Tests for the tracker's CN (Bilibili) counterpart support."""

import unittest
from unittest import mock

from pipelines.posts.tracker import tracker_main as tr


def _post(pid, timestamp_ms=1000, text="", images=None, url=None):
    return {
        "account": "acct",
        "id": pid,
        "timestamp_ms": timestamp_ms,
        "date_utc": "2026-01-01T00:00:00Z",
        "text": text,
        "images": images or [],
        "videos": [],
        "url": url or f"https://www.bilibili.com/opus/{pid}",
    }


class CnClassifyTest(unittest.TestCase):
    def test_misti_header(self):
        post = _post("1", text="✧雾语的调查日记 | 枫篇\n正文")
        self.assertEqual(
            tr.classify_post(post, "CN"), "Misti's Investigation Journal"
        )

    def test_nova_header_is_combined(self):
        post = _post("1", text="✧诺瓦涂鸦 | 虹色\n正文")
        self.assertEqual(tr.classify_post(post, "CN"), "Nova (CN)")

    def test_no_header_is_none(self):
        post = _post("1", text="壁纸放送\n正文")
        self.assertIsNone(tr.classify_post(post, "CN"))

    def test_header_compatibility(self):
        misti = _post("1", text="✧雾语的调查日记 | 枫篇")
        nova = _post("2", text="✧诺瓦涂鸦 | 虹色")
        plain = _post("3", text="没有标题")
        self.assertTrue(
            tr.cn_header_compatible(misti, "Misti's Investigation Journal")
        )
        self.assertFalse(tr.cn_header_compatible(misti, "Nova Manga"))
        self.assertTrue(tr.cn_header_compatible(nova, "Nova Doodles"))
        self.assertIsNone(tr.cn_header_compatible(plain, "Nova Manga"))


class CnMatchTest(unittest.TestCase):
    def test_match_uses_bilibili_url_and_header_filter(self):
        en = _post("9", timestamp_ms=1000)
        good = _post(
            "100",
            timestamp_ms=1000,
            text="✧雾语的调查日记 | 枫篇",
            images=["https://img.example/good.png"],
        )
        wrong_series = _post(
            "101",
            timestamp_ms=1000,
            text="✧诺瓦涂鸦 | 虹色",
            images=["https://img.example/wrong.png"],
        )

        def fake_score(post, reference_path, is_video):
            return (0 if post["id"] == "100" else 1, 0, False)

        with mock.patch.object(tr, "score_vs_en", side_effect=fake_score):
            entry, used = tr.match_counterpart(
                en,
                "CN",
                [wrong_series, good],
                False,
                "ref.png",
                series="Misti's Investigation Journal",
            )
        self.assertEqual(used, "100")
        self.assertEqual(entry["url"], "https://www.bilibili.com/opus/100")
        self.assertEqual(entry["image_url"], "https://img.example/good.png")

    def test_match_skips_posts_without_images(self):
        en = _post("9", timestamp_ms=1000)
        empty = _post("100", timestamp_ms=1000, images=[])
        with mock.patch.object(tr, "score_vs_en") as score:
            entry, used = tr.match_counterpart(
                en, "CN", [empty], False, "ref.png", series="Nova Manga"
            )
        score.assert_not_called()
        self.assertIsNone(used)
        self.assertIsNone(entry["post_id"])


class ScoreFailureTest(unittest.TestCase):
    def test_undecodable_candidate_scores_as_unmatched(self):
        from core.sigmatch import SigmatchError

        post = _post("5", images=["https://img.example/bad.png"])
        with mock.patch.object(
            tr, "_score_paths", side_effect=SigmatchError("bad png")
        ):
            self.assertEqual(
                tr.score_vs_en(post, "ref.png", False), (None, None, False)
            )

    def test_failed_download_scores_as_unmatched(self):
        post = _post("5", images=["https://img.example/gone.png"])
        with mock.patch.object(
            tr, "_img_path", side_effect=RuntimeError("download failed")
        ):
            self.assertEqual(
                tr.score_vs_en(post, "ref.png", False), (None, None, False)
            )


class CnTextAndBlockTest(unittest.TestCase):
    def test_swap_cats_cn(self):
        cats = ["[[Category:Official manga]]", "[[Category:English images]]"]
        self.assertEqual(
            tr.swap_cats(cats, "CN"),
            ["[[Category:Official manga]]", "[[Category:Chinese images]]"],
        )

    def test_parent_form_on_extension_mismatch(self):
        text = tr.cn_file_text(
            False,
            "https://www.bilibili.com/opus/7",
            ["[[Category:Official manga]]"],
            "Nova Manga X EN.jpg",
            "Nova Manga X CN.png",
        )
        self.assertTrue(
            text.startswith("{{Sticker|parent=File:Nova Manga X EN.jpg}}")
        )

    def test_plain_form_on_same_extension(self):
        text = tr.cn_file_text(
            False,
            "https://www.bilibili.com/opus/7",
            [],
            "Nova Manga X EN.jpg",
            "Nova Manga X CN.jpg",
        )
        self.assertTrue(text.startswith("{{Sticker}}\n"))

    def test_smp_block_orders_cn_last(self):
        template = (
            "|-\n|Title\n|\nDesc\n"
            "|[https://x.com/StellaSoraEN/status/1 EN]\n"
            "|[[File:X EN.jpg|center|frameless|74x74px]]"
        )
        block = tr.build_smp_block(
            template,
            "Title",
            "Desc",
            {
                "CN": "https://www.bilibili.com/opus/5",
                "EN": "https://x.com/StellaSoraEN/status/1",
                "JP": "https://x.com/StellaSoraJP/status/2",
            },
            "X EN.jpg",
            False,
        )
        links_line = [ln for ln in block.split("\n") if "opus/5" in ln][0]
        self.assertLess(links_line.index(" EN]"), links_line.index(" JP]"))
        self.assertLess(links_line.index(" JP]"), links_line.index(" CN]"))

    def test_cn_counterpart_is_active(self):
        self.assertIn("CN", tr.MATCH_LANGS)
        self.assertIn("CN", tr.POOL_LANGS)
        self.assertNotIn("CN", tr.LANGS)


if __name__ == "__main__":
    unittest.main()
