"""Vyrobi samostatny soubor chill_guy_zivotni_velikost.blend: Simon v poze Chill guy v meritku 1:1, uzavrena sit pripravena
na rozdeleni na dily a 3D tisk, s barevnou texturou skenu a panelem "Chill guy 1:1" (deleni na dily, viz dily.py).

Spusteni (ze slozky figurka/skripty):
    /Applications/Blender.app/Contents/MacOS/Blender -b ../simon_figurka.blend --python zivotni_velikost.py

Postup: poza Chill guy (vcetne usmevu) -> spojeni vsech casti do jednoho telesa pres objemovou mrizku 1,5 mm (rukavy a schovane
ruce uz neprochazeji telem) -> rovne podrazky -> vyhlazeni zoubku od mrizky -> zjednoduseni -> kontroly -> prenos textury ze skenu
-> novy soubor -> zkusebni rozdeleni na dily a nahled ../nahledy/chill_guy_zivotni_velikost.png (do souboru se neuklada).
"""
import bpy, sys, os, json, time
import numpy as np
from mathutils import Vector, Matrix, Quaternion
from mathutils.bvhtree import BVHTree
sys.dont_write_bytecode = True
ZDE = os.environ.get('SIMON_SKRIPTY', os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0, ZDE)
KOREN = os.path.dirname(ZDE)
OUT = os.environ.get('SIMON_OUT', os.path.join(KOREN, 'chill_guy_zivotni_velikost.blend'))
POZA = 'Chill guy'; MODEL = 'Chill_guy_1_1'
VOXEL_MM = float(os.environ.get('SIMON_VOXEL', 1.5)); DECIMACE = float(os.environ.get('SIMON_DECIMACE', 0.2)); HLAZENI = int(os.environ.get('SIMON_HLAZENI', 8))
import simon_tisk as T


def log(*a):
    print('[zivotni]', *a); sys.stdout.flush()


# ------------------------------------------------------------------ 1) poza
arm = bpy.data.objects['Simon_kostra']; ob = bpy.data.objects['Simon']; me = ob.data
data = json.loads(bpy.data.texts['simon_pozy.json'].as_string())[POZA]
for pb in arm.pose.bones:
    pb.rotation_mode = 'QUATERNION'; d = data.get(pb.name)
    pb.rotation_quaternion = Quaternion(d['q']) if d else Quaternion()
    pb.scale = d.get('s', (1, 1, 1)) if d else (1, 1, 1); pb.location = d.get('l', (0, 0, 0)) if d else (0, 0, 0)
T.nastav_usmev(ob, data.get('_usmev', 0.0)); bpy.context.view_layer.update()
zs = [v.co.z for v in me.vertices]; VYSKA = (max(zs) - min(zs)) * 1000.0          # vyska skenu (s botami a vlasy) v mm

# ------------------------------------------------------------------ 2) jedno uzavrene teleso v meritku 1:1
t0 = time.time()
tob, z = T.priprav_tisk(ob, arm, jmeno=MODEL, vyska_mm=VYSKA, voxel_mm=VOXEL_MM, decimace=DECIMACE, nafouknuti_mm=0.0, uzavreni_mm=1.0, otevreni_mm=1.0, zesileni_mm=0.0,
                        zesileni_palcu=1.0, zesileni_nohou_mm=0.0, ruce_meritko=1.0, vyhlazeni_podpazi=25, hlazeni_site=HLAZENI, rez_podlahy_mm=3.0, zaobleni=0, ocko=False, podstavec=False)
k = z['kontroly']
log('teleso: %d trojuhelniku, rozmer %s mm, objem %.1f l, v poradku %s, protinani %d, skorepin %s, vyhlazeni zoubku %s, vyhlazeni podpazi %s, stojí %s (rezerva %s mm), %.0f s' % (
    k['trojuhelniku'], [round(x) for x in k['rozmer_mm']], k['objem_cm3'] / 1000.0, k['v_poradku'], k['protinajici_se_pary'], z['uklid'], z.get('hlazeni_site'), z.get('vyhlazeni_podpazi'), z['stabilita'].get('stoji'), z['stabilita'].get('rezerva_mm'), time.time() - t0))
assert k['v_poradku'], z['vady']
assert abs(z['mm_na_jednotku'] - 1000.0) < 1e-3

# ------------------------------------------------------------------ 3) textura: kazdy trojuhelnik si vezme barvu z nejblizsi plosky napozovaneho skenu
t0 = time.time()
dg = bpy.context.evaluated_depsgraph_get(); dg.update(); ev = ob.evaluated_get(dg); em = ev.to_mesh()
co = [v.co.copy() for v in em.vertices]; ev.to_mesh_clear()
posuny, _, _ = T._vyhlazeni_podpazi(ob, co, 25, arm); C = np.array([tuple(c) for c in co]) + posuny
me.calc_loop_triangles(); TR = np.array([t.vertices for t in me.loop_triangles]); LT = np.array([t.loops for t in me.loop_triangles])
UV = np.empty(len(me.loops) * 2, np.float32); me.uv_layers.active.data.foreach_get('uv', UV); UV = UV.reshape(-1, 2).astype(np.float64)
bvh = BVHTree.FromPolygons([Vector(c) for c in C], [tuple(t) for t in TR], epsilon=0.0)
A = C[TR[:, 0]]; E1 = C[TR[:, 1]] - A; E2 = C[TR[:, 2]] - A; Ns = np.cross(E1, E2); Ns /= np.maximum(np.linalg.norm(Ns, axis=1), 1e-12)[:, None]
m2 = tob.data; V = np.empty(len(m2.vertices) * 3, np.float32); m2.vertices.foreach_get('co', V); V = V.reshape(-1, 3).astype(np.float64)
P = np.array([p.vertices for p in m2.polygons]); assert P.shape[1] == 3
cen = V[P].mean(axis=1); Nt = np.cross(V[P[:, 1]] - V[P[:, 0]], V[P[:, 2]] - V[P[:, 0]]); Nt /= np.maximum(np.linalg.norm(Nt, axis=1), 1e-12)[:, None]


def najdi(c, nt):
    """Ploska skenu, ktera patri k bodu c na povrchu s normalou nt: (ploska, vzdalenost, nejblizsi bod na ni)."""
    c = Vector(c); q, _, fi, d0 = bvh.find_nearest(c); s0 = float(Ns[fi] @ nt); best = (d0 + 0.004 * (1.0 - s0), fi, d0, q)
    if s0 < 0.5:                                                # jina strana zahybu: zkusit i ostatni plosky v okoli
        for q, _, fj, dj in bvh.find_nearest_range(c, d0 + 0.004):
            sk = dj + 0.004 * (1.0 - float(Ns[fj] @ nt))
            if sk < best[0]: best = (sk, fj, dj, q)
    return best[1], best[2], best[3]


d00 = (E1 * E1).sum(1); d01 = (E1 * E2).sum(1); d11 = (E2 * E2).sum(1); det = np.maximum(d00 * d11 - d01 * d01, 1e-18)


def uv_bodu(s, q, mez=None):
    """Souradnice v texture pro body q podle roviny plosky skenu s (mimo plosku pokracuji dal)."""
    w = q - A[s]; a = (w * E1[s]).sum(-1); b = (w * E2[s]).sum(-1)
    v_ = (d11[s] * a - d01[s] * b) / det[s]; w_ = (d00[s] * b - d01[s] * a) / det[s]
    if mez is not None: v_ = np.clip(v_, -mez, 1 + mez); w_ = np.clip(w_, -mez, 1 + mez)
    return (1 - v_ - w_)[..., None] * UV[LT[s, 0]] + v_[..., None] * UV[LT[s, 1]] + w_[..., None] * UV[LT[s, 2]]


zdroj = np.zeros(len(P), np.int64); vzd = np.zeros(len(P))
for i in range(len(P)): zdroj[i], vzd[i], _ = najdi(cen[i], Nt[i])
uv_nove = np.stack([uv_bodu(zdroj, V[P[:, r]], 1.0) for r in range(3)], axis=1)
# trojuhelnik pres hranici dvou kusu textury by ukazal cizi barvu (cerny nebo svetly flicek): takove najit, porovnat s barvou skenu
# ve 28 bodech a vzit tu plosku ze sousedstvi (nebo jednu barvu pro cely trojuhelnik), ktera skenu odpovida nejlip
obr = me.materials[0].node_tree.nodes; obr = next(n.image for n in obr if n.type == 'TEX_IMAGE' and n.image); SIR, VYS = obr.size
PX = np.empty(SIR * VYS * 4, np.float32); obr.pixels.foreach_get(PX); PX = (PX.reshape(VYS, SIR, 4)[:, :, :3] * 255).astype(np.uint8)
barva = lambda uv: PX[np.clip((uv[..., 1] * VYS).astype(int), 0, VYS - 1), np.clip((uv[..., 0] * SIR).astype(int), 0, SIR - 1)].astype(np.float64) / 255.0
Nv = np.zeros_like(V)
for r in range(3): np.add.at(Nv, P[:, r], Nt)
Nv /= np.maximum(np.linalg.norm(Nv, axis=1), 1e-12)[:, None]
sv = np.zeros(len(V), np.int64); qv = np.zeros_like(V)
for i in range(len(V)): f_, _, q_ = najdi(V[i], Nv[i]); sv[i] = f_; qv[i] = q_
uv_v = uv_bodu(sv, qv); skok = np.max([np.linalg.norm((uv_nove[:, r] - uv_v[P[:, r]]) * (SIR, VYS), axis=1) for r in range(3)], axis=0)
rizik = np.nonzero(skok > 4.0)[0]
VAHY = np.array([(a, b, 6 - a - b) for a in range(7) for b in range(7 - a)], float) / 6.0; VAHY = VAHY * 0.98 + 0.02 / 3.0
BODY = np.einsum('kr,trc->tkc', VAHY, V[P[rizik]]); FB = np.zeros(BODY.shape[:2], np.int64); QB = np.zeros_like(BODY)
for i, t in enumerate(rizik):
    for k_ in range(len(VAHY)): FB[i, k_], _, QB[i, k_] = najdi(BODY[i, k_], Nt[t])
UB = uv_bodu(FB, QB); CIL = barva(UB)                          # kde v texture tyhle body doopravdy jsou a jakou tam maji barvu


def chyba(uv3, i):
    e = np.abs(barva(VAHY @ uv3) - CIL[i]).max(1); return float(e.mean() + e.max()) / 2


zmeneno = jedna = 0; pred = np.array([chyba(uv_nove[t], i) for i, t in enumerate(rizik)]); po = pred.copy()
for i in np.nonzero(pred > 0.02)[0]:
    t = rizik[i]; roh = V[P[t]]; nej = (pred[i], None)
    for fi in dict.fromkeys(FB[i].tolist()):
        uv3 = uv_bodu(np.full(3, fi), roh); e = chyba(uv3, i)
        if e < nej[0] - 1e-9: nej = (e, uv3)
    if nej[0] > 0.03:                                           # zadna ploska nesedi: jedna barva (ta, ktera je barvam v trojuhelniku nejbliz)
        k_ = int(np.abs(CIL[i][:, None] - CIL[i][None]).max(2).mean(1).argmin()); uv3 = np.repeat(UB[i, k_][None], 3, 0); e = chyba(uv3, i)
        if e < nej[0] - 0.01: nej = (e, uv3); jedna += 1
    if nej[1] is not None: uv_nove[t] = nej[1]; zmeneno += 1; po[i] = nej[0]
log('hranice textury: overeno %d trojuhelniku, zmeneno %d (z toho jednou barvou %d) | s cizi barvou (chyba nad 0,1) %d -> %d, nejvic %.2f -> %.2f' % (len(rizik), zmeneno, jedna, (pred > 0.1).sum(), (po > 0.1).sum(), pred.max(), po.max()))
if os.environ.get('SIMON_LADENI'):
    for i in np.argsort(-po)[:12]: log('   zbyva', np.round(cen[rizik[i]], 3), 'chyba %.2f' % po[i], 'rozptyl barev skenu %.2f' % CIL[i].std(0).max())
ul = m2.uv_layers.new(name='UVMap')
ls = np.array([p.loop_start for p in m2.polygons]); alluv = np.zeros((len(m2.loops), 2), np.float32)
for r in range(3): alluv[ls + r] = uv_nove[:, r]
ul.data.foreach_set('uv', alluv.ravel())
log('textura prenesena: vzdalenost od skenu median %.2f mm, 99 %% do %.2f mm, nejvic %.1f mm, %.0f s' % (np.median(vzd) * 1000, np.percentile(vzd, 99) * 1000, vzd.max() * 1000, time.time() - t0))
for a in list(m2.attributes):
    if a.name.startswith('tisk') or a.name.startswith('tloustka'): m2.attributes.remove(a)
m2.materials.clear(); m2.materials.append(me.materials[0])
for p in m2.polygons: p.use_smooth = True
tob.name = MODEL; m2.name = MODEL
# pocatek mezi chodidla: podrazky na z = 0, stred mezi botami na x = 0 (nezavisi na poloze pazi, takze sedi konstanty v dily.py)
podr = V[V[:, 2] < V[:, 2].min() + 0.01]; posun = Vector((-float(podr[:, 0].min() + podr[:, 0].max()) / 2, 0.0, -float(V[:, 2].min()))); m2.transform(Matrix.Translation(posun)); m2.update(); tob.matrix_world.identity()
VYSKA_CM = round(float(V[:, 2].max() - V[:, 2].min()) * 100, 1)
log('posunuto o', [round(x, 4) for x in posun], '| vyska', VYSKA_CM, 'cm')

# ------------------------------------------------------------------ 4) novy soubor
import tempfile, shutil
TMP_DIR = tempfile.mkdtemp(); TMP = os.path.join(TMP_DIR, 'chill_guy_model.blend')      # vlastni docasna slozka (tu z Blenderu nove nastaveni smaze)
bpy.data.libraries.write(TMP, {tob}, compress=False)
bpy.ops.wm.read_factory_settings(use_empty=True)
with bpy.data.libraries.load(TMP) as (src, dst): dst.objects = list(src.objects)
shutil.rmtree(TMP_DIR, ignore_errors=True)
ob = dst.objects[0]; sc = bpy.context.scene; sc.name = 'Chill guy 1:1'
kol = bpy.data.collections.new('Model 1:1'); sc.collection.children.link(kol); kol.objects.link(ob)
sc.unit_settings.system = 'METRIC'; sc.unit_settings.scale_length = 1.0; sc.unit_settings.length_unit = 'CENTIMETERS'
sc.view_settings.view_transform = 'Standard'; sc.render.filepath = '//'      # stejne barvy jako v simon_figurka.blend
img = bpy.data.images[0]; assert img.packed_file is not None, 'textura neni zabalena v souboru'
img.filepath_raw = '//simon_textura.jpg'                          # textura je zabalena v souboru, cesta je jen popisek
for zabaleny in img.packed_files: zabaleny.filepath = '//simon_textura.jpg'
ob['vyska_cm_puvodni'] = VYSKA_CM

zdroj = open(os.path.join(ZDE, 'dily.py'), encoding='utf-8').read()
hlavicka = '''# NASTROJ NA ROZDELENI MODELU: panel "Chill guy 1:1" ve 3D okne (klavesa N -> zalozka "Chill guy")
# Kdyz panel nevidis: nahore zvol zalozku "Scripting", v hlavicce textoveho editoru rozbal seznam textu (ikona vlevo od "New"),
# vyber chill_guy_dily.py a klikni na sipku (Run Script), nebo zmackni Alt+P (na Macu Option+P).
# (Blender pri otevreni souboru skripty automaticky nespousti, dokud to nepovolis tlacitkem "Allow Execution".)
'''
txt = bpy.data.texts.new('chill_guy_dily.py'); txt.write(hlavicka + zdroj); txt.use_module = True
bpy.data.texts.new('PRECTI_ME.txt').write('''CHILL GUY V ZIVOTNI VELIKOSTI (1 jednotka = 1 m)

Model je jedno plne uzavrene teleso, vysoke %s cm i s botami a vlasy. Jde rovnou rezat na dily.

Panel: vpravo ve 3D okne vyber zalozku "Chill guy" (kdyz postranni panel nevidis, zmackni N).
0) Vyska: podle skenu %s cm. Kdyz to nesedi, prepis ji a model se zvetsi nebo zmensi.
1) Zadej nejvetsi dil podle sve tiskarny a klikni na "1. Navrhnout rezy". Obdelniky, ktere se objevi kolem postavy, jsou rezy.
   Muzes je posunout (G), otocit (R), smazat (X) i pridat (Shift+D). Obdelnik musi zakryvat vetsinu mista, ktere ma rozriznout.
   Nove kliknuti na tlacitko 1 tvoje upravy rezu smaze.
2) "2. Rozdelit na dily": vzniknou uzavrene dily s otvory na spojovaci koliky. Puvodni model zustane, jen se schova.
3) "3. Exportovat dily (STL)": ulozi dily v milimetrech do slozky "chill_guy_dily" vedle tohoto souboru. Prida jejich seznam
   (seznam_dilu.csv) a postup, v jakem poradi je slepit (postup_lepeni.txt). Predchozi export v te slozce nahradi.
Tlacitka 1 a 2 pracuji asi 10 az 25 vterin a Blender mezitim nereaguje. To je v poradku, jen pockej.
"Rozlozit / slozit dily" ukaze, jak do sebe patri, i s nazvy dilu. "Smazat dily a ukazat model" vrati cely model i s rezy.
"Ulozit cely model (STL)" ulozi jeden soubor v milimetrech, kdyz chces model rozriznout az ve sliceru (nastroj Cut).

Oci, tkanicky, logo a svy jsou jen v barevne texture, ne v tvaru. Na vytisku je musis namalovat.
Spara pod hlavou vede po krku a pod celisti a je na nem videt. Po slepeni ji zatmel a prebarvi.
POZOR: hotova postava vazi pres 10 kg a snadno se prevrhne dozadu. Prisroubuj ji k desce nebo ji pripevni ke zdi.
Podrobnosti jsou v souboru NAVOD.md ve stejne slozce.
''' % (str(VYSKA_CM).replace('.', ','), str(VYSKA_CM).replace('.', ',')))

# po otevreni souboru rovnou barevny model zepredu a otevreny postranni panel
for okno in bpy.data.screens:
    for area in okno.areas:
        if area.type != 'VIEW_3D': continue
        sp = area.spaces.active; sp.shading.type = 'MATERIAL'; sp.shading.wireframe_color_type = 'OBJECT'; sp.show_region_ui = True; r3 = sp.region_3d
        r3.view_perspective = 'PERSP'; r3.view_location = (0.0, 0.0, 0.88); r3.view_distance = 3.6; r3.view_rotation = Matrix.Rotation(0.25, 3, 'Z').to_quaternion() @ Matrix.Rotation(1.50, 3, 'X').to_quaternion()
ob.select_set(True); bpy.context.view_layer.objects.active = ob
os.makedirs(os.path.dirname(OUT), exist_ok=True)
bpy.ops.wm.save_as_mainfile(filepath=OUT, compress=True)
log('ULOZENO', OUT, '%.1f MB' % (os.path.getsize(OUT) / 1e6), '| objekty', [o.name for o in bpy.data.objects], '| texty', [t.name for t in bpy.data.texts])

# ------------------------------------------------------------------ 5) zkusebni rozdeleni a nahled (uz se neuklada)
import dily, simon_render as R
assert abs(dily.CHILL_Nastaveni.__annotations__['vyska_cm'].keywords['default'] - VYSKA_CM) < 0.05, 'vychozi vyska v dily.py nesedi s modelem (%s cm)' % VYSKA_CM
dily.register(); n = sc.chill
assert bpy.ops.chill.navrhni() == {'FINISHED'} and bpy.ops.chill.rozdel() == {'FINISHED'}, n.zprava
log('zkusebni rozdeleni:', n.zprava)
NAHLED = os.environ.get('SIMON_NAHLED', os.path.join(KOREN, 'nahledy', 'chill_guy_zivotni_velikost.png'))
bpy.ops.chill.rozloz(); ob.hide_set(False); ob.hide_render = False; ob.location.x = -1.95
sedy = ob.copy(); sedy.data = ob.data.copy(); sc.collection.objects.link(sedy); sedy.location.x = -1.20      # takhle vypada vytisk bez barvy
sedy.data.materials.clear(); sedy.data.materials.append(R.hlineny_material())
R.setup(res=(1620, 1300)); R.svetla(1.0, False)
for a in dir(sc.render):                                          # do obrazku nezapisovat cestu k souboru, cas a dalsi udaje
    if a.startswith('use_stamp_'): setattr(sc.render, a, False)
R.render_view(NAHLED, (0.12, -1, 0.10), center=(-0.90, 0, 1.10), height=2.45, res=(1620, 1300))
log('nahled', NAHLED)
