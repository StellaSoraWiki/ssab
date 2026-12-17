# SPDX-License-Identifier: CC0-1.0

"""Read Social Media Posts records and extract post descriptions."""

import re

from connectors.pacchi import ACCOUNTS
from core.config import load_flags
from core.storage import load_json


_FLAGS = load_flags("sources/posts")
_SERIES_NAMES = tuple(_FLAGS["smp_series_names"])
_CREDIT = re.compile(_FLAGS["smp_credit_pattern"])


def build_pool():
    """Return saved post pools ordered by timestamp for each language."""
    pool = {lang: {} for lang in ACCOUNTS}
    try:
        search = load_json(_FLAGS["smp_search_record"])["searches"]
        for per_lang in search.values():
            for lang, posts in per_lang.items():
                for p in posts:
                    pool[lang][p["id"]] = p
    except FileNotFoundError:
        pass
    for lang in ACCOUNTS:
        for name in (
            f"smp_posts_timeline_{lang}.json",
            f"smp_posts_windows_{lang}.json",
            f"smp_posts_extra_{lang}.json",
        ):
            try:
                data = load_json(name)
            except FileNotFoundError:
                continue
            for p in (data["posts"] if isinstance(data, dict) else data):
                pool[lang][p["id"]] = p
    return {
        lang: sorted(d.values(), key=lambda p: p["timestamp_ms"])
        for lang, d in pool.items()
    }


def post_body(text):
    """Return the post text without the series header, credits, or hashtag tail."""
    lines = (text or "").split("\n")
    while lines and not lines[0].strip():
        lines.pop(0)
    if lines:
        first = lines[0]
        if (
            any(series in first for series in _SERIES_NAMES)
            or first.startswith(("🌟", "✧", "【", "📝"))
            or "丨" in first
        ):
            lines.pop(0)
    while lines and (
        not lines[-1].strip() or all(t.startswith("#") for t in lines[-1].split())
    ):
        lines.pop()
    lines = [ln for ln in lines if not _CREDIT.match(ln.strip())]
    out = []
    for ln in lines:
        if not ln.strip() and out and not out[-1].strip():
            continue
        out.append(ln)
    while out and not out[0].strip():
        out.pop(0)
    while out and not out[-1].strip():
        out.pop()
    return "\n".join(out).strip()
