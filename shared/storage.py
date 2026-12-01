"""Local JSON state for pipeline runs."""

import json
import os
from pathlib import Path

from shared.config import ROOT

DATA = Path(os.getenv('SSAB_DATA') or ROOT / 'data')


def save_json(name, obj):
    DATA.mkdir(parents=True, exist_ok=True)
    path = DATA / name
    with open(path, 'w', encoding='utf-8') as fh:
        json.dump(obj, fh, indent=1, ensure_ascii=False)
    print('saved', path, flush=True)
    return str(path)


def load_json(name):
    with open(DATA / name, encoding='utf-8') as fh:
        return json.load(fh)
