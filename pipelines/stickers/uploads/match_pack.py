# SPDX-License-Identifier: CC0-1.0

"""Match local pack files to the wiki's existing files for one language.

Usage: match_pack.py <pack> <ground-truth-lang>
Downloads the ground-truth language's wiki files and pixel-matches the
local EN numbered files and KR files against them (frame-sampled
signatures, min distance over sampled frames). Prints and saves the map.
"""

import sys, glob, os, json
from PIL import Image
from io import BytesIO

from core.wiki import api_get, session
from core.config import load_flags

_FLAGS = load_flags("sources/stickers")
_SIZE = _FLAGS["pack_signature_size"]


def sig(im):
    n = getattr(im, "n_frames", 1)
    return [
        (
            list(im.convert("RGB").resize((_SIZE, _SIZE)).getdata())
            if not im.seek(f)
            else list(im.convert("RGB").resize((_SIZE, _SIZE)).getdata())
        )
        for f in sorted({0, n // 2, n - 1})
    ]


def sig_file(path):
    return sig(Image.open(path))


def dist(a, b):
    return min(
        sum(abs(x[i] - y[i]) for x, y in zip(fa, fb) for i in range(3))
        for fa in a
        for fb in b
    )


def main():
    if not _FLAGS["switches"]["match"]:
        return
    pack, language = sys.argv[1:3]
    response = api_get(
        {
            "action": "query",
            "list": "allimages",
            "aiprefix": f"Sticker {language} Pack {pack}",
            "ailimit": str(_FLAGS["image_limit"]),
        }
    )
    names = [
        image["name"].replace("_", " ") for image in response["query"]["allimages"]
    ]
    response = api_get(
        {
            "action": "query",
            "prop": "imageinfo",
            "iiprop": "url",
            "titles": "|".join("File:" + name for name in names),
        }
    )
    wiki = {
        page["title"][5:]: page["imageinfo"][0]["url"]
        for page in response["query"]["pages"]
    }

    directory = os.getenv("SSAB_STICKER_DIR") or "./unpacked"
    base = os.path.join(directory, f"pack{pack}")
    local = {
        "en": {
            os.path.basename(f): sig_file(f)
            for f in glob.glob(base + "/en/**/*.*", recursive=True)
        },
        "kr": {os.path.basename(f): sig_file(f) for f in glob.glob(base + "/kr/*.*")},
    }
    result = {}
    for name, url in wiki.items():
        wsig = sig(
            Image.open(
                BytesIO(session().get(url, timeout=_FLAGS["timeout_seconds"]).content)
            )
        )
        row = {
            k: min(v.items(), key=lambda kv: dist(wsig, kv[1]))[0]
            for k, v in local.items()
        }
        row = {k: (v, dist(wsig, local[k][v])) for k, v in row.items()}
        result[name] = row
        print(name, "=>", row)
    json.dump(
        {k: {kk: vv[0] for kk, vv in v.items()} for k, v in result.items()},
        open(f"./pack{pack}-match.json", "w"),
        indent=1,
        ensure_ascii=False,
    )


if __name__ == "__main__":
    main()
