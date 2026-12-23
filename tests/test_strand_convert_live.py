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
import numpy as np
from mathutils import Matrix

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.environ.get('HM_SRC') or os.path.join(os.path.dirname(HERE), 'hairmesh')
REPO = 'strand_convert_test'
MODULE = f'bl_ext.{REPO}.hairmesh'
RESULTS = []
SAID = []
KEPT = []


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


def test_no_face_said():
    def make(P):
        for n, x in (('A', 0.0), ('B', 4.0), ('C', 8.0)):
            wall(P, group(P, n), x)
    build(make); again(); root, P = state(); had = {n: bits(mesh_of(P, n)) for n in 'ABC'}
    for n in 'AB':                                                  # (both curves of the wall on one line)
        w = next(s for s in P.of_type('surface') if P.items[s.parent].name == n)
        for p, q in zip(P.items[w.a].anchors, P.items[w.b].anchors):
            q.pos.copy(p.pos)
    commit(root, P); KEPT.clear(); op('convert')
    check('Convert names the meshes that stay', KEPT and KEPT[-1] == 'No faces came out for A mesh, B mesh: the earlier meshes stay' and SAID[-1].endswith(KEPT[-1]), KEPT)
    KEPT.clear(); op('confirm_conversion'); root, P = state()
    check('Confirm names them too', KEPT == ['No faces came out for A mesh, B mesh: the earlier meshes stay'], KEPT)
    check('... and they stay', all(bits(mesh_of(P, n)) == had[n] for n in 'ABC'))
    KEPT.clear(); op('convert'); op('cancel_conversion')
    check('one mesh alone', m('blender.convert_op')._kept_text(['A mesh']) == 'No faces came out for A mesh: the earlier mesh stays')


def test_moved_preview():
    """a preview moved alone, its strand attached to a wall of another group: an edit of that wall's far curve is none of it"""
    def make(P):
        line(P, None, [(-14, 8, -8), (14, -6, 8)]); s = wall(P, group(P, 'A'), 0.0)
        t = strand(P, group(P, 'B'), -1.0, bend=0); P.items[t.src].anchors[0].att = m('core.model').Attachment(c=s.a, t=0.5)
    build(make); op('convert'); root, P = state(); x = pending(P, 'B').data.pos[0].x
    move([pending(P, 'B').id], 'grab_anchors', delta=(3.0, 0.0, 0.0)); root, P = state()
    check('the preview moved', abs(pending(P, 'B').data.pos[0].x - x - 3) < 1e-6)
    w = P.of_type('surface')[0]; P.items[w.b].anchors[1].pos.z += 0.05; commit(root, P, [w.b]); root, P = state()
    check('it stays where it was put', abs(pending(P, 'B').data.pos[0].x - x - 3) < 1e-6, pending(P, 'B').data.pos[0].x - x)


def test_older_way():
    """a wall of one row of faces converted by fork.41 or fork.42, whose files do not say which way its rows run"""
    seen = 0
    for x, z, way in ((2, -0.8, 1), (-2, 0.8, 1), (2, -0.8, -1), (-2, 0.8, -1)):
        def make(P):
            g = group(P, 'A'); line(P, None, [(-4, 2, -2), (4, 0, 2)])
            c = [line(P, g, [(x + dx + 0.05 * k, 1.5 - 0.2 * k, z) for k in range(3)]) for dx in (0, 0.4)[::way]]
            m('core.curves').rebuild_dirty(P); m('core.walls').makeSurface(P, *c).p['segs'] = 1
        build(make); again(); root, P = state(); it = mesh_of(P); obj(root, it).data.uv_layers.new(name='Mine')
        of = it.srcOrder['of'][0]
        mark = of[-1]; seen += mark == '-'; of.remove(mark); commit(root, P); again(); root, P = state(); it = mesh_of(P)
        check(f'converted again unchanged: the work stays, the way is known ({x}, {way})', 'Mine' in obj(root, it).data.uv_layers and it.srcOrder['of'][0][-1] == mark, it.srcOrder['of'])
        it.srcOrder['of'][0].remove(mark)                           # (the same file, the wall taken to the other side of the center before)
        for c in P.curves():
            if c.parent is not None:
                for q in c.anchors:
                    q.pos.x -= 2 * x; q.pos.z -= 2 * z
        commit(root, P); again(); root, P = state(); it = mesh_of(P)
        check(f'... moved first: made again, not kept upside down ({x}, {way})', it.srcOrder['of'][0][-1] not in (mark,) and 'Mine' not in obj(root, it).data.uv_layers, it.srcOrder['of'])
    check('some of these walls run from the tip', seen)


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


# ---- fork.41's rule for the meshes with strands: what is on the mesh stays only while each vertex is still the same one ----

def again():
    op('convert'); op('confirm_conversion')


def coords(points):
    return np.array([p.co[:] for p in points], np.float64)


def basis(ob):
    ks = ob.data.shape_keys
    return coords(ks.reference_key.data if ks else ob.data.vertices)


def place(ob):
    """a user's work that says where each vertex was: a UV map, weights, a shape key 'Wave' with offsets in every direction"""
    co = basis(ob); me = ob.data
    uv = me.uv_layers.new(name='Place')
    for d, l in zip(uv.data, me.loops):
        d.uv = co[l.vertex_index][[0, 2]] / 20 + 0.5
    vg = ob.vertex_groups.new(name='Place')
    for i, p in enumerate(co):
        vg.add([i], p[1] / 20 + 0.5, 'REPLACE')
    ob.shape_key_add(name='Basis'); k = ob.shape_key_add(name='Wave')
    for i, d in enumerate(k.data):
        d.co.x += 0.1; d.co.y += 0.03; d.co.z += 0.05 * (i % 3)
    return co, wave(ob)


def wave(ob):
    ks = ob.data.shape_keys
    return coords(ks.key_blocks['Wave'].data) - coords(ks.reference_key.data) if ks else None


def off_place(ob, back=lambda co: co):
    """how far the UV map and the weights are from where `place` put them, seen from the mesh now taken `back`; None: the mesh was
    made again"""
    me = ob.data
    uv = me.uv_layers.get('Place')
    if uv is None or me.shape_keys is None:
        return None
    co = back(basis(ob))
    return 20 * max(max(np.abs(np.array(d.uv) - co[l.vertex_index][[0, 2]] / 20 - 0.5).max() for d, l in zip(uv.data, me.loops)),
                    max(abs(v.groups[0].weight - co[v.index][1] / 20 - 0.5) for v in me.vertices))


def on_model(root, P, ob):
    to = m('blender.coords').to_blender
    want = np.array([to(p)[:] for p in mesh_of(P).data.pos], np.float32).astype(np.float64)
    return want.shape == basis(ob).shape and np.array_equal(basis(ob), want) and np.array_equal(coords(ob.data.vertices), want)


def pair(kind='strand'):
    """a group 'A' converted and confirmed, its mesh with `place`: 'strand', two strands on either side of the project's axis;
    'laid', a wall in 'A', a strand in its sub-group 'S', one more in 'A' of the same shape; 'locks', the same with free flat
    locks; 'flat', a wall and a flat
    lock that starts from it; 'wall', two walls"""
    def arch(x, z=0.0):
        return [(x, 2.0 - 0.5 * i, z + 0.1 * (i - 1.5) ** 2) for i in range(4)]

    def tube(P, g, pts, name):
        c = line(P, g, pts); c.name = f'{name} curve'; m('core.curves').rebuild_dirty(P)
        t = m('core.tube').newTube(P, c, m('core.tube').builtinProfile('Quad')); t.name = name
        t.p = {**t.p, 'r0': 0.12, 'r1': 0.12, 'r2': 0.12, 'rRef': 0.12, 'bend': 0, 'collapse': False}
        return t

    def model(P):
        a = group(P, 'A')
        if kind == 'strand':
            tube(P, a, arch(1.5), 'T1'); tube(P, a, [(-x, y, -z) for x, y, z in arch(1.5)], 'T2')
        elif kind == 'laid':
            wall(P, a, 0.0); s = group(P, 'S', a.id, tick=False); tube(P, s, arch(2.0), 'T1'); tube(P, a, arch(4.0), 'T2')
        elif kind == 'locks':
            wall(P, a, 0.0); s = group(P, 'S', a.id, tick=False)
            for g, x in ((s, 2.0), (a, 4.0)):
                flat(P, g, x)
        else:
            e = [line(P, a, arch(x)) for x in (0.0, 0.6)]; m('core.curves').rebuild_dirty(P); m('core.walls').makeSurface(P, *e)
            if kind == 'flat':
                f = line(P, a, [(0.3, 1.0, 0.025), (0.3, 0.7, 0.6), (0.3, 0.2, 1.0)]); f.name = 'Lock'
                f.rib = {'k': {str(k.id): {'w': 0.2, 'r': 0} for k in f.anchors}, 'smooth': 0.4, 'tip': 0.0, 'view': [0.0, 0.0, 1.0], 'ends': [c.anchors[2].id for c in e]}
                f.ribDirty = True
            else:
                m('core.walls').makeSurface(P, *(line(P, a, arch(x)) for x in (2.0, 2.6)))
        if kind != 'strand':
            line(P, None, arch(3.0, -12.0))                         # (the project's axis well behind the walls: they stay on the same side of it)
        P.S = m('core.hairmesh_io').load_project_text(m('core.hairmesh_io').project_file_text(P)).S   # (as a file read again has it)
    root, P = build(model); again(); root, P = state()
    return place(obj(root, mesh_of(P)))


def spin(degrees, axis='Z'):
    return 'rotate_anchors', {'axis': axis, 'value': degrees}, np.array(Matrix.Rotation(np.radians(degrees), 3, axis))


def move(ids, name, **how):
    pick(ids); op(name, **how)


def result():
    root, P = state()
    return root, P, obj(root, mesh_of(P))


def kept(name, back=lambda co: co, tol=1e-4, want=None, turned=1e-4):
    root, P, ob = result(); off = off_place(ob, back); w = wave(ob)
    err = None if want is None or w is None else np.abs(w - want).max()
    return check(name, off is not None and off < tol and on_model(root, P, ob) and (want is None or err is not None and err < turned), f'off {off}, keys {err}')


def made_again(name, was):
    """as many vertices, and nothing of the old work: it would be on other parts"""
    root, P, ob = result()
    check(name, off_place(ob) is None and not ob.data.uv_layers and len(ob.data.vertices) == len(was) and on_model(root, P, ob), f'{len(was)} -> {len(ob.data.vertices)}, off {off_place(ob)}')


def test_keeps_the_same_part():
    """(a) an anchor of a source curve moved a little: everything stays, on the faces it was put on"""
    for kind, which in (('strand', 'T1 curve'), ('laid', 'T1 curve'), ('laid', 'T2 curve'), ('flat', 'Lock')):
        _co, w = pair(kind); root, P = state()
        named(P, which).anchors[2].pos.x += 0.02; commit(root, P); again()
        kept(f'the same part, {kind}, {which}: an anchor moved', tol=0.06, want=w)
        again()
        kept(f'the same part, {kind}, {which}: once more', tol=0.06, want=w)


def test_other_part():
    """(b) the strands or the points of a profile laid out in another order, as many vertices: made again"""
    def container(P): named(P, 'A').labels = {'container': True}    # (the wall, T1, T2 -> the wall and T2, then T1)
    def next_corner(P): t = named(P, 'T1').profile; t.append(t.pop(0))
    def replaced(P): t = named(P, 'T1').profile; t.pop(1); t.insert(2, [0.3, 0.6])
    def another(P): named(P, 'T1').profile[:] = m('core.tube').builtinProfile('Diamond')
    for fn in (container, next_corner, replaced, another):
        for edited in (False, True):
            co, _w = pair('laid'); root, P = state(); ids = list(mesh_of(P).srcSurfs), list(mesh_of(P).srcStrands)
            fn(P); P.gen += 1; named(P, 'T1').dirty = True
            if edited:
                named(P, 'T2 curve').anchors[2].pos.x += 0.02
            commit(root, P); again(); _r, P = state()
            made_again(f'another part, {fn.__name__}{", a curve edited" if edited else ""}', co)
            check(f'another part, {fn.__name__}: the ids do not say it', (list(mesh_of(P).srcSurfs), list(mesh_of(P).srcStrands)) == ids)
    for edited in (False, True):                                    # (open strips: nothing but the order of the walls tells the two locks apart)
        co, _w = pair('locks'); root, P = state(); ids = list(mesh_of(P).srcStrands); faces = mesh_of(P).data.faces
        container(P); P.gen += 1
        if edited:
            named(P, 'Flat 2.0').anchors[2].pos.x += 0.02
        commit(root, P); again(); _r, P = state()
        made_again(f'another part, two flat locks, container{", a curve edited" if edited else ""}', co)
        check('another part, two flat locks: neither the ids nor the faces say it', mesh_of(P).srcStrands == ids and mesh_of(P).data.faces == faces)
    co, w = pair('laid'); root, P = state(); t = named(P, 'T1'); t.profile[0][0] -= 0.1; t.dirty = True; commit(root, P); again()
    kept('a point of the profile moved: the same part', tol=0.03, want=w)


def test_dragged():
    """(c) a confirmed group dragged, then converted again: as with walls"""
    lone = lambda P: [mesh_of(P).id]
    curves = lambda P: [c.id for c in P.curves() if c.parent is not None]
    whole = lambda P: [named(P, 'A').id]
    for kind in ('strand', 'flat', 'wall'):
        co, w = pair(kind); _r, P = state()
        move(whole(P), 'grab_anchors', delta=(0.0, 0.4, 0.0)); again()
        kept(f'dragged, {kind}: the group moved', lambda c: c - (0, 0, 0.4), want=w)
        name, how, true = spin(90 if kind == 'strand' else 20)
        for what, ids in (('group', whole), ('curves', curves)):
            co, w = pair(kind); _r, P = state(); mid = (co.max(0) + co.min(0)) / 2
            move(ids(P), name, **how); again(); _root, P, ob = result()
            # (a flat lock keeps its own side to the view: its width does not turn. The curves have another centre than the mesh)
            kept(f'dragged, {kind}: the {what} turned', lambda c: (c - mid) @ true + mid, tol=0.1 if kind == 'flat' else 5e-3, want=w @ true.T)
        for steps in ((spin(90),), (spin(40, 'X'),)):
            co, w = pair(kind); _r, P = state()
            for name, how, _true in steps:
                move(lone(P), name, **how)
            moved = np.abs(basis(result()[2]) - co).max(); again()
            kept(f'dragged, {kind}: the mesh alone turned {steps[0][1]}, back on its curves', want=w)
            check(f'dragged, {kind}: it had gone', moved > 0.1, moved)
        # one curve alone is an edit: the keys keep their direction, the rest stays with its part
        co, w = pair(kind); _r, P = state()
        c = named(P, 'Lock') if kind == 'flat' else P.curves()[0]
        move([c.id], *spin(4)[:1], **spin(4)[1])
        check(f'dragged, {kind}: one curve alone, the mesh is not away', mesh_of(state()[1]).away is None)
        again(); _root, P, ob = result()
        check(f'dragged, {kind}: one curve alone turned a little', off_place(ob) is not None and off_place(ob) < 0.2 and np.abs(wave(ob) - w).max() < 1e-4, f'{off_place(ob)}')


def test_reversed():
    """(d) a source curve reversed: every vertex is at the other end"""
    for kind, which in (('strand', 'T1 curve'), ('laid', 'T2 curve')):
        for moved in (False, True):
            co, _w = pair(kind); root, P = state(); c = named(P, which); n = len(co)
            pick([c.id]); op('reverse_curves'); root, P = state()
            if moved:
                named(P, which).anchors[1].pos.x += 0.02; commit(root, P)
            again()
            made_again(f'reversed, {kind}{", an anchor moved" if moved else ""}', co)
    co, w = pair(); _r, P = state()
    for _i in range(2):
        pick([named(state()[1], 'T1 curve').id]); op('reverse_curves')
    again()
    kept('reversed twice: the same part', want=w)
    co, _w = pair('flat'); _r, P = state(); up = P.items[mesh_of(P).srcSurfs[0]]
    pick([up.a, up.b]); op('reverse_curves'); again()
    _root, P, ob = result()
    check('reversed, the wall a flat lock starts from: made again', off_place(ob) is None)


def test_kept_reopened(tmp):
    """(e) the same answers after the file was saved and opened again"""
    def reopened(name):
        root, P = reopen(os.path.join(tmp, f'{name}.blend')); m('blender.meshes')._recent.clear()
        return root, P
    co, w = pair('laid'); reopened('same'); again()
    kept('reopened: the same', want=w)
    co, w = pair('laid'); root, P = reopened('moved'); named(P, 'T1 curve').anchors[2].pos.x += 0.02; commit(root, P); again()
    kept('reopened: an anchor moved', tol=0.06, want=w)
    co, w = pair('laid'); root, P = reopened('corner'); t = named(P, 'T1'); t.profile.append(t.profile.pop(0)); t.dirty = True; commit(root, P); again()
    made_again('reopened: the points of a profile turned', co)
    co, w = pair('laid'); root, P = reopened('reversed'); pick([named(P, 'T1 curve').id]); op('reverse_curves'); again()
    made_again('reopened: a curve reversed', co)
    co, w = pair(); _r, P = state(); mid = (co.max(0) + co.min(0)) / 2; name, how, true = spin(90)
    move([named(P, 'A').id], name, **how); reopened('turned'); again()
    kept('reopened: the group turned before', lambda c: (c - mid) @ true + mid, tol=1e-3, want=w @ true.T)


def test_reused_order():
    """Convert that takes a mesh it already built says how it is laid out too, with no copy of the model"""
    pair('laid'); root, P = state(); was = mesh_of(P).srcOrder; stats = m('blender.meshes')._strands[root.name].stats; n = stats['copies']
    op('convert'); _r, P = state()
    check('not built again: its order is there, no copy made', pending(P).srcOrder == was and was['strands'] and stats['copies'] == n, stats)
    op('cancel_conversion'); op('convert'); _r, P = state()
    check('after Cancel too', pending(P).srcOrder == was and stats['copies'] == n, stats)


def decorated():
    """a UV map on every converted mesh"""
    root, P = state()
    for x in P.of_type('mesh'):
        obj(root, x).data.uv_layers.new(name='UVMap')


def test_the_mesh_moved_out():
    """a mesh with strands moved out of every group: the pending ones still follow the edits, a confirmed one is not changed"""
    def make(P):
        for name, x in (('A', 0.0), ('B', 4.0)):
            strand(P, group(P, name), x)
    build(make); op('convert'); root, P = state()
    a, b = pending(P), pending(P, 'B'); ids = a.id, b.id; pick([a.id]); op('move_to_group', group=-1); _r, P = state()
    check('moved out: the pending mesh has no group', P.items[ids[0]].parent is None)
    for name, i in (('Strand 4.0', ids[1]), ('Strand 0.0', ids[0])):
        root, P = state(); was = bits(P.items[i]); c = P.items[named(P, name).src]; c.anchors[1].pos.x += 0.3; commit(root, P, [c.id]); _r, P = state()
        check(f'moved out: {name} edited, its mesh follows', bits(P.items[i]) != was)
    was = [bits(P.items[i]) for i in ids]; op('confirm_conversion'); root, P = state()
    check('moved out: confirmed as they are', [bits(P.items[i]) for i in ids] == was and not m('blender.meshes').out_of_date(root, P))
    build(make); again(); root, P = state(); a = mesh_of(P)
    pick([a.id]); op('move_to_group', group=-1); root, P = state()
    check('moved out: a confirmed mesh is not out of date', P.items[a.id].parent is None and not m('blender.meshes').out_of_date(root, P))


def test_button_then(tmp):
    """a strand of a pending mesh made walls by its button: the same shape, but its record names the walls, in the file too, so
    the work put on it after Confirm stays"""
    def make(P):
        a = group(P, 'A'); wall(P, a, 0.0); strand(P, a, 4.0, bend=0)
    for how in ('nothing', 'saved and opened', 'Undo of Confirm'):
        build(make); op('convert'); bpy.ops.ed.undo_push(message='Convert'); _r, P = state(); was = bits(pending(P))
        pick([named(P, 'Strand 4.0').id]); op('convert_tube'); bpy.ops.ed.undo_push(message='Button')
        if how == 'saved and opened':
            reopen(os.path.join(tmp, 'button.blend')); m('blender.meshes')._recent.clear()
        elif how == 'Undo of Confirm':
            op('confirm_conversion'); bpy.ops.ed.undo_push(message='Confirm'); bpy.ops.ed.undo()
        _r, P = state(); x = pending(P)
        check(f'button, {how}: the same mesh, its record names the walls', bits(x) == was and 'strands' not in x.srcOrder and sorted(r[0] for r in x.srcOrder['of']) == sorted(x.srcSurfs))
        op('confirm_conversion'); decorated(); again(); root, P = state()
        check(f'button, {how}: converted again, the UV map stays', 'UVMap' in obj(root, mesh_of(P)).data.uv_layers)


def test_button_hides():
    """the walls a hidden strand becomes do not lie on its mesh"""
    for confirmed in (False, True):
        scene(outside=False); op('convert')
        if confirmed:
            op('confirm_conversion')
        _r, P = state(); pick([named(P, 'Strand 3.0').id]); op('convert_tube')
        _r, P = state(); f = named(P, 'Flat 5.0').id; pick([f]); op('rib_convert', curve=f); _r, P = state()
        name = 'confirmed' if confirmed else 'pending'
        check(f'button, {name}: the new walls are hidden', len(P.surfaces()) == 7 and not any(s.visible for s in P.surfaces()) and m('core.conversion').viewOf(P) == 'baked')
        op('conversion_view', mode='LIVE') if confirmed else op('cancel_conversion')
        _r, P = state(); check(f'button, {name}: and shown again', all(x.visible for x in (*P.surfaces(), *P.curves())))


def test_places_in_the_tree():
    """strands that change places in one group: the same mesh, everything stays; to a sub-group, whose strands come first: made
    again"""
    G = m('core.groups')
    for when in ('confirmed', 'pending'):
        _co, w = pair(); root, P = state(); ids = list(mesh_of(P).srcStrands)
        if when == 'pending':
            op('convert'); root, P = state()
        G.moveItems(P, [named(P, 'T1 curve').id], named(P, 'T2 curve').id, 'after'); commit(root, P, [])
        op('confirm_conversion') if when == 'pending' else again()
        kept(f'places in the tree, {when}: they stay', want=w); again()
        kept(f'places in the tree, {when}: once more', want=w)
        check(f'places in the tree, {when}: the list did change', list(mesh_of(state()[1]).srcStrands) == ids[::-1])
    co, _w = pair(); root, P = state(); sub = group(P, 'S', named(P, 'A').id, tick=False)
    G.moveItems(P, [named(P, 'T2 curve').id], sub.id, 'into'); commit(root, P, []); again()
    made_again('places in the tree: to a sub-group', co)


def test_mirror_plane():
    """two flat locks of a symmetric group, one in the mirror plane (without an image): they change places, and the image is of the
    other one"""
    for weld in (False, True):
        def make(P):
            g = group(P, 'A'); g.sym = {'on': True, 'axis': 'x', 'weld': weld}
            for x in (0.0, -1.0):
                c = line(P, g, [(x, 2.0 - 0.5 * i, 0.3) for i in range(4)]); c.name = f'L{x}'
                c.rib = {'k': {str(a.id): {'w': 0.15, 'r': 0} for a in c.anchors}, 'smooth': 0.4, 'tip': 0.0, 'view': [1.0, 0.0, 0.0], 'ends': None}; c.ribDirty = True
            for x in (-3.0, 3.0):
                line(P, None, [(x, 2.0, 0.0), (x, 0.0, 0.0)])
            P.S = m('core.hairmesh_io').load_project_text(m('core.hairmesh_io').project_file_text(P)).S
        root, P = build(make); again(); root, P = state(); ob = obj(root, mesh_of(P)); co, w = place(ob)
        again(); kept(f'mirror plane, Weld Seam {weld}: nothing moved', want=w)
        for name, d in (('L0.0', -1.0), ('L-1.0', 1.0)):
            _r, P = state(); move([named(P, name).id], 'grab_anchors', delta=(d, 0.0, 0.0))
        again(); made_again(f'mirror plane, Weld Seam {weld}: another lock in it', co)


def test_reopened_frame(tmp):
    """a project without a head opened again takes its centre and size from the curves (as before fork.41): the mesh can come out
    turned. What was put on it stays with its part or goes, and from the second time on nothing changes"""
    for kind, fn in (('strand', strand), ('flat', flat)):
        def make(P):
            fn(P, group(P, 'A'), 1.0)
        root, P = build(make); S = P.S.center.toArray(); again(); root, P = state(); place(obj(root, mesh_of(P)))
        _r, P = reopen(os.path.join(tmp, f'frame_{kind}.blend')); m('blender.meshes')._recent.clear(); again()
        root, P, ob = result(); off = off_place(ob)
        check(f'reopened without a head, {kind}: another centre, the work with its part or gone', P.S.center.toArray() != S and on_model(root, P, ob) and (off is None or off < 0.4), f'off {off}')
        if off is None:
            place(ob)
        seen = lambda ob: (basis(ob).tolist(), wave(ob).tolist(), [tuple(d.uv) for d in ob.data.uv_layers['Place'].data]) if off_place(ob) is not None else None
        was = seen(ob); reopen(os.path.join(tmp, f'frame_{kind}.blend')); m('blender.meshes')._recent.clear(); again()
        check(f'reopened without a head, {kind}: the second time nothing changes', was is not None and seen(result()[2]) == was)


def test_undo_changes_nothing():
    """a curve and a modifier made here, converted, confirmed; another curve moved and Ctrl+Z: nothing is out of date"""
    def make(P):
        line(P, group(P, 'A'), at(0.0)).name = 'S'; line(P, group(P, 'Other', tick=False), at(9.0)).name = 'X'
    build(make); pick([named(state()[1], 'S').id]); op('apply_modifier')
    bpy.ops.ed.undo_push(message='Modifier'); again(); bpy.ops.ed.undo_push(message='Confirm')
    old = m('blender.meshes').out_of_date
    root, P = state(); check('undo: up to date before', not old(root, P))
    c = named(P, 'X'); c.anchors[1].pos.x += 0.2; commit(root, P, [c.id]); bpy.ops.ed.undo_push(message='Another curve')
    bpy.ops.ed.undo(); root, P = state()
    check('undo of an edit elsewhere: no mesh out of date', P.of_type('mesh') and not old(root, P), [x.name for x in old(root, P)])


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
        kept = CO._kept_text; CO._kept_text = lambda names: KEPT.append(kept(names)) or KEPT[-1]
        CO._done_report = lambda *a, **k: SAID.append(said(*a, **k)) or SAID[-1]
        for fn, *args in ((test_convert,), (test_nothing,), (test_views,), (test_undo,), (test_reopen, tmp), (test_original_file, tmp), (test_pending_edit,),
                          (test_changed,), (test_nothing_changed,), (test_two_groups,), (test_panel,), (test_button,), (test_no_face,), (test_no_face_said,), (test_older_way,), (test_moved_preview,), (test_keeps_work,), (test_keeps_the_same_part,),
                          (test_other_part,), (test_dragged,), (test_reversed,), (test_kept_reopened, tmp), (test_reused_order,), (test_undo_changes_nothing,),
                          (test_the_mesh_moved_out,), (test_button_then, tmp), (test_button_hides,), (test_places_in_the_tree,), (test_mirror_plane,), (test_reopened_frame, tmp), (test_symmetry_container_copy,)):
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
