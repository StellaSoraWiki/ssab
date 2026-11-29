"""Upload entry point (separate from the fix pipeline, per the project Q11).

Usage: python3 upload_main.py 17            # upload pack 17 (EN/JP/KR)
       python3 upload_main.py 17 --dry-run  # print the plan only

Each file is uploaded born compliant: {{Sticker}} plus the Stickers,
language, pack and character categories. The pack category page is
created first if missing. Summaries come only from edit-summaries.yaml.
"""
import glob, importlib, os, sys
os.chdir('.')
from shared.common import load_summaries, LANG
import pywikibot

BASE = './unpacked'

def build_plan(data):
    pack = data.PACK
    items = []
    for row in data.ROWS:
        if len(row) == 5:
            char, cid, en_num, jp_num, kr_name = row
            cat_chars = [char]
        else:
            char, cat_chars, cid, en_num, jp_num, kr_name = row
        en_src = (glob.glob(f'{BASE}/pack{pack}/en/**/{en_num:02d}.png', recursive=True) or
                  glob.glob(f'{BASE}/pack{pack}/en/**/{en_num:02d}.gif', recursive=True))[0]
        if jp_num is None:
            sources = [('EN', en_src)]
            if kr_name is not None:
                sources.append(('KR', f'{BASE}/pack{pack}/kr/{kr_name}'))
            for region, src in sources:
                ext = src.rsplit('.', 1)[1].lower()
                title = f'Sticker {region} Pack {pack} {char} {cid}.{ext}'
                cats = ''.join(f'\n[[Category:{c} images]]' for c in cat_chars)
                text = ('{{Sticker}}\n[[Category:Stickers]]\n'
                        f'[[Category:{LANG[region]}]]\n'
                        f'[[Category:Pack {pack} stickers]]' + cats)
                items.append({'title': title, 'source': src, 'text': text})
            continue
        jp_src = (glob.glob(f'{BASE}/pack{pack}/jp/**/{jp_num:03d}.png', recursive=True) or
                  glob.glob(f'{BASE}/pack{pack}/jp/**/{jp_num}.png', recursive=True) or
                  glob.glob(f'{BASE}/pack{pack}/jp/**/{jp_num:02d} *.gif', recursive=True) or
                  glob.glob(f'{BASE}/pack{pack}/jp/**/{jp_num:02d} *.png', recursive=True))[0]
        kr_src = f'{BASE}/pack{pack}/kr/{kr_name}'
        for region, src in (('EN', en_src), ('JP', jp_src), ('KR', kr_src)):
            ext = src.rsplit('.', 1)[1].lower()
            title = f'Sticker {region} Pack {pack} {char} {cid}.{ext}'
            cats = ''.join(f'\n[[Category:{c} images]]' for c in cat_chars)
            text = ('{{Sticker}}\n[[Category:Stickers]]\n'
                    f'[[Category:{LANG[region]}]]\n'
                    f'[[Category:Pack {pack} stickers]]' + cats)
            items.append({'title': title, 'source': src, 'text': text})
    return items

def main():
    pack = sys.argv[1]
    dry = '--dry-run' in sys.argv
    data = importlib.import_module(f'pack{pack}_data')
    items = build_plan(data)
    for it in items:
        print(('DRY ' if dry else '') + it['title'], '<-', os.path.basename(it['source']))
    if dry:
        return
    summaries = load_summaries()
    site = pywikibot.Site('en', 'stellasora')
    site.login()
    cat = pywikibot.Page(site, f'Category:Pack {pack} stickers')
    if not cat.exists():
        cat.text = '{{Catnav|Stickers}}\n[[Category:Stickers]]'
        cat.save(summary=summaries['category_create_pack'])
    for it in items:
        page = pywikibot.FilePage(site, 'File:' + it['title'])
        if page.exists():
            print('skip (exists):', it['title'])
            continue
        page.upload(it['source'], comment=summaries['file_upload'], text=it['text'],
                    ignore_warnings=True)
        print('uploaded:', it['title'])
    purge_pack(site, pack)

def purge_pack(site, pack):
    """Final step: purge every sticker page in the pack category so the
    wiki serves fresh copies ."""
    cat = pywikibot.Category(site, f'Category:Pack {pack} stickers')
    titles = [p.title() for p in cat.members(member_type='file')]
    for i in range(0, len(titles), 50):
        req = site.simple_request(action='purge', titles='|'.join(titles[i:i + 50]))
        req.submit()
    print(f'purged {len(titles)} pages in Category:Pack {pack} stickers (batched)')

if __name__ == '__main__':
    main()
