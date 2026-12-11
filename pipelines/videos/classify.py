# SPDX-License-Identifier: CC0-1.0

"""Classify video anchors, channel uploads, and CN pool posts

Anchors come from pooled EN timeline posts. Uploads come from the
official YouTube channels. CN videos resolve from BV ids carried in
pooled Bilibili post text. Classification is title-pattern only;
matching uploads to anchors lives in match.py
"""

import re

# Anchor headers, searched in the first lines of an EN post
_ANCHOR_PATTERNS = (
    ("trekker_pv", re.compile(
        r"Stella Sora Trekker PV\s*\|\s*([^:\n]+?)\s*(?::|$)")),
    ("trekker_call", re.compile(
        r"Trekker['’]s Call\s*[|丨｜]\s*(.+?)\s*$")),
    ("disc_preview", re.compile(
        r"Stella Sora Runic Disc\s*[–—-]\s*[\"“](.+?)[\"”]\s*Preview")),
    ("event_pv", re.compile(
        r"Stella Sora Limited Event PV\s*\|\s*(.+?)\s*$")),
)

_BV_PATTERN = re.compile(r"\bBV[0-9A-Za-z]{10}\b")

# Characters that decorate titles but are never part of a name
_DECORATION = " \t✧🌟📳💿⭐★・|｜"


def _clean(name):
    """Strip title decoration and hashtag suffixes from a name"""
    name = re.sub(r"(\s+#[^\s#]+)+\s*$", "", name)
    return name.strip(_DECORATION).strip()


def _first_lines(text, count=5):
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
    "EN": (
        ("trekker_pv", re.compile(
            r"Stella Sora Trekker PV\s*\|\s*([^:\n]+?)\s*(?::|$)")),
        ("trekker_call", re.compile(
            r"Trekker['’]s Call\s*[|丨｜]\s*(.+?)\s*$")),
        ("disc_preview", re.compile(
            r"Stella Sora Runic Disc\s*[–—-]\s*[\"“](.+?)[\"”]"
            r"\s*Preview")),
        ("event_pv", re.compile(
            r"Stella Sora Limited Event PV\s*\|\s*(.+?)\s*$")),
        # Guild short: ✧<Guild> | <Trekker>✧
        ("guild_intro", re.compile(r"✧[^|｜]+[|｜]\s*(.+?)\s*✧?\s*$")),
    ),
    "JP": (
        # Advert, never an exception
        ("out_of_scope", re.compile(r"[『「](.+?)[』」]\s*イメージPV")),
        ("out_of_scope", re.compile(r"(.+?)\s*イメージPV")),
        # Disc flavours lump together against the EN anchor
        ("disc_preview", re.compile(
            r"ロスレコ\s*[「『](.+?)[」』]\s*"
            r"(?:楽曲紹介動画|イメージMV|楽曲紹介)")),
        ("disc_preview", re.compile(r"ロスレコ\s*[「『](.+?)[」』]")),
        ("event_pv", re.compile(r"[「『](.+?)[」』]\s*イベントPV")),
        ("trekker_call", re.compile(
            r"[『「](.+?)[』」][^『「]*声優発表")),
        ("trekker_call", re.compile(
            r"声優発表\s*[|｜:：]\s*(.+?)\s*$")),
        ("trekker_call", re.compile(r"(.+?)\s*声優発表")),
        # Newer Call form: 巡遊者紹介 | 『Name』
        ("trekker_call", re.compile(
            r"巡遊者紹介\s*[|｜]\s*[『「](.+?)[』」]")),
        ("guild_intro", re.compile(
            r"キャラクター紹介\s*[|｜]\s*(.+?)\s*$")),
        ("guild_intro", re.compile(
            r"[『「](.+?)[』」][^『「]*キャラクター紹介")),
        ("guild_intro", re.compile(r"(.+?)\s*キャラクター紹介")),
        ("trekker_pv", re.compile(
            r"【ステラソラ】\s*[『「]?(.+?)[』」]?\s*PV\s*$")),
        ("trekker_pv", re.compile(r"[『「](.+?)[』」]\s*PV\s*$")),
        ("trekker_pv", re.compile(r"^(.+?)\s*PV\s*$")),
    ),
    "KR": (
        ("trekker_pv", re.compile(r"특별\s*PV\s*['‘](.+?)['’]")),
        ("trekker_call", re.compile(
            r"\[여행가\s*친추\]\s*(.+?)\s*$")),
        ("disc_preview", re.compile(
            r"레코드\s*소개\s*[-–—]\s*['‘](.+?)['’]")),
        ("event_pv", re.compile(
            r"신규\s*이벤트\s*스토리\s*[「『](.+?)[」』]\s*PV")),
        ("event_pv", re.compile(r"[「『](.+?)[」』]\s*PV")),
        # Guild short: [<guild> 여단] <Trekker>
        ("guild_intro", re.compile(r"\[[^\]]*여단\]\s*(.+?)\s*$")),
    ),
    "CHT": (
        ("trekker_pv", re.compile(r"《星塔旅人》\s*(.+?)\s*角色PV")),
        ("trekker_call", re.compile(
            r"旅人之邀\s*[|｜]\s*(.+?)\s*✧?\s*$")),
        ("disc_preview", re.compile(
            r"[祕秘]紋鑑賞\s*[—–-]+\s*[「『](.+?)[」』]")),
        ("event_pv", re.compile(
            r"[「『](.+?)[」』]\s*限[時时]活動PV")),
        # Guild short: ✧<guild>丨<Trekker>✧
        ("guild_intro", re.compile(
            r"✧[^丨|｜]+[丨|｜]\s*(.+?)\s*✧?\s*$")),
    ),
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
_CN_PATTERNS = (
    ("trekker_pv", re.compile(r"《星塔旅人》\s*(.+?)\s*角色PV")),
    ("trekker_call", re.compile(r"旅人初[见見]\s*[|｜]\s*(.+?)\s*$")),
    ("disc_preview", re.compile(
        r"[秘祕]纹[鉴鑑][赏賞]\s*[—–-]+\s*[「『](.+?)[」』]")),
    ("event_pv", re.compile(r"[「『](.+?)[」』]\s*限[时時]活动PV")),
    ("event_pv", re.compile(r"[「『](.+?)[」』]\s*限[时時]活動PV")),
)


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
