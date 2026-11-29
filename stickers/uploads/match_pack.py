"""Match local pack files to the wiki's existing files for one language.

Usage: match_pack.py <pack> <ground-truth-lang>
Downloads the ground-truth language's wiki files and pixel-matches the
local EN numbered files and KR files against them (frame-sampled
signatures, min distance over sampled frames). Prints and saves the map.
"""
import sys, requests, glob, os, json
from PIL import Image
from io import BytesIO

pack, gt = sys.argv[1], sys.argv[2]
s = requests.Session(); s.headers.update({'User-Agent': 'ssab/1.0 (Stella Sora Wiki automation; +https://stellasora.miraheze.org)'})
API = 'https://stellasora.miraheze.org/w/api.php'
names = [m['name'].replace('_', ' ') for m in s.get(API, params={
    'action': 'query', 'list': 'allimages', 'aiprefix': f'Sticker {gt} Pack {pack}',
    'ailimit': '100', 'format': 'json', 'formatversion': '2'}, timeout=30).json()['query']['allimages']]
d = s.get(API, params={'action': 'query', 'prop': 'imageinfo', 'iiprop': 'url',
                       'titles': '|'.join('File:' + t for t in names),
                       'format': 'json', 'formatversion': '2'}, timeout=30).json()
wiki = {p['title'][5:]: p['imageinfo'][0]['url'] for p in d['query']['pages']}

def sig(im):
    n = getattr(im, 'n_frames', 1)
    return [list(im.convert('RGB').resize((16, 16)).getdata()) if not im.seek(f) else
            list(im.convert('RGB').resize((16, 16)).getdata()) for f in sorted({0, n // 2, n - 1})]

def sig_file(path):
    return sig(Image.open(path))

def dist(a, b):
    return min(sum(abs(x[i] - y[i]) for x, y in zip(fa, fb) for i in range(3)) for fa in a for fb in b)

base = f'./unpacked/pack{pack}'
local = {
    'en': {os.path.basename(f): sig_file(f) for f in glob.glob(base + '/en/**/*.*', recursive=True)},
    'kr': {os.path.basename(f): sig_file(f) for f in glob.glob(base + '/kr/*.*')},
}
result = {}
for name, url in wiki.items():
    wsig = sig(Image.open(BytesIO(s.get(url, timeout=60).content)))
    row = {k: min(v.items(), key=lambda kv: dist(wsig, kv[1]))[0] for k, v in local.items()}
    row = {k: (v, dist(wsig, local[k][v])) for k, v in row.items()}
    result[name] = row
    print(name, '=>', row)
json.dump({k: {kk: vv[0] for kk, vv in v.items()} for k, v in result.items()},
          open(f'./pack{pack}-match.json', 'w'),
          indent=1, ensure_ascii=False)
