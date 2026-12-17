# SPDX-License-Identifier: CC0-1.0

"""Classify video anchors, channel uploads, and CN pool posts

Anchors come from pooled EN timeline posts. Uploads come from the
official YouTube channels. CN videos resolve from BV ids carried in
pooled Bilibili post text. Classification is title-pattern only;
matching uploads to anchors lives in match.py
"""

import re

from core.config import load_flags

_FLAGS = load_flags("sources/videos")


def _patterns(pairs):
    return tuple((kind, re.compile(pattern)) for kind, pattern in pairs)


# Anchor headers, searched in the first lines of an EN post
_ANCHOR_PATTERNS = _patterns(_FLAGS["anchor_patterns"])

_BV_PATTERN = re.compile(_FLAGS["bv_pattern"])

# Characters that decorate titles but are never part of a name
_DECORATION = _FLAGS["title_decoration"]


def _clean(name):
    """Strip title decoration and hashtag suffixes from a name"""
    name = re.sub(r"(\s+#[^\s#]+)+\s*$", "", name)
    return name.strip(_DECORATION).strip()


def _first_lines(text, count=None):
    if count is None:
        count = _FLAGS["header_lines"]
    lines = [line.strip() for line in (text or "").splitlines()]
    return [line for line in lines if line][:count]


def classify_anchor(post):
    """Return the anchor dict for a pooled EN post, or None

    The dict holds kind, name, date (the post's date_utc), and
    post_id. Only the first lines are searched, where the header
    sits; body mentions never anchor
    """
    for line in _first_lines(post.get("text")):
        for kind, pattern in _ANCHOR_PATTERNS:
            found = pattern.search(line)
            if found:
                return {
                    "kind": kind,
                    "name": _clean(found.group(1)),
                    "date": post.get("date_utc"),
                    "post_id": post.get("id"),
                }
    return None


def extract_bv(text):
    """Return the first Bilibili BV id in text, or None"""
    found = _BV_PATTERN.search(text or "")
    return found.group(0) if found else None


# Per-language upload title patterns, tried in order. Each maps a
# kind to a regex whose first group is the announced name
_UPLOAD_PATTERNS = {
    language: _patterns(pairs)
    for language, pairs in _FLAGS["upload_patterns"].items()
}


def classify_upload(language, title, form=None):
    """Return (kind, name) for a channel upload, or None

    kind is an anchor kind, or "out_of_scope" for uploads that must
    never raise an exception. form ("watch" or "shorts") is accepted
    for interface stability; titles classify without it
    """
    del form
    for kind, pattern in _UPLOAD_PATTERNS.get(language, ()):
        found = pattern.search(title or "")
        if found:
            name = _clean(found.group(1))
            # JP fallbacks can capture the channel prefix
            name = re.sub(r"^【[^】]*】\s*", "", name)
            return kind, _clean(name)
    return None

# CN post header patterns, searched in the first lines
_CN_PATTERNS = _patterns(_FLAGS["cn_patterns"])


def classify_cn_post(post):
    """Return (kind, bv) for a pooled CN post, or None

    bv is None when the header matches but the post carries no BV
    id; that is a missing-language case, not a parse failure
    """
    text = post.get("text") or ""
    for line in _first_lines(text):
        for kind, pattern in _CN_PATTERNS:
            if pattern.search(line):
                return kind, extract_bv(text)
    return None
