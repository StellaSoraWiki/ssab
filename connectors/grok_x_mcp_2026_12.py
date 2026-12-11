# SPDX-License-Identifier: CC0-1.0

"""Fetch records from a grok-x-mcp-2026-12 source.

The source is a file drop: raw output files in the format named
by the kind land in a local inbox folder, and this connector
frames each file into post blocks. Framing reads only each
block's ID line; parsing the block fields belongs to the pipeline
parser for the format. The inbox folder comes from the source
endpoint when one is set, else from the GROK_X_INBOX environment
variable.
"""

import os
from pathlib import Path
import re
import time

FORMAT = "grok-x-mcp-2026-12"
INBOX_ENV = "GROK_X_INBOX"

_ACCOUNT_HEADER = re.compile(r"^\*\*(@\S+)\*\*$")
_ID_LINE = re.compile(r"^- \[post:\d+\] ID: (\S+)$")


def frame_blocks(text):
    """Yield (account, block_text) for each post block in a dump.

    An account section header sets the account for the blocks that
    follow it. Block text starts at the "Main Post:" line and runs
    to the next separator, header, or block, with surrounding blank
    lines removed.
    """
    account = ""
    lines = []
    for line in text.splitlines():
        header = _ACCOUNT_HEADER.match(line.strip())
        if line == "Main Post:" or header or line == "---":
            if lines:
                yield account, "\n".join(lines).strip("\n")
                lines = []
            if header:
                account = header.group(1)
            if line == "Main Post:":
                lines = [line]
            continue
        if lines:
            lines.append(line)
    if lines:
        yield account, "\n".join(lines).strip("\n")


def block_post_id(block):
    """Return the post ID from a block's ID line, or None."""
    for line in block.splitlines():
        match = _ID_LINE.match(line)
        if match:
            return match.group(1)
    return None


def _inbox(source):
    """Resolve the inbox folder for one source definition."""
    path = source.get("endpoint") or os.environ.get(INBOX_ENV, "")
    if not path:
        raise RuntimeError(
            f"set {INBOX_ENV} or the source endpoint to the inbox folder"
        )
    folder = Path(path)
    if not folder.is_dir():
        raise RuntimeError(f"inbox folder not found: {path}")
    return folder


def _fetch_records(source, *, backfill=False):
    """Yield one record per post block in the inbox.

    Files are read in name order and blocks keep file order, which
    is newest first in this format. Only blocks under the source
    account's section header are yielded; a headerless block is
    attributed to the source account. A block without an ID line
    cannot be keyed and is skipped here; the format parser reports
    it when the file is parsed directly.
    """
    folder = _inbox(source)
    account = source.get("account", "")
    for path in sorted(folder.glob("*.txt")):
        text = path.read_text(encoding="utf-8")
        for block_account, block in frame_blocks(text):
            if block_account and block_account != account:
                continue
            post_id = block_post_id(block)
            if post_id is None:
                continue
            yield {
                "post_id": post_id,
                "account": account,
                "language": source.get("language", ""),
                "format": FORMAT,
                "raw_text": block,
            }


def poll(source_key, source, state, *, backfill=False, pause_seconds=0.0,
         page_size=100, max_pages=None, on_record=None):
    """Poll one source and return (records, next_state).

    Records the state already knows are skipped, so an incremental
    poll stops at known posts. When on_record is given it is called
    with each new record, and the returned record list stays empty.
    State carries the set of known post IDs under "seen_ids". A file
    drop has no paging, so backfill and incremental polls read the
    same files and differ only in what the state already knows.
    """
    records = []
    known = set(state.get("seen_ids", []))
    for record in _fetch_records(source, backfill=backfill):
        post_id = record["post_id"]
        if post_id in known:
            continue
        if on_record is not None:
            on_record(record)
        else:
            records.append(record)
        known.add(post_id)
        if pause_seconds:
            time.sleep(pause_seconds)
    return records, {"seen_ids": sorted(known)}
