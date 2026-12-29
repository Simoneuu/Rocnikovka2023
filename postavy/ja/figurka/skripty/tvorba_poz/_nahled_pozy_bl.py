"""Cast nastroje nahled_pozy.py, ktera bezi uvnitr Blenderu (nespoustet primo)."""
import bpy, sys, json, os, runpy, math
sys.dont_write_bytecode = True                      # nenechavat ve slozce skriptu __pycache__
ZDE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.dirname(ZDE))
import numpy as np
import simon_render as R
from simon_pose import Poser, PFX
from mathutils import Vector
from mathutils.bvhtree import BVHTree

zadani = json.loads(sys.argv[sys.argv.index('--') + 1])
arm = bpy.data.objects['Simon_kostra']; ob = bpy.data.objects['Simon']
for o in (bpy.data.objects.get('Kamera'), bpy.data.objects.get('Slunce')):
    if o: o.hide_render = True                      # nahledy maji vlastni kameru a svetla
P = Poser(arm)
jmeno = zadani['jmeno']; out = zadani['out']; os.makedirs(out, exist_ok=True)
ns = runpy.run_path(zadani['poza'])
P.reset(); ns['pose'](P); P.update()
usmev = max(0.0, min(1.0, float(ns.get('USMEV', 0.0))))
klice = ob.data.shape_keys
if klice and 'Úsměv' in klice.key_blocks:
    klice.key_blocks['Úsměv'].value = usmev; bpy.context.view_layer.update()
cesta_pozy = os.path.join(out, jmeno + '.json')
P.save(cesta_pozy)
if usmev > 1e-4:                                    # usmev je soucast pozy
    d = json.load(open(cesta_pozy)); d['_usmev'] = round(usmev, 3)
    json.dump(d, open(cesta_pozy, 'w'), indent=1, ensure_ascii=False)
vysl = {'jmeno': jmeno, 'poza': cesta_pozy, 'usmev': usmev}
J = lambda v: [round(float(x), 3) for x in v]


def sit():
    dg = bpy.context.evaluated_depsgraph_get(); dg.update()
    ev = ob.evaluated_get(dg); m = ev.to_mesh()
    co = np.empty(len(m.vertices) * 3, np.float32); m.vertices.foreach_get('co', co); co = co.reshape(-1, 3).astype(np.float64)
    tri = [tuple(p.vertices) for p in m.polygons]
    ev.to_mesh_clear(); return co, tri


def skupiny():
    idx = {g.index: g.name.replace(PFX, '') for g in ob.vertex_groups}
    W = {}
    sady = {'trup': lambda b: b in ('Hips', 'Spine', 'Spine1', 'Spine2', 'Neck', 'Head') or 'Leg' in b or 'Foot' in b or 'Toe' in b,
            'ruka_L': lambda b: b.startswith('Left') and ('ForeArm' in b or 'Hand' in b), 'ruka_P': lambda b: b.startswith('Right') and ('ForeArm' in b or 'Hand' in b),
            'paze_L': lambda b: b.startswith('Left') and ('Arm' in b or 'Hand' in b), 'paze_P': lambda b: b.startswith('Right') and ('Arm' in b or 'Hand' in b),
            'hlava': lambda b: b in ('Head',)}
    for k in sady: W[k] = np.zeros(len(ob.data.vertices))
    for v in ob.data.vertices:
        for g in v.groups:
            b = idx.get(g.group, '')
            for k, f in sady.items():
                if f(b): W[k][v.index] += g.weight
    return W


def pruniky(co, tri, W):
    def strom(maska):
        return BVHTree.FromPolygons([Vector(c) for c in co], [t for t in tri if maska[t[0]] and maska[t[1]] and maska[t[2]]])

    def test(maska, tree):
        """Bod je 'uvnitr', kdyz je do 8 cm pod povrchem a spojnice k nejblizsimu bodu jde proti normale (funguje i pro otevrene casti site)."""
        idxs = np.nonzero(maska)[0]; uvnitr = 0; hloubka = 0.0; mezera = 1e9
        for i in idxs:
            p = Vector(co[i]); hit = tree.find_nearest(p)
            if hit[0] is None: continue
            v = p - hit[0]; d = v.length
            if d < 1e-9: mezera = 0.0; continue
            if v.dot(hit[1]) / d < -0.6 and d < 0.08:
                uvnitr += 1; hloubka = max(hloubka, d)
            else:
                mezera = min(mezera, d)
        return dict(bodu=int(len(idxs)), uvnitr=uvnitr, max_hloubka_cm=round(hloubka * 100, 2), nejmensi_mezera_cm=round(mezera * 100, 2) if mezera < 1e8 else None)
    o = {}
    t_trup = strom(W['trup'] > 0.6); t_hl = strom(W['hlava'] > 0.6)
    for s in ('L', 'P'):
        o['ruka_%s_vs_trup' % s] = test(W['ruka_' + s] > 0.6, t_trup)
        o['ruka_%s_vs_hlava' % s] = test(W['ruka_' + s] > 0.6, t_hl)
    o['ruka_L_vs_paze_P'] = test(W['ruka_L'] > 0.6, strom(W['paze_P'] > 0.6))
    o['ruka_P_vs_paze_L'] = test(W['ruka_P'] > 0.6, strom(W['paze_L'] > 0.6))
    return o


def metriky():
    m = {}; hrud = P.head('Spine2')
    for strana, s in (('Left', 'L'), ('Right', 'P')):
        ua = P.dir(strana + 'Arm'); fa = P.dir(strana + 'ForeArm'); hd = P.dir(strana + 'Hand')
        th = (P.tail(strana + 'HandThumb3') - P.head(strana + 'HandThumb2')).normalized(); zap = P.head(strana + 'Hand')
        m[s] = dict(nadlokti_smer=J(ua), predlokti_smer=J(fa), ruka_smer=J(hd), ohyb_lokte_deg=round(math.degrees(ua.angle(fa)), 1), palec_smer=J(th),
                    palec_od_svisle_deg=round(math.degrees(th.angle(Vector((0, 0, 1)))), 1), zapesti_vuci_hrudi_cm=J((zap - hrud) * 100), zapesti_vyska_cm=round(zap.z * 100, 1))
    m['vzdalenost_zapesti_cm'] = round((P.head('LeftHand') - P.head('RightHand')).length * 100, 1)
    m['hlava_smer'] = J(P.dir('Head'))
    co, tri = sit()
    m['bbox_cm'] = dict(x=J((co[:, 0].min() * 100, co[:, 0].max() * 100)), y=J((co[:, 1].min() * 100, co[:, 1].max() * 100)), z=J((co[:, 2].min() * 100, co[:, 2].max() * 100)))
    m['pruniky'] = pruniky(co, tri, skupiny())
    return m


vysl['metriky'] = metriky()
R.setup(res=(440, 600))
telo = []
for v, pop in (('front', 'zepredu'), ('q_fl', '3/4 zleva'), ('left', 'z leve strany postavy'), ('back', 'zezadu'), ('q_fr', '3/4 zprava'), ('right', 'z prave strany postavy'), ('top', 'shora (dole = predek)'), ('hi_front', 'zepredu shora')):
    f = os.path.join(out, '%s_v_%s.png' % (jmeno, v))
    R.render_view(f, v, center=(0.02, 0, 0.92), height=1.95, res=(440, 600)); telo.append((f, pop))
ruce = []
for strana, s, zn in (('Left', 1, 'L'), ('Right', -1, 'P')):
    c = (P.head(strana + 'Hand') + P.tail(strana + 'HandMiddle1')) / 2
    for vn, d in (('zepredu', (0, -1, 0.15)), ('zvenku', (s, -0.25, 0.1)), ('zevnitr', (-s, -0.25, 0.1)), ('shora', (0, -0.3, 1))):
        f = os.path.join(out, '%s_ruka%s_%s.png' % (jmeno, zn, vn))
        R.render_view(f, d, center=tuple(c), height=0.30, res=(380, 380)); ruce.append((f, '%s %s' % (zn, vn)))
vysl['listy'] = {'telo': (os.path.join(out, jmeno + '_telo.png'), telo, 4), 'ruce': (os.path.join(out, jmeno + '_ruce.png'), ruce, 4)}
json.dump(vysl, open(os.path.join(out, jmeno + '_vysledek.json'), 'w', encoding='utf-8'), indent=1, default=str, ensure_ascii=False)
print('NAHLED_HOTOVO')
