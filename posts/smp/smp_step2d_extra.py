"""SMP step 2d: unwindowed add-on hunts for Client Observation Report.

The windowed slices for the two-word terms returned nothing, so the
COR posts are hunted with plain unwindowed searches (the form that
found the KR posts originally):
- KR '관찰 보고서' (expect the 8 KR COR video posts, Sep-Oct 2025)
- JP probes '観察レポート', 'クライアント', '報告書', '派遣' (expect
  nothing if the JP account never ran the series)

Writes data/smp_posts_extra_<LANG>.json in the windows-file shape
({'posts': [...], 'done': [...]}), which build_pool() also reads.

Usage: python3 smp_step2d_extra.py
"""
import os, sys

from shared import common as posts_common  # noqa: E402
common.CACHE = './cache'
from shared.common import save_json  # noqa: E402
from posts.smp.smp_step2_hunt import hunt_query  # noqa: E402

JOBS = [('KR', '관찰 보고서'),
        ('JP', '観察レポート'),
        ('JP', 'クライアント'),
        ('JP', '報告書'),
        ('JP', '派遣')]


def main():
    pools = {}
    for lang, term in JOBS:
        posts = hunt_query(lang, term)
        print(f'{lang} {term}: {len(posts)} posts', flush=True)
        for p in posts:
            pools.setdefault(lang, {})[p['id']] = p
    for lang, d in pools.items():
        path = f'smp_posts_extra_{lang}.json'
        existing = {}
        try:
            from shared.common import load_json
            existing = {p['id']: p for p in load_json(path)['posts']}
        except FileNotFoundError:
            pass
        existing.update(d)
        save_json(path, {'posts': sorted(existing.values(),
                                         key=lambda p: p['timestamp_ms']),
                         'done': ['extra']})
        print(f'{lang}: extra pool now {len(existing)} posts', flush=True)


if __name__ == '__main__':
    main()
