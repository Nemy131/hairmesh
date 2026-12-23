# SPDX-License-Identifier: GPL-3.0-or-later
# Fork (Nemy131/hairmesh) 1.2.0+fork.43: Convert with Profile strands and flat locks through the operators (the
# geometry itself: test_strand_convert.py). Needs bpy, no window. Blender 5.3.0 only, with a temporary
# BLENDER_USER_RESOURCES:
#   "<Blender 5.3>/blender.exe" -b --factory-startup --python-exit-code 1 --python tests/test_strand_convert_live.py
import sys
sys.dont_write_bytecode = True
import importlib
import json
import os
import shutil
import tempfile
import time
import traceback

import bpy

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.environ.get('HM_SRC') or os.path.join(os.path.dirname(HERE), 'hairmesh')
REPO = 'strand_convert_test'
MODULE = f'bl_ext.{REPO}.hairmesh'
RESULTS = []
SAID = []


def check(name, ok, detail=''):
    RESULTS.append((bool(ok), name))
    print('PASS' if ok else 'FAIL', name, '|', detail, flush=True)
    return ok


def m(name):
    return importlib.import_module(f'{MODULE}.{name}')


def state():
    root = m('blender.session').find_root(bpy.context)
    return root, m('blender.session').get_project(root)


def commit(root, P, ids=None):
    ids = [c.id for c in P.curves()] if ids is None else ids
    for i in ids:
        P.items[i].dirty = True
    m('blender.live').touch(root, ids)
    m('blender.session').save_project(root, P)
    m('blender.live').update(bpy.context, root)


def at(x, z=0.0):
    return [(x + 0.15 * (i % 2), 2.0 - 0.6 * i, z + 0.1 * i) for i in range(4)]


def group(P, name, parent=None, tick=True):
    g = m('core.edit').addItem(P, 'group', parent); g.name = name
    ch = P.settings.convChecked
    if (g.id in ch) != tick:
        ch.append(g.id) if tick else ch.remove(g.id)
    return g


def line(P, g, pts):
    edit, V3 = m('core.edit'), m('core.vec3').V3
    c = edit.makeCurve(P, g.id if g is not None else None)
    c.anchors = [edit.newAnchor(P, V3(*p)) for p in pts]
    return c


def wall(P, g, x):
    return m('core.walls').makeSurface(P, line(P, g, at(x)), line(P, g, at(x + 0.6)))


def strand(P, g, x, **p):
    c = line(P, g, at(x)); m('core.curves').rebuild_dirty(P)
    t = m('core.tube').newTube(P, c, m('core.tube').builtinProfile('Quad'))
    t.p = {**t.p, 'r0': 0.12, 'r1': 0.12, 'r2': 0.07, 'rRef': 0.12, **p}
    t.name = f'Strand {x}'
    return t


def flat(P, g, x):
    c = line(P, g, at(x)); c.name = f'Flat {x}'
    c.rib = {'k': {str(a.id): {'w': 0.15, 'r': 0} for a in c.anchors}, 'smooth': 0.4, 'tip': 0.25, 'view': [0.0, 0.0, 1.0], 'ends': None}
    c.ribDirty = True
    return c


def build(make):
    bpy.ops.wm.read_homefile(use_empty=True)
    P = m('core.edit').new_project(); P.settings.step = 0.4
    make(P)
    root, _stats = m('blender.scene_build').build_project(bpy.context, P, import_head=False, curve_objects=False)
    bpy.context.view_layer.objects.active = root
    m('blender.live').update(bpy.context, root)
    return state()


def scene(outside=True):
    """'A' (ticked): a wall and, in the sub-group 'Sub' (not ticked), a strand and a flat lock; 'B' (ticked): a wall; one more strand
    outside every group"""
    def make(P):
        a = group(P, 'A'); sub = group(P, 'Sub', a.id, tick=False); b = group(P, 'B')
        wall(P, a, 0.0); strand(P, sub, 3.0, bend=15); flat(P, sub, 5.0); wall(P, b, 8.0)
        if outside:
            strand(P, None, 11.0)
    return build(make)


def op(name, **kw):
    r = getattr(bpy.ops.hairmesh, name)(**kw)
    assert r == {'FINISHED'}, (name, r)


def named(P, name):
    return next(i for i in P.items.values() if i.name == name)


def pending(P, name='A'):
    return next(P.items[i] for i in P.conv['entries'] if P.items[P.items[i].parent].name == name)


def mesh_of(P, name='A'):
    return next(i for i in P.of_type('mesh') if not i.pending and P.items[i.parent].name == name)


def bits(item):
    return [(p.x, p.y, p.z) for p in item.data.pos], [tuple(f) for f in item.data.faces]


def shape(item):
    ps, fs = bits(item)
    def turn(f):
        f = [ps[i] for i in f]; k = f.index(min(f))
        return tuple(f[k:] + f[:k])
    return sorted(ps), sorted(turn(f) for f in fs)


def obj(root, item):
    return m('blender.meshes').mesh_objects(root, clean=False)[item.id]


def strands(P):
    """the strands' items inside the groups, with their curves"""
    t = named(P, 'Strand 3.0'); f = named(P, 'Flat 5.0')
    return t, P.items[t.src], f


def eyes(P):
    return {i.visible for i in strands(P)}


def pick(ids):
    from_ = m('core.selection').Selection
    m('blender.select').store(bpy.context.scene.hairmesh, from_(list(ids), []))


# ---------------- tests ----------------

def test_convert():
    root, P = scene()
    ids = set(P.items); SAID.clear()
    op('convert')
    root, P = state()
    a = pending(P); t, c, f = strands(P)
    check('convert: the strands are in the mesh, their items kept', a.srcStrands == [t.id, f.id] and ids <= set(P.items), a.srcStrands)
    check('convert: a mesh per ticked group', len(P.conv['entries']) == 2 and not pending(P, 'B').srcStrands)
    check('convert: the notice counts the one outside', '1 strand outside any group was not converted: drag its curve into a group' in (SAID or [''])[-1], SAID)
    out = named(P, 'Strand 11.0')
    check('convert: the converted hidden, the one outside shown', eyes(P) == {False} and out.visible and P.items[out.src].visible)
    check('convert: the object has the faces', len(obj(root, a).data.polygons) == len(a.data.faces) > 0)
    was = bits(a)
    # the way before: the buttons, then Convert
    root, P = scene()
    pick([named(P, 'Flat 5.0').id]); op('rib_convert', curve=named(P, 'Flat 5.0').id)
    root, P = state(); pick([named(P, 'Strand 3.0').id]); op('convert_tube')
    op('convert'); _root, P = state()
    check('convert: the mesh of the buttons and Convert', not pending(P).srcStrands and shape(pending(P)) == shape(a))
    root, P = scene(outside=False); SAID.clear()
    op('convert')
    check('convert: nothing outside, nothing said', 'outside' not in SAID[-1])
    op('convert'); _root, P = state()
    check('convert again: the same mesh', bits(pending(P)) == was)


def test_nothing():
    def make(P):
        group(P, 'A'); strand(P, None, 0.0)
    _root, P = build(make)
    why = m('blender.convert_op').nothing_to_convert(P)
    check('nothing: the reason names the strand outside', why.startswith('The ticked groups contain no walls or strands') and '1 strand outside any group' in why, why)
    def only(P):
        strand(P, group(P, 'A'), 0.0)
    build(only); op('convert'); root, P = state()
    check('a group of strands alone', len(obj(root, pending(P)).data.polygons) > 0)
    parts, _op = m('blender.ops_groups').tick_parts(P, named(P, 'A'))
    check('the Conversion list counts it', '(1 strand)' in parts, parts)


def test_views():
    scene(); op('convert')
    op('conversion_view', mode='LIVE'); root, P = state()
    check('pending, Live', eyes(P) == {True} and not pending(P).visible)
    op('conversion_view', mode='BAKED'); _root, P = state()
    check('pending, Baked', eyes(P) == {False} and pending(P).visible)
    op('cancel_conversion'); _root, P = state()
    check('Cancel: all back', eyes(P) == {True} and not P.of_type('mesh') and P.conv is None)
    op('convert'); op('confirm_conversion'); root, P = state()
    check('Confirm: the strands stay, hidden', eyes(P) == {False} and mesh_of(P).srcStrands)
    b = m('blender.meshes').banner(P)
    check('the banner names them', 'strands' in b[0], b)
    op('conversion_view', mode='LIVE'); _root, P = state()
    check('confirmed, Live', eyes(P) == {True} and not mesh_of(P).visible)
    op('conversion_view', mode='BAKED'); _root, P = state()
    check('confirmed, Baked', eyes(P) == {False} and mesh_of(P).visible)


def test_undo():
    scene(); bpy.ops.ed.undo_push(message='Scene')
    op('convert'); bpy.ops.ed.undo_push(message='Convert')
    src = list(pending(state()[1]).srcStrands); made = bits(pending(state()[1]))
    op('confirm_conversion'); bpy.ops.ed.undo_push(message='Confirm')
    bpy.ops.ed.undo(); _r, P = state()
    check('undo: pending again, with its strands', P.conv is not None and pending(P).srcStrands == src and bits(pending(P)) == made and eyes(P) == {False})
    bpy.ops.ed.undo(); _r, P = state()
    check('undo twice: no mesh, the strands shown', P.conv is None and not P.of_type('mesh') and eyes(P) == {True})
    bpy.ops.ed.redo(); _r, P = state()
    check('redo: the pending mesh and its strands', pending(P).srcStrands == src and bits(pending(P)) == made)
    bpy.ops.ed.redo(); _r, P = state()
    check('redo twice: the confirmed one', mesh_of(P).srcStrands == src and bits(mesh_of(P)) == made)
    op('conversion_view', mode='LIVE')
    check('redo: Live shows them', eyes(state()[1]) == {True})


def reopen(path):
    bpy.ops.wm.save_as_mainfile(filepath=path)
    m('blender.session').forget()
    bpy.ops.wm.open_mainfile(filepath=path, load_ui=False)
    root, P = state()
    bpy.context.view_layer.objects.active = root
    return root, P


def test_reopen(tmp):
    for name in ('pending', 'confirmed'):
        scene(); op('convert')
        if name == 'confirmed':
            op('confirm_conversion')
        _r, P = state(); get = pending if name == 'pending' else mesh_of
        src, made = list(get(P).srcStrands), len(get(P).data.faces)
        root, P = reopen(os.path.join(tmp, f'{name}.blend'))
        check(f'reopened, {name}: the strands stay', get(P).srcStrands == src and eyes(P) == {False}, get(P).srcStrands)
        if name == 'pending':
            op('cancel_conversion'); _r, P = state()
            check('reopened, pending: Cancel', eyes(P) == {True} and not P.of_type('mesh'))
        else:
            op('conversion_view', mode='LIVE')
            check('reopened, confirmed: Live', eyes(state()[1]) == {True})
        op('convert'); op('confirm_conversion'); _r, P = state()
        check(f'reopened, {name}: converted again, one mesh per group', len(P.of_type('mesh')) == 2 and len(mesh_of(P).data.faces) == made and mesh_of(P).srcStrands == src)


def test_original_file(tmp):
    """a .hairmesh file through the original app, which drops the key it does not know"""
    IO = m('core.hairmesh_io')
    for name in ('kept', 'dropped'):
        scene(); op('convert'); op('confirm_conversion')
        _r, P = state(); made = len(mesh_of(P).data.faces); src = list(mesh_of(P).srcStrands)
        path = os.path.join(tmp, f'{name}.hairmesh')
        op('export_project', filepath=path)
        with open(path, encoding='utf8') as fh:
            text = fh.read()
        check(f'file, {name}: the key is written once', text.count('"srcStrands"') == 1)
        if name == 'dropped':
            d = json.loads(text)
            def strip(x):
                if isinstance(x, dict):
                    x.pop('srcStrands', None)
                for y in x.values() if isinstance(x, dict) else x if isinstance(x, list) else ():
                    strip(y)
            strip(d); text = json.dumps(d)
        Q = IO.load_project_text(text)
        bpy.ops.wm.read_homefile(use_empty=True)
        root, _s = m('blender.scene_build').build_project(bpy.context, Q, import_head=False, curve_objects=False)
        bpy.context.view_layer.objects.active = root
        m('blender.live').update(bpy.context, root); _r, P = state()
        check(f'file, {name}: the strands and the mesh are read', mesh_of(P).srcStrands == (src if name == 'kept' else []) and len(P.tubes()) == 2)
        op('conversion_view', mode='LIVE'); _r, P = state()
        check(f'file, {name}: Live shows the strands', eyes(P) == {True} and not mesh_of(P).visible)
        op('convert'); op('confirm_conversion'); _r, P = state()
        check(f'file, {name}: converted again', len(P.of_type('mesh')) == 2 and mesh_of(P).srcStrands == src and len(mesh_of(P).data.faces) == made)


def test_pending_edit():
    """a pending mesh follows its strands; what changes nothing of them makes no copy of the model"""
    root, P = scene(); op('convert'); root, P = state()
    stats = m('blender.meshes')._strands[root.name].stats
    n = stats['copies']; was = bits(pending(P)); other = bits(pending(P, 'B'))
    t = named(P, 'Strand 3.0'); t.p['r0'] = 0.2; t.dirty = True
    t0 = time.perf_counter(); commit(root, P, [t.src]); dt = time.perf_counter() - t0
    _r, P = state()
    check('edit: the mesh follows the strand, the other one stays', bits(pending(P)) != was and bits(pending(P, 'B')) == other and stats['copies'] > n, f'{dt:.3f} s')
    f = named(P, 'Flat 5.0'); was = bits(pending(P)); f.rib['smooth'] = 0.0; f.rib['tip'] = 0.6; f.ribDirty = True; commit(root, P, [f.id]); _r, P = state()
    check('edit: it follows the flat lock', bits(pending(P)) != was)
    n = stats['copies']; was = bits(pending(P))
    named(P, 'B').name = 'Else'; P.gen += 1; commit(root, P, []); _r, P = state()
    check('a rename: no copy made', stats['copies'] == n and bits(pending(P)) == was, stats)
    b = pending(P, 'Else'); wb = bits(b)
    cid = P.items[b.srcSurfs[0]].a; P.items[cid].anchors[1].pos.x += 0.1; commit(root, P, [cid]); _r, P = state()
    check('an edit of another group: no copy made', stats['copies'] == n and bits(pending(P, 'Else')) != wb, stats)
    fresh = m('core.strandmesh').StrandBuilder().data(P, pending(P))[0]
    check('the pending mesh is what a new build makes', [(p.x, p.y, p.z) for p in fresh.pos] == bits(pending(P))[0])


def test_changed():
    """a confirmed mesh says it is out of date when its strand changed, or went"""
    scene(); op('convert'); op('confirm_conversion'); root, P = state()
    old = m('blender.meshes').out_of_date
    check('confirmed: up to date', not old(root, P))
    t = named(P, 'Strand 3.0'); t.p['r0'] = 0.2; commit(root, P, [t.src]); root, P = state()
    check('its strand changed: out of date', [x.srcStrands != [] for x in old(root, P)] == [True])
    op('convert'); op('confirm_conversion'); root, P = state()
    check('converted again: up to date', not old(root, P) and len(P.of_type('mesh')) == 2)
    pick([named(P, 'Strand 3.0').id]); op('delete_selected'); root, P = state()
    check('its strand deleted: out of date', len(old(root, P)) == 1)


def test_nothing_changed():
    """what is done beside a mesh of strands and changes nothing of it: not out of date, no copy of the model made"""
    old = lambda root, P: [P.items[x.parent].name for x in m('blender.meshes').out_of_date(root, P)]
    for done in ('pending', 'confirmed'):
        scene(); op('convert')
        if done == 'confirmed':
            op('confirm_conversion')
        root, P = state(); stats = m('blender.meshes')._strands[root.name].stats; n = stats['copies']
        c = line(P, named(P, 'Sub'), at(20.0)); group(P, 'New', named(P, 'A').id, tick=False)
        commit(root, P, [c.id]); root, P = state()
        check(f'{done}: a plain curve and an empty group added', not old(root, P) and (done == 'confirmed' or stats['copies'] == n), (old(root, P), stats['copies'] - n))
    pick([named(P, 'A').id]); op('duplicate'); root, P = state()
    copy = mesh_of(P, 'A copy'); inside = [t for t in P.tubes() if t.src != named(P, 'Strand 3.0').src and P.items[t.src].parent is not None]
    check('Shift+D of the group: no mesh out of date', not old(root, P), old(root, P))
    check('Shift+D: the copy has its own strands', len(copy.srcStrands) == 2 and inside[0].id in copy.srcStrands and not set(copy.srcStrands) & set(mesh_of(P).srcStrands))
    check('Shift+D: the object of the copy has its faces', len(obj(root, copy).data.polygons) == len(copy.data.faces) > 0)
    for view in ('LIVE', 'BAKED'):
        op('conversion_view', mode=view); root, P = state()
        got = {P.items[t.id].visible for t in [*strands(P), *inside, P.items[inside[0].src]]}
        check(f'Shift+D, {view}: the strands of both', got == {view == 'LIVE'} and mesh_of(P, 'A copy').visible == (view == 'BAKED'), got)


def test_two_groups():
    """a wall in one group, a flat lock that starts from it in another: both meshes follow an edit of the lock"""
    def make(P):
        a = group(P, 'A'); b = group(P, 'B'); s = wall(P, a, 0.0); m('core.curves').rebuild_dirty(P)
        ends = [P.items[i].anchors[1] for i in (s.a, s.b)]; f = flat(P, b, 0.0); f.name = 'From the wall'
        mid = ends[0].pos.clone().add(ends[1].pos).multiplyScalar(0.5)
        for k, p in zip(f.anchors, (mid.toArray(), (0.4, 1.0, 0.6), (0.5, 0.5, 0.9), (0.6, 0.0, 1.1))):
            k.pos.set(*p)
        f.rib['ends'] = [e.id for e in ends]
    build(make); op('convert'); root, P = state()
    a, b = pending(P), pending(P, 'B'); f = named(P, 'From the wall')
    check('a lock from the wall of another group', not a.srcStrands and b.srcStrands == [f.id] and a.data.faces and b.data.faces)
    was = bits(a)
    pick([f.id]); op('delete_selected'); root, P = state()
    alone = bits(pending(P))
    check('the lock deleted: the mesh of the wall follows', alone != was)
    scene_mesh = m('core.strandmesh').through(P, pending(P))
    check('the lock deleted: that mesh is built from the walls alone', not scene_mesh)


def test_panel():
    def make(P):
        a = group(P, 'A'); strand(P, group(P, 'Sub', a.id, tick=False), 0.0); group(P, 'Empty')
    root, P = build(make); T = m('blender.tool'); E = m('core.effects')

    def why(name):
        g = named(P, name)
        return T.conversion_why(P, g, E.convReaders(P, {g.id})[0] > 0, E.stepReaders(P, {g.id}), E.mergeWhy(P, g), E.containerActs(P, g), None, False)
    check('panel: a group with strands in its sub-group', 'its sub-groups use their own settings' in str(why('A')), why('A'))
    check('panel: the strands\' group', 'No walls' not in str(why('Sub')), why('Sub'))
    check('panel: an empty group', 'No walls or strands yet' in str(why('Empty')), why('Empty'))
    P.settings.convChecked.clear()
    check('panel: the project defaults', 'every lock is in a group' in T.defaults_text(P)[0], T.defaults_text(P))


def test_button():
    """Convert to Curves & Walls while the mesh is pending, and after Confirm of a sub-group with the parent converted after"""
    scene(); op('convert'); _r, P = state()
    was = shape(pending(P)); t = named(P, 'Strand 3.0'); f = named(P, 'Flat 5.0')
    pick([t.id]); op('convert_tube'); _r, P = state()
    check('pending, the strand by its button: linked to its walls', pending(P).srcStrands == [f.id] and len(pending(P).srcSurfs) == 5 and shape(pending(P)) == was)
    pick([f.id]); op('rib_convert', curve=f.id); _r, P = state()
    check('pending, the flat lock by its button', pending(P).srcStrands == [] and len(pending(P).srcSurfs) == 6 and shape(pending(P)) == was)
    op('confirm_conversion'); op('conversion_view', mode='LIVE'); op('conversion_view', mode='BAKED'); _r, P = state()
    check('Baked hides the walls they became', not any(s.visible for s in P.surfaces()) and shape(mesh_of(P)) == was)

    _r, P = scene()
    ch = P.settings.convChecked; ch[:] = [named(P, 'Sub').id]; m('blender.session').save_project(_r, P)
    op('convert'); op('confirm_conversion'); _r, P = state()
    pick([named(P, 'Strand 3.0').id]); op('convert_tube'); root, P = state()
    P.settings.convChecked[:] = [named(P, 'A').id]; m('blender.session').save_project(root, P)
    op('convert'); op('confirm_conversion'); _r, P = state()
    check('the parent alone after: one mesh', [P.items[x.parent].name for x in P.of_type('mesh')] == ['A'])


def test_no_face():
    def make(P):
        strand(P, group(P, 'A'), 3.0)
    build(make); op('convert'); op('confirm_conversion'); root, P = state()
    ob = obj(root, mesh_of(P)); ob.data.uv_layers.new(name='UVMap'); had = bits(mesh_of(P)); iid = mesh_of(P).id; faces = len(ob.data.polygons)
    op('convert'); root, P = state()
    t = named(P, 'Strand 3.0'); pick([t.src]); op('delete_selected'); root, P = state()
    check('its strand deleted while pending: no face', not pending(P).data.faces)
    op('confirm_conversion'); root, P = state()
    check('Confirm: the mesh there was stays', [x.id for x in P.of_type('mesh')] == [iid] and bits(mesh_of(P)) == had and mesh_of(P).visible)
    ob = obj(root, mesh_of(P))
    check('Confirm: its object too', len(ob.data.polygons) == faces and ob.data.uv_layers.get('UVMap') is not None and not ob.hide_get())


def test_keeps_work():
    """fork.41's rule for a mesh with strands: converted again without a change, the UV map stays"""
    scene(); op('convert'); op('confirm_conversion'); root, P = state()
    ob = obj(root, mesh_of(P)); uv = ob.data.uv_layers.new(name='UVMap')
    uv.data.foreach_set('uv', [((i * 7) % 11) / 11 for i in range(len(ob.data.loops) * 2)])
    was = [tuple(d.uv) for d in uv.data]
    op('convert'); op('confirm_conversion'); root, P = state()
    uv = obj(root, mesh_of(P)).data.uv_layers.get('UVMap')
    check('converted again, the same: the UV map stays', uv is not None and [tuple(d.uv) for d in uv.data] == was)
    t = named(P, 'Strand 3.0'); t.p['r0'] = 0.13; commit(root, P, [t.src])
    op('convert'); op('confirm_conversion'); root, P = state()
    me = obj(root, mesh_of(P)).data
    check('its strand a little thicker, the same faces: the UV map stays', me.uv_layers.get('UVMap') is not None and len(me.polygons) == len(mesh_of(P).data.faces))


def test_symmetry_container_copy():
    for weld in (False, True):
        def make(P):
            g = group(P, 'A'); g.sym = {'on': True, 'axis': 'x', 'weld': weld}
            strand(P, g, 1.0)
        build(make); op('convert'); root, P = state(); a = pending(P)
        xs = [round(p.x - P.S.center.x, 6) for p in a.data.pos]
        check(f'Symmetry, Weld Seam {weld}: both halves', a.symBaked and sorted(xs) == sorted(-x for x in xs))
    def box(P):
        g = group(P, 'A'); g.labels = {'container': True}
        strand(P, group(P, 'S1', g.id, tick=False), 1.0); strand(P, group(P, 'S2', g.id, tick=False), 1.05)
    build(box); op('convert'); _r, P = state()
    check('Container', len(pending(P).srcStrands) == 2 and pending(P).data.faces)

    scene(); op('convert'); op('confirm_conversion'); op('conversion_view', mode='LIVE'); _r, P = state()
    n = len(P.of_type('mesh'))
    m('core.duplicate').duplicateSelection(P, [named(P, 'A').id], []); commit(_r, P); _r, P = state()
    copies = [x for x in P.of_type('mesh') if x.srcStrands]
    check('a copy of the group: its mesh too', len(P.of_type('mesh')) == n + 1 and len(copies) == 2)
    op('convert'); _r, P = state()
    check('converting them all: three meshes, the copy of its own strands', len({tuple(P.items[i].srcStrands) for i in P.conv['entries'] if P.items[i].srcStrands}) == len([i for i in P.conv['entries'] if P.items[i].srcStrands]))
    op('confirm_conversion')

    def one(P):
        strand(P, group(P, 'A'), 1.0)
    build(one); op('convert'); op('confirm_conversion'); root, P = state()
    g = named(P, 'A'); g.sym = {'on': True, 'axis': 'x'}
    for x in P.of_type('mesh'):
        x.symBaked = False
    commit(root, P); pick([g.id]); op('apply_symmetry'); _r, P = state()
    ms = {P.items[x.parent].name: x for x in P.of_type('mesh')}
    check('Apply Symmetry: the mirror mesh has the mirrored strand', len(ms) == 2 and all(len(x.srcStrands) == 1 for x in ms.values())
          and len({x.srcStrands[0] for x in ms.values()}) == 2, {k: x.srcStrands for k, x in ms.items()})


def main():
    tmp = tempfile.mkdtemp(prefix='hm_strand_')
    pr = bpy.context.preferences
    pr.use_preferences_save = False
    try:
        shutil.copytree(SRC, os.path.join(tmp, 'repo', 'hairmesh'), ignore=shutil.ignore_patterns('__pycache__'))
        repo = pr.extensions.repos.new(name=REPO, module=REPO, custom_directory=os.path.join(tmp, 'repo'), source='USER')
        repo.use_custom_directory = True
        bpy.ops.preferences.addon_enable(module=MODULE)
        CO = m('blender.convert_op'); said = CO._done_report
        CO._done_report = lambda *a, **k: SAID.append(said(*a, **k)) or SAID[-1]
        for fn, *args in ((test_convert,), (test_nothing,), (test_views,), (test_undo,), (test_reopen, tmp), (test_original_file, tmp), (test_pending_edit,),
                          (test_changed,), (test_nothing_changed,), (test_two_groups,), (test_panel,), (test_button,), (test_no_face,), (test_keeps_work,), (test_symmetry_container_copy,)):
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
