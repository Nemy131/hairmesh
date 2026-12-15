# SPDX-License-Identifier: GPL-3.0-or-later
# Fork (Nemy131/hairmesh) fork.28: real Anchors strokes in an isolated Blender 5.3.0 UI.
#   powershell -ExecutionPolicy Bypass -File tests/run_live.ps1 -Test tests/bl_live_brush_handle_follow_test.py -Log <log>
# HM_SHOTS: optional screenshot folder.
import math
import os
import sys
from unittest.mock import patch

import bpy
from mathutils import Vector

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from hm_live import check, commit, ev, m, ov, press, redraw, run, saved, state, view3d, wait

EPS = 1e-9


def fixture():
    root, P = state()
    edit = m('core.edit'); V3 = m('core.vec3').V3
    curves = []
    for y in (.55, .25):                                            # a lock so Shift+Ctrl really inflates
        h = edit.makeCurve(P, None)
        h.anchors = [edit.newAnchor(P, V3(i*.2, y, .1)) for i in range(-2, 3)]
        curves.append(h)
    P.gen += 1
    h, g = curves
    m('core.walls').makeSurface(P, h, g)
    for a in h.anchors:
        m('core.handleedit').freeze(P, a)
    # Aligned but deliberately off the automatic tangent at both neighbours.
    for a in h.anchors[1::2]:
        o = h.ovr[a.id]
        o.in_.y = -.015; o.out.y = .015
    a = h.anchors[2]
    commit(root, P, anchors=[a.id], push=False)
    with ov():
        bpy.ops.view3d.view_axis(type='FRONT')
    rv = view3d()[0].spaces.active.region_3d
    rv.view_perspective = 'ORTHO'
    rv.view_location = root.matrix_world @ Vector(m('blender.coords').to_blender(a.pos))
    yield from redraw()
    for _ in range(5):
        span = math.dist(pixel(a.pos), pixel(h.anchors[3].pos))
        if 120 < span < 170:
            break
        rv.view_distance *= max(.05, min(20., span / 145))
        yield from redraw()
    return h.id, a.id


def pixel(p):
    root, _ = state()
    area, region = view3d()
    proj = m('blender.pick').region_projector(region, area.spaces.active.region_3d, root.matrix_world)
    return proj(p)[:2]


def geometry(P, cid):
    h = P.items[cid]
    return ([a.pos.toArray() for a in h.anchors],
            {i: [v.toArray() if v is not None else None for v in (o.in_, o.out)] for i, o in h.ovr.items()})


def line(h, i):
    o = h.ovr[h.anchors[i].id]
    return (o.out.angleTo(m('core.curves').autoTangent(h.anchors, i)),
            o.in_.clone().normalize().add(o.out.clone().normalize()).length())


def stroke(aid, dx, dy, esc=False, tip=False, **mods):
    P = state()[1]; a = P.anchors[aid]
    p = next(h.pos for h in m('core.handleedit').handles_of(P, a) if h.side == 'out') if tip else a.pos
    x, y = pixel(p)
    ev('MOUSEMOVE', 'NOTHING', x, y, **mods); yield from wait(4)
    ev('LEFTMOUSE', 'PRESS', x, y, **mods); yield from wait(3)
    for j in range(1, 5):
        ev('MOUSEMOVE', 'NOTHING', x + j*dx/4, y + j*dy/4, **mods)
        yield from wait(3)
    if esc:
        press('ESC', x+dx, y+dy); yield from wait(5)
        op = m('blender.brush').running('ANCHOR')
        check('Esc ends stroke before release', op is not None and op.stroke is None)
    ev('LEFTMOUSE', 'RELEASE', x+dx, y+dy, **mods)
    yield from redraw(10)


def history(redo=False):
    ev('LEFT_CTRL', 'PRESS', ctrl=True)
    if redo:
        ev('LEFT_SHIFT', 'PRESS', ctrl=True, shift=True)
    press('Z', ctrl=True, shift=redo)
    if redo:
        ev('LEFT_SHIFT', 'RELEASE', ctrl=True)
    ev('LEFT_CTRL', 'RELEASE')
    yield from redraw(14)


def popup(active):
    tool = m('blender.tool')
    drawn = []
    original = tool.draw_item

    def observe(layout, hm, item, width=None):
        original(layout, hm, item, width)
        if item[:2] == ('prop', 'brush_follow'):
            drawn.append((item[2], item[3]['active']))

    with ov():
        prefs = tool.prefs.get(bpy.context)
        if prefs is not None:
            prefs.menu_tab = 'SELECTION'
    with patch.object(tool, 'draw_item', observe):
        ev('MOUSEMOVE', 'NOTHING'); yield from wait()
        press('D'); yield from redraw(10)
        check('D panel draws Follow Handles, active=' + str(active), ('Handles', active) in drawn, drawn)
        shots = os.environ.get('HM_SHOTS')
        if shots:
            os.makedirs(shots, exist_ok=True)
            name = 'follow_anchors.png' if active else 'follow_handles.png'
            with ov():
                bpy.ops.screen.screenshot(filepath=os.path.join(shots, name))
        press('ESC'); yield from redraw()


class Forward:
    """Observe undo labels while letting Blender perform the real push."""
    def __init__(self, obj, **attrs):
        self.obj = obj
        self.__dict__.update(attrs)

    def __getattr__(self, name):
        return getattr(self.obj, name)


def test():
    brush = m('blender.brush')
    cid, aid = yield from fixture()
    bp = brush.props()
    check('Default on for Anchors', bp.brush_follow and bp.brush_anchor_target == 'ANCHORS')
    bp.brush_anchor_mode = 'SCREEN'; bp.brush_anchor_limit = 'ANCHORS'
    bp.brush_radius = 32; bp.brush_hardness = 1; bp.brush_mirror = False
    bpy.context.scene.hairmesh.subtool = 'BRUSH'
    yield from redraw(10)
    ev('MOUSEMOVE', 'NOTHING'); yield from wait(5)
    if brush.running('ANCHOR') is None:
        with ov():
            bpy.ops.hairmesh.brush('INVOKE_DEFAULT', kind='ANCHOR')
        yield from wait(6)
    if not check('Brush started', brush.running('ANCHOR') is not None):
        return
    with ov():
        bpy.ops.ed.undo_push(message='Before Handles Follow')
    yield from wait()
    pushes = []

    def push(**kw):
        result = bpy.ops.ed.undo_push(**kw)
        if result == {'FINISHED'}:
            pushes.append(kw['message'])
        return result

    observed = Forward(bpy, ops=Forward(bpy.ops, ed=Forward(bpy.ops.ed, undo_push=push)))
    before = geometry(saved(), cid)
    angles = {i: line(state()[1].items[cid], i)[0] for i in (1, 3)}
    with patch.object(brush, 'bpy', observed):
        yield from stroke(aid, 15, 48)
    after = geometry(saved(), cid)
    check('One Anchors undo step', pushes == ['HairMesh Brush'], pushes)
    check('Centre moved', before[0][2] != after[0][2])
    h = saved().items[cid]
    for i, angle in angles.items():
        key = h.anchors[i].id
        now, bend = line(h, i)
        old = m('core.vec3').V3(*before[1][key][1])
        check(f'Neighbour {i} stationary, line turns and keeps deviation',
              after[0][i] == before[0][i] and old.angleTo(h.ovr[key].out) > .01
              and abs(now-angle) < EPS and bend < EPS)
    yield from history()
    check('Ctrl+Z restores positions and offsets', geometry(saved(), cid) == before == geometry(state()[1], cid))
    yield from history(redo=True)
    check('Ctrl+Shift+Z redoes both', geometry(saved(), cid) == after == geometry(state()[1], cid))

    bp = brush.props()
    bpy.context.scene.hairmesh.subtool = 'BRUSH'
    bp.brush_anchor_target = 'ANCHORS'; bp.brush_follow = False
    yield from redraw(8)
    yield from stroke(aid, 20, -14)
    off = geometry(saved(), cid)
    check('Off moves only positions', off[0] != after[0] and off[1] == after[1])
    check('Header shows Follow Off', 'Follow Off, ' in brush.running('ANCHOR').values(bpy.context))
    bp.brush_follow = True
    pushes.clear()
    with patch.object(brush, 'bpy', observed):
        yield from stroke(aid, -24, 18, esc=True)
    kept = geometry(saved(), cid)
    check('Esc commits once', pushes == ['HairMesh Brush'] and kept[0] != off[0] and kept[1] != off[1], pushes)
    for mods in (dict(shift=True, alt=True), dict(shift=True, ctrl=True, alt=True)):   # (part 2: inflate has Alt too)
        before = geometry(saved(), cid)
        yield from stroke(aid, 16, 8, **mods)
        now = geometry(saved(), cid)
        check('Stroke ' + '+'.join(mods), now[0] != before[0] and now[1] != before[1])
    yield from popup(True)
    bp.brush_anchor_target = 'HANDLES'; bp.brush_radius = 20
    yield from redraw()
    before = geometry(saved(), cid)
    pushes.clear()
    with patch.object(brush, 'bpy', observed):
        yield from stroke(aid, 16, 24, tip=True)
    now = geometry(saved(), cid)
    check('Handles still edits tips alone', pushes == ['HairMesh Handle Brush'] and now[0] == before[0]
          and now[1][aid] != before[1][aid] and all(now[1][i] == v for i, v in before[1].items() if i != aid))
    yield from popup(False)
    bpy.context.scene.hairmesh.subtool = 'SELECT'


def suite():
    errorlog = m('blender.errorlog')
    with patch.object(errorlog, 'record', wraps=errorlog.record) as errors:
        yield from test()
        check('No caught add-on errors', not errors.called, errors.call_args_list)


run(suite)
