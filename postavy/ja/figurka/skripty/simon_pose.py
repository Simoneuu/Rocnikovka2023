"""Pozovaci nastroje pro Mixamo kostru v Blenderu.
Svet: +X = leva strana postavy, -Y = dopredu (kam se postava diva), +Z = nahoru.
Vsechny uhly ve stupnich. Rotace 'rot' jsou ve SVETOVYCH osach kolem hlavy kosti (pravidlo prave ruky)."""
import bpy, math, json
from mathutils import Matrix, Vector, Quaternion

PFX = 'mixamorig:'
FINGERS = ('Index', 'Middle', 'Ring', 'Pinky')
AX = {'X': Vector((1, 0, 0)), 'Y': Vector((0, 1, 0)), 'Z': Vector((0, 0, 1))}

class Poser:
    def __init__(self, arm):
        self.arm = arm; self.pb = arm.pose.bones; self.db = arm.data.bones
        for p in self.pb: p.rotation_mode = 'QUATERNION'
        self._rest_axes()

    # ---------- zaklad ----------
    def b(self, name): return self.pb[name if name.startswith(PFX) else PFX + name]
    def rest(self, name): return self.db[name if name.startswith(PFX) else PFX + name]
    def update(self): bpy.context.view_layer.update()
    def reset(self):
        for p in self.pb:
            p.rotation_quaternion = Quaternion(); p.location = (0, 0, 0); p.scale = (1, 1, 1)
        self.update()
    def head(self, name): self.update(); return self.b(name).head.copy()
    def tail(self, name): self.update(); return self.b(name).tail.copy()
    def dir(self, name): self.update(); return (self.b(name).tail - self.b(name).head).normalized()

    def rot(self, name, axis, deg):
        """Svetova rotace kosti (a vsech potomku) kolem jeji hlavy. axis: 'X'/'Y'/'Z' nebo vektor."""
        pb = self.b(name); self.update()
        a = AX[axis].copy() if isinstance(axis, str) else Vector(axis).normalized()
        M = pb.matrix.copy(); h = M.translation.copy()
        pb.matrix = Matrix.Translation(h) @ Matrix.Rotation(math.radians(deg), 4, a) @ Matrix.Translation(-h) @ M
        self.update()

    def aim(self, name, direction, amount=1.0):
        """Natoci kost nejkratsi rotaci tak, aby mirila svetovym smerem 'direction' (amount 0..1 = castecne)."""
        d0 = self.dir(name); d1 = Vector(direction).normalized()
        ax = d0.cross(d1)
        if ax.length < 1e-8: return
        ang = d0.angle(d1) * amount
        self.rot(name, ax.normalized(), math.degrees(ang))

    def twist(self, name, deg):
        """Rotace kolem vlastni osy kosti (kladne = pravotocive pri pohledu od hlavy ke spicce)."""
        self.rot(name, self.dir(name), deg)

    def local_rot(self, name, axis_local, deg):
        """Pricte rotaci kolem osy dane v klidovem lokalnim ramu kosti."""
        pb = self.b(name)
        pb.rotation_quaternion = pb.rotation_quaternion @ Quaternion(Vector(axis_local).normalized(), math.radians(deg))
        self.update()

    def scale(self, name, s):
        self.b(name).scale = (s, s, s); self.update()

    # ---------- anatomicke osy z klidove pozy ----------
    def _rest_axes(self):
        self.hinge = {}     # jmeno kosti -> osa ohybu v lokalnim klidovem ramu
        self.palm = {}      # strana -> (dlanova normala, smer prstu, radialni smer k palci) v klidu, prostor armatury
        fwd = Vector((0, -1, 0))
        for side in ('Left', 'Right'):
            R = lambda n: self.rest(side + n)
            hand = R('Hand').head_local; idx = R('HandIndex1').head_local; pnk = R('HandPinky1').head_local
            n = (idx - hand).cross(pnk - hand).normalized()
            center = Vector((0.02, 0, hand.z))
            if n.dot(center - hand) < 0: n = -n            # dlanova normala miri k telu (v A-poze dlane k stehnum)
            fdir = (R('HandMiddle1').head_local - hand).normalized()
            radial = (idx - pnk); radial = (radial - radial.dot(fdir) * fdir).normalized()   # od malicku k ukazovacku (smer palce)
            self.palm[side] = (n, fdir, radial)
            for f in FINGERS:
                for k in (1, 2, 3):
                    bn = PFX + side + 'Hand' + f + str(k); rb = self.db[bn]
                    y = rb.matrix_local.to_3x3().col[1].normalized()
                    npal = (n - n.dot(y) * y).normalized()
                    a = y.cross(npal).normalized()            # kladna rotace = ohyb k dlani
                    self.hinge[bn] = rb.matrix_local.to_3x3().inverted() @ a
            for k in (1, 2, 3):
                bn = PFX + side + 'HandThumb' + str(k); rb = self.db[bn]
                y = rb.matrix_local.to_3x3().col[1].normalized()
                # palec: 'flex' = ohyb pres dlan smerem k malicku (osa ~ dlanova normala), 'opp' = k dlani
                a_flex = (n - n.dot(y) * y).normalized()      # rotace kolem dlanove normaly
                if (a_flex.cross(y)).dot(-radial) < 0: a_flex = -a_flex      # kladne = palec se priviru k prstum/malicku
                self.hinge[bn] = rb.matrix_local.to_3x3().inverted() @ a_flex
                a_opp = y.cross(n - n.dot(y) * y).normalized()
                self.hinge[bn + '#opp'] = rb.matrix_local.to_3x3().inverted() @ a_opp
            # loket: ohyb privadi predlokti dopredu
            fa = R('ForeArm'); y = fa.matrix_local.to_3x3().col[1].normalized()
            a = y.cross(fwd - fwd.dot(y) * y).normalized()
            self.hinge[PFX + side + 'ForeArm'] = fa.matrix_local.to_3x3().inverted() @ a
            # koleno: ohyb privadi berec dozadu
            lg = R('Leg'); y = lg.matrix_local.to_3x3().col[1].normalized(); back = -fwd
            a = y.cross(back - back.dot(y) * y).normalized()
            self.hinge[PFX + side + 'Leg'] = lg.matrix_local.to_3x3().inverted() @ a

    def flex(self, name, deg):
        """Ohyb v prirozenem kloubu (loket: ForeArm, koleno: Leg, prsty: HandIndex1.. atd.). Kladne = ohnout."""
        bn = name if name.startswith(PFX) else PFX + name
        self.local_rot(bn, self.hinge[bn], deg)

    # ---------- ruce ----------
    def curl(self, side, finger, angles):
        """angles = (kloub1, kloub2, kloub3) ve stupnich, kladne = do pesti."""
        for k, a in zip((1, 2, 3), angles):
            self.flex(side + 'Hand' + finger + str(k), a)

    def spread(self, side, finger, deg):
        """Roztazeni prstu v rovine dlane (kladne = smerem k palci)."""
        n, fdir, radial = self.palm[side]
        bn = PFX + side + 'Hand' + finger + '1'; rb = self.db[bn]
        y = rb.matrix_local.to_3x3().col[1].normalized()
        a = n.copy()
        if a.cross(y).dot(radial) < 0: a = -a
        self.local_rot(bn, rb.matrix_local.to_3x3().inverted() @ a, deg)

    def fist(self, side, amount=1.0, angles=(80, 100, 65), close=(8, 2, -6, -16)):
        """Sevre ctyri prsty do pesti. close = srovnani roztazenych prstu k sobe (stupne pro Index, Middle, Ring, Pinky)."""
        for f, c in zip(FINGERS, close):
            self.spread(side, f, c * amount)
            self.curl(side, f, tuple(a * amount for a in angles))

    def thumb(self, side, flex=(0, 0, 0), opp=(0, 0, 0)):
        """Palec: flex = privreni v rovine dlane k prstum (zaporne = odtazeni/zvednuti palce), opp = pritazeni k dlani."""
        for k, (a, o) in enumerate(zip(flex, opp), 1):
            bn = PFX + side + 'HandThumb' + str(k)
            if a: self.local_rot(bn, self.hinge[bn], a)
            if o: self.local_rot(bn, self.hinge[bn + '#opp'], o)

    # ---------- ulozeni / nacteni ----------
    def to_dict(self):
        out = {}
        for p in self.pb:
            q = p.rotation_quaternion; s = p.scale; l = p.location
            if abs(q.w - 1) > 1e-7 or abs(s.x - 1) > 1e-7 or l.length > 1e-9:
                d = {'q': [round(v, 7) for v in q]}
                if abs(s.x - 1) > 1e-7 or abs(s.y - 1) > 1e-7 or abs(s.z - 1) > 1e-7: d['s'] = [round(v, 6) for v in s]
                if l.length > 1e-9: d['l'] = [round(v, 7) for v in l]
                out[p.name] = d
        return out
    def from_dict(self, d):
        self.reset()
        for name, v in d.items():
            p = self.pb[name]; p.rotation_quaternion = Quaternion(v['q'])
            if 's' in v: p.scale = v['s']
            if 'l' in v: p.location = v['l']
        self.update()
    def save(self, path): json.dump(self.to_dict(), open(path, 'w'), indent=1)
    def load(self, path): self.from_dict(json.load(open(path)))
