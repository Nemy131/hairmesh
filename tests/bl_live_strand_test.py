# SPDX-License-Identifier: GPL-3.0-or-later
"""fork.36: run via tests/run_live.ps1 with HM_UI_SCALE=1 or 1.5.
HM_SHOTS requests window captures. HM_STRAND_SYM=1 includes Apply Symmetry; HM_STRAND_SYM=only runs that group alone.
"""
import copy
import json
import os
import sys
import time
from types import SimpleNamespace
from unittest.mock import patch

import bpy
from mathutils import Vector

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from hm_live import (check, commit, ev, m, ov, press, redraw, redo, reopen, run, saved, state, undo,
                     view3d, wait, wait_settings)


def ui():
    return bpy.context.preferences.system.ui_scale


def set_scale():
    target = float(os.environ.get('HM_UI_SCALE', '1').rstrip('%'))
    if target >= 100:
        target /= 100
    # system.ui_scale includes the display's DPI. The writable control is on view.
    for _ in range(5):
        if abs(ui() - target) < .001:
            break
        bpy.context.preferences.view.ui_scale *= target / ui()
        yield from redraw(10)
    check('System UI scale', abs(ui() - target) < .001, ui())


def shot(name):
    folder = os.environ.get('HM_SHOTS')
    if not folder:
        return
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, f'strand_{name}_{round(100 * ui())}.png')
    yield from redraw()
    with ov():
        result = bpy.ops.screen.screenshot(filepath=path, check_existing=False)
    check(name + ' screenshot', result == {'FINISHED'} and os.path.isfile(path) and os.path.getsize(path), path)


def said():
    """the refusals the add-on reports, in order: (level, text). Operator.report itself cannot be patched (bpy
    resolves the RNA function before a class attribute), so strands.say is wrapped; it still reports"""
    log = []
    strands = m('blender.strands')
    real = strands.say

    def say(op, text, level='INFO'):
        log.append((level, text))
        real(op, text, level)
    return log, patch.object(strands, 'say', say)

def selection():
    return m('blender.select').load(bpy.context.scene.hairmesh)


def tube(f):
    return state()[1].items[f.tid]


def rows(f):
    return m('core.tubesub').rows(tube(f).p)


def strand(f):
    P = state()[1]
    m('core.curves').rebuild_dirty(P)
    return m('core.tube').strand(P, P.items[f.tid], P.items[f.cid])


def snapshot(f, memory=False):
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


def face(f, pair=False):
    with ov():
        bpy.ops.view3d.view_axis(type='FRONT')
    rv().view_perspective = 'ORTHO'
    center = state()[1].anchors[f.aids[1]].pos.clone()
    if pair:
        center.x = 0
    rv().view_location = world(center)
    rv().view_distance = 2.2 * m('blender.coords').root_scale(state()[0])
    yield from redraw()
    a, b = (project(state()[1].anchors[i].pos) for i in f.aids[::2])
    region = view3d()[1]
    rv().view_distance *= (b - a).length / min(.64 * region.height, .52 * region.width)
    yield from redraw()


def fixture(name):
    root, P = state()
    edit, TB, V3 = m('core.edit'), m('core.tube'), m('core.vec3').V3
    for item in P.items.values():
        if item.type == 'group' and item.parent is None:
            item.visible = False
    group = m('core.groups').createGroup(P, None, name)
    c = edit.makeCurve(P, group.id)
    c.anchors = [edit.newAnchor(P, V3(.5, y, 0)) for y in (0., .5, 1.)]
    P.gen += 1
    m('core.handleedit').freeze(P, c.anchors[1])
    m('core.curves').rebuild_dirty(P)
    t = TB.newTube(P, c, TB.builtinProfile('Diamond'))
    t.p.update(r0=.035, r1=.035, r2=.035, rRef=.035, step=.012, collapse=False)
    curl = TB.newExtra(P, t, 'curl')
    # Two turns, with coincident main and strand tips for the tie test.
    curl.p.update(d0=.5, d1=.5, d2=.5, d3=.5, r0=.1, r1=.1, r2=.1, r3=0.)
    f = SimpleNamespace(gid=group.id, cid=c.id, tid=t.id, aids=[a.id for a in c.anchors])
    with ov():
        ctx = bpy.context
        tool = m('blender.tool')
        if not tool.is_active(ctx):
            bpy.ops.wm.tool_set_by_id(name=tool.TOOL_ID)
        ctx.scene.hairmesh.subtool = 'SELECT'
        ctx.scene.hairmesh.gizmo_mode = 'NONE'
        ctx.scene.hairmesh.live_preview = True
        ctx.space_data.show_region_ui = False
    commit(root, P, items=[t.id])
    yield from face(f)
    with ov():
        result = bpy.ops.hairmesh.strand_add()
    yield from redraw()
    f.ids = [r[0] for r in rows(f)]
    check(name + ' add', result == {'FINISHED'} and len(f.ids) == 8 and selection().items == [t.id], f.ids)
    shown = m('blender.strands').shown(state()[1], selection())
    check(name + ' strand shown', len(shown) == 1 and list(shown[0][2].at) == f.ids)
    return f


def choose(f, sid):
    with ov():
        result = bpy.ops.hairmesh.select(strand=f.tid, strand_anchor=sid)
    yield from redraw()
    check('Non-modal strand pick', result == {'FINISHED'} and selection().strand == (f.tid, [sid]))


def move(p, **mods):
    ev('MOUSEMOVE', 'NOTHING', *p, **mods)
    yield from wait(3)


def click(p, **mods):
    yield from move(p, **mods)
    press('LEFTMOUSE', *p, **mods)
    yield from redraw()


def begin(p, q, button='LEFTMOUSE'):
    yield from move(p)
    ev(button, 'PRESS', *p)
    yield from wait()
    yield from move(q)
    yield from redraw(8)                                            # live.schedule debounces the preview


def release(q, button='LEFTMOUSE', cancel=False):
    if cancel:
        press('ESC', *q)
        yield from wait()
    ev(button, 'RELEASE', *q)
    yield from redraw()


def live_object(f):
    return m('blender.live').live_objects(state()[0])[f.gid]


def centers(f):
    mesh = live_object(f).data
    spots = json.loads(mesh[m('blender.live').TUBES_KEY])
    _, start, count, n = next(s for s in spots if s[0] == f.tid)
    assert n == 4 and count % n == 0 and count >= 8
    return [sum((mesh.vertices[k + j].co for j in range(n)), Vector((0, 0, 0))) / n
            for k in range(start, start + count, n)]


def locality(before, after):
    # A horizontal drag leaves height equal to share. Convert can change the loop spacing.
    def at(line, z):
        for a, b in zip(line, line[1:]):
            if a.z <= z <= b.z and b.z > a.z:
                return a.lerp(b, (z - a.z) / (b.z - a.z))
        raise AssertionError(f'No live rings bracketing {z}')

    far = [i / 100 for i in range(2, 99) if i < 35 or i > 65]
    error = max((at(before, z) - at(after, z)).length for z in far)
    check('Live rings outside the neighbouring anchors stay in place', error < .001, error)
    check('Live rings at the drag move', (at(before, .5) - at(after, .5)).length > .025)


def drag_history(f):
    sid = f.ids[3]
    yield from shot('curve')
    yield from click(xy(f, sid))
    check('LMB picks one strand anchor', selection().strand == (f.tid, [sid]))
    before, original = snapshot(f), snapshot(f, True)
    old = centers(f)
    p = xy(f, sid)
    q = p + Vector((round(35 * ui()), 0))
    yield from begin(p, q)
    check('Preview only changes memory', snapshot(f, True) != original and snapshot(f) == before)
    yield from release(q, cancel=True)
    check('Esc restores memory, saved project and live rings', snapshot(f, True) == original
          and snapshot(f) == before and centers(f) == old)
    # fork.36: dragging from modifier-only selection and pressing Esc restores model and keeps clicked strand anchor selected.
    Selection = m('core.selection').Selection
    m('blender.select').store(bpy.context.scene.hairmesh, Selection([f.tid], []))
    yield from redraw()
    yield from begin(p, q)
    yield from release(q, cancel=True)
    check('Esc from modifier-only drag keeps clicked strand anchor selected',
          snapshot(f, True) == original and snapshot(f) == before and centers(f) == old
          and selection().strand == (f.tid, [sid]), selection())
    yield from shot('before')
    with ov():
        bpy.ops.ed.undo_push(message='Before strand drag')
    yield from begin(p, q)
    yield from release(q)
    after = snapshot(f)
    check('Only sub changed, including frozen handles and Extras in comparison',
          before[0] == after[0] and before[1] != after[1] and snapshot(f, True)[1] == after[1])
    check('Anchor followed pointer', (xy(f, sid) - q).length < 2)
    locality(old, centers(f))
    yield from shot('after')
    yield from undo()
    check('One undo restores strand', snapshot(f) == before and snapshot(f, True)[1] == before[1])
    yield from redo()
    check('Redo restores drag', snapshot(f) == after and snapshot(f, True)[1] == after[1])
    # fork.36: dragging away until the live preview rebuilds, then returning to the press point and releasing immediately.
    cur_snap, cur_mem = snapshot(f), snapshot(f, True)
    cur_centers = centers(f)
    p0 = xy(f, sid)
    q0 = p0 + Vector((round(35 * ui()), 0))
    yield from move(p0)
    ev('LEFTMOUSE', 'PRESS', *p0)
    yield from wait()
    yield from move(q0)
    deadline = time.monotonic() + 0.35
    yield from redraw(8)
    while time.monotonic() < deadline:
        yield from wait(1)
    yield from redraw(4)
    mid_centers = centers(f)
    mid_err = max((a - b).length for a, b in zip(cur_centers, mid_centers))
    check('Back-in-place drag builds an intermediate live preview', mid_err > 1e-4, mid_err)
    ev('MOUSEMOVE', 'NOTHING', *p0)
    ev('LEFTMOUSE', 'RELEASE', *p0)
    yield from redraw()
    end_err = max((a - b).length for a, b in zip(cur_centers, centers(f)))
    check('Back-in-place release redraws the live mesh at the start',
          end_err < 1e-6 and snapshot(f) == cur_snap and snapshot(f, True) == cur_mem,
          (end_err, snapshot(f) == cur_snap, snapshot(f, True) == cur_mem))


def selection_cases(f):
    tip = f.ids[-1]
    a = project(state()[1].anchors[f.aids[-1]].pos)
    check('Coincident tip projections', (a - xy(f, tip)).length < .01)
    yield from click(a)
    check('Strand wins the tie', selection().strand == (f.tid, [tip]))
    # Place both candidates within the pick radius, beyond the strand tie allowance.
    root, P = state()
    delta = 7 * ui() / (a - project(P.anchors[f.aids[0]].pos)).length
    e = m('blender.strand_edit').Edit(P, P.items[f.tid], P.items[f.cid], [tip])
    e.move((delta, 0, 0))
    commit(root, P, items=[f.tid])
    yield from redraw()
    b = xy(f, tip)
    check('Both tips within reach', 5 * ui() < (a - b).length < 9 * ui())
    yield from click(a)
    check('Closer main anchor wins', selection().anchors == [f.aids[-1]] and not selection().strand)
    yield from click(b)
    check('Closer strand anchor wins', selection().strand == (f.tid, [tip]))
    yield from click(xy(f, f.ids[1]), shift=True)
    check('Shift adds', selection().strand_ids == [tip, f.ids[1]])
    yield from click(b, ctrl=True)
    check('Ctrl removes', selection().strand_ids == [f.ids[1]])
    p, q = (xy(f, i) for i in f.ids[:2])
    left = min(p.x, q.x, a.x) - 40 * ui()
    right = max(p.x, q.x, a.x) + 40 * ui()
    pad = (q.y - p.y) * .35
    end = (right, q.y + pad)
    yield from begin((left, p.y - pad), end)
    yield from release(end)
    check('Box selects two squares', selection().strand == (f.tid, f.ids[:2]), selection())
    press('A')
    yield from redraw()
    check('A selects all strand anchors', selection().strand_ids == f.ids)
    press('A')
    yield from redraw()
    check('Second A selects ordinary anchors', not selection().strand and set(selection().anchors) == set(f.aids))
    yield from choose(f, f.ids[1])
    target = world(strand(f).at[f.ids[1]])
    old = rv().view_location.copy()
    with ov():
        result = bpy.ops.hairmesh.frame_selection()
    yield from redraw()
    check('Numpad . centers on the strand anchor', result == {'FINISHED'} and (rv().view_location - target).length < 1e-5
          and (old - target).length > 1e-5)
    yield from face(f)


def insert_delete(f):
    s = strand(f)
    k = min(range(len(s.share)), key=lambda i: abs(s.share[i] - .3125))
    p = project(s.line[k])
    q = p + Vector((34 * ui(), 0))
    before, old = snapshot(f), selection().strand
    yield from begin(p, q, 'RIGHTMOUSE')
    check('RMB inserts before release', len(rows(f)) == len(f.ids) + 1 and snapshot(f) == before)
    yield from release(q, 'RIGHTMOUSE', cancel=True)
    check('Esc restores insertion and previous selection', snapshot(f) == before and selection().strand == old
          and [r[0] for r in rows(f)] == f.ids)
    yield from move(p)
    press('RIGHTMOUSE', *p)
    yield from redraw()
    sid, = selection().strand_ids
    check('RMB saves the new anchor', sid not in f.ids and sid in strand(f).at and snapshot(f)[1] != before[1])
    yield from click(xy(f, f.ids[-1]), shift=True)
    check('Delete includes a displaced tip', selection().strand_ids == [sid, f.ids[-1]] and any(rows(f)[-1][2:]))
    ops = m('blender.ops_select')
    prompts = []
    question = ops.delete_question

    def capture(P, sel):
        prompts.append(question(P, sel))
        return prompts[-1]

    with patch.object(ops, 'delete_question', capture):
        press('X', *p)
        yield from redraw()
    check('X asks about strand anchors', prompts == ['Delete 2 strand anchors?'], prompts)
    press('ESC', *p)
    yield from redraw()
    with ov():
        result = bpy.ops.hairmesh.delete_now()
    yield from redraw()
    check('Delete removes the insertion and resets the tip', result == {'FINISHED'}
          and [r[0] for r in rows(f)] == f.ids and rows(f)[-1][2:] == (0, 0, 0)
          and selection().items == [f.tid] and selection().strand is None)


def guard_cases(f):
    yield from choose(f, f.ids[3])
    p = project(state()[1].anchors[f.aids[1]].pos)
    yield from move(p)
    ops, ta = m('blender.ops_strand'), m('blender.ops_tubeanchor')
    before = snapshot(f), snapshot(f, True), selection().strand
    for key, mod, cls, msg in (
            ('D', 'shift', ops.HAIRMESH_OT_strand_no_duplicate,
             'Strand curve anchors cannot be duplicated: right-click the strand curve to add one'),
            ('S', 'alt', ta.HAIRMESH_OT_anchor_thickness,
             'Thickness and Tilt belong to the anchors of the main curve: select one of those')):
        reports, spy = said()
        with spy:
            ev('LEFT_' + mod.upper(), 'PRESS', *p, **{mod: True})
            press(key, *p, **{mod: True})
            ev('LEFT_' + mod.upper(), 'RELEASE', *p)
            yield from redraw()
        check(mod + '+' + key + ' refused with INFO', reports == [('INFO', msg)], reports)
        check(mod + '+' + key + ' unchanged', before == (snapshot(f), snapshot(f, True), selection().strand))

    brush = m('blender.brush')
    bp = brush.props()
    old_limit = bp.brush_anchor_limit                               # fork.36: restore limit after test
    bp.brush_anchor_target = 'ANCHORS'
    bp.brush_anchor_limit = 'ANCHORS'
    bp.brush_anchor_mode = 'SCREEN'
    bpy.context.scene.hairmesh.subtool = 'BRUSH'
    yield from redraw(10)
    if brush.running('ANCHOR') is None:
        with ov():
            bpy.ops.hairmesh.brush('INVOKE_DEFAULT', kind='ANCHOR')
        yield from redraw()
    warn = "The Brush moves the main curve's anchors: deselect the strand curve's first"
    reports, spy = said()
    check('Anchor brush active', brush.running('ANCHOR') is not None)
    with spy:
        for _ in range(2):
            q = p + Vector((45 * ui(), 0))
            yield from begin(p, q)
            yield from release(q)
    check('Brush warns once', reports == [('INFO', warn)], reports)
    check('Brush leaves model and strand selection alone', before == (snapshot(f), snapshot(f, True), selection().strand))
    # fork.36: also verify brush_anchor_limit='ALL' leaves model and strand selection untouched.
    bp.brush_anchor_limit = 'ALL'
    try:
        q = p + Vector((45 * ui(), 0))
        yield from begin(p, q)
        yield from release(q)
        check('Brush (limit ALL) leaves model and strand selection alone',
              before == (snapshot(f), snapshot(f, True), selection().strand))
    finally:
        bp.brush_anchor_limit = old_limit
    bpy.context.scene.hairmesh.subtool = 'SELECT'
    yield from redraw(10)


def ctrl_shift(f):
    # fork.34's Ctrl+Shift handle brush starts only for selected curves; a strand selection is the modifier alone.
    brush = m('blender.brush')
    CS = dict(ctrl=True, shift=True)
    yield from choose(f, f.ids[3])
    p, q = xy(f, f.ids[3]), xy(f, f.ids[2])
    before = snapshot(f), snapshot(f, True)
    yield from move(p)
    ev('LEFT_CTRL', 'PRESS', *p, ctrl=True)
    ev('LEFT_SHIFT', 'PRESS', *p, **CS)
    yield from redraw()
    check('Ctrl+Shift held: no handle brush for a strand selection', brush.running('ANCHOR') is None)
    press('LEFTMOUSE', *q, **CS)
    yield from redraw()
    check('Ctrl+Shift click adds a strand anchor (as Ctrl), no handle brush',
          selection().strand == (f.tid, [f.ids[3], f.ids[2]]) and brush.running('ANCHOR') is None, selection())
    check('Ctrl+Shift click leaves the model alone', before == (snapshot(f), snapshot(f, True)))
    press('LEFTMOUSE', *q, **CS)
    yield from redraw()
    check('Second Ctrl+Shift click removes it again', selection().strand == (f.tid, [f.ids[3]]), selection())
    with ov():
        bpy.ops.ed.undo_push(message='Before Ctrl+Shift strand drag')
    r = q + Vector((round(30 * ui()), 0))
    ev('MOUSEMOVE', 'NOTHING', *q, **CS)
    ev('LEFTMOUSE', 'PRESS', *q, **CS)
    yield from wait()
    for j in range(1, 5):
        ev('MOUSEMOVE', 'NOTHING', *(q.lerp(r, j / 4)), **CS)
        yield from wait()
    yield from redraw(8)
    check('Ctrl+Shift drag is a strand drag, not the handle brush', brush.running('ANCHOR') is None)
    ev('LEFTMOUSE', 'RELEASE', *r, **CS)
    yield from redraw()
    ev('LEFT_SHIFT', 'RELEASE', *r, ctrl=True)
    ev('LEFT_CTRL', 'RELEASE', *r)
    yield from redraw()
    after = snapshot(f)
    check('Ctrl+Shift drag moves the strand only, main curve and its handles unchanged',
          after[0] == before[0][0] and after[1] != before[0][1], after[1])
    check('Ctrl+Shift drag keeps both strand anchors selected', selection().strand == (f.tid, [f.ids[3], f.ids[2]]))
    check('Dragged strand anchor followed the pointer', (xy(f, f.ids[2]) - r).length < 2)
    yield from undo()
    check('One undo restores the strand', snapshot(f) == before[0])


def sheet(f):
    wm = bpy.context.window_manager
    SUB = m('core.tubesub')
    props = wm.hairmesh_strand
    check('Sheet reads count and switch', props.strand_count == len(f.ids) and props.strand_on)
    if os.environ.get('HM_SHOTS'):
        tool = m('blender.tool')
        with ov():
            tool.prefs.get(bpy.context).menu_tab = 'SELECTION'
            for key in ('tube_part_0', 'tube_part_1', 'tube_part_2'):
                tool.set_block_open(bpy.context, key, False)
            tool.set_block_open(bpy.context, 'strand_curve', True)
        region = view3d()[1]
        p = region.width * .4, region.height * .8
        yield from move(p)
        seen = set()
        draw = tool.draw_item

        def observe(layout, hm, item, width=None):
            draw(layout, hm, item, width)
            if item[0] == 'prop':
                seen.add(item[1])

        with patch.object(tool, 'draw_item', observe):
            press('D', *p)
            yield from redraw(10)
            yield from shot('sheet')
        check('Sheet drew both fields', {'strand_count', 'strand_on'} <= seen, sorted(seen))
        press('ESC', *p)
        yield from redraw()
    with ov():
        wm.hairmesh_strand.strand_count = 6
    yield from wait_settings()
    check('Resample clears local ids and retains the modifier', props.strand_count == 6 and len(rows(f)) == 6
          and selection().strand is None and selection().items == [f.tid] and SUB.moved(saved().items[f.tid].p))
    sid = rows(f)[2][0]
    yield from choose(f, sid)
    adjusted = rows(f)
    moved = strand(f).at[sid].clone()
    with ov():
        props.strand_on = False
    yield from wait_settings()
    s = strand(f)
    check('Off keeps offsets and shows unadjusted lock', not SUB.on(saved().items[f.tid].p) and rows(f) == adjusted
          and s.at[sid].distanceTo(s.base[sid]) < 1e-6 and moved.distanceTo(s.at[sid]) > .01)
    p = xy(f, sid)
    q = p + Vector((40, 0))
    off = m('blender.strand_edit').OFF
    reports, spy = said()
    with spy:
        yield from begin(p, q)
        yield from move(q + Vector((5, 0)))
        yield from release(q)
    check('Off refuses drag once', rows(f) == adjusted and reports == [('INFO', off)], reports)
    with ov():
        props.strand_on = True
    yield from wait_settings()
    check('On restores adjustment and selection', SUB.moved(saved().items[f.tid].p)
          and strand(f).at[sid].distanceTo(moved) < 1e-6 and selection().strand == (f.tid, [sid]))


def undo_steps(f):
    # fork.36: single-step undo/redo for sheet actions, slider sweep without drift, delete modifier and outliner pick.
    wm = bpy.context.window_manager
    props = wm.hairmesh_strand
    SUB = m('core.tubesub')
    TA = m('core.tubeanchor')
    orig_p = copy.deepcopy(tube(f).p)
    # (bpy.ops from a script pushes an undo step only with undo=True: the second positional argument, as a click does)
    orig_sel = selection().strand

    # Move a second anchor so Reset Selected leaves another moved anchor for Reset All.
    sid1 = rows(f)[1][0]
    yield from choose(f, sid1)
    p = xy(f, sid1)
    q = p + Vector((round(25 * ui()), 0))
    yield from begin(p, q)
    yield from release(q)

    before = snapshot(f), snapshot(f, True)
    with ov():
        bpy.ops.ed.undo_push(message='Before strand reset selected')
        r = bpy.ops.hairmesh.strand_reset('EXEC_DEFAULT', True, scope='SELECTED')
    yield from redraw()
    after = snapshot(f), snapshot(f, True)
    check('Reset selected finished', r == {'FINISHED'} and after[0][1] != before[0][1]
          and SUB.moved(saved().items[f.tid].p), r)
    yield from undo()
    check('Reset selected one undo', snapshot(f) == before[0] and snapshot(f, True) == before[1])
    yield from redo()
    check('Reset selected redo', snapshot(f) == after[0] and snapshot(f, True) == after[1])

    before = snapshot(f), snapshot(f, True)
    with ov():
        bpy.ops.ed.undo_push(message='Before strand reset all')
        r = bpy.ops.hairmesh.strand_reset('EXEC_DEFAULT', True, scope='ALL')
    yield from redraw()
    after = snapshot(f), snapshot(f, True)
    check('Reset all finished', r == {'FINISHED'} and not SUB.moved(saved().items[f.tid].p), r)
    yield from undo()
    check('Reset all one undo', snapshot(f) == before[0] and snapshot(f, True) == before[1])
    yield from redo()
    check('Reset all redo', snapshot(f) == after[0] and snapshot(f, True) == after[1])
    yield from undo()

    before = snapshot(f), snapshot(f, True)
    with ov():
        bpy.ops.ed.undo_push(message='Before strand count')
        props.strand_count = 8
    yield from wait_settings()
    after = snapshot(f), snapshot(f, True)
    check('Anchors count changed to 8', len(rows(f)) == 8 and after[0][1] != before[0][1], len(rows(f)))
    yield from undo()
    check('Anchors count one undo', snapshot(f) == before[0] and snapshot(f, True) == before[1])
    yield from redo()
    check('Anchors count redo', snapshot(f) == after[0] and snapshot(f, True) == after[1])

    before = snapshot(f), snapshot(f, True)
    with ov():
        bpy.ops.ed.undo_push(message='Before strand off')
        props.strand_on = False
    yield from wait_settings()
    after = snapshot(f), snapshot(f, True)
    check('Use adjustments off', not SUB.on(saved().items[f.tid].p) and after[0][1] != before[0][1])
    yield from undo()
    check('Use adjustments off one undo', snapshot(f) == before[0] and snapshot(f, True) == before[1])
    yield from redo()
    check('Use adjustments off redo', snapshot(f) == after[0] and snapshot(f, True) == after[1])
    yield from undo()

    # Step 8->...->20->...->8 within one deferred interaction: must match single resample from start t.p.
    c = state()[1].items[f.cid]
    closed = TA._loops(c.closed, c.anchors)
    want_rows = SUB.rows(SUB.resampled(tube(f).p, 8, closed))
    with ov():
        bpy.ops.ed.undo_push(message='Before strand slider sweep')
    for n in (*range(9, 21), *range(19, 7, -1)):
        with ov():
            props.strand_count = n
        yield from wait(1)
    yield from wait_settings()
    got_rows = rows(f)
    err = (max(abs(a - b) for r1, r2 in zip(got_rows, want_rows) for a, b in zip(r1[1:], r2[1:]))
           if len(got_rows) == len(want_rows) else 999.0)
    check('Anchors slider sweep matches single resample', len(got_rows) == len(want_rows) and err < 1e-7, err)

    before_rm = snapshot(f), snapshot(f, True)
    with ov():
        bpy.ops.ed.undo_push(message='Before strand remove')
        r = bpy.ops.hairmesh.strand_remove('EXEC_DEFAULT', True)
    yield from redraw()
    check('Remove strand curve', r == {'FINISHED'} and not SUB.has(saved().items[f.tid].p) and not SUB.has(tube(f).p), r)
    yield from undo()
    check('Remove strand curve one undo', snapshot(f) == before_rm[0] and snapshot(f, True) == before_rm[1])
    yield from redo()
    check('Remove strand curve redo', not SUB.has(saved().items[f.tid].p) and not SUB.has(tube(f).p))

    with ov():
        bpy.ops.ed.undo_push(message='Before strand add')
        r = bpy.ops.hairmesh.strand_add('EXEC_DEFAULT', True)
    yield from redraw()
    after_add = snapshot(f), snapshot(f, True)
    check('Add strand curve', r == {'FINISHED'} and SUB.has(saved().items[f.tid].p) and len(rows(f)) == 8, r)
    yield from undo()
    check('Add strand curve one undo', not SUB.has(saved().items[f.tid].p) and not SUB.has(tube(f).p))
    yield from redo()
    check('Add strand curve redo', snapshot(f) == after_add[0] and snapshot(f, True) == after_add[1])

    # Sheet Delete Modifier and Outliner bar Delete both call delete_selected(keep_shape=False, item=True).
    yield from choose(f, rows(f)[1][0])
    before_del = snapshot(f), snapshot(f, True)
    with ov():
        bpy.ops.ed.undo_push(message='Before delete modifier')
        r = bpy.ops.hairmesh.delete_selected('EXEC_DEFAULT', True, keep_shape=False, item=True)
    yield from redraw()
    check('Delete modifier removes tube with strand selected',
          r == {'FINISHED'} and f.tid not in saved().items and f.tid not in state()[1].items, r)
    yield from undo()
    check('Delete modifier one undo restores tube and sub',
          f.tid in saved().items and snapshot(f) == before_del[0] and snapshot(f, True) == before_del[1])
    yield from redo()
    check('Delete modifier redo', f.tid not in saved().items and f.tid not in state()[1].items)
    yield from undo()

    # Clicking another row in the Outliner (hairmesh.select_item) clears strand selection.
    yield from choose(f, rows(f)[1][0])
    with ov():
        r = bpy.ops.hairmesh.select_item(item=f.cid)
    yield from redraw()
    check('Outliner row click clears strand selection',
          r == {'FINISHED'} and selection().strand is None and selection().items == [f.cid], selection())

    # fork.36: Esc on the Anchors slider restores model and strand selection so Delete removes only the strand anchor.
    # Assigning props.strand_count from Python starts the deferred watcher with held=False (no real UI slider drag),
    # where an ESC key event ends/commits rather than cancels; invoke deferred._restore directly instead.
    yield from choose(f, rows(f)[1][0])
    n0 = len(rows(f))
    before_esc = snapshot(f), snapshot(f, True)
    sel_esc = selection().strand
    with ov():
        props.strand_count = n0 + 2
        m('blender.deferred')._restore(bpy.context)
    yield from wait_settings()
    check('Slider Esc restores count, snapshot and strand selection',
          len(rows(f)) == n0 and snapshot(f) == before_esc[0] and snapshot(f, True) == before_esc[1]
          and selection().strand == sel_esc, (len(rows(f)), selection()))
    with ov():
        r = bpy.ops.hairmesh.delete_now()
    yield from redraw()
    check('Delete after slider Esc removes only the strand anchor',
          r == {'FINISHED'} and f.tid in saved().items and f.tid in state()[1].items
          and len(rows(f)) == n0 - 1 and selection().strand is None and selection().items == [f.tid],
          (r, len(rows(f)), selection()))

    # Restore exact pre-group state for toon_drag and round_trip_and_convert.
    root, P = state()
    P.items[f.tid].p = orig_p
    P.items[f.tid].dirty = True; P.rev += 1
    commit(root, P, items=[f.tid])
    yield from choose(f, orig_sel[1][0])


def toon_drag(f):
    mesh = bpy.data.meshes.new('Shader source')
    mesh.from_pydata([(2, 0, 0), (3, 0, 0), (2, 0, 1)], [], [(0, 1, 2)])
    source = bpy.data.objects.new('Body', mesh)
    bpy.context.scene.collection.objects.link(source)
    mat = bpy.data.materials.new('Toon')
    mesh.materials.append(mat)
    tree = mat.node_tree
    tree.nodes.clear()
    group = bpy.data.node_groups.new('Toon group', 'ShaderNodeTree')
    group.interface.new_socket(name='BaseColor', in_out='INPUT', socket_type='NodeSocketColor')
    group.interface.new_socket(name='Shader', in_out='OUTPUT', socket_type='NodeSocketShader')
    bsdf = group.nodes.new('ShaderNodeBsdfDiffuse')
    group.links.new(group.nodes.new('NodeGroupInput').outputs[0], bsdf.inputs['Color'])
    group.links.new(bsdf.outputs[0], group.nodes.new('NodeGroupOutput').inputs[0])
    node = tree.nodes.new('ShaderNodeGroup')
    node.node_tree = group
    node.inputs['BaseColor'].default_value = (.25, .5, .125, 1.)
    tree.links.new(node.outputs[0], tree.nodes.new('ShaderNodeOutputMaterial').inputs['Surface'])
    hm = bpy.context.scene.hairmesh
    hm.live_shader_source = source
    with ov():
        result = bpy.ops.hairmesh.live_shader_on()
    yield from redraw(12)
    material = hm.live_shader_template.data.materials[0]
    check('Live Shader copied Toon', result == {'FINISHED'} and material != mat and live_object(f).data.materials[0] == material)
    old = centers(f)
    p = xy(f, rows(f)[1][0])
    q = p + Vector((-28 * ui(), 0))
    yield from begin(p, q)
    check('Updated live mesh keeps Toon during drag', old != centers(f) and live_object(f).data.materials[0] == material)
    yield from release(q)
    check('Committed mesh keeps Toon', live_object(f).data.materials[0] == material)
    with ov():
        bpy.ops.hairmesh.live_shader_off()
    yield from redraw()


def round_trip_and_convert(f):
    before, selected = snapshot(f)[1], selection().strand
    _, P = yield from reopen()
    check('Reopen restores sub and ordered local ids', snapshot(f)[1] == before and selected is not None
          and selection().strand == selected and m('core.tubesub').moved(P.items[f.tid].p))
    TB = m('core.tube')
    m('core.curves').rebuild_dirty(P)
    old = set(P.items)
    # The count is six, so the original drag is still at the middle knot.
    t, c = P.items[f.tid], P.items[f.cid]                          # fork.37: Bend Angle on (15° default) samples more frames
    expected = TB.ringsAt(P, t, c, [.5], TB.bendRingCount(P, t, c) if TB.bendOf(t.p) > 0 else TB.CONVERT_NR)[0]
    with ov():
        result = bpy.ops.hairmesh.convert_tube()
    yield from redraw()
    P = saved()
    edges = [c for c in P.curves() if c.id not in old]
    walls = [w for w in P.surfaces() if w.id not in old]
    check('Convert creates four Diamond edges and walls', result == {'FINISHED'} and f.tid not in P.items
          and f.cid not in P.items and len(edges) == len(walls) == 4)
    points = [a.pos for c in edges for a in c.anchors]
    check('Converted corners include the adjusted section', points and
          max(min(q.distanceTo(p) for p in points) for q in expected) < 1e-4)


def symmetry():
    f = yield from fixture('Twin tail')
    root, P = state()
    P.S.center.x = 0.
    P.items[f.gid].sym = {'on': True, 'axis': 'x'}
    t = P.items[f.tid]
    t.p = m('core.tubesub').placed(t.p, {f.ids[3]: (.07, -.04, .015)})
    t.dirty = True; P.rev += 1
    strands = m('blender.strands')
    build = strands._build
    mirrors = []

    def observe(*args):
        data = build(*args)
        mirrors.extend(batch for batch, width, col, alpha in data[0] if width == 2 and col == strands.LINE and alpha == .35)
        return data

    with patch.object(strands, '_build', observe):
        commit(root, P, items=[t.id])
        yield from face(f, pair=True)
        yield from shot('mirrored_pair')
    check('Live symmetry draws a thin mirrored strand', bool(mirrors))
    root, P = state()
    axis = P.S.center.x
    old = set(P.items)
    commit(root, P, items=[f.gid])
    with ov():
        result = bpy.ops.hairmesh.apply_symmetry()
    yield from redraw()
    P = state()[1]
    m('core.curves').rebuild_dirty(P)
    copies = [t for t in P.tubes() if t.id not in old]
    if not check('Apply creates one mirror', result == {'FINISHED'} and len(copies) == 1 and not P.items[f.gid].sym['on']):
        return
    TB = m('core.tube')
    src, dst = P.items[f.tid], copies[0]
    a, b = (TB.strand(P, t, P.items[t.src]) for t in (src, dst))

    def reflected(p):
        q = p.clone()
        q.x = 2 * axis - q.x
        return q

    check('Mirror centre line within 1e-4', a.share == b.share and
          max(reflected(p).distanceTo(q) for p, q in zip(a.line, b.line)) <= 1e-4)
    left, right = (TB.ringsAt(P, t, P.items[t.src], a.share) for t in (src, dst))
    # A reflected ring may reverse its winding.
    error = max(min(reflected(p).distanceTo(q) for q in ring_b)
                for ring_a, ring_b in zip(left, right) for p in ring_a)
    check('Mirror surface corners within 1e-4', len(left) == len(right) and error <= 1e-4, error)


def test():
    yield from set_scale()
    if os.environ.get('HM_STRAND_SYM') == 'only':                  # the Apply Symmetry group alone (it waits for fork.33)
        yield from symmetry()
        return
    f = yield from fixture('Strand Curve')
    for case in (drag_history, selection_cases, insert_delete, guard_cases, ctrl_shift, sheet, undo_steps, toon_drag, round_trip_and_convert):
        print('[LIVE] group', case.__name__, flush=True)
        yield from case(f)
    if os.environ.get('HM_STRAND_SYM') == '1':
        yield from symmetry()
    else:
        print('[LIVE] SKIP Apply Symmetry (set HM_STRAND_SYM=1)', flush=True)


run(test)
