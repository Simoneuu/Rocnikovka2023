"""Vyexportuje rig (kostra + sit + textura) jako simon_rig.glb pro pouziti mimo Blender (Godot, Unity, web...).

    /Applications/Blender.app/Contents/MacOS/Blender -b ../simon_figurka.blend --python export_glb.py
"""
import bpy, os, sys
ZDE = os.path.dirname(os.path.abspath(__file__)); KOREN = os.environ.get('SIMON_KOREN', os.path.dirname(ZDE))
out = os.path.join(KOREN, 'simon_rig.glb')
arm = bpy.data.objects['Simon_kostra']; ob = bpy.data.objects['Simon']
klice = ob.data.shape_keys
for kb in (klice.key_blocks if klice else []): kb.value = 0.0          # vychozi vyraz = sken; usmev se vyexportuje jako morph target s vahou 0
for o in bpy.data.objects: o.select_set(False)
arm.select_set(True); ob.select_set(True); bpy.context.view_layer.objects.active = arm
bpy.ops.export_scene.gltf(filepath=out, export_format='GLB', use_selection=True, export_animations=False, export_skins=True,
                          export_yup=True, export_apply=False, export_materials='EXPORT', export_image_format='JPEG', export_image_quality=88)
print('[export_glb] ulozeno', out, '%.1f MB' % (os.path.getsize(out) / 1e6), '| morph targety:', [kb.name for kb in klice.key_blocks[1:]] if klice else [])
