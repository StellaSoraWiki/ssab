"""Import existing pipeline records with python -m shared.migrate_storage."""

import argparse
import json

from shared.storage import DATA, is_record, record_transaction

_MATCHES = ('smp_match.json', 'odyssey_match.json', 'cn_match.json')


def migrate(replace_current=False):
    """Import source files while preserving any existing verdict baselines."""
    sources = {}
    for path in sorted(DATA.iterdir()):
        if not path.is_file() or not is_record(path.name):
            continue
        payload = path.read_text(encoding='utf-8')
        if path.name.endswith('.cursor'):
            payload = json.dumps(payload.strip(), ensure_ascii=False)
        else:
            json.loads(payload)
        sources[path.name] = payload
    if not sources:
        raise ValueError(f'No pipeline records found in {DATA}')
    baselines = {f'baseline/{name}': sources[name]
                 for name in _MATCHES if name in sources}
    insert = 'INSERT INTO records (name, payload) VALUES (?, ?) '
    keep_existing = insert + 'ON CONFLICT(name) DO NOTHING'
    current = (insert + 'ON CONFLICT(name) DO UPDATE SET payload = excluded.payload '
               'WHERE records.payload <> excluded.payload' if replace_current
               else keep_existing)
    with record_transaction() as db:
        changes = db.executemany(current, sources.items()).rowcount
        changes += db.executemany(keep_existing, baselines.items()).rowcount
    return changes


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--replace-current', action='store_true',
                        help='Replace current records with the legacy files.')
    args = parser.parse_args()
    print(f'Imported {migrate(args.replace_current)} records into {DATA / "ssab.db"}')
