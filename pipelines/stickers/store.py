# SPDX-License-Identifier: CC0-1.0

"""Store fetched sticker pack records.

The tables live in the shared pipeline database next to the
post pool tables. A pack row records the manifest the fetch
ran from; file rows record every fetched sticker image with
its path under the data directory and its content hash, so a
later stage can tell exactly which bytes a plan was built
from. Archive rows record the raw downloads the same way.
"""

from contextlib import closing
import json
import sqlite3

from core.config import load_flags

_COMMON = load_flags("core/common")
from core.storage import DATA

_SCHEMA = """
CREATE TABLE IF NOT EXISTS sticker_packs (
    pack TEXT PRIMARY KEY NOT NULL,
    title TEXT NOT NULL DEFAULT '',
    manifest TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(manifest))
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS sticker_pack_files (
    pack TEXT NOT NULL,
    language TEXT NOT NULL,
    name TEXT NOT NULL,
    path TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    size INTEGER NOT NULL,
    source_name TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (pack, language, name)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS sticker_pack_archives (
    pack TEXT NOT NULL,
    language TEXT NOT NULL,
    name TEXT NOT NULL,
    path TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    size INTEGER NOT NULL,
    PRIMARY KEY (pack, language)
) WITHOUT ROWID;
"""


def _connect(data_dir=None):
    data_dir = DATA if data_dir is None else data_dir
    data_dir.mkdir(parents=True, exist_ok=True)
    timeout = load_flags("core/sigmatch")["busy_timeout_ms"] / 1000
    db = sqlite3.connect(data_dir / _COMMON["database_name"], timeout=timeout)
    db.executescript(_SCHEMA)
    return db


def save_pack(manifest, files, archives, data_dir=None):
    """Replace one pack's fetch record.

    files maps language to [{name, path, sha256, size,
    source_name}] and archives maps language to one such row
    for the raw download, or None for loose-file sources.
    Paths are stored relative to the data directory.
    """
    pack = str(manifest["pack"])
    with closing(_connect(data_dir)) as db, db:
        db.execute(
            "INSERT INTO sticker_packs (pack, title, manifest) "
            "VALUES (?, ?, ?) ON CONFLICT(pack) DO UPDATE SET "
            "title = excluded.title, manifest = excluded.manifest",
            (
                pack,
                manifest.get("title", ""),
                json.dumps(manifest, ensure_ascii=False),
            ),
        )
        db.execute(
            "DELETE FROM sticker_pack_files WHERE pack = ?", (pack,)
        )
        db.execute(
            "DELETE FROM sticker_pack_archives WHERE pack = ?", (pack,)
        )
        for language, rows in files.items():
            db.executemany(
                "INSERT INTO sticker_pack_files "
                "(pack, language, name, path, sha256, size, source_name) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                [
                    (
                        pack,
                        language,
                        row["name"],
                        row["path"],
                        row["sha256"],
                        row["size"],
                        row.get("source_name", ""),
                    )
                    for row in rows
                ],
            )
        for language, row in archives.items():
            if row is None:
                continue
            db.execute(
                "INSERT INTO sticker_pack_archives "
                "(pack, language, name, path, sha256, size) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    pack,
                    language,
                    row["name"],
                    row["path"],
                    row["sha256"],
                    row["size"],
                ),
            )


def load_pack(pack, data_dir=None):
    """Return one pack's fetch record, or None when unfetched."""
    pack = str(pack)
    with closing(_connect(data_dir)) as db, db:
        row = db.execute(
            "SELECT title, manifest FROM sticker_packs WHERE pack = ?",
            (pack,),
        ).fetchone()
        if row is None:
            return None
        files = {}
        for language, name, path, sha256, size, source_name in db.execute(
            "SELECT language, name, path, sha256, size, source_name "
            "FROM sticker_pack_files WHERE pack = ? "
            "ORDER BY language, name",
            (pack,),
        ):
            files.setdefault(language, []).append(
                {
                    "name": name,
                    "path": path,
                    "sha256": sha256,
                    "size": size,
                    "source_name": source_name,
                }
            )
        archives = {}
        for language, name, path, sha256, size in db.execute(
            "SELECT language, name, path, sha256, size "
            "FROM sticker_pack_archives WHERE pack = ?",
            (pack,),
        ):
            archives[language] = {
                "name": name,
                "path": path,
                "sha256": sha256,
                "size": size,
            }
        return {
            "pack": pack,
            "title": row[0],
            "manifest": json.loads(row[1]),
            "files": files,
            "archives": archives,
        }
