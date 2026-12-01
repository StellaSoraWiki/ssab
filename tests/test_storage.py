"""Tests for pipeline record migration and checkpoints."""

import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from shared import bilibili, migrate_storage, storage


class StorageTest(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.data = Path(directory)
        self.enterContext(patch.object(storage, 'DATA', self.data))
        self.enterContext(patch.object(migrate_storage, 'DATA', self.data))

    def test_import_preserves_sources_and_live_updates(self):
        matches = {
            'smp_match.json': {'rows': [{'row_id': '1', 'jp': None}]},
            'odyssey_match.json': {'rows': [{'episode': 1, 'kr': {}}]},
            'cn_match.json': {'rows': [{'status': 'ambiguous', 'cn': None}]},
        }
        pool = [{'id': '123', 'text': '日本語', 'images': [
            'https://example.invalid/image.gif?q=%2F'], 'videos': [
            'https://example.invalid/video.mp4']}]
        timeline = 'smp_posts_timeline_JP.json'
        snapshots = {**matches, timeline: pool}
        inventory = self.data / 'stickers_inventory.json'
        inventory.write_text('{}', encoding='utf-8')
        for name, value in snapshots.items():
            (self.data / name).write_text(
                json.dumps(value, ensure_ascii=False), encoding='utf-8')
        cursor = timeline + '.cursor'
        (self.data / cursor).write_text('https://example.invalid/?cursor=1\n')
        self.assertEqual(migrate_storage.migrate(), 8)
        self.assertEqual(storage.load_records(*snapshots), snapshots)
        self.assertEqual(storage.load_records(cursor)[cursor],
                         'https://example.invalid/?cursor=1')
        self.assertEqual(storage.load_records(inventory.name), {})
        self.assertEqual(storage.load_json(inventory.name), {})

        new = {'rows': []}
        storage.save_json('cn_match.json', new)
        self.assertEqual(migrate_storage.migrate(), 0)
        self.assertEqual(storage.load_json('cn_match.json'), new)
        self.assertEqual(json.loads((self.data / 'cn_match.json').read_text()),
                         matches['cn_match.json'])
        for name, old in matches.items():
            baseline = f'baseline/{name}'
            self.assertEqual(storage.load_records(baseline)[baseline], old)

    def test_checkpoint_rolls_back_and_can_retry(self):
        pool = 'cn_posts_bilibili.json'
        meta = 'cn_posts_bilibili.meta.json'
        before = {pool: {'CN': []}, meta: {'count': 0}}
        after = {pool: {'CN': [{'id': '1'}]}, meta: {'count': 1}}
        storage.save_records(before)
        with storage.record_transaction() as db:
            db.execute("""
                CREATE TRIGGER reject_checkpoint BEFORE UPDATE ON records
                WHEN NEW.name = 'cn_posts_bilibili.meta.json'
                BEGIN SELECT raise(ABORT, 'checkpoint failure'); END
            """)
        with self.assertRaisesRegex(sqlite3.IntegrityError, 'checkpoint failure'):
            storage.save_records(after)
        self.assertEqual(storage.load_records(pool, meta), before)
        with storage.record_transaction() as db:
            db.execute('DROP TRIGGER reject_checkpoint')
        storage.save_records(after)
        storage.save_records(after)
        self.assertEqual(storage.load_records(pool, meta), after)

    def test_upgrade_replaces_current_records_only(self):
        match = 'cn_match.json'
        baseline = f'baseline/{match}'
        state = 'tracker_state.json'
        original = {'rows': [{'row_id': 'original'}]}
        newer = {'rows': [{'row_id': 'newer'}]}
        operator_state = {'runs': ['operator']}
        storage.save_records({match: original, baseline: original, state: {'runs': []}})
        for name, value in ((match, newer), (state, operator_state)):
            (self.data / name).write_text(json.dumps(value), encoding='utf-8')
        self.assertEqual(migrate_storage.migrate(replace_current=True), 2)
        self.assertEqual(migrate_storage.migrate(replace_current=True), 0)
        self.assertEqual(storage.load_records(match, baseline, state),
                         {match: newer, baseline: original, state: operator_state})

    def test_custom_bilibili_checkpoint_resumes_from_legacy_metadata(self):
        pool = 'cn_posts_bilibili.json'
        meta = 'my-backfill.json'
        records = [{'id': '1'}]
        storage.save_records({pool: {'CN': records}})
        (self.data / meta).write_text('{"feed_offset_cursor":"saved"}', encoding='utf-8')
        self.assertEqual(bilibili.load_existing(pool, meta),
                         ({'1': records[0]}, {'feed_offset_cursor': 'saved'}))
        bilibili.save_checkpoint(pool, meta, records, {'feed_offset_cursor': 'next'})
        self.assertEqual(bilibili.load_existing(pool, meta)[1],
                         {'feed_offset_cursor': 'next'})

    def test_bad_import_leaves_existing_database_intact(self):
        name = 'tracker_state.json'
        saved = {'runs': []}
        storage.save_json(name, saved)
        (self.data / name).write_text('{}', encoding='utf-8')
        (self.data / 'smp_match.json').write_text('broken', encoding='utf-8')
        with self.assertRaises(json.JSONDecodeError):
            migrate_storage.migrate()
        self.assertEqual(storage.load_json(name), saved)
        with self.assertRaises(FileNotFoundError):
            storage.load_json('smp_match.json')
