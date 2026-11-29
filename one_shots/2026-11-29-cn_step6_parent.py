"""CN step 6: in-place parent= edits for the CN files uploaded by the
stopped first run with plain {{Sticker}} whose extension differs from
their EN counterpart's .

Summary: file_add_parent from edit-summaries.yaml (binned by the maintainer
2026-11-29). Each edit is gated on the live text being exactly the
originally uploaded plain form; anything else is reported, not touched.
Checkpointed in data/cn_parent_state.json.

Usage: python3 cn_step6_parent.py [--dry-run]
"""
import json, os, sys, time
from posts.cn import cn_step5_apply as A  # noqa: E402  (paths, log, helpers)
from shared.common import load_summaries  # noqa: E402
import pywikibot  # noqa: E402

log = A.log
DRY = A.DRY
STATE_PATH = os.path.join(A.DATA, 'cn_parent_state.json')
WRITE_PAUSE = 0.8


def ext(name):
    return os.path.splitext(name)[1].lower()


def parent_text(u):
    first, _, rest = u['planned_text'].partition('\n')
    assert first == '{{Sticker}}', u['file']
    return '{{Sticker|parent=File:%s}}\n%s' % (u['en_file'], rest)


def main():
    summaries = load_summaries()
    if 'file_add_parent' not in summaries:
        log('STOP: file_add_parent summary not in edit-summaries.yaml')
        return 1
    with open(A.PLAN_PATH, encoding='utf-8') as fh:
        plan = json.load(fh)
    with open(A.STATE_PATH, encoding='utf-8') as fh:
        apply_state = json.load(fh)
    done_uploads = set(apply_state['uploads'].keys())
    cands = [u for u in plan['uploads']
             if u['file'] in done_uploads
             and ext(u['file']) != ext(u['en_file'])]
    log('parent pass: %d candidate files' % len(cands))

    pstate = {'edits': {}}
    if os.path.exists(STATE_PATH):
        with open(STATE_PATH, encoding='utf-8') as fh:
            pstate = json.load(fh)

    site = pywikibot.Site('en', 'stellasora')
    if not DRY:
        site.login()
    results = {'edited': [], 'already': [], 'problems': []}

    def problem(name, what):
        results['problems'].append((name, what))
        log('PROBLEM parent %s: %s' % (name, what))

    touched = []
    for u in cands:
        name = u['file']
        target = parent_text(u)
        live = A.live_text('File:' + name)
        if live == target:
            log('SKIP already-done parent %s' % name)
            results['already'].append(name)
            continue
        if live != u['planned_text']:
            problem(name, 'live text is neither the plain uploaded '
                    'form nor the parent form; not touching')
            continue
        if DRY:
            log('DRY would parent %s' % name)
            results['edited'].append(name + ' (dry)')
            continue
        try:
            page = pywikibot.Page(site, 'File:' + name)
            fresh = page.text
            if fresh != u['planned_text']:
                problem(name, 'fresh text drifted before save')
                continue
            page.text = target
            page.save(summary=summaries['file_add_parent'])
            log('DONE parent %s' % name)
            results['edited'].append(name)
            pstate['edits'][name] = 'done'
            with open(STATE_PATH, 'w', encoding='utf-8') as fh:
                json.dump(pstate, fh, indent=1, ensure_ascii=False)
            touched.append('File:' + name)
            time.sleep(WRITE_PAUSE)
        except Exception as ex:
            problem(name, 'edit failed: %r' % (ex,))

    if not DRY and touched:
        try:
            for j in range(0, len(touched), 50):
                req = site.simple_request(
                    action='purge', titles='|'.join(touched[j:j + 50]))
                req.submit()
            log('purged %d titles (batched)' % len(touched))
        except Exception as ex:
            problem('purge', 'purge failed: %r' % (ex,))

    # verify
    log('--- parent verification ---')
    texts = A.live_texts(['File:' + u['file'] for u in cands])
    ok = bad = 0
    for u in cands:
        if texts.get('File:' + u['file']) == parent_text(u):
            ok += 1
        else:
            bad += 1
            problem('verify', '%s not in parent form after pass'
                    % u['file'])
    log('parent verified: %d/%d in parent form' % (ok, len(cands)))
    log('--- parent summary ---')
    log('edited: %d; already: %d; problems: %d'
        % (len(results['edited']), len(results['already']),
           len(results['problems'])))
    for name, what in results['problems']:
        log('  PROBLEM %s: %s' % (name, what))
    log('=== cn step6 parent end (dry-run=%s) ===' % DRY)
    return 0 if not results['problems'] else 2


if __name__ == '__main__':
    sys.exit(main())
