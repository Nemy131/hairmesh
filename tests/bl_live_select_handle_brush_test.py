# SPDX-License-Identifier: GPL-3.0-or-later
"""fork.34: Ctrl+Shift handle strokes from Select in Blender 5.3."""
import math
import os
import struct
import sys
from unittest.mock import patch

import bpy
from mathutils import Vector

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from hm_live import check, commit, ev, m, ov, press, redraw, run, state, view3d, wait

CS = dict(ctrl=True, shift=True)
SCALE = float(os.environ.get('HM_UI_SCALE', '1'))                  # HM_UI_SCALE=1.5: the Resolution Scale of the run
HANDLE = 'HairMesh Handle Brush'


def pixel(p):
    root, _ = state()
    area, region = view3d()
    project = m('blender.pick').region_projector(region, area.spaces.active.region_3d, root.matrix_world)
    return project(p)[:2]


def fixture():
    root, P = state()
    edit = m('core.edit')
    V3 = m('core.vec3').V3
    group = m('core.groups').createGroup(P, None, 'Handle brush')
    curves = []
    for k in range(5):
        c = edit.makeCurve(P, group.id)
        c.anchors = [edit.newAnchor(P, P.S.center.clone().add(V3((k-2)*.16, y, .5).multiplyScalar(P.S.scale)))
                     for y in (-.27, -.09, .09, .27)]
        c.dirty = True
        curves.append(c)
    P.gen += 1
    mid = curves[2]
    bpy.context.scene.hairmesh.subtool = 'SELECT'
    commit(root, P, items=[mid.id])
    with ov():
        bpy.ops.view3d.view_axis(type='FRONT')
    rv = view3d()[0].spaces.active.region_3d
    rv.view_perspective = 'ORTHO'
    centre = mid.anchors[1].pos.clone().add(mid.anchors[2].pos).multiplyScalar(.5)
    rv.view_location = root.matrix_world @ Vector(m('blender.coords').to_blender(centre))
    yield from redraw()
    for _ in range(6):
        span = math.dist(pixel(curves[0].anchors[1].pos), pixel(curves[-1].anchors[1].pos))
        if 280 < span < 320:
            break
        rv.view_distance *= max(.05, min(20., span / 300))
        yield from redraw()
    return [c.id for c in curves]


def geometry(P):
    handles = m('core.handleedit')
    positions = {i: struct.pack('3d', *a.pos.toArray()) for i, a in P.anchors.items()}
    return positions, {i: (a.man, {h.nb.id: h.pos.toArray() for h in handles.handles_of(P, a)})
                       for i, a in P.anchors.items()}


def moved(before, after):
    return {i for i, (_, tips) in before[1].items() if tips != after[1][i][1]}


def selection():
    hm = bpy.context.scene.hairmesh
    return hm.sel_curves, hm.sel_anchors


def keys(x, y, down):
    if down:
        ev('LEFT_CTRL', 'PRESS', x, y, ctrl=True)
        ev('LEFT_SHIFT', 'PRESS', x, y, **CS)
    else:
        ev('LEFT_SHIFT', 'RELEASE', x, y, ctrl=True)
        ev('LEFT_CTRL', 'RELEASE', x, y)
    yield from wait(6)


def shot(name):
    folder = os.environ.get('HM_SHOT_DIR')
    if folder:
        os.makedirs(folder, exist_ok=True)
        yield from redraw(20)
        with ov():
            bpy.ops.screen.screenshot(filepath=os.path.join(folder, name))


def drag(x, y, dx, dy, capture=False, esc=False):
    ev('LEFTMOUSE', 'PRESS', x, y, **CS)
    yield from wait()
    op = m('blender.brush').running('ANCHOR')
    check('Press starts a temporary stroke', op is not None and op.temporary and op.stroke is not None, op)
    for j in range(1, 5):
        ev('MOUSEMOVE', 'NOTHING', x + j*dx/4, y + j*dy/4, **CS)
        yield from wait()
    if capture:
        yield from shot('shb_drag.png')
    if esc:
        press('ESC', x+dx, y+dy, **CS)
        yield from wait()
        op = m('blender.brush').running('ANCHOR')
        check('Esc ends just the stroke', op is not None and op.temporary and op.stroke is None, op)
    ev('LEFTMOUSE', 'RELEASE', x+dx, y+dy, **CS)
    yield from wait(8)
    yield from keys(x+dx, y+dy, False)


def ctrl_z(x, y):
    ev('LEFT_CTRL', 'PRESS', x, y, ctrl=True)
    press('Z', x, y, ctrl=True)
    ev('LEFT_CTRL', 'RELEASE', x, y)
    yield from redraw(14)


class Forward:
    def __init__(self, obj, **attrs):
        self.obj = obj
        self.__dict__.update(attrs)

    def __getattr__(self, name):
        return getattr(self.obj, name)


def test():
    bpy.context.preferences.view.ui_scale = SCALE                   # (preferences are not saved: hm_live)
    yield from redraw(10)
    ids = yield from fixture()
    brush = m('blender.brush')
    handles = m('blender.handles')
    select = m('blender.select')
    bp = brush.props()
    bp.brush_anchor_target = 'ANCHORS'
    bp.brush_anchor_limit = 'ALL'
    bp.brush_anchor_mode = 'SCREEN'
    bp.brush_radius = 170
    bp.brush_hardness = 1
    bp.brush_mirror = False
    P = state()[1]
    mid = P.items[ids[2]]
    selected = {a.id for a in mid.anchors}
    aid = mid.anchors[1].id
    x, y = pixel(mid.anchors[1].pos)
    nx, ny = pixel(P.items[ids[1]].anchors[1].pos)
    ev('MOUSEMOVE', 'NOTHING', x, y)
    yield from wait(5)
    pushes = []
    headers = []
    frames = []
    header = brush.live.header
    draw = handles.draw_brush

    def observe_header(area, text, keys=None):
        headers.append(text)
        return header(area, text, keys)

    def observe_draw(ctx, root, P, items, *args):
        frames.append({h.a.id for h, status in items})
        return draw(ctx, root, P, items, *args)

    def push(**kw):
        result = bpy.ops.ed.undo_push(**kw)
        if result == {'FINISHED'}:
            pushes.append(kw['message'])
        return result

    observed = Forward(bpy, ops=Forward(bpy.ops, ed=Forward(bpy.ops.ed, undo_push=push)))
    with patch.object(brush, 'bpy', observed), patch.object(brush.live, 'header', observe_header), \
            patch.object(handles, 'draw_brush', observe_draw):
        yield from keys(x, y, True)
        op = brush.running('ANCHOR')
        check('Keys show the handle brush in Select', op is not None and op.temporary and op.mouse is not None
              and bpy.context.scene.hairmesh.subtool == 'SELECT' and headers and (headers[-1] or '').startswith(HANDLE), headers)
        check('Only selected handles in the preview', frames and frames[-1] and all(f <= selected for f in frames), frames)
        yield from shot('shb_hold.png')
        yield from keys(x, y, False)
        frames.clear()
        yield from redraw()
        check('Keys up clear the session, header and preview', brush.STATE['op'] is None and headers
              and headers[-1] is None and not any(frames), (headers, frames))

        # Start on the neighbour's anchor with both curves inside the circle.
        before = geometry(state()[1])
        sel = selection()
        ev('MOUSEMOVE', 'NOTHING', nx, ny)
        yield from wait()
        yield from keys(nx, ny, True)
        yield from drag(nx, ny, 30, 12, capture=True)
        after = geometry(state()[1])
        changed = moved(before, after)
        check('Only middle tips move, all anchors fixed', changed and changed <= selected and before[0] == after[0]
              and all(after[1][i] == h for i, h in before[1].items() if i not in selected), changed)
        check('Selection, Select and All unchanged', selection() == sel and bpy.context.scene.hairmesh.subtool == 'SELECT'
              and bp.brush_anchor_limit == 'ALL', selection())
        check('One handle undo step', pushes == [HANDLE], pushes)
        yield from shot('shb_after.png')
        yield from ctrl_z(x, y)
        check('Ctrl+Z restores geometry', geometry(state()[1]) == before, selection())

        pushes.clear()
        yield from keys(x, y, True)
        yield from drag(x, y, -20, 8)
        after = geometry(state()[1])
        changed = moved(before, after)
        check('Press on selected anchor moves only handles', changed and changed <= selected and before[0] == after[0]
              and selection() == sel and pushes == [HANDLE], changed)

        pushes.clear()
        yield from keys(x, y, True)
        ev('LEFTMOUSE', 'PRESS', x, y, **CS)
        yield from wait()
        ev('MOUSEMOVE', 'NOTHING', x+14, y+5, **CS)
        yield from wait()
        first = geometry(state()[1])
        yield from keys(x+14, y+5, False)
        ev('MOUSEMOVE', 'NOTHING', x+32, y+12)
        yield from wait()
        op = brush.running('ANCHOR')
        changed = moved(first, geometry(state()[1]))
        check('Stroke keeps moving after keys up', op is not None and op.stroke is not None
              and changed and changed <= selected and not pushes, changed)
        ev('LEFTMOUSE', 'RELEASE', x+32, y+12)
        yield from wait(8)
        check('Release ends the session', brush.STATE['op'] is None and pushes == [HANDLE], pushes)

        # No modifier press or move between stop and the Select press.
        pushes.clear()
        before = geometry(state()[1])
        yield from keys(x, y, True)
        brush.stop()
        yield from wait()
        check('No session before direct press', brush.STATE['op'] is None, brush.STATE['op'])
        yield from drag(x, y, -24, -10)
        after = geometry(state()[1])
        changed = moved(before, after)
        check('Select press starts one handle edit', changed and changed <= selected and before[0] == after[0]
              and selection() == sel and pushes == [HANDLE], (changed, pushes))

        pushes.clear()
        yield from keys(x, y, True)
        press('LEFTMOUSE', x, y, **CS)
        yield from wait()
        yield from keys(x, y, False)
        check('Click leaves geometry, selection and undo alone', geometry(state()[1]) == after
              and selection() == sel and not pushes, (selection(), pushes))

        # Cross all five curves halfway between anchors.
        for shift in (True, False):
            root, P = state()
            commit(root, P, items=[] if shift else [ids[2]])
            yield from redraw()
            left = pixel(P.items[ids[0]].anchors[1].pos)[0] - 30
            right = pixel(P.items[ids[-1]].anchors[1].pos)[0] + 30
            row = (y + pixel(P.items[ids[2]].anchors[2].pos)[1]) / 2
            mods = dict(ctrl=True, shift=shift)
            label = 'Ctrl+Shift with nothing selected' if shift else 'Ctrl alone'
            ev('MOUSEMOVE', 'NOTHING', left, row)
            yield from wait()
            if shift:
                yield from keys(left, row, True)
            else:
                ev('LEFT_CTRL', 'PRESS', left, row, ctrl=True)
                yield from wait()
            check(label + ' starts no session', brush.STATE['op'] is None, brush.STATE['op'])
            ev('LEFTMOUSE', 'PRESS', left, row, **mods)
            yield from wait()
            ev('MOUSEMOVE', 'NOTHING', right, row, **mods)
            yield from wait()
            check(label + ' stays in Select', brush.STATE['op'] is None, brush.STATE['op'])
            ev('LEFTMOUSE', 'RELEASE', right, row, **mods)
            yield from wait()
            if shift:
                yield from keys(right, row, False)
            else:
                ev('LEFT_CTRL', 'RELEASE', right, row)
                yield from wait()
            painted = select.load(bpy.context.scene.hairmesh).items
            check(label + ' paints the curves', set(painted) == set(ids) and geometry(state()[1]) == after, painted)

        ev('LEFT_CTRL', 'PRESS', x, y, ctrl=True)
        for on in (True, False):
            press('LEFTMOUSE', x, y, ctrl=True)
            yield from wait(8)
            anchors = select.load(bpy.context.scene.hairmesh).anchors
            check('Ctrl click toggles anchor ' + ('on' if on else 'off'), (aid in anchors) == on
                  and brush.STATE['op'] is None, anchors)
        ev('LEFT_CTRL', 'RELEASE', x, y)
        yield from wait()

        root, P = state()
        commit(root, P, items=[ids[2]])
        yield from redraw()
        before = geometry(P)
        pushes.clear()
        yield from keys(x, y, True)
        yield from drag(x, y, 24, -8, esc=True)
        after = geometry(state()[1])
        check('Esc keeps one stroke, keys up end the session', moved(before, after) and pushes == [HANDLE]
              and brush.STATE['op'] is None, pushes)

        yield from ctrl_z(x, y)
        check('Undo before redo', geometry(state()[1]) == before, selection())
        yield from keys(x, y, True)
        check('Preview before redo', brush.running('ANCHOR') is not None, selection())
        press('Z', x, y, **CS)
        yield from redraw(14)
        check('Ctrl+Shift+Z ends preview and passes redo through', brush.STATE['op'] is None
              and geometry(state()[1]) == after, selection())
        yield from keys(x, y, False)

        yield from keys(x, y, True)
        check('Preview before focus loss', brush.running('ANCHOR') is not None, selection())
        ev('WINDOW_DEACTIVATE', 'PRESS', x, y, **CS)
        yield from wait(6)
        check('Focus loss ends the session', brush.STATE['op'] is None, brush.STATE['op'])
        yield from keys(x, y, False)

        # A single tip on the right drives the unselected partner on the left.
        root, P = state()
        commit(root, P, items=[ids[3]])
        yield from redraw()
        bp = brush.props()
        bp.brush_mirror_axis = 'X'
        bp.brush_mirror = True
        bp.brush_radius = 32
        source, partner = (P.items[ids[k]].anchors[1].id for k in (3, 1))

        def tip(i):
            P = state()[1]
            return next(h.pos.clone() for h in m('core.handleedit').handles_of(P, P.anchors[i]) if h.side == 'out')

        p, q = tip(source), tip(partner)
        x, y = pixel(p)
        before = geometry(P)
        sel = selection()
        yield from keys(x, y, True)
        yield from drag(x, y, 22, 12)
        delta = tip(source).sub(p)
        delta.x *= -1
        check('Mirror moves the unselected partner', delta.length() > 1e-9 and tip(partner).sub(q).distanceTo(delta) < 1e-9
              and geometry(state()[1])[0] == before[0] and selection() == sel, delta)
        bp.brush_mirror = False
        bp.brush_radius = 170

        # (a) Focus lost mid-drag: the stroke is kept as one undo step and the session ends.
        root, P = state()
        commit(root, P, items=[ids[2]])
        yield from redraw()
        x, y = pixel(P.items[ids[2]].anchors[1].pos)
        before = geometry(P)
        pushes.clear()
        yield from keys(x, y, True)
        ev('LEFTMOUSE', 'PRESS', x, y, **CS)
        yield from wait()
        for j in (1, 2, 3):
            ev('MOUSEMOVE', 'NOTHING', x + 8*j, y + 3*j, **CS)
            yield from wait()
        ev('WINDOW_DEACTIVATE', 'PRESS', x + 24, y + 9, **CS)
        yield from wait(6)
        after = geometry(state()[1])
        check('Focus loss mid-drag ends the session, one undo step', brush.STATE['op'] is None and pushes == [HANDLE]
              and moved(before, after) and moved(before, after) <= selected and before[0] == after[0], (pushes, brush.STATE['op']))
        ev('LEFTMOUSE', 'RELEASE', x + 24, y + 9)
        yield from keys(x + 24, y + 9, False)
        yield from wait()
        check('Late release and keys change nothing', geometry(state()[1]) == after and brush.STATE['op'] is None
              and pushes == [HANDLE], pushes)
        yield from ctrl_z(x, y)
        check('One Ctrl+Z restores the focus-loss stroke', geometry(state()[1]) == before, selection())

        # (b) A lost release, keys up, then a plain LMB press: the stroke is closed and Select gets the press.
        pushes.clear()
        yield from keys(x, y, True)
        ev('LEFTMOUSE', 'PRESS', x, y, **CS)
        yield from wait()
        ev('MOUSEMOVE', 'NOTHING', x + 14, y + 5, **CS)
        yield from wait()
        yield from keys(x + 14, y + 5, False)
        stroked = geometry(state()[1])
        op = brush.running('ANCHOR')
        check('Stroke outlives the keys', op is not None and op.temporary and op.stroke is not None
              and moved(before, stroked), op)
        ev('LEFTMOUSE', 'PRESS', x + 14, y + 5)
        yield from wait(6)
        check('Plain press after a lost release closes the stroke and the session', brush.STATE['op'] is None
              and pushes == [HANDLE] and geometry(state()[1]) == stroked, (pushes, brush.STATE['op']))
        ev('LEFTMOUSE', 'RELEASE', x + 14, y + 5)
        yield from wait(6)
        check('The press is not a stroke of anchors', brush.STATE['op'] is None and geometry(state()[1])[0] == before[0]
              and pushes == [HANDLE], pushes)
        yield from ctrl_z(x, y)

        # (c) Walls only, anchors only.
        root, P = state()
        walls = m('core.walls')
        wall = walls.makeSurface(P, P.items[ids[1]], P.items[ids[2]])
        P.gen += 1
        commit(root, P, items=[wall.id])
        yield from redraw()
        wall_anchors = {a.id for k in (1, 2) for a in P.items[ids[k]].anchors}
        before = geometry(state()[1]); pushes.clear()
        yield from keys(x, y, True)
        yield from drag(x, y, 18, 6)
        after = geometry(state()[1])
        got = moved(before, after)
        check('Wall only: the two curves of the wall move', got and got <= wall_anchors and before[0] == after[0]
              and pushes == [HANDLE], (got, pushes))
        yield from ctrl_z(x, y)
        root, P = state()
        commit(root, P, items=[], anchors=[aid])
        yield from redraw()
        before = geometry(state()[1]); pushes.clear()
        yield from keys(x, y, True)
        yield from drag(x, y, -18, 6)
        after = geometry(state()[1])
        got = moved(before, after)
        check('Anchor only: only its handles move', got and got <= {aid} and before[0] == after[0] and pushes == [HANDLE], (got, pushes))
        yield from ctrl_z(x, y)

        # (d) A group alone gives no anchors: Ctrl+Shift + drag paints the selection as before.
        root, P = state()
        group_id = P.parentOf(P.items[ids[0]]).id
        commit(root, P, items=[group_id])
        yield from redraw()
        before = geometry(state()[1])
        left = pixel(P.items[ids[0]].anchors[1].pos)[0] - 30
        right = pixel(P.items[ids[-1]].anchors[1].pos)[0] + 30
        row = (y + pixel(P.items[ids[2]].anchors[2].pos)[1]) / 2
        ev('MOUSEMOVE', 'NOTHING', left, row)
        yield from wait()
        yield from keys(left, row, True)
        check('Group only starts no session', brush.STATE['op'] is None, brush.STATE['op'])
        ev('LEFTMOUSE', 'PRESS', left, row, **CS)
        yield from wait()
        ev('MOUSEMOVE', 'NOTHING', right, row, **CS)
        yield from wait()
        ev('LEFTMOUSE', 'RELEASE', right, row, **CS)
        yield from wait()
        yield from keys(right, row, False)
        painted = select.load(bpy.context.scene.hairmesh).items
        check('Group only: Ctrl+Shift drag paints the selection', set(ids) <= set(painted) and geometry(state()[1]) == before
              and brush.STATE['op'] is None, painted)

        # (e) Shift alone is Select's own click, with anchors given by the selection.
        root, P = state()
        commit(root, P, items=[ids[2]])
        yield from redraw()
        before = geometry(state()[1]); sel = selection()
        ev('MOUSEMOVE', 'NOTHING', nx, ny)
        yield from wait()
        ev('LEFT_SHIFT', 'PRESS', nx, ny, shift=True)
        yield from wait(4)
        check('Shift alone starts no session', brush.STATE['op'] is None, brush.STATE['op'])
        ev('LEFTMOUSE', 'PRESS', nx, ny, shift=True)
        yield from wait()
        ev('LEFTMOUSE', 'RELEASE', nx, ny, shift=True)
        yield from wait(6)
        ev('LEFT_SHIFT', 'RELEASE', nx, ny)
        yield from wait()
        now = select.load(bpy.context.scene.hairmesh)
        check('Shift click selects as before, no handle edit', brush.STATE['op'] is None and geometry(state()[1]) == before
              and selection() != sel and (P.items[ids[1]].anchors[1].id in now.anchors or ids[1] in now.items), (selection(), now.items, now.anchors))

        # (f) Ctrl+Shift held, then a keymap shortcut (Ctrl+Shift+H, Isolate Group): the session ends, the key goes on.
        root, P = state()
        commit(root, P, items=[ids[2]])
        yield from redraw()
        iso = state()[1].iso
        yield from keys(x, y, True)
        check('Preview before Ctrl+Shift+H', brush.running('ANCHOR') is not None, brush.STATE['op'])
        press('H', x, y, **CS)
        yield from redraw(14)
        iso2 = state()[1].iso
        check('Ctrl+Shift+H ends the session and reaches Isolate Group', brush.STATE['op'] is None and iso2 is not iso, (iso, iso2))
        yield from keys(x, y, False)
        yield from keys(x, y, True)
        press('H', x, y, **CS)
        yield from redraw(14)
        yield from keys(x, y, False)
        check('Isolate Group toggled back', state()[1].iso is iso or state()[1].iso == iso, state()[1].iso)

    yield from redraw()
    modals = [o.bl_idname for w in bpy.context.window_manager.windows for o in w.modal_operators
              if o.bl_idname.startswith('HAIRMESH_OT_')]
    check('No brush or HairMesh modal left', brush.STATE['op'] is None and not modals, modals)
    bpy.context.scene.hairmesh.subtool = 'SELECT'


run(test)
