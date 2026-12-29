"""Vyrobi tiskove STL soubory a nahledy pro vsechny pozy ulozene v simon_figurka.blend.

Spusteni (ze slozky figurka/skripty):
    /Applications/Blender.app/Contents/MacOS/Blender -b ../simon_figurka.blend --python vyrob_tisk.py

Pozy i jejich doporucene nastaveni tisku bere z textu ulozeneho v simon_figurka.blend. Kdyz se lisi od souboru ve slozce pozy/
(nekdo zmenil pozu nebo "parametry" v pozy.json a nespustil postav_rig.py), skript se zastavi a nic nezapise.

Vystup: ../tisk/*.stl (milimetry, vodotesne), ../tisk/zprava.json (kontroly kazdeho souboru) a jednotlive pohledy v ../nahledy/_dlazdice,
ktere pak slozi do prehlednych obrazku skript sloz_nahledy.py (potrebuje Python s knihovnou Pillow; systemovy python3 na Macu ji nema):
    /opt/homebrew/bin/python3.12 sloz_nahledy.py
"""
import bpy, sys, os, json, math
sys.dont_write_bytecode = True                          # nenechavat ve slozce skriptu __pycache__
ZDE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, ZDE)
KOREN = os.environ.get('SIMON_KOREN', os.path.dirname(ZDE))
import simon_tisk as T, simon_render as R
from mathutils import Quaternion, Vector

arm = bpy.data.objects['Simon_kostra']; ob = bpy.data.objects['Simon']
pozy = json.loads(bpy.data.texts['simon_pozy.json'].as_string())
PLAN = json.load(open(os.path.join(KOREN, 'pozy', 'pozy.json'), encoding='utf-8'))      # poradi, soubory a co tisknout
# pozy se berou z textu ulozeneho v simon_figurka.blend; kdyz se od souboru ve slozce pozy/ lisi, je soubor .blend stary
for polozka in PLAN:
    na_disku = json.load(open(os.path.join(KOREN, 'pozy', polozka['soubor']), encoding='utf-8'))
    v_blendu = {kl: h for kl, h in pozy.get(polozka['nazev'], {}).items() if kl != '_tisk'}
    tisk_v_blendu = pozy.get(polozka['nazev'], {}).get('_tisk') or {}
    if polozka['nazev'] not in pozy or v_blendu != na_disku or tisk_v_blendu != (polozka.get('parametry') or {}):
        raise SystemExit('[vyrob_tisk] Póza "%s" nebo její nastavení tisku v simon_figurka.blend neodpovídá souborům pozy/%s a pozy/pozy.json. '
                         'Nejdřív znovu spusť postav_rig.py (pózy uložené jen tlačítkem v panelu tím zmizí, viz NAVOD.md).' % (polozka['nazev'], polozka['soubor']))

PRESETY = {
    'klicenka': dict(vyska_mm=60.0, voxel_mm=0.12, decimace=0.35, nafouknuti_mm=0.12, uzavreni_mm=0.12, otevreni_mm=0.2, zesileni_mm=0.15, zesileni_palcu=1.0, zesileni_nohou_mm=0.25, ruce_meritko=1.0, ocko=True, ocko_dira_mm=4.5, ocko_tl_mm=2.5, podstavec=True, podstavec_tl_mm=2.0, podstavec_okraj_mm=1.2),
    'figurka': dict(vyska_mm=150.0, voxel_mm=0.25, decimace=0.30, nafouknuti_mm=0.05, uzavreni_mm=0.15, otevreni_mm=0.25, zesileni_mm=0.15, zesileni_palcu=1.0, zesileni_nohou_mm=0.0, ruce_meritko=1.0, ocko=False, ocko_dira_mm=4.5, ocko_tl_mm=2.5, podstavec=True, podstavec_tl_mm=3.0, podstavec_okraj_mm=5.0),
}
if os.environ.get('SIMON_PRESETY'):
    for k_, v_ in json.loads(os.environ['SIMON_PRESETY']).items(): PRESETY[k_].update(v_)


def log(*a):
    print('[vyrob_tisk]', *a); sys.stdout.flush()


def nastav_pozu(data):
    for pb in arm.pose.bones:
        pb.rotation_mode = 'QUATERNION'
        d = data.get(pb.name)
        pb.rotation_quaternion = Quaternion(d['q']) if d else Quaternion()
        pb.scale = d.get('s', (1, 1, 1)) if d else (1, 1, 1)
        pb.location = d.get('l', (0, 0, 0)) if d else (0, 0, 0)
    T.nastav_usmev(ob, data.get('_usmev', 0.0))
    bpy.context.view_layer.update()


os.makedirs(os.path.join(KOREN, 'tisk'), exist_ok=True); os.makedirs(os.path.join(KOREN, 'nahledy'), exist_ok=True)
TMP = os.path.join(KOREN, 'nahledy', '_dlazdice'); os.makedirs(TMP, exist_ok=True)      # jednotlive pohledy; slozi je sloz_nahledy.py
zprava = {}; dlazdice = {}
for o in (bpy.data.objects.get('Kamera'), bpy.data.objects.get('Slunce')):
    if o: o.hide_render = True
R.setup(res=(600, 800))

for polozka in PLAN:
    nazev = polozka['nazev']; kod = os.path.splitext(polozka['soubor'])[0]
    nastav_pozu(pozy[nazev])
    # --- barevne nahledy pozy
    ob.hide_render = False
    R.svetla(1.0, False)
    fl = []
    for v, lab in (('front', 'zepredu'), ('q_fl', 'zleva'), ('left', 'z boku'), ('q_br', 'zezadu')):
        f = os.path.join(TMP, '%s_%s.png' % (kod, v)); R.render_view(f, v, center=(0.02, 0, 0.90), height=1.92, res=(600, 800)); fl.append(f)
    dlazdice[kod] = {'poza': fl, 'nazev': nazev}
    ob.hide_render = True
    for typ in polozka.get('tisk', ['klicenka', 'figurka']):
        p = dict(PRESETY[typ]); p.update(polozka.get('parametry', {}).get(typ, {}))
        tob, z = T.priprav_tisk(ob, arm, jmeno='Simon_tisk', **p)
        jm = '%s_%s_%dmm.stl' % (typ, kod, round(p['vyska_mm']))
        cesta = T.export_stl(tob, os.path.join(KOREN, 'tisk', jm), z['mm_na_jednotku'])
        k = z['kontroly']
        zprava[jm] = dict(poza=nazev, typ=typ, usmev=pozy[nazev].get('_usmev', 0.0), parametry=p, kontroly=k, vady=z['vady'], ocko=z.get('ocko'), podstavec=z.get('podstavec'), spodek=z['spodek'], stabilita=z['stabilita'], usazeni_na_zem_mm=z['usazeni_na_zem_mm'], tloustka_mm=z['tloustka_mm'], tloustka_oblasti_mm=z['tloustka_oblasti_mm'], vyhlazeni_podpazi=z.get('vyhlazeni_podpazi'), ruce_zmensene_v_poze=z.get('ruce_zmensene_v_poze'),
                          poznamka='Soubor STL je posunuty tak, ze spodek lezi na z = 0; hodnoty z_min/z_max v teto zprave jsou v souradnicich postavy (podrazky na z = 0).', velikost_MB=round(os.path.getsize(cesta) / 1e6, 1))
        log(jm, '| v poradku', k['v_poradku'], '| protinani', k['protinajici_se_pary'], '| %.1f x %.1f x %.1f mm' % tuple(k['rozmer_mm']), '| %.1f cm3' % k['objem_cm3'], '| troj.', k['trojuhelniku'], '| ocko', z.get('ocko'), '| %.1f MB' % zprava[jm]['velikost_MB'])
        assert k['v_poradku'], 'model %s neprosel kontrolou: %s' % (jm, z['vady'])
        # --- nahled vytisku (matna hlina)
        tob.data.materials.clear(); tob.data.materials.append(R.hlineny_material())
        R.svetla(0.8, True)
        zs = [v.co.z for v in tob.data.vertices]; cz = (min(zs) + max(zs)) / 2; hh = (max(zs) - min(zs)) * 1.06
        fl = []
        for v in ('front', 'q_fl', 'left', 'q_br'):
            f = os.path.join(TMP, '%s_%s_%s.png' % (typ, kod, v)); R.render_view(f, v, center=(0.02, 0, cz), height=hh, res=(600, 800)); fl.append(f)
        dlazdice[kod][typ] = fl
        tob.data.materials.clear(); tob.data.materials.append(R.tloustka_material(lo=0.4, hi=1.6)); R.svetla(0.5, False)
        fl = []
        for v in ('front', 'q_fl', 'left', 'q_br'):
            f = os.path.join(TMP, '%s_%s_tl_%s.png' % (typ, kod, v)); R.render_view(f, v, center=(0.02, 0, cz), height=hh, res=(600, 800)); fl.append(f)
        dlazdice[kod][typ + '_tloustka'] = fl
        d = tob.data; bpy.data.objects.remove(tob, do_unlink=True); bpy.data.meshes.remove(d)
    ob.hide_render = False

nastav_pozu({})
json.dump(zprava, open(os.path.join(KOREN, 'tisk', 'zprava.json'), 'w'), indent=1, ensure_ascii=False, default=str)
json.dump(dlazdice, open(os.path.join(TMP, 'dlazdice.json'), 'w'), indent=1, ensure_ascii=False)
log('HOTOVO', len(zprava), 'souboru STL | dlazdice:', os.path.join(TMP, 'dlazdice.json'))
print('DLAZDICE=' + os.path.join(TMP, 'dlazdice.json'))
