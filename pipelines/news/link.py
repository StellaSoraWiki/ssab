# SPDX-License-Identifier: CC0-1.0

"""Link banner records to their Japanese and Traditional Chinese posts.

The English announcement is authoritative. Counterpart posts announce
one banner each and state its period in local time, so a banner links
when its kind and converted end time match exactly one English
banner. A counterpart announcement with no English match is an
exception: the banner gets no page.
"""

import datetime
import re

from core.config import load_flags
from pipelines.news import parse

_FLAGS = load_flags("sources/news")
_BANNER_OFFSET_HOURS = int(
    _FLAGS["banner_utc_offset"].partition(":")[0]
)
# Hours to subtract from a local timestamp to reach banner time
_JP_SHIFT = datetime.timedelta(
    hours=_FLAGS["jp_utc_offset_hours"] - _BANNER_OFFSET_HOURS
)
_TW_SHIFT = datetime.timedelta(
    hours=_FLAGS["tw_utc_offset_hours"] - _BANNER_OFFSET_HOURS
)

_JP_KINDS = dict(_FLAGS["jp_kinds"])
_LB = "【"
_RB = "】"
_TL = "「"
_TR = "」"


def _end_iso(parts, shift):
    moment = datetime.datetime(*parts) - shift
    return f"{moment:%Y-%m-%dT%H:%M}{_FLAGS['banner_utc_offset']}"


def extract_jp_announcements(post):
    """Announcements in one Japanese post: name, kind, and end time."""
    title = post["title"]
    kind = None
    name = ""
    for word, mapped in _JP_KINDS.items():
        marker = word + "ピックアップガチャ" + _LB
        if marker in title:
            kind = mapped
            name = title.split(marker, 1)[1].split(_RB, 1)[0]
            break
    if kind is None:
        return []
    text = parse.blocks_text(parse.content_blocks(post["content_html"]))
    period = re.search(
        r"開催期間：(\d{4})年(\d{1,2})月(\d{1,2})日(?:\([^)]*\))?"
        r"(?:\s*(?:メンテナンス後|(\d{1,2}):(\d{2})))?"
        r"\s*[～~]\s*(\d{4})年(\d{1,2})月(\d{1,2})日(?:\([^)]*\))?"
        r"(?:\s*(\d{1,2}):(\d{2}))?まで",
        text,
    )
    if not period:
        return []
    end_parts = [
        int(period.group(6)),
        int(period.group(7)),
        int(period.group(8)),
        int(period.group(9) or 23),
        int(period.group(10) or 59),
    ]
    return [
        {
            "name": name.strip(),
            "kind": kind,
            "end_iso": _end_iso(end_parts, _JP_SHIFT),
            "post_id": post["post_id"],
        }
    ]


def extract_tw_announcements(post):
    """Announcements in one Traditional Chinese post."""
    title = post["title"]
    if "招募" not in title or _TL not in title:
        return []
    name = title.split(_TL, 1)[1].split(_TR, 1)[0]
    text = parse.blocks_text(parse.content_blocks(post["content_html"]))
    if "5星旅人" in text:
        kind = "trekker"
    elif "5星祕紋" in text:
        kind = "disc"
    else:
        return []
    period = re.search(
        r"(\d{4})/(\d{1,2})/(\d{1,2})"
        r"(?:\s*(?:維護結束後|(\d{1,2}):(\d{2})))?"
        r"\s*[～~]\s*(\d{4})/(\d{1,2})/(\d{1,2})\s*(\d{1,2}):(\d{2})",
        text,
    )
    if not period:
        return []
    end_parts = [int(period.group(i)) for i in (6, 7, 8, 9, 10)]
    return [
        {
            "name": name.strip(),
            "kind": kind,
            "end_iso": _end_iso(end_parts, _TW_SHIFT),
            "post_id": post["post_id"],
        }
    ]


_EXTRACTORS = {
    "jp": extract_jp_announcements,
    "zh-tw": extract_tw_announcements,
}
_POST_FIELDS = {"jp": "jp_post_id", "zh-tw": "tw_post_id"}


def cross_link(banners, posts):
    """Link banners across languages in place; return exceptions."""
    exceptions = []
    by_key = {}
    for banner in banners:
        if banner["end_iso"] and banner["status"] != "exception":
            key = (banner["kind"], banner["end_iso"])
            by_key.setdefault(key, []).append(banner)
    for post in posts:
        extractor = _EXTRACTORS.get(post["language"])
        if extractor is None:
            continue
        for announcement in extractor(post):
            key = (announcement["kind"], announcement["end_iso"])
            matches = by_key.get(key, [])
            label = (
                f"{post['language']} post {announcement['post_id']} "
                f"announces {announcement['name']}"
            )
            if len(matches) != 1:
                exceptions.append(
                    f"{label}: matched {len(matches)} English "
                    f"banner(s), expected 1"
                )
                continue
            banner = matches[0]
            banner[_POST_FIELDS[post["language"]]] = announcement["post_id"]
            banner["localized_names"][post["language"]] = announcement["name"]
    return exceptions
