# SPDX-License-Identifier: CC0-1.0

"""Parse raw post blocks in the grok-x-mcp-2026-12 format.

A block opens with a "Main Post:" line and carries one field per
line: the post and conversation IDs, the author, a GMT timestamp,
an optional media list, an optional nested quoted post, and the
post content, which runs to the end of the block. The author bio,
avatar, and engagement lines are read past and dropped: they are
not part of the post and change between fetches.

Classification is first match in a fixed order: a repost, whose
content starts with "RT @"; a quote, which nests a quoted post; a
reply, whose conversation ID differs from its post ID; and an
original otherwise. A quoted post never becomes a record of its
own; its ID and raw text ride on the quoting post's record.
"""

import datetime
import re

from connectors.grok_x_mcp_2026_12 import frame_blocks

FORMAT = "grok-x-mcp-2026-12"

_ID_RE = re.compile(r"^- \[post:\d+\] ID: (\S+)$", re.MULTILINE)
_CONVERSATION_RE = re.compile(r"^- Conversation ID: (\S+)$", re.MULTILINE)
_AUTHOR_RE = re.compile(r"^- Author: (.+) - @(\S+)$", re.MULTILINE)
_TIMESTAMP_RE = re.compile(r"^- Timestamp: (.+)$", re.MULTILINE)
_ITEM_RE = re.compile(r"^ - Item \d+: (\S+) - URL: (\S+)", re.MULTILINE)
_CONTENT_RE = re.compile(r"^- Content: (.*)", re.MULTILINE | re.DOTALL)
_QUOTED_ID_RE = re.compile(r"^  - \[post:\d+\] ID: (\S+)$", re.MULTILINE)
_TIMESTAMP_FORMAT = "%a, %d %b %Y %H:%M:%S GMT"


def _field(pattern, block, name):
    """Return the first capture of a required single-line field."""
    match = pattern.search(block)
    if match is None:
        raise ValueError(f"{name}: field is missing")
    return match.group(1)


def _parse_timestamp(value):
    """Parse the format's GMT timestamp to an ISO 8601 UTC string."""
    try:
        moment = datetime.datetime.strptime(value.strip(), _TIMESTAMP_FORMAT)
    except ValueError:
        raise ValueError(f"timestamp: cannot parse {value!r}") from None
    return moment.replace(tzinfo=datetime.timezone.utc).isoformat()


def _content(block):
    """Return the post content, verbatim, from its marker line on.

    Content is the block's last field; it ends at a separator line
    or at the end of the block, and trailing blank lines are not
    part of the post.
    """
    match = _CONTENT_RE.search(block)
    if match is None:
        raise ValueError("content: field is missing")
    lines = []
    for line in match.group(1).splitlines():
        if line == "---":
            break
        lines.append(line)
    return "\n".join(lines).rstrip()


def _quoted(block):
    """Return (quoted post ID, quoted raw text) for one block.

    The quoted section opens with a "- Quoted Post:" line and runs
    to the quoting post's own content line. Returns (None, "") when
    the block quotes nothing.
    """
    lines = block.splitlines()
    for index, line in enumerate(lines):
        if line != "- Quoted Post:":
            continue
        section = []
        for following in lines[index + 1:]:
            if following.startswith("- Content: "):
                break
            section.append(following)
        text = "\n".join(section).strip("\n")
        match = _QUOTED_ID_RE.search(text)
        return (match.group(1) if match else None), text
    return None, ""


def parse_block(block):
    """Parse one framed block into a record.

    Raises ValueError naming the field when a required field is
    missing or malformed.
    """
    post_id = _field(_ID_RE, block, "post_id")
    conversation_id = _field(_CONVERSATION_RE, block, "conversation_id")
    author_match = _AUTHOR_RE.search(block)
    if author_match is None:
        raise ValueError("author: field is missing")
    timestamp = _parse_timestamp(_field(_TIMESTAMP_RE, block, "timestamp"))
    content = _content(block)
    quoted_post_id, quoted_text = _quoted(block)
    if content.startswith("RT @"):
        post_type = "repost"
    elif quoted_post_id is not None:
        post_type = "quote"
    elif conversation_id != post_id:
        post_type = "reply"
    else:
        post_type = "original"
    return {
        "format": FORMAT,
        "post_id": post_id,
        "conversation_id": conversation_id,
        "account": f"@{author_match.group(2)}",
        "author": author_match.group(1),
        "timestamp": timestamp,
        "type": post_type,
        "content": content,
        "content_truncated": content.endswith("…")
        or content.endswith("..."),
        "media": [
            {"type": item_type, "url": url}
            for item_type, url in _ITEM_RE.findall(block)
        ],
        "quoted_post_id": quoted_post_id,
        "quoted_text": quoted_text,
    }


def parse_blocks(text):
    """Parse every block in one dump text into (records, errors).

    A duplicate post ID keeps its first record, because consecutive
    fetch batches overlap. A block that fails to parse is reported
    in errors with its block index and never stops the batch.
    """
    records = []
    errors = []
    seen = set()
    for index, (_, block) in enumerate(frame_blocks(text)):
        try:
            record = parse_block(block)
        except ValueError as error:
            errors.append({"block_index": index, "error": str(error)})
            continue
        if record["post_id"] in seen:
            continue
        seen.add(record["post_id"])
        records.append(record)
    return records, errors
