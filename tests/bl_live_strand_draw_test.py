# SPDX-License-Identifier: GPL-3.0-or-later
# Fork (Nemy131/hairmesh) 1.2.0+fork.45: Draw > Strand in a real Blender window with simulated events. Blender 5.3.0 only:
#   powershell -ExecutionPolicy Bypass -File tests/run_live.ps1 -Test tests/bl_live_strand_draw_test.py -Log <log>
# HM_SHOTS: a folder for screenshots of the steps.
import json
import os
import sys
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from types import SimpleNamespace as NS

import bpy
from bpy_extras.view3d_utils import location_3d_to_region_2d
from mathutils import Quaternion

from hm_live import check, ev, m, ov, press, redo, redraw, run, saved, state, undo, view3d, wait

SHOTS = os.environ.get('HM_SHOTS')
HEADS = []                                                          # what live.header was given: (text, keys)
KEPT = {}                                                           # the last stroke as _stroke_curve got it


# ---------------- helpers (the Scene is read again every time: an undo frees it) ----------------

def HM():
    return bpy.context.scene.hairmesh


def BP():
    return bpy.context.window_manager.hairmesh_brush


def width_session():
    return m('blender.brush').running('LOCK')


def shot(name):
    if SHOTS:
        os.makedirs(SHOTS, exist_ok=True)
        with ov():
            bpy.ops.screen.screenshot(filepath=os.path.join(SHOTS, name + '.png'))


def text():
    return bpy.data.texts[state()[0]['hairmesh_text']].as_string()


def items():
    return set(state()[1].items)


def view(persp):
    rv = view3d()[0].spaces.active.region_3d
    rv.view_rotation = Quaternion((0.7071068, 0.7071068, 0, 0))     # (the front)
    rv.view_location = (0, 0, 0); rv.view_distance = 4.0
    rv.view_perspective = 'PERSP' if persp else 'ORTHO'
    yield from redraw()


def evw(region, t, value, x, y, **mods):
    """an event at region pixels, which may be past the region's edges"""
    bpy.context.window_manager.windows[0].event_simulate(type=t, value=value, x=region.x + round(x), y=region.y + round(y), **mods)


def stroke(points, during=None, end='release', region=None):
    """a left drag through `points` (px from the middle of the region); during(k, p): a generator of events after point k"""
    region = region or view3d()[1]
    pts = [(region.width / 2 + x, region.height / 2 + y) for x, y in points]
    evw(region, 'MOUSEMOVE', 'NOTHING', *pts[0]); yield from wait(4)
    evw(region, 'LEFTMOUSE', 'PRESS', *pts[0]); yield from wait(3)
    for k, p in enumerate(pts[1:]):
        evw(region, 'MOUSEMOVE', 'NOTHING', *p); yield from wait(1)
        if during is not None:
            yield from during(k, p)
    if end == 'esc':
        evw(region, 'ESC', 'PRESS', *pts[-1]); evw(region, 'ESC', 'RELEASE', *pts[-1]); yield from wait(4)
    evw(region, 'LEFTMOUSE', 'RELEASE', *pts[-1]); yield from wait(8)


def down(x=0, h=120, n=24):
    return [(x, h - 2 * h * i / n) for i in range(n + 1)]


def made_since(before):
    P = state()[1]; new = [P.items[i] for i in P.items if i not in before]
    return [i for i in new if i.type == 'curve'], [i for i in new if i.type == 'tube'], new


def radius_at(w, region=None, rv=None):
    """half the width the circle of `w` px asks for, over the middle of the last stroke"""
    BRU = m('blender.brush'); area, window = view3d()
    region = region or window; root, P = state()
    cam_dir, cam_pos, tan_half, ortho = BRU.view_frame(root, rv or area.spaces.active.region_3d)
    frame = NS(ortho=ortho, H=region.height, cam_pos=cam_pos, cam_dir=cam_dir, tan_half=tan_half)
    per = m('core.anchorbrush').worldPerPixelAt(frame, m('core.freehand').strokeMiddle(KEPT['pts']), P.S.scale)
    return m('core.lockdraw').strand_radius(w, m('blender.pick').ui_scale(bpy.context), per)


def as_wide(t, w, *where):
    return abs(m('core.strand_presets').halfWidth(state()[1], t) / radius_at(w, *where) - 1) < 1e-6


def lies(t, at=(0.0, 0.5)):
    """the cosine between the outer side of a Diamond Lock and the head's normal under it, the least of `at`"""
    P = state()[1]; nearest = m('blender.pick').head_outward(P); low = 1.0
    for ring in m('core.tube').ringsAt(P, t, P.items[t.src], list(at)):
        out = ring[3].clone().sub(ring[1]).normalize()
        low = min(low, out.dot(nearest(ring[1])[1]))
    return low


def quiet(name):
    """nothing of a stroke is left: the modal, the pencil, the pointer's claim"""
    running = m('blender.ops_draw')._running[0]; pencil = m('blender.draw').pencil; owners = list(m('blender.pointer').HOLD.owners)
    modals = [o.bl_idname for o in bpy.context.window_manager.windows[0].modal_operators if o.bl_idname == 'HAIRMESH_OT_draw_curve']
    check(f'{name}: nothing left running', running is None and pencil is None and 'draw' not in owners and not modals, f'{running} {pencil} {owners} {modals}')


def unchanged(name, t0, had):
    check(f'{name}: nothing made, the model as before', text() == t0 and items() == had, sorted(items() ^ had))
    quiet(name)


# ---------------- the parts ----------------

def setup():
    LIVE = m('blender.live'); OD = m('blender.ops_draw'); header = LIVE.header; made = OD.HAIRMESH_OT_draw_curve._stroke_curve

    def heard(area, said, keys=None, *a, **k):
        HEADS.append((said, keys))
        return header(area, said, keys, *a, **k)

    def kept(self, context, pts, normals):
        KEPT.update(pts=[p.clone() for p in pts], mode=self.mode)
        return made(self, context, pts, normals)
    LIVE.header = heard; OD.HAIRMESH_OT_draw_curve._stroke_curve = kept
    with ov():
        bpy.ops.mesh.primitive_uv_sphere_add(segments=48, ring_count=24, radius=1.0)
        bpy.context.object.scale = (0.8, 0.9, 1.0)
        bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
        r = bpy.ops.hairmesh.set_head()
        bpy.context.view_layer.objects.active = state()[0]
    check('the head is set', r == {'FINISHED'})
    yield from view(False)
    HM().subtool = 'DRAW'; HM().draw_mode = 'STRAND'
    with ov():
        bpy.ops.ed.undo_push(message='Strand mode')
    yield from redraw(10)
    ev('MOUSEMOVE', 'NOTHING'); yield from wait(6)
    op = width_session()
    check('Strand shows the width circle, its header names it', op is not None and op.mouse is not None and HEADS[-1][0].startswith('HairMesh Draw Strand'), HEADS[-1:])


def drag(persp, w):
    """one stroke: the width in the model and on the screen, undo, redo"""
    name = f'{"perspective" if persp else "orthographic"} {w} px'
    yield from view(persp)
    BP().lock_width = w; before = items(); SP = m('core.strand_presets'); OD = m('blender.ops_draw')

    def mid(k, p):
        if k == 12:
            o = width_session()
            check(f'{name}: the circle follows the stroke', o.mouse is not None and abs(o.mouse[1] - p[1]) < 1.5 and getattr(OD._running[0], 'mode', None) == 'STRAND', f'{o.mouse} {p}')
            shot(f'stroke_{persp}_{w}')
        yield
    yield from stroke(down(), mid)
    quiet(name)
    cs, ts, new = made_since(before)
    if not check(f'{name}: a curve and its modifier', len(cs) == len(ts) == 1 and len(new) == 2 and ts[0].src == cs[0].id, [i.type for i in new]):
        return
    c, t = cs[0], ts[0]
    check(f'{name}: 2R is the circle over the middle of the stroke', as_wide(t, w), f'{SP.halfWidth(state()[1], t)} / {radius_at(w)}')
    check(f'{name}: it lies on the head', lies(t) > 0.98, lies(t))
    check(f'{name}: few anchors, all smooth', len(c.anchors) <= 8 and all(a.smooth == 1 for a in c.anchors), len(c.anchors))
    check(f'{name}: the curve is the selection, the text has both', json.loads(HM().sel_curves) == [c.id] and {c.id, t.id} <= set(saved().items))
    # the strand is lifted towards the camera: in perspective it looks a little wider than the circle
    area, region = view3d(); rv = area.spaces.active.region_3d; ui = m('blender.pick').ui_scale(bpy.context)
    xs = [q.x for o in bpy.data.objects if o.get('hairmesh_type') == 'live' and o.type == 'MESH' for v in o.data.vertices
          if (q := location_3d_to_region_2d(region, rv, o.matrix_world @ v.co)) is not None]
    wide = max(xs, default=0) - min(xs, default=0)
    check(f'{name}: as wide on the screen', abs(wide / (w * ui) - 1) < (0.05 if persp else 0.02), f'{wide:.2f} of {w * ui:.2f} px')
    shot(f'made_{persp}_{w}')
    _root, P = yield from undo()
    check(f'{name}: one undo step takes it all', set(P.items) == before and HM().draw_mode == 'STRAND')
    _root, P = yield from redo()
    check(f'{name}: redo brings both back', {c.id, t.id} <= set(P.items) and as_wide(P.items[t.id], w))
    yield from undo()
    check(f'{name}: the circle lives through undo', width_session() is not None)


def keys_during():
    LD = m('core.lockdraw'); OD = m('blender.ops_draw')
    yield from view(False)
    BP().lock_width = 60; before = items(); seen = {}

    def keys(k, p):
        if k == 6:
            press('RIGHT_BRACKET', *p); yield from wait(3)
            seen['up'] = BP().lock_width; seen['header'] = HEADS[-1]
            press('LEFT_BRACKET', *p); yield from wait(3)
            seen['down'] = BP().lock_width
            press('RIGHT_BRACKET', *p); yield from wait(3)
            seen['w'] = BP().lock_width
        if k == 9:
            press('F', *p); yield from wait(2)
            seen['F'] = width_session().adjust
            ev('RIGHTMOUSE', 'PRESS', *p, ctrl=True); yield from wait(2)
            seen['Ctrl+RMB'] = width_session().adjust
            ev('RIGHTMOUSE', 'RELEASE', *p, ctrl=True); yield from wait(2)
            seen['on'] = OD._running[0] is not None
    yield from stroke(down(), keys)
    said, shown = seen['header']
    check('] and [ during the stroke change the width', seen['up'] == LD.bigger(60) and seen['down'] == LD.smaller(seen['up']), seen)
    check('the header keeps the keys of the stroke', f'{seen["up"]} px' in said and shown == OD.STRAND_KEYS and shown[0][1] == 'Release: Finish Strand', (said, shown))
    check('F and Ctrl+RMB do nothing during the stroke', seen['F'] is None and seen['Ctrl+RMB'] is None and seen['on'], seen)
    _cs, ts, _new = made_since(before)
    check('the width at the release counts', len(ts) == 1 and as_wide(ts[0], seen['w']))
    quiet('a stroke with keys')


def over_a_strand():
    """a second stroke across the strand of keys_during"""
    P = state()[1]; before = items(); low = P.items[P.tubes()[-1].src]
    where = [a.pos.toArray() for a in low.anchors]; ids = {a.id for a in low.anchors}
    yield from stroke([(-60 + 120 * i / 24, 110 - 220 * i / 24) for i in range(25)])
    cs, ts, new = made_since(before); P = state()[1]
    check('over a strand: its own curve and modifier', len(cs) == len(ts) == 1 and len(new) == 2)
    check('over a strand: nothing joined, the lower one untouched', not ids & {a.id for a in cs[0].anchors} and not any(getattr(a, 'att', None) for a in cs[0].anchors)
          and [a.pos.toArray() for a in P.items[low.id].anchors] == where)
    shot('over')


def between_strokes():
    had = items(); _a, region = view3d(); cx, cy = region.width // 2, region.height // 2
    ev('MOUSEMOVE', 'NOTHING', cx, cy); yield from wait(3)
    press('F', cx, cy); yield from wait(3)
    a = width_session().adjust
    ev('MOUSEMOVE', 'NOTHING', cx + 20, cy); yield from wait(3)
    press('LEFTMOUSE', cx + 20, cy); yield from wait(4)
    check('F between strokes sets the width, its click draws nothing', a is not None and a['what'] == 'lock_radial' and width_session().adjust is None and items() == had, a)
    press('LEFTMOUSE', cx, cy); yield from wait(5)
    check('a click makes nothing', items() == had); quiet('a click')


def dropped():
    """Esc, a changed mode, errors: nothing stays, and the next stroke works"""
    OD = m('blender.ops_draw'); SP = m('core.strand_presets'); cls = OD.HAIRMESH_OT_draw_curve
    t0 = text(); had = items()
    yield from stroke(down(), end='esc')
    unchanged('Esc', t0, had)
    check('Esc: still in Draw > Strand, the header of the circle back', HM().subtool == 'DRAW' and HM().draw_mode == 'STRAND' and HEADS[-1][0].startswith('HairMesh Draw Strand'), HEADS[-1])

    def change(k, _p):
        if k == 8:
            HM().draw_mode = 'LOCK'
        yield
    yield from stroke(down(), change)
    unchanged('the mode changed during a stroke', t0, had)
    HM().draw_mode = 'STRAND'; yield from wait(3)

    sample = cls._sample; calls = [0]

    def failing(at):
        calls[0] = 0

        def _sample(self, context, event):
            calls[0] += 1
            if calls[0] >= at:
                raise RuntimeError('test')
            return sample(self, context, event)
        return _sample
    for at, name in ((1, 'an error in _sample at the press'), (8, 'an error in _sample during the stroke')):
        cls._sample = failing(at)
        try:
            yield from stroke(down())
        finally:
            cls._sample = sample
        check(f'{name}: raised', calls[0] >= at, calls)
        unchanged(name, t0, had)
        yield from close_popup()

    build = SP.build

    def bad(*a, **k):
        build(*a, **k)
        raise RuntimeError('test')
    SP.build = bad
    try:
        yield from stroke(down())
    finally:
        SP.build = build
    unchanged('an error while the strand is made', t0, had)
    yield from close_popup()
    LIVE = m('blender.live'); update = LIVE.update; picked = HM().sel_curves; calls[0] = 0

    def once(*a, **k):
        update(*a, **k); calls[0] += 1
        if calls[0] == 1:
            raise RuntimeError('test')
    LIVE.update = once
    try:
        yield from stroke(down())
    finally:
        LIVE.update = update
    check('an error after the strand was saved: raised, the selection as before', calls[0] == 2 and HM().sel_curves == picked, f'{calls} {picked} {HM().sel_curves}')
    unchanged('an error after the strand was saved', t0, had)
    yield from close_popup()
    check('the circle is still there', width_session() is not None)
    yield from stroke(down())
    check('the next stroke works', len(items()) == len(had) + 2); quiet('the next stroke')


def close_popup():
    """an ERROR report opens a pop-up at the cursor: a click beside it closes it, as it would for any operator"""
    evw(view3d()[1], 'MOUSEMOVE', 'NOTHING', 300, 80); yield from wait(6)
    press('LEFTMOUSE', 300, 80); yield from wait(6)


def modes():
    HM().draw_mode = 'STRAND'; yield from redraw()
    op = width_session()
    for mode, name in (('LOCK', 'Lock'), ('STRAND', 'Strand'), ('LOCK', 'Lock'), ('STRAND', 'Strand')):
        HM().draw_mode = mode; yield from redraw()
        check(f'to {name}: the same circle, its header', width_session() is op and HEADS[-1][0].startswith(f'HairMesh Draw {name}'), HEADS[-1][0])
    region = view3d()[1]; cx, cy = region.width // 2, region.height // 2
    with ov():
        bpy.ops.ed.undo_push(message='Strand')
        HM().draw_mode = 'LOCK'; bpy.ops.ed.undo_push(message='Lock')
    yield from undo()
    ev('MOUSEMOVE', 'NOTHING', cx + 10, cy); yield from wait(4)
    check('undo of the mode: the header follows', HM().draw_mode == 'STRAND' and width_session() is not None and HEADS[-1][0].startswith('HairMesh Draw Strand'), HEADS[-1][0])
    before = items()
    HM().draw_mode = 'LOCK'; yield from redraw()
    for y in (90, 0, -90):
        ev('MOUSEMOVE', 'NOTHING', cx + 100, cy + y); yield from wait(3)
        press('LEFTMOUSE', cx + 100, cy + y); yield from wait(4)
    press('RET', cx + 100, cy - 90); yield from wait(6)
    cs, ts, _new = made_since(before)
    check('Lock still draws a flat lock', len(cs) == 1 and not ts and bool(cs[0].rib) and len(cs[0].anchors) == 3, [c.name for c in cs])
    before = items()
    HM().draw_mode = 'FREEHAND'; yield from redraw()
    check('Freehand has no circle', width_session() is None)
    yield from stroke(down(170))
    cs, ts, new = made_since(before)
    check('Freehand still draws a plain curve', len(cs) == len(new) == 1 and KEPT['mode'] is None, [i.type for i in new])
    HM().draw_mode = 'STRAND'; yield from redraw(10)
    check('back to Strand: the circle again', width_session() is not None)


def quad_view():
    """a stroke that leaves its quarter goes on in it; the circle then follows to the next quarter"""
    area, _region = view3d()
    with ov():
        bpy.ops.screen.region_quadview()
    yield from wait(10)
    quads = [r for r in area.regions if r.type == 'WINDOW']
    check('quad view: four regions', len(quads) == 4)
    for i, q in enumerate(quads):
        for other in range(4):
            if other != i and abs(quads[other].x - q.x) < 5:
                break
        up = 1 if quads[other].y > q.y else -1
        before = items(); evw(q, 'MOUSEMOVE', 'NOTHING', q.width / 2, q.height / 2); yield from wait(8)
        inside = {}

        def over(k, p, q=q):
            if p[1] < 0 or p[1] > q.height:
                inside.setdefault('out', width_session().region_ptr == q.as_pointer())
            yield
        yield from stroke([(20, up * (-60 + (q.height / 2 + 100) * k / 20)) for k in range(21)], over, region=q)
        cs, ts, new = made_since(before)
        check(f'quad view {i + 1}: a stroke into another quarter makes one strand', inside.get('out') and len(cs) == len(ts) == 1 and len(new) == 2, f'{inside} {[x.type for x in new]}')
        if ts:
            check(f'quad view {i + 1}: as wide as its own circle', as_wide(ts[0], BP().lock_width, q, q.data))
        quiet(f'quad view {i + 1}')
        q2 = quads[other]
        evw(q2, 'MOUSEMOVE', 'NOTHING', q2.width / 2, q2.height / 2); yield from wait(10)
        op = width_session()
        check(f'quad view {i + 1}: then the circle is in the other quarter', op is not None and op.region_ptr == q2.as_pointer())
        if i == 0:
            shot('quad')
    with ov():
        bpy.ops.screen.region_quadview()
    yield from wait(10)
    yield from view(False)


def pages():
    T = m('blender.tool'); OD = m('blender.ops_draw'); PR = m('blender.ops_profile')
    _root, P = state(); t = P.tubes()[-1]
    for mode in ('ANCHORS', 'FREEHAND', 'LOCK', 'STRAND'):
        HM().draw_mode = mode
        with ov():
            rows = OD.draw_tool_rows(bpy.context, P, T.ROOM); where = T.how_to(bpy.context)[0]
            broken = T.stacked(bpy.context, rows), T.clipped(bpy.context, rows, T.ROOM)
        check(f'the page of {mode}: its rows fit', broken == ([], []) or not any(broken), broken)
        check(f'the page of {mode}: its How To', mode == 'ANCHORS' or where == f'Draw > {mode.title()}', where)
    with ov():
        rows = PR.tube_rows(bpy.context, P, t, T.ROOM)
        check('the sheet: its rows fit', not T.clipped(bpy.context, rows, T.ROOM))
    # drawn for real: the D with the page, then with the sheet of a modifier; a draw that raises is in sys.excepthook's list
    region = view3d()[1]; x, y = region.width // 2, region.height // 2; prefs = m('blender.prefs').get(bpy.context)
    drawn = []; page = OD.draw_tool_rows; sheet = PR.tube_rows
    OD.draw_tool_rows = lambda *a, **k: (drawn.append('page'), page(*a, **k))[1]
    PR.tube_rows = lambda *a, **k: (drawn.append('sheet'), sheet(*a, **k))[1]
    try:
        for tab, what in (('SELECTION', 'page'), ('MODIFIERS', 'sheet')):
            m('blender.select').store(HM(), m('core.selection').Selection([t.id], []))
            prefs.menu_tab = tab; bpy.context.scene.hairmesh_profile.mod_tab = 'PROFILE'; yield from redraw()
            ev('MOUSEMOVE', 'NOTHING', x, y); yield from wait(4)
            press('D', x, y); yield from wait(12)
            shot(f'menu_{what}')
            press('ESC', x, y); yield from wait(6)
            check(f'the D drew the {what}', what in drawn, sorted(set(drawn)))
    finally:
        OD.draw_tool_rows = page; PR.tube_rows = sheet
    prefs.menu_tab = 'SELECTION'; HM().subtool = 'DRAW'; HM().draw_mode = 'STRAND'; yield from redraw(10)


def save_and_draw():
    """a strand changed and saved as a preset; the next stroke is that strand"""
    TB = m('core.tube'); SP = m('core.strand_presets')
    root, P = state(); t = P.tubes()[-1]
    t.p.update(rot1=t.p['rot1'] + 30, r2=t.p['r2'] * 0.5, tipLen=0.6); t.profile = TB.builtinProfile('Quad')
    x = TB.newExtra(P, t, 'twist'); x.p['deg'] = 120; t.dirty = True
    m('blender.session').save_project(root, P)
    with ov():
        m('blender.select').store(HM(), m('core.selection').Selection([t.id], []))
        bpy.ops.ed.undo_push(message='Fixture')
        r = bpy.ops.hairmesh.save_strand_preset('EXEC_DEFAULT', True, name='Mine')
        check('saved and picked', r == {'FINISHED'} and bpy.context.scene.hairmesh_profile.strand_preset == 'Mine', r)
    yield from redraw(10)
    BP().lock_width = 80; before = items()
    yield from stroke(down(60)); _root, P = state()
    cs, ts, new = made_since(before)
    ok = check('drawn with the saved preset: the strand and its Extra', len(cs) == len(ts) == 1 and len(new) == 3 and [e.kind for e in TB.extrasOf(P, ts[0])] == ['twist'], [i.type for i in new])
    if ok:
        q = SP.find('Mine', m('blender.prefs').strand_presets(bpy.context))
        check('its section, tip and width', ts[0].profile == q['profs'][0] and ts[0].p['tipLen'] == 0.6 and as_wide(ts[0], 80))
    shot('saved_preset')
    yield from undo()
    check('one undo step, the pick stays', items() == before and bpy.context.scene.hairmesh_profile.strand_preset == 'Mine')
    yield from redo()
    check('redo', len(items()) == len(before) + 3)


def test():
    yield from setup()
    for persp in (False, True):
        for w in (60, 100):
            yield from drag(persp, w)
    yield from keys_during()
    yield from over_a_strand()
    yield from between_strokes()
    yield from dropped()
    yield from modes()
    yield from quad_view()
    yield from pages()
    yield from save_and_draw()
    HM().subtool = 'SELECT'; yield from redraw(8)
    check('leaving Draw ends the circle', width_session() is None)


run(test)
