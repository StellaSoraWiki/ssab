# SPDX-License-Identifier: CC0-1.0

"""Poll configured post sources and update tracker state and wiki pages.

The runtime polls the registry sources in sources/posts.yaml
through their connectors into the tracker pools. The tracker
classifies and matches eligible posts, plans file uploads and
page row edits as plan items, and applies them through the
publisher. Exceptions are recorded for review, and checkpoints
make completed work safe to resume.

Usage: python -m pipelines.posts.tracker.tracker_main [--apply]

Without --apply the run plans only and writes nothing to the wiki.
"""

import os
import calendar
import re
import sys
import time
from collections import Counter
from pathlib import Path

import yaml

from pipelines.posts.odyssey.step3_match import post_body as odyssey_body
from pipelines.posts.smp.post_records import post_body as smp_body
from connectors import bilibili as bili
from connectors import pacchi as pacchi_connector
from core import registry, wikitext
from core.cli import apply_parser, writes_enabled
from core.config import ROOT, load_flags
from core.contracts import FileUploadItem, PageEditItem, Plan
from core.media import curl_cached, frame_path
from connectors.pacchi import (
    ACCOUNTS,
    fetch_post_direct,
    post_url,
)
from core.publisher import Publisher
from core.runtime import Runtime
from core.sigmatch import SigmatchError, score_candidates
from core.storage import (
    load_json,
    load_records,
    load_tracker_state,
    save_json,
    save_records,
    save_tracker_checkpoint,
)
from core.wiki import api_get, live_text, load_summaries
from core.wiki import live_text as live_wikitext
from pipelines.videos.main import run_pass as run_video_pass

_COMMON = load_flags("core/common")
_FLAGS = load_flags("sources/posts")
_MATCH = _FLAGS["match"]
_SWITCHES = _FLAGS["switches"]
_BILIBILI = load_flags("connectors/bilibili")
_PACCHI_FLAGS = load_flags("connectors/pacchi")
_WHASH = load_flags("core/sigmatch")
_SIGMATCH_BINARY = os.getenv(_WHASH["binary_env"]) or (
    ROOT / _WHASH["binary_path"]
)

# Plan by default; main() clears this only for --apply with the
# wiki_writes kill switch on
DRY = True
WORK = "."
LOG_PATH = os.path.join(WORK, _FLAGS["tracker_log_path"])
WINDOW_MS = _MATCH["window_hours"] * 3600 * 1000
LANGS = tuple(_FLAGS["languages"])
COUNTERPART_LANGS = tuple(
    lang for lang in _FLAGS["counterpart_languages"] if lang in LANGS
)
# CN posts live in the Bilibili pool, not an account timeline, so CN
# is a counterpart language only while the Bilibili poll is enabled
CN_COUNTERPART = (
    "CN" in _FLAGS["counterpart_languages"] and _BILIBILI["poll_enabled"]
)
MATCH_LANGS = COUNTERPART_LANGS + (("CN",) if CN_COUNTERPART else ())
POOL_LANGS = LANGS + (("CN",) if CN_COUNTERPART else ())
LANG_CAT = _FLAGS["language_categories"]
SERIES_PAGE = _FLAGS["series_pages"]
SMP_SECTION = _FLAGS["smp_sections"]
PREFIX = _FLAGS["filename_prefixes"]
ODYSSEY_CATS = _FLAGS["odyssey_categories"]

_ADAPTERS = {
    "pacchi_search": pacchi_connector,
    "pacchi_timeline": pacchi_connector,
    "bilibili_feed": bili,
}

REPORT = {
    "fetched": {},
    "processed": [],
    "exceptions": [],
    "oddballs": [],
    "sticker_heads_up": [],
    "late_counterparts": [],
    "stale_unprocessed": [],
    "verification": [],
}


def log(msg):
    line = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()) + " " + msg
    print(line, flush=True)
    with open(LOG_PATH, "a", encoding="utf-8") as stream:
        stream.write(line + "\n")


def exception(kind, detail, **kw):
    e = {"kind": kind, "detail": detail}
    e.update(kw)
    REPORT["exceptions"].append(e)
    log(f"EXCEPTION {kind}: {detail}")


# ------------------------------------------------------------------ pools
def load_pool_files():
    """Return (search_store, odyssey_store, timelines) raw stores."""
    try:
        search_store = load_json("smp_posts_search.json")
    except FileNotFoundError:
        search_store = {"searches": {}, "query_report": {}}
    try:
        odyssey_store = load_json("odyssey_posts.json")
    except FileNotFoundError:
        odyssey_store = {lang: [] for lang in LANGS}
    timelines = {}
    for lang in LANGS:
        try:
            timelines[lang] = load_json(f"smp_posts_timeline_{lang}.json")
        except FileNotFoundError:
            timelines[lang] = []
    return search_store, odyssey_store, timelines


def load_cn_pool():
    """The Bilibili pool as an ID-keyed dict, in pool record form."""
    pool, _ = bili.load_existing(
        "cn_posts_bilibili.json", bili.meta_name_for("cn_posts_bilibili.json")
    )
    return pool


def build_pool(search_store, odyssey_store, timelines):
    """Union pool per language from configured sources
    matcher plus the Odyssey pool and this run's timeline merges."""
    pool = {lang: {} for lang in LANGS}
    for label, per_lang in (search_store.get("searches") or {}).items():
        for lang, posts in per_lang.items():
            if lang not in pool:
                continue
            for p in posts:
                pool[lang][p["id"]] = p
    for lang in LANGS:
        extra = [timelines[lang]]
        for name in (f"smp_posts_windows_{lang}.json", f"smp_posts_extra_{lang}.json"):
            try:
                d = load_json(name)
                extra.append(d["posts"] if isinstance(d, dict) else d)
            except FileNotFoundError:
                pass
        for posts in extra:
            for p in posts:
                pool[lang][p["id"]] = p
        for p in odyssey_store.get(lang, []):
            pool[lang][p["id"]] = p
    out = {
        lang: sorted(d.values(), key=lambda p: p["timestamp_ms"])
        for lang, d in pool.items()
    }
    if CN_COUNTERPART:
        out["CN"] = sorted(
            load_cn_pool().values(), key=lambda p: p["timestamp_ms"]
        )
    return out


def merge_posts(existing, fetched):
    """Union by post ID (fetched record wins); returns (merged, new_ids)."""
    by_id = {p["id"]: p for p in existing}
    new_ids = []
    for p in fetched:
        if p["id"] not in by_id:
            new_ids.append(p["id"])
        by_id[p["id"]] = p
    return sorted(by_id.values(), key=lambda p: p["timestamp_ms"]), new_ids


# ------------------------------------------------------------------ fetch
class TrackerSink:
    """Runtime sink that merges polled posts into the tracker pools.

    The pools keep their established stores: the search store, the
    Odyssey store, the per-language timelines, and the CN pool. The
    sink routes each record by its source's registry definition,
    tracks which post IDs are new to each store, and collects the
    polls' query counts and error reports for the run report.
    """

    def __init__(self, search_store, odyssey_store, timelines):
        self._search_store = search_store
        self._odyssey_store = odyssey_store
        self._timelines = timelines
        self._definitions = registry.load_sources("posts")
        self.new_ids = set()
        self.cn_new_ids = set()
        self.errors = []
        self._cn_pool = None
        self._cn_known_at_start = set()

    def _route(self, source):
        definition = self._definitions[source]
        options = definition.get("options") or {}
        return definition, options.get("store"), options

    def known_ids(self, source):
        """Post IDs the source's incremental stop compares against.

        Searches and Odyssey polls stop against the union of every
        pool for their language; timelines and the CN feed stop
        against their own pools.
        """
        definition, store, _ = self._route(source)
        lang = definition["language"]
        if store == "timeline":
            return {p["id"] for p in self._timelines[lang]}
        if store == "cn":
            return set(self._load_cn_pool())
        known = {p["id"] for p in self._timelines[lang]}
        for per_lang in (self._search_store.get("searches") or {}).values():
            known.update(p["id"] for p in per_lang.get(lang, []))
        known.update(p["id"] for p in self._odyssey_store.get(lang, []))
        return known

    def load_state(self, source):
        return {}

    def save_state(self, source, state):
        _, store, options = self._route(source)
        for entry in state.get("errors") or []:
            self.errors.append((entry[0], entry[1]))
        if store == "search":
            counts = state.get("query_counts") or {}
            if counts:
                report = self._search_store.setdefault("query_report", {})
                label = options["series"]
                lang = self._definitions[source]["language"]
                for query, count in counts.items():
                    report[f"{label}/{lang}/{query}"] = count

    def save_records(self, records):
        by_source = {}
        for record in records:
            post = {
                key: value
                for key, value in record.payload.items()
                if key != "post_id"
            }
            by_source.setdefault(record.source, []).append(post)
        for source, posts in by_source.items():
            self._merge(source, posts)

    def _merge(self, source, posts):
        definition, store, options = self._route(source)
        lang = definition["language"]
        if store == "timeline":
            merged, fresh = merge_posts(self._timelines[lang], posts)
            if fresh:
                self._timelines[lang] = merged
                self.new_ids.update(fresh)
                save_json(f"smp_posts_timeline_{lang}.json", merged)
            return
        if store == "odyssey":
            merged, fresh = merge_posts(
                self._odyssey_store.get(lang, []), posts
            )
            self._odyssey_store[lang] = merged
            self.new_ids.update(fresh)
            save_json("odyssey_posts.json", self._odyssey_store)
            return
        if store == "search":
            searches = self._search_store.setdefault("searches", {})
            per_label = searches.setdefault(options["series"], {})
            merged, fresh = merge_posts(per_label.get(lang, []), posts)
            per_label[lang] = merged
            self.new_ids.update(fresh)
            save_json("smp_posts_search.json", self._search_store)
            return
        if store == "cn":
            pool = self._load_cn_pool()
            for post in posts:
                if post["id"] not in self._cn_known_at_start:
                    self.cn_new_ids.add(post["id"])
                pool[post["id"]] = post
            self._save_cn_pool()
            return
        raise ValueError(f"{source}: unknown store {store!r}")

    def _load_cn_pool(self):
        if self._cn_pool is None:
            out_name = "cn_posts_bilibili.json"
            self._cn_pool, _ = bili.load_existing(
                out_name, bili.meta_name_for(out_name)
            )
            self._cn_known_at_start = set(self._cn_pool)
        return self._cn_pool

    def _save_cn_pool(self):
        from datetime import datetime, timezone

        out_name = "cn_posts_bilibili.json"
        pool = self._load_cn_pool()
        recs = sorted(pool.values(), key=lambda p: p["timestamp_ms"])
        bili.save_checkpoint(
            out_name,
            bili.meta_name_for(out_name),
            recs,
            {
                "mid": bili.MID,
                "account": bili.ACCOUNT,
                "fetched_at": datetime.now(timezone.utc).strftime(
                    "%Y-%m-%dT%H:%M:%SZ"
                ),
                "backfill_complete": True,
                "feed_offset_cursor": None,
                "count": len(recs),
            },
        )


def _poll_groups():
    """Registry keys grouped for polling, in run order.

    Only sources in a polled language are included; the CN feed is
    gated by its own switch instead of the language list.
    """
    timeline, searches, cn = [], [], []
    for key, definition in registry.load_sources("posts").items():
        if not _PACCHI_FLAGS["poll_enabled"] and definition["kind"] in (
            "pacchi_search",
            "pacchi_timeline",
        ):
            # Pacchi polling is stubbed out by its connector flag
            continue
        store = (definition.get("options") or {}).get("store")
        if store == "grok":
            # File-drop sources are polled outside the tracker pools
            continue
        if store == "cn":
            cn.append(key)
        elif definition.get("language") not in LANGS:
            continue
        elif store == "timeline":
            timeline.append(key)
        else:
            searches.append(key)
    return timeline, searches, cn


def fetch_pools(search_store, odyssey_store, timelines):
    """Poll the tracker's sources through the runtime into the pools.

    Timeline heads run first (they carry the genuinely new posts),
    then the Odyssey and series searches, then the CN opus feed;
    each group is gated by the same switches the direct fetches
    used. Returns (new post IDs, new CN post IDs).
    """
    timeline_keys, search_keys, cn_keys = _poll_groups()
    sink = TrackerSink(search_store, odyssey_store, timelines)
    runtime = Runtime(_ADAPTERS, sink)
    if _SWITCHES["timeline"]:
        runtime.poll_area("posts", keys=timeline_keys)
    if _SWITCHES["search"]:
        runtime.poll_area("posts", keys=search_keys)
    if _BILIBILI["poll_enabled"]:
        runtime.poll_area("posts", keys=cn_keys)
    for kind, detail in sink.errors:
        exception(kind, detail)
    return sink.new_ids, sink.cn_new_ids




# ------------------------------------------------------------------ index
def build_index(pool):
    """Processed-post index: match records and post IDs linked
    on the two live wiki pages + tracker state. Also per-series EN
    frontier timestamps and the processed EN records (for late
    counterpart matching)."""
    processed = set()
    en_records = {}  # en post_id -> {'series', 'timestamp_ms', 'image_url', 'row_ref'}
    frontiers = {}
    try:
        state = load_tracker_state()
        processed.update(state.get("processed_post_ids", []))
    except FileNotFoundError:
        state = {}
    smp_match = load_json("smp_match.json")
    for r in smp_match["rows"]:
        for k in ("en", "jp", "kr", "cn"):
            e = r.get(k) or {}
            if e.get("post_id"):
                processed.add(e["post_id"])
        en = r.get("en") or {}
        if en.get("post_id"):
            series = r.get("series")
            en_records[en["post_id"]] = {
                "series": series,
                "timestamp_ms": en["timestamp_ms"],
                "image_url": en.get("image_url"),
                "video_url": (en.get("videos") or [None])[0],
                "is_video": bool(r.get("is_video")),
                "row_id": r["row_id"],
                "preview_file": r["preview_file"],
                "links": {},
            }
            if series:
                frontiers[series] = max(frontiers.get(series, 0), en["timestamp_ms"])
    ody_match = load_json("odyssey_match.json")
    for r in ody_match["rows"]:
        for k in ("en", "jp", "kr", "cn"):
            e = r.get(k) or {}
            if e.get("post_id"):
                processed.add(e["post_id"])
        en = r.get("en") or {}
        if en.get("post_id"):
            en_records[en["post_id"]] = {
                "series": "Stella Odyssey",
                "timestamp_ms": en["timestamp_ms"],
                "image_url": en.get("image_url"),
                "video_url": None,
                "is_video": False,
                "row_id": "ep" + str(r.get("episode")),
                "preview_file": r["preview_file"],
                "links": {},
            }
            frontiers["Stella Odyssey"] = max(
                frontiers.get("Stella Odyssey", 0), en["timestamp_ms"]
            )
    # live page links (authoritative for what's on the wiki)
    page_texts = {}
    for page in (_FLAGS["smp_page"], *SERIES_PAGE.values()):
        text = live_wikitext(page)
        page_texts[page] = text
        for pid in re.findall(r"(?:status|opus)/(\d+)", text or ""):
            processed.add(pid)
    # each EN record's live row links, for late counterpart fills
    for page, text in page_texts.items():
        if not text:
            continue
        lines = text.split("\n")
        for rec in en_records.values():
            if rec.get("links"):
                continue
            start, pi = find_row_block(lines, rec["preview_file"])
            if start is not None:
                rec["links"] = block_links(lines[start:pi])
    return processed, en_records, frontiers, state, page_texts


# ------------------------------------------------------------- classify
_CN_HEADER_RE = re.compile(r"✧\s*([^丨|]+?)\s*[丨|]")


def cn_series_of(text):
    """Series for a Bilibili post, from its own header line.

    The CN account does not split the Nova series, so Nova headers
    map to the combined 'Nova (CN)' label, resolved at cluster time
    like 'Nova (KR)'. Returns None when no known header is found.
    """
    for ln in (text or "").split("\n")[: _BILIBILI["cn_header_lines"]]:
        m = _CN_HEADER_RE.search(ln)
        if m:
            mapped = _BILIBILI["cn_header_series"].get(m.group(1).strip())
            if mapped == "NOVA":
                return "Nova (CN)"
            return mapped
    return None


def cn_header_compatible(post, series):
    """Whether a CN post's own header can belong to the given series.

    Returns None when the post carries no known header (no evidence
    either way), mirroring the CN backfill matcher.
    """
    mapped = cn_series_of(post.get("text"))
    if mapped is None:
        return None
    if mapped == "Nova (CN)":
        return series in ("Nova Manga", "Nova Doodles")
    return mapped == series


def classify_post(p, lang):
    """Series for a post, from its own series naming/headers. Returns a
    series name, 'STICKERS', 'Nova (KR)' (KR combined Nova brand, sub-
    series resolved at cluster time), or None."""
    t = p.get("text") or ""
    lines = t.split("\n")
    first = lines[0] if lines else ""
    head2 = "\n".join(lines[:2])
    if lang == "CN":
        return cn_series_of(t)
    if lang == "EN":
        if "Stella Odyssey" in head2 and re.search(r"Episode\s+\d+\s*:", t):
            return "Stella Odyssey"
        if "Stickers Pack" in head2 or "Sticker Pack" in head2:
            return "STICKERS"
        if "Trekker Tidbits" in head2:
            return "Trekker Tidbits"
        if "Misti's Investigation Journal" in head2:
            return "Misti's Investigation Journal"
        if "Nova Expedition Files" in head2:
            return "Nova Expedition Files"
        if "Trekker's Monthly" in t:
            return "Trekker's Monthly"
        if "Client Observation Report" in first or "#ClientObservationReport" in t:
            return "Client Observation Report"
        if "Nova Manga" in first or first.strip() == "🌟Comic🌟":
            return "Nova Manga"
        if re.search(r"Nova Doodles\s*[丨|]", first) or first.startswith(
            "✧Nova Doodles"
        ):
            return "Nova Doodles"
    elif lang == "JP":
        if "ステラぱれーど" in t:
            return "Stella Odyssey"
        if "ミスティの調査日記" in t:
            return "Misti's Investigation Journal"
        if "ノヴァ探訪記" in t:
            return "Nova Expedition Files"
        if "月刊巡遊者通信" in t:
            return "Trekker's Monthly"
        if re.search(r"スタンプ第\d+弾", t):
            return "STICKERS"
        if "4コマ漫画" in "\n".join(lines[:4]):
            return "Nova Manga"
        if "ゆるソラ" in first:
            return "Nova Doodles"
        if "紹介漫画" in first:
            return "Trekker Tidbits"
    elif lang == "KR":
        if "스텔라 퍼레이드" in t:
            return "Stella Odyssey"
        if "미스티의 취재 일기" in t or "미스티 취재 일기" in t:
            return "Misti's Investigation Journal"
        if "노바 탐방기" in t:
            return "Nova Expedition Files"
        if "여행가 뉴스" in t and "레터" in t:
            return "Trekker's Monthly"
        if "[여행가 낙서장]" in first:
            return "Trekker Tidbits"
        if "관찰 보고서" in first:
            return "Client Observation Report"
        if "이모티콘" in t and ("팩" in t or "버전 등장" in t):
            return "STICKERS"
        if "노바 낙서장" in t:
            return "Nova (KR)"
    return None


def sticker_heads_ups(pool, classified, reported, seed_before_ms):
    """Unreported sticker posts in the pools, and the updated set.

    Heads-ups are pool-wide and state-tracked, not gated on posts
    fetched during the run: pooled posts can arrive through other
    ingest paths between runs. On the first run with no reported
    set, posts at or before seed_before_ms are seeded as reported
    so historical packs do not flood the report
    """
    items = []
    updated = set(reported)
    for lang in LANGS:
        for p in pool.get(lang, []):
            if classified[lang].get(p["id"]) != "STICKERS":
                continue
            if p["id"] in updated:
                continue
            updated.add(p["id"])
            if not reported and p["timestamp_ms"] <= seed_before_ms:
                continue
            items.append(
                {
                    "lang": lang,
                    "id": p["id"],
                    "date": p["date_utc"],
                    "url": p["url"],
                    "text_head": (p["text"] or "")[:120],
                }
            )
    items.sort(key=lambda item: item["date"])
    return items, updated


def extract_title(series, text, timestamp_ms=None):
    """(episode_or_None, table title) from the EN post's header."""
    lines = (text or "").split("\n")
    first = lines[0] if lines else ""
    if series == "Stella Odyssey":
        m = re.search(r"Episode\s+(\d+)\s*:\s*(.+)", text or "")
        if m:
            return m.group(1), m.group(2).strip()
        return None, None
    if series == "Trekker Tidbits":
        m = re.search(r"Trekker Tidbits\s*[丨|]\s*(.+)", first)
        return None, (m.group(1).strip() if m else None)
    if series == "Nova Manga":
        m = re.search(r"Nova Manga\s*\|\s*(.+?)\s*🌟?\s*$", first)
        if m:
            return None, m.group(1).strip()
        if first.strip() == "🌟Comic🌟":
            for ln in lines[1:]:
                if ln.strip():
                    return None, ln.strip()
        return None, None
    if series == "Nova Doodles":
        m = re.search(r"Nova Doodles\s*[丨|]\s*(.+)", first)
        return None, (m.group(1).strip() if m else None)
    if series == "Client Observation Report":
        m = re.search(r"Client Observation Report:\s*(.+?)\s*📝?\s*$", first)
        return None, (m.group(1).strip() if m else None)
    if series == "Misti's Investigation Journal":
        m = re.search(r"Investigation Journal:\s*(.+?)\s*$", first)
        return None, (m.group(1).strip() if m else None)
    if series == "Trekker's Monthly":
        # The EN post names no issue month; the issue is dated
        # one month after the post, as the JP and KR headers show
        if not timestamp_ms:
            return None, None
        tm = time.gmtime(timestamp_ms / 1000)
        year, month = tm.tm_year, tm.tm_mon + 1
        if month > 12:
            year, month = year + 1, 1
        return None, f"{year}-{month:02d}"
    if series == "Nova Expedition Files":
        m = re.search(r"Nova Expedition Files\s*\|\s*(.+?)\s*$", first)
        return None, (m.group(1).strip() if m else None)
    return None, None


def file_title(title):
    """Wiki file-name form of a title, per the pages' own convention
    ('?' and '…' dropped, trailing dots dropped, '!' and ',' kept)."""
    t = (title or "").replace("?", "").replace("…", "")
    t = re.sub(r"[#<>\[\]|{}]", "", t)
    t = re.sub(r"\s+", " ", t).strip().rstrip(".").strip()
    return t


# ------------------------------------------------------------- matching
def _img_path(url):
    return curl_cached(url, "img_" + url.split("/")[-1].split("?")[0])


def _is_gif(path):
    with open(path, "rb") as stream:
        return stream.read(6) in (b"GIF87a", b"GIF89a")


def _score_paths(reference, paths):
    """Score media paths with the configured perceptual hash worker."""
    candidates = [{"id": str(index), "path": path} for index, path in enumerate(paths)]
    return score_candidates(
        _SIGMATCH_BINARY,
        _WHASH["hash_size"],
        reference,
        candidates,
    )


def _score_thresholds(is_gif):
    settings = _WHASH["match"]
    if not is_gif:
        return settings
    return {
        key.removeprefix("gif_"): value
        for key, value in settings.items()
        if key.startswith("gif_")
    }


def score_vs_en(post, reference_path, is_video):
    """Return the best distance, media selector, and whether the pair uses GIF.

    A candidate whose media cannot be hashed (a truncated download,
    an undecodable image) scores as no distance rather than stopping
    the run.
    """
    try:
        return _score_vs_en(post, reference_path, is_video)
    except (SigmatchError, RuntimeError):
        log(f"score failed for post {post.get('id')}; treated as unmatched")
        return None, None, False


def _score_vs_en(post, reference_path, is_video):
    if is_video:
        if not post.get("videos"):
            ep = fetch_post_direct(post["account"], post["id"])
            if ep["videos"]:
                post["videos"] = ep["videos"]
                post["images"] = ep["images"]
                post["text"] = ep["text"]
        if not post.get("videos"):
            return None, None, False
        vp = curl_cached(
            post["videos"][0], "vid_" + post["videos"][0].split("/")[-1].split("?")[0]
        )
        return (
            _score_paths(
                reference_path,
                [frame_path(vp, "cand_" + post["id"])],
            )[0]["distance"],
            post["videos"][0],
            False,
        )
    if not post.get("images"):
        return None, None, False
    paths = [_img_path(url) for url in post["images"]]
    scores = _score_paths(reference_path, paths)
    bi = min(range(len(scores)), key=lambda i: scores[i]["distance"])
    return scores[bi]["distance"], bi, _is_gif(reference_path) or _is_gif(paths[bi])


_MATCH_EXCEPTIONS = Path(__file__).parent / "match_exceptions.yaml"


def load_match_exceptions(path=None):
    """Operator-verified counterpart matches, by (EN post, language)"""
    path = Path(path or _MATCH_EXCEPTIONS)
    if not path.exists():
        return {}
    with path.open(encoding="utf-8") as stream:
        entries = yaml.safe_load(stream) or []
    return {
        (str(entry["en"]), entry["lang"]): str(entry["post"])
        for entry in entries
    }


def match_counterpart(
    en_post, lang, pool_list, is_video, reference_path, series=None
):
    """Apply the configured perceptual-hash rules to counterpart candidates.

    Simultaneity and score margins gate rescue matches. Returns the entry and
    consumed post ID, if any. CN candidates are first filtered by
    their own series header, and are always scored on their images:
    the Bilibili pool has no direct-post fetch to score video with.
    """
    cands = []
    for p in pool_list:
        if abs(p["timestamp_ms"] - en_post["timestamp_ms"]) > WINDOW_MS:
            continue
        if lang == "CN":
            if series and cn_header_compatible(p, series) is False:
                continue
            if not p.get("images"):
                continue
        d, extra, is_gif = score_vs_en(
            p, reference_path, is_video and lang != "CN"
        )
        if d is not None:
            cands.append(
                {
                    "post": p,
                    "distance": d,
                    "extra": extra,
                    "is_gif": is_gif,
                    "delta_s": round(
                        (p["timestamp_ms"] - en_post["timestamp_ms"]) / 1000
                    ),
                }
            )
    cands.sort(key=lambda c: c["distance"])
    cand_recs = [
        {
            "post_id": c["post"]["id"],
            "distance": c["distance"],
            "delta_seconds": c["delta_s"],
        }
        for c in cands[:3]
    ]
    if not cands:
        return (
            {"post_id": None, "confidence": "missing", "candidates": cand_recs},
            None,
        )
    best = cands[0]
    exception_id = load_match_exceptions().get((en_post["id"], lang))
    if exception_id:
        for cand in cands:
            if cand["post"]["id"] == exception_id:
                best = cand
                break
    second = cands[1]["distance"] if len(cands) > 1 else None
    margin = (second - best["distance"]) if second is not None else None
    chosen, conf, how = None, None, None
    thresholds = _score_thresholds(best["is_gif"])
    if exception_id and best["post"]["id"] == exception_id:
        chosen, conf, how = best["post"], "high", "operator exception"
    elif best["distance"] > thresholds["medium"]:
        if (
            not is_video
            and abs(best["delta_s"]) <= _WHASH["match"]["rescue_seconds"]
            and best["distance"] <= thresholds["rescue"]
            and (second is None or second >= best["distance"] + thresholds["rescue_margin"])
        ):
            chosen, conf, how = best["post"], "high", "simultaneity rescue"
        if chosen is None:
            return (
                {
                    "post_id": None,
                    "confidence": "rejected",
                    "candidates": cand_recs,
                    "detail": f"best {lang} candidate "
                    f"{best['post']['id']} distance "
                    f"{best['distance']} (> {thresholds['medium']})",
                },
                None,
            )
    elif (
        margin is not None
        and margin < thresholds["margin"]
        and best["distance"] > thresholds["high"]
    ):
        return (
            {
                "post_id": None,
                "confidence": "ambiguous",
                "candidates": cand_recs,
                "detail": f"{lang} match ambiguous: best "
                f"{best['post']['id']} distance "
                f"{best['distance']}, margin {margin}",
            },
            None,
        )
    elif best["distance"] <= thresholds["high"] and (
        margin is None or margin >= thresholds["margin"]
    ):
        chosen, conf, how = best["post"], "high", "pool match"
    else:
        chosen, conf, how = best["post"], "medium", "pool match"
    entry = {
        "post_id": chosen["id"],
        "url": (
            chosen["url"]
            if lang == "CN"
            else post_url(ACCOUNTS[lang], chosen["id"])
        ),
        "date_utc": chosen["date_utc"],
        "timestamp_ms": chosen["timestamp_ms"],
        "text": chosen["text"],
        "images": chosen["images"],
        "videos": chosen["videos"],
        "confidence": conf,
        "how": how,
        "candidates": cand_recs,
        "distance": best["distance"],
    }
    if is_video:
        entry["video_url"] = best["extra"]
    else:
        entry["image_index"] = best["extra"]
        entry["image_url"] = chosen["images"][best["extra"]]
    return entry, chosen["id"]


# ---------------------------------------------------- sibling categories
def cat_lines(text):
    return wikitext.category_links(text)


def swap_cats(cats, lang):
    out = []
    for c in cats:
        inner = wikitext.category_name(c)
        if inner in LANG_CAT.values():
            out.append(f"[[Category:{LANG_CAT[lang]}]]")
        else:
            out.append(c)
    return out


def sibling_categories():
    """Mode category set per SMP series from the LIVE texts of the
    series' current EN files (names from the SMP plan's
    renames check). COR has none by design."""
    plan = load_json("smp_plan.json")
    match = load_json("smp_match.json")
    series_of_row = {r["row_id"]: r.get("series") for r in match["rows"]}
    targets = {}
    for rc in plan["renames_check"]:
        s = series_of_row.get(rc["row_id"])
        if s:
            targets.setdefault(s, []).append(rc["target"])
    modes = {}
    for series, names in targets.items():
        texts = {}
        for i in range(0, len(names), _COMMON["wiki_batch_size"]):
            chunk = names[i : i + _COMMON["wiki_batch_size"]]
            r = api_get(
                {
                    "action": "query",
                    "prop": "revisions",
                    "titles": "|".join("File:" + n for n in chunk),
                    "rvprop": "content",
                    "rvslots": "main",
                }
            )
            for page in r["query"]["pages"]:
                if "revisions" in page:
                    texts[page["title"]] = page["revisions"][0]["slots"]["main"][
                        "content"
                    ]
        counter = Counter()
        for n in names:
            cats = cat_lines(
                texts.get("File:" + n.replace(" ", "_")) or texts.get("File:" + n) or ""
            )
            if cats:
                counter[tuple(cats)] += 1
        modes[series] = list(counter.most_common(1)[0][0]) if counter else []
        log(f"sibling categories {series}: {modes[series]}")
    modes["Client Observation Report"] = []
    # No sibling files exist yet to take a mode from; the series
    # carries its own images category, like Misti's Investigation
    # Journal
    modes["Nova Expedition Files"] = [
        "[[Category:Nova Expedition Files images]]"
    ]
    return modes


def build_file_text(is_video, retrieved_url, cats, parent=None):
    lines = []
    if not is_video:
        if parent:
            lines.append(f"{{{{Sticker|parent=File:{parent}}}}}")
        else:
            lines.append("{{Sticker}}")
        lines.append("")
    lines.append("== Summary ==")
    lines.append(f"Retrieved from {retrieved_url}")
    lines.extend(cats)
    return "\n".join(lines)


def cn_file_text(is_video, retrieved_url, cats, en_file, cn_name):
    """File text for a CN upload, in the CN backfill's form.

    When the CN file's extension differs from its EN counterpart's,
    the file is a re-encode of a different native format and carries
    the parent form pointing at the EN file, as the backfill applied.
    """
    parent = None
    if not is_video and en_file:
        en_ext = en_file.rsplit(".", 1)[-1]
        cn_ext = cn_name.rsplit(".", 1)[-1]
        if cn_ext != en_ext:
            parent = en_file
    return build_file_text(is_video, retrieved_url, cats, parent=parent)


# --------------------------------------------------------- row building
def split_last_row(text):
    """(prefix_upto_last_row_start, last_row_block, tail) where tail is
    the closing '|}' line; the block is the table's final row."""
    idx = text.rfind("\n|}")
    if idx < 0:
        return None, None, None
    head, tail = text[:idx], text[idx + 1 :]
    start = head.rfind("\n|-")
    if start < 0:
        return None, None, None
    return head[: start + 1], head[start + 1 :], tail


def links_line_in(block_lines):
    for i, ln in enumerate(block_lines):
        if "status/" in ln and ln.startswith("|"):
            return i
        if ln.strip() == "| TODO":
            # A stub row's placeholder counts as its links line
            return i
    return None


def build_odyssey_block(template, episode, title, desc, links, en_file):
    lines = template.split("\n")
    li = links_line_in(lines)
    out = ["|-", "|" + str(episode), "|" + title, "|"]
    out += desc.split("\n")
    out.append(
        "|"
        + "".join(
            f"[{links[l]} {l}]" for l in ("EN", "JP", "KR", "CN") if l in links
        )
    )
    out.append(f"|[[File:{en_file}|center|frameless|74x74px]]")
    assert li is not None
    return "\n".join(out)


def build_smp_block(template, title, desc, links, en_file, is_video):
    lines = template.split("\n")
    li = links_line_in(lines)
    assert li is not None
    desc_first = lines[2] if len(lines) > 2 else "|"
    out = ["|-", "|" + title]
    if desc_first == "|":
        out.append("|")
        out += desc.split("\n")
    else:
        dl = desc.split("\n")
        out.append("|" + dl[0])
        out += dl[1:]
    out.append(
        "|"
        + " ".join(
            f"[{links[l]} {l}]" for l in ("EN", "JP", "KR", "CN") if l in links
        )
    )
    suffix = "|gif" if is_video else ""
    out.append(f"|[[File:{en_file}|center|frameless|74x74px{suffix}]]")
    return "\n".join(out)


def section_span(text, section):
    return wikitext.section_span(text, section)


# ------------------------------------------- page row helpers (fills)
# Helpers for updating page row blocks
def is_link_line(line):
    return line == "|" or line.startswith("|[") or line.startswith("[")


def find_row_block(lines, preview):
    hits = [i for i, ln in enumerate(lines) if ("[[File:" + preview) in ln]
    if len(hits) != 1:
        return None, None
    i = hits[0]
    j = i - 1
    if j >= 0 and lines[j] == "" and j - 1 >= 0 and is_link_line(lines[j - 1]):
        j -= 1
    while j >= 0 and is_link_line(lines[j]):
        j -= 1
    block = lines[j + 1 : i]
    if not block or not block[0].startswith("|") or len(block) > 7:
        return None, None
    return j + 1, i


def block_links(block):
    links = {}
    text = "\n".join(block)
    for url, label in wikitext.external_links(text):
        label = (label or "").strip()
        if (
            label in ("CN", "中文")
            or url.startswith(_BILIBILI["post_base"].rstrip("/") + "/")
            or re.match(
                r"https?://(?:[\w-]+\.)*bilibili\.com(?::\d+)?/opus/", url, re.I
            )
        ):
            links["CN"] = url
        elif label in ("EN", "JP", "KR"):
            links[label] = url
    return links


def rebuild_block(block, links):
    order = ["EN", "JP", "KR", "CN"]
    items = [f"[{links[l]} {l}]" for l in order if l in links]
    trailing_blank = bool(block) and block[-1] == ""
    core = block[:-1] if trailing_blank else block
    if len(core) == 1 or core[0].startswith("|["):
        out = ["|" + " ".join(items)]
    else:
        for ln in core[1:]:
            if not (ln.startswith("[") and ln.endswith("]")):
                return None
        if core[0] not in ("|",):
            return None
        out = ["|"] + items
    return out + ([""] if trailing_blank else [])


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


# ------------------------------------------------------------------ main
def en_entry_of(post, image_index=None):
    e = {
        "post_id": post["id"],
        "url": post["url"],
        "source": "tracker",
        "date_utc": post["date_utc"],
        "timestamp_ms": post["timestamp_ms"],
        "text": post["text"],
        "images": post["images"],
        "videos": post["videos"],
    }
    if image_index is not None and post["images"]:
        e["image_index"] = image_index
        e["image_url"] = post["images"][image_index]
        e["distance"] = 0
    return e


def main(argv=None):
    global DRY
    args = apply_parser(
        "Poll post sources and file posts on the wiki"
    ).parse_args(argv)
    DRY = not writes_enabled(args, _SWITCHES["wiki_writes"])
    if not _SWITCHES["tracker"]:
        return
    summaries = load_summaries()
    for key in ("post_upload", "page_add_post", "page_add_links"):
        if key not in summaries:
            log(
                f"NOTE: summary {key} missing from edit-summaries.yaml; "
                f"items needing it will be exceptioned"
            )
    run_started = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    log(f"=== tracker run start (dry-run={DRY}) ===")

    search_store, odyssey_store, timelines = load_pool_files()
    pool_before = build_pool(search_store, odyssey_store, timelines)
    ids_before = {lang: {p["id"] for p in pool_before[lang]} for lang in LANGS}

    # ---- fetch all three nets (timeline heads first: they carry the
    # genuinely new posts; the incremental series searches and the CN
    # opus poll follow) ------------------------------------------------
    new_ids, cn_new_ids = fetch_pools(search_store, odyssey_store, timelines)
    REPORT["fetched"] = {
        "new_post_ids": sorted(new_ids),
        "count": len(new_ids),
        "cn_new_post_ids": sorted(cn_new_ids),
        "cn_count": len(cn_new_ids),
    }
    log(
        f"fetch complete: {len(new_ids)} posts new to the pools, "
        f"{len(cn_new_ids)} new to the CN pool"
    )

    pool = build_pool(search_store, odyssey_store, timelines)
    pool_by_id = {
        lang: {p["id"]: p for p in pool[lang]}
        for lang in POOL_LANGS
        if lang in pool
    }
    processed, en_records, frontiers, state, page_texts = build_index(pool)
    log(f"index: {len(processed)} processed post ids; " f"frontiers: {frontiers}")

    # ---- classify unprocessed posts -----------------------------------
    classified = {lang: {} for lang in POOL_LANGS}  # id -> series label
    for lang in POOL_LANGS:
        for p in pool.get(lang, []):
            if p["id"] not in processed:
                c = classify_post(p, lang)
                if c:
                    classified[lang][p["id"]] = c

    stale_reported = set(state.get("stale_reported", []))
    anchors = []
    for p in pool.get("EN", []):
        c = classified["EN"].get(p["id"])
        if not c or c == "STICKERS":
            continue
        if p["timestamp_ms"] > frontiers.get(c, 0):
            anchors.append(p)
        elif p["id"] not in stale_reported:
            REPORT["stale_unprocessed"].append(
                {
                    "series": c,
                    "id": p["id"],
                    "date": p["date_utc"],
                    "url": p["url"],
                    "text_head": (p["text"] or "")[:100],
                }
            )
            stale_reported.add(p["id"])
    anchors.sort(key=lambda p: p["timestamp_ms"])
    log(f"anchors (new EN series posts): {len(anchors)}")

    # Sticker heads-ups are pool-wide: pooled posts can arrive
    # through other ingest paths between tracker runs
    last_run = state.get("last_run_utc") or ""
    seed_before_ms = 0
    if last_run:
        seed_before_ms = (
            calendar.timegm(time.strptime(last_run, "%Y-%m-%dT%H:%M:%SZ"))
            * 1000
        )
    heads_ups, sticker_reported = sticker_heads_ups(
        pool,
        classified,
        set(state.get("sticker_reported", [])),
        seed_before_ms,
    )
    REPORT["sticker_heads_up"].extend(heads_ups)

    # Oddballs: only posts newly fetched this run
    for lang in LANGS:
        for pid in sorted(new_ids):
            p = pool_by_id[lang].get(pid)
            if p is None:
                continue
            c = classified[lang].get(pid)
            if c is None and pid not in processed:
                REPORT["oddballs"].append(
                    {
                        "lang": lang,
                        "id": pid,
                        "date": p["date_utc"],
                        "url": p["url"],
                        "text_head": (p["text"] or "")[:120],
                    }
                )

    # ---- sibling categories (live) if any SMP work is possible --------
    sib_cats = {}
    if any(classified["EN"].get(p["id"]) != "Stella Odyssey" for p in anchors):
        sib_cats = sibling_categories()

    publisher = Publisher(
        summaries,
        (),
        file_exists=file_exists,
        apply_link_edit=lambda *args: None,
        page_text=live_text,
        download=curl_cached,
        dry_run=DRY,
        on_exception=exception,
        log=log,
    )
    upload_items = []  # FileUploadItem values, in anchor order
    consumed = set()  # JP/KR ids used by processed anchors
    anchor_matched_ids = set()  # JP/KR ids matched to ANY anchor tried
    done_anchors = []  # fully processed anchor records
    templates = {}  # (page, section) -> template block

    def get_template(page, section):
        key = (page, section)
        if key not in templates:
            text = page_texts[page]
            if section:
                span = section_span(text, section)
                sub = text[span[0] : span[1]]
            else:
                sub = text
            _, block, _ = split_last_row(sub)
            templates[key] = block
        return templates[key]

    for en_post in anchors:
        series = classified["EN"][en_post["id"]]
        tag = f"{series} EN {en_post['id']}"
        is_video = bool(en_post["videos"]) and not en_post["images"]
        if not en_post["images"] and not en_post["videos"]:
            exception("no_media", f"{tag}: post has no image or video")
            continue
        if is_video:
            vp = curl_cached(
                en_post["videos"][0],
                "vid_" + en_post["videos"][0].split("/")[-1].split("?")[0],
            )
            reference_path = frame_path(vp, "anchor_" + en_post["id"])
        else:
            reference_path = _img_path(en_post["images"][0])
        matched = {}
        for lang in MATCH_LANGS:
            entry, used = match_counterpart(
                en_post,
                lang,
                pool[lang],
                is_video,
                reference_path,
                series=classified["EN"][en_post["id"]],
            )
            matched[lang] = entry
            if used:
                consumed.add(used)
                anchor_matched_ids.add(used)
            if entry["post_id"] is None:
                exception(
                    "unmatched_counterpart",
                    f"{tag}: {lang} counterpart "
                    f"{entry['confidence']} — "
                    f"{entry.get('detail', 'no candidate in pool')}",
                    series=series,
                    en_post=en_post["id"],
                    lang=lang,
                )
        # sub-series resolution for the 🌟Comic🌟 header form
        first_line = (en_post["text"] or "").split("\n")[0].strip()
        if series == "Nova Manga" and first_line == "🌟Comic🌟":
            jp_text = matched.get("JP", {}).get("text") or ""
            if "4コマ漫画" in "\n".join(jp_text.split("\n")[:4]):
                pass  # confirmed Nova Manga
            elif "ゆるソラ" in (jp_text.split("\n")[0] if jp_text else ""):
                series = "Nova Doodles"
            else:
                exception(
                    "ambiguous_series",
                    f"{tag}: 🌟Comic🌟 header and no JP evidence "
                    f"to separate Nova Manga from Nova Doodles",
                )
                continue
        episode, title = extract_title(series, en_post["text"], en_post["timestamp_ms"])
        if not title:
            exception(
                "title", f"{tag}: could not extract a title from " f"the EN post header"
            )
            continue
        ftitle = file_title(title)
        if not ftitle:
            exception("title", f"{tag}: title {title!r} sanitizes to " f"nothing")
            continue
        desc = (
            odyssey_body(en_post["text"])
            if series == "Stella Odyssey"
            else smp_body(en_post["text"])
        )
        if series == "Stella Odyssey":
            base_cats = ODYSSEY_CATS
        elif series == "Client Observation Report":
            base_cats = []
        else:
            base_cats = sib_cats.get(series, [])
        # ---- uploads ---------------------------------------------------
        uploads = []  # (name, source_url, text, lang)
        en_images = en_post["images"]
        multi = not is_video and len(en_images) > 1
        ext_of = lambda u: u.split("?")[0].rsplit(".", 1)[-1]  # noqa: E731
        if is_video:
            name = f"{PREFIX[series]} {ftitle} EN.{ext_of(en_post['videos'][0])}"
            uploads.append(
                (
                    name,
                    en_post["videos"][0],
                    build_file_text(True, en_post["url"], base_cats),
                    "EN",
                )
            )
            en_file = name
        else:
            name = f"{PREFIX[series]} {ftitle} EN.{ext_of(en_images[0])}"
            uploads.append(
                (
                    name,
                    en_images[0],
                    build_file_text(False, en_post["url"], base_cats),
                    "EN",
                )
            )
            en_file = name
            if multi:
                for pos in range(2, len(en_images) + 1):
                    nm = (
                        f"{PREFIX[series]} {ftitle} {pos} EN."
                        f"{ext_of(en_images[pos - 1])}"
                    )
                    uploads.append(
                        (
                            nm,
                            en_images[pos - 1],
                            build_file_text(False, en_post["url"], base_cats),
                            "EN",
                        )
                    )
        for lang in MATCH_LANGS:
            entry = matched[lang]
            if not entry.get("post_id"):
                continue
            lp = pool_by_id[lang][entry["post_id"]]
            cats = swap_cats(base_cats, lang)
            if is_video and entry.get("video_url"):
                nm = (
                    f"{PREFIX[series]} {ftitle} {lang}." f"{ext_of(entry['video_url'])}"
                )
                uploads.append(
                    (
                        nm,
                        entry["video_url"],
                        build_file_text(True, entry["url"], cats),
                        lang,
                    )
                )
                continue
            if is_video and lang == "CN" and lp.get("videos"):
                # CN counterparts are scored on their images, but a
                # video row's CN file is the post's own video
                nm = (
                    f"{PREFIX[series]} {ftitle} {lang}."
                    f"{ext_of(lp['videos'][0])}"
                )
                uploads.append(
                    (
                        nm,
                        lp["videos"][0],
                        build_file_text(True, entry["url"], cats),
                        lang,
                    )
                )
                continue
            if is_video:
                # a counterpart with no video of its own cannot fill
                # a video row; its match was scored on images only
                continue
            nm = f"{PREFIX[series]} {ftitle} {lang}." f"{ext_of(entry['image_url'])}"
            uploads.append(
                (
                    nm,
                    entry["image_url"],
                    (
                        cn_file_text(False, entry["url"], cats, en_file, nm)
                        if lang == "CN"
                        else build_file_text(False, entry["url"], cats)
                    ),
                    lang,
                )
            )
            if multi:
                if entry.get("image_index") not in (0, None):
                    exception(
                        "multi_image",
                        f"{tag}: {lang} primary matched image "
                        f"#{entry['image_index'] + 1}, not #1; "
                        f"extras skipped for {lang}",
                    )
                    continue
                limgs = lp["images"]
                for pos in range(2, len(en_images) + 1):
                    if pos - 1 >= len(limgs):
                        exception(
                            "multi_image",
                            f"{tag}: {lang} post has no image " f"#{pos} for the extra",
                        )
                        continue
                    nm = (
                        f"{PREFIX[series]} {ftitle} {pos} {lang}."
                        f"{ext_of(limgs[pos - 1])}"
                    )
                    en_extra = (
                        f"{PREFIX[series]} {ftitle} {pos} EN."
                        f"{ext_of(en_images[pos - 1])}"
                    )
                    uploads.append(
                        (
                            nm,
                            limgs[pos - 1],
                            (
                                cn_file_text(
                                    False, entry["url"], cats, en_extra, nm
                                )
                                if lang == "CN"
                                else build_file_text(
                                    False, entry["url"], cats
                                )
                            ),
                            lang,
                        )
                    )
        if series != "Stella Odyssey" and section_span(
            page_texts[_FLAGS["smp_page"]], SMP_SECTION[series]
        ) is None:
            exception(
                "missing_section",
                f"{tag}: no {SMP_SECTION[series]} section on "
                f"{_FLAGS['smp_page']}",
            )
            continue
        # ---- plan the uploads; they are applied in one publisher
        # pass once every anchor is matched ---------------------------
        for name, src, text, lang in uploads:
            upload_items.append(
                FileUploadItem(file=name, source_url=src, text=text)
            )
        if series == "Stella Odyssey":
            page, section = SERIES_PAGE[series], None
        else:
            page, section = _FLAGS["smp_page"], SMP_SECTION[series]
        done_anchors.append(
            {
                "series": series,
                "episode": episode,
                "title": title,
                "en_post": en_post,
                "matched": matched,
                "desc": desc,
                "en_file": en_file,
                "page": page,
                "section": section,
                "is_video": is_video,
                "file_texts": {name: text for name, src, text, lang in uploads},
                "upload_names": [name for name, src, text, lang in uploads],
                "tag": tag,
            }
        )

    # ---- uploads (one publisher pass, in anchor order) ----------------
    upload_statuses = (
        publisher.apply_file_uploads(Plan(file_uploads=upload_items).file_uploads)
        if upload_items
        else {}
    )
    ready_anchors = []
    for rec in done_anchors:
        results = {name: upload_statuses[name] for name in rec["upload_names"]}
        rec["uploads"] = results
        if any(v == "problem" for v in results.values()):
            exception(
                "anchor_partial",
                f"{rec['tag']}: one or more uploads failed; row not "
                f"added, cluster left unprocessed for a later run",
            )
            continue
        # ---- row block ------------------------------------------------
        links = {"EN": rec["en_post"]["url"]}
        for lang in MATCH_LANGS:
            if rec["matched"][lang].get("post_id"):
                links[lang] = rec["matched"][lang]["url"]
        if rec["series"] == "Stella Odyssey":
            block = build_odyssey_block(
                get_template(rec["page"], rec["section"]),
                rec["episode"],
                rec["title"],
                rec["desc"],
                links,
                rec["en_file"],
            )
        else:
            block = build_smp_block(
                get_template(rec["page"], rec["section"]),
                rec["title"],
                rec["desc"],
                links,
                rec["en_file"],
                rec["is_video"],
            )
        rec["block"] = block
        ready_anchors.append(rec)
        log(
            f'anchor ready: {rec["series"]} "{rec["title"]}" '
            f"(EN {rec['en_post']['id']}, "
            f"JP {rec['matched'].get('JP', {}).get('post_id')}, "
            f"KR {rec['matched'].get('KR', {}).get('post_id')}, "
            f"CN {rec['matched'].get('CN', {}).get('post_id')})"
        )
    done_anchors = ready_anchors

    # ---- page row additions (one save per post, so each save
    # carries that post's own binned summary) -------------------------
    row_added = {}
    for rec in done_anchors:
        page, section = rec["page"], rec["section"]
        base = page_texts[page]
        block = rec["block"]
        if section:
            span = section_span(base, section)
            sub = base[span[0] : span[1]]
            head, last_block, tail = split_last_row(sub)
            if "TODO" in last_block:
                # A stub row is filled in place, not appended to
                new_sub = head + block + "\n" + tail
            else:
                new_sub = head + last_block + "\n" + block + "\n" + tail
            new_text = base[: span[0]] + new_sub + base[span[1] :]
        else:
            head, last_block, tail = split_last_row(base)
            new_text = head + last_block + "\n" + block + "\n" + tail
        edit = PageEditItem(
            title=page,
            text=new_text,
            base_text=base,
            summary_key=_FLAGS["summary_keys"]["page_add_post"],
            summary_args=(
                ("name", rec["title"]),
                ("category", section or rec["series"]),
            ),
            tag=f"add 1 row(s) to {page}/{section}",
        )
        (ok,) = publisher.apply_page_edits(Plan(page_edits=[edit]).page_edits)
        if ok:
            # rolling base: later edits to the same page splice
            # from the text this save produced
            page_texts[page] = new_text
        row_added[id(rec)] = ok
    fully_done = []
    for rec in done_anchors:
        if row_added.get(id(rec)):
            fully_done.append(rec)
            REPORT["processed"].append(
                {
                    "series": rec["series"],
                    "episode": rec["episode"],
                    "title": rec["title"],
                    "posts": {
                        "EN": rec["en_post"]["id"],
                        **{
                            lang: rec["matched"][lang].get("post_id")
                            for lang in MATCH_LANGS
                        },
                    },
                    "files": sorted(rec["uploads"]),
                    "page": rec["page"],
                    "row_added": True,
                }
            )
        else:
            exception(
                "anchor_partial",
                f"{rec['series']} \"{rec['title']}\": uploads done "
                f"but the row was not added; left unprocessed",
            )

    # ---- late counterparts: newly fetched counterpart posts whose
    # EN row already exists but lacks that language. CN posts are
    # also attempted when they are not new: the CN pool predates the
    # CN counterpart support, so its posts were never matched against
    # the rows that already exist -----------------------------------
    smp_plan = load_json("smp_plan.json")
    target_of_row = {
        rc["row_id"]: rc["target"] for rc in smp_plan.get("renames_check", [])
    }
    try:
        ody_plan = load_json("odyssey_plan.json")
        for rc in ody_plan.get("renames_check", []):
            target_of_row["ep" + str(rc.get("episode"))] = rc["target"]
    except FileNotFoundError:
        pass
    done_matched_ids = set()
    for rec in fully_done:
        for lang in MATCH_LANGS:
            if rec["matched"][lang].get("post_id"):
                done_matched_ids.add(rec["matched"][lang]["post_id"])
    late_done_ids = set()
    en_path_cache = {}

    def en_ref(en_id):
        if en_id not in en_path_cache:
            rec = en_records[en_id]
            if rec["is_video"] and rec.get("video_url"):
                vp = curl_cached(
                    rec["video_url"],
                    "vid_" + rec["video_url"].split("/")[-1].split("?")[0],
                )
                en_path_cache[en_id] = frame_path(vp, "late_" + en_id)
            elif not rec["is_video"] and rec.get("image_url"):
                en_path_cache[en_id] = _img_path(rec["image_url"])
            else:
                en_path_cache[en_id] = None
        return en_path_cache[en_id]

    leftover_ids = []
    for lang in MATCH_LANGS:
        for p in pool.get(lang, []):
            if (
                p["id"] in processed
                or p["id"] in done_matched_ids
                or p["id"] in anchor_matched_ids
            ):
                continue
            leftover_ids.append((lang, p))
    for lang, p in leftover_ids:
        c = classified[lang].get(p["id"])
        if c == "STICKERS":
            continue
        if p["id"] in new_ids or lang == "CN":
            # late-counterpart attempt against processed EN rows
            best = None
            for en_id, rec in en_records.items():
                if abs(rec["timestamp_ms"] - p["timestamp_ms"]) > WINDOW_MS:
                    continue
                if lang == "CN" and rec.get("links", {}).get("CN"):
                    continue
                if c and c not in ("Nova (KR)", "Nova (CN)") and rec["series"] != c:
                    continue
                if c in ("Nova (KR)", "Nova (CN)") and rec["series"] not in (
                    "Nova Manga",
                    "Nova Doodles",
                ):
                    continue
                en_path = en_ref(en_id)
                if en_path is None:
                    continue
                if lang == "CN":
                    if not p.get("images"):
                        continue
                    d, extra, is_gif = score_vs_en(p, en_path, False)
                else:
                    d, extra, is_gif = score_vs_en(
                        p, en_path, rec["is_video"]
                    )
                if d is not None and (best is None or d < best[0]):
                    best = (d, en_id, extra, is_gif)
            if best and best[0] <= _score_thresholds(best[3])["medium"]:
                d, en_id, extra, _ = best
                rec = en_records[en_id]
                target = target_of_row.get(rec["row_id"]) or rec.get(
                    "preview_file"
                )
                if not target:
                    exception(
                        "late_counterpart",
                        f'{lang} post {p["id"]} matches processed '
                        f"row {rec['row_id']} but its EN target "
                        f"file name is unknown; not filed",
                    )
                    continue
                en_text = live_text("File:" + target) or ""
                cats = swap_cats(cat_lines(en_text), lang)
                if lang == "CN" and not rec["is_video"]:
                    # the CN file keeps its native extension, which
                    # may differ from the EN file's
                    cn_ext = p["images"][extra].split("?")[0].rsplit(".", 1)[-1]
                    name = target.replace(" EN.", " CN.").rsplit(".", 1)[0]
                    name = f"{name}.{cn_ext}"
                    ftext = cn_file_text(False, p["url"], cats, target, name)
                elif lang == "CN" and p.get("videos"):
                    cn_ext = p["videos"][0].split("?")[0].rsplit(".", 1)[-1]
                    name = target.replace(" EN.", " CN.").rsplit(".", 1)[0]
                    name = f"{name}.{cn_ext}"
                    ftext = build_file_text(True, p["url"], cats)
                else:
                    name = target.replace(" EN.", f" {lang}.")
                    ftext = build_file_text(rec["is_video"], p["url"], cats)
                upload = FileUploadItem(
                    file=name,
                    source_url=(
                        p["videos"][0] if rec["is_video"] else p["images"][extra]
                    ),
                    text=ftext,
                )
                status = publisher.apply_file_uploads(
                    Plan(file_uploads=[upload]).file_uploads
                )[name]
                if status in ("uploaded", "already"):
                    # fill the row's missing link
                    page = SERIES_PAGE.get(rec["series"], _FLAGS["smp_page"])
                    text = live_wikitext(page)
                    lines = text.split("\n")
                    start, pi = find_row_block(lines, rec["preview_file"])
                    filled = False
                    if start is not None:
                        block = lines[start:pi]
                        links = block_links(block)
                        if lang not in links:
                            links[lang] = p["url"]
                            nb = rebuild_block(block, links)
                            if nb is not None:
                                old_chunk = "\n".join(block + [lines[pi]])
                                new_chunk = "\n".join(nb + [lines[pi]])
                                if text.count(old_chunk) == 1:
                                    new_text = text.replace(old_chunk, new_chunk)
                                    edit = PageEditItem(
                                        title=page,
                                        text=new_text,
                                        base_text=text,
                                        summary_key=_FLAGS["summary_keys"]["page_add_links"],
                                        tag=(
                                            f"late {lang} link for "
                                            f"{rec['row_id']}"
                                        ),
                                    )
                                    (filled,) = publisher.apply_page_edits(
                                        Plan(page_edits=[edit]).page_edits
                                    )
                    if filled:
                        late_done_ids.add(p["id"])
                        REPORT["late_counterparts"].append(
                            {
                                "lang": lang,
                                "post_id": p["id"],
                                "row": rec["row_id"],
                                "file": name,
                                "distance": d,
                            }
                        )
                        log(
                            f'late counterpart filed: {lang} {p["id"]} '
                            f"-> {rec['row_id']} ({name})"
                        )
                        continue
                    exception(
                        "late_counterpart",
                        f'{lang} post {p["id"]} uploaded as {name} '
                        f"but the link fill for {rec['row_id']} "
                        f"failed; see page problems",
                    )
                    late_done_ids.add(p["id"])
                    continue
        # leftover exception (once per post, past its series frontier)
        frontier = None
        if c in ("Nova (KR)", "Nova (CN)"):
            frontier = min(
                frontiers.get("Nova Manga", 0), frontiers.get("Nova Doodles", 0)
            )
        elif c:
            frontier = frontiers.get(c)
        leftover_reported = set(state.get("leftover_reported", []))
        if (
            c
            and c != "STICKERS"
            and frontier is not None
            and p["timestamp_ms"] > frontier
            and p["id"] not in leftover_reported
        ):
            exception(
                "unmatched_counterpart",
                f'{lang} post {p["id"]} ({p["date_utc"]}) '
                f"classifies as {c} but matches no new or "
                f"processed EN post; not filed",
                post_id=p["id"],
                url=p["url"],
            )
            leftover_reported.add(p["id"])
        state["leftover_reported"] = sorted(leftover_reported)

    publisher.purge()

    # ---- verification ---------------------------------------------------
    if DRY:
        log("dry-run: verification and index updates skipped")
    for rec in fully_done if not DRY else []:
        for name, planned in rec["file_texts"].items():
            live = live_text("File:" + name)
            REPORT["verification"].append(
                {"item": "File:" + name, "ok": live == planned}
            )
        page_live = live_wikitext(rec["page"])
        REPORT["verification"].append(
            {
                "item": f"row on {rec['page']}: {rec['title']}",
                "ok": rec["block"] in (page_live or ""),
            }
        )
    for lc in REPORT["late_counterparts"] if not DRY else []:
        live = live_text("File:" + lc["file"])
        REPORT["verification"].append(
            {
                "item": "File:" + lc["file"],
                "ok": live is not None and lc["post_id"] in live,
            }
        )
    bad = [v for v in REPORT["verification"] if not v["ok"]]
    for v in bad:
        exception("verification", f"verification failed: {v['item']}")

    # ---- index + state updates ------------------------------------------
    checkpoint = {}
    if not DRY:
        checkpoint = load_records(
            "odyssey_match.json", "smp_match.json", "odyssey_rows.json", "smp_rows.json"
        )
        ody_match = checkpoint["odyssey_match.json"]
        smp_match = checkpoint["smp_match.json"]
        ody_rows = checkpoint["odyssey_rows.json"]
        smp_rows = checkpoint["smp_rows.json"]
        new_processed = set(processed) | late_done_ids
        for rec in fully_done:
            en_post = rec["en_post"]
            new_processed.add(en_post["id"])
            links = {"EN": en_post["url"]}
            entries = {}
            for lang in MATCH_LANGS:
                e = rec["matched"][lang]
                if e.get("post_id"):
                    new_processed.add(e["post_id"])
                    links[lang] = e["url"]
                entries[lang.lower()] = e
            en_e = en_entry_of(en_post, 0 if not rec["is_video"] else None)
            if rec["series"] == "Stella Odyssey":
                ody_match["rows"].append(
                    {
                        "episode": rec["episode"],
                        "title": rec["title"],
                        "preview_file": rec["en_file"],
                        "en": en_e,
                        "jp": entries.get("jp"),
                        "kr": entries.get("kr"),
                        "cn": entries.get("cn"),
                        "description_check": {
                            "body_match": True,
                            "body_text": rec["desc"],
                        },
                    }
                )
                ody_rows.append(
                    {
                        "episode": rec["episode"],
                        "title": rec["title"],
                        "description": rec["desc"],
                        "links": links,
                        "preview_file": rec["en_file"],
                    }
                )
            else:
                row_id = f"{rec['section']}#{len(smp_rows)}"
                smp_match["rows"].append(
                    {
                        "row_id": row_id,
                        "section": rec["section"],
                        "title": rec["title"],
                        "preview_file": rec["en_file"],
                        "is_video": rec["is_video"],
                        "series": rec["series"],
                        "en": en_e,
                        "jp": entries.get("jp"),
                        "kr": entries.get("kr"),
                        "cn": entries.get("cn"),
                        "description_check": "match",
                    }
                )
                smp_rows.append(
                    {
                        "section": rec["section"],
                        "series": rec["series"],
                        "title": rec["title"],
                        "description": rec["desc"],
                        "links": links,
                        "preview_file": rec["en_file"],
                        "row_id": row_id,
                    }
                )
            frontiers[rec["series"]] = max(
                frontiers.get(rec["series"], 0), en_post["timestamp_ms"]
            )
        state["last_run_utc"] = run_started
        state["processed_post_ids"] = sorted(new_processed)
        state["series_frontier_ms"] = frontiers
        state["stale_reported"] = sorted(stale_reported)
        state["sticker_reported"] = sorted(sticker_reported)
        tracker_run = {
            "started": run_started,
            "dry_run": DRY,
            "processed": [r["title"] for r in REPORT["processed"]],
            "late_counterparts": len(REPORT["late_counterparts"]),
            "exceptions": len(REPORT["exceptions"]),
            "oddballs": len(REPORT["oddballs"]),
            "sticker_heads_up": len(REPORT["sticker_heads_up"]),
        }
    REPORT["run"] = {
        "started": run_started,
        "dry_run": DRY,
        "finished": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    checkpoint["tracker_report.json"] = REPORT
    if DRY:
        save_records(checkpoint)
    else:
        save_tracker_checkpoint(
            checkpoint, state, {**tracker_run, "finished": REPORT["run"]["finished"]}
        )
    # Video pass runs after the checkpoint so its anchors read the
    # pools this run just saved; its state rides the run commit.
    # Dry runs plan the pass without applying, so planned video
    # edits and exceptions show before approval
    try:
        run_video_pass(apply=not DRY)
    except Exception as exc:
        exception("videos", f"video pass failed: {exc}")
    log(
        f"=== tracker run end: {len(REPORT['processed'])} posts "
        f"processed, {len(REPORT['late_counterparts'])} late "
        f"counterparts, {len(REPORT['exceptions'])} exceptions, "
        f"{len(REPORT['oddballs'])} oddballs, "
        f"{len(REPORT['sticker_heads_up'])} sticker heads-ups ==="
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
