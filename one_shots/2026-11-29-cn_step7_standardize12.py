#!/usr/bin/env python3
# SPDX-License-Identifier: CC0-1.0

"""Standardize the 12 pre-existing CN post files.

Target shape per file:
    {{Sticker}}  (or {{Sticker|parent=File:<EN name>}} if extensions differ)

    == Summary ==
    Retrieved from <CN opus link>
    [[Category:...]]  (EN categories mirrored, English images -> Chinese images)

Summary: post_add_template_and_source from edit-summaries.yaml.
One Slip in a Hundred is SKIPPED: its template and source are already in
place; its only gap is a missing category, which does not fit the summary.
"""

import json
import time

import pywikibot

SUMMARY = "Add [[Template:Sticker]], source"  # post_add_template_and_source

# (cn title, template line, opus link, [categories])
JOBS = [
    (
        "Nova Manga The Runaway Wheelchair CN.jpg",
        "{{Sticker}}",
        "https://www.bilibili.com/opus/1215845114122862614",
        ["Official manga"],
    ),
    (
        "Nova Doodles Break Records CN.jpg",
        "{{Sticker}}",
        "https://www.bilibili.com/opus/1222895732421296151",
        ["Official manga", "Chinese images"],
    ),
    (
        "Nova Doodles Special Training Clip CN.jpg",
        "{{Sticker}}",
        "https://www.bilibili.com/opus/1229575265615609876",
        ["Chinese images"],
    ),
    (
        "Nova Manga A Warning From the Beach CN.jpg",
        "{{Sticker}}",
        "https://www.bilibili.com/opus/1231523462724452390",
        ["Chinese images"],
    ),
    (
        "Misti Investigation Journal Chaton CN.jpg",
        "{{Sticker}}",
        "https://www.bilibili.com/opus/1220390907541454850",
        ["Misti's Investigation Journal images"],
    ),
    (
        "Misti Investigation Journal Kasimira CN.jpg",
        "{{Sticker}}",
        "https://www.bilibili.com/opus/1225864776788213767",
        ["Misti's Investigation Journal images", "Chinese images"],
    ),
    (
        "Misti Investigation Journal Suntide Willow CN.png",
        "{{Sticker|parent=File:Misti Investigation Journal Suntide Willow EN.jpg}}",
        "https://www.bilibili.com/opus/1228462010090389505",
        ["Misti's Investigation Journal images", "Chinese images"],
    ),
    (
        "Misti Investigation Journal Karin CN.png",
        "{{Sticker|parent=File:Misti Investigation Journal Karin EN.jpg}}",
        "https://www.bilibili.com/opus/1240058421738209286",
        ["Misti's Investigation Journal images", "Chinese images"],
    ),
    (
        "Misti Investigation Journal Eleanor CN.png",
        "{{Sticker|parent=File:Misti Investigation Journal Eleanor EN.jpg}}",
        "https://www.bilibili.com/opus/1247016268755632133",
        ["Misti's Investigation Journal images", "Chinese images"],
    ),
    (
        "Stella Odyssey Swimming Training CN.png",
        "{{Sticker|parent=File:Stella Odyssey Swimming Training EN.jpg}}",
        "https://www.bilibili.com/opus/1229301223031570438",
        ["Stella Odyssey images", "Chinese images"],
    ),
    (
        "Stella Odyssey Vacation Expense CN.png",
        "{{Sticker|parent=File:Stella Odyssey Vacation Expense EN.jpg}}",
        "https://www.bilibili.com/opus/1231894547917701126",
        ["Stella Odyssey images", "Chinese images"],
    ),
]


def build(template, link, cats):
    lines = [template, "", "== Summary ==", f"Retrieved from {link}"]
    lines += [f"[[Category:{c}]]" for c in cats]
    return "\n".join(lines) + "\n"


def main():
    site = pywikibot.Site()
    results = {}
    for title, template, link, cats in JOBS:
        page = pywikibot.Page(site, f"File:{title}")
        target = build(template, link, cats)
        old = page.text
        if old == target:
            results[title] = "already exact, no edit"
            continue
        page.text = target
        page.save(summary=SUMMARY)
        results[title] = "saved"
        print(f"SAVED {title}", flush=True)
        time.sleep(2)
    json.dump(results, open("/tmp/cn12_results.json", "w"), indent=1)
    print(json.dumps(results, indent=1))


if __name__ == "__main__":
    main()
