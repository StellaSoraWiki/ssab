# SPDX-License-Identifier: CC0-1.0

"""Match classified uploads to video anchors

Matching is title-primary: EN uploads must name the anchor (or its
alias-resolved page), other languages match on kind within a
14-day window either side of the anchor, since upload dates drift
from announcement dates. Exactly one candidate files; more than
one is an exception, never a guess. A language still missing
7 days after the anchor is an exception; before that it is a
late-fill candidate. Classified uploads matching no anchor are
exceptions too. Pure over stored records; no I/O beyond aliases
"""

import datetime
from pathlib import Path

import yaml

from core.config import load_flags
from pipelines.videos import classify

_FLAGS = load_flags("sources/videos")
LANGUAGES = tuple(_FLAGS["languages"])
WINDOW_DAYS = _FLAGS["window_days"]
MISSING_AFTER_DAYS = _FLAGS["missing_after_days"]
JP_LUMP_DAYS = _FLAGS["jp_lump_days"]

_DEFAULT_ALIASES = Path(__file__).parent / _FLAGS["aliases_file"]
_DEFAULT_OVERRIDES = Path(__file__).parent / _FLAGS["overrides_file"]


def load_aliases(path=None):
    """Return the announced-name to page-title alias mapping"""
    with Path(path or _DEFAULT_ALIASES).open(encoding="utf-8") as stream:
        data = yaml.safe_load(stream) or {}
    return {str(name): str(page) for name, page in data.items()}


def load_overrides(path=None):
    """Return operator-supplied IDs by anchor key and language"""
    path = Path(path or _DEFAULT_OVERRIDES)
    if not path.exists():
        return {}
    with path.open(encoding="utf-8") as stream:
        data = yaml.safe_load(stream) or {}
    return {
        str(key): {
            str(language): [str(video_id) for video_id in ids]
            for language, ids in (languages or {}).items()
        }
        for key, languages in data.items()
    }


def _moment(value):
    """Parse an ISO date or timestamp to an aware datetime, or None"""
    if value is None:
        return None
    if isinstance(value, datetime.datetime):
        moment = value
    elif isinstance(value, datetime.date):
        moment = datetime.datetime(value.year, value.month, value.day)
    else:
        text = str(value).strip().replace("Z", "+00:00")
        try:
            moment = datetime.datetime.fromisoformat(text)
        except ValueError:
            return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=datetime.timezone.utc)
    return moment


def _in_window(anchor_date, published):
    if anchor_date is None or published is None:
        return anchor_date is None
    return abs(published - anchor_date) <= datetime.timedelta(
        days=WINDOW_DAYS)


def _en_name_matches(candidate, anchor, page, aliases):
    return (
        candidate == anchor["name"]
        or candidate == page
        or aliases.get(candidate) == page
    )


def _candidates(anchor, page, language, uploads, aliases):
    """Classified uploads of the anchor kind that could file"""
    anchor_date = _moment(anchor.get("date"))
    found = []
    for upload in uploads:
        result = classify.classify_upload(
            language, upload.get("title"), upload.get("form"))
        if result is None:
            continue
        kind, name = result
        if kind != anchor["kind"]:
            continue
        if not _in_window(anchor_date, _moment(upload.get("published"))):
            continue
        if language == "EN" and anchor["kind"] != "guild_intro":
            if not _en_name_matches(name, anchor, page, aliases):
                continue
        found.append((upload, name))
    if anchor["kind"] == "guild_intro":
        named = [item for item in found if item[1] == anchor["name"]]
        # A single guild candidate files even when its title names
        # the Trekker in another language's form
        return named if named else found
    if language == "JP" and anchor["kind"] == "trekker_pv" and found:
        # The image PV and its teaser name the Trekker; story and
        # event PVs in the window name something else. Keep the
        # name group nearest the anchor
        def distance(item):
            published = _moment(item[0].get("published"))
            if anchor_date is None or published is None:
                return datetime.timedelta.max
            return abs(published - anchor_date)

        nearest_name = min(found, key=distance)[1]
        return [item for item in found if item[1] == nearest_name]
    return found


def _cn_candidates(anchor, cn_posts):
    """CN posts of the anchor kind inside the window"""
    anchor_date = _moment(anchor.get("date"))
    found = []
    for post in cn_posts or ():
        result = classify.classify_cn_post(post)
        if result is None or result[0] != anchor["kind"]:
            continue
        published = _moment(post.get("date_utc") or post.get("date"))
        if _in_window(anchor_date, published):
            found.append(result[1])
    return found


def _nearest(anchor, language, found):
    """Keep only the candidates closest to the anchor date

    Same-kind uploads recur weekly, so the 14-day window alone
    catches neighbours. The closest upload wins when it is
    strictly closest; ties stay ambiguous. Lumped JP kinds keep
    every candidate near the closest, so flavours of one video
    file together under the Japanese heading
    """
    anchor_date = _moment(anchor.get("date"))
    if anchor_date is None or len(found) < 2:
        return found
    dated = []
    for upload, name in found:
        published = _moment(upload.get("published"))
        if published is None:
            return found
        dated.append((abs(published - anchor_date), upload, name))
    dated.sort(key=lambda item: item[0])
    closest = dated[0][0]
    lump_days = JP_LUMP_DAYS.get(anchor["kind"]) if language == "JP" else None
    if lump_days is not None:
        keep = [item for item in dated
                if item[0] <= closest + datetime.timedelta(days=lump_days)]
    elif dated[1][0] == closest:
        keep = [item for item in dated if item[0] == closest]
    else:
        keep = dated[:1]
    return [(upload, name) for _dist, upload, name in keep]


def match_anchors(anchors, uploads_by_lang, cn_posts, aliases, now,
                  report_unmatched=True, overrides=None):
    """File uploads against anchors and report exceptions

    Returns {"filed": {anchor_key: {language: [video_id]}},
    "exceptions": [str], "unmatched": [upload]} where anchor_key
    is "<kind>:<page>" and page is alias-resolved. now is an ISO
    timestamp or datetime driving the missing-language clock
    """
    aliases = aliases or {}
    now = _moment(now)
    exceptions = []
    filed = {}
    pages = {}
    for anchor in anchors:
        page = aliases.get(anchor["name"], anchor["name"])
        pages[id(anchor)] = page
        filed.setdefault(f"{anchor['kind']}:{page}", {})

    # Candidate sets first, so an upload claimed by two anchors is
    # ambiguous for both instead of filing to whichever came first
    candidate_sets = {}
    claims = {}
    for anchor in anchors:
        page = pages[id(anchor)]
        for language in LANGUAGES:
            if language == "CN":
                continue
            uploads = (uploads_by_lang or {}).get(language, ())
            found = _candidates(anchor, page, language, uploads, aliases)
            found = _nearest(anchor, language, found)
            candidate_sets[(id(anchor), language)] = found
            for upload, _name in found:
                claims.setdefault(upload["post_id"], set()).add(
                    (id(anchor), language))

    # An upload claimed by several anchors files to the nearest
    # one only; weekly neighbours must not contest each other
    for post_id, claimants in claims.items():
        if len(claimants) < 2:
            continue
        def _distance(claimant, post_id=post_id):
            anchor = next(a for a in anchors if id(a) == claimant[0])
            upload = next(
                u for u, _n in candidate_sets[claimant]
                if u["post_id"] == post_id)
            anchor_date = _moment(anchor.get("date"))
            published = _moment(upload.get("published"))
            if anchor_date is None or published is None:
                return datetime.timedelta.max
            return abs(published - anchor_date)
        winner = min(claimants, key=_distance)
        for claimant in claimants:
            if claimant != winner:
                candidate_sets[claimant] = [
                    item for item in candidate_sets[claimant]
                    if item[0]["post_id"] != post_id
                ]
    claims = {}
    for claimant, found in candidate_sets.items():
        for upload, _name in found:
            claims.setdefault(upload["post_id"], set()).add(claimant)
    considered = set()
    for anchor in anchors:
        page = pages[id(anchor)]
        key = f"{anchor['kind']}:{page}"
        anchor_date = _moment(anchor.get("date"))
        for language in LANGUAGES:
            if language == "CN":
                bvs = [bv for bv in _cn_candidates(anchor, cn_posts)
                       if bv]
                if len(bvs) == 1:
                    filed[key][language] = bvs
                elif len(bvs) > 1:
                    exceptions.append(
                        f"{key}: {len(bvs)} CN candidates "
                        f"({', '.join(bvs)}), not filed")
                elif anchor["kind"] == "guild_intro":
                    # No Chinese guild source is tracked; the slot
                    # files only if a BV id ever resolves
                    pass
                else:
                    _missing(key, language, anchor_date, now, exceptions)
                continue
            found = candidate_sets[(id(anchor), language)]
            for upload, _name in found:
                considered.add(upload["post_id"])
            contested = [
                upload for upload, _name in found
                if len(claims[upload["post_id"]]) > 1
            ]
            if contested:
                ids = ", ".join(u["post_id"] for u in contested)
                exceptions.append(
                    f"{key}: {language} candidate(s) {ids} also match "
                    "another anchor, not filed")
                continue
            # Lumped JP kinds: every candidate files
            lumped = language == "JP" and anchor["kind"] in JP_LUMP_DAYS
            if len(found) == 1 or (lumped and found):
                filed[key][language] = [u["post_id"] for u, _ in found]
            elif len(found) > 1:
                ids = ", ".join(u["post_id"] for u, _ in found)
                exceptions.append(
                    f"{key}: {len(found)} {language} candidates "
                    f"({ids}), not filed")
            elif anchor["kind"] == "guild_intro" and language == "KR":
                # Most guilds never got a Korean short; the slot
                # files only if one ever resolves
                pass
            else:
                _missing(key, language, anchor_date, now, exceptions)

    # Operator overrides file exactly as listed and silence the
    # slot's missing or ambiguous exception
    for key, languages in (overrides or {}).items():
        if key not in filed:
            continue
        for language, ids in languages.items():
            if ids:
                filed[key][language] = list(ids)
            exceptions = [
                item for item in exceptions
                if not (
                    item.startswith(f"{key}:")
                    and f" {language} " in item
                )
            ]
    unmatched = []
    for language in LANGUAGES if report_unmatched else ():
        if language == "CN":
            continue
        for upload in (uploads_by_lang or {}).get(language, ()):
            if upload["post_id"] in considered:
                continue
            result = classify.classify_upload(
                language, upload.get("title"), upload.get("form"))
            if result is None or result[0] == "out_of_scope":
                continue
            unmatched.append(upload)
            exceptions.append(
                f"unmatched {language} upload {upload['post_id']}: "
                f"{upload.get('title')}")
    return {
        "filed": filed,
        "exceptions": exceptions,
        "unmatched": unmatched,
    }


def _missing(key, language, anchor_date, now, exceptions):
    """Exception once a language is missing past the grace period"""
    if anchor_date is None or now is None:
        return
    if now - anchor_date > datetime.timedelta(days=MISSING_AFTER_DAYS):
        exceptions.append(f"{key}: {language} video missing")
