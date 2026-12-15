# SPDX-License-Identifier: GPL-3.0-or-later
"""Face shading shared by Live and Convert meshes."""

import bpy

from . import errorlog


def apply_smoothing(me, on):
    """Avoid tagging an already correct mesh for another update."""
    if me.is_editmode:                                              # (its attributes cannot change there: the edit mesh's flags instead)
        import bmesh
        bm = bmesh.from_edit_mesh(me)
        for f in bm.faces:
            f.smooth = on
        if on:
            for e in bm.edges:
                e.smooth = True
        bmesh.update_edit_mesh(me, loop_triangles=False, destructive=False)
        return
    attrs = me.attributes
    faces = attrs.get('sharp_face')
    if on:
        if faces is not None:
            attrs.remove(faces)
        edges = attrs.get('sharp_edge')
        if edges is not None:
            attrs.remove(edges)
    elif len(me.polygons):
        if faces is None:
            faces = attrs.new('sharp_face', 'BOOLEAN', 'FACE')
        else:
            values = bytearray(len(faces.data))
            faces.data.foreach_get('value', values)
            if 0 not in values:
                return
        faces.data.foreach_set('value', [True] * len(faces.data))


def option_on(scene=None):
    if scene is None:
        scene = getattr(getattr(bpy, 'context', None), 'scene', None)
    return getattr(getattr(scene, 'hairmesh', None), 'one_smoothing_group', False)


def apply_all(scene):
    """every mesh of the add-on in this scene (the option is the scene's). Left alone, as meshes.mesh_objects does: a
    converted mesh without a token (the user's since an older version) and linked data"""
    on = option_on(scene)
    for ob in scene.objects:
        kind = ob.get('hairmesh_type')
        if (kind != 'live' and not (kind == 'mesh' and 'hairmesh_token' in ob)) or not isinstance(ob.data, bpy.types.Mesh):
            continue
        if ob.library is not None or ob.data.library is not None:
            continue
        try:
            apply_smoothing(ob.data, on)
        except Exception as e:                                      # one mesh must not take the others down
            errorlog.record('smoothing')
            print(f'HairMesh smoothing {ob.name!r}: {e!r}')
