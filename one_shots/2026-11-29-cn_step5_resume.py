"""CN step 5 RESUME: finish the CN apply after the mid-run stop, under
Format rules:

  - NEVER convert files; uploads stay source-native.
  - Template:Sticker/parent derives the parent by swapping the language
    code in the file name, extension untouched -- so where a CN file's
    extension differs from its EN counterpart's actual extension, the
    CN file page carries {{Sticker|parent=File:<EN full name>}};
    where extensions match, plain {{Sticker}}.

State: 125 of 139 planned uploads were completed by the stopped run
(data/cn_apply_state.json, all with plain {{Sticker}}). This resume:
  1. Uploads the 2 remaining files, born with the correct template
     form for their extension pairing.
  2. Does NOT touch the 125 completed uploads: the 75 whose extension
     differs from their EN counterpart need an in-place template edit,
     but no summary in edit-summaries.yaml covers adding a parent
     argument, so they are reported as awaiting a summary instead.
  3. Applies the 97 planned table edits (page_add_links fills,
     page_fix_link fixes and the Misti #116 removal).
  4. Verifies everything against the live wiki.

Usage: python3 cn_step5_resume.py [--dry-run]
"""
import json, os, sys
from posts.cn import cn_step5_apply as A  # noqa: E402  (sets paths, opens the log)
from shared.common import load_summaries  # noqa: E402
from shared.common import load_json  # noqa: E402
import pywikibot  # noqa: E402

log = A.log
DRY = A.DRY


def ext(name):
    return os.path.splitext(name)[1].lower()


def target_text(u):
    """Born-compliant text for a NEW upload under the format ruling."""
    if ext(u['file']) == ext(u['en_file']):
        return u['planned_text']
    first, _, rest = u['planned_text'].partition('\n')
    assert first == '{{Sticker}}', u['file']
    return '{{Sticker|parent=File:%s}}\n%s' % (u['en_file'], rest)


def main():
    summaries = load_summaries()
    missing = [k for k in A.REQUIRED_KEYS if k not in summaries]
    if missing:
        log('STOP: missing edit summaries: ' + ', '.join(missing))
        return 1
    with open(A.PLAN_PATH, encoding='utf-8') as fh:
        plan = json.load(fh)
    state = A.load_state()
    done_at_start = set(state['uploads'].keys())
    results = {'uploads': [], 'edits': [], 'problems': []}
    report = {'uploaded_now': [], 'already_done': [], 'pre_existing': [],
              'awaiting_summary': [], 'edits_edited': [],
              'edits_already': [], 'exceptions': []}

    def problem(where, what):
        results['problems'].append((where, what))
        log('PROBLEM %s: %s' % (where, what))

    # ---- reconcile against the live wiki before touching anything
    titles = ['File:' + u['file'] for u in plan['uploads']]
    snap = A.live_texts(titles)
    for u in plan['uploads']:
        live = snap.get('File:' + u['file'])
        if u['file'] in done_at_start:
            if live == u['planned_text']:
                report['already_done'].append(u['file'])
                if ext(u['file']) != ext(u['en_file']):
                    report['awaiting_summary'].append(u)
            elif live is None:
                problem('reconcile', '%s in state but missing live'
                        % u['file'])
            else:
                problem('reconcile', '%s live text drifted from the '
                        'uploaded text; not touching' % u['file'])
        elif live is not None:
            report['pre_existing'].append(u['file'])

    log('reconcile: %d already done (%d awaiting a parent-arg summary), '
        '%d pre-existing, %d to upload'
        % (len(report['already_done']), len(report['awaiting_summary']),
           len(report['pre_existing']),
           len(plan['uploads']) - len(report['already_done'])
           - len(report['pre_existing'])
           - len([1 for w, _ in results['problems']
                  if w == 'reconcile'])))

    site = pywikibot.Site('en', 'stellasora')
    if not DRY:
        site.login()
    touched = []

    # ---- uploads: only files neither done nor already on the wiki
    skip = done_at_start | set(report['pre_existing'])
    for u in plan['uploads']:
        if u['file'] in skip:
            continue
        uu = dict(u)
        uu['planned_text'] = target_text(u)
        if uu['planned_text'] != u['planned_text']:
            log('parent-form upload text for %s (EN: %s)'
                % (u['file'], u['en_file']))
        ok = A.apply_upload(site, uu, summaries, results, problem,
                            touched)
        if ok and not DRY:
            state['uploads'][u['file']] = 'done'
            A.save_state(state)
            report['uploaded_now'].append(u['file'])
        elif ok and DRY:
            report['uploaded_now'].append(u['file'] + ' (dry)')

    # ---- table edits (each self-validates against the live page)
    for edit in plan['page_edits']:
        before = len(results['edits'])
        if edit['page'] == 'Social Media Posts':
            ok = A.apply_smp_edit(site, edit, summaries, results,
                                  problem, touched)
        else:
            ok = A.apply_ody_edit(site, edit, summaries, results,
                                  problem, touched)
        if ok and not DRY:
            state['edits'][edit['row_id']] = edit['kind']
            A.save_state(state)
        for tag, status in results['edits'][before:]:
            if status == 'edited':
                report['edits_edited'].append(tag)
            elif status == 'already':
                report['edits_already'].append(tag)

    if not DRY and touched:
        tt = list(dict.fromkeys(touched))
        try:
            for j in range(0, len(tt), 50):
                req = site.simple_request(
                    action='purge', titles='|'.join(tt[j:j + 50]))
                req.submit()
            log('purged %d titles (batched)' % len(tt))
        except Exception as ex:
            problem('purge', 'purge failed: %r' % (ex,))

    # ---- verify (live re-reads)
    log('--- verification ---')
    expected_text = {}
    for u in plan['uploads']:
        if u['file'] in done_at_start or u['file'] in \
                report['pre_existing']:
            expected_text[u['file']] = u['planned_text']
        else:
            expected_text[u['file']] = target_text(u)
    texts = A.live_texts(titles)
    files_ok = files_bad = 0
    from collections import Counter
    by_series = Counter()
    for u in plan['uploads']:
        live = texts.get('File:' + u['file'])
        if u['file'] in report['pre_existing']:
            if live is not None:
                files_ok += 1  # exists; non-standard text is reported
            else:
                files_bad += 1
                problem('verify', 'pre-existing %s vanished'
                        % u['file'])
            continue
        if live == expected_text[u['file']]:
            files_ok += 1
            by_series[u['series']] += 1
        else:
            files_bad += 1
            problem('verify', 'file %s text mismatch' % u['file'])
    log('files verified: %d ok, %d bad; uploaded-by-us per series: %s'
        % (files_ok, files_bad, dict(by_series)))

    expected_link = {}
    for u in plan['uploads']:
        expected_link[u['row_id']] = \
            'https://www.bilibili.com/opus/' + u['post_id']
    cm = load_json('cn_match.json')
    pages = {p: A.live_text(p)
             for p in ('Social Media Posts', 'Stella Odyssey')}
    rows_ok = rows_bad = 0
    import re as _re
    for r in cm['rows']:
        rid = r['row_id']
        want = expected_link.get(rid)
        lines = pages[r['page']].split('\n')
        if r['page'] == 'Social Media Posts':
            start, pi = A.find_row_block(lines, r['preview_file'])
            if start is None:
                problem('verify', '%s row block not found' % rid)
                rows_bad += 1
                continue
            got = A.block_links(lines[start:pi]).get('CN')
        else:
            hits = [i for i, ln in enumerate(lines)
                    if ('[[File:' + r['preview_file']) in ln]
            if len(hits) != 1:
                problem('verify', '%s preview found %d times'
                        % (rid, len(hits)))
                rows_bad += 1
                continue
            linkmap = {}
            for url, label in _re.findall(
                    r'\[(https?://[^\s\]]+)(?:\s+(EN|JP|KR|CN))?\]',
                    lines[hits[0] - 1]):
                if label:
                    linkmap[label] = url
                elif 'bilibili.com' in url:
                    linkmap['CN'] = url
            got = linkmap.get('CN')
        if got == want:
            rows_ok += 1
        else:
            rows_bad += 1
            problem('verify', '%s CN link: live=%r expected=%r'
                    % (rid, got, want))
    log('rows verified: %d ok, %d bad' % (rows_ok, rows_bad))

    report['exceptions'] = results['problems']
    with open(os.path.join(A.DATA, 'cn_resume_report.json'), 'w',
              encoding='utf-8') as fh:
        json.dump(report, fh, indent=1, ensure_ascii=False,
                  default=str)
    log('--- resume summary ---')
    log('uploaded now: %d; already done: %d; pre-existing: %d; '
        'awaiting summary: %d; edits made: %d; edits already: %d; '
        'problems: %d'
        % (len(report['uploaded_now']), len(report['already_done']),
           len(report['pre_existing']), len(report['awaiting_summary']),
           len(report['edits_edited']), len(report['edits_already']),
           len(results['problems'])))
    log('=== cn step5 resume end (dry-run=%s) ===' % DRY)
    return 0


if __name__ == '__main__':
    sys.exit(main())
