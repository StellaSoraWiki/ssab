"""Shared code for ssab (Stella Sora Wiki automation).

Single source of truth for: wiki API access, edit summaries, language /
account / feed constants, HTTP downloads, JSON state I/O, X snowflake
decoding, and sticker file-name parsing. Configuration comes from the
environment (see .env.example); nothing here is user-specific.

Deterministic: same inputs in -> same outputs out. All edit summaries
come from edit-summaries.yaml at the repository root and nowhere else.
"""
import json, os, re, subprocess, sys, time
from datetime import datetime, timezone
from pathlib import Path

import requests

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / 'data'
CACHE = Path(os.environ.get('SSAB_CACHE', ROOT / 'cache'))
SUMMARIES_PATH = ROOT / 'edit-summaries.yaml'
os.environ.setdefault('PYWIKIBOT_DIR', str(ROOT))

# --- configuration (.env) -------------------------------------------------
API = os.environ.get('WIKI_API', 'https://stellasora.miraheze.org/w/api.php')
WIKI_USERNAME = os.environ.get('WIKI_USERNAME', '<username>')
UA = os.environ.get('USER_AGENT', f'ssab/1.0 (Stella Sora Wiki automation; User:{WIKI_USERNAME})')
PACCHI = os.environ.get('PACCHI_BASE', 'https://pacchi.yuri.foundation')
BILIBILI_MID = os.environ.get('BILIBILI_MID', '3546645778139206')
BILIBILI_UA = os.environ.get('BILIBILI_UA', UA)
ACCOUNTS = {
    'EN': os.environ.get('X_ACCOUNT_EN', 'StellaSoraEN'),
    'JP': os.environ.get('X_ACCOUNT_JP', 'StellaSoraJP'),
    'KR': os.environ.get('X_ACCOUNT_KR', 'StellaSoraKR'),
}
LANG = {'EN': 'English stickers', 'JP': 'Japanese stickers',
        'KR': 'Korean stickers', 'CN': 'Chinese stickers'}
WORK = str(ROOT)  # legacy alias used by pipeline modules

# --- wiki API ---------------------------------------------------------------
_session = None

def session():
    global _session
    if _session is None:
        _session = requests.Session()
        _session.headers.update({'User-Agent': UA})
    return _session

def api_get(params, tries=4):
    for i in range(tries):
        try:
            return session().get(API, params={**params, 'format': 'json',
                                 'formatversion': '2'}, timeout=30).json()
        except Exception:
            if i == tries - 1:
                raise
            time.sleep(4)

def load_summaries():
    out = {}
    for line in open(SUMMARIES_PATH, encoding='utf-8'):
        m = re.match(r'^(\w+):\s*"(.*)"\s*$', line.strip())
        if m:
            out[m.group(1)] = m.group(2)
    return out

# --- JSON state ---------------------------------------------------------------
def save_json(name, obj):
    DATA.mkdir(exist_ok=True)
    path = DATA / name
    with open(path, 'w', encoding='utf-8') as fh:
        json.dump(obj, fh, indent=1, ensure_ascii=False)
    print('saved', path, flush=True)
    return str(path)

def load_json(name):
    with open(DATA / name, encoding='utf-8') as fh:
        return json.load(fh)

# --- HTTP downloads (curl: requests is proxy-blocked on some feeds) ---------
def curl_bytes(url, tries=3):
    for i in range(tries):
        r = subprocess.run(['curl', '-s', '-m', '60', '-A', UA, url],
                           capture_output=True)
        if r.returncode == 0 and r.stdout:
            return r.stdout
        if i == tries - 1:
            raise RuntimeError(f'curl failed {url}: rc={r.returncode} '
                               f'{r.stderr[:200]!r}')
        time.sleep(4)
    raise AssertionError('unreachable')

def curl_cached(url, name):
    """Download url into the cache dir under name (skip if present)."""
    CACHE.mkdir(parents=True, exist_ok=True)
    dest = CACHE / name
    if not (dest.exists() and dest.stat().st_size > 0):
        r = subprocess.run(['curl', '-s', '-m', '120', '-A', UA, '-o', str(dest), url],
                           capture_output=True)
        if r.returncode != 0 or not dest.exists() or dest.stat().st_size == 0:
            raise RuntimeError(f'download failed {url}: rc={r.returncode}')
    return str(dest)

# --- X snowflakes -------------------------------------------------------------
def snowflake_ms(post_id):
    """X snowflake -> epoch milliseconds."""
    return (int(post_id) >> 22) + 1288834974657

def snowflake_iso(post_id):
    return datetime.fromtimestamp(snowflake_ms(post_id) / 1000,
                                  tz=timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')

def post_url(account, post_id):
    return f'https://x.com/{account}/status/{post_id}'

# --- sticker file names ---------------------------------------------------------
NAME1 = re.compile(r'^Sticker (EN|JP|KR|CN) Pack (\S+) (.+) (\d+)\.(png|gif)$', re.I)
NAME2 = re.compile(r'^Sticker (EN|JP|KR|CN) Pack (\S+) (\d+)\.(png|gif)$', re.I)
NAME_OLD1 = re.compile(r'^Sticker (EN|JP|KR|CN) (Meowber) (\d+)\.(png|gif)$', re.I)
NAME_OLD2 = re.compile(r'^Sticker (EN|JP|KR|CN) (Daily Safety Edition) (\d+)\.(png|gif)$', re.I)

def parse_name(name):
    """Return dict(region, pack, character, id, ext) or None."""
    m = re.match(r'^Sticker (EN|JP|KR|CN) Pack (Daily Safety Edition) (\d+)\.(png|gif)$', name, re.I)
    if m:
        return {'region': m.group(1).upper(), 'pack': 'Daily Safety Edition',
                'character': None, 'id': m.group(3), 'ext': m.group(4)}
    m = NAME1.match(name)
    if m:
        region, pack, char = m.group(1).upper(), m.group(2), m.group(3)
        if char == 'Special Edition':
            pack, char = pack + ' Special Edition', None
        return {'region': region, 'pack': pack, 'character': char,
                'id': m.group(4), 'ext': m.group(5)}
    m = NAME2.match(name)
    if m:
        return {'region': region, 'pack': m.group(2), 'character': None,
                'id': m.group(3), 'ext': m.group(4)}
    return None

def rename_target(name):
    """New name for the two pre-rename forms, else None."""
    m = NAME_OLD1.match(name) or NAME_OLD2.match(name)
    if not m:
        return None
    return f'Sticker {m.group(1).upper()} Pack {m.group(2)} {m.group(3)}.{m.group(4)}'
