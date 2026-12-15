# SPDX-License-Identifier: GPL-3.0-or-later
"""fork.28: temporary handle strokes from the Anchors row in Blender 5.3."""
import math
import os
import struct
import sys
from unittest.mock import patch

import bpy
from mathutils import Vector

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from hm_live import check, commit, ev, m, ov, press, redraw, run, saved, state, view3d, wait

CS = dict(ctrl=True, shift=True)
HANDLE = 'HairMesh Handle Brush'
ANCHOR = 'HairMesh Brush'


def pixel(p):
    root, _ = state()
    area, region = view3d()
    project = m('blender.pick').region_projector(region, area.spaces.active.region_3d, root.matrix_world)
    return project(p)[:2]


def fixture():
    root, P = state()
    edit = m('core.edit')
    V3 = m('core.vec3').V3
    ids = []
    for sign in (1, -1):
        curves = []
        for x in (.14, .32):
            c = edit.makeCurve(P, None)
            c.anchors = [edit.newAnchor(P, P.S.center.clone().add(V3(sign*x, y, .5).multiplyScalar(P.S.scale)))
                         for y in (-.2, 0, .2)]
            curves.append(c)
        P.gen += 1
        m('core.walls').makeSurface(P, *curves)
        ids.append(curves[0].anchors[1].id)
    commit(root, P, anchors=ids[:1], push=False)
    with ov():
        bpy.ops.view3d.view_axis(type='FRONT')
    rv = view3d()[0].spaces.active.region_3d
    rv.view_perspective = 'ORTHO'
    a, b = (P.anchors[i].pos for i in ids)
    centre = a.clone().add(b).multiplyScalar(.5)
    rv.view_location = root.matrix_world @ Vector(m('blender.coords').to_blender(centre))
    yield from redraw()
    for _ in range(6):
        span = math.dist(pixel(a), pixel(b))
        if 265 < span < 305:
            break
        rv.view_distance *= max(.05, min(20., span / 285))
        yield from redraw()
    return ids


def positions(P):
    return {i: struct.pack('3d', *a.pos.toArray()) for i, a in P.anchors.items()}


def geometry(P):
    handles = m('core.handleedit')
    return positions(P), {i: (a.man, {h.nb.id: h.pos.toArray() for h in handles.handles_of(P, a)})
                          for i, a in P.anchors.items()}


def frozen(P):
    """the anchors with a stored handle or the manual mark"""
    return {i for c in P.curves() for i in c.ovr} | {i for i, a in P.anchors.items() if a.man}


def tip(aid):
    P = state()[1]
    return next(h.pos.clone() for h in m('core.handleedit').handles_of(P, P.anchors[aid]) if h.side == 'out')


def keys(x, y, down):
    if down:
        ev('LEFT_CTRL', 'PRESS', x, y, ctrl=True)
        ev('LEFT_SHIFT', 'PRESS', x, y, **CS)
    else:
        ev('LEFT_SHIFT', 'RELEASE', x, y, ctrl=True)
        ev('LEFT_CTRL', 'RELEASE', x, y)
    yield from wait(6)


def drag(x, y, dx, dy, esc=False, **mods):
    ev('MOUSEMOVE', 'NOTHING', x, y, **mods)
    yield from wait()
    ev('LEFTMOUSE', 'PRESS', x, y, **mods)
    yield from wait()
    for j in range(1, 5):
        ev('MOUSEMOVE', 'NOTHING', x + j*dx/4, y + j*dy/4, **mods)
        yield from wait()
    if esc:
        press('ESC', x+dx, y+dy, **mods)
        yield from wait(5)
        op = m('blender.brush').running('ANCHOR')
        check('Esc ends the stroke before release', op is not None and op.stroke is None)
    ev('LEFTMOUSE', 'RELEASE', x+dx, y+dy, **mods)
    yield from wait(10)


class Forward:
    def __init__(self, obj, **attrs):
        self.obj = obj
        self.__dict__.update(attrs)

    def __getattr__(self, name):
        return getattr(self.obj, name)


def test():
    aid, partner = yield from fixture()
    brush = m('blender.brush')
    handles = m('blender.handles')
    bp = brush.props()
    bp.brush_anchor_target = 'ANCHORS'
    bp.brush_anchor_limit = 'ANCHORS'
    bp.brush_anchor_mode = 'SCREEN'
    bp.brush_radius = 32
    bp.brush_hardness = 1
    bp.brush_mirror = False
    bp.brush_follow = True
    bpy.context.scene.hairmesh.subtool = 'BRUSH'
    yield from redraw(10)
    x, y = pixel(tip(aid))
    ev('MOUSEMOVE', 'NOTHING', x, y)
    yield from wait(5)
    if brush.running('ANCHOR') is None:
        with ov():
            bpy.ops.hairmesh.brush('INVOKE_DEFAULT', kind='ANCHOR')
        yield from wait(6)
    with ov():
        bpy.ops.ed.undo_push(message='Before temporary handle brush')
    yield from wait()
    pushes = []
    headers = []
    frames = []
    header = brush.live.header
    draw = handles.draw_brush

    def observe_header(area, text, keys=None):
        headers.append(text or '')
        return header(area, text, keys)

    def observe_draw(ctx, root, P, items, *args):
        frames.append([(h.a.id, status) for h, status in items])
        return draw(ctx, root, P, items, *args)

    def push(**kw):
        result = bpy.ops.ed.undo_push(**kw)
        if result == {'FINISHED'}:
            pushes.append(kw['message'])
        return result

    observed = Forward(bpy, ops=Forward(bpy.ops, ed=Forward(bpy.ops.ed, undo_push=push)))
    with patch.object(brush, 'bpy', observed), patch.object(brush.live, 'header', observe_header), \
            patch.object(handles, 'draw_brush', observe_draw):
        # Do not force a redraw or move the pointer between key changes.
        yield from keys(x, y, True)
        check('Keys down show hot tip and Handles header', frames and (aid, 'hot') in frames[-1]
              and headers and headers[-1].startswith(HANDLE) and 'Handles,' in headers[-1], headers)
        frames.clear()
        yield from keys(x, y, False)
        check('Keys up clear preview and restore Anchors', frames and not frames[-1]
              and headers and headers[-1].startswith(ANCHOR), headers)

        before = geometry(state()[1])
        was = frozen(state()[1])
        yield from keys(x, y, True)
        ev('LEFTMOUSE', 'PRESS', x, y, **CS)
        yield from wait()
        ev('MOUSEMOVE', 'NOTHING', x+16, y+8, **CS)
        yield from wait()
        mid = tip(aid)
        yield from keys(x+16, y+8, False)
        frames.clear()
        ev('MOUSEMOVE', 'NOTHING', x+36, y+18)
        yield from wait(6)
        check('Tip keeps moving after keys up', tip(aid).distanceTo(mid) > 1e-9
              and math.dist(pixel(tip(aid)), (x+36, y+18)) < 2)
        check('Still hot during stroke', frames and (aid, 'hot') in frames[-1] and headers[-1].startswith(HANDLE))
        ev('LEFTMOUSE', 'RELEASE', x+36, y+18)
        yield from wait(10)
        after = geometry(state()[1])
        # (the automatic ends next to it aim at its tip, as after any handle edit: only its own handles are stored)
        check('Only selected tips are written, all anchor bits identical', before[0] == after[0]
              and before[1][aid][1] != after[1][aid][1] and not was and frozen(state()[1]) == {aid})
        check('One handle undo step, row unchanged', pushes == [HANDLE] and bp.brush_anchor_target == 'ANCHORS'
              and headers[-1].startswith(ANCHOR), pushes)
        ev('LEFT_CTRL', 'PRESS', x, y, ctrl=True)
        press('Z', x, y, ctrl=True)
        ev('LEFT_CTRL', 'RELEASE', x, y)
        yield from redraw(14)
        check('Ctrl+Z restores tips, flags and anchors', geometry(state()[1]) == before)
        bp = brush.props()
        pushes.clear()
        ev('MOUSEMOVE', 'NOTHING', x, y)
        yield from wait()
        yield from keys(x, y, True)
        ev('LEFTMOUSE', 'PRESS', x, y, **CS)
        yield from wait()
        yield from keys(x, y, False)
        ev('LEFTMOUSE', 'RELEASE', x, y)
        yield from wait(6)
        check('Click leaves geometry and history untouched', geometry(state()[1]) == before and not pushes)
        check('Click restores Anchors header', headers[-1].startswith(ANCHOR) and bp.brush_anchor_target == 'ANCHORS')

        yield from drag(*pixel(state()[1].anchors[aid].pos), 18, 12)
        check('Plain drag moves anchor', positions(saved())[aid] != before[0][aid] and pushes == [ANCHOR], pushes)
        ev('LEFT_CTRL', 'PRESS', ctrl=True)
        press('Z', ctrl=True)
        ev('LEFT_CTRL', 'RELEASE')
        yield from redraw(14)
        bp = brush.props()
        pushes.clear()
        yield from drag(*pixel(tip(aid)), 24, 14, esc=True, **CS)
        check('Esc keeps one handle edit', pushes == [HANDLE] and positions(saved()) == before[0]
              and geometry(saved())[1][aid][1] != before[1][aid][1], pushes)

        bp.brush_mirror_axis = 'X'
        bp.brush_mirror = True
        p, q = tip(aid), tip(partner)
        yield from drag(*pixel(p), 26, 16, **CS)
        delta = tip(aid).sub(p)
        delta.x *= -1
        check('Mirror reflects the handle displacement', delta.length() > 1e-9
              and tip(partner).sub(q).distanceTo(delta) < 1e-9 and positions(state()[1]) == before[0])

        bp.brush_mirror = False
        a = state()[1].anchors[aid].pos.clone()
        pushes.clear()
        yield from drag(*pixel(a), 0, 42, alt=True, **CS)
        check('Ctrl+Shift+Alt inflates inner edge away from lock centre',
              saved().anchors[aid].pos.x < a.x and pushes == [ANCHOR], pushes)
        pushes.clear()
        bp.brush_hardness = .5
        radius = bp.brush_radius
        ev('LEFT_CTRL', 'PRESS', x, y, ctrl=True)
        ev('LEFTMOUSE', 'PRESS', x, y, ctrl=True)
        yield from wait()
        ev('LEFT_SHIFT', 'PRESS', x, y, **CS)
        ev('MOUSEMOVE', 'NOTHING', x, y+32, **CS)
        yield from wait()
        check('Adjustment header follows the row', headers[-1].startswith(ANCHOR) and 'Handles,' not in headers[-1])
        ev('LEFTMOUSE', 'RELEASE', x, y+32, **CS)
        yield from wait()
        check('Held keys resume preview after adjustment', headers[-1].startswith(HANDLE))
        yield from keys(x, y+32, False)
        check('Ctrl adjusts radius only', bp.brush_radius > radius and bp.brush_hardness == .5 and not pushes)
        radius = bp.brush_radius
        yield from drag(x, y, 0, 32, shift=True)
        check('Shift adjusts hardness only', bp.brush_radius == radius and bp.brush_hardness > .5 and not pushes)
    bpy.context.scene.hairmesh.subtool = 'SELECT'


run(test)
