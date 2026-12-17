# SPDX-License-Identifier: CC0-1.0

"""Parse wikitext with mwparserfromhell.

One home for the wikitext reads the pipelines need: template
parameters, wikilinks, external links, category links, and section
spans. Callers get plain strings and dictionaries, never parser
nodes, so the parsing library can change in exactly one place.
"""

import mwparserfromhell

from core.config import load_flags

_CATEGORY_PREFIX = load_flags("core/common")["category_prefix"]


def parse(text):
    """Parse wikitext into a node tree."""
    return mwparserfromhell.parse(text or "")


def _name_matches(node, name):
    return str(node.name).strip().casefold() == name.casefold()


def find_template(text, name):
    """First template node named name in the text, or None."""
    for node in parse(text).filter_templates():
        if _name_matches(node, name):
            return node
    return None


def has_template(text, name):
    """Whether the text transcludes a template named name."""
    return find_template(text, name) is not None


def template_params(text, name):
    """{key: value} of the first template named name, or None.

    Keys are lowercased and stripped; values are stripped. Positional
    parameters carry no key and are skipped.
    """
    node = find_template(text, name)
    if node is None:
        return None
    params = {}
    for param in node.params:
        if param.showkey:
            key = str(param.name).strip().lower()
            params[key] = str(param.value).strip()
    return params


def _template_offsets(code, target):
    """(start, end) character offsets of a top-level node in its text."""
    start = 0
    for node in code.nodes:
        if node is target:
            return start, start + len(str(node))
        start += len(str(node))
    return None


def _param_offset(template, target):
    """Offset of one parameter's pipe within the template's text."""
    offset = 2 + len(str(template.name))
    for param in template.params:
        if param is target:
            return offset
        offset += 1 + len(str(param))
    return None


def _find_param(template, key):
    for param in template.params:
        if param.showkey and str(param.name).strip() == key:
            return param
    return None


def set_template_param(text, name, key, new_value):
    """Return text with one template parameter set, or None.

    A parameter that is present gets its value replaced, keeping the
    whitespace around the old value. A missing parameter is inserted
    as a new "| key = value" line before the template's closing
    braces, or before the alongside parameter for prev, to keep the
    documented parameter order. Only a top-level template is edited.
    """
    code = parse(text)
    template = None
    for node in code.filter_templates(recursive=False):
        if _name_matches(node, name):
            template = node
            break
    if template is None:
        return None
    start, end = _template_offsets(code, template)
    param = _find_param(template, key)
    if param is not None:
        old = str(param.value)
        lead = old[: len(old) - len(old.lstrip())]
        trail = old[len(old.rstrip()):]
        param.value = lead + new_value + trail
        return str(code)
    line = f"\n| {key} = {new_value}"
    anchor = _find_param(template, "alongside") if key == "prev" else None
    if anchor is not None:
        at = start + _param_offset(template, anchor)
        if at > start and text[at - 1] == "\n":
            at -= 1
        return text[:at] + line + text[at:]
    rendered = str(template)
    name_text = str(template.name)
    # The name node absorbs whitespace that follows it; that
    # whitespace belongs to the body, not the name
    inner_start = 2 + len(name_text) - len(name_text.lstrip())
    inner_start += len(name_text.strip())
    inner = rendered[inner_start:-2]
    new_inner = inner.rstrip() + line + "\n"
    return text[:start] + "{{" + name + new_inner + "}}" + text[end:]


def wikilink_titles(text):
    """Titles of every wikilink in the text, in order."""
    return [
        str(node.title).strip() for node in parse(text).filter_wikilinks()
    ]


def first_wikilink_title(text, prefix=None):
    """Title of the first wikilink, optionally with a title prefix."""
    for title in wikilink_titles(text):
        if prefix is None or title.startswith(prefix):
            return title
    return None


def external_links(text):
    """(url, label) pairs for every bracketed external link.

    The label is the link's display text, or "" when the link carries
    none.
    """
    links = []
    for node in parse(text).filter_external_links():
        label = str(node.title) if node.title is not None else ""
        links.append((str(node.url), label))
    return links


def category_links(text):
    """Full "[[Category:...]]" strings for every category link."""
    links = []
    for node in parse(text).filter_wikilinks():
        if str(node.title).strip().startswith(_CATEGORY_PREFIX):
            links.append(str(node).strip())
    return links


def category_name(link_text):
    """Inner text of one category link, without the Category: prefix.

    A sort key stays attached ("Name|sort"), matching the raw text
    between the brackets.
    """
    for node in parse(link_text).filter_wikilinks():
        title = str(node.title).strip()
        if title.startswith(_CATEGORY_PREFIX):
            name = title[len(_CATEGORY_PREFIX):]
            if node.text is not None:
                name += "|" + str(node.text)
            return name
    return link_text


def is_category_link(text):
    """Whether the text is exactly one category link and nothing else."""
    stripped = (text or "").strip()
    if not stripped.startswith("[["):
        return False
    links = category_links(stripped)
    return links == [stripped]


def _headings(text, level):
    """(name, start, end) for each heading of one level, in order."""
    code = parse(text)
    found = []
    offset = 0
    for node in code.nodes:
        size = len(str(node))
        if isinstance(node, mwparserfromhell.nodes.Heading):
            if node.level == level:
                found.append((str(node.title).strip(), offset, offset + size))
        offset += size
    return found


def split_sections(text, level=2):
    """[(section name, section body)] split at headings of one level.

    Text before the first heading is dropped. A body runs from just
    after its heading to just before the next heading of that level.
    """
    heads = _headings(text, level)
    sections = []
    for index, (name, _, head_end) in enumerate(heads):
        body_end = heads[index + 1][1] if index + 1 < len(heads) else len(text)
        sections.append((name, text[head_end:body_end]))
    return sections


def section_span(text, name, level=2):
    """(start, end) offsets of one named section, or None.

    The span covers the heading through the end of its body, which is
    the next heading of the same level or the end of the text.
    """
    heads = _headings(text, level)
    for index, (head_name, start, _) in enumerate(heads):
        if head_name == name:
            end = heads[index + 1][1] if index + 1 < len(heads) else len(text)
            return start, end
    return None
