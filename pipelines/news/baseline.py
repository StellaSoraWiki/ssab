# SPDX-License-Identifier: CC0-1.0

"""Read existing banner pages and edit their BannerData links.

The plan treats existing pages as read-only except for prev, next,
and alongside link edits. Wikitext reads and edits go through
core.wikitext, which parses with mwparserfromhell.
"""

from core import wikitext
from core.config import load_flags
from core.wiki import api_get

_COMMON = load_flags("core/common")


def _transcluding_titles(template):
    """Titles of every page that transcludes the named template."""
    titles = []
    cont = {}
    while True:
        data = api_get(
            {
                "action": "query",
                "list": "embeddedin",
                "eititle": template,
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


def banner_page_titles():
    """Titles of every page that transcludes Template:BannerData."""
    return _transcluding_titles("Template:BannerData")


def series_page_titles():
    """Titles of every page that transcludes Template:BannerSeriesTop."""
    return _transcluding_titles("Template:BannerSeriesTop")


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


def load_baseline_texts():
    """Return {title: wikitext} for every banner page."""
    return fetch_texts(banner_page_titles())


def parse_baseline(texts):
    """Return {title: BannerData parameters} from banner page texts."""
    baseline = {}
    for title, text in texts.items():
        if text is None:
            continue
        params = wikitext.template_params(text, "BannerData")
        if params is not None:
            baseline[title] = params
    return baseline


def load_baseline():
    """Return {title: BannerData parameters} for every banner page."""
    return parse_baseline(load_baseline_texts())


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


def apply_link_edit(text, field, value, mode):
    """Apply one planned link edit to a banner page's text.

    Mode "set" replaces the parameter with a single link. Mode
    "append" adds the link to the alongside list when it is absent.
    Returns the new text, or None when no edit is needed or possible.
    """
    params = wikitext.template_params(text, "BannerData")
    if params is None:
        return None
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
    return wikitext.set_template_param(text, "BannerData", field, new_value)
