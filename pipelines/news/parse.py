# SPDX-License-Identifier: CC0-1.0

"""Extract banner announcements and maintenance windows from pipelines.posts.

Recruitment posts announce each banner with an image, an intro line,
a recruitment period, and details that name the boosted ★5 and ★4
items. Other posts mention banners compactly: the ★5 item, the banner
name, and sometimes a period and a rerun marker. Only the recruitment
form carries the full featured list.
"""

import datetime
import re
from html.parser import HTMLParser

_BLOCK_TAGS = frozenset(
    {"p", "div", "li", "br", "tr", "h1", "h2", "h3", "h4", "section"}
)


class _BlockParser(HTMLParser):
    """Split post HTML into image and text blocks in document order."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.blocks = []
        self._text = []

    def _flush(self):
        line = re.sub(r"\s+", " ", "".join(self._text)).strip()
        self._text = []
        if line:
            self.blocks.append(("text", line))

    def handle_starttag(self, tag, attrs):
        if tag == "img":
            self._flush()
            src = dict(attrs).get("src", "")
            if src:
                self.blocks.append(("image", src))
        elif tag in _BLOCK_TAGS:
            self._flush()

    def handle_endtag(self, tag):
        if tag in _BLOCK_TAGS:
            self._flush()

    def handle_data(self, data):
        self._text.append(data)

    def close(self):
        super().close()
        self._flush()


def content_blocks(content_html):
    """Return ("image", url) and ("text", line) blocks for post HTML."""
    parser = _BlockParser()
    parser.feed(content_html or "")
    parser.close()
    return parser.blocks


def blocks_text(blocks):
    """Return the plain text of a block list, one block per line."""
    return "\n".join(value for kind, value in blocks if kind == "text")


_MONTHS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "sept": 9, "oct": 10, "nov": 11,
    "dec": 12,
}
_DATETIME_RE = re.compile(
    r"([A-Za-z]{3,4})\.?\s+(\d{1,2}),\s*(\d{4})"
    r"(?:\s+(\d{1,2}):(\d{2})(?::(\d{2}))?)?"
    r"(?:\s*\(UTC-7\))?"
    r"(?:\s+(after maintenance))?",
    re.IGNORECASE,
)


def parse_datetime(value):
    """Parse one date or datetime as stated in a post.

    Returns (moment, after_maintenance) where moment is a datetime
    when the value carries a time and a date otherwise. Returns
    (None, False) when the value does not parse.
    """
    match = _DATETIME_RE.search(value)
    if not match:
        return None, False
    month = _MONTHS.get(match.group(1).lower())
    if month is None:
        return None, False
    after = match.group(7) is not None
    day = datetime.date(int(match.group(3)), month, int(match.group(2)))
    if match.group(4) is None:
        return day, after
    moment = datetime.datetime(
        day.year, day.month, day.day,
        int(match.group(4)), int(match.group(5)),
    )
    return moment, after


_INTRO_RE = re.compile(
    r"(?:Limited|Exclusive)(?:\s+limited)?\s+recruitment event:\s*"
    r"(.+?)\s*will begin soon!"
)
_FIVE_RE = re.compile(
    r"★5\s+(?:Runic\s+)?(Trekker|Disc)\b[:,]?\s*(?:the\s+)?"
    r"(\[[^\]]+\]|[^.!]+?)(?=\s+is boosted|\s+will\b|[.!]|$)"
)
_FOUR_RE = re.compile(
    r"★4\s+(?:Trekkers|Discs)\b[:,]?\s*(.+?)"
    r"(?=\s*,?\s*(?:is|are)\s+also boosted)"
)


def _clean_item(raw):
    """Strip brackets and whitespace from one featured item name."""
    raw = raw.strip()
    if raw.startswith("[") and raw.endswith("]"):
        raw = raw[1:-1]
    return raw.strip()


def _plausible_item(name):
    """Reject captures that are really sentence fragments."""
    if not name or len(name) > 60:
        return False
    lowered = name.lower()
    return not any(
        phrase in lowered
        for phrase in ("be added", "will not", "is boosted", "the chance")
    )


def _section_fields(lines):
    """Pull the period and featured items out of one banner section."""
    fields = {"start_raw": "", "end_raw": "", "kind": "",
              "five_star": "", "four_stars": []}
    for line in lines:
        if line.startswith("Start:"):
            fields["start_raw"] = line[len("Start:"):].strip()
        elif line.startswith("End:"):
            fields["end_raw"] = line[len("End:"):].strip()
        if not fields["five_star"]:
            match = _FIVE_RE.search(line)
            if match and _plausible_item(_clean_item(match.group(2))):
                fields["kind"] = match.group(1).lower()
                fields["five_star"] = _clean_item(match.group(2))
        if not fields["four_stars"]:
            match = _FOUR_RE.search(line)
            if match:
                raw = match.group(1)
                if "[" in raw:
                    names = re.findall(r"\[([^\]]+)\]", raw)
                else:
                    names = re.split(r"\s*,\s*|\s+and\s+", raw)
                fields["four_stars"] = [
                    name.strip() for name in names if name.strip()
                ]
    return fields


def extract_recruitment(blocks):
    """Extract full banner announcements from a post's blocks.

    Each result carries the banner name, the image that directly
    precedes its intro line, the stated period, and the featured
    items. A banner whose featured list or period cannot be read is
    returned with a "problems" list instead of the missing values.
    """
    sections = []
    current = None
    previous_kind = None
    previous_value = None
    for kind, value in blocks:
        if kind == "text":
            match = _INTRO_RE.search(value)
            if match:
                current = {
                    "name": match.group(1).strip(),
                    "image_url": (
                        previous_value if previous_kind == "image" else ""
                    ),
                    "lines": [],
                }
                sections.append(current)
            elif current is not None:
                current["lines"].append(value)
        previous_kind, previous_value = kind, value
    results = []
    for section in sections:
        fields = _section_fields(section["lines"])
        problems = []
        if not fields["kind"] or not fields["five_star"]:
            problems.append("no ★5 item found")
        if not fields["four_stars"]:
            problems.append("no ★4 items found")
        if not fields["start_raw"] or not fields["end_raw"]:
            problems.append("no recruitment period found")
        if not section["image_url"]:
            problems.append("no banner image found")
        results.append(
            {
                "name": section["name"],
                "kind": fields["kind"],
                "image_url": section["image_url"],
                "start_raw": fields["start_raw"],
                "end_raw": fields["end_raw"],
                "featured": (
                    [fields["five_star"], *fields["four_stars"]]
                    if fields["five_star"]
                    else fields["four_stars"]
                ),
                "problems": problems,
            }
        )
    return results


_MENTION_RE = re.compile(
    r"★5\s+(?:[A-Z][a-z]+\s+)?(Trekker|Disc)[:\s]+(.+?)\s+can be recruited "
    r"from the (?:event[-\s]+)?(?:limited|exclusive)(?:\s+limited)?\s*"
    r"(?:recruitment event|event|banner):\s*(.+?)\.(?=\s*(?:\n|$))",
    re.MULTILINE,
)
_PERIOD_RE = re.compile(r"Period:\s*(.+?)\s*[–—]\s*(.+)")


def extract_mentions(text):
    """Extract compact banner mentions from a post's plain text.

    A mention names the ★5 item and the banner, and may be followed
    by a period line and preceded by a rerun marker. Mentions never
    carry the ★4 items, so they corroborate a full announcement
    instead of replacing one.
    """
    mentions = []
    for match in _MENTION_RE.finditer(text):
        window = text[match.end():match.end() + 400]
        period = _PERIOD_RE.search(window)
        mentions.append(
            {
                "name": match.group(3).strip(),
                "kind": match.group(1).lower(),
                "five_star": _clean_item(match.group(2)),
                "start_raw": period.group(1).strip() if period else "",
                "end_raw": period.group(2).strip() if period else "",
                "rerun_hint": "Rerun" in text[max(0, match.start() - 300):
                                              match.start()],
            }
        )
    return mentions


def extract_maintenance_window(text):
    """Return the (start, end) datetimes of a maintenance period."""
    marker = text.find("Maintenance Period")
    if marker < 0:
        return None
    start = end = None
    for line in text[marker:marker + 1200].splitlines():
        if line.strip().startswith("Start:"):
            start, _ = parse_datetime(line)
        elif line.strip().startswith("End:"):
            end, _ = parse_datetime(line)
        if start is not None and end is not None:
            break
    if isinstance(start, datetime.datetime) and isinstance(
        end, datetime.datetime
    ):
        return start, end
    return None
