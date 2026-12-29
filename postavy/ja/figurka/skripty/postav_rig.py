"""Postavi soubor simon_figurka.blend z puvodniho Mixamo FBX.

Spusteni (ze slozky figurka/skripty):
    /Applications/Blender.app/Contents/MacOS/Blender -b --python postav_rig.py

Co dela:
  1. naimportuje ../../simonFBX2anim/Idle.fbx (sit skenu + kostra Mixamo s vahami), bez animace
  2. srovna meritko a natoceni (1 jednotka = 1 metr, postava se diva do -Y, stoji na z=0)
  3. svari duplicitni vrcholy na svech textury, odrizne zbytky podlahy ze skeneru, zaslepi podrazky
     a prebarvi bila mista na vnitrni strane loktu, kam skener nevidel
  4. zapne zachovani objemu pri ohybu, uklidi kosti do skupin, vytvori cisty material s texturou
     a prida tvarovy klic "Úsměv" (zvednute koutky ust; kostra Mixamo nema kosti obliceje, takze vyraz jinak zmenit nejde)
  5. ulozi hotove pozy (pozy/*.json) jako tlacitka v panelu i jako pozy v knihovne poz Blenderu
  6. vlozi do souboru nastroje (panel "Simon": pozy + export STL pro 3D tisk)
"""
import bpy, bmesh, sys, math, os, json
import numpy as np
from mathutils import Matrix, Vector, Quaternion, kdtree

sys.dont_write_bytecode = True                                 # nenechavat ve slozce skriptu __pycache__
ZDE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ZDE)
KOREN = os.path.dirname(ZDE)                                   # slozka figurka/
SRC = os.environ.get('SIMON_FBX', os.path.join(os.path.dirname(KOREN), 'simonFBX2anim', 'Idle.fbx'))
OUT = os.environ.get('SIMON_OUT', os.path.join(KOREN, 'simon_figurka.blend'))
POZY_DIR = os.environ.get('SIMON_POZY', os.path.join(KOREN, 'pozy'))
Z_REZ = 0.013          # kolik metru odriznout zespodu (podlaha skeneru byla na ~3.6 mm, jeji zbytky saha ly do ~12 mm)

import simon_tisk, simon_render


def log(*a):
    print('[postav_rig]', *a); sys.stdout.flush()


# ------------------------------------------------------------------ 1) import
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.fbx(filepath=SRC, use_anim=False)
arm = next(o for o in bpy.data.objects if o.type == 'ARMATURE')
me_ob = next(o for o in bpy.data.objects if o.type == 'MESH')
me = me_ob.data
log('import:', len(me.vertices), 'vrcholu,', len(me.polygons), 'ploch,', len(arm.data.bones), 'kosti,', len(me_ob.vertex_groups), 'skupin vah')
assert len(arm.data.bones) == 65 and len(me.polygons) == 75000


def eval_coords(ob):
    dg = bpy.context.evaluated_depsgraph_get(); dg.update()
    ev = ob.evaluated_get(dg); m = ev.to_mesh()
    co = np.empty(len(m.vertices) * 3, np.float32); m.vertices.foreach_get('co', co); co = co.reshape(-1, 3).astype(np.float64)
    Mw = np.array(ev.matrix_world); co = co @ Mw[:3, :3].T + Mw[:3, 3]
    ev.to_mesh_clear(); return co


def zkusebni_poza(on=True):
    for name, ax, deg in [('mixamorig:LeftArm', (1, 0, 0), 40), ('mixamorig:LeftForeArm', (0, 0, 1), 70), ('mixamorig:RightArm', (0, 1, 0), 55), ('mixamorig:Spine1', (0, 1, 0), 20),
                          ('mixamorig:RightUpLeg', (1, 0, 0), -35), ('mixamorig:Head', (0, 0, 1), 25), ('mixamorig:LeftHandIndex1', (1, 0, 0), 50)]:
        pb = arm.pose.bones[name]; pb.rotation_mode = 'QUATERNION'
        pb.rotation_quaternion = Quaternion(ax, math.radians(deg)) if on else Quaternion()
    bpy.context.view_layer.update()


def max_vzdalenost(a, b):
    kd = kdtree.KDTree(len(a))
    for i, c in enumerate(a): kd.insert(c, i)
    kd.balance()
    return max(kd.find(c)[2] for c in b)


klid0 = eval_coords(me_ob); zkusebni_poza(True); poza0 = eval_coords(me_ob); zkusebni_poza(False)

# ------------------------------------------------------------------ 2) transformace do dat (meritko 1, bez rotace)
Mw = me_ob.matrix_world.copy()
me_ob.parent = None
me.transform(Mw); me_ob.matrix_world = Matrix.Identity(4)
arm.data.transform(arm.matrix_world.copy()); arm.matrix_world = Matrix.Identity(4)
me_ob.parent = arm; me_ob.matrix_parent_inverse = Matrix.Identity(4)
bpy.context.view_layer.update()
klid1 = eval_coords(me_ob); zkusebni_poza(True); poza1 = eval_coords(me_ob); zkusebni_poza(False)
d1 = np.abs(klid1 - klid0).max(); d2 = np.abs(poza1 - poza0).max()
log('po aplikaci transformaci: rozdil v klidu %.1e m, v poze %.1e m' % (d1, d2))
assert d1 < 1e-4 and d2 < 1e-4

# ------------------------------------------------------------------ 3a) svareni svu textury
n0 = len(me.vertices)
bm = bmesh.new(); bm.from_mesh(me)
bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-6)
bm.to_mesh(me); bm.free()
for nm in ('custom_normal', 'sharp_edge', 'sharp_face'):
    at = me.attributes.get(nm)
    if at: me.attributes.remove(at)
me.update()
zkusebni_poza(True); poza2 = eval_coords(me_ob); zkusebni_poza(False)
dd = max(max_vzdalenost(poza1, poza2), max_vzdalenost(poza2, poza1))
log('svareni svu: %d -> %d vrcholu; zmena deformace %.1e m' % (n0, len(me.vertices), dd))
assert dd < 1e-4

# ------------------------------------------------------------------ 3b) odriznuti zbytku podlahy, zaslepeni podrazek, postava na z=0
img = next(i for i in bpy.data.images if i.size[0] >= 4096)
# textura je zabalena v souboru, cesty jsou jen popisky. Puvodni mirily na server Mixama a na slozku tady na disku; filepath_raw = nehledat soubor
img.name = 'Simon_textura'; img.filepath_raw = '//simon_textura.jpg'
for zabaleny in img.packed_files: zabaleny.filepath = '//simon_textura.jpg'
maly = img.copy(); maly.scale(1024, 1024)
px = np.empty(1024 * 1024 * 4, np.float32); maly.pixels.foreach_get(px); px = px.reshape(1024, 1024, 4)
bpy.data.images.remove(maly)
zmin0 = min(v.co.z for v in me.vertices)
bm = bmesh.new(); bm.from_mesh(me)
uvl = bm.loops.layers.uv.active
r = bmesh.ops.bisect_plane(bm, geom=bm.verts[:] + bm.edges[:] + bm.faces[:], dist=1e-7, plane_co=(0, 0, Z_REZ), plane_no=(0, 0, 1), clear_inner=True, clear_outer=False)
rez_hrany = [g for g in r['geom_cut'] if isinstance(g, bmesh.types.BMEdge)]
rez_vrcholy = [g for g in r['geom_cut'] if isinstance(g, bmesh.types.BMVert)]
kand = []
for v in rez_vrcholy:
    for l in v.link_loops:
        uv = l[uvl].uv; c = px[min(1023, int(uv.y * 1024)), min(1023, int(uv.x * 1024))]
        kand.append((0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2], (uv.x, uv.y))); break
kand.sort(); uv_zaslepky = kand[int(len(kand) * 0.08)][1]          # tmavy texel podrazky
vypln = bmesh.ops.edgeloop_fill(bm, edges=rez_hrany, mat_nr=0, use_smooth=True)
tri = bmesh.ops.triangulate(bm, faces=vypln['faces'])
for f in tri['faces']:
    for l in f.loops: l[uvl].uv = uv_zaslepky
bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
if bm.calc_volume(signed=True) < 0: bmesh.ops.reverse_faces(bm, faces=bm.faces)
for v in bm.verts: v.co.z -= Z_REZ
bm.normal_update()
nemanifold = sum(1 for e in bm.edges if not e.is_manifold) + sum(1 for v in bm.verts if not v.is_manifold)
dl = bm.verts.layers.deform.active
spatne_vahy = sum(1 for v in bm.verts if abs(sum(v[dl].values()) - 1.0) > 1e-3)
objem = bm.calc_volume(signed=True)
bm.to_mesh(me); bm.free()
for p_ in me.polygons: p_.use_smooth = True
me.update()
arm.data.transform(Matrix.Translation((0, 0, -Z_REZ)))
bpy.context.view_layer.update()
zs = [v.co.z for v in me.vertices]
log('rez podlahy (puvodni z_min %.4f): %d hran rezu, zaslepka %d troj.; nemanifoldnich prvku %d; spatny soucet vah u %d vrcholu; objem %.4f m3; vyska %.4f m' % (zmin0, len(rez_hrany), len(tri['faces']), nemanifold, spatne_vahy, objem, max(zs) - min(zs)))
assert nemanifold == 0 and spatne_vahy == 0 and abs(min(zs)) < 1e-6 and objem > 0.09

# ------------------------------------------------------------------ 3c) svetla mista na rukavech
# Na vnitrni stranu lokte skener nevidel a textura je tam bila. Takove plosky dostanou barvu nejblizsi mikiny (jen se
# premisti jejich UV souradnice, tvar site ani obrazek textury se nemeni).
UV_MAX_JAS = 0.26                                              # mikina ma na texture jas 0.12 az 0.23
_t = img.size[0]; _px = np.empty(_t * _t * 4, np.float32); img.pixels.foreach_get(_px); _px = _px.reshape(_t, _t, 4)
_jm = {g.index: g.name.split(':')[-1] for g in me_ob.vertex_groups}
_rukav = [sum(g.weight for g in v.groups if _jm[g.group].endswith('Arm')) for v in me.vertices]
_ruka = [sum(g.weight for g in v.groups if 'Hand' in _jm[g.group]) for v in me.vertices]
_uv = me.uv_layers.active.data; _vz = [(1/3, 1/3, 1/3), (.8, .1, .1), (.1, .8, .1), (.1, .1, .8), (.45, .45, .1), (.45, .1, .45), (.1, .45, .45)]
_svetle = []; _tmave = kdtree.KDTree(len(me.polygons)); _uvs = {}
for pl in me.polygons:
    if len(pl.vertices) != 3 or min(_rukav[i] for i in pl.vertices) < 0.5 or max(_ruka[i] for i in pl.vertices) > 0.3: continue
    rohy = np.array([_uv[li].uv for li in pl.loop_indices]); barvy = []
    for vz in _vz:
        q = np.array(vz) @ rohy; barvy.append(_px[min(_t - 1, int(q[1] * _t)), min(_t - 1, int(q[0] * _t)), :3] @ np.array((0.2126, 0.7152, 0.0722)))
    if max(barvy) > UV_MAX_JAS: _svetle.append(pl.index)
    elif 0.12 < min(barvy) and max(barvy) < 0.23: _tmave.insert(pl.center, pl.index); _uvs[pl.index] = tuple(rohy.mean(axis=0))
_tmave.balance()
for i in _svetle:
    nahrada = _uvs[_tmave.find(me.polygons[i].center)[1]]
    for li in me.polygons[i].loop_indices: _uv[li].uv = nahrada
del _px
log('svetla mista na rukavech: prebarveno %d plosek (%.1f cm2)' % (len(_svetle), sum(me.polygons[i].area for i in _svetle) * 1e4))
assert 10 <= len(_svetle) <= 120

# ------------------------------------------------------------------ 4) kostra, modifikator, material, jmena
arm.name = 'Simon_kostra'; arm.data.name = 'Simon_kostra'
me_ob.name = 'Simon'; me.name = 'Simon_sken'
md = next(m for m in me_ob.modifiers if m.type == 'ARMATURE'); md.name = 'Kostra'; md.use_deform_preserve_volume = True
arm.show_in_front = True; arm.data.display_type = 'OCTAHEDRAL'
for pb in arm.pose.bones: pb.rotation_mode = 'QUATERNION'
# skupiny kosti: koncove (nedeformujici) kosti schovat, aby neprekazely
deform = {g.name for g in me_ob.vertex_groups}
sk = {n: arm.data.collections.new(n) for n in ('Telo', 'Prsty', 'Konce (nepouzivat)')}
for b in arm.data.bones:
    kratke = b.name.split(':')[-1]
    if b.name not in deform: sk['Konce (nepouzivat)'].assign(b)
    elif any(k in kratke for k in ('Thumb', 'Index', 'Middle', 'Ring', 'Pinky')): sk['Prsty'].assign(b)
    else: sk['Telo'].assign(b)
sk['Konce (nepouzivat)'].is_visible = False

for m in list(bpy.data.materials): bpy.data.materials.remove(m)
mat = bpy.data.materials.new('Simon_textura')
if mat.node_tree is None:
    mat.use_nodes = True
nt = mat.node_tree
for n in list(nt.nodes): nt.nodes.remove(n)
n_out = nt.nodes.new('ShaderNodeOutputMaterial'); n_out.location = (400, 0)
n_bsdf = nt.nodes.new('ShaderNodeBsdfPrincipled'); n_bsdf.location = (100, 0)
n_tex = nt.nodes.new('ShaderNodeTexImage'); n_tex.location = (-300, 0); n_tex.image = img
nt.links.new(n_tex.outputs['Color'], n_bsdf.inputs['Base Color']); nt.links.new(n_bsdf.outputs['BSDF'], n_out.inputs['Surface'])
n_bsdf.inputs['Roughness'].default_value = 0.85
for k in ('Specular IOR Level', 'Specular'):
    if k in n_bsdf.inputs: n_bsdf.inputs[k].default_value = 0.15; break
me.materials.clear(); me.materials.append(mat)
assert img.packed_file is not None, 'textura neni zabalena v souboru'

kol = bpy.data.collections.new('Simon'); bpy.context.scene.collection.children.link(kol)
for o in (arm, me_ob):
    for c in list(o.users_collection): c.objects.unlink(o)
    kol.objects.link(o)

# ------------------------------------------------------------------ 4b) usmev (tvarovy klic)
# Sken ma zavrena usta a kostra Mixamo nema zadne kosti obliceje, takze vyraz se da zmenit jen tvarovym klicem (Shape Key).
# Koutky ust se zvednou, roztahnou do stran a lehce zatahnou dozadu, stred rtu zustava na miste a tvare se mirne vyklenou.
USTA_X, USTA_Z, USTA_PUL = 0.034, 1.508, 0.028                              # stred ust, vyska linie rtu a polovina sirky ust v metrech (odecteno z textury skenu)
KOUTEK = dict(nahoru=0.0040, ven=0.0030, dozadu=0.0020, dosah=0.030)        # posun koutku pri hodnote 1 a kam az posun dosahne
TVAR = dict(ven=0.0013, nahoru=0.0012, dosah=0.030, stred=(0.014, 0.024))   # tvar: vykleneni po normale a zdvih; stred = o kolik vedle a nad koutkem


def _stup(a, b, x):
    t = np.clip((x - a) / (b - a), 0.0, 1.0); return t * t * (3 - 2 * t)


co = np.array([v.co for v in me.vertices]); no = np.array([v.normal for v in me.vertices])
# pojistka: jsou usta opravdu tam, kde je skript ceka? (rty jsou na texture ruzovejsi nez plet)
maly = img.copy(); maly.scale(2048, 2048)
px2 = np.empty(2048 * 2048 * 4, np.float32); maly.pixels.foreach_get(px2); px2 = px2.reshape(2048, 2048, 4)
bpy.data.images.remove(maly)
uv_data = me.uv_layers.active.data; uv_vrcholu = {}
for pl in me.polygons:
    for li in pl.loop_indices:
        uv_vrcholu.setdefault(me.loops[li].vertex_index, tuple(uv_data[li].uv))


def ruzovost(x, z, r=0.006):
    idx = np.where((np.hypot(co[:, 0] - x, co[:, 2] - z) < r) & (co[:, 1] < -0.07))[0]
    assert len(idx), 'na obliceji u bodu x=%.3f z=%.3f neni zadny vrchol' % (x, z)
    c = np.array([px2[min(2047, int(uv_vrcholu[i][1] * 2048)), min(2047, int(uv_vrcholu[i][0] * 2048)), :3] for i in idx])
    return float(((c[:, 0] - c[:, 1]) / np.maximum(c[:, 0], 1e-4)).mean())


r_stred = ruzovost(USTA_X, USTA_Z)
r_rty = [ruzovost(USTA_X + s * 0.6 * USTA_PUL, USTA_Z) for s in (1, -1)]
r_plet = [ruzovost(USTA_X + s * (USTA_PUL + 0.012), USTA_Z) for s in (1, -1)]
log('usta: ruzovost stred %.2f, rty %.2f / %.2f, plet vedle koutku %.2f / %.2f' % (r_stred, r_rty[0], r_rty[1], r_plet[0], r_plet[1]))
assert r_stred > 0.42 and min(r_rty) > 0.42 and max(r_plet) < 0.36, 'usta nejsou tam, kde je skript ceka (jiny sken?)'

oblicej = (co[:, 2] > 1.44) & (co[:, 1] < 0.0)
posun = np.zeros_like(co); u_ust = (co[:, 0] - USTA_X) / USTA_PUL
for s in (1, -1):                                                           # +1 = jeho levy koutek, -1 = pravy
    kx = USTA_X + s * USTA_PUL
    u_koutku = (np.hypot(co[:, 0] - kx, co[:, 2] - USTA_Z) < 0.004) & (co[:, 1] < -0.05)
    assert u_koutku.any(), 'u koutku ust neni zadny vrchol'
    K = np.array([kx, co[u_koutku, 1].min(), USTA_Z])
    d = np.linalg.norm(co - K, axis=1)
    w = np.where((d < KOUTEK['dosah']) & oblicej, (1 - (d / KOUTEK['dosah']) ** 2) ** 2, 0.0) * _stup(0.15, 0.75, s * u_ust)
    posun[:, 2] += KOUTEK['nahoru'] * w; posun[:, 0] += KOUTEK['ven'] * s * w; posun[:, 1] += KOUTEK['dozadu'] * w
    C = K + np.array([TVAR['stred'][0] * s, 0.0, TVAR['stred'][1]])
    d2 = np.linalg.norm(co - C, axis=1)
    w2 = np.where((d2 < TVAR['dosah']) & oblicej, (1 - (d2 / TVAR['dosah']) ** 2) ** 2, 0.0)
    posun += TVAR['ven'] * w2[:, None] * no; posun[:, 2] += TVAR['nahoru'] * w2
pohyb = np.linalg.norm(posun, axis=1); pohnute = np.where(pohyb > 1e-7)[0]
jm_skupin = {g.index: g.name.split(':')[-1] for g in me_ob.vertex_groups}
vaha_hlavy = min(sum(g.weight for g in me.vertices[i].groups if jm_skupin[g.group] in ('Head', 'Neck')) for i in pohnute)
stred_rtu = (np.abs(co[:, 0] - USTA_X) < 0.004) & (np.abs(co[:, 2] - USTA_Z) < 0.012) & (co[:, 1] < -0.10)
pred_klici = eval_coords(me_ob)                                             # postava pred pridanim tvarovych klicu (pro kontrolu, ze se nic jineho nezmenilo)
me_ob.shape_key_add(name='Basis', from_mix=False)
kb_usmev = me_ob.shape_key_add(name=simon_tisk.USMEV, from_mix=False)
kb_usmev.data.foreach_set('co', (co + posun).astype(np.float32).ravel())
kb_usmev.slider_min = 0.0; kb_usmev.slider_max = 1.0; kb_usmev.value = 1.0
me.shape_keys.name = 'Simon_vyraz'; me_ob.active_shape_key_index = 0
bpy.context.view_layer.update(); s_usmevem = eval_coords(me_ob)
kb_usmev.value = 0.0; bpy.context.view_layer.update(); bez_usmevu = eval_coords(me_ob)
d_klic = np.abs((s_usmevem - bez_usmevu) - posun).max(); d_zaklad = np.abs(bez_usmevu - pred_klici).max()
log('usmev: pohnutych vrcholu %d, nejvetsi posun %.2f mm, stred rtu se hnul o %.4f mm, nejmensi vaha hlavy+krku %.3f, klic sedi na %.1e m, zaklad beze zmeny %.1e m'
    % (len(pohnute), pohyb.max() * 1000, pohyb[stred_rtu].max() * 1000, vaha_hlavy, d_klic, d_zaklad))
assert 100 <= len(pohnute) <= 400 and 0.0045 < pohyb.max() < 0.0060 and stred_rtu.any() and pohyb[stred_rtu].max() < 1e-6
assert vaha_hlavy > 0.999 and d_klic < 1e-6 and d_zaklad == 0.0

# ------------------------------------------------------------------ 5) pozy
def nastav_pozu(data):
    for pb in arm.pose.bones:
        d = data.get(pb.name)
        pb.rotation_quaternion = Quaternion(d['q']) if d else Quaternion()
        pb.scale = d.get('s', (1, 1, 1)) if d else (1, 1, 1)
        pb.location = d.get('l', (0, 0, 0)) if d else (0, 0, 0)
    simon_tisk.nastav_usmev(me_ob, data.get('_usmev', 0.0))          # usmev je soucast pozy (klic '_usmev', kdyz chybi, je 0)
    bpy.context.view_layer.update()


seznam = json.load(open(os.path.join(POZY_DIR, 'pozy.json'), encoding='utf-8'))     # [{"nazev": "Palce nahoru", "soubor": "palce_nahoru.json", "tisk": ["klicenka", "figurka"], "parametry": {...}}]
pozy = {}
for polozka in seznam:
    data = json.load(open(os.path.join(POZY_DIR, polozka['soubor'])))
    chybi = [b for b in data if not b.startswith('_') and b not in arm.pose.bones]      # klice s podtrzitkem nejsou kosti ('_usmev')
    assert not chybi, 'poza %s odkazuje na nezname kosti %s' % (polozka['nazev'], chybi)
    assert 0.0 <= data.get('_usmev', 0.0) <= 1.0, 'poza %s ma usmev mimo rozsah 0-1' % polozka['nazev']
    if polozka.get('parametry'):
        data = dict(data, _tisk=polozka['parametry'])      # doporucene nastaveni tisku pro tuto pozu (pouzije ho panel)
    pozy[polozka['nazev']] = data
t = bpy.data.texts.new('simon_pozy.json'); t.write(json.dumps(pozy, ensure_ascii=False, indent=1))

# knihovna poz Blenderu (Asset Browser / police poz v rezimu Pose) s nahledy
nahledy = os.path.join(bpy.app.tempdir, 'simon_nahledy'); os.makedirs(nahledy, exist_ok=True)
simon_render.setup(res=(256, 256))
arm.animation_data_create()
for nazev, data in [('A-póza', {})] + list(pozy.items()):
    nastav_pozu(data)
    act = bpy.data.actions.new(nazev)
    arm.animation_data.action = act
    for pb in arm.pose.bones:
        if pb.name in deform:                      # otoceni, posun i meritko: poza z knihovny je pak stejna jako z panelu
            for kanal in ('rotation_quaternion', 'location', 'scale'):
                pb.keyframe_insert(kanal, frame=1, group=pb.name)
    act.asset_mark(); act.asset_data.description = 'Póza pro figurku Šimona'; act.asset_data.tags.new('simon')
    f = os.path.join(nahledy, bpy.path.clean_name(nazev) + '.png')
    simon_render.render_view(f, (0.45, -1, 0.15), center=(0.02, 0, 0.92), height=1.9, res=(256, 256))
    im = bpy.data.images.load(f)
    pix = np.empty(256 * 256 * 4, np.float32); im.pixels.foreach_get(pix)
    pv = act.preview_ensure(); pv.image_size = (256, 256); pv.image_pixels_float.foreach_set(pix)
    bpy.data.images.remove(im)
    log('poza v knihovne:', nazev, '| usmev', data.get('_usmev', 0.0), '| klicu:', sum(len(fc.keyframe_points) for layer in act.layers for strip in layer.strips for cb in strip.channelbags for fc in cb.fcurves))
arm.animation_data_clear()
simon_render.clean()
for w in list(bpy.data.worlds): bpy.data.worlds.remove(w)
nastav_pozu({})

# ------------------------------------------------------------------ 6) nastroje do souboru
zdroj_tisk = open(os.path.join(ZDE, 'simon_tisk.py'), encoding='utf-8').read()
zdroj_ui = open(os.path.join(ZDE, 'simon_ui.py'), encoding='utf-8').read()
hlavicka = '''# NASTROJE PRO FIGURKU: panel "Simon" ve 3D okne (klavesa N -> zalozka Simon)
# Kdyz panel nevidis: nahore zvol zalozku "Scripting", v hlavicce textoveho editoru rozbal seznam textu (ikona vlevo od "New"),
# vyber simon_nastroje.py a klikni na sipku (Run Script), nebo zmackni Alt+P (na Macu Option+P).
# (Blender pri otevreni souboru skripty automaticky nespousti, dokud to nepovolis tlacitkem "Allow Execution".)
'''
txt = bpy.data.texts.new('simon_nastroje.py'); txt.write(hlavicka + zdroj_tisk + '\n' + zdroj_ui); txt.use_module = True
navod = bpy.data.texts.new('PRECTI_ME.txt')
navod.write('''SIMON - FIGURKA (rig + pozy + 3D tisk)

1) Panel s tlacitky: vpravo ve 3D okne vyber zalozku "Simon" (kdyz postranni panel nevidis, zmackni N).
   Kdyz tam zalozka neni: zalozka Scripting -> v hlavicce textoveho editoru rozbal seznam textu (ikona vlevo od "New"),
   vyber "simon_nastroje.py" a klikni na sipku Run Script (Alt+P, na Macu Option+P).
2) Hotove pozy: tlacitka v panelu. Tlacitko "A-poza (vychozi)" vrati vsechno do puvodniho stavu.
   Posuvnik "Usmev" pod tlacitky zvedne koutky ust (0 = vyraz ze skenu). Poza "Chill guy" si ho nastavi sama.
3) Vlastni poza: klikni na kostru, Ctrl+Tab (Pose Mode), klikni na kost, R = otaceni (R R = volne otaceni).
   Alt+R vynuluje otoceni vybrane kosti (Alt+S meritko, Alt+G posun). Hotovou pozu si uloz v panelu
   (Nazev pozy -> Ulozit) a pak uloz soubor (Cmd+S), jinak se ztrati.
4) Tisk: v panelu vyber Klicenka nebo Figurka -> "Exportovat STL". Soubor se ulozi do slozky "tisk" vedle tohoto souboru,
   v milimetrech, vodotesny, s ockem / podstavcem podle nastaveni.
5) Soubor se otevre s barevnou texturou (Material Preview). Na jednobarevny model prepnes klavesou Z -> Solid.
   Obrazek vyrobis klavesou F12. Kamera a slunce jsou jen schovane, ukaze je ikona oka v seznamu objektu vpravo nahore.
Podrobnosti jsou v souboru NAVOD.md ve stejne slozce.
''')

# kamera a svetlo, aby slo rovnou renderovat (F12)
cam_d = bpy.data.cameras.new('Kamera'); cam = bpy.data.objects.new('Kamera', cam_d); bpy.context.scene.collection.objects.link(cam)
cam.location = (1.6, -4.2, 1.25); cam.rotation_euler = (math.radians(86), 0, math.radians(21)); cam_d.lens = 70
bpy.context.scene.camera = cam
sl_d = bpy.data.lights.new('Slunce', 'SUN'); sl_d.energy = 3.0; sl = bpy.data.objects.new('Slunce', sl_d); sl.rotation_euler = (math.radians(50), 0, math.radians(-30)); bpy.context.scene.collection.objects.link(sl)
cam.hide_set(True); sl.hide_set(True)                          # jejich cary by vedly pres postavu; v Outlineru je ukaze ikona oka, F12 je pouzije i tak
sv = bpy.data.worlds.new('Svet'); bpy.context.scene.world = sv
if sv.node_tree is None:
    sv.use_nodes = True
bg = next((n for n in sv.node_tree.nodes if n.type == 'BACKGROUND'), None)
if bg: bg.inputs[0].default_value = (0.85, 0.87, 0.9, 1); bg.inputs[1].default_value = 0.6
sc = bpy.context.scene
sc.render.resolution_x = 1080; sc.render.resolution_y = 1350
sc.unit_settings.system = 'METRIC'; sc.unit_settings.scale_length = 1.0
sc.render.filepath = '//'                                      # nahledy poz tu nechaly cestu do docasne slozky
# po otevreni souboru rovnou barevna postava zepredu a otevreny postranni panel (stejne jako u chill_guy_zivotni_velikost.blend)
for okno in bpy.data.screens:
    for area in okno.areas:
        if area.type != 'VIEW_3D': continue
        sp = area.spaces.active; sp.shading.type = 'MATERIAL'; sp.show_region_ui = True; r3 = sp.region_3d
        r3.view_perspective = 'PERSP'; r3.view_location = (0.02, 0.0, 0.88); r3.view_distance = 3.6; r3.view_rotation = Matrix.Rotation(0.25, 3, 'Z').to_quaternion() @ Matrix.Rotation(1.50, 3, 'X').to_quaternion()

for o in bpy.data.objects: o.select_set(False)
arm.select_set(True); bpy.context.view_layer.objects.active = arm
os.makedirs(os.path.dirname(OUT), exist_ok=True)
bpy.ops.wm.save_as_mainfile(filepath=OUT, compress=True)
log('ULOZENO', OUT, '%.1f MB' % (os.path.getsize(OUT) / 1e6), '| pozy:', list(pozy), '| objekty:', [o.name for o in bpy.data.objects],
    '| tvarove klice:', [(k.name, round(k.value, 3)) for k in me.shape_keys.key_blocks])
