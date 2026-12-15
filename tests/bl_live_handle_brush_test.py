# SPDX-License-Identifier: GPL-3.0-or-later
# Fork (Nemy131/hairmesh) fork.25: Handles and Anchors in the same Brush session. Blender 5.3.0:
#   powershell -ExecutionPolicy Bypass -File tests/run_live.ps1 -Test tests/bl_live_handle_brush_test.py -Log <log>
# HM_SRC: the add-on, HM_EXAMPLE: Wolfcut (optional), HM_SHOTS: screenshot folder (optional).
# Without an example, import a small project made with the same file writer.
import sys
sys.dont_write_bytecode = True
import importlib
import math
import os
import shutil
import tempfile
from unittest.mock import patch
import traceback

import bpy

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.environ.get('HM_SRC') or os.path.join(os.path.dirname(HERE), 'hairmesh')
EXAMPLE = os.environ.get('HM_EXAMPLE')
REPO_MOD = 'handlebrush_test'
OUR = f'bl_ext.{REPO_MOD}.hairmesh'

bpy.context.preferences.use_preferences_save = False
bpy.context.preferences.view.smooth_view = 0
RESULTS = []
ERRORS = []
TMP = None


def log(*a):
    print('[LIVE]', ' '.join(str(x) for x in a), flush=True)


def check(name, ok, detail=''):
    RESULTS.append((bool(ok), name))
    print('[LIVE]', 'PASS' if ok else 'FAIL', name, '|', detail, flush=True)
    return ok


_hook0 = sys.excepthook


def _hook(t, v, tb):
    ERRORS.append(''.join(traceback.format_exception(t, v, tb)))
    _hook0(t, v, tb)


sys.excepthook = _hook

wm = bpy.context.window_manager
win = wm.windows[0]


def wait(n=3):
    for _ in range(n):
        yield


def view3d():
    areas = [a for a in win.screen.areas if a.type == 'VIEW_3D']
    area = max(areas, key=lambda a: a.width * a.height)
    return area, next(r for r in area.regions if r.type == 'WINDOW')


def ov(**kw):
    area, region = view3d()
    return bpy.context.temp_override(window=win, area=area, region=region, **kw)


def m(name):
    return importlib.import_module(f'{OUR}.{name}')


def ev(t, v, x, y, **k):
    """x, y: region pixels"""
    _a, r = view3d()
    win.event_simulate(type=t, value=v, x=int(round(r.x + x)), y=int(round(r.y + y)), **k)


def setup():
    global TMP
    TMP = tempfile.mkdtemp(prefix='handlebrush_', dir=HERE)
    shutil.copytree(SRC, os.path.join(TMP, 'hairmesh'), ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    repo = bpy.context.preferences.extensions.repos.new(name=REPO_MOD, module=REPO_MOD, custom_directory=TMP, source='USER')
    if hasattr(repo, 'use_custom_directory'):
        repo.use_custom_directory = True
    with ov():
        bpy.ops.preferences.addon_enable(module=OUR)
    return OUR in bpy.context.preferences.addons


def project_state():
    """(root, P, projector) now (the project is parsed again after an undo: anchors by id)"""
    session = m('blender.session'); pick = m('blender.pick')
    with ov():
        root = session.find_root(bpy.context)
    if root is None:                                                # (after some undos nothing is active: the scene's only root)
        root = next(o for o in bpy.context.scene.objects if o.get('hairmesh_text'))
        bpy.context.view_layer.objects.active = root
    P = session.get_project(root)
    _a, r = view3d()
    proj = pick.region_projector(r, _a.spaces.active.region_3d, root.matrix_world)
    return root, P, proj


def frame_on(root, aid, size_px, world_len):
    """(a generator) the view centred on the anchor, zoomed so that world_len spans about size_px across the screen"""
    from mathutils import Vector
    coords = m('blender.coords')
    area, region = view3d()
    rv = area.spaces.active.region_3d
    rv.view_perspective = 'ORTHO'
    for _ in range(8):
        _r, P_, _p = project_state()
        p = P_.anchors[aid].pos
        rv.view_location = root.matrix_world @ Vector(coords.to_blender(p))
        area.tag_redraw()
        yield from wait(4)
        _r, P_, proj = project_state()
        a = proj(p)
        # the screen's own x direction, in the model: two points a world_len apart across the view
        right = rv.view_rotation @ Vector((1, 0, 0))
        q = root.matrix_world @ Vector(coords.to_blender(p)) + right * world_len * root.matrix_world.to_scale()[0]
        b = proj(m('core.vec3').V3(*coords.from_blender(*(root.matrix_world.inverted() @ q))))
        if a is None or b is None:
            log('frame_on: no projection', a, b); break
        got = math.hypot(b[0] - a[0], b[1] - a[1])
        if abs(got / size_px - 1) < 0.05:
            break
        rv.view_distance *= max(0.05, min(20.0, got / size_px))


SHOTS = os.environ.get('HM_SHOTS')


def shot(name):
    if SHOTS:
        os.makedirs(SHOTS, exist_ok=True)
        with ov():
            bpy.ops.screen.screenshot_area(filepath=os.path.join(SHOTS, name + '.png'))


def choose(P):
    """an interior anchor of one hair curve (no other curve through it), not a crown's, with long segments on both sides
    and a bend (the handles show well)"""
    HE = m('core.handleedit'); OS = m('core.ownslide')
    best = None
    for c in P.curves():
        if c.closed or not HE.editable(c) or OS._crown_curve(P, c) or len(c.anchors) < 4:
            continue
        for k in range(1, len(c.anchors) - 1):
            a = c.anchors[k]
            if len(P.anchor_curves().get(a.id, ())) != 1 or a.att is not None or not HE.can_edit(P, a):
                continue
            def flat(p, q):                                         # (the front view: the X / Y plane of the model, depth left out)
                return math.hypot(p.pos.x - q.pos.x, p.pos.y - q.pos.y)
            l0 = flat(a, c.anchors[k - 1]); l1 = flat(a, c.anchors[k + 1])
            if a.pos.z < P.S.center.z:                                  # (the front of the head: in sight in the front view)
                continue
            score = min(l0, l1)
            if best is None or score > best[0]:
                best = (score, c.id, a.id)
    return best


def offsets(P, cid, aid):
    from_c = m('core.curves')
    c = P.items[cid]; a = P.anchors[aid]
    H = from_c.curveHandles(P, c, [x.id for x in c.anchors].index(aid))
    return H['hin'].clone().sub(a.pos), H['hout'].clone().sub(a.pos)


def example():
    if EXAMPLE:
        return EXAMPLE
    edit = m('core.edit'); V3 = m('core.vec3').V3
    P = edit.new_project()
    c = edit.makeCurve(P, None)
    c.anchors = [edit.newAnchor(P, V3(x, y, 0.1)) for x, y in ((-0.4, 0.3), (-0.2, 0.5), (0.1, 0.6), (0.3, 0.4))]
    P.gen += 1
    path = os.path.join(TMP, 'handles.hairmesh')
    m('core.hairmesh_io').write_project(path, P)
    return path


class Forward:
    """Observe the brush module's undo pushes, forwarding every call to the real Blender operator."""
    def __init__(self, obj, **attrs):
        self.obj = obj
        self.__dict__.update(attrs)

    def __getattr__(self, key):
        return getattr(self.obj, key)


def stroke(x, y, dx, dy, esc=False, screenshot=None, **mods):
    ev('MOUSEMOVE', 'NOTHING', x, y, **mods); yield from wait(4)
    ev('LEFTMOUSE', 'PRESS', x, y, **mods); yield from wait(3)
    for i in range(1, 5):
        ev('MOUSEMOVE', 'NOTHING', x + dx * i / 4, y + dy * i / 4, **mods); yield from wait(3)
    if screenshot:
        shot(screenshot)
    if esc:
        ev('ESC', 'PRESS', x + dx, y + dy); ev('ESC', 'RELEASE', x + dx, y + dy); yield from wait(5)
        op = m('blender.brush').running('ANCHOR')
        check('Esc ends the stroke before LMB release', op is not None and op.stroke is None)
    ev('LEFTMOUSE', 'RELEASE', x + dx, y + dy, **mods); yield from wait(10)


def geometry(P):
    HE = m('core.handleedit')
    return {a.id: (a.pos.clone(), a.man, {h.nb.id: h.pos for h in HE.handles_of(P, a)}) for a in P.anchors.values()}


def unchanged(P, before):
    now = geometry(P)
    if now.keys() != before.keys():
        return False
    for aid, (p, man, tips) in before.items():
        q, manual, current = now[aid]
        if not p.equals(q) or man != manual or tips.keys() != current.keys() or any(not t.equals(current[k]) for k, t in tips.items()):
            return False
    return True


def mirror_pair(root, P):
    """A known X pair in front of either project, with room for both sides in the same viewport."""
    edit = m('core.edit'); V3 = m('core.vec3').V3
    curves = []
    for sign in (1, -1):
        c = edit.makeCurve(P, None)
        c.anchors = [edit.newAnchor(P, P.S.center.clone().add(V3(sign * x, y, 0.7).multiplyScalar(P.S.scale)))
                     for x, y in ((0.20, -0.20), (0.14, 0), (0.20, 0.20))]
        curves.append(c)
    P.gen += 1
    m('core.curves').rebuild_dirty(P)
    m('blender.session').save_project(root, P)
    m('blender.select').store(bpy.context.scene.hairmesh, m('core.selection').Selection([], [curves[0].anchors[1].id]))
    return curves


def gen_main():
    if not check('Enable the add-on copy', setup()):
        return
    yield from wait(5)
    area, region = view3d()
    x, y = region.width // 2, region.height // 2
    for _ in range(2):
        ev('ESC', 'PRESS', x, y); ev('ESC', 'RELEASE', x, y); yield from wait(5)
    with ov():
        result = bpy.ops.hairmesh.import_project(filepath=example())
    if not check('Import project', result == {'FINISHED'}, result):
        return
    yield from wait(5)
    brush = m('blender.brush'); handles = m('blender.handles')
    with ov():
        bpy.ops.wm.tool_set_by_id(name=m('blender.tool').TOOL_ID)
        bpy.ops.view3d.view_axis(type='FRONT')
        bpy.ops.view3d.view_all()
    hm = bpy.context.scene.hairmesh
    hm.subtool = 'SELECT'
    yield from wait(8)
    root, P, proj = project_state()
    picked = choose(P)
    if not check('Find an interior anchor', picked is not None, picked):
        return
    _, cid, aid = picked
    c = P.items[cid]; k = c.anchors.index(P.anchors[aid])
    span = c.anchors[k - 1].pos.distanceTo(c.anchors[k + 1].pos)
    yield from frame_on(root, aid, 650, span)
    m('blender.select').store(hm, m('core.selection').Selection([], [aid]))
    yield from wait(6)
    hm.subtool = 'BRUSH'; yield from wait(10)
    ev('MOUSEMOVE', 'NOTHING', x, y); yield from wait(6)
    if brush.running('ANCHOR') is None:
        with ov():
            bpy.ops.hairmesh.brush('INVOKE_DEFAULT', kind='ANCHOR')
        yield from wait(6)
    if not check('Brush session started', brush.running('ANCHOR') is not None):
        return
    bp = wm.hairmesh_brush
    check('Anchors is the default', bp.brush_anchor_target == 'ANCHORS')
    bp.brush_anchor_mode = 'SCREEN'; bp.brush_anchor_limit = 'ANCHORS'
    bp.brush_radius = 65; bp.brush_hardness = 1; bp.brush_mirror = False
    bp.brush_anchor_target = 'HANDLES'
    yield from wait(6)
    root, P, proj = project_state()
    a = P.anchors[aid]; pos = a.pos.clone()
    h = next(h for h in m('core.handleedit').handles_of(P, a) if h.side == 'out')
    sx, sy = proj(h.pos)[:2]; tx, ty = sx + 36, sy + 48
    before = offsets(P, cid, aid)
    with ov():
        bpy.ops.ed.undo_push(message='Handle Brush test start')
    yield from wait(3)
    pushes = []; seen = set(); during = set()
    orig_draw = handles.draw_brush

    def draw(ctx, root, P, items, *args):
        op = brush.running('ANCHOR')
        found = during if op is not None and op.stroke and op.stroke['changed'] else seen
        found.update((hd.a.id, hd.nb.id, state) for hd, state in items)
        return orig_draw(ctx, root, P, items, *args)

    def push(**kw):
        result = bpy.ops.ed.undo_push(**kw)
        if result == {'FINISHED'}:
            pushes.append(kw['message'])
        return result

    ed = Forward(bpy.ops.ed, undo_push=push)
    observed = Forward(bpy, ops=Forward(bpy.ops, ed=ed))
    with patch.object(brush, 'bpy', observed), patch.object(handles, 'draw_brush', draw):
        ev('MOUSEMOVE', 'NOTHING', sx, sy); yield from wait(8)
        check('Hot tip in the viewport before press', (aid, h.nb.id, 'hot') in seen, seen)
        shot('handles_before')
        seen.clear()
        yield from stroke(sx, sy, 36, 48)
        check('Hot tip during stroke', (aid, h.nb.id, 'hot') in during, during)
        check('Hot tip after release', (aid, h.nb.id, 'hot') in seen, seen)
        shot('handles_after')
    _r, P, proj = project_state()
    after = offsets(P, cid, aid)
    tip = proj(P.anchors[aid].pos.clone().add(after[1]))
    check('Handle follows drag', after[1].distanceTo(before[1]) > 1e-9 and math.hypot(tip[0] - tx, tip[1] - ty) < 2, tip)
    u, v = (t.clone().normalize() for t in after)
    check('Opposite stays aligned at its original length', u.add(v).length() < 1e-4
          and abs(after[0].length() - before[0].length()) < 1e-9)
    check('Brushed anchor stays in place and becomes manual', P.anchors[aid].pos.equals(pos) and P.anchors[aid].man)
    check('One Handle Brush undo step', pushes == ['HairMesh Handle Brush'], pushes)
    ev('LEFT_CTRL', 'PRESS', tx, ty, ctrl=True)
    ev('Z', 'PRESS', tx, ty, ctrl=True); ev('Z', 'RELEASE', tx, ty, ctrl=True)
    ev('LEFT_CTRL', 'RELEASE', tx, ty); yield from wait(12)
    _r, P, proj = project_state()
    restored = offsets(P, cid, aid)
    check('One Ctrl+Z restores both handles and the flag', not P.anchors[aid].man and P.anchors[aid].pos.equals(pos)
          and all(x.distanceTo(y) < 1e-9 for x, y in zip(before, restored)))
    bp = wm.hairmesh_brush
    bp.brush_anchor_target = 'HANDLES'
    with patch.object(brush, 'bpy', observed), patch.object(handles, 'draw_brush', draw):
        for mods in (dict(shift=True, alt=True), dict(shift=True, ctrl=True, alt=True), dict(ctrl=True, alt=True)):
            pushes.clear()
            state = geometry(P)
            sx, sy = proj(pos.clone().add(restored[1]))[:2]         # (a press the brush leaves alone pans the view)
            yield from stroke(sx, sy, 30, 20, **mods)
            root, P, proj = project_state()
            check('No edits with ' + '+'.join(mods), unchanged(P, state) and not pushes, pushes)

        pushes.clear()
        sx, sy = proj(pos.clone().add(restored[1]))[:2]
        yield from stroke(sx, sy, 30, 20, shift=True, ctrl=True)
        root, P, proj = project_state()
        moved = offsets(P, cid, aid)
        check('Ctrl+Shift moves handles with Handles selected', pushes == ['HairMesh Handle Brush']
              and P.anchors[aid].pos.equals(pos) and moved[1].distanceTo(restored[1]) > 1e-9, pushes)

        pushes.clear()
        sx, sy = proj(pos.clone().add(moved[1]))[:2]
        yield from stroke(sx, sy, 36, 48, esc=True)
        root, P, proj = project_state()
        check('Esc commits the handle stroke once', pushes == ['HairMesh Handle Brush'] and P.anchors[aid].man
              and offsets(P, cid, aid)[1].distanceTo(moved[1]) > 1e-9, pushes)

        pushes.clear()
        bp.brush_anchor_target = 'ANCHORS'
        yield from wait(5)
        ax, ay = proj(P.anchors[aid].pos)[:2]
        yield from stroke(ax, ay, 30, 15)
        root, P, proj = project_state()
        check('Anchors still moves the anchor', P.anchors[aid].pos.distanceTo(pos) > 1e-9)
        check('One Anchors undo step', pushes == ['HairMesh Brush'], pushes)

        c, other = mirror_pair(root, P)
        a = c.anchors[1]; b = other.anchors[1]
        bp.brush_anchor_target = 'HANDLES'; bp.brush_radius = 32
        bp.brush_mirror_axis = 'X'; bp.brush_mirror = True
        yield from frame_on(root, a.id, 340, a.pos.distanceTo(b.pos))
        yield from wait(5)
        root, P, proj = project_state()
        p = offsets(P, c.id, a.id)[1]; q = offsets(P, other.id, b.id)[1]
        sx, sy = proj(a.pos.clone().add(p))[:2]
        during.clear()
        yield from stroke(sx, sy, 30, 20, screenshot='handles_mirror')
        root, P, proj = project_state()
        d = offsets(P, c.id, a.id)[1].sub(p)
        d.x = -d.x
        check('Mirror X reflects the handle delta', d.length() > 1e-9
              and offsets(P, other.id, b.id)[1].sub(q).distanceTo(d) < 1e-9)
        check('Both sides hot during Mirror', all((x.anchors[1].id, x.anchors[2].id, 'hot') in during for x in (c, other)), during)

        bp.brush_mirror = False
        HE = m('core.handleedit')
        h = next(h for h in HE.handles_of(P, a) if h.side == 'out')
        target = h.pos.clone().add(m('core.vec3').V3(0.06 * P.S.scale, 0, 0))
        HE.drag(P, HE.begin(P, h), target, corner=True)
        m('blender.session').save_project(root, P)
        yield from wait(5)
        old = offsets(P, c.id, a.id)
        yield from stroke(*proj(target)[:2], 24, 12)
        root, P, proj = project_state()
        u, v = offsets(P, c.id, a.id)
        check('Corner keeps its opposite independent', u.distanceTo(old[0]) < 1e-9 and v.distanceTo(old[1]) > 1e-9
              and u.normalize().dot(v.normalize()) > -math.cos(math.radians(1)))
    bpy.context.scene.hairmesh.subtool = 'SELECT'
    yield from wait(5)


def gen_all():
    try:
        yield from gen_main()
    except Exception:
        check('예외 없음', False, traceback.format_exc().replace('\n', ' / '))
    check('처리되지 않은 예외 0건', not ERRORS, ' || '.join(e[-400:] for e in ERRORS))
    yield


G = gen_all()


def finish():
    failed = [n for ok, n in RESULTS if not ok]
    if not RESULTS:
        failed = ['no checks ran']
    print(f'[LIVE] SUMMARY 통과 {len(RESULTS) - len(failed)} / 실패 {len(failed)}', flush=True)
    for n in failed:
        print(f'[LIVE]   failed: {n}', flush=True)
    if TMP and os.path.isdir(TMP):
        shutil.rmtree(TMP, ignore_errors=True)
    sys.stdout.flush(); sys.stderr.flush()
    os._exit(1 if failed else 0)


BUSY = [False]


def tick():
    if BUSY[0]:
        return 0.05                                                 # (an operator the test runs ran the timers again)
    BUSY[0] = True
    try:
        next(G)
        return 0.05
    except StopIteration:
        finish()
    except Exception:
        check('예외 없음(tick)', False, traceback.format_exc().replace('\n', ' / '))
        finish()
    finally:
        BUSY[0] = False
    return None


bpy.app.timers.register(tick, first_interval=1.0, persistent=True)
