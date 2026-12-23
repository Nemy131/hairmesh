# SPDX-License-Identifier: GPL-3.0-or-later
"""fork.44: a symmetric crown's group moved and turned by hand in a real Blender window (keys, mouse, gizmo): the curves
stay on their connectors, the crown keeps its shape, Esc and undo put everything back. Blender 5.3.0 only:
    tests/run_live.ps1 -Test tests/bl_live_crown_move_test.py
HM_SRC = the add-on folder (default ../hairmesh), HM_SHOTS = a folder for screenshots of the 3D View (optional)."""
import os
import sys

import bpy
from bpy_extras.view3d_utils import location_3d_to_region_2d as project
from mathutils import Vector

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from hm_live import check, commit, ev, m, ov, press, redo, redraw, run, saved, state, undo, view3d, wait

SHOTS = os.environ.get('HM_SHOTS')


def shot(name):
    if SHOTS:
        os.makedirs(SHOTS, exist_ok=True)
        with ov():
            bpy.ops.screen.screenshot_area(filepath=os.path.join(SHOTS, name + '.png'))


def crown(P):
    k = P.crowns()[0]
    A = {a.id: a for c in P.curves() if c.parent == k.parent or c.id in (k.low, k.part) for a in c.anchors}
    return k, [A[i] for i in sorted(A)]


def look(P):
    """the crown as it is: (its anchors' places, their distances from one another, the ends attached, its curves, the plane)"""
    k, A = crown(P); ps = [a.pos.clone() for a in A]
    return ps, [p.distanceTo(q) for p in ps for q in ps], sum(a.att is not None for a in A), len(m('core.crown').crownCurves(P, k)), (k.p.get('sym') or {}).get('plane')


def off(a, b):
    return max(abs(x - y) for x, y in zip(a[1], b[1])) / max(a[1]) if len(a[1]) == len(b[1]) else float('inf')


def went(a, b):
    return max(p.distanceTo(q) for p, q in zip(a[0], b[0]))


def faces(P):
    m('core.curves').rebuild_dirty(P)
    d = m('core.crown').crownData(P, P.crowns()[0])
    return len(d.faces) if d is not None else 0


def fixture():
    root, P = state()
    Sel = m('core.selection').Selection
    k, _msg = m('core.crowntool').createCrown(P, Sel([], []), sym=True)
    P.items[k.parent].conv = {**(P.items[k.parent].conv or {}), 'step': 1.0}
    commit(root, P, items=[k.parent])
    root, P = state()
    commit(root, P, items=[P.crowns()[0].parent])                   # (the frame of the hair just made is settled)
    with ov():
        bpy.ops.object.select_all(action='SELECT')
        bpy.ops.view3d.view_all()
    yield from redraw(20)


def moved(label, before, n):
    """the crown moved whole; then one undo and one redo"""
    _r, P = state(); after = look(saved()); live = look(P)
    check(label + ': moved', went(before, after) > 1e-3, f'{went(before, after):.4f}')
    check(label + ': shape, attached ends and curves kept', off(before, after) < 1e-6 and off(before, live) < 1e-6 and before[2:4] == after[2:4] == live[2:4],
          f'shape {off(before, after):.1e}, (ends, curves) {before[2:4]} -> {after[2:4]}')
    check(label + ': same faces', faces(saved()) == n, f'{n} -> {faces(saved())}')
    shot(label.replace(' ', '_'))
    yield from undo()
    back = look(saved())
    check(label + ': one undo', went(before, back) < 1e-9 and before[2:] == back[2:], (went(before, back), back[2:]))
    yield from redo()
    again = look(saved())
    check(label + ': redo', went(after, again) < 1e-9 and after[2:] == again[2:], went(after, again))


def start(op):
    with ov():
        bpy.ops.ed.undo_push(message='Before ' + op)
    ev('MOUSEMOVE', 'NOTHING')
    yield from wait()
    with ov():
        r = getattr(bpy.ops.hairmesh, op)('INVOKE_DEFAULT', True)
    check('Start ' + op, r == {'RUNNING_MODAL'}, r)
    yield from wait()


def slide(x, y, dx, dy, n=12):
    for i in range(1, n + 1):
        ev('MOUSEMOVE', 'NOTHING', x + dx * i / n, y + dy * i / n)
        yield from wait(2)


def test():
    yield from fixture()
    _r, P = state(); n = faces(P); first = look(saved())
    check('Crown made', first[2] > 0 and first[3] > 0 and first[4] is None and n > 0, (first[2:], n))
    shot('Start')
    _a, region = view3d(); cx, cy = region.width // 2, region.height // 2

    yield from start('rotate_anchors')                              # R Z 30 Enter
    for key in ('Z', 'THREE', 'ZERO', 'RET'):
        press(key)
        yield from wait(2)
    yield from redraw(10)
    yield from moved('R Z 30', first, n)

    before = look(saved())
    yield from start('grab_anchors')                                # G with the mouse, a click ends it
    yield from slide(cx, cy, 140, 60)
    press('LEFTMOUSE', cx + 140, cy + 60)
    yield from redraw(10)
    yield from moved('G mouse', before, n)

    for op in ('grab_anchors', 'rotate_anchors'):                   # Esc after a long way
        before = look(saved())
        yield from start(op)
        yield from slide(cx, cy, 90, 160)
        there = look(state()[1])
        check(op + ': follows the mouse whole', went(before, there) > 1e-3 and off(before, there) < 1e-6 and before[2:4] == there[2:4], (f'{went(before, there):.4f}', f'{off(before, there):.1e}', there[2:4]))
        press('ESC', cx + 90, cy + 160)
        yield from redraw(10)
        back = look(state()[1])
        check(op + ': Esc puts all back', went(before, back) < 1e-9 and before[2:] == back[2:] and went(before, look(saved())) < 1e-9, (went(before, back), back[2:]))

    before = look(saved())                                          # the move gizmo's X arrow, dragged
    gz = m('blender.ops_gizmo')
    gz.DRAWN.pop(('TRANSLATE', 'X'), None); bpy.context.scene.hairmesh.gizmo_mode = 'TRANSLATE'
    yield from redraw(20)
    M = gz.DRAWN.get(('TRANSLATE', 'X'))
    if check('Gizmo drawn', M is not None):
        area, region = view3d(); rv = area.spaces.active.region_3d
        o = M.translation; a = project(region, rv, o); b = project(region, rv, o + (M.to_3x3() @ Vector((0, 0, 1))).normalized() * rv.view_distance * 0.05)
        d = (b - a).normalized(); s = bpy.context.preferences.system.ui_scale
        with ov():
            bpy.ops.ed.undo_push(message='Before gizmo')
        at = a + d * 60 * s
        for _ in range(3):
            ev('MOUSEMOVE', 'NOTHING', at.x, at.y)
            yield from wait(4)
        ev('LEFTMOUSE', 'PRESS', at.x, at.y)
        yield from wait(3)
        yield from slide(at.x, at.y, d.x * 120, d.y * 120)
        ev('LEFTMOUSE', 'RELEASE', at.x + d.x * 120, at.y + d.y * 120)
        yield from redraw(10)
        yield from moved('Gizmo X', before, n)
    bpy.context.scene.hairmesh.gizmo_mode = 'NONE'                 # (read again: undo and redo gave the scene a new address)

    root, P = state(); k, _A = crown(P); CT = m('core.crowntool')   # afterwards one side still drives the other
    x, y = next((x, y) for x, y in k.p['sym']['pairs'] if P.anchors[x].att is None and P.anchors[y].att is None)
    with ov():
        bpy.ops.hairmesh.select(anchor=x)
        r = bpy.ops.hairmesh.grab_anchors('EXEC_DEFAULT', True, delta=(.05, .03, .02))
    yield from redraw()
    P = saved(); k, _A = crown(P)
    e = CT.mirrorIn(CT.symPlane(P, k), P.anchors[x].pos).distanceTo(P.anchors[y].pos)
    check('An anchor moved later moves its pair across the plane of the crown', r == {'FINISHED'} and CT.ownPlane(k) is not None and e < 1e-6, e)
    check('The sheet says the plane is its own', "own mirror plane" in repr(m('blender.ops_crown').crown_rows(bpy.context, P, k, 400)))


run(test)
