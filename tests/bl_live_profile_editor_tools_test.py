# SPDX-License-Identifier: GPL-3.0-or-later
"""fork.29: real profile editor gestures in Blender 5.3.0, via tests/run_live.ps1."""
from copy import deepcopy
import math
import os
from statistics import median
import sys
import time
from types import SimpleNamespace

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy

from hm_live import check, commit, ev, m, ov, redraw, run, saved, state, wait, wait_settings


def editor():
    return m('blender.profile_editor')


def op():
    return editor().STATE['op']


def profiles():
    with ov():
        return op().profiles()


def shown():
    with ov():
        return op().shown() if hasattr(op(), 'shown') else op().profiles()


def snapshot():
    return deepcopy(profiles())


def steps():
    return op().steps if op().is_tube else len(op().past)


def active():
    return [name for name in ('drag', 'box', 'xf', 'stroke', 'adjust') if getattr(op(), name) is not None]


def frame(x, y, k=0):
    with ov():
        box = op().boxes(bpy.context)[k]
        return tuple(map(round, editor().frame_to_region(box, x, y, op().ui)))


def point(i, k=0):
    return frame(*m('core.profedit').to_screen(shown()[k][i]), k)


def offset(p, x, y):
    return round(p[0] + x * op().ui), round(p[1] + y * op().ui)


def near(p, q):
    return math.dist(p, q) < 1e-7


def event(t, value, p, **mods):
    ev(t, value, *p, **mods)
    yield from wait(1)


def special(t, p):
    try:
        ev(t, 'NOTHING', *p)
    except (TypeError, ValueError, RuntimeError) as exc:
        e = SimpleNamespace(type=t, value='NOTHING', mouse_region_x=p[0], mouse_region_y=p[1],
                            ctrl=False, shift=False, alt=False, oskey=False, is_repeat=False)
        with ov():
            result = op().modal(bpy.context, e)
        check(t + ' stays modal', result == {'RUNNING_MODAL'}, 'mock modal')
        return f'mock modal ({exc})'
    yield from wait(1)
    return 'event_simulate'


def key(t, p, **mods):
    yield from event(t, 'PRESS', p, **mods)
    yield from event(t, 'RELEASE', p, **mods)


def move(p, **mods):
    yield from event('MOUSEMOVE', 'NOTHING', p, **mods)


def down(p, **mods):
    # Avoid pairing independent clicks even on a fast machine.
    pref = bpy.context.preferences.inputs
    last = down.last
    if last and math.dist(last[0], p) <= 2 * pref.drag_threshold_mouse * op().ui:
        while time.monotonic() - last[1] < pref.mouse_double_click_time / 1000 + 0.06:
            yield from wait(1)
    yield from move(p, **mods)
    yield from event('LEFTMOUSE', 'PRESS', p, **mods)
    down.last = (p, time.monotonic())


down.last = None


def up(p, **mods):
    yield from event('LEFTMOUSE', 'RELEASE', p, **mods)
    yield from wait(2)


def click(p, **mods):
    yield from down(p, **mods)
    yield from up(p, **mods)


def shot(name):
    path = os.environ.get('HM_SHOTS')
    if path and op().is_tube:
        os.makedirs(path, exist_ok=True)
        yield from redraw()
        with ov():
            result = bpy.ops.screen.screenshot(filepath=os.path.join(path, name))
        check(name, result == {'FINISHED'})


def open_editor(target):
    with ov():
        if target == 'TUBE':
            result = bpy.ops.hairmesh.profile_editor('INVOKE_DEFAULT', target='TUBE')
        else:
            result = bpy.ops.hairmesh.profile_editor('INVOKE_DEFAULT', target='PANEL')
    yield from redraw()
    check(target + ' opens in Select', result == {'RUNNING_MODAL'} and op().mode == 'SELECT')


def sample(label, p, dx, dy):
    costs = editor().TIMES
    costs.clear()
    for j in range(1, 7):
        q = offset(p, dx * j / 6, dy * j / 6)
        yield from move(q)
    if op().is_tube:
        detail = f'{1000 * median(costs):.3f} ms median ({len(costs)} moves)' if costs else 'no samples'
        check('TUBE ' + label + ' preview', len(costs) >= 3 and bool(op().preview), detail)
    return q


def history(label, before, n, sel, after_sel=None):
    after = snapshot()
    if after_sel is None:
        after_sel = sel
    check(label + ' one edit', steps() == n + 1 and after != before and op().sel == after_sel
          and op().preview is None)
    p = frame(119, 94)
    if op().mode == 'SELECT':
        yield from click(p)                                         # undo must recover the selection too
    yield from key('Z', p, ctrl=True)
    yield from redraw()
    check(label + ' undo', steps() == n and profiles() == before and op().sel == sel, op().sel)
    yield from key('Z', p, ctrl=True, shift=True)
    yield from redraw()
    check(label + ' redo', steps() == n + 1 and profiles() == after and op().sel == after_sel, op().sel)
    if op().is_tube:
        check(label + ' saved all frames', saved().items[op().tube_id].profs == after)


def box(i, **mods):
    p = point(i)
    yield from down(offset(p, -13, -13), **mods)
    yield from move(offset(p, 13, 13))                               # modifiers were fixed on press
    yield from up(offset(p, 13, 13))


def selection(label):
    empty = frame(119, 94)
    yield from key('G', empty)
    check(label + ' no selection', op().xf is None)
    yield from click(point(0))
    check(label + ' click', op().sel == [(0, 0)])
    yield from key('R', point(0))
    yield from key('S', point(0))
    check(label + ' one point cannot turn or scale', op().xf is None)
    yield from click(point(1), shift=True)
    check(label + ' extend', op().sel == [(0, 0), (0, 1)])
    yield from click(point(1), shift=True)
    check(label + ' toggle', op().sel == [(0, 0)])
    yield from click(empty, ctrl=True)
    yield from click(empty, shift=True)
    check(label + ' modified empty clicks', op().sel == [(0, 0)])
    yield from click(empty)
    check(label + ' empty click', not op().sel)
    a = frame(5, 5); b = frame(233, 183, len(profiles()) - 1)
    yield from down(a)
    yield from move(b)
    all_pts = [(k, i) for k, pts in enumerate(profiles()) for i in range(len(pts))]
    check(label + ' live box across frames', op().sel == all_pts and op().box['active'], op().sel)
    yield from shot('profile_box.png')
    yield from key('X', b)
    yield from key('M', b)
    yield from key('Z', b, ctrl=True)
    check(label + ' box owns keys', op().box and op().mode == 'SELECT' and op().sel == all_pts)
    yield from up(b)
    if op().is_tube:
        before = snapshot()
        p = point(2, 2)
        yield from key('G', p)
        yield from key('PERIOD', p)
        yield from key('ONE', p)
        check('TUBE common offset', all(near(q, (x + 0.1, y)) for pts, old in zip(shown(), before)
                                        for q, (x, y) in zip(pts, old)))
        yield from key('ESC', p)
        yield from key('R', p)
        check('TUBE nearest pivot in End', math.dist(op().xf['c'], frame(119, 94, 2)) < 1)
        yield from key('ESC', p)
    yield from down(a)
    yield from move(b)
    yield from event('LEFTMOUSE', 'PRESS', b)
    check(label + ' missing box release', op().box is None and op().sel == all_pts)
    yield from up(b)
    yield from box(0)
    check(label + ' new box', op().sel == [(0, 0)], op().sel)
    yield from box(1, shift=True)
    check(label + ' add box', op().sel == [(0, 0), (0, 1)])
    yield from box(0, ctrl=True)
    check(label + ' subtract box', op().sel == [(0, 1)])
    for cancel in ('ESC', 'RIGHTMOUSE'):
        yield from down(a)
        yield from move(b)
        yield from key(cancel, b)
        yield from up(b)
        check(label + ' box cancel ' + cancel, op().box is None and op().sel == [(0, 1)])
    yield from box(0, shift=True)
    check(label + ' selection costs no edit', steps() == 0 and op().sel == [(0, 1), (0, 0)])


def transforms(label):
    p = frame(130, 94)
    before = snapshot(); n = steps(); sel = list(op().sel)
    yield from move(p)
    yield from key('G', p)
    q = yield from sample('G', p, 13, 7)
    x, y = before[0][0]
    sc = op().ui * m('core.profedit').scale()
    dx, dy = (q[0] - p[0]) / sc, (q[1] - p[1]) / sc
    check(label + ' G mouse', near(shown()[0][0], (x + dx, y + dy)))
    yield from event('LEFT_CTRL', 'PRESS', q, ctrl=True)
    check(label + ' Ctrl snap', near(shown()[0][0], (x + round(dx / 0.05) * 0.05, y + round(dy / 0.05) * 0.05)))
    yield from event('LEFT_CTRL', 'RELEASE', q)
    check(label + ' unsnap', near(shown()[0][0], (x + dx, y + dy)))
    r = offset(q, 20, 0)
    yield from move(r, shift=True)
    check(label + ' Shift precision', near(shown()[0][0], (x + dx + (r[0] - q[0]) * 0.1 / sc, y + dy)))
    yield from key('X', r)
    check(label + ' X constrains G', op().xf['axis'] == 'X' and shown()[0][0][1] == y)
    yield from key('Y', r)
    check(label + ' switch to Y', near(shown()[0][0], (x, y + dy)))
    yield from key('Y', r)
    check(label + ' free axis', op().xf['axis'] is None)
    yield from key('ESC', r)
    check(label + ' G cancel', profiles() == before and steps() == n and op().preview is None)
    yield from key('G', p)
    yield from key('ZERO', p)
    yield from key('RET', p)
    check(label + ' unchanged G', steps() == n and profiles() == before)
    yield from key('G', p)
    for t in ('MINUS', 'PERIOD', 'TWO', 'BACK_SPACE', 'ONE'):
        yield from key(t, p)
    check(label + ' signed typed G defaults to X', near(shown()[0][0], (x - 0.1, y)))
    outside = frame(119, -30)
    yield from event('LEFTMOUSE', 'PRESS', outside)
    yield from up(outside)
    check(label + ' outside confirms only', op() is not None and op().xf is None and op().clicks.last is None)
    yield from history(label + ' G', before, n, sel)

    for t, digit, confirm in [('R', 'THREE', 'RET'), ('S', 'FIVE', 'NUMPAD_ENTER')]:
        before = snapshot(); n = steps()
        yield from key(t, p)
        yield from key(digit, p)
        yield from key('M', p)
        yield from key('Z', p, ctrl=True)
        yield from key('DEL', p)
        check(label + ' ' + t + ' owns keys', op().mode == 'SELECT' and steps() == n and shown() != before)
        yield from key('RIGHTMOUSE', p)
        check(label + ' ' + t + ' cancel', profiles() == before and op().preview is None and steps() == n)
        yield from key(t, p)
        yield from key('X', p)
        a, b = before[0][:2]
        cx, cy = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
        if t == 'R':
            yield from key('MINUS', p)
            yield from key('THREE', p)
            yield from key('ZERO', p)
            yield from shot('profile_rotate.png')
            dx, dy = a[0] - cx, a[1] - cy
            expected = (cx + dx * math.sqrt(3) / 2 + dy / 2, cy - dx / 2 + dy * math.sqrt(3) / 2)
            check(label + ' R ignores X', op().xf['axis'] is None)
        else:
            yield from key('NUMPAD_PERIOD', p)
            yield from key('NUMPAD_5', p)
            expected = (cx + (a[0] - cx) / 2, a[1])
        check(label + ' typed ' + t, near(shown()[0][0], expected), shown()[0][0])
        yield from key(confirm, p)
        yield from history(label + ' ' + t, before, n, sel)


def counts(label, n):
    check(label, [len(p) for p in profiles()] == [n] * (3 if op().is_tube else 1))


def legacy(label):
    yield from click(frame(119, 94))
    p = point(2); old = snapshot()
    yield from down(p)
    q = yield from sample('point drag', p, -15, 5)
    yield from up(q)
    check(label + ' point drag', profiles()[0][2] != old[0][2] and op().sel == [(0, 2)])
    if op().is_tube:
        yield from down(point(2))
        q = point(3)
        yield from move(q)
        yield from up(q)
        check('TUBE drag glues neighbours', profiles()[0][2] == profiles()[0][3])
        yield from down(q, ctrl=True)
        yield from move(p, ctrl=True)
        yield from up(p, ctrl=True)
        check('TUBE Ctrl splits the glued pair', profiles()[0][2] != profiles()[0][3])
        yield from down(point(4))
        q = offset(point(4), 10, -10)
        yield from move(q)
        yield from up(q)
        check('TUBE glued pair moves together', profiles()[0][4] == profiles()[0][5] != old[0][4])
    else:
        yield from down(point(2))
        q = offset(point(3), 4, 0)
        yield from move(q)
        yield from up(q)
        check('PANEL has no drag glue', profiles()[0][2] != profiles()[0][3])

    n = len(profiles()[0])
    p = frame(119, 94)
    yield from key('RIGHTMOUSE', p)
    counts(label + ' RMB adds', n + 1)
    q = point(op().sel[0][1])
    yield from down(q)
    yield from event('LEFTMOUSE', 'RELEASE', q)
    yield from key('LEFTMOUSE', q)                                 # the only deliberate double click
    counts(label + ' double click deletes', n)
    yield from key('RIGHTMOUSE', p)
    before = snapshot(); sel = list(op().sel); step = steps()
    yield from key('X', p)
    counts(label + ' idle X deletes', n)
    yield from history(label + ' delete', before, step, sel, [])


def brushes(label):
    yield from click(point(0))
    p = point(4)
    sel = list(op().sel); before = snapshot(); n = steps()
    settings = editor().BRUSH
    bp = bpy.context.window_manager.hairmesh_brush
    anchor = bp.brush_radius, bp.brush_hardness
    yield from move(p)
    yield from key('M', p)
    check(label + ' Brush circle', op().mode == 'BRUSH' and op().mouse == p)
    yield from shot('profile_brush.png')
    yield from down(p, ctrl=True, shift=True)
    check(label + ' ignore unsupported modifiers', op().stroke is None and op().adjust is None)
    yield from up(p)
    yield from click(p)
    check(label + ' Brush click leaves selection and history', op().sel == sel and steps() == n)
    r = settings['radius']
    yield from key('RIGHT_BRACKET', p)
    check(label + ' bigger', settings['radius'] == round(r * 1.15))
    yield from key('LEFT_BRACKET', p)
    check(label + ' smaller', settings['radius'] == round(round(r * 1.15) * 0.85))
    for what, mods, cancel in [('radius', {'ctrl': True}, 'RIGHTMOUSE'), ('hardness', {'shift': True}, 'ESC')]:
        old = settings[what]
        for keep in (False, True):
            yield from down(p, **mods)
            q = offset(p, 0, 10)
            yield from move(q, **mods)
            dy = (q[1] - p[1]) / op().ui
            expected = round(old + dy) if what == 'radius' else old + dy / 200
            check(label + ' adjust ' + what, op().adjust['m0'] == p and abs(settings[what] - expected) < 1e-6)
            if not keep:
                yield from key(cancel, q)
            yield from up(q)
            check(label + ' ' + what + (' keep' if keep else ' cancel'),
                  op().adjust is None and abs(settings[what] - (expected if keep else old)) < 1e-6)
    check(label + ' independent settings', anchor == (bp.brush_radius, bp.brush_hardness)
          and before == profiles() and steps() == n and op().sel == sel)

    yield from down(p)
    q = offset(p, 15, -5)
    yield from move(q)
    yield from key('M', q)
    yield from key('X', q)
    yield from key('Z', q, ctrl=True)
    check(label + ' stroke owns keys', op().stroke and op().mode == 'BRUSH' and steps() == n and shown() != before)
    yield from key('ESC', q)
    yield from up(q)
    check(label + ' cancel stroke', profiles() == before and steps() == n and op().preview is None)
    yield from down(p)
    yield from move(q)
    yield from move(p)
    yield from up(p)
    check(label + ' return stroke costs no edit', profiles() == before and steps() == n)
    yield from down(p)
    far = offset(p, 45, 0)
    yield from move(offset(p, 0, 3))
    yield from move(far)
    yield from up(far)
    PE = m('core.profedit')
    with ov():
        fx, fy = editor().region_to_frame(op().boxes(bpy.context)[0], *far, op().ui)
    i = PE.nearest(profiles()[0], fx, fy)
    check(label + ' hover follows the stroke', op().hover == ((0, i) if i >= 0 else None), op().hover)
    yield from key('Z', far, ctrl=True)
    yield from redraw()
    check(label + ' stroke undone', profiles() == before and steps() == n)
    yield from down(p)
    q = yield from sample('Brush', p, 14, -9)
    yield from up(q)
    sc = op().ui * m('core.profedit').scale()
    a, b = before[0][4]
    check(label + ' fixed press weights in one frame', near(profiles()[0][4], (a + (q[0] - p[0]) / sc, b + (q[1] - p[1]) / sc))
          and profiles()[1:] == before[1:] and profiles()[0][0] == before[0][0])
    yield from history(label + ' stroke', before, n, sel)

    p = point(4); q = offset(p, 8, -6)
    before = snapshot(); n = steps()
    for cancel in (True, False):
        yield from down(p, shift=True, alt=True)
        dab = deepcopy(shown())
        check(label + ' smooth on press', dab != before and op().sel == sel)
        yield from move(q, shift=True, alt=True)
        check(label + ' smooth on move', shown() != dab and shown()[1:] == before[1:])
        if op().is_tube:
            check('TUBE smooth keeps glued run', shown()[0][4] == shown()[0][5])
        if cancel:
            yield from key('RIGHTMOUSE', q)
        yield from up(q)
        if cancel:
            check(label + ' cancel smoothing', profiles() == before and steps() == n)
    yield from history(label + ' smooth', before, n, sel)
    p = frame(119, 94)
    count = len(profiles()[0])
    yield from key('RIGHTMOUSE', p)
    counts(label + ' Brush RMB', count + 1)
    yield from key('X', p)
    counts(label + ' Brush X', count)
    yield from key('Z', p, ctrl=True)
    counts(label + ' Brush undo', count + 1)
    before = snapshot()
    yield from key('G', p)
    yield from move(offset(p, 12, 0))
    yield from key('ESC', p)
    check(label + ' Esc cancels transform only', op().mode == 'BRUSH' and op().xf is None and profiles() == before)
    yield from key('ESC', p)
    check(label + ' Esc returns to Select', op().mode == 'SELECT')
    yield from key('ESC', p)
    check(label + ' Esc closes', op() is None)
    kept = dict(settings)
    yield from open_editor(label)
    p = frame(119, 94)
    yield from key('M', p)
    check(label + ' settings survive reopen', editor().BRUSH == kept)
    yield from key('M', p)
    check(label + ' M returns to Select', op().mode == 'SELECT')
    yield from down(frame(5, 5))
    yield from move(p)
    yield from key('RET', p)
    yield from up(p)
    check(label + ' Enter ends box and closes', op() is None)
    yield from open_editor(label)
    yield from click(frame(119, -25))
    check(label + ' outside closes', op() is None)


def reset_fixture(tid, original, target='TUBE'):
    if target == 'PANEL':
        with ov():
            bpy.context.scene.hairmesh_profile.mod_preset = 'Circle'
    else:
        root, P = state()
        tb = P.items[tid]
        tb.profs = deepcopy(original)
        tb.profile = tb.profs[0]
        tb.dirty = True
        commit(root, P, items=[tid])
    yield from redraw()


def lost_release(target, tid, original):
    for place, gesture in [('empty', 'box'), ('point', 'drag'), ('outside', None)]:
        label = target + ' lost drag release then ' + place
        yield from reset_fixture(tid, original, target)
        yield from open_editor(target)
        before = snapshot()
        p = point(2)
        q = offset(p, -14, 6)
        r = {'empty': frame(119, 94), 'point': point(6), 'outside': frame(119, -25)}[place]
        # Keep the history list, since the outside press frees the operator.
        edits = op().sel_done
        yield from down(p)
        yield from move(q)
        moved = deepcopy(shown())
        check(label + ' preview', moved != before and not edits and active() == ['drag'])
        yield from event('LEFTMOUSE', 'PRESS', r)
        ok = op() is None if gesture is None else op() is not None and active() == [gesture]
        if ok and place == 'point':
            ok = op().drag[:2] == (0, 6)
        check(label + ' new gesture', ok and len(edits) == 1 and (op() is None or steps() == 1))
        yield from up(r)
        yield from move(q if place == 'point' else p)
        if target == 'TUBE':
            current = state()[1].items[tid].profs
            check(label + ' saved', saved().items[tid].profs == current == moved)
        elif op() is None:
            with ov():
                current = [m('blender.ops_profile').panel_profile(bpy.context)]
        else:
            current = profiles()
        check(label + ' no deletion or stray move', current == moved and len(edits) == 1
              and (op() is None or (not active() and steps() == 1)))
        if op() is not None:
            if active():
                yield from up(r)
            yield from key('RET', r)

    yield from open_editor(target)
    before = snapshot()
    p = point(0)
    yield from down(p)
    yield from event('LEFTMOUSE', 'PRESS', p)
    check(target + ' lost click never pairs', active() == ['drag'] and profiles() == before and steps() == 0)
    yield from up(p)
    yield from key('RET', p)


def centre_scale(target):
    yield from click(point(2))
    yield from click(point(6), shift=True)
    p = frame(119, 94)
    yield from move(p)
    for ctrl in (False, True):
        before = snapshot()
        n = steps()
        label = target + ' S at centre' + (' with Ctrl' if ctrl else '')
        yield from key('S', p)
        if not check(label + ' pivot', op().xf and math.dist(p, op().xf['c']) < 1):
            if op().xf:
                yield from key('ESC', p)
            continue
        yield from key('X', p)
        if ctrl:
            yield from event('LEFT_CTRL', 'PRESS', p, ctrl=True)
            check(label + ' snapped', shown() == before)
            yield from event('LEFT_CTRL', 'RELEASE', p)
        yield from key('RET', p)
        check(label + ' unchanged', profiles() == before and steps() == n and not active())
        if steps() > n:
            yield from key('Z', p, ctrl=True)
            yield from redraw()


def window_events(target):
    yield from centre_scale(target)
    p = point(2)
    before = snapshot()
    yield from key('G', p)
    costs = editor().TIMES
    costs.clear()
    q = offset(p, -12, 4)
    via = yield from special('INBETWEEN_MOUSEMOVE', q)
    check(target + ' G accumulates without preview', not costs and shown() == before and op().xf
          and op().xf['last'] == q and op().xf['virt'] == q, via)
    yield from move(offset(q, -2, 0))
    preview = deepcopy(shown())
    via = yield from special('WINDOW_DEACTIVATE', q)
    check(target + ' G continues', active() == ['xf'] and preview != before and shown() == preview and profiles() == before
          and bool(costs) and op().clicks.last is None, via)
    yield from key('ESC', q)
    check(target + ' G restored', profiles() == before)
    yield from click(p)
    via = yield from special('WINDOW_DEACTIVATE', p)
    check(target + ' deactivate breaks click pair', op().clicks.last is None, via)

    for gesture in ('drag', 'box', 'stroke', 'adjust'):
        label = target + ' deactivate ' + gesture
        p = point(3)
        q = offset(p, -12, 6)
        if gesture == 'box':
            p, q = frame(5, 5), frame(233, 183)
        elif gesture == 'stroke':
            yield from key('M', p)
        mods = {'ctrl': True} if gesture == 'adjust' else {}
        before = snapshot()
        n = steps()
        old = dict(editor().BRUSH)
        yield from down(p, **mods)
        yield from move(q, **mods)
        moved = deepcopy(shown())
        sel = list(op().sel)
        settings = dict(editor().BRUSH)
        edit = gesture in ('drag', 'stroke')
        check(label + ' started', active() == [gesture] and (before != moved) == edit
              and (old != settings) == (gesture == 'adjust')
              and (gesture != 'box' or sel == [(0, i) for i in range(len(before[0]))]))
        via = yield from special('WINDOW_DEACTIVATE', q)
        check(label + ' kept', not active() and steps() == n + int(edit) and profiles() == moved
              and op().sel == sel and editor().BRUSH == settings and op().clicks.last is None
              and op().preview is None, via)
        yield from up(q)
        check(label + ' late release', steps() == n + int(edit) and profiles() == moved)
    yield from key('M', q)
    if target == 'TUBE':
        yield from box(4)
        check('TUBE box selects glued pair', op().sel == [(0, 4), (0, 5)], op().sel)
        p = point(4)
        old = list(profiles()[0][5])
        yield from down(p, ctrl=True)
        q = offset(p, 15, -10)
        yield from move(q, ctrl=True)
        yield from up(q, ctrl=True)
        check('TUBE Ctrl splits box-selected pair', profiles()[0][4] != profiles()[0][5] == old)
    yield from key('RET', q)


def interrupted(target, tid, fixture):
    tube = target == 'TUBE'
    actions = [('replace', 1), ('resize', 0), ('resize', 2), ('remove', None)] if tube else [('replace', 0), ('resize', 0)]
    yield from reset_fixture(tid, fixture, target)
    for j, gesture in enumerate(('xf', 'box', 'stroke', 'adjust', 'drag')):
        for a, (action, k) in enumerate(actions):
            force_draw = (j + a) % 2 == 0
            label = f'{target} {gesture} {action} {k}' + (' redraw' if force_draw else '')
            yield from open_editor(target)
            original = snapshot()
            refs = list(profiles())
            settings = dict(editor().BRUSH)
            p = point(2)
            mods = {'ctrl': True} if gesture == 'adjust' else {}
            if gesture == 'xf':
                # A change in one frame must not strand previews in the others.
                yield from down(frame(5, 5))
                end = frame(233, 183, len(original) - 1)
                yield from move(end)
                yield from up(end)
                yield from key('G', p)
            elif gesture == 'box':
                p = frame(8, 8)
                yield from down(p)
            else:
                if gesture in ('stroke', 'adjust'):
                    yield from key('M', p)
                yield from down(p, **mods)
            q = frame(225, 175) if gesture == 'box' else offset(p, -15, 10)
            yield from move(q, **mods)
            check(label + ' started', active() == [gesture] and refs == original
                  and (shown() != original) == (gesture in ('xf', 'stroke', 'drag'))
                  and (editor().BRUSH != settings) == (gesture == 'adjust'))
            root, P = state()
            tb = P.items[tid]
            expected = deepcopy(original)
            kept = deepcopy(original)
            if action == 'remove':
                P.items.pop(tid)
            elif action == 'resize':
                kept[k].pop()
                refs[k].pop()
                expected = [kept[0]] * len(original)
            else:
                expected[k][2][0] -= 0.35
                if tube:
                    tb.profs[k] = deepcopy(expected[k])
                else:
                    op().panel = deepcopy(expected[k])
            if force_draw:
                yield from redraw()
            yield from move(offset(q, 5, 0))
            check(label + ' abandoned', op() is not None and not active() and op().preview is None
                  and not steps() and (action != 'remove' or not op().sel))
            check(label + ' kept lists unchanged by editor', refs == kept and editor().BRUSH == settings)
            current = tb.profs if tube else [op().panel]
            check(label + ' only external change', current == expected)
            if tube:
                session = m('blender.session')
                if action == 'remove':
                    session.save_project(root, P)
                    check(label + ' saved removal', tid not in saved().items)
                    P.items[tid] = tb
                    check(label + ' reinstated tube', tb.profs == original)
                session.save_project(root, P)
                stored = saved().items.get(tid)
                check(label + ' saved', stored is not None and stored.profs == expected)
            if gesture != 'xf':
                yield from up(q)
            yield from key('RET', q)
            check(label + ' closes', op() is None)
            editor().BRUSH.update(settings)
            yield from reset_fixture(tid, fixture, target)


TRANSFORMS = ('G', 'R', 'S')
EDITS = (*TRANSFORMS, 'drag', 'stroke', 'smooth')


def check_draw(label):
    # The registered draw handler keeps the original draw_px. Trace its projection of
    # the actual point objects, ignoring the grid and any unrelated redraws.
    PE = m('core.profedit')
    project = PE.to_screen
    draw = editor().draw_px.__code__
    work = shown()
    points = {id(q) for pts in work for q in pts}
    seen = set()

    def record(q, *args, **kwargs):
        if id(q) in points and sys._getframe(1).f_code is draw:
            seen.add(id(q))
        return project(q, *args, **kwargs)

    PE.to_screen = record
    try:
        yield from redraw()
    finally:
        PE.to_screen = project
    check(label + ' draw_px projects work', seen == points and work != profiles(), len(seen))


def begin_preview(target, tid, fixture, tool, label, trace=False):
    yield from reset_fixture(tid, fixture, target)
    yield from open_editor(target)
    p = point(2)
    if tool in TRANSFORMS:
        yield from click(p)
        yield from click(point(6), shift=True)
    elif tool in ('stroke', 'smooth'):
        yield from key('M', p)
    mods = {'shift': True, 'alt': True} if tool == 'smooth' else {}
    yield from move(p, **mods)
    original = snapshot()
    tube = target == 'TUBE'
    if tube:
        tb = state()[1].items[tid]
        params, dirty, centre = deepcopy(tb.p), tb.dirty, tb.cl
    gesture = 'xf' if tool in TRANSFORMS else 'stroke' if tool == 'smooth' else tool

    def verify(stage, moved):
        # Inspect the model directly. Calling ownProfs here could repair a broken alias.
        if tube:
            current = state()[1].items[tid]
            intact = (current.profs == original and current.profile is current.profs[0]
                      and current.p == params and current.dirty == dirty and current.cl is centre)
        else:
            intact = [op().panel] == original
        check(label + ' ' + stage, intact and active() == [gesture] and (shown() != original) == moved)

    if tool in TRANSFORMS:
        yield from event(tool, 'PRESS', p)
        verify('press', False)
        yield from event(tool, 'RELEASE', p)
        verify('key up', False)
    else:
        yield from event('LEFTMOUSE', 'PRESS', p, **mods)
        verify('press', tool == 'smooth')
    for dx, dy in ((-12, 6), (-17, 10)):
        q = offset(p, dx, dy)
        yield from move(q, **mods)
        verify(f'move {dx}', True)
    if trace:
        yield from check_draw(label)
        verify('redraw', True)
        if tube:
            check(label + ' surface', bool(op().preview))
    return original, q, gesture


def end_preview(tool, q, esc):
    if esc or tool in TRANSFORMS:
        yield from key('ESC' if esc else 'RET', q)
    if tool not in TRANSFORMS:
        yield from up(q)


def save_and_check(label, tid, expected):
    root, P = state()
    m('blender.session').save_project(root, P)
    check(label + ' stored profiles', saved().items[tid].profs == expected)


def resized(target, tid, fixture):
    tube = target == 'TUBE'
    for tool in EDITS:
        for action in (('pop', 'append', 'pop all') if tube else ('pop', 'append')):
            label = f'R01 {target} {tool} {action}'
            original, q, _ = yield from begin_preview(target, tid, fixture, tool, label, trace=action == 'pop')
            tb = state()[1].items[tid]
            refs = list(tb.profs) if tube else [op().panel]
            expected = deepcopy(original)
            for frames in (refs, expected):
                if action == 'append':
                    frames[0].append([-0.27, -0.81])
                elif action == 'pop all':
                    for pts in frames:
                        pts.pop()
                else:
                    frames[0].pop()
            kept = deepcopy(expected)
            if tube and action != 'pop all':
                expected = [deepcopy(expected[0]) for _ in range(3)]
            yield from redraw(2)
            yield from move(offset(q, 3, 0))
            check(label + ' discarded', not active() and not steps() and op().preview is None)
            check(label + ' original lists', refs == kept)
            check(label + ' only resize remains', (tb.profs if tube else [op().panel]) == expected)
            # The panel profile lives on the Scene. A project save must leave its tube alone.
            save_and_check(label, tid, expected if tube else fixture)
            if tool not in TRANSFORMS:
                yield from up(q)
            yield from key('RET', q)


def concurrent_point(target, tid, fixture):
    tube = target == 'TUBE'
    for tool in EDITS:
        for k in ((2, 0) if tube else (0,)):
            for esc in (True, False):
                label = f'R01 {target} {tool} frame {k} ' + ('Esc' if esc else 'confirm')
                original, q, gesture = yield from begin_preview(target, tid, fixture, tool, label)
                tb = state()[1].items[tid]
                refs = list(tb.profs) if tube else [op().panel]
                expected = deepcopy(original)
                # Point zero is outside the selection and the brush. Mutate it in place.
                expected[k][0][0] += 0.123
                refs[k][0][0] += 0.123
                external = refs[k][0]
                q = offset(q, 2, 1)
                yield from move(q)
                check(label + ' stays active', active() == [gesture] and refs == expected)
                preview = deepcopy(shown())
                check(label + ' independent preview', preview != original and preview[k][0] == original[k][0])
                # Esc closes a point drag with its move. It cancels transforms and strokes.
                keep = not esc or tool == 'drag'
                if keep:
                    preview[k][0] = expected[k][0]
                    expected = preview
                yield from end_preview(tool, q, esc)
                check(label + ' external point kept', refs == expected and refs[k][0] is external)
                if tube:
                    check(label + ' model', tb.profs == expected and tb.profile is tb.profs[0])
                    if keep:
                        check(label + ' committed text', saved().items[tid].profs == expected)
                elif keep:
                    with ov():
                        check(label + ' panel saved', m('blender.ops_profile').panel_profile(bpy.context) == expected[0])
                save_and_check(label, tid, expected if tube else fixture)
                if tool == 'drag' and esc:
                    check(label + ' closes', op() is None)
                else:
                    check(label + ' steps', not active() and steps() == int(keep))
                    yield from key('RET', q)


def conflict(target, tid, fixture):
    """a moved point changed outside in the same list: the confirm keeps the outside edit whole and drops its own"""
    tube = target == 'TUBE'
    for tool in EDITS:
        label = f'R04 {target} {tool}'
        original, q, _ = yield from begin_preview(target, tid, fixture, tool, label)
        tb = state()[1].items[tid]
        refs = list(tb.profs) if tube else [op().panel]
        expected = deepcopy(original)
        for frames in (refs, expected):
            frames[0][2][0] -= 0.123
        yield from end_preview(tool, q, False)
        check(label + ' dropped', refs == expected and not active() and not steps() and op().preview is None)
        save_and_check(label, tid, expected if tube else fixture)
        yield from key('RET', q)


def same_profile(tid, fixture):
    """= Start Profile while G / R / S runs on the Middle frame (another window can press it)"""
    for tool in TRANSFORMS:
        for esc in (False, True):
            label = f'R04 Same Profile {tool} ' + ('Esc' if esc else 'confirm')
            yield from reset_fixture(tid, fixture)
            yield from open_editor('TUBE')
            p = point(2, 1)
            yield from click(p)
            yield from click(point(6, 1), shift=True)
            yield from key(tool, p)
            q = offset(p, -15, 8)
            yield from move(q)
            check(label + ' moves', active() == ['xf'] and shown() != fixture)
            with ov():
                result = bpy.ops.hairmesh.tube_same_profile(k=1)
            expected = [deepcopy(fixture[0]), deepcopy(fixture[0]), deepcopy(fixture[2])]
            yield from key('ESC' if esc else 'RET', q)
            check(label + ' keeps the command', result == {'FINISHED'} and op() is not None and not active() and not steps()
                  and profiles() == expected and saved().items[tid].profs == expected)
            yield from key('RET', q)


def old_radius(tid, fixture):
    """a modifier older than rRef: the edit saves the automatic radius with it"""
    yield from reset_fixture(tid, fixture)
    root, P = state()
    P.items[tid].p.pop('rRef', None)
    commit(root, P, items=[tid])
    yield from open_editor('TUBE')
    p = point(2)
    yield from down(p)
    q = offset(p, -15, 8)
    yield from move(q)
    yield from up(q)
    check('E1 radius saved with the edit', steps() == 1 and saved().items[tid].p.get('rRef')
          and saved().items[tid].p == state()[1].items[tid].p)
    yield from key('RET', q)


def four_frames(tid, fixture):
    """a file with a frame too many: the editor shows three and stays open"""
    yield from reset_fixture(tid, fixture)
    yield from open_editor('TUBE')
    tb = state()[1].items[tid]
    tb.profs.append(deepcopy(tb.profs[0]))
    yield from redraw(2)
    check('R05 three frames drawn', op() is not None and len(shown()) == 3)
    yield from move(frame(0.1, 0.1, 2))
    check('R05 hover', op() is not None and len(shown()) == 3)
    yield from key('RET', frame(0.1, 0.1, 2))


def deferred_radius(tid, fixture):
    deferred = m('blender.deferred')
    for tool in (*TRANSFORMS, 'drag'):
        for ending in (('Esc', 'confirm', 'return then Esc') if tool == 'drag' else ('Esc', 'confirm')):
            label = f'R02 {tool} {ending}'
            esc = ending != 'confirm'
            start = deepcopy(fixture)
            if ending == 'return then Esc':
                start[0][2] = [0.65, 0.0]                          # a point we can return to exactly with Shift
            original, q, gesture = yield from begin_preview('TUBE', tid, start, tool, label)
            preview = deepcopy(shown())
            # The watcher treats LEFTMOUSE PRESS as a slider drag and would wait for
            # our release. Leave a neutral key release as the last non-motion event.
            yield from key('LEFT_SHIFT', q)
            with ov():
                props = bpy.context.window_manager.hairmesh_tube
                radius = 0.125 if props.tube_r0 != 0.125 else 0.25
                props.tube_r0 = radius
            check(label + ' real setter deferred', deferred.pending())
            try:
                yield from wait_settings()                         # bounded to five seconds
            except TimeoutError:
                check(label + ' watcher timed out', False)
                yield from up(q)
                yield from redraw()
            during = saved().items[tid]
            check(label + ' deferred save', not deferred.pending() and during.p['r0'] == radius
                  and during.profs == original)
            if not check(label + ' watcher keeps gesture active', op() is not None and active() == [gesture]):
                if tool == 'drag':
                    yield from up(q)
                if op() is not None:
                    yield from key('RET', q)
                continue
            check(label + ' watcher preserves preview', shown() == preview and profiles() == original)
            edits = op().sel_done
            if ending == 'return then Esc':
                q = frame(*m('core.profedit').to_screen(original[0][2]))
                yield from move(q, shift=True)
                check(label + ' back at press', shown() == profiles() == original)
            yield from end_preview(tool, q, esc)
            keep = tool == 'drag' or not esc
            expected = preview if keep and ending != 'return then Esc' else original
            check(label + ' edit count', len(edits) == int(keep))
            after = saved().items[tid]
            current = state()[1].items[tid]
            check(label + ' final radius and profiles', after.p['r0'] == current.p['r0'] == radius
                  and after.profs == current.profs == expected)
            check(label + ' editor state', op() is None if esc and tool == 'drag' else op() is not None and not active())
            if op() is not None:
                yield from key('RET', q)


def failed_update(tid, fixture):
    class ExpectedFailure(RuntimeError):
        pass

    live = m('blender.live')
    for tool in ('G', 'drag', 'stroke'):
        label = 'D1 ' + tool
        original, q, _ = yield from begin_preview('TUBE', tid, fixture, tool, label)
        preview = deepcopy(shown())
        update, hook = live.update, sys.excepthook
        calls = []

        def fail(*args, **kwargs):
            calls.append(not active() and op().preview is None)
            raise ExpectedFailure(label)

        def intercept(kind, value, tb):
            if not isinstance(value, ExpectedFailure):
                hook(kind, value, tb)

        try:
            sys.excepthook = intercept
            live.update = fail
            yield from end_preview(tool, q, False)
        finally:
            live.update = update
            sys.excepthook = hook
        check(label + ' gesture cleared before update', calls == [True])
        check(label + ' editor closed', op() is None)
        check(label + ' confirmed in memory and text',
              state()[1].items[tid].profs == saved().items[tid].profs == preview != original)


def scaled_editor(tid, fixture):
    yield from reset_fixture(tid, fixture)
    bpy.context.preferences.view.ui_scale = 1.5
    try:
        yield from redraw()
        yield from open_editor('TUBE')
        check('TUBE 150% original fixture', profiles() == fixture and abs(op().ui - 1.5) < 0.01, op().ui)
        # Middle stays visible even when the outer frames reach the region edges.
        a, b = frame(5, 5, 1), frame(233, 183, 1)
        sel = [(1, i) for i in range(len(fixture[1]))]
        yield from down(a)
        yield from move(b)
        yield from shot('profile_box_150.png')
        check('TUBE 150% box', active() == ['box'] and op().sel == sel and not steps(), op().sel)
        yield from up(b)
        p = frame(119, 94, 1)
        sc = op().ui * m('core.profedit').scale()
        yield from move(p)
        yield from key('G', p)
        q = yield from sample('150% G', p, 8, -6)
        dx, dy = (q[0] - p[0]) / sc, (q[1] - p[1]) / sc
        check('TUBE 150% G offset', all(near(v, (x + dx, y + dy)) for v, (x, y) in zip(shown()[1], fixture[1])))
        yield from key('RET', q)
        yield from history('TUBE 150% G', fixture, 0, sel)

        before = snapshot()
        p = point(2, 1)
        yield from move(p)
        yield from key('R', p)
        yield from key('THREE', p)
        yield from key('ZERO', p)
        yield from shot('profile_rotate_150.png')
        check('TUBE 150% rotation', near(shown()[1][2], (dx + 0.76 * math.sqrt(3) / 2, dy + 0.38))
              and shown()[0] == fixture[0] and shown()[2] == fixture[2] and op().preview)
        yield from key('RET', p)
        yield from history('TUBE 150% R', before, 1, sel)

        before = snapshot()
        p = point(2, 1)
        yield from key('M', p)
        yield from down(p)
        q = yield from sample('150% Brush', p, -14, 6)
        yield from shot('profile_brush_150.png')
        yield from up(q)
        x, y = before[1][2]
        check('TUBE 150% brush offset', near(profiles()[1][2], (x + (q[0] - p[0]) / sc, y + (q[1] - p[1]) / sc))
              and profiles()[0] == fixture[0] and profiles()[2] == fixture[2])
        yield from history('TUBE 150% stroke', before, 2, sel)
        yield from key('RET', q)
        check('TUBE 150% closes', op() is None)
    finally:
        bpy.context.preferences.view.ui_scale = 1.0
    yield from redraw()


def test():
    root, P = state()
    edit = m('core.edit'); tube = m('core.tube'); V3 = m('core.vec3').V3
    gid = m('core.groups').createGroup(P, None, 'Profile tools').id
    c = edit.makeCurve(P, gid)
    c.anchors = [edit.newAnchor(P, V3(*q)) for q in ((0.35, 0.1, 0.2), (0.4, 0.6, 0.29), (0.31, 1.3, 0.19))]
    m('core.curves').rebuild_dirty(P)
    circle = tube.builtinProfile('Circle')
    tb = tube.newTube(P, c, circle)
    tb.profs = [[[r * x, r * y] for x, y in circle] for r in (0.64, 0.76, 0.85)]
    tb.profile = tb.profs[0]
    tb.profile[5] = list(tb.profile[4])
    fixture = deepcopy(tb.profs)
    settings = dict(editor().BRUSH)
    tid = tb.id
    commit(root, P, items=[tid])
    yield from redraw()
    for target in ('TUBE', 'PANEL'):
        if target == 'PANEL':
            with ov():
                bpy.context.scene.hairmesh_profile.mod_preset = 'Circle'
            yield from redraw()
        yield from open_editor(target)
        counts(target + ' fixture', 8)
        yield from selection(target)
        yield from transforms(target)
        yield from legacy(target)
        yield from brushes(target)
    for target in ('TUBE', 'PANEL'):
        editor().BRUSH.update(settings)
        yield from lost_release(target, tid, fixture)
        yield from reset_fixture(tid, fixture, target)
        yield from open_editor(target)
        yield from window_events(target)
        editor().BRUSH.update(settings)
        yield from interrupted(target, tid, fixture)
        yield from reset_fixture(tid, fixture)
        yield from resized(target, tid, fixture)
        yield from concurrent_point(target, tid, fixture)
        yield from conflict(target, tid, fixture)
    yield from same_profile(tid, fixture)
    yield from old_radius(tid, fixture)
    yield from four_frames(tid, fixture)
    yield from deferred_radius(tid, fixture)
    yield from failed_update(tid, fixture)
    yield from scaled_editor(tid, fixture)


run(test)
