"""Spolecne stavebni kameny poz (P = Poser ze ../simon_pose.py). Svet: +X = jeho leva, -Y = dopredu, +Z = nahoru.

Dulezite vlastnosti kostry skenu: kloub ruky (Hand) sedi asi 6 cm nad skutecnym zapestim (uvnitr rukavu), predlokti ma jen
16 cm a prvni kloub prstu je az u korene prstu. Delky v metrech, uhly ve stupnich."""
import math
from mathutils import Vector, Matrix

UP = Vector((0.0, 0.0, 1.0))
FINGERS = ('Index', 'Middle', 'Ring', 'Pinky')
SIDES = (('Left', 1), ('Right', -1))


def signed(a, b, axis):
    axis = axis.normalized()
    a = a - a.dot(axis) * axis; b = b - b.dot(axis) * axis
    return math.degrees(math.atan2(axis.dot(a.cross(b)), a.dot(b)))


def ua(P, side): return (P.head(side + 'ForeArm') - P.head(side + 'Arm')).normalized()
def fa(P, side): return (P.head(side + 'Hand') - P.head(side + 'ForeArm')).normalized()
def bend(P, side): return math.degrees(ua(P, side).angle(fa(P, side)))


def hand_frame(P, side):
    """m = zapesti -> koren prostredniku, r = od malicku k ukazovacku (strana palce), kolme na m."""
    W = P.head(side + 'Hand')
    m = (P.head(side + 'HandMiddle1') - W).normalized()
    r = P.head(side + 'HandIndex1') - P.head(side + 'HandPinky1'); r = (r - r.dot(m) * m).normalized()
    return m, r


def basis(m, r):
    return Matrix((m, r, m.cross(r))).transposed()


def arm_ik(P, side, s, W, ua_out, loket_vzad=0.0, zkrut=1.0):
    """Zapesti (kloub Hand) do bodu W. Loket se vybere na kruznici reseni: nadlokti zepredu odklonene od svisle o ua_out stupnu,
    loket_vzad = pozadovany posun lokte dozadu vuci rameni v metrech (kladne = dozadu).
    zkrut = jaka cast natoceni predlokti k cili se udela zkrutem nadlokti v rameni (1 = vsechno, anatomicky ohyb lokte;
    0 = nic, predlokti se k cili natoci az v lokti). Sken ma v podpazi hodne volne latky mikiny a ta se pri zkrutu nadlokti
    staci dozadu a mackne; mensi zkrut v rameni ji necha v klidu."""
    S = P.head(side + 'Arm'); E0 = P.head(side + 'ForeArm'); W0 = P.head(side + 'Hand')
    L1 = (E0 - S).length; L2 = (W0 - E0).length
    d = W - S; D = min(d.length, (L1 + L2) * 0.999); n = d.normalized()
    a = (L1 * L1 - L2 * L2 + D * D) / (2 * D); r = math.sqrt(max(L1 * L1 - a * a, 0.0))
    u = n.cross(UP).normalized(); v = n.cross(u)
    best = None
    for i in range(0, 3600):
        ph = math.radians(i / 10.0)
        El = S + n * a + (u * math.cos(ph) + v * math.sin(ph)) * r
        e = El - S
        if e.z > 0.0: continue                               # loket nikdy nad ramenem
        err = abs(math.degrees(math.atan2(e.x * s, -e.z)) - ua_out) + 200.0 * abs(e.y - loket_vzad)
        if best is None or err < best[0]: best = (err, El)
    El = best[1]
    cur = (E0 - S).normalized(); want = (El - S).normalized()
    ax = cur.cross(want)
    if ax.length > 1e-9: P.rot(side + 'Arm', ax.normalized(), math.degrees(cur.angle(want)))
    want_bend = math.degrees((El - S).angle(W - El))
    for _ in range(6):
        P.flex(side + 'ForeArm', want_bend - bend(P, side))
    axis = ua(P, side)
    P.rot(side + 'Arm', axis, signed(fa(P, side), W - P.head(side + 'ForeArm'), axis) * zkrut)
    if zkrut < 0.999:
        P.aim(side + 'ForeArm', W - P.head(side + 'ForeArm'))
    return (P.head(side + 'Hand') - W).length


def orient_hand(P, side, s, m_t, n_t, split=0.5):
    """Natoci ruku: osa ruky (zapesti -> klouby prstu) do smeru m_t, dlanova normala (ven z dlane) do smeru n_t."""
    m_t = Vector(m_t).normalized(); n_t = Vector(n_t); n_t = (n_t - n_t.dot(m_t) * m_t).normalized()
    r_t = n_t.cross(m_t) * s
    f = fa(P, side)
    m, r = hand_frame(P, side)
    q = (basis(m_t, r_t) @ basis(m, r).transposed()).to_quaternion()
    tw = math.degrees(2 * math.atan2(Vector((q.x, q.y, q.z)).dot(f), q.w)); tw = (tw + 180.0) % 360.0 - 180.0
    P.rot(side + 'ForeArm', f, tw * split)
    m, r = hand_frame(P, side)
    q = (basis(m_t, r_t) @ basis(m, r).transposed()).to_quaternion()
    ax, ang = q.to_axis_angle()
    P.rot(side + 'Hand', ax, math.degrees(ang))


def fingers(P, side, s, smery=(6.0, 0.0, -6.0, -13.0), ohyb=(8.0, 12.0, 8.0), srovnat=False):
    """Prsty u sebe (smery v rovine dlane, kladne = k palci) a lehce pokrcene (uhly tri kloubu, mereno od roviny dlane).
    srovnat=True: smer se nakonec doladi podle celeho prstu (od korene ke spicce), ne jen podle prvniho clanku. Sken ma
    nektere prsty (hlavne malicky) v dalsich clancich vybocene, takze bez toho jeden prst trci stranou od ostatnich."""
    m, r = hand_frame(P, side)
    npal = m.cross(r) * s
    for f, tgt in zip(FINGERS, smery):
        d = P.dir(side + 'Hand' + f + '1')
        rho = math.degrees(math.atan2(d.dot(r), d.dot(m))); oop = math.degrees(math.asin(max(-1.0, min(1.0, d.dot(npal)))))
        P.spread(side, f, tgt - rho)
        P.curl(side, f, (ohyb[0] - oop, ohyb[1], ohyb[2]))
        if srovnat:
            for _ in range(3):
                m, r = hand_frame(P, side)
                d = (P.tail(side + 'Hand' + f + '3') - P.head(side + 'Hand' + f + '1')).normalized()
                rho = math.degrees(math.atan2(d.dot(r), d.dot(m)))
                P.spread(side, f, tgt - rho)


def thumb_to(P, side, T):
    """Cely palec nejkratsi rotaci v korenovem kloubu do svetoveho smeru T."""
    t = (P.tail(side + 'HandThumb3') - P.head(side + 'HandThumb2')).normalized(); T = Vector(T).normalized()
    ax = t.cross(T)
    if ax.length > 1e-8:
        P.rot(side + 'HandThumb1', ax.normalized(), math.degrees(t.angle(T)))
