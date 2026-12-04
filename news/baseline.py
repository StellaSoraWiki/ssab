"""Read existing banner pages and edit their BannerData links.

The plan treats existing pages as read-only except for prev, next,
and alongside link edits. The helpers here locate the BannerData
template in a page's text, read its parameters, and rewrite one link
parameter at a time.
"""

import re

from shared.config import load_flags
from shared.wiki import api_get

_COMMON = load_flags("common")


def banner_page_titles():
    """Titles of every page that transcludes Template:BannerData."""
    titles = []
    cont = {}
    while True:
        data = api_get(
            {
                "action": "query",
                "list": "embeddedin",
                "eititle": "Template:BannerData",
                "einamespace": "0",
                "eilimit": str(_COMMON["wiki_list_limit"]),
                **cont,
            }
        )
        titles += [m["title"] for m in data["query"]["embeddedin"]]
        if "continue" not in data:
            break
        cont = data["continue"]
    return titles


def fetch_texts(titles):
    """Map each title to its wikitext, or None if the page is missing."""
    out = {}
    size = _COMMON["wiki_batch_size"]
    for i in range(0, len(titles), size):
        batch = titles[i:i + size]
        data = api_get(
            {
                "action": "query",
                "titles": "|".join(batch),
                "prop": "revisions",
                "rvprop": "content",
                "rvslots": "main",
            }
        )
        for page in data["query"]["pages"]:
            if "revisions" in page:
                out[page["title"]] = page["revisions"][0]["slots"]["main"][
                    "content"
                ]
            else:
                out[page["title"]] = None
    return out


def load_baseline():
    """Return {title: BannerData parameters} for every banner page."""
    texts = fetch_texts(banner_page_titles())
    baseline = {}
    for title, text in texts.items():
        if text is None:
            continue
        span = template_span(text, "BannerData")
        if span is not None:
            baseline[title] = parse_params(span[2])
    return baseline


def file_exists(file_name):
    """Whether a file page already exists on the wiki."""
    data = api_get(
        {
            "action": "query",
            "titles": f"File:{file_name}",
            "prop": "imageinfo",
        }
    )
    page = data["query"]["pages"][0]
    return "imageinfo" in page


def template_span(text, name):
    """(start, end, inner) of the first {{name ...}} block, or None."""
    match = re.search(r"\{\{\s*" + re.escape(name) + r"\b", text)
    if not match:
        return None
    depth = 0
    i = match.start()
    while i < len(text):
        pair = text[i:i + 2]
        if pair == "{{":
            depth += 1
            i += 2
        elif pair == "}}":
            depth -= 1
            i += 2
            if depth == 0:
                return (match.start(), i, text[match.end():i - 2])
        else:
            i += 1
    return None


def parse_params(inner):
    """Split a template body into {key: value} on top-level pipes."""
    parts = []
    depth = 0
    link = 0
    buf = []
    i = 0
    while i < len(inner):
        pair = inner[i:i + 2]
        if pair == "{{":
            depth += 1
            buf.append(pair)
            i += 2
        elif pair == "}}":
            depth -= 1
            buf.append(pair)
            i += 2
        elif pair == "[[":
            link += 1
            buf.append(pair)
            i += 2
        elif pair == "]]":
            link -= 1
            buf.append(pair)
            i += 2
        elif inner[i] == "|" and depth == 0 and link == 0:
            parts.append("".join(buf))
            buf = []
            i += 1
        else:
            buf.append(inner[i])
            i += 1
    parts.append("".join(buf))
    params = {}
    for part in parts:
        key, sep, value = part.partition("=")
        if sep:
            params[key.strip().lower()] = value.strip()
    return params


def set_param(text, name, key, new_value):
    """Return text with one template parameter set, or None.

    A parameter that is present gets its value replaced. A missing
    parameter is inserted before the template's closing braces, or
    before the alongside parameter for prev, to keep the documented
    parameter order.
    """
    span = template_span(text, name)
    if span is None:
        return None
    start, end, inner = span
    match = re.search(r"\|\s*" + re.escape(key) + r"\s*=\s*", inner)
    if match:
        value_start = match.end()
        value_end = inner.find("|", value_start)
        if value_end == -1:
            value_end = len(inner)
        while value_end > value_start and inner[value_end - 1] in " \t\r\n":
            value_end -= 1
        new_inner = inner[:value_start] + new_value + inner[value_end:]
    else:
        line = f"\n| {key} = {new_value}"
        anchor = None
        if key == "prev":
            anchor = re.search(r"\n\|\s*alongside\s*=", inner)
        if anchor:
            new_inner = inner[:anchor.start()] + line + inner[anchor.start():]
        else:
            trimmed = inner.rstrip()
            new_inner = trimmed + line + "\n"
    return text[:start + 2] + name + new_inner + text[end - 2:]


def apply_link_edit(text, field, value, mode):
    """Apply one planned link edit to a banner page's text.

    Mode "set" replaces the parameter with a single link. Mode
    "append" adds the link to the alongside list when it is absent.
    Returns the new text, or None when no edit is needed or possible.
    """
    span = template_span(text, "BannerData")
    if span is None:
        return None
    params = parse_params(span[2])
    current = params.get(field, "")
    link = f"[[{value}]]"
    if mode == "append":
        if value in current:
            return None
        new_value = f"{current}<br>{link}" if current else link
    else:
        if current == link:
            return None
        new_value = link
    return set_param(text, "BannerData", field, new_value)
