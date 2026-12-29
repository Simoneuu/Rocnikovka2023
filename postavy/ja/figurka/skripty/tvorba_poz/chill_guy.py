"""Simon - CHILL GUY: stoji rovne, usmiva se, ruce v kapsach (rukavy konci v mikine v miste kapes), paze volne podel tela.
Ruce jsou zmensene a schovane uvnitr boku, takze z kapes nic nekouka.

Vysledek je v ../../pozy/chill_guy.json. Hodnoty jdou pri ladeni prepsat promennymi prostredi (napr. CH_HS=0.5).

Proc je to nastavene takhle (overeno merenim a nezavislou porotou):
- zkrut=0 a loket mirne pred ramenem: kdyz se nadlokti kroutilo v rameni a loket byl vzadu, volna latka mikiny se
  v zadnim podpazi pomackala a odkryla nenaskenovane (bile) misto na vnitrni strane praveho lokte.
- Klouby rukou jsou nekolik centimetru pod povrchem mikiny, aby zuzeny konec rukavu (zmensuje se s rukou) zmizel uvnitr.
  Kdyz byly melceji, koncil rukav u kapsy viditelnou spickou.
- Kapsy na skenu nejsou soumerne, pravy otvor je vic vpredu. Prave zapesti je proto o 4 cm vic vpredu nez leve; se stejnou
  polohou jako vlevo koncil pravy rukav 4 cm za kapsou (zepredu to videt nebylo, z boku ano). O dalsi centimetr dal uz
  ruka prolezla latkou.
"""
import os, sys, math
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mathutils import Vector
from pozlib import *
E = lambda k, d: tuple(float(x) for x in os.environ[k].split(',')) if os.environ.get(k) else d

WRIST = {'Left': E('CH_WL', (14.0, -8.0, -30.5)), 'Right': E('CH_WR', (14.0, -12.0, -30.5))}     # klouby rukou vuci Spine2, cm
UA_OUT = E('CH_UA', (14.0,))[0]            # nadlokti: odklon od svisle do strany
LOKET = E('CH_LOKET', (-0.04,))[0]         # loket o kousek pred ramenem (zaporne = dopredu)
ZKRUT = E('CH_ZK', (0.0,))[0]              # jaka cast natoceni predlokti se udela zkrutem nadlokti (viz pozlib.arm_ik)
HAND_IN = E('CH_IN', (20.0,))[0]           # osa ruky: sklon dovnitr od svisle
HAND_FWD = E('CH_FWD', (-16.0,))[0]        # osa ruky: sklon dopredu (zaporne = dozadu, do stehna)
HAND_SCALE = E('CH_HS', (0.55,))[0]        # ruka schovana v kapse (zmensena, aby nikde neprolezla ven)
HEAD = E('CH_HEAD', (-1.5, 0.0, 0.0))
SHOULDER = E('CH_SH', (0.0, 1.0))          # ramena: pokles, predsunuti
SPINE = E('CH_SP', (-1.5,))[0]             # rovny, lehce sebevedomy postoj (dve kosti patere, kazda o tolik dozadu)
USMEV = 0.8                                 # tvarovy klic "Úsměv" (0-1); ulozi se do pozy jako '_usmev'


def pose(P):
    P.rot('Spine1', 'X', SPINE); P.rot('Spine2', 'X', SPINE)
    P.rot('Head', 'X', HEAD[0])
    if HEAD[1]: P.rot('Head', 'Y', HEAD[1])
    for side, s in SIDES:
        P.rot(side + 'Shoulder', 'Y', SHOULDER[0] * s); P.rot(side + 'Shoulder', 'Z', -SHOULDER[1] * s)
    C = P.head('Spine2')
    for side, s in SIDES:
        w = WRIST[side]
        arm_ik(P, side, s, C + Vector((w[0] * s, w[1], w[2])) / 100.0, UA_OUT, LOKET, ZKRUT)
        a = math.radians(HAND_IN); b = math.radians(HAND_FWD)
        m_t = Vector((-s * math.sin(a), -math.sin(b), -math.cos(a) * math.cos(b)))
        orient_hand(P, side, s, m_t, (-s * 0.35, 1.0, 0.0))            # dlan ke stehnu
        fingers(P, side, s, ohyb=(25.0, 35.0, 20.0))
        m, r = hand_frame(P, side)
        thumb_to(P, side, (m * 0.9 + r * 0.3))
        P.scale(side + 'Hand', HAND_SCALE)
