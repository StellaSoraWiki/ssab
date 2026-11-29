"""SMP step 3b: extract JP/KR post evidence from pre-existing wiki files.

Another uploader already added some JP/KR versions under underscore
names (e.g. "Nova_Manga_One_Slip_in_a_Hundred_JP.jpg",
"Misti_Investigstion_Journal_Karin_JP.jpg" -- note the typo). Each such
file's page cites its source post ("== Summary == Retrieved from
https://x.com/StellaSoraXX/status/<id>"). This step enumerates those
files, parses (series, title, lang) from the name, extracts the cited
post, and maps it to the matching Social Media Posts row.

Usage: python3 smp_step3b_wiki_evidence.py
Reads data/smp_rows.json. Writes data/smp_wiki_evidence.json:
{row_id: {lang: {file, post_id, post_url, cited_url}}}.
"""
import re, sys, os

from shared.common import api_get, load_json, save_json  # noqa: E402

PREFIXES = [
    ('Nova_Manga_', 'Nova Manga'),
    ('Nova_Doodles_', 'Nova Doodles'),
    ('Misti_Investigation_Journal_', "Misti's Investigation Journal"),
    ('Misti_Investigstion_Journal_', "Misti's Investigation Journal"),
    ('Trekker_Tidbits_', 'Trekker Tidbits'),
    ('Client_Observation_Report_', 'Client Observation Report'),
]


def allimages(prefix):
    out, cont = [], {}
    while True:
        p = {'action': 'query', 'list': 'allimages', 'aiprefix': prefix,
             'ailimit': '500'}
        p.update(cont)
        r = api_get(p)
        out += [im['name'] for im in r['query']['allimages']]
        if 'continue' in r:
            cont = r['continue']
        else:
            return out


def fetch_text(title):
    r = api_get({'action': 'query', 'prop': 'revisions', 'titles': title,
                 'rvprop': 'content', 'rvslots': 'main', 'rvlimit': '1'})
    page = r['query']['pages'][0]
    if 'revisions' not in page:
        return None
    return page['revisions'][0]['slots']['main']['content']


def norm(s):
    return re.sub(r'\s+', ' ', s.replace('_', ' ')).strip().casefold()


def main():
    rows = load_json('smp_rows.json')
    by_title = {}
    for row in rows:
        by_title.setdefault(norm(row['title']), []).append(row)
    evidence = {}
    problems = []
    seen_files = set()
    for prefix, series in PREFIXES:
        for name in allimages(prefix):
            if name in seen_files:
                continue
            seen_files.add(name)
            rest = name[len(prefix):]
            m = re.match(r'(.+)_(JP|KR)\.(\w+)$', rest)
            if not m:
                continue
            title = m.group(1).replace('_', ' ')
            lang = m.group(2)
            text = fetch_text('File:' + name)
            cm = re.search(r'Retrieved from\s+(https?://\S+)', text or '')
            post_id = None
            if cm:
                im = re.search(r'status/(\d+)', cm.group(1))
                post_id = im.group(1) if im else None
            cands = by_title.get(norm(title), [])
            row = next((r for r in cands
                        if r['section'] == 'Official Manga'
                        or r['series'] == series), None)
            if row is None and len(cands) == 1:
                row = cands[0]
            if row is None:
                problems.append(f'{name}: no row matches title {title!r}')
                continue
            evidence.setdefault(row['row_id'], {})[lang] = {
                'file': name, 'series_from_name': series,
                'post_id': post_id,
                'cited_url': cm.group(1) if cm else None}
            print(f"{row['row_id']} {lang}: {name} -> post {post_id}",
                  flush=True)
    save_json('smp_wiki_evidence.json',
              {'evidence': evidence, 'problems': problems})
    print(f'evidence rows: {len(evidence)}, problems: {len(problems)}',
          flush=True)
    for p in problems:
        print(' ', p, flush=True)


if __name__ == '__main__':
    main()
