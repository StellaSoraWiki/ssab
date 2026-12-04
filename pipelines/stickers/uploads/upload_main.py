"""Upload stickers using a pack manifest.

Usage: python3 upload_main.py 17            # upload pack 17 (EN/JP/KR)
       python3 upload_main.py 17 --dry-run  # print the plan only

Each file is uploaded born compliant: {{Sticker}} plus the Stickers,
language, pack and character categories. The pack category page is
created first if missing. Summaries come only from edit-summaries.yaml.
"""

import glob, importlib, os, sys

os.chdir(".")
from pipelines.stickers.sticker_names import LANG
from shared.wiki import load_summaries
from shared.wiki import login_wiki, wiki_client

from shared.config import load_flags

_FLAGS = load_flags("sources/stickers")
_COMMON = load_flags("core/common")
BASE = os.getenv("SSAB_STICKER_DIR") or "./unpacked"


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


def main():
    if not _FLAGS["switches"]["upload"]:
        return
    pack = sys.argv[1]
    dry = "--dry-run" in sys.argv or not load_flags("sources/posts")["switches"]["wiki_writes"]
    data = importlib.import_module(f"pipelines.stickers.uploads.pack{pack}_data")
    items = build_plan(data)
    for it in items:
        print(
            ("DRY " if dry else "") + it["title"], "<-", os.path.basename(it["source"])
        )
    if dry:
        return
    summaries = load_summaries()
    site = wiki_client().Site()
    login_wiki(site)
    pack_category = _FLAGS["pack_category"].format(pack=pack)
    cat = wiki_client().Page(site, f"Category:{pack_category}")
    if not cat.exists():
        category = _FLAGS["category"]
        cat.text = f"{{{{Catnav|{category}}}}}\n[[Category:{category}]]"
        cat.save(summary=summaries["category_create_pack"])
    for it in items:
        page = wiki_client().FilePage(site, "File:" + it["title"])
        if page.exists():
            print("skip (exists):", it["title"])
            continue
        page.upload(
            it["source"],
            comment=summaries["file_upload"],
            text=it["text"],
            ignore_warnings=True,
        )
        print("uploaded:", it["title"])
    purge_pack(site, pack)


def purge_pack(site, pack):
    """Final step: purge every sticker page in the pack category so the
    wiki serves fresh copies."""
    pack_category = _FLAGS["pack_category"].format(pack=pack)
    cat = wiki_client().Category(site, f"Category:{pack_category}")
    titles = [p.title() for p in cat.members(member_type="file")]
    batch_size = _COMMON["wiki_batch_size"]
    for i in range(0, len(titles), batch_size):
        req = site.simple_request(
            action="purge", titles="|".join(titles[i : i + batch_size])
        )
        req.submit()
    print(f"purged {len(titles)} pages in Category:{pack_category} (batched)")


if __name__ == "__main__":
    main()
