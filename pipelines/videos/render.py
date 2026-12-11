# SPDX-License-Identifier: CC0-1.0

"""Render filed videos into page wikitext.

The input is a filed set: {kind: {language: [video_id, ...]}}.
Kinds are trekker_pv, trekker_call, guild_intro, disc_preview, and
event_pv. Languages are EN, JP, KR, CN, and CHT, always rendered in
that order with full-name bold labels; absent languages are omitted
and a kind with nothing filed gets no heading. CN embeds use
<bilibili>, every other language <youtube>, never with a width.

Rendering is deterministic and idempotent: rendering already
rendered text with the same filed set returns it unchanged, so
late-fill is a re-render rather than an append. Existing embeds in a
managed section whose ids are not in the filed set are preserved
verbatim above the managed headings; embeds that are filed move
into their type and language slot. Other content in a managed
section is replaced.
"""

import mwparserfromhell

from core import wikitext

LANGUAGES = ("EN", "JP", "KR", "CN", "CHT")
LABELS = {
    "EN": "English",
    "JP": "Japanese",
    "KR": "Korean",
    "CN": "Chinese",
    "CHT": "Traditional Chinese",
}
# Kinds without a heading render labels only, under the page heading
HEADINGS = {
    "trekker_pv": "Trekker PV",
    "trekker_call": "Trekker's Call",
    "guild_intro": "Guild Introduction",
    "disc_preview": None,
    "event_pv": None,
}
TREKKER_KINDS = ("trekker_pv", "trekker_call", "guild_intro")


def _check(filed, kinds):
    for kind in kinds:
        if kind not in HEADINGS:
            raise ValueError(f"unknown video kind: {kind}")
    for kind, by_language in filed.items():
        if kind not in HEADINGS:
            raise ValueError(f"unknown video kind: {kind}")
        for language in by_language:
            if language not in LABELS:
                raise ValueError(f"unknown video language: {language}")


def _embed(language, video_id):
    tag = "bilibili" if language == "CN" else "youtube"
    return f"<{tag}>{video_id}</{tag}>"


def render_section(filed, kinds):
    """Managed wikitext for kinds, in the given kind order.

    Each kind with anything filed renders its type heading (kinds
    without one render labels only), then per language a bold label
    and one embed line per video id, duplicates dropped. Returns ""
    when nothing is filed for kinds, else text ending in a newline.
    """
    _check(filed, kinds)
    lines = []
    for kind in kinds:
        by_language = filed.get(kind) or {}
        present = [
            language
            for language in LANGUAGES
            if by_language.get(language)
        ]
        if not present:
            continue
        if HEADINGS[kind]:
            lines.append(f"==== {HEADINGS[kind]} ====")
        for language in present:
            lines.append(f"'''{LABELS[language]}'''")
            seen = []
            for video_id in by_language[language]:
                if video_id not in seen:
                    seen.append(video_id)
                    lines.append(_embed(language, video_id))
    if not lines:
        return ""
    return "\n".join(lines) + "\n"


def _headings(text):
    """[(name, level, start, end)] for top-level headings, in order."""
    found = []
    offset = 0
    for node in wikitext.parse(text).nodes:
        size = len(str(node))
        if isinstance(node, mwparserfromhell.nodes.Heading):
            found.append(
                (str(node.title).strip(), node.level, offset,
                 offset + size)
            )
        offset += size
    return found


def _section(text, name, level):
    """(start, body_start, end) of a named section, or None.

    The body runs to the next heading of the same or a higher level
    (a level number less than or equal to the section's).
    """
    heads = _headings(text)
    for index, (head_name, head_level, start, end) in enumerate(heads):
        if head_name == name and head_level == level:
            body_end = len(text)
            for _, next_level, next_start, _ in heads[index + 1:]:
                if next_level <= level:
                    body_end = next_start
                    break
            return start, end, body_end
    return None


def _filed_ids(filed):
    return {
        video_id
        for by_language in filed.values()
        for ids in by_language.values()
        for video_id in ids
    }


def _preserved(body, filed):
    """Existing embed lines in body whose ids are not filed."""
    filed_ids = _filed_ids(filed)
    lines = []
    for node in wikitext.parse(body).filter_tags():
        if str(node.tag) not in ("youtube", "bilibili"):
            continue
        if str(node.contents).strip() in filed_ids:
            continue
        line = str(node)
        if line not in lines:
            lines.append(line)
    return "".join(line + "\n" for line in lines)


def _splice(text, start, end, block):
    """Replace text[start:end] with block, newline-separated."""
    before = text[:start]
    after = text[end:]
    if before and not before.endswith("\n"):
        before += "\n"
    if block and not block.endswith("\n"):
        block += "\n"
    return before + block + after


def _replace_section(text, name, level, heading, filed, kinds):
    """Page text with a managed section re-rendered, or None.

    None means the section does not exist yet.
    """
    span = _section(text, name, level)
    if span is None:
        return None
    start, body_start, end = span
    body = text[body_start:end]
    block = heading + "\n" + _preserved(body, filed)
    block += render_section(filed, kinds)
    return _splice(text, start, end, block)


def _append_section(text, heading, filed, kinds, under=None):
    """Append a managed section, under a level-2 heading if given."""
    block = heading + "\n" + render_section(filed, kinds)
    if under is not None:
        span = _section(text, under, 2)
        if span is not None:
            return _splice(text, span[2], span[2], block)
    return _splice(text, len(text), len(text), block)


def _finish(original, rendered):
    """Match the page's final-newline convention

    The wiki strips a trailing newline on save, so rendering a
    page that ends without one must not add one back, or every
    re-render plans a phantom edit
    """
    if original and not original.endswith("\n"):
        return rendered.rstrip("\n")
    return rendered


def render_trekker_page(text, filed):
    """Trekker page with PV, Call, and Guild Introduction filed.

    Replaces the level-3 Videos section, preserving unfiled embeds
    above the managed headings. Without a Videos heading, the
    section is added at the end of Gallery, or at the end of the
    page when there is no Gallery either. Nothing filed and no
    Videos heading leaves the page unchanged.
    """
    _check(filed, TREKKER_KINDS)
    done = _replace_section(
        text, "Videos", 3, "=== Videos ===", filed, TREKKER_KINDS
    )
    if done is not None:
        return _finish(text, done)
    if not render_section(filed, TREKKER_KINDS):
        return text
    return _finish(text, _append_section(
        text, "=== Videos ===", filed, TREKKER_KINDS, under="Gallery"
    ))


def render_disc_page(text, filed):
    """Disc page with preview videos under a Preview heading.

    An existing level-2 Preview section is re-rendered in place,
    preserving unfiled embeds. Otherwise Preview is inserted after
    the Acquisition section, or appended when there is none.
    Nothing filed and no Preview heading leaves the page unchanged.
    """
    kinds = ("disc_preview",)
    _check(filed, kinds)
    done = _replace_section(
        text, "Preview", 2, "==Preview==", filed, kinds
    )
    if done is not None:
        return _finish(text, done)
    if not render_section(filed, kinds):
        return text
    return _finish(text, _append_section(
        text, "==Preview==", filed, kinds, under="Acquisition"
    ))


def render_event_page(text, filed):
    """Event page with the event PV filed under Videos.

    Replaces the level-3 Videos section, preserving unfiled embeds
    above the labels. Without a Videos heading the section is
    appended; nothing filed and no heading leaves the page
    unchanged.
    """
    kinds = ("event_pv",)
    _check(filed, kinds)
    done = _replace_section(
        text, "Videos", 3, "=== Videos ===", filed, kinds
    )
    if done is not None:
        return _finish(text, done)
    if not render_section(filed, kinds):
        return text
    return _finish(text, _append_section(
        text, "=== Videos ===", filed, kinds))
