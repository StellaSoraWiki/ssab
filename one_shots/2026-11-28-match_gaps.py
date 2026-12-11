# SPDX-License-Identifier: CC0-1.0

"""Source-hunt the Stella Sora sticker gaps by pixel-matching.

Ground truth: the wiki's EN files for the four gap sets (Pack 0, Beatrixa,
Tyrie, Nazuna) + JP Pack 0 as positive controls (same names as EN Pack 0).
Candidates: every local KR file under KR-packs/ and every file in the
JP fan-kit zips (extracted to /tmp/jp-fankit-extract).

Signature: first/mid/last frames composited on white, 16x16 RGB, L1
distance (min over frame pairs), via numpy. Wiki files are downloaded with
curl into /tmp/gap_wiki/ first, in parallel via xargs.

Usage: python3 match_gaps.py
Writes the gap-match report next to this script's project folder and
prints the best KR and best JP match per EN file with distances.
"""

import glob, json, os, subprocess, sys, zipfile
import numpy as np
from PIL import Image
from io import BytesIO
import urllib.parse

BASE = "."
OUT = os.path.join(BASE, "gap-match-2026-11-28.json")
WIKI_DIR = "/tmp/gap_wiki"
TMPJP = "/tmp/jp-fankit-extract"
UA = os.environ.get("USER_AGENT", "")  # the shared ssab UA, as in core/http.py
API = "https://stellasora.miraheze.org/w/api.php"


def curl_bytes(url):
    r = subprocess.run(["curl", "-s", "-m", "60", "-A", UA, url], capture_output=True)
    if r.returncode != 0:
        raise RuntimeError(f"curl failed {url}: {r.stderr[:200]}")
    return r.stdout


def wiki_files(prefix):
    names, cont = [], {}
    while True:
        p = {
            "action": "query",
            "list": "allimages",
            "aiprefix": prefix,
            "ailimit": "100",
            "format": "json",
            "formatversion": "2",
            **cont,
        }
        d = json.loads(curl_bytes(API + "?" + urllib.parse.urlencode(p)))
        names += [m["name"].replace("_", " ") for m in d["query"]["allimages"]]
        if "continue" not in d:
            break
        cont = d["continue"]
    return names


def wiki_urls(names):
    out = {}
    for i in range(0, len(names), 50):
        chunk = names[i : i + 50]
        q = {
            "action": "query",
            "prop": "imageinfo",
            "iiprop": "url",
            "titles": "|".join("File:" + t for t in chunk),
            "format": "json",
            "formatversion": "2",
        }
        d = json.loads(curl_bytes(API + "?" + urllib.parse.urlencode(q)))
        pages = d["query"]["pages"]
        if isinstance(pages, dict):
            pages = pages.values()
        for pg in pages:
            if "imageinfo" in pg:
                out[pg["title"][5:]] = pg["imageinfo"][0]["url"]
    return out


def sig_bytes(data):
    im = Image.open(BytesIO(data))
    n = getattr(im, "n_frames", 1)
    sigs = []
    for f in sorted({0, n // 2, n - 1}):
        im.seek(f)
        bg = Image.new("RGBA", im.size, (255, 255, 255, 255))
        fr = (
            Image.alpha_composite(bg, im.convert("RGBA"))
            .convert("RGB")
            .resize((16, 16))
        )
        sigs.append(np.asarray(fr, dtype=np.int16).reshape(-1))
    return sigs


def sig_file(path):
    with open(path, "rb") as fh:
        return sig_bytes(fh.read())


def dist(a, b):
    return min(int(np.abs(fa - fb).sum()) for fa in a for fb in b)


def main():
    gap_prefixes = [
        "Sticker EN Pack 0",
        "Sticker EN Pack Beatrixa",
        "Sticker EN Pack Tyrie",
        "Sticker EN Pack Nazuna",
    ]
    en_names = []
    for p in gap_prefixes:
        en_names += wiki_files(p)
    jp0_names = wiki_files("Sticker JP Pack 0")
    print(
        f"EN gap files: {len(en_names)}; JP Pack 0 controls: {len(jp0_names)}",
        flush=True,
    )
    urls = wiki_urls(en_names + jp0_names)
    os.makedirs(WIKI_DIR, exist_ok=True)
    # parallel download via threads (xargs quoting proved fragile)
    from concurrent.futures import ThreadPoolExecutor

    def dl(pair):
        url, dest = pair
        r = subprocess.run(
            ["curl", "-s", "-m", "120", "-A", UA, "-o", dest, url], capture_output=True
        )
        if r.returncode != 0 or not os.path.exists(dest) or os.path.getsize(dest) == 0:
            print("DOWNLOAD FAILED", url, r.returncode, flush=True)
        return dest

    pairs = [
        (url, os.path.join(WIKI_DIR, name.replace("/", "_")))
        for name, url in urls.items()
    ]
    with ThreadPoolExecutor(max_workers=8) as ex:
        list(ex.map(dl, pairs))
    print(
        f"downloaded {len([p for p in pairs if os.path.exists(p[1])])}/{len(pairs)} wiki files",
        flush=True,
    )
    en_sig, jp0_sig = {}, {}
    for name in en_names:
        en_sig[name] = sig_file(os.path.join(WIKI_DIR, name.replace("/", "_")))
    for name in jp0_names:
        jp0_sig[name] = sig_file(os.path.join(WIKI_DIR, name.replace("/", "_")))
    ctrl = []
    for en in en_names:
        if "Pack 0 " not in en:
            continue
        jp = en.replace("Sticker EN ", "Sticker JP ", 1)
        if jp in jp0_sig:
            ctrl.append(dist(en_sig[en], jp0_sig[jp]))
    ctrl.sort()
    print(
        "CONTROL EN Pack0 vs JP Pack0 (n=%d): min=%d median=%d max=%d"
        % (len(ctrl), ctrl[0], ctrl[len(ctrl) // 2], ctrl[-1]),
        flush=True,
    )

    kr_files = [
        f
        for f in glob.glob(BASE + "/KR-packs/**/*.*", recursive=True)
        if f.lower().endswith((".png", ".gif"))
    ]
    print(f"KR candidate files: {len(kr_files)}", flush=True)
    os.makedirs(TMPJP, exist_ok=True)
    for zf in sorted(glob.glob(BASE + "/JP-fankit/*.zip")):
        with zipfile.ZipFile(zf) as z:
            z.extractall(TMPJP)
    jp_files = [
        f
        for f in glob.glob(TMPJP + "/**/*.*", recursive=True)
        if f.lower().endswith((".png", ".gif"))
    ]
    print(f"JP fan-kit candidate files: {len(jp_files)}", flush=True)

    cand = {}
    for f in kr_files + jp_files:
        try:
            cand[f] = sig_file(f)
        except Exception as e:
            print("skip", f, e, flush=True)
    kr_items = {f: cs for f, cs in cand.items() if "/KR-packs/" in f}
    jp_items = {f: cs for f, cs in cand.items() if "/jp-fankit-extract/" in f}

    def best(esig, items):
        return sorted(
            ((dist(esig, cs), f) for f, cs in items.items()), key=lambda x: x[0]
        )[:3]

    report = {"control_en_jp_pack0": ctrl, "results": {}}
    for name in sorted(en_names):
        kb = [(d, os.path.relpath(f, BASE)) for d, f in best(en_sig[name], kr_items)]
        jb = [(d, os.path.relpath(f, TMPJP)) for d, f in best(en_sig[name], jp_items)]
        report["results"][name] = {"kr_best": kb, "jp_best": jb}
        print(
            f"{name}\n  KR: {kb[0][0]} {kb[0][1]} | 2nd {kb[1][0]}\n"
            f"  JP: {jb[0][0]} {jb[0][1]} | 2nd {jb[1][0]}",
            flush=True,
        )
    json.dump(report, open(OUT, "w"), indent=1, ensure_ascii=False)
    print("saved", OUT, flush=True)


if __name__ == "__main__":
    main()
