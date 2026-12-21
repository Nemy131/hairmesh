# SPDX-License-Identifier: GPL-3.0-or-later
"""fork.39: the anchor Brush on strand-curve anchors, in a real Blender 5.3.0 window with simulated events.
    $env:HM_UI_SCALE = '1.5'   # (or 1; the default)
    powershell -ExecutionPolicy Bypass -File tests/run_live.ps1 -Test tests/bl_live_brush_strand_test.py -Log <log>
"""
import json
import os
import sys
from types import SimpleNamespace

import bpy
from mathutils import Vector

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from unittest.mock import patch

from hm_live import check, commit, ev, m, ov, redraw, redo, reopen, run, saved, state, undo, view3d, wait


def ui():
    return bpy.context.preferences.system.ui_scale


def set_scale():
    target = float(os.environ.get('HM_UI_SCALE', '1').rstrip('%'))
    if target >= 100:
        target /= 100
    for _ in range(5):
        if abs(ui() - target) < .001:
            break
        bpy.context.preferences.view.ui_scale *= target / ui()
        yield from redraw(10)
    check('System UI scale', abs(ui() - target) < .001, ui())


def selection():
    return m('blender.select').load(bpy.context.scene.hairmesh)


def rows(f):
    return m('core.tubesub').rows(state()[1].items[f.tid].p)


def strand(f):
    P = state()[1]
    m('core.curves').rebuild_dirty(P)
    return m('core.tube').strand(P, P.items[f.tid], P.items[f.cid])


def snapshot(f, memory=False):
    """(the project without the strand rows, the strand rows): saved, or in memory"""
    P = state()[1] if memory else saved()
    d = m('core.hairmesh_io').project_to_dict(P)
    sub = next(it for it in d['items'] if it['id'] == f.tid)['p'].pop('sub')
    return json.dumps(d, sort_keys=True), json.dumps(sub, sort_keys=True)


def rv():
    return view3d()[0].spaces.active.region_3d


def world(p):
    return state()[0].matrix_world @ Vector(m('blender.coords').to_blender(p))


def project(p):
    fn = m('blender.pick').region_projector(view3d()[1], rv(), state()[0].matrix_world)
    return Vector(fn(p)[:2])


def xy(f, sid):
    return project(strand(f).at[sid])


def face(f):
    with ov():
        bpy.ops.view3d.view_axis(type='FRONT')
    rv().view_perspective = 'ORTHO'
    rv().view_location = world(state()[1].anchors[f.aids[1]].pos.clone())
    rv().view_distance = 2.2 * m('blender.coords').root_scale(state()[0])
    yield from redraw()
    a, b = (project(state()[1].anchors[i].pos) for i in f.aids[::2])
    region = view3d()[1]
    rv().view_distance *= (b - a).length / min(.64 * region.height, .52 * region.width)
    yield from redraw()


def fixture():
    """one lock with Curls (its strand anchors sit off the main curve) and a strand curve of 8 anchors"""
    root, P = state()
    edit, TB, V3 = m('core.edit'), m('core.tube'), m('core.vec3').V3
    group = m('core.groups').createGroup(P, None, 'Strand Brush')
    c = edit.makeCurve(P, group.id)
    c.anchors = [edit.newAnchor(P, V3(.5, y, 0)) for y in (0., .5, 1.)]
    P.gen += 1
    m('core.curves').rebuild_dirty(P)
    t = TB.newTube(P, c, TB.builtinProfile('Diamond'))
    t.p.update(r0=.035, r1=.035, r2=.035, rRef=.035, step=.012, collapse=False, bend=0)
    curl = TB.newExtra(P, t, 'curl')
    curl.p.update(d0=.5, d1=.5, d2=.5, d3=.5, r0=.1, r1=.1, r2=.1, r3=0.)
    f = SimpleNamespace(gid=group.id, cid=c.id, tid=t.id, aids=[a.id for a in c.anchors])
    with ov():
        hm = bpy.context.scene.hairmesh
        hm.subtool = 'SELECT'; hm.gizmo_mode = 'NONE'; hm.live_preview = True
        bpy.context.space_data.show_region_ui = False
    commit(root, P, items=[t.id])
    yield from face(f)
    with ov():
        result = bpy.ops.hairmesh.strand_add()
    yield from redraw()
    f.ids = [r[0] for r in rows(f)]
    check('Strand curve added', result == {'FINISHED'} and len(f.ids) == 8, f.ids)
    return f


def choose(f, sids):
    Selection = m('core.selection').Selection
    sel = Selection([f.tid], [])
    if sids:
        sel.select_strand(f.tid, list(sids))
    m('blender.select').store(bpy.context.scene.hairmesh, sel)
    yield from redraw()


def brush_on(limit='SELECTION', target='ANCHORS', mode='SCREEN', radius=10, hardness=1.0, mirror=False):
    brush = m('blender.brush')
    bp = brush.props()
    bp.brush_anchor_target = target; bp.brush_anchor_limit = limit; bp.brush_anchor_mode = mode
    bp.brush_radius = radius; bp.brush_hardness = hardness; bp.brush_mirror = mirror
    bpy.context.scene.hairmesh.subtool = 'BRUSH'
    yield from redraw(10)
    if brush.running('ANCHOR') is None:
        with ov():
            bpy.ops.hairmesh.brush('INVOKE_DEFAULT', kind='ANCHOR')
        yield from redraw()
    return brush


def stroke(p, q, steps=6, keys=(), **mods):
    ev('MOUSEMOVE', 'NOTHING', *p)
    yield from wait()
    for k in keys:
        ev(k, 'PRESS', *p, **mods)
    ev('MOUSEMOVE', 'NOTHING', *p, **mods)
    yield from wait()
    ev('LEFTMOUSE', 'PRESS', *p, **mods)
    yield from wait()
    for j in range(1, steps + 1):
        ev('MOUSEMOVE', 'NOTHING', *p.lerp(q, j / steps), **mods)
        yield from wait()
    ev('LEFTMOUSE', 'RELEASE', *q, **mods)
    for k in reversed(keys):
        ev(k, 'RELEASE', *q)
    yield from redraw()


def mains(f):
    P = state()[1]
    return [tuple(P.anchors[a].pos.toArray()) for a in f.aids]


def push(name):
    with ov():
        bpy.ops.ed.undo_push(message=name)


def selected_anchors(f):
    brush = yield from brush_on('ANCHORS')
    check('Brush running', brush.running('ANCHOR') is not None)
    with ov():
        check('Strand curve drawn in the Brush sub-tool', m('blender.strands').wanted(bpy.context, state()[1], selection()))
        check('strands.active stays Select only (no strand picking in the Brush)', not m('blender.strands').active(bpy.context))
    sid = f.ids[3]
    s0 = strand(f)
    before, mem = snapshot(f), snapshot(f, True)
    push('Before strand brush')
    p = xy(f, sid)
    q = p + Vector((round(30 * ui()), round(-12 * ui())))
    # Selected Anchors with none selected: nothing moves.
    yield from stroke(p, q)
    check('Selected Anchors, none selected: nothing moves', snapshot(f) == before and snapshot(f, True) == mem)
    yield from choose(f, [sid])
    yield from stroke(p, q)
    after = snapshot(f)
    s1 = strand(f)
    check('Brush moves the selected strand anchor only: the main curve unchanged',
          after[0] == before[0] and after[1] != before[1] and snapshot(f, True) == after)
    check('Brushed strand anchor followed the pointer', (xy(f, sid) - q).length < 2, (xy(f, sid) - q).length)
    check('The other strand anchors stay', all(s1.at[i].distanceTo(s0.at[i]) < 1e-6 for i in f.ids if i != sid))
    check('The selection stays', selection().strand == (f.tid, [sid]), selection())
    # the same rows as a G drag: only this anchor's row differs, by an adjustment
    r0 = {r[0]: r for r in json.loads(before[1])['a']}
    r1 = {r[0]: r for r in json.loads(after[1])['a']}
    check('Only the brushed row changed', [i for i in f.ids if r0[i] != r1[i]] == [sid])
    yield from undo()
    check('One undo step restores the strand', snapshot(f) == before and snapshot(f, True)[1] == before[1])
    yield from redo()
    check('Redo brings the stroke back', snapshot(f) == after)
    yield from undo()


def selection_affect(f):
    """Selection with the modifier selected: the strand anchors inside the circle move (the main anchors as before:
    none under this circle)"""
    yield from choose(f, [])
    radius = round(90 / ui())                                       # (the same circle on screen at every UI scale)
    yield from brush_on('SELECTION', radius=radius, hardness=0.0)
    s0 = strand(f)
    sid = f.ids[5]
    p = xy(f, sid)
    q = p + Vector((round(-25 * ui()), 0))
    near = [i for i in f.ids if (xy(f, i) - p).length < radius * ui() - 1]
    main = [a for a in f.aids if (project(state()[1].anchors[a].pos) - p).length < radius * ui() + 1]
    check('Selection: more than one strand anchor under the circle', len(near) > 1, near)
    before = snapshot(f)
    push('Before Selection stroke')
    yield from stroke(p, q)
    s1 = strand(f)
    moved = [i for i in f.ids if s1.at[i].distanceTo(s0.at[i]) > 1e-6]
    check('Selection: the strand anchors inside the circle move, softer to the rim', set(moved) == set(near) and sid in moved,
          (moved, near, main))
    if not main:
        check('Selection: no main anchor under the circle, the main curve unchanged', snapshot(f)[0] == before[0])
    k = s1.at[sid].distanceTo(s0.at[sid])
    check('Selection: the centre one moves most', all(s1.at[i].distanceTo(s0.at[i]) <= k + 1e-9 for i in moved))
    yield from undo()
    check('Selection: one undo', snapshot(f) == before)


def smooth(f):
    yield from choose(f, [])
    yield from brush_on('ALL', radius=10, hardness=1.0)
    push('Before the kink')
    start = snapshot(f)[1]
    sid = f.ids[3]
    p = xy(f, sid)
    yield from stroke(p, p + Vector((round(40 * ui()), 0)))       # (a kink to smooth out)
    s0 = strand(f)
    mid = s0.at[f.ids[2]].clone().add(s0.at[f.ids[4]]).divideScalar(2)
    d0 = s0.at[sid].distanceTo(mid)
    before = snapshot(f)
    p = xy(f, sid)
    yield from stroke(p, p + Vector((1, 1)), steps=10, keys=('LEFT_SHIFT', 'LEFT_ALT'), shift=True, alt=True)
    s1 = strand(f)
    check('Shift+Alt smooths the strand anchor towards its neighbours', s1.at[sid].distanceTo(mid) < d0 - 1e-4,
          (d0, s1.at[sid].distanceTo(mid)))
    check('Smooth: the main curve unchanged', snapshot(f)[0] == before[0])
    smoothed = snapshot(f)
    yield from undo()
    check('Smooth: one undo step takes the smoothing back', snapshot(f) == before)
    yield from redo()
    check('Smooth: redo', snapshot(f) == smoothed)
    tip = f.ids[-1]
    tp = xy(f, tip)
    yield from stroke(tp, tp + Vector((1, 1)), steps=4, keys=('LEFT_SHIFT', 'LEFT_ALT'), shift=True, alt=True)
    check('Smooth: the tip stays', strand(f).at[tip].distanceTo(s1.at[tip]) < 1e-9)
    for _ in range(3):                                              # (the tip's stroke, the smoothing, the kink)
        yield from undo()
    check('Smooth: back to the fixture', snapshot(f)[1] == start, snapshot(f)[1])


def other_presses(f):
    yield from choose(f, [f.ids[3]])
    before = snapshot(f)
    p = xy(f, f.ids[3])
    q = p + Vector((round(30 * ui()), 0))
    yield from brush_on('ANCHORS', target='HANDLES')
    yield from stroke(p, q)
    check('Handles target: the strand anchors stay', snapshot(f)[1] == before[1])
    yield from brush_on('ANCHORS')
    yield from stroke(p, q, keys=('LEFT_CTRL', 'LEFT_SHIFT', 'LEFT_ALT'), ctrl=True, shift=True, alt=True)
    check('Inflate: the strand anchors stay', snapshot(f)[1] == before[1])
    yield from stroke(p, q, keys=('LEFT_CTRL', 'LEFT_ALT'), ctrl=True, alt=True)
    check('Shrink: the strand anchors stay', snapshot(f)[1] == before[1])


def adjustments_off(f):
    yield from choose(f, [f.ids[3]])
    with ov():
        bpy.context.window_manager.hairmesh_strand.strand_on = False
    yield from redraw(10)
    yield from brush_on('ANCHORS')
    before = snapshot(f)
    p = xy(f, f.ids[3])
    yield from stroke(p, p + Vector((round(30 * ui()), 0)))
    check('Use the Adjustments off: the brush leaves the strand alone', snapshot(f)[1] == before[1])
    with ov():
        bpy.context.window_manager.hairmesh_strand.strand_on = True
    yield from redraw(10)


def with_the_main_curve(f):
    """All, a big hard circle over the middle main anchor: the main curve moves and every strand anchor inside moves
    by the drag on screen, once (not again with the main curve under it); the ones outside follow the main curve"""
    yield from choose(f, [])
    R = 150
    yield from brush_on('ALL', radius=R, hardness=1.0)
    P = state()[1]
    p = project(P.anchors[f.aids[1]].pos)
    d = Vector((round(24 * ui()), round(16 * ui())))
    inside = [i for i in f.ids if (xy(f, i) - p).length < R * ui() - 2]
    old = {i: xy(f, i) for i in f.ids}
    a0 = P.anchors[f.aids[1]].pos.clone()
    before = snapshot(f)
    push('Before main + strand stroke')
    times = m('blender.brush').TIMES['dab']
    del times[:]
    yield from stroke(p, p + d, steps=8)
    print('[LIVE] dab ms (main and strand moving):', ' '.join(f'{1e3 * t:.1f}' for t in times), flush=True)
    P = state()[1]
    check('All: the main anchor under the circle moved', P.anchors[f.aids[1]].pos.distanceTo(a0) > 1e-3)
    err = max(((xy(f, i) - old[i]) - d).length for i in inside) if inside else None
    check('All: the strand anchors inside moved by the drag, once', inside and err < 2, (inside, err))
    yield from undo()
    check('All: one undo takes back the main curve and the strand', snapshot(f) == before)
    m('blender.select').store(bpy.context.scene.hairmesh, m('core.selection').Selection())
    yield from redraw()
    del times[:]
    yield from stroke(p, p + d, steps=8)
    print('[LIVE] dab ms (the same stroke, main anchors alone):', ' '.join(f'{1e3 * t:.1f}' for t in times), flush=True)
    yield from undo()


def selection_rules(f):
    """C4: Selection with strand anchors selected moves those alone, the main anchors stay; main anchors selected: no
    strand anchor moves; All keeps the strand selection"""
    P = state()[1]
    a = project(P.anchors[f.aids[1]].pos)
    sid = min(f.ids, key=lambda i: (xy(f, i) - a).length)
    radius = round(140 / ui())
    yield from choose(f, [sid])
    yield from brush_on('SELECTION', radius=radius, hardness=1.0)
    p = xy(f, sid)
    q = p + Vector((round(20 * ui()), 0))
    check('A main anchor lies under the circle', (a - p).length < radius * ui() - 2)
    s0 = strand(f); before = snapshot(f)
    push('Before Selection with strand anchors')
    yield from stroke(p, q)
    s1 = strand(f)
    check('Selection, strand anchors selected: the main curve stays', snapshot(f)[0] == before[0])
    check('Selection, strand anchors selected: only the selected one moves',
          [i for i in f.ids if s1.at[i].distanceTo(s0.at[i]) > 1e-6] == [sid])
    check('Selection keeps the strand selection', selection().strand == (f.tid, [sid]), selection())
    yield from undo()
    # R2: the Handles target keeps Selection as before (the strand selection does not turn it into the selection alone)
    brush = m('blender.brush'); AB = m('core.anchorbrush'); bp = brush.props()
    op = type('Op', (), {'temporary': False})()
    sel = selection()
    check('Selection, strand anchors selected: Anchors target limits the main anchors to the selection',
          brush.anchor_limit(op, bp, sel, 'ANCHORS') == AB.SELECTED)
    check('Selection, strand anchors selected: Handles target keeps Selection',
          brush.anchor_limit(op, bp, sel, 'HANDLES') == 'SELECTION')
    yield from brush_on('SELECTION', target='HANDLES', radius=radius, hardness=1.0)
    before_h = snapshot(f)
    yield from stroke(a, a + Vector((round(20 * ui()), round(15 * ui()))))
    after_h = snapshot(f)
    check('Selection + Handles, strand anchors selected: the main handles move as before',
          after_h[0] != before_h[0] and after_h[1] == before_h[1])
    yield from undo()
    check('Selection + Handles: undone', snapshot(f) == before_h)
    yield from brush_on('ALL', radius=radius, hardness=1.0)
    yield from stroke(p, q)
    s1 = strand(f)
    check('All with strand anchors selected: main and strand anchors move', snapshot(f)[0] != before[0]
          and sum(1 for i in f.ids if s1.at[i].distanceTo(s0.at[i]) > 1e-6) > 1)
    check('All keeps the strand selection', selection().strand == (f.tid, [sid]), selection())
    yield from undo()
    Selection = m('core.selection').Selection
    m('blender.select').store(bpy.context.scene.hairmesh, Selection([f.cid], []))
    yield from brush_on('SELECTION', radius=radius, hardness=1.0)
    check('The curve selected shows its strand curve', bool(m('blender.strands').shown(state()[1], selection())))
    yield from stroke(p, q)
    check('Selection, the main curve selected: no strand anchor moves', snapshot(f)[1] == before[1]
          and snapshot(f)[0] != before[0])
    yield from undo()
    check('Selection rules: undone', snapshot(f) == before)


def nothing_to_limit(f):
    """C6: Selected Anchors, strand anchors selected and nothing else: a shrink has nothing to move, and says so"""
    yield from choose(f, [f.ids[3]])
    yield from brush_on('ANCHORS')
    live = m('blender.live'); AB = m('core.anchorbrush')
    said = []
    real = live.notify

    def notify(context, text, *a, **k):
        said.append(text)
        return real(context, text, *a, **k)
    p = xy(f, f.ids[3])
    with patch.object(live, 'notify', notify):
        yield from stroke(p, p + Vector((10, 0)), keys=('LEFT_CTRL', 'LEFT_ALT'), ctrl=True, alt=True)
    check('Shrink with strand anchors alone: the Affect notice', AB.NOTHING_TO_LIMIT['ANCHORS'] in said, said)
    said.clear()
    with patch.object(live, 'notify', notify):
        yield from stroke(p, p + Vector((10, 0)))
    check('A drag with strand anchors selected: no notice', AB.NOTHING_TO_LIMIT['ANCHORS'] not in said, said)
    yield from undo()


def groups_and_surface(f):
    yield from choose(f, [])
    before = snapshot(f)
    sid = f.ids[4]
    p = xy(f, sid)
    q = p + Vector((round(20 * ui()), 0))
    yield from brush_on('GROUP', radius=round(12 / ui()) or 1)
    push('Before Selected Groups')
    s0 = strand(f)
    yield from stroke(p, q)
    check('Selected Groups (the modifier selected): the strand anchor of its lock moves',
          strand(f).at[sid].distanceTo(s0.at[sid]) > 1e-4)
    yield from undo()
    Selection = m('core.selection').Selection
    m('blender.select').store(bpy.context.scene.hairmesh, Selection([f.tid], []))
    yield from choose(f, [sid])
    yield from brush_on('ANCHORS', mode='SURFACE', radius=round(150 / ui()))
    push('Before Surface')
    main0 = mains(f)
    yield from stroke(p, q)
    s1 = strand(f)
    check('Surface: the selected strand anchor moves', s1.at[sid].distanceTo(s0.at[sid]) > 1e-4)
    check('Surface: the main curve stays', mains(f) == main0)           # (the project keeps the Brush's Mode: not compared)
    yield from undo()
    check('Groups and Surface: undone', snapshot(f) == before)


def smooth_with_main(f):
    """Shift+Alt over main and strand anchors together: both smooth, one undo step"""
    yield from choose(f, [])
    P = state()[1]
    a = project(P.anchors[f.aids[1]].pos)
    yield from brush_on('ALL', radius=round(10 / ui()) or 1)
    for sid in f.ids[2:5]:                                          # (kinks in the strand)
        p = xy(f, sid)
        yield from stroke(p, p + Vector((round(25 * ui()), 0)))
    P = state()[1]
    P.anchors[f.aids[1]].pos.x += .08                               # (and in the main curve)
    P.anchors[f.aids[1]].pos.z += .05
    commit(state()[0], P, items=[f.tid])
    yield from redraw()
    yield from brush_on('ALL', radius=round(160 / ui()), hardness=1.0)
    before = snapshot(f); a0 = state()[1].anchors[f.aids[1]].pos.clone()
    a = project(a0)
    yield from stroke(a, a + Vector((1, 1)), steps=10, keys=('LEFT_SHIFT', 'LEFT_ALT'), shift=True, alt=True)
    after = snapshot(f)
    check('Smooth over both: the main anchor moved', state()[1].anchors[f.aids[1]].pos.distanceTo(a0) > 1e-4)
    check('Smooth over both: the strand moved', after[1] != before[1])
    yield from undo()
    check('Smooth over both: one undo', snapshot(f) == before)
    return after


def roundtrip(f):
    yield from choose(f, [f.ids[3]])
    yield from brush_on('ANCHORS')
    p = xy(f, f.ids[3])
    yield from stroke(p, p + Vector((round(30 * ui()), round(10 * ui()))))
    after = snapshot(f)
    # (a project read from its text works out its centre again, which the frames start from: compare with that)
    Q = saved(); m('core.curves').rebuild_dirty(Q)
    s1 = m('core.tube').strand(Q, Q.items[f.tid], Q.items[f.cid])
    bpy.context.scene.hairmesh.subtool = 'SELECT'
    yield from redraw()
    yield from reopen()
    check('Reopened file keeps the brushed strand', snapshot(f) == after)
    err = max(strand(f).at[i].distanceTo(s1.at[i]) for i in f.ids)
    check('Reopened file: the strand anchors where the saved project puts them', err < 1e-9, err)


def mirror(f):
    """Apply Symmetry, then a Mirror X stroke on one side's strand anchor moves the copy's mirror anchor"""
    bpy.context.scene.hairmesh.subtool = 'SELECT'
    yield from redraw()
    root, P = state()
    P.S.center.x = 0.
    P.items[f.gid].sym = {'on': True, 'axis': 'x'}
    old = set(P.items)
    commit(root, P, items=[f.gid])
    with ov():
        result = bpy.ops.hairmesh.apply_symmetry()
    yield from redraw()
    P = state()[1]
    copies = [t for t in P.tubes() if t.id not in old]
    if not check('Apply Symmetry made the copy', result == {'FINISHED'} and len(copies) == 1):
        return
    n = copies[0]
    TB = m('core.tube'); m('core.curves').rebuild_dirty(P)
    sid = f.ids[3]
    yield from choose(f, [sid])
    yield from brush_on('ANCHORS', mirror=True)
    P = state()[1]
    L0 = {i: p.clone() for i, p in TB.strand(P, n, P.items[n.src]).at.items()}
    R0 = strand(f).at[sid].clone()
    lid = min(L0, key=lambda i: L0[i].distanceTo(m('core.vec3').V3(-R0.x, R0.y, R0.z)))
    p = xy(f, sid)
    yield from stroke(p, p + Vector((round(25 * ui()), round(15 * ui()))))
    P = state()[1]
    m('core.curves').rebuild_dirty(P)
    R1 = strand(f).at[sid]
    L1 = TB.strand(P, n, P.items[n.src]).at
    check('Mirror: the strand anchor moved', R1.distanceTo(R0) > 1e-3)
    check('Mirror: the copy\'s mirror anchor followed', L1[lid].distanceTo(m('core.vec3').V3(-R1.x, R1.y, R1.z)) < 1e-5,
          L1[lid].distanceTo(m('core.vec3').V3(-R1.x, R1.y, R1.z)))
    check('Mirror: the copy\'s other anchors stay', all(L1[i].distanceTo(L0[i]) < 1e-9 for i in L0 if i != lid))
    m('blender.brush').props().brush_mirror = False


def strand_failure(f):
    """C5: a strand step that raises is recorded, the strand anchors stop for the stroke, the main anchors go on"""
    yield from choose(f, [])
    yield from brush_on('ALL', radius=round(150 / ui()), hardness=1.0)
    SBm = m('blender.strand_brush'); errorlog = m('blender.errorlog')
    P = state()[1]
    a0 = P.anchors[f.aids[1]].pos.clone(); p = project(a0)
    before = snapshot(f)
    recorded = []
    real = errorlog.record

    def record(where, *a, **k):
        recorded.append(where)
        return real(where, *a, **k)

    def boom(*a, **k):
        raise RuntimeError('test: strand move')
    with patch.object(SBm, 'move', boom), patch.object(errorlog, 'record', record):
        yield from stroke(p, p + Vector((round(20 * ui()), round(10 * ui()))), steps=6)
    check('A strand failure is recorded once', recorded.count('brush: strand') == 1, recorded)
    check('A strand failure: the main anchors still moved', state()[1].anchors[f.aids[1]].pos.distanceTo(a0) > 1e-3)
    yield from undo()
    check('A strand failure: one undo', snapshot(f) == before)


def cost(f):
    brush = m('blender.brush')
    yield from choose(f, [])
    yield from brush_on('ALL', radius=60, hardness=0.5)
    p = xy(f, f.ids[4])
    del brush.TIMES['dab'][:]
    yield from stroke(p, p + Vector((round(30 * ui()), round(20 * ui()))), steps=12)
    dabs = list(brush.TIMES['dab'])
    print('[LIVE] dab ms (main + strand):', ' '.join(f'{1e3 * t:.1f}' for t in dabs), flush=True)
    check('Dab cost with strand anchors under the circle stays small', dabs and max(dabs) < 0.05, max(dabs) if dabs else None)
    yield from undo()


def test():
    yield from set_scale()
    root, P = state()
    for item in P.items.values():
        if item.type == 'group' and item.parent is None:
            item.visible = False
    f = yield from fixture()
    for case in (selected_anchors, selection_affect, smooth, selection_rules, nothing_to_limit, groups_and_surface,
                 smooth_with_main, with_the_main_curve, strand_failure, cost, other_presses, adjustments_off, roundtrip, mirror):
        print('[LIVE] group', case.__name__, flush=True)
        yield from case(f)
    bpy.context.scene.hairmesh.subtool = 'SELECT'
    yield from redraw()


run(test)
