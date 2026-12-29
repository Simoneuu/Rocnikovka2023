"""Vykresli pozu zapsanou skriptem a ulozi ji jako JSON (natoceni kosti), ktery jde dat do ../../pozy/.

    /opt/homebrew/bin/python3.12 nahled_pozy.py POZA.py [--out SLOZKA] [--name JMENO] [--blend SOUBOR.blend]

POZA.py definuje funkci pose(P), kde P je Poser ze ../simon_pose.py (viz ruce_na_pasku.py a chill_guy.py),
a volitelne cislo USMEV (0-1). Do slozky --out (vychozi: ./nahled) se ulozi:
    JMENO.json           poza (kosti + pripadne '_usmev')
    JMENO_telo.png       osm pohledu na celou postavu
    JMENO_ruce.png       detaily obou rukou ze ctyr stran
    JMENO_vysledek.json  namerene hodnoty (uhly lokti, polohy zapesti, pruniky rukou s telem)
Potrebuje Blender a Python s knihovnou Pillow (systemovy python3 na Macu ji nema). Cestu k Blenderu jde zmenit promennou prostredi BLENDER.
"""
import argparse, json, os, subprocess, sys
from PIL import Image, ImageDraw
ZDE = os.path.dirname(os.path.abspath(__file__))
BLENDER = os.environ.get('BLENDER', '/Applications/Blender.app/Contents/MacOS/Blender')
BLEND = os.path.join(os.path.dirname(os.path.dirname(ZDE)), 'simon_figurka.blend')


def list_obrazku(cesta, polozky, sloupcu):
    ims = [(Image.open(p).convert('RGB'), pop) for p, pop in polozky]
    cw = max(i.width for i, _ in ims); ch = max(i.height for i, _ in ims) + 18; radku = (len(ims) + sloupcu - 1) // sloupcu
    sh = Image.new('RGB', (sloupcu * cw, radku * ch), (255, 255, 255)); d = ImageDraw.Draw(sh)
    for k, (im, pop) in enumerate(ims):
        x = (k % sloupcu) * cw; y = (k // sloupcu) * ch; sh.paste(im, (x, y + 18)); d.text((x + 5, y + 3), pop, fill=(0, 0, 0))
    sh.save(cesta)
    for p, _ in polozky:
        try: os.remove(p)
        except OSError: pass


def main():
    ap = argparse.ArgumentParser(description='Vykresli pozu zapsanou skriptem a ulozi ji jako JSON.')
    ap.add_argument('poza'); ap.add_argument('--out', default=os.path.join(ZDE, 'nahled')); ap.add_argument('--name'); ap.add_argument('--blend', default=BLEND)
    a = ap.parse_args()
    jmeno = a.name or os.path.splitext(os.path.basename(a.poza))[0]
    zadani = dict(poza=os.path.abspath(a.poza), out=os.path.abspath(a.out), jmeno=jmeno)
    pr = subprocess.run([BLENDER, '-b', a.blend, '--python', os.path.join(ZDE, '_nahled_pozy_bl.py'), '--', json.dumps(zadani)], capture_output=True, text=True)
    if 'NAHLED_HOTOVO' not in pr.stdout:
        print('CHYBA v Blenderu:\n' + '\n'.join((pr.stdout + '\n' + pr.stderr).splitlines()[-40:])); sys.exit(1)
    cesta = os.path.join(zadani['out'], jmeno + '_vysledek.json')
    vysl = json.load(open(cesta, encoding='utf-8')); obrazky = {}
    for klic, (soubor, polozky, sloupcu) in vysl.pop('listy', {}).items():
        list_obrazku(soubor, polozky, sloupcu); obrazky[klic] = soubor
    vysl['obrazky'] = obrazky
    json.dump(vysl, open(cesta, 'w', encoding='utf-8'), indent=1, ensure_ascii=False)
    print(json.dumps(vysl, indent=1, ensure_ascii=False))


if __name__ == '__main__':
    main()
