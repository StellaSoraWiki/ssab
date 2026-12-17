# SPDX-License-Identifier: CC0-1.0

"""Upload stickers using a pack manifest.

Usage: python3 upload_main.py 17          # print the pack 17 plan
       python3 upload_main.py 17 --apply  # upload pack 17 (EN/JP/KR)

Each file is uploaded born compliant: {{Sticker}} plus the Stickers,
language, pack and character categories. The pack category page is
created first if missing. Summaries come only from edit-summaries.yaml.
All wiki writes go through the core publisher; this module classifies
each file against the live wiki and hands the writes over as plan
items. Source files upload in their native format, never converted.
"""

import glob, importlib, os, sys

os.chdir(".")
from core.cli import apply_parser, writes_enabled
from pipelines.stickers.sticker_names import LANG
from core.contracts import FileUploadItem, PageCreateItem
from core.publisher import Publisher
from core.wiki import api_get, live_text, load_summaries

from core.config import load_flags

_FLAGS = load_flags("sources/stickers")
BASE = os.getenv(_FLAGS["legacy_unpacked_env"]) or _FLAGS[
    "legacy_unpacked_dir"
]
REQUIRED_KEYS = tuple(
    _FLAGS["legacy_upload_required_summary_keys"]
)


def file_exists(name):
    """True if the file itself is on the wiki (imageinfo present),
    regardless of whether its description page has any revision."""
    r = api_get(
        {
            "action": "query",
            "titles": "File:" + name,
            "prop": "imageinfo",
            "iiprop": "size",
        }
    )
    page = r["query"]["pages"][0]
    return "imageinfo" in page


def page_exists(title):
    """True if a page record exists for the title, even one with no
    revision yet; this is the test Pywikibot's Page.exists() applies,
    which the upload classification was built on."""
    r = api_get({"action": "query", "titles": title})
    return "missing" not in r["query"]["pages"][0]


def build_plan(data):
    pack = data.PACK
    pack_category = _FLAGS["pack_category"].format(pack=pack)
    items = []
    for row in data.ROWS:
        if len(row) == 5:
            char, cid, en_num, jp_num, kr_name = row
            cat_chars = [char]
        else:
            char, cat_chars, cid, en_num, jp_num, kr_name = row
        en_src = (
            glob.glob(f"{BASE}/pack{pack}/en/**/{en_num:02d}.png", recursive=True)
            or glob.glob(f"{BASE}/pack{pack}/en/**/{en_num:02d}.gif", recursive=True)
        )[0]
        if jp_num is None:
            sources = [("EN", en_src)]
            if kr_name is not None:
                sources.append(("KR", f"{BASE}/pack{pack}/kr/{kr_name}"))
            for region, src in sources:
                ext = src.rsplit(".", 1)[1].lower()
                title = f"Sticker {region} Pack {pack} {char} {cid}.{ext}"
                cats = "".join(f"\n[[Category:{c} images]]" for c in cat_chars)
                text = (
                    "{{Sticker}}\n[[Category:Stickers]]\n"
                    f"[[Category:{LANG[region]}]]\n"
                    f"[[Category:Pack {pack} stickers]]" + cats
                )
                items.append({"title": title, "source": src, "text": text})
            continue
        jp_src = (
            glob.glob(f"{BASE}/pack{pack}/jp/**/{jp_num:03d}.png", recursive=True)
            or glob.glob(f"{BASE}/pack{pack}/jp/**/{jp_num}.png", recursive=True)
            or glob.glob(f"{BASE}/pack{pack}/jp/**/{jp_num:02d} *.gif", recursive=True)
            or glob.glob(f"{BASE}/pack{pack}/jp/**/{jp_num:02d} *.png", recursive=True)
        )[0]
        kr_src = f"{BASE}/pack{pack}/kr/{kr_name}"
        for region, src in (("EN", en_src), ("JP", jp_src), ("KR", kr_src)):
            ext = src.rsplit(".", 1)[1].lower()
            title = f"Sticker {region} Pack {pack} {char} {cid}.{ext}"
            cats = "".join(f"\n[[Category:{c} images]]" for c in cat_chars)
            text = (
                "{{Sticker}}\n"
                f'[[Category:{_FLAGS["category"]}]]\n'
                f"[[Category:{LANG[region]}]]\n"
                f"[[Category:{pack_category}]]" + cats
            )
            items.append({"title": title, "source": src, "text": text})
    return items


def main(argv=None):
    if not _FLAGS["switches"]["upload"]:
        return
    parser = apply_parser("Upload a sticker pack")
    parser.add_argument("pack", help="pack number, for example 17")
    args = parser.parse_args(argv)
    pack = args.pack
    dry = not writes_enabled(
        args, load_flags("sources/posts")["switches"]["wiki_writes"]
    )
    data = importlib.import_module(f"pipelines.stickers.uploads.pack{pack}_data")
    items = build_plan(data)
    for it in items:
        print(
            ("DRY " if dry else "") + it["title"], "<-", os.path.basename(it["source"])
        )
    if dry:
        return
    summaries = load_summaries()
    publisher = Publisher(
        summaries,
        REQUIRED_KEYS,
        file_exists=file_exists,
        apply_link_edit=lambda *args: None,
        page_text=live_text,
        download=lambda url, name: url,
        on_exception=lambda kind, detail: None,
        log=lambda message: None,
    )
    pack_category = _FLAGS["pack_category"].format(pack=pack)
    cat_title = f"Category:{pack_category}"
    if not page_exists(cat_title):
        category = _FLAGS["category"]
        item = PageCreateItem(
            title=cat_title,
            text=f"{{{{Catnav|{category}}}}}\n[[Category:{category}]]",
            summary_key=_FLAGS["category_create_summary_key"],
            tag="create " + cat_title,
        )
        publisher.apply_page_creates([item])
    for it in items:
        if page_exists("File:" + it["title"]):
            print("skip (exists):", it["title"])
            continue
        item = FileUploadItem(
            file=it["title"],
            source_url=it["source"],
            text=it["text"],
            summary_key=_FLAGS["upload_summary_key"],
            exists_summary_key=_FLAGS["upload_summary_key"],
        )
        status = publisher.apply_file_uploads([item])[it["title"]]
        if status == "uploaded":
            print("uploaded:", it["title"])
        elif status == "already":
            print("skip (exists):", it["title"])
        elif status == "standardized":
            print("uploaded:", it["title"])
        # A "problem" status was already reported by the publisher
    purge_pack(publisher, pack)


def purge_pack(publisher, pack):
    """Final step: purge every sticker page in the pack category so the
    wiki serves fresh copies."""
    pack_category = _FLAGS["pack_category"].format(pack=pack)
    titles = []
    cont = {}
    while True:
        r = api_get(
            {
                "action": "query",
                "list": "categorymembers",
                "cmtitle": f"Category:{pack_category}",
                "cmtype": "file",
                "cmlimit": "500",
                **cont,
            }
        )
        titles += [m["title"] for m in r["query"]["categorymembers"]]
        if "continue" not in r:
            break
        cont = r["continue"]
    publisher.purge_titles(titles)
    print(f"purged {len(titles)} pages in Category:{pack_category} (batched)")


if __name__ == "__main__":
    main()
