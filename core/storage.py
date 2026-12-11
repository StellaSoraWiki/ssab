# SPDX-License-Identifier: CC0-1.0

"""Read and write local pipeline records and JSON artifacts."""

from contextlib import closing, contextmanager
import json
import os
from pathlib import Path
import sqlite3

from core.config import ROOT, load_flags

DATA = Path(os.getenv("SSAB_DATA") or ROOT / "data")

_RECORDS = frozenset(
    {
        "cn_match.json",
        "cn_match_prep_partial.json",
        "cn_posts_bilibili.json",
        "cn_posts_bilibili.meta.json",
        "odyssey_files.json",
        "odyssey_match.json",
        "odyssey_posts.json",
        "odyssey_rows.json",
        "smp_files.json",
        "smp_match.json",
        "smp_posts_search.json",
        "smp_rows.json",
        "smp_wiki_evidence.json",
        "tracker_report.json",
        "tracker_state.json",
        "video_plan.json",
        "video_state.json",
        "video_uploads.json",
        "wiki_extra_files.json",
    }
)
_POOL_PREFIXES = (
    "smp_posts_direct_",
    "smp_posts_extra_",
    "smp_posts_timeline_",
    "smp_posts_windows_",
)
_SCHEMA = """
CREATE TABLE IF NOT EXISTS records (
    name TEXT PRIMARY KEY NOT NULL,
    payload TEXT NOT NULL CHECK (json_valid(payload))
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS pool_posts (
    post_pk INTEGER PRIMARY KEY,
    source TEXT NOT NULL,
    account TEXT NOT NULL DEFAULT '',
    post_id TEXT NOT NULL,
    timestamp_ms INTEGER,
    payload TEXT NOT NULL CHECK (json_valid(payload))
);
CREATE INDEX IF NOT EXISTS pool_posts_id ON pool_posts(post_id);
CREATE INDEX IF NOT EXISTS pool_posts_timestamp ON pool_posts(timestamp_ms);
CREATE INDEX IF NOT EXISTS pool_posts_account_timestamp ON pool_posts(account, timestamp_ms);
CREATE INDEX IF NOT EXISTS pool_posts_identity ON pool_posts(source, account, post_id, timestamp_ms);
CREATE TABLE IF NOT EXISTS pool_memberships (
    source TEXT NOT NULL,
    pool_name TEXT NOT NULL,
    ordinal INTEGER NOT NULL,
    post_pk INTEGER NOT NULL REFERENCES pool_posts(post_pk) ON DELETE CASCADE,
    group_key TEXT NOT NULL DEFAULT '',
    PRIMARY KEY(pool_name, group_key, ordinal)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS pool_memberships_post ON pool_memberships(post_pk);
CREATE TABLE IF NOT EXISTS post_media (
    post_pk INTEGER NOT NULL REFERENCES pool_posts(post_pk) ON DELETE CASCADE,
    media_type TEXT NOT NULL,
    ordinal INTEGER NOT NULL,
    url TEXT NOT NULL,
    PRIMARY KEY(post_pk, media_type, ordinal)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS pool_metadata (
    pool_name TEXT PRIMARY KEY NOT NULL,
    payload TEXT NOT NULL CHECK (json_valid(payload))
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS match_rows (
    corpus TEXT NOT NULL,
    row_id TEXT NOT NULL,
    ordinal INTEGER NOT NULL,
    payload TEXT NOT NULL CHECK (json_valid(payload)),
    PRIMARY KEY(corpus, row_id)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS match_rows_order ON match_rows(corpus, ordinal);
CREATE TABLE IF NOT EXISTS match_verdicts (
    corpus TEXT NOT NULL,
    row_id TEXT NOT NULL,
    language TEXT NOT NULL,
    verdict TEXT CHECK (verdict IS NULL OR json_valid(verdict)),
    PRIMARY KEY(corpus, row_id, language),
    FOREIGN KEY(corpus, row_id) REFERENCES match_rows(corpus, row_id) ON DELETE CASCADE
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS match_verdict_lookup ON match_verdicts(corpus, row_id, language);
CREATE TABLE IF NOT EXISTS match_exceptions (
    corpus TEXT NOT NULL,
    ordinal INTEGER NOT NULL,
    payload TEXT NOT NULL CHECK (json_valid(payload)),
    PRIMARY KEY(corpus, ordinal)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS match_metadata (
    corpus TEXT PRIMARY KEY NOT NULL,
    payload TEXT NOT NULL CHECK (json_valid(payload)),
    has_exceptions INTEGER NOT NULL
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS tracker_values (
    key TEXT PRIMARY KEY NOT NULL,
    payload TEXT NOT NULL CHECK (json_valid(payload))
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS tracker_processed_ids (
    post_id TEXT PRIMARY KEY NOT NULL,
    first_seen_utc TEXT
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS tracker_runs (
    run_id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_utc TEXT,
    finished_utc TEXT,
    report TEXT CHECK (report IS NULL OR json_valid(report))
);
"""
_UPSERT = "INSERT INTO records (name, payload) VALUES (?, ?) ON CONFLICT(name) DO UPDATE SET payload = excluded.payload"


def _is_pool(name):
    return name in {
        "cn_posts_bilibili.json",
        "odyssey_posts.json",
        "smp_posts_search.json",
    } or (name.startswith(_POOL_PREFIXES) and name.endswith(".json"))


def is_record(name):
    return (
        name in _RECORDS
        or (
            name.startswith("baseline/")
            and name.count("/") == 1
            and Path(name).name.endswith("_match.json")
        )
        or (
            name.startswith(_POOL_PREFIXES)
            and name.endswith((".json", ".json.cursor"))
            and Path(name).name == name
        )
    )


def _connect(mode):
    uri = (DATA / "ssab.db").resolve().as_uri()
    timeout = load_flags("core/sigmatch")["busy_timeout_ms"] / 1000
    return sqlite3.connect(f"{uri}?mode={mode}", uri=True, timeout=timeout)


@contextmanager
def record_transaction():
    """Commit all record changes together, rolling back on error."""
    DATA.mkdir(parents=True, exist_ok=True)
    with closing(_connect("rwc")) as db, db:
        # SQLite only applies FK enforcement when it is enabled before BEGIN
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("BEGIN IMMEDIATE")
        for statement in _SCHEMA.split(";"):
            if statement.strip():
                db.execute(statement)
        _upgrade_pool_identity(db)
        _upgrade_match_foreign_keys(db)
        _normalize_pool_sources(db)
        try:
            yield db
        except BaseException:
            raise
        else:
            db.commit()


def _upgrade_match_foreign_keys(db):
    """Rebuild legacy verdict tables without foreign keys, dropping orphans."""
    foreign_keys = db.execute("PRAGMA foreign_key_list(match_verdicts)").fetchall()
    if any(row[2] == "match_rows" for row in foreign_keys):
        return
    db.execute("""CREATE TABLE match_verdicts_new (
        corpus TEXT NOT NULL, row_id TEXT NOT NULL, language TEXT NOT NULL,
        verdict TEXT CHECK (verdict IS NULL OR json_valid(verdict)),
        PRIMARY KEY(corpus,row_id,language),
        FOREIGN KEY(corpus,row_id) REFERENCES match_rows(corpus,row_id) ON DELETE CASCADE
    ) WITHOUT ROWID""")
    db.execute("""INSERT INTO match_verdicts_new
        SELECT v.corpus,v.row_id,v.language,v.verdict FROM match_verdicts v
        JOIN match_rows r USING(corpus,row_id)""")
    db.execute("DROP TABLE match_verdicts")
    db.execute("ALTER TABLE match_verdicts_new RENAME TO match_verdicts")
    db.execute(
        "CREATE INDEX IF NOT EXISTS match_verdict_lookup ON match_verdicts(corpus,row_id,language)"
    )


def _normalize_pool_sources(db):
    """Use the post's publishing service as identity, independent of pool."""
    pools = db.execute("SELECT DISTINCT pool_name FROM pool_memberships").fetchall()
    for (pool_name,) in pools:
        source = "bilibili" if pool_name == "cn_posts_bilibili.json" else "x"
        db.execute(
            """UPDATE pool_posts SET source=? WHERE post_pk IN
            (SELECT post_pk FROM pool_memberships WHERE pool_name=?) AND source<>?""",
            (source, pool_name, source),
        )


def _upgrade_pool_identity(db):
    """Drop the old identity-only uniqueness that collapsed differing copies."""
    row = db.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='pool_posts'"
    ).fetchone()
    if not row or "UNIQUE(source, account, post_id, timestamp_ms)" not in row[
        0
    ].replace("\n", " "):
        return
    sql = """
        CREATE TABLE pool_posts_new (
            post_pk INTEGER PRIMARY KEY, source TEXT NOT NULL, account TEXT NOT NULL DEFAULT '',
            post_id TEXT NOT NULL, timestamp_ms INTEGER,
            payload TEXT NOT NULL CHECK (json_valid(payload))
        );
        CREATE TABLE pool_memberships_new (
            source TEXT NOT NULL, pool_name TEXT NOT NULL, ordinal INTEGER NOT NULL,
            post_pk INTEGER NOT NULL REFERENCES pool_posts_new(post_pk) ON DELETE CASCADE,
            group_key TEXT NOT NULL DEFAULT '', PRIMARY KEY(pool_name, group_key, ordinal)
        ) WITHOUT ROWID;
        CREATE TABLE post_media_new (
            post_pk INTEGER NOT NULL REFERENCES pool_posts_new(post_pk) ON DELETE CASCADE,
            media_type TEXT NOT NULL, ordinal INTEGER NOT NULL, url TEXT NOT NULL,
            PRIMARY KEY(post_pk, media_type, ordinal)
        ) WITHOUT ROWID;
        INSERT INTO pool_posts_new SELECT * FROM pool_posts;
        INSERT INTO pool_memberships_new SELECT * FROM pool_memberships;
        INSERT INTO post_media_new SELECT * FROM post_media;
        DROP TABLE post_media;
        DROP TABLE pool_memberships;
        DROP TABLE pool_posts;
        ALTER TABLE pool_posts_new RENAME TO pool_posts;
        ALTER TABLE pool_memberships_new RENAME TO pool_memberships;
        ALTER TABLE post_media_new RENAME TO post_media;
        CREATE INDEX pool_posts_id ON pool_posts(post_id);
        CREATE INDEX pool_posts_timestamp ON pool_posts(timestamp_ms);
        CREATE INDEX pool_posts_account_timestamp ON pool_posts(account, timestamp_ms);
        CREATE INDEX pool_posts_identity ON pool_posts(source, account, post_id, timestamp_ms);
        CREATE INDEX pool_memberships_post ON pool_memberships(post_pk);
    """
    for statement in sql.split(";"):
        if statement.strip():
            db.execute(statement)


def load_records(*names):
    """Read optional records from one consistent snapshot."""
    if not (DATA / "ssab.db").exists():
        return {}
    with closing(_connect("ro")) as db, db:
        db.execute("BEGIN")
        result = {}
        for name in names:
            if _is_pool(name):
                value = _load_pool(db, name)
                if value is not None:
                    result[name] = value
                continue
            row = db.execute(
                "SELECT payload FROM records WHERE name = ?", (name,)
            ).fetchone()
            if name.endswith("_match.json"):
                match = _load_match(db, name.removesuffix("_match.json"))
                if match is not None:
                    result[name] = match
                elif row is not None:
                    result[name] = json.loads(row[0])
            elif row is not None:
                result[name] = json.loads(row[0])
        return result


def save_records(records):
    """Save records atomically; post pools are stored only in relational rows."""
    rows = [
        (name, json.dumps(obj, ensure_ascii=False, allow_nan=False))
        for name, obj in records.items()
        if name != "tracker_state.json" and not _is_pool(name)
    ]
    with record_transaction() as db:
        db.executemany(_UPSERT, rows)
        for name, obj in records.items():
            if _is_pool(name):
                _store_pool(db, name, obj)
            elif name in ("smp_match.json", "odyssey_match.json", "cn_match.json"):
                _store_match(db, name.removesuffix("_match.json"), obj)
            elif name.startswith("baseline/") and name.endswith("_match.json"):
                corpus = name.removesuffix("_match.json")
                if not db.execute(
                    "SELECT 1 FROM match_metadata WHERE corpus=?", (corpus,)
                ).fetchone():
                    _store_match(db, corpus, obj)
    print("saved", DATA / "ssab.db", ", ".join(records), flush=True)


def _store_pool(db, name, value):
    metadata = {}
    if isinstance(value, dict) and name == "smp_posts_search.json":
        metadata = {k: v for k, v in value.items() if k != "searches"}
        groups = [
            (json.dumps([query, lang], ensure_ascii=False), posts)
            for query, langs in value.get("searches", {}).items()
            for lang, posts in langs.items()
        ]
    elif isinstance(value, dict) and "posts" in value:
        metadata = {k: v for k, v in value.items() if k != "posts"}
        groups = [("", value.get("posts", []))]
    elif isinstance(value, dict):
        groups = [
            (lang, posts) for lang, posts in value.items() if isinstance(posts, list)
        ]
    else:
        groups = [("", value if isinstance(value, list) else [])]
    desired_groups = {group: posts for group, posts in groups}
    stored_meta = {
        "__pool_present__": True,
        "__groups__": list(desired_groups),
        **metadata,
    }
    db.execute(
        "INSERT INTO pool_metadata VALUES (?, ?) ON CONFLICT(pool_name) DO UPDATE SET payload=excluded.payload",
        (name, json.dumps(stored_meta, ensure_ascii=False, allow_nan=False)),
    )
    old_groups = {}
    for group, ordinal, payload in db.execute(
        "SELECT m.group_key, m.ordinal, p.payload FROM pool_memberships m "
        "JOIN pool_posts p USING(post_pk) WHERE m.pool_name=? ORDER BY m.group_key, m.ordinal",
        (name,),
    ):
        old_groups.setdefault(group, []).append((ordinal, payload))
    for group in old_groups.keys() - desired_groups.keys():
        db.execute(
            "DELETE FROM pool_memberships WHERE pool_name=? AND group_key=?",
            (name, group),
        )
    for group, posts in desired_groups.items():
        wanted = [
            (i, json.dumps(post, ensure_ascii=False, allow_nan=False))
            for i, post in enumerate(posts)
        ]
        old_by_ordinal = dict(old_groups.get(group, []))
        for ordinal, payload in old_groups.get(group, []):
            if ordinal >= len(wanted) or wanted[ordinal][1] != payload:
                db.execute(
                    "DELETE FROM pool_memberships WHERE pool_name=? AND group_key=? AND ordinal=?",
                    (name, group, ordinal),
                )
        for ordinal, payload in wanted:
            if old_by_ordinal.get(ordinal) == payload:
                continue
            post = json.loads(payload)
            account, post_id = str(post.get("account") or ""), str(post.get("id") or "")
            ts = post.get("timestamp_ms")
            source = str(
                post.get("source")
                or ("bilibili" if name == "cn_posts_bilibili.json" else "x")
            )
            row = db.execute(
                "SELECT post_pk FROM pool_posts WHERE source=? AND account=? AND post_id=? AND timestamp_ms IS ? AND payload=?",
                (source, account, post_id, ts, payload),
            ).fetchone()
            if row:
                pk = row[0]
            else:
                pk = db.execute(
                    "INSERT INTO pool_posts(source,account,post_id,timestamp_ms,payload) VALUES (?,?,?,?,?)",
                    (source, account, post_id, ts, payload),
                ).lastrowid
            db.execute(
                "INSERT INTO pool_memberships VALUES (?, ?, ?, ?, ?)",
                (name, name, ordinal, pk, group),
            )
            for media_type in ("images", "videos"):
                wanted_media = list(post.get(media_type) or [])
                current_media = [
                    r[0]
                    for r in db.execute(
                        "SELECT url FROM post_media WHERE post_pk=? AND media_type=? ORDER BY ordinal",
                        (pk, media_type),
                    )
                ]
                if current_media != wanted_media:
                    db.execute(
                        "DELETE FROM post_media WHERE post_pk=? AND media_type=?",
                        (pk, media_type),
                    )
                    db.executemany(
                        "INSERT INTO post_media VALUES (?, ?, ?, ?)",
                        [
                            (pk, media_type, i, url)
                            for i, url in enumerate(wanted_media)
                        ],
                    )
    db.execute(
        "DELETE FROM post_media WHERE post_pk IN "
        "(SELECT p.post_pk FROM pool_posts p WHERE p.source=? AND NOT EXISTS "
        "(SELECT 1 FROM pool_memberships m WHERE m.post_pk=p.post_pk))",
        (name,),
    )
    db.execute(
        "DELETE FROM pool_posts WHERE source=? AND NOT EXISTS "
        "(SELECT 1 FROM pool_memberships m WHERE m.post_pk=pool_posts.post_pk)",
        (name,),
    )
    # A pool's JSON document is no longer its storage format
    db.execute("DELETE FROM records WHERE name=?", (name,))


def _load_pool(db, name):
    memberships = db.execute(
        "SELECT m.group_key, m.ordinal, p.post_pk, p.payload "
        "FROM pool_memberships AS m JOIN pool_posts AS p USING(post_pk) "
        "WHERE m.pool_name=? ORDER BY m.group_key, m.ordinal",
        (name,),
    ).fetchall()
    metadata_row = db.execute(
        "SELECT payload FROM pool_metadata WHERE pool_name=?", (name,)
    ).fetchone()
    if not memberships and metadata_row is None:
        return None
    groups = {}
    for group, ordinal, post_pk, payload in memberships:
        post = json.loads(payload)
        media = {"images": [], "videos": []}
        for kind, url in db.execute(
            "SELECT media_type, url FROM post_media WHERE post_pk=? ORDER BY media_type, ordinal",
            (post_pk,),
        ):
            media[kind].append(url)
        for key in ("images", "videos"):
            if key in post or media[key]:
                post[key] = media[key]
        groups.setdefault(group, []).append(post)
    metadata = json.loads(metadata_row[0]) if metadata_row else {}
    present = metadata.pop("__pool_present__", False)
    group_order = metadata.pop("__groups__", [])
    for group in group_order:
        groups.setdefault(group, [])
    if group_order:
        groups = {group: groups[group] for group in group_order}
    if name == "smp_posts_search.json":
        searches = {}
        for group, posts in groups.items():
            try:
                query, lang = json.loads(group)
            except TypeError, ValueError:
                query, lang = group.rsplit(":", 1)
            searches.setdefault(query, {})[lang] = posts
        return {**metadata, "searches": searches}
    if name in ("odyssey_posts.json", "cn_posts_bilibili.json"):
        return groups
    if metadata or (present and name.startswith("smp_posts_windows_")):
        return {**metadata, "posts": groups.get("", [])}
    return groups.get("", [])


def _store_match(db, corpus, value):
    """Apply a match document as per-row deltas; identical rows retain identity."""
    desired = {}
    metadata = {k: v for k, v in value.items() if k not in ("rows", "exceptions")}
    db.execute(
        "INSERT INTO match_metadata VALUES (?,?,?) ON CONFLICT(corpus) DO UPDATE SET payload=excluded.payload,has_exceptions=excluded.has_exceptions WHERE payload<>excluded.payload OR has_exceptions<>excluded.has_exceptions",
        (
            corpus,
            json.dumps(metadata, ensure_ascii=False, allow_nan=False),
            int("exceptions" in value),
        ),
    )
    for i, row in enumerate(value.get("rows", [])):
        row_id = str(row.get("row_id", row.get("episode", i)))
        desired[row_id] = (
            i,
            {k: v for k, v in row.items() if k not in ("en", "jp", "kr", "cn")},
        )
    existing = {
        rid: (ordinal, json.loads(payload))
        for rid, ordinal, payload in db.execute(
            "SELECT row_id, ordinal, payload FROM match_rows WHERE corpus=?", (corpus,)
        )
    }
    for rid in existing.keys() - desired.keys():
        db.execute("DELETE FROM match_rows WHERE corpus=? AND row_id=?", (corpus, rid))
    for rid, (ordinal, base_row) in desired.items():
        payload = json.dumps(base_row, ensure_ascii=False, allow_nan=False)
        if existing.get(rid) == (ordinal, base_row):
            pass
        else:
            db.execute(
                "INSERT INTO match_rows VALUES (?, ?, ?, ?) ON CONFLICT(corpus,row_id) DO UPDATE SET ordinal=excluded.ordinal,payload=excluded.payload WHERE ordinal<>excluded.ordinal OR payload<>excluded.payload",
                (corpus, rid, ordinal, payload),
            )
        row = value["rows"][ordinal]
        for language in ("en", "jp", "kr", "cn"):
            if language not in row:
                db.execute(
                    "DELETE FROM match_verdicts WHERE corpus=? AND row_id=? AND language=?",
                    (corpus, rid, language),
                )
                continue
            verdict = row.get(language)
            encoded = json.dumps(verdict, ensure_ascii=False, allow_nan=False)
            db.execute(
                "INSERT INTO match_verdicts VALUES (?, ?, ?, ?) ON CONFLICT(corpus,row_id,language) DO UPDATE SET verdict=excluded.verdict WHERE verdict IS NOT excluded.verdict",
                (corpus, rid, language, encoded),
            )
    record_name = corpus.removeprefix("baseline/") + "_match.json"
    db.execute("DELETE FROM records WHERE name=?", (record_name,))
    old_exceptions = [
        json.loads(row[0])
        for row in db.execute(
            "SELECT payload FROM match_exceptions WHERE corpus=? ORDER BY ordinal",
            (corpus,),
        )
    ]
    wanted_exceptions = value.get("exceptions", [])
    if old_exceptions != wanted_exceptions:
        db.execute("DELETE FROM match_exceptions WHERE corpus=?", (corpus,))
        db.executemany(
            "INSERT INTO match_exceptions VALUES (?, ?, ?)",
            [
                (corpus, i, json.dumps(item, ensure_ascii=False, allow_nan=False))
                for i, item in enumerate(wanted_exceptions)
            ],
        )


def _load_match(db, corpus):
    rows = db.execute(
        "SELECT row_id, payload FROM match_rows WHERE corpus=? ORDER BY ordinal",
        (corpus,),
    ).fetchall()
    if (
        not rows
        and not db.execute(
            "SELECT 1 FROM match_exceptions WHERE corpus=?", (corpus,)
        ).fetchone()
        and not db.execute(
            "SELECT 1 FROM match_metadata WHERE corpus=?", (corpus,)
        ).fetchone()
    ):
        return None
    result_rows = []
    for row_id, payload in rows:
        row = json.loads(payload)
        for language, verdict in db.execute(
            "SELECT language, verdict FROM match_verdicts WHERE corpus=? AND row_id=?",
            (corpus, row_id),
        ):
            row[language] = json.loads(verdict)
        result_rows.append(row)
    exceptions = [
        json.loads(row[0])
        for row in db.execute(
            "SELECT payload FROM match_exceptions WHERE corpus=? ORDER BY ordinal",
            (corpus,),
        )
    ]
    meta = db.execute(
        "SELECT payload,has_exceptions FROM match_metadata WHERE corpus=?", (corpus,)
    ).fetchone()
    result = json.loads(meta[0]) if meta else {}
    result["rows"] = result_rows
    if (meta and meta[1]) or exceptions:
        result["exceptions"] = exceptions
    return result


def _store_tracker_state(db, value):
    db.execute("DELETE FROM tracker_values")
    db.execute("DELETE FROM tracker_processed_ids")
    db.execute("DELETE FROM tracker_runs")
    for key, item in value.items():
        if key == "processed_post_ids" and isinstance(item, list):
            db.executemany(
                "INSERT INTO tracker_processed_ids(post_id) VALUES (?)",
                [(str(x),) for x in item],
            )
            if not item:
                db.execute(
                    "INSERT INTO tracker_values(key,payload) VALUES (?,?)",
                    (key, "null"),
                )
        elif key == "runs" and isinstance(item, list):
            db.executemany(
                "INSERT INTO tracker_runs(started_utc, report) VALUES (?, ?)",
                [
                    (
                        run.get("started") if isinstance(run, dict) else None,
                        json.dumps(run, ensure_ascii=False, allow_nan=False),
                    )
                    for run in item
                ],
            )
            if not item:
                db.execute(
                    "INSERT INTO tracker_values(key,payload) VALUES (?,?)",
                    (key, "null"),
                )
        else:
            db.execute(
                "INSERT INTO tracker_values VALUES (?, ?)",
                (key, json.dumps(item, ensure_ascii=False, allow_nan=False)),
            )


def _load_tracker_state(db):
    state = {
        key: json.loads(payload)
        for key, payload in db.execute("SELECT key, payload FROM tracker_values")
    }
    ids = [
        row[0]
        for row in db.execute(
            "SELECT post_id FROM tracker_processed_ids ORDER BY post_id"
        )
    ]
    runs = [
        json.loads(row[0])
        for row in db.execute(
            "SELECT report FROM tracker_runs WHERE report IS NOT NULL ORDER BY run_id"
        )
    ]
    if (
        ids
        or db.execute(
            "SELECT 1 FROM tracker_values WHERE key=?", ("processed_post_ids",)
        ).fetchone()
    ):
        state["processed_post_ids"] = ids
    if (
        runs
        or db.execute("SELECT 1 FROM tracker_values WHERE key=?", ("runs",)).fetchone()
    ):
        state["runs"] = runs
    return state


def load_tracker_state():
    """Load tracker state from its normalized SQLite tables."""
    if not (DATA / "ssab.db").exists():
        return {}
    with closing(_connect("ro")) as db, db:
        db.execute("BEGIN")
        return _load_tracker_state(db)


def _update_tracker_state(db, state, run=None):
    old = _load_tracker_state(db)
    old_values = {
        k: v for k, v in old.items() if k not in ("processed_post_ids", "runs")
    }
    new_values = {
        k: v for k, v in state.items() if k not in ("processed_post_ids", "runs")
    }
    for key in old_values.keys() - new_values.keys():
        db.execute("DELETE FROM tracker_values WHERE key=?", (key,))
    for key, value in new_values.items():
        payload = json.dumps(value, ensure_ascii=False, allow_nan=False)
        db.execute(
            "INSERT INTO tracker_values(key,payload) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET payload=excluded.payload WHERE payload <> excluded.payload",
            (key, payload),
        )
    # Processed IDs are append-only at runtime. A checkpoint assembled from a
    # stale read must not erase IDs another concurrent run has added
    new_ids = set(state.get("processed_post_ids", []))
    db.executemany(
        "INSERT INTO tracker_processed_ids(post_id) VALUES (?) ON CONFLICT(post_id) DO NOTHING",
        [(str(x),) for x in new_ids],
    )
    if "processed_post_ids" in state and not state.get("processed_post_ids"):
        db.execute(
            "INSERT INTO tracker_values(key,payload) VALUES (?,?) ON CONFLICT(key) DO NOTHING",
            ("processed_post_ids", "null"),
        )
    if "runs" in state and not state.get("runs"):
        db.execute(
            "INSERT INTO tracker_values(key,payload) VALUES (?,?) ON CONFLICT(key) DO NOTHING",
            ("runs", "null"),
        )
    if run is not None:
        db.execute(
            "INSERT INTO tracker_runs(started_utc, finished_utc, report) VALUES (?, ?, ?)",
            (
                run.get("started"),
                run.get("finished"),
                json.dumps(run, ensure_ascii=False, allow_nan=False),
            ),
        )


def save_tracker_checkpoint(records, state, run):
    """Save tracker outputs and apply state deltas in one transaction."""
    rows = [
        (name, json.dumps(obj, ensure_ascii=False, allow_nan=False))
        for name, obj in records.items()
        if name != "tracker_state.json" and not _is_pool(name)
    ]
    with record_transaction() as db:
        db.executemany(_UPSERT, rows)
        for name, obj in records.items():
            if _is_pool(name):
                _store_pool(db, name, obj)
            elif name in ("smp_match.json", "odyssey_match.json", "cn_match.json"):
                _store_match(db, name.removesuffix("_match.json"), obj)
        _update_tracker_state(db, state, run)
    print("saved", DATA / "ssab.db", ", ".join(records), flush=True)


def save_json(name, obj):
    if is_record(name):
        save_records({name: obj})
        return str(DATA / "ssab.db")
    DATA.mkdir(parents=True, exist_ok=True)
    path = DATA / name
    with path.open("w", encoding="utf-8") as fh:
        json.dump(obj, fh, indent=1, ensure_ascii=False)
    print("saved", path, flush=True)
    return str(path)


def load_json(name):
    if is_record(name):
        records = load_records(name)
        if name not in records:
            raise FileNotFoundError(f'{DATA / "ssab.db"}: {name}')
        return records[name]
    with (DATA / name).open(encoding="utf-8") as fh:
        return json.load(fh)
