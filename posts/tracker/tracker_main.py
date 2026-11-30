"""Stella Sora social-media-post DAILY TRACKER (single entry point).

One pass:
  1. Fetch what's new from all three nets -- the pacchi series searches
     (corrected queries; the OPML's JP Odyssey and KR Misti queries are
     broken), a head scan of the three accounts' timelines, and the
     Bilibili CN opus feed -- all INCREMENTAL: page newest-first and
     stop at the first page whose posts are all already stored
     (one-page overlap buffer); the pools are fully backfilled, so no
     search ever pages to exhaustion -- and merge everything into the
     saved pools (the pools are the persistent store; nothing stored
     is ever refetched). Pacchi failures and Bilibili risk codes
     (-412/-352/-799) retry the same request with capped exponential
     backoff (15 s doubling to a 600 s cap, 7 retries); a net that
     exhausts its budget is recorded as an exception and the run
     continues on the other nets.
  2. Diff against the processed-post index (backdate match files +
     post IDs linked on the two wiki pages + tracker state). Series
     posts past their series' processed frontier are processed end to
     end exactly like the backdate: born-compliant uploads named
     "<Series> <Title> <LANG>", "{{Sticker}}" + blank line +
     "== Summary ==" + "Retrieved from <per-language link>" + mirrored
     categories (the source line sits under a == Summary == heading,
     the project format rule of 2026-11-29; language category follows the
     file; videos: heading + source line only, no template; Client
     Observation Report files carry no categories),
     a new row on the right page with the English Description copied
     1:1 verbatim from the EN post body, all available language links,
     then a batched purge.
  3. Exceptions are collected, never forced. Posts matching no series
     are NOT filed (reported as oddballs). New sticker pack posts are
     a heads-up only.

Edit summaries come only from edit-summaries.yaml, loaded fresh.
Idempotent: a second immediate run finds nothing new and changes
nothing. Checkpointed: pools and state are saved after every phase.

Usage: python3 tracker_main.py [--dry-run]
Writes data/tracker_state.json and data/tracker_report.json.
"""
import json, os, re, sys, time
from collections import Counter

os.chdir('.')

from shared import common as posts_common  # noqa: E402
# NOTE: merged shared/common.py already defaults CACHE to <repo>/cache,
# which is ./cache when run from the repo root; the old
# `common.CACHE = './cache'` line was removed — it referenced a bare
# `common` name (imported here as posts_common) and a str would also
# break Path arithmetic in curl_cached.
from shared.common import ACCOUNTS, DATA, PACCHI, PacchiError, curl_cached, load_json, post_url, save_json  # noqa: E402
from shared.common import api_get, load_summaries  # noqa: E402
from posts.odyssey.step2_hunt import parse_items  # noqa: E402
from posts.odyssey import step2_hunt as odyssey_hunt  # noqa: E402
from posts.smp import smp_step2_hunt as smp_hunt  # noqa: E402
from posts.smp import smp_step2b_timeline as timeline_mod  # noqa: E402
from posts.cn import cn_step2_hunt_bilibili as bili  # noqa: E402
from shared.legacy_matcher import (distance, fetch_post_direct, frame_signature,  # noqa: E402
                             image_sig, post_body as smp_body,
                             shifted_gray_distance, signature)
from posts.odyssey.step3_match import post_body as odyssey_body  # noqa: E402
import pywikibot  # noqa: E402

DRY = '--dry-run' in sys.argv
WORK = '.'
LOG_PATH = os.path.join(WORK, 'tracker.log')
WINDOW_MS = 72 * 3600 * 1000
LANGS = ('EN', 'JP', 'KR')
LANG_CAT = {'EN': 'English images', 'JP': 'Japanese images',
            'KR': 'Korean images'}
SERIES_PAGE = {'Stella Odyssey': 'Stella Odyssey'}
SMP_SECTION = {'Trekker Tidbits': 'Official Manga',
               'Nova Manga': 'Official Manga',
               'Nova Doodles': 'Official Manga',
               'Client Observation Report': 'Client Observation Report',
               "Misti's Investigation Journal": "Misti's Investigation Journal"}
PREFIX = {'Trekker Tidbits': 'Trekker Tidbits',
          'Nova Manga': 'Nova Manga',
          'Nova Doodles': 'Nova Doodles',
          'Client Observation Report': 'Client Observation Report',
          "Misti's Investigation Journal": 'Misti Investigation Journal',
          'Stella Odyssey': 'Stella Odyssey'}
# Odyssey EN category set per the pilot's ep-17 ruling (the set carried
# by eps 9, 10, 12-16); the language category swaps per file language.
ODYSSEY_CATS = ['[[Category:Stella Odyssey images]]',
                '[[Category:English images]]']

# Corrected search table (first non-empty query wins). Corrections vs
# the OPML / backdate hunt: JP Odyssey uses the posts' real series name
# (in step2_hunt.QUERIES already), KR Misti leads with the corrected
# query 미스티의 취재 일기 (the OPML's 미스티인 취재 일기 matches little).
TRACKER_SEARCHES = {
    'nova_manga': {'EN': ['Nova Manga'], 'JP': ['4コマ漫画'], 'KR': []},
    'nova_doodles': {'EN': ['Nova Doodles'], 'JP': ['ゆるソラ★'],
                     'KR': ['노바 낙서장']},
    'misti': {'EN': ["Misti's Investigation Journal"],
              'JP': ['ミスティの調査日記'],
              'KR': ['미스티의 취재 일기', '미스티 취재 일기', '취재 일기']},
    'trekker_tidbits': {'EN': ['Trekker Tidbits'], 'JP': ['紹介漫画'],
                        'KR': ['여행가 낙서장']},
    'client_observation': {'EN': ['Client Observation Report'],
                           'JP': [], 'KR': []},
    'nova_combined_kr': {'KR': ['노바 낙서장']},
    'stickers': {'EN': ['Stella Sora Stickers Pack'], 'JP': ['スタンプ'],
                 'KR': ['이모티콘']},
}

_log_fh = open(LOG_PATH, 'a', encoding='utf-8')
REPORT = {'fetched': {}, 'processed': [], 'exceptions': [],
          'oddballs': [], 'sticker_heads_up': [], 'late_counterparts': [],
          'stale_unprocessed': [], 'verification': []}


def log(msg):
    line = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()) + ' ' + msg
    print(line, flush=True)
    _log_fh.write(line + '\n')
    _log_fh.flush()


def exception(kind, detail, **kw):
    e = {'kind': kind, 'detail': detail}
    e.update(kw)
    REPORT['exceptions'].append(e)
    log(f'EXCEPTION {kind}: {detail}')


# ------------------------------------------------------------------ pools
def load_pool_files():
    """Return (search_store, odyssey_store, timelines) raw stores."""
    try:
        search_store = load_json('smp_posts_search.json')
    except FileNotFoundError:
        search_store = {'searches': {}, 'query_report': {}}
    try:
        odyssey_store = load_json('odyssey_posts.json')
    except FileNotFoundError:
        odyssey_store = {lang: [] for lang in LANGS}
    timelines = {}
    for lang in LANGS:
        try:
            timelines[lang] = load_json(f'smp_posts_timeline_{lang}.json')
        except FileNotFoundError:
            timelines[lang] = []
    return search_store, odyssey_store, timelines


def build_pool(search_store, odyssey_store, timelines):
    """Union pool per language, same construction as the backdate
    matcher plus the Odyssey pool and this run's timeline merges."""
    pool = {lang: {} for lang in LANGS}
    for label, per_lang in (search_store.get('searches') or {}).items():
        for lang, posts in per_lang.items():
            for p in posts:
                pool[lang][p['id']] = p
    for lang in LANGS:
        extra = [timelines[lang]]
        for name in (f'smp_posts_windows_{lang}.json',
                     f'smp_posts_extra_{lang}.json'):
            try:
                d = load_json(name)
                extra.append(d['posts'] if isinstance(d, dict) else d)
            except FileNotFoundError:
                pass
        for posts in extra:
            for p in posts:
                pool[lang][p['id']] = p
        for p in odyssey_store.get(lang, []):
            pool[lang][p['id']] = p
    return {lang: sorted(d.values(), key=lambda p: p['timestamp_ms'])
            for lang, d in pool.items()}


def merge_posts(existing, fetched):
    """Union by post ID (fetched record wins); returns (merged, new_ids)."""
    by_id = {p['id']: p for p in existing}
    new_ids = []
    for p in fetched:
        if p['id'] not in by_id:
            new_ids.append(p['id'])
        by_id[p['id']] = p
    return sorted(by_id.values(), key=lambda p: p['timestamp_ms']), new_ids


# ------------------------------------------------------------------ fetch
# Pacchi outage latch: the first PacchiError of the run is recorded as
# an exception and every later Pacchi fetch short-circuits to '' (the
# callers treat that as an empty page and stop paging), so a Pacchi
# outage costs one backoff budget per run, not one per search.
_PACCHI_DOWN = [False]

# Bilibili budget for the CN poll: same 15 s -> 600 s capped doubling
# as Pacchi (7 retries, at most 1545 s of waiting per request).
CN_BACKOFF_RETRIES = 7


def _fetch_page(fetch_fn, url, net):
    """One Pacchi page fetch through the outage latch."""
    if _PACCHI_DOWN[0]:
        return ''
    try:
        return fetch_fn(url)
    except PacchiError as ex:
        _PACCHI_DOWN[0] = True
        exception('pacchi_unavailable',
                  f'{net}: pacchi backoff budget exhausted; pacchi net '
                  f'skipped for the rest of this run ({ex})')
        return ''


def hunt_incremental(lang, query, known_ids):
    """One pacchi search, INCREMENTAL: page newest-first and stop
    after the first page whose items are all already in known_ids
    (that page is the one-page overlap buffer and is still merged).
    The pools are fully backfilled, so anything older than the first
    all-known page is already stored; this never pages to exhaustion.
    Returns (posts, pages_fetched)."""
    import html as html_mod
    import urllib.parse
    account = ACCOUNTS[lang]
    q = urllib.parse.urlencode({'f': 'tweets', 'q': query})
    url = f'{PACCHI}/{account}/search?{q}'
    seen, posts = set(), []
    pages = 0
    for page_no in range(1, 21):  # runaway guard only; stop rule rules
        raw = _fetch_page(smp_hunt.fetch_page, url, 'search')
        pages += 1
        items = parse_items(raw, account)
        fresh = [p for p in items if p['id'] not in known_ids]
        for p in items:
            if p['id'] not in seen:
                seen.add(p['id'])
                posts.append(p)
        log(f'  search {lang} q={query!r} page {page_no}: '
            f'{len(items)} items, {len(fresh)} new to pool')
        if not items or not fresh:
            break
        m = re.search(r'<div class="show-more"><a href="([^"]+)">', raw)
        if not m:
            break
        url = urllib.parse.urljoin(url, html_mod.unescape(m.group(1)))
        time.sleep(1)
    posts.sort(key=lambda p: p['timestamp_ms'])
    return posts, pages


def fetch_searches(search_store, odyssey_store, timelines):
    """Net (a): series searches with corrected queries, INCREMENTAL —
    each search pages newest-first and stops at the first page whose
    posts are all already in the stored pools (one-page overlap
    buffer), exactly like the timeline head scan. Merges into the
    stores and saves them. Returns newly seen post IDs."""
    known = {lang: {p['id'] for p in timelines[lang]} for lang in LANGS}
    for per_lang in (search_store.get('searches') or {}).values():
        for lang, posts in per_lang.items():
            known[lang].update(p['id'] for p in posts)
    for lang in LANGS:
        known[lang].update(p['id'] for p in odyssey_store.get(lang, []))
    new_ids = set()
    pages_total = 0
    # Odyssey (its own store + query table)
    for lang in LANGS:
        posts, pages = hunt_incremental(lang, odyssey_hunt.QUERIES[lang],
                                        known[lang])
        pages_total += pages
        merged, fresh = merge_posts(odyssey_store.get(lang, []), posts)
        odyssey_store[lang] = merged
        known[lang].update(p['id'] for p in posts)
        new_ids.update(fresh)
        log(f'fetch odyssey search {lang}: {len(posts)} found in '
            f'{pages} page(s), {len(fresh)} new to pool')
    save_json('odyssey_posts.json', odyssey_store)
    # SMP series + stickers
    searches = search_store.setdefault('searches', {})
    report = search_store.setdefault('query_report', {})
    for label, per_lang in TRACKER_SEARCHES.items():
        searches.setdefault(label, {})
        for lang, queries in per_lang.items():
            got = []
            for query in queries:
                got, pages = hunt_incremental(lang, query, known[lang])
                pages_total += pages
                report[f'{label}/{lang}/{query}'] = len(got)
                if got:
                    break
            merged, fresh = merge_posts(searches[label].get(lang, []), got)
            searches[label][lang] = merged
            known[lang].update(p['id'] for p in got)
            new_ids.update(fresh)
            log(f'fetch search {label} {lang}: {len(got)} found, '
                f'{len(fresh)} new to pool')
        save_json('smp_posts_search.json', search_store)
    REPORT['fetched']['search_mode'] = 'incremental'
    REPORT['fetched']['search_pages'] = pages_total
    log(f'fetch searches complete: {pages_total} page(s) total '
        f'(incremental)')
    return new_ids


def fetch_timeline_heads(timelines):
    """Net (b): page each account's profile from the head until a page
    is entirely known (reconnected with the stored timeline). Merges
    and saves per account. The saved .cursor files (backfill resume
    points for older pages) are left untouched."""
    new_ids = set()
    for lang in LANGS:
        account = ACCOUNTS[lang]
        known = {p['id'] for p in timelines[lang]}
        url = f'{PACCHI}/{account}'
        fresh_all = []
        import html as html_mod
        for page_no in range(1, 16):
            raw = _fetch_page(timeline_mod.fetch_page, url, 'timeline')
            items = parse_items(raw, account)
            fresh = [p for p in items if p['id'] not in known]
            fresh_all.extend(fresh)
            log(f'fetch timeline head {lang} page {page_no}: '
                f'{len(items)} items, {len(fresh)} new')
            if not items or not fresh:
                break
            m = re.search(r'<div class="show-more"><a href="([^"]+)">', raw)
            if not m:
                break
            import urllib.parse
            url = urllib.parse.urljoin(url, html_mod.unescape(m.group(1)))
            time.sleep(1)
        if fresh_all:
            merged, fresh = merge_posts(timelines[lang], fresh_all)
            timelines[lang] = merged
            new_ids.update(fresh)
            save_json(f'smp_posts_timeline_{lang}.json', timelines[lang])
    return new_ids


def fetch_cn_incremental(out_name='cn_posts_bilibili.json', meta_name=None):
    """Net (c): the Bilibili CN opus feed, INCREMENTAL like the other
    nets -- page newest-first and stop after the first page whose
    posts are all already in the CN pool (the pool is backfilled, so
    anything older is already stored). One detail call per new post;
    records land in data/cn_posts_bilibili.json in the same shape as
    the X pools, so the CN matching/filing path consumes them exactly
    like the backdate pool. Risk / rate codes (-412/-352/-799) retry
    with the bounded backoff (CN_BACKOFF_RETRIES); a net that stays
    blocked is exceptioned and the run continues. 图文 only: video
    posts are not covered by this route (see BILIBILI_CN.md).
    Returns the set of new CN post IDs."""
    from datetime import datetime, timezone
    meta_name = meta_name or bili.meta_name_for(out_name)
    known, meta = bili.load_existing(out_name, meta_name)
    if not meta.get('backfill_complete'):
        exception('cn_poll_skipped',
                  'CN pool backfill is not complete; the tracker poll '
                  'only runs on a backfilled pool')
        return set()
    known_at_start = set(known)
    new_ids = set()
    blocked_details = 0

    def checkpoint():
        recs = sorted(known.values(), key=lambda p: p['timestamp_ms'])
        save_json(out_name, {'CN': recs})
        save_json(meta_name, {
            'mid': bili.MID,
            'account': bili.ACCOUNT,
            'fetched_at': datetime.now(timezone.utc).strftime(
                '%Y-%m-%dT%H:%M:%SZ'),
            'backfill_complete': True,
            'feed_offset_cursor': None,
            'count': len(recs),
        })

    offset = None
    for page_no in range(1, 21):  # runaway guard only; stop rule rules
        try:
            items, offset, has_more = bili.fetch_feed_page(
                offset, max_retries=CN_BACKOFF_RETRIES)
        except bili.BiliBlocked as ex:
            exception('cn_fetch_blocked', f'CN feed page {page_no}: {ex}')
            break
        except bili.BiliAbort as ex:
            exception('cn_fetch_failed', f'CN feed page {page_no}: {ex}')
            break
        page_ids = [str(it['opus_id']) for it in items]
        for it in items:
            pid = str(it['opus_id'])
            if pid in known:
                continue
            try:
                pub_ts, images = bili.fetch_detail(
                    pid, max_retries=CN_BACKOFF_RETRIES)
            except bili.BiliBlocked as ex:
                blocked_details += 1
                exception('cn_detail_blocked', f'CN post {pid}: {ex}')
                if blocked_details >= 2:
                    break
                continue
            except bili.DetailFailed as ex:
                exception('cn_detail_failed', f'CN post {pid}: {ex}')
                continue
            known[pid] = bili.build_record(it, pub_ts, images)
            new_ids.add(pid)
        log(f'fetch CN page {page_no}: {len(items)} items, '
            f'{len(new_ids)} new to pool so far')
        if new_ids:
            checkpoint()
        if blocked_details >= 2:
            log('CN poll aborted: repeated blocked detail calls')
            break
        if not items or not has_more:
            break
        if page_ids and all(p in known_at_start for p in page_ids):
            log('fetch CN: page of only known ids -- incremental stop')
            break
    REPORT['fetched']['cn_new_post_ids'] = sorted(new_ids)
    log(f'fetch CN complete: {len(new_ids)} new post(s)')
    return new_ids


# ------------------------------------------------------------------ index
def live_wikitext(title):
    r = api_get({'action': 'query', 'prop': 'revisions', 'titles': title,
                 'rvprop': 'content', 'rvslots': 'main', 'rvlimit': '1'})
    page = r['query']['pages'][0]
    if 'revisions' not in page:
        return None
    return page['revisions'][0]['slots']['main']['content']


def build_index(pool):
    """Processed-post index: backdate match records + post IDs linked
    on the two live wiki pages + tracker state. Also per-series EN
    frontier timestamps and the processed EN records (for late
    counterpart matching)."""
    processed = set()
    en_records = {}   # en post_id -> {'series', 'timestamp_ms', 'image_url', 'row_ref'}
    frontiers = {}
    try:
        state = load_json('tracker_state.json')
        processed.update(state.get('processed_post_ids', []))
    except FileNotFoundError:
        state = {}
    smp_match = load_json('smp_match.json')
    for r in smp_match['rows']:
        for k in ('en', 'jp', 'kr'):
            e = r.get(k) or {}
            if e.get('post_id'):
                processed.add(e['post_id'])
        en = r.get('en') or {}
        if en.get('post_id'):
            series = r.get('series')
            en_records[en['post_id']] = {
                'series': series, 'timestamp_ms': en['timestamp_ms'],
                'image_url': en.get('image_url'),
                'video_url': (en.get('videos') or [None])[0],
                'is_video': bool(r.get('is_video')),
                'row_id': r['row_id'], 'preview_file': r['preview_file'],
                'links': {}}
            if series:
                frontiers[series] = max(frontiers.get(series, 0),
                                        en['timestamp_ms'])
    ody_match = load_json('odyssey_match.json')
    for r in ody_match['rows']:
        for k in ('en', 'jp', 'kr'):
            e = r.get(k) or {}
            if e.get('post_id'):
                processed.add(e['post_id'])
        en = r.get('en') or {}
        if en.get('post_id'):
            en_records[en['post_id']] = {
                'series': 'Stella Odyssey',
                'timestamp_ms': en['timestamp_ms'],
                'image_url': en.get('image_url'),
                'video_url': None, 'is_video': False,
                'row_id': 'ep' + str(r.get('episode')),
                'preview_file': r['preview_file'], 'links': {}}
            frontiers['Stella Odyssey'] = max(
                frontiers.get('Stella Odyssey', 0), en['timestamp_ms'])
    # live page links (authoritative for what's on the wiki)
    page_texts = {}
    for page in ('Social Media Posts', 'Stella Odyssey'):
        text = live_wikitext(page)
        page_texts[page] = text
        for pid in re.findall(r'status/(\d+)', text or ''):
            processed.add(pid)
    return processed, en_records, frontiers, state, page_texts


# ------------------------------------------------------------- classify
def classify_post(p, lang):
    """Series for a post, from its own series naming/headers. Returns a
    series name, 'STICKERS', 'Nova (KR)' (KR combined Nova brand, sub-
    series resolved at cluster time), or None."""
    t = p.get('text') or ''
    lines = t.split('\n')
    first = lines[0] if lines else ''
    head2 = '\n'.join(lines[:2])
    if lang == 'EN':
        if 'Stella Odyssey' in head2 and re.search(r'Episode\s+\d+\s*:', t):
            return 'Stella Odyssey'
        if 'Stickers Pack' in head2 or 'Sticker Pack' in head2:
            return 'STICKERS'
        if 'Trekker Tidbits' in head2:
            return 'Trekker Tidbits'
        if "Misti's Investigation Journal" in head2:
            return "Misti's Investigation Journal"
        if 'Client Observation Report' in first or \
                '#ClientObservationReport' in t:
            return 'Client Observation Report'
        if 'Nova Manga' in first or first.strip() == '🌟Comic🌟':
            return 'Nova Manga'
        if re.search(r'Nova Doodles\s*[丨|]', first) or \
                first.startswith('✧Nova Doodles'):
            return 'Nova Doodles'
    elif lang == 'JP':
        if 'ステラぱれーど' in t:
            return 'Stella Odyssey'
        if 'ミスティの調査日記' in t:
            return "Misti's Investigation Journal"
        if re.search(r'スタンプ第\d+弾', t):
            return 'STICKERS'
        if '4コマ漫画' in '\n'.join(lines[:4]):
            return 'Nova Manga'
        if 'ゆるソラ' in first:
            return 'Nova Doodles'
        if '紹介漫画' in first:
            return 'Trekker Tidbits'
    elif lang == 'KR':
        if '스텔라 퍼레이드' in t:
            return 'Stella Odyssey'
        if '미스티의 취재 일기' in t or '미스티 취재 일기' in t:
            return "Misti's Investigation Journal"
        if '[여행가 낙서장]' in first:
            return 'Trekker Tidbits'
        if '관찰 보고서' in first:
            return 'Client Observation Report'
        if '이모티콘' in t and ('팩' in t or '버전 등장' in t):
            return 'STICKERS'
        if '노바 낙서장' in t:
            return 'Nova (KR)'
    return None


def extract_title(series, text):
    """(episode_or_None, table title) from the EN post's header."""
    lines = (text or '').split('\n')
    first = lines[0] if lines else ''
    if series == 'Stella Odyssey':
        m = re.search(r'Episode\s+(\d+)\s*:\s*(.+)', text or '')
        if m:
            return m.group(1), m.group(2).strip()
        return None, None
    if series == 'Trekker Tidbits':
        m = re.search(r'Trekker Tidbits\s*[丨|]\s*(.+)', first)
        return None, (m.group(1).strip() if m else None)
    if series == 'Nova Manga':
        m = re.search(r'Nova Manga\s*\|\s*(.+?)\s*🌟?\s*$', first)
        if m:
            return None, m.group(1).strip()
        if first.strip() == '🌟Comic🌟':
            for ln in lines[1:]:
                if ln.strip():
                    return None, ln.strip()
        return None, None
    if series == 'Nova Doodles':
        m = re.search(r'Nova Doodles\s*[丨|]\s*(.+)', first)
        return None, (m.group(1).strip() if m else None)
    if series == 'Client Observation Report':
        m = re.search(r'Client Observation Report:\s*(.+?)\s*📝?\s*$', first)
        return None, (m.group(1).strip() if m else None)
    if series == "Misti's Investigation Journal":
        m = re.search(r'Investigation Journal:\s*(.+?)\s*$', first)
        return None, (m.group(1).strip() if m else None)
    return None, None


def file_title(title):
    """Wiki file-name form of a title, per the pages' own convention
    ('?' and '…' dropped, trailing dots dropped, '!' and ',' kept)."""
    t = (title or '').replace('?', '').replace('…', '')
    t = re.sub(r'[#<>\[\]|{}]', '', t)
    t = re.sub(r'\s+', ' ', t).strip().rstrip('.').strip()
    return t


# ------------------------------------------------------------- matching
def _img_path(url):
    return curl_cached(url, 'img_' + url.split('/')[-1].split('?')[0])


def score_vs_en(post, en_sig, en_img_path, is_video, en_frame_sig,
                en_video_path):
    """(distance, image_index or video_url) of a candidate against the
    EN post's primary image / video frame; (None, None) if unusable.
    Mirrors the backdate matcher's score_candidate."""
    if is_video:
        if not post.get('videos'):
            ep = fetch_post_direct(post['account'], post['id'])
            if ep['videos']:
                post['videos'] = ep['videos']
                post['images'] = ep['images']
                post['text'] = ep['text']
        if not post.get('videos'):
            return None, None
        vp = curl_cached(post['videos'][0],
                         'vid_' + post['videos'][0].split('/')[-1]
                         .split('?')[0])
        return (distance(en_frame_sig,
                         frame_signature(vp, 'cand_' + post['id'])),
                post['videos'][0])
    if not post.get('images'):
        return None, None
    dists = [distance(en_sig, image_sig(u)) for u in post['images']]
    bi = min(range(len(dists)), key=lambda i: dists[i])
    return dists[bi], bi


def match_counterpart(en_post, lang, pool_list, is_video, en_sig,
                      en_img_path, en_frame_sig):
    """Backdate acceptance rules: best <= 20 with margin >= 3 -> high;
    <= 30 -> medium; > 30 falls to the simultaneity rescue (<= 3 h,
    best <= 45, margin >= 8, shifted-grayscale <= 38) -> high; else
    unmatched. Returns (entry_dict, consumed_post_id_or_None)."""
    cands = []
    for p in pool_list:
        if abs(p['timestamp_ms'] - en_post['timestamp_ms']) > WINDOW_MS:
            continue
        d, extra = score_vs_en(p, en_sig, en_img_path, is_video,
                               en_frame_sig, None)
        if d is not None:
            cands.append({'post': p, 'distance': d, 'extra': extra,
                          'delta_s': round((p['timestamp_ms']
                                            - en_post['timestamp_ms'])
                                           / 1000)})
    cands.sort(key=lambda c: c['distance'])
    cand_recs = [{'post_id': c['post']['id'], 'distance': c['distance'],
                  'delta_seconds': c['delta_s']} for c in cands[:3]]
    if not cands:
        return ({'post_id': None, 'confidence': 'missing',
                 'candidates': cand_recs}, None)
    best = cands[0]
    second = cands[1]['distance'] if len(cands) > 1 else None
    margin = (second - best['distance']) if second is not None else None
    chosen, conf, how, rescue_sd = None, None, None, None
    if best['distance'] > 30:
        if (not is_video and en_img_path is not None
                and abs(best['delta_s']) <= 10800
                and best['distance'] <= 45
                and (second is None or second >= best['distance'] + 8)):
            sd = min(shifted_gray_distance(
                en_img_path, _img_path(u)) for u in best['post']['images'])
            if sd <= 38:
                chosen, conf, how = (best['post'], 'high',
                                     'simultaneity rescue '
                                     '(geometry-tolerant image check)')
                rescue_sd = sd
        if chosen is None:
            return ({'post_id': None, 'confidence': 'rejected',
                     'candidates': cand_recs,
                     'detail': f"best {lang} candidate "
                               f"{best['post']['id']} distance "
                               f"{best['distance']} (> 30)"}, None)
    elif margin is not None and margin < 3 and best['distance'] > 20:
        return ({'post_id': None, 'confidence': 'ambiguous',
                 'candidates': cand_recs,
                 'detail': f'{lang} match ambiguous: best '
                           f"{best['post']['id']} distance "
                           f"{best['distance']}, margin {margin}"}, None)
    elif best['distance'] <= 20 and (margin is None or margin >= 3):
        chosen, conf, how = best['post'], 'high', 'pool match'
    else:
        chosen, conf, how = best['post'], 'medium', 'pool match'
    entry = {'post_id': chosen['id'],
             'url': post_url(ACCOUNTS[lang], chosen['id']),
             'date_utc': chosen['date_utc'],
             'timestamp_ms': chosen['timestamp_ms'],
             'text': chosen['text'], 'images': chosen['images'],
             'videos': chosen['videos'], 'confidence': conf, 'how': how,
             'candidates': cand_recs, 'distance': best['distance']}
    if rescue_sd is not None:
        entry['shifted_distance'] = rescue_sd
    if is_video:
        entry['video_url'] = best['extra']
    else:
        entry['image_index'] = best['extra']
        entry['image_url'] = chosen['images'][best['extra']]
    return entry, chosen['id']


# ---------------------------------------------------- sibling categories
def cat_lines(text):
    return [ln.strip() for ln in (text or '').split('\n')
            if ln.strip().startswith('[[Category:')]


def swap_cats(cats, lang):
    out = []
    for c in cats:
        inner = c[len('[[Category:'):-2] if c.endswith(']]') else c
        if inner in LANG_CAT.values():
            out.append(f'[[Category:{LANG_CAT[lang]}]]')
        else:
            out.append(c)
    return out


def sibling_categories():
    """Mode category set per SMP series from the LIVE texts of the
    series' current EN files (post-backdate names from smp_plan's
    renames check). COR has none by design."""
    plan = load_json('smp_plan.json')
    match = load_json('smp_match.json')
    series_of_row = {r['row_id']: r.get('series') for r in match['rows']}
    targets = {}
    for rc in plan['renames_check']:
        s = series_of_row.get(rc['row_id'])
        if s:
            targets.setdefault(s, []).append(rc['target'])
    modes = {}
    for series, names in targets.items():
        texts = {}
        for i in range(0, len(names), 50):
            chunk = names[i:i + 50]
            r = api_get({'action': 'query', 'prop': 'revisions',
                         'titles': '|'.join('File:' + n for n in chunk),
                         'rvprop': 'content', 'rvslots': 'main'})
            for page in r['query']['pages']:
                if 'revisions' in page:
                    texts[page['title']] = \
                        page['revisions'][0]['slots']['main']['content']
        counter = Counter()
        for n in names:
            cats = cat_lines(texts.get('File:' + n.replace(' ', '_'))
                             or texts.get('File:' + n) or '')
            if cats:
                counter[tuple(cats)] += 1
        modes[series] = list(counter.most_common(1)[0][0]) if counter else []
        log(f'sibling categories {series}: {modes[series]}')
    modes['Client Observation Report'] = []
    return modes


def build_file_text(is_video, retrieved_url, cats):
    # the project all-posts format rule (2026-11-29): the "Retrieved from"
    # line sits under a == Summary == heading.
    lines = []
    if not is_video:
        lines.append('{{Sticker}}')
        lines.append('')
    lines.append('== Summary ==')
    lines.append(f'Retrieved from {retrieved_url}')
    lines.extend(cats)
    return '\n'.join(lines)


# --------------------------------------------------------- row building
def split_last_row(text):
    """(prefix_upto_last_row_start, last_row_block, tail) where tail is
    the closing '|}' line; the block is the table's final row."""
    idx = text.rfind('\n|}')
    if idx < 0:
        return None, None, None
    head, tail = text[:idx], text[idx + 1:]
    start = head.rfind('\n|-')
    if start < 0:
        return None, None, None
    return head[:start + 1], head[start + 1:], tail


def links_line_in(block_lines):
    for i, ln in enumerate(block_lines):
        if 'status/' in ln and ln.startswith('|'):
            return i
    return None


def build_odyssey_block(template, episode, title, desc, links, en_file):
    lines = template.split('\n')
    li = links_line_in(lines)
    out = ['|-', '|' + str(episode), '|' + title, '|']
    out += desc.split('\n')
    out.append('|' + ''.join(f'[{links[l]} {l}]'
                             for l in LANGS if l in links))
    out.append(f'|[[File:{en_file}|center|frameless|74x74px]]')
    assert li is not None
    return '\n'.join(out)


def build_smp_block(template, title, desc, links, en_file, is_video):
    lines = template.split('\n')
    li = links_line_in(lines)
    assert li is not None
    desc_first = lines[2] if len(lines) > 2 else '|'
    out = ['|-', '|' + title]
    if desc_first == '|':
        out.append('|')
        out += desc.split('\n')
    else:
        dl = desc.split('\n')
        out.append('|' + dl[0])
        out += dl[1:]
    out.append('|' + ' '.join(f'[{links[l]} {l}]'
                              for l in LANGS if l in links))
    suffix = '|gif' if is_video else ''
    out.append(f'|[[File:{en_file}|center|frameless|74x74px{suffix}]]')
    return '\n'.join(out)


def section_span(text, section):
    m = re.search(r'^==\s*' + re.escape(section) + r'\s*==\s*$', text,
                  flags=re.M)
    if not m:
        return None
    nxt = re.search(r'^==[^=].*==\s*$', text[m.end():], flags=re.M)
    end = m.end() + nxt.start() if nxt else len(text)
    return m.start(), end


# ------------------------------------------- page row helpers (fills)
# Copied from smp_step5_apply.py (the backdate's verified row surgery).
def is_link_line(line):
    return line == '|' or line.startswith('|[') or line.startswith('[')


def find_row_block(lines, preview):
    hits = [i for i, ln in enumerate(lines) if ('[[File:' + preview) in ln]
    if len(hits) != 1:
        return None, None
    i = hits[0]
    j = i - 1
    if j >= 0 and lines[j] == '' and j - 1 >= 0 \
            and is_link_line(lines[j - 1]):
        j -= 1
    while j >= 0 and is_link_line(lines[j]):
        j -= 1
    block = lines[j + 1:i]
    if not block or not block[0].startswith('|') or len(block) > 7:
        return None, None
    return j + 1, i


def block_links(block):
    links = {}
    text = '\n'.join(block)
    for url, label in re.findall(r'\[(https?://[^\s\]]+)(?:\s+([^\]]+))?\]',
                                 text):
        label = (label or '').strip()
        if label in ('EN', 'JP', 'KR', 'CN'):
            links[label] = url
        elif 'bilibili.com' in url:
            links['CN'] = url
    return links


def rebuild_block(block, links):
    order = ['EN', 'JP', 'KR', 'CN']
    items = [f'[{links[l]} {l}]' for l in order if l in links]
    trailing_blank = bool(block) and block[-1] == ''
    core = block[:-1] if trailing_blank else block
    if len(core) == 1 or core[0].startswith('|['):
        out = ['|' + ' '.join(items)]
    else:
        for ln in core[1:]:
            if not (ln.startswith('[') and ln.endswith(']')):
                return None
        if core[0] not in ('|',):
            return None
        out = ['|'] + items
    return out + ([''] if trailing_blank else [])


# ---------------------------------------------------------------- apply
class Applier:
    def __init__(self, summaries):
        self.summaries = summaries
        self.site = None
        self.touched = []
        if not DRY:
            self.site = pywikibot.Site('en', 'stellasora')
            self.site.login()

    def upload(self, name, source_url, text):
        """Born-compliant upload; returns status string. A file that
        already exists with the same content but a missing/empty page
        (the fileexists-no-change race) gets its page text written
        instead, under post_add_template_and_source -- the backdate's
        standardize path for pre-existing files."""
        tag = f'upload {name}'
        live = live_text('File:' + name)
        if live == text:
            log('SKIP already-done ' + tag)
            return 'already'
        if live:
            exception('upload_conflict',
                      f'{name} exists with unexpected text; not touching')
            return 'problem'
        if file_exists(name):
            return self._write_file_text(name, text)
        if DRY:
            log('DRY would ' + tag)
            return 'would-upload'
        if 'post_upload' not in self.summaries:
            exception('missing_summary',
                      f'post_upload missing; upload of {name} stopped')
            return 'problem'
        try:
            path = curl_cached(source_url, name)
            if os.path.getsize(path) == 0:
                raise RuntimeError('empty download')
            page = pywikibot.FilePage(self.site, name)
            page.upload(path, comment=self.summaries['post_upload'],
                        text=text, ignore_warnings=True)
            log('DONE ' + tag)
            self.touched.append('File:' + name)
            return 'uploaded'
        except Exception as ex:
            if 'fileexists-no-change' in str(ex) and file_exists(name):
                log('NOTE ' + tag + ': file content already present '
                    '(duplicate-completion race); writing page text')
                return self._write_file_text(name, text)
            exception('upload_failed', f'{name}: {ex!r}')
            return 'problem'

    def _write_file_text(self, name, text):
        tag = f'standardize {name}'
        if DRY:
            log('DRY would ' + tag)
            return 'would-standardize'
        if 'post_add_template_and_source' not in self.summaries:
            exception('missing_summary',
                      'post_add_template_and_source missing; '
                      f'{tag} stopped')
            return 'problem'
        try:
            page = pywikibot.FilePage(self.site, name)
            page.text = text
            page.save(summary=self.summaries[
                'post_add_template_and_source'])
            log('DONE ' + tag)
            self.touched.append('File:' + name)
            return 'standardized'
        except Exception as ex:
            exception('edit_failed', f'{tag}: {ex!r}')
            return 'problem'

    def save_page(self, title, new_text, base_text, summary_key, tag):
        if 'page_add_post' not in self.summaries and \
                summary_key == 'page_add_post':
            exception('missing_summary',
                      f'page_add_post missing; {tag} stopped')
            return False
        if summary_key not in self.summaries:
            exception('missing_summary',
                      f'{summary_key} missing; {tag} stopped')
            return False
        if DRY:
            log('DRY would edit page ' + tag)
            return True
        try:
            page = pywikibot.Page(self.site, title)
            if page.text != base_text:
                exception('page_changed',
                          f'{title} changed under the run; {tag} aborted')
                return False
            page.text = new_text
            page.save(summary=self.summaries[summary_key])
            log('DONE page edit ' + tag)
            self.touched.append(title)
            return True
        except Exception as ex:
            exception('page_edit_failed', f'{tag}: {ex!r}')
            return False

    def purge(self):
        if DRY or not self.touched:
            return
        titles = list(dict.fromkeys(self.touched))
        try:
            for j in range(0, len(titles), 50):
                req = self.site.simple_request(
                    action='purge', titles='|'.join(titles[j:j + 50]))
                req.submit()
            log(f'purged {len(titles)} titles (batched)')
        except Exception as ex:
            exception('purge_failed', repr(ex))


def live_text(title):
    r = api_get({'action': 'query', 'titles': title, 'prop': 'revisions',
                 'rvprop': 'content', 'rvslots': 'main', 'rvlimit': '1'})
    page = r['query']['pages'][0]
    if 'revisions' not in page:
        return None
    return page['revisions'][0]['slots']['main']['content']


def file_exists(name):
    """True if the file itself is on the wiki (imageinfo present),
    regardless of whether its description page has any revision."""
    r = api_get({'action': 'query', 'titles': 'File:' + name,
                 'prop': 'imageinfo', 'iiprop': 'size'})
    page = r['query']['pages'][0]
    return 'imageinfo' in page


# ------------------------------------------------------------------ main
def en_entry_of(post, image_index=None):
    e = {'post_id': post['id'], 'url': post['url'],
         'source': 'tracker', 'date_utc': post['date_utc'],
         'timestamp_ms': post['timestamp_ms'], 'text': post['text'],
         'images': post['images'], 'videos': post['videos']}
    if image_index is not None and post['images']:
        e['image_index'] = image_index
        e['image_url'] = post['images'][image_index]
        e['distance'] = 0
    return e


def main():
    summaries = load_summaries()
    for key in ('post_upload', 'page_add_post', 'page_add_links'):
        if key not in summaries:
            log(f'NOTE: summary {key} missing from edit-summaries.yaml; '
                f'items needing it will be exceptioned')
    run_started = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
    log(f'=== tracker run start (dry-run={DRY}) ===')

    search_store, odyssey_store, timelines = load_pool_files()
    pool_before = build_pool(search_store, odyssey_store, timelines)
    ids_before = {lang: {p['id'] for p in pool_before[lang]}
                  for lang in LANGS}

    # ---- fetch all three nets (timeline heads first: they carry the
    # genuinely new posts; the incremental series searches and the CN
    # opus poll follow) ------------------------------------------------
    new_ids = set()
    new_ids |= fetch_timeline_heads(timelines)
    new_ids |= fetch_searches(search_store, odyssey_store, timelines)
    cn_new_ids = fetch_cn_incremental()
    REPORT['fetched'] = {'new_post_ids': sorted(new_ids),
                         'count': len(new_ids),
                         'cn_new_post_ids': sorted(cn_new_ids),
                         'cn_count': len(cn_new_ids)}
    log(f'fetch complete: {len(new_ids)} posts new to the pools, '
        f'{len(cn_new_ids)} new to the CN pool')

    pool = build_pool(search_store, odyssey_store, timelines)
    pool_by_id = {lang: {p['id']: p for p in pool[lang]} for lang in LANGS}
    processed, en_records, frontiers, state, page_texts = \
        build_index(pool)
    log(f'index: {len(processed)} processed post ids; '
        f'frontiers: {frontiers}')

    # ---- classify unprocessed posts -----------------------------------
    classified = {lang: {} for lang in LANGS}   # id -> series label
    for lang in LANGS:
        for p in pool[lang]:
            if p['id'] not in processed:
                c = classify_post(p, lang)
                if c:
                    classified[lang][p['id']] = c

    stale_reported = set(state.get('stale_reported', []))
    anchors = []
    for p in pool['EN']:
        c = classified['EN'].get(p['id'])
        if not c or c == 'STICKERS':
            continue
        if p['timestamp_ms'] > frontiers.get(c, 0):
            anchors.append(p)
        elif p['id'] not in stale_reported:
            REPORT['stale_unprocessed'].append(
                {'series': c, 'id': p['id'], 'date': p['date_utc'],
                 'url': p['url'],
                 'text_head': (p['text'] or '')[:100]})
            stale_reported.add(p['id'])
    anchors.sort(key=lambda p: p['timestamp_ms'])
    log(f'anchors (new EN series posts): {len(anchors)}')

    # oddballs + sticker heads-ups: only posts newly fetched this run
    for lang in LANGS:
        for pid in sorted(new_ids):
            p = pool_by_id[lang].get(pid)
            if p is None:
                continue
            c = classified[lang].get(pid)
            item = {'lang': lang, 'id': pid, 'date': p['date_utc'],
                    'url': p['url'],
                    'text_head': (p['text'] or '')[:120]}
            if c == 'STICKERS':
                REPORT['sticker_heads_up'].append(item)
            elif c is None and pid not in processed:
                REPORT['oddballs'].append(item)

    # ---- sibling categories (live) if any SMP work is possible --------
    sib_cats = {}
    if any(classified['EN'].get(p['id']) != 'Stella Odyssey'
           for p in anchors):
        sib_cats = sibling_categories()

    applier = Applier(summaries)
    consumed = set()          # JP/KR ids used by processed anchors
    anchor_matched_ids = set()  # JP/KR ids matched to ANY anchor tried
    done_anchors = []         # fully processed anchor records
    page_blocks = {}          # (page, section) -> [block strings]
    templates = {}            # (page, section) -> template block

    def get_template(page, section):
        key = (page, section)
        if key not in templates:
            text = page_texts[page]
            if section:
                span = section_span(text, section)
                sub = text[span[0]:span[1]]
            else:
                sub = text
            _, block, _ = split_last_row(sub)
            templates[key] = block
        return templates[key]

    for en_post in anchors:
        series = classified['EN'][en_post['id']]
        tag = f"{series} EN {en_post['id']}"
        is_video = bool(en_post['videos']) and not en_post['images']
        if not en_post['images'] and not en_post['videos']:
            exception('no_media', f'{tag}: post has no image or video')
            continue
        # reference signatures from the EN post itself
        en_sig = en_img_path = en_frame_sig = None
        if is_video:
            vp = curl_cached(en_post['videos'][0],
                             'vid_' + en_post['videos'][0].split('/')[-1]
                             .split('?')[0])
            en_frame_sig = frame_signature(vp, 'anchor_' + en_post['id'])
        else:
            en_img_path = _img_path(en_post['images'][0])
            en_sig = signature(en_img_path)
        matched = {}
        for lang in ('JP', 'KR'):
            entry, used = match_counterpart(en_post, lang, pool[lang],
                                            is_video, en_sig, en_img_path,
                                            en_frame_sig)
            matched[lang] = entry
            if used:
                consumed.add(used)
                anchor_matched_ids.add(used)
            if entry['post_id'] is None:
                exception('unmatched_counterpart',
                          f"{tag}: {lang} counterpart "
                          f"{entry['confidence']} — "
                          f"{entry.get('detail', 'no candidate in pool')}",
                          series=series, en_post=en_post['id'], lang=lang)
        # sub-series resolution for the 🌟Comic🌟 header form
        first_line = (en_post['text'] or '').split('\n')[0].strip()
        if series == 'Nova Manga' and first_line == '🌟Comic🌟':
            jp_text = matched['JP'].get('text') or ''
            if '4コマ漫画' in '\n'.join(jp_text.split('\n')[:4]):
                pass  # confirmed Nova Manga
            elif 'ゆるソラ' in (jp_text.split('\n')[0] if jp_text else ''):
                series = 'Nova Doodles'
            else:
                exception('ambiguous_series',
                          f'{tag}: 🌟Comic🌟 header and no JP evidence '
                          f'to separate Nova Manga from Nova Doodles')
                continue
        episode, title = extract_title(series, en_post['text'])
        if not title:
            exception('title', f'{tag}: could not extract a title from '
                               f'the EN post header')
            continue
        ftitle = file_title(title)
        if not ftitle:
            exception('title', f'{tag}: title {title!r} sanitizes to '
                               f'nothing')
            continue
        desc = (odyssey_body(en_post['text']) if series == 'Stella Odyssey'
                else smp_body(en_post['text']))
        if series == 'Stella Odyssey':
            base_cats = ODYSSEY_CATS
        elif series == 'Client Observation Report':
            base_cats = []
        else:
            base_cats = sib_cats.get(series, [])
        # ---- uploads ---------------------------------------------------
        uploads = []   # (name, source_url, text, lang)
        en_images = en_post['images']
        multi = (not is_video and len(en_images) > 1)
        ext_of = lambda u: u.split('?')[0].rsplit('.', 1)[-1]  # noqa: E731
        if is_video:
            name = f"{PREFIX[series]} {ftitle} EN.{ext_of(en_post['videos'][0])}"
            uploads.append((name, en_post['videos'][0],
                            build_file_text(True, en_post['url'],
                                            base_cats), 'EN'))
            en_file = name
        else:
            name = f"{PREFIX[series]} {ftitle} EN.{ext_of(en_images[0])}"
            uploads.append((name, en_images[0],
                            build_file_text(False, en_post['url'],
                                            base_cats), 'EN'))
            en_file = name
            if multi:
                for pos in range(2, len(en_images) + 1):
                    nm = f'{PREFIX[series]} {ftitle} {pos} EN.' \
                         f'{ext_of(en_images[pos - 1])}'
                    uploads.append((nm, en_images[pos - 1],
                                    build_file_text(False, en_post['url'],
                                                    base_cats), 'EN'))
        skip_extras = False
        for lang in ('JP', 'KR'):
            entry = matched[lang]
            if not entry.get('post_id'):
                continue
            lp = pool_by_id[lang][entry['post_id']]
            cats = swap_cats(base_cats, lang)
            if is_video:
                nm = f"{PREFIX[series]} {ftitle} {lang}." \
                     f"{ext_of(entry['video_url'])}"
                uploads.append((nm, entry['video_url'],
                                build_file_text(True, entry['url'], cats),
                                lang))
                continue
            nm = f"{PREFIX[series]} {ftitle} {lang}." \
                 f"{ext_of(entry['image_url'])}"
            uploads.append((nm, entry['image_url'],
                            build_file_text(False, entry['url'], cats),
                            lang))
            if multi:
                if entry.get('image_index') not in (0, None):
                    exception('multi_image',
                              f'{tag}: {lang} primary matched image '
                              f"#{entry['image_index'] + 1}, not #1; "
                              f'extras skipped for {lang}')
                    continue
                limgs = lp['images']
                for pos in range(2, len(en_images) + 1):
                    if pos - 1 >= len(limgs):
                        exception('multi_image',
                                  f'{tag}: {lang} post has no image '
                                  f'#{pos} for the extra')
                        continue
                    nm = f'{PREFIX[series]} {ftitle} {pos} {lang}.' \
                         f'{ext_of(limgs[pos - 1])}'
                    uploads.append((nm, limgs[pos - 1],
                                    build_file_text(False, entry['url'],
                                                    cats), lang))
        results = {}
        for name, src, text, lang in uploads:
            results[name] = applier.upload(name, src, text)
        if any(v == 'problem' for v in results.values()):
            exception('anchor_partial',
                      f'{tag}: one or more uploads failed; row not '
                      f'added, cluster left unprocessed for a later run')
            continue
        # ---- row block --------------------------------------------------
        links = {'EN': en_post['url']}
        for lang in ('JP', 'KR'):
            if matched[lang].get('post_id'):
                links[lang] = matched[lang]['url']
        if series == 'Stella Odyssey':
            page, section = 'Stella Odyssey', None
            block = build_odyssey_block(get_template(page, section),
                                        episode, title, desc, links,
                                        en_file)
        else:
            page, section = 'Social Media Posts', SMP_SECTION[series]
            block = build_smp_block(get_template(page, section), title,
                                    desc, links, en_file, is_video)
        page_blocks.setdefault((page, section), []).append(block)
        done_anchors.append({
            'series': series, 'episode': episode, 'title': title,
            'en_post': en_post, 'matched': matched, 'desc': desc,
            'en_file': en_file, 'uploads': results, 'block': block,
            'page': page, 'section': section, 'is_video': is_video,
            'file_texts': {name: text for name, src, text, lang
                           in uploads}})
        log(f'anchor ready: {series} "{title}" '
            f"(EN {en_post['id']}, JP {matched['JP'].get('post_id')}, "
            f"KR {matched['KR'].get('post_id')})")

    # ---- page row additions (one save per page/section) ----------------
    row_added = {}
    for (page, section), blocks in page_blocks.items():
        base = page_texts[page]
        if section:
            span = section_span(base, section)
            sub = base[span[0]:span[1]]
            head, last_block, tail = split_last_row(sub)
            new_sub = head + last_block + '\n' + '\n'.join(blocks) \
                + '\n' + tail
            new_text = base[:span[0]] + new_sub + base[span[1]:]
        else:
            head, last_block, tail = split_last_row(base)
            new_text = head + last_block + '\n' + '\n'.join(blocks) \
                + '\n' + tail
        ok = applier.save_page(page, new_text, base, 'page_add_post',
                               f'add {len(blocks)} row(s) to {page}'
                               f'/{section}')
        if ok:
            # rolling base: later sections of the same page splice
            # from the text this save produced
            page_texts[page] = new_text
        for rec in done_anchors:
            if rec['page'] == page and rec['section'] == section:
                row_added[id(rec)] = ok
    fully_done = []
    for rec in done_anchors:
        if row_added.get(id(rec)):
            fully_done.append(rec)
            REPORT['processed'].append({
                'series': rec['series'], 'episode': rec['episode'],
                'title': rec['title'],
                'posts': {'EN': rec['en_post']['id'],
                          'JP': rec['matched']['JP'].get('post_id'),
                          'KR': rec['matched']['KR'].get('post_id')},
                'files': sorted(rec['uploads']),
                'page': rec['page'], 'row_added': True})
        else:
            exception('anchor_partial',
                      f"{rec['series']} \"{rec['title']}\": uploads done "
                      f'but the row was not added; left unprocessed')

    # ---- late counterparts: newly fetched JP/KR posts whose EN row
    # already exists but lacks that language ---------------------------
    smp_plan = load_json('smp_plan.json')
    target_of_row = {rc['row_id']: rc['target']
                     for rc in smp_plan.get('renames_check', [])}
    try:
        ody_plan = load_json('odyssey_plan.json')
        for rc in ody_plan.get('renames_check', []):
            target_of_row['ep' + str(rc.get('episode'))] = rc['target']
    except FileNotFoundError:
        pass
    done_matched_ids = set()
    for rec in fully_done:
        for lang in ('JP', 'KR'):
            if rec['matched'][lang].get('post_id'):
                done_matched_ids.add(rec['matched'][lang]['post_id'])
    late_done_ids = set()
    en_sig_cache = {}

    def en_ref(en_id):
        if en_id not in en_sig_cache:
            rec = en_records[en_id]
            if rec['is_video'] and rec.get('video_url'):
                vp = curl_cached(rec['video_url'],
                                 'vid_' + rec['video_url'].split('/')[-1]
                                 .split('?')[0])
                en_sig_cache[en_id] = (None, None,
                                       frame_signature(vp, 'late_' + en_id))
            elif rec.get('image_url'):
                path = _img_path(rec['image_url'])
                en_sig_cache[en_id] = (signature(path), path, None)
            else:
                en_sig_cache[en_id] = (None, None, None)
        return en_sig_cache[en_id]

    leftover_ids = []
    for lang in ('JP', 'KR'):
        for p in pool[lang]:
            if p['id'] in processed or p['id'] in done_matched_ids \
                    or p['id'] in anchor_matched_ids:
                continue
            leftover_ids.append((lang, p))
    for lang, p in leftover_ids:
        c = classified[lang].get(p['id'])
        if c == 'STICKERS':
            continue
        if p['id'] in new_ids:
            # late-counterpart attempt against processed EN rows
            best = None
            for en_id, rec in en_records.items():
                if abs(rec['timestamp_ms'] - p['timestamp_ms']) > WINDOW_MS:
                    continue
                if c and c != 'Nova (KR)' and rec['series'] != c:
                    continue
                if c == 'Nova (KR)' and rec['series'] not in (
                        'Nova Manga', 'Nova Doodles'):
                    continue
                en_sig, en_path, en_frame = en_ref(en_id)
                if en_sig is None and en_frame is None:
                    continue
                d, extra = score_vs_en(p, en_sig, en_path,
                                       rec['is_video'], en_frame, None)
                if d is not None and (best is None or d < best[0]):
                    best = (d, en_id, extra)
            if best and best[0] <= 30:
                d, en_id, extra = best
                rec = en_records[en_id]
                target = target_of_row.get(rec['row_id'])
                if not target:
                    exception('late_counterpart',
                              f'{lang} post {p["id"]} matches processed '
                              f"row {rec['row_id']} but its EN target "
                              f'file name is unknown; not filed')
                    continue
                name = target.replace(' EN.', f' {lang}.')
                en_text = live_text('File:' + target) or ''
                cats = swap_cats(cat_lines(en_text), lang)
                ftext = build_file_text(rec['is_video'], p['url'], cats)
                status = applier.upload(name, (p['videos'][0]
                                               if rec['is_video']
                                               else p['images'][extra]),
                                        ftext)
                if status in ('uploaded', 'already'):
                    # fill the row's missing link
                    page = ('Stella Odyssey' if rec['series']
                            == 'Stella Odyssey' else 'Social Media Posts')
                    text = live_wikitext(page)
                    lines = text.split('\n')
                    start, pi = find_row_block(lines, rec['preview_file'])
                    filled = False
                    if start is not None:
                        block = lines[start:pi]
                        links = block_links(block)
                        if lang not in links:
                            links[lang] = p['url']
                            nb = rebuild_block(block, links)
                            if nb is not None:
                                old_chunk = '\n'.join(block + [lines[pi]])
                                new_chunk = '\n'.join(nb + [lines[pi]])
                                if text.count(old_chunk) == 1:
                                    new_text = text.replace(old_chunk,
                                                            new_chunk)
                                    filled = applier.save_page(
                                        page, new_text, text,
                                        'page_add_links',
                                        f'late {lang} link for '
                                        f"{rec['row_id']}")
                    if filled:
                        late_done_ids.add(p['id'])
                        REPORT['late_counterparts'].append({
                            'lang': lang, 'post_id': p['id'],
                            'row': rec['row_id'], 'file': name,
                            'distance': d})
                        log(f'late counterpart filed: {lang} {p["id"]} '
                            f"-> {rec['row_id']} ({name})")
                        continue
                    exception('late_counterpart',
                              f'{lang} post {p["id"]} uploaded as {name} '
                              f"but the link fill for {rec['row_id']} "
                              f'failed; see page problems')
                    late_done_ids.add(p['id'])
                    continue
        # leftover exception (once per post, past its series frontier)
        frontier = None
        if c == 'Nova (KR)':
            frontier = min(frontiers.get('Nova Manga', 0),
                           frontiers.get('Nova Doodles', 0))
        elif c:
            frontier = frontiers.get(c)
        leftover_reported = set(state.get('leftover_reported', []))
        if (c and c != 'STICKERS' and frontier is not None
                and p['timestamp_ms'] > frontier
                and p['id'] not in leftover_reported):
            exception('unmatched_counterpart',
                      f'{lang} post {p["id"]} ({p["date_utc"]}) '
                      f'classifies as {c} but matches no new or '
                      f'processed EN post; not filed',
                      post_id=p['id'], url=p['url'])
            leftover_reported.add(p['id'])
        state['leftover_reported'] = sorted(leftover_reported)

    applier.purge()

    # ---- verification ---------------------------------------------------
    if DRY:
        log('dry-run: verification and index updates skipped')
    for rec in fully_done if not DRY else []:
        for name, planned in rec['file_texts'].items():
            live = live_text('File:' + name)
            REPORT['verification'].append(
                {'item': 'File:' + name, 'ok': live == planned})
        page_live = live_wikitext(rec['page'])
        REPORT['verification'].append(
            {'item': f"row on {rec['page']}: {rec['title']}",
             'ok': rec['block'] in (page_live or '')})
    for lc in REPORT['late_counterparts'] if not DRY else []:
        live = live_text('File:' + lc['file'])
        REPORT['verification'].append(
            {'item': 'File:' + lc['file'],
             'ok': live is not None and lc['post_id'] in live})
    bad = [v for v in REPORT['verification'] if not v['ok']]
    for v in bad:
        exception('verification', f"verification failed: {v['item']}")

    # ---- index + state updates ------------------------------------------
    if not DRY:
        ody_match = load_json('odyssey_match.json')
        smp_match = load_json('smp_match.json')
        ody_rows = load_json('odyssey_rows.json')
        smp_rows = load_json('smp_rows.json')
        new_processed = set(processed) | late_done_ids
        for rec in fully_done:
            en_post = rec['en_post']
            new_processed.add(en_post['id'])
            links = {'EN': en_post['url']}
            entries = {}
            for lang in ('JP', 'KR'):
                e = rec['matched'][lang]
                if e.get('post_id'):
                    new_processed.add(e['post_id'])
                    links[lang] = e['url']
                entries[lang.lower()] = e
            en_e = en_entry_of(en_post, 0 if not rec['is_video'] else None)
            if rec['series'] == 'Stella Odyssey':
                ody_match['rows'].append({
                    'episode': rec['episode'], 'title': rec['title'],
                    'preview_file': rec['en_file'], 'en': en_e,
                    'jp': entries['jp'], 'kr': entries['kr'],
                    'description_check': {'body_match': True,
                                          'body_text': rec['desc']}})
                ody_rows.append({'episode': rec['episode'],
                                 'title': rec['title'],
                                 'description': rec['desc'],
                                 'links': links,
                                 'preview_file': rec['en_file']})
            else:
                row_id = f"{rec['section']}#{len(smp_rows)}"
                smp_match['rows'].append({
                    'row_id': row_id, 'section': rec['section'],
                    'title': rec['title'],
                    'preview_file': rec['en_file'],
                    'is_video': rec['is_video'], 'series': rec['series'],
                    'en': en_e, 'jp': entries['jp'], 'kr': entries['kr'],
                    'description_check': 'match'})
                smp_rows.append({'section': rec['section'],
                                 'series': rec['series'],
                                 'title': rec['title'],
                                 'description': rec['desc'],
                                 'links': links,
                                 'preview_file': rec['en_file'],
                                 'row_id': row_id})
            frontiers[rec['series']] = max(
                frontiers.get(rec['series'], 0), en_post['timestamp_ms'])
        save_json('odyssey_match.json', ody_match)
        save_json('smp_match.json', smp_match)
        save_json('odyssey_rows.json', ody_rows)
        save_json('smp_rows.json', smp_rows)
        state['last_run_utc'] = run_started
        state['processed_post_ids'] = sorted(new_processed)
        state['series_frontier_ms'] = frontiers
        state['stale_reported'] = sorted(stale_reported)
        state.setdefault('runs', []).append({
            'started': run_started, 'dry_run': DRY,
            'processed': [r['title'] for r in REPORT['processed']],
            'late_counterparts': len(REPORT['late_counterparts']),
            'exceptions': len(REPORT['exceptions']),
            'oddballs': len(REPORT['oddballs']),
            'sticker_heads_up': len(REPORT['sticker_heads_up'])})
        save_json('tracker_state.json', state)
    REPORT['run'] = {'started': run_started, 'dry_run': DRY,
                     'finished': time.strftime('%Y-%m-%dT%H:%M:%SZ',
                                               time.gmtime())}
    save_json('tracker_report.json', REPORT)
    log(f"=== tracker run end: {len(REPORT['processed'])} posts "
        f"processed, {len(REPORT['late_counterparts'])} late "
        f"counterparts, {len(REPORT['exceptions'])} exceptions, "
        f"{len(REPORT['oddballs'])} oddballs, "
        f"{len(REPORT['sticker_heads_up'])} sticker heads-ups ===")
    return 0


if __name__ == '__main__':
    sys.exit(main())
