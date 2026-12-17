# SPDX-License-Identifier: GPL-3.0-or-later
"""Per-anchor Profile edits in Blender 5.3.0. Run via tests/run_live.ps1 with optional HM_SHOTS."""
from copy import deepcopy
import json
import math
import os
import sys
import traceback
from types import SimpleNamespace
from unittest.mock import patch

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy
from bpy_extras.view3d_utils import location_3d_to_region_2d
from mathutils import Vector

from hm_live import (check, commit, ev, m, ov, press, redraw, redo, reopen, run, saved, state, undo,
                     view3d, wait, wait_settings)


# 1. Independent locks, real key events and observations of the running tool.
SIZE, TILT = 'Thickness', 'Tilt'
DEFAULT = (1., 0., 1.)
HEADERS = []
KEYS = ((('LMB', 'Enter'), 'Confirm'), (('RMB', 'Esc'), 'Cancel'), (('Digits',), 'Type a Value'),
        (('Ctrl',), 'Snap'), (('Shift',), 'Precision'))


def exact(label, got, want):
    return check(label, got == want, f'got {got!r}, expected {want!r}')


def close(label, got, want, tol=1e-6):
    return check(label, abs(got - want) <= tol, f'got {got}, expected {want} ± {tol}')


def text():
    return bpy.data.texts[state()[0]['hairmesh_text']].as_string()


def tube(f):
    return state()[1].items[f.tid]


def values(f, P=None):
    if P is None:
        P = state()[1]
    return m('core.tubeanchor').atAnchors(P.items[f.cid], P.items[f.tid].p)


def expect(f, label, middle=DEFAULT, first=DEFAULT, last=DEFAULT, disk=False):
    # The file stores seven significant digits per channel, including untyped mouse values.
    want = [tuple(float(f'{x:.7g}') for x in row) for row in (first, middle, last)]
    exact(label, values(f), want)
    if disk:
        exact(label + ' in text', values(f, saved()), want)


def choose(anchors=(), items=()):
    with ov():
        m('blender.select').store(bpy.context.scene.hairmesh, m('core.selection').Selection(list(items), list(anchors)))
    yield from redraw()


def ui():
    return bpy.context.preferences.system.ui_scale


def rv():
    return view3d()[0].spaces.active.region_3d


def project(pos):
    root, _ = state()
    return Vector(m('blender.pick').region_projector(view3d()[1], rv(), root.matrix_world)(pos)[:2])


def pivot(f, i=1):
    return project(state()[1].anchors[f.ids[i]].pos)


def pixel(p, dx=0, dy=0):
    return round(p[0] + dx), round(p[1] + dy)


def face(f, axis='FRONT', i=1):
    root, P = state()
    with ov():
        bpy.ops.view3d.view_axis(type=axis)
    view = rv()
    view.view_perspective = 'ORTHO'
    view.view_location = root.matrix_world @ Vector(m('blender.coords').to_blender(P.anchors[f.ids[i]].pos))
    view.view_distance = 2.2 * m('blender.coords').root_scale(root)
    yield from redraw()


def fixture(name, *, pair=False, weld=False, curls=False, tip=False, plain=False):
    root, P = state()
    edit, TB, V3 = m('core.edit'), m('core.tube'), m('core.vec3').V3
    group = m('core.groups').createGroup
    # Keep the earlier checkpoints for undo, but leave just this group in view.
    for it in P.items.values():
        if it.type == 'group' and it.parent is None:
            it.visible = False
    gid = group(P, None, name).id

    def lock(parent, x, shared=None, extra=False, profile=True):
        c = edit.makeCurve(P, parent)
        c.anchors = [shared if j == 0 and shared is not None else edit.newAnchor(P, V3(x, y, .125))
                     for j, y in enumerate((0., .5, 1.))]
        P.gen += 1
        m('core.curves').rebuild_dirty(P)
        obj = SimpleNamespace(gid=parent, cid=c.id, ids=[a.id for a in c.anchors])
        if profile:
            t = TB.newTube(P, c, TB.builtinProfile('Diamond'))
            t.p.update(r0=.08, r1=.08, r2=.08, rRef=.08, collapse=tip)
            obj.tid = t.id
            if extra:
                obj.xid = TB.newExtra(P, t, 'curl').id
        return obj

    f = lock(gid, .5, extra=curls)
    if pair:
        f.other = lock(group(P, gid, 'Nested').id, .875, P.anchors[f.ids[0]] if weld else None)
    if plain:
        f.bare = lock(gid, .125, profile=False)
    with ov():
        ctx = bpy.context
        if not m('blender.tool').is_active(ctx):
            bpy.ops.wm.tool_set_by_id(name=m('blender.tool').TOOL_ID)
        ctx.scene.hairmesh.subtool = 'SELECT'
        ctx.scene.hairmesh.gizmo_mode = 'NONE'
        if not ctx.scene.hairmesh.live_preview:
            ctx.scene.hairmesh.live_preview = True
        ctx.space_data.show_region_ui = False
    commit(root, P, anchors=[f.ids[1]])
    yield from face(f)
    expect(f, name + ' fresh Profile', disk=True)
    return f


def live_rings(f):
    """Read every ring from the mesh, never regenerate the sweep."""
    live = m('blender.live')
    root, _ = state()
    obj = live.live_objects(root)[f.gid]
    mesh = obj.data
    (_, start, count, width), = [spot for spot in json.loads(mesh[live.TUBES_KEY]) if spot[0] == f.tid]
    if width != 4 or count % width or count < 8:
        raise AssertionError(f'expected complete Diamond rings of width 4, got {count} vertices, width {width}')
    return obj.matrix_world.copy(), [[mesh.vertices[k + j].co.copy() for j in range(width)]
                                     for k in range(start, start + count, width)]


def live_ring(f, i):
    """Nearest ring on the straight fixture."""
    matrix, rings = live_rings(f)
    target = Vector(m('blender.coords').to_blender(state()[1].anchors[f.ids[i]].pos))
    return matrix, min(rings, key=lambda ring: abs(ring[0].z - target.z))


def move(p, **mods):
    ev('MOUSEMOVE', 'NOTHING', *p, **mods)
    yield from wait(3)


def type_keys(p, *keys):
    for key in keys:
        press(key, *p)
        yield from wait(2)


def chord(kind, p, hold=False):
    yield from move(p)
    if kind == SIZE:
        ev('LEFT_ALT', 'PRESS', *p, alt=True)
        ev('S', 'PRESS', *p, alt=True)
        ev('S', 'RELEASE', *p, alt=True)
        ev('LEFT_ALT', 'RELEASE', *p)
    else:
        ev('LEFT_CTRL', 'PRESS', *p, ctrl=True)
        ev('T', 'PRESS', *p, ctrl=True)
        ev('T', 'RELEASE', *p, ctrl=True)
        if not hold:
            ev('LEFT_CTRL', 'RELEASE', *p)
    yield from wait(4)


def op_id(kind):
    return 'HAIRMESH_OT_anchor_' + kind.lower()


def running():
    return [op.bl_idname for op in bpy.context.window_manager.windows[0].modal_operators
            if op.bl_idname in (op_id(SIZE), op_id(TILT))]


def header(kind, value, n=1, far=False, typed=None):
    unit = '×' if kind == SIZE else '°'
    display = f'[{typed}{unit}]' if typed is not None else (f'{value:.3f}×' if kind == SIZE else f'{value:.1f}°')
    title = f'HairMesh {kind}: {display} ({n} anchor' + ('s)' if n != 1 else ')')
    hint = ('Away' if kind == SIZE else 'Around') if far else 'Right'
    hint += ': Thicker' if kind == SIZE else ': Turn'
    exact(kind + ' header and status', HEADERS[-1:], [(title, (*KEYS, (('Move',), hint)))])


def start(kind, p, n=1, far=False, hold=False):
    HEADERS.clear()
    yield from chord(kind, p, hold)
    exact(kind + ' key starts modal', running(), [op_id(kind)])
    header(kind, 1 if kind == SIZE else 0, n, far)


def wire(label, locks=1, anchors=3):
    lines = m('blender.draw').tube_wire or []
    exact(label + ' corner and ring counts', len(lines), (4 + anchors) * locks)
    exact(label + ' closed Diamond rings', sum(len(line) == 5 and line[0] == line[-1] for line in lines), anchors * locks)
    # Only the two ends of these fixtures coincide with the 48 even samples.
    exact(label + ' longitudinal lines', sum(len(line) == 48 + anchors - 2 for line in lines), 4 * locks)
    return lines


def cleared(label):
    exact(label + ' stopped', running(), [])
    exact(label + ' overlay cleared', m('blender.draw').tube_wire, None)
    exact(label + ' header cleared', HEADERS[-1:], [(None, None)])


def finish(key, p):
    press(key, *p)
    yield from redraw(8)
    cleared(key)


def observe_header():
    live = m('blender.live')
    original = live.header

    def record(area, text, keys=None):
        HEADERS.append((text, keys))
        return original(area, text, keys)

    return patch.object(live, 'header', record)


# 2. Thickness.
def thickness():
    f = yield from fixture('Thickness')
    p = pixel(pivot(f))
    before, original = text(), tube(f).p
    yield from start(SIZE, p)
    dx = round(43 * ui())
    q = pixel(p, dx, 17)
    yield from move(q)
    value = 2 ** (dx / (100 * ui()))
    expect(f, 'near Alt+S ignores vertical motion', (value, 0, 1))
    header(SIZE, value)
    wire('near Alt+S')
    ev('LEFT_SHIFT', 'PRESS', *q, shift=True)
    q = pixel(q, 50)
    yield from move(q, shift=True)
    ev('LEFT_SHIFT', 'RELEASE', *q)
    value = 2 ** ((dx + 5) / (100 * ui()))
    expect(f, 'Shift adds five virtual pixels', (value, 0, 1))
    ev('LEFT_CTRL', 'PRESS', *q, ctrl=True)
    yield from wait()
    snapped = round(value * 10) / 10
    expect(f, 'Ctrl tenths', (snapped, 0, 1))
    header(SIZE, snapped)
    ev('LEFT_CTRL', 'RELEASE', *q)
    yield from wait()
    expect(f, 'release Ctrl', (value, 0, 1))
    yield from type_keys(q, 'ONE', 'PERIOD', 'TWO', 'FIVE')
    expect(f, 'typed factor', (1.25, 0, 1))
    header(SIZE, 1.25, typed='1.25')
    yield from type_keys(q, 'BACK_SPACE')
    expect(f, 'factor Backspace', (1.2, 0, 1))
    header(SIZE, 1.2, typed='1.2')
    yield from finish('ESC', q)
    check('Esc restores original settings object and text', tube(f).p is original and text() == before)
    expect(f, 'Esc', disk=True)

    center = pivot(f)
    p = pixel(center, round(90 * ui()))
    q = pixel(p, 45, 60)
    yield from start(SIZE, p, far=True)
    yield from move(q)
    value = (Vector(q) - center).length / (Vector(p) - center).length
    expect(f, 'far Alt+S distance ratio', (value, 0, 1))
    header(SIZE, value, far=True)
    ev('LEFT_CTRL', 'PRESS', *q, ctrl=True)
    yield from move(pixel(center), ctrl=True)
    expect(f, 'Ctrl minimum', (.1, 0, 1))
    ev('LEFT_CTRL', 'RELEASE', *pixel(center))
    yield from type_keys(p, 'ZERO')
    expect(f, 'typed minimum', (.01, 0, 1))
    yield from type_keys(p, 'BACK_SPACE', 'NINE', 'NINE', 'NINE')
    expect(f, 'typed maximum', (100, 0, 1))
    yield from finish('RIGHTMOUSE', p)
    check('RMB restores settings and text', tube(f).p is original and text() == before)
    expect(f, 'RMB', disk=True)

    p = pixel(center)
    yield from start(SIZE, p)
    yield from type_keys(p, 'ONE', 'PERIOD', 'FIVE')
    yield from finish('LEFTMOUSE', p)
    expect(f, 'LMB saves factor', (1.5, 0, 1), disk=True)
    yield from start(SIZE, p)
    yield from type_keys(p, 'TWO')
    yield from finish('RET', p)
    expect(f, 'Enter multiplies previous value', (3, 0, 1), disk=True)
    before, original = text(), tube(f).p
    yield from start(SIZE, p)
    yield from finish('RET', p)
    check('immediate Enter leaves settings and text untouched', tube(f).p is original and text() == before)
    yield from start(SIZE, p)
    yield from move(pixel(p, 37))
    yield from move(p)
    header(SIZE, 1)
    yield from finish('NUMPAD_ENTER', p)
    check('factor one leaves settings and text untouched', tube(f).p is original and text() == before)
    yield from undo()
    expect(f, 'one undo crosses the no-op and undoes Enter', (1.5, 0, 1), disk=True)


# 3. Tilt, including the sign on the actual projected surface.
def turn(a, b):
    return math.degrees(math.atan2(a.x * b.y - a.y * b.x, a.dot(b)))


def screen_spokes(f):
    matrix, ring = live_ring(f, 0)
    xy = [location_3d_to_region_2d(view3d()[1], rv(), matrix @ v) for v in ring]
    return [xy[2] - xy[0], xy[3] - xy[1]]


def tilt():
    f = yield from fixture('Tilt')
    p = pixel(pivot(f))
    before = text()
    yield from start(TILT, p, hold=True)
    dx = round(23 * ui())
    q = pixel(p, dx, -25)
    yield from move(q, ctrl=True)
    value = .5 * dx / ui()
    snapped = 5 * round(value / 5)
    check('held Ctrl distinguishes raw from snapped angle', value != snapped, (value, snapped))
    expect(f, 'Ctrl still held from Ctrl+T', (1, value, 1))
    header(TILT, value)
    ev('LEFT_CTRL', 'RELEASE', *q)
    yield from wait()
    expect(f, 'Ctrl released', (1, value, 1))
    ev('LEFT_CTRL', 'PRESS', *q, ctrl=True)
    yield from wait()
    expect(f, 'second Ctrl snaps to five degrees', (1, snapped, 1))
    header(TILT, snapped)
    ev('LEFT_CTRL', 'RELEASE', *q)
    ev('LEFT_SHIFT', 'PRESS', *q, shift=True)
    q = pixel(q, 80)
    yield from move(q, shift=True)
    ev('LEFT_SHIFT', 'RELEASE', *q)
    value = .5 * (dx + 8) / ui()
    expect(f, 'precise tilt', (1, value, 1))
    wire('near Ctrl+T')
    yield from type_keys(q, 'MINUS')
    expect(f, 'unfinished minus keeps mouse angle', (1, value, 1))
    yield from type_keys(q, 'FOUR', 'FIVE', 'PERIOD', 'FIVE')
    expect(f, 'signed typed angle', (1, -45.5, 1))
    header(TILT, -45.5, typed='-45.5')
    yield from type_keys(q, 'BACK_SPACE', 'BACK_SPACE', 'MINUS')
    expect(f, 'Backspace and toggle minus', (1, 45, 1))
    yield from type_keys(q, 'ZERO', 'ZERO')
    expect(f, 'positive limit', (1, 3600, 1))
    yield from type_keys(q, 'MINUS')
    expect(f, 'negative limit', (1, -3600, 1))
    yield from finish('RIGHTMOUSE', q)
    check('cancel tilt leaves text intact', text() == before)
    expect(f, 'cancel typed tilt', disk=True)

    center = pivot(f)
    r = round(90 * ui())
    east, north, west, south = [pixel(center, x, y) for x, y in ((r, 0), (0, r), (-r, 0), (0, -r))]
    yield from start(TILT, east, far=True)
    for lap in range(1, 4):
        for q in (north, west, south, east):
            yield from move(q)
        expect(f, f'lap {lap}', (1, 360 * lap, 1))
        header(TILT, 360 * lap, far=True)
    yield from finish('ESC', east)
    expect(f, 'cancel three turns', disk=True)

    yield from choose([f.ids[0]])
    for axis, sign in (('TOP', -1), ('BOTTOM', 1)):
        yield from face(f, axis, 0)
        center = pivot(f, 0)
        p, q = pixel(center, r), pixel(center, r, r)
        mouse = turn(Vector(p) - center, Vector(q) - center)
        old = screen_spokes(f)
        yield from start(TILT, p, far=True)
        yield from move(q)
        yield from redraw(12)
        expect(f, axis + ' signed angle', first=(1, sign * mouse, 1))
        for j, (a, b) in enumerate(zip(old, screen_spokes(f))):
            close(f'{axis} live diagonal {j} follows mouse (degrees)', turn(a, b), mouse, .002)
        yield from finish('ESC', q)
        expect(f, axis + ' cancel', disk=True)

    yield from face(f)
    yield from choose([f.ids[1]])
    p = pixel(pivot(f))
    yield from start(TILT, p)
    yield from type_keys(p, 'MINUS', 'THREE', 'ZERO')
    yield from finish('LEFTMOUSE', p)
    expect(f, 'LMB saves negative tilt', (1, -30, 1), disk=True)
    yield from start(TILT, p)
    yield from type_keys(p, 'FIVE')
    yield from finish('NUMPAD_ENTER', p)
    expect(f, 'numpad Enter adds tilt', (1, -25, 1), disk=True)
    before = text()
    yield from start(TILT, p)
    yield from type_keys(p, 'ZERO')
    yield from finish('RET', p)
    check('zero angle leaves text untouched', text() == before)
    yield from undo()
    expect(f, 'one undo crosses zero angle', (1, -30, 1), disk=True)


# 4. Poll and reports, distinct and shared targets, viewport navigation.
HIDDEN = 'The Profile modifier of the selection is hidden: show it first'
NEED = 'No Profile modifier on the selection: apply a profile first (Modifiers > Profile)'


def selection():
    f = yield from fixture('Selection', pair=True, weld=True, curls=True, plain=True)
    g = f.other
    p = pixel(pivot(f))
    with ov():
        ctx = bpy.context
        message = 'Alt+S / Ctrl+T work with the HairMesh tool active (Shift+Alt+H), in Select (key 1)'
        ctx.scene.hairmesh.subtool = 'DRAW'
        try:
            for kind in (SIZE, TILT):
                cls = getattr(m('blender.ops_tubeanchor'), op_id(kind))
                seen = []
                ok = cls.poll.__func__(SimpleNamespace(poll_message_set=seen.append), ctx)
                exact(kind + ' outside Select', (ok, seen), (False, [message]))
        finally:
            ctx.scene.hairmesh.subtool = 'SELECT'
    root, P = state()
    P.items[g.tid].visible = False
    commit(root, P, anchors=[g.ids[1]])
    for ids, why in (([f.bare.ids[1]], NEED), ([g.ids[1]], HIDDEN), ([], None)):
        yield from choose(ids)
        before = text()
        params = deepcopy((tube(f).p, tube(g).p))
        for kind in (SIZE, TILT):
            label = kind + ' ' + (why or 'empty selection')
            with ov():
                exact(label + ' poll', getattr(bpy.ops.hairmesh, 'anchor_' + kind.lower()).poll(), bool(ids))
            HEADERS.clear()
            wm = bpy.context.window_manager
            seen = {r.session_uid for r in wm.reports}
            yield from chord(kind, p)
            # Blender can also report on a shortcut it handles itself.
            reports = [(r.type, r.message) for r in wm.reports
                       if r.session_uid not in seen and r.message in (NEED, HIDDEN)]
            exact(label + ' reports', reports, [('INFO', why)] if why else [])
            exact(label + ' no modal', running(), [])
            exact(label + ' no header', HEADERS, [])
            exact(label + ' no wire', m('blender.draw').tube_wire, None)
            check(label + ' no changes', text() == before and (tube(f).p, tube(g).p) == params)
            if not ids:                                            # Blender may have taken the shortcut.
                press('ESC', *p)
                yield from wait()

    yield from choose([f.ids[1], g.ids[1]])
    yield from start(SIZE, p)
    yield from type_keys(p, 'TWO')
    expect(f, 'visible target', (2, 0, 1))
    expect(g, 'hidden target ignored')
    yield from finish('ESC', p)

    root, P = state()
    P.items[g.tid].visible = True
    for obj, s, r in ((f, 1.5, 10), (g, .75, -20)):
        t = P.items[obj.tid]
        t.p = m('core.tubeanchor').edited(P.items[obj.cid], t.p, obj.ids, s=s, r=r)
        t.dirty = True
    a, b = (1.5, 10, 1), (.75, -20, 1)
    commit(root, P, anchors=[f.ids[1], g.ids[1]])
    yield from redraw()
    p = pixel((pivot(f) + pivot(g)) * .5)
    yield from start(SIZE, p, n=2)
    dx = round(60 * ui())
    q = pixel(p, dx)
    yield from move(q)
    factor = 2 ** (dx / (100 * ui()))
    wire('two locks', 2)
    header(SIZE, factor, n=2)
    expect(f, 'first scale', (1.5 * factor, 10, 1), a, a)
    expect(g, 'second scale', (.75 * factor, -20, 1), b, b)
    yield from finish('ESC', q)
    yield from start(TILT, p, n=2)
    yield from move(q)
    angle = .5 * dx / ui()
    expect(f, 'first turn', (1.5, 10 + angle, 1), a, a)
    expect(g, 'second turn', (.75, -20 + angle, 1), b, b)
    yield from finish('ESC', q)

    exact('shared root id', g.ids[0], f.ids[0])
    yield from choose([f.ids[0]])
    p = pixel(pivot(f, 0))
    yield from start(TILT, p)
    yield from type_keys(p, 'THREE', 'ZERO')
    header(TILT, 30, typed='30')
    wire('one weld on two tubes', 2)
    expect(f, 'weld first', a, (1.5, 40, 1), a)
    expect(g, 'weld second', b, (.75, 10, 1), b)
    yield from finish('RIGHTMOUSE', p)

    for item in (f.gid, f.tid, f.xid, f.cid):
        group = item == f.gid
        yield from choose(items=[item])
        ids = set(f.ids + (g.ids if group else []))
        p = pixel(project(m('core.edit').medianPoint([P.anchors[i] for i in ids])))
        yield from start(SIZE, p, n=5 if group else 3)
        yield from type_keys(p, 'TWO')
        label = P.items[item].type
        expect(f, label + ' whole first curve', *[(3, 10, 1)] * 3)
        expect(g, label + ' nested curve', *([(1.5, -20, 1)] * 3 if group else [b] * 3))
        yield from finish('ESC', p)


def navigation():
    f = yield from fixture('Navigation')
    # An off-centre pivot moves on the screen when the view changes.
    rv().view_location.x -= .15 * m('blender.coords').root_scale(state()[0])
    yield from redraw()
    center = pivot(f)
    p = pixel(center, -100 * ui())
    q = pixel(p, -45)
    old_p, old_cl, before = tube(f).p, tube(f).cl, text()
    check('live centre line exists before drag', bool(old_cl))
    yield from start(SIZE, p, far=True)
    yield from move(q)
    yield from redraw(10)
    ratio = (Vector(q) - center).length / (Vector(p) - center).length
    expect(f, 'before wheel', (ratio, 0, 1))
    distance = rv().view_distance
    ev('WHEELUPMOUSE', 'PRESS', *q)
    yield from redraw()
    check('wheel zoomed the view', rv().view_distance < distance, (distance, rv().view_distance))
    yield from move(q)
    expect(f, 'wheel no jump', (ratio, 0, 1))
    center = pivot(f)
    r = pixel(q, -22)
    yield from move(r)
    ratio *= (Vector(r) - center).length / (Vector(q) - center).length
    expect(f, 'continues from reprojected pivot', (ratio, 0, 1))
    rotation = rv().view_rotation.copy()
    ev('MIDDLEMOUSE', 'PRESS', *r)
    yield from wait()
    end = pixel(r, -43, 38)
    yield from move(end)
    ev('MIDDLEMOUSE', 'RELEASE', *end)
    yield from redraw()
    delta = rotation.rotation_difference(rv().view_rotation).angle
    check('MMB rotated view', delta > .01, f'got {delta}, expected > .01 radians')
    yield from move(end)
    expect(f, 'orbit no jump', (ratio, 0, 1))
    center = pivot(f)
    q = pixel(end, -23)
    yield from move(q)
    ratio *= (Vector(q) - center).length / (Vector(end) - center).length
    expect(f, 'drag continues after orbit', (ratio, 0, 1))
    yield from redraw(10)
    yield from finish('ESC', q)
    check('cancel restores p and cl by identity after pause', tube(f).p is old_p and tube(f).cl is old_cl)
    check('navigation cancel never wrote', text() == before)
    expect(f, 'navigation cancel', disk=True)


# 5. History, reload, and Blender's Adjust Last Operation.
def history():
    f = yield from fixture('History')
    p = pixel(pivot(f))
    for kind, keys, old, new in ((SIZE, ('TWO',), DEFAULT, (2, 0, 1)),
                                 (TILT, ('THREE', 'ZERO'), (2, 0, 1), (2, 30, 1))):
        yield from start(kind, p)
        yield from type_keys(p, *keys)
        yield from finish('RET', p)
        expect(f, kind + ' saved', new, disk=True)
        yield from undo()
        expect(f, kind + ' undo', old, disk=True)
        yield from redo()
        expect(f, kind + ' redo', new, disk=True)
    yield from reopen()
    expect(f, 'reopen keeps both channels', (2, 30, 1), disk=True)


def region(kind):
    return next(r for r in view3d()[0].regions if r.type == kind)


def region_pixel(reg, x, y):
    win = view3d()[1]
    return round(reg.x - win.x + x), round(reg.y - win.y + y)


def adjust_last(kind, number):
    # Use the docked instance of F9's operator panel. Its one number field is
    # at the bottom of the HUD, whose rectangle is exposed even outside draw.
    hud = region('HUD')
    if hud.height < 40 * ui():
        p = region_pixel(hud, 12 * ui(), hud.height / 2)
        yield from move(p)
        press('LEFTMOUSE', *p)
        yield from redraw()
        hud = region('HUD')
    check(kind + ' Adjust Last Operation expanded', hud.height >= 40 * ui(),
          f'height {hud.height}, expected >= {40 * ui()}')
    p = region_pixel(hud, .72 * hud.width, 19 * ui())
    yield from move(p)
    press('LEFTMOUSE', *p)
    yield from wait()
    ev('LEFT_CTRL', 'PRESS', *p, ctrl=True)
    press('A', *p, ctrl=True)
    ev('LEFT_CTRL', 'RELEASE', *p)
    for ch in str(number):
        key = ('ZERO', 'ONE', 'TWO', 'THREE', 'FOUR', 'FIVE', 'SIX', 'SEVEN', 'EIGHT', 'NINE')[int(ch)]
        ev(key, 'PRESS', *p, unicode=ch)
        ev(key, 'RELEASE', *p)
    press('RET', *p)
    yield from redraw(10)


def f9():
    f = yield from fixture('Adjust Last Operation')
    root, P = state()
    t = P.items[f.tid]
    t.p = m('core.tubeanchor').edited(P.items[f.cid], t.p, [f.ids[1]], s=1.5, r=-10)
    t.dirty = True
    commit(root, P, anchors=[f.ids[1]])
    yield from redraw()
    base = (1.5, -10, 1)
    for kind, keys, prop, initial, changes in (
            (SIZE, ('TWO',), 'factor', 2, [(3, (4.5, -10, 1)), (1, base)]),
            (TILT, ('TWO', 'ZERO'), 'angle', math.radians(20), [(45, (1.5, 35, 1)), (0, base)])):
        before = text()
        p = pixel(pivot(f))
        yield from start(kind, p)
        yield from type_keys(p, *keys)
        yield from finish('RET', p)
        last = bpy.context.window_manager.operators[-1]
        exact(kind + ' last operator', last.bl_idname, op_id(kind))
        close(kind + ' registered value', getattr(last.properties, prop), initial)
        with ov():
            check(kind + ' F9 available', bpy.ops.screen.redo_last.poll())
        press('F9', *p)
        yield from redraw()
        press('ESC', *p)
        yield from redraw()

        # Observe the native redo flag. A second EXEC_DEFAULT or Shift+R would
        # compound the previous result and never exercise the neutral redo.
        cls = m('blender.ops_tubeanchor')._AnchorValue
        prepare = cls._prepare
        repeats = []

        def record(self, *args):
            repeats.append((self.options.is_repeat, self.options.is_repeat_last))
            return prepare(self, *args)

        with patch.object(cls, '_prepare', record):
            for number, want in changes:
                repeats.clear()
                yield from adjust_last(kind, number)
                label = f'F9 {prop} = {number}'
                exact(label + ' redo of last operator', repeats, [(True, False)])
                expect(f, label, want, disk=True)
                last = bpy.context.window_manager.operators[-1]
                exact(label + ' remains adjustable', last.bl_idname, op_id(kind))
                close(label + ' property', getattr(last.properties, prop),
                      math.radians(number) if kind == TILT else number)
        check(kind + ' neutral redo restores pre-operation text', text() == before)


# 6. The anchor and modifier sheets.
def controls(rows, kind, name=None):
    def walk(node):
        if isinstance(node, (tuple, list)):
            if len(node) >= 2 and node[0] == kind and (name is None or node[1] == name):
                yield node
            for part in node:
                yield from walk(part)

    return list(walk(rows))


def one(rows, kind, name):
    item, = controls(rows, kind, name)
    return item


def active(item):
    return not isinstance(item[-1], dict) or item[-1].get('active', True)


def anchor_rows():
    with ov():
        ctx = bpy.context
        select = m('blender.select')
        _, P, sel = select.current(ctx)
        return m('blender.tool').anchor_rows(ctx, P, select.anchors_of(P, sel))


def profile_block():
    return one(anchor_rows(), 'block', 'anchor_profile')


def tube_rows(f):
    with ov():
        return m('blender.ops_profile').tube_rows(bpy.context, state()[1], tube(f), m('blender.tool').ROOM)


def fields(block):
    return [item[1] for item in controls(block[4], 'prop')]


def setting(attr, value):
    with ov():
        ctx = bpy.context
        obj = m('blender.props').data_of(ctx, attr)
        wanted = ctx.window_manager.hairmesh_xmod if attr.startswith('x_') else ctx.window_manager.hairmesh_tube_anchor
        check(attr + ' property owner', obj == wanted)
        setattr(obj, attr, value)
        check(attr + ' deferred', m('blender.deferred').pending())
    yield from wait_settings()
    with ov():
        close(attr + ' read back', getattr(m('blender.props').data_of(bpy.context, attr), attr), value)


def execute(name, **kwargs):
    with ov():
        result = getattr(bpy.ops.hairmesh, name)('EXEC_DEFAULT', True, **kwargs)
    exact(name, result, {'FINISHED'})
    yield from redraw()


def sidebar():
    view3d()[0].spaces.active.show_region_ui = True
    yield from redraw(10)
    side = region('UI')
    side.active_panel_category = 'HairMesh'
    yield from redraw()
    exact('HairMesh sidebar tab', region('UI').active_panel_category, 'HairMesh')


def sheet():
    f = yield from fixture('Anchor sheet', pair=True, tip=True, plain=True)
    block = profile_block()
    exact('single profile block', (block[2], block[3], block[5]), ('Profile at the Anchor', 'MOD_SCREW', True))
    exact('fields without Curls', fields(block), ['tube_anchor_s', 'tube_anchor_r'])
    reset = one(block, 'op', 'hairmesh.anchor_profile_reset')
    exact('Reset defaults', (reset[2], reset[4], active(reset)), ('Reset', {'scope': 'ANCHORS'}, False))
    exact('default modifier omits Reset All', controls(tube_rows(f), 'op', reset[1]), [])
    yield from choose([f.bare.ids[1]])
    exact('bare curve has no profile block', controls(anchor_rows(), 'block', 'anchor_profile'), [])
    root, P = state()
    P.items[f.other.tid].visible = False
    commit(root, P, anchors=[f.other.ids[1]])
    yield from redraw()
    block = profile_block()
    exact('hidden modifier dimmed', [(it[1], active(it)) for it in controls(block, 'prop')],
          [('tube_anchor_s', False), ('tube_anchor_r', False)])
    exact('hidden reason', one(block, 'op', 'hairmesh.why')[4], {'why': HIDDEN})
    P.items[f.other.tid].visible = True
    commit(root, P, anchors=[f.ids[1]])
    yield from redraw()

    yield from setting('tube_anchor_s', 2)
    yield from setting('tube_anchor_r', math.radians(30))
    expect(f, 'sheet writes degrees', (2, 30, 1), disk=True)
    yield from choose([f.ids[1], f.ids[0]])
    exact('plural block', profile_block()[2], 'Profile at the Anchors (2)')
    for attr, shown in (('tube_anchor_s', 1), ('tube_anchor_r', 0)):
        with ov():
            value = getattr(bpy.context.window_manager.hairmesh_tube_anchor, attr)
        exact(attr + ' shows last selected', value, shown)
        yield from setting(attr, value)
    expect(f, 'enter shown values on mixed selection', disk=True)
    yield from setting('tube_anchor_s', 1.75)
    yield from setting('tube_anchor_r', math.radians(-45))
    changed = (1.75, -45, 1)
    expect(f, 'absolute values on both anchors', changed, changed, disk=True)
    yield from choose(items=[f.tid])
    rows = tube_rows(f)
    tip = next(i for i, row in enumerate(rows) if controls(row, 'prop', 'tube_tip_len'))
    exact('count follows Tip Length', [it[1] for k in ('label', 'text') for it in controls(rows[tip + 1], k)],
          ['Per Anchor: 2 of 3 Set'])
    reset_all = one(rows, 'op', reset[1])
    exact('Reset All action', (reset_all[2], reset_all[4]), ('Reset All', {'scope': 'MODIFIER'}))
    yield from execute('copy_modifier', profile_only=False)
    yield from choose(items=[f.other.cid])
    yield from execute('paste_modifier', profile_only=False)
    expect(f.other, 'Paste maps to target anchors', changed, changed, disk=True)
    exact('pasted size and tilt use destination ids', saved().items[f.other.tid].p['k'],
          {str(aid): {'s': s, 'r': r} for aid, (s, r, _) in zip(f.other.ids, (changed, changed, DEFAULT))})
    yield from choose([f.ids[1]])
    reset = one(profile_block(), 'op', reset[1])
    check('Reset enabled', active(reset))
    yield from execute('anchor_profile_reset', **reset[4])
    expect(f, 'Reset preserves unselected value', first=changed, disk=True)
    yield from choose(items=[f.tid])
    yield from execute('anchor_profile_reset', **reset_all[4])
    expect(f, 'Reset All', disk=True)
    check('Reset All removes stored table', 'k' not in saved().items[f.tid].p)
    exact('Reset All disappears', controls(tube_rows(f), 'op', reset[1]), [])
    expect(f.other, 'paste independent after source reset', changed, changed, disk=True)


def sheet_button():
    f = yield from fixture('Sheet button')
    yield from sidebar()
    for kind, key, want in ((SIZE, 'TWO', (2, 0, 1)), (TILT, 'FIVE', (2, 5, 1))):
        # Dispatch the button description in its UI region, with the actual window
        # cursor over that region. The modal must find its own WINDOW region.
        button = one(profile_block(), 'op', 'hairmesh.anchor_' + kind.lower())
        exact(kind + ' sheet button', (button[5]['list_text'], active(button)), (kind, True))
        side = region('UI')
        p = region_pixel(side, side.width // 2, side.height // 2)
        yield from move(p)
        HEADERS.clear()
        with bpy.context.temp_override(window=bpy.context.window_manager.windows[0], area=view3d()[0], region=side):
            exact('button region', bpy.context.region.type, 'UI')
            result = getattr(bpy.ops.hairmesh, button[1].split('.')[1])('INVOKE_DEFAULT', True, **button[4])
        exact(kind + ' button invoke', result, {'RUNNING_MODAL'})
        yield from wait()
        exact(kind + ' running from sidebar', running(), [op_id(kind)])
        q = pixel(pivot(f), -50)
        yield from move(q)
        yield from type_keys(q, key)
        wire(kind + ' sheet drag')
        yield from finish('RET', q)
        expect(f, kind + ' sheet confirm', want, disk=True)


# 7. The live mesh at a drag pause and on release.
def live_mesh():
    f = yield from fixture('Live ring')
    yield from choose([f.ids[0]])
    yield from face(f, i=0)
    p = pixel(pivot(f, 0))
    before = text()
    # The root is an exact sample even with an even number of display rings.
    origin = Vector(m('blender.coords').to_blender(state()[1].anchors[f.ids[0]].pos))

    def distances():
        _, ring = live_ring(f, 0)
        return [math.hypot(v.x - origin.x, v.y - origin.y) for v in ring]

    original = distances()
    for j, radius in enumerate((.08, .028, .08, .028)):
        close(f'root radius {j}', original[j], radius)
    yield from start(SIZE, p)
    dx = round(100 * ui())
    drag_factor = float(f'{2 ** (dx / (100 * ui())):.7g}')
    q = pixel(p, dx)
    for factor, stage in ((drag_factor, 'pause'), (3, 'confirm')):
        if stage == 'pause':
            yield from move(q)
            yield from redraw(12)
            exact('still dragging during pause', running(), [op_id(SIZE)])
            check('pause has not saved', text() == before)
            wire('paused drag')
        else:
            # No pause before release. Commit must flush the new factor itself.
            press('THREE', *q)
            yield from finish('LEFTMOUSE', q)
        expect(f, stage, first=(factor, 0, 1), disk=stage == 'confirm')
        for j, d in enumerate(distances()):
            close(f'{stage} live vertex {j} distance from centre line', d, factor * original[j], 2e-7)
    yield from undo()
    expect(f, 'live undo', disk=True)
    exact('undo restores all four live radii', distances(), original)


def uneven_wire():
    f = yield from fixture('Uneven wire')
    root, P = state()
    c = P.items[f.cid]
    edit, V3 = m('core.edit'), m('core.vec3').V3
    fr = [0, .499, .5, .501, 1]
    for i in (1, 3):
        c.anchors.insert(i, edit.newAnchor(P, V3(.5, fr[i], .125)))
    c.dirty = True
    P.gen += 1
    commit(root, P, anchors=[f.ids[1]])
    yield from redraw()
    p = pixel(pivot(f))
    yield from start(SIZE, p)
    yield from type_keys(p, 'FOUR')
    lines = wire('uneven wire', anchors=5)
    local = root.matrix_world.inverted()
    ts = sorted(set(fr).union(i / 47 for i in range(48)))
    for j, line in enumerate(lines[:4]):
        error = max(abs((local @ Vector(v)).z - t) for v, t in zip(line, ts))
        close(f'corner {j} ordered samples', error, 0)
    for i, t in enumerate(fr):
        ring = lines[4 + i]
        center = Vector((.5, -.125, t))
        for j, r in enumerate((.08, .028, .08, .028)):
            exact(f'ring {i} on corner {j}', ring[j], lines[j][ts.index(t)])
            v = local @ Vector(ring[j])
            close(f'ring {i} position {j}', v.z, t)
            close(f'ring {i} radius {j}', (v - center).length, r * (4 if i == 2 else 1))
    yield from finish('ESC', p)


# 8. Curls and the anchor's share of the twist.
NO_TWIST = 'Twist the Profile of the Curls is 0%'


def curl_state(f, label, amount, start=0, spin=0):
    want = {'follow': amount > 0, 'spin': spin}
    if 0 < amount < 100:
        want['followAmt'] = amount / 100
    if start:
        want['followFrom'] = start / 100
    for where, P in (('model', state()[1]), ('text', saved())):
        params = P.items[f.xid].p
        exact(label + ' ' + where, {k: params[k] for k in ('follow', 'followAmt', 'followFrom', 'spin')
                                   if k in params}, want)
    with ov():
        ctx = bpy.context
        props = ctx.window_manager.hairmesh_xmod
        exact(label + ' shown', (props.x_follow_amt, props.x_follow_from, props.x_spin), (amount, start, spin))
        P = state()[1]
        rows = m('blender.ops_extra').xmod_rows(ctx, P, P.items[f.xid], m('blender.tool').ROOM)
    block = one(rows, 'block', 'xmod_shape')
    exact(label + ' Shape fields', fields(block), ['x_thick', 'x_follow_amt', 'x_follow_from', 'x_spin'])
    exact(label + ' Shape labels', [it[1] for it in controls(block, 'label')],
          ['Thickness:', 'Twist the Profile:', 'Twist Start:', 'Rotation in Spiral:'])
    exact(label + ' Twist Start active', active(one(block, 'prop', 'x_follow_from')), amount > 0)


def curls():
    f = yield from fixture('Curls', pair=True, curls=True)
    block = profile_block()
    exact('Curl Twist after Tilt', fields(block), ['tube_anchor_s', 'tube_anchor_r', 'tube_anchor_f'])
    exact('zero twists dim Curl Twist', active(one(block, 'prop', 'tube_anchor_f')), False)
    exact('zero twist reason', one(block, 'op', 'hairmesh.why')[4], {'why': NO_TWIST})
    commit(*state(), items=[f.xid])
    yield from redraw()
    curl_state(f, 'initial', 0)
    yield from setting('x_follow_amt', 50)
    curl_state(f, 'half', 50)
    yield from setting('x_follow_from', 25)
    curl_state(f, 'quarter start', 50, 25)
    yield from setting('x_spin', -36)
    curl_state(f, 'offset', 50, 25, -36)
    yield from setting('x_follow_amt', 100)
    curl_state(f, 'full', 100, 25, -36)
    yield from setting('x_follow_amt', 0)
    curl_state(f, 'off', 0, 25, -36)
    for label, amount, start, spin in (('off', 100, 25, -36), ('full', 50, 25, -36),
                                       ('offset', 50, 25, 0), ('start', 50, 0, 0), ('half', 0, 0, 0)):
        yield from undo()
        curl_state(f, 'undo ' + label, amount, start, spin)
    yield from redo()
    curl_state(f, 'redo half', 50)

    yield from choose([f.other.ids[1], f.ids[1]])
    block = profile_block()
    check('positive twist enables share', active(one(block, 'prop', 'tube_anchor_f')))
    exact('zero reason gone', controls(block, 'op', 'hairmesh.why'), [])
    yield from setting('tube_anchor_f', 35)
    expect(f, '35 percent share', (1, 0, .35), disk=True)
    expect(f.other, 'no Curls, no share written', disk=True)
    exact('model f only', saved().items[f.tid].p['k'],
          {str(aid): {'f': share} for aid, share in zip(f.ids, (1, .35, 1))})
    yield from undo()
    expect(f, 'undo anchor share', disk=True)
    yield from redo()
    expect(f, 'redo anchor share', (1, 0, .35), disk=True)
    yield from choose([f.ids[1], f.ids[2]])
    with ov():
        shown = bpy.context.window_manager.hairmesh_tube_anchor.tube_anchor_f
    exact('mixed share shows last', shown, 100)
    yield from setting('tube_anchor_f', shown)
    expect(f, 'mixed share set to shown', disk=True)
    yield from choose([f.ids[1]])
    yield from setting('tube_anchor_f', 0)
    expect(f, 'zero share', (1, 0, 0), disk=True)
    yield from execute('anchor_profile_reset', scope='ANCHORS')
    expect(f, 'Reset restores full share', disk=True)
    root, P = state()
    P.items[f.xid].visible = False
    commit(root, P, anchors=[f.ids[1]])
    yield from redraw()
    exact('hidden Curls omit share', fields(profile_block()), ['tube_anchor_s', 'tube_anchor_r'])


def mixed_curls():
    for welded in (False, True):
        label = 'shared root' if welded else 'two curves'
        plain = yield from fixture('Curl Twist ' + label, pair=True, weld=welded)
        curled = plain.other
        yield from choose(items=[curled.tid])
        yield from execute('add_extra', kind='CURL')
        yield from setting('x_follow_amt', 100)
        if welded:
            _, P = state()
            at = m('core.tubeanchor').tubesAt(P, P.anchors[plain.ids[0]])
            exact('plain modifier first at weld', [t.id for t, _ in at], [plain.tid, curled.tid])
            yield from choose([plain.ids[0]])
        else:
            yield from choose([curled.ids[1], plain.ids[1]])
        check(label + ' Curl Twist enabled', active(one(profile_block(), 'prop', 'tube_anchor_f')))
        yield from setting('tube_anchor_f', 50)
        with ov():
            exact(label + ' Curl Twist shown', bpy.context.window_manager.hairmesh_tube_anchor.tube_anchor_f, 50)
        share = (1, 0, .5)
        expect(curled, label + ' Curls', DEFAULT if welded else share, share if welded else DEFAULT, disk=True)
        expect(plain, label + ' plain', disk=True)
        check(label + ' no table on plain modifier', 'k' not in tube(plain).p)


# 9. Destructive model operations on their own fixtures.
def seed(f, rows):
    root, P = state()
    t = P.items[f.tid]
    for aid, (s, r, share) in zip(f.ids, rows):
        t.p = m('core.tubeanchor').edited(P.items[f.cid], t.p, [aid], s=s, r=r, f=share)
    t.dirty = True
    commit(root, P, items=[f.tid])
    exact('seed values saved', values(f, saved()), rows)


def extrude_end():
    f = yield from fixture('Extrude and delete')
    old = f.ids[-1]
    yield from choose([old])
    yield from face(f, i=-1)
    p = pixel(pivot(f, -1))
    for kind, keys in ((SIZE, ('THREE',)), (TILT, ('NINE', 'ZERO'))):
        yield from start(kind, p)
        yield from type_keys(p, *keys)
        yield from finish('RET', p)
    end = (3, 90, 1)
    expect(f, 'old end', last=end, disk=True)
    press('E', *p)
    yield from wait(4)
    modal = 'HAIRMESH_OT_extrude_anchor'
    check('E starts Extrude Curve', modal in [op.bl_idname for op in bpy.context.window_manager.windows[0].modal_operators])
    q = pixel(p, 0, 90 * ui())
    yield from move(q)
    press('LEFTMOUSE', *q)
    yield from redraw(8)
    check('LMB confirms extrusion', modal not in [op.bl_idname for op in bpy.context.window_manager.windows[0].modal_operators])
    P = saved()
    ids = [a.id for a in P.items[f.cid].anchors]
    new = ids[-1]
    exact('E extends the end', ids[:-1], f.ids)
    check('mouse moved the new anchor', new not in f.ids and P.anchors[new].pos.y > P.anchors[old].pos.y)
    exact('interpolated end after E', values(f, P), [DEFAULT, DEFAULT, end, end])
    kept = {str(aid): {'s': 1, 'r': 0} for aid in f.ids[:-1]}
    exact('E leaves the new end interpolated', P.items[f.tid].p['k'], {**kept, str(old): {'s': 3, 'r': 90}})
    yield from choose([old])
    yield from execute('delete_selected')
    exact('only the old end deleted', [a.id for a in saved().items[f.cid].anchors], [*f.ids[:-1], new])
    expect(f, 'new end after deleting the old one', last=end, disk=True)
    exact('new end baked', tube(f).p['k'], {**kept, str(new): {'s': 3, 'r': 90}})


def split_join():
    def ids(P, cid):
        return [a.id for a in P.items[cid].anchors]

    def table(f, P):
        # Keep every entry, including any stale id (which must fail the lookup).
        index = {str(aid): i for i, aid in enumerate(f.ids)}
        return {index[k]: v for k, v in P.items[f.tid].p['k'].items()}

    results = []
    for with_undo in (True, False):
        label = 'split with undo' if with_undo else 'split without undo'
        f = yield from fixture(label)
        joint = f.ids[1]
        yield from choose([f.ids[-1]])
        yield from execute('anchor_thickness', factor=3)
        yield from execute('anchor_tilt', angle=math.radians(90))
        yield from choose([joint])
        yield from execute('anchor_thickness', factor=2)
        yield from execute('anchor_tilt', angle=math.radians(45))
        expect(f, label + ' before split', (2, 45, 1), last=(3, 90, 1), disk=True)
        yield from execute('split_at_anchor', anchor=joint)
        P = state()[1]
        tail, = [c.id for c in P.curves() if ids(P, c.id) == f.ids[1:]]
        kept = {0: {'s': 1, 'r': 0}, 1: {'s': 2, 'r': 45}}
        exact(label + ' first piece', ids(P, f.cid), f.ids[:2])
        exact(label + ' pruned table', table(f, P), kept)
        if with_undo:
            _, P = yield from undo()
            exact('undo split removes tail', tail in P.items, False)
            exact('undo split restores anchors', ids(P, f.cid), f.ids)
            expect(f, 'undo split values', (2, 45, 1), last=(3, 90, 1), disk=True)
            _, P = yield from redo()
            exact('redo split pieces', (ids(P, f.cid), ids(P, tail)), (f.ids[:2], f.ids[1:]))
            exact('redo split table', table(f, P), kept)
        # Join needs two distinct ends. Split leaves the joint welded.
        yield from execute('unweld_anchor', anchor=joint, curve=tail)
        other = ids(state()[1], tail)[0]
        check(label + ' unwelded', other != joint)
        yield from execute('weld', a=other, b=joint, mode='JOIN')
        P = state()[1]
        exact(label + ' joined', (tail in P.items, ids(P, f.cid)), (False, f.ids))
        disk = saved()
        exact(label + ' retained values', values(f, P)[:2], [DEFAULT, (2, 45, 1)])
        exact(label + ' saved values', values(f, disk), values(f, P))
        exact(label + ' saved table', table(f, disk), table(f, P))
        _, rings = live_rings(f)
        results.append((values(f, P), table(f, P), [[tuple(v) for v in ring] for ring in rings]))
    a, b = results
    exact('join with and without undo: anchor values', a[0], b[0])
    exact('join with and without undo: table by anchor index', a[1], b[1])
    check('join with and without undo: all live rings', a[2] == b[2], (len(a[2]), len(b[2])))


def symmetry():
    f = yield from fixture('Apply symmetry')
    rows = [(1.5, 30, .25), (.75, -45, .5), (2, 90, 1)]
    reversed_rows = [(s, -r, share) for s, r, share in rows]
    seed(f, rows)
    root, P = state()
    # Reopening can fit the plane to the middle of the lock.
    P.S.center.x = 0.
    P.items[f.gid].sym = {'on': True, 'axis': 'x'}
    commit(root, P, items=[f.gid])
    yield from redraw()
    _, P = state()
    before = set(P.items)
    axis = P.S.center.x
    distance = min(abs(P.anchors[aid].pos.x - axis) for aid in f.ids)
    check('lock clear of mirror plane', distance >= .25, f'distance {distance}, expected >= .25')
    yield from execute('apply_symmetry')
    P = saved()
    mirrors = [t for t in P.tubes() if t.id not in before]
    exact('one mirrored modifier', len(mirrors), 1)
    mirrored, = mirrors
    exact('symmetry switched off', P.items[f.gid].sym['on'], False)
    exact('source unchanged', values(f, P), rows)
    c = P.items[mirrored.src]
    ids = [a.id for a in c.anchors]
    check('mirror owns new anchors', set(ids).isdisjoint(f.ids))
    exact('mirrored table', mirrored.p['k'],
          {str(aid): {'s': s, 'r': r, 'f': v} for aid, (s, r, v) in zip(ids, reversed_rows)})
    for i, a in enumerate(c.anchors):
        close(f'mirrored x {i}', a.pos.x, 2 * axis - .5)
    exact('mirror preserves size and share, reverses tilt', m('core.tubeanchor').atAnchors(c, mirrored.p),
          reversed_rows)
    yield from undo()
    exact('undo symmetry removes copies', set(saved().items), before)
    exact('undo symmetry keeps original table', values(f), rows)

    # On the plane a mirrored Profile can share the original curve.
    root, P = state()
    P.S.center.x = .5
    P.items[f.gid].sym = {'on': True, 'axis': 'x'}
    commit(root, P, items=[f.gid])
    yield from redraw()
    _, P = state()
    for i, aid in enumerate(f.ids):
        close(f'anchor {i} on mirror plane', P.anchors[aid].pos.x, P.S.center.x)
    before = set(P.items)
    yield from execute('apply_symmetry')
    P = saved()
    mirrors = [t for t in P.tubes() if t.id not in before]
    exact('one on-plane mirrored modifier', len(mirrors), 1)
    mirrored, = mirrors
    exact('on-plane symmetry switched off', P.items[f.gid].sym['on'], False)
    exact('on-plane source unchanged', values(f, P), rows)
    exact('on-plane mirror shares source curve', mirrored.src, f.cid)
    exact('on-plane mirrored table', mirrored.p['k'],
          {str(aid): {'s': s, 'r': r, 'f': v} for aid, (s, r, v) in zip(f.ids, reversed_rows)})
    exact('on-plane mirror reverses tilt', m('core.tubeanchor').atAnchors(P.items[f.cid], mirrored.p),
          reversed_rows)
    yield from undo()
    exact('undo on-plane symmetry removes copies', set(saved().items), before)
    exact('undo on-plane symmetry keeps original table', values(f), rows)


def conversion():
    f = yield from fixture('Convert to Curves and Walls')
    _, ring = live_ring(f, 0)
    origin = Vector((.5, -.125, 0))
    rows = [(1, 30, 1), (1.5, 330, 1), (2, 630, 1)]
    seed(f, rows)
    yield from redraw()
    before = set(saved().items)
    yield from execute('convert_tube')
    P = saved()
    check('conversion removes source and modifier', f.cid not in P.items and f.tid not in P.items)
    created = [it for it in P.items.values() if it.id not in before]
    edges = [it for it in created if it.type == 'curve']
    walls = [it for it in created if it.type == 'surface']
    exact('Diamond edge and wall counts', (len(edges), len(walls)), (4, 4))
    exact('closed wall cycle', {(w.a, w.b) for w in walls},
          {(a.id, b.id) for a, b in zip(edges, edges[1:] + edges[:1])})
    # Eight intervals of 75 degrees each need two pieces apiece. Predict the
    # corners at those fractions from the plain ring and the linear gradients.
    def corner(base, t):
        a = math.radians(-30 - 600 * t)
        x, y = base.x, base.y
        return origin + Vector(((x * math.cos(a) - y * math.sin(a)) * (1 + t),
                                (x * math.sin(a) + y * math.cos(a)) * (1 + t), t))

    for j, edge in enumerate(edges):
        exact(f'edge {j} sections', len(edge.anchors), 17)
        base = ring[j] - origin
        errors = []
        for k, anchor in enumerate(edge.anchors):
            want = corner(base, k / 16)
            actual = Vector(m('blender.coords').to_blender(anchor.pos))
            errors.append((actual - want).length)
        close(f'edge {j} maximum section position error', max(errors), 0, 2e-6)
    yield from undo()
    exact('undo conversion restores per-anchor values', values(f, saved()), rows)


# 10. Failure after a real edit and a visible preview.
def drag_error():
    class Injected(RuntimeError):
        pass

    f = yield from fixture('Drag failure')
    seed(f, [DEFAULT, (1.25, 15, .5), DEFAULT])
    yield from choose([f.ids[1]])
    p = pixel(pivot(f))
    ops = m('blender.ops_tubeanchor')
    for kind in (SIZE, TILT):
        original, cl = tube(f).p, tube(f).cl
        before, params = text(), deepcopy(original)
        yield from start(kind, p)
        q = pixel(p, 35)
        yield from move(q)
        yield from redraw(12)
        wire(kind + ' before failure')
        check(kind + ' preview differs', tube(f).p != params and HEADERS[-1][0] is not None)
        calls = []
        make_wire, hook = ops._wire, sys.excepthook

        def fail_once(*args):
            calls.append(tube(f).p != params)
            if len(calls) == 1:
                raise Injected('expected failure during ' + kind)
            return make_wire(*args)

        def intercept(exc_type, exc, tb):
            if not isinstance(exc, Injected):
                hook(exc_type, exc, tb)

        with patch.object(sys, 'excepthook', intercept), patch.object(ops, '_wire', fail_once):
            yield from move(pixel(q, 15))
            yield from redraw()
        exact(kind + ' failed once after editing', calls, [True])
        cleared(kind + ' error')
        check(kind + ' settings and centre line restored', tube(f).p is original and tube(f).cl is cl)
        exact(kind + ' model rollback', tube(f).p, params)
        check(kind + ' error never wrote', text() == before)
        expect(f, kind + ' rollback', (1.25, 15, .5), disk=True)
        # Leave the error popup and dismiss it if it stayed open. The next
        # start() must see Tilt running after a single Ctrl+T.
        win = view3d()[1]
        away = pixel((win.width * .15, win.height * .8))
        yield from move(away)
        press('ESC', *away)
        yield from redraw()


# 11. Window screenshots at actual system scales, including the N panel.
def set_scale(target):
    prefs = bpy.context.preferences
    # The OS scale on the test monitor need not be 100%.
    for _ in range(5):
        if ui() == target:
            break
        prefs.view.ui_scale *= target / ui()
        yield from redraw(10)
    exact('system UI scale', ui(), target)


def scroll_top():
    side = region('UI')
    p = region_pixel(side, side.width * .45, side.height * .6)
    yield from move(p)
    for _ in range(30):
        ev('WHEELUPMOUSE', 'PRESS', *p)
    yield from redraw(8)


def frame_sidebar(f):
    yield from sidebar()
    side = region('UI')
    target = round(480 * ui())
    # The resize handle can fall on either side of the reported edge.
    for x in (-1, 0, 1, 2):
        if side.width >= target:
            break
        p = region_pixel(side, x, side.height / 2)
        q = pixel(p, side.width - target)
        yield from move(p)
        ev('LEFTMOUSE', 'PRESS', *p)
        yield from wait()
        yield from move(q)
        ev('LEFTMOUSE', 'RELEASE', *q)
        yield from redraw(10)
        side = region('UI')
    check('sidebar fits sheet', side.width >= 460 * ui(), f'width {side.width}, expected >= {460 * ui()}')
    yield from scroll_top()
    # Fold the Outliner header above Selection if it is open. The earlier
    # groups are still in the project, so scrolling past their rows by a
    # fixed number of ticks would depend on the preceding tests.
    outliner = m('blender.ops_outliner')
    with patch.object(outliner, 'draw_outliner', wraps=outliner.draw_outliner) as drawn:
        yield from redraw()
        if drawn.called:
            p = region_pixel(side, 55 * ui(), side.height - 15 * ui())
            yield from move(p)
            press('LEFTMOUSE', *p)
            yield from redraw(12)
        drawn.reset_mock()
        yield from scroll_top()
        check('Outliner folded above Selection', not drawn.called)
    yield from face(f)
    # Centre the curl in the portion of WINDOW left of the overlapping sidebar.
    win = view3d()[1]
    width = min(win.width, region('UI').x - win.x)
    span = abs(pivot(f, 2).y - pivot(f, 0).y)
    rv().view_distance *= span / (.62 * win.height)
    yield from redraw()
    span = abs(pivot(f, 2).y - pivot(f, 0).y)
    rv().view_location.x += (pivot(f).x - width / 2) * m('blender.coords').root_scale(state()[0]) / span
    yield from redraw()
    yield from move(pixel(pivot(f), -90 * ui()))


def shot(folder, name, scale):
    path = os.path.join(folder, f'{name}_{round(100 * scale)}.png')
    yield from redraw(8)
    exact(name + ' system.ui_scale', ui(), scale)
    exact(name + ' sidebar', region('UI').active_panel_category, 'HairMesh')
    with ov():
        result = bpy.ops.screen.screenshot(filepath=path, check_existing=False)
    check(name + ' screenshot', result == {'FINISHED'} and os.path.isfile(path) and os.path.getsize(path) > 0,
          (result, path))


def screenshots():
    folder = os.environ.get('HM_SHOTS')
    if not folder:
        return
    os.makedirs(folder, exist_ok=True)
    f = yield from fixture('Curls', curls=True, tip=True)
    root, P = state()
    P.items[f.xid].p.update(follow=True, followAmt=.5, followFrom=.25, spin=30,
                            d0=.5, d1=.5, d2=.5, d3=.5)
    seed(f, [DEFAULT, (1.25, 35, .75), DEFAULT])
    tool = m('blender.tool')
    with ov():
        tool.prefs.get(bpy.context).menu_tab = 'SELECTION'
        for key in ('anchor_shape', 'anchor_weld', 'anchor_transform', 'xmod_coil', 'xmod_turns', 'xmod_clip'):
            tool.set_block_open(bpy.context, key, False)
        for key in ('anchor_profile', 'xmod_shape'):
            tool.set_block_open(bpy.context, key, True)
    draw = tool.draw_item
    seen = set()

    def observe(layout, hm, item, width=None):
        draw(layout, hm, item, width)
        if item[0] == 'prop':
            seen.add(item[1])

    original = bpy.context.preferences.view.ui_scale
    try:
        for scale in (1., 1.5):
            yield from set_scale(scale)
            yield from choose([f.ids[1]])
            yield from frame_sidebar(f)
            with patch.object(tool, 'draw_item', observe):
                seen.clear()
                yield from shot(folder, 'anchor_sheet', scale)
                check('N panel drew the profile fields', {'tube_anchor_s', 'tube_anchor_r', 'tube_anchor_f'} <= seen,
                      sorted(seen))
                # Curls has its own sheet on D > Selection. Keep the HairMesh
                # tab visible behind it and the unrelated curl blocks folded.
                yield from choose(items=[f.xid])
                win = view3d()[1]
                p = (round((region('UI').x - win.x) * .5), round(win.height * .8))
                yield from move(p)
                seen.clear()
                press('D', *p)
                yield from redraw(10)
                check('Curls Shape drawn open', {'x_thick', 'x_follow_amt', 'x_follow_from', 'x_spin'} <= seen,
                      sorted(seen))
                yield from shot(folder, 'curls_shape', scale)
                press('ESC', *p)
                yield from redraw()
            yield from choose([f.ids[1]])
            yield from scroll_top()
            for kind, dx in ((SIZE, 65), (TILT, 115)):
                p = pixel(pivot(f))
                q = pixel(p, round(dx * scale))
                yield from start(kind, p)
                yield from move(q)
                value = 2 ** ((q[0] - p[0]) / (100 * scale)) if kind == SIZE else (q[0] - p[0]) * .5 / scale
                header(kind, value)
                wire(kind + ' screenshot')
                yield from shot(folder, 'drag_' + kind.lower(), scale)
                yield from finish('ESC', q)
    finally:
        bpy.context.preferences.view.ui_scale = original
    yield from redraw()


def insert_cancel():
    """A right-button insertion dragged away and cancelled leaves the written values as they were."""
    f = yield from fixture('Insert cancel')
    root, P = state()
    t = tube(f)
    t.p = {**t.p, 'k': {str(f.ids[0]): {'s': 1.}, str(f.ids[2]): {'s': 3.}}}
    t.dirty = True
    commit(root, P, anchors=[])
    yield from choose(items=[f.cid])                                # (a group's curves show while one is selected)
    before, saved = text(), json.dumps(tube(f).p, sort_keys=True)
    samples = [(x.p.x, x.p.y, x.p.z) for x in state()[1].items[f.cid].samples]
    p = pixel(project(m('core.vec3').V3(.5, .25, .125)))
    q = pixel(p, round(90 * ui()), 10)
    yield from move(p)
    ev('RIGHTMOUSE', 'PRESS', *p)
    yield from wait()
    exact('right button inserts an anchor', len(state()[1].items[f.cid].anchors), 4)
    yield from move(q)
    press('ESC', *q)
    yield from wait()
    ev('RIGHTMOUSE', 'RELEASE', *q)
    yield from redraw()
    exact('cancelled insertion removes the anchor', [a.id for a in state()[1].items[f.cid].anchors], f.ids)
    exact('cancelled insertion keeps the values', json.dumps(tube(f).p, sort_keys=True), saved)
    check('cancelled insertion writes no text', text() == before)
    exact('cancelled insertion restores the curve', [(x.p.x, x.p.y, x.p.z) for x in state()[1].items[f.cid].samples], samples)


def test():
    with observe_header():
        # Injected errors linger in the status bar and obscure the modal keys.
        for group in (thickness, tilt, selection, navigation, history, f9, sheet, sheet_button,
                      live_mesh, uneven_wire, curls, mixed_curls, extrude_end, insert_cancel, split_join, symmetry,
                      conversion, screenshots, drag_error):
            print('[LIVE] group', group.__name__, flush=True)
            try:
                yield from group()
            except Exception:
                check(group.__name__ + ' exception', False, traceback.format_exc())
                # Record the failure and let the remaining fixtures run.
                press('ESC')
                yield from redraw()
            if running():
                check(group.__name__ + ' stranded modal', False, running())
                press('ESC')
                yield from redraw()


run(test)
