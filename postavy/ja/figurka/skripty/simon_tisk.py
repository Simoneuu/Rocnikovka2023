"""Tiskova priprava napozovane postavy (Blender 5.x, jen vestavene nastroje).

Postup: napozovana sit -> (volitelne vyhlazeni podpazi) -> zesileni rukou, palcu a bercu -> usazeni na zem
-> objem (SDF mrizka) -> rovnomerne nafouknuti
-> rovny rez podrazkami -> zaliti uzkych sterbin -> sjednoceni s ockem, stopkou a podstavcem -> zaobleni koutu
-> odstraneni vycnelku tencich nez tryska -> sit -> uklid (jedna skorepina, bez dutin) -> zjednoduseni -> zarovnani spodku
-> kontroly (vodotesnost, protinani, ocko, podstavec, stabilita, tloustky) -> STL v milimetrech.

Vsechny parametry s priponou _mm jsou v milimetrech HOTOVEHO VYTISKU. Pocita se v lokalnim prostoru kostry,
takze nezalezi na tom, kde a jak je postava ve scene polozena.
"""
import bpy, bmesh, math, os, time
from mathutils import Vector, Matrix
from mathutils.bvhtree import BVHTree

PFX = 'mixamorig:'
VG_ZESILENI = 'tisk_zesileni'      # (starsi pomocna skupina; pri pocitani vah se ignoruje)
ATR_POSUN = 'tisk_posun'            # docasny atribut: o kolik (v jednotkach sceny) posunout vrchol po normale
ATR_HLAZENI = 'tisk_hlazeni'        # docasny atribut: posun vrcholu po vyhlazeni podpazi (vektor v prostoru kostry)
USMEV = 'Úsměv'                     # tvarovy klic (Shape Key) na siti postavy: 0 = vyraz ze skenu, 1 = zretelny usmev


def usmev_klic(ob):
    """Tvarovy klic usmevu na siti postavy, nebo None, kdyz ho sit nema."""
    klice = ob.data.shape_keys if ob is not None and ob.type == 'MESH' else None
    return klice.key_blocks.get(USMEV) if klice else None


def nastav_usmev(ob, hodnota):
    """Nastavi usmev (0-1). Usmev je soucast pozy: v souboru pozy je pod klicem '_usmev', kdyz chybi, je to 0."""
    kb = usmev_klic(ob)
    if kb is None:
        return False
    kb.value = max(0.0, min(1.0, float(hodnota or 0.0)))
    return True

VYCHOZI = dict(
    vyska_mm=60.0,          # vyska postavy od podrazky po temeno (v klidove poze)
    voxel_mm=0.10,          # rozliseni objemu
    nafouknuti_mm=0.0,      # rovnomerne zesileni cele postavy (u male figurky zachrani usi a snurky, vsechno je o trochu pevnejsi)
    uzavreni_mm=0.0,        # polomer "uzavreni": zalije sterbiny uzsi nez 2x tato hodnota (prsty polozene na rukavu, podpazi)
    otevreni_mm=0.20,       # polomer "otevreni": zmizi vycnelky tenci nez 2x tato hodnota (0 = vypnuto)
    zesileni_mm=0.30,       # o kolik (na kazdou stranu) zesilit ruce a prsty
    zesileni_palcu=1.0,     # kolikrat vic nez zbytek ruky zesilit palce
    zesileni_nohou_mm=0.0,  # o kolik (na kazdou stranu) zesilit berce a kotniky (nejslabsi misto male figurky)
    vyhlazeni_podpazi=0,    # kolikrat vyhladit prechod paze-trup (zahyby volne latky v podpazi, kdyz jsou paze dole); 0 = vypnuto
    rez_podlahy_mm=0.25,    # kolik odriznout zespodu (rovna podrazka)
    ocko=True,              # ocko na krouzek
    ocko_dira_mm=4.5,       # vnitrni prumer ocka (4.5 mm: projde bezny krouzek na klice do 25 mm, kulickovy retizek i spojovaci krouzek)
    ocko_tl_mm=2.5,         # tloustka materialu ocka (doporucene minimum kolem diry je 2-3 mm)
    ocko_zapusteni_mm=0.3,  # mezera mezi spodkem diry a temenem hlavy
    ocko_stopka_mm=3.4,     # sirka stopky pod ockem (0 = bez stopky); do hloubky neni silnejsi nez ocko
    ruce_meritko=1.0,       # zvetseni rukou (kosti Hand) jen pro tisk
    podstavec=False,
    podstavec_tl_mm=1.6,
    podstavec_okraj_mm=1.5, # presah podstavce za obrys bot
    zaobleni=1,             # pocet kroku zaobleni koutu (SDF Fillet)
    hlazeni_site=0,         # kolikrat vyhladit sit pred zjednodusenim (zoubky, ktere mrizka dela na ostrych hranach); 0 = vypnuto
    decimace=0.5,           # pomer zachovanych trojuhelniku (1 = bez decimace)
)

_MEZE = dict(vyska_mm=(10.0, 2500.0), voxel_mm=(0.03, 2.0), nafouknuti_mm=(0.0, 1.0), uzavreni_mm=(0.0, 1.0), otevreni_mm=(0.0, 1.0),
             zesileni_mm=(0.0, 2.0), zesileni_palcu=(0.0, 4.0), zesileni_nohou_mm=(0.0, 2.0), rez_podlahy_mm=(0.0, 5.0),
             ocko_dira_mm=(1.5, 20.0), ocko_tl_mm=(1.0, 10.0), ocko_zapusteni_mm=(0.0, 5.0), ocko_stopka_mm=(0.0, 20.0),
             ruce_meritko=(0.5, 3.0), podstavec_tl_mm=(0.6, 20.0), podstavec_okraj_mm=(0.0, 50.0), zaobleni=(0, 10), decimace=(0.15, 1.0),
             vyhlazeni_podpazi=(0, 60), hlazeni_site=(0, 50))


def over_parametry(p):
    """Odmitne nezname nebo nesmyslne parametry driv, nez se zacne pocitat."""
    nezname = set(p) - set(VYCHOZI)
    if nezname:
        raise ValueError('Nezname parametry tisku: ' + ', '.join(sorted(nezname)))
    for kl, (lo, hi) in _MEZE.items():
        v = p[kl]
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not (lo <= v <= hi):
            raise ValueError('Parametr %s = %r je mimo povoleny rozsah %s az %s' % (kl, v, lo, hi))


# ---------------------------------------------------------------- pomocne site
def _mesh_obj(name, verts, faces):
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces); me.update()
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def torus_mesh(name, R, r, seg_major=64, seg_minor=24, matrix=None):
    """Torus v rovine XZ (osa diry = Y), stred v pocatku."""
    verts = []; faces = []
    for i in range(seg_major):
        a = 2 * math.pi * i / seg_major
        for j in range(seg_minor):
            b = 2 * math.pi * j / seg_minor
            rr = R + r * math.cos(b)
            verts.append(Vector((rr * math.cos(a), r * math.sin(b), rr * math.sin(a))))
    for i in range(seg_major):
        for j in range(seg_minor):
            a0 = i * seg_minor + j; a1 = i * seg_minor + (j + 1) % seg_minor
            b0 = ((i + 1) % seg_major) * seg_minor + j; b1 = ((i + 1) % seg_major) * seg_minor + (j + 1) % seg_minor
            faces.append((a0, a1, b1, b0))
    if matrix is not None:
        verts = [matrix @ v for v in verts]
    ob = _mesh_obj(name, verts, faces)
    _normaly_ven(ob.data)
    return ob


def valec_mesh(name, rx, ry, z0, z1, seg=48, matrix=None):
    """Elipticky valec kolem lokalni osy Z mezi z0 a z1 (poloosy rx, ry)."""
    verts = [Vector((rx * math.cos(2 * math.pi * i / seg), ry * math.sin(2 * math.pi * i / seg), z)) for z in (z0, z1) for i in range(seg)]
    faces = [(i, (i + 1) % seg, seg + (i + 1) % seg, seg + i) for i in range(seg)]
    faces.append(tuple(reversed(range(seg)))); faces.append(tuple(range(seg, 2 * seg)))
    if matrix is not None:
        verts = [matrix @ v for v in verts]
    ob = _mesh_obj(name, verts, faces)
    _normaly_ven(ob.data)
    return ob


def kvadr_mesh(name, lo, hi):
    x0, y0, z0 = lo; x1, y1, z1 = hi
    verts = [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0), (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]
    faces = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
    ob = _mesh_obj(name, verts, faces)
    _normaly_ven(ob.data)
    return ob


def podstavec_mesh(name, body_xy, okraj, z0, z1, zkoseni=0.0, seg_roh=10):
    """Podstavec kopirujici pudorys bot: konvexni obal bodu rozsireny o 'okraj' se zaoblenymi rohy,
    vytazeny mezi z0 a z1; horni hrana volitelne zkosena. Okraj je tak vsude kolem bot stejny."""
    from mathutils.geometry import convex_hull_2d
    pts = [Vector((p[0], p[1])) for p in body_xy]
    hull = [pts[i] for i in convex_hull_2d(pts)]
    # proti smeru hodin
    plocha = sum(hull[i].x * hull[(i + 1) % len(hull)].y - hull[(i + 1) % len(hull)].x * hull[i].y for i in range(len(hull)))
    if plocha < 0: hull.reverse()
    # vyhodit temer kolinearni / splyvajici body obalu
    cisty = []
    for i, q in enumerate(hull):
        if cisty and (q - cisty[-1]).length < 1e-7: continue
        cisty.append(q)
    hull = cisty; n = len(hull)

    def ring(d, z):
        out = []
        for i in range(n):
            a_, b_, c_ = hull[i - 1], hull[i], hull[(i + 1) % n]
            e1 = (b_ - a_).normalized(); e2 = (c_ - b_).normalized()
            n1 = Vector((e1.y, -e1.x)); n2 = Vector((e2.y, -e2.x))          # vnejsi normaly hran (obal je proti smeru hodin)
            a1 = math.atan2(n1.y, n1.x); a2 = math.atan2(n2.y, n2.x)
            while a2 < a1: a2 += 2 * math.pi
            for k in range(seg_roh + 1):
                t = a1 + (a2 - a1) * k / seg_roh
                out.append((b_.x + d * math.cos(t), b_.y + d * math.sin(t), z))
        return out

    rings = [ring(okraj, z0)]
    if zkoseni > 0:
        rings.append(ring(okraj, z1 - zkoseni)); rings.append(ring(max(okraj - zkoseni, okraj * 0.2), z1))
    else:
        rings.append(ring(okraj, z1))
    m = len(rings[0])
    verts = [v for r in rings for v in r]; faces = []
    for k in range(len(rings) - 1):
        for i in range(m):
            a_ = k * m + i; b_ = k * m + (i + 1) % m
            faces.append((a_, b_, b_ + m, a_ + m))
    faces.append(tuple(reversed(range(m))))
    faces.append(tuple(range((len(rings) - 1) * m, len(rings) * m)))
    ob = _mesh_obj(name, verts, faces)
    _normaly_ven(ob.data)
    return ob


def _normaly_ven(me):
    bm = bmesh.new(); bm.from_mesh(me)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    if bm.calc_volume(signed=True) < 0:
        bmesh.ops.reverse_faces(bm, faces=bm.faces)
    bm.to_mesh(me); bm.free(); me.update()


# ---------------------------------------------------------------- geometry nodes
def _strom(zdroj, voxel, pasmo, posun_je, dz, nafouknuti, uzavreni, otevreni, rez_ob, pridat, zaobleni, hlazeni_je=False):
    """Sestavi docasny strom uzlu. Vsechny delky v jednotkach postavy (lokalni prostor kostry).
    Poradi: sit -> posun po normale (zesileni) a usazeni na zem -> objem -> nafouknuti -> rez podrazkami -> uzavreni sterbin
    -> sjednoceni s ockem, stopkou a podstavcem -> zaobleni koutu -> otevreni (odstraneni tenkych vycnelku) -> sit."""
    ng = bpy.data.node_groups.new('_tisk_tmp', 'GeometryNodeTree')
    ng.interface.new_socket(name='Geometry', in_out='OUTPUT', socket_type='NodeSocketGeometry')
    N = ng.nodes; L = ng.links
    out = N.new('NodeGroupOutput')

    def obj_geo(ob):
        n = N.new('GeometryNodeObjectInfo'); n.transform_space = 'RELATIVE'
        n.inputs['Object'].default_value = ob
        return n.outputs['Geometry']

    def sdf(geo):
        n = N.new('GeometryNodeMeshToSDFGrid')
        L.new(geo, n.inputs['Mesh']); n.inputs['Voxel Size'].default_value = voxel; n.inputs['Band Width'].default_value = pasmo
        return n.outputs['SDF Grid']

    def offset(grid, dist):
        n = N.new('GeometryNodeSDFGridOffset'); L.new(grid, n.inputs['Grid']); n.inputs['Distance'].default_value = dist
        return n.outputs['Grid']

    def boolean(a, b, op):
        n = N.new('GeometryNodeSDFGridBoolean'); n.operation = op
        vst = {s.identifier: s for s in n.inputs}
        if op == 'DIFFERENCE':
            L.new(a, vst['Grid 1']); L.new(b, vst['Grid 2'])
        else:                                   # UNION / INTERSECT: jediny vicenasobny vstup
            L.new(a, vst['Grid 2']); L.new(b, vst['Grid 2'])
        return n.outputs['Grid']

    geo = obj_geo(zdroj)
    if hlazeni_je:                                      # vyhlazeni podpazi: predpocitany posun vrcholu (viz _vyhlazeni_podpazi)
        sp0 = N.new('GeometryNodeSetPosition'); L.new(geo, sp0.inputs['Geometry'])
        ah = N.new('GeometryNodeInputNamedAttribute'); ah.data_type = 'FLOAT_VECTOR'; ah.inputs['Name'].default_value = ATR_HLAZENI
        L.new(next(v for v in ah.outputs if v.enabled and v.name == 'Attribute'), sp0.inputs['Offset']); geo = sp0.outputs['Geometry']
    sp = N.new('GeometryNodeSetPosition'); L.new(geo, sp.inputs['Geometry'])
    posun_zem = Vector((0.0, 0.0, -dz))                 # usazeni postavy na zem
    if posun_je:
        attr = N.new('GeometryNodeInputNamedAttribute'); attr.data_type = 'FLOAT'; attr.inputs['Name'].default_value = ATR_POSUN
        nor = N.new('GeometryNodeInputNormal')
        sc = N.new('ShaderNodeVectorMath'); sc.operation = 'SCALE'; L.new(nor.outputs['Normal'], sc.inputs[0]); L.new(attr.outputs['Attribute'], sc.inputs['Scale'])
        ad = N.new('ShaderNodeVectorMath'); ad.operation = 'ADD'; L.new(sc.outputs[0], ad.inputs[0]); ad.inputs[1].default_value = posun_zem
        L.new(ad.outputs[0], sp.inputs['Offset'])
    else:
        sp.inputs['Offset'].default_value = posun_zem
    g = sdf(sp.outputs['Geometry'])
    if nafouknuti > 0:
        g = offset(g, nafouknuti)
    if rez_ob is not None:
        g = boolean(g, sdf(obj_geo(rez_ob)), 'DIFFERENCE')
    if uzavreni > 0:
        g = offset(offset(g, uzavreni), -uzavreni)
    for ob in pridat:
        g = boolean(g, sdf(obj_geo(ob)), 'UNION')
    if zaobleni > 0:
        n = N.new('GeometryNodeSDFGridFillet'); L.new(g, n.inputs['Grid']); n.inputs['Iterations'].default_value = zaobleni
        g = n.outputs['Grid']
    if otevreni > 0:
        g = offset(offset(g, -otevreni), otevreni)
    gm = N.new('GeometryNodeGridToMesh'); L.new(g, gm.inputs['Grid']); gm.inputs['Threshold'].default_value = 0.0; gm.inputs['Adaptivity'].default_value = 0.0
    L.new(gm.outputs['Mesh'], out.inputs[0])
    return ng


# ---------------------------------------------------------------- uklid a kontroly
def _komponenty(bm):
    seen = set(); comps = []
    for f0 in bm.faces:
        if f0.index in seen: continue
        stack = [f0]; seen.add(f0.index); comp = []
        while stack:
            f = stack.pop(); comp.append(f)
            for e in f.edges:
                for g in e.link_faces:
                    if g.index not in seen:
                        seen.add(g.index); stack.append(g)
        comps.append(comp)
    return comps


def _objem(faces):
    v = 0.0
    for f in faces:
        vs = [l.vert.co for l in f.loops]
        for i in range(1, len(vs) - 1):
            v += vs[0].dot(vs[i].cross(vs[i + 1])) / 6.0
    return v


def uklid(me, decimace=1.0):
    """Necha jen nejvetsi vnejsi skorepinu, odstrani dutiny a drobky, trojuhelniky, normaly ven."""
    bm = bmesh.new(); bm.from_mesh(me)
    bm.faces.ensure_lookup_table(); bm.faces.index_update()
    comps = _komponenty(bm)
    info = []
    for c in comps:
        info.append((_objem(c), len(c), c))
    info.sort(key=lambda t: -abs(t[0]))
    hlavni = info[0]
    zprava = dict(skorepin=len(info), odstraneno_drobku=0, odstraneno_dutin=0)
    smazat = []
    for vol, n, c in info[1:]:
        if vol < 0: zprava['odstraneno_dutin'] += 1
        else: zprava['odstraneno_drobku'] += 1
        smazat.extend(c)
    if smazat:
        bmesh.ops.delete(bm, geom=smazat, context='FACES')
    if hlavni[0] < 0:
        bmesh.ops.reverse_faces(bm, faces=bm.faces)
    bmesh.ops.triangulate(bm, faces=bm.faces)
    bmesh.ops.dissolve_degenerate(bm, dist=1e-7, edges=bm.edges)      # trojuhelniky s nulovou plochou (splyvajici vrcholy)
    bmesh.ops.triangulate(bm, faces=bm.faces)
    bm.to_mesh(me); bm.free(); me.update()
    return zprava


def kontroly(me, meritko=1.0):
    """Vrati slovnik s kontrolou site. meritko = mm na jednotku sceny (pro prepocet rozmeru)."""
    bm = bmesh.new(); bm.from_mesh(me)
    bm.edges.ensure_lookup_table(); bm.faces.index_update()
    okraj = sum(1 for e in bm.edges if e.is_boundary)
    nemanifold = sum(1 for e in bm.edges if not e.is_manifold and not e.is_boundary)
    nemanifold_v = sum(1 for v in bm.verts if not v.is_manifold)
    volne = sum(1 for v in bm.verts if not v.link_faces)
    nespojite = sum(1 for e in bm.edges if e.is_manifold and not e.is_contiguous)
    degen = sum(1 for f in bm.faces if f.calc_area() < 1e-14)
    comps = len(_komponenty(bm))
    vol = bm.calc_volume(signed=True)
    plocha = sum(f.calc_area() for f in bm.faces)
    protinani = _protinani(me)              # skutecne protinani ploch, ne jen sousedni trojuhelniky
    xs = [v.co.x for v in bm.verts]; ys = [v.co.y for v in bm.verts]; zs = [v.co.z for v in bm.verts]
    V, E, F = len(bm.verts), len(bm.edges), len(bm.faces)
    bm.free()
    vodotesna = (okraj == 0 and nemanifold == 0 and nemanifold_v == 0 and volne == 0 and nespojite == 0 and vol > 0)
    return dict(vrcholu=V, hran=E, trojuhelniku=F, euler=V - E + F, skorepin=comps,
                okrajove_hrany=okraj, nemanifold_hrany=nemanifold, nemanifold_vrcholy=nemanifold_v, volne_vrcholy=volne,
                nespojite_normaly=nespojite, degenerovane=degen, protinajici_se_pary=protinani,
                objem_cm3=vol * meritko ** 3 / 1000.0, povrch_cm2=plocha * meritko ** 2 / 100.0,
                rozmer_mm=((max(xs) - min(xs)) * meritko, (max(ys) - min(ys)) * meritko, (max(zs) - min(zs)) * meritko),
                z_min_mm=min(zs) * meritko, z_max_mm=max(zs) * meritko,
                vodotesna=vodotesna, v_poradku=(vodotesna and comps == 1 and protinani == 0 and degen == 0))


def tloustka(me, meritko=1.0, ulozit_atribut=True):
    """Tloustka steny paprskem dovnitr z kazdeho vrcholu. Vraci seznam tloustek v mm."""
    bm = bmesh.new(); bm.from_mesh(me); bm.verts.ensure_lookup_table(); bm.normal_update()
    tree = BVHTree.FromBMesh(bm)
    out = []
    eps = 1e-5
    for v in bm.verts:
        n = v.normal
        hit = tree.ray_cast(v.co - n * eps * 50, -n)
        out.append((hit[3] if hit[0] is not None else 1e9) * meritko)
    bm.free()
    if ulozit_atribut:
        a = me.attributes.get('tloustka_mm') or me.attributes.new('tloustka_mm', 'FLOAT', 'POINT')
        a.data.foreach_set('value', out)
    return out


REGIONY = {
    'palec_L': ['LeftHandThumb2', 'LeftHandThumb3'], 'palec_P': ['RightHandThumb2', 'RightHandThumb3'],
    'prsty_L': [f'LeftHand{f}{i}' for f in ('Index', 'Middle', 'Ring', 'Pinky') for i in (1, 2, 3)],
    'prsty_P': [f'RightHand{f}{i}' for f in ('Index', 'Middle', 'Ring', 'Pinky') for i in (1, 2, 3)],
    'zapesti_L': ['LeftHand'], 'zapesti_P': ['RightHand'],
    'predlokti_L': ['LeftForeArm'], 'predlokti_P': ['RightForeArm'], 'nadlokti_L': ['LeftArm'], 'nadlokti_P': ['RightArm'],
    'krk': ['Neck'], 'hlava': ['Head'],
    'stehno_L': ['LeftUpLeg'], 'stehno_P': ['RightUpLeg'], 'berec_L': ['LeftLeg'], 'berec_P': ['RightLeg'],
    'chodidlo_L': ['LeftFoot', 'LeftToeBase'], 'chodidlo_P': ['RightFoot', 'RightToeBase'],
    'trup': ['Hips', 'Spine', 'Spine1', 'Spine2'],
}


def tloustka_oblasti(me, tl, segmenty, k):
    """Tloustka podle casti tela: kazdy vrchol se priradi nejblizsi kosti; vraci median a 10. percentil v mm."""
    import numpy as np
    n = len(me.vertices)
    co = np.empty(n * 3, np.float32); me.vertices.foreach_get('co', co); co = co.reshape(-1, 3).astype(np.float64)
    t = np.asarray(tl, np.float64)
    jmena = []; dist = []
    for nazev, segs in segmenty.items():
        dmin = np.full(n, 1e9)
        for a, b in segs:
            a = np.array(a); b = np.array(b); ab = b - a; L2 = float(ab @ ab) or 1e-12
            u_ = np.clip(((co - a) @ ab) / L2, 0, 1)
            d = np.linalg.norm(co - (a + u_[:, None] * ab), axis=1)
            dmin = np.minimum(dmin, d)
        jmena.append(nazev); dist.append(dmin)
    lab = np.argmin(np.stack(dist, 1), axis=1)
    out = {}
    for i, nazev in enumerate(jmena):
        m = (lab == i) & (t < 1e8)
        if m.sum() < 20: continue
        tt = t[m]
        out[nazev] = dict(n=int(m.sum()), p10=round(float(np.percentile(tt, 10)), 2), median=round(float(np.median(tt)), 2))
    return out


# ---------------------------------------------------------------- hlavni funkce
def _vahy_skupin(ob, podminka):
    """Soucet vah vertex groups, jejichz jmeno splnuje podminku; vraci seznam delky poctu vrcholu."""
    idx = {g.index for g in ob.vertex_groups if g.name != VG_ZESILENI and podminka(g.name)}
    out = [0.0] * len(ob.data.vertices)
    for v in ob.data.vertices:
        w = 0.0
        for g in v.groups:
            if g.group in idx: w += g.weight
        out[v.index] = w
    return out


def _vyhlazeni_podpazi(zdroj, co, kroky, armatura=None):
    """Vyhladi prechod mezi pazi a trupem. Sken ma v podpazi hodne volne latky mikiny; kdyz se paze sklopi k telu,
    zmackne se do ostrych zahybu, hrebinku a sterbin, ktere by na vytisku vypadaly jako jizvy. Vyhlazuji se jen vrcholy,
    na ktere pusobi zaroven kosti paze i trupu (a jejich nejblizsi okoli), zbytek postavy zustava beze zmeny.
    Kdyz je paze zvednuta (nadlokti vic nez 40 stupnu od smeru dolu podel hrudniku), vyhlazeni na jeji strane slabne
    a od 60 stupnu se nedela vubec: latka je tam natazena, neni co hladit, a vyhlazeni by jen menilo tvar ramene.
    Vraci (posuny, pocet, podil): posuny = pole n x 3 v prostoru kostry, pocet = kolika vrcholu se vyhlazeni tyka,
    podil = sila vyhlazeni (0-1) na leve a prave strane."""
    import numpy as np
    n = len(co)
    w_paze = np.array(_vahy_skupin(zdroj, lambda j: j.endswith('Arm')))                 # nadlokti i predlokti
    w_trup = np.array(_vahy_skupin(zdroj, lambda j: j.endswith(('Spine', 'Spine1', 'Spine2', 'Shoulder', 'Neck', 'Hips'))))
    maska = np.clip(3.0 * np.minimum(w_paze, w_trup), 0.0, 1.0)
    e = np.empty(len(zdroj.data.edges) * 2, dtype=np.int32); zdroj.data.edges.foreach_get('vertices', e); e = e.reshape(-1, 2)
    stupen = np.bincount(e.ravel(), minlength=n).astype(np.float64); stupen[stupen == 0] = 1.0

    def prumer(x):
        soucet = np.zeros_like(x); np.add.at(soucet, e[:, 0], x[e[:, 1]]); np.add.at(soucet, e[:, 1], x[e[:, 0]])
        return soucet / (stupen if x.ndim == 1 else stupen[:, None])

    for _ in range(2):                                  # masku rozsirit o dva prstence sousedu...
        okoli = np.zeros(n); np.maximum.at(okoli, e[:, 0], maska[e[:, 1]]); np.maximum.at(okoli, e[:, 1], maska[e[:, 0]])
        maska = np.maximum(maska, okoli)
    for _ in range(3):                                  # ...a zjemnit jeji okraj
        maska = 0.5 * maska + 0.5 * prumer(maska)
    podil = {'Left': 1.0, 'Right': 1.0}
    if armatura is not None:
        hrud = armatura.pose.bones.get(PFX + 'Spine2')
        for strana in podil:
            pb = armatura.pose.bones.get(PFX + strana + 'Arm')
            if pb is None or hrud is None: continue
            uhel = math.degrees((pb.tail - pb.head).normalized().angle(-(hrud.tail - hrud.head).normalized()))
            podil[strana] = max(0.0, min(1.0, (60.0 - uhel) / 20.0))
        if podil['Left'] < 1.0 or podil['Right'] < 1.0:
            Rz = armatura.matrix_world.inverted() @ zdroj.matrix_world
            stred_x = armatura.data.bones[PFX + 'Spine2'].head_local.x
            vlevo = np.array([(Rz @ v.co).x > stred_x for v in zdroj.data.vertices])
            maska = maska * np.where(vlevo, podil['Left'], podil['Right'])
    p0 = np.array([tuple(c) for c in co], dtype=np.float64); p = p0.copy()
    for _ in range(int(kroky)):
        p += (0.5 * maska)[:, None] * (prumer(p) - p)
    return p - p0, int((maska > 0.05).sum()), podil


def priprav_tisk(zdroj, armatura, jmeno='Simon_tisk', **kw):
    """Vytvori tiskovy objekt z aktualni pozy. Vraci (objekt, zprava). Sit je v jednotkach postavy (metry skenu);
    zprava['mm_na_jednotku'] je meritko pro export do milimetru.

    Pocita se v lokalnim prostoru kostry, takze nevadi, kdyz je postava ve scene posunuta, otocena nebo zvetsena."""
    p = dict(VYCHOZI); p.update(kw)
    over_parametry(p)
    # ruce, ktere poza schvalne zmensila (schovane v kapsach), se pro tisk nezvetsuji - jinak by z kapes vylezly
    ruce_zmensene = [strana for strana in ('Left', 'Right') if max(armatura.pose.bones[PFX + strana + 'Hand'].scale) < 0.9]
    t0 = time.time()
    M = armatura.matrix_world.copy(); Minv = M.inverted()
    Rz = Minv @ zdroj.matrix_world                      # sit vuci kostre (bezne jednotkova matice)
    zs = [(Rz @ v.co).z for v in zdroj.data.vertices]
    zmin, zmax = min(zs), max(zs)
    Hf = zmax - zmin                                    # vyska postavy v klidove poze
    k = p['vyska_mm'] / Hf                              # mm vytisku na jednotku postavy
    u = lambda mm: mm / k                               # mm vytisku -> jednotky postavy
    w_hlava = _vahy_skupin(zdroj, lambda n: n.endswith(':Head') or n == 'Head')
    w_nohy = _vahy_skupin(zdroj, lambda n: 'Foot' in n or 'Toe' in n)
    # selektivni zesileni: ruce + prsty, palce a berce + kotniky (posun po normale, plynule podle vah kosti)
    w_ruce = _vahy_skupin(zdroj, lambda n: 'Hand' in n)
    w_palce = _vahy_skupin(zdroj, lambda n: 'Thumb' in n)
    w_berce = _vahy_skupin(zdroj, lambda n: n.endswith('Leg') and 'UpLeg' not in n or n.endswith('Foot'))
    posun = [u(p['zesileni_mm']) * (min(1.0, a) + (p['zesileni_palcu'] - 1.0) * min(1.0, c)) + u(p['zesileni_nohou_mm']) * min(1.0, b) for a, b, c in zip(w_ruce, w_berce, w_palce)]
    atr = zdroj.data.attributes.get(ATR_POSUN)
    if atr is None or atr.domain != 'POINT' or atr.data_type != 'FLOAT':
        if atr is not None: zdroj.data.attributes.remove(atr)
        atr = zdroj.data.attributes.new(ATR_POSUN, 'FLOAT', 'POINT')
    atr.data.foreach_set('value', posun)
    zdroj.data.update()

    docasne = []; ng = None; puvodni_meritko = {}; me = None; ocko_info = None; z_spodek = None; podst_plocha = None; hlazeni = None

    def docasny(ob):
        ob.matrix_world = M                             # pomocne site jsou zadane v lokalnim prostoru kostry
        docasne.append(ob); return ob

    try:
        if abs(p['ruce_meritko'] - 1.0) > 1e-6:
            for strana in ('Left', 'Right'):
                if strana in ruce_zmensene: continue
                pb = armatura.pose.bones[PFX + strana + 'Hand']
                puvodni_meritko[pb.name] = tuple(pb.scale)
                pb.scale = tuple(v * p['ruce_meritko'] for v in pb.scale)
            bpy.context.view_layer.update()
        dg = bpy.context.evaluated_depsgraph_get(); dg.update()

        # napozovana postava v lokalnim prostoru kostry
        ev = zdroj.evaluated_get(dg); em = ev.to_mesh()
        if len(em.vertices) != len(zdroj.data.vertices):
            ev.to_mesh_clear()
            raise RuntimeError('Objekt postavy ma modifikator, ktery meni pocet vrcholu; tiskova priprava potrebuje jen modifikator kostry.')
        Me = Minv @ ev.matrix_world
        co = [Me @ v.co for v in em.vertices]
        ev.to_mesh_clear()
        if p['vyhlazeni_podpazi'] > 0:
            import numpy as np
            posuny, hlazeno, podil = _vyhlazeni_podpazi(zdroj, co, p['vyhlazeni_podpazi'], armatura)
            ah = zdroj.data.attributes.get(ATR_HLAZENI)
            if ah is not None: zdroj.data.attributes.remove(ah)
            ah = zdroj.data.attributes.new(ATR_HLAZENI, 'FLOAT_VECTOR', 'POINT')
            ah.data.foreach_set('vector', posuny.astype(np.float32).ravel()); zdroj.data.update()
            hlazeni = dict(vrcholu=hlazeno, nejvetsi_posun_mm=round(float(np.linalg.norm(posuny, axis=1).max()) * k, 3),
                           sila_vlevo=round(podil['Left'], 3), sila_vpravo=round(podil['Right'], 3))
        # usazeni na zem: nejnizsi bod napozovane postavy prijde do vysky podrazek klidove pozy
        dz = min(c.z for c in co) - zmin
        zem = Vector((0.0, 0.0, dz))
        co = [c - zem for c in co]
        bx = (min(c.x for c in co), max(c.x for c in co)); by = (min(c.y for c in co), max(c.y for c in co)); bz = (min(c.z for c in co), max(c.z for c in co))
        z_rez = zmin + u(p['rez_podlahy_mm'])
        z_spodek = z_rez                                  # rovina, na ktere bude vytisk lezet (bez podstavce = rez podrazkami)
        m = u(20.0) + u(p['nafouknuti_mm'])
        rez_ob = docasny(kvadr_mesh('_tisk_rez', (bx[0] - m, by[0] - m, bz[0] - m), (bx[1] + m, by[1] + m, z_rez)))
        pridat = []

        if p['ocko']:
            hb = armatura.pose.bones[PFX + 'Head']
            Mh = hb.matrix                                                  # prostor kostry
            osa = (Mh.to_3x3() @ Vector((0, 1, 0))).normalized()          # osa hlavy (od krku k temeni)
            kloub = hb.head - zem
            xh = (Mh.to_3x3() @ Vector((1, 0, 0))).normalized()
            yh = osa.cross(xh).normalized()                                 # predozadni osa hlavy
            xh = yh.cross(osa).normalized()                                 # pravoleva osa hlavy
            hl = [(i, (c - kloub).dot(xh), (c - kloub).dot(yh), (c - kloub).dot(osa)) for i, c in enumerate(co) if w_hlava[i] >= 0.5]
            if not hl:
                raise RuntimeError('Nepodarilo se najit hlavu pro ocko.')
            h_max = max(t[3] for t in hl)
            # stred lebky (ne kloub kosti): stred obrysu hlavy v pasu nad usima
            pas = [t for t in hl if h_max - 0.065 * Hf <= t[3] <= h_max - 0.006 * Hf] or hl
            cx = (min(t[1] for t in pas) + max(t[1] for t in pas)) / 2; cy = (min(t[2] for t in pas) + max(t[2] for t in pas)) / 2
            r = u(p['ocko_tl_mm']) / 2; R = u(p['ocko_dira_mm']) / 2 + r
            # temeno = nejvyssi bod hlavy pod pudorysem ocka
            pod_ockem = [t[3] for t in hl if abs(t[1] - cx) <= R + r and abs(t[2] - cy) <= r + u(0.4)]
            if not pod_ockem:
                raise RuntimeError('Nepodarilo se najit temeno hlavy pro ocko.')
            h_top = max(pod_ockem) + u(p['nafouknuti_mm'])
            stred = kloub + xh * cx + yh * cy + osa * (h_top + u(p['ocko_zapusteni_mm']) + u(p['ocko_dira_mm']) / 2)
            Mo = Matrix((xh, yh, osa)).transposed().to_4x4()               # lokalni X -> pravoleva, Y -> osa diry (predozadni), Z -> osa hlavy
            Mo.translation = stred
            pridat.append(docasny(torus_mesh('_tisk_ocko', R, r, matrix=Mo)))
            if p['ocko_stopka_mm'] > 0:
                rs = u(p['ocko_stopka_mm']) / 2
                # elipticky valec: od 2.5 mm pod temenem po stredovou kruznici ocka dole; do hloubky jen tak silny jako ocko
                z1 = -R; z0 = -(u(p['ocko_dira_mm']) / 2 + u(p['ocko_zapusteni_mm']) + u(2.5))
                pridat.append(docasny(valec_mesh('_tisk_stopka', rs, min(rs, r), z0, z1, matrix=Mo)))
            ocko_info = dict(stred=stred.copy(), osa_diry=yh.copy(), osa_hlavy=osa.copy(), R=R, r=r)

        if p['podstavec']:
            # pudorys bot: vrcholy chodidel, ktere stoji na zemi (do 5 % vysky postavy nad podlahou)
            nohy = [c for i, c in enumerate(co) if w_nohy[i] > 0.5 and c.z < zmin + 0.05 * Hf]
            if len(nohy) < 10:
                raise RuntimeError('Podstavec: zadne chodidlo nestoji na zemi (v teto poze vypni podstavec).')
            o = u(p['podstavec_okraj_mm']); tl = u(p['podstavec_tl_mm'])
            presah = min(u(0.15), tl / 3)                 # o kolik podstavec zasahuje do podrazek, aby s nimi srostl
            pod = docasny(podstavec_mesh('_tisk_podstavec', [(c.x, c.y) for c in nohy], o, z_rez + presah - tl, z_rez + presah, zkoseni=min(tl * 0.35, u(0.6))))
            pridat.append(pod)
            z_spodek = z_rez + presah - tl
            podst_plocha = max((f.area for f in pod.data.polygons if f.normal.z < -0.99), default=0.0)

        voxel = u(p['voxel_mm'])
        pasmo = max(3, int(math.ceil(max(p['otevreni_mm'], p['uzavreni_mm'], p['nafouknuti_mm']) / p['voxel_mm'])) + 2)
        ng = _strom(zdroj, voxel, pasmo, any(v > 0 for v in posun), dz, u(p['nafouknuti_mm']), u(p['uzavreni_mm']), u(p['otevreni_mm']), rez_ob, pridat, p['zaobleni'], hlazeni is not None)
        nosic = bpy.data.objects.new('_tisk_nosic', bpy.data.meshes.new('_tisk_nosic'))
        bpy.context.scene.collection.objects.link(nosic); docasny(nosic)
        md = nosic.modifiers.new('tisk', 'NODES'); md.node_group = ng
        dg = bpy.context.evaluated_depsgraph_get(); dg.update()
        me = bpy.data.meshes.new_from_object(nosic.evaluated_get(dg))
        segmenty = {}
        for nazev, kosti in REGIONY.items():
            segmenty[nazev] = [(tuple(armatura.pose.bones[PFX + b].head - zem), tuple(armatura.pose.bones[PFX + b].tail - zem)) for b in kosti]
    finally:
        for jm, sc in puvodni_meritko.items():
            armatura.pose.bones[jm].scale = sc
        for ob in docasne:
            dat = ob.data; bpy.data.objects.remove(ob, do_unlink=True)
            if dat is not None and dat.users == 0: bpy.data.meshes.remove(dat)
        for skupina in list(bpy.data.node_groups):         # i kdyby stavba stromu uzlu spadla v pulce
            if skupina.name.startswith('_tisk_tmp'):
                bpy.data.node_groups.remove(skupina)
        for jm_atr in (ATR_HLAZENI,):                      # docasne atributy na siti postavy uz nejsou potreba
            atr_h = zdroj.data.attributes.get(jm_atr)
            if atr_h is not None: zdroj.data.attributes.remove(atr_h)
        atr = zdroj.data.attributes.get(ATR_POSUN)
        if atr is not None:
            zdroj.data.attributes.remove(atr)
        bpy.context.view_layer.update()

    zprava = dict(parametry=p, mm_na_jednotku=k, usazeni_na_zem_mm=round(dz * k, 3), cas_objem_s=round(time.time() - t0, 2), surove_plochy=len(me.polygons))
    zprava['ruce_zmensene_v_poze'] = ruce_zmensene
    zprava['vyhlazeni_podpazi'] = hlazeni
    if len(me.polygons) == 0:
        bpy.data.meshes.remove(me)
        raise RuntimeError('Tiskova sit je prazdna (objemove uzly nevratily zadnou geometrii).')
    zprava['uklid'] = uklid(me)
    if p['hlazeni_site'] > 0:
        zprava['hlazeni_site'] = _vyhlad_sit(me, int(p['hlazeni_site']), z_spodek, voxel, k)
    zprava['decimace_pouzita'] = 1.0
    if p['decimace'] < 1.0:
        # zjednoduseni site; kdyby pri nem vzniklo protinani ploch (stava se u uzkych sterbin), zkusi se setrnejsi stupen
        for pomer in sorted({p['decimace'], max(p['decimace'], 0.5), max(p['decimace'], 0.7)}):
            if pomer >= 1.0: break
            me2 = _decimuj(me, pomer)
            uk2 = uklid(me2)
            if _protinani(me2) == 0 and uk2['skorepin'] == 1:
                bpy.data.meshes.remove(me); me = me2
                zprava['decimace_pouzita'] = pomer; zprava['uklid_po_decimaci'] = uk2
                break
            bpy.data.meshes.remove(me2)
    for poly in me.polygons: poly.use_smooth = False
    zaloha = me.copy()
    zprava['spodek'] = zarovnej_spodek(me, z_spodek, u(0.04), k)
    if _protinani(me) > 0:
        # vyjimecne (ostra spodni hrana bez zaobleni) by zarovnani vytvorilo protinani: spodek se necha, jak vysel z objemu
        bpy.data.meshes.remove(me); me = zaloha
        plocha, zmin = _dosedaci_plocha(me, z_spodek, u(0.04))
        zprava['spodek'] = dict(zarovnano_vrcholu=0, poznamka='bez zarovnani (rovinnost do 0.04 mm)', dosedaci_plocha_mm2=round(plocha * k * k, 1), nejnizsi_bod_pod_rovinou_mm=round((z_spodek - zmin) * k, 4))
    else:
        bpy.data.meshes.remove(zaloha)
    zprava['kontroly'] = kontroly(me, k)
    vady = []
    if not zprava['kontroly']['v_poradku']:
        vady.append('sit neni v poradku (vodotesnost / vice kusu / protinani)')
    if ocko_info is not None:
        zprava['ocko'] = over_ocko(me, ocko_info, k)
        if not zprava['ocko']['v_poradku']:
            vady.append('ocko neni v poradku (chybi nebo je dira zakryta)')
    if podst_plocha is not None:
        dosed = zprava['spodek']['dosedaci_plocha_mm2']; cekano = podst_plocha * k * k
        zprava['podstavec'] = dict(dosedaci_plocha_mm2=dosed, navrzena_plocha_mm2=round(cekano, 1), v_poradku=bool(dosed >= 0.6 * cekano))
        if not zprava['podstavec']['v_poradku']:
            vady.append('podstavec nesrostl s postavou (chodidla nestoji na zemi?)')
    zprava['stabilita'] = stabilita(me, z_spodek, k)
    zprava['vady'] = vady
    zprava['kontroly']['v_poradku'] = not vady
    tl = tloustka(me, k)
    tl_s = sorted(tl); n = len(tl_s)
    zprava['tloustka_mm'] = dict(p1=round(tl_s[int(n * 0.01)], 3), p5=round(tl_s[int(n * 0.05)], 3), median=round(tl_s[n // 2], 3),
                                 podil_pod_0_8=round(sum(1 for t in tl if t < 0.8) / n, 4), podil_pod_1_2=round(sum(1 for t in tl if t < 1.2) / n, 4),
                                 poznamka='odhad paprskem z povrchu dovnitr; v ostrych koutech vychazi nizsi nez skutecnost')
    zprava['tloustka_oblasti_mm'] = tloustka_oblasti(me, tl, segmenty, k)
    # hotovy objekt (stary stejneho jmena se nahradi)
    stary = bpy.data.objects.get(jmeno)
    if stary is not None:
        sd = stary.data; bpy.data.objects.remove(stary, do_unlink=True)
        if sd is not None and sd.users == 0: bpy.data.meshes.remove(sd)
    me.name = jmeno
    ob = bpy.data.objects.new(jmeno, me)
    bpy.context.scene.collection.objects.link(ob)
    zprava['cas_celkem_s'] = round(time.time() - t0, 2)
    return ob, zprava


def _vyhlad_sit(me, kroky, z_spodek, voxel, k):
    """Vyhladi drobne zoubky, ktere na ostrych hranach nechava objemova mrizka. Kazdy krok je par vyhlazeni a opacneho posunu
    (Taubin), takze se postava nescvrkne. Spodni rovina zustava na miste. Meni sit 'me', vraci nejvetsi a bezny posun v mm."""
    import numpy as np
    n = len(me.vertices); co = np.empty(n * 3, np.float32); me.vertices.foreach_get('co', co); p0 = co.reshape(-1, 3).astype(np.float64); p = p0.copy()
    e = np.empty(len(me.edges) * 2, np.int32); me.edges.foreach_get('vertices', e); e = e.reshape(-1, 2)
    stupen = np.maximum(np.bincount(e.ravel(), minlength=n), 1).astype(np.float64)[:, None]; pevne = np.abs(p[:, 2] - z_spodek) < 0.5 * voxel
    for _ in range(kroky):
        for sila in (0.5, -0.53):
            soucet = np.zeros_like(p); np.add.at(soucet, e[:, 0], p[e[:, 1]]); np.add.at(soucet, e[:, 1], p[e[:, 0]])
            d = sila * (soucet / stupen - p); d[pevne] = 0.0; p += d
    me.vertices.foreach_set('co', p.astype(np.float32).ravel()); me.update()
    posun = np.linalg.norm(p - p0, axis=1) * k
    return dict(nejvetsi_posun_mm=round(float(posun.max()), 3), median_posunu_mm=round(float(np.median(posun)), 3))


def _decimuj(me, pomer):
    """Vrati novou sit zjednodusenou na dany podil trojuhelniku (puvodni sit nemeni)."""
    tmp = bpy.data.objects.new('_tisk_dec', me)
    bpy.context.scene.collection.objects.link(tmp)
    try:
        dm = tmp.modifiers.new('decimace', 'DECIMATE'); dm.ratio = pomer
        dg = bpy.context.evaluated_depsgraph_get(); dg.update()
        return bpy.data.meshes.new_from_object(tmp.evaluated_get(dg))
    finally:
        bpy.data.objects.remove(tmp, do_unlink=True)


def _protinani(me):
    """Pocet paru trojuhelniku, ktere se protinaji a nemaji spolecny vrchol."""
    bm = bmesh.new(); bm.from_mesh(me); bm.faces.ensure_lookup_table()
    strom = BVHTree.FromBMesh(bm, epsilon=0.0)
    n = 0
    for i, j in strom.overlap(strom):
        if i >= j: continue
        vi = {v.index for v in bm.faces[i].verts}
        if any(v.index in vi for v in bm.faces[j].verts): continue
        n += 1
    bm.free()
    return n


def stabilita(me, z_spodek, k):
    """Teziste vytisku a rezerva proti prevraceni: vzdalenost prumetu teziste od okraje dosedaci plochy (kladna = stoji)."""
    from mathutils.geometry import convex_hull_2d
    bm = bmesh.new(); bm.from_mesh(me)
    V = 0.0; C = Vector((0.0, 0.0, 0.0))
    for f in bm.faces:
        a, b, c = (l.vert.co for l in f.loops)
        v = a.dot(b.cross(c)) / 6.0
        V += v; C += (a + b + c) * (v / 4.0)
    C = C / V if abs(V) > 1e-18 else C
    spod = [Vector((v.co.x, v.co.y)) for v in bm.verts if abs(v.co.z - z_spodek) < 1e-7]
    bm.free()
    out = dict(teziste_mm=[round(C.x * k, 2), round(C.y * k, 2), round((C.z - z_spodek) * k, 2)])
    if len(spod) < 3:
        out.update(rezerva_mm=None, stoji=False); return out
    hull = [spod[i] for i in convex_hull_2d(spod)]
    pl = sum(hull[i].x * hull[(i + 1) % len(hull)].y - hull[(i + 1) % len(hull)].x * hull[i].y for i in range(len(hull)))
    if pl < 0: hull.reverse()
    c2 = Vector((C.x, C.y)); rez = 1e18
    for i in range(len(hull)):
        a = hull[i]; b = hull[(i + 1) % len(hull)]; e = b - a
        if e.length < 1e-12: continue
        d = (e.x * (c2.y - a.y) - e.y * (c2.x - a.x)) / e.length      # kladne = vlevo od hrany = uvnitr (obal proti smeru hodin)
        rez = min(rez, d)
    out.update(rezerva_mm=round(rez * k, 2), stoji=bool(rez > 0))
    return out


def _dosedaci_plocha(me, z, tol):
    """Plocha trojuhelniku, ktere lezi v rovine z (s toleranci) a miri dolu."""
    bm = bmesh.new(); bm.from_mesh(me); bm.normal_update()
    pl = sum(f.calc_area() for f in bm.faces if f.normal.z < -0.999 and all(abs(l.vert.co.z - z) <= tol for l in f.loops))
    zmin = min(v.co.z for v in bm.verts)
    bm.free()
    return pl, zmin


def zarovnej_spodek(me, z, tol, k):
    """Vrcholy spodni plochy (do 'tol' od roviny z, normala temer presne dolu) polozi presne do roviny, aby vytisk dosedl
    celou plochou. Meni sit 'me' na miste."""
    bm = bmesh.new(); bm.from_mesh(me); bm.normal_update()
    n = 0; maxd = 0.0
    for v in bm.verts:
        d = abs(v.co.z - z)
        if d <= tol and v.normal.z < -0.9:
            maxd = max(maxd, d); v.co.z = z; n += 1
    bmesh.ops.dissolve_degenerate(bm, dist=1e-7, edges=bm.edges)
    bmesh.ops.triangulate(bm, faces=bm.faces)
    bm.to_mesh(me); bm.free(); me.update()
    plocha, zmin = _dosedaci_plocha(me, z, 1e-7)            # 1e-7: presnost ulozeni souradnic (float32)
    return dict(zarovnano_vrcholu=n, nejvetsi_odchylka_pred_mm=round(maxd * k, 4), dosedaci_plocha_mm2=round(plocha * k * k, 1), nejnizsi_bod_pod_rovinou_mm=round((z - zmin) * k, 4))


def over_ocko(me, info, k):
    """Overi, ze ocko v siti opravdu je a ze dira je pruchozi: nejblizsi povrch od stredu diry a od bodu na ose diry pred/za ockem."""
    bm = bmesh.new(); bm.from_mesh(me)
    tree = BVHTree.FromBMesh(bm)
    stred = info['stred']; osa = info['osa_diry']; R = info['R']; r = info['r']
    d0 = tree.find_nearest(stred)[3]
    # volny prumer = 2x nejmensi vzdalenost povrchu od osy diry uvnitr tloustky ocka
    volny = 1e9
    for t in (-0.8, -0.4, 0.0, 0.4, 0.8):
        d = tree.find_nearest(stred + osa * (t * r))[3]
        volny = min(volny, d)
    # material ocka nahore: bod na stredove kruznici nad dirou musi lezet uvnitr materialu (povrch je od nej ~r)
    vrchol = stred + info['osa_hlavy'] * R
    dv = tree.find_nearest(vrchol)[3]
    bm.free()
    pozadovany = 2 * (R - r) * k
    volny_mm = 2 * volny * k
    ok = (volny_mm >= pozadovany - 0.35) and (abs(dv - r) * k < 0.35)
    return dict(v_poradku=bool(ok), volny_prumer_diry_mm=round(volny_mm, 2), pozadovany_prumer_mm=round(pozadovany, 2), tloustka_ocka_mm=round(2 * dv * k, 2))


def export_stl(ob, cesta, mm_na_jednotku):
    """Zapise binarni STL v milimetrech (spodek modelu na z=0). Nepouziva operatory, takze funguje v kazdem rezimu Blenderu.
    Pouzivaji se souradnice site (poloha objektu ve scene se ignoruje)."""
    import numpy as np, struct
    me = ob.data
    slozka = os.path.dirname(cesta)
    if slozka: os.makedirs(slozka, exist_ok=True)
    me.calc_loop_triangles()
    nv = len(me.vertices); nt = len(me.loop_triangles)
    co = np.empty(nv * 3, np.float32); me.vertices.foreach_get('co', co); co = co.reshape(-1, 3).astype(np.float64)
    tri = np.empty(nt * 3, np.int32); me.loop_triangles.foreach_get('vertices', tri); tri = tri.reshape(-1, 3)
    co = co * float(mm_na_jednotku)
    co[:, 2] -= co[:, 2].min()
    a = co[tri[:, 0]]; b = co[tri[:, 1]]; c = co[tri[:, 2]]
    n = np.cross(b - a, c - a); ln = np.linalg.norm(n, axis=1); ln[ln == 0] = 1.0; n = n / ln[:, None]
    rec = np.zeros(nt, dtype=[('n', '<f4', 3), ('a', '<f4', 3), ('b', '<f4', 3), ('c', '<f4', 3), ('attr', '<u2')])
    rec['n'] = n; rec['a'] = a; rec['b'] = b; rec['c'] = c
    hlavicka = b'Simon figurka - jednotky mm'.ljust(80, b' ')
    with open(cesta, 'wb') as f:
        f.write(hlavicka); f.write(struct.pack('<I', nt)); f.write(rec.tobytes())
    return cesta
