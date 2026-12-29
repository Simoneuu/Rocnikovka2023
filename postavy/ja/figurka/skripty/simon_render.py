"""Nahledove rendery v Blenderu (EEVEE, ortograficka kamera). Pouziti uvnitr Blenderu: import simon_render as R"""
import bpy, math, os
from mathutils import Vector, Matrix

def _look_at(cam, target, direction, up=(0, 0, 1), dist=10.0):
    """direction = smer OD cile KE kamere"""
    d = Vector(direction).normalized()
    cam.location = Vector(target) + d * dist
    z = d                      # kamera se diva podel -Z sve osy
    upv = Vector(up)
    if abs(z.dot(upv)) > 0.999: upv = Vector((0, 1, 0))
    x = upv.cross(z).normalized(); y = z.cross(x)
    cam.rotation_euler = Matrix((x, y, z)).transposed().to_euler()

VIEWS = {   # smer od cile ke kamere (postava se diva do -Y)
    'front': (0, -1, 0), 'back': (0, 1, 0), 'left': (1, 0, 0), 'right': (-1, 0, 0), 'top': (0, -0.001, 1),
    'q_fl': (0.7, -1, 0.25), 'q_fr': (-0.7, -1, 0.25), 'q_bl': (0.7, 1, 0.25), 'q_br': (-0.7, 1, 0.25), 'hi_front': (0, -1, 0.6), 'low_front': (0, -1, -0.35), 'bottom': (0, 0.001, -1),
}

def setup(scene=None, res=(700, 900), bg=(0.93, 0.93, 0.93), samples=16, ambient=0.35):
    sc = scene or bpy.context.scene
    sc.render.engine = 'BLENDER_EEVEE'
    sc.render.resolution_x, sc.render.resolution_y = res
    sc.render.resolution_percentage = 100
    sc.render.film_transparent = False
    sc.render.image_settings.file_format = 'PNG'
    try: sc.eevee.taa_render_samples = samples
    except Exception: pass
    try: sc.view_settings.view_transform = 'Standard'
    except Exception: pass
    w = bpy.data.worlds.get('SvetNahled') or bpy.data.worlds.new('SvetNahled'); sc.world = w
    if w.node_tree is None:
        w.use_nodes = True
    nt = w.node_tree
    for n in list(nt.nodes): nt.nodes.remove(n)
    out = nt.nodes.new('ShaderNodeOutputWorld'); lp = nt.nodes.new('ShaderNodeLightPath')
    b_cam = nt.nodes.new('ShaderNodeBackground'); b_cam.inputs[0].default_value = (*bg, 1); b_cam.inputs[1].default_value = 1.0
    b_amb = nt.nodes.new('ShaderNodeBackground'); b_amb.inputs[0].default_value = (1, 1, 1, 1); b_amb.inputs[1].default_value = ambient
    mix = nt.nodes.new('ShaderNodeMixShader')
    nt.links.new(lp.outputs['Is Camera Ray'], mix.inputs[0]); nt.links.new(b_amb.outputs[0], mix.inputs[1]); nt.links.new(b_cam.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], out.inputs['Surface'])
    cam = bpy.data.objects.get('NahledKamera')
    if cam is None:
        cd = bpy.data.cameras.new('NahledKamera'); cam = bpy.data.objects.new('NahledKamera', cd); sc.collection.objects.link(cam)
    cam.data.type = 'ORTHO'; cam.data.clip_start = 0.01; cam.data.clip_end = 1000
    sc.camera = cam
    for name, rot, energy in (('NahledSlunce1', (math.radians(55), 0, math.radians(-35)), 2.2), ('NahledSlunce2', (math.radians(60), 0, math.radians(140)), 0.9)):
        if bpy.data.objects.get(name) is None:
            ld = bpy.data.lights.new(name, 'SUN'); ld.energy = energy; lo = bpy.data.objects.new(name, ld); lo.rotation_euler = rot; sc.collection.objects.link(lo)
            try: ld.use_shadow = False
            except Exception: pass
    return cam

def render_view(path, view='front', center=(0.02, 0, 0.86), height=1.85, res=None, scene=None):
    sc = scene or bpy.context.scene
    cam = sc.camera
    if res: sc.render.resolution_x, sc.render.resolution_y = res
    d = VIEWS[view] if isinstance(view, str) else view
    cam.data.ortho_scale = height * max(1.0, sc.render.resolution_x / sc.render.resolution_y)
    _look_at(cam, center, d, dist=max(10.0, height * 6))
    sc.render.filepath = path
    bpy.ops.render.render(write_still=True)
    return path

def clean(scene=None):
    for n in ('NahledKamera', 'NahledSlunce1', 'NahledSlunce2'):
        o = bpy.data.objects.get(n)
        if o: bpy.data.objects.remove(o, do_unlink=True)


def hlineny_material(name='nahled_hlina', color=(0.42, 0.45, 0.50)):
    """Matny material pro nahled vytisku."""
    m = bpy.data.materials.get(name)
    if m is None:
        m = bpy.data.materials.new(name)
        if m.node_tree is None:
            m.use_nodes = True
        b = next(n for n in m.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')
        b.inputs['Base Color'].default_value = (*color, 1); b.inputs['Roughness'].default_value = 0.75
        for k in ('Specular IOR Level', 'Specular'):
            if k in b.inputs: b.inputs[k].default_value = 0.2; break
    return m

def tloustka_material(name='nahled_tloustka', attr='tloustka_mm', lo=0.4, hi=2.0):
    """Barevna mapa tloustky: cervena = tenke (<lo), zluta, zelena = v poradku (>hi)."""
    m = bpy.data.materials.get(name)
    if m is not None: bpy.data.materials.remove(m)
    m = bpy.data.materials.new(name)
    if m.node_tree is None: m.use_nodes = True
    nt = m.node_tree
    for n in list(nt.nodes): nt.nodes.remove(n)
    out = nt.nodes.new('ShaderNodeOutputMaterial'); em = nt.nodes.new('ShaderNodeEmission')
    at = nt.nodes.new('ShaderNodeAttribute'); at.attribute_name = attr
    mr = nt.nodes.new('ShaderNodeMapRange'); mr.inputs['From Min'].default_value = lo; mr.inputs['From Max'].default_value = hi
    ramp = nt.nodes.new('ShaderNodeValToRGB')
    e = ramp.color_ramp.elements; e[0].position = 0.0; e[0].color = (0.9, 0.02, 0.02, 1); e[1].position = 1.0; e[1].color = (0.1, 0.6, 0.15, 1)
    mid = ramp.color_ramp.elements.new(0.5); mid.color = (0.95, 0.8, 0.05, 1)
    dif = nt.nodes.new('ShaderNodeBsdfDiffuse'); mix = nt.nodes.new('ShaderNodeMixShader'); mix.inputs[0].default_value = 0.55
    nt.links.new(at.outputs['Fac'], mr.inputs['Value']); nt.links.new(mr.outputs['Result'], ramp.inputs['Fac'])
    nt.links.new(ramp.outputs['Color'], em.inputs['Color']); nt.links.new(ramp.outputs['Color'], dif.inputs['Color'])
    nt.links.new(em.outputs[0], mix.inputs[1]); nt.links.new(dif.outputs[0], mix.inputs[2]); nt.links.new(mix.outputs[0], out.inputs['Surface'])
    return m

def svetla(sila=1.0, stiny=True):
    for name, e in (('NahledSlunce1', 2.2), ('NahledSlunce2', 0.9)):
        o = bpy.data.objects.get(name)
        if o:
            o.data.energy = e * sila
            try: o.data.use_shadow = stiny
            except Exception: pass
