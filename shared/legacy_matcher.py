"""SMP step 3: match each Social Media Posts row to its EN/JP/KR posts,
determine the Official Manga sub-series, and check descriptions.

Post pool per language = union of the step-2 search results and the
step-2b timeline. EN post: the table link when present (fetched directly
if the pool missed it); for the 9 link-less rows, found in the EN pool by
the series-header title + image verification. JP/KR: the table link when
present (image-verified), else pool candidates within +/-72h of the EN
post ranked by 64x64 RGB signature distance to the wiki file (the same
artwork, translated text). Videos are matched by timestamp + a video
frame signature (ffmpeg) instead of a still signature.

Series (Official Manga rows only) is determined, in order, from:
  1. the existing file name's prefix (Nova Manga / Nova Doodles),
  2. the EN post's header line (Trekker Tidbits / Nova Manga /
     Nova Doodles),
  3. the matched JP/KR posts' headers ([旅行家...] KR trekker brand,
     JP intro-manga header) -- KR [노바 낙서장] alone cannot separate
     Nova Manga from Nova Doodles and does not count.
Rows whose series stays undetermined are exceptioned and skipped later.

Descriptions are compared after stripping the posts' boilerplate
(series header line, credit lines, hashtag tail) and the wiki's markup
(<p>, <nowiki>); COR-style truncated excerpts (marked with ...) count as
excerpts, not mismatches. Descriptions are never changed.

Usage: python3 smp_step3_match.py
Reads data/smp_rows.json, data/smp_files.json, data/smp_posts_search.json,
data/smp_posts_timeline_{EN,JP,KR}.json.
Writes data/smp_match.json.
"""
import html as html_mod
import json, os, re, subprocess, sys, time

from PIL import Image

from shared import common as posts_common  # noqa: E402
from shared.common import (ACCOUNTS, PACCHI, curl_bytes, curl_cached,  # noqa: E402
                          load_json, post_url, save_json, snowflake_iso,
                          snowflake_ms)
from posts.odyssey.step2_hunt import content_to_text  # noqa: E402

from shared.config import load_flags

_FLAGS = load_flags('posts')
_MATCH = _FLAGS['match']
WINDOW_MS = _MATCH['window_hours'] * 3600 * 1000
_SIGNATURE_SIZE = _MATCH['signature_size']
SERIES_NAMES = ('Trekker Tidbits', 'Nova Manga', 'Nova Doodles')


# ---------------------------------------------------------------- pool
def build_pool():
    pool = {lang: {} for lang in ACCOUNTS}
    try:
        search = load_json('smp_posts_search.json')['searches']
        for label, per_lang in search.items():
            for lang, posts in per_lang.items():
                for p in posts:
                    pool[lang][p['id']] = p
    except FileNotFoundError:
        pass
    for lang in ACCOUNTS:
        for name in (f'smp_posts_timeline_{lang}.json',
                     f'smp_posts_windows_{lang}.json',
                     f'smp_posts_extra_{lang}.json'):
            try:
                data = load_json(name)
            except FileNotFoundError:
                continue
            for p in (data['posts'] if isinstance(data, dict) else data):
                pool[lang][p['id']] = p
    return {lang: sorted(d.values(), key=lambda p: p['timestamp_ms'])
            for lang, d in pool.items()}


def fetch_post_direct(account, pid):
    """Fetch one post (text, images, videos) from its pacchi post page,
    retrying until the main tweet's attachments show up."""
    text, images, videos = '', [], []
    for _ in range(_FLAGS['direct_attempts']):
        raw = curl_bytes(f'{PACCHI}/{account}/status/{pid}').decode('utf-8', 'replace')
        start = raw.find('main-tweet')
        seg = raw[start:] if start >= 0 else raw
        cm = re.search(r'<div class="tweet-content[^"]*" dir="auto">(.*?)</div>',
                       seg, re.S)
        text = content_to_text(cm.group(1)) if cm else ''
        att = seg.find('<div class="attachments">')
        if att >= 0:
            stats = seg.find('tweet-stats', att)
            block = seg[att:stats if stats > att else att + 6000]
            images = [html_mod.unescape(u) for u in
                      re.findall(r'<a class="still-image" href="([^"]+)"', block)]
            videos = [html_mod.unescape(u) for u in
                      re.findall(r'<source src="([^"]+)"', block)]
        if images or videos:
            break
        time.sleep(_FLAGS['direct_retry_seconds'])
    return {'account': account, 'id': pid,
            'timestamp_ms': snowflake_ms(pid), 'date_utc': snowflake_iso(pid),
            'text': text, 'images': images, 'videos': videos,
            'url': post_url(account, pid), 'source': 'direct'}


# ------------------------------------------------------------ signatures
def signature(path):
    return Image.open(path).convert('RGB').resize((_SIGNATURE_SIZE, _SIGNATURE_SIZE)).tobytes()


def distance(a, b):
    return round(sum(abs(x - y) for x, y in zip(a, b)) / len(a), 3)


def argmin(vals):
    return min(range(len(vals)), key=lambda i: vals[i])


def shifted_gray_distance(path_a, path_b, max_shift=_MATCH['maximum_shift']):
    """Geometry-tolerant comparison: min mean abs diff of the 64x64
    grayscale images over small shifts. The JP (and some KR) Nova Manga
    pages are recomposed at a different aspect ratio, so the plain RGB
    signature scores 30-40 for the SAME artwork. Calibrated on
    confirmed pairs: same artwork 22-35, different episodes >= 43."""
    a = Image.open(path_a).convert('L').resize((_SIGNATURE_SIZE, _SIGNATURE_SIZE))
    b = Image.open(path_b).convert('L').resize((_SIGNATURE_SIZE, _SIGNATURE_SIZE))
    pa, pb = a.load(), b.load()
    best = None
    for dx in range(-max_shift, max_shift + 1):
        for dy in range(-max_shift, max_shift + 1):
            tot, n = 0, 0
            for y in range(_SIGNATURE_SIZE):
                for x in range(_SIGNATURE_SIZE):
                    x2, y2 = x + dx, y + dy
                    if 0 <= x2 < _SIGNATURE_SIZE and 0 <= y2 < _SIGNATURE_SIZE:
                        tot += abs(pa[x, y] - pb[x2, y2])
                        n += 1
            d = tot / n
            if best is None or d < best:
                best = d
    return round(best, 2)


def image_sig(url):
    name = 'img_' + url.split('/')[-1].split('?')[0]
    try:
        return signature(curl_cached(url, name))
    except OSError:
        path = os.path.join(posts_common.CACHE, name)
        if os.path.exists(path):
            os.remove(path)
        return signature(curl_cached(url, name))


def frame_signature(video_path, tag):
    """Signature of a video frame ~1s in (poster frame fallback)."""
    posts_common.CACHE.mkdir(parents=True, exist_ok=True)
    out = posts_common.CACHE / f'frame_{tag}.png'
    if not os.path.exists(out):
        r = subprocess.run(['ffmpeg', '-y', '-loglevel', 'error',
                            '-ss', str(_FLAGS['frame_offset_seconds']), '-i', video_path,
                            '-frames:v', '1', out], capture_output=True)
        if r.returncode != 0 or not os.path.exists(out):
            r = subprocess.run(['ffmpeg', '-y', '-loglevel', 'error',
                                '-i', video_path, '-frames:v', '1', out],
                               capture_output=True)
        if not os.path.exists(out):
            raise RuntimeError(f'ffmpeg frame extract failed for {video_path}')
    return signature(out)


def video_duration(path):
    r = subprocess.run(['ffprobe', '-v', 'error', '-show_entries',
                        'format=duration', '-of', 'csv=p=0', path],
                       capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return None


# ------------------------------------------------------------ text utils
def linked_id(row, lang):
    url = row['links'].get(lang)
    m = re.search(r'status/(\d+)', url) if url else None
    return m.group(1) if m else None


def series_from_text(text):
    """Series named in a post's header (first two lines) or hashtags."""
    if not text:
        return None
    head = '\n'.join(text.split('\n')[:2])
    for name in SERIES_NAMES:
        if name in head:
            return name
    return None


def kr_trekker_brand(text):
    return bool(text) and '[여행가 낙서장]' in text.split('\n')[0]


def jp_intro_manga(text):
    return bool(text) and '紹介漫画' in text.split('\n')[0]


CREDIT = re.compile(r'^(\*|作：|Artist info)')


def post_body(text):
    """Post text minus boilerplate: series header line, credit lines,
    hashtag tail."""
    lines = (text or '').split('\n')
    while lines and not lines[0].strip():
        lines.pop(0)
    if lines:
        first = lines[0]
        if (series_from_text(first) or first.startswith(('🌟', '✧', '【', '📝'))
                or '丨' in first):
            lines.pop(0)
    while lines and (not lines[-1].strip()
                     or all(t.startswith('#') for t in lines[-1].split())):
        lines.pop()
    lines = [ln for ln in lines if not CREDIT.match(ln.strip())]
    out = []
    for ln in lines:
        if not ln.strip() and out and not out[-1].strip():
            continue
        out.append(ln)
    while out and not out[0].strip():
        out.pop(0)
    while out and not out[-1].strip():
        out.pop()
    return '\n'.join(out).strip()


def normalize_desc(s):
    s = s.replace('<p>', '\n').replace('</p>', '\n')
    s = s.replace('<nowiki>', '').replace('</nowiki>', '')
    s = s.replace('&nbsp;', ' ')
    lines = [ln.strip() for ln in s.split('\n')]
    return '\n'.join(ln for ln in lines if ln)


def desc_check(post_text, wiki_desc):
    body = normalize_desc(post_body(post_text))
    wiki = normalize_desc(wiki_desc)
    if body == wiki:
        return {'result': 'match', 'post_body': body, 'wiki': wiki}
    if '…' in wiki or '...' in wiki:
        chunks = [c for c in re.split(r'…|\.\.\.', wiki) if c.strip()]
        pos, ok = 0, True
        for c in chunks:
            i = body.find(c.strip(), pos)
            if i < 0:
                ok = False
                break
            pos = i + len(c)
        if ok:
            return {'result': 'excerpt', 'post_body': body, 'wiki': wiki}
    return {'result': 'mismatch', 'post_body': body, 'wiki': wiki}


def norm_title(s):
    s = s.lower().strip()
    s = s.replace('…', '').replace('...', '')
    s = re.sub(r'[\s!！?？.。·丨|🌟✧]+$', '', s)
    return s


# ------------------------------------------------------------------ main
def main():
    rows = load_json('smp_rows.json')
    files = load_json('smp_files.json')
    pool = build_pool()
    pool_by_id = {lang: {p['id']: p for p in pool[lang]} for lang in pool}
    try:
        wiki_ev = load_json('smp_wiki_evidence.json')['evidence']
    except FileNotFoundError:
        wiki_ev = {}
    for lang in pool:
        print(f'pool {lang}: {len(pool[lang])} posts '
              f"({pool[lang][0]['date_utc'] if pool[lang] else '-'} .. "
              f"{pool[lang][-1]['date_utc'] if pool[lang] else '-'})",
              flush=True)
    exceptions = []
    out_rows = []
    try:
        prev = load_json('smp_match.json')
        out_rows = prev['rows']
        exceptions = prev['exceptions']
        print(f'resuming: {len(out_rows)} rows already matched', flush=True)
    except FileNotFoundError:
        pass
    done_ids = {r['row_id'] for r in out_rows}

    def checkpoint():
        save_json('smp_match.json',
                  {'rows': out_rows, 'exceptions': exceptions})

    # neighbour timestamp bounds for link-less rows (same section, table
    # order is chronological)
    en_ts = {}
    for i, row in enumerate(rows):
        pid = linked_id(row, 'EN')
        if pid:
            en_ts[i] = snowflake_ms(pid)

    def neighbour_window(i):
        lo = next((en_ts[j] for j in range(i - 1, -1, -1) if j in en_ts), None)
        hi = next((en_ts[j] for j in range(i + 1, len(rows)) if j in en_ts), None)
        pad = 45 * 24 * 3600 * 1000
        return (lo - pad if lo else 0, hi + pad if hi else 1 << 62)

    for i, row in enumerate(rows):
        rid = row['row_id']
        if rid in done_ids:
            continue
        fname = row['preview_file']
        is_video = fname.endswith('.mp4')
        finfo = files.get(fname, {})
        rec = {'row_id': rid, 'section': row['section'],
               'title': row['title'], 'preview_file': fname,
               'is_video': is_video, 'series': row['series']}
        wiki_sig = None
        wiki_frame_sig = None
        local = None
        if finfo.get('url'):
            local = curl_cached(finfo['url'], 'wiki_' + fname.replace(' ', '_'))
            if is_video:
                wiki_frame_sig = frame_signature(local, 'wiki_' +
                                                 fname.replace(' ', '_'))
                rec['wiki_duration'] = video_duration(local)
            else:
                try:
                    wiki_sig = signature(local)
                except OSError:
                    os.remove(local)
                    local = curl_cached(finfo['url'],
                                        'wiki_' + fname.replace(' ', '_'))
                    wiki_sig = signature(local)

        # ---------------- EN post -------------------------------------
        en_post, en_source = None, None
        link_id = linked_id(row, 'EN')
        if link_id:
            if link_id in pool_by_id['EN']:
                en_post = pool_by_id['EN'][link_id]
                en_source = 'table link + pool'
            else:
                en_post = fetch_post_direct(ACCOUNTS['EN'], link_id)
                en_source = 'table link, fetched directly'
        else:
            lo, hi = neighbour_window(i)
            want = norm_title(row['title'])
            cands = []
            for p in pool['EN']:
                if not (lo <= p['timestamp_ms'] <= hi):
                    continue
                if is_video and not p['videos']:
                    continue
                if not is_video and not p['images']:
                    continue
                head = norm_title(p['text'].split('\n')[0]) if p['text'] else ''
                if want and (want in head or want in norm_title(p['text'])):
                    cands.append(p)
            scored = []
            for p in cands:
                if is_video:
                    vp = curl_cached(p['videos'][0],
                                     'vid_' + p['videos'][0].split('/')[-1].split('?')[0])
                    d = distance(wiki_frame_sig,
                                 frame_signature(vp, 'cand_' + p['id']))
                else:
                    d = min(distance(wiki_sig, image_sig(u))
                            for u in p['images'])
                scored.append((d, p))
            scored.sort(key=lambda x: x[0])
            if scored and scored[0][0] <= _MATCH['medium_distance']:
                en_post = scored[0][1]
                en_source = (f'found in timeline by title + image '
                             f'(distance {scored[0][0]})')
            else:
                exceptions.append({
                    'row_id': rid, 'kind': 'en_match',
                    'detail': f'no EN link and no confident pool match '
                              f'(candidates: '
                              f'{[(round(d, 1), p["id"]) for d, p in scored[:3]]})'})
        if en_post is None:
            rec['en'] = None
            out_rows.append(rec)
            checkpoint()
            print(f'{rid}: EN NOT FOUND', flush=True)
            continue

        # If the wiki file already cites a DIFFERENT EN post and that
        # post's image is the file's image, the file's own citation is
        # the true source (the table link is the wrong one; step 4 will
        # fix it under page_fix_link). Anchor the row on the cited post.
        cited = re.search(r'Retrieved from\s+\S*status/(\d+)',
                          finfo.get('page_text') or '')
        if cited and cited.group(1) != en_post['id'] and not is_video \
                and wiki_sig is not None:
            cp = fetch_post_direct(ACCOUNTS['EN'], cited.group(1))
            if cp['images']:
                cd = min(distance(wiki_sig, image_sig(u))
                         for u in cp['images'])
                if cd <= _MATCH['identical_distance']:
                    exceptions.append({
                        'row_id': rid, 'kind': 'table_link',
                        'detail': f"table EN link {en_post['id']} is not "
                                  f"the file's source; the file cites "
                                  f"{cp['id']} (image distance {cd}) — "
                                  f'row anchored on the cited post'})
                    en_post = cp
                    en_source = 'file citation (table link wrong)'

        en_entry = {'post_id': en_post['id'], 'url': en_post['url'],
                    'source': en_source, 'date_utc': en_post['date_utc'],
                    'timestamp_ms': en_post['timestamp_ms'],
                    'text': en_post['text'],
                    'images': en_post['images'], 'videos': en_post['videos']}
        # EN image verification / which image the wiki file is
        if not is_video and en_post['images'] and wiki_sig is not None:
            dists = [distance(wiki_sig, image_sig(u))
                     for u in en_post['images']]
            bi = argmin(dists)
            en_entry['image_index'] = bi
            en_entry['image_url'] = en_post['images'][bi]
            en_entry['distance'] = dists[bi]
            en_entry['all_distances'] = dists
            if dists[bi] > _MATCH['identical_distance']:
                exceptions.append({
                    'row_id': rid, 'kind': 'en_image',
                    'detail': f'EN post image distance to wiki file is '
                              f'{dists[bi]} (expected ~0)'})
        rec['en'] = en_entry

        # description check
        dc = desc_check(en_post['text'], row['description'])
        rec['description_check'] = dc['result']
        if dc['result'] == 'mismatch':
            exceptions.append({
                'row_id': rid, 'kind': 'description',
                'detail': 'wiki description differs from the EN post body',
                'post_body': dc['post_body'], 'wiki': dc['wiki']})

        # ---------------- JP / KR posts --------------------------------
        for lang in ('JP', 'KR'):
            entry = {}
            table_id = linked_id(row, lang)
            chosen, conf, how = None, None, None
            cand_recs = []
            ev_file, ev_dist = None, None
            rescue_sd = None

            def score_candidate(p):
                """Return (distance, image_index or video url)."""
                if is_video:
                    if not p['videos']:
                        # pool records from search/timeline pages often
                        # lack video URLs; fetch the post page directly
                        ep = fetch_post_direct(ACCOUNTS[lang], p['id'])
                        if ep['videos']:
                            p['videos'] = ep['videos']
                            p['images'] = ep['images']
                            p['text'] = ep['text']
                    if not p['videos']:
                        return None, None
                    vp = curl_cached(
                        p['videos'][0],
                        'vid_' + p['videos'][0].split('/')[-1].split('?')[0])
                    return (distance(wiki_frame_sig,
                                     frame_signature(vp, 'cand_' + p['id'])),
                            p['videos'][0])
                if not p['images'] or wiki_sig is None:
                    return None, None
                dists = [distance(wiki_sig, image_sig(u)) for u in p['images']]
                bi = argmin(dists)
                return dists[bi], bi

            pool_cands = []
            for p in pool[lang]:
                if abs(p['timestamp_ms'] - en_post['timestamp_ms']) <= WINDOW_MS:
                    d, extra = score_candidate(p)
                    if d is not None:
                        pool_cands.append({'post_id': p['id'], 'post': p,
                                           'distance': d, 'extra': extra,
                                           'delta_seconds': round(
                                               (p['timestamp_ms']
                                                - en_post['timestamp_ms']) / 1000)})
            pool_cands.sort(key=lambda c: c['distance'])
            cand_recs = [{'post_id': c['post_id'], 'distance': c['distance'],
                          'delta_seconds': c['delta_seconds']}
                         for c in pool_cands[:3]]

            # pre-existing wiki file (underscore name) citing this post
            ev = wiki_ev.get(rid, {}).get(lang)
            if ev and ev.get('post_id'):
                ep = pool_by_id[lang].get(ev['post_id'])
                if ep is None:
                    ep = fetch_post_direct(ACCOUNTS[lang], ev['post_id'])
                d, extra = score_candidate(ep)
                if d is not None and d <= _MATCH['medium_distance']:
                    chosen, conf, how = ep, 'high', 'wiki-file citation'
                    chosen_extra = extra
                    ev_file, ev_dist = ev['file'], d
                else:
                    exceptions.append({
                        'row_id': rid, 'kind': 'wiki_file',
                        'detail': f"wiki file {ev['file']} cites {lang} post "
                                  f"{ev['post_id']} but image verification "
                                  f'failed (distance {d}); falling back to '
                                  f'normal matching'})

            if chosen is None and table_id:
                tp = pool_by_id[lang].get(table_id)
                if tp is None:
                    tp = fetch_post_direct(ACCOUNTS[lang], table_id)
                d, extra = score_candidate(tp)
                if d is not None and d <= _MATCH['medium_distance']:
                    chosen, conf, how = tp, 'high', 'table link, image-verified'
                    chosen_extra = extra
                else:
                    exceptions.append({
                        'row_id': rid, 'kind': 'table_link',
                        'detail': f'table {lang} link {table_id} fails image '
                                  f'verification (distance {d}); falling '
                                  f'back to pool match'})
                    if pool_cands and pool_cands[0]['distance'] <= _MATCH['high_distance']:
                        chosen = pool_cands[0]['post']
                        chosen_extra = pool_cands[0]['extra']
                        conf, how = 'high', 'pool match (table link rejected)'
            if chosen is None and pool_cands:
                best = pool_cands[0]
                second = pool_cands[1]['distance'] if len(pool_cands) > 1 else None
                margin = (second - best['distance']
                          if second is not None else None)
                if best['distance'] > _MATCH['medium_distance']:
                    # Simultaneity rescue: the sister accounts post
                    # within seconds of EN; if the best candidate is
                    # near-simultaneous, clearly ahead of the runner-up,
                    # and passes the geometry-tolerant check, it is the
                    # counterpart whose page geometry differs (JP/KR
                    # Nova Manga recomposition).
                    if (not is_video and local is not None
                            and abs(best['delta_seconds']) <= _MATCH['rescue_seconds']
                            and best['distance'] <= _MATCH['rescue_distance']
                            and (second is None
                                 or second >= best['distance'] + _MATCH['rescue_margin'])):
                        sd = min(
                            shifted_gray_distance(
                                local,
                                curl_cached(
                                    u, 'img_' + u.split('/')[-1]
                                    .split('?')[0]))
                            for u in best['post']['images'])
                        if sd <= _MATCH['shifted_distance']:
                            chosen, conf, how = (
                                best['post'], 'high',
                                'simultaneity rescue (geometry-tolerant '
                                'image check)')
                            chosen_extra = best['extra']
                            rescue_sd = sd
                    if chosen is None:
                        conf = 'rejected'
                        exceptions.append({
                            'row_id': rid, 'kind': f'{lang.lower()}_match',
                            'detail': f"best {lang} candidate "
                                      f"{best['post_id']} distance "
                                      f"{best['distance']} (> 30)"})
                elif margin is not None and margin < _MATCH['margin']:
                    conf = 'ambiguous'
                    exceptions.append({
                        'row_id': rid, 'kind': f'{lang.lower()}_match',
                        'detail': f'{lang} match ambiguous: best '
                                  f"{best['post_id']} distance "
                                  f"{best['distance']}, margin {margin}"})
                elif best['distance'] <= _MATCH['high_distance'] and (margin is None or margin >= _MATCH['margin']):
                    chosen, conf, how = best['post'], 'high', 'pool match'
                    chosen_extra = best['extra']
                else:
                    chosen, conf, how = best['post'], 'medium', 'pool match'
                    chosen_extra = best['extra']
            if chosen is None and conf is None:
                conf = 'missing'
                exceptions.append({
                    'row_id': rid, 'kind': f'{lang.lower()}_match',
                    'detail': f'no {lang} post within 72h of the EN post'})
            if chosen is not None:
                entry = {'post_id': chosen['id'],
                         'url': post_url(ACCOUNTS[lang], chosen['id']),
                         'date_utc': chosen['date_utc'],
                         'timestamp_ms': chosen['timestamp_ms'],
                         'text': chosen['text'],
                         'images': chosen['images'],
                         'videos': chosen['videos'],
                         'confidence': conf, 'how': how,
                         'candidates': cand_recs}
                if ev_file:
                    entry['existing_file'] = ev_file
                if rescue_sd is not None:
                    entry['shifted_distance'] = rescue_sd
                if is_video:
                    entry['video_url'] = chosen_extra
                else:
                    entry['image_index'] = chosen_extra
                    entry['image_url'] = (chosen['images'][chosen_extra]
                                          if chosen_extra is not None else None)
                    entry['distance'] = next(
                        (c['distance'] for c in pool_cands
                         if c['post_id'] == chosen['id']), None)
                    if entry['distance'] is None:
                        entry['distance'] = ev_dist
                    if entry['distance'] is None and table_id == chosen['id']:
                        d, _ = score_candidate(chosen)
                        entry['distance'] = d
            else:
                entry = {'post_id': None, 'confidence': conf,
                         'candidates': cand_recs}
            rec[lang.lower()] = entry

        # ---------------- series determination -------------------------
        if rec['series'] is None:
            series = None
            evidence = []
            if fname.startswith('Nova Manga '):
                series, evidence = 'Nova Manga', ['file name prefix']
            elif fname.startswith('Nova Doodles '):
                series, evidence = 'Nova Doodles', ['file name prefix']
            s_en = series_from_text(en_post['text'])
            if s_en:
                evidence.append(f'EN header: {s_en}')
                series = series or s_en
            if series is None:
                jtxt = (rec.get('jp') or {}).get('text') or ''
                if '4コマ漫画' in '\n'.join(jtxt.split('\n')[:4]):
                    series = 'Nova Manga'
                    evidence.append('JP header 4コマ漫画')
                elif 'ゆるソラ' in (jtxt.split('\n')[0] if jtxt else ''):
                    series = 'Nova Doodles'
                    evidence.append('JP header ゆるソラ')
            if series is None and wiki_ev.get(rid):
                series = next(iter(wiki_ev[rid].values()))['series_from_name']
                evidence.append('JP/KR sibling file name prefix')
            if series is None:
                for lang in ('kr', 'jp'):
                    e = rec.get(lang) or {}
                    txt = e.get('text') or ''
                    if lang == 'kr' and kr_trekker_brand(txt):
                        series = 'Trekker Tidbits'
                        evidence.append('KR header [여행가 낙서장]')
                        break
                    if lang == 'jp' and jp_intro_manga(txt):
                        series = 'Trekker Tidbits'
                        evidence.append('JP intro-manga header')
                        break
            rec['series'] = series
            rec['series_evidence'] = evidence
            if series is None:
                exceptions.append({
                    'row_id': rid, 'kind': 'series',
                    'detail': 'Official Manga sub-series could not be '
                              'determined from file name, EN header, or '
                              'JP/KR headers; row skipped'})
        out_rows.append(rec)
        checkpoint()
        print(f"{rid} [{rec['series']}]: EN {en_entry['post_id']} | "
              f"JP {rec.get('jp', {}).get('post_id')} "
              f"({rec.get('jp', {}).get('confidence')}) | "
              f"KR {rec.get('kr', {}).get('post_id')} "
              f"({rec.get('kr', {}).get('confidence')}) | "
              f"desc={rec['description_check']}", flush=True)

    # Drop process-noise exceptions: a wiki_file/table_link verification
    # complaint for a language that ultimately matched (e.g. via the
    # simultaneity rescue) is not an exception in the final state.
    final = {r['row_id']: r for r in out_rows}
    kept = []
    for e in exceptions:
        if e['kind'] in ('wiki_file', 'table_link'):
            if ' JP ' in e['detail'] or 'JP post' in e['detail']:
                lang = 'JP'
            elif ' KR ' in e['detail'] or 'KR post' in e['detail']:
                lang = 'KR'
            else:
                lang = None  # e.g. an EN table-link finding: always kept
            if lang is not None:
                entry = final.get(e['row_id'], {}).get(lang.lower()) or {}
                if entry.get('post_id'):
                    continue
        kept.append(e)
    exceptions = kept
    save_json('smp_match.json', {'rows': out_rows, 'exceptions': exceptions})
    print(f'exceptions: {len(exceptions)}', flush=True)
    for e in exceptions:
        print(' ', e['row_id'], e['kind'], '-', e['detail'][:130], flush=True)


if __name__ == '__main__':
    main()
