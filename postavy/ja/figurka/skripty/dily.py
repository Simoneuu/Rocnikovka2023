"""ROZDELENI MODELU V ZIVOTNI VELIKOSTI NA DILY PRO 3D TISK
Panel "Chill guy 1:1": vpravo ve 3D okne zalozka "Chill guy" (kdyz postranni panel nevidis, zmackni N).

  1. Navrhnout rezy     rozmisti obdelniky rezu tak, aby se kazdy dil vesel do zadane velikosti; vyhyba se obliceji a logu
  2. Rozdelit na dily   rozrizne model na uzavrene dily a do styku vyvrta otvory na spojovaci koliky
  3. Exportovat dily    kazdy dil ulozi jako STL v milimetrech (spodkem na z = 0) a prida seznam dilu (CSV) a postup lepeni
  Ulozit cely model     cela postava jako jedno STL v milimetrech, na rozriznuti az ve sliceru

Rezy jdou mezi kroky 1 a 2 posouvat, otacet, mazat i pridavat (Shift+D). Rez rozrizne jen ty dily, u kterych obdelnik zakryva
vetsinu prurezu (aspon 70 %). Vsechno se pocita ve svetovych souradnicich: 1 jednotka = 1 m, takze kdyz model zvetsis, zvetsi se i dily.
"""
import bpy, blf, bmesh, math, os, unicodedata
import numpy as np
from mathutils import Vector, Matrix
from mathutils.bvhtree import BVHTree
from bpy.props import FloatProperty, BoolProperty, StringProperty, PointerProperty

MODEL = 'Chill_guy_1_1'
KOL_REZY, KOL_DILY = 'Řezy', 'Díly'
SLOZKA = 'chill_guy_dily'
VYSKA_0 = 'vyska_cm_puvodni'          # vlastni vlastnost modelu: vyska pri meritku 1

# Kde se smi rezat: (od, do, cena) v podilu vysky postavy. Vysoka cena = misto, kteremu se navrh rezu vyhyba.
CENA_REZU = 3.0                       # kazdy rez neco stoji, aby jich nebylo zbytecne moc
CENY = ((0.856, 0.875, 40.0),         # brada
        (0.875, 0.9405, 60.0),        # usta, nos, oci a oboci
        (0.9405, 0.946, 26.0), (0.946, 0.952, 22.0), (0.952, 0.965, 20.0),      # celo: kdyz uz rez hlavou musi byt, tak co nejvys
        (0.729, 0.749, 8.0),          # logo na hrudi
        (0.489, 0.526, 6.0),          # lem mikiny
        (0.545, 0.600, 1.0),          # konce rukavu u kapes
        (0.000, 0.062, 5.0))          # boty
DOBRA_MISTA = ((0.482, 0.4885, 1.5), (0.066, 0.075, 1.0), (0.967, 0.9735, 1.0), (0.9735, 0.980, 2.0))      # pod lemem mikiny, nad botou, u kraje vlasu
# Hlava se oddeli sikmym rezem, ktery vede pod bradou a nad okrajem kapuce: oblicej zustane vcelku. Spara jde po krku a pod celisti,
# takze je na nem videt a po slepeni se musi zatmelit.
KRK_BOD, KRK_SKLON = (0.0, 0.0, 1.487), 22.0        # bod v mistnich souradnicich modelu a sklon dopredu ve stupnich
# Mista, kudy nemaji vest svisle rezy (mistni souradnice modelu, v metrech): (x od, x do, z od, z do, cena)
MIMO_X = ((0.076, 0.136, 1.249, 1.282, 8.0),                                                    # logo na hrudi
          (-0.045, -0.013, 1.150, 1.390, 4.0), (0.016, 0.042, 1.150, 1.390, 4.0),               # snurky mikiny
          (-0.065, 0.085, 1.400, 1.600, 8.0))                                                   # hrdlo a tricko
# Hlava: rez vede az za usima. Kdyz je i s usima sirsi nez dil, vede tesne pred nimi: oblicej (ten je uzsi) zustane vcelku a puli se
# jen zatylek. OBLICEJ_X = kudy nepulit dil s oblicejem, ZATYLEK_X = kudy pulit zatylek.
ZA_USIMA_Y, PRED_USIMA_Y, OBLICEJ_X, ZATYLEK_X = 0.043, (-0.030, -0.019), (-0.045, 0.078), (-0.020, 0.050)
DROBEK = 80e-6                        # dil mensi nez 80 cm3 se zkusi prilepit k sousedovi
ZAHODIT = 3e-6                        # co prilepit nejde a je to mensi nez 3 cm3, to se zahodi (nerovnost u spary)
TENKY = 0.030                         # tenci dily (do nich se uz kolik nevejde) se navrh snazi nedelat
TOLERANCE = 0.0015                    # o tolik smi dil prekrocit zadanou velikost


# ---------------------------------------------------------------- site
def _sit(nazev, V, plochy_start, plochy_pocet, smycky, mat=None, uv=None, materialy=()):
    me = bpy.data.meshes.new(nazev)
    me.vertices.add(len(V)); me.vertices.foreach_set('co', np.asarray(V, np.float32).ravel())
    me.loops.add(len(smycky)); me.loops.foreach_set('vertex_index', np.asarray(smycky, np.int32))
    me.polygons.add(len(plochy_start)); me.polygons.foreach_set('loop_start', np.asarray(plochy_start, np.int32))
    for m in materialy: me.materials.append(m)
    if mat is not None: me.polygons.foreach_set('material_index', np.asarray(mat, np.int32))
    if uv is not None:
        ul = me.uv_layers.new(name='UVMap'); ul.data.foreach_set('uv', np.asarray(uv, np.float32).ravel())
    me.update(calc_edges=True); me.validate(verbose=False)
    return me


def _pole(me):
    V = np.empty(len(me.vertices) * 3, np.float32); me.vertices.foreach_get('co', V)
    return V.reshape(-1, 3).astype(np.float64)


def _troj(me):
    me.calc_loop_triangles(); T = np.empty(len(me.loop_triangles) * 3, np.int32); me.loop_triangles.foreach_get('vertices', T)
    return T.reshape(-1, 3)


def _zahod(me):
    if me is not None and me.users == 0: bpy.data.meshes.remove(me)


def _komponenty(me):
    """Rozdeli sit na souvisle casti (kazda jako nova sit). Kdyz je jedna, vrati ji beze zmeny."""
    n = len(me.vertices)
    if n == 0: return []
    e = np.empty(len(me.edges) * 2, np.int32); me.edges.foreach_get('vertices', e); e = e.reshape(-1, 2)
    zn = np.arange(n)
    while True:                                          # sireni nejmensiho cisla po hranach
        stare = zn.copy(); m = np.minimum(zn[e[:, 0]], zn[e[:, 1]])
        np.minimum.at(zn, e[:, 0], m); np.minimum.at(zn, e[:, 1], m); zn = zn[zn]
        if np.array_equal(zn, stare): break
    koreny = np.unique(zn)
    if len(koreny) == 1: return [me]
    ls = np.empty(len(me.polygons), np.int32); lt = ls.copy(); mi = ls.copy()
    me.polygons.foreach_get('loop_start', ls); me.polygons.foreach_get('loop_total', lt); me.polygons.foreach_get('material_index', mi)
    lv = np.empty(len(me.loops), np.int32); me.loops.foreach_get('vertex_index', lv)
    uv = None
    if me.uv_layers.active: uv = np.empty(len(me.loops) * 2, np.float32); me.uv_layers.active.data.foreach_get('uv', uv); uv = uv.reshape(-1, 2)
    V = _pole(me); zp = zn[lv[ls]]; zl = np.repeat(zp, lt); out = []
    for k in koreny:
        mp = zp == k
        if not mp.any(): continue
        ml = zl == k; mv = zn == k; prevod = np.cumsum(mv) - 1; pocty = lt[mp]
        out.append(_sit(me.name, V[mv], np.concatenate(([0], np.cumsum(pocty)[:-1])), pocty, prevod[lv[ml]], mi[mp], uv[ml] if uv is not None else None, list(me.materials)))
    return out


def _miry(me):
    """(nejmensi roh, nejvetsi roh, objem v m3, povrch v m2)"""
    V = _pole(me); T = _troj(me); a, b, c = V[T[:, 0]], V[T[:, 1]], V[T[:, 2]]; x = np.cross(b - a, c - a)
    return V.min(0), V.max(0), float((a * np.cross(b, c)).sum() / 6.0), float(np.linalg.norm(x, axis=1).sum() / 2.0)


def _boolean(me, nuz, operace):
    """Booleovska operace resenim MANIFOLD: rychla a z uzavrenych siti dela zase uzavrene."""
    sc = bpy.context.scene; A = bpy.data.objects.new('_dil_a', me); N = bpy.data.objects.new('_dil_b', nuz)
    sc.collection.objects.link(A); sc.collection.objects.link(N)
    try:
        md = A.modifiers.new('rez', 'BOOLEAN'); md.object = N; md.operation = operace; md.solver = 'MANIFOLD'; md.material_mode = 'TRANSFER'
        dg = bpy.context.evaluated_depsgraph_get(); dg.update()
        return bpy.data.meshes.new_from_object(A.evaluated_get(dg))
    finally:
        bpy.data.objects.remove(A, do_unlink=True); bpy.data.objects.remove(N, do_unlink=True)


def _material_rezu():
    m = bpy.data.materials.get('Řez')
    if m is None:
        m = bpy.data.materials.new('Řez'); m.diffuse_color = (0.75, 0.75, 0.72, 1.0)
        if m.node_tree is None: m.use_nodes = True
        b = next((n for n in m.node_tree.nodes if n.type == 'BSDF_PRINCIPLED'), None)
        if b: b.inputs['Base Color'].default_value = (0.75, 0.75, 0.72, 1.0)
    return m


def _poloprostor(c, n, L):
    """Velky kvadr, jehoz jedna stena lezi v rovine (c, n) a ktery saha na stranu normaly."""
    n = Vector(n).normalized(); u = n.orthogonal().normalized(); v = n.cross(u); c = Vector(c)
    rohy = [c + u * (a * L) + v * (b * L) + n * h for h in (0.0, 2 * L) for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    me = bpy.data.meshes.new('_nuz'); me.from_pydata(rohy, [], [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)])
    me.materials.append(_material_rezu()); me.update(); return me


def _prurez(me, c, n):
    """Body, ve kterych hrany site protinaji rovinu (pole k x 3; prazdne, kdyz ji neprotinaji)."""
    V = _pole(me); d = (V - np.array(c)) @ np.array(n)
    if d.min() > -1e-6 or d.max() < 1e-6: return np.zeros((0, 3))
    e = np.empty(len(me.edges) * 2, np.int32); me.edges.foreach_get('vertices', e); e = e.reshape(-1, 2)
    a, b = d[e[:, 0]], d[e[:, 1]]; m = (a > 0) != (b > 0); a, b, e = a[m], b[m], e[m]; t = (a / (a - b))[:, None]
    return V[e[:, 0]] * (1 - t) + V[e[:, 1]] * t


def _plocha_prurezu(me, c, n):
    """Plocha rezu site rovinou (m2)."""
    n = np.array(n, float); V = _pole(me) - np.array(c, float); T = _troj(me); d = V[T] @ n; s = d > 0; k = s.sum(1); m = (k == 1) | (k == 2)
    if not m.any(): return 0.0
    P, d, s, k = V[T][m], d[m], s[m], k[m]; sam = np.where(k == 1, s.argmax(1), (~s).argmax(1)); r = np.arange(len(P)); body = []
    for j in (1, 2):
        q = (sam + j) % 3; t = d[r, sam] / (d[r, sam] - d[r, q]); body.append(P[r, sam] + (P[r, q] - P[r, sam]) * t[:, None])
    return abs(float((np.where(k == 1, 1, -1)[:, None] * np.cross(body[0], body[1])).sum(0) @ n) / 2.0)


def _zakryto(me, c, n, u, v, a, b):
    """Jakou cast plochy prurezu rovinou (c, n) zakryva obdelnik s osami u, v a pulstranami a, b (0 az 1). None = rovina sit neprotina."""
    c, n, u, v = (np.array(q, float) for q in (c, n, u, v)); V = _pole(me) - c; T = _troj(me); d = V[T] @ n; s = d > 0; k = s.sum(1); m = (k == 1) | (k == 2)
    if not m.any(): return None
    P, d, s, k = V[T][m], d[m], s[m], k[m]; sam = np.where(k == 1, s.argmax(1), (~s).argmax(1)); r = np.arange(len(P)); body = []
    for j in (1, 2):
        q = (sam + j) % 3; t = d[r, sam] / (d[r, sam] - d[r, q]); body.append(P[r, sam] + (P[r, q] - P[r, sam]) * t[:, None])
    x0, x1, y0, y1 = body[0] @ u, body[1] @ u, body[0] @ v, body[1] @ v; zn = np.where(k == 1, 1.0, -1.0); cela = abs((zn * (x0 + x1) * (y1 - y0)).sum()) / 2
    if cela < 1e-7: return None
    ya, yb = np.clip(y0, -b, b), np.clip(y1, -b, b); dy = np.where(np.abs(y1 - y0) > 1e-12, y1 - y0, 1.0); uvn = 0.0
    for t in (np.arange(8) + 0.5) / 8: uvn += (zn * (np.clip(x0 + (x1 - x0) * (ya + (yb - ya) * t - y0) / dy, -a, a) + a) * (yb - ya)).sum() / 8       # Greenova veta po obvodu prurezu
    return float(abs(uvn) / cela)


def _zkontroluj(me):
    """Rozriznout jde jen uzavrene teleso. Kdyz uzivatel model upravil a zustala v nem dira, rekne mu to srozumitelne."""
    T = _troj(me).astype(np.int64); k = max(len(me.vertices), 1); e = np.concatenate((T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]))
    if len(T) == 0 or not np.array_equal(np.sort(e[:, 0] * k + e[:, 1]), np.sort(e[:, 1] * k + e[:, 0])) or _miry(me)[2] <= 0:
        raise RuntimeError('Model není uzavřený (má díru nebo obrácené plochy), takže ho nejde rozříznout. Vrať své úpravy modelu (Ctrl+Z) nebo otevři soubor znovu.')


def _rozrizni(me, c, n, L):
    """(cast pod rovinou, cast nad rovinou)"""
    nuz = _poloprostor(c, n, L); nad = _boolean(me, nuz, 'INTERSECT'); pod = _boolean(me, nuz, 'DIFFERENCE'); _zahod(nuz)
    return pod, nad


_SMERY = np.array([(math.cos(math.pi * i / 36), math.sin(math.pi * i / 36)) for i in range(72)]).T


def _natoceni(me, limit=None):
    """Jak dil polozit na podlozku: (matice 3x3, vejde se do limitu?). Zkousi polohu, v jake je na postave, a kazdy z jeho rezu dole.
    Vybere tu, ktera se vejde, neprevrati se, ma velkou plochu na podlozce a malo previsu. Pri podobnem vysledku zustane dil tak,
    jak je na postave (hlava polozena na sikmem rezu pod bradou). limit = sirka, hloubka a vyska v metrech."""
    V = _pole(me); me.calc_loop_triangles(); q = me.loop_triangles; n = len(q); T = np.empty(n * 3, np.int32); q.foreach_get('vertices', T); T = T.reshape(-1, 3); mi = np.empty(n, np.int32); q.foreach_get('material_index', mi)
    a, b, c = V[T[:, 0]], V[T[:, 1]], V[T[:, 2]]; x = np.cross(b - a, c - a); d = np.linalg.norm(x, axis=1); A = d / 2; N = x / np.maximum(d, 1e-20)[:, None]; w = (a * np.cross(b, c)).sum(1); tez = (w[:, None] * (a + b + c)).sum(0) / (4 * w.sum())
    rez = np.isin(mi, [k for k, m in enumerate(me.materials) if m is not None and m.name.startswith('Řez')]); zbyva = rez.copy(); smery = [np.array([0.0, 0.0, -1.0])]
    for _ in range(24):                                  # smery rovnych rezu od nejvetsiho; steny otvoru na koliky maji plosky male
        i = int(np.argmax(np.where(zbyva, A, 0.0)))
        if not zbyva[i] or A[i] < 2e-5: break
        m = zbyva & (N @ N[i] > 0.99999); zbyva &= ~m
        if A[m].sum() >= 5e-4 and N[i][2] > -0.99999: smery.append(N[i])
    volby = []
    for k in smery:
        M = np.eye(3) if k[2] < -0.99999 else np.diag((1.0, -1.0, -1.0)) if k[2] > 0.99999 else np.array(Vector(k).rotation_difference(Vector((0, 0, -1))).to_matrix())
        W = V @ M.T; dno = W[:, 2].min(); nz = N @ M[2]; zt = W[:, 2][T].max(1) - dno; spod = (nz < -0.9999) & (zt < 5e-5); plocha = A[spod].sum() * 1e4; t = M @ tez
        okraj = float(((W[np.unique(T[spod])][:, :2] @ _SMERY).max(0) - t[:2] @ _SMERY).min()) if plocha > 0.5 else -0.1
        uhel = math.degrees(math.atan2(okraj, t[2] - dno)); previs = A[(nz < -0.7072) & (zt > 5e-4) & ~zbyva].sum() * 1e4       # o kolik jde dil naklonit, nez spadne; cm2 previsu
        cena = previs + 5.0 * max(0.0, 12.0 - uhel) + 0.5 * max(0.0, 40.0 - plocha) + (0.0 if k[2] < -0.7 else 12.0); vejde = True
        if limit is not None:
            r = np.ptp(W, axis=0) - TOLERANCE; vejde = bool(r[2] <= limit[2] and max(r[:2]) <= max(limit[:2]) and min(r[:2]) <= min(limit[:2]))
            if vejde and (r[0] > limit[0] or r[1] > limit[1]): M = np.array(((0.0, -1.0, 0.0), (1.0, 0.0, 0.0), (0.0, 0.0, 1.0))) @ M       # na podlozku se vejde az po otoceni o 90 stupnu
        volby.append((not vejde, cena, M))
    nevejde, _, M = min(volby, key=lambda t: t[:2]); return M, not nevejde


# ---------------------------------------------------------------- objekty ve scene
def _model():
    """Model v zivotni velikosti. Kdyz ho uzivatel prejmenoval, pozna se podle vlastnosti, kterou jiny objekt nema."""
    return bpy.data.objects.get(MODEL) or next((o for o in bpy.data.objects if o.type == 'MESH' and VYSKA_0 in o), None)


def _vyska_site(ob): z = [r[2] for r in ob.bound_box]; return max(z) - min(z)


def _svet(ob):
    """Matice objektu ve svete. U objektu bez rodice a vazeb primo z jeho polohy, natoceni a meritka: kdyz ma uzivatel kolekci
    vypnutou (odskrtnutou v Outlineru), Blender po otevreni souboru matrix_world neobnovi."""
    return ob.matrix_world.copy() if ob.parent or len(ob.constraints) else ob.matrix_basis.copy()


def _matice(ob):
    """Prevod z mistnich souradnic puvodniho modelu do sveta. Sedi, i kdyz uzivatel zmenu meritka zapsal do site (Ctrl+A)."""
    return _svet(ob) @ Matrix.Scale(_vyska_site(ob) / (ob.get(VYSKA_0, 171.2) / 100.0), 4)


def _ukaz(o, videt):
    try: o.hide_set(not videt)
    except RuntimeError: pass                            # objekt je v kolekci, kterou uzivatel vypnul
    o.hide_render = not videt or o.display_type == 'WIRE'


def _ukaz_model():
    for o in [_model()] + list(bpy.data.collections[KOL_REZY].objects if KOL_REZY in bpy.data.collections else []):
        if o: _ukaz(o, True)


def _over_meritko(kolekce, co):
    m = kolekce.get('meritko') if kolekce else None
    if m and abs(m - _matice(_model()).to_scale().z) > 1e-3: raise RuntimeError('Od posledního kroku se změnila výška postavy. ' + co)


def _svetova(ob):
    """Kopie site modelu ve svetovych souradnicich, i s modifikatory, kdyz mu nejake uzivatel pridal."""
    if ob.modifiers:                                     # pres docasnou kopii, protoze schovany objekt Blender neprepocitava
        k = ob.copy(); k.hide_viewport = False; bpy.context.scene.collection.objects.link(k)
        try: dg = bpy.context.evaluated_depsgraph_get(); dg.update(); me = bpy.data.meshes.new_from_object(k.evaluated_get(dg))
        finally: bpy.data.objects.remove(k, do_unlink=True)
    else: me = ob.data.copy()
    me.transform(_svet(ob)); me.update(); return me


def _kolekce(nazev):
    """Kolekce na rezy nebo dily. Kdyz ji uzivatel v Outlineru odskrtl nebo schoval, zase se zapne, jinak by vysledek nebyl videt."""
    k = bpy.data.collections.get(nazev)
    if k is None: k = bpy.data.collections.new(nazev)
    if nazev not in bpy.context.scene.collection.children: bpy.context.scene.collection.children.link(k)
    v = bpy.context.view_layer.layer_collection.children.get(nazev); k.hide_viewport = False
    if v and v.exclude: v.exclude = False
    if v and v.hide_viewport: v.hide_viewport = False
    return k


def _vyprazdni(nazev):
    k = bpy.data.collections.get(nazev)
    for o in list(k.objects) if k else []:
        d = o.data; bpy.data.objects.remove(o, do_unlink=True)
        if d is not None and d.users == 0: bpy.data.meshes.remove(d)


def _rez_objekt(nazev, c, u, v, sirka, vyska):
    """Obdelnik rezu: mistni osy X, Y lezi v rovine rezu, Z je normala."""
    u = Vector(u).normalized(); v = Vector(v).normalized(); n = u.cross(v); a, b = sirka / 2, vyska / 2
    me = bpy.data.meshes.new(nazev); me.from_pydata([(-a, -b, 0), (a, -b, 0), (a, b, 0), (-a, b, 0)], [], [(0, 1, 2, 3)]); me.update()
    ob = bpy.data.objects.new(nazev, me); ob.matrix_world = Matrix((u, v, n)).transposed().to_4x4(); ob.matrix_world.translation = Vector(c)
    ob.display_type = 'WIRE'; ob.show_in_front = True; ob.hide_render = True; ob.color = (1.0, 0.35, 0.05, 1.0)
    _kolekce(KOL_REZY).objects.link(ob); return ob


def _rovina(ob):
    """(stred, normala, u, v, pul sirky, pul vysky) obdelniku rezu ve svetovych souradnicich. Pocita se z jeho rohu, takze sedi, i kdyz
    uzivatel natoceni nebo meritko zapsal do site (Ctrl+A) nebo obdelnik upravil v Edit Mode."""
    W = _pole(ob.data) @ np.array(_svet(ob).to_3x3()).T + np.array(_svet(ob).translation); P = W[list(max(ob.data.polygons, key=lambda f: f.area).vertices)]; dalsi = np.roll(P, -1, axis=0)
    n = np.cross(P - P[0], dalsi - P[0]).sum(0); n = n / np.linalg.norm(n); h = dalsi - P; u = h[np.linalg.norm(h, axis=1).argmax()]; u = u / np.linalg.norm(u); v = np.cross(n, u)
    x, y = W @ u, W @ v; c = n * float(P.mean(0) @ n) + u * (x.min() + x.max()) / 2 + v * (y.min() + y.max()) / 2
    return Vector(c), Vector(n), Vector(u), Vector(v), float(np.ptp(x)) / 2, float(np.ptp(y)) / 2


# ---------------------------------------------------------------- 1) navrh rezu
def _rozmisti(z0, z1, nejvic, cena, tenky):
    """Polohy rezu useku od z0 do z1: nejlevnejsi rozmisteni, pri kterem zadny kus neni delsi nez 'nejvic' ani kratsi nez 'tenky'.
    cena(z) = cena rezu v miste z, None = tady se rezat nesmi. Vraci seznam poloh, nebo None, kdyz to nejde."""
    if z1 - z0 <= nejvic + 1e-9: return []
    krok = 0.002; poz = [z0 + i * krok for i in range(int(math.floor((z1 - z0) / krok)) + 1)]
    if poz[-1] < z1 - 1e-9: poz.append(z1)
    NE = float('inf'); nej = [NE] * len(poz); odkud = [None] * len(poz); nej[0] = 0.0; dolu = int(math.ceil(nejvic / krok)) + 2
    for j in range(1, len(poz)):
        cj = 0.0 if j == len(poz) - 1 else cena(poz[j])
        if cj is None: continue
        for i in range(max(0, j - dolu), j):
            d = poz[j] - poz[i]
            if d > nejvic + 1e-9 or d < tenky or nej[i] == NE: continue
            if nej[i] + cj < nej[j]: nej[j] = nej[i] + cj; odkud[j] = i
    if nej[-1] == NE: return None
    out = []; j = odkud[-1]
    while j: out.append(poz[j]); j = odkud[j]
    return out[::-1]


def _cena_vysky(dno, vrch, zakaz=None):
    """Cena vodorovneho rezu podle vysky na postave."""
    def cena(z):
        if zakaz and zakaz[0] <= z <= zakaz[1]: return None
        h = (z - dno) / (vrch - dno); return CENA_REZU + sum(x for a, b, x in CENY if a <= h <= b) - sum(x for a, b, x in DOBRA_MISTA if a <= h <= b)
    return cena


def _krk(ob):
    """Sikmy rez pod bradou ve svetovych souradnicich: (bod, normala, vodorovna osa)."""
    M = _matice(ob); R3 = M.to_3x3(); a = math.radians(KRK_SKLON)
    return M @ Vector(KRK_BOD), (R3 @ Vector((0.0, -math.sin(a), math.cos(a)))).normalized(), (R3 @ Vector((1.0, 0.0, 0.0))).normalized()


def navrhni_rezy(dil_x, dil_y, dil_z):
    """Rozmisti obdelniky rezu (rozmery dilu v metrech). Vraci pocet dilu, ktere z nich vyjdou."""
    ob = _model()
    if ob is None: raise RuntimeError('V souboru chybí objekt "%s".' % MODEL)
    bpy.context.view_layer.update(); me = _svetova(ob); _zkontroluj(me); lo, hi, _, _ = _miry(me); L = float(max(hi - lo)) * 2; limit = (dil_x, dil_y, dil_z)
    okraj, okraj_svisle = 0.06, 0.003; navrh = []; pocet = 0; Mi = _matice(ob).inverted(); m0 = _matice(ob).to_scale().z; ck, nk, uk = _krk(ob)

    def napis(*rez): navrh.append(rez)                   # (stred, osa u, osa v, sirka, vyska, popis)

    def svisle(cast, hlava, na_krku):
        """Rozdeli cast svislymi rezy, dokud se nevejde na sirku i hloubku. Rezy vede tam, kde je telo uzsi, spis k zadum
        (predek zustane hladky), mimo logo a hrdlo a u hlavy za usima (nebo tesne pred nimi, kdyz je hlava sirsi nez dil)."""
        nonlocal pocet
        a, b, _, _ = _miry(cast); rozm = b - a; stred = (a + b) / 2; navic = 0.0; siroka = hlava and rozm[0] > dil_x + 1e-6; hloubka = dil_y
        if na_krku and not _natoceni(cast, limit)[1]:    # hlava se tiskne polozena na sikmem rezu krkem, tim se jeji hloubka zmeni
            W = _pole(cast); y = W[:, 1]; w = W @ np.array(nk.cross(uk)); navic = max(0.0, float(np.ptp(w)) - dil_y)
            if navic > 1e-3:                             # jak daleko dozadu muze predni dil sahat, aby se polozeny jeste vesel
                p = np.argsort(y); jde = np.nonzero(np.maximum.accumulate(w[p]) - np.minimum.accumulate(w[p]) <= dil_y)[0]; hloubka = min(dil_y, float(y[p[jde[-1]]] - a[1]))
                if hloubka < dil_y * 0.7: hloubka = dil_y
        osy = ((0, dil_x), (1, hloubka)); mdno, mvrch = (Mi @ Vector((0, 0, a[2]))).z, (Mi @ Vector((0, 0, b[2]))).z
        for osa, nejvic in osy[::-1] if siroka else osy:
            if rozm[osa] <= nejvic + 1e-6 and not (osa == 1 and navic > 1e-3): continue
            if osa == 1 and navic > 1e-3: nejvic = min(nejvic, rozm[1] - 0.02)
            n = [0, 0, 0]; n[osa] = 1; vz = np.linspace(a[osa], b[osa], 15); pl = []; pokuty = []; nej = None
            for x in vz: c = stred.copy(); c[osa] = x; pl.append(_plocha_prurezu(cast, c, n))

            def cena(x):
                q = Vector(stred); q[osa] = x; q = Mi @ q; r = CENA_REZU + 60.0 * float(np.interp(x, vz, pl)) / m0 ** 2
                if osa == 0 and not hlava: r += sum(co for x0, x1, z0, z1, co in MIMO_X if x0 < q.x < x1 and mdno < z1 and mvrch > z0)
                elif osa == 0:                           # dil s oblicejem rezat u spanku, zatylek uprostred
                    v_pasmu = OBLICEJ_X[0] < q.x < OBLICEJ_X[1] if (Mi @ Vector((0, a[1], 0))).y < PRED_USIMA_Y[0] - 0.01 else not ZATYLEK_X[0] < q.x < ZATYLEK_X[1]
                    r += 30.0 if v_pasmu else 0.0
                else:
                    r += 2.0 * (b[1] - x) / rozm[1]
                    if hlava: r += (15.0 if siroka else 0.0) if q.y >= ZA_USIMA_Y else 30.0 if q.y > PRED_USIMA_Y[1] else (0.0 if siroka else 10.0) if q.y >= PRED_USIMA_Y[0] else 60.0
                return r + sum(4.0 for y in pokuty if abs(x - y) < 0.006)
            for pokus in range(6):                       # kdyz rez utrhne drobek nebo tenkou skorepinu, zkusit ho posunout
                polohy = next((v for t in (0.06, 0.03, 0.01, 0.0) for v in [_rozmisti(a[osa], b[osa], nejvic, cena, min(t, nejvic * 0.4))] if v is not None), None)
                if not polohy: raise RuntimeError('Pro takhle malé díly se řezy navrhnout nepodařilo. Zvětši rozměry dílu.')
                zbytek = cast; dilky = []
                for x in polohy:
                    c = stred.copy(); c[osa] = x; pod, nad = _rozrizni(zbytek, c, n, L); dilky += _komponenty(pod); zbytek = nad
                dilky += _komponenty(zbytek); mir = [_miry(d) for d in dilky]; drobne = sum(1.0 if m[2] < DROBEK * m0 ** 3 else 0.5 if min(m[1] - m[0]) < TENKY else 0.0 for m in mir)
                if nej is None or drobne < nej[0]: nej = (drobne, polohy, dilky)
                if not drobne: break
                pokuty += polohy
            kolmo = 1 - osa; u = [0, 0, 0]; u[kolmo] = 1
            for x in nej[1]: c = stred.copy(); c[osa] = x; napis(c, u, (0, 0, 1), rozm[kolmo] + 2 * okraj_svisle, rozm[2] + 0.002, 'svislý')
            for d in nej[2]: svisle(d, hlava, na_krku)
            return
        pocet += 1

    vk = nk.cross(uk); telo, hlava = _rozrizni(me, ck, nk, L); mt, mh = _miry(telo), _miry(hlava); plan = None
    tenky = min(0.04, dil_z * 0.4)
    if hi[2] - lo[2] > dil_z:
        zt = _rozmisti(float(mt[0][2]), float(mt[1][2]), dil_z, _cena_vysky(lo[2], hi[2], (mh[0][2] - 0.004, hi[2])), tenky)
        zh = _rozmisti(float(mh[0][2]), float(mh[1][2]), dil_z, _cena_vysky(lo[2], hi[2], (lo[2], mt[1][2] + 0.004)), tenky)
        if zt is not None and zh is not None:
            w = _prurez(me, ck, nk) - np.array(ck); wu, wv = w @ np.array(uk), w @ np.array(vk); c = ck + uk * float(wu.min() + wu.max()) / 2 + vk * float(wv.min() + wv.max()) / 2
            napis(c, uk, vk, float(np.ptp(wu)) + 2 * okraj, float(np.ptp(wv)) + 2 * okraj, 'krk'); plan = [(telo, zt, False), (hlava, zh, True)]
    if plan is None:                                     # moc male dily na sikmy rez krkem: rezat cely model vodorovne
        z = _rozmisti(float(lo[2]), float(hi[2]), dil_z, _cena_vysky(lo[2], hi[2]), tenky)
        if z is None: raise RuntimeError('Pro takhle malé díly se řezy navrhnout nepodařilo. Zvětši výšku dílu.')
        plan = [(me, z, False)]
    for kus, vysky, je_hlava in plan:
        for z in vysky:
            pr = _prurez(kus, (0, 0, z), (0, 0, 1)); c = (pr.min(0) + pr.max(0)) / 2; r = pr.max(0) - pr.min(0)
            napis((c[0], c[1], z), (1, 0, 0), (0, 1, 0), r[0] + 2 * okraj, r[1] + 2 * okraj, 'z %.2f m' % (z - lo[2]))
            platek, kus = _rozrizni(kus, (0, 0, z), (0, 0, 1), L)
            for cast in _komponenty(platek): svisle(cast, je_hlava, je_hlava and z == vysky[0])
        for cast in _komponenty(kus): svisle(cast, je_hlava, je_hlava and not vysky)
    _vyprazdni(KOL_REZY); _vyprazdni(KOL_DILY); _kolekce(KOL_REZY)['meritko'] = m0
    for i, (c, u, v, a, b, popis) in enumerate(navrh, 1): _rez_objekt('Řez %02d %s' % (i, popis), c, u, v, a, b)['poradi'] = i
    _uklid_siti(); return pocet


def _uklid_siti():
    """Smaze pracovni site, ktere uz nikdo nepouziva (jen ty, ktere vyrobil tenhle nastroj)."""
    for m in [m for m in bpy.data.meshes if m.users == 0 and m.name.startswith(('_nuz', '_otvory', MODEL, 'dil_', 'Řez '))]: bpy.data.meshes.remove(m)


# ---------------------------------------------------------------- 2) rozdeleni
_PARITA = [Vector(v).normalized() for v in ((0.31, 0.22, 0.93), (-0.42, 0.87, 0.26), (0.77, -0.52, -0.37))]


def _uvnitr(bvh, p):
    """Je bod uvnitr uzavrene site? (vetsina ze tri paprsku)"""
    hlasy = 0
    for s in _PARITA:
        k = 0; q = p.copy()
        while True:
            r = bvh.ray_cast(q, s)
            if r[0] is None: break
            k += 1; q = r[0] + s * 1e-5
        hlasy += k % 2
    return hlasy >= 2


def _vzdalenost_os(p, n, q, m, h):
    """Nejmensi vzdalenost dvou usecek se stredy p, q a smery n, m, ktere sahaji h na obe strany (osy dvou otvoru na koliky)."""
    d = p - q; b = n.dot(m); x, y = n.dot(d), m.dot(d); j = 1.0 - b * b; omez = lambda t: max(-h, min(h, t))
    t = omez(y + b * (omez((b * y - x) / j) if j > 1e-9 else 0.0)); s = omez(b * t - x); return (d + n * s - m * t).length


def _strom(me): return BVHTree.FromPolygons([Vector(v) for v in _pole(me)], [tuple(t) for t in _troj(me)], epsilon=0.0)


def _koliky(povrch, dily, rezy, r, hloubka):
    """Najde mista pro koliky: v kazdem poradnem styku dvou dilu jeden nebo dva, dost daleko od povrchu, od ostatnich rezu
    i od sebe. Vraci seznam (stred, normala, cislo dilu pod, cislo dilu nad)."""
    stromy = [_strom(d) for d in dily]; ram = [(_pole(d).min(0), _pole(d).max(0)) for d in dily]; roviny = [_rovina(o) for o in rezy]
    odstup = r + 0.005; krok = 0.010; dvojice = {}

    def ktery(p):
        for i, (a, b) in enumerate(ram):
            if all(a[k] - 1e-4 <= p[k] <= b[k] + 1e-4 for k in range(3)) and _uvnitr(stromy[i], p): return i
        return None

    hloubky = [0.0015 + (hloubka + 0.0015) * i / int(hloubka / 0.004 + 1) for i in range(int(hloubka / 0.004 + 1) + 1)]; kruh = [((r + 0.003) * math.cos(math.pi * i / 6), (r + 0.003) * math.sin(math.pi * i / 6)) for i in range(12)]

    def sedi(p, n, pod, nad):
        """Cely otvor a 3 mm materialu kolem nej musi lezet v tech dvou dilech, ktere spojuje (ne v tretim a ne ve vzduchu)."""
        e1 = n.orthogonal().normalized(); e2 = n.cross(e1)
        return all(_uvnitr(stromy[i], p + n * (s * h) + e1 * x + e2 * y) for s, i in ((-1, pod), (1, nad)) for h in hloubky for x, y in kruh)

    for ir, (c, n, u, v, a, b) in enumerate(roviny):
        for i in range(-int(a / krok), int(a / krok) + 1):
            for j in range(-int(b / krok), int(b / krok) + 1):
                p = c + u * (i * krok) + v * (j * krok); rezerva = povrch.find_nearest(p)[3]
                if rezerva < odstup or not _uvnitr(povrch, p): continue
                for t in (-1.0, -0.5, 0.5, 1.0):         # cely kolik musi byt uvnitr postavy
                    rezerva = min(rezerva, povrch.find_nearest(p + n * (hloubka + 0.003) * t)[3])
                if rezerva < odstup: continue
                volno = True                             # a nesmi zasahnout do jineho rezu
                for kr, (c2, n2, u2, v2, a2, b2) in enumerate(roviny):
                    if kr == ir: continue
                    for t in (-1.0, -0.5, 0.0, 0.5, 1.0):
                        w = p + n * hloubka * t - c2
                        if abs(w.dot(n2)) < odstup and abs(w.dot(u2)) < a2 + odstup and abs(w.dot(v2)) < b2 + odstup: volno = False; break
                    if not volno: break
                if not volno: continue
                pod, nad = ktery(p - n * 0.002), ktery(p + n * 0.002)
                if pod is not None and nad is not None and pod != nad: dvojice.setdefault((pod, nad, ir), []).append((p, rezerva))
    out = []; ma = [0] * len(dily); obsazeno = []

    def volne(body, n):                                  # daleko od uz vybranych koliku (i tech z jinych rezu)
        return [(p, z) for p, z in body if all(_vzdalenost_os(p, n, q, m, hloubka) > 2 * r + 0.006 for q, m in obsazeno)]

    for (pod, nad, ir), body in sorted(dvojice.items(), key=lambda t: -len(t[1])):
        if len(body) < 15 and ma[pod] >= 2 and ma[nad] >= 2: continue      # maly styk a oba dily uz maji dost koliku
        n = roviny[ir][1]; body = volne(body, n)
        if not body: continue

        def prvni(klic):                                 # nejlepsi misto podle klice, na kterem otvor opravdu sedi
            return next((p for p, z in sorted(body, key=lambda t: -klic(t))[:150] if sedi(p, n, pod, nad)), None)
        stred = sum((p for p, _ in body), Vector()) / len(body); p1 = prvni(lambda t: (t[0] - stred).length)
        if p1 is None: continue
        p2 = prvni(lambda t: (t[0] - p1).length); dva = (p1 - p2).length > max(0.03, 5 * r) and not (len(body) < 40 and ma[pod] >= 5 and ma[nad] >= 5)
        for p in ([p1, p2] if dva else [prvni(lambda t: t[1]) or p1]):
            out.append((p, n.copy(), pod, nad)); obsazeno.append((p, n)); ma[pod] += 1; ma[nad] += 1
    return out


def _prilep_drobky(dily, material, limit, m3):
    """Drobky (kousky mensi nez DROBEK, ktere vznikly rezem tesne vedle vypukliny) spoji s dilem, ktereho se dotykaji.
    limit = zadana velikost dilu; spojeny dil ji smi prekrocit nejvyse o TOLERANCE. m3 = treti mocnina meritka postavy."""
    while True:
        i = next((i for i, d in enumerate(dily) if abs(_miry(d)[2]) < DROBEK * m3 and not d.get('nechat')), None)
        if i is None: return dily
        d = dily[i]; mi = [k for k, m in enumerate(d.materials) if m == material]; stromy = {j: _strom(q) for j, q in enumerate(dily) if j != i}; hlasy = {}
        for f in d.polygons:
            if f.material_index in mi:
                w = d.vertices; p = sum((w[v].co for v in f.vertices), Vector()) / len(f.vertices) + f.normal * 0.0005
                for j, st in stromy.items():
                    if _uvnitr(st, p): hlasy[j] = hlasy.get(j, 0.0) + f.area; break
        hotovo = False
        for j in sorted(hlasy, key=lambda j: -hlasy[j]):
            spoj = _boolean(dily[j], d, 'UNION'); a, b, _, _ = _miry(spoj)
            pod_dno = a[2] < _miry(dily[j])[0][2] - 2e-4     # drobek by trcel pod rovnym spodkem a dil by na nem stal
            if not pod_dno and len(_komponenty(spoj)) == 1 and (limit is None or all(x <= y + TOLERANCE for x, y in zip(sorted(b - a), sorted(limit)))):
                spoj['cesta'] = dily[j]['cesta']; dily = [q for k, q in enumerate(dily) if k not in (i, j)] + [spoj]; hotovo = True; break
        if not hotovo and abs(_miry(d)[2]) < ZAHODIT * min(1.0, m3): dily = [q for k, q in enumerate(dily) if k != i]
        elif not hotovo: d['nechat'] = 1


def _valce(osy, r, h):
    """Jedna sit s valci (otvory) o polomeru r, kazdy saha h na obe strany od stredu."""
    V, F = [], []; S = 40
    for p, n in osy:
        u = n.orthogonal().normalized(); v = n.cross(u); z = len(V)
        for s in (-1, 1): V += [tuple(p + n * (h * s) + (u * math.cos(2 * math.pi * i / S) + v * math.sin(2 * math.pi * i / S)) * r) for i in range(S)]
        F += [tuple(z + i for i in range(S - 1, -1, -1)), tuple(z + S + i for i in range(S))] + [(z + i, z + (i + 1) % S, z + S + (i + 1) % S, z + S + i) for i in range(S)]
    me = bpy.data.meshes.new('_otvory'); me.from_pydata(V, [], F); me.materials.append(_material_rezu()); me.update(); return me


def _cast_tela(h, nad_krkem):
    if nad_krkem: return 'hlava'
    return 'bota' if h < 0.075 else 'lytko' if h < 0.27 else 'stehno' if h < 0.47 else 'boky' if h < 0.54 else 'trup' if h < 0.75 else 'ramena' if h < 0.855 else 'kapuce'


def _postup(udaje, lezate, kd, dno):
    """Postup lepeni jako text. Je to rezani pozpatku: v jednom kroku se spojuji jen casti, ktere oddelil jeden rez, takze vsechny
    koliky v nem miri stejnym smerem a dily do sebe jdou zasunout. lezate = {cislo rezu: svisla slozka normaly} pro vodorovne rezy a sikmy rez krkem."""
    if len(udaje) == 1: return 'POSTUP LEPENÍ\n\nPostava je vcelku, nic se nelepí.\n'
    cesty = [[tuple(int(x) for x in k.split()) for k in t['me']['cesta'].split(';') if k] for t in udaje]; patra = {}
    for i, c in enumerate(cesty): patra.setdefault(tuple(k[:2] for k in c[1:] if k[0] in lezate), []).append(i)
    poradi = sorted(patra.values(), key=lambda p: np.mean([udaje[i]['stred'][2] for i in p])); radky = []; hlava = None

    def skupina(ii): return str(ii[0] + 1) if len(ii) == 1 else '(' + '+'.join(str(i + 1) for i in ii) + ')'
    for cp, p in enumerate(poradi, 1):
        kroky = []; z0 = min(udaje[i]['a'][2] for i in p) - dno; z1 = max(udaje[i]['b'][2] for i in p) - dno
        if hlava is None and any('hlava' in udaje[i]['nazev'] for i in p): hlava = cp
        for i in p: bpy.data.objects[udaje[i]['objekt']]['patro'] = cp
        spoje = {}
        for i in p:
            for k in range(1, len(cesty[i])):
                if cesty[i][k][0] not in lezate: spoje.setdefault((k, tuple(cesty[i][:k]), cesty[i][k][0]), {}).setdefault(cesty[i][k][1:], []).append(i)
        for _, casti in sorted(spoje.items(), key=lambda t: -t[0][0]):
            if len(casti) > 1: kroky.append(' + '.join(skupina(sorted(ii)) for _, ii in sorted(casti.items(), key=lambda t: min(t[1]))))
        radky.append('   patro %d (%.0f až %.0f cm), %s %s:  %s' % (cp, z0 * 100, z1 * 100, 'díl' if len(p) == 1 else 'díly', ', '.join(str(i + 1) for i in p), ',  potom '.join(kroky) if kroky else 'je jen jeden' if len(p) == 1 else 'mezi sebou se nelepí'))
    text = ['POSTUP LEPENÍ', '', 'Čísla jsou čísla dílů v názvech souborů. Nejdřív všechno zkus nasucho, bez lepidla, a teprve potom lep.', '', '1) Na stole slep díly v každém patře zvlášť, v tomhle pořadí:'] + radky + ['']
    if hlava and hlava > 1 and min(lezate.values(), default=1.0) < 0.99: text += ['2) Patra 1 až %d poskládej a slep od bot nahoru. Kolíky mezi patry míří rovně nahoru.' % (hlava - 1), '3) Hlavu (patro %s) slep zvlášť a nakonec ji nasuň na krk ve směru kolíků, tedy trochu šikmo.' % ('%d a výš' % hlava if hlava < len(poradi) else hlava)]
    else: text += ['2) Patra poskládej a slep od bot nahoru.']
    return '\n'.join(text) + '\n'


def _soubor(o, kd, pouzita):
    """Jmeno souboru dilu: bez pripony .001 (tu Blender prida, kdyz ma uzivatel stejnojmenny dil odlozeny v jine kolekci), bez hacku a
    carek a bez znaku, ktere v nazvu souboru byt nesmi. Dva dily nikdy nedostanou stejne jmeno."""
    z = o.name[:-4] if o.name[-4:-3] == '.' and o.name[-3:].isdigit() else o.name; z = o.name if z != o.name and z in kd.objects else z
    z = bpy.path.clean_name(''.join(c for c in unicodedata.normalize('NFD', z) if not unicodedata.combining(c))) or 'dil'; jm = z; k = 2
    while jm.lower() in pouzita: jm = '%s_%d' % (z, k); k += 1
    pouzita.add(jm.lower()); return jm


def rozdel(koliky, prumer, hloubka, limit=None):
    """Rozrizne model podle obdelniku v kolekci Rezy (prumer a hloubka otvoru v metrech). Vraci zpravu (slovnik)."""
    ob = _model(); kr = bpy.data.collections.get(KOL_REZY); rezy = [o for o in (kr.objects if kr else []) if o.type == 'MESH' and len(o.data.polygons)]
    if ob is None: raise RuntimeError('V souboru chybí objekt "%s".' % MODEL)
    bpy.context.view_layer.update(); _over_meritko(kr, 'Klikni znovu na krok 1.'); me = _svetova(ob)
    if not rezy and not (limit and _natoceni(me, limit)[1]): raise RuntimeError('Nejdřív navrhni řezy (krok 1) nebo si do kolekce "Řezy" přidej vlastní obdélníky.')
    _zkontroluj(me); lo, hi, objem, _ = _miry(me); L = float(max(hi - lo)) * 2; povrch = _strom(me)
    # nejdriv sikmy rez krkem, pak vodorovne rezy odspodu a nakonec svisle v poradi, v jakem vznikly v navrhu (rez, ktery je az pro
    # jednu cast, nesmi prijit na radu, dokud jeste drzi se sousedni); rezy, ktere navrh nedelal, od nejvetsiho
    def poradi(o):
        c, n, u, v, a, b = _rovina(o); return (1, c.z, 0) if abs(n.z) > 0.99 else (0, c.z, 0) if abs(n.z) > 0.8 else (2, o.get('poradi', 10 ** 6), -a * b)
    rezy.sort(key=poradi); dily = _komponenty(me); zbyva = rezy; cislo = {o.name: i for i, o in enumerate(rezy)}; lezate = {i: abs(_rovina(o)[1].z) for i, o in enumerate(rezy) if abs(_rovina(o)[1].z) > 0.8}
    for k, d in enumerate(dily): d['cesta'] = '%d;' % k  # kudy dil prosel strom rezu: cislo casti, a pak "rez strana cast" za kazdy rez
    while zbyva:
        nepouzite = []
        for o in zbyva:
            c, n, u, v, a, b = _rovina(o); nove = []; pouzit = False
            for d in dily:
                if (_zakryto(d, c, n, u, v, a, b) or 0.0) >= 0.7:        # obdelnik zakryva vetsinu prurezu dilu
                    for strana, pul in enumerate(_rozrizni(d, c, n, L)):
                        for k, q in enumerate(_komponenty(pul)): q['cesta'] = d['cesta'] + '%d %d %d;' % (cislo[o.name], strana, k); nove.append(q)
                    pouzit = True
                else: nove.append(d)
            dily = nove
            if not pouzit: nepouzite.append(o)
        if len(nepouzite) == len(zbyva): break
        zbyva = nepouzite                                # na cely kus byl obdelnik maly, na dily, ktere vznikly potom, uz muze sednout
    nepouzite = [o.name for o in zbyva]; rezy = [o for o in rezy if o.name not in nepouzite]
    pred = len(dily); m3 = _matice(ob).to_scale().z ** 3; dily = _prilep_drobky(dily, _material_rezu(), limit, m3); drobky = pred - len(dily)
    kol = _koliky(povrch, dily, rezy, prumer / 2, hloubka) if koliky else []
    if kol:
        for i in range(len(dily)):
            osy = [(p, n) for p, n, a, b in kol if i in (a, b)]
            if osy: otv = _valce(osy, prumer / 2, hloubka); cesta = dily[i]['cesta']; dily[i] = _boolean(dily[i], otv, 'DIFFERENCE'); dily[i]['cesta'] = cesta; _zahod(otv)
    # pojmenovat odspodu nahoru, zprava doleva, zepredu dozadu
    _vyprazdni(KOL_DILY); udaje = []
    for i, d in enumerate(dily):
        a, b, V, S = _miry(d); udaje.append(dict(me=d, a=a, b=b, objem=V, povrch=S, koliku=sum(1 for k in kol if i in k[2:]), stred=(a + b) / 2))
    udaje.sort(key=lambda t: (round(t['a'][2], 2), round(t['stred'][0], 2), t['stred'][1])); osa_x = float((lo[0] + hi[0]) / 2); krk_c, krk_n, _ = _krk(ob); kd = _kolekce(KOL_DILY); H = float(hi[2] - lo[2])
    m1 = _matice(ob).to_scale().z
    for i, t in enumerate(udaje, 1):
        h = (t['stred'][2] - lo[2]) / H; patro = [q for q in udaje if min(q['b'][2], t['b'][2]) - max(q['a'][2], t['a'][2]) > 0.5 * min(q['b'][2] - q['a'][2], t['b'][2] - t['a'][2])]
        jm = _cast_tela(h, (Vector(t['stred']) - krk_c).dot(krk_n) > 0)
        if 0.55 < h < 0.8 and max(t['a'][0] - osa_x, osa_x - t['b'][0]) > 0.13 * m1: jm = 'rukav'
        if abs(t['stred'][0] - osa_x) > 0.045: jm += '_L' if t['stred'][0] > osa_x else '_P'
        za_sebou = [q for q in patro if q is not t and min(q['b'][0], t['b'][0]) - max(q['a'][0], t['a'][0]) > 0.5 * min(q['b'][0] - q['a'][0], t['b'][0] - t['a'][0])]
        if za_sebou: pred = sum(q['stred'][1] < t['stred'][1] for q in za_sebou); jm += '_vpredu' if pred == 0 else '_vzadu' if pred == len(za_sebou) else '_uprostred'
        t['nazev'] = 'dil_%02d_%s' % (i, jm); m = t['me']; c = Vector(t['stred']); m.transform(Matrix.Translation(-c)); m.name = t['nazev']
        o = bpy.data.objects.new(t['nazev'], m); t['objekt'] = o.name; o.location = c; o['puvodni_poloha'] = list(c); o['koliku'] = t['koliku']; kd.objects.link(o)
        m.polygons.foreach_set('use_smooth', [False] * len(m.polygons))
    for o in [ob] + list(kr.objects if kr else []): _ukaz(o, False)
    kd['postup'] = _postup(udaje, lezate, kd, float(lo[2])); kd['meritko'] = _matice(ob).to_scale().z; kd['limit'] = limit or (9.0, 9.0, 9.0); _uklid_siti()
    soucet = sum(t['objem'] for t in udaje) + sum((math.pi * (prumer / 2) ** 2 * hloubka) for k in kol for _ in range(2))
    nejv = np.max([t['b'] - t['a'] for t in udaje], axis=0); velke = [t['nazev'] for t in udaje if limit and not _natoceni(t['me'], limit)[1]]
    return dict(dilu=len(udaje), koliku=len(kol), mista=kol, nepouzite=nepouzite, drobku=drobky, nejvetsi_mm=[float(x) * 1000 for x in nejv], objem=objem, soucet=soucet, filament_kg=sum(_filament(t['povrch'], t['objem']) for t in udaje),
                bez_koliku=[t['nazev'] for t in udaje if koliky and t['koliku'] == 0], velke=velke, udaje=udaje)


def _filament(povrch, objem):
    """Odhad spotreby v kg: steny 1,2 mm (3 perimetry), vypln 5 %, PLA 1,24 g/cm3. Bez podper."""
    st = min(povrch * 0.0012, objem); return (st + 0.05 * (objem - st)) * 1240.0


# ---------------------------------------------------------------- 3) export
def _svar(me):
    """Pripravi sit pro STL, ktere ma omezenou presnost: vrcholy blizsi nez 0,005 mm slouci a vyradi plosky, ktere tim ztratily obsah
    nebo se navzajem rusi (stejne vrcholy, opacna orientace). Uzavrena sit po techto krocich zustane uzavrena. Kde se povrch dotyka
    sam sebe (hrana se ctyrmi ploskami), tam kratkou hranu do 0,5 mm stahne do bodu. Vraci (vrcholy, trojuhelniky)."""
    V = _pole(me); T = _troj(me).astype(np.int64); n = len(V); cil = np.arange(n); bm = bmesh.new(); bm.from_mesh(me); bm.verts.index_update()
    for v, t in bmesh.ops.find_doubles(bm, verts=bm.verts, dist=5e-6)['targetmap'].items(): cil[v.index] = t.index
    bm.free()
    for _ in range(30):
        T = cil[cil][T]; T = T[(T[:, 0] != T[:, 1]) & (T[:, 1] != T[:, 2]) & (T[:, 2] != T[:, 0])]
        r = np.sort(T, axis=1); _, sk, poc = np.unique((r[:, 0] * n + r[:, 1]) * n + r[:, 2], return_inverse=True, return_counts=True); nech = np.ones(len(T), bool)
        smer = np.where((T[:, 0] < T[:, 1]).astype(int) + (T[:, 1] < T[:, 2]) + (T[:, 2] < T[:, 0]) == 2, 1, -1); spolu = np.nonzero(poc[sk] > 1)[0]
        for k in np.unique(sk[spolu]):
            c = spolu[sk[spolu] == k]; zbyde = int(smer[c].sum()); nech[c] = False; nech[c[smer[c] == np.sign(zbyde)][:abs(zbyde)]] = True
        T = T[nech]; e = np.sort(np.concatenate((T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]])), axis=1); h, poc = np.unique(e[:, 0] * n + e[:, 1], return_counts=True); h = h[poc > 2]
        h = [(x, y) for x, y in zip(h // n, h % n) if np.linalg.norm(V[x] - V[y]) < 5e-4]
        if not h: break
        cil = np.arange(n); pouzite = set()
        for x, y in h:
            if x not in pouzite and y not in pouzite: cil[y] = x; pouzite |= {x, y}
    return _oddel_hrany(V, T)


def _oddel_hrany(V, T):
    """Kde se povrch dotyka sam sebe podel delsi hrany (patri ji ctyri plosky misto dvou), dostane kazda dvojice plosek svuj bod uprostred
    hrany, posunuty o 0,02 mm dovnitr materialu. Kazda hrana pak ma presne dve plosky a slicer neco takoveho nemusi opravovat."""
    n = len(V); e = np.sort(np.concatenate((T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]])), axis=1); h, poc = np.unique(e[:, 0] * n + e[:, 1], return_counts=True)
    for a, b in [(int(x // n), int(x % n)) for x in h[poc > 2]]:
        d = V[b] - V[a]; d = d / np.linalg.norm(d); fs = np.nonzero((T == a).any(1) & (T == b).any(1))[0]; vejir = []; e1 = None
        for f in fs:
            t = [int(x) for x in T[f]]; i = t.index(a); vpred = t[(i + 1) % 3] == b; c = next(x for x in t if x not in (a, b)); w = V[c] - V[a]; w = w - d * (w @ d)
            if e1 is None: e1 = w / np.linalg.norm(w); e2 = np.cross(d, e1)
            vejir.append((math.atan2(w @ e2, w @ e1), vpred, f, c))
        vejir.sort(key=lambda t: t[0]); k = len(vejir)
        if k % 2 or any(vejir[i][1] == vejir[(i + 1) % k][1] for i in range(k)): continue
        nove = []; body = []
        for i in range(k):                               # material je mezi ploskou proti smeru hrany a nasledujici ploskou po smeru
            if vejir[i][1]: continue
            u0, _, f0, c0 = vejir[i]; u1, _, f1, c1 = vejir[(i + 1) % k]; u = u0 + ((u1 - u0) % (2 * math.pi)) / 2; m = len(V) + len(body)
            body.append((V[a] + V[b]) / 2 + 2e-5 * (math.cos(u) * e1 + math.sin(u) * e2)); nove += [(b, m, c0), (m, a, c0), (a, m, c1), (m, b, c1)]
        T = np.concatenate((np.delete(T, fs, axis=0), np.array(nove, T.dtype))); V = np.concatenate((V, np.array(body)))
    return V, T


def _uzavrena(P):
    """Je sit z trojuhelniku P (k x 3 x 3) uzavrena i v presnosti STL? Ke kazde hrane musi patrit stejne trojuhelniku v obou smerech."""
    _, cis = np.unique(P.reshape(-1, 3).astype(np.float32), axis=0, return_inverse=True); T = cis.reshape(-1, 3).astype(np.int64); k = int(T.max()) + 1
    T = T[(T[:, 0] != T[:, 1]) & (T[:, 1] != T[:, 2]) & (T[:, 2] != T[:, 0])]; e = np.concatenate((T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]))
    a = np.sort(e[:, 0] * k + e[:, 1]); b = np.sort(e[:, 1] * k + e[:, 0]); return len(a) > 0 and np.array_equal(a, b)


def _zapis_stl(cesta, me):
    """Ulozi sit (v metrech) jako binarni STL v milimetrech, spodkem na z = 0. Vraci, jestli je ulozena sit uzavrena."""
    import struct
    V, T = _svar(me); V *= 1000.0; V[:, 2] -= V[:, 2].min(); P = V[T]; N = np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0]); N /= np.maximum(np.linalg.norm(N, axis=1), 1e-12)[:, None]
    d = np.zeros(len(T), dtype=np.dtype([('n', '<f4', 3), ('v', '<f4', (3, 3)), ('a', '<u2')])); d['n'] = N; d['v'] = P
    with open(cesta, 'wb') as f: f.write(b'Chill guy 1:1 - jednotky mm'.ljust(80)); f.write(struct.pack('<I', len(T))); f.write(d.tobytes())
    return _uzavrena(d['v'])


def uloz_cely(slozka):
    """Ulozi celou postavu jako jedno STL v milimetrech. Vraci (cesta, je sit uzavrena)."""
    ob = _model()
    if ob is None: raise RuntimeError('V souboru chybí objekt "%s".' % MODEL)
    bpy.context.view_layer.update(); os.makedirs(slozka, exist_ok=True); me = _svetova(ob); cesta = os.path.join(slozka, 'chill_guy_cely.stl'); ok = _zapis_stl(cesta, me); bpy.data.meshes.remove(me); return cesta, ok


def _stary_export(slozka):
    """Jmena dilu z predchoziho exportu (jen ta, ktera jsou zapsana v jeho seznamu)."""
    seznam = os.path.join(slozka, 'seznam_dilu.csv')
    if not os.path.isfile(seznam): return []
    with open(seznam, encoding='utf-8-sig', errors='replace') as f: return [os.path.basename(r.split(';')[0]) for r in f.read().splitlines()[1:] if r.startswith('dil_')]


def exportuj(slozka):
    """Ulozi dily jako STL v milimetrech, jejich seznam a postup lepeni. Vraci (jmena dilu, dily s neuzavrenou siti, dily vetsi nez
    zadana velikost, cizi dily ve slozce)."""
    kd = bpy.data.collections.get(KOL_DILY); dily = sorted((o for o in (kd.objects if kd else []) if o.type == 'MESH'), key=lambda o: o.name)
    if not dily: raise RuntimeError('Nejdřív model rozděl na díly (krok 2).')
    _over_meritko(kd, 'Klikni znovu na krok 1 a krok 2.'); os.makedirs(slozka, exist_ok=True); stare = _stary_export(slozka); pouzita = set(); vadne = []; velke = []; jmena = []; dg = bpy.context.evaluated_depsgraph_get(); poloha = lambda o: o.get('puvodni_poloha', o.location)
    radky = ['dil;sirka_mm;hloubka_mm;vyska_mm;objem_cm3;odhad_filamentu_g;otvoru_na_koliky;vyska_na_postave_cm;patro']; spodek = min(poloha(o)[2] + min(v.co.z for v in o.data.vertices) for o in dily)
    for o in dily:
        me = bpy.data.meshes.new_from_object(o.evaluated_get(dg)) if o.modifiers else o.data.copy(); me.transform(Matrix.Diagonal(_svet(o).to_scale()).to_4x4()); z = (poloha(o)[2] + min(v.co.z for v in me.vertices) - spodek) * 100; zv = max(v.co.z for v in me.vertices) - min(v.co.z for v in me.vertices)
        M, vejde = _natoceni(me, kd.get('limit')); me.transform(Matrix(M.tolist()).to_4x4()); a, b, obj, pov = _miry(me); r = (b - a) * 1000; jm = _soubor(o, kd, pouzita); jmena.append(jm)
        if not _zapis_stl(os.path.join(slozka, jm + '.stl'), me): vadne.append(jm)
        if not vejde: velke.append(jm)
        radky.append('%s;%.0f;%.0f;%.0f;%.0f;%.0f;%d;%.0f-%.0f;%s' % (jm, r[0], r[1], r[2], obj * 1e6, _filament(pov, obj) * 1000, o.get('koliku', 0), z, z + zv * 100, o.get('patro', ''))); bpy.data.meshes.remove(me)
    for jm, text in (('seznam_dilu.csv', '\n'.join(radky) + '\n'), ('postup_lepeni.txt', kd.get('postup', ''))):
        with open(os.path.join(slozka, jm), 'w', encoding='utf-8-sig') as f: f.write(text)
    for jm in stare:                                     # az kdyz je novy export cely hotovy, smazat ze stareho to, co se neprepsalo
        if jm.lower() not in pouzita and os.path.isfile(os.path.join(slozka, jm + '.stl')): os.remove(os.path.join(slozka, jm + '.stl'))
    return jmena, vadne, velke, [f for f in sorted(os.listdir(slozka)) if f.startswith('dil_') and f.endswith('.stl') and f[:-4] not in jmena]


# ---------------------------------------------------------------- panel
def _zmena_vysky(self, context):
    ob = _model()
    if ob is None: return
    s = self.vyska_cm / 100.0 / _vyska_site(ob); ob.scale = (s, s, s)
    if any(bpy.data.collections[k].objects for k in (KOL_REZY, KOL_DILY) if k in bpy.data.collections): self.zprava = 'Výška se změnila: | klikni znovu na krok 1 a krok 2'


def _pocet(n, jeden, dva, pet): return '%d %s' % (n, jeden if n == 1 else dva if 2 <= n <= 4 else pet)


def _objektovy_rezim(context):
    if context.mode != 'OBJECT': bpy.ops.object.mode_set(mode='OBJECT')


class CHILL_Nastaveni(bpy.types.PropertyGroup):
    vyska_cm: FloatProperty(name='Výška postavy (cm)', description='Výška i s botami a vlasy. Podle skenu 171 cm; když to nesedí, přepiš ji a model se zvětší nebo zmenší', default=171.2, min=20.0, max=300.0, update=_zmena_vysky)
    dil_x: FloatProperty(name='Šířka dílu (mm)', description='Největší šířka jednoho dílu. Výchozích 208 mm se vejde na všechny běžné tiskárny s plochou od 210 × 210 mm; na větší tiskárně hodnotu zvětši, dílů bude míň', default=208.0, min=100.0, max=1000.0)
    dil_y: FloatProperty(name='Hloubka dílu (mm)', description='Největší hloubka jednoho dílu', default=208.0, min=100.0, max=1000.0)
    dil_z: FloatProperty(name='Výška dílu (mm)', description='Největší výška jednoho dílu', default=208.0, min=100.0, max=1000.0)
    koliky: BoolProperty(name='Otvory na kolíky', description='Do styku dílů vyvrtá otvory, aby díly při lepení přesně sedly', default=True)
    otvor_mm: FloatProperty(name='Průměr otvoru (mm)', description='8,4 mm je na dřevěný kolík 8 mm s malou vůlí', default=8.4, min=2.0, max=20.0)
    hloubka_mm: FloatProperty(name='Hloubka otvoru (mm)', description='Do každého dílu. 21 mm je na kolík dlouhý 40 mm', default=21.0, min=5.0, max=60.0)
    rozlozeno: BoolProperty(default=False)
    zprava: StringProperty(default='')


class CHILL_OT_navrhni(bpy.types.Operator):
    bl_idname = 'chill.navrhni'; bl_label = '1. Navrhnout řezy'; bl_options = {'REGISTER', 'UNDO'}
    bl_description = 'Rozmístí řezy tak, aby se každý díl vešel do zadané velikosti. Předchozí řezy (i ty posunuté a přidané) a díly smaže. Trvá asi 10 až 25 vteřin, Blender mezitím nereaguje'

    def execute(self, context):
        n = context.scene.chill; _objektovy_rezim(context)
        try: k = navrhni_rezy(n.dil_x / 1000, n.dil_y / 1000, n.dil_z / 1000)
        except Exception as e: self.report({'ERROR'}, str(e)); return {'CANCELLED'}
        _ukaz_model()
        r = len(bpy.data.collections[KOL_REZY].objects); n.rozlozeno = False
        n.zprava = 'Navrženo: %s, vyjde z nich asi %s' % (_pocet(r, 'řez', 'řezy', 'řezů'), _pocet(k, 'díl', 'díly', 'dílů')) if r else 'Postava se do zadané velikosti vejde vcelku, řezat ji nemusíš'
        self.report({'INFO'}, n.zprava); return {'FINISHED'}


class CHILL_OT_rozdel(bpy.types.Operator):
    bl_idname = 'chill.rozdel'; bl_label = '2. Rozdělit na díly'; bl_options = {'REGISTER', 'UNDO'}
    bl_description = 'Rozřízne model podle řezů na uzavřené díly (původní model zůstane, jen se schová). Trvá asi 20 vteřin, Blender mezitím nereaguje'

    def execute(self, context):
        n = context.scene.chill; _objektovy_rezim(context)
        try: z = rozdel(n.koliky, n.otvor_mm / 1000, n.hloubka_mm / 1000, (n.dil_x / 1000, n.dil_y / 1000, n.dil_z / 1000))
        except Exception as e: self.report({'ERROR'}, str(e)); return {'CANCELLED'}
        n.rozlozeno = False
        t = '%s, %s | největší díl %.0f × %.0f × %.0f mm | odhad %s filamentu' % (_pocet(z['dilu'], 'díl', 'díly', 'dílů'), _pocet(z['koliku'], 'kolík', 'kolíky', 'kolíků'), z['nejvetsi_mm'][0], z['nejvetsi_mm'][1], z['nejvetsi_mm'][2], '%.0f g' % (z['filament_kg'] * 1000) if z['filament_kg'] < 0.95 else (('%.0f' if z['filament_kg'] >= 9.5 else '%.1f') % z['filament_kg']).replace('.', ',') + ' kg')
        if abs(z['soucet'] - z['objem']) > 0.003 * z['objem']: t += ' | POZOR, díly dohromady nedávají celý model (%+.1f %%)' % (100 * (z['soucet'] / z['objem'] - 1))
        if z['velke']: t += ' | POZOR, tyhle díly se do zadané velikosti nevejdou: | ' + ' | '.join(z['velke'][:5]) + (' | a další' if len(z['velke']) > 5 else '')
        if z['nepouzite']: t += ' | nic nerozřízly: ' + ', '.join(z['nepouzite'][:4])
        if z['bez_koliku'] and z['dilu'] > 1: t += ' | bez kolíku (moc malý styk): %d' % len(z['bez_koliku'])
        n.zprava = t; self.report({'INFO'}, t); return {'FINISHED'}


class CHILL_OT_rozloz(bpy.types.Operator):
    bl_idname = 'chill.rozloz'; bl_label = 'Rozložit / složit díly'; bl_options = {'REGISTER', 'UNDO'}
    bl_description = 'Odsune díly od sebe, aby bylo vidět, jak do sebe patří, nebo je vrátí na místo'

    def execute(self, context):
        kd = bpy.data.collections.get(KOL_DILY); dily = [o for o in (kd.objects if kd else []) if 'puvodni_poloha' in o]
        if not dily: self.report({'ERROR'}, 'Nejdřív model rozděl na díly'); return {'CANCELLED'}
        n = context.scene.chill; n.rozlozeno = not n.rozlozeno; st = sum((Vector(o['puvodni_poloha']) for o in dily), Vector()) / len(dily); z0 = min(o['puvodni_poloha'][2] for o in dily)
        for o in dily:
            p = Vector(o['puvodni_poloha'])
            if n.rozlozeno: p = Vector((p.x + (p.x - st.x) * 0.6, p.y + (p.y - st.y) * 0.9, p.z + (p.z - z0) * 0.35))
            o.location = p; o.rotation_mode = 'XYZ'; o.rotation_euler = (0.0, 0.0, 0.0); o.show_name = n.rozlozeno      # u rozlozenych dilu ukazat jejich nazvy
        return {'FINISHED'}


class CHILL_OT_export(bpy.types.Operator):
    bl_idname = 'chill.export'; bl_label = '3. Exportovat díly (STL)'; bl_options = {'REGISTER'}
    bl_description = 'Uloží každý díl jako STL v milimetrech do složky "%s" vedle tohoto souboru a přidá seznam dílů a postup lepení. Předchozí export v té složce nahradí' % SLOZKA

    def execute(self, context):
        if not bpy.data.filepath: self.report({'ERROR'}, 'Nejdřív soubor ulož'); return {'CANCELLED'}
        _objektovy_rezim(context)
        try: d, vadne, velke, cizi = exportuj(os.path.join(os.path.dirname(bpy.data.filepath), SLOZKA))
        except Exception as e: context.scene.chill.zprava = ''; self.report({'ERROR'}, str(e)); return {'CANCELLED'}
        t = 'Uloženo: %s, složka %s | ' % (_pocet(len(d), 'díl', 'díly', 'dílů'), SLOZKA) + ('POZOR, síť není uzavřená: | ' + ' | '.join(vadne[:4]) if vadne else 'všechny mají uzavřenou síť') + ' | pořadí lepení: postup_lepeni.txt'
        if velke: t += ' | POZOR, do zadané velikosti se nevejde: | ' + ' | '.join(velke[:4]) + (' | a další' if len(velke) > 4 else '')
        if cizi: t += ' | POZOR, ve složce jsou i starší díly (%d)' % len(cizi)
        context.scene.chill.zprava = t; self.report({'WARNING' if vadne or velke or cizi else 'INFO'}, t); return {'FINISHED'}


class CHILL_OT_cely(bpy.types.Operator):
    bl_idname = 'chill.cely'; bl_label = 'Uložit celý model (STL)'; bl_options = {'REGISTER'}
    bl_description = 'Uloží celou postavu jako jedno STL v milimetrech do složky "%s" vedle tohoto souboru. Hodí se, když ji chceš rozříznout až ve sliceru' % SLOZKA

    def execute(self, context):
        if not bpy.data.filepath: self.report({'ERROR'}, 'Nejdřív soubor ulož'); return {'CANCELLED'}
        _objektovy_rezim(context)
        try: cesta, ok = uloz_cely(os.path.join(os.path.dirname(bpy.data.filepath), SLOZKA))
        except Exception as e: self.report({'ERROR'}, str(e)); return {'CANCELLED'}
        t = 'Celý model uložen: %s/%s' % (SLOZKA, os.path.basename(cesta)) + ('' if ok else ' | POZOR, síť není uzavřená')
        context.scene.chill.zprava = t; self.report({'INFO' if ok else 'WARNING'}, t); return {'FINISHED'}


class CHILL_OT_smaz(bpy.types.Operator):
    bl_idname = 'chill.smaz'; bl_label = 'Smazat díly a ukázat model'; bl_options = {'REGISTER', 'UNDO'}
    bl_description = 'Smaže rozdělené díly a zase ukáže celý model i řezy'

    def execute(self, context):
        _objektovy_rezim(context); _vyprazdni(KOL_DILY); _ukaz_model()
        context.scene.chill.zprava = ''; context.scene.chill.rozlozeno = False; return {'FINISHED'}


def _zalom(text, context):
    """Rozdeli text na radky podle sirky panelu. Moc dlouhy radek by Blender uprostred zkratil a neslo by ho precist."""
    if context.region is None: return [text]
    p = context.preferences; blf.size(0, p.ui_styles[0].widget.points * p.system.ui_scale); misto = context.region.width - 72 * p.system.ui_scale; radky = ['']
    for slovo in text.split(' '):
        delsi = (radky[-1] + ' ' + slovo).strip()
        if radky[-1] and blf.dimensions(0, delsi)[0] > misto: radky.append(slovo)
        else: radky[-1] = delsi
    return radky


class CHILL_PT_panel(bpy.types.Panel):
    bl_label = 'Chill guy 1:1'; bl_idname = 'CHILL_PT_panel'; bl_space_type = 'VIEW_3D'; bl_region_type = 'UI'; bl_category = 'Chill guy'

    @classmethod
    def poll(cls, context): return _model() is not None

    def draw(self, context):
        L = self.layout; n = context.scene.chill
        L.prop(n, 'vyska_cm')
        b = L.box(); b.label(text='Největší díl (podle tiskárny)', icon='MESH_CUBE'); c = b.column(align=True)
        c.prop(n, 'dil_x'); c.prop(n, 'dil_y'); c.prop(n, 'dil_z'); b.operator('chill.navrhni')
        b.label(text='Řezy můžeš posunout, smazat i přidat')
        b = L.box(); r = b.row(); r.prop(n, 'koliky'); c = b.column(align=True); c.enabled = n.koliky; c.prop(n, 'otvor_mm'); c.prop(n, 'hloubka_mm'); b.operator('chill.rozdel')
        b = L.box(); b.operator('chill.export', icon='EXPORT'); b.operator('chill.rozloz'); b.operator('chill.smaz'); b.operator('chill.cely')
        if n.zprava:
            c = L.column(align=True)
            for cast in n.zprava.split(' | '):
                for radek in _zalom(cast, context): c.label(text=radek)


_TRIDY = (CHILL_Nastaveni, CHILL_OT_navrhni, CHILL_OT_rozdel, CHILL_OT_rozloz, CHILL_OT_export, CHILL_OT_cely, CHILL_OT_smaz, CHILL_PT_panel)


def _vyber_zalozku():
    """Po otevreni souboru rovnou prepne postranni panel na tuhle zalozku. Zalozky vznikaji az prvnim vykreslenim okna, proto se to
    zkousi znovu, dokud se to nepovede (nejvys tri vteriny)."""
    hotovo = False; _vyber_zalozku.pokus += 1
    for okno in bpy.context.window_manager.windows:
        for plocha in okno.screen.areas:
            for cast in plocha.regions if plocha.type == 'VIEW_3D' else ():
                if cast.type != 'UI' or cast.width < 2: continue
                try: cast.active_panel_category = CHILL_PT_panel.bl_category; hotovo = True; plocha.tag_redraw()
                except Exception: pass
    return None if hotovo or _vyber_zalozku.pokus > 10 else 0.3


def register():
    for c in _TRIDY:
        try: bpy.utils.register_class(c)
        except ValueError: bpy.utils.unregister_class(c); bpy.utils.register_class(c)
    bpy.types.Scene.chill = PointerProperty(type=CHILL_Nastaveni)
    if not bpy.app.background and not bpy.app.timers.is_registered(_vyber_zalozku):
        _vyber_zalozku.pokus = 0; bpy.app.timers.register(_vyber_zalozku, first_interval=0.3)


def unregister():
    if bpy.app.timers.is_registered(_vyber_zalozku): bpy.app.timers.unregister(_vyber_zalozku)
    if hasattr(bpy.types.Scene, 'chill'): del bpy.types.Scene.chill
    for c in reversed(_TRIDY):
        try: bpy.utils.unregister_class(c)
        except Exception: pass


if __name__ == '__main__':
    register()
