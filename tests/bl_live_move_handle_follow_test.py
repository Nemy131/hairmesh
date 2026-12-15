# SPDX-License-Identifier: GPL-3.0-or-later
"""Fork.28. Run with tests/run_live.ps1 -Test tests/bl_live_move_handle_follow_test.py.
HM_SHOTS selects the screenshot directory (defaults to the system temp directory).
"""
import math
import os
import sys
import tempfile
from struct import pack
from unittest.mock import patch

import bpy
from mathutils import Vector

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from hm_live import check, commit, ev, m, ov, press, redraw, run, saved, state, undo, view3d, wait, wait_settings


def pixel(p):
    root, _ = state()
    area, region = view3d()
    project = m('blender.pick').region_projector(region, area.spaces.active.region_3d, root.matrix_world)
    return tuple(round(x) for x in project(p)[:2])


def fixture():
    root, P = state()
    edit = m('core.edit')
    V3 = m('core.vec3').V3
    h, g = (edit.makeCurve(P, None) for _ in range(2))
    for c, y in ((h, .5), (g, .1)):
        c.anchors = [edit.newAnchor(P, V3(.2*i, y + .03*(i % 2), .1)) for i in range(-3, 4)]
    wall = m('core.walls').makeSurface(P, h, g)
    P.gen += 1
    for c in (h, g):
        for a in c.anchors:
            m('core.handleedit').freeze(P, a)
    a = h.anchors[3]
    h.ovr[a.id].out.y += .012
    commit(root, P, anchors=[a.id])
    with ov():
        bpy.ops.view3d.view_axis(type='FRONT')
    rv = view3d()[0].spaces.active.region_3d
    rv.view_perspective = 'ORTHO'
    rv.view_location = root.matrix_world @ Vector(m('blender.coords').to_blender(a.pos))
    yield from redraw()
    for _ in range(6):
        span = math.dist(pixel(a.pos), pixel(h.anchors[4].pos))
        if 110 <= span <= 145:
            break
        rv.view_distance *= max(.05, min(20., span / 125))
        yield from redraw()
    return h.id, [x.id for x in h.anchors], wall.id


def geometry(P, bits=False):
    """All live curves, with side presence and stored overrides, including unselected neighbours."""
    def xyz(v):
        return pack('<3d', *v.toArray()) if bits else tuple(v.toArray())

    pos = {a.id: xyz(a.pos) for c in P.curves() for a in c.anchors}
    off = {(c.id, i, side): xyz(v) if v is not None else None
           for c in P.curves() for i, o in c.ovr.items() for side, v in enumerate((o.in_, o.out))}
    return pos, off


def shape(P):
    """Every curve in scene order, its anchors by place, with their stored handles: an undo does not give the ids of new
    items back, so two Extrudes from the same press number theirs differently."""
    def xyz(v):
        return pack('<3d', *v.toArray()) if v is not None else None

    return [[(xyz(a.pos), (xyz(o.in_), xyz(o.out)) if (o := c.ovr.get(a.id)) is not None else None) for a in c.anchors]
            for c in P.curves()]


def same_replay(left, right):
    # Blender's FloatVectorProperty stores the modal delta as float32.
    for a, b in zip(left, right):
        if a.keys() != b.keys():
            return False
        for k in a:
            if a[k] is None or b[k] is None:
                if a[k] is not b[k]:
                    return False
            elif math.dist(a[k], b[k]) > 1e-7:
                return False
    return True


def select(ids, on, items=()):
    hm = bpy.context.scene.hairmesh
    hm.gizmo_mode = 'NONE'
    m('blender.brush').props().brush_follow = on
    m('blender.select').store(hm, m('core.selection').Selection(list(items), list(ids)))
    yield from redraw()


def start(op, ids, on=True):
    yield from select(ids, on)
    p = state()[1].anchors[ids[0]].pos
    ev('MOUSEMOVE', 'NOTHING', *pixel(p))
    yield from wait()
    x, y = pixel(p)
    if op == 'select':
        ev('LEFTMOUSE', 'PRESS', x, y)
    elif op == 'grab_anchors':
        press('G', x, y)
    else:
        with ov():
            r = bpy.ops.hairmesh.gizmo_drag('INVOKE_DEFAULT', True, mode='TRANSLATE', axis='VIEW')
        check('Invoke Move gizmo', r == {'RUNNING_MODAL'}, r)
    yield from wait()
    modals = bpy.context.window_manager.windows[0].modal_operators
    check(op + ' modal running', any(o.bl_idname == 'HAIRMESH_OT_' + op for o in modals))
    return x, y


def cancel(op, x, y, before, key='ESC', ctrl=False):
    press(key, x, y, ctrl=ctrl)
    yield from wait()
    if ctrl:
        ev('LEFT_CTRL', 'RELEASE', x, y)
    if op == 'select':
        ev('LEFTMOUSE', 'RELEASE', x, y)
    yield from redraw()
    check(f'{op} {key} restores all positions and ovr bit for bit', geometry(state()[1], True) == before)


def history(redo=False):
    ev('LEFT_CTRL', 'PRESS', ctrl=True)
    if redo:
        ev('LEFT_SHIFT', 'PRESS', ctrl=True, shift=True)
    press('Z', ctrl=True, shift=redo)
    if redo:
        ev('LEFT_SHIFT', 'RELEASE', ctrl=True)
    ev('LEFT_CTRL', 'RELEASE')
    yield from redraw(14)


def modal_move(op, ids, neighbour, on, cancel_key=None):
    before = geometry(state()[1], True)
    initial = geometry(saved())
    with ov():
        bpy.ops.ed.undo_push(message='Before ' + op)
    x, y = yield from start(op, ids, on)
    x += 22
    y += 39
    ev('MOUSEMOVE', 'NOTHING', x, y)
    yield from wait()
    label = f'{op} {len(ids)} anchors, follow={on}'
    pos, off = geometry(state()[1], True)
    check(label + ' moves only the selection', {i for i in pos if pos[i] != before[0][i]} == set(ids))
    check(label + ' stored offsets', (off != before[1]) == on)
    if on:
        check(label + ' stationary neighbour follows', any(k[1] == neighbour and off[k] != before[1][k] for k in off))
    if cancel_key:
        yield from cancel(op, x, y, before, cancel_key)
        check(label + ' cancel leaves text alone', geometry(saved()) == initial)
        return
    if op == 'grab_anchors':
        for key in ('Z', 'ZERO', 'PERIOD', 'ZERO', 'EIGHT'):
            press(key, x, y)
            yield from wait(2)
        pos = geometry(state()[1])[0]
        px, py, pz = initial[0][ids[0]]
        check('G changes axis mid-drag and accepts 0.08', math.dist(pos[ids[0]], (px, py+.08, pz)) < 1e-9)
        press('RET', x, y)
    else:
        ev('LEFTMOUSE', 'RELEASE', x, y)
    yield from redraw(10)
    final = geometry(saved())
    check(label + ' committed', final == geometry(state()[1]) and final[0] != initial[0]
          and (final[1] != initial[1]) == on)
    if op != 'select':
        ops = bpy.context.window_manager.operators
        props = next(o.properties for o in reversed(list(ops)) if o.bl_idname == 'HAIRMESH_OT_' + op)
        check(label + ' remembers the switch', props.is_property_set('handles_follow') and props.handles_follow == on)
        kw = dict(handles_follow=props.handles_follow, axis=props.axis)
        if op == 'grab_anchors':
            kw.update(local=props.local, plane=props.plane, value=props.value)
        else:
            kw.update(mode=props.mode, delta=tuple(props.delta), space=props.space, lock_model=tuple(props.lock_model))
    yield from history()
    check(label + ' one Ctrl+Z', initial == geometry(saved()) == geometry(state()[1]))
    yield from history(redo=True)
    check(label + ' redo', final == geometry(saved()) == geometry(state()[1]))
    yield from undo()
    if op != 'select':
        yield from select(ids, not on)
        with ov():
            r = getattr(bpy.ops.hairmesh, op)('EXEC_DEFAULT', True, **kw)
        yield from redraw()
        check(label + ' F9 replays positions and offsets with opposite global setting',
              r == {'FINISHED'} and same_replay(final, geometry(saved())))
        yield from undo()


def slides(aid):
    for op in ('select', 'gizmo_drag'):
        results = []
        for on in (False, True):
            before = geometry(state()[1], True)
            x, y = yield from start(op, [aid], on)
            ev('LEFT_CTRL', 'PRESS', x, y, ctrl=True)
            yield from wait()
            ev('MOUSEMOVE', 'NOTHING', x+42, y+8, ctrl=True)
            yield from wait()
            results.append(geometry(state()[1], True))
            check(op + ' Ctrl slides', results[-1][0][aid] != before[0][aid]
                  and m('blender.draw').snap_curve is not None)
            yield from cancel(op, x+42, y+8, before, ctrl=True)
        check(op + ' immediate Ctrl identical on and off', results[0] == results[1])

    before = geometry(state()[1], True)
    x, y = yield from start('select', [aid])
    x += 11
    y += 25
    ev('MOUSEMOVE', 'NOTHING', x, y)
    yield from wait()
    free = geometry(state()[1], True)
    ev('LEFT_CTRL', 'PRESS', x, y, ctrl=True)
    yield from wait()
    x += 36
    ev('MOUSEMOVE', 'NOTHING', x, y, ctrl=True)
    yield from wait()
    slid = geometry(state()[1], True)
    check('Free then Ctrl both affect handles', before[1] != free[1] != slid[1])
    ev('LEFT_CTRL', 'RELEASE', x, y)
    yield from wait()
    check('Ctrl release keeps the slid positions and handles exactly', geometry(state()[1], True) == slid)
    ev('MOUSEMOVE', 'NOTHING', x, y+20)
    yield from wait()
    check('Free follow resumes from slide', geometry(state()[1], True)[1] != slid[1])
    yield from cancel('select', x, y+20, before)


def slide_replay(aid):
    with ov():
        bpy.ops.ed.undo_push(message='Before free move into Ctrl')
    x, y = yield from start('gizmo_drag', [aid])
    ev('MOUSEMOVE', 'NOTHING', x+12, y+33)
    yield from wait()
    ev('LEFT_CTRL', 'PRESS', x+12, y+33, ctrl=True)
    yield from wait()
    ev('MOUSEMOVE', 'NOTHING', x+46, y+30, ctrl=True)
    yield from wait()
    ev('LEFTMOUSE', 'RELEASE', x+46, y+30, ctrl=True)
    yield from wait()
    ev('LEFT_CTRL', 'RELEASE', x+46, y+30)
    yield from redraw()
    modal = geometry(saved())
    ops = bpy.context.window_manager.operators
    props = next(o.properties for o in reversed(list(ops)) if o.bl_idname == 'HAIRMESH_OT_gizmo_drag')
    kw = dict(delta=tuple(props.delta), own_slide=props.own_slide, own_from=tuple(props.own_from),
              handles_follow=props.handles_follow)
    check('Ctrl records the preceding free move', props.own_slide and any(props.own_from) and props.handles_follow)
    yield from undo()
    yield from select([aid], False)
    with ov():
        r = bpy.ops.hairmesh.gizmo_drag('EXEC_DEFAULT', True, mode='TRANSLATE', **kw)
    yield from redraw()
    check('Single Ctrl F9 follows only up to own_from', r == {'FINISHED'} and same_replay(modal, geometry(saved())))
    yield from undo()


def extra_curve(cid, attached):
    """A short frozen curve in view, above the middle of the original curve."""
    root, P = state()
    edit = m('core.edit')
    V3 = m('core.vec3').V3
    b = edit.makeCurve(P, None)
    b.anchors = [edit.newAnchor(P, V3(x, y, .1)) for x, y in ((.10, .68), (.25, .74), (.42, .71))]
    P.gen += 1
    if attached:
        m('core.attach').attachTip(P, b.anchors[0], P.items[cid], .58)
    for a in b.anchors:
        m('core.handleedit').freeze(P, a)
    commit(root, P)
    return b.id, b.anchors[0].id


def recorded_move(op):
    ops = bpy.context.window_manager.operators
    p = next(o.properties for o in reversed(list(ops)) if o.bl_idname == 'HAIRMESH_OT_' + op)
    kw = dict(axis=p.axis, delta=tuple(p.delta), handles_follow=p.handles_follow, attach_to=p.attach_to)
    if op == 'grab_anchors':
        kw.update(local=p.local, plane=p.plane, value=p.value)
    else:
        kw.update(mode=p.mode, space=p.space, lock_model=tuple(p.lock_model), ctrl=p.ctrl, shift=p.shift,
                  own_slide=p.own_slide, own_group=p.own_group, own_from=tuple(p.own_from), own_hosts=p.own_hosts)
    check(op + ' records Handles Follow', p.is_property_set('handles_follow') and p.handles_follow)
    return kw


def free_into_slide(x, y, ids):
    ev('MOUSEMOVE', 'NOTHING', x+12, y+33)
    yield from wait()
    free = geometry(state()[1], True)
    ev('LEFT_CTRL', 'PRESS', x+12, y+33, ctrl=True)
    yield from wait()
    x, y = x+46, y+30
    ev('MOUSEMOVE', 'NOTHING', x, y, ctrl=True)
    yield from wait()
    slid = geometry(state()[1], True)
    check('Ctrl slides every selected anchor and adjusts handles',
          all(slid[0][i] != free[0][i] for i in ids) and slid[1] != free[1])
    return x, y, slid


def check_end(label, cid, end, before):
    P = state()[1]
    a = P.anchors[end]
    m('core.curves').rebuild_dirty(P)
    q = m('core.attach').tipPoint(P, a.att) if a.att else None
    stored = saved().anchors[end].att
    check(label + ' end attached to the host', stored and stored.c == cid and a.att and a.att.c == cid
          and q is not None and a.pos.distanceTo(q) < 1e-7)
    pos, off = geometry(saved())
    check(label + ' frozen end moves and follows', pos[end] != before[0][end]
          and any(k[1] == end and off[k] != before[1][k] for k in before[1]))


def replay_move(op, ids, cid, end=None, drop=False, slide=False):
    label = f'{op} {len(ids)} slide={slide} drop={drop}'
    before = geometry(saved())
    held = state()[1].anchors[end].att if drop else None
    old_host = held.c if held else None
    x, y = yield from start(op, ids)
    if slide:
        x, y, _ = yield from free_into_slide(x, y, ids)
    else:
        if drop:
            if old_host is not None:
                ev('MOUSEMOVE', 'NOTHING', x, y+65)
                yield from wait()
                check(label + ' leaves the old host', state()[1].anchors[end].att is None)
            # Mid-segment, clear of the weld targets at both ends.
            x, y = pixel(m('core.geom').pointOnCurve(state()[1].items[cid], .58))
        else:
            x, y = x+12, y+33
        ev('MOUSEMOVE', 'NOTHING', x, y)
        yield from wait()
    if op == 'grab_anchors':
        press('RET', x, y)
    else:
        ev('LEFTMOUSE', 'RELEASE', x, y, ctrl=slide)
    if slide:
        yield from wait()
        ev('LEFT_CTRL', 'RELEASE', x, y)
    yield from redraw(10)
    modal = geometry(saved())
    check(label + ' commits all moved anchors and offsets', modal == geometry(state()[1])
          and all(modal[0][i] != before[0][i] for i in ids) and modal[1] != before[1])
    if end is not None:
        check_end(label, cid, end, before)
    if op != 'select':
        kw = recorded_move(op)
        if drop:
            check(label + ' records attachment', kw['attach_to'] == cid)
        if slide:
            check(label + ' records free move and slide', kw['own_slide'] and any(kw['own_from'])
                  and kw['own_group'] == (len(ids) > 1))
            if len(ids) > 1:
                check(label + ' records each host', set(kw['own_hosts'].split(';')) == {f'{i}:{cid}' for i in ids})
    yield from undo()
    check(label + ' undo restores press', geometry(saved()) == geometry(state()[1]) == before)
    if old_host is not None:
        P = state()[1]
        a, host = P.anchors[end], P.items[old_host]
        m('core.curves').rebuild_dirty(P)
        release = a.pos.clone().add(m('core.vec3').V3(*kw['delta']))
        q = m('core.geom').pointOnCurve(host, m('core.weld').nearestT(host, release))
        check(label + ' F9 starts on A with the release inside its tolerance',
              a.att and a.att.c == old_host != cid and 0 < release.distanceTo(q) < m('core.attach').tol(P))
    if op == 'select':
        return
    yield from select(ids, False)
    with ov():
        result = getattr(bpy.ops.hairmesh, op)('EXEC_DEFAULT', True, **kw)
    yield from redraw()
    check(label + ' F9 with global follow off', result == {'FINISHED'}
          and same_replay(modal, geometry(saved())) and same_replay(modal, geometry(state()[1])))
    if end is not None:
        check_end(label + ' F9', cid, end, before)
    yield from undo()
    check(label + ' F9 undo restores press', geometry(saved()) == geometry(state()[1]) == before)


def test_curve(P, points):
    edit = m('core.edit')
    c = edit.makeCurve(P, None)
    c.anchors = [edit.newAnchor(P, m('core.vec3').V3(*p)) for p in points]
    P.gen += 1
    return c


def reattach():
    root, P = state()
    original = geometry(P, True)
    hm = bpy.context.scene.hairmesh
    sel = m('blender.select').load(hm)
    mode, follow = hm.gizmo_mode, m('blender.brush').props().brush_follow
    scale = P.S.scale
    with ov():
        bpy.ops.ed.undo_push(message='Before changing attachment')
    # Keep the two hosts several pixels apart but within the model's attach tolerance.
    # B is diagonal so projecting onto A first would change the fraction on B.
    P.S.scale = 50
    A = test_curve(P, [(-.4, .36, .1), (.4, .36, .1)])
    B = test_curve(P, [(-.162, .178, .1), (.238, .578, .1)])
    c = test_curve(P, [(-.12, .36, .1), (-.22, .64, .1), (-.32, .67, .1)])
    end = c.anchors[0]
    m('core.attach').attachTip(P, end, A, .35)
    for a in c.anchors:
        m('core.handleedit').freeze(P, a)
    commit(root, P, anchors=[end.id])
    yield from redraw()
    for op in ('gizmo_drag', 'grab_anchors'):
        a = state()[1].anchors[end.id]
        check(op + ' starts attached to A', a.att and a.att.c == A.id)
        yield from replay_move(op, [end.id], B.id, end.id, drop=True)
    # Session scale survives undo, unlike the extra curves.
    state()[1].S.scale = scale
    yield from undo()
    yield from select(sel.anchors, follow, sel.items)
    bpy.context.scene.hairmesh.gizmo_mode = mode
    check('Changing attachment leaves original scene', geometry(saved(), True) == geometry(state()[1], True) == original
          and state()[1].S.scale == scale)


def welded_reattach(rider=False):
    """rider: the target's far end is attached to a third curve through the weld, so it needs the sync as well."""
    root, P = state()
    original = geometry(P, True)
    hm = bpy.context.scene.hairmesh
    sel = m('blender.select').load(hm)
    mode, follow = hm.gizmo_mode, m('blender.brush').props().brush_follow
    scale = P.S.scale
    V3 = m('core.vec3').V3
    with ov():
        bpy.ops.ed.undo_push(message='Before welded attachment')
    P.S.scale = 10
    B = test_curve(P, [(-.25, .31, .1), (-.15, .31, .1), (.1, .21, .1) if rider else (.35, .31, .1), (.55, .31, .1)])
    c = test_curve(P, [(-.15, .41, .1)])
    end = c.anchors[0]
    c.anchors[:0] = B.anchors[:2]
    P.gen += 1
    if rider:
        D = test_curve(P, [(.75, .41, .1)])
        D.anchors[:0] = B.anchors[:2]
        P.gen += 1
        m('core.curves').rebuild_dirty(P)
        m('core.attach').attachTip(P, B.anchors[3], D, .75)
        m('core.handleedit').freeze(P, D.anchors[2])
    for a in [*B.anchors, end]:
        m('core.handleedit').freeze(P, a)
    # At the fork the two tangents start at 0 and 45 degrees. Moving the free
    # end straight ahead of the fork turns their bisector horizontal, flattening
    # B's bowed segment. The fourth anchor keeps its far handle stationary.
    fork = B.anchors[1]
    B.ovr[fork.id].out = V3(.2*math.cos(math.pi/8), .2*math.sin(math.pi/8), 0)
    if rider:
        D.ovr[fork.id].out = V3(.3, .12, 0)
    commit(root, P, anchors=[end.id])
    yield from redraw()
    for op in ('gizmo_drag', 'grab_anchors'):
        label = op + (' welded riding' if rider else ' welded') + ' attachment'
        before = geometry(saved())
        yield from start(op, [end.id])
        x, y = pixel(V3(.10, .31, .1))  # Midway between the fork and B's next anchor.
        ev('MOUSEMOVE', 'NOTHING', x, y)
        yield from wait()
        for _ in range(3 if rider else 0):                  # B's last segment, where the moving end has put it
            live_P = state()[1]
            m('core.curves').rebuild_dirty(live_P)
            x, y = pixel(m('core.geom').pointOnCurve(live_P.items[B.id], .83))
            ev('MOUSEMOVE', 'NOTHING', x, y)
            yield from wait()
        key = (B.id, fork.id, 1)
        check(label + ' turns the frozen target handle during the drag',
              geometry(state()[1])[1][key] != before[1][key])
        if op == 'grab_anchors':
            press('RET', x, y)
        else:
            ev('LEFTMOUSE', 'RELEASE', x, y)
        yield from redraw(10)
        modal = geometry(saved())
        check(label + ' commits the modal geometry', modal == geometry(state()[1]))
        check_end(label, B.id, end.id, before)
        kw = recorded_move(op)
        check(label + ' records B', kw['attach_to'] == B.id)
        yield from undo()
        P = state()[1]
        check(label + ' undo restores press', geometry(saved()) == geometry(P) == before)
        m('core.curves').rebuild_dirty(P)
        host = P.items[B.id]
        release = P.anchors[end.id].pos.clone().add(V3(*kw['delta']))
        q = m('core.geom').pointOnCurve(host, m('core.weld').nearestT(host, release))
        if rider:
            far = B.anchors[3].id
            check(label + ' far end of the target rides along', P.anchors[far].att and modal[0][far] != before[0][far])
        else:
            check(label + ' recorded release misses the old samples',
                  release.distanceTo(q) > m('core.attach').tol(P))
        yield from select([end.id], False)
        with ov():
            result = getattr(bpy.ops.hairmesh, op)('EXEC_DEFAULT', True, **kw)
        yield from redraw()
        check(label + ' F9 reproduces modal geometry', result == {'FINISHED'}
              and same_replay(modal, geometry(saved())) and same_replay(modal, geometry(state()[1])))
        check_end(label + ' F9', B.id, end.id, before)
        yield from undo()
        check(label + ' F9 undo restores press', geometry(saved()) == geometry(state()[1]) == before)
    state()[1].S.scale = scale
    yield from undo()
    yield from select(sel.anchors, follow, sel.items)
    bpy.context.scene.hairmesh.gizmo_mode = mode
    check('Welded attachment leaves original scene', geometry(saved(), True) == geometry(state()[1], True) == original
          and state()[1].S.scale == scale)


def cancel_flat_lock():
    root, P = state()
    original = geometry(P, True)
    with ov():
        bpy.ops.ed.undo_push(message='Before flat lock')
    # The midpoint is 1.0000005, within the root's 1e-6 follow threshold at the press.
    h = test_curve(P, [(0, 0, 0), (2.000001, 0, 0), (4, 0, 0)])
    lock = test_curve(P, [(1, 0, 0), (1, 2, 0), (2, 4, 0)])
    lock.rib = {'ends': [a.id for a in h.anchors[:2]]}
    commit(root, P, anchors=[h.anchors[1].id])
    yield from redraw()
    before = geometry(state()[1], True)
    check('Flat lock starts at 1 with no frozen handles',
          not before[1] and before[0][lock.anchors[0].id] == pack('<3d', 1, 0, 0))
    with ov():
        r = bpy.ops.hairmesh.grab_anchors(delta=(1, 0, 0), handles_follow=True, cancel_=True)
    check('G cancel leaves every anchor bit for bit including the flat lock root',
          r == {'CANCELLED'} and geometry(state()[1], True) == geometry(saved(), True) == before)
    yield from undo()
    check('Flat lock test leaves original scene', geometry(state()[1], True) == geometry(saved(), True) == original)


def visible_head():
    # A sloping patch behind the anchors. Alt must change model depth even in front view.
    root, P = state()
    mesh = bpy.data.meshes.new('Follow slope')
    mesh.from_pydata([(-1, .5, -1), (1, -.5, -1), (1, -.5, 2), (-1, .5, 2)], [], [(0, 1, 2, 3)])
    mesh.update()
    ob = bpy.data.objects.new(mesh.name, mesh)
    with ov():
        bpy.context.scene.collection.objects.link(ob)
        ob.matrix_world = root.matrix_world.copy()
        bpy.context.view_layer.update()
        m('blender.project_ops').set_head_object(bpy.context, root, P, ob)
    commit(root, P)
    check('Visible reference head', P.head.visible and m('blender.pick').head_visible(root)
          and m('blender.pick').head_nearest(P) is not None)


def select_modifier(aid, target=None):
    key = 'LEFT_SHIFT' if target is not None else 'LEFT_ALT'
    mods = dict(shift=True) if target is not None else dict(alt=True)
    results = []
    for on in (False, True):
        before = geometry(state()[1], True)
        x, y = yield from start('select', [aid], on)
        ev(key, 'PRESS', x, y, **mods)
        yield from wait()
        if target is not None:
            x, y = pixel(m('core.geom').pointOnCurve(state()[1].items[target], .25))
        else:
            x, y = x+45, y+16
        ev('MOUSEMOVE', 'NOTHING', x, y, **mods)
        yield from wait()
        P = state()[1]
        pos, off = geometry(P, True)
        results.append(pos)
        if target is not None:
            check('Shift snaps to the other curve', m('blender.draw').snap_curve == target)
        else:
            check('Alt follows the slope in depth', abs(P.anchors[aid].pos.z - saved().anchors[aid].pos.z) > .001)
        check(f'{key} moves and follows only when enabled ({on})',
              pos[aid] != before[0][aid] and (off != before[1]) == on)
        press('ESC', x, y, **mods)
        yield from wait()
        ev(key, 'RELEASE', x, y)
        ev('LEFTMOUSE', 'RELEASE', x, y)
        yield from redraw()
        check(key + ' Esc restores positions and offsets bit for bit', geometry(state()[1], True) == before
              and geometry(saved(), True) == before)
    check(key + ' same positions with follow off and on', results[0] == results[1])


def release_ctrl(aid):
    """Letting Ctrl go puts the anchor back under the gizmo at once (docs/tools.md, the same with the option off). The
    handles may only answer that move: bit for bit one follow from the slid state, nothing of the free move before it."""
    HF = m('core.handlefollow')
    places = []
    for on in (False, True):
        before = geometry(state()[1], True)
        x, y = yield from start('gizmo_drag', [aid], on)
        x, y, slid = yield from free_into_slide(x, y, [aid])
        ref = HF.begin(state()[1])
        ev('LEFT_CTRL', 'RELEASE', x, y)
        yield from wait()
        P = state()[1]
        let_go = geometry(P, True)
        places.append(let_go[0])
        if on:
            HF.follow(ref, [P.anchors[aid]])
            check('Gizmo Ctrl release: handles answer only the anchor going back under the gizmo',
                  geometry(P, True) == let_go)
        else:
            check('Gizmo Ctrl release with follow off keeps the slid offsets', let_go[1] == slid[1])
        ev('MOUSEMOVE', 'NOTHING', x, y+20)
        yield from wait()
        check(f'Gizmo free move after Ctrl, follow={on}', (geometry(state()[1], True)[1] != let_go[1]) == on)
        yield from cancel('gizmo_drag', x, y+20, before)
    check('Gizmo Ctrl release: same positions with follow off and on', places[0] == places[1])


def move_cases(cid, ids):
    aid = ids[3]
    original = shape(saved())
    hm = bpy.context.scene.hairmesh
    sel = m('blender.select').load(hm)
    mode, follow = hm.gizmo_mode, m('blender.brush').props().brush_follow
    for case in ('attached', 'attached slide', 'gizmo_drag', 'grab_anchors', 'select',
                 'group', 'shift', 'alt', 'release'):
        with ov():
            bpy.ops.ed.undo_push(message='Before ' + case)
        if case == 'group':
            yield from replay_move('gizmo_drag', [ids[1], ids[5]], cid, slide=True)
        elif case == 'release':
            yield from release_ctrl(aid)
        else:
            # The extra fixture has its own checkpoint. Replay undoes back to it.
            if case == 'alt':
                visible_head()
                yield from redraw()
                yield from select_modifier(aid)
            else:
                attached = case.startswith('attached')
                bid, end = extra_curve(cid, attached)
                yield from redraw()
                if attached:
                    yield from replay_move('gizmo_drag', [aid], cid, end, slide=case == 'attached slide')
                elif case == 'shift':
                    yield from select_modifier(aid, bid)
                else:
                    yield from replay_move(case, [end], cid, end, drop=True)
            yield from undo()
        yield from select(sel.anchors, follow, sel.items)
        bpy.context.scene.hairmesh.gizmo_mode = mode
        check(case + ' leaves original scene', shape(saved()) == shape(state()[1]) == original
              and state()[1].head is None)


def insertion(cid):
    yield from select([], True, [cid])
    h = state()[1].items[cid]
    p = next(s.p for s in h.samples if s.seg == 3 and s.p.x > .09)
    before = geometry(state()[1], True)
    ev('MOUSEMOVE', 'NOTHING', *pixel(p))
    yield from wait()
    x, y = pixel(p)
    ev('RIGHTMOUSE', 'PRESS', x, y)
    yield from wait()
    inserted = geometry(state()[1], True)
    check('RMB inserts one anchor', len(inserted[0]) == len(before[0])+1)
    ev('MOUSEMOVE', 'NOTHING', x, y+41)
    yield from wait()
    check('Inserted anchor drag updates neighbours', geometry(state()[1], True)[1] != inserted[1])
    press('ESC', x, y+41)
    yield from wait()
    ev('RIGHTMOUSE', 'RELEASE', x, y+41)
    yield from redraw()
    check('RMB Esc restores curves and all stored handles', geometry(state()[1], True) == before)


def other_tools(ids, wall):
    cases = [
        ('extrude_anchor', [ids[-1]], dict(delta=(.1, .1, 0))),
        ('extrude_wall', [], dict(delta=(0, 0, .1))),
        ('rotate_anchors', ids[2:5], dict(axis='Y', value=32)),
        ('scale_anchors', ids[2:5], dict(scale=(1.5, 1.5, 1.5))),
        ('gizmo_drag', ids[2:5], dict(mode='ROTATE', axis='Y', angle=.4)),
        ('gizmo_drag', ids[2:5], dict(mode='SCALE', scale=(1.4, 1.2, 1))),
        ('align_anchors', ids[2:5], dict(axis='Z', mode='AVERAGE')),
        ('Position X', ids[2:5], {}),
    ]
    for op, anchors, kw in cases:
        initial = geometry(saved()); before = shape(saved())
        results = []
        for on in (False, True):
            yield from select(anchors, on, [] if anchors else [wall])
            with ov():
                bpy.ops.ed.undo_push(message='Before ' + op)
                if op == 'Position X':
                    hm = bpy.context.scene.hairmesh
                    hm.anchor_x += .07
                else:
                    r = getattr(bpy.ops.hairmesh, op)('EXEC_DEFAULT', True, **kw)
                    check(op + ' finished', r == {'FINISHED'}, r)
            yield from wait_settings()
            if op == 'Position X':
                with ov():
                    bpy.ops.ed.undo_push(message=op)
            results.append(shape(saved()))
            yield from undo()
            check(op + ' undo returns to same press', geometry(saved()) == initial)
        check(op + ' unaffected by Handles Follow ' + kw.get('mode', ''),
              results[0] == results[1] and results[0] != before)


def viewport():
    tool = m('blender.tool')
    draw = tool.draw_item
    rows = []

    def observe(layout, hm, item, width=None):
        draw(layout, hm, item, width)
        if item[0] == 'prop':
            rows.append(item[:3])

    with ov():
        tool.prefs.get(bpy.context).menu_tab = 'OPTIONS'
    with patch.object(tool, 'draw_item', observe):
        ev('MOUSEMOVE', 'NOTHING')
        yield from wait()
        press('D')
        yield from redraw(10)
        check('Viewport draws Handles Follow below Drag on Head',
              any(a[1] == 'drag_on_head' and b == ('prop', 'brush_follow', 'Handles Follow')
                  for a, b in zip(rows, rows[1:])), rows[:12])
        folder = os.environ.get('HM_SHOTS') or tempfile.gettempdir()
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, 'move_handles_follow_viewport.png')
        with ov():
            r = bpy.ops.screen.screenshot(filepath=path)
        check('Viewport screenshot', r == {'FINISHED'} and os.path.getsize(path) > 0, path)
        press('ESC')
        yield from redraw()


def test():
    yield from cancel_flat_lock()
    cid, ids, wall = yield from fixture()
    aid = ids[3]
    for op in ('gizmo_drag', 'grab_anchors', 'select'):
        yield from modal_move(op, [aid], ids[2], True, 'RIGHTMOUSE' if op == 'grab_anchors' else 'ESC')
        yield from modal_move(op, [aid], ids[2], True)
        yield from modal_move(op, [aid], ids[2], False)
    yield from modal_move('select', ids[3:5], ids[2], True)
    yield from select([aid], True)
    before = geometry(state()[1], True)
    with ov():
        r = bpy.ops.hairmesh.grab_anchors(delta=(.05, .03, 0), cancel_=True)
    check('G execute cancel restores neighbours', r == {'CANCELLED'} and geometry(state()[1], True) == before)
    for on in (False, True):
        yield from select([aid], on)
        initial = geometry(saved())
        with ov():
            r = bpy.ops.hairmesh.move_anchors('EXEC_DEFAULT', True, delta=(.05, .03, 0))
        yield from redraw()
        pos, off = geometry(saved())
        check(f'move_anchors defaults to the tool setting {on}', r == {'FINISHED'}
              and pos[aid] != initial[0][aid] and (off != initial[1]) == on)
        yield from undo()
    yield from slides(aid)
    yield from slide_replay(aid)
    yield from move_cases(cid, ids)
    yield from reattach()
    yield from welded_reattach()
    yield from welded_reattach(rider=True)
    yield from other_tools(ids, wall)
    yield from insertion(cid)
    yield from viewport()


run(test)
