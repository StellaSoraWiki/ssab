# SPDX-License-Identifier: CC0-1.0

"""Tests for matching classified uploads to video anchors"""

import unittest

from pipelines.videos import match

NOW = "2026-12-11T12:00:00+00:00"
ALIASES = match.load_aliases()


def anchor(kind, name, date="2026-12-01T03:00:00+00:00"):
    return {"kind": kind, "name": name, "date": date, "post_id": "a1"}


def upload(video_id, language, title,
            published="2026-12-01T03:00:00+00:00", form="watch"):
    return {
        "post_id": video_id,
        "language": language,
        "title": title,
        "published": published,
        "form": form,
    }


def kaede_pv_uploads():
    return {
        "EN": [upload(
            "7fKLgvSfmTU", "EN",
            "Stella Sora Trekker PV | Kaede: A Tender Trouble")],
        # JP landed five days after the announcement
        "JP": [upload(
            "hnJ0C9X4qqs", "JP", "【ステラソラ】カエデ PV",
            "2026-12-06T10:58:35+00:00")],
        "KR": [upload(
            "rEriEAjPS0c", "KR", "[스텔라 소라] 특별 PV '카에데'")],
        "CHT": [upload(
            "cGG_DBI_oQo", "CHT",
            "《星塔旅人》楓角色PV｜「溫柔的煩惱」")],
    }


def kaede_cn_posts():
    return [{
        "id": "cn1",
        "date_utc": "2026-12-01T03:00:00+00:00",
        "text": "《星塔旅人》枫角色PV\nPV传送门→BV1Ht19zXE8r",
    }]


class LoadAliasesTest(unittest.TestCase):
    def test_known_entries(self):
        self.assertEqual(ALIASES["Welcome Home"], "Welcome Back")
        self.assertEqual(
            ALIASES["Sweetness Brewing, Rich as Wine"],
            "A Riot of Blooms, A Scent of Sweetbrew")


class MatchAnchorsTest(unittest.TestCase):
    def test_complete_filing(self):
        result = match.match_anchors(
            [anchor("trekker_pv", "Kaede")], kaede_pv_uploads(),
            kaede_cn_posts(), ALIASES, NOW)
        self.assertEqual(result["filed"], {"trekker_pv:Kaede": {
            "EN": ["7fKLgvSfmTU"],
            "JP": ["hnJ0C9X4qqs"],
            "KR": ["rEriEAjPS0c"],
            "CN": ["BV1Ht19zXE8r"],
            "CHT": ["cGG_DBI_oQo"],
        }})
        self.assertEqual(result["exceptions"], [])
        self.assertEqual(result["unmatched"], [])

    def test_alias_resolves_page_and_en_title(self):
        uploads = {"EN": [upload(
            "FQdENdsmcdA", "EN",
            '🌟Stella Sora Runic Disc – "Welcome Home" Preview🌟',
            "2026-12-11T09:00:09+00:00")]}
        result = match.match_anchors(
            [anchor("disc_preview", "Welcome Home",
                "2026-12-11T09:00:00+00:00")],
            uploads, [], ALIASES, NOW)
        self.assertEqual(
            result["filed"]["disc_preview:Welcome Back"]["EN"],
            ["FQdENdsmcdA"])
        # Missing languages are inside the grace period
        self.assertEqual(result["exceptions"], [])

    def test_missing_language_exceptions_after_seven_days(self):
        result = match.match_anchors(
            [anchor("trekker_pv", "Kaede")], {}, [], ALIASES,
            "2026-12-09T03:00:01+00:00")
        self.assertEqual(len(result["exceptions"]), 5)
        self.assertIn(
            "trekker_pv:Kaede: CN video missing", result["exceptions"])

    def test_outside_window_does_not_file(self):
        uploads = kaede_pv_uploads()
        uploads["JP"][0]["published"] = "2026-12-20T00:00:00+00:00"
        result = match.match_anchors(
            [anchor("trekker_pv", "Kaede")], uploads,
            kaede_cn_posts(), ALIASES, "2026-12-05T00:00:00+00:00")
        self.assertNotIn("JP", result["filed"]["trekker_pv:Kaede"])
        self.assertEqual(
            [u["post_id"] for u in result["unmatched"]],
            ["hnJ0C9X4qqs"])

    def test_ambiguous_candidates_exception_not_guess(self):
        uploads = kaede_pv_uploads()
        uploads["KR"].append(upload(
            "otherKR0000", "KR", "[스텔라 소라] 특별 PV '다른'"))
        result = match.match_anchors(
            [anchor("trekker_pv", "Kaede")], uploads,
            kaede_cn_posts(), ALIASES, NOW)
        self.assertNotIn("KR", result["filed"]["trekker_pv:Kaede"])
        self.assertTrue(any(
            "2 KR candidates" in text for text in result["exceptions"]))
        self.assertEqual(result["unmatched"], [])

    def test_jp_disc_flavours_both_file(self):
        uploads = {"JP": [
            upload("sa_S9B7KuZs", "JP",
                "【ステラソラ】ロスレコ「おかえりなさい」楽曲紹介動画(試聴版)",
                "2026-12-11T09:00:34+00:00"),
            upload("jpMv0000000", "JP",
                "【ステラソラ】ロスレコ「おかえりなさい」イメージMV",
                "2026-12-11T09:05:00+00:00"),
        ]}
        result = match.match_anchors(
            [anchor("disc_preview", "Welcome Home",
                "2026-12-11T09:00:00+00:00")],
            uploads, [], ALIASES, NOW)
        self.assertEqual(
            result["filed"]["disc_preview:Welcome Back"]["JP"],
            ["sa_S9B7KuZs", "jpMv0000000"])

    def test_jp_image_pv_and_teaser_both_file(self):
        uploads = kaede_pv_uploads()
        uploads["JP"].append(upload(
            "4pNK6MBs8Ck", "JP",
            "【ステラソラ】『カエデ』(CV:#村田綾香)イメージPV",
            "2026-12-01T03:00:00+00:00"))
        uploads["JP"].append(upload(
            "storyPv0000", "JP",
            "【ステラソラ】メインストーリー第三章"
            "「私たちのギルド」PV",
            "2026-12-03T03:00:00+00:00"))
        result = match.match_anchors(
            [anchor("trekker_pv", "Kaede")], uploads,
            kaede_cn_posts(), ALIASES, NOW)
        self.assertEqual(
            sorted(result["filed"]["trekker_pv:Kaede"]["JP"]),
            ["4pNK6MBs8Ck", "hnJ0C9X4qqs"])

    def test_unmatched_classified_upload_exceptions(self):
        uploads = {"EN": [upload(
            "LCrqXn-4Oz4", "EN",
            "Stella Sora Limited Event PV | Sweetness Brewing")]}
        result = match.match_anchors([], uploads, [], ALIASES, NOW)
        self.assertEqual(
            [u["post_id"] for u in result["unmatched"]],
            ["LCrqXn-4Oz4"])
        self.assertTrue(any(
            "unmatched EN upload LCrqXn-4Oz4" in text
            for text in result["exceptions"]))

    def test_unclassified_never_exception(self):
        uploads = {"JP": [
            upload("8uP8G0wkPXs", "JP",
                "魔王さん、今週も頑張ろ～っ！#10", form="shorts"),
        ]}
        result = match.match_anchors([], uploads, [], ALIASES, NOW)
        self.assertEqual(result["exceptions"], [])
        self.assertEqual(result["unmatched"], [])

    def test_guild_anchor_without_date(self):
        uploads = {
            "EN": [upload("wSXQnx5CAes", "EN",
                "✧Petal Bloom | Kaede✧",
                "2026-08-01T00:00:00+00:00", "shorts")],
            "JP": [upload("jpGuild0000", "JP",
                "キャラクター紹介 | カエデ",
                "2026-08-02T00:00:00+00:00", "shorts")],
            "KR": [upload("krGuild0000", "KR",
                "[하나사키 여단] 카에데",
                "2026-08-03T00:00:00+00:00", "shorts")],
            "CHT": [upload("chtGuild000", "CHT", "✧花令旅團丨楓✧",
                "2026-08-04T00:00:00+00:00", "shorts")],
        }
        result = match.match_anchors(
            [anchor("guild_intro", "Kaede", None)],
            uploads, [], ALIASES, NOW)
        self.assertEqual(result["filed"]["guild_intro:Kaede"], {
            "EN": ["wSXQnx5CAes"],
            "JP": ["jpGuild0000"],
            "KR": ["krGuild0000"],
            "CHT": ["chtGuild000"],
        })
        self.assertEqual(result["exceptions"], [])

    def test_cn_post_without_bv_is_missing_not_filed(self):
        cn_posts = [{
            "id": "cn2",
            "date_utc": "2026-11-30T03:00:00+00:00",
            "text": "✧旅人初见 | 枫",
        }]
        result = match.match_anchors(
            [anchor("trekker_call", "Kaede",
                "2026-11-30T03:00:00+00:00")],
            {}, cn_posts, ALIASES, "2026-12-01T00:00:00+00:00")
        self.assertEqual(result["filed"], {"trekker_call:Kaede": {}})
        self.assertEqual(result["exceptions"], [])


if __name__ == "__main__":
    unittest.main()
