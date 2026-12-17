# SPDX-License-Identifier: CC0-1.0

"""Store dumped news posts, extracted banners, and poll state.

The tables live in the shared pipeline database next to the post pool
tables. Post rows are keyed by the source key and the site's post ID;
banner rows are keyed by series and stated start date.
"""

from contextlib import closing
import json
import sqlite3

from core.config import load_flags

_COMMON = load_flags("core/common")
from core.storage import DATA

_SCHEMA = """
CREATE TABLE IF NOT EXISTS news_posts (
    source TEXT NOT NULL,
    post_id INTEGER NOT NULL,
    language TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL DEFAULT '',
    type TEXT NOT NULL DEFAULT '',
    category TEXT NOT NULL DEFAULT '',
    publish_ms INTEGER,
    link TEXT NOT NULL DEFAULT '',
    thumbnail TEXT NOT NULL DEFAULT '',
    content_html TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (source, post_id)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS banners (
    banner_key TEXT PRIMARY KEY NOT NULL,
    name TEXT NOT NULL,
    kind TEXT NOT NULL DEFAULT '',
    stated_start TEXT NOT NULL DEFAULT '',
    start_iso TEXT NOT NULL DEFAULT '',
    end_iso TEXT NOT NULL DEFAULT '',
    featured TEXT NOT NULL DEFAULT '[]',
    image_url TEXT NOT NULL DEFAULT '',
    en_post_id INTEGER,
    jp_post_id INTEGER,
    tw_post_id INTEGER,
    localized_names TEXT NOT NULL DEFAULT '{}',
    rerun INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'extracted',
    exception TEXT NOT NULL DEFAULT '',
    page_title TEXT NOT NULL DEFAULT ''
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS news_state (
    source TEXT PRIMARY KEY NOT NULL,
    payload TEXT NOT NULL CHECK (json_valid(payload))
) WITHOUT ROWID;
"""


def _connect():
    DATA.mkdir(parents=True, exist_ok=True)
    timeout = load_flags("core/sigmatch")["busy_timeout_ms"] / 1000
    db = sqlite3.connect(DATA / _COMMON["database_name"], timeout=timeout)
    db.executescript(_SCHEMA)
    return db


def save_posts(records):
    """Insert or replace dumped posts and return how many were saved."""
    with closing(_connect()) as db, db:
        db.executemany(
            """INSERT OR REPLACE INTO news_posts
            (source, post_id, language, title, type, category, publish_ms,
             link, thumbnail, content_html)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            [
                (
                    record["source"],
                    record["post_id"],
                    record["language"],
                    record["title"],
                    record["type"],
                    record["category"],
                    record["publish_ms"],
                    record["link"],
                    record["thumbnail"],
                    record["content_html"],
                )
                for record in records
            ],
        )
    return len(records)


def load_posts(source=None):
    """Return dumped posts as dictionaries, newest first per source."""
    with closing(_connect()) as db:
        db.row_factory = sqlite3.Row
        if source is None:
            rows = db.execute(
                "SELECT * FROM news_posts ORDER BY source, publish_ms DESC"
            ).fetchall()
        else:
            rows = db.execute(
                "SELECT * FROM news_posts WHERE source = ? "
                "ORDER BY publish_ms DESC",
                (source,),
            ).fetchall()
    return [dict(row) for row in rows]


def known_post_ids(source):
    """Return the set of post IDs already stored for one source."""
    with closing(_connect()) as db:
        rows = db.execute(
            "SELECT post_id FROM news_posts WHERE source = ?", (source,)
        ).fetchall()
    return {row[0] for row in rows}


def load_state(source):
    """Return the saved poll state for one source, or an empty mapping."""
    with closing(_connect()) as db:
        row = db.execute(
            "SELECT payload FROM news_state WHERE source = ?", (source,)
        ).fetchone()
    return json.loads(row[0]) if row else {}


def save_state(source, state):
    """Save the poll state for one source."""
    with closing(_connect()) as db, db:
        db.execute(
            "INSERT OR REPLACE INTO news_state VALUES (?, ?)",
            (source, json.dumps(state, ensure_ascii=False)),
        )


def save_banners(banners):
    """Replace the extracted banner records with a fresh set.

    Extraction is derived state, so rows from an older extraction
    must not linger; only banners already created on the wiki keep
    their stored row.
    """
    with closing(_connect()) as db, db:
        db.execute("DELETE FROM banners WHERE status != 'created'")
        db.executemany(
            """INSERT OR REPLACE INTO banners
            (banner_key, name, kind, stated_start, start_iso, end_iso,
             featured, image_url, en_post_id, jp_post_id, tw_post_id,
             localized_names, rerun, status, exception, page_title)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            [
                (
                    banner["banner_key"],
                    banner["name"],
                    banner["kind"],
                    banner["stated_start"],
                    banner["start_iso"],
                    banner["end_iso"],
                    json.dumps(banner["featured"], ensure_ascii=False),
                    banner["image_url"],
                    banner.get("en_post_id"),
                    banner.get("jp_post_id"),
                    banner.get("tw_post_id"),
                    json.dumps(
                        banner.get("localized_names", {}), ensure_ascii=False
                    ),
                    int(banner.get("rerun", False)),
                    banner.get("status", "extracted"),
                    banner.get("exception", ""),
                    banner.get("page_title", ""),
                )
                for banner in banners
            ],
        )
    return len(banners)


def load_banners():
    """Return every banner record with its featured list decoded."""
    with closing(_connect()) as db:
        db.row_factory = sqlite3.Row
        rows = db.execute(
            "SELECT * FROM banners ORDER BY start_iso, name"
        ).fetchall()
    banners = []
    for row in rows:
        banner = dict(row)
        banner["featured"] = json.loads(banner["featured"])
        banner["localized_names"] = json.loads(banner["localized_names"])
        banner["rerun"] = bool(banner["rerun"])
        banners.append(banner)
    return banners


def set_banner_status(banner_key, status):
    """Update the status of one banner record."""
    with closing(_connect()) as db, db:
        db.execute(
            "UPDATE banners SET status = ? WHERE banner_key = ?",
            (status, banner_key),
        )
