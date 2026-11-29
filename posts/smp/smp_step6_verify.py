"""SMP step 6: verify the Social Media Posts backdate against the plan.

Re-reads the live wiki and checks, per series:
- every planned EN file edit: live text == planned text (two newlines
  after {{Sticker}} included in the comparison),
- every planned move: the target exists with the planned EN text and
  the old name is a redirect to it,
- every planned upload / standardize: live text == planned text,
- every processed row on Social Media Posts: the row's links now
  include every matched language's post ID.

Usage: python3 smp_step6_verify.py
Reads data/smp_plan.json, data/smp_match.json, data/smp_rows.json.
"""
import os, sys
from shared.common import api_get, load_json  # noqa: E402
from posts.smp.smp_step1_inventory import fetch_wikitext, parse_section_rows, split_sections  # noqa: E402

SERIES_ORDER = ['Trekker Tidbits', 'Nova Manga', 'Nova Doodles',
                'Client Observation Report', "Misti's Investigation Journal"]


def live_text(title):
    r = api_get({'action': 'query', 'titles': title, 'prop': 'revisions',
                 'rvprop': 'content', 'rvslots': 'main', 'rvlimit': '1'})
    page = r['query']['pages'][0]
    if 'revisions' not in page:
        return None
    return page['revisions'][0]['slots']['main']['content']


def main():
    plan = load_json('smp_plan.json')
    match = load_json('smp_match.json')
    series_of = {r['row_id']: r.get('series') for r in match['rows']}
    mrec = {r['row_id']: r for r in match['rows']}
    problems = []
    stats = {s: {'en_ok': 0, 'en_total': 0, 'moves_ok': 0, 'moves_total': 0,
                 'up_ok': 0, 'up_total': 0, 'rows_ok': 0, 'rows_total': 0}
             for s in SERIES_ORDER}

    def series(rid):
        return series_of.get(rid)

    for mv in plan['moves']:
        s = series(mv['row_id'])
        if s not in stats:
            continue
        stats[s]['moves_total'] += 1
        src = live_text('File:' + mv['from'])
        if (src is not None and src.startswith('#REDIRECT')
                and ('[[File:' + mv['to'] + ']]') in src):
            stats[s]['moves_ok'] += 1
        else:
            problems.append(f"move {mv['from']} -> {mv['to']}: old name "
                            f'not a redirect (live={src!r})')
    for e in plan['en_page_edits']:
        s = series(e['row_id'])
        if s not in stats:
            continue
        stats[s]['en_total'] += 1
        live = live_text('File:' + e['file'])
        if live == e['planned_text']:
            stats[s]['en_ok'] += 1
        else:
            problems.append(f"EN edit {e['file']}: text mismatch")
    for u in plan['uploads'] + plan['standardize']:
        s = series(u['row_id'])
        if s not in stats:
            continue
        stats[s]['up_total'] += 1
        live = live_text('File:' + u['file'])
        if live == u['planned_text']:
            stats[s]['up_ok'] += 1
        else:
            problems.append(f"upload/standardize {u['file']}: text "
                            f'mismatch (live={live!r})')

    # page rows: re-parse the live page, key rows by preview file
    text = fetch_wikitext('Social Media Posts')
    live_rows = {}
    for section, body in split_sections(text):
        for r in parse_section_rows(section, body):
            live_rows[r['preview_file']] = r
    rows = {r['row_id']: r for r in load_json('smp_rows.json')}
    processed = {e['row_id'] for key in ('en_page_edits', 'moves', 'uploads',
                                         'standardize', 'page_link_fills',
                                         'page_link_fixes')
                 for e in plan[key]}
    for rid in processed:
        s = series(rid)
        if s not in stats:
            continue
        stats[s]['rows_total'] += 1
        row = rows[rid]
        m = mrec[rid]
        live = live_rows.get(row['preview_file'])
        if live is None:
            problems.append(f'row {rid}: preview file not found on page')
            continue
        ok = True
        for lang in ('EN', 'JP', 'KR'):
            entry = m['en'] if lang == 'EN' else (m.get(lang.lower()) or {})
            pid = entry.get('post_id')
            if pid and pid not in live['links'].get(lang, ''):
                problems.append(f'row {rid}: {lang} link missing/wrong on '
                                f'page (want post {pid})')
                ok = False
        if ok:
            stats[s]['rows_ok'] += 1

    print('=== verification ===')
    tot = {'en_ok': 0, 'en_total': 0, 'moves_ok': 0, 'moves_total': 0,
           'up_ok': 0, 'up_total': 0, 'rows_ok': 0, 'rows_total': 0}
    for s in SERIES_ORDER:
        st = stats[s]
        for k in tot:
            tot[k] += st[k]
        print(f"{s}: EN files {st['en_ok']}/{st['en_total']}, moves "
              f"{st['moves_ok']}/{st['moves_total']}, JP/KR files "
              f"{st['up_ok']}/{st['up_total']}, page rows "
              f"{st['rows_ok']}/{st['rows_total']}")
    print(f"TOTAL: EN files {tot['en_ok']}/{tot['en_total']}, moves "
          f"{tot['moves_ok']}/{tot['moves_total']}, JP/KR files "
          f"{tot['up_ok']}/{tot['up_total']}, page rows "
          f"{tot['rows_ok']}/{tot['rows_total']}")
    print(f'problems: {len(problems)}')
    for p in problems:
        print(' ', p)
    return 0 if not problems else 2


if __name__ == '__main__':
    sys.exit(main())
