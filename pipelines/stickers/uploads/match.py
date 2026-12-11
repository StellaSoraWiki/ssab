# SPDX-License-Identifier: CC0-1.0

"""Match the same sticker across EN/JP/KR by image content (average hash
of the first frame) and build the upload plan for one pack.

Usage: python3 match.py <pack-label> <en-dir> <jp-dir> <kr-dir>
Writes upload-plan-<pack-label>.json next to the unpacked pack and
prints the proposed wiki names plus anything uncertain.
"""

import json, os, re, sys
from PIL import Image
from pipelines.stickers.uploads import names as namemaps
from core.config import load_flags

_FLAGS = load_flags("sources/stickers")
_HASH_SIZE = _FLAGS["hash_size"]


def _frame_hash(im):
    bg = Image.new("RGBA", im.size, (255, 255, 255, 255))
    frame = (
        Image.alpha_composite(bg, im.convert("RGBA"))
        .convert("L")
        .resize((_HASH_SIZE, _HASH_SIZE))
    )
    px = list(frame.getdata())
    avg = sum(px) / len(px)
    return "".join("1" if p > avg else "0" for p in px)


def ahash(path):
    """Hashes of several frames (gifs animate; a still may match any frame)."""
    im = Image.open(path)
    n = getattr(im, "n_frames", 1)
    picks = sorted({0, n // 2, n - 1}) if n > 1 else [0]
    out = []
    for f in picks:
        im.seek(f)
        out.append(_frame_hash(im))
    return out


def dist(a, b):
    return min(sum(1 for x, y in zip(ha, hb) if x != y) for ha in a for hb in b)


def list_files(d):
    out = []
    for root, _, files in os.walk(d):
        for f in sorted(files):
            if f.lower().endswith((".png", ".gif")):
                out.append(os.path.join(root, f))
    return out


def parse_jp(fname):
    base = re.sub(r"\.(png|gif)$", "", fname, flags=re.I)
    m = re.match(r"^(.*?)_(\d+)$", base)
    if m:
        return m.group(1), int(m.group(2))
    return base, 1


def parse_kr(fname):
    base = re.sub(r"\.(png|gif)$", "", fname, flags=re.I).strip()
    m = re.match(r"^(.*?)(\d+)$", base)
    if m:
        return m.group(1).strip(), int(m.group(2))
    return base, 1


def kr_characters(raw):
    parts = [p.strip() for p in raw.split("&")]
    out = []
    for p in parts:
        base, _ = (
            parse_kr(p + "1")
            if not re.search(r"\d$", p)
            else (re.sub(r"\d+$", "", p).strip(), 1)
        )
        out.append(namemaps.KR.get(base))
    return out


def main():
    if not _FLAGS["switches"]["match"]:
        return
    pack, en_dir, jp_dir, kr_dir = sys.argv[1:5]
    en = [(f, ahash(f)) for f in list_files(en_dir)]
    jp = [(f, ahash(f)) for f in list_files(jp_dir)]
    kr = [(f, ahash(f)) for f in list_files(kr_dir)]
    stickers, uncertain = [], []
    used_jp, used_kr = set(), set()
    for ef, eh in en:
        jbest = min(jp, key=lambda x: dist(eh, x[1]))
        kbest = min(kr, key=lambda x: dist(eh, x[1]))
        jname, jid = (
            parse_jp(os.path.basename(jbest[0]))
            if dist(eh, jbest[1]) <= _FLAGS["hash_max_distance"]
            else (None, None)
        )
        char = namemaps.JP.get(jname) if jname else None
        entry = {
            "en_file": ef,
            "en_num": int(re.search(r"(\d+)\.png$", ef).group(1)),
            "jp_file": jbest[0] if jname else None,
            "kr_file": None,
            "character": char,
            "id": jid,
            "match_dist_jp": dist(eh, jbest[1]),
        }
        if jname:
            used_jp.add(jbest[0])
        if dist(eh, kbest[1]) <= _FLAGS["hash_max_distance"]:
            entry["kr_file"] = kbest[0]
            entry["match_dist_kr"] = dist(eh, kbest[1])
            used_kr.add(kbest[0])
        if not char:
            uncertain.append(
                {"en_file": ef, "why": "no confident JP match, character unknown"}
            )
        stickers.append(entry)
    leftover_jp = [f for f, _ in jp if f not in used_jp]
    leftover_kr = [f for f, _ in kr if f not in used_kr]
    plan = {
        "pack": pack,
        "stickers": stickers,
        "leftover_jp": leftover_jp,
        "leftover_kr": leftover_kr,
        "uncertain": uncertain,
    }
    out = f"./upload-plan-pack{pack}.json"
    json.dump(plan, open(out, "w"), indent=1, ensure_ascii=False)
    for s in stickers:
        print(
            f"EN {s['en_num']:02d} -> {s['character']} {s['id']}  (jp dist {s['match_dist_jp']}, kr {'yes' if s['kr_file'] else 'NO'})"
        )
    print("leftover JP:", [os.path.basename(f) for f in leftover_jp])
    print("leftover KR:", [os.path.basename(f) for f in leftover_kr])
    print("uncertain:", len(uncertain))


if __name__ == "__main__":
    main()
