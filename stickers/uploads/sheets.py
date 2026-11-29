import os, glob, sys
from PIL import Image, ImageDraw
def sheet(files, out, cols=4, cell=260):
    rows = (len(files) + cols - 1) // cols
    img = Image.new('RGB', (cols * cell, rows * (cell + 22)), 'white')
    d = ImageDraw.Draw(img)
    for i, f in enumerate(files):
        im = Image.open(f)
        try:
            im.seek(getattr(im, 'n_frames', 1) - 1)
            im.convert('RGBA')
        except Exception:
            im = Image.open(f); im.seek(0)
        im = im.convert('RGBA'); im.thumbnail((cell - 8, cell - 8))
        x, y = (i % cols) * cell, (i // cols) * (cell + 22)
        bg = Image.new('RGBA', im.size, (255, 255, 255, 255))
        img.paste(Image.alpha_composite(bg, im).convert('RGB'), (x + 4, y + 4))
        d.text((x + 6, y + cell), os.path.basename(f)[:38], fill='black')
    img.save(out)
    print(out, img.size)
base = sys.argv[1]
en = sorted(glob.glob(base + '/en/**/*.*', recursive=True))
jp = sorted(glob.glob(base + '/jp/**/*.*', recursive=True))
kr = sorted(glob.glob(base + '/kr/*'))
sheet(en, base + '/sheet-en.png'); sheet(jp, base + '/sheet-jp.png'); sheet(kr, base + '/sheet-kr.png', cols=5)
