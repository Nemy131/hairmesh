# SPDX-License-Identifier: GPL-3.0-or-later
# Fork (Nemy131/hairmesh) 1.2.0+fork.41: Convert and Confirm again keep what the user put on the mesh objects
# (meshes.adopt, meshes._keep), and a drag moves them as they are (meshes.dragged). Needs bpy, no window. Blender 5.3.0 only, with a temporary BLENDER_USER_RESOURCES:
#   "<Blender 5.3>/blender.exe" -b --factory-startup --python-exit-code 1 --python tests/test_convert_keep_mesh.py
import sys
sys.dont_write_bytecode = True
import importlib
import os
import shutil
import tempfile
import traceback

import bmesh
import bpy
import numpy as np
from mathutils import Matrix

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.environ.get('HM_SRC') or os.path.join(os.path.dirname(HERE), 'hairmesh')
REPO = 'convert_keep_test'
MODULE = f'bl_ext.{REPO}.hairmesh'
RESULTS = []


def check(name, ok, detail=''):
    RESULTS.append((bool(ok), name))
    print('PASS' if ok else 'FAIL', name, '|', detail, flush=True)
    return ok


def m(name):
    return importlib.import_module(f'{MODULE}.{name}')


def state():
    root = m('blender.session').find_root(bpy.context)
    return root, m('blender.session').get_project(root)


def commit(root, P):
    for c in P.curves():
        c.dirty = True
    m('blender.live').touch(root, [c.id for c in P.curves()])
    m('blender.session').save_project(root, P)
    m('blender.live').update(bpy.context, root)


def scene():
    """two groups, 'A' and 'B', a wall between two curves in each"""
    bpy.ops.wm.read_homefile(use_empty=True)
    edit, G, WL, V3 = m('core.edit'), m('core.groups'), m('core.walls'), m('core.vec3').V3
    P = edit.new_project()
    P.settings.step = 0.5
    for name, x in (('A', 0.0), ('B', 5.0)):
        g = G.createGroup(P, None, name)
        if g.id not in P.settings.convChecked:
            P.settings.convChecked.append(g.id)
        cs = []
        for dx in (0.0, 1.0):
            c = edit.makeCurve(P, g.id)
            c.anchors = [edit.newAnchor(P, V3(x + dx, y, 0.2 * y)) for y in (0.0, 1.0, 2.0)]
            c.dirty = True
            cs.append(c)
        assert WL.makeSurface(P, *cs) is not None
    root, _stats = m('blender.scene_build').build_project(bpy.context, P, import_head=False, curve_objects=False)
    bpy.context.view_layer.objects.active = root
    m('blender.live').update(bpy.context, root)
    convert(); confirm()


def convert():
    assert bpy.ops.hairmesh.convert() == {'FINISHED'}


def confirm():
    assert bpy.ops.hairmesh.confirm_conversion() == {'FINISHED'}


def again():
    convert(); confirm()


def obj(group):
    root, P = state()
    return next(o for iid, o in m('blender.meshes').mesh_objects(root, clean=False).items()
                if P.items[P.items[iid].parent].name == group and not P.items[iid].pending)


def shift(group, dx=0.0, stretch=1.0):
    """the curves of a group moved, or made longer (more loops)"""
    root, P = state()
    gid = next(i.id for i in P.items.values() if i.type == 'group' and i.name == group)
    for c in P.curves():
        if c.parent == gid:
            for a in c.anchors:
                a.pos.x += dx; a.pos.y *= stretch
    commit(root, P)


def decorate(ob, keys=True):
    """a user's work: a UV map, a vertex group, an attribute, a second material, shading, a seam, two shape keys"""
    me = ob.data
    uv = me.uv_layers.new(name='UVMap')
    uv.data.foreach_set('uv', [((i * 7) % 11) / 11 for i in range(len(me.loops) * 2)])
    vg = ob.vertex_groups.new(name='Bone')
    for v in me.vertices:
        vg.add([v.index], (v.index % 4 + 1) / 8, 'REPLACE')
    at = me.attributes.new('mine', 'FLOAT', 'POINT')
    at.data.foreach_set('value', [i * 0.5 for i in range(len(me.vertices))])
    me.materials.append(bpy.data.materials.get('User') or bpy.data.materials.new('User'))
    for p in me.polygons:
        p.material_index = p.index % 2
        p.use_smooth = p.index % 2 == 0
    me.edges[1].use_seam = True
    if keys:
        ob.shape_key_add(name='Basis')
        k = ob.shape_key_add(name='Wave')
        for i, d in enumerate(k.data):
            d.co.z += 0.1 * (i % 3)
        k.value = 0.5


def work(ob):
    """what decorate made, as it is now"""
    me = ob.data
    uv = me.uv_layers.get('UVMap')
    at = me.attributes.get('mine')
    return {'uv': [tuple(d.uv) for d in uv.data] if uv else None,
            'weights': [[(g.group, g.weight) for g in v.groups] for v in me.vertices],
            'attribute': [d.value for d in at.data] if at else None,
            'slots': [s.name for s in me.materials if s],
            'material_index': [p.material_index for p in me.polygons],
            'smooth': [p.use_smooth for p in me.polygons],
            'seams': [e.use_seam for e in me.edges]}


def keys(ob):
    k = ob.data.shape_keys
    return {b.name: (b.value, [tuple(d.co) for d in b.data]) for b in k.key_blocks} if k else None


def rig(ob):
    """the keys as a user sets them up: a third one relative to Wave, a range, a mute, a vertex group, a driver, animation"""
    ks = ob.data.shape_keys
    b = ob.shape_key_add(name='On Wave', from_mix=False)
    b.relative_key = ks.key_blocks['Wave']
    for i, (d, w) in enumerate(zip(b.data, ks.key_blocks['Wave'].data)):
        d.co = w.co; d.co.x += 0.05 * (i % 2); d.co.y += 0.03 * (i % 4)
    b.slider_min = -1.0; b.slider_max = 2.0; b.vertex_group = 'Bone'
    c = ob.shape_key_add(name='Off', from_mix=False)
    c.mute = True; c.value = 0.25
    ks.key_blocks['Wave'].keyframe_insert('value', frame=1)
    b.driver_add('value').driver.expression = '0.75'
    ob.active_shape_key_index = 2
    bpy.context.view_layer.update()                                 # (the driven value)


def setup(ob):
    """everything of the keys but their coordinates"""
    ks = ob.data.shape_keys
    if ks is None:
        return None
    ad = ks.animation_data
    return ([(b.name, b.mute, b.vertex_group, b.relative_key.name, b.slider_min, b.slider_max) for b in ks.key_blocks],
            [b.value for b in ks.key_blocks if b.name in ('Wave', 'Off')], ob.active_shape_key_index, ks.as_pointer(),
            ad and ([d.data_path for d in ad.drivers], ad.action and ad.action.name))


def offsets(ob):
    ks = ob.data.shape_keys
    co = {b.name: np.array([d.co[:] for d in b.data], np.float64) for b in ks.key_blocks}
    return {n: c - co[ks.reference_key.name] for n, c in co.items()}


def shown(ob):
    """the coordinates as evaluated, with the keys"""
    bpy.context.view_layer.update()
    ev = ob.evaluated_get(bpy.context.evaluated_depsgraph_get())
    return np.array([v.co[:] for v in ev.data.vertices])


def followed(name, group, before, keyed, turn=None):
    """the work stays, the Basis is the new result, the other keys keep their offsets (turned by `turn`)"""
    ob = obj(group)
    was, offs = keyed
    ks = ob.data.shape_keys
    if not check(f'{name}: the work and the keys stay', not diff(before, work(ob)) and ks is not None and setup(ob) == was,
                 f'changed={diff(before, work(ob))}, {was} -> {setup(ob)}'):
        return
    m3 = np.eye(3) if turn is None else np.array(turn)
    now = offsets(ob)
    err = max(np.abs(now[n] - offs[n] @ m3.T).max() for n in offs)
    check(f'{name}: the Basis is the result, the offsets follow', err < 2e-5 and geometry(ob.data) == expected(group)
          and [tuple(d.co) for d in ks.reference_key.data] == expected(group)[0], f'error {err:.2g}')


def edit_mode(ob):
    ob.hide_viewport = False; ob.hide_set(False)
    ob.select_set(True)
    bpy.context.view_layer.objects.active = ob
    bpy.ops.object.mode_set(mode='EDIT')


def gizmo(group, mode, *drag):
    """a confirmed mesh dragged and released (edit.bakeMeshes gives it a new token: sync)"""
    root, P = state()
    edit = m('core.edit')
    st = edit.startGizmo(P, edit.gizmoTargets(P, [obj(group)['hairmesh_id']], []), mode)
    baked = edit.bakeMeshes(P, st, edit.gizmoMatrix(st, *drag))
    assert len(baked) == 1
    m('blender.ops_gizmo').commit_release(bpy.context, root, P, baked)


def geometry(me):
    return [tuple(v.co) for v in me.vertices], [tuple(p.vertices) for p in me.polygons]


def expected(group):
    """the geometry a mesh made from nothing out of the model's item has"""
    _root, P = state()
    me = bpy.data.meshes.new('expected')
    m('blender.meshes')._fill(me, P.items[obj(group)['hairmesh_id']].data)
    out = geometry(me)
    bpy.data.meshes.remove(me)
    return out


def diff(a, b):
    return [k for k in a if a[k] != b[k]]


def kept(name, group, before, keys_before=None):
    ob = obj(group)
    d = diff(before, work(ob))
    ok = not d and keys(ob) == keys_before and geometry(ob.data) == expected(group)
    return check(name, ok, f'changed={d}, keys={keys(ob) is not None}, geometry={geometry(ob.data) == expected(group)}')


def test_same(option):
    scene()
    bpy.context.scene.hairmesh.one_smoothing_group = option
    ob = obj('A'); decorate(ob)
    w, k, data, iid = work(ob), keys(ob), ob.data.as_pointer(), ob['hairmesh_id']
    tag = f'One Smoothing Group {"on" if option else "off"}'
    again()
    kept(f'same: everything stays, {tag}', 'A', w, k)
    ob = obj('A')
    _root, P = state()
    check(f'same: the new item has the object and its data, {tag}',
          ob.data.as_pointer() == data and ob['hairmesh_id'] != iid and ob['hairmesh_token'] == P.items[ob['hairmesh_id']].token)
    root, P = state()
    commit(root, P)
    kept(f'same: a later update leaves it alone, {tag}', 'A', w, k)
    again(); again()
    kept(f'same: twice more, {tag}', 'A', w, k)
    check('no compare mesh left', not [x for x in bpy.data.meshes if x.name.startswith('HairMesh compare')])


def test_reopen(tmp):
    scene()
    ob = obj('A'); decorate(ob)
    w, k = work(ob), keys(ob)
    path = os.path.join(tmp, 'keep.blend')
    bpy.ops.wm.save_as_mainfile(filepath=path)
    m('blender.session').forget()
    bpy.ops.wm.open_mainfile(filepath=path, load_ui=False)
    m('blender.meshes')._recent.clear()                             # (a new session has none of the recent builds)
    check('reopen: the file holds the work', not diff(w, work(obj('A'))) and keys(obj('A')) == k)
    again()
    kept('reopen: everything stays', 'A', w, k)


def test_moved(option):
    scene()
    bpy.context.scene.hairmesh.one_smoothing_group = option
    a, b = obj('A'), obj('B')
    decorate(a); decorate(b); rig(a)
    wa, ka, wb, kb, old = work(a), (setup(a), offsets(a)), work(b), keys(b), geometry(a.data)
    saw = shown(a)
    shift('A', dx=0.25)
    again()
    tag = f'One Smoothing Group {"on" if option else "off"}'
    followed(f'moved, {tag}', 'A', wa, ka)
    check(f'moved: it shows there, {tag}', np.abs(shown(obj('A')) - saw - (0.25, 0, 0)).max() < 1e-5)
    g = geometry(obj('A').data)
    check(f'moved: the coordinates are new, the faces the same, {tag}', g[0] != old[0] and g[1] == old[1])
    kept(f'moved: the other group stays as it was, {tag}', 'B', wb, kb)


def test_topology():
    scene()
    a, b = obj('A'), obj('B')
    a.name = 'My hair'
    decorate(a); decorate(b)
    wb, kb, n = work(b), keys(b), len(a.data.vertices)
    shift('A', stretch=2.0)
    again()
    a = obj('A')
    check('topology: refilled exactly', len(a.data.vertices) != n and geometry(a.data) == expected('A'), f'{n} -> {len(a.data.vertices)}')
    check('topology: the old vertex data is gone, the object stays',
          not a.data.uv_layers and keys(a) is None and a.name == 'My hair' and 'User' in work(a)['slots'])
    kept('topology: the other group stays as it was', 'B', wb, kb)


def test_by_hand():
    scene()
    ob = obj('A'); decorate(ob, keys=False)
    w = work(ob)
    ob.data.vertices[0].co.x += 1.0; ob.data.update()
    again()
    kept('by hand: a moved vertex goes back, the rest stays', 'A', w)
    for name, op in (('a face deleted', lambda bm: bmesh.ops.delete(bm, geom=[bm.faces[0]], context='FACES_ONLY')),
                     ('a face flipped', lambda bm: bm.faces[0].normal_flip()),
                     ('an edge added', lambda bm: bm.edges.new((bm.verts[0], bm.verts[-1])))):
        ob = obj('A')
        bm = bmesh.new(); bm.from_mesh(ob.data)
        bm.verts.ensure_lookup_table(); bm.faces.ensure_lookup_table()
        op(bm); bm.to_mesh(ob.data); bm.free()
        changed = (len(ob.data.edges), geometry(ob.data)[1])
        again()
        me = obj('A').data
        check(f'by hand: {name}, made again', (len(me.edges), geometry(me)[1]) != changed and geometry(me) == expected('A'))


def test_keys():
    scene()
    ob = obj('A'); decorate(ob)
    rig(ob)
    w = work(ob)
    ob.data.shape_keys.reference_key.data[0].co.x += 1.0            # (the Basis shows, the mesh's own coordinates do not)
    k = setup(ob), offsets(ob)
    again()
    followed('keys: a moved Basis goes back', 'A', w, k)
    scene()
    ob = obj('A'); w = work(ob)
    # a key other than the Basis sculpted in Edit Mode
    ob = obj('A'); ob.shape_key_add(name='Basis'); ob.shape_key_add(name='Wave'); ob.active_shape_key_index = 1
    bpy.context.view_layer.objects.active = ob
    bpy.ops.object.mode_set(mode='EDIT')
    bm = bmesh.from_edit_mesh(ob.data); bm.verts.ensure_lookup_table(); bm.verts[0].co.z += 2.0
    bmesh.update_edit_mesh(ob.data)
    bpy.ops.object.mode_set(mode='OBJECT')
    k = keys(ob)
    bpy.context.view_layer.objects.active = state()[0]
    again()
    kept('keys: one edited in Edit Mode stays', 'A', w, k)


def curves_of(group):
    root, P = state()
    gid = next(i.id for i in P.items.values() if i.type == 'group' and i.name == group)
    return root, P, [c for c in P.curves() if c.parent == gid]


def bend(group, by):
    """`by(x, y, z)`: where each anchor goes"""
    root, P, cs = curves_of(group)
    for c in cs:
        for a in c.anchors:
            a.pos.x, a.pos.y, a.pos.z = by(a.pos.x, a.pos.y, a.pos.z)
    commit(root, P)


def test_follow():
    """the shape keys through a turn, a scale and an edit of one curve, of a flat mesh and of one with depth"""
    V3 = m('core.vec3').V3
    for depth in (False, True):
        for name in ('turned', 'turned and scaled', 'the curves turned', 'scaled on one axis', 'one curve edited'):
            scene()
            if depth:
                bend('A', lambda x, y, z: (x, y, z + 0.4 * (y - 1) ** 2 * (1 + x)))
                again()
            ob = obj('A'); decorate(ob); rig(ob)
            w, k, turn = work(ob), (setup(ob), offsets(ob)), None
            old = np.array(geometry(ob.data)[0])
            root, P = state()
            edit = m('core.edit')
            item = P.items[ob['hairmesh_id']]
            st = edit.startGizmo(P, edit.gizmoTargets(P, [item.id], []), 'rotate')
            q = edit.gizmoRotation(st.quat, V3(0.6, 0.0, 0.8), 1.1, 'world')
            size = 1.5 if name == 'turned and scaled' else 1.0
            if name in ('turned', 'turned and scaled'):
                gizmo('A', 'rotate', st.pos.clone(), q, V3(size, size, size))
            elif name == 'the curves turned':
                bend('A', lambda x, y, z: (x * np.cos(0.7) - z * np.sin(0.7), y, x * np.sin(0.7) + z * np.cos(0.7)))
                again()
            elif name == 'scaled on one axis':
                gizmo('A', 'scale', st.pos.clone(), st.quat.clone(), V3(1, 1, 2.5))
            else:
                root, P, cs = curves_of('A')
                cs[1].anchors[1].pos.x += 0.02
                commit(root, P); again()
            tag = f'{"depth" if depth else "flat"}, {name}'
            new = np.array(geometry(obj('A').data)[0])
            if not check(f'{tag}: the same vertices, moved', new.shape == old.shape and np.abs(new - old).max() > 1e-3, f'{len(old)} -> {len(new)}'):
                continue
            if name in ('turned', 'turned and scaled'):             # (the model is Y up: (0.6, 0, 0.8) there is (0.6, -0.8, 0) here)
                turn = Matrix.Rotation(1.1, 3, (0.6, -0.8, 0.0)) * size
            elif name == 'the curves turned':
                turn = Matrix.Rotation(-0.7, 3, 'Z')
            elif name == 'scaled on one axis':
                turn = Matrix.Diagonal((1.0, 2.5, 1.0))
            followed(tag, 'A', w, k, turn)


def test_turned():
    """meshes._turned on its own: what must not be taken for a turn"""
    turned = m('blender.meshes')._turned
    rng = np.random.default_rng(1)
    c = rng.random((40, 3))
    R = np.array(Matrix.Rotation(1.0, 3, (1, 2, 3))).T
    def is_id(a, b):
        return np.array_equal(turned(a, b), np.eye(3))
    check('turn: a turn, far from the origin, in float32', np.abs(turned((c + 100).astype(np.float32).astype(float), (c @ R + 100).astype(np.float32).astype(float)) - R).max() < 1e-3)
    mirror = np.diag((-1.0, 1.0, 1.0))
    check('turn: a mirror', np.abs(turned(c, c @ mirror) - mirror).max() < 1e-6)
    axes = np.array(Matrix.Rotation(0.5, 3, (3, 1, 2)))
    scale = axes @ np.diag((1.0, 2.0, 0.5)) @ axes.T
    check('turn: a scale along turned axes', np.abs(turned(c, c @ scale) - scale).max() < 1e-6)
    flat = c * (1.0, 1.0, 0.0)
    lifted = flat.copy(); lifted[:3, 2] += 1.0
    slant = np.eye(3); slant[2, 0] = 0.5
    check('turn: vertices lifted off a flat mesh and back, a slant', is_id(lifted, flat) and is_id(c, c @ slant))
    check('turn: noise', is_id(c, c @ R + rng.random((40, 3)) * 0.01))
    check('turn: moved only', is_id(c, c + 3))
    line = c[:, :1] * (1.0, 2.0, 3.0)
    check('turn: vertices on a line, on one point, too few', is_id(line, line @ R) and is_id(c * 0, c * 0 + 1) and is_id(c[:3], c[:3] @ R) and is_id(c, c * 0))
    check('turn: four or five vertices prove no linear map', is_id(c[:4], rng.random((4, 3))) and is_id(c[:5], c[:5] @ np.diag((1, 2, 3))))


def test_edit_mode():
    for name, move, dz, active in (('same', 0.0, 0.0, 1), ('moved, Basis active', 0.25, 0.0, 0), ('moved, a key active', 0.25, 0.0, 1),
                                   ('moved, a relative key active', 0.25, 0.0, 2), ('a vertex moved there', 0.0, 1.0, None),
                                   ('a vertex of the Basis moved there', 0.0, 1.0, 0)):
        scene()
        ob = obj('A'); decorate(ob, keys=active is not None)
        if active is not None:
            rig(ob); ob.active_shape_key_index = active
        w, k, ks = work(ob), keys(ob), active is not None and (setup(ob), offsets(ob))
        if move:
            shift('A', dx=move)
        convert()
        edit_mode(obj('A'))
        ob = obj('A')
        if dz:
            bm = bmesh.from_edit_mesh(ob.data); bm.verts.ensure_lookup_table(); bm.verts[0].co.z += dz
            bmesh.update_edit_mesh(ob.data)
        in_edit = ob.data.is_editmode
        confirm()
        ob = obj('A')
        check(f'edit mode, {name}: it is still in Edit Mode', in_edit and ob.data.is_editmode)
        for again_there in (False, True):                           # (in and out once more: the keys hold)
            if again_there:
                bpy.ops.object.mode_set(mode='EDIT')
            bpy.ops.object.mode_set(mode='OBJECT')
            tag = f'edit mode, {name}{", once more" if again_there else ""}'
            if name == 'same' or not ks:
                kept(f'{tag}: the work stays', 'A', w, k)
            else:
                followed(tag, 'A', w, ks)


def test_edit_goes_on():
    """the active key is still the one being edited after Confirm, also when another object with the same mesh is in Edit Mode"""
    for shared in (False, True):
        scene()
        ob = obj('A'); decorate(ob); ob.active_shape_key_index = 1
        off = offsets(ob)['Wave']
        shift('A', dx=0.25)
        convert()
        ob = there = obj('A')
        if shared:
            there = bpy.data.objects.new('Mirror', ob.data)
            bpy.context.scene.collection.objects.link(there)
            ob.active_shape_key_index = 0; there.active_shape_key_index = 1
        edit_mode(there)
        confirm()
        bm = bmesh.from_edit_mesh(there.data); bm.verts.ensure_lookup_table()
        at = np.array(bm.verts[1].co)
        bm.verts[1].co.z += 1.0
        bmesh.update_edit_mesh(there.data)
        bpy.ops.object.mode_set(mode='OBJECT')
        g, now = expected('A'), offsets(obj('A'))['Wave']
        tag = 'edit mode, the mesh of another object' if shared else 'edit mode'
        check(f'{tag}: the active key is shown and edited on', np.abs(at - g[0][1] - off[1]).max() < 1e-5 and geometry(obj('A').data) == g
              and np.abs(now[1] - off[1] - (0, 0, 1)).max() < 1e-5 and np.abs(np.delete(now - off, 1, 0)).max() < 1e-5, f'{at}')


def test_edit_undo():
    """Ctrl+Z and Ctrl+Shift+Z of a Confirm made in Edit Mode"""
    for stretch, dx in ((2.0, 0.0), (1.0, 0.25)):
        scene()
        decorate(obj('A'))
        w, k, old = work(obj('A')), keys(obj('A')), geometry(obj('A').data)
        shift('A', dx=dx, stretch=stretch); convert()
        bpy.ops.ed.undo_push(message='Convert')
        edit_mode(obj('A')); bpy.ops.ed.undo_push(message='Edit Mode')
        confirm(); bpy.ops.ed.undo_push(message='Confirm')
        new = expected('A')
        tag = f'edit mode, {"new faces" if stretch > 1 else "moved"}'
        bpy.ops.ed.undo()
        in_edit = obj('A').mode == 'EDIT'
        if in_edit:
            bpy.ops.object.mode_set(mode='OBJECT')
        ob = obj('A')
        check(f'{tag}, undo', in_edit and state()[1].conv is not None and not diff(w, work(ob)) and keys(ob) == k and geometry(ob.data) == old,
              f'mode={in_edit}, conv={state()[1].conv is not None}, diff={diff(w, work(ob))}, keys={keys(ob) == k}, geometry={geometry(ob.data) == old}')
        confirm()
        check(f'{tag}, confirmed again', geometry(obj('A').data) == new == expected('A'))
        scene()
        shift('A', dx=dx, stretch=stretch); convert()
        bpy.ops.ed.undo_push(message='Convert')
        edit_mode(obj('A')); bpy.ops.ed.undo_push(message='Edit Mode')
        confirm(); bpy.ops.ed.undo_push(message='Confirm')
        bpy.ops.ed.undo(); bpy.ops.ed.redo()
        if obj('A').mode == 'EDIT':
            bpy.ops.object.mode_set(mode='OBJECT')
        check(f'{tag}, redo', state()[1].conv is None and geometry(obj('A').data) == new)


def test_edit_refill():
    """new vertices or faces for a mesh in Edit Mode, alone or with another object"""
    for how in ('longer', 'longer, with keys', 'a face deleted there', 'longer, two objects in Edit Mode'):
        for option in (False, True):
            scene()
            bpy.context.scene.hairmesh.one_smoothing_group = option
            decorate(obj('A'), keys='keys' in how)
            other = None
            if 'longer' in how:
                shift('A', stretch=2.0)
            convert()
            if 'two' in how:
                me = bpy.data.meshes.new('Body'); me.from_pydata([(0, 0, 0), (1, 0, 0), (0, 1, 0)], [], [(0, 1, 2)])
                other = bpy.data.objects.new('Body', me)
                bpy.context.scene.collection.objects.link(other)
                other.select_set(True)
            edit_mode(obj('A'))
            if other:
                assert other.mode == 'EDIT'
                bm = bmesh.from_edit_mesh(other.data); bm.verts.ensure_lookup_table(); bm.verts[0].co.z = 3.0
                bmesh.update_edit_mesh(other.data)
            if 'deleted' in how:
                bm = bmesh.from_edit_mesh(obj('A').data); bm.faces.ensure_lookup_table()
                bmesh.ops.delete(bm, geom=[bm.faces[0]], context='FACES_ONLY')
                bmesh.update_edit_mesh(obj('A').data)
            confirm()
            ob = obj('A')
            tag = f'edit mode, {how}, One Smoothing Group {"on" if option else "off"}'
            check(f'{tag}: made again there', ob.data.is_editmode and geometry(ob.data) == expected('A')
                  and ob['hairmesh_token'] == state()[1].items[ob['hairmesh_id']].token)
            bpy.ops.object.mode_set(mode='OBJECT')
            ob = obj('A')
            check(f'{tag}: so it is out of it', geometry(ob.data) == expected('A') and keys(ob) is None and not ob.data.uv_layers
                  and {p.use_smooth for p in ob.data.polygons} == {option})
            if other:
                check(f'{tag}: the other object is as it was edited', other.mode == 'OBJECT' and other.data.vertices[0].co.z == 3.0 and len(other.data.polygons) == 1)
            w, k = work(ob), keys(ob)
            again()
            kept(f'{tag}: and stays', 'A', w, k)


def test_pending():
    """a preview is no user's work: an edit makes it again whole"""
    scene()
    shift('A', dx=0.25); convert()
    root, P = state()
    pid = P.conv['entries'][0]
    ob = m('blender.meshes').mesh_objects(root, clean=False)[pid]
    ob.data.uv_layers.new(name='UVMap')
    old = geometry(ob.data)
    shift('A', dx=0.25)
    root, P = state()
    ob = m('blender.meshes').mesh_objects(root, clean=False)[pid]
    check('pending: made again', geometry(ob.data)[0] != old[0] and not ob.data.uv_layers and ob['hairmesh_token'] == P.items[pid].token)


def test_shared():
    scene()
    ob = obj('A'); decorate(ob, keys=False)
    w = work(ob)
    copy = bpy.data.objects.new('Mirror', ob.data)                  # (the user's, with the same data)
    bpy.context.scene.collection.objects.link(copy)
    again()
    ob = obj('A')
    kept('shared data: the same result stays', 'A', w)
    shift('A', dx=0.25)
    again()
    kept('shared data: moved', 'A', w)
    copy = bpy.data.objects['Mirror']
    check('shared data: still shared, the copy follows as with a refill', copy.data == obj('A').data and copy.data.users == 2)


def test_cancel():
    scene()
    ob = obj('A'); decorate(ob)
    w, k, g = work(ob), keys(ob), geometry(ob.data)
    shift('A', dx=0.25)
    convert()
    bpy.ops.hairmesh.cancel_conversion()
    ob = obj('A')
    check('cancel: the confirmed mesh is untouched', not diff(w, work(ob)) and keys(ob) == k and geometry(ob.data) == g and ob.name == 'A mesh', ob.name)


def test_undo():
    scene()
    decorate(obj('A'))
    w, k = work(obj('A')), keys(obj('A'))
    shift('A', dx=0.25)
    old = geometry(obj('A').data)
    bpy.ops.ed.undo_push(message='Work')
    convert(); bpy.ops.ed.undo_push(message='Convert')
    confirm(); bpy.ops.ed.undo_push(message='Confirm')
    new = geometry(obj('A').data)
    k2 = keys(obj('A'))
    check('undo: the confirm moved the mesh', new != old and k2 != k)
    bpy.ops.ed.undo()
    ob = obj('A')
    check('undo: the mesh before Confirm', not diff(w, work(ob)) and keys(ob) == k and geometry(ob.data) == old and state()[1].conv is not None)
    bpy.ops.ed.redo()
    kept('redo: the confirmed one', 'A', w, k2)
    check('redo: its coordinates', geometry(obj('A').data) == new)
    bpy.ops.ed.undo(); bpy.ops.ed.undo()
    ob = obj('A')
    check('undo twice: before Convert', not diff(w, work(ob)) and keys(ob) == k and geometry(ob.data) == old and state()[1].conv is None)
    again()
    kept('undo, then converted again', 'A', w, k2)


def test_validate():
    """a result Blender's validate changes: the same face twice, a face with a repeated vertex, a coordinate not finite"""
    M, V3, MS = m('core.model'), m('core.vec3').V3, m('blender.meshes')
    pos = [V3(0, 0, 0), V3(1, 0, 0), V3(1, 1, 0), V3(0, 1, 0), V3(2, 0, 0), V3(float('nan'), 0, 0)]
    data = M.MeshData(pos=pos, faces=[[0, 1, 2, 3], [0, 1, 2, 3], [1, 4, 4, 2], [3, 4, 5]])
    me = bpy.data.meshes.new('bad'); ob = bpy.data.objects.new('bad', me)
    MS._fill(me, data)
    check('validate: it drops a face', len(me.polygons) == 2, f'{len(me.polygons)} faces')
    me.uv_layers.new(name='UVMap')
    check('validate: the same result is the same', MS._keep(ob, data) and len(me.uv_layers) == 1)
    data.faces[2] = [1, 4, 2, 5]
    check('validate: another one is not', not MS._keep(ob, data))
    M2 = M.MeshData(pos=[V3(i, i * i, 0) for i in range(7)], faces=[[0, 1, 2, 3], [4, 5, 6]])
    MS._fill(me, M2)
    M2.faces = [[0, 1, 2], [3, 4, 5, 6]]
    check('faces that differ only in where one ends: not the same', len(me.edges) == 7 and not MS._keep(ob, M2))
    check('no data, not a mesh: refilled', not MS._keep(ob, None) and not MS._keep(state()[0], data))


def test_transform():
    """a confirmed mesh dragged"""
    V3, edit = m('core.vec3').V3, m('core.edit')

    def move():
        _root, P = state()
        st = edit.startGizmo(P, edit.gizmoTargets(P, [obj('A')['hairmesh_id']], []), 'translate')
        gizmo('A', 'translate', st.pos.clone().add(V3(0.5, 0, 0)), st.quat.clone(), V3(1, 1, 1))
    scene()
    ob = obj('A'); decorate(ob); rig(ob)
    w, k, saw = work(ob), (setup(ob), offsets(ob)), shown(ob)
    move()
    followed('transform', 'A', w, k)
    check('transform: it shows there', np.abs(shown(obj('A')) - saw - (0.5, 0, 0)).max() < 1e-5)
    for what, context in (('a face', 'FACES_ONLY'), ('a vertex', 'VERTS')):
        scene()
        ob = obj('A'); decorate(ob)
        bm = bmesh.new(); bm.from_mesh(ob.data); bm.verts.ensure_lookup_table(); bm.faces.ensure_lookup_table()
        bmesh.ops.delete(bm, geom=[bm.faces[0] if context == 'FACES_ONLY' else bm.verts[0]], context=context)
        bm.to_mesh(ob.data); bm.free()
        saw, w, (co, fs) = shown(ob), work(ob), geometry(ob.data)
        move()
        ob = obj('A')
        check(f'transform, {what} deleted before: it moves as it is', not diff(w, work(ob)) and geometry(ob.data)[1] == fs != expected('A')[1]
              and np.abs(np.array(geometry(ob.data)[0]) - co - (0.5, 0, 0)).max() < 1e-6 and np.abs(shown(ob) - saw - (0.5, 0, 0)).max() < 1e-5)


def pick(ids):
    S = m('blender.select')
    S.store(bpy.context.scene.hairmesh, S.Selection(list(ids), []))


def run(op, ids=None, **how):
    """an operator of the add-on on the selection `ids`, as a tool or a script runs it"""
    if ids is not None:
        pick(ids)
    assert getattr(bpy.ops.hairmesh, op)(**how) == {'FINISHED'}, (op, how)


def group_id(name):
    return next(i.id for i in state()[1].items.values() if i.type == 'group' and i.name == name)


def item(group):
    """the confirmed mesh item of a group: to drag the mesh alone"""
    return [obj(group)['hairmesh_id']]


def model(group='A'):
    """the coordinates the item says, with nothing of the object"""
    _root, P = state()
    return np.array([m('blender.coords').to_blender(p) for p in P.items[obj(group)['hairmesh_id']].data.pos], np.float32).astype(np.float64)


def current(ob):
    ks = ob.data.shape_keys
    return np.array([d.co[:] for d in (ks.reference_key.data if ks else ob.data.vertices)], np.float64)


def one_wall(depth=0.4, keyed=True):
    """scene() with the wall of A bent (`depth`; 0: flat); a key 'Wave' whose offsets have every direction"""
    scene()
    bend('A', lambda x, y, z: (x, y, depth and z + depth * (y - 1) ** 2 * (1 + x)))
    again()
    ob = obj('A')
    if keyed:
        ob.shape_key_add(name='Basis'); k = ob.shape_key_add(name='Wave')
        for i, d in enumerate(k.data):
            d.co.x += 0.1; d.co.y += 0.03; d.co.z += 0.05 * (i % 3)
    return ob


def by_hand(ob, dz):
    """vertex 0 of the Basis moved in Edit Mode, as a user does"""
    ob.active_shape_key_index = 0
    edit_mode(ob)
    bm = bmesh.from_edit_mesh(ob.data); bm.verts.ensure_lookup_table(); bm.verts[0].co.z += dz
    bmesh.update_edit_mesh(ob.data)
    bpy.ops.object.mode_set(mode='OBJECT')


def subdivide(ob):
    """a cut through every face, and a face deleted"""
    edit_mode(ob)
    bpy.ops.mesh.select_all(action='SELECT'); bpy.ops.mesh.subdivide()
    bm = bmesh.from_edit_mesh(ob.data); bm.faces.ensure_lookup_table()
    bmesh.ops.delete(bm, geom=[bm.faces[0]], context='FACES_ONLY')
    bmesh.update_edit_mesh(ob.data)
    bpy.ops.object.mode_set(mode='OBJECT')


def spin(degrees):
    """a turn about Z: (the operator, its settings, the matrix)"""
    return 'rotate_anchors', {'axis': 'Z', 'value': degrees}, np.array(Matrix.Rotation(np.radians(degrees), 3, 'Z'))


def size(x, y, z):
    """scale factors along the axes of the project (Y up)"""
    return 'scale_anchors', {'scale': (x, y, z)}, np.diag((x, z, y)).astype(float)


def by_gizmo(op, how):
    """the same drag with the gizmo, which also runs in Edit Mode"""
    if op == 'rotate_anchors':
        return {'mode': 'ROTATE', 'axis': how['axis'], 'angle': np.radians(how['value'])}
    return {'mode': 'TRANSLATE' if op == 'grab_anchors' else 'SCALE', **how}


def keys_are(name, want, tol=2e-5):
    ob = obj('A')
    now = offsets(ob)['Wave'] if ob.data.shape_keys else None
    err = np.abs(now - want).max() if now is not None and now.shape == want.shape else None
    return check(name, err is not None and err < tol, f'error {err}')


def shows_model(name):
    ob = obj('A')
    _root, P = state()
    return check(name, geometry(ob.data) == expected('A') and np.array_equal(current(ob), model())
                 and ob['hairmesh_token'] == P.items[ob['hairmesh_id']].token)


def walls(xs, z=lambda y: 0.2 * y):
    """one group 'A' with a loose wall at each x, converted and confirmed: [(wall, its curves)]"""
    bpy.ops.wm.read_homefile(use_empty=True)
    edit, G = m('core.edit'), m('core.groups')
    P = edit.new_project()
    P.settings.step = 0.5
    g = G.createGroup(P, None, 'A')
    if g.id not in P.settings.convChecked:
        P.settings.convChecked.append(g.id)
    ids = [wall(P, g.id, x, z) for x in xs]
    root, _stats = m('blender.scene_build').build_project(bpy.context, P, import_head=False, curve_objects=False)
    bpy.context.view_layer.objects.active = root
    m('blender.live').update(bpy.context, root)
    again()
    return ids


def ring(segs):
    """as walls(): a closed lock of as many walls, each with its Width Segments"""
    bpy.ops.wm.read_homefile(use_empty=True)
    edit, G, V3 = m('core.edit'), m('core.groups'), m('core.vec3').V3
    P = edit.new_project()
    P.settings.step = 0.5
    g = G.createGroup(P, None, 'A')
    P.settings.convChecked[:] = [g.id]
    cs = []
    for t in np.arange(len(segs)) * 2 * np.pi / len(segs):
        c = edit.makeCurve(P, g.id)
        c.anchors = [edit.newAnchor(P, V3(float(np.cos(t)), y, float(np.sin(t)))) for y in (0.0, 1.0, 2.0)]
        c.dirty = True
        cs.append(c)
    ids = []
    for i, n in enumerate(segs):
        s = m('core.walls').makeSurface(P, cs[i], cs[(i + 1) % len(cs)])
        s.p['segs'] = n
        ids.append((s.id, [s.a, s.b]))
    root, _stats = m('blender.scene_build').build_project(bpy.context, P, import_head=False, curve_objects=False)
    bpy.context.view_layer.objects.active = root
    m('blender.live').update(bpy.context, root)
    again()
    return ids


def wall(P, gid, x, z=lambda y: 0.2 * y):
    edit, V3 = m('core.edit'), m('core.vec3').V3
    cs = []
    for dx in (0.0, 0.6):
        c = edit.makeCurve(P, gid)
        c.anchors = [edit.newAnchor(P, V3(x + dx, y, z(y))) for y in (0.0, 1.0, 2.0)]
        c.dirty = True
        cs.append(c)
    return m('core.walls').makeSurface(P, *cs).id, [c.id for c in cs]


def arch(y):
    return 0.4 * (y - 1) ** 2


def map_place(ob):
    """a UV map and weights that say where each vertex is"""
    uv = ob.data.uv_layers.new(name='Place')
    vs = ob.data.vertices
    for d, l in zip(uv.data, ob.data.loops):
        d.uv = (vs[l.vertex_index].co.x / 10 + 0.5, vs[l.vertex_index].co.z / 4)
    vg = ob.vertex_groups.new(name='Place')
    for v in vs:
        vg.add([v.index], v.co.x / 10 + 0.5, 'REPLACE')


def grab(anchor, d):
    """one anchor moved with G"""
    S = m('blender.select')
    S.store(bpy.context.scene.hairmesh, S.Selection([], [anchor]))
    assert bpy.ops.hairmesh.grab_anchors(delta=d) == {'FINISHED'}


def grab_curve(curve, i, d):
    """anchor `i` of a curve (an id, or which of group A's) moved with G"""
    _root, P, cs = curves_of('A')
    grab((cs[curve] if curve < len(cs) else P.items[curve]).anchors[i].id, d)


def misplaced(dx=0.0, dz=0.0):
    """how far what map_place put is from where it belongs, on a mesh moved by dx, dz since; None: made again"""
    ob = obj('A')
    if not ob.data.uv_layers:
        return None
    vs = ob.data.vertices
    return max([abs(a - b) for d, l in zip(ob.data.uv_layers['Place'].data, ob.data.loops)
                for a, b in zip(d.uv, ((vs[l.vertex_index].co.x - dx) / 10 + 0.5, (vs[l.vertex_index].co.z - dz) / 4))]
               + [abs(v.groups[0].weight - (v.co.x - dx) / 10 - 0.5) for v in vs])


def in_place(name, **moved):
    off = misplaced(**moved)
    return check(name, off is not None and off < 1e-5, f'{off}')


def sources():
    return list(state()[1].items[obj('A')['hairmesh_id']].srcSurfs)


def test_other_part():
    """K1: as many vertices and the same faces, but of another wall, or of the other end of it: made again"""
    walls((-3.0, 0.0, 3.0)); map_place(obj('A')); again()
    in_place('other part: nothing changed, kept')
    ids = walls((-3.0, 0.0, 3.0)); map_place(obj('A'))
    was, co = sources(), sorted(geometry(obj('A').data)[0])
    pick([ids[2][0]])
    moved = [bpy.ops.hairmesh.outliner_move(up=True) for _ in range(3)]
    again()
    check('other part: a wall moved up in the Outliner', {'FINISHED'} in moved and sources() != was and sorted(sources()) == sorted(was)
          and sorted(geometry(obj('A').data)[0]) == co and misplaced() is None, f'{was} -> {sources()}, {misplaced()}')
    ids = walls((-3.0, 0.0, 3.0)); map_place(obj('A')); n = len(obj('A').data.vertices)
    run('delete_selected', [ids[0][0], *ids[0][1]])
    root, P = state()
    wall(P, group_id('A'), 1.5)
    commit(root, P); again()
    check('other part: a wall deleted, another drawn', len(obj('A').data.vertices) == n and misplaced() is None, f'{misplaced()}')
    ids = walls((0.0,), arch); map_place(obj('A')); co, fs = geometry(obj('A').data)
    run('reverse_curves', ids[0][1])
    again()
    now = geometry(obj('A').data)
    check('other part: the curves of a symmetric wall reversed', np.abs(np.array(sorted(now[0])) - sorted(co)).max() < 1e-4 and now[1] == fs
          and misplaced() is None, f'{misplaced()}')
    for name, op, how in (('moved', 'grab_anchors', {'delta': (0.7, 0.0, 0.3)}), ('turned', 'rotate_anchors', {'axis': 'Z', 'value': 30.0})):
        ids = walls((0.0,), arch); map_place(obj('A'))
        run(op, item('A'), **how)
        run('reverse_curves', ids[0][1]); again()
        check(f'other part: reversed after the mesh alone was {name}', misplaced() is None, f'{misplaced()}')


def test_laid_out():
    """the same walls, their vertices in another order: a Container, a curve reversed. Seen also when a curve was edited
    since, which hides it from any look at the shapes"""
    for which in ('A', 'S'):
        for edited in (False, True):
            bpy.ops.wm.read_homefile(use_empty=True)
            edit, G = m('core.edit'), m('core.groups')
            P = edit.new_project()
            P.settings.step = 0.5
            g = G.createGroup(P, None, 'A')
            first = wall(P, g.id, -3.0)
            sub = G.createGroup(P, g.id, 'S')
            wall(P, sub.id, 0.0); wall(P, g.id, 3.0)
            P.settings.convChecked[:] = [g.id]
            gid = {'A': g.id, 'S': sub.id}[which]
            root, _stats = m('blender.scene_build').build_project(bpy.context, P, import_head=False, curve_objects=False)
            bpy.context.view_layer.objects.active = root
            m('blender.live').update(bpy.context, root)
            again()
            map_place(obj('A')); was, n = sources(), len(obj('A').data.vertices)
            pick([gid]); bpy.context.scene.hairmesh.group_container = True
            if edited:
                grab(state()[1].items[first[1][0]].anchors[2].id, (0.02, 0.0, 0.0))
            again()
            check(f'laid out: Container on {which}{", a curve edited" if edited else ""}, made again',
                  sources() == was and len(obj('A').data.vertices) == n and misplaced() is None, f'{misplaced()}')
            map_place(obj('A')); again()
            in_place(f'laid out: Container on {which}{", a curve edited" if edited else ""}, converted once more')
    for name, z in (('arch', arch), ('leaning arch', lambda y: arch(y) + 0.2 * y), ('flat', lambda y: 0.0)):
        for d in (0.0, 0.02, 0.3):
            ids = walls((0.0,), z); map_place(obj('A'))
            run('reverse_curves', ids[0][1])
            if d:
                grab(state()[1].items[ids[0][1][1]].anchors[1].id, (d, 0.0, 0.0))
            again()
            check(f'laid out: {name} reversed, then an anchor moved by {d}: made again', misplaced() is None, f'{misplaced()}')
    ids = walls((-3.0, 0.0, 3.0), arch); map_place(obj('A'))
    run('reverse_curves', ids[1][1]); grab(state()[1].items[ids[0][1][0]].anchors[2].id, (0.02, 0.0, 0.0)); again()
    check('laid out: one wall reversed, another edited: made again', misplaced() is None, f'{misplaced()}')
    ids = walls((0.0,), arch); map_place(obj('A'))
    run('reverse_curves', ids[0][1]); run('reverse_curves', ids[0][1]); run('grab_anchors', ids[0][1], delta=(0.0, 0.3, 0.0)); again()
    in_place('laid out: reversed twice and moved, kept', dz=0.3)
    for segs, new in (([4, 1, 1, 1], [1, 1, 4, 1]), ([2, 3, 2], [3, 2, 2])):   # (a closed lock is one grid: as many columns in all)
        for change in (False, True):
            ids = ring(segs); map_place(obj('A')); n = len(obj('A').data.vertices)
            if change:
                root, P = state()
                for (wid, _c), s in zip(ids, new):
                    m('core.walls').setWallProp(P, P.items[wid], 'segs', s)
                m('blender.session').save_project(root, P); m('blender.live').update(bpy.context, root)
            again()
            check(f'laid out: a closed lock, {segs} columns{f" to {new}: made again" if change else ": kept"}',
                  (misplaced() is None) == change and len(obj('A').data.vertices) == n, f'{misplaced()}')
    for moved in (False, True):                                     # (a mesh converted before fork.41 does not say how it is laid out)
        ids = walls((0.0,), arch); map_place(obj('A'))
        root, P = state(); P.items[item('A')[0]].srcOrder = None; m('blender.session').save_project(root, P)
        if moved:
            run('grab_anchors', ids[0][1], delta=(0.0, 0.3, 0.0))
        again()
        check(f'laid out: a mesh of an older version{", moved: made again" if moved else ", the same: kept"}', (misplaced() is None) == moved, f'{misplaced()}')
        if moved:
            map_place(obj('A'))
        run('grab_anchors', ids[0][1], delta=(0.0, 0.3, 0.0)); again()
        in_place(f'laid out: and from then on it says{", moved" if moved else ""}', dz=0.3)


def test_mirror_plane():
    """fork.43: a wall in the mirror plane of a symmetric group has no image, so the image is of the other wall; they change places: as
    many vertices, the same faces, the image of another wall"""
    for weld in (False, True):
        for case in ('the same', 'moved', 'changed places', 'an older version', 'an older version, moved'):
            bpy.ops.wm.read_homefile(use_empty=True)
            edit, V3 = m('core.edit'), m('core.vec3').V3
            P = edit.new_project(); P.settings.step = 0.5
            g = m('core.groups').createGroup(P, None, 'A'); g.sym = {'on': True, 'axis': 'x', 'weld': weld}
            P.settings.convChecked[:] = [g.id]; ids = []

            def curve(parent, x, z):
                c = edit.makeCurve(P, parent); c.anchors = [edit.newAnchor(P, V3(x, y, z)) for y in (0.0, 1.0, 2.0)]; c.dirty = True
                return c
            for x in (0.0, -1.0):
                cs = [curve(g.id, x, z) for z in (0.2, 0.7)]; m('core.walls').makeSurface(P, *cs); ids.append([c.id for c in cs])
            curve(None, -3.0, 0.0); curve(None, 3.0, 0.0)
            P.S = m('core.hairmesh_io').load_project_text(m('core.hairmesh_io').project_file_text(P)).S   # (the plane at x = 0)
            root, _stats = m('blender.scene_build').build_project(bpy.context, P, import_head=False, curve_objects=False)
            bpy.context.view_layer.objects.active = root; m('blender.live').update(bpy.context, root)
            again(); map_place(obj('A')); n = len(obj('A').data.vertices)
            if case.startswith('an older version'):
                root, P = state(); x = P.items[item('A')[0]]; x.srcOrder = {k: v for k, v in x.srcOrder.items() if k != 'mirror'}; m('blender.session').save_project(root, P)
            if case.endswith('moved'):
                run('grab_anchors', [i for cs in ids for i in cs], delta=(0.0, 0.3, 0.0))
            elif case == 'changed places':
                run('grab_anchors', ids[0], delta=(-1.0, 0.0, 0.0)); run('grab_anchors', ids[1], delta=(1.0, 0.0, 0.0))
            again()
            name = f'mirror plane, Weld Seam {weld}: {case}'
            if case in ('the same', 'moved', 'an older version'):
                in_place(f'{name}, kept', dz=0.3 if case == 'moved' else 0.0)
            else:
                check(f'{name}, made again', misplaced() is None and len(obj('A').data.vertices) == n, f'{misplaced()}')


def test_same_part():
    """moves that put vertices where others were, and are still the same part: kept"""
    walls((0.0,), lambda y: 0.0); map_place(obj('A'))
    rows = sorted({round(c[2], 5) for c in geometry(obj('A').data)[0]}); step = rows[1] - rows[0]
    old = {tuple(np.round(c, 3)) for c in geometry(obj('A').data)[0]}
    bend('A', lambda x, y, z: (x, y + step, z)); again()
    both = old & {tuple(np.round(c, 3)) for c in geometry(obj('A').data)[0]}
    check('same part: vertices where the next row was', len(both) >= len(old) / 2, f'{len(both)} of {len(old)}')
    in_place('same part: slid by one of its own rows', dz=step)
    walls((-3.0, 0.0, 3.0)); map_place(obj('A'))
    bend('A', lambda x, y, z: (x + 3.0, y, z)); again()
    in_place('same part: every wall where the next one was', dx=3.0)
    for name, z in (('flat', lambda y: 0.0), ('arch', arch)):
        walls((0.0,), z); map_place(obj('A'))
        run('gizmo_drag', item('A'), mode='ROTATE', axis='Y', angle=np.pi)
        mid = misplaced()
        again()
        check(f'same part: the mesh alone turned half way round, {name}', mid is not None and mid > 0.1)
        in_place(f'same part: it turned half way round, converted again, {name}')


def normals(ob):
    at = ob.data.attributes.get('custom_normal')
    return None if at is None else np.array([d.vector[:] for d in at.data], np.float64)


def free_normals(ob, domain='POINT'):
    at = ob.data.attributes.new('custom_normal', 'FLOAT_VECTOR', domain)
    n = np.random.default_rng(2).random((len(at.data), 3)) + 0.1
    at.data.foreach_set('vector', (n / np.linalg.norm(n, axis=1, keepdims=True)).astype(np.float32).ravel())
    return normals(ob)


def normals_are(name, want):
    now = normals(obj('A'))
    if now is not None:                                             # (what a subdivision puts between two is shorter)
        now = now / np.linalg.norm(now, axis=1, keepdims=True)
    err = np.abs(now - want).max() if now is not None and now.shape == want.shape else None
    return check(name, err is not None and err < 1e-5, f'error {err}')


def turned_normals(n, true):
    """the inverse transpose, on the side the faces have (a mirror turns them over)"""
    n = n @ np.linalg.inv(true) * np.sign(np.linalg.det(true))
    return n / np.linalg.norm(n, axis=1, keepdims=True)


def move_a_curve():
    root, P, cs = curves_of('A')
    cs[1].anchors[1].pos.x += 0.02
    commit(root, P)


def test_normals():
    """K2: free custom normals turn with the mesh, the others follow the faces"""
    for keyed in (False, True):
        for name, (op, how, true) in (('turned', spin(90)), ('scaled on one axis', size(1, 1.5, 1)), ('mirrored', size(-1, 1, 1))):
            for domain in ('POINT', 'CORNER'):
                ob = one_wall(keyed=keyed); n = free_normals(ob, domain)
                tag = f'normals, {name}, {domain}, {"with" if keyed else "no"} keys'
                run(op, item('A'), **how)
                normals_are(tag, turned_normals(n, true))
                again()
                normals_are(f'{tag}, converted again: as before', n)
    n = free_normals(one_wall(0.0))
    shift('A', dx=0.25); again()
    check('normals: only moved', np.array_equal(normals(obj('A')), n))
    free_normals(one_wall()); move_a_curve(); again()
    check('normals: a curve edited, automatic again', not obj('A').data.has_custom_normals and obj('A').data.shape_keys is not None)
    ob = one_wall(); ob.data.normals_split_custom_set([(0.3, 0.2, 0.93)] * len(ob.data.loops))
    kind = ob.data.attributes['custom_normal'].data_type
    n = np.array([c.vector[:] for c in ob.data.corner_normals])
    op, how, true = spin(90)
    run(op, item('A'), **how)
    now = np.array([c.vector[:] for c in obj('A').data.corner_normals])
    check('normals: relative to the faces', kind == 'INT16_2D' and np.abs(now - n @ true.T).max() < 1e-3, kind)
    ob = one_wall(); n = free_normals(ob); ob.active_shape_key_index = 1
    edit_mode(ob); run('gizmo_drag', item('A'), **by_gizmo(op, how))
    in_edit = obj('A').data.is_editmode
    bpy.ops.object.mode_set(mode='OBJECT')
    check('normals: still in Edit Mode', in_edit)
    normals_are('normals: turned in Edit Mode', turned_normals(n, true))
    move_a_curve(); convert(); edit_mode(obj('A')); confirm()
    bpy.ops.object.mode_set(mode='OBJECT')
    check('normals: a curve edited, Confirm in Edit Mode', not obj('A').data.has_custom_normals and obj('A').data.shape_keys is not None)


def test_drags():
    """C1, C3, C6, K3, K4, K5: the keys through drags of the mesh alone or of its group: the matrix, never a guess"""
    for what in ('mesh', 'group'):
        for depth in (0.4, 0.01, 0.0):
            for name, steps in (('R', [spin(90)]), ('S on one axis', [size(2, 1, 1)]), ('S across', [size(1, 1, 3)]),
                                ('R then S', [spin(30), size(1, 1.5, 1)]), ('mirrored', [size(-1, 1, 1)]), ('mirrored across', [size(1, 1, -1)]),
                                ('turned inside out', [size(-1, -1, -1)]), ('thinned and back', [size(1, 1, 0.02), size(1, 1, 50)]),
                                ('to 0.01 and back', [size(0.01, 0.01, 0.01), size(100, 100, 100)])):
                for dz in (0.0, 1e-4, 0.05):
                    ob = one_wall(depth)
                    if dz:
                        by_hand(ob, dz)
                    want, at, faces = offsets(ob)['Wave'], current(ob), geometry(ob.data)[1]
                    for op, how, true in steps:
                        run(op, item('A') if what == 'mesh' else [group_id('A')], **how)
                        want, at = want @ true.T, at @ true.T
                    tag = f'drag the {what}, depth {depth}, a vertex moved by {dz}, {name}'
                    now = current(obj('A'))
                    keys_are(f'{tag}: the keys', want)
                    off = np.abs((now - now.mean(0)) - (at - at.mean(0))).max() if now.shape == at.shape else None
                    check(f'{tag}: the mesh, its faces', off is not None and off < 2e-5 and geometry(obj('A').data)[1] == faces == expected('A')[1], f'{off}')
                    if not dz:
                        shows_model(f'{tag}: exactly the model')


def test_drag_steps():
    """nothing adds up over many drags, G included"""
    want = offsets(one_wall())['Wave']
    for i in range(20):
        op, how, _true = spin(18)
        run(op, item('A'), **how); run('grab_anchors', item('A'), delta=(0.1 * (-1) ** i, 0.03, 0.0))
    keys_are('20 turns and moves: the keys', want)
    shows_model('20 turns and moves: exactly the model')


def test_back_to_the_curves():
    """C2, C3, K3: the mesh alone dragged, then converted again: the keys come back with it"""
    for name, steps in (('G', []), ('R', [spin(90)]), ('R, S on one axis', [spin(90), size(1, 1.5, 1)]), ('R, S on all', [spin(40), size(1.5, 1.5, 1.5)]),
                        ('S on one axis', [size(1, 1.5, 1)]), ('mirrored', [size(-1, 1, 1)]), ('thinned', [size(1, 1, 0.02)])):
        for depth in (0.4, 0.0):
            for curve in (False, True):
                want = offsets(one_wall(depth))['Wave']
                run('grab_anchors', item('A'), delta=(0.2, 0.0, 0.1))
                for op, how, _true in steps:
                    run(op, item('A'), **how)
                if curve:
                    move_a_curve()
                again()
                tag = f'converted again after {name}, depth {depth}{", a curve edited" if curve else ""}'
                keys_are(f'{tag}: the keys', want, 5e-5)
                shows_model(f'{tag}: the mesh')
                again()
                keys_are(f'{tag}: and stay', want, 5e-5)
    for curve in (False, True):                                     # the group: its curves went along, the keys must not come back
        want, faces = offsets(one_wall())['Wave'], geometry(obj('A').data)[1]
        op, how, true = spin(20)
        run(op, [group_id('A')], **how)
        if curve:
            move_a_curve()
        again()
        tag = f'the group turned, converted again{", a curve edited" if curve else ""}'
        check(f'{tag}: the same faces', geometry(obj('A').data)[1] == faces)
        keys_are(f'{tag}: the keys', want @ true.T)
    # small drags, then an anchor moved by more than the drag moved anything: what the drag did is known, not read off the shapes
    kept_keys = {'mesh': 0, 'group': 0, 'curves': 0}
    for what in kept_keys:
        for name, (op, how, true) in (('R 5', spin(5)), ('R 10', spin(10)), ('R -15', spin(-15)), ('S 1.1 on one axis', size(1.1, 1, 1)), ('S 1.2', size(1.2, 1.2, 1.2))):
            for c, i, d in ((0, 1, (0.3, 0.0, 0.0)), (1, 2, (-0.3, 0.0, 0.0)), (1, 1, (0.0, 0.0, 0.25))):
                want = offsets(one_wall())['Wave']
                ids = item('A') if what == 'mesh' else [group_id('A')] if what == 'group' else [k.id for k in curves_of('A')[2]]
                run(op, ids, **how)
                grab_curve(c, i, d); again()
                if obj('A').data.shape_keys is None:                # (other faces: made again)
                    continue
                kept_keys[what] += 1
                keys_are(f'the {what}, {name}, then anchor {i} of curve {c} moved by {d}: the keys', want if what == 'mesh' else want @ true.T, 5e-5)
    check('small drags and edits: enough kept the faces', min(kept_keys.values()) >= 5, f'{kept_keys}')
    # drags of the mesh alone, of the curves alone and of both, mixed; `want`: the turns of the curves
    M_, G_, C_ = 'mesh', 'group', 'curves'
    for steps in (((M_, spin(90)), (G_, spin(20))), ((M_, spin(90)), (M_, size(1, 1.5, 1)), (G_, spin(20))), ((M_, size(1.5, 1, 1)), (G_, spin(20))),
                  ((G_, spin(20)), (M_, spin(30)), (M_, size(1.5, 1, 1))), ((G_, size(1.5, 1, 1)), (M_, spin(20))),
                  ((M_, spin(30)), (G_, size(1.2, 1, 1)), (M_, spin(-50)), (G_, spin(15))), ((M_, spin(90)), (C_, spin(90))), ((C_, spin(20)), (M_, spin(50)), (G_, spin(10)))):
        for curve in (False, True):
            want = offsets(one_wall())['Wave']
            for what, (op, how, true) in steps:
                run(op, item('A') if what == M_ else [group_id('A')] if what == G_ else [k.id for k in curves_of('A')[2]], **how)
                if what != M_:
                    want = want @ true.T
            if curve:
                move_a_curve()
            again()
            tag = f'{", ".join(f"{w} {op[:-8]} {list(how.values())[-1]}" for w, (op, how, _t) in steps)}{", a curve edited" if curve else ""}'
            keys_are(f'{tag}: the keys', want, 5e-5)
            shows_model(f'{tag}: the mesh')
    # the preview alone, after a drag of the mesh or not: it is confirmed where it was left, and goes back at the next Convert
    for first in (None, spin(90)):
        for steps in ([spin(90)], [spin(30), size(1, 1.5, 1)], [size(1, 1.5, 1)]):
            for curve in (False, True):
                want = offsets(one_wall())['Wave']
                if first:
                    run(first[0], item('A'), **first[1])
                if curve:
                    move_a_curve()
                convert()
                there = want
                for op, how, true in steps:
                    run(op, [state()[1].conv['entries'][0]], **how)
                    there = there @ true.T
                confirm()
                tag = f'the preview alone, {" and ".join(op[:-8] for op, *_ in steps)}{", the mesh turned before" if first else ""}{", a curve edited" if curve else ""}'
                keys_are(f'{tag}, confirmed: the keys', there, 5e-5)
                shows_model(f'{tag}, confirmed: the mesh')
                move_a_curve(); again()
                keys_are(f'{tag}, converted again: the keys', want, 5e-5)
                shows_model(f'{tag}, converted again: the mesh')
    want = offsets(one_wall())['Wave']                              # (a preview left behind by its curves is built again: nothing of its drag stays)
    convert(); run('rotate_anchors', [state()[1].conv['entries'][0]], axis='Z', value=40.0); move_a_curve(); confirm()
    keys_are('the preview alone turned, then a curve edited: the keys', want)
    shows_model('the preview alone turned, then a curve edited: the mesh')
    ids = walls((1.0,), arch)                                       # a symmetric group: the half its curves make
    pick([group_id('A')]); bpy.context.scene.hairmesh.group_sym_on = True; again()
    ob = obj('A'); ob.shape_key_add(name='Basis'); k = ob.shape_key_add(name='Wave')
    for d in k.data:
        d.co.x += 0.1; d.co.y += 0.03
    want, mine = offsets(ob)['Wave'], current(ob)[:, 0] > 0
    op, how, true = spin(90)
    run(op, [group_id('A')], **how); again()
    now = offsets(obj('A'))['Wave'] if obj('A').data.shape_keys else None
    check('a symmetric group turned, converted again: the keys of its own half', now is not None and 0 < mine.sum() < len(mine)
          and np.abs(now - want @ true.T)[mine].max() < 5e-5)
    ob = one_wall(); ob.active_shape_key_index = 0                  # an edit of the whole Basis by hand is no drag: the offsets stay as it left them
    want = offsets(ob)['Wave']
    edit_mode(ob)
    bm = bmesh.from_edit_mesh(ob.data); bmesh.ops.transform(bm, matrix=Matrix.Rotation(np.pi / 2, 4, 'Z'), verts=bm.verts)
    bmesh.update_edit_mesh(ob.data)
    bpy.ops.object.mode_set(mode='OBJECT')
    keys_are('the Basis turned by hand: Edit Mode leaves the offsets', want)
    again()
    keys_are('the Basis turned by hand, converted again: the keys', want)
    shows_model('the Basis turned by hand, converted again: the mesh')


def test_flattened():
    """a drag that flattens the mesh has no way back: no error, and the mesh is right after Convert"""
    ob = one_wall(); free_normals(ob); decorate(ob, keys=False)
    w = work(ob)
    run('gizmo_drag', item('A'), mode='SCALE', scale=(1.0, 1.0, 0.0))
    ob = obj('A')
    check('flattened: the mesh, no normals left', min(np.ptp(current(ob), axis=0)) < 1e-5 and normals(ob) is None and np.isfinite(offsets(ob)['Wave']).all())
    again()
    shows_model('flattened, converted again')
    check('flattened, converted again: the work stays', not diff(w, work(obj('A'))) and np.isfinite(offsets(obj('A'))['Wave']).all())


def test_hand_work_moves():
    """C4: vertices, edges and faces made or deleted by hand move along, with what was put on them"""
    for what in ('mesh', 'group'):
        for in_edit in (False, True):
            for name, (op, how, true) in (('G', ('grab_anchors', {'delta': (0.01, 0.0, 0.0)}, np.eye(3))), ('R', spin(90)), ('S', size(1, 1, -2))):
                ob = one_wall()
                subdivide(ob)
                decorate(ob, keys=False)
                w, at, want, faces = work(ob), current(ob) @ true.T, offsets(ob)['Wave'] @ true.T, geometry(ob.data)[1]
                if in_edit:
                    edit_mode(ob)
                pick(item('A') if what == 'mesh' else [group_id('A')])
                if in_edit:
                    run('gizmo_drag', **by_gizmo(op, how))
                else:
                    run(op, **how)
                ob = obj('A')
                still = ob.data.is_editmode == in_edit
                if in_edit:
                    bpy.ops.object.mode_set(mode='OBJECT')
                tag = f'work by hand, the {what}, {name}{", in Edit Mode" if in_edit else ""}'
                now = current(ob)
                check(f'{tag}: moved along', still and now.shape == at.shape and np.ptp(now - at, axis=0).max() < 1e-5 and geometry(ob.data)[1] == faces
                      and not diff(w, work(ob)), f'{len(at)} -> {len(now)} vertices, {diff(w, work(ob))}')
                keys_are(f'{tag}: the keys', want)
                again()
                check(f'{tag}: Convert and Confirm make it again', geometry(obj('A').data) == expected('A'))


def linked(tmp, ob):
    """the mesh of the object swapped for the same one, linked from a library"""
    name = ob.data.name = 'FromLibrary'
    path = os.path.join(tmp, f'lib{len(os.listdir(tmp))}.blend')
    bpy.data.libraries.write(path, {ob.data}, fake_user=True)
    with bpy.data.libraries.load(path, link=True) as (_there, here):
        here.meshes = [name]
    ob.data = here.meshes[0]
    assert ob.data.library is not None and not ob.data.is_editable


def test_linked(tmp):
    """C5: a mesh of a library cannot be written: a copy of this file takes its place first"""
    def is_model():
        ob = obj('A')
        _root, P = state()
        return ob.data.library is None and geometry(ob.data) == expected('A') and ob['hairmesh_token'] == P.items[ob['hairmesh_id']].token
    ob = one_wall(0.0, keyed=False); decorate(ob); w = work(ob); linked(tmp, ob)
    again()
    check('linked: the same, nothing to write', obj('A').data.library is not None and not diff(w, work(obj('A'))))
    shift('A', dx=0.25); again()
    check('linked: moved', is_model() and not diff(w, work(obj('A'))))
    ob = one_wall(0.0, keyed=False); decorate(ob); w = work(ob); linked(tmp, ob)
    run('grab_anchors', item('A'), delta=(0.5, 0.0, 0.0))
    check('linked: dragged', is_model() and not diff(w, work(obj('A'))))
    ob = one_wall(0.0, keyed=False); decorate(ob); linked(tmp, ob)
    shift('A', stretch=2.0); again()
    check('linked: new faces', is_model() and not obj('A').data.uv_layers)


def test_drag_undo():
    """Ctrl+Z, Ctrl+Shift+Z, what Adjust Last Operation does (undo, then the operator with other settings) and Esc"""
    op, how, true = spin(90)
    op2, how2, true2 = spin(30)
    for name in ('untouched', 'a vertex moved', 'subdivided'):
        ob = one_wall(); free_normals(ob)
        if name == 'a vertex moved':
            by_hand(ob, 0.05)
        elif name == 'subdivided':
            subdivide(ob)
        pick(item('A'))
        bpy.ops.ed.undo_push(message='Work')
        ob = obj('A')
        co, off, n, token = current(ob), offsets(ob)['Wave'], normals(ob), ob['hairmesh_token']

        def as_before():
            ob = obj('A')
            return np.array_equal(current(ob), co) and np.array_equal(offsets(ob)['Wave'], off) and np.array_equal(normals(ob), n) \
                and ob['hairmesh_token'] == token and state()[1].items[item('A')[0]].away is None
        run(op, **how); bpy.ops.ed.undo_push(message='R')
        new = current(obj('A'))
        bpy.ops.ed.undo()
        check(f'{name}, undo', as_before())
        bpy.ops.ed.redo()
        keys_are(f'{name}, redo: the keys', off @ true.T)
        normals_are(f'{name}, redo: the normals', turned_normals(n, true))
        check(f'{name}, redo: the mesh', np.array_equal(current(obj('A')), new))
        bpy.ops.ed.undo()
        run(op2, **how2); bpy.ops.ed.undo_push(message='R again')
        keys_are(f'{name}, adjusted: the keys', off @ true2.T)
        run(op, **how); bpy.ops.ed.undo_push(message='R more')
        keys_are(f'{name}, one more: the keys', off @ true2.T @ true.T)
        bpy.ops.ed.undo(); bpy.ops.ed.undo()
        check(f'{name}, undo twice', as_before())
        check(f'{name}, Esc', getattr(bpy.ops.hairmesh, op)(**how, cancel_=True) == {'CANCELLED'} and as_before())
    root, P = state()                                               # (the modal's: what the objects show meanwhile)
    edit, V3 = m('core.edit'), m('core.vec3').V3
    st = edit.startGizmo(P, edit.gizmoTargets(P, item('A'), []), 'rotate')
    follow = m('blender.ops_gizmo').MeshFollow(root, st)
    follow.show(edit.gizmoMatrix(st, st.pos.clone(), edit.gizmoRotation(st.quat, V3(0, 1, 0), 1.0, 'world'), V3(1, 1, 1)))
    away = obj('A').matrix_basis != Matrix.Identity(4)
    follow.reset()
    check('Esc of the modal: the object goes back, the mesh was not touched', away and obj('A').matrix_basis == Matrix.Identity(4) and as_before())


def test_drag_elsewhere(tmp):
    """an object that does not show the item as it was before the drag: compared and written, as at Confirm"""
    ob = one_wall(keyed=False); decorate(ob); w = work(ob)
    ob['hairmesh_token'] = 'another'
    op, how, _true = spin(90)
    run(op, item('A'), **how)
    shows_model('the token of something else: the model')
    check('the token of something else: the work stays', not diff(w, work(obj('A'))))
    scene()                                                         # two confirmed meshes given the same mesh data
    a, b = obj('A'), obj('B')
    b.data = a.data
    run('grab_anchors', [a['hairmesh_id'], b['hairmesh_id']], delta=(0.5, 0.0, 0.0))
    check('two objects with one mesh: moved once', geometry(obj('A').data) in (expected('A'), expected('B')))
    want = offsets(one_wall())['Wave']
    run(op, item('A'), **how)
    run('scale_anchors', item('A'), scale=(1.0, 1.5, 1.0))
    path = os.path.join(tmp, 'dragged.blend')
    bpy.ops.wm.save_as_mainfile(filepath=path)
    m('blender.session').forget()
    bpy.ops.wm.open_mainfile(filepath=path, load_ui=False)
    m('blender.meshes')._recent.clear()
    move_a_curve(); again()
    keys_are('dragged, saved and opened, a curve edited, converted again: the keys', want)


def main():
    tmp = tempfile.mkdtemp(prefix='hm_keep_')
    pr = bpy.context.preferences
    pr.use_preferences_save = False
    try:
        shutil.copytree(SRC, os.path.join(tmp, 'repo', 'hairmesh'), ignore=shutil.ignore_patterns('__pycache__'))
        repo = pr.extensions.repos.new(name=REPO, module=REPO, custom_directory=os.path.join(tmp, 'repo'), source='USER')
        repo.use_custom_directory = True
        bpy.ops.preferences.addon_enable(module=MODULE)
        for fn, *args in ((test_same, False), (test_same, True), (test_reopen, tmp), (test_moved, False), (test_moved, True),
                          (test_topology,), (test_by_hand,), (test_keys,), (test_follow,), (test_turned,), (test_edit_mode,), (test_edit_goes_on,), (test_edit_undo,), (test_edit_refill,), (test_pending,), (test_shared,), (test_cancel,),
                          (test_undo,), (test_validate,), (test_transform,), (test_other_part,), (test_laid_out,), (test_mirror_plane,), (test_same_part,), (test_normals,),
                          (test_drags,), (test_drag_steps,), (test_back_to_the_curves,), (test_flattened,), (test_hand_work_moves,), (test_drag_undo,),
                          (test_drag_elsewhere, tmp), (test_linked, tmp)):
            try:
                fn(*args)
            except Exception:
                check(f'{fn.__name__} ran', False, traceback.format_exc())
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    bad = [n for ok, n in RESULTS if not ok]
    print(f'SUMMARY pass {len(RESULTS) - len(bad)} / fail {len(bad)}', bad, flush=True)
    if bad or not RESULTS:
        sys.exit(1)


if __name__ == '__main__':
    main()
