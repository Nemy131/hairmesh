# SPDX-License-Identifier: GPL-3.0-or-later
# Fork (Nemy131/hairmesh) 1.2.0+fork.41: Convert and Confirm again keep what the user put on the mesh objects
# (meshes.adopt, meshes._keep). Needs bpy, no window. Blender 5.3.0 only, with a temporary BLENDER_USER_RESOURCES:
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
            elif name == 'scaled on one axis' and depth:
                turn = Matrix.Diagonal((1.0, 2.5, 1.0))             # (a flat one: what it does across the mesh is unknown, the offsets stay)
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
        move()
        ob = obj('A')
        check(f'transform, {what} deleted before: made again, without the keys', keys(ob) is None and geometry(ob.data) == expected('A')
              and np.abs(shown(ob) - np.array(expected('A')[0])).max() < 1e-6)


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
                          (test_undo,), (test_validate,), (test_transform,)):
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
