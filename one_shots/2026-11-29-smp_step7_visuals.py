# SPDX-License-Identifier: CC0-1.0

"""Create visual summaries of Social Media Posts matches.

Outputs (in the `visuals/` directory):
- triples_<Series>[_n].png : per-series contact sheets of the matched
  EN/JP/KR triples (one row per wiki row; video rows use a frame grab;
  unmatched languages show a labelled placeholder).
- exceptions[_n].png        : contact sheets of the image-match
  exceptions (wiki file vs the rejected/ambiguous candidate, or the
  wiki file alone when there was no candidate).
- coverage.png / coverage.csv : per-series rows total / EN matched /
  JP matched / KR matched / exceptions.

Usage: python3 smp_step7_visuals.py
Reads data/smp_match.json, data/smp_rows.json, data/smp_files.json and
the step-2 post pools (for candidate images).
"""

import csv, os, subprocess, sys

from PIL import Image, ImageDraw, ImageFont

from pipelines.posts.smp.post_records import build_pool
from core.media import curl_cached
from core.storage import load_json

OUT = "./visuals"
os.makedirs(OUT, exist_ok=True)
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
FONTB = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
CELL_W, IMG_H, LABEL_H, TITLE_H = 316, 300, 62, 30
SERIES_ORDER = [
    "Trekker Tidbits",
    "Nova Manga",
    "Nova Doodles",
    "Client Observation Report",
    "Misti's Investigation Journal",
]
ROWS_PER_SHEET = 18


def font(sz, bold=False):
    return ImageFont.truetype(FONTB if bold else FONT, sz)


def wrap(draw, text, fnt, width):
    words, lines, cur = text.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if draw.textlength(t, font=fnt) <= width:
            cur = t
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def frame_of(video_url, tag):
    path = curl_cached(video_url, "vid_" + video_url.split("/")[-1].split("?")[0])
    out = f"./cache/visframe_{tag}.png"
    if not os.path.exists(out):
        r = subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-loglevel",
                "error",
                "-ss",
                "1",
                "-i",
                path,
                "-frames:v",
                "1",
                out,
            ],
            capture_output=True,
        )
        if r.returncode != 0 or not os.path.exists(out):
            subprocess.run(
                [
                    "ffmpeg",
                    "-y",
                    "-loglevel",
                    "error",
                    "-i",
                    path,
                    "-frames:v",
                    "1",
                    out,
                ],
                capture_output=True,
            )
    return out


def thumb_for(entry, is_video, tag):
    """Local image path for a match entry's primary media."""
    if entry is None:
        return None
    if is_video:
        url = entry.get("video_url") or (entry.get("videos") or [None])[0]
        return frame_of(url, tag) if url else None
    url = entry.get("image_url") or (entry.get("images") or [None])[0]
    if not url:
        return None
    return curl_cached(url, "img_" + url.split("/")[-1].split("?")[0])


def wiki_thumb(fname, finfo, is_video):
    if not finfo or not finfo.get("url"):
        return None
    local = curl_cached(finfo["url"], "wiki_" + fname.replace(" ", "_"))
    if is_video:
        out = f'./cache/visframe_wiki_{fname.replace(" ", "_")}.png'
        if not os.path.exists(out):
            subprocess.run(
                [
                    "ffmpeg",
                    "-y",
                    "-loglevel",
                    "error",
                    "-ss",
                    "1",
                    "-i",
                    local,
                    "-frames:v",
                    "1",
                    out,
                ],
                capture_output=True,
            )
        return out
    return local


def draw_cell(draw, x, y, img_path, label, placeholder=False):
    draw.rectangle([x, y, x + CELL_W - 8, y + IMG_H + LABEL_H], outline=(120, 120, 120))
    if img_path and os.path.exists(img_path):
        try:
            im = Image.open(img_path).convert("RGB")
            im.thumbnail((CELL_W - 16, IMG_H - 8))
            draw._image.paste(
                im, (x + (CELL_W - 8 - im.width) // 2, y + (IMG_H - im.height) // 2)
            )
        except Exception:
            placeholder = True
    if placeholder or not img_path:
        draw.rectangle(
            [x + 4, y + 4, x + CELL_W - 12, y + IMG_H - 4], fill=(225, 225, 225)
        )
    ly = y + IMG_H + 4
    for ln in wrap(draw, label, font(15), CELL_W - 20)[:3]:
        draw.text((x + 6, ly), ln, fill=(0, 0, 0), font=font(15))
        ly += 19


def sheet(rows_spec, path, header):
    """rows_spec: list of (row_title, [(img_path, label, placeholder)])"""
    n = len(rows_spec)
    W = CELL_W * 3 + 16
    H = 54 + n * (IMG_H + LABEL_H + TITLE_H) + 10
    im = Image.new("RGB", (W, H), "white")
    draw = ImageDraw.Draw(im)
    draw._image = im
    draw.text((8, 10), header, fill=(0, 0, 0), font=font(24, bold=True))
    y = 54
    for title, cells in rows_spec:
        draw.text((8, y + 4), title, fill=(30, 30, 120), font=font(17, bold=True))
        y += TITLE_H
        for ci, (img, label, ph) in enumerate(cells):
            draw_cell(draw, 8 + ci * CELL_W, y, img, label, ph)
        y += IMG_H + LABEL_H
    im.save(path)
    print("wrote", path, im.size, flush=True)


def main():
    match = load_json("smp_match.json")
    files = load_json("smp_files.json")
    mrec = {r["row_id"]: r for r in match["rows"]}
    pool = build_pool()
    pool_by_id = {lang: {p["id"]: p for p in pool[lang]} for lang in pool}

    # ---------------- coverage --------------------------------------
    cov = {}
    for s in SERIES_ORDER:
        cov[s] = {"rows": 0, "en": 0, "jp": 0, "kr": 0, "exceptions": 0}
    exc_by_row = {}
    for e in match["exceptions"]:
        exc_by_row[e["row_id"]] = exc_by_row.get(e["row_id"], 0) + 1
    for r in match["rows"]:
        s = r.get("series")
        if s not in cov:
            continue
        cov[s]["rows"] += 1
        if r.get("en"):
            cov[s]["en"] += 1
        for lang in ("jp", "kr"):
            if (r.get(lang) or {}).get("post_id"):
                cov[s][lang] += 1
        cov[s]["exceptions"] += exc_by_row.get(r["row_id"], 0)
    tot = {
        k: sum(c[k] for c in cov.values())
        for k in ("rows", "en", "jp", "kr", "exceptions")
    }
    with open(os.path.join(OUT, "coverage.csv"), "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(
            ["series", "rows", "en_matched", "jp_matched", "kr_matched", "exceptions"]
        )
        for s in SERIES_ORDER:
            c = cov[s]
            w.writerow([s, c["rows"], c["en"], c["jp"], c["kr"], c["exceptions"]])
        w.writerow(
            ["TOTAL", tot["rows"], tot["en"], tot["jp"], tot["kr"], tot["exceptions"]]
        )
    # coverage PNG table
    cols = [
        ("Series", 430),
        ("Rows", 90),
        ("EN", 90),
        ("JP", 90),
        ("KR", 90),
        ("Exceptions", 130),
    ]
    W = sum(w for _, w in cols) + 16
    H = 50 + 34 * (len(SERIES_ORDER) + 2) + 10
    im = Image.new("RGB", (W, H), "white")
    draw = ImageDraw.Draw(im)
    draw.text(
        (8, 8),
        "Social Media Posts match coverage",
        fill=(0, 0, 0),
        font=font(22, bold=True),
    )
    y = 50
    x = 8
    for name, wdt in cols:
        draw.rectangle(
            [x, y, x + wdt, y + 34], outline=(100, 100, 100), fill=(220, 228, 240)
        )
        draw.text((x + 6, y + 7), name, fill=(0, 0, 0), font=font(17, bold=True))
        x += wdt
    y += 34
    table = [(s, cov[s]) for s in SERIES_ORDER] + [("TOTAL", tot)]
    for name, c in table:
        x = 8
        vals = [
            name,
            str(c["rows"]),
            str(c["en"]),
            str(c["jp"]),
            str(c["kr"]),
            str(c["exceptions"]),
        ]
        bold = name == "TOTAL"
        for (_, wdt), v in zip(cols, vals):
            draw.rectangle([x, y, x + wdt, y + 34], outline=(160, 160, 160))
            draw.text((x + 6, y + 7), v, fill=(0, 0, 0), font=font(17, bold=bold))
            x += wdt
        y += 34
    im.save(os.path.join(OUT, "coverage.png"))
    print("wrote coverage.png + coverage.csv", flush=True)

    # ---------------- triples sheets ---------------------------------
    for s in SERIES_ORDER:
        rows = [r for r in match["rows"] if r.get("series") == s]
        spec = []
        for r in rows:
            is_video = r["is_video"]
            cells = []
            en = r.get("en")
            if en:
                lab = f"EN {en['post_id']}"
                if en.get("distance") is not None:
                    lab += f" (vs wiki dist {en['distance']})"
                cells.append(
                    (thumb_for(en, is_video, "en_" + en["post_id"]), lab, False)
                )
            else:
                cells.append((None, "EN: NOT FOUND", True))
            for lang in ("jp", "kr"):
                e = r.get(lang) or {}
                if e.get("post_id"):
                    lab = (
                        f"{lang.upper()} {e['post_id']} "
                        f"({e.get('confidence')}, {e.get('how')})"
                    )
                    if e.get("distance") is not None:
                        lab += f" dist {e['distance']}"
                    cells.append(
                        (thumb_for(e, is_video, lang + "_" + e["post_id"]), lab, False)
                    )
                else:
                    lab = (
                        f"{lang.upper()}: {e.get('confidence') or 'missing'}"
                        f" — no match"
                    )
                    cells.append((None, lab, True))
            spec.append((f"{r['row_id']} — {r['title']}", cells))
        for i in range(0, len(spec), ROWS_PER_SHEET):
            chunk = spec[i : i + ROWS_PER_SHEET]
            name = f"triples_{s.replace(' ', '_').replace(chr(39), '')}"
            if len(spec) > ROWS_PER_SHEET:
                name += f"_{i // ROWS_PER_SHEET + 1}"
            sheet(
                chunk,
                os.path.join(OUT, name + ".png"),
                f"{s} — matched EN/JP/KR triples "
                f"({i + 1}–{i + len(chunk)} of {len(spec)})",
            )

    # ---------------- exceptions sheets -------------------------------
    spec = []
    for e in match["exceptions"]:
        if e["kind"] not in (
            "jp_match",
            "kr_match",
            "table_link",
            "en_image",
            "en_match",
            "series",
            "wiki_file",
        ):
            continue
        r = mrec[e["row_id"]]
        is_video = r["is_video"]
        wimg = wiki_thumb(r["preview_file"], files.get(r["preview_file"], {}), is_video)
        cells = [(wimg, f"wiki file: {r['preview_file']}", False)]
        cand_img, cand_lab = None, "no candidate"
        lang = None
        if e["kind"].startswith("jp"):
            lang = "JP"
        elif e["kind"].startswith("kr"):
            lang = "KR"
        entry = (r.get(lang.lower()) or {}) if lang else {}
        cands = entry.get("candidates") or []
        if cands:
            cp = pool_by_id[lang].get(cands[0]["post_id"])
            if cp:
                centry = {
                    "post_id": cp["id"],
                    "images": cp["images"],
                    "videos": cp["videos"],
                    "video_url": (cp["videos"] or [None])[0],
                    "image_url": (cp["images"] or [None])[0],
                }
                cand_img = thumb_for(centry, is_video, "cand_" + cp["id"])
                cand_lab = (
                    f"best {lang} candidate {cp['id']} " f"dist {cands[0]['distance']}"
                )
        elif e["kind"] == "table_link":
            m = [w for w in e["detail"].split() if w.isdigit()]
            cand_lab = "table link failed verification: " + e["detail"][:80]
        cells.append((cand_img, cand_lab, cand_img is None))
        cells.append((None, f"{e['kind']}: {e['detail']}", True))
        spec.append((f"{e['row_id']} — {r['title']}", cells))
    for i in range(0, len(spec), ROWS_PER_SHEET):
        chunk = spec[i : i + ROWS_PER_SHEET]
        name = "exceptions" + (
            f"_{i // ROWS_PER_SHEET + 1}" if len(spec) > ROWS_PER_SHEET else ""
        )
        sheet(
            chunk,
            os.path.join(OUT, name + ".png"),
            f"Exceptions / rejected matches ({i + 1}–{i + len(chunk)} "
            f"of {len(spec)})",
        )
    print(f"exception visuals: {len(spec)}", flush=True)


if __name__ == "__main__":
    main()
