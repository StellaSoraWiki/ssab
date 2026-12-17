# SPDX-License-Identifier: CC0-1.0

"""Import existing pipeline records with python -m core.migrate_storage."""

import argparse
import json

from core.config import load_flags
from core.storage import (
    DATA,
    database_path,
    is_record,
    record_transaction,
    _is_pool,
    _load_match,
    _store_match,
    _store_pool,
    _store_tracker_state,
)

_MATCHES = tuple(load_flags("core/common")["match_record_names"])


def migrate(replace_current=False):
    """Import source files while preserving any existing verdict baselines."""
    sources = {}
    for path in sorted(DATA.iterdir()):
        if not path.is_file() or not is_record(path.name):
            continue
        payload = path.read_text(encoding="utf-8")
        if path.name.endswith(".cursor"):
            payload = json.dumps(payload.strip(), ensure_ascii=False)
        else:
            json.loads(payload)
        sources[path.name] = payload
    # Upgrade old document-schema databases even when the source JSON has
    # already been removed from the working directory
    sqlite_sources = {}
    if database_path().exists():
        from contextlib import closing
        from core.storage import _connect

        with closing(_connect("ro")) as db:
            for name, payload in db.execute("SELECT name,payload FROM records"):
                if (
                    name in _MATCHES
                    or name.startswith("baseline/")
                    and name.endswith("_match.json")
                    or name
                    in (
                        "smp_posts_search.json",
                        "odyssey_posts.json",
                        "cn_posts_bilibili.json",
                    )
                    or name.startswith(
                        (
                            "smp_posts_direct_",
                            "smp_posts_extra_",
                            "smp_posts_timeline_",
                            "smp_posts_windows_",
                        )
                    )
                ):
                    sqlite_sources[name] = payload
        # The live SQLite document is authoritative by default. Explicit
        # replace-current imports may replace it from the JSON source, while
        # a recorded SQLite baseline always wins over inferred fallbacks
        for name, payload in sqlite_sources.items():
            if name.startswith("baseline/") or not replace_current:
                sources[name] = payload
    if not sources:
        if database_path().exists():
            with record_transaction() as db:
                legacy = db.execute(
                    "SELECT payload FROM records WHERE name='tracker_state.json'"
                ).fetchone()
                normalized = db.execute(
                    "SELECT 1 FROM tracker_values UNION ALL "
                    "SELECT 1 FROM tracker_runs UNION ALL "
                    "SELECT 1 FROM tracker_processed_ids LIMIT 1"
                ).fetchone()
                if legacy:
                    if not normalized:
                        _store_tracker_state(db, json.loads(legacy[0]))
                    db.execute("DELETE FROM records WHERE name='tracker_state.json'")
            return 0
        raise ValueError(f"No pipeline records found in {DATA}")
    baselines = {}
    for name in _MATCHES:
        baseline_name = f"baseline/{name}"
        if baseline_name in sources:
            baselines[baseline_name] = sources[baseline_name]
        elif name in sources:
            baselines[baseline_name] = sources[name]
    insert = "INSERT INTO records (name, payload) VALUES (?, ?) "
    keep_existing = insert + "ON CONFLICT(name) DO NOTHING"
    current = (
        insert + "ON CONFLICT(name) DO UPDATE SET payload = excluded.payload "
        "WHERE records.payload <> excluded.payload"
        if replace_current
        else keep_existing
    )
    with record_transaction() as db:
        # Include older document snapshots already in SQLite, even when their
        # original JSON files are no longer present
        legacy_pools = {
            name: payload
            for name, payload in db.execute(
                "SELECT name, payload FROM records WHERE name GLOB 'smp_posts_*.json' OR name IN ('odyssey_posts.json','cn_posts_bilibili.json')"
            )
        }
        changes = 0
        for name, payload in sources.items():
            if (
                not _is_pool(name)
                and name != "tracker_state.json"
                and name not in _MATCHES
                and not name.startswith("baseline/")
            ):
                changes += db.execute(current, (name, payload)).rowcount
        # Baselines are relational and immutable after first import
        for name, payload in baselines.items():
            corpus = name.removesuffix("_match.json")
            if not db.execute(
                "SELECT 1 FROM match_metadata WHERE corpus=?", (corpus,)
            ).fetchone():
                _store_match(db, corpus, json.loads(payload))
                changes += 1
        pool_sources = {}
        for name, payload in legacy_pools.items():
            exists = db.execute(
                "SELECT 1 FROM pool_metadata WHERE pool_name=?", (name,)
            ).fetchone()
            if not exists:
                pool_sources[name] = payload
        for name, payload in sources.items():
            if not _is_pool(name):
                continue
            exists = db.execute(
                "SELECT 1 FROM pool_metadata WHERE pool_name=?", (name,)
            ).fetchone()
            if replace_current or not exists:
                pool_sources[name] = payload
        for name, payload in pool_sources.items():
            value = json.loads(payload)
            _store_pool(db, name, value)
            db.execute("DELETE FROM records WHERE name=?", (name,))
        # Even if normalized rows already exist, discard stale document copies
        for name in sources:
            if _is_pool(name):
                db.execute("DELETE FROM records WHERE name=?", (name,))
        for name, payload in sources.items():
            if _is_pool(name):
                continue
            value = json.loads(payload)
            if name in ("smp_match.json", "odyssey_match.json", "cn_match.json"):
                corpus = name.removesuffix("_match.json")
                existed = db.execute(
                    "SELECT 1 FROM match_metadata WHERE corpus=?", (corpus,)
                ).fetchone()
                old_match = _load_match(db, corpus) if existed else None
                if replace_current or not existed:
                    _store_match(db, name.removesuffix("_match.json"), value)
                if not existed:
                    changes += 1
                elif replace_current and old_match != value:
                    changes += 1
                db.execute("DELETE FROM records WHERE name=?", (name,))
            elif name.startswith("baseline/") and name.endswith("_match.json"):
                corpus = name.removesuffix("_match.json")
                if not db.execute(
                    "SELECT 1 FROM match_metadata WHERE corpus=?", (corpus,)
                ).fetchone():
                    _store_match(db, corpus, value)
                db.execute("DELETE FROM records WHERE name=?", (name,))
            elif name == "tracker_state.json":
                exists = db.execute(
                    "SELECT 1 FROM tracker_values UNION ALL "
                    "SELECT 1 FROM tracker_runs UNION ALL "
                    "SELECT 1 FROM tracker_processed_ids LIMIT 1"
                ).fetchone()
                if not exists:
                    changes += 1
                if replace_current or not exists:
                    _store_tracker_state(db, value)
                db.execute("DELETE FROM records WHERE name='tracker_state.json'")
        if "tracker_state.json" not in sources:
            legacy = db.execute(
                "SELECT payload FROM records WHERE name='tracker_state.json'"
            ).fetchone()
            if legacy:
                _store_tracker_state(db, json.loads(legacy[0]))
                db.execute("DELETE FROM records WHERE name='tracker_state.json'")
    return changes


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--replace-current",
        action="store_true",
        help="Replace current records with the legacy files.",
    )
    args = parser.parse_args()
    print(f'Imported {migrate(args.replace_current)} records into {database_path()}')
