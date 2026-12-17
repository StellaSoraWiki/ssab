# SPDX-License-Identifier: CC0-1.0

"""CN (Bilibili) match PREP for the Stella Sora post pipeline.

READ-ONLY: no wiki writes of any kind. Matches every Social Media Posts
row (data/smp_rows.json + data/smp_match.json) and Stella Odyssey row
(data/odyssey_rows.json + data/odyssey_match.json) to its CN post in
data/cn_posts_bilibili.json, using the pipeline's own acceptance rules
(smp_step3_match / tracker_main.match_counterpart):

  window +/-72 h; best <= 20 with margin >= 3 -> high; <= 30 -> medium
  (margin < 3 and best > 20 -> ambiguous); best > 30 falls to the
  simultaneity rescue (<= 3 h, best <= 45, margin >= 8, shifted-gray
  <= 38) -> high; else rejected / missing.
  Rows still unmatched after the window pass get a fallback scan over
  all CN posts whose own header series is compatible (any timestamp),
  because the table-anchored calibration set shows genuine CN bundle /
  catch-up posts at deltas up to +35 days (and one anchor at -19 days).
  Fallback acceptance is stricter on margin (>= 8).

Series is taken from the CN post's own header line (the ✧...丨 line):
  旅人涂鸦 = Trekker Tidbits; 诺瓦涂鸦 = Nova Doodles AND Nova Manga
  (the CN account does not split them); 雾语的调查日记 = Misti's
  Investigation Journal; 星塔巡游 = Stella Odyssey;
  客户观察报告 = Client Observation Report.

Rows whose table already carries a CN (bilibili) link are anchored:
the linked post is image-verified and any disagreement is flagged,
never silently overridden.

Writes data/cn_match.json, checkpointed after every row.
"""

import re
from collections import Counter, defaultdict

from core.media import CACHE, curl_cached
from core.storage import load_json, save_json
from core.config import load_flags
from core.matching import RESCUE_SECONDS, distance, shifted_gray_distance
from core.media import frame_signature, image_sig

_FLAGS = load_flags("sources/posts")
_BILIBILI = load_flags("connectors/bilibili")
_MATCH = _FLAGS["match"]

WINDOW_MS = _MATCH["window_hours"] * 3600 * 1000
OUT = _FLAGS["cn_match_record"]

CN_HEADER_SERIES = _BILIBILI["cn_header_series"]
HEADER_RE = re.compile(_FLAGS["cn_header_pattern"])


def cn_header(text):
    """(header_name, mapped_series) from the post's own first lines."""
    for ln in (text or "").split("\n")[: _BILIBILI["cn_header_lines"]]:
        m = HEADER_RE.search(ln)
        if m:
            name = m.group(1).strip()
            return name, CN_HEADER_SERIES.get(name, "OTHER:" + name)
    return None, None


def header_compatible(cn_series, row_series):
    if cn_series is None:
        return None  # unknown: no header found
    if cn_series == "NOVA":
        return row_series in ("Nova Doodles", "Nova Manga")
    return cn_series == row_series


_sig_memo = {}


def sig_of(url):
    if url not in _sig_memo:
        _sig_memo[url] = image_sig(url)
    return _sig_memo[url]


def img_path(url):
    name = "img_" + url.split("/")[-1].split("?")[0]
    return curl_cached(url, name)


class Ref:
    """Reference signature (+ local path) for a row's EN side."""

    def __init__(self, en, is_video):
        self.sig = None
        self.path = None
        self.frame_sig = None
        if is_video:
            vurl = en["videos"][0]
            vp = curl_cached(vurl, "vid_" + vurl.split("/")[-1].split("?")[0])
            self.frame_sig = frame_signature(vp, "cnref_" + en["post_id"])
            self.path = CACHE / f"frame_cnref_{en['post_id']}.png"
        else:
            url = en.get("image_url") or en["images"][en.get("image_index", 0)]
            self.sig = sig_of(url)
            self.path = img_path(url)

    def dist_to(self, cn_post):
        """(best_distance, image_index) of a CN post vs this reference."""
        ref = self.frame_sig if self.frame_sig is not None else self.sig
        dists = [distance(ref, sig_of(u)) for u in cn_post["images"]]
        bi = min(range(len(dists)), key=lambda i: dists[i])
        return dists[bi], bi

    def shifted_to(self, cn_post):
        return min(
            shifted_gray_distance(self.path, img_path(u)) for u in cn_post["images"]
        )


def apply_rules(ref, en_ts, cand, allow_rescue=True):
    """cand: list of dicts {post, distance, image_index, delta_s} sorted
    by distance. Returns (status, chosen_or_None, detail, shifted)."""
    if not cand:
        return "missing", None, "no candidates", None
    best = cand[0]
    second = cand[1]["distance"] if len(cand) > 1 else None
    margin = (second - best["distance"]) if second is not None else None
    if best["distance"] > _MATCH["medium_distance"]:
        if (
            allow_rescue
            and abs(best["delta_s"]) <= RESCUE_SECONDS
            and best["distance"] <= _MATCH["rescue_distance"]
            and (second is None or second >= best["distance"] + _MATCH["rescue_margin"])
        ):
            sd = ref.shifted_to(best["post"])
            if sd <= _MATCH["shifted_distance"]:
                return "matched", best, "simultaneity rescue", sd
        return (
            "rejected",
            None,
            (
                f"best candidate {best['post']['id']} "
                f"distance {best['distance']} (> {_MATCH['medium_distance']})"
            ),
            None,
        )
    if (
        margin is not None
        and margin < _MATCH["margin"]
        and best["distance"] > _MATCH["high_distance"]
    ):
        return (
            "ambiguous",
            None,
            (
                f"best {best['post']['id']} distance "
                f"{best['distance']}, margin {margin}"
            ),
            None,
        )
    if best["distance"] <= _MATCH["high_distance"] and (
        margin is None or margin >= _MATCH["margin"]
    ):
        return "matched", best, "pool match (high)", None
    return "matched", best, "pool match (medium)", None


def main():
    cn_pool = load_json("cn_posts_bilibili.json")["CN"]
    cn_by_id = {p["id"]: p for p in cn_pool}
    for p in cn_pool:
        p["_header"], p["_series"] = cn_header(p["text"])

    smp_rows = load_json("smp_rows.json")
    smp_match = {r["row_id"]: r for r in load_json("smp_match.json")["rows"]}
    ody_rows = load_json("odyssey_rows.json")
    ody_match = load_json("odyssey_match.json")["rows"]

    work = []  # (row_key, page, section, series, title, is_video, en, table_cn)
    for r in smp_rows:
        m = smp_match[r["row_id"]]
        work.append(
            {
                "row_id": r["row_id"],
                "page": "Social Media Posts",
                "section": r["section"],
                "series": m["series"],
                "title": r["title"],
                "preview_file": r["preview_file"],
                "is_video": bool(m.get("is_video")),
                "en": m["en"],
                "table_cn": r.get("links", {}).get("CN"),
            }
        )
    for i, r in enumerate(ody_rows):
        m = ody_match[i]
        work.append(
            {
                "row_id": f"Stella Odyssey#{r['episode']}",
                "page": "Stella Odyssey",
                "section": "Stella Odyssey",
                "series": "Stella Odyssey",
                "title": r["title"],
                "preview_file": r["preview_file"],
                "is_video": False,
                "en": m["en"],
                "table_cn": r.get("links", {}).get("CN"),
            }
        )

    done = {}
    try:
        prev = load_json(OUT)
    except FileNotFoundError:
        pass
    else:
        done = {
            r["row_id"]: r
            for r in prev.get("rows", [])
            if r.get("status") not in (None, "error")
        }
    rows_out = []
    exceptions = []

    for w in work:
        if w["row_id"] in done:
            rows_out.append(done[w["row_id"]])
            continue
        en = w["en"]
        en_ts = en["timestamp_ms"]
        rec = {
            "row_id": w["row_id"],
            "page": w["page"],
            "section": w["section"],
            "series": w["series"],
            "title": w["title"],
            "preview_file": w["preview_file"],
            "is_video": w["is_video"],
            "en": {
                "post_id": en["post_id"],
                "date_utc": en["date_utc"],
                "timestamp_ms": en_ts,
                "image_index": en.get("image_index"),
            },
            "table_cn_link": w["table_cn"],
            "cn": None,
            "notes": [],
        }
        try:
            ref = Ref(en, w["is_video"])
        except Exception as e:  # reference media unfetchable
            rec["status"] = "error"
            rec["notes"].append(f"reference fetch failed: {e!r}")
            rows_out.append(rec)
            save_json(OUT, {"rows": rows_out, "exceptions": exceptions})
            continue

        def cand_list(posts):
            out = []
            for p in posts:
                d, bi = ref.dist_to(p)
                out.append(
                    {
                        "post": p,
                        "distance": d,
                        "image_index": bi,
                        "delta_s": round((p["timestamp_ms"] - en_ts) / 1000),
                    }
                )
            out.sort(key=lambda c: c["distance"])
            return out

        def cand_recs(cands, n=_MATCH["reported_candidates"]):
            return [
                {
                    "post_id": c["post"]["id"],
                    "distance": c["distance"],
                    "delta_seconds": c["delta_s"],
                    "image_index": c["image_index"],
                    "header_series": c["post"]["_series"],
                }
                for c in cands[:n]
            ]

        def fill_cn(chosen, confidence, how, shifted=None):
            p = chosen["post"]
            rec["cn"] = {
                "post_id": p["id"],
                "url": p["url"],
                "date_utc": p["date_utc"],
                "timestamp_ms": p["timestamp_ms"],
                "delta_seconds": chosen["delta_s"],
                "confidence": confidence,
                "how": how,
                "distance": chosen["distance"],
                "image_index": chosen["image_index"],
                "image_url": p["images"][chosen["image_index"]],
                "images": p["images"],
                "text": p["text"],
                "header": p["_header"],
                "header_series": p["_series"],
            }
            if shifted is not None:
                rec["cn"]["shifted_distance"] = shifted
            rec["status"] = "matched"

        anchor_id = None
        if w["table_cn"]:
            mm = re.search(r"opus/(\d+)", w["table_cn"])
            anchor_id = mm.group(1) if mm else None

        if anchor_id and anchor_id in cn_by_id:
            ap = cn_by_id[anchor_id]
            d, bi = ref.dist_to(ap)
            entry = {
                "post": ap,
                "distance": d,
                "image_index": bi,
                "delta_s": round((ap["timestamp_ms"] - en_ts) / 1000),
            }
            shifted = None
            verified = d <= _MATCH["medium_distance"]
            if not verified and d <= _MATCH["rescue_distance"]:
                shifted = ref.shifted_to(ap)
                verified = shifted <= _MATCH["shifted_distance"]
            if verified:
                conf = "high" if d <= _MATCH["high_distance"] else "medium"
                fill_cn(entry, conf, "table link, image-verified", shifted)
                rec["candidates"] = cand_recs([entry])
            else:
                rec["status"] = "anchor_unverified"
                rec["candidates"] = cand_recs([entry])
                rec["notes"].append(
                    f"table CN link {anchor_id} failed image verification "
                    f"(distance {d}, shifted {shifted}); link NOT trusted"
                )
                exceptions.append(
                    {
                        "row_id": w["row_id"],
                        "kind": "table_link_mismatch",
                        "detail": rec["notes"][-1],
                    }
                )
                # record (not apply) any strong alternative in the window
                window = [
                    p
                    for p in cn_pool
                    if abs(p["timestamp_ms"] - en_ts) <= WINDOW_MS
                    and p["id"] != anchor_id
                ]
                alt = cand_list(window)
                rec["fallback_candidates"] = cand_recs(alt)
                if alt and alt[0]["distance"] <= _MATCH["high_distance"]:
                    rec["notes"].append(
                        f"strong alternative in window: "
                        f"{alt[0]['post']['id']} distance "
                        f"{alt[0]['distance']} (image index "
                        f"{alt[0]['image_index']})"
                    )
        elif anchor_id:
            rec["status"] = "anchor_unverified"
            rec["notes"].append(f"table CN link {anchor_id} not in pool")
            exceptions.append(
                {
                    "row_id": w["row_id"],
                    "kind": "table_link_not_in_pool",
                    "detail": rec["notes"][-1],
                }
            )

        if rec.get("status") not in ("matched", "anchor_unverified"):
            window = [p for p in cn_pool if abs(p["timestamp_ms"] - en_ts) <= WINDOW_MS]
            compat = [
                p
                for p in window
                if header_compatible(p["_series"], w["series"]) is not False
            ]
            cands = cand_list(compat)
            rec["candidates"] = cand_recs(cands)
            # a much better header-INCOMPATIBLE candidate blocks auto-accept
            incompat_best = None
            incompat = [
                p
                for p in window
                if header_compatible(p["_series"], w["series"]) is False
            ]
            if incompat:
                ic = cand_list(incompat)
                if ic:
                    incompat_best = ic[0]
            status, chosen, how, shifted = apply_rules(ref, en_ts, cands)
            if (
                status == "matched"
                and incompat_best is not None
                and incompat_best["distance"] <= _MATCH["high_distance"]
                and incompat_best["distance"] <= chosen["distance"]
            ):
                rec["status"] = "ambiguous"
                rec["notes"].append(
                    f"header-incompatible candidate "
                    f"{incompat_best['post']['id']} "
                    f"({incompat_best['post']['_series']}) distance "
                    f"{incompat_best['distance']} rivals the series match"
                )
                exceptions.append(
                    {
                        "row_id": w["row_id"],
                        "kind": "header_conflict",
                        "detail": rec["notes"][-1],
                    }
                )
            elif status == "matched":
                conf = (
                    "high"
                    if how.endswith("(high)") or how == "simultaneity rescue"
                    else "medium"
                )
                fill_cn(chosen, conf, how, shifted)
                if (
                    incompat_best is not None
                    and incompat_best["distance"] <= _MATCH["medium_distance"]
                ):
                    rec["notes"].append(
                        f"note: header-incompatible candidate "
                        f"{incompat_best['post']['id']} "
                        f"({incompat_best['post']['_series']}) at distance "
                        f"{incompat_best['distance']} was passed over"
                    )
            else:
                # fallback: whole pool, header-compatible, any timestamp
                pool_compat = [
                    p
                    for p in cn_pool
                    if header_compatible(p["_series"], w["series"]) is not False
                ]
                fc = cand_list(pool_compat)
                rec["fallback_candidates"] = cand_recs(fc)
                fb_status = None
                if fc:
                    b = fc[0]
                    second = fc[1]["distance"] if len(fc) > 1 else None
                    margin = (second - b["distance"]) if second is not None else None
                    clear_margin = margin is None or margin >= _MATCH["rescue_margin"]
                    if b["distance"] <= _MATCH["high_distance"] and clear_margin:
                        fill_cn(
                            b,
                            "high",
                            "extended window (image-verified, " "series header agrees)",
                        )
                        fb_status = "matched"
                    elif b["distance"] <= _MATCH["rescue_distance"] and clear_margin:
                        sd = ref.shifted_to(b["post"])
                        if sd <= _MATCH["shifted_distance"]:
                            fill_cn(
                                b,
                                "high",
                                "extended window + shifted-grayscale "
                                "rescue (no time constraint)",
                                sd,
                            )
                            fb_status = "matched"
                    if (
                        fb_status != "matched"
                        and b["distance"] <= _MATCH["medium_distance"]
                        and (margin is None or margin < _MATCH["rescue_margin"])
                    ):
                        rec["status"] = "ambiguous"
                        rec["notes"].append(
                            f"fallback best {b['post']['id']} distance "
                            f"{b['distance']}, margin {margin}"
                        )
                        exceptions.append(
                            {
                                "row_id": w["row_id"],
                                "kind": "ambiguous_fallback",
                                "detail": rec["notes"][-1],
                            }
                        )
                if rec["status"] != "matched" and rec.get("status") != "ambiguous":
                    rec["status"] = status  # missing / rejected from window pass
                    rec["notes"].append(f"window pass: {how}")
                    exceptions.append(
                        {"row_id": w["row_id"], "kind": status, "detail": how}
                    )
        rows_out.append(rec)
        save_json(OUT, {"rows": rows_out, "exceptions": exceptions})
        print(
            f"{w['row_id']}: {rec['status']}"
            + (
                f" -> {rec['cn']['post_id']} d={rec['cn']['distance']} "
                f"Δt={rec['cn']['delta_seconds']}s"
                if rec.get("cn")
                else ""
            ),
            flush=True,
        )

    # claims consistency: same CN image claimed by 2+ rows
    claims = defaultdict(list)
    for r in rows_out:
        if r.get("cn"):
            claims[(r["cn"]["post_id"], r["cn"]["image_index"])].append(r["row_id"])
    for (pid, idx), rs in claims.items():
        if len(rs) > 1:
            exceptions.append(
                {
                    "row_id": rs,
                    "kind": "shared_image_claim",
                    "detail": f"CN post {pid} image {idx} claimed " f"by rows {rs}",
                }
            )
    save_json(OUT, {"rows": rows_out, "exceptions": exceptions})
    print(Counter(r["status"] for r in rows_out))
    print("exceptions:", len(exceptions))


if __name__ == "__main__":
    main()
