"""Step 3: match each Stella Odyssey row to its EN/JP/KR posts.

EN post per row: the table's link, cross-checked against the hunt by the
"Episode N" number in the post text (this catches the table's ep-16 link,
which duplicates ep 15's post; ep 16's real post is a separate hunt find).
Table-linked EN posts the search missed (eps 2 and 10) are fetched
directly from their pacchi post pages. JP/KR posts: hunt candidates
within +/-72h of the EN post, verified by image -- the EN wiki file and
each candidate image are compared as 64x64 RGB signatures (mean abs
difference); the same episode's art is identical apart from translated
text, so the correct post is the clear minimum. Also verifies each row's
English description against the EN post's text (the page's convention --
star header line, "Episode N:" line, credit line and hashtag tail
removed -- is applied to the post text; remaining differences are
reported, never fixed). Read-only.

Usage: python3 step3_match.py
Reads data/odyssey_rows.json, data/odyssey_files.json,
data/odyssey_posts.json. Writes data/odyssey_match.json.
"""
import html as html_mod
import re
import time

from PIL import Image

from shared.common import (ACCOUNTS, PACCHI, curl_bytes, curl_cached,  # noqa: E402
                          load_json, post_url, save_json, snowflake_iso,
                          snowflake_ms)
from posts.odyssey.step2_hunt import content_to_text  # noqa: E402

from shared.config import load_flags

_FLAGS = load_flags('posts')
_MATCH = _FLAGS['match']
WINDOW_MS = _MATCH['window_hours'] * 3600 * 1000
EP_PAT = {'EN': re.compile(r'Episode (\d+):'),
          'JP': re.compile(r'第(\d+)話'),
          'KR': re.compile(r'제\s*(\d+)\s*화')}


def ep_number(lang, text):
    m = EP_PAT[lang].search(text or '')
    return int(m.group(1)) if m else None


def signature(path):
    """64x64 RGB signature as raw bytes (the pywikibot venv has PIL but
    no numpy, so distances are computed in plain Python)."""
    return Image.open(path).convert('RGB').resize((_MATCH['signature_size'],) * 2).tobytes()


def distance(a, b):
    return round(sum(abs(x - y) for x, y in zip(a, b)) / len(a), 3)


def argmin(vals):
    return min(range(len(vals)), key=lambda i: vals[i])


def download(url, cache_name):
    return curl_cached(url, cache_name)


def post_image_sig(url):
    name = 'img_' + url.split('/')[-1].split('?')[0]
    return signature(download(url, name))


def fetch_post_direct(account, pid):
    """Fetch one post's text + images from its pacchi post page.
    Pacchi occasionally serves a partial page; retry until the main
    tweet's attachments show up."""
    text, images = '', []
    for _ in range(_FLAGS['odyssey_direct_attempts']):
        raw = curl_bytes(f'{PACCHI}/{account}/status/{pid}').decode('utf-8', 'replace')
        start = raw.find('main-tweet')
        seg = raw[start:] if start >= 0 else raw
        cm = re.search(r'<div class="tweet-content[^"]*" dir="auto">(.*?)</div>',
                       seg, re.S)
        text = content_to_text(cm.group(1)) if cm else ''
        att = seg.find('<div class="attachments">')
        if att >= 0:
            stats = seg.find('tweet-stats', att)
            block = seg[att:stats if stats > att else att + _FLAGS['odyssey_attachment_scan_chars']]
            images = [html_mod.unescape(u) for u in
                      re.findall(r'<a class="still-image" href="([^"]+)"', block)]
        if images:
            break
        time.sleep(_FLAGS['direct_retry_seconds'])
    return {'account': account, 'id': pid,
            'timestamp_ms': snowflake_ms(pid), 'date_utc': snowflake_iso(pid),
            'text': text, 'images': images, 'videos': [],
            'url': post_url(account, pid), 'source': 'direct'}


CREDIT = re.compile(r'^(⭐\s*)?Illustration:.*$')


def post_body(text):
    """EN post text minus the boilerplate the wiki page strips:
    star header line, 'Episode N:' line, the 'Illustration:' credit line
    (early posts write it without the star, mid-text or trailing), and
    the hashtag tail. Blank runs left behind collapse to one blank line,
    matching how the page reads."""
    lines = (text or '').split('\n')
    while lines and not lines[0].strip():
        lines.pop(0)
    if lines and lines[0].startswith('🌟'):
        lines.pop(0)
    while lines and not lines[0].strip():
        lines.pop(0)
    if lines and re.match(r'^Episode \d+:', lines[0]):
        lines.pop(0)
    while lines and (not lines[-1].strip() or lines[-1].startswith('⭐')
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


def linked_id(row, lang):
    url = row['links'].get(lang)
    m = re.search(r'status/(\d+)', url) if url else None
    return m.group(1) if m else None


def main():
    rows = load_json('odyssey_rows.json')
    files = load_json('odyssey_files.json')
    posts = load_json('odyssey_posts.json')
    hunt = {lang: {p['id']: p for p in posts[lang]} for lang in posts}
    exceptions = []
    out_rows = []

    for row in rows:
        ep = row['episode']
        ep_num = int(ep) if ep.isdigit() else None
        fname = row['preview_file']
        wiki_path = download(files[fname]['url'], 'wiki_' + fname.replace(' ', '_'))
        wiki_sig = signature(wiki_path)
        rec = {'episode': ep, 'title': row['title'], 'preview_file': fname}

        # --- EN post ---------------------------------------------------
        link_id = linked_id(row, 'EN')
        number_match = None
        for p in posts['EN']:
            n = ep_number('EN', p['text'])
            if ep_num is not None and n == ep_num:
                number_match = p
            elif ep_num is None and n is None and 'Comic' in p['text']:
                number_match = p
        en_post, en_source = None, None
        if number_match is not None and link_id and number_match['id'] != link_id:
            exceptions.append({
                'episode': ep, 'kind': 'en_link',
                'detail': f"table EN link is post {link_id}, but the hunt post "
                          f"titled for this episode is {number_match['id']}; "
                          f"using the hunt post"})
            en_post, en_source = number_match, 'hunt (episode-number match)'
        elif link_id and link_id in hunt['EN']:
            en_post, en_source = hunt['EN'][link_id], 'table link + hunt'
        elif number_match is not None:
            en_post, en_source = number_match, 'hunt (episode-number match)'
        elif link_id:
            en_post = fetch_post_direct(ACCOUNTS['EN'], link_id)
            en_source = 'table link, fetched directly (search missed it)'
        if en_post is None:
            exceptions.append({'episode': ep, 'kind': 'en_match',
                               'detail': 'no EN post found'})
            rec['en'] = None
            out_rows.append(rec)
            continue
        en_sigs = [post_image_sig(u) for u in en_post['images']]
        en_dists = [distance(wiki_sig, s) for s in en_sigs]
        en_best = argmin(en_dists) if en_dists else None
        en_dist = en_dists[en_best] if en_dists else None
        rec['en'] = {'post_id': en_post['id'], 'url': en_post['url'],
                     'source': en_source, 'date_utc': en_post['date_utc'],
                     'timestamp_ms': en_post['timestamp_ms'],
                     'image_index': en_best,
                     'image_url': en_post['images'][en_best] if en_dists else None,
                     'distance': en_dist}
        if en_dist is None or en_dist > _MATCH['identical_distance']:
            exceptions.append({
                'episode': ep, 'kind': 'en_image',
                'detail': f'EN post image distance to wiki file is {en_dist} '
                          f'(expected ~0)'})

        # --- description check ----------------------------------------
        body = post_body(en_post['text'])
        desc = row['description']
        rec['description_check'] = {
            'exact_match': en_post['text'].strip() == desc,
            'body_match': body == desc,
            'post_text': en_post['text'],
            'body_text': body,
            'wiki_description': desc}
        if body != desc:
            exceptions.append({
                'episode': ep, 'kind': 'description',
                'detail': 'wiki description differs from the EN post body',
                'post_body': body, 'wiki_description': desc})

        # --- JP / KR posts ---------------------------------------------
        for lang in ('JP', 'KR'):
            cands = []
            for p in posts[lang]:
                delta = p['timestamp_ms'] - en_post['timestamp_ms']
                if abs(delta) <= WINDOW_MS:
                    sigs = [post_image_sig(u) for u in p['images']]
                    dists = [distance(wiki_sig, s) for s in sigs]
                    bi = argmin(dists) if dists else None
                    cands.append({'post_id': p['id'],
                                  'delta_seconds': round(delta / 1000),
                                  'distance': dists[bi] if dists else None,
                                  'image_index': bi,
                                  'image_url': p['images'][bi] if dists else None,
                                  'ep_number': ep_number(lang, p['text'])})
            cands.sort(key=lambda c: (c['distance'] is None, c['distance']))
            entry = {'candidates': cands[:_MATCH['reported_candidates']]}
            if not cands:
                entry.update({'post_id': None, 'confidence': 'missing'})
                exceptions.append({
                    'episode': ep, 'kind': f'{lang.lower()}_match',
                    'detail': f"no {lang} post within {_MATCH['window_hours']}h of the EN post"})
            else:
                best = cands[0]
                second = cands[1]['distance'] if len(cands) > 1 else None
                margin = (second - best['distance']
                          if second is not None and best['distance'] is not None
                          else None)
                number_agree = best['ep_number'] == ep_num
                entry.update({
                    'post_id': best['post_id'],
                    'url': post_url(ACCOUNTS[lang], best['post_id']),
                    'date_utc': snowflake_iso(best['post_id']),
                    'delta_seconds': best['delta_seconds'],
                    'image_index': best['image_index'],
                    'image_url': best['image_url'],
                    'distance': best['distance'],
                    'second_distance': second,
                    'ep_number_in_post': best['ep_number']})
                if (best['distance'] is None
                        or best['distance'] > _MATCH['medium_distance']):
                    entry['confidence'] = 'rejected'
                    exceptions.append({
                        'episode': ep, 'kind': f'{lang.lower()}_match',
                        'detail': f"best {lang} candidate {best['post_id']} has "
                                  f"image distance {best['distance']} "
                                  f"(> {_MATCH['medium_distance']}): "
                                  "looks like a different image"})
                elif (not number_agree and margin is not None
                      and margin < _MATCH['margin']):
                    entry['confidence'] = 'ambiguous'
                    exceptions.append({
                        'episode': ep, 'kind': f'{lang.lower()}_match',
                        'detail': f"{lang} match ambiguous: best {best['post_id']} "
                                  f"distance {best['distance']}, margin {margin}, "
                                  f"episode number in post {best['ep_number']} "
                                  f"!= {ep_num}"})
                elif (best['distance'] <= _MATCH['high_distance']
                      and (number_agree or (margin is not None
                           and margin >= _MATCH['odyssey_high_margin']))):
                    entry['confidence'] = 'high'
                else:
                    entry['confidence'] = 'medium'
                table_id = linked_id(row, lang)
                if table_id and table_id != best['post_id']:
                    exceptions.append({
                        'episode': ep, 'kind': 'table_link',
                        'detail': f"table {lang} link is post {table_id}, but "
                                  f"the image match is {best['post_id']}"})
            rec[lang.lower()] = entry
        out_rows.append(rec)
        print(f"ep {ep:>12}: EN {rec['en']['post_id']} d={rec['en']['distance']} | "
              f"JP {rec.get('jp', {}).get('post_id')} "
              f"({rec.get('jp', {}).get('confidence')}, "
              f"d={rec.get('jp', {}).get('distance')}) | "
              f"KR {rec.get('kr', {}).get('post_id')} "
              f"({rec.get('kr', {}).get('confidence')}, "
              f"d={rec.get('kr', {}).get('distance')}) | "
              f"desc body_match={rec['description_check']['body_match']}",
              flush=True)

    save_json('odyssey_match.json', {'rows': out_rows, 'exceptions': exceptions})
    print(f'exceptions: {len(exceptions)}', flush=True)
    for e in exceptions:
        print(' ', e['episode'], e['kind'], '-', e['detail'][:110], flush=True)


if __name__ == '__main__':
    main()
