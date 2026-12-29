"""Simon - RUCE PREKRIZENE VEPREDU NA PASKU: paze volne dolu pred telem, dlane k telu, prava dlan lezi pres levou ruku.
Svet: +X = jeho leva, -Y = dopredu, +Z = nahoru. Delky v cm, uhly ve stupnich.

Vysledek je v ../../pozy/ruce_na_pasku.json. Hodnoty jdou pri ladeni prepsat promennymi prostredi (napr. RP_WL=10.5,-19.6,-28.5).

Proc je to nastavene takhle (overeno merenim a nezavislou porotou):
- Klouby rukou jsou nizko a blizko bricha, ruce lezi na lemu mikiny. Kdyz byly klouby vys a ruce visely rovne dolu,
  trcela predlokti vodorovne pred telo a zapesti vypadala zlomena.
- Leva ruka lezi skoro vodorovne za pravou, takze jeji prsty jsou schovane za pravou manzetou. Kdyz smerovala dolu,
  koukaly jeji prsty zpod prave dlane jako drapy a jedna spicka prosvitala lemem mikiny.
- Levy palec je pritazeny k dlani a schovany za pravou rukou. Kdyz lezel podel ruky, trcela nad pravou manzetou jeho spicka.
- Prsty prave ruky se ke spickam mirne sbihaji (klouby prstu jsou ve skenu daleko od sebe) a palec lezi na levem zapesti.
- zkrut=0: predlokti se k cili natoci az v lokti, ne zkrutem nadlokti. Volna latka mikiny v podpazi se jinak mackne.
- srovnat=True: prsty se rovnaji podle celeho prstu, jinak jeden (malicek) trci stranou.
"""
import os, sys, math
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mathutils import Vector
from pozlib import *
E = lambda k, d: tuple(float(x) for x in os.environ[k].split(',')) if os.environ.get(k) else d

# klouby rukou (sedi asi 6 cm nad skutecnym zapestim, uvnitr manzety) vuci hrudnimu kloubu Spine2: do strany, dopredu zaporne, nahoru
WRIST = {'Left': E('RP_WL', (10.5, -19.6, -28.5)), 'Right': E('RP_WR', (9.5, -23.4, -27.0))}     # prava lezi navrchu, proto je o 4 cm vic vpredu
UA_OUT = E('RP_UA', (16.0,))[0]            # nadlokti: odklon od svisle do strany
LOKET = E('RP_LOKET', (-0.02,))[0]         # loket o kousek pred ramenem (zaporne = dopredu)
ZKRUT = E('RP_ZK', (0.0,))[0]              # jaka cast natoceni predlokti se udela zkrutem nadlokti (viz pozlib.arm_ik)
SKLON = {'Left': E('RP_SL', (74.0,))[0], 'Right': E('RP_SR', (47.0,))[0]}       # osa ruky: uhel od svisle smerem k opacnemu boku
K_TELU = {'Left': E('RP_KTL', (0.05,))[0], 'Right': E('RP_KTR', (0.14,))[0]}    # sklon osy ruky k telu (kladne = spicky bliz k telu)
PRSTY = {'Left': E('RP_PR', (0.5, 0.0, -0.5, -1.0)), 'Right': E('RP_PRP', (-3.0, -1.0, 2.0, 5.0))}   # prsty u sebe; vpravo se mirne sbihaji
OHYB = {'Left': E('RP_OH', (14.0, 24.0, 18.0)), 'Right': E('RP_OHP', (10.0, 14.0, 10.0))}   # prava ruka (navrchu) jen lehce, leva se krci kolem prave
PALEC = {'Left': E('RP_THL', (0.95, -0.20, -0.30)), 'Right': E('RP_THP', (0.70, 0.65, 0.25))}  # smer palce: podel ruky, na stranu palce, ke hrbetu ruky
HEAD = E('RP_HEAD', (0.0, 2.0, 0.0))
SHOULDER = E('RP_SH', (2.0, 6.0))          # ramena: pokles, predsunuti
SPINE = E('RP_SP', (0.5,))[0]              # mirny predklon hrudniku (dve kosti patere, kazda o tolik)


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
        a = math.radians(SKLON[side])
        m_t = Vector((-s * math.sin(a), K_TELU[side], -math.cos(a)))  # dolu a k opacnemu boku
        orient_hand(P, side, s, m_t, (0.0, 1.0, 0.0))                  # dlan k telu
        fingers(P, side, s, smery=PRSTY[side], ohyb=OHYB[side], srovnat=True)
        m, r = hand_frame(P, side)
        podel, stranou, nahoru = PALEC[side]
        thumb_to(P, side, m * podel + r * stranou - m.cross(r) * s * nahoru)
