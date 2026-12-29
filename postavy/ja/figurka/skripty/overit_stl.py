#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""overit_stl.py - nezavisle overeni tiskoveho STL (klicenka / figurka).

Nepouziva nic z pipeline (simon_tisk.py) ani Blender; jen numpy, scipy, trimesh a manifold3d.

Potrebuje Python s knihovnami numpy, scipy, trimesh a manifold3d (pip install numpy scipy trimesh manifold3d).

Pouziti (klicenka; u figurky --vyska 150 --ocko 0 --podstavec-tl 3.0):
  python overit_stl.py MODEL.stl --vyska 60 --ocko 1 --ocko-dira 4.5 --ocko-tl 2.5 --podstavec 1 --podstavec-tl 2.0
          [--rez 0.25] [--zapusteni 0.3] [--nohy 2]
          [--rig POZA_rig.npz] [--ruce-meritko 1.0] [--voxel 0.1] [--min-stena 0.8] [--kriticka-stena 0.4]
          [--tolerovat-tenke-mm3 0.0]
          [--tol-vyska 0.6] [--tol-dira 0.25] [--tol-rovinnost 0.03] [--vyska-kontrola 1] [--bez-tloustky]
          [--json vystup.json] [--hlasite]
  python overit_stl.py --selftest                 (overi skript sam na sobe: 22 testu na telesech se znamymi rozmery)

Navratovy kod: 0 = verdikt OK, 1 = CHYBA.

Kontroly (kazda ma "ok" a cisla):
  soubor            binarni STL, velikost odpovida hlavicce, konecne souradnice, normaly v souboru souhlasi s poradim vrcholu
  jednotky_poloha   z_min = 0 (+-0.001 mm), rozmery odpovidaji milimetrum
  sit               uzavrena, manifoldni hrany i vrcholy, konzistentni orientace, 1 teleso, kladny objem, bez degenerovanych,
                    duplicitnich a prelozenych ploch; nezavisle trimesh (watertight/winding/volume/telesa) a manifold3d (status)
  samopruniky       presny test trojuhelnik x trojuhelnik pres vsechny blizke dvojice (sporne pripady racionalni aritmetikou)
  objem_voxely      cislo ovinuti v {0,1}, objem z voxelu = objem site (do 1 %), uzavrene dutiny
  rig (--rig)       podobnostni registrace na napozovany sken: meritko (+-0.3 %), rotace, posun XY, zrcadleni, smer predku
  podstavec/spodek  rovinnost spodku, dosedaci plocha, tloustka a obrys desky, srust chodidel (plocha), presah, stabilita
  ocko              svetlost otvoru (nejvetsi prochazejici valec), zakryti, tloustka prstence, prurezy, volny pruchod,
                    s --rig: rovina ocka vuci celni rovine hlavy, stred na ose hlavy, ocko sedi na hlave (ne na rukou)
  vyska             vyska postavy (podrazka - temeno); s --rig rozhoduje meritko z registrace
  tloustka          lokalni tloustka (vepsana koule) - oblasti tenci nez --min-stena / --kriticka-stena, casti drzici pres krcek,
                    s --rig: nejmensi vepsany prumer podel kazde koncetiny a prstu
  podpery           (informativni) mista, kde tisk zacina ve vzduchu
"upozorneni" = nefatalni poznamky (stabilita, misto pro krouzek, tloustka desky, tenke oblasti).

Volba --rig (porovnani s napozovanym skenem) potrebuje soubor .npz z pomocneho skriptu, ktery v teto slozce neni;
bez ni jsou kontroly "rig" neoverene (null) a meritko se overuje podle vysky postavy a podstavce.

Vypise JSON: {"verdikt": "OK"|"CHYBA", "kontroly": {jmeno: {"ok": true|false|null, ...cisla...}}, ...}
"ok": null znamena "neovereno" (chybi podklad, napr. --rig) - nezapocitava se do verdiktu.
Delky v mm, plochy v mm2, objemy v mm3. Souradnice: Z nahoru, predek postavy -Y, +X = leva strana postavy.
"""
import argparse, json, math, os, struct, sys, time
from fractions import Fraction

import numpy as np
from scipy import ndimage as ndi
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree

VERZE = '1.0'


# =====================================================================================
# 1. nacteni STL
# =====================================================================================
def nacti_stl(path):
    """Vrati (tri float64 (n,3,3), normaly_ze_souboru (n,3) nebo None, info)."""
    data = open(path, 'rb').read()
    info = dict(velikost_B=len(data))
    if len(data) >= 84:
        n = struct.unpack('<I', data[80:84])[0]
        if len(data) == 84 + 50 * n:
            dt = np.dtype([('n', '<f4', (3,)), ('v', '<f4', (3, 3)), ('a', '<u2')])
            rec = np.frombuffer(data, dtype=dt, count=n, offset=84)
            info.update(format='binarni', trojuhelniku=int(n), atributy_nenulove=int(np.count_nonzero(rec['a'])),
                        hlavicka=data[:80].split(b'\0')[0].decode('latin1', 'replace').strip())
            return rec['v'].astype(np.float64), rec['n'].astype(np.float64), info
    # ASCII (nebo poskozeny binarni soubor)
    txt = data.decode('latin1', 'replace')
    if 'facet' in txt[:2000] and 'vertex' in txt:
        vs = []
        ns = []
        for line in txt.splitlines():
            s = line.split()
            if len(s) == 4 and s[0] == 'vertex':
                vs.append((float(s[1]), float(s[2]), float(s[3])))
            elif len(s) == 5 and s[0] == 'facet':
                ns.append((float(s[2]), float(s[3]), float(s[4])))
        v = np.array(vs, np.float64).reshape(-1, 3, 3)
        info.update(format='ascii', trojuhelniku=int(len(v)))
        return v, (np.array(ns, np.float64) if len(ns) == len(v) else None), info
    raise ValueError('Soubor neni platne STL (velikost %d B neodpovida hlavicce)' % len(data))


def slouc_vrcholy(tri):
    """Presne slouceni vrcholu (shoda vsech tri float32 souradnic). Vraci V (m,3), F (n,3)."""
    p = tri.reshape(-1, 3).astype(np.float32) + np.float32(0.0)      # -0.0 -> 0.0
    p = np.ascontiguousarray(p)
    key = p.view(np.dtype((np.void, 12))).ravel()
    _, idx, inv = np.unique(key, return_index=True, return_inverse=True)
    V = p[idx].astype(np.float64)
    F = inv.reshape(-1, 3).astype(np.int64)
    return V, F


# =====================================================================================
# 2. topologie a zakladni vlastnosti site
# =====================================================================================
def topologie(V, F):
    nV, nF = len(V), len(F)
    out = {}
    a = F[:, [0, 1, 2]].ravel()
    b = F[:, [1, 2, 0]].ravel()
    fid = np.repeat(np.arange(nF), 3)
    lo = np.minimum(a, b)
    hi = np.maximum(a, b)
    key = lo * nV + hi
    sgn = np.where(a < b, 1, -1)
    order = np.argsort(key, kind='stable')
    ks = key[order]
    start = np.r_[0, np.flatnonzero(ks[1:] != ks[:-1]) + 1]
    cnt = np.diff(np.r_[start, len(ks)])
    ssum = np.add.reduceat(sgn[order], start)
    degenerovane_hrany = int(np.count_nonzero(a == b))
    out['hran'] = int(len(start))
    out['okrajove_hrany'] = int(np.count_nonzero(cnt == 1))
    out['nemanifold_hrany'] = int(np.count_nonzero(cnt > 2))
    out['nekonzistentni_hrany'] = int(np.count_nonzero((cnt == 2) & (ssum != 0)))
    out['hrany_s_opakovanym_vrcholem'] = degenerovane_hrany
    # sousednost ploch pres manifoldni hrany
    m2 = cnt == 2
    f1 = fid[order][start[m2]]
    f2 = fid[order][start[m2] + 1]
    # komponenty (skorepiny) podle sdilenych hran
    # (nemanifoldni hrany take spojuji: propojime vsechny plochy u hrany)
    rows = [f1]
    cols = [f2]
    if np.any(cnt > 2):
        for s, c in zip(start[cnt > 2], cnt[cnt > 2]):
            ff = fid[order][s:s + c]
            rows.append(ff[:-1])
            cols.append(ff[1:])
    r = np.concatenate(rows)
    c = np.concatenate(cols)
    g = coo_matrix((np.ones(len(r), np.int8), (r, c)), shape=(nF, nF))
    ncomp, lab = connected_components(g, directed=False)
    out['skorepin'] = int(ncomp)
    # manifoldnost vrcholu: kazdy vrchol ma mit prave jeden "vejir" ploch
    # rohy: 3*f + k ; propojit rohy tehoz vrcholu u dvou ploch sdilejicich hranu
    e_a = a[order]
    e_b = b[order]
    corner_a = (fid * 3 + np.tile(np.arange(3), nF))[order]              # roh u vrcholu a (zacatek hrany)
    corner_b = (fid * 3 + np.tile(np.array([1, 2, 0]), nF))[order]       # roh u vrcholu b (konec hrany)
    i1 = start[m2]
    i2 = start[m2] + 1
    # hrana 1: (a1,b1), hrana 2: (a2,b2); pokud konzistentni, a1==b2 a b1==a2
    same = e_a[i1] == e_a[i2]
    ca1 = corner_a[i1]
    cb1 = corner_b[i1]
    ca2 = np.where(same, corner_a[i2], corner_b[i2])     # roh plochy 2 u vrcholu a1
    cb2 = np.where(same, corner_b[i2], corner_a[i2])     # roh plochy 2 u vrcholu b1
    rr = np.concatenate([ca1, cb1])
    cc = np.concatenate([ca2, cb2])
    g2 = coo_matrix((np.ones(len(rr), np.int8), (rr, cc)), shape=(3 * nF, 3 * nF))
    _, clab = connected_components(g2, directed=False)
    vert_of_corner = F.ravel()
    pair = np.unique(np.stack([vert_of_corner, clab], 1), axis=0)
    fans = np.bincount(pair[:, 0], minlength=nV)
    out['nemanifold_vrcholy'] = int(np.count_nonzero(fans > 1))
    out['nepouzite_vrcholy'] = int(np.count_nonzero(fans == 0))
    out['euler'] = int(nV - out['hran'] + nF)
    # objemy skorepin
    p0, p1, p2 = V[F[:, 0]], V[F[:, 1]], V[F[:, 2]]
    vol6 = np.einsum('ij,ij->i', p0, np.cross(p1, p2))
    vols = np.bincount(lab, weights=vol6, minlength=ncomp) / 6.0
    out['objemy_skorepin'] = [float(x) for x in sorted(vols, key=lambda t: -abs(t))[:12]]
    out['dutiny_skorepiny'] = int(np.count_nonzero(vols < 0))
    out['objem'] = float(vol6.sum() / 6.0)
    # teziste
    cen = (p0 + p1 + p2) / 4.0
    com = (cen * vol6[:, None]).sum(0) / vol6.sum() if abs(vol6.sum()) > 0 else np.zeros(3)
    out['teziste'] = [float(x) for x in com]
    # plochy, degenerace, duplicity
    cr = np.cross(p1 - p0, p2 - p0)
    area = 0.5 * np.linalg.norm(cr, axis=1)
    out['povrch'] = float(area.sum())
    out['plocha_min'] = float(area.min())
    e0 = np.linalg.norm(p1 - p0, axis=1)
    e1 = np.linalg.norm(p2 - p1, axis=1)
    e2 = np.linalg.norm(p0 - p2, axis=1)
    emax = np.maximum(np.maximum(e0, e1), e2)
    emin = np.minimum(np.minimum(e0, e1), e2)
    out['hrana_min'] = float(emin.min())
    out['hrana_max'] = float(emax.max())
    out['hrana_median'] = float(np.median(np.concatenate([e0, e1, e2])))
    alt = np.where(emax > 0, 2 * area / np.maximum(emax, 1e-300), 0.0)
    out['degenerovane_nulova_plocha'] = int(np.count_nonzero(area <= 1e-12))
    out['degenerovane_vyska_pod_1e-4'] = int(np.count_nonzero(alt < 1e-4))
    out['opakovany_vrchol_v_plose'] = int(np.count_nonzero((F[:, 0] == F[:, 1]) | (F[:, 1] == F[:, 2]) | (F[:, 0] == F[:, 2])))
    Fs = np.sort(F, axis=1)
    out['duplicitni_plochy'] = int(nF - len(np.unique(Fs, axis=0)))
    # prehyby: sousedni plochy s opacnou normalou (slozena / preklopena plocha)
    nrm = cr / np.maximum(np.linalg.norm(cr, axis=1), 1e-300)[:, None]
    dn = np.einsum('ij,ij->i', nrm[f1], nrm[f2])
    ok_area = (area[f1] > 1e-12) & (area[f2] > 1e-12)
    out['prehyby_pres_170deg'] = int(np.count_nonzero((dn < -0.9848) & ok_area))
    out['prehyby_pres_179deg'] = int(np.count_nonzero((dn < -0.99985) & ok_area))
    out['_lab'] = lab
    out['_normaly'] = nrm
    out['_plochy'] = area
    out['_adj'] = (f1, f2, dn)
    return out


# =====================================================================================
# 3. samopruniky (skutecny test trojuhelnik-trojuhelnik, nejiste pripady presnou aritmetikou)
# =====================================================================================
def _orient(a, b, c, d):
    """Znamenkovy objem (6x) ctyrstenu a,b,c,d (vektorizovane)."""
    return np.einsum('ij,ij->i', a - d, np.cross(b - d, c - d))


def _fr(p):
    return [Fraction(float(p[0])), Fraction(float(p[1])), Fraction(float(p[2]))]


def _orient_exact(a, b, c, d):
    a, b, c, d = _fr(a), _fr(b), _fr(c), _fr(d)
    ax, ay, az = a[0] - d[0], a[1] - d[1], a[2] - d[2]
    bx, by, bz = b[0] - d[0], b[1] - d[1], b[2] - d[2]
    cx, cy, cz = c[0] - d[0], c[1] - d[1], c[2] - d[2]
    return ax * (by * cz - bz * cy) - ay * (bx * cz - bz * cx) + az * (bx * cy - by * cx)


def _seg_tri_exact(p, q, a, b, c):
    """Presne (racionalni aritmetika): 1 = usecka pq prochazi VNITRKEM trojuhelniku abc (vlastni prunik),
    2 = dotyk (koncovy bod v rovine a v trojuhelniku / pruchod hranou ci vrcholem), 0 = nic."""
    s1 = _orient_exact(a, b, c, p)
    s2 = _orient_exact(a, b, c, q)
    if s1 == 0 and s2 == 0:
        return 0                                   # usecka v rovine trojuhelniku: resi koplanarni vetev
    if (s1 > 0 and s2 > 0) or (s1 < 0 and s2 < 0):
        return 0
    t1 = _orient_exact(p, q, a, b)
    t2 = _orient_exact(p, q, b, c)
    t3 = _orient_exact(p, q, c, a)
    pos = (t1 > 0) + (t2 > 0) + (t3 > 0)
    neg = (t1 < 0) + (t2 < 0) + (t3 < 0)
    if pos > 0 and neg > 0:
        return 0
    if s1 != 0 and s2 != 0 and (pos == 3 or neg == 3):
        return 1
    return 2


def _koplanarni_prekryv(A, B, nA, tol2):
    """2D test (SAT) prekryvu vnitrku dvou koplanarnich trojuhelniku. A,B (m,3,3). Vraci bool (m,)."""
    ax = np.argmax(np.abs(nA), axis=1)
    u = (ax + 1) % 3
    v = (ax + 2) % 3
    r = np.arange(len(A))
    A2 = np.stack([A[r, :, u], A[r, :, v]], 2)       # (m,3,2)
    B2 = np.stack([B[r, :, u], B[r, :, v]], 2)

    def area2(T):
        return (T[:, 1, 0] - T[:, 0, 0]) * (T[:, 2, 1] - T[:, 0, 1]) - (T[:, 2, 0] - T[:, 0, 0]) * (T[:, 1, 1] - T[:, 0, 1])

    def oddeleno(T1, T2):
        sg = np.sign(area2(T1))
        sep = np.zeros(len(T1), bool)
        for e in range(3):
            p = T1[:, e]
            q = T1[:, (e + 1) % 3]
            d = q - p
            E = d[:, None, 0] * (T2[:, :, 1] - p[:, None, 1]) - d[:, None, 1] * (T2[:, :, 0] - p[:, None, 0])
            E = E * sg[:, None]
            sep |= np.all(E <= tol2[:, None], axis=1)
        return sep

    return ~(oddeleno(A2, B2) | oddeleno(B2, A2))


def samopruniky(V, F, max_hlasit=20):
    """Skutecny test pruniku trojuhelnik-trojuhelnik pres vsechny blizke dvojice (i sousedni).
    pocet            = dvojice, kde hrana jednoho prochazi vnitrkem druheho (vlastni samoprunik),
    koplanarni       = dvojice lezici v jedne rovine, jejichz vnitrky se prekryvaji (zdvojena / prelozena plocha),
    dotyky           = dvojice, ktere se dotykaji mimo spolecne vrcholy bez pruniku (nulova mezera).
    Hranicni pripady (determinant v toleranci zaokrouhleni) se rozhoduji presnou racionalni aritmetikou."""
    t0 = time.time()
    P = V[F]                                   # (n,3,3)
    cen = P.mean(1)
    rho = np.linalg.norm(P - cen[:, None, :], axis=2).max(1)
    lo = P.min(1)
    hi = P.max(1)
    # --- siroka faze: tridy podle velikosti (oktavy), kd-stromy na tezistich ---
    rmin = max(float(np.percentile(rho, 1)), 1e-6)
    cls = np.clip(np.floor(np.log2(np.maximum(rho, rmin) / rmin)).astype(int), 0, 40)
    classes = np.unique(cls)
    trees = {}
    idxs = {}
    rmaxs = {}
    for c in classes:
        ii = np.flatnonzero(cls == c)
        idxs[c] = ii
        trees[c] = cKDTree(cen[ii])
        rmaxs[c] = float(rho[ii].max())
    pair_chunks = []
    for ia, ca in enumerate(classes):
        r = 2 * rmaxs[ca] * 1.0001
        pr = trees[ca].query_pairs(r, output_type='ndarray')
        if len(pr):
            pair_chunks.append(np.stack([idxs[ca][pr[:, 0]], idxs[ca][pr[:, 1]]], 1))
        for cb in classes[:ia]:
            r = (rmaxs[ca] + rmaxs[cb]) * 1.0001
            sd = trees[ca].sparse_distance_matrix(trees[cb], r, output_type='ndarray')
            if len(sd):
                pair_chunks.append(np.stack([idxs[ca][sd['i']], idxs[cb][sd['j']]], 1))
    if not pair_chunks:
        return dict(pocet=0, koplanarni=0, dotyky=0, kandidatu=0, nejistych_presne=0, priklady=[], cas_s=round(time.time() - t0, 2))
    pairs = np.concatenate(pair_chunks)
    i, j = pairs[:, 0], pairs[:, 1]
    d = np.linalg.norm(cen[i] - cen[j], axis=1)
    m = d <= (rho[i] + rho[j]) * 1.0001
    i, j = i[m], j[m]
    m = np.all(lo[i] <= hi[j], axis=1) & np.all(lo[j] <= hi[i], axis=1)
    i, j = i[m], j[m]
    n_kand = int(len(i))
    hits = []
    kopl = []
    touches = 0
    nejiste_celkem = 0
    CH = 500000
    for s in range(0, len(i), CH):
        ii = i[s:s + CH]
        jj = j[s:s + CH]
        A = P[ii]
        B = P[jj]
        nA = np.cross(A[:, 1] - A[:, 0], A[:, 2] - A[:, 0])
        nB = np.cross(B[:, 1] - B[:, 0], B[:, 2] - B[:, 0])
        allp = np.concatenate([A, B], 1)
        scale = (allp.max(1) - allp.min(1)).max(1)
        tol = 1e-11 * scale ** 3 + 1e-300
        # polohy vrcholu A vuci rovine B a naopak
        sA = np.einsum('ikj,ij->ik', A - B[:, [0], :], nB)       # (m,3)
        sB = np.einsum('ikj,ij->ik', B - A[:, [0], :], nA)
        t3 = tol[:, None]
        kop = np.all(np.abs(sA) <= t3, axis=1) & np.all(np.abs(sB) <= t3, axis=1)
        degA = np.linalg.norm(nA, axis=1) <= 1e-11 * scale ** 2
        degB = np.linalg.norm(nB, axis=1) <= 1e-11 * scale ** 2
        kop &= ~(degA | degB)
        if kop.any():
            kk = np.flatnonzero(kop)
            ov = _koplanarni_prekryv(A[kk], B[kk], nA[kk], 1e-9 * scale[kk] ** 2)
            for k in kk[ov]:
                kopl.append((int(ii[k]), int(jj[k])))
        jedna_strana = (np.all(sA > t3, axis=1) | np.all(sA < -t3, axis=1) | np.all(sB > t3, axis=1) | np.all(sB < -t3, axis=1))
        rest = np.flatnonzero(~kop & ~jedna_strana & ~degA & ~degB)
        if len(rest) == 0:
            continue
        ii2 = ii[rest]
        jj2 = jj[rest]
        A2 = A[rest]
        B2 = B[rest]
        Fi = F[ii2]
        Fj = F[jj2]
        eq = Fi[:, :, None] == Fj[:, None, :]            # (m,3,3)
        nshared = eq.sum((1, 2))
        res = np.zeros(len(ii2), np.int8)
        nej = np.zeros(len(ii2), bool)
        tl = tol[rest]
        for T1, T2, sh12 in ((A2, B2, eq.any(2)), (B2, A2, eq.any(1))):
            a, b, c = T2[:, 0], T2[:, 1], T2[:, 2]
            for e in range(3):
                p = T1[:, e]
                q = T1[:, (e + 1) % 3]
                skip = sh12[:, e] | sh12[:, (e + 1) % 3]
                s1 = _orient(a, b, c, p)
                s2 = _orient(a, b, c, q)
                t1 = _orient(p, q, a, b)
                t2 = _orient(p, q, b, c)
                t3_ = _orient(p, q, c, a)
                opp = ((s1 > tl) & (s2 < -tl)) | ((s1 < -tl) & (s2 > tl))
                ins = ((t1 > tl) & (t2 > tl) & (t3_ > tl)) | ((t1 < -tl) & (t2 < -tl) & (t3_ < -tl))
                res[opp & ins & ~skip] = 1
                near = (np.abs(s1) <= tl) | (np.abs(s2) <= tl) | (np.abs(t1) <= tl) | (np.abs(t2) <= tl) | (np.abs(t3_) <= tl)
                same_side = ((s1 > tl) & (s2 > tl)) | ((s1 < -tl) & (s2 < -tl))
                mixed = (((t1 > tl) | (t2 > tl) | (t3_ > tl)) & ((t1 < -tl) | (t2 < -tl) | (t3_ < -tl)))
                inplane = (np.abs(s1) <= tl) & (np.abs(s2) <= tl)
                nej |= near & ~same_side & ~mixed & ~skip & ~inplane
        nej &= res == 0
        nejiste_celkem += int(nej.sum())
        for k in np.flatnonzero(nej):
            A_, B_ = A2[k], B2[k]
            Fi_, Fj_ = Fi[k], Fj[k]
            r_ = 0
            for T1, T2, f1_, f2_ in ((A_, B_, Fi_, Fj_), (B_, A_, Fj_, Fi_)):
                for e in range(3):
                    if f1_[e] in f2_ or f1_[(e + 1) % 3] in f2_:
                        continue
                    x = _seg_tri_exact(T1[e], T1[(e + 1) % 3], T2[0], T2[1], T2[2])
                    if x == 1:
                        r_ = 1
                    elif x == 2 and r_ == 0:
                        r_ = 2
            if r_ == 1:
                res[k] = 1
            elif r_ == 2:
                touches += 1
        for k in np.flatnonzero(res == 1):
            hits.append((int(ii2[k]), int(jj2[k]), int(nshared[k])))
    priklady = []
    for (a_, b_, ns_) in hits[:max_hlasit]:
        priklady.append(dict(plochy=[a_, b_], sdilenych_vrcholu=ns_, misto=[round(float(x), 3) for x in (cen[a_] + cen[b_]) / 2]))
    out = dict(pocet=len(hits), koplanarni=len(kopl), dotyky=int(touches), kandidatu=n_kand, nejistych_presne=int(nejiste_celkem),
               priklady=priklady, cas_s=round(time.time() - t0, 2))
    if kopl:
        out['priklady_koplanarni'] = [dict(plochy=[a_, b_], misto=[round(float(x), 3) for x in (cen[a_] + cen[b_]) / 2]) for a_, b_ in kopl[:max_hlasit]]
    if hits:
        hh = np.array([(cen[a_] + cen[b_]) / 2 for a_, b_, _ in hits])
        out['bbox_pruniku'] = [[round(float(x), 3) for x in hh.min(0)], [round(float(x), 3) for x in hh.max(0)]]
        out['_mista'] = hh
    return out


# =====================================================================================
# 4. voxelizace (cislo ovinuti po sloupcich Z, vodotesna rasterizace s kanonickymi hranami)
# =====================================================================================
class Mrizka:
    def __init__(self, V, F, h, pad=3):
        self.h = float(h)
        lo = V.min(0)
        hi = V.max(0)
        jit = np.array([0.4142135, 0.7320508, 0.2360679]) * 1e-3 * h
        self.o = lo - pad * h + jit                       # roh voxelu [0,0,0]; stredy o + (i+0.5)h
        self.n = np.ceil((hi - self.o) / h).astype(int) + pad
        self.W = self._ovinuti(V, F)
        self.S = self.W > 0

    def stred(self, ijk):
        return self.o + (np.asarray(ijk, float) + 0.5) * self.h

    def index(self, p):
        return np.floor((np.asarray(p) - self.o) / self.h).astype(int)

    def _ovinuti(self, V, F):
        h = self.h
        nx, ny, nz = (int(x) for x in self.n)
        U = (V - self.o) / h - 0.5                          # souradnice v jednotkach mrizky; stredy voxelu = cela cisla
        i0, i1, i2 = F[:, 0], F[:, 1], F[:, 2]
        x = U[:, 0]
        y = U[:, 1]
        z = U[:, 2]
        A2 = (x[i1] - x[i0]) * (y[i2] - y[i0]) - (x[i2] - x[i0]) * (y[i1] - y[i0])
        keep = A2 != 0
        Fk = F[keep]
        A2 = A2[keep]
        tx = x[Fk]
        ty = y[Fk]
        tz = z[Fk]
        imin = np.ceil(tx.min(1)).astype(np.int64)
        imax = np.floor(tx.max(1)).astype(np.int64)
        jmin = np.ceil(ty.min(1)).astype(np.int64)
        jmax = np.floor(ty.max(1)).astype(np.int64)
        ni = imax - imin + 1
        nj = jmax - jmin + 1
        valid = (ni > 0) & (nj > 0)
        delta = np.zeros(nx * ny * nz, np.int16)

        def edge_fun(pa, pb, ia, ib, px, py, pos):
            """Kanonicka hranova funkce: vyhodnoti se vzdy od vrcholu s mensim indexem, takze oba sousedni
            trojuhelniky dostanou presne opacnou hodnotu. Bod presne na hrane (e == 0) patri prave jedne strane."""
            sw = ia > ib
            ax = np.where(sw, pb[0], pa[0])
            ay = np.where(sw, pb[1], pa[1])
            bx = np.where(sw, pa[0], pb[0])
            by = np.where(sw, pa[1], pb[1])
            e = (bx - ax) * (py - ay) - (by - ay) * (px - ax)
            sigma_pos = (~sw) == pos                       # vnitrek trojuhelniku lezi na kladne strane kanonicke hrany
            return np.where(sw, -e, e), np.where(sigma_pos, e >= 0, e < 0)

        def zpracuj(sel, px, py):
            """sel: indexy trojuhelniku (v Fk), px,py: sloupce (cela cisla, float)"""
            f = Fk[sel]
            xa, ya, za = tx[sel, 0], ty[sel, 0], tz[sel, 0]
            xb, yb, zb = tx[sel, 1], ty[sel, 1], tz[sel, 1]
            xc, yc, zc = tx[sel, 2], ty[sel, 2], tz[sel, 2]
            a2 = A2[sel]
            pos = a2 > 0
            e_ab, in_ab = edge_fun((xa, ya), (xb, yb), f[:, 0], f[:, 1], px, py, pos)
            e_bc, in_bc = edge_fun((xb, yb), (xc, yc), f[:, 1], f[:, 2], px, py, pos)
            e_ca, in_ca = edge_fun((xc, yc), (xa, ya), f[:, 2], f[:, 0], px, py, pos)
            ins = in_ab & in_bc & in_ca
            if not ins.any():
                return
            w_c = e_ab[ins] / a2[ins]
            w_a = e_bc[ins] / a2[ins]
            w_b = e_ca[ins] / a2[ins]
            zz = w_a * za[ins] + w_b * zb[ins] + w_c * zc[ins]
            kk = np.floor(zz).astype(np.int64) + 1                 # prvni stred voxelu nad prusecikem
            kk = np.clip(kk, 0, nz - 1)
            ii = px[ins].astype(np.int64)
            jj = py[ins].astype(np.int64)
            okb = (ii >= 0) & (ii < nx) & (jj >= 0) & (jj < ny)
            s = np.where(pos[ins], -1, 1).astype(np.int16)       # normala nahoru = paprsek vystupuje
            np.add.at(delta, (ii[okb] * ny + jj[okb]) * nz + kk[okb], s[okb])

        SM = 8
        small = valid & (ni <= SM) & (nj <= SM)
        sidx = np.flatnonzero(small)
        for di in range(SM):
            m1 = ni[sidx] > di
            if not m1.any():
                break
            for dj in range(SM):
                m = m1 & (nj[sidx] > dj)
                if not m.any():
                    break
                sel = sidx[m]
                zpracuj(sel, (imin[sel] + di).astype(np.float64), (jmin[sel] + dj).astype(np.float64))
        big = np.flatnonzero(valid & ~small)
        self.velkych_trojuhelniku = int(len(big))
        for t in big:
            gi = np.arange(imin[t], imax[t] + 1)
            gj = np.arange(jmin[t], jmax[t] + 1)
            GI, GJ = np.meshgrid(gi, gj, indexing='ij')
            sel = np.full(GI.size, t)
            zpracuj(sel, GI.ravel().astype(np.float64), GJ.ravel().astype(np.float64))
        W = np.cumsum(delta.reshape(nx, ny, nz), axis=2, dtype=np.int16)
        self.neuzavrene_sloupce = int(np.count_nonzero(W[:, :, -1] != 0))
        return W.astype(np.int8)


# =====================================================================================
# pomocne funkce nad mrizkou
# =====================================================================================
def edt(mask, h):
    return ndi.distance_transform_edt(mask).astype(np.float32) * np.float32(h)


def komponenty3(mask, conn=1):
    st = ndi.generate_binary_structure(3, conn)
    return ndi.label(mask, structure=st)


def fib_koule(n):
    i = np.arange(n) + 0.5
    phi = np.arccos(1 - 2 * i / n)
    th = np.pi * (1 + 5 ** 0.5) * i
    return np.stack([np.cos(th) * np.sin(phi), np.sin(th) * np.sin(phi), np.cos(phi)], 1)


def paprsky(g, C, dirs, Lmax, krok=None, blok=48):
    """Vzdalenost k prvnimu plnemu voxelu z bodu C (m,3) ve smerech dirs ((n,3) nebo (m,n,3)). inf = volno do Lmax."""
    h = g.h
    krok = krok or 0.5 * h
    K = int(math.ceil(Lmax / krok))
    C = np.asarray(C, float).reshape(-1, 3)
    per = dirs.ndim == 3
    n = dirs.shape[1] if per else dirs.shape[0]
    out = np.full((len(C), n), np.inf, np.float32)
    nn = np.asarray(g.n)
    for s in range(0, len(C), blok):
        c = C[s:s + blok]
        d = dirs[s:s + blok] if per else dirs[None, :, :]
        alive = np.ones((len(c), n), bool)
        o = out[s:s + blok]
        for k in range(1, K + 1):
            t = k * krok
            p = c[:, None, :] + t * d
            idx = np.floor((p - g.o) / h).astype(np.int64)
            inb = np.all((idx >= 0) & (idx < nn), axis=2)
            hit = np.zeros(alive.shape, bool)
            ii = idx[inb]
            hit[inb] = g.S[ii[:, 0], ii[:, 1], ii[:, 2]]
            new = alive & hit
            o[new] = t
            alive &= ~hit
            if not alive.any():
                break
    return out


def vzorky_povrchu(V, F, faces, roztec):
    """Husté body na vybranych trojuhelnicich (vrcholy + barycentricka mrizka s rozteci <= roztec)."""
    P = V[F[faces]]
    e = np.maximum(np.maximum(np.linalg.norm(P[:, 1] - P[:, 0], axis=1), np.linalg.norm(P[:, 2] - P[:, 1], axis=1)),
                   np.linalg.norm(P[:, 0] - P[:, 2], axis=1))
    nd = np.clip(np.ceil(e / roztec).astype(int), 1, 64)
    pts = []
    for n in np.unique(nd):
        T = P[nd == n]
        ij = [(i, j) for i in range(n + 1) for j in range(n + 1 - i)]
        w = np.array([(i / n, j / n, 1 - i / n - j / n) for i, j in ij])       # (k,3)
        pts.append(np.einsum('kc,tcd->tkd', w, T).reshape(-1, 3))
    return np.concatenate(pts) if pts else np.zeros((0, 3))


def _kruznice_fit(x, y):
    """Algebraicky fit kruznice (Kasa). Vraci cx, cy, r."""
    A = np.stack([2 * x, 2 * y, np.ones_like(x)], 1)
    b = x ** 2 + y ** 2
    sol, *_ = np.linalg.lstsq(A, b, rcond=None)
    cx, cy = sol[0], sol[1]
    r = math.sqrt(max(sol[2] + cx ** 2 + cy ** 2, 0.0))
    return cx, cy, r


def _ram(a, hint=None):
    """Ortonormalni ram (e1, e2, a) s osou a."""
    a = a / np.linalg.norm(a)
    t = np.array([0.0, 0.0, 1.0]) if hint is None else np.asarray(hint, float)
    if abs(a @ t) > 0.95:
        t = np.array([1.0, 0.0, 0.0])
    e2 = t - (t @ a) * a
    e2 /= np.linalg.norm(e2)
    e1 = np.cross(e2, a)
    return e1, e2, a


# =====================================================================================
# 5. ocko na krouzek
# =====================================================================================
def najdi_ocko(g, V, F, dira, tl=None, man=None, zapusteni=0.3, ladeni=False):
    """Najde pruchozi otvor ocka (sedlovy bod volneho prostoru obklopeny v jedne rovine materialem) a zmeri ho.
    Nezavisi na orientaci modelu. Vraci dict nebo dict(nalezeno=False)."""
    t0 = time.time()
    h = g.h
    S = g.S
    rho = dira / 2.0
    DE = edt(~S, h)
    cl = DE - 0.5 * h
    m = (~S) & (cl >= 0.35 * rho) & (cl <= 1.3 * rho)
    m[[0, -1], :, :] = False
    m[:, [0, -1], :] = False
    m[:, :, [0, -1]] = False
    idx = np.argwhere(m)
    del m
    if len(idx) == 0:
        return dict(nalezeno=False, duvod='zadny volny prostor s odpovidajici svetlosti')
    i, j, k = idx[:, 0], idx[:, 1], idx[:, 2]
    gx = (DE[i + 1, j, k] - DE[i - 1, j, k]) / (2 * h)
    gy = (DE[i, j + 1, k] - DE[i, j - 1, k]) / (2 * h)
    gz = (DE[i, j, k + 1] - DE[i, j, k - 1]) / (2 * h)
    gm = np.sqrt(gx ** 2 + gy ** 2 + gz ** 2)
    del DE
    sel = gm < 0.8                                  # sedlo/hreben volneho prostoru (v diskretni mrizce az ~0.71)
    idx = idx[sel]
    gm = gm[sel]
    if len(idx) == 0:
        return dict(nalezeno=False, duvod='zadny sedlovy bod')
    # prorezani: jedna nejlepsi bunka na kostku 0.3*rho
    cell = max(1, int(round(0.3 * rho / h)))
    ck = (idx // cell)
    key = (ck[:, 0] * 100003 + ck[:, 1]) * 100003 + ck[:, 2]
    order = np.lexsort((gm, key))
    first = np.r_[True, key[order][1:] != key[order][:-1]]
    idx = idx[order][first]
    C = g.o + (idx + 0.5) * h
    Lmax = 1.7 * rho + 2.0
    L_osa = max(0.5 * rho, 0.8)

    def test(C, ndirs, nplane, krok):
        """Vrati seznam (skore, stred, osa, tin) pro body uzavrene v rovine materialem a volne v ose."""
        dirs = fib_koule(ndirs)
        T = paprsky(g, C, dirs, Lmax, krok=krok)
        kand = []
        for ci in range(len(C)):
            near = T[ci] <= 1.5 * rho
            frac = near.mean()
            if frac < 0.12 or frac > 0.85:
                continue
            M = dirs[near].T @ dirs[near]
            _, v = np.linalg.eigh(M)
            kand.append((ci, v[:, 0]))
        if not kand:
            return []
        ang = np.linspace(0, 2 * np.pi, nplane, endpoint=False)
        CC = np.array([C[ci] for ci, _ in kand])
        DD = np.zeros((len(kand), nplane + 2, 3))
        for q, (ci, a_) in enumerate(kand):
            e1_, e2_, a_ = _ram(a_)
            DD[q, :nplane] = np.cos(ang)[:, None] * e1_ + np.sin(ang)[:, None] * e2_
            DD[q, nplane] = a_
            DD[q, nplane + 1] = -a_
        T2 = paprsky(g, CC, DD, Lmax, krok=krok)
        res = []
        for q, (ci, a_) in enumerate(kand):
            tin = T2[q, :nplane]
            tax = T2[q, nplane:]
            if not np.all(tin <= 1.6 * rho):
                continue
            if not np.all(tax >= L_osa):
                continue
            sc = float(tin.min() / tin.max()) * float(min(tin.min(), rho))
            res.append((sc, CC[q].copy(), DD[q, nplane].copy(), tin.copy()))
        return res

    hrube = test(C, 120, 24, h)
    if not hrube:
        return dict(nalezeno=False, duvod='zadny bod neni v rovine uzavren materialem a v ose volny', kandidatu=int(len(C)))
    hrube.sort(key=lambda t: -t[0])
    C2 = np.array([t[1] for t in hrube[:200]])
    jemne = test(C2, 600, 72, 0.5 * h)
    if not jemne:
        jemne = hrube
    best = max(jemne, key=lambda t: t[0])
    _, c, a, tin = best
    # ---- zpresneni na hustych vzorcich site ----
    tlm = tl if tl else 3.5
    Rsel = rho + tlm + 2.5
    P = V[F]
    cenF = P.mean(1)
    near_f = np.flatnonzero(np.linalg.norm(cenF - c, axis=1) <= Rsel + 2.0)
    Q = vzorky_povrchu(V, F, near_f, 0.04)
    e1, e2, a = _ram(a)
    for it in range(8):
        d = Q - c
        u = d @ e1
        v = d @ e2
        w = d @ a
        rr = np.hypot(u, v)
        th = np.arctan2(v, u)
        band = (np.abs(w) <= 0.45 * rho) & (rr <= 1.6 * rho)
        if band.sum() < 50:
            break
        bins = np.floor((th[band] + np.pi) / (2 * np.pi) * 90).astype(int) % 90
        rb = rr[band]
        ib = np.flatnonzero(band)
        o2 = np.lexsort((rb, bins))
        f2 = np.r_[True, bins[o2][1:] != bins[o2][:-1]]
        inner = ib[o2][f2]                           # nejblizsi bod k ose v kazdem uhlovem sektoru
        ri = rr[inner]
        med = np.median(ri)
        mad = np.median(np.abs(ri - med)) + 1e-6
        good = np.abs(ri - med) <= max(4 * mad, 0.08)
        pi_ = Q[inner][good]
        if len(pi_) < 12:
            break
        # rovina hrdla (nejmensi vlastni vektor) + kruznice v ni
        cm = pi_.mean(0)
        _, _, vt = np.linalg.svd(pi_ - cm)
        a_new = vt[2]
        if a_new @ a < 0:
            a_new = -a_new
        e1, e2, a = _ram(a_new, hint=e2)
        dd = pi_ - cm
        cx, cy, rfit = _kruznice_fit(dd @ e1, dd @ e2)
        c_new = cm + cx * e1 + cy * e2
        if np.linalg.norm(c_new - c) < 1e-4 and it > 1:
            c = c_new
            break
        c = c_new
    Lr = rho + tlm + 2.0
    ang2 = np.linspace(-np.pi, np.pi, 360, endpoint=False)
    krok = 0.5 * h
    K = int(math.ceil((Lr + 9.0) / krok))
    ts = np.arange(1, K + 1) * krok

    def paprsky_v_rovine(c, e1, e2):
        """Pro 360 smeru v rovine ocka: vstup do materialu, konec prvniho souvisleho useku, zacatek dalsiho materialu."""
        D2 = np.cos(ang2)[:, None] * e1 + np.sin(ang2)[:, None] * e2
        pts = c[None, None, :] + ts[None, :, None] * D2[:, None, :]
        ii = np.floor((pts - g.o) / h).astype(np.int64)
        inb = np.all((ii >= 0) & (ii < np.asarray(g.n)), axis=2)
        occ = np.zeros(ii.shape[:2], bool)
        occ[inb] = S[ii[inb][:, 0], ii[inb][:, 1], ii[inb][:, 2]]
        first = np.argmax(occ, axis=1)
        has = occ.any(1)
        exit_ = np.zeros(len(ang2))
        dalsi = np.full(len(ang2), np.inf)
        for q in range(len(ang2)):
            if not has[q]:
                continue
            r0 = first[q]
            z = np.flatnonzero(~occ[q, r0:])
            if len(z):
                exit_[q] = ts[r0 + z[0] - 1]
                nx_ = np.flatnonzero(occ[q, r0 + z[0]:])
                if len(nx_):
                    dalsi[q] = ts[r0 + z[0] + nx_[0]] - exit_[q]
            else:
                exit_[q] = ts[-1] + 10
        entry = np.where(has, ts[first], np.inf)
        radial = exit_ - entry + krok
        deep = radial > (tlm + 1.0)
        if deep.any():
            th_down = math.atan2(np.sin(ang2[deep]).sum(), np.cos(ang2[deep]).sum())
        else:
            th_down = -math.pi / 2
        dth = np.abs(((ang2 - th_down + np.pi) % (2 * np.pi)) - np.pi)
        free_arc = (~deep) & has & (dth > np.radians(75))
        return entry, exit_, dalsi, deep, th_down, dth, free_arc

    entry, exit_, dalsi, deep, th_down, dth, free_arc = paprsky_v_rovine(c, e1, e2)
    # robustni zpresneni osy: hlavni komponenty bodu prstence na volnem oblouku (symetricke vuci rovine ocka)
    for it in range(3):
        d = Q - c
        u = d @ e1
        v = d @ e2
        w = d @ a
        rr = np.hypot(u, v)
        th = np.arctan2(v, u)
        dq = np.abs(((th - th_down + np.pi) % (2 * np.pi)) - np.pi)
        r_in0 = float(np.median(entry[free_arc])) if free_arc.any() else rho
        r_out0 = float(np.median(exit_[free_arc])) if free_arc.any() else rho + tlm
        selp = (dq > np.radians(85)) & (rr >= r_in0 - 0.25) & (rr <= r_out0 + 0.25) & (np.abs(w) <= 0.75 * (r_out0 - r_in0) + 0.3)
        if selp.sum() < 200:
            break
        X = Q[selp]
        # vyvazeni: stejna vaha pro kazdy uhlovy sektor (hustota vzorku zavisi na siti)
        bins = np.floor((th[selp] + np.pi) / (2 * np.pi) * 72).astype(int) % 72
        wgt = 1.0 / np.bincount(bins, minlength=72)[bins]
        cm = (X * wgt[:, None]).sum(0) / wgt.sum()
        C3 = ((X - cm) * wgt[:, None]).T @ (X - cm) / wgt.sum()
        ev, evec = np.linalg.eigh(C3)
        a_new = evec[:, 0]
        if a_new @ a < 0:
            a_new = -a_new
        zmena = math.degrees(math.acos(min(1.0, abs(float(a_new @ a)))))
        e1, e2, a = _ram(a_new, hint=e2)
        # stred: kruznice vnitrnich bodu v nove rovine (osa pevna), posun podel osy do roviny soumernosti prstence
        d = Q - c
        u = d @ e1
        v = d @ e2
        w = d @ a
        rr = np.hypot(u, v)
        th = np.arctan2(v, u)
        c = c + a * float(((X - c) @ a * wgt).sum() / wgt.sum())
        band = (np.abs((Q - c) @ a) <= 0.3 * rho) & (rr <= 1.6 * rho)
        if band.sum() >= 50:
            bins2 = np.floor((th[band] + np.pi) / (2 * np.pi) * 90).astype(int) % 90
            ib = np.flatnonzero(band)
            o2 = np.lexsort((rr[band], bins2))
            f2 = np.r_[True, bins2[o2][1:] != bins2[o2][:-1]]
            inner = ib[o2][f2]
            ri = rr[inner]
            med = np.median(ri)
            mad = np.median(np.abs(ri - med)) + 1e-6
            good = np.abs(ri - med) <= max(4 * mad, 0.08)
            if good.sum() >= 12:
                cx, cy, rfit = _kruznice_fit(u[inner][good], v[inner][good])
                c = c + cx * e1 + cy * e2
        entry, exit_, dalsi, deep, th_down, dth, free_arc = paprsky_v_rovine(c, e1, e2)
        if zmena < 0.02:
            break
    d = Q - c
    u = d @ e1
    v = d @ e2
    w = d @ a
    rr = np.hypot(u, v)
    th = np.arctan2(v, u)
    has = np.isfinite(entry)
    down = math.cos(th_down) * e1 + math.sin(th_down) * e2
    lat = np.cross(a, down)                   # bocni smer v rovine ocka
    out = dict(nalezeno=True, stred=[round(float(x), 3) for x in c], osa=[round(float(x), 4) for x in a],
               smer_k_hlave=[round(float(x), 4) for x in down])
    # ---- svetlost: nejvetsi kruh/valec prochazejici otvorem ----
    from scipy.spatial import cKDTree as _KD

    def svetlost(slab, hledat=0.6):
        msk = (np.abs(w) <= slab) & (rr <= rho + tlm + 2.0)
        pts2 = np.stack([u[msk], v[msk]], 1)
        if len(pts2) < 10:
            return None
        kd = _KD(pts2)
        bestd, bestc = -1, (0, 0)
        span = hledat * rho
        for step in (0.08, 0.02, 0.005):
            if bestd < 0:
                gx_, gy_ = np.meshgrid(np.arange(-span, span + 1e-9, step), np.arange(-span, span + 1e-9, step))
            else:
                gx_, gy_ = np.meshgrid(np.arange(bestc[0] - 4 * step, bestc[0] + 4 * step + 1e-9, step),
                                       np.arange(bestc[1] - 4 * step, bestc[1] + 4 * step + 1e-9, step))
            gc = np.stack([gx_.ravel(), gy_.ravel()], 1)
            dd_, _ = kd.query(gc)
            q = int(np.argmax(dd_))
            bestd, bestc = float(dd_[q]), (float(gc[q, 0]), float(gc[q, 1]))
        return 2 * bestd, bestc

    tl_mer = None
    # tloustka prstence (radialni a osova) na volnem oblouku; krajnich 12 stupnu oblouku se vynechava (prechod do hlavy)
    rad_list = []
    ax_list = []
    okraj_oblouku = np.zeros(len(ang2), bool)
    fa = np.flatnonzero(free_arc)
    if len(fa):
        nfa = np.flatnonzero(~free_arc)
        if len(nfa):
            dd_arc = np.min(np.abs(((ang2[fa][:, None] - ang2[nfa][None, :] + np.pi) % (2 * np.pi)) - np.pi), axis=1)
            okraj_oblouku[fa[dd_arc < np.radians(12)]] = True
    vnitrni_oblouk = free_arc & ~okraj_oblouku
    for qi in np.flatnonzero(vnitrni_oblouk)[::2]:
        tq = ang2[qi]
        dq = np.abs(((th - tq + np.pi) % (2 * np.pi)) - np.pi)
        sec = dq <= np.radians(2.5)
        if sec.sum() < 20:
            continue
        rin = rr[sec & (np.abs(w) <= 0.25)]
        if len(rin) < 3:
            continue
        r_in = rin.min()
        r_out_lim = exit_[qi] + 0.6
        ro = rr[sec & (rr <= r_out_lim) & (np.abs(w) <= 0.25)]
        if len(ro) < 3:
            continue
        r_out = ro.max()
        rad_list.append(r_out - r_in)
        mid = 0.5 * (r_in + r_out)
        wm = w[sec & (np.abs(rr - mid) <= 0.2) & (np.abs(w) <= tlm)]
        if len(wm) > 3:
            ax_list.append(wm.max() - wm.min())
    if rad_list:
        out['tloustka_radialni_median'] = round(float(np.median(rad_list)), 3)
        out['tloustka_radialni_min'] = round(float(np.percentile(rad_list, 5)), 3)       # 5. percentil pres sektory
        tl_mer = float(np.median(rad_list))
    if ax_list:
        out['tloustka_osova_median'] = round(float(np.median(ax_list)), 3)
        out['tloustka_osova_min'] = round(float(np.percentile(ax_list, 5)), 3)
    # volny prostor kolem prstence (pro navleceni krouzku): mezera mezi vnejsim povrchem ocka a dalsim materialem
    if vnitrni_oblouk.any():
        gap_r = dalsi[vnitrni_oblouk]
        out['volno_vne_prstence_min_mm'] = None if not np.isfinite(gap_r.min()) else round(float(gap_r.min()), 2)
        # po stranach (ve smeru osy) od stredni kruznice prstence
        Rc = float(np.median(0.5 * (entry[vnitrni_oblouk] + exit_[vnitrni_oblouk])))
        angs = ang2[vnitrni_oblouk][::4]
        Pc = c[None, :] + Rc * (np.cos(angs)[:, None] * e1 + np.sin(angs)[:, None] * e2)
        tlx_ = (tl_mer if tl_mer else tlm)
        gaps = []
        for sgn in (1.0, -1.0):
            P0 = Pc + sgn * a * (tlx_ / 2 + 2.5 * h)
            tt_ = paprsky(g, P0, np.array([sgn * a]), 8.0)
            gaps.append(float(np.min(tt_)) + 2.5 * h)
        gmin = min(gaps)
        out['volno_po_stranach_prstence_min_mm'] = None if not np.isfinite(gmin) else round(gmin, 2)
    out['volny_oblouk_deg'] = round(float(free_arc.sum() * 360.0 / len(ang2)), 1)
    slab1 = (tl_mer if tl_mer else tlm) / 2 + 0.3
    r1 = svetlost(slab1)
    r2 = svetlost(slab1 + 3.0)
    r3 = svetlost(0.15)
    if r1:
        out['svetlost_mm'] = round(r1[0], 3)
        out['svetlost_stred_uv'] = [round(r1[1][0], 3), round(r1[1][1], 3)]
        out['svetlost_tloustka_rezu'] = round(2 * slab1, 2)
    if r2:
        out['svetlost_sirsi_okoli_mm'] = round(r2[0], 3)          # vcetne vlasu/hlavy do +-3 mm pred a za ockem
    if r3:
        out['prumer_hrdla_mm'] = round(r3[0], 3)                # nejuzsi misto v rovine ocka
    # zakryti ocekavaneho otvoru: podil kruhu o prumeru 'dira', do ktereho zasahuje material (v rezu ocka)
    msk = (np.abs(w) <= slab1)
    pu, pv = u[msk], v[msk]
    cu, cv = (r1[1] if r1 else (0.0, 0.0))
    rr0 = np.hypot(pu - cu, pv - cv)
    inside = rr0 < rho - 0.02
    if inside.any():
        pen = rho - rr0[inside]
        thb = np.arctan2(pv[inside] - cv, pu[inside] - cu)
        bins = np.floor((thb + np.pi) / (2 * np.pi) * 360).astype(int) % 360
        depth = np.zeros(360)
        np.maximum.at(depth, bins, pen)
        # plocha zasahu ~ soucet pres uhly (mezikruzi od rho-depth do rho)
        blocked = float(np.sum(0.5 * (rho ** 2 - (rho - depth) ** 2) * (2 * np.pi / 360)))
        out['zakryta_plocha_mm2'] = round(blocked, 4)
        out['zakryty_podil'] = round(blocked / (np.pi * rho ** 2), 4)
        out['max_zasah_do_otvoru_mm'] = round(float(depth.max()), 3)
        kde = np.degrees(np.arctan2(depth @ np.sin(np.radians(np.arange(360) + 0.5) - np.pi), depth @ np.cos(np.radians(np.arange(360) + 0.5) - np.pi)))
        out['zasah_uhel_od_smeru_k_hlave_deg'] = round(float(abs(((kde - math.degrees(th_down) + 180) % 360) - 180)), 1)
    else:
        out['zakryta_plocha_mm2'] = 0.0
        out['zakryty_podil'] = 0.0
        out['max_zasah_do_otvoru_mm'] = 0.0
    # sklon roviny ocka a osy
    out['uhel_osy_od_vodorovne_deg'] = round(float(abs(math.degrees(math.asin(max(-1, min(1, a[2])))))), 2)
    out['azimut_osy_od_Y_deg'] = round(float(math.degrees(math.atan2(abs(a[0]), abs(a[1])))), 2)
    out['uhel_smeru_k_hlave_od_svisle_deg'] = round(float(math.degrees(math.acos(max(-1, min(1, -down[2]))))), 2)
    # ---- prurez spojeni s hlavou: rezy kolmo na smer k hlave ----
    if man is not None:
        try:
            Rm = np.stack([lat, a, -down], 0)             # radky = nove osy x,y,z ; z = od hlavy
            T34 = np.zeros((3, 4))
            T34[:, :3] = Rm
            T34[:, 3] = -Rm @ c
            mt = man.transform(T34)
            prof = []
            tlx = tl_mer if tl_mer else tlm
            for s_ in np.arange(-(rho + tlx) + 0.05, rho + tlx + 2.0 + 1e-9, 0.05):
                cs = mt.slice(float(-s_))
                best_a = 0.0
                tot = 0.0
                for part in cs.decompose():
                    b = part.bounds()
                    # soucast spojena s ockem: obsahuje/priblizuje se k ose ocka (x ~ 0, y ~ 0) do vzdalenosti rho+tl
                    if b[0] <= rho + tlx + 0.2 and b[2] >= -(rho + tlx + 0.2) and b[1] <= 0.6 * tlx + 0.5 and b[3] >= -(0.6 * tlx + 0.5):
                        tot += part.area()
                        best_a = max(best_a, part.area())
                prof.append((round(float(s_), 2), round(float(tot), 3)))
            pr = np.array(prof)
            leg = pr[(pr[:, 0] > -0.6 * rho) & (pr[:, 0] < 0.6 * rho)]
            con = pr[(pr[:, 0] >= rho) & (pr[:, 0] <= rho + tlx + 1.0)]
            out['prurez_ramen_ocka_min_mm2'] = round(float(leg[:, 1].min()), 3) if len(leg) else None
            out['prurez_ramen_ocka_v_hloubce'] = round(float(leg[np.argmin(leg[:, 1]), 0]), 2) if len(leg) else None
            out['prurez_spojeni_min_mm2'] = round(float(con[:, 1].min()), 3) if len(con) else None
            out['prurez_spojeni_min_v_hloubce_pod_stredem'] = round(float(con[np.argmin(con[:, 1]), 0]), 2) if len(con) else None
            lvl = rho + zapusteni
            q = int(np.argmin(np.abs(pr[:, 0] - lvl)))
            out['prurez_v_urovni_temene_mm2'] = round(float(pr[q, 1]), 3)
            out['prurez_profil'] = [[float(x), float(y)] for x, y in pr[::4]]
        except Exception as e:           # noqa
            out['prurez_chyba'] = '%s: %s' % (type(e).__name__, e)
    out['cas_s'] = round(time.time() - t0, 2)
    out['_c'] = c
    out['_a'] = a
    out['_down'] = down
    return out


# =====================================================================================
# 6. spodek, podstavec, stabilita
# =====================================================================================
def _polygony_body(cs, roztec=0.05):
    """Husté body na obrysech prurezu (CrossSection)."""
    pts = []
    for poly in cs.to_polygons():
        p = np.asarray(poly, float)
        q = np.roll(p, -1, axis=0)
        L = np.linalg.norm(q - p, axis=1)
        for a_, b_, l_ in zip(p, q, L):
            n = max(1, int(math.ceil(l_ / roztec)))
            t = np.arange(n) / n
            pts.append(a_[None, :] + t[:, None] * (b_ - a_)[None, :])
    return np.concatenate(pts) if pts else np.zeros((0, 2))


def _teziste_prurezu(cs):
    """Plosne teziste prurezu (CrossSection); vraci (plocha, cx, cy) nebo None."""
    A = 0.0
    cx = 0.0
    cy = 0.0
    for q in cs.to_polygons():
        q = np.asarray(q, float)
        x, y = q[:, 0], q[:, 1]
        x1, y1 = np.roll(x, -1), np.roll(y, -1)
        cr = x * y1 - x1 * y
        A += cr.sum() / 2
        cx += ((x + x1) * cr).sum() / 6
        cy += ((y + y1) * cr).sum() / 6
    if abs(A) < 1e-9:
        return None
    return float(A), float(cx / A), float(cy / A)


def _vzdalenost_od_konvexniho_obalu(pt, hull_pts):
    """Znamenkova vzdalenost bodu od hranice konvexniho mnohouhelniku (kladna = uvnitr)."""
    from scipy.spatial import ConvexHull
    if len(hull_pts) < 3:
        return float('nan')
    hu = ConvexHull(hull_pts)
    # rovnice: n.x + d <= 0 uvnitr
    d = hu.equations[:, :2] @ np.asarray(pt) + hu.equations[:, 2]
    return float(-d.max())


def analyza_spodku(man, V, F, topo, vyska, podstavec, podstavec_tl=None, nohy=None, tol_rov=0.03):
    out = {}
    nrm = topo['_normaly']
    area = topo['_plochy']
    Z = V[F][:, :, 2]
    zmin = float(V[:, 2].min())
    zmax = float(V[:, 2].max())
    meritko = vyska / 60.0
    out['z_min'] = zmin
    out['z_max'] = zmax
    # spodek: vsechny plochy mirici dolu (odchylka normaly do 8 stupnu) v pasmu 0.3 mm nad z_min
    low = (nrm[:, 2] < -0.99) & (Z.max(1) <= zmin + 0.3 * meritko)
    bot = low & (Z.max(1) <= zmin + tol_rov)
    out['dosedaci_plocha_mm2'] = round(float(area[bot].sum()), 3)          # plochy do tol_rov od nejnizsiho bodu
    if low.any():
        zz = Z[low]
        zc = zz.mean(1)
        o_ = np.argsort(zc)
        cs_ = np.cumsum(area[low][o_]) / area[low].sum()
        rovina = float(zc[o_][np.searchsorted(cs_, 0.5)])
        out['spodek_rozptyl_z_mm'] = round(float(zz.max() - zz.min()), 5)   # max - min pres vsechny vrcholy spodnich ploch
        zlo = zz.min(1)
        zhi = zz.max(1)
        ol = np.argsort(zlo)
        oh = np.argsort(zhi)
        al = area[low]
        q_lo = float(zlo[ol][np.searchsorted(np.cumsum(al[ol]) / al.sum(), 0.001)])
        q_hi = float(zhi[oh][min(len(oh) - 1, np.searchsorted(np.cumsum(al[oh]) / al.sum(), 0.999))])
        out['spodek_rozptyl_z_bez_0_1proc_plochy_mm'] = round(q_hi - q_lo, 5)   # bez 0.1 % plochy na kazdem konci (drobne plosky na hrane)
        out['spodek_rovina_z_mm'] = round(rovina, 5)                        # plosny median (hlavni rovina spodku)
        out['spodek_plocha_dolu_mm2'] = round(float(area[low].sum()), 3)
        out['spodek_podil_plochy_do_5um_od_roviny'] = round(float(area[low][np.abs(zz - rovina).max(1) <= 0.005].sum() / area[low].sum()), 4)
        out['spodek_plocha_mimo_toleranci_mm2'] = round(float(area[low & ~bot].sum()), 4)
    else:
        out['spodek_rozptyl_z_mm'] = None
    # pudorys tesne nad spodkem a konvexni obal dosedaci plochy
    cs0 = man.slice(zmin + 0.02 * meritko)
    out['pudorys_u_spodku_mm2'] = round(float(cs0.area()), 3)
    out['pudorys_casti'] = int(len(cs0.decompose()))
    b0 = cs0.bounds()
    out['pudorys_bbox_mm'] = [round(float(b0[2] - b0[0]), 3), round(float(b0[3] - b0[1]), 3)]
    out['dosedaci_podil_pudorysu'] = round(out['dosedaci_plocha_mm2'] / max(out['pudorys_u_spodku_mm2'], 1e-9), 4)
    botv = np.unique(F[bot].ravel())
    com = np.array(topo['teziste'])
    if len(botv) >= 3:
        mg = _vzdalenost_od_konvexniho_obalu(com[:2], V[botv][:, :2])
        out['stabilita_rezerva_mm'] = round(mg, 3)           # vzdalenost prumetu teziste od okraje podpory (kladna = stoji)
        out['teziste_vyska_mm'] = round(float(com[2] - zmin), 3)
        if mg > 0:
            out['uhel_prevrzeni_deg'] = round(math.degrees(math.atan2(mg, max(com[2] - zmin, 1e-9))), 1)
    # profil plochy vodorovnych rezu (nejslabsi vrstva)
    zs = np.arange(zmin + 0.05 * meritko, zmax, 0.25 * meritko)
    prof = np.array([man.slice(float(z)).area() for z in zs])
    out['_profil_z'] = zs
    out['_profil_A'] = prof
    # --- podstavec ---
    up = (nrm[:, 2] > 0.99) & (Z.mean(1) < zmin + 0.12 * vyska)
    z_top = None
    if up.any():
        zc = Z[up].mean(1)
        hist, edges = np.histogram(zc, bins=np.arange(zmin, zmin + 0.12 * vyska + 0.02, 0.01), weights=area[up])
        q = int(np.argmax(hist))
        if hist[q] > 0.15 * out['pudorys_u_spodku_mm2']:
            sel = up & (np.abs(Z.mean(1) - (edges[q] + 0.005)) <= 0.02)
            z_top = float(np.average(Z[sel].mean(1), weights=area[sel]))
            out['horni_plocha_desky_mm2'] = round(float(area[sel].sum()), 3)
            out['horni_plocha_rozptyl_z_mm'] = round(float(Z[sel].max() - Z[sel].min()), 5)
    out['deska_nalezena'] = z_top is not None
    if z_top is not None:
        tl_m = z_top - zmin
        out['deska_tloustka_mm'] = round(tl_m, 4)
        csb = man.slice(zmin + 0.5 * tl_m)
        parts = csb.decompose()
        out['deska_obrys_casti'] = int(len(parts))
        out['deska_plocha_mm2'] = round(float(csb.area()), 3)
        bb = csb.bounds()
        out['deska_bbox_mm'] = [round(float(bb[2] - bb[0]), 3), round(float(bb[3] - bb[1]), 3)]
        out['deska_stred_xy'] = [round(float((bb[0] + bb[2]) / 2), 3), round(float((bb[1] + bb[3]) / 2), 3)]
        out['deska_konvexnost'] = round(float(csb.area() / max(csb.hull().area(), 1e-9)), 4)
        out['deska_pocet_der'] = int(sum(1 for p in csb.to_polygons()) - len(parts))
        # superelipsa: plocha / plocha opsaneho obdelniku (n=4 -> 0.927, elipsa 0.785, obdelnik 1.0)
        out['deska_plnost_obdelniku'] = round(float(csb.area() / max((bb[2] - bb[0]) * (bb[3] - bb[1]), 1e-9)), 4)
        # chodidla tesne nad deskou
        res = []
        for dz in (0.06, 0.3, 0.6, 1.0):
            cs = man.slice(z_top + dz * meritko)
            pp = [p for p in cs.decompose() if p.area() > 0.3 * meritko ** 2]
            res.append((dz, cs, pp))
        cs_f = res[0][1]
        out['nad_deskou'] = [dict(vyska_nad_deskou_mm=round(dz * meritko, 3), casti=len(pp), plochy_mm2=[round(float(p.area()), 3) for p in sorted(pp, key=lambda t: -t.area())][:6],
                                  stredy_xy=[[round(float((p.bounds()[0] + p.bounds()[2]) / 2), 2), round(float((p.bounds()[1] + p.bounds()[3]) / 2), 2)] for p in sorted(pp, key=lambda t: -t.area())][:6])
                             for dz, cs, pp in res]
        out['chodidel_srostlych_s_deskou'] = len(res[0][2])
        out['plocha_srustu_mm2'] = round(float(sum(p.area() for p in res[0][2])), 3)
        # presah chodidel pres obrys desky a nejmensi okraj
        pres = (cs_f - csb)
        out['presah_chodidel_pres_desku_mm2'] = round(float(pres.area()), 4)
        ob = _polygony_body(csb, 0.05)
        fp = _polygony_body(cs_f, 0.05)
        if len(ob) and len(fp):
            dmin, _ = cKDTree(ob).query(fp)
            out['nejmensi_okraj_desky_kolem_chodidel_mm'] = round(float(dmin.min()), 3)
        # zkoseni/zaobleni horni hrany: rozdil plochy v 0.5 tl a tesne pod horni plochou
        cs_t = man.slice(z_top - 0.03 * meritko)
        out['deska_plocha_pod_horni_hranou_mm2'] = round(float(cs_t.area()), 3)
        out['_z_top'] = z_top
    return out


# =====================================================================================
# 7. lokalni tloustka (granulometrie otevrenim na voxelove mrizce) a slaba mista
# =====================================================================================
def presna_hloubka(g, V, F, rmax):
    """Vzdalenost stredu plnych voxelu od povrchu site. U povrchu (do rmax + 2h) presne z hustych vzorku povrchu
    (chyba < ~0.03 mm), hloubeji z voxelove EDT (tam na presnosti nezalezi)."""
    h = g.h
    S = g.S
    D = edt(S, h)
    Din = D - np.float32(0.5 * h)
    near = S & (D <= rmax + 2.5 * h)
    idx = np.argwhere(near)
    if len(idx):
        roztec = min(0.04, 0.4 * h)
        Q = vzorky_povrchu(V, F, np.arange(len(F)), roztec)
        tree = cKDTree(Q)
        pts = g.o + (idx + 0.5) * h
        dd, _ = tree.query(pts, k=1, workers=-1)
        Din[idx[:, 0], idx[:, 1], idx[:, 2]] = dd.astype(np.float32)
    return Din


def lokalni_tloustka(g, V, F, prumery=(0.4, 0.6, 0.8, 1.0, 1.2), min_stena=0.8, max_oblasti=25):
    """Granulometrie otevrenim: pro prumer d je 'tenka' ta cast telesa, kam se nevejde koule o prumeru d.
    Stena tloustky t je oznacena jako tenci nez d, kdyz t < d (jiste) az t < d + 1 voxel (nejiste pasmo).
    Zaobleni ostrych hran a rohu se nepocita: oblast musi vycnivat aspon r + 0.5 voxelu nad otevrene teleso.
    Vraci objemy po tridach, seznam tenkych oblasti pro prah min_stena a casti drzici jen pres uzky krcek."""
    t0 = time.time()
    h = g.h
    S = g.S
    prumery = sorted(set(round(float(d), 4) for d in prumery))
    rmax = max(prumery) / 2.0
    Din = presna_hloubka(g, V, F, rmax)
    out = dict(voxel_mm=h, presnost_mm=round(h, 3), objem_mm3=round(float(S.sum()) * h ** 3, 3), tridy=[])
    st26 = ndi.generate_binary_structure(3, 3)
    masks = {}
    regions = None
    hmap_thr = None
    jadra = {}
    for d in sorted(prumery, reverse=True):
        r = d / 2.0
        core = Din >= r
        if core.any():
            dc = edt(~core, h)                       # vzdalenost ke stredum voxelu jadra
        else:
            dc = np.full(S.shape, np.float32(1e3))
        thin = S & (dc > r + 0.9 * h)
        masks[d] = thin
        out['tridy'].append(dict(prumer_mm=d, objem_tenci_mm3=round(float(thin.sum()) * h ** 3, 4)))
        lab, n = ndi.label(core, structure=st26)
        if n > 1:
            cnt = np.bincount(lab.ravel())[1:]
            order = np.argsort(-cnt)
            parts = []
            for q in order[1:9]:
                vol = cnt[q] * h ** 3
                if vol < 0.05 * (d ** 3):
                    continue
                cm = np.array(ndi.center_of_mass(lab == (q + 1)))
                parts.append(dict(objem_jadra_mm3=round(float(vol), 4), stred=[round(float(x), 2) for x in g.o + (cm + 0.5) * h]))
            jadra[d] = dict(pocet_oddelenych_casti=int(n - 1), vyznamne=parts)
        else:
            jadra[d] = dict(pocet_oddelenych_casti=0, vyznamne=[])
        del lab
        if abs(d - min_stena) < 1e-9:
            hmap_thr = np.where(thin, dc - r, 0).astype(np.float32)
            regions = thin
        del dc
    out['tridy'].sort(key=lambda t: t['prumer_mm'])
    out['krcky'] = {('%.2f' % d): jadra[d] for d in sorted(jadra)}
    if regions is None:
        out['oblasti'] = []
        out['_Din'] = Din
        return out
    r = min_stena / 2.0
    lab, n = ndi.label(regions, structure=st26)
    obl = []
    if n:
        idx = np.arange(1, n + 1)
        cnt = np.asarray(ndi.sum(regions, lab, idx))
        hmax = np.asarray(ndi.maximum(hmap_thr, lab, idx))
        keep = np.flatnonzero((hmax >= r + 0.5 * h) & (cnt * h ** 3 >= 0.002))     # roh krychle vycniva jen r*(sqrt(3)-1) = 0.73 r
        mensi = [d for d in prumery if d < min_stena - 1e-9]
        frac = {d: np.asarray(ndi.sum(masks[d], lab, idx)) / np.maximum(cnt, 1) for d in mensi}
        com = ndi.center_of_mass(regions, lab, idx[keep]) if len(keep) else []
        sl = ndi.find_objects(lab)
        for q, cm in zip(keep, com):
            s_ = sl[q]
            ext = [(s_[a].stop - s_[a].start) * h for a in range(3)]
            trida = min_stena
            for d in sorted(mensi, reverse=True):
                # oblast se pocita do uzsi tridy, kdyz je v ni aspon 30 % objemu (a aspon 0.002 mm3)
                if frac[d][q] >= 0.3 and frac[d][q] * cnt[q] * h ** 3 >= 0.002:
                    trida = d
                else:
                    break
            obl.append(dict(objem_mm3=round(float(cnt[q]) * h ** 3, 4), tloustka_pod_mm=round(float(trida), 3), vycniva_mm=round(float(hmax[q]), 3),
                            stred=[round(float(x), 2) for x in g.o + (np.array(cm) + 0.5) * h], rozmer=[round(float(x), 2) for x in ext]))
    obl.sort(key=lambda t: (t['tloustka_pod_mm'], -t['objem_mm3']))
    out['pocet_oblasti_pod_min_stenou'] = len(obl)
    out['objem_pod_min_stenou_mm3'] = round(float(sum(o['objem_mm3'] for o in obl)), 4)
    out['oblasti_vsechny'] = obl
    out['oblasti'] = obl[:max_oblasti]
    out['_Din'] = Din
    out['cas_s'] = round(time.time() - t0, 1)
    return out


def ostruvky(g, z_od=0.0, min_plocha=0.02):
    """Mista, kde tisk zacina 've vzduchu' (lokalni minima telesa nad podlozkou) - potrebuji podpery."""
    S = g.S
    h = g.h
    out = []
    st = ndi.generate_binary_structure(2, 2)
    prev = None
    for k in range(S.shape[2]):
        sl = S[:, :, k]
        if not sl.any():
            prev = sl
            continue
        if prev is not None and prev.any():
            lab, n = ndi.label(sl, structure=st)
            if n:
                sup = ndi.binary_dilation(prev, structure=st)
                has = ndi.maximum(sup, lab, np.arange(1, n + 1))
                for q in np.flatnonzero(np.asarray(has) == 0):
                    m = lab == (q + 1)
                    a = float(m.sum()) * h * h
                    z = g.o[2] + (k + 0.5) * h
                    if z > z_od:
                        cm = ndi.center_of_mass(m)
                        out.append(dict(z=round(float(z), 2), x=round(float(g.o[0] + (cm[0] + 0.5) * h), 2), y=round(float(g.o[1] + (cm[1] + 0.5) * h), 2), plocha_mm2=round(a, 3)))
        prev = sl
    return out


# =====================================================================================
# 8. porovnani s napozovanym skenem (rig .npz) - meritko, orientace, zrcadleni, chybejici casti
# =====================================================================================
def _normaly_vrcholu(V, F, topo):
    n = np.zeros_like(V)
    fn = topo['_normaly'] * topo['_plochy'][:, None]
    for c in range(3):
        np.add.at(n, F[:, c], fn)
    return n / np.maximum(np.linalg.norm(n, axis=1), 1e-300)[:, None]


def _icp_podobnost(P, tree, V, VN, iters=30, prahy=(3.0, 2.0, 1.5, 1.0, 0.7, 0.5, 0.4, 0.3)):
    """Bod-rovina ICP s meritkem. Vraci (M 4x4 podobnost, s, R, t)."""
    Mtot = np.eye(4)
    Q = P.copy()
    for it in range(iters):
        thr = prahy[min(it, len(prahy) - 1)]
        dist, idx = tree.query(Q)
        q = V[idx]
        n = VN[idx]
        res = np.einsum('ij,ij->i', Q - q, n)
        ok = dist <= thr
        if ok.sum() < 100:
            break
        A = np.concatenate([np.cross(Q[ok], n[ok]), n[ok], np.einsum('ij,ij->i', Q[ok], n[ok])[:, None]], 1)
        b = -res[ok]
        x, *_ = np.linalg.lstsq(A, b, rcond=None)
        om, t, sg = x[:3], x[3:6], x[6]
        ang = np.linalg.norm(om)
        if ang > 1e-12:
            kx = om / ang
            K = np.array([[0, -kx[2], kx[1]], [kx[2], 0, -kx[0]], [-kx[1], kx[0], 0]])
            dR = np.eye(3) + math.sin(ang) * K + (1 - math.cos(ang)) * (K @ K)
        else:
            dR = np.eye(3)
        D = np.eye(4)
        D[:3, :3] = (1 + sg) * dR
        D[:3, 3] = t
        Mtot = D @ Mtot
        Q = P @ Mtot[:3, :3].T + Mtot[:3, 3]
        if ang < 1e-7 and np.linalg.norm(t) < 1e-6 and abs(sg) < 1e-8 and it >= len(prahy):
            break
    A3 = Mtot[:3, :3]
    s = float(np.cbrt(np.linalg.det(A3)))
    R = A3 / s
    return Mtot, s, R, Mtot[:3, 3].copy(), Q


def _zbytky(Q, tree, V, VN):
    dist, idx = tree.query(Q)
    sd = np.einsum('ij,ij->i', Q - V[idx], VN[idx])
    return dist, sd


def porovnej_s_rigem(V, F, topo, rig_path, vyska):
    t0 = time.time()
    d = np.load(rig_path, allow_pickle=True)
    co = d['co']
    rest = d['rest']
    hand_w = d['hand_w']
    dom = d['dom']
    names = [str(x) for x in d['group_names']]
    bones = json.loads(str(d['bones']))
    k = vyska / float(rest[:, 2].max() - rest[:, 2].min())
    out = dict(mm_na_jednotku=round(k, 6), klidova_vyska_rigu=round(float(rest[:, 2].max() - rest[:, 2].min()), 6))
    meritko = vyska / 60.0
    Pall = co * k
    ref = (hand_w < 0.02) & (Pall[:, 2] > 1.2 * meritko)
    P = Pall[ref]
    VN = _normaly_vrcholu(V, F, topo)
    tree = cKDTree(V)
    prahy = tuple(x * meritko for x in (3.0, 2.0, 1.5, 1.0, 0.7, 0.5, 0.4, 0.3))

    def fit(Pin):
        M, s, R, t, Q = _icp_podobnost(Pin, tree, V, VN, prahy=prahy)
        dist, sd = _zbytky(Q, tree, V, VN)
        cap = np.minimum(np.abs(sd), 1.0 * meritko)
        return dict(M=M, s=s, R=R, t=t, Q=Q, dist=dist, sd=sd, rms=float(np.sqrt(np.mean(cap ** 2))), med=float(np.median(np.abs(sd))),
                    p95=float(np.percentile(np.abs(sd), 95)), do015=float(np.mean(np.abs(sd) <= 0.15 * meritko)), do03=float(np.mean(np.abs(sd) <= 0.3)))

    f0 = fit(P)
    ang = math.degrees(math.acos(max(-1.0, min(1.0, (np.trace(f0['R']) - 1) / 2))))
    out['meritko_fit'] = round(f0['s'], 6)                    # 1.0 = presne podle vyska_mm
    out['meritko_odchylka_procent'] = round((f0['s'] - 1) * 100, 4)
    out['rotace_fit_deg'] = round(ang, 4)
    out['posun_fit_mm'] = [round(float(x), 4) for x in f0['t']]
    out['zbytek_rms_mm'] = round(f0['rms'], 4)
    out['zbytek_median_mm'] = round(f0['med'], 4)
    out['zbytek_p95_mm'] = round(f0['p95'], 4)
    out['podil_bodu_do_0_15mm'] = round(f0['do015'], 4)
    out['podil_bodu_do_0_3mm'] = round(f0['do03'], 4)
    out['referencnich_bodu'] = int(len(P))
    # bez prizpusobeni (jen ocekavany posun v Z): identita s posunem z fitu
    Pm = P * np.array([-1.0, 1.0, 1.0])
    fm = fit(Pm)
    out['zrcadlene_rms_mm'] = round(fm['rms'], 4)
    out['zrcadlene_podil_do_0_15mm'] = round(fm['do015'], 4)
    Pr = P * np.array([-1.0, -1.0, 1.0])
    fr = fit(Pr)
    out['otocene_o_180_rms_mm'] = round(fr['rms'], 4)
    out['otocene_o_180_podil_do_0_15mm'] = round(fr['do015'], 4)
    # chybejici / pridany material po castech tela (znamenkova vzdalenost: + = bod skenu je vne STL = material chybi)
    sd = f0['sd']
    domr = dom[ref]
    casti = {}
    for gi in np.unique(domr):
        mm = domr == gi
        nm = names[gi].replace('mixamorig:', '') if 0 <= gi < len(names) else '?'
        casti[nm] = dict(bodu=int(mm.sum()), chybi_nad_0_2mm=int(np.count_nonzero(sd[mm] > 0.2 * meritko)), max_chybi_mm=round(float(sd[mm].max()), 3),
                         pridano_nad_0_2mm=int(np.count_nonzero(sd[mm] < -0.2 * meritko)), max_pridano_mm=round(float(-sd[mm].min()), 3),
                         median_abs_mm=round(float(np.median(np.abs(sd[mm]))), 3))
    out['casti'] = casti
    out['chybi_nad_0_2mm_celkem'] = int(np.count_nonzero(sd > 0.2 * meritko))
    out['max_chybi_mm'] = round(float(sd.max()), 3)
    out['_M'] = f0['M']
    out['_k'] = k
    out['_bones'] = bones
    out['_Pall'] = Pall @ f0['M'][:3, :3].T + f0['M'][:3, 3]
    out['_dom'] = dom
    out['_names'] = names
    out['_sd_ref'] = (np.flatnonzero(ref), sd)
    out['cas_s'] = round(time.time() - t0, 1)
    return out


def cast_tela(rig, p):
    """Jmeno casti tela (dominantni kost nejblizsiho vrcholu skenu) pro bod p v souradnicich STL."""
    if rig is None:
        return None
    if '_tree' not in rig:
        rig['_tree'] = cKDTree(rig['_Pall'])
    _, i = rig['_tree'].query(np.asarray(p, float))
    gi = int(rig['_dom'][i])
    return rig['_names'][gi].replace('mixamorig:', '') if 0 <= gi < len(rig['_names']) else '?'


def tloustka_koncetin(g, Din, rig, ruce_meritko=None):
    """Prumer nejvetsi vepsane koule podel kosti (v rezu kolmem na kost) - nejuzsi misto kazde casti tela.
    Vyzaduje rig (polohy kosti). ruce_meritko = zvetseni rukou pouzite pri tisku (None = odhadne se)."""
    bones = rig['_bones']
    M = rig['_M']
    k = rig['_k']
    h = g.h
    nn = np.asarray(g.n)

    def T(p):
        return M[:3, :3] @ (np.asarray(p, float) * k) + M[:3, 3]

    def din_at(P):
        idx = np.floor((P - g.o) / h).astype(np.int64)
        ok = np.all((idx >= 0) & (idx < nn), axis=-1)
        out = np.full(P.shape[:-1], -1.0)
        ii = idx[ok]
        v = Din[ii[:, 0], ii[:, 1], ii[:, 2]]
        v = np.where(g.S[ii[:, 0], ii[:, 1], ii[:, 2]], v, -1.0)
        out[ok] = v
        return out

    def segmenty(sm):
        seg = {}
        for name, b in bones.items():
            nm = name.replace('mixamorig:', '')
            hd, tl_ = np.array(b['head']), np.array(b['tail'])
            for side in ('Left', 'Right'):
                if nm.startswith(side + 'Hand'):
                    w = np.array(bones['mixamorig:' + side + 'Hand']['head'])
                    hd = w + sm * (hd - w)
                    tl_ = w + sm * (tl_ - w)
            seg[nm] = (T(hd), T(tl_))
        return seg

    zajem = [n for n in ('Neck', 'LeftArm', 'RightArm', 'LeftForeArm', 'RightForeArm', 'LeftHand', 'RightHand', 'LeftUpLeg', 'RightUpLeg', 'LeftLeg', 'RightLeg')]
    for side in ('Left', 'Right'):
        for f in ('Thumb', 'Index', 'Middle', 'Ring', 'Pinky'):
            for q in (1, 2, 3):
                zajem.append('%sHand%s%d' % (side, f, q))
    if ruce_meritko is None:
        best = None
        for sm in (1.0, 1.1, 1.2, 1.25, 1.3, 1.4, 1.5):
            seg = segmenty(sm)
            pts = np.array([seg[n][0] + t * (seg[n][1] - seg[n][0]) for n in zajem if 'Hand' in n and n[-1] in '123' and n in seg for t in (0.3, 0.6, 0.9)])
            sc = float(np.mean(np.clip(din_at(pts), 0, None))) if len(pts) else 0.0      # stanice uprostred prstu = nejvetsi hloubka
            if best is None or sc > best[0] + 1e-9:
                best = (sc, sm)
        ruce_meritko = best[1]
        odhad = True
    else:
        odhad = False
    seg = segmenty(ruce_meritko)
    out = dict(ruce_meritko=ruce_meritko, ruce_meritko_odhadnuto=odhad, casti={})
    for n in zajem:
        if n not in seg:
            continue
        a_, b_ = seg[n]
        L = np.linalg.norm(b_ - a_)
        if L < 1e-6:
            continue
        ax = (b_ - a_) / L
        e1, e2, _ = _ram(ax)
        ds = []
        for t in np.linspace(0.12, 0.88, 9):
            c = a_ + t * (b_ - a_)
            d0 = float(din_at(c[None, :])[0])
            for it in range(8):
                R_s = max(2 * h, 0.7 * (max(d0, 0) + 2 * h))
                gg = np.arange(-R_s, R_s + 1e-9, 0.5 * h)
                U_, V_ = np.meshgrid(gg, gg)
                m_ = U_ ** 2 + V_ ** 2 <= R_s ** 2
                P = c[None, :] + U_[m_][:, None] * e1[None, :] + V_[m_][:, None] * e2[None, :]
                dv = din_at(P)
                q = int(np.argmax(dv))
                if dv[q] <= d0 + 1e-4:
                    break
                d0 = float(dv[q])
                c = P[q]
            ds.append((2 * max(d0, 0.0), c))
        dd = np.array([x[0] for x in ds])
        qmin = int(np.argmin(dd))
        out['casti'][n] = dict(nazev=cesky_nazev(n), vepsany_prumer_min_mm=round(float(dd.min()), 2), vepsany_prumer_median_mm=round(float(np.median(dd)), 2),
                               misto_minima=[round(float(x), 2) for x in ds[qmin][1]], mimo_teleso=int(np.count_nonzero(dd <= 0)))
    return out


CESKY = [('HandThumb', 'palec'), ('HandIndex', 'ukazovak'), ('HandMiddle', 'prostrednik'), ('HandRing', 'prstenik'), ('HandPinky', 'malik'),
         ('ForeArm', 'predlokti'), ('Shoulder', 'rameno'), ('UpLeg', 'stehno'), ('ToeBase', 'spicka nohy'), ('Foot', 'chodidlo'), ('Leg', 'berec'),
         ('Hand', 'ruka/zapesti'), ('Arm', 'nadlokti'), ('Head', 'hlava'), ('Neck', 'krk'), ('Spine', 'trup'), ('Hips', 'panev')]


def cesky_nazev(kost):
    if kost is None:
        return None
    strana = ' L' if kost.startswith('Left') else (' P' if kost.startswith('Right') else '')
    for a, b in CESKY:
        if a in kost:
            return b + strana
    return kost


# =====================================================================================
# 9. hlavni program
# =====================================================================================
def _cisti(o):
    """Odstrani interni klice (_...) a prevede numpy typy na JSON."""
    if isinstance(o, dict):
        return {str(k): _cisti(v) for k, v in o.items() if not str(k).startswith('_')}
    if isinstance(o, (list, tuple)):
        return [_cisti(v) for v in o]
    if isinstance(o, (np.floating,)):
        return float(o)
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, np.bool_):
        return bool(o)
    if isinstance(o, np.ndarray):
        return _cisti(o.tolist())
    if isinstance(o, float) and (math.isnan(o) or math.isinf(o)):
        return None
    return o


def over(path, vyska, ocko, ocko_dira=None, podstavec=False, ocko_tl=None, podstavec_tl=None, rez=0.25, zapusteni=0.3,
         zapusteni_podstavce=0.15, rig=None, voxel=None, max_voxelu=45e6, min_stena=0.8, kriticka_stena=0.4, tol_vyska=None, tol_dira=0.25,
         vyska_kontrola=True, nohy=None, min_prurez=5.0, tloustka=True, ticho=True, tol_rovinnost=0.03, ruce_meritko=None, tolerovat_tenke=0.0):
    T0 = time.time()
    K = {}
    lim = dict(z_min_tol_mm=1e-3, tol_dira_mm=tol_dira, min_stena_mm=min_stena, kriticka_stena_mm=kriticka_stena, min_prurez_spojeni_mm2=min_prurez,
               rovinnost_spodku_mm=tol_rovinnost, objem_voxel_vs_sit_procent=1.0, meritko_tol_procent=0.3, rotace_tol_deg=0.3)
    meritko = vyska / 60.0
    if tol_vyska is None:
        tol_vyska = max(0.5, 0.01 * vyska)
    lim['tol_vyska_mm'] = tol_vyska

    def log(*a):
        if not ticho:
            print('[%6.1fs]' % (time.time() - T0), *a, file=sys.stderr, flush=True)

    # ---------- soubor ----------
    tri, nfile, finfo = nacti_stl(path)
    k = dict(finfo)
    k['konecne_souradnice'] = bool(np.isfinite(tri).all())
    k['ok'] = bool(k['konecne_souradnice'] and finfo.get('trojuhelniku', 0) > 0)
    K['soubor'] = k
    if not k['ok']:
        return dict(soubor=path, verdikt='CHYBA', selhalo=['soubor'], kontroly=_cisti(K))
    V, F = slouc_vrcholy(tri)
    log('nacteno', len(F), 'trojuhelniku,', len(V), 'vrcholu')
    topo = topologie(V, F)
    # normaly ulozene v souboru
    if nfile is not None:
        ln = np.linalg.norm(nfile, axis=1)
        okn = (ln > 0.5) & (topo['_plochy'] > 1e-10)
        dots = np.einsum('ij,ij->i', nfile[okn] / ln[okn][:, None], topo['_normaly'][okn])
        k['normaly_v_souboru_opacne'] = int(np.count_nonzero(dots < 0))
        k['normaly_v_souboru_odchylka_nad_5deg'] = int(np.count_nonzero(dots < 0.9962))
        k['normaly_v_souboru_nulove'] = int(np.count_nonzero(ln <= 0.5))
        if k['normaly_v_souboru_opacne'] > 0:
            k['ok'] = False
    # ---------- jednotky, poloha ----------
    lo = V.min(0)
    hi = V.max(0)
    dim = hi - lo
    k = dict(bbox_min=[round(float(x), 4) for x in lo], bbox_max=[round(float(x), 4) for x in hi], rozmer=[round(float(x), 4) for x in dim],
             z_min=float(lo[2]), stred_xy=[round(float((lo[0] + hi[0]) / 2), 3), round(float((lo[1] + hi[1]) / 2), 3)])
    k['z_min_je_nula'] = bool(abs(lo[2]) <= lim['z_min_tol_mm'])
    k['rozmer_odpovida_mm'] = bool(0.5 * vyska <= dim[2] <= 1.6 * vyska + 12 and dim[0] < 2.5 * vyska and dim[1] < 2.5 * vyska)
    k['ok'] = bool(k['z_min_je_nula'] and k['rozmer_odpovida_mm'])
    K['jednotky_poloha'] = k
    # ---------- sit ----------
    k = {a: b for a, b in topo.items() if not a.startswith('_')}
    k['vrcholu'] = int(len(V))
    k['trojuhelniku'] = int(len(F))
    k['rod'] = (2 * topo['skorepin'] - topo['euler']) // 2 if topo['euler'] % 2 == 0 else None
    cond = dict(uzavrena=topo['okrajove_hrany'] == 0, manifold_hrany=topo['nemanifold_hrany'] == 0, manifold_vrcholy=topo['nemanifold_vrcholy'] == 0,
                konzistentni_orientace=topo['nekonzistentni_hrany'] == 0, jedno_teleso=topo['skorepin'] == 1, kladny_objem=topo['objem'] > 0,
                bez_degenerovanych=(topo['degenerovane_nulova_plocha'] == 0 and topo['opakovany_vrchol_v_plose'] == 0),
                bez_duplicit=topo['duplicitni_plochy'] == 0, bez_prehybu=topo['prehyby_pres_179deg'] == 0)
    # trimesh
    try:
        import trimesh
        tm = trimesh.Trimesh(vertices=V, faces=F, process=False)
        k['trimesh'] = dict(verze=trimesh.__version__, is_watertight=bool(tm.is_watertight), is_winding_consistent=bool(tm.is_winding_consistent),
                            is_volume=bool(tm.is_volume), objem=float(tm.volume), euler=int(tm.euler_number),
                            teles=int(len(tm.split(only_watertight=False))) if len(F) < 3000000 else None)
        cond['trimesh_vodotesna'] = bool(tm.is_watertight and tm.is_winding_consistent and tm.is_volume and (k['trimesh']['teles'] in (1, None)))
    except Exception as e:                  # noqa
        k['trimesh'] = dict(chyba='%s: %s' % (type(e).__name__, e))
        cond['trimesh_vodotesna'] = False
    man = None
    try:
        import manifold3d as m3
        from importlib import metadata as _md
        man = m3.Manifold(m3.Mesh(vert_properties=np.ascontiguousarray(V, np.float32), tri_verts=np.ascontiguousarray(F, np.uint32)))
        st = str(man.status())
        k['manifold3d'] = dict(verze=_md.version('manifold3d'), status=st, trojuhelniku=int(man.num_tri()), objem=float(man.volume()), rod=int(man.genus()),
                               povrch=float(man.surface_area()))
        cond['manifold3d_prijal'] = bool(st in ('No error', 'Error.NoError', 'NoError') and not man.is_empty()
                                         and abs(man.volume() - topo['objem']) <= 1e-4 * abs(topo['objem']) + 1e-6)
        k['manifold3d']['zahozenych_trojuhelniku'] = int(len(F) - man.num_tri())
        if man.is_empty() or st not in ('No error', 'Error.NoError', 'NoError'):
            man = None
    except Exception as e:                  # noqa
        k['manifold3d'] = dict(chyba='%s: %s' % (type(e).__name__, e))
        cond['manifold3d_prijal'] = False
        man = None
    k['podminky'] = cond
    k['ok'] = bool(all(cond.values()))
    K['sit'] = k
    log('sit', k['ok'])
    # ---------- samopruniky ----------
    sp = samopruniky(V, F)
    sp['ok'] = bool(sp['pocet'] == 0 and sp['koplanarni'] == 0 and sp['dotyky'] == 0)
    K['samopruniky'] = sp
    log('samopruniky', sp['pocet'], sp['koplanarni'], sp['dotyky'])
    # ---------- voxely ----------
    if voxel is None:
        vol_bb = float(np.prod(dim + 0.8))
        voxel = max(0.08, math.ceil((vol_bb / max_voxelu) ** (1 / 3) * 100) / 100)
    g = Mrizka(V, F, voxel)
    vvol = float(g.S.sum()) * voxel ** 3
    k = dict(voxel_mm=voxel, mrizka=[int(x) for x in g.n], objem_voxely=round(vvol, 3), objem_sit=round(topo['objem'], 3),
             rozdil_procent=round((vvol / topo['objem'] - 1) * 100, 4) if topo['objem'] else None, ovinuti_max=int(g.W.max()), ovinuti_min=int(g.W.min()),
             neuzavrene_sloupce=g.neuzavrene_sloupce, objem_dvojiteho_prekryti_mm3=round(float((g.W >= 2).sum()) * voxel ** 3, 4),
             objem_zaporneho_ovinuti_mm3=round(float((g.W < 0).sum()) * voxel ** 3, 4))
    # uzavrene dutiny na urovni voxelu (6-sousednost prazdneho prostoru)
    labE, nE = ndi.label(~g.S)
    if nE > 1:
        cntE = np.bincount(labE.ravel())
        vnejsi = labE[0, 0, 0]
        dut = [(int(q), int(cntE[q])) for q in range(1, nE + 1) if q != vnejsi]
        dut.sort(key=lambda t: -t[1])
        k['voxelove_dutiny'] = len(dut)
        k['voxelove_dutiny_objem_mm3'] = round(sum(c for _, c in dut) * voxel ** 3, 4)
        k['voxelove_dutiny_nejvetsi'] = [dict(objem_mm3=round(c * voxel ** 3, 4), stred=[round(float(x), 2) for x in g.o + (np.array(ndi.center_of_mass(labE == q)) + 0.5) * voxel]) for q, c in dut[:5]]
    else:
        k['voxelove_dutiny'] = 0
        k['voxelove_dutiny_objem_mm3'] = 0.0
    del labE
    k['ok'] = bool(g.neuzavrene_sloupce == 0 and k['ovinuti_max'] == 1 and k['ovinuti_min'] == 0 and abs(k['rozdil_procent']) <= lim['objem_voxel_vs_sit_procent'])
    K['objem_voxely'] = k
    log('voxely', g.n, k['ok'])
    # ---------- porovnani s rigem ----------
    R = None
    if rig:
        try:
            R = porovnej_s_rigem(V, F, topo, rig, vyska)
        except Exception as e:      # noqa
            R = None
            K['rig'] = dict(ok=False, chyba='%s: %s' % (type(e).__name__, e))
    if R is not None:
        r = R
        r['neni_zrcadlene'] = bool(r['zbytek_rms_mm'] < 0.6 * r['zrcadlene_rms_mm'])
        r['predek_je_minus_Y'] = bool(r['zbytek_rms_mm'] < 0.6 * r['otocene_o_180_rms_mm'])
        r['meritko_ok'] = bool(abs(r['meritko_odchylka_procent']) <= lim['meritko_tol_procent'])
        r['rotace_ok'] = bool(r['rotace_fit_deg'] <= lim['rotace_tol_deg'])
        r['posun_xy_ok'] = bool(abs(r['posun_fit_mm'][0]) <= 0.1 * meritko and abs(r['posun_fit_mm'][1]) <= 0.1 * meritko)
        r['shoda_ok'] = bool(r['zbytek_p95_mm'] <= 0.6 and r['podil_bodu_do_0_3mm'] >= 0.85)       # hruba shoda tvaru (spravna poza), absolutne v mm
        r['ok'] = bool(r['neni_zrcadlene'] and r['predek_je_minus_Y'] and r['meritko_ok'] and r['rotace_ok'] and r['posun_xy_ok'] and r['shoda_ok'])
        K['rig'] = r
        log('rig', r['ok'])
    elif not rig:
        K['rig'] = dict(ok=None, poznamka='nezadano --rig: meritko vuci skenu, zrcadleni a smer predku nejsou overeny primym porovnanim')
    # ---------- spodek / podstavec ----------
    try:
        sp_ = analyza_spodku(man, V, F, topo, vyska, podstavec, podstavec_tl, nohy, tol_rov=tol_rovinnost) if man is not None else dict(chyba='manifold3d sit neprijal - rezy nelze spocitat')
    except Exception as e:      # noqa
        sp_ = dict(chyba='%s: %s' % (type(e).__name__, e))
        man_spodek_chyba = True
    else:
        man_spodek_chyba = False
    zs = sp_.pop('_profil_z', None)
    pa = sp_.pop('_profil_A', None)
    z_top = sp_.get('_z_top')
    k = dict(sp_)
    if man is None or man_spodek_chyba:
        k['ok'] = False
    else:
        cond = dict(spodek_rovny=(k.get('spodek_rozptyl_z_bez_0_1proc_plochy_mm') is not None and k['spodek_rozptyl_z_bez_0_1proc_plochy_mm'] <= lim['rovinnost_spodku_mm']),
                    dosedaci_plocha=k['dosedaci_plocha_mm2'] > 1.0 * meritko ** 2)
        if podstavec:
            cond['deska_nalezena'] = bool(k['deska_nalezena'])
            if k['deska_nalezena']:
                cond['deska_jeden_obrys_bez_der'] = bool(k['deska_obrys_casti'] == 1 and k['deska_pocet_der'] == 0)
                cond['deska_konvexni'] = bool(k['deska_konvexnost'] >= 0.98)
                cond['chodidla_srostla'] = bool(k['chodidel_srostlych_s_deskou'] >= (nohy if nohy else 1))
                cond['chodidla_nepresahuji'] = bool(k['presah_chodidel_pres_desku_mm2'] <= 0.05 * meritko ** 2)
                cond['dosedaci_plocha_vetsina_pudorysu'] = bool(k['dosedaci_podil_pudorysu'] >= 0.85)
                cond['stoji'] = bool(k.get('stabilita_rezerva_mm', -1) > 0)
                if podstavec_tl is not None:
                    k['deska_tloustka_pozadovana_mm'] = podstavec_tl
                    k['deska_tloustka_odchylka_mm'] = round(k['deska_tloustka_mm'] - podstavec_tl, 4)
                    cond['deska_tloustka'] = bool(abs(k['deska_tloustka_mm'] - podstavec_tl) <= 0.25)
        else:
            k['stoji_bez_podstavce'] = bool(k.get('stabilita_rezerva_mm', -1) > 0)
        k['podminky'] = cond
        k['ok'] = bool(all(cond.values()))
        if pa is not None and len(pa):
            # nejslabsi vodorovna vrstva nad deskou (mimo ocko)
            z0 = (z_top + 0.3 * meritko) if z_top is not None else (0.3 * meritko)
            mm_ = (zs >= z0) & (zs <= lo[2] + 0.97 * (vyska - rez + (z_top or 0)))
            if mm_.any():
                q = int(np.argmin(np.where(mm_, pa, np.inf)))
                k['nejslabsi_vrstva'] = dict(z=round(float(zs[q]), 2), plocha_mm2=round(float(pa[q]), 3))
    K['podstavec' if podstavec else 'spodek'] = k
    if man is not None:
        try:
            sz = (z_top - zapusteni_podstavce) if (podstavec and z_top is not None) else float(lo[2])
            t1 = _teziste_prurezu(man.slice(float(max(sz, (z_top or sz)) + 0.012 * vyska)))
            t2 = _teziste_prurezu(man.slice(float(sz + 0.065 * vyska)))
            if t1 and t2:
                dy = t2[2] - t1[2]
                K['jednotky_poloha']['posun_kotniku_vuci_chodidlum_v_Y_mm'] = round(dy, 3)
                K['jednotky_poloha']['predek_je_minus_Y_odhad'] = bool(dy > 0.002 * vyska)      # spicky bot pred kotniky -> predek je -Y (jen odhad pro stojici postavu)
        except Exception:      # noqa
            pass
    log('spodek', k.get('ok'))
    # ---------- ocko ----------
    oc = None
    if ocko:
        if not ocko_dira:
            K['ocko'] = dict(ok=False, chyba='chybi --ocko-dira')
        else:
            try:
                oc = najdi_ocko(g, V, F, ocko_dira, ocko_tl, man=man, zapusteni=zapusteni)
            except Exception as e:      # noqa
                import traceback
                oc = dict(nalezeno=False, duvod='chyba mereni: %s: %s' % (type(e).__name__, e), traceback=traceback.format_exc()[-600:])
            k = dict(oc)
            k['pozadovana_dira_mm'] = ocko_dira
            if not oc.get('nalezeno'):
                k['ok'] = False
            else:
                c = oc['_c']
                a = oc['_a']
                # volny pruchod v ose pred a za ockem
                tt = paprsky(g, np.array([c, c]), np.array([[a], [-a]]), 12.0)
                k['volno_v_ose_mm'] = [None if not np.isfinite(float(x)) else round(float(x), 2) for x in tt[:, 0]]
                volno = [12.0 if v is None else v for v in k['volno_v_ose_mm']]
                tlm = k.get('tloustka_radialni_median') or (ocko_tl or 2.2)
                cond = dict(svetlost=bool(k.get('svetlost_mm') is not None and ocko_dira - tol_dira <= k['svetlost_mm'] <= ocko_dira + 0.5),
                            otvor_volny=bool(k.get('zakryty_podil', 1) <= 0.02),
                            okoli_volne=bool(k.get('svetlost_sirsi_okoli_mm') is not None and k['svetlost_sirsi_okoli_mm'] >= ocko_dira - 1.0),
                            pruchod_v_ose=bool(min(volno) >= tlm / 2 + 1.5),
                            tloustka=bool(k.get('tloustka_radialni_min') is not None and k['tloustka_radialni_min'] >= ((ocko_tl - 0.3) if ocko_tl else 1.2)
                                          and k.get('tloustka_osova_min', 0) >= ((ocko_tl - 0.3) if ocko_tl else 1.2)),
                            spojeni=bool(k.get('prurez_spojeni_min_mm2') is not None and k['prurez_spojeni_min_mm2'] >= min_prurez
                                         and k.get('prurez_ramen_ocka_min_mm2', 0) >= min_prurez))
                if ocko_tl:
                    k['pozadovana_tloustka_mm'] = ocko_tl
                if R is not None and 'mixamorig:Head' in R['_bones']:
                    Mh = np.array(R['_bones']['mixamorig:Head']['M'])
                    Ms = R['_M']
                    kk = R['_k']
                    A3 = Ms[:3, :3]
                    s_ = np.cbrt(np.linalg.det(A3))
                    Rr = A3 / s_
                    o_h = A3 @ (Mh[:3, 3] * kk) + Ms[:3, 3]
                    y_h = Rr @ Mh[:3, 1]
                    z_h = Rr @ Mh[:3, 2]
                    x_h = Rr @ Mh[:3, 0]
                    y_h /= np.linalg.norm(y_h)
                    z_h /= np.linalg.norm(z_h)
                    x_h /= np.linalg.norm(x_h)
                    dv = c - o_h
                    k['uhel_osy_ocka_od_predozadni_osy_hlavy_deg'] = round(math.degrees(math.acos(min(1.0, abs(float(a @ z_h))))), 3)
                    k['uhel_roviny_ocka_od_celni_roviny_hlavy_deg'] = k['uhel_osy_ocka_od_predozadni_osy_hlavy_deg']
                    k['vzdalenost_stredu_od_osy_hlavy_mm'] = round(float(np.linalg.norm(dv - (dv @ y_h) * y_h)), 3)
                    k['vyska_stredu_nad_pocatkem_kosti_hlavy_mm'] = round(float(dv @ y_h), 3)
                    k['osa_hlavy'] = [round(float(x), 4) for x in y_h]
                    k['uhel_osy_hlavy_od_svisle_deg'] = round(math.degrees(math.acos(max(-1.0, min(1.0, float(y_h[2]))))), 2)
                    cond['rovina_ocka_rovnobezna_s_celni_rovinou_hlavy'] = bool(k['uhel_osy_ocka_od_predozadni_osy_hlavy_deg'] <= 2.0)
                    # sedi ocko na hlave? temeno = nejvyssi bod HLAVY skenu (vrcholy s prevazujici vahou kosti Head) do 3 mm od osy hlavy
                    hidx = [i_ for i_, n_ in enumerate(R['_names']) if n_.endswith(':Head') or n_ == 'Head']
                    hm = np.isin(R['_dom'], hidx)
                    if hm.any():
                        dvh = R['_Pall'][hm] - o_h
                        axh = dvh @ y_h
                        radh = np.linalg.norm(dvh - axh[:, None] * y_h, axis=1)
                        nr = radh <= 3.0
                        if nr.any():
                            rho_m_ = (k.get('prumer_hrdla_mm') or ocko_dira) / 2.0
                            gap_ = float(dv @ y_h) - rho_m_ - float(axh[nr].max())
                            k['mezera_spodek_otvoru_nad_temenem_mm'] = round(gap_, 3)
                            cond['ocko_sedi_na_hlave'] = bool(-0.5 <= gap_ <= 1.0)
                    cond['stred_na_ose_hlavy'] = bool(k['vzdalenost_stredu_od_osy_hlavy_mm'] <= 0.15)
                k['podminky'] = cond
                k['ok'] = bool(all(cond.values()))
            K['ocko'] = k
        log('ocko', K['ocko'].get('ok'))
    # ---------- vyska postavy ----------
    k = dict(pozadovana_vyska_mm=vyska, rez_podlahy_mm=rez, celkova_vyska_stl_mm=round(float(dim[2]), 4))
    sole_z = float(lo[2])
    if podstavec and z_top is not None:
        sole_z = z_top - zapusteni_podstavce
        k['rovina_podrazek_z'] = round(sole_z, 4)
    if oc is not None and oc.get('nalezeno'):
        rho_m = (oc.get('prumer_hrdla_mm') or ocko_dira) / 2.0
        top_pt = oc['_c'] + oc['_down'] * 0 + np.array([0, 0, -1.0]) * (rho_m + zapusteni)
        head_top = float(top_pt[2])
        k['temeno_z_odhad'] = round(head_top, 4)
        k['zpusob'] = 'spodek otvoru ocka minus zapusteni'
    else:
        head_top = float(hi[2])
        k['temeno_z_odhad'] = round(head_top, 4)
        k['zpusob'] = 'nejvyssi bod modelu'
    H = head_top - sole_z + rez
    k['vyska_postavy_odhad_mm'] = round(H, 4)
    k['odchylka_mm'] = round(H - vyska, 4)
    if R is not None:
        k['ok'] = bool(R['meritko_ok'])
        k['poznamka'] = 'rozhoduje meritko z porovnani se skenem (kontrola rig); odhad z geometrie je jen informativni'
    elif vyska_kontrola:
        k['ok'] = bool(abs(H - vyska) <= tol_vyska)
        k['poznamka'] = 'plati pro pozu se vzprimenou hlavou jako nejvyssim bodem; jinak pouzijte --rig nebo --vyska-kontrola 0'
    else:
        k['ok'] = None
    K['vyska'] = k
    # ---------- tloustka ----------
    if tloustka:
        prum = sorted(set([0.4, 0.6, 0.8, 1.0, 1.2, float(min_stena), float(kriticka_stena)]))
        try:
            tlr = lokalni_tloustka(g, V, F, prumery=prum, min_stena=min_stena)
        except Exception as e:      # noqa
            tlr = None
            K['tloustka'] = dict(ok=False, chyba='%s: %s' % (type(e).__name__, e))
    if tloustka and tlr is not None:
        vsechny = tlr.pop('oblasti_vsechny', [])
        for o in tlr.get('oblasti', []):
            o['cast_tela'] = cesky_nazev(cast_tela(R, o['stred'])) if R is not None else None
            o['vyska_podil'] = round((o['stred'][2] - lo[2]) / dim[2], 3)
        for d_, kr in tlr.get('krcky', {}).items():
            for p in kr['vyznamne']:
                p['cast_tela'] = cesky_nazev(cast_tela(R, p['stred'])) if R is not None else None
        krit_vse = [o for o in vsechny if o['tloustka_pod_mm'] <= kriticka_stena + 1e-6]
        krit = [o for o in krit_vse if o['objem_mm3'] > tolerovat_tenke]
        tlr['pocet_oblasti_pod_kritickou_stenou_vcetne_tolerovanych'] = len(krit_vse)
        tlr['tolerovany_objem_jedne_oblasti_mm3'] = tolerovat_tenke
        tlr['pocet_oblasti_pod_kritickou_stenou'] = len(krit)
        tlr['objem_pod_kritickou_stenou_mm3'] = round(float(sum(o['objem_mm3'] for o in krit)), 4)
        kk_ = tlr['krcky'].get('%.2f' % min_stena, dict(vyznamne=[]))
        velke = [p for p in kk_['vyznamne'] if p['objem_jadra_mm3'] >= 0.5 * meritko ** 3]
        tlr['casti_drzici_jen_pres_krcek_pod_min_stenou'] = len(velke)
        tlr.pop('_Din', None) if R is None else None
        tlr['ok'] = bool(len(krit) == 0 and len(velke) == 0)
        tlr['poznamka'] = 'tloustka < d = oblast, kam se nevejde koule o prumeru d; presnost +- 1 voxel'
        Din_ = tlr.pop('_Din', None)
        if R is not None and Din_ is not None:
            try:
                tlr['koncetiny'] = tloustka_koncetin(g, Din_, R, ruce_meritko)
            except Exception as e:      # noqa
                tlr['koncetiny'] = dict(chyba='%s: %s' % (type(e).__name__, e))
        del Din_
        K['tloustka'] = tlr
        log('tloustka', tlr['ok'])
        try:
            ost = ostruvky(g, z_od=(z_top if z_top is not None else lo[2]) + 0.3)
            for o in ost:
                o['cast_tela'] = cesky_nazev(cast_tela(R, [o['x'], o['y'], o['z']])) if R is not None else None
            K['podpery'] = dict(ok=None, pocet_mist_zacinajicich_ve_vzduchu=len(ost), mista=sorted(ost, key=lambda t: t['z'])[:20],
                                poznamka='informativni: mista, kde vrstva zacina bez opory pod sebou (pri tisku nastojato potrebuji podpery)')
        except Exception as e:      # noqa
            K['podpery'] = dict(ok=None, chyba=str(e))
    upo = []
    oc_k = K.get('ocko') or {}
    for kl, txt in (('volno_vne_prstence_min_mm', 'vne ocka (v jeho rovine)'), ('volno_po_stranach_prstence_min_mm', 'po stranach ocka (ve smeru osy)')):
        if oc_k.get(kl) is not None and oc_k[kl] < 3.0:
            upo.append('malo mista pro krouzek %s: jen %.2f mm k dalsi casti modelu' % (txt, oc_k[kl]))
    pk = K.get('podstavec') or K.get('spodek') or {}
    if pk.get('uhel_prevrzeni_deg') is not None and pk['uhel_prevrzeni_deg'] < 15.0:
        upo.append('mala stabilita: model se prevrati pri naklonu o %.1f stupne (teziste %.1f mm vysoko, rezerva %.2f mm)' % (pk['uhel_prevrzeni_deg'], pk.get('teziste_vyska_mm', 0), pk.get('stabilita_rezerva_mm', 0)))
    if pk.get('stabilita_rezerva_mm') is not None and pk['stabilita_rezerva_mm'] <= 0:
        upo.append('model nestoji: prumet teziste lezi %.2f mm mimo dosedaci plochu' % (-pk['stabilita_rezerva_mm']))
    if pk.get('deska_tloustka_odchylka_mm') is not None and abs(pk['deska_tloustka_odchylka_mm']) > 0.05:
        upo.append('deska podstavce ma tloustku %.3f mm misto pozadovanych %.3f mm' % (pk['deska_tloustka_mm'], pk['deska_tloustka_pozadovana_mm']))
    if K['jednotky_poloha'].get('predek_je_minus_Y_odhad') is False and not rig:
        upo.append('odhad orientace: spicky bot nemiri do -Y (model je mozna otoceny, nebo nejde o stojici postavu); overte s --rig')
    tk = K.get('tloustka') or {}
    if tk.get('pocet_oblasti_pod_min_stenou'):
        upo.append('%d oblasti tencich nez %.2f mm (celkem %.2f mm3) - viz kontroly.tloustka.oblasti' % (tk['pocet_oblasti_pod_min_stenou'], min_stena, tk['objem_pod_min_stenou_mm3']))
    selhalo = [n for n, v in K.items() if v.get('ok') is False]
    neovereno = [n for n, v in K.items() if v.get('ok') is None]
    out = dict(soubor=os.path.abspath(path), verze_skriptu=VERZE,
               parametry=dict(vyska=vyska, ocko=bool(ocko), ocko_dira=ocko_dira, ocko_tl=ocko_tl, podstavec=bool(podstavec), podstavec_tl=podstavec_tl, rez=rez,
                              zapusteni=zapusteni, rig=rig, voxel=voxel),
               limity=lim, verdikt='OK' if not selhalo else 'CHYBA', selhalo=selhalo, neovereno=neovereno, upozorneni=upo, kontroly=_cisti(K), cas_s=round(time.time() - T0, 1))
    return out


def main():
    ap = argparse.ArgumentParser(description='Nezavisle overeni tiskoveho STL (klicenka / figurka).')
    ap.add_argument('stl', nargs='?')
    ap.add_argument('--vyska', type=float, help='pozadovana vyska postavy v mm (podrazka - temeno v klidove poze)')
    ap.add_argument('--ocko', type=int, choices=[0, 1], default=0)
    ap.add_argument('--ocko-dira', type=float, default=None, help='vnitrni prumer ocka v mm')
    ap.add_argument('--ocko-tl', type=float, default=None, help='tloustka materialu ocka v mm (volitelne)')
    ap.add_argument('--podstavec', type=int, choices=[0, 1], default=0)
    ap.add_argument('--podstavec-tl', type=float, default=None, help='pozadovana tloustka podstavce v mm (volitelne)')
    ap.add_argument('--rez', type=float, default=0.25, help='rez podlahy v mm (vychozi 0.25)')
    ap.add_argument('--zapusteni', type=float, default=0.3, help='mezera mezi spodkem diry a temenem (vychozi 0.3)')
    ap.add_argument('--rig', default=None, help='napozovany sken z Blenderu (.npz, viz export_rig.py) pro kontrolu meritka/zrcadleni')
    ap.add_argument('--ruce-meritko', type=float, default=None, help='zvetseni rukou pouzite pri tisku (jen pro vypis tloustky prstu s --rig; jinak se odhadne)')
    ap.add_argument('--voxel', type=float, default=None, help='velikost voxelu v mm (vychozi automaticky podle velikosti, min 0.08)')
    ap.add_argument('--max-voxelu', type=float, default=45e6)
    ap.add_argument('--min-stena', type=float, default=0.8)
    ap.add_argument('--kriticka-stena', type=float, default=0.4)
    ap.add_argument('--tolerovat-tenke-mm3', type=float, default=0.0,
                    help='oblasti tenci nez --kriticka-stena s objemem do teto hodnoty jen vypsat, verdikt kvuli nim nezhorsit (vychozi 0 = prisne)')
    ap.add_argument('--tol-vyska', type=float, default=None)
    ap.add_argument('--tol-dira', type=float, default=0.25)
    ap.add_argument('--vyska-kontrola', type=int, choices=[0, 1], default=1)
    ap.add_argument('--nohy', type=int, default=None, help='ocekavany pocet chodidel srostlych s podstavcem')
    ap.add_argument('--min-prurez', type=float, default=5.0)
    ap.add_argument('--tol-rovinnost', type=float, default=0.03, help='povoleny rozptyl Z spodni plochy v mm (vychozi 0.03)')
    ap.add_argument('--bez-tloustky', action='store_true')
    ap.add_argument('--json', default=None, help='zapsat vysledek take do souboru')
    ap.add_argument('--hlasite', action='store_true')
    ap.add_argument('--selftest', action='store_true')
    a = ap.parse_args()
    if a.selftest:
        sys.exit(selftest())
    if not a.stl or a.vyska is None:
        ap.error('zadejte STL a --vyska')
    try:
        res = over(a.stl, a.vyska, a.ocko, a.ocko_dira, a.podstavec, ocko_tl=a.ocko_tl, podstavec_tl=a.podstavec_tl, rez=a.rez, zapusteni=a.zapusteni,
                   rig=a.rig, voxel=a.voxel, max_voxelu=a.max_voxelu, min_stena=a.min_stena, kriticka_stena=a.kriticka_stena, tol_vyska=a.tol_vyska,
                   tol_dira=a.tol_dira, vyska_kontrola=bool(a.vyska_kontrola), nohy=a.nohy, min_prurez=a.min_prurez, tloustka=not a.bez_tloustky,
                   ticho=not a.hlasite, tol_rovinnost=a.tol_rovinnost, ruce_meritko=a.ruce_meritko, tolerovat_tenke=a.tolerovat_tenke_mm3)
    except Exception as e:          # noqa
        import traceback
        res = dict(soubor=a.stl, verdikt='CHYBA', selhalo=['skript'], chyba='%s: %s' % (type(e).__name__, e), traceback=traceback.format_exc())
    txt = json.dumps(res, indent=1, ensure_ascii=False)
    if a.json:
        with open(a.json, 'w') as f:
            f.write(txt)
    print(txt)
    sys.exit(0 if res.get('verdikt') == 'OK' else 1)


def selftest():
    """Overi skript na synteticky vytvorenych telesech se znamymi rozmery (a na zamerne vadnych)."""
    import tempfile
    import manifold3d as m3
    import trimesh

    def uloz(man_or_VF, path):
        if isinstance(man_or_VF, tuple):
            V, F = man_or_VF
        else:
            me = man_or_VF.to_mesh()
            V = np.asarray(me.vert_properties[:, :3], np.float64)
            F = np.asarray(me.tri_verts, np.int64)
        trimesh.Trimesh(V, F, process=False).export(path)
        return V, F

    def postava(dira=4.0, tl=2.2, ptl=1.55, loop=True, base=True):
        r = tl / 2
        Rr = dira / 2 + r
        z0 = (ptl - 0.15) if base else 0.0
        m = m3.Manifold.sphere(3.0, 96).translate([0, 0, z0 + 59.75 - 3.0])
        m += m3.Manifold.cylinder(53.0, 2.0, 2.0, 64).translate([0, 0, z0 + 1.0])
        for sx in (-3.0, 3.0):
            m += m3.Manifold.cube([3.0, 7.0, 2.0], True).translate([sx, -1.0, z0 + 1.0])
            m += m3.Manifold.cylinder(6.0, 1.3, 1.3, 32).rotate([0, 90 if sx < 0 else -90, 0]).translate([sx * 1.1, 0, z0 + 2.0]).translate([sx * 0.0, 0, 0])
        if loop:
            m += m3.Manifold.revolve(m3.CrossSection.circle(r, 48).translate([Rr, 0]), 128).rotate([90, 0, 0]).translate([0, 0, z0 + 59.75 + 0.3 + dira / 2])
        if base:
            m += m3.Manifold.cube([14.0, 11.0, ptl], True).translate([0, -1.0, ptl / 2])
        return m

    vysl = []
    tmp = tempfile.mkdtemp(prefix='overit_selftest_')

    def kontrola(jmeno, podm, detail=''):
        vysl.append((jmeno, bool(podm), detail))

    # 1) spravna klicenka
    p = os.path.join(tmp, 'ok_klicenka.stl')
    uloz(postava(), p)
    r = over(p, 60.0, 1, 4.0, 1, ocko_tl=2.2, podstavec_tl=1.4, voxel=0.1)
    kk = r['kontroly']
    kontrola('spravna klicenka: verdikt OK', r['verdikt'] == 'OK', str(r['selhalo']))
    kontrola('svetlost ocka 4.0 +-0.02', abs(kk['ocko'].get('svetlost_mm', 0) - 4.0) <= 0.02, str(kk['ocko'].get('svetlost_mm')))
    kontrola('tloustka ocka 2.2 +-0.03', abs(kk['ocko'].get('tloustka_radialni_median', 0) - 2.2) <= 0.03 and abs(kk['ocko'].get('tloustka_osova_median', 0) - 2.2) <= 0.03,
             '%s / %s' % (kk['ocko'].get('tloustka_radialni_median'), kk['ocko'].get('tloustka_osova_median')))
    kontrola('prurez ramen ocka 2*pi*1.1^2 = 7.60 +-0.1', abs(kk['ocko'].get('prurez_ramen_ocka_min_mm2', 0) - 7.603) <= 0.1, str(kk['ocko'].get('prurez_ramen_ocka_min_mm2')))
    kontrola('tloustka desky 1.55 +-0.005', abs(kk['podstavec'].get('deska_tloustka_mm', 0) - 1.55) <= 0.005, str(kk['podstavec'].get('deska_tloustka_mm')))
    kontrola('dve chodidla srostla', kk['podstavec'].get('chodidel_srostlych_s_deskou') == 2, str(kk['podstavec'].get('chodidel_srostlych_s_deskou')))
    kontrola('vyska 60 +-0.05', abs(kk['vyska']['vyska_postavy_odhad_mm'] - 60.0) <= 0.05, str(kk['vyska']['vyska_postavy_odhad_mm']))
    kontrola('objem voxely vs sit < 0.5 %', abs(kk['objem_voxely']['rozdil_procent']) < 0.5, str(kk['objem_voxely']['rozdil_procent']))
    # 2) ocko s dirou 3.4 misto 4.0 -> musi selhat ocko
    p = os.path.join(tmp, 'mala_dira.stl')
    uloz(postava(dira=3.4), p)
    r = over(p, 60.0, 1, 4.0, 1, ocko_tl=2.2, voxel=0.1, tloustka=False)
    kontrola('mala dira (3.4 misto 4.0) -> CHYBA ocko', 'ocko' in r['selhalo'], '%s svetlost %s' % (r['selhalo'], r['kontroly']['ocko'].get('svetlost_mm')))
    # 3) bez ocka, ale pozadovano -> selhat
    p = os.path.join(tmp, 'bez_ocka.stl')
    uloz(postava(loop=False), p)
    r = over(p, 60.0, 1, 4.0, 1, voxel=0.1, tloustka=False)
    kontrola('chybejici ocko -> CHYBA ocko', 'ocko' in r['selhalo'], str(r['selhalo']))
    # 4) zaslepene ocko (zatka v otvoru)
    p = os.path.join(tmp, 'zatka.stl')
    uloz(postava() + m3.Manifold.cylinder(1.0, 1.2, 1.2, 32).rotate([90, 0, 0]).translate([0.5, 0.5, 1.40 + 59.75 + 0.3 + 2.0 - 0.9]), p)
    r = over(p, 60.0, 1, 4.0, 1, voxel=0.1, tloustka=False)
    kontrola('castecne zaslepene ocko -> CHYBA ocko', 'ocko' in r['selhalo'], '%s svetlost %s' % (r['selhalo'], r['kontroly']['ocko'].get('svetlost_mm')))
    # 5) spatne meritko (model v metrech / 2x vetsi)
    V, F = uloz(postava(), os.path.join(tmp, 'x.stl'))
    p = os.path.join(tmp, 'metry.stl')
    uloz((V * 0.001, F), p)
    r = over(p, 60.0, 1, 4.0, 1, voxel=None, tloustka=False)
    kontrola('model v metrech -> CHYBA', r['verdikt'] == 'CHYBA', str(r['selhalo']))
    p = os.path.join(tmp, 'vetsi.stl')
    uloz((V * 1.05, F), p)
    r = over(p, 60.0, 1, 4.0, 1, voxel=0.1, tloustka=False)
    kontrola('model o 5 % vetsi -> CHYBA vyska', 'vyska' in r['selhalo'], '%s %s' % (r['selhalo'], r['kontroly']['vyska'].get('vyska_postavy_odhad_mm')))
    # 6) posunuty v Z
    p = os.path.join(tmp, 'posun.stl')
    uloz((V + np.array([0, 0, 0.5]), F), p)
    r = over(p, 60.0, 1, 4.0, 1, voxel=0.1, tloustka=False)
    kontrola('z_min != 0 -> CHYBA jednotky_poloha', 'jednotky_poloha' in r['selhalo'], str(r['selhalo']))
    # 7) dira v siti
    p = os.path.join(tmp, 'dira.stl')
    uloz((V, F[:-3]), p)
    r = over(p, 60.0, 1, 4.0, 1, voxel=0.1, tloustka=False)
    kontrola('chybejici trojuhelniky -> CHYBA sit', 'sit' in r['selhalo'], str(r['selhalo']))
    # 8) obracene normaly
    p = os.path.join(tmp, 'naruby.stl')
    uloz((V, F[:, ::-1]), p)
    r = over(p, 60.0, 1, 4.0, 1, voxel=0.1, tloustka=False)
    kontrola('obracena orientace -> CHYBA sit', 'sit' in r['selhalo'], str(r['selhalo']))
    # 9) samoprunik: dve telesa pres sebe bez sjednoceni
    a_ = postava().to_mesh()
    b_ = m3.Manifold.sphere(2.5, 48).translate([3.5, 0, 30.0]).to_mesh()
    Va = np.asarray(a_.vert_properties[:, :3], float)
    Fa = np.asarray(a_.tri_verts, np.int64)
    Vb = np.asarray(b_.vert_properties[:, :3], float)
    Fb = np.asarray(b_.tri_verts, np.int64)
    p = os.path.join(tmp, 'samoprunik.stl')
    uloz((np.concatenate([Va, Vb]), np.concatenate([Fa, Fb + len(Va)])), p)
    r = over(p, 60.0, 1, 4.0, 1, voxel=0.1, tloustka=False)
    kontrola('pronikajici se skorepiny -> CHYBA samopruniky', 'samopruniky' in r['selhalo'] and 'sit' in r['selhalo'], '%s pocet %s' % (r['selhalo'], r['kontroly']['samopruniky']['pocet']))
    # 10) vnitrni dutina
    p = os.path.join(tmp, 'dutina.stl')
    uloz(postava() - m3.Manifold.sphere(1.0, 32).translate([0, 0, 30.0]), p)
    r = over(p, 60.0, 1, 4.0, 1, voxel=0.1, tloustka=False)
    kontrola('vnitrni dutina -> CHYBA sit (2 skorepiny)', 'sit' in r['selhalo'] and r['kontroly']['objem_voxely']['voxelove_dutiny'] >= 1, str(r['selhalo']))
    # 11) tenka stena 0.3 mm (kridlo) -> CHYBA tloustka
    p = os.path.join(tmp, 'tenke.stl')
    uloz(postava() + m3.Manifold.cube([6.0, 0.3, 6.0], True).translate([4.5, 0, 30.0]), p)
    r = over(p, 60.0, 1, 4.0, 1, voxel=0.08)
    kontrola('kridlo tloustky 0.3 mm -> CHYBA tloustka', 'tloustka' in r['selhalo'], '%s oblasti %s' % (r['selhalo'], r['kontroly'].get('tloustka', {}).get('pocet_oblasti_pod_kritickou_stenou')))
    p = os.path.join(tmp, 'tluste.stl')
    uloz(postava() + m3.Manifold.cube([6.0, 1.0, 6.0], True).translate([4.5, 0, 30.0]), p)
    r = over(p, 60.0, 1, 4.0, 1, voxel=0.08)
    kontrola('kridlo tloustky 1.0 mm -> tloustka OK', 'tloustka' not in r['selhalo'], '%s' % (r['selhalo'],))
    # 12) nohy nad deskou (mezera) - deska je samostatne teleso
    mm_ = postava(base=False).translate([0, 0, 1.55 + 0.4]) + m3.Manifold.cube([14.0, 11.0, 1.55], True).translate([0, -1.0, 0.775])
    p = os.path.join(tmp, 'vznasi_se.stl')
    uloz(mm_, p)
    r = over(p, 60.0, 1, 4.0, 1, voxel=0.1, tloustka=False)
    kontrola('postava nad deskou (nesrostla) -> CHYBA', r['verdikt'] == 'CHYBA' and ('sit' in r['selhalo'] or 'podstavec' in r['selhalo']), str(r['selhalo']))
    # 13) figurka bez ocka
    p = os.path.join(tmp, 'figurka.stl')
    uloz(postava(loop=False), p)
    r = over(p, 60.0, 0, None, 1, podstavec_tl=1.4, voxel=0.1, tloustka=False)
    kontrola('figurka bez ocka: OK', r['verdikt'] == 'OK', str(r['selhalo']))
    ok = all(v for _, v, _ in vysl)
    print(json.dumps(dict(selftest='OK' if ok else 'CHYBA', testy=[dict(test=n, ok=v, detail=d) for n, v, d in vysl]), indent=1, ensure_ascii=False))
    return 0 if ok else 1


if __name__ == '__main__':
    main()
