"""Slozi jednotlive pohledy z ../nahledy/_dlazdice do prehlednych obrazku ../nahledy/*.png (potrebuje Pillow)."""
import json, os, shutil, sys
from PIL import Image, ImageDraw, ImageFont
ZDE = os.path.dirname(os.path.abspath(__file__)); KOREN = os.environ.get('SIMON_KOREN', os.path.dirname(ZDE))
NAH = os.path.join(KOREN, 'nahledy'); TMP = os.path.join(NAH, '_dlazdice')
D = json.load(open(os.path.join(TMP, 'dlazdice.json'), encoding='utf-8'))


def pismo(vel):
    for f in ('/System/Library/Fonts/Supplemental/Arial.ttf', '/System/Library/Fonts/Helvetica.ttc', '/Library/Fonts/Arial.ttf'):
        try: return ImageFont.truetype(f, vel)
        except Exception: pass
    return ImageFont.load_default()


def radek(soubory, vyska):
    ims = [Image.open(f).convert('RGB') for f in soubory]
    ims = [im.resize((round(im.width * vyska / im.height), vyska), Image.LANCZOS) for im in ims]
    r = Image.new('RGB', (sum(i.width for i in ims), vyska), (247, 247, 247)); x = 0
    for im in ims: r.paste(im, (x, 0)); x += im.width
    return r


def list_s_popisky(radky, cesta, titulek):
    """radky = [(popisek, obrazek_radku)]"""
    W = max(r.width for _, r in radky); pasek = 44; hlav = 64
    H = hlav + sum(r.height + pasek for _, r in radky)
    sh = Image.new('RGB', (W, H), (255, 255, 255)); d = ImageDraw.Draw(sh)
    d.text((16, 14), titulek, fill=(20, 20, 20), font=pismo(34)); y = hlav
    for pop, r in radky:
        d.rectangle([0, y, W, y + pasek], fill=(236, 238, 242)); d.text((16, y + 9), pop, fill=(40, 40, 40), font=pismo(24)); y += pasek
        sh.paste(r, (0, y)); y += r.height
    sh.save(cesta, optimize=True); print('ulozeno', cesta, sh.size)


prehled = []
for kod, x in D.items():
    radky = [('Póza na textuře skenu', radek(x['poza'], 640))]
    if 'klicenka' in x: radky.append(('Klíčenka 60 mm – takhle vypadá tiskový model (s očkem a podstavcem)', radek(x['klicenka'], 640)))
    if 'figurka' in x: radky.append(('Figurka 150 mm – tiskový model s podstavcem', radek(x['figurka'], 640)))
    list_s_popisky(radky, os.path.join(NAH, kod + '.png'), x['nazev'])
    tl = [(('Klíčenka 60 mm' if t == 'klicenka' else 'Figurka 150 mm') + ' – tloušťka stěn: zelená ≥ 1,6 mm, žlutá ≈ 1 mm, červená < 0,4 mm', radek(x[t + '_tloustka'], 520)) for t in ('klicenka', 'figurka') if t + '_tloustka' in x]
    if tl: list_s_popisky(tl, os.path.join(NAH, kod + '_tloustka.png'), x['nazev'] + ' – mapa tloušťky')
    prehled.append((x['nazev'], radek([x['poza'][0], x['poza'][1]] + ([x['klicenka'][0], x['klicenka'][1]] if 'klicenka' in x else [x['figurka'][0], x['figurka'][1]]), 560)))
list_s_popisky(prehled, os.path.join(NAH, 'prehled.png'), 'Šimon – pózy a tiskové modely')
if '--nechat' not in sys.argv:
    shutil.rmtree(TMP, ignore_errors=True)
