# SPDX-License-Identifier: CC0-1.0

"""Tests for pipeline record migration and checkpoints."""

import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from connectors import bilibili

from core import migrate_storage, storage


class StorageTest(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.data = Path(directory)
        self.enterContext(patch.object(storage, "DATA", self.data))
        self.enterContext(patch.object(migrate_storage, "DATA", self.data))

    def test_import_preserves_sources_and_live_updates(self):
        matches = {
            "smp_match.json": {"rows": [{"row_id": "1", "jp": None}]},
            "odyssey_match.json": {"rows": [{"episode": 1, "kr": {}}]},
            "cn_match.json": {"rows": [{"status": "ambiguous", "cn": None}]},
        }
        pool = [
            {
                "id": "123",
                "text": "日本語",
                "images": ["https://example.invalid/image.gif?q=%2F"],
                "videos": ["https://example.invalid/video.mp4"],
            }
        ]
        timeline = "smp_posts_timeline_JP.json"
        snapshots = {**matches, timeline: pool}
        inventory = self.data / "stickers_inventory.json"
        inventory.write_text("{}", encoding="utf-8")
        for name, value in snapshots.items():
            (self.data / name).write_text(
                json.dumps(value, ensure_ascii=False), encoding="utf-8"
            )
        cursor = timeline + ".cursor"
        (self.data / cursor).write_text("https://example.invalid/?cursor=1\n")
        self.assertEqual(migrate_storage.migrate(), 7)
        self.assertEqual(storage.load_records(*snapshots), snapshots)
        self.assertEqual(
            storage.load_records(cursor)[cursor], "https://example.invalid/?cursor=1"
        )
        self.assertEqual(storage.load_records(inventory.name), {})
        self.assertEqual(storage.load_json(inventory.name), {})

        new = {"rows": []}
        storage.save_json("cn_match.json", new)
        self.assertEqual(migrate_storage.migrate(), 0)
        self.assertEqual(storage.load_json("cn_match.json"), new)
        self.assertEqual(
            json.loads((self.data / "cn_match.json").read_text()),
            matches["cn_match.json"],
        )
        for name, old in matches.items():
            baseline = f"baseline/{name}"
            self.assertEqual(storage.load_records(baseline)[baseline], old)

    def test_checkpoint_rolls_back_and_can_retry(self):
        pool = "cn_posts_bilibili.json"
        meta = "cn_posts_bilibili.meta.json"
        before = {pool: {"CN": []}, meta: {"count": 0}}
        after = {pool: {"CN": [{"id": "1"}]}, meta: {"count": 1}}
        storage.save_records(before)
        with storage.record_transaction() as db:
            db.execute("""
                CREATE TRIGGER reject_checkpoint BEFORE UPDATE ON records
                WHEN NEW.name = 'cn_posts_bilibili.meta.json'
                BEGIN SELECT raise(ABORT, 'checkpoint failure'); END
            """)
        with self.assertRaisesRegex(sqlite3.IntegrityError, "checkpoint failure"):
            storage.save_records(after)
        self.assertEqual(storage.load_records(pool, meta), before)
        with storage.record_transaction() as db:
            db.execute("DROP TRIGGER reject_checkpoint")
        storage.save_records(after)
        storage.save_records(after)
        self.assertEqual(storage.load_records(pool, meta), after)
        with sqlite3.connect(self.data / "ssab.db") as db:
            self.assertIsNone(
                db.execute("SELECT 1 FROM records WHERE name=?", (pool,)).fetchone()
            )

    def test_relational_pools_preserve_provenance_duplicates_and_variants(self):
        name = "smp_posts_search.json"
        a = {
            "id": "same",
            "account": "acct",
            "timestamp_ms": 42,
            "text": "first",
            "images": ["a", "b"],
            "videos": [],
        }
        b = {
            "id": "same",
            "account": "acct",
            "timestamp_ms": 42,
            "text": "second",
            "images": ["c"],
            "videos": ["v"],
        }
        value = {
            "query_report": {"one/EN/q": 2},
            "searches": {"one": {"EN": [a, a]}, "two": {"JP": [b]}},
        }
        storage.save_json(name, value)
        self.assertEqual(storage.load_json(name), value)
        with sqlite3.connect(self.data / "ssab.db") as db:
            self.assertEqual(
                db.execute(
                    "SELECT count(*) FROM pool_memberships WHERE pool_name=?", (name,)
                ).fetchone()[0],
                3,
            )
            self.assertIsNone(
                db.execute("SELECT 1 FROM records WHERE name=?", (name,)).fetchone()
            )

    def test_upgrade_replaces_current_records_only(self):
        match = "cn_match.json"
        baseline = f"baseline/{match}"
        state = "tracker_state.json"
        original = {"rows": [{"row_id": "original"}]}
        newer = {"rows": [{"row_id": "newer"}]}
        operator_state = {"runs": ["operator"]}
        storage.save_records({match: original, baseline: original})
        (self.data / state).write_text(json.dumps({"runs": ["old"]}), encoding="utf-8")
        for name, value in ((match, newer), (state, operator_state)):
            (self.data / name).write_text(json.dumps(value), encoding="utf-8")
        self.assertEqual(migrate_storage.migrate(replace_current=True), 2)
        self.assertEqual(migrate_storage.migrate(replace_current=True), 0)
        self.assertEqual(
            storage.load_records(match, baseline, state),
            {match: newer, baseline: original},
        )
        self.assertEqual(json.loads((self.data / state).read_text()), operator_state)
        self.assertEqual(storage.load_tracker_state(), operator_state)

    def test_match_rows_round_trip_and_update_only_changed_rows(self):
        name = "smp_match.json"
        original = {
            "generated_at": "kept",
            "rows": [
                {
                    "row_id": "a",
                    "series": "S",
                    "en": None,
                    "jp": {"post_id": "1"},
                    "rare": {"x": 1},
                },
                {"row_id": "b", "series": "S", "cn": {"status": "none"}},
            ],
            "exceptions": [{"row_id": "z", "kind": "unusual"}],
        }
        storage.save_json(name, original)
        self.assertEqual(storage.load_json(name), original)
        with storage.record_transaction() as db:
            db.execute(
                "CREATE TRIGGER forbid_unchanged BEFORE UPDATE ON match_rows WHEN OLD.row_id='a' BEGIN SELECT raise(ABORT,'unchanged row touched'); END"
            )
        changed = {
            **original,
            "rows": [
                original["rows"][0],
                {**original["rows"][1], "cn": {"status": "matched"}},
            ],
        }
        storage.save_json(name, changed)
        self.assertEqual(storage.load_json(name), changed)
        with sqlite3.connect(self.data / "ssab.db") as db:
            self.assertEqual(
                db.execute(
                    "SELECT verdict FROM match_verdicts WHERE corpus=? AND row_id=? AND language=?",
                    ("smp", "a", "en"),
                ).fetchone()[0],
                "null",
            )
            self.assertIsNone(
                db.execute("SELECT 1 FROM records WHERE name=?", (name,)).fetchone()
            )

    def test_tracker_state_upgrade_and_fidelity(self):
        legacy = {
            "processed_post_ids": ["10", "20"],
            "series_frontier_ms": {"Nova Manga": 123},
            "stale_reported": ["x"],
            "runs": [
                {
                    "started": "2026-01-01T00:00:00Z",
                    "dry_run": False,
                    "processed": ["title"],
                    "exceptions": 1,
                }
            ],
        }
        path = self.data / "tracker_state.json"
        path.write_text(json.dumps(legacy), encoding="utf-8")
        self.assertEqual(migrate_storage.migrate(), 1)
        self.assertEqual(json.loads(path.read_text()), legacy)
        self.assertEqual(storage.load_records("tracker_state.json"), {})
        self.assertEqual(storage.load_tracker_state(), legacy)
        self.assertEqual(migrate_storage.migrate(), 0)
        self.assertEqual(storage.load_tracker_state(), legacy)

    def test_tracker_checkpoint_mutates_state_incrementally(self):
        storage.save_tracker_checkpoint(
            {},
            {
                "processed_post_ids": ["a", "b"],
                "counter": 1,
                "series_frontier_ms": {"Nova": 10},
            },
            {"started": "s1", "finished": "f1", "processed": []},
        )
        with storage.record_transaction() as db:
            db.execute(
                "UPDATE tracker_processed_ids SET first_seen_utc='keep' WHERE post_id='a'"
            )
        storage.save_tracker_checkpoint(
            {},
            {
                "processed_post_ids": ["a", "c"],
                "counter": 2,
                "series_frontier_ms": {"Nova": 11},
            },
            {"started": "s2", "finished": "f2", "processed": ["new"]},
        )
        with sqlite3.connect(self.data / "ssab.db") as db:
            self.assertEqual(
                db.execute(
                    "SELECT first_seen_utc FROM tracker_processed_ids WHERE post_id='a'"
                ).fetchone()[0],
                "keep",
            )
            self.assertIsNotNone(
                db.execute(
                    "SELECT 1 FROM tracker_processed_ids WHERE post_id='b'"
                ).fetchone()
            )
            self.assertIsNotNone(
                db.execute(
                    "SELECT 1 FROM tracker_processed_ids WHERE post_id='c'"
                ).fetchone()
            )
            self.assertEqual(
                db.execute("SELECT count(*) FROM tracker_values").fetchone()[0], 2
            )
            self.assertEqual(
                db.execute("SELECT count(*) FROM tracker_runs").fetchone()[0], 2
            )
        self.assertEqual(
            storage.load_tracker_state(),
            {
                "counter": 2,
                "series_frontier_ms": {"Nova": 11},
                "processed_post_ids": ["a", "b", "c"],
                "runs": [
                    {"started": "s1", "finished": "f1", "processed": []},
                    {"started": "s2", "finished": "f2", "processed": ["new"]},
                ],
            },
        )

    def test_custom_bilibili_checkpoint_resumes_from_legacy_metadata(self):
        pool = "cn_posts_bilibili.json"
        meta = "my-backfill.json"
        records = [{"id": "1"}]
        storage.save_records({pool: {"CN": records}})
        (self.data / meta).write_text(
            '{"feed_offset_cursor":"saved"}', encoding="utf-8"
        )
        self.assertEqual(
            bilibili.load_existing(pool, meta),
            ({"1": records[0]}, {"feed_offset_cursor": "saved"}),
        )
        bilibili.save_checkpoint(pool, meta, records, {"feed_offset_cursor": "next"})
        self.assertEqual(
            bilibili.load_existing(pool, meta)[1], {"feed_offset_cursor": "next"}
        )

    def test_bad_import_leaves_existing_database_intact(self):
        name = "tracker_state.json"
        saved = {"runs": []}
        self.data.mkdir(parents=True, exist_ok=True)
        with storage.record_transaction() as db:
            db.execute("INSERT INTO records VALUES (?, ?)", (name, json.dumps(saved)))
        (self.data / name).write_text("{}", encoding="utf-8")
        (self.data / "smp_match.json").write_text("broken", encoding="utf-8")
        with self.assertRaises(json.JSONDecodeError):
            migrate_storage.migrate()
        self.assertEqual(storage.load_json(name), saved)
        with self.assertRaises(FileNotFoundError):
            storage.load_json("smp_match.json")

    def test_migration_prefers_live_sqlite_and_preserves_recorded_baseline(self):
        match = "cn_match.json"
        baseline = "baseline/cn_match.json"
        live = {"rows": [{"row_id": "live"}]}
        frozen = {"rows": [{"row_id": "frozen"}]}
        stale = {"rows": [{"row_id": "stale-json"}]}
        storage.save_records({match: live, baseline: frozen})
        (self.data / match).write_text(json.dumps(stale), encoding="utf-8")
        self.assertEqual(migrate_storage.migrate(), 0)
        self.assertEqual(storage.load_json(match), live)
        self.assertEqual(storage.load_json(baseline), frozen)
        self.assertEqual(migrate_storage.migrate(replace_current=True), 1)
        self.assertEqual(storage.load_json(match), stale)
        self.assertEqual(storage.load_json(baseline), frozen)

    def test_document_sqlite_baseline_beats_inferred_current_fallback(self):
        match = "cn_match.json"
        baseline = "baseline/cn_match.json"
        live = {"rows": [{"row_id": "live"}]}
        frozen = {"rows": [{"row_id": "frozen"}]}
        with storage.record_transaction() as db:
            db.executemany(
                "INSERT INTO records VALUES (?, ?)",
                [(match, json.dumps(live)), (baseline, json.dumps(frozen))],
            )
        (self.data / match).write_text(
            json.dumps({"rows": [{"row_id": "stale"}]}), encoding="utf-8"
        )
        self.assertEqual(migrate_storage.migrate(), 2)
        self.assertEqual(storage.load_json(match), live)
        self.assertEqual(storage.load_json(baseline), frozen)

    def test_foreign_keys_reject_orphans_and_delete_obsolete_verdicts(self):
        storage.save_json(
            "cn_match.json",
            {"rows": [{"row_id": "kept", "cn": None}, {"row_id": "removed", "jp": {}}]},
        )
        with storage.record_transaction() as db:
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute(
                    "INSERT INTO match_verdicts VALUES ('cn','missing','en','null')"
                )
        storage.save_json("cn_match.json", {"rows": [{"row_id": "kept"}]})
        with sqlite3.connect(self.data / "ssab.db") as db:
            self.assertIsNone(
                db.execute(
                    "SELECT 1 FROM match_verdicts WHERE corpus='cn' AND row_id='removed'"
                ).fetchone()
            )
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_pool_append_keeps_existing_membership_rows(self):
        name = "smp_posts_timeline_EN.json"
        original = [{"id": "old", "account": "acct", "timestamp_ms": 1}]
        storage.save_json(name, original)
        with storage.record_transaction() as db:
            db.execute(
                "CREATE TRIGGER reject_old_membership BEFORE DELETE ON pool_memberships WHEN OLD.pool_name=? BEGIN SELECT raise(ABORT,'old membership touched'); END".replace(
                    "?", "'smp_posts_timeline_EN.json'"
                )
            )
        storage.save_json(
            name, original + [{"id": "new", "account": "acct", "timestamp_ms": 2}]
        )
        self.assertEqual(
            storage.load_json(name),
            original + [{"id": "new", "account": "acct", "timestamp_ms": 2}],
        )
