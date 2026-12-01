"""Read and write local pipeline records and JSON artifacts."""

from contextlib import closing, contextmanager
import json
import os
from pathlib import Path
import sqlite3

from shared.config import ROOT, load_flags

DATA = Path(os.getenv('SSAB_DATA') or ROOT / 'data')

_RECORDS = frozenset({
    'cn_match.json', 'cn_match_prep_partial.json', 'cn_posts_bilibili.json',
    'cn_posts_bilibili.meta.json', 'odyssey_files.json', 'odyssey_match.json',
    'odyssey_posts.json', 'odyssey_rows.json', 'smp_files.json',
    'smp_match.json', 'smp_posts_search.json', 'smp_rows.json',
    'smp_wiki_evidence.json', 'tracker_report.json', 'tracker_state.json',
    'wiki_extra_files.json',
})
_POOL_PREFIXES = ('smp_posts_direct_', 'smp_posts_extra_',
                  'smp_posts_timeline_', 'smp_posts_windows_')
_SCHEMA = """
CREATE TABLE IF NOT EXISTS records (
    name TEXT PRIMARY KEY NOT NULL,
    payload TEXT NOT NULL CHECK (json_valid(payload))
) WITHOUT ROWID
"""
_UPSERT = """
INSERT INTO records (name, payload) VALUES (?, ?)
ON CONFLICT(name) DO UPDATE SET payload = excluded.payload
"""


def is_record(name):
    return name in _RECORDS or (
        name.startswith(_POOL_PREFIXES) and
        name.endswith(('.json', '.json.cursor')) and Path(name).name == name
    )


def _connect(mode):
    uri = (DATA / 'ssab.db').resolve().as_uri()
    timeout = load_flags('sigmatch')['busy_timeout_ms'] / 1000
    return sqlite3.connect(f'{uri}?mode={mode}', uri=True, timeout=timeout)


@contextmanager
def record_transaction():
    """Commit all record changes together, rolling back on error."""
    DATA.mkdir(parents=True, exist_ok=True)
    with closing(_connect('rwc')) as db, db:
        db.execute('BEGIN IMMEDIATE')
        db.execute(_SCHEMA)
        yield db


def load_records(*names):
    """Read optional records from one consistent snapshot."""
    if not (DATA / 'ssab.db').exists():
        return {}
    with closing(_connect('ro')) as db, db:
        db.execute('BEGIN')
        result = {}
        for name in names:
            row = db.execute(
                'SELECT payload FROM records WHERE name = ?', (name,)
            ).fetchone()
            if row is not None:
                result[name] = json.loads(row[0])
        return result


def save_records(records):
    """Replace one or more record snapshots atomically."""
    rows = [(name, json.dumps(obj, ensure_ascii=False, allow_nan=False))
            for name, obj in records.items()]
    with record_transaction() as db:
        db.executemany(_UPSERT, rows)
    print('saved', DATA / 'ssab.db', ', '.join(records), flush=True)


def save_json(name, obj):
    if is_record(name):
        save_records({name: obj})
        return str(DATA / 'ssab.db')
    DATA.mkdir(parents=True, exist_ok=True)
    path = DATA / name
    with path.open('w', encoding='utf-8') as fh:
        json.dump(obj, fh, indent=1, ensure_ascii=False)
    print('saved', path, flush=True)
    return str(path)


def load_json(name):
    if is_record(name):
        records = load_records(name)
        if name not in records:
            raise FileNotFoundError(f'{DATA / "ssab.db"}: {name}')
        return records[name]
    with (DATA / name).open(encoding='utf-8') as fh:
        return json.load(fh)
