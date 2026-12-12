# SPDX-License-Identifier: CC0-1.0

"""Tests for the tracker's runtime sink and publisher wiring."""

import copy
import os
import unittest
from unittest import mock

from connectors import bilibili as bili
from core.contracts import RawRecord
from pipelines.posts.tracker import tracker_main

_ENV = {
    "PACCHI_BASE": "https://pacchi.example.invalid",
    "X_ACCOUNT_EN": "en_account",
    "X_ACCOUNT_JP": "jp_account",
    "X_ACCOUNT_KR": "kr_account",
    "BILIBILI_ACCOUNT": "cn_account",
}
FETCHED_AT = "2026-01-01T00:00:00+00:00"


def _post(pid, timestamp_ms=100):
    return {
        "account": "acct",
        "id": pid,
        "timestamp_ms": timestamp_ms,
        "date_utc": "",
        "text": "",
        "images": [],
        "videos": [],
        "url": f"https://example.invalid/status/{pid}",
    }


def _record(source, post):
    return RawRecord(
        source=source,
        kind="pacchi_search",
        external_id=post["id"],
        fetched_at=FETCHED_AT,
        payload={**post, "post_id": post["id"]},
    )


def _stores():
    search_store = {"searches": {}, "query_report": {}}
    odyssey_store = {lang: [] for lang in tracker_main.LANGS}
    timelines = {lang: [] for lang in tracker_main.LANGS}
    return search_store, odyssey_store, timelines


class TrackerSinkTest(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.dict(os.environ, _ENV)
        self.addCleanup(patcher.stop)
        patcher.start()
        saver = mock.patch.object(tracker_main, "save_json")
        self.addCleanup(saver.stop)
        self.save_json = saver.start()

    def test_search_records_merge_into_the_label_store(self):
        search_store, odyssey_store, timelines = _stores()
        sink = tracker_main.TrackerSink(search_store, odyssey_store, timelines)
        sink.save_records([_record("search_nova_manga_en", _post("7"))])
        stored = search_store["searches"]["nova_manga"]["EN"]
        self.assertEqual([p["id"] for p in stored], ["7"])
        self.assertNotIn("post_id", stored[0])
        self.assertEqual(sink.new_ids, {"7"})
        self.assertIn("7", sink.known_ids("search_nova_manga_en"))
        self.save_json.assert_called_with(
            "smp_posts_search.json", search_store
        )

    def test_query_counts_land_in_the_search_store_report(self):
        search_store, odyssey_store, timelines = _stores()
        sink = tracker_main.TrackerSink(search_store, odyssey_store, timelines)
        sink.save_state(
            "search_misti_kr",
            {"seen_ids": [], "query_counts": {"취재 일기": 4}},
        )
        self.assertEqual(
            search_store["query_report"], {"misti/KR/취재 일기": 4}
        )

    def test_timeline_records_merge_into_the_timeline_store(self):
        search_store, odyssey_store, timelines = _stores()
        sink = tracker_main.TrackerSink(search_store, odyssey_store, timelines)
        sink.save_records([_record("timeline_jp", _post("8"))])
        self.assertEqual([p["id"] for p in timelines["JP"]], ["8"])
        self.assertEqual(sink.new_ids, {"8"})
        self.save_json.assert_called_with(
            "smp_posts_timeline_JP.json", timelines["JP"]
        )

    def test_odyssey_records_merge_into_the_odyssey_store(self):
        search_store, odyssey_store, timelines = _stores()
        sink = tracker_main.TrackerSink(search_store, odyssey_store, timelines)
        sink.save_records([_record("odyssey_kr", _post("9"))])
        self.assertEqual([p["id"] for p in odyssey_store["KR"]], ["9"])
        self.assertEqual(sink.new_ids, {"9"})

    def test_errors_are_collected_for_the_run_report(self):
        search_store, odyssey_store, timelines = _stores()
        sink = tracker_main.TrackerSink(search_store, odyssey_store, timelines)
        sink.save_state(
            "search_nova_manga_en",
            {"seen_ids": [], "errors": [["pacchi_unavailable", "boom"]]},
        )
        self.assertEqual(sink.errors, [("pacchi_unavailable", "boom")])

    def test_cn_records_checkpoint_into_the_cn_pool(self):
        search_store, odyssey_store, timelines = _stores()
        existing = {"1": _post("1")}
        with (
            mock.patch.object(
                bili, "load_existing", return_value=(dict(existing), {})
            ),
            mock.patch.object(bili, "save_checkpoint") as checkpoint,
        ):
            sink = tracker_main.TrackerSink(
                search_store, odyssey_store, timelines
            )
            record = _record("cn_bilibili", _post("2", timestamp_ms=200))
            record = RawRecord(
                source="cn_bilibili",
                kind="bilibili_feed",
                external_id="2",
                fetched_at=FETCHED_AT,
                payload=record.payload,
            )
            sink.save_records([record])
        self.assertEqual(sink.cn_new_ids, {"2"})
        self.assertEqual(sink.known_ids("cn_bilibili"), {"1", "2"})
        (out_name, meta_name, recs, meta), _ = checkpoint.call_args
        self.assertEqual(out_name, "cn_posts_bilibili.json")
        self.assertEqual([p["id"] for p in recs], ["1", "2"])
        self.assertTrue(meta["backfill_complete"])
        self.assertEqual(meta["count"], 2)


class FakeRuntime:
    instances = []

    def __init__(self, connectors, sink):
        self.sink = sink
        self.calls = []
        FakeRuntime.instances.append(self)

    def poll_area(self, area, *, keys=None, **kwargs):
        self.calls.append((area, list(keys or [])))
        return 0


class FetchPoolsTest(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.dict(os.environ, _ENV)
        self.addCleanup(patcher.stop)
        patcher.start()
        FakeRuntime.instances = []
        for name, value in (
            ("Runtime", FakeRuntime),
            (
                "_PACCHI_FLAGS",
                {**tracker_main._PACCHI_FLAGS, "poll_enabled": True},
            ),
            (
                "ACCOUNTS",
                {"EN": "en_account", "JP": "jp_account", "KR": "kr_account"},
            ),
            ("log", mock.Mock()),
        ):
            patcher = mock.patch.object(tracker_main, name, value)
            self.addCleanup(patcher.stop)
            patcher.start()

    def test_groups_poll_in_order(self):
        search_store, odyssey_store, timelines = _stores()
        new_ids, cn_new_ids = tracker_main.fetch_pools(
            search_store, odyssey_store, timelines
        )
        self.assertEqual((new_ids, cn_new_ids), (set(), set()))
        (runtime,) = FakeRuntime.instances
        groups = [keys for _, keys in runtime.calls]
        self.assertEqual(len(groups), 3)
        self.assertTrue(
            all(key.startswith("timeline_") for key in groups[0])
        )
        self.assertTrue(
            all(
                key.startswith(("odyssey_", "search_")) for key in groups[1]
            )
        )
        self.assertEqual(groups[2], ["cn_bilibili"])

    def test_switches_gate_the_groups(self):
        switches = {
            **tracker_main._SWITCHES,
            "timeline": False,
            "search": False,
        }
        with (
            mock.patch.object(tracker_main, "_SWITCHES", switches),
            mock.patch.object(
                tracker_main,
                "_BILIBILI",
                {**tracker_main._BILIBILI, "poll_enabled": False},
            ),
        ):
            search_store, odyssey_store, timelines = _stores()
            tracker_main.fetch_pools(search_store, odyssey_store, timelines)
        (runtime,) = FakeRuntime.instances
        self.assertEqual(runtime.calls, [])

    def test_pacchi_flag_off_skips_pacchi_groups_without_config(self):
        # With the flag off, Pacchi groups are skipped and a
        # missing PACCHI_BASE is not fatal, leaving only the CN
        # group to poll
        disabled = {**tracker_main._PACCHI_FLAGS, "poll_enabled": False}
        with mock.patch.object(tracker_main, "_PACCHI_FLAGS", disabled):
            self._fetch_without_pacchi_env()

    def _fetch_without_pacchi_env(self):
        with mock.patch.dict(os.environ, {"PACCHI_BASE": ""}):
            search_store, odyssey_store, timelines = _stores()
            new_ids, cn_new_ids = tracker_main.fetch_pools(
                search_store, odyssey_store, timelines
            )
        self.assertEqual((new_ids, cn_new_ids), (set(), set()))
        (runtime,) = FakeRuntime.instances
        polled = [key for _, keys in runtime.calls for key in keys]
        self.assertEqual(polled, ["cn_bilibili"])

    def test_poll_errors_are_replayed_as_exceptions(self):
        class ErrorRuntime(FakeRuntime):
            def poll_area(self, area, *, keys=None, **kwargs):
                self.calls.append((area, list(keys or [])))
                if keys and keys[0].startswith("timeline_"):
                    self.sink.save_state(
                        keys[0],
                        {
                            "seen_ids": [],
                            "errors": [["pacchi_unavailable", "boom"]],
                        },
                    )
                return 0

        with mock.patch.object(tracker_main, "Runtime", ErrorRuntime):
            with mock.patch.object(
                tracker_main, "REPORT", copy.deepcopy(tracker_main.REPORT)
            ) as report:
                search_store, odyssey_store, timelines = _stores()
                tracker_main.fetch_pools(
                    search_store, odyssey_store, timelines
                )
        kinds = [e["kind"] for e in report["exceptions"]]
        self.assertEqual(kinds, ["pacchi_unavailable"])


class QuietPublisher:
    def __init__(self):
        self.upload_calls = []
        self.edit_calls = []

    def apply_file_uploads(self, items):
        items = list(items)
        self.upload_calls.append(items)
        return {item.file: "would-upload" for item in items}

    def apply_page_edits(self, items):
        items = list(items)
        self.edit_calls.append(items)
        return [True] * len(items)

    def purge(self):
        pass


class MainWiringTest(unittest.TestCase):
    def test_no_new_posts_plans_and_writes_nothing(self):
        publisher = QuietPublisher()
        search_store, odyssey_store, timelines = _stores()
        pool = {lang: [] for lang in tracker_main.LANGS}
        with mock.patch.multiple(
            tracker_main,
            DRY=True,
            REPORT=copy.deepcopy(tracker_main.REPORT),
            load_summaries=mock.Mock(return_value={}),
            load_pool_files=mock.Mock(
                return_value=(search_store, odyssey_store, timelines)
            ),
            fetch_pools=mock.Mock(return_value=(set(), set())),
            build_pool=mock.Mock(return_value=pool),
            build_index=mock.Mock(
                return_value=(set(), {}, {}, {}, {})
            ),
            load_json=mock.Mock(return_value={"renames_check": []}),
            Publisher=mock.Mock(return_value=publisher),
            save_records=mock.Mock(),
            log=mock.Mock(),
        ):
            self.assertEqual(tracker_main.main([]), 0)
        self.assertEqual(publisher.upload_calls, [])
        self.assertEqual(publisher.edit_calls, [])
        self.assertEqual(tracker_main.REPORT["processed"], [])


if __name__ == "__main__":
    unittest.main()
