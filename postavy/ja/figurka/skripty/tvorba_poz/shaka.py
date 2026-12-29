"""Simon - SHAKA obema rukama (gesto "hang loose" / emoji 🤙🤙), RUCE U PASU: lokty volne pokrcene, ruce ve vysce lemu
mikiny kousek pred boky, hrbety rukou dopredu, palce k sobe, malicky ven a dolu, prostredni tri prsty sevrene.
Svet: +X = jeho leva, -Y = dopredu, +Z = nahoru. Delky v cm, uhly ve stupnich.

Vysledek je v ../../pozy/shaka.json. Hodnoty jdou pri ladeni prepsat promennymi prostredi (napr. SH_WL=22,-16.5,-27.5).
Prvni verze mela ruce zvednute u ramen a pusobila, jako by se vzdaval; Simon ji chtel s rukama u pasu.
Poza pouziva i meritka a male posuny nekterych kosti prstu (opravuji vady skenu: tenke prsty, zakrnely levy malik).
"""
import os, sys, math
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mathutils import Vector
from pozlib import *
E = lambda k, d: tuple(float(x) for x in os.environ[k].split(',')) if os.environ.get(k) else d

WRIST = {'Left': E('SH_WL', (22.0, -16.5, -27.5)), 'Right': E('SH_WR', (22.0, -16.5, -26.0))}   # klouby rukou vuci Spine2; prava o kousek vys, at to neni jako podle pravitka
UA_OUT = E('SH_UA', (22.0,))[0]            # nadlokti: odklon od svisle do strany
LOKET = E('SH_LOKET', (-0.04,))[0]         # loket o kousek pred ramenem, jinak se mackne latka v podpazi
ZKRUT = E('SH_ZK', (0.0,))[0]              # jaka cast natoceni predlokti se udela zkrutem nadlokti (viz pozlib.arm_ik)
M_L = E('SH_ML', (-0.10, 0.62, 0.78)); M_R = E('SH_MR', M_L)      # osa ruky: (ven, dopredu, dolu)
YAW = E('SH_YAW', (15.0,))[0]                                      # hrbet ruky miri dopredu a o tolik stupnu ven
SPLIT = E('SH_SPLIT', (0.5,))[0]           # jak se natoceni ruky deli mezi predlokti a zapesti
SPINE = E('SH_SP', (-1.5,))[0]
HEAD = E('SH_HEAD', (-2.0, 5.0, 4.0))
SHOULDER = E('SH_SH', (0.0, 1.0))

# prsty: ukazovak, prostrednik a prstenik sevrene do dlane, malik a palec natazene
FDIR = (6.0, -2.0, -10.0); CURL = E('SH_CURL', (88.0, 95.0, 70.0)); CONV = (8.0, 3.0, -5.0); FSCALE = 1.10
BASE = {'Left': (-0.3, 0.0, 0.4), 'Right': (-0.3, 0.0, 0.3)}
PINKY_DIR = E('SH_PDIR', (-38.0,))[0]      # malik odtazeny od prsteniku (v rovine dlane, zaporne = od palce)
PINKY_CURL = E('SH_PCURL', (4.0, 6.0, 4.0))
PINKY_SCALE = {'Left': (1.3, 1.5, 1.3), 'Right': (1.25, 1.05, 1.25)}
THUMB_BACK = (0.0, -8.0, -8.0); THUMB_UPANG = E('SH_TUP', (25.0,))[0]      # palec: o kolik stupnu od kolmice k ose ruky
THUMB_SCALE = {'LeftHandThumb2': (1.2, 1.0, 1.2), 'RightHandThumb2': (1.15, 1.0, 1.15), 'LeftHandThumb3': (1.04, 0.9, 1.04), 'RightHandThumb3': (1.2, 0.6, 1.2)}


def prsty(P, side, s):
    """Ukazovak, prostrednik a prstenik sevrene do dlane; malik natazeny a odtazeny (levy i prodlouzeny, ve skenu je zakrnely)."""
    for f in FINGERS[:3]: P.scale(side + 'Hand' + f + '1', FSCALE)
    m, r = hand_frame(P, side); npal = m.cross(r) * s
    for f, dr in zip(FINGERS[:3], BASE[side]):
        if abs(dr) > 1e-6:
            pb = P.b(side + 'Hand' + f + '1'); P.update()
            M = pb.matrix.copy(); M.translation = M.translation + r * dr / 100.0; pb.matrix = M; P.update()
    for f, tgt in zip(FINGERS[:3], FDIR):
        d = P.dir(side + 'Hand' + f + '1')
        rho = math.degrees(math.atan2(d.dot(r), d.dot(m))); oop = math.degrees(math.asin(max(-1.0, min(1.0, d.dot(npal)))))
        P.spread(side, f, tgt - rho); P.curl(side, f, (CURL[0] - oop, CURL[1], CURL[2]))
    m, r = hand_frame(P, side)
    for f, c in zip(FINGERS[:3], CONV):
        if c: P.rot(side + 'Hand' + f + '1', m, c * s)
    b = P.b(side + 'HandPinky1'); b.scale = PINKY_SCALE[side]; P.update()
    m, r = hand_frame(P, side); d = P.dir(side + 'HandPinky1')
    rho = math.degrees(math.atan2(d.dot(r), d.dot(m))); oop = math.degrees(math.asin(max(-1.0, min(1.0, d.dot(npal)))))
    P.spread(side, 'Pinky', PINKY_DIR - rho); P.curl(side, 'Pinky', (PINKY_CURL[0] - oop, PINKY_CURL[1], PINKY_CURL[2]))


def palec(P, side):
    """Palec natazeny do strany, v rovine dlane."""
    P.thumb(side, flex=THUMB_BACK)
    for bn, sc in THUMB_SCALE.items():
        if bn.startswith(side):
            b = P.b(bn); b.scale = tuple(x * y for x, y in zip(b.scale, sc))
    P.update(); m, r = hand_frame(P, side); a = math.radians(THUMB_UPANG)
    thumb_to(P, side, r * math.cos(a) + m * math.sin(a))


def pose(P):
    P.rot('Spine1', 'X', SPINE); P.rot('Spine2', 'X', SPINE)
    if HEAD[2]: P.rot('Head', 'Z', HEAD[2])
    P.rot('Head', 'Y', HEAD[1]); P.rot('Head', 'X', HEAD[0])
    for side, s in SIDES:
        P.rot(side + 'Shoulder', 'Y', SHOULDER[0] * s); P.rot(side + 'Shoulder', 'Z', -SHOULDER[1] * s)
    C = P.head('Spine2')
    for side, s in SIDES:
        w = WRIST[side]
        arm_ik(P, side, s, C + Vector((w[0] * s, w[1], w[2])) / 100.0, UA_OUT, LOKET, ZKRUT)
        o = M_L if side == 'Left' else M_R
        m_t = Vector((o[0] * s, -o[1], -o[2])).normalized()
        y = math.radians(YAW)
        # hrbet ruky dopredu (a o YAW ven) -> dlanova normala dozadu a dovnitr
        orient_hand(P, side, s, m_t, (-s * math.sin(y), math.cos(y), 0.0), SPLIT)
        prsty(P, side, s); palec(P, side)
