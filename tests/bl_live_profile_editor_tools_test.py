# SPDX-License-Identifier: GPL-3.0-or-later
"""fork.31: real profile editor gestures in Blender 5.3.0, via tests/run_live.ps1."""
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

from hm_live import check, commit, ev, m, ov, redraw, run, saved, state, view3d, wait, wait_settings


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
    return [name for name in ('drag', 'box', 'xf', 'stroke', 'adjust', 'window_drag') if getattr(op(), name) is not None]


def frame(x, y, k=0):
    return tuple(map(round, editor().frame_to_region(op().win.boxes[k], x, y)))


def point(i, k=0):
    return frame(*m('core.profedit').to_screen(shown()[k][i]), k)


def offset(p, x, y):
    return round(p[0] + x * op().win.s), round(p[1] + y * op().win.s)


def near(p, q):
    return math.dist(p, q) < 1e-7


def event(t, value, p, **mods):
    ev(t, value, *p, **mods)
    yield from wait(1)


def special(t, p):
    try:
        ev(t, 'NOTHING', *p)
    except (TypeError, ValueError, RuntimeError) as exc:
        _, r = view3d()
        e = SimpleNamespace(type=t, value='NOTHING', mouse_x=r.x + p[0], mouse_y=r.y + p[1],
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


def open_editor(target, region=None):
    with ov():
        with bpy.context.temp_override(region=region if region is not None else bpy.context.region):
            result = bpy.ops.hairmesh.profile_editor('INVOKE_DEFAULT', target=target)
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
    sc = op().win.s * m('core.profedit').scale()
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
            dy = (q[1] - p[1]) / (op().win.s if what == 'radius' else op().ui)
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
        fx, fy = editor().region_to_frame(op().win.boxes[0], *far)
    i = PE.nearest(profiles()[0], fx, fy)
    check(label + ' hover follows the stroke', op().hover == ((0, i) if i >= 0 else None), op().hover)
    yield from key('Z', far, ctrl=True)
    yield from redraw()
    check(label + ' stroke undone', profiles() == before and steps() == n)
    yield from down(p)
    q = yield from sample('Brush', p, 14, -9)
    yield from up(q)
    sc = op().win.s * m('core.profedit').scale()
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
    check(label + ' outside stays open', op() is not None and not active() and not steps())
    yield from click(mid(op().win.close))
    check(label + ' close button', op() is None)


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
    for place, gesture in [('empty', 'box'), ('point', 'drag'), ('outside', 'box')]:
        label = target + ' lost drag release then ' + place
        yield from reset_fixture(tid, original, target)
        yield from open_editor(target)
        before = snapshot()
        p = point(2)
        q = offset(p, -14, 6)
        r = {'empty': frame(119, 94), 'point': point(6), 'outside': frame(119, -25)}[place]
        edits = op().sel_done
        yield from down(p)
        yield from move(q)
        moved = deepcopy(shown())
        check(label + ' preview', moved != before and not edits and active() == ['drag'])
        yield from event('LEFTMOUSE', 'PRESS', r)
        ok = op() is not None and active() == [gesture]
        if ok and place == 'point':
            ok = op().drag[:2] == (0, 6)
        check(label + ' new gesture', ok and len(edits) == 1 and steps() == 1)
        yield from up(r)
        yield from move(q if place == 'point' else p)
        if target == 'TUBE':
            current = state()[1].items[tid].profs
            check(label + ' saved', saved().items[tid].profs == current == moved)
        else:
            current = profiles()
        check(label + ' no deletion or stray move', current == moved and len(edits) == 1
              and op() is not None and not active() and steps() == 1)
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
    original_scale = bpy.context.preferences.view.ui_scale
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
        sc = op().win.s * m('core.profedit').scale()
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
        bpy.context.preferences.view.ui_scale = original_scale
    yield from redraw()


def suite():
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
    yield from scaled_editor(tid, fixture)
    editor().BRUSH.update(settings)
    yield from window_suite(tid, fixture)
    yield from reset_fixture(tid, fixture)
    yield from failed_update(tid, fixture)                          # last: its error pop-ups cover the screenshots


# ---- fork.31: the window and the viewport it belongs to ----

def mid(rect):
    x, y, u, v = rect
    return round((x + u) / 2), round((y + v) / 2)


def sidebar():
    return next(r for r in view3d()[0].regions if r.type == 'UI')


def side_point():
    r = sidebar()
    _, view = view3d()
    return r.x + r.width // 2 - view.x, r.y + r.height // 2 - view.y


def inside(label):
    w = op().win
    l, b, r, t = w.free
    x, y, u, v = w.rect
    check(label + ' fits', l <= x < u <= r and b <= y < v <= t
          and all(min(a - l, h - height - b, r - a - width, t - h) >= -1e-6
                  for a, h, width, height in w.boxes), (w.free, w.rect))


def unchanged():
    root, P = state()
    text = bpy.data.texts[root['hairmesh_text']].as_string()
    model = P.items[op().tube_id].profs if op().is_tube else op().panel
    return deepcopy((model, text, op().sel, steps(), op().undone, op().future, op().sel_done, op().sel_undone))


def modal_press(t, p, **mods):
    # Inspect PASS_THROUGH directly so Blender doesn't zoom the test view or open the pie.
    with ov():
        r = bpy.context.region
        e = dict(type=t, value='PRESS', mouse_x=r.x + p[0], mouse_y=r.y + p[1],
                 shift=False, ctrl=False, alt=False, oskey=False, is_repeat=False)
        e.update(mods)
        return op().modal(bpy.context, SimpleNamespace(**e))


def outside_clicks(target):
    yield from click(point(2))
    w = op().win
    x, top, width, h = w.boxes[0]
    places = {'outside': (round(x + width / 2), round(w.rect[3] + 12)),
              'row': (round(x + 5), round(top + 5)), 'sidebar': side_point()}
    if op().is_tube:
        places['gap'] = (round((x + width + w.boxes[1][0]) / 2), round(top - h / 2))
    before = unchanged()
    for name, p in places.items():
        for t in ('LEFTMOUSE', 'RIGHTMOUSE'):
            yield from key(t, p)
            check(f'{target} {name} {t}', op() is not None and unchanged() == before and not active()
                  and op().clicks.last is None)
    check(target + ' sidebar notice', op().warned)
    p = places['outside']
    check(target + ' pass pie and wheel', modal_press('RIGHTMOUSE', p, shift=True) == {'PASS_THROUGH'}
          and modal_press('WHEELUPMOUSE', p, ctrl=True) == {'PASS_THROUGH'}
          and modal_press('WHEELDOWNMOUSE', point(2)) == {'PASS_THROUGH'})
    for q in (point(2), p, point(2)):
        yield from key('LEFTMOUSE', q)
    check(target + ' outside breaks double click', unchanged() == before and op().sel == [(0, 2)])
    # Start above the top edge, enclosing just the rightmost point.
    a, b = (point(2)[0] - 8, round(w.rect[3] + 8)), offset(point(2), 12, -8)
    yield from click(point(0))
    for mods, picked in (({'shift': True}, [(0, 0), (0, 2)]), ({'ctrl': True}, [(0, 0)]), ({}, [(0, 2)])):
        for cancel in (True, False):
            old = list(op().sel)
            yield from down(a, **mods)
            yield from move(b)
            check(target + ' outside box preview', active() == ['box'] and op().sel == picked, op().sel)
            if cancel:
                yield from key('ESC', b)
            yield from up(b)
            check(target + ' outside box release', op().sel == (old if cancel else picked) and not steps())


def move_tests(target):
    prefs = m('blender.prefs')
    before = unchanged()
    yield from click(mid(op().win.move), ctrl=True)
    check(target + ' Move click stays automatic', prefs.profile_window() == editor().PE.AUTO_WINDOW)
    for end in ('ESC', 'RIGHTMOUSE', 'RELEASE', 'WINDOW_DEACTIVATE', 'PRESS'):
        old = prefs.profile_window()
        start = op().win.rect
        a = mid(op().win.move)
        b = (a[0] - 25, round(op().win.free[3]) - 1) if end == 'RELEASE' else (a[0] - 15, a[1] + (45 if old[2] < 0.5 else -55))
        yield from down(a, shift=True)
        yield from move(b)
        inside(target + ' moving')
        dest = op().win.rect
        check(target + ' temporary Move ' + end, active() == ['window_drag'] and dest != start and prefs.profile_window() == old)
        check(target + ' Move passes wheel', modal_press('WHEELUPMOUSE', mid(dest), ctrl=True) == {'PASS_THROUGH'})
        if end in ('ESC', 'RIGHTMOUSE'):
            yield from key(end, b)
            yield from special('WINDOW_DEACTIVATE', b)
            check(target + ' Move cancel ' + end, prefs.profile_window() == old and op().win.rect == start)
        else:
            if end == 'WINDOW_DEACTIVATE':
                yield from special(end, b)
            else:
                yield from event('LEFTMOUSE', end, b)
            check(target + ' Move confirm ' + end, math.dist(op().win.rect, dest) < 0.01 and prefs.profile_window() != old)
        yield from up(b)
        check(target + ' late release ' + end, not active() and unchanged() == before and op().clicks.last is None)
        if end == 'RELEASE':
            yield from shot('profile_window_top.png')
    yield from key('HOME', a)
    check(target + ' Home after Move', op().settings == editor().PE.AUTO_WINDOW and unchanged() == before)


def size_tests(target):
    prefs = m('blender.prefs')
    before = unchanged()
    w = op().win
    x, top, width, height = w.boxes[0]
    places = [(round(x + 6), round(top + 6))]
    if op().is_tube:
        places.append((round((x + width + w.boxes[1][0]) / 2), round(top - height / 2)))
    for p in places:
        yield from event('WHEELUPMOUSE', 'PRESS', p, ctrl=True)
        check(target + ' zoom from row or gap', op().win.s > w.s and unchanged() == before)
        yield from key('HOME', p)
    for t, attr, back in [('WHEELUPMOUSE', 's_max', 'WHEELDOWNMOUSE'), ('WHEELDOWNMOUSE', 's_min', 'WHEELUPMOUSE')]:
        for _ in range(65):
            win = op().win
            check_limit = getattr(win, attr)
            if math.isclose(win.s, check_limit, rel_tol=1e-6):
                break
            if modal_press(t, mid(win.rect), ctrl=True) != {'RUNNING_MODAL'}:
                break
        inside(target + ' ' + attr)
        old = prefs.profile_window()
        check(target + ' wheel limit ' + attr, math.isclose(op().win.s, check_limit, rel_tol=1e-6)
              and modal_press(t, mid(op().win.rect), ctrl=True) == {'RUNNING_MODAL'} and prefs.profile_window() == old)
        if attr == 's_max':
            w = op().win
            a = mid(w.move)
            b = (a[0] - 42, a[1] - 30) if target == 'TUBE' else (a[0] + 42, a[1] + 30)
            yield from down(a)
            yield from move(b)
            yield from up(b)
            full = 0 if abs(w.rect[2] - w.rect[0] - (w.free[2] - w.free[0])) < 0.001 else 1
            check(target + ' full axis stays automatic', op().win.uv[full] == -1 and op().win.uv[1 - full] >= 0)
        old_s = op().win.s
        yield from event(back, 'PRESS', mid(op().win.rect), ctrl=True)
        check(target + ' reverse at ' + attr, abs(op().win.s - old_s) > 1e-5 and unchanged() == before)
    yield from key('HOME', mid(op().win.rect))
    check(target + ' reset size', prefs.profile_window() == editor().PE.AUTO_WINDOW and unchanged() == before)
    yield from click(frame(119, 94))
    # A horizontal offset from the window centre larger than PICK_PX / 0.1 makes the old point miss.
    p = point(6) if op().is_tube else point(4)
    yield from move(p)
    check(target + ' hover before resize', op().hover == (0, 6 if op().is_tube else 4))
    old = unchanged()
    yield from event('WHEELUPMOUSE', 'PRESS', p, ctrl=True)
    yield from key('X', p)
    check(target + ' stationary X after size', op().hover is None and unchanged() == old)
    a = mid(op().win.move)
    yield from down(a)
    yield from move((a[0] - 35, a[1] + 35))
    yield from up((a[0] - 35, a[1] + 35))
    kept = prefs.profile_window()
    yield from click(mid(op().win.close), shift=True)
    check(target + ' × Select', op() is None)
    yield from open_editor(target)
    check(target + ' reopen', op().settings == kept and kept[0] > 1 and kept[2] >= 0 and not steps())
    inside(target + ' reopened')


def scaled_gestures(target):
    PE = editor().PE
    p = point(2)
    q = offset(p, -14, 5)
    yield from down(p)
    yield from move(q)
    yield from up(q)
    expected = PE.to_profile(*PE.region_to_frame(op().win.boxes[0], *q))
    check(target + ' scaled drag', near(profiles()[0][2], expected) and steps() == 1)
    yield from key('G', q)
    r = offset(q, -7, 4)
    yield from move(r)
    scale = op().win.s * PE.scale()
    expected = tuple(v + (b - a) / scale for v, a, b in zip(expected, q, r))
    yield from key('RET', r)
    check(target + ' scaled G', near(profiles()[0][2], expected) and steps() == 2)
    yield from key('M', r)
    yield from down(r)
    yield from move(q)
    yield from up(q)
    expected = tuple(v + (b - a) / scale for v, a, b in zip(expected, r, q))
    check(target + ' scaled brush', near(profiles()[0][2], expected) and steps() == 3)
    after = snapshot()
    yield from key('Z', q, ctrl=True)
    yield from redraw()
    before = unchanged()
    a = mid(op().win.move)
    yield from down(a)
    yield from move((a[0] - 25, a[1] + 28))
    yield from up((a[0] - 25, a[1] + 28))
    yield from key('HOME', q)
    yield from event('WHEELDOWNMOUSE', 'PRESS', mid(op().win.rect), ctrl=True)
    check(target + ' window after undo', unchanged() == before and steps() == 2 and op().settings[0] < 1)
    yield from key('Z', q, ctrl=True, shift=True)
    yield from redraw()
    check(target + ' redo after window changes', profiles() == after and steps() == 3)
    yield from key('HOME', q)
    yield from click(mid(op().win.close), ctrl=True)
    check(target + ' × Brush', op() is None)


def brush_outside(target):
    PE, BR = editor().PE, editor().BR
    brush = editor().BRUSH
    brush.update(radius=64, hardness=0.3)
    w = op().win
    far = (mid(w.rect)[0], round(w.free[3] - 45 * op().ui))
    yield from key('M', far)
    check(target + ' out of reach', PE.nearest_frame(w.boxes, *far, 64 * w.s) is None)
    before = unchanged()
    yield from down(far)
    yield from move((far[0] + 10, far[1]))
    yield from up(far)
    check(target + ' distant brush', not active() and unchanged() == before)
    for what, mods, factor in [('radius', dict(ctrl=True), w.s), ('hardness', dict(shift=True), op().ui)]:
        old = brush[what]
        q = (far[0], far[1] + 16)
        yield from down(far, **mods)
        yield from move(q, **mods)
        expected = round(old + 16 / factor) if what == 'radius' else old + 16 / (factor * 200)
        check(target + ' distant ' + what, active() == ['adjust'] and math.isclose(brush[what], expected))
        yield from up(q, **mods)
        check(target + ' no edit for ' + what, unchanged() == before)
    brush.update(radius=64, hardness=0.3)
    # A touching corner with no weighted point cannot borrow one from another frame.
    brush['radius'] = 12
    p = frame(3, -3)
    yield from down(p)
    check(target + ' touches only corner', not active())
    yield from move(offset(p, 17, -10))
    yield from up(p)
    check(target + ' untouched points cost no edit', unchanged() == before)
    brush['radius'] = 64
    a = frame(119, -5)
    b = offset(a, 9, -5)
    yield from move(a)
    with ov():
        op()._header(bpy.context)                                   # the radius was set here, not by a key
    yield from shot('profile_window_brush.png')
    fx, fy = PE.region_to_frame(w.boxes[0], *a)
    check(target + ' brush starts above frame', fy < 0 and PE.nearest_frame(w.boxes, *a) is None)
    for smooth in (False, True):
        mods = dict(shift=True, alt=True) if smooth else {}
        old = snapshot()
        expected = deepcopy(old)
        n = steps()
        if smooth:
            PE.brush_smooth(expected[0], fx, fy, 64, 0.3, BR.FIRST_DAB, op().is_tube)
            PE.brush_smooth(expected[0], *PE.region_to_frame(w.boxes[0], *b), 64, 0.3,
                            BR.dabAmount(math.dist(a, b) / w.s), op().is_tube)
        else:
            weights = PE.brush_weights(old[0], fx, fy, 64, 0.3)
            dx, dy = ((y - x) / (w.s * PE.scale()) for x, y in zip(a, b))
            PE.brush_move(expected[0], old[0], weights, dx, dy, op().is_tube)
        yield from down(a, **mods)
        yield from move(b, **mods)
        check(target + ' outside stroke preview', active() == ['stroke'] and shown() == expected != old and profiles() == old)
        yield from up(side_point(), **mods)
        check(target + ' sidebar release ' + ('smooth' if smooth else 'push'),
              not active() and profiles() == expected and steps() == n + 1)
    yield from key('RET', b)


def confirm_over_controls(target):
    yield from click(point(2))
    yield from click(point(3), shift=True)
    for tool, p in zip(TRANSFORMS, (mid(op().win.close), mid(op().win.move), side_point())):
        a = point(2)
        before = snapshot()
        n = steps()
        yield from key(tool, a)
        for digit in {'G': ('MINUS', 'PERIOD', 'FIVE'), 'R': ('FIVE',), 'S': ('PERIOD', 'FIVE')}[tool]:
            yield from key(digit, a)
        work = deepcopy(shown())
        yield from event('LEFTMOUSE', 'PRESS', p)
        yield from up(p)
        check(target + ' ' + tool + ' confirms only', op() is not None and not active() and profiles() == work != before
              and steps() == n + 1 and not op().warned)
    yield from key('RET', p)


def resize_during_edit(tid):
    yield from click(point(2))
    yield from click(point(3), shift=True)
    for tool in (*TRANSFORMS, 'box', 'drag', 'stroke', 'adjust'):
        a = frame(5, 5) if tool == 'box' else point(1 if tool == 'drag' else 2)   # (the drag starts on an unselected point)
        b = frame(233, 183) if tool == 'box' else offset(a, -18, 10)
        if tool == 'stroke':
            yield from key('M', a)
        before = unchanged()
        old = dict(editor().BRUSH)
        if tool in TRANSFORMS:
            yield from key(tool, a)
        else:
            yield from down(a, ctrl=tool == 'adjust')
        yield from move(b)
        check(tool + ' active before resize', active() == ['xf' if tool in TRANSFORMS else tool])
        if tool == 'drag':
            check('the press selected the dragged point', op().sel == [(0, 1)] and before[2] != op().sel)
        region = view3d()[1]
        width = region.width
        space = view3d()[0].spaces.active
        space.show_region_ui = not space.show_region_ui
        yield from redraw(10)
        yield from move(b)
        check(tool + ' region resized', view3d()[1].width != width)
        check(tool + ' resize drops preview', not active() and op().preview is None and unchanged() == before
              and editor().BRUSH == old and state()[1].items[tid].profs == saved().items[tid].profs)
        if tool not in TRANSFORMS:
            yield from up(b)
    yield from key('RET', b)


def trace_regions(label, regions):
    E = editor()
    project, predicate = E.PE.to_screen, E.draws_in
    draw = E.draw_px.__code__
    expected = op().region_ptr
    tested, projected = set(), set()

    def record(op, region):
        if sys._getframe(1).f_code is draw:
            tested.add(region.as_pointer())
        return predicate(op, region)

    def project_in(q, *args, **kw):
        if sys._getframe(1).f_code is draw:
            projected.add(bpy.context.region.as_pointer())
        return project(q, *args, **kw)

    check(label + ' region condition', [r.as_pointer() for r in regions if predicate(op(), r)] == [expected])
    E.draws_in, E.PE.to_screen = record, project_in
    try:
        for a in bpy.context.window_manager.windows[0].screen.areas:
            if a.type == 'VIEW_3D':
                a.tag_redraw()
        yield from redraw()
    finally:
        E.draws_in, E.PE.to_screen = predicate, project
    check(label + ' actual draw callbacks', tested.issuperset(r.as_pointer() for r in regions)
          and projected == {expected}, (tested, projected))


def multiple_views(tid):
    area, region = view3d()
    other = next(a for a in bpy.context.window_manager.windows[0].screen.areas if a.type == 'PROPERTIES')
    old = other.type
    try:
        other.type = 'VIEW_3D'
        yield from redraw()
        yield from open_editor('TUBE', region)
        yield from trace_regions('two views', [region, next(r for r in other.regions if r.type == 'WINDOW')])
        yield from key('RET', point(2))
    finally:
        other.type = old
    with ov():
        bpy.ops.screen.region_quadview()
    try:
        yield from redraw(10)
        quads = [r for r in area.regions if r.type == 'WINDOW']
        second = quads[1]
        yield from open_editor('TUBE', second)
        check('second quarter', len(quads) == 4 and op().region_ptr == second.as_pointer())
        yield from trace_regions('quad view', quads)
        x, y = point(2, 1)
        a = (second.x - quads[0].x + x, second.y - quads[0].y + y)
        yield from click(a)
        check('second quarter selects', op().sel == [(1, 2)] and op().mouse == (x, y))
        yield from down(a)
        yield from move((a[0] - 18, a[1] + 7))
        check('quarter drag preview', active() == ['drag'] and shown() != profiles())
        before = unchanged()
    finally:
        with ov():
            bpy.ops.screen.region_quadview()
    yield from redraw()
    yield from move((150, 150))
    check('lost quarter ends editor', op() is None and saved().items[tid].profs == state()[1].items[tid].profs == before[0])
    yield from up((150, 150))


def overlap_pref():
    prefs = bpy.context.preferences
    return next(p for p in (prefs.system, prefs.view) if hasattr(p, 'use_region_overlap'))


def flip_sidebar():
    with ov():
        with bpy.context.temp_override(region=sidebar()):
            result = bpy.ops.screen.region_flip()
    check('flip sidebar', result == {'FINISHED'})
    yield from redraw(10)


def sidebar_tests(tid, fixture):
    E = editor()
    space = view3d()[0].spaces.active
    space.show_region_ui = True
    yield from redraw(10)
    for overlap in (True, False):
        overlap_pref().use_region_overlap = overlap
        yield from redraw(10)
        first = sidebar().x
        try:
            for flip in (False, True):
                if flip:
                    yield from flip_sidebar()
                    check('sidebar changed sides', sidebar().x != first)
                yield from reset_fixture(tid, fixture)
                yield from open_editor('TUBE', sidebar())
                view = view3d()[1]
                label = f'UI overlap {overlap} flip {flip}'
                check(label + ' bound to WINDOW', op().region_ptr == view.as_pointer())
                inside(label)
                left, _, right, _ = op().win.rect
                side = sidebar()
                check(label + ' clear of UI', side.width > 1 and
                      (right + view.x <= side.x or left + view.x >= side.x + side.width))
                check(label + ' actual overlap', (min(view.x + view.width, side.x + side.width) >
                      max(view.x, side.x)) == overlap)
                if overlap and not flip:
                    yield from shot('profile_window.png')
                    with ov():
                        result = bpy.ops.hairmesh.profile_editor('INVOKE_DEFAULT', target='PANEL')
                    check('second launch rejected', result == {'CANCELLED'} and op().is_tube)
                p = point(2, 1)
                yield from down(p)
                check(label + ' selects drawn point', op().sel == [(1, 2)] and op().mouse == p)
                q = offset(p, -18, 9)
                yield from move(q)
                yield from up(q)
                expected = E.PE.to_profile(*E.region_to_frame(op().win.boxes[1], *q))
                check(label + ' drags drawn point', steps() == 1 and near(profiles()[1][2], expected)
                      and saved().items[tid].profs == profiles())
                yield from key('RET', q)
        finally:
            if sidebar().x != first:
                yield from flip_sidebar()


def remembered_size(tid, fixture):
    prefs = m('blender.prefs')
    yield from reset_fixture(tid, fixture, 'PANEL')
    yield from open_editor('PANEL')
    for _ in range(7):
        yield from event('WHEELUPMOUSE', 'PRESS', mid(op().win.rect), ctrl=True)
    settings = prefs.profile_window()
    size = op().win.s
    check('PANEL enlarged', settings[0] > 1.2 and not steps())
    yield from key('RET', mid(op().win.rect))
    yield from open_editor('TUBE')
    large = op().win
    check('TUBE clamps without writing', large.s == large.s_max and prefs.profile_window() == settings)
    for visible in (True, False):
        view3d()[0].spaces.active.show_region_ui = visible
        yield from redraw(10)
        yield from move((150, 150))
        inside('smaller view' if visible else 'restored view')
        check('view change preserves size', prefs.profile_window() == settings
              and (op().win.s < large.s if visible else op().win.s == large.s))
    yield from key('RET', mid(op().win.rect))
    with ov():
        bpy.ops.ed.undo_push(message='Before window check')
        bpy.context.scene['hm_window_check'] = True
        bpy.ops.ed.undo_push(message='Window check')
    yield from open_editor('PANEL')
    check('PANEL restores size', op().win.s == size and prefs.profile_window() == settings)
    yield from key('HOME', mid(op().win.rect))
    a = mid(op().win.move)
    yield from down(a)
    yield from move((a[0], a[1] + 30))
    with ov():
        close_state = op().panel_state(bpy.context)
    check('PANEL window only', close_state == op().opened and not steps())
    yield from key('RET', a)
    yield from up(a)
    check('Enter confirms Move and closes', op() is None and prefs.profile_window()[2] >= 0)
    with ov():
        bpy.ops.ed.undo()
    yield from redraw(10)
    check('PANEL close added no undo step', 'hm_window_check' not in bpy.context.scene)
    prefs.save_profile_window(editor().PE.AUTO_WINDOW)


def invisible(tid):
    E = editor()
    for t in ('LEFTMOUSE', 'RIGHTMOUSE'):
        yield from open_editor('TUBE')
        root, P = state()
        tb = P.items.pop(tid)
        try:
            yield from redraw()
            yield from key(t, side_point())
            check(t + ' missing modifier closes', op() is None)
        finally:
            P.items[tid] = tb
        free = E._free
        try:
            E._free = lambda area, view: (0, 0, 80, 50)
            yield from open_editor('TUBE')
            check('tiny layout hidden', op().win is None and modal_press('RIGHTMOUSE', side_point(), shift=True) == {'PASS_THROUGH'})
            yield from key(t, side_point())
            check(t + ' tiny layout closes', op() is None)
        finally:
            E._free = free


class HAIRMESH_PT_profile_popup_test(bpy.types.Panel):
    bl_label = 'Profile popup test'
    bl_space_type = 'TOPBAR'
    bl_region_type = 'HEADER'
    region = None

    def draw(self, context):
        type(self).region = context.region_popup
        self.layout.scale_y = 4
        self.layout.operator('hairmesh.profile_editor', text='Edit').target = 'TUBE'


def popup_button(tid, fixture):
    # The button of a keep_open pop-up, as in the D: it closes and leaves the frames to the editor.
    yield from reset_fixture(tid, fixture)
    P = HAIRMESH_PT_profile_popup_test
    bpy.utils.register_class(P)
    rect = m('blender.brush').popup_rect
    try:
        yield from move((500, 400))
        with ov():
            bpy.ops.wm.call_panel('INVOKE_DEFAULT', name=P.__name__, keep_open=True)
        yield from redraw(10)
        r = rect(bpy.context, P.region)
        view = view3d()[1]
        check('the pop-up is open', r is not None, r)
        p = round(r[0] + r[2] / 2 - view.x), round(r[1] + r[3] / 2 - view.y)
        yield from move(p)
        yield from key('LEFTMOUSE', p)
        yield from redraw(10)
        check('its button opens the editor and the pop-up closes', op() is not None and rect(bpy.context, P.region) is None)
        yield from click(point(2, 1))
        check('the first click in a frame selects', op() is not None and op().sel == [(1, 2)], op() and op().sel)
        yield from key('RET', p)
        yield from open_editor('TUBE')
        check('opens again', op() is not None)
        yield from key('RET', p)
    finally:
        bpy.utils.unregister_class(P)


def uneven_profiles(tid, fixture):
    # A script left the three lists uneven: boxes and radius drags work and leave the lists as they are.
    for brush in (False, True):
        yield from reset_fixture(tid, fixture)
        yield from open_editor('TUBE')
        if brush:
            yield from key('M', (150, 150))
        tb = state()[1].items[tid]
        tb.profs[2].pop()
        raw, copies, steps = list(tb.profs), deepcopy(tb.profs), op().steps
        b = op().win.rect
        p = round(b[0]) - 12, round(b[3]) + 40
        yield from down(p, ctrl=brush)
        yield from move((p[0] + 60, p[1] + 30))
        check('uneven profiles: the ' + ('radius drag' if brush else 'box') + ' starts at once', bool(op().adjust if brush else op().box and op().box['active']))
        yield from key('ESC', p)
        yield from up(p)
        yield from click(p)
        check('uneven profiles untouched', all(a is b for a, b in zip(tb.profs, raw)) and tb.profs == copies and op().steps == steps)
        yield from key('RET', p)
    yield from reset_fixture(tid, fixture)


def held_delete(tid, fixture):
    # X held down: the selected point goes, the repeats must not delete the one under the pointer.
    for target in ('TUBE', 'PANEL'):
        yield from reset_fixture(tid, fixture, target)
        yield from open_editor(target)
        yield from click(point(1))
        p = point(4)
        yield from move(p)
        n = len(shown()[0])
        modal_press('X', p)
        yield from move(p)
        for _ in range(3):
            modal_press('X', point(3), is_repeat=True)
        check(target + ' held X deletes once', [len(q) for q in shown()] == [n - 1] * len(shown()) and len(op().sel_done) == 1, [len(q) for q in shown()])
        yield from key('RET', p)
    yield from reset_fixture(tid, fixture)


def lost_panel_view(tid, fixture):
    # The view goes while the panel's profile is edited: the confirmed edit stays with one undo step, the open drag is dropped.
    yield from reset_fixture(tid, fixture, 'PANEL')
    area = view3d()[0]
    with ov():
        bpy.ops.screen.region_quadview()
    try:
        yield from redraw(10)
        quads = [r for r in area.regions if r.type == 'WINDOW']
        yield from open_editor('PANEL', quads[1])
        def at(i, dx=0, dy=0):
            x, y = point(i)
            return quads[1].x - quads[0].x + x + dx, quads[1].y - quads[0].y + y + dy
        a, b = at(2), at(2, -14, 8)
        yield from down(a); yield from move(b); yield from up(b)
        o, kept = op(), deepcopy(op().panel)
        check('panel edit before the view goes', len(o.past) == 1)
        a = at(5)
        yield from down(a); yield from move((a[0] + 15, a[1] + 6))
        check('panel drag while the view goes', active() == ['drag'])
    finally:
        with ov():
            bpy.ops.screen.region_quadview()
    yield from redraw()
    yield from move((150, 150))
    stored = lambda: __import__('json').loads(bpy.context.scene.hairmesh_profile.get('edited') or 'null')
    check('lost view ends the panel editor with the confirmed edit', op() is None and stored() == kept)
    yield from up((150, 150))
    with ov():
        bpy.ops.ed.undo()
    yield from redraw()
    check('one undo step takes the panel edit back', stored() != kept, stored())
    with ov():
        bpy.ops.ed.redo()
    yield from redraw()
    check('redo brings it back', stored() == kept)
    yield from reset_fixture(tid, fixture)


def other_project(tid, fixture):
    # Another project made active (a second window) can hold a modifier with the same id: it is not the one edited.
    yield from reset_fixture(tid, fixture)
    yield from open_editor('TUBE')
    before = deepcopy(profiles())
    p = point(2)
    name = op().root_name
    op().root_name = 'another project'
    yield from key('X', p)
    check('another active project is not edited', op() is not None and op().shown() == [] and state()[1].items[tid].profs == before)
    op().root_name = name
    yield from key('RET', (150, 150))


def line_width_tests():
    view = bpy.context.preferences.view
    old = view.ui_line_width
    yield from open_editor('TUBE')
    scales = []
    try:
        for width in ('THIN', 'THICK'):
            view.ui_line_width = width
            yield from redraw(10)
            yield from move((150, 150))
            scales.append(editor().pick.line_scale(bpy.context))
            yield from trace_regions(width, [view3d()[1]])
            yield from click(point(2))
            check(width + ' point pick', op().sel == [(0, 2)] and not steps())
        check('Line Width changes thickness', scales[0] < scales[1], scales)
    finally:
        view.ui_line_width = old
    yield from key('RET', (150, 150))


def window_suite(tid, fixture):
    yield from sidebar_tests(tid, fixture)
    overlap_pref().use_region_overlap = True
    for target in ('TUBE', 'PANEL'):
        view3d()[0].spaces.active.show_region_ui = True
        yield from reset_fixture(tid, fixture, target)
        yield from open_editor(target)
        yield from outside_clicks(target)
        yield from move_tests(target)
        yield from key('RET', (150, 150))
        view3d()[0].spaces.active.show_region_ui = False
        yield from redraw(10)
        yield from open_editor(target)
        yield from size_tests(target)
        editor().BRUSH.update(radius=40, hardness=0.3)
        yield from scaled_gestures(target)
        view3d()[0].spaces.active.show_region_ui = True
        yield from reset_fixture(tid, fixture, target)
        yield from open_editor(target)
        yield from brush_outside(target)
        yield from reset_fixture(tid, fixture, target)
        yield from open_editor(target)
        yield from confirm_over_controls(target)
    yield from reset_fixture(tid, fixture)
    yield from invisible(tid)
    overlap_pref().use_region_overlap = False
    view3d()[0].spaces.active.show_region_ui = False
    yield from redraw(10)
    yield from open_editor('TUBE')
    yield from resize_during_edit(tid)
    view3d()[0].spaces.active.show_region_ui = False
    yield from redraw(10)
    yield from remembered_size(tid, fixture)
    yield from reset_fixture(tid, fixture)
    yield from line_width_tests()
    yield from popup_button(tid, fixture)
    yield from uneven_profiles(tid, fixture)
    yield from held_delete(tid, fixture)
    yield from other_project(tid, fixture)
    yield from lost_panel_view(tid, fixture)
    yield from multiple_views(tid)


def test():
    prefs = m('blender.prefs')
    view = bpy.context.preferences.view
    scale, width = view.ui_scale, view.ui_line_width
    overlap = overlap_pref().use_region_overlap
    visible = view3d()[0].spaces.active.show_region_ui
    window, brush = prefs.profile_window(), dict(editor().BRUSH)
    dirty = bpy.context.preferences.is_dirty
    try:
        if os.environ.get('HM_UI_SCALE'):
            view.ui_scale = float(os.environ['HM_UI_SCALE'])
        # The suite's isolated preferences are already dirty: start clean, or the check proves nothing.
        prefs.save_profile_window((1.25, -1.0, -1.0))
        bpy.context.preferences.is_dirty = False
        prefs.save_profile_window((1.25, -1.0, -1.0))
        check('unchanged window leaves the preferences clean', not bpy.context.preferences.is_dirty)
        prefs.save_profile_window(editor().PE.AUTO_WINDOW)
        check('window preferences changed', bpy.context.preferences.is_dirty and prefs.profile_window() == editor().PE.AUTO_WINDOW)
        yield from redraw(10)
        yield from suite()
    finally:
        prefs.save_profile_window(window)
        editor().BRUSH.update(brush)
        view.ui_scale, view.ui_line_width = scale, width
        overlap_pref().use_region_overlap = overlap
        view3d()[0].spaces.active.show_region_ui = visible
        bpy.context.preferences.is_dirty = dirty


run(test)
