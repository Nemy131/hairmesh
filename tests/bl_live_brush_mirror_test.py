# SPDX-License-Identifier: GPL-3.0-or-later
# Fork (Nemy131/hairmesh) 1.2.0+fork.14: live test of the anchor Brush's Mirror in a real Blender window with simulated
# events: on the Wolfcut example, Bang_05's Symmetry is applied (two real halves), then a stroke over one half moves the
# mirrored anchors of the other, mirrored (X negated); with the Mirror off they stay. Blender 5.3.0 only:
#   powershell -ExecutionPolicy Bypass -File tests/run_live.ps1 -Test tests/bl_live_brush_mirror_test.py -Log <log>
# HM_SHOTS = a folder for screenshots (optional).
# Environment: HM_SRC = the hairmesh add-on folder (default: ../hairmesh), HM_EXAMPLE = the Wolfcut .hairmesh.
# The add-on is copied into a temporary extension repository and enabled from there; preferences are never saved.
import sys
sys.dont_write_bytecode = True
import importlib
import os
import shutil
import tempfile
import traceback

import bpy

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.environ.get('HM_SRC') or os.path.join(os.path.dirname(HERE), 'hairmesh')
EXAMPLE = os.environ.get('HM_EXAMPLE') or r'D:\work\아무거나\ZN\Stylized HairMesh Creator HTML V1.0.2\Examples\ExampleProject-Wolfcut.hairmesh'
REPO_MOD = 'brushmirror_test'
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
    TMP = tempfile.mkdtemp(prefix='brushmirror_')
    shutil.copytree(SRC, os.path.join(TMP, 'hairmesh'), ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    repo = bpy.context.preferences.extensions.repos.new(name=REPO_MOD, module=REPO_MOD, custom_directory=TMP, source='USER')
    if hasattr(repo, 'use_custom_directory'):
        repo.use_custom_directory = True
    with ov():
        bpy.ops.preferences.addon_enable(module=OUR)
    return OUR in bpy.context.preferences.addons


def root_and_P():
    session = m('blender.session')
    with ov():
        root = session.find_root(bpy.context)
    if root is None:
        root = next(o for o in bpy.context.scene.objects if o.get('hairmesh_text'))
        bpy.context.view_layer.objects.active = root
    return root, session.get_project(root)


def text_sig():
    root, _P = root_and_P()
    return root.get('hairmesh_text')


def op():
    return m('blender.brush').STATE.get('op')


def bp():
    return wm.hairmesh_brush



def positions():
    _root, P = root_and_P()
    return {a.id: (a.pos.x, a.pos.y, a.pos.z) for c in P.curves() for a in c.anchors}


def moved(before, after):
    return {i for i, p in after.items() if i in before and max(abs(p[k] - before[i][k]) for k in range(3)) > 1e-6}


def stroke(x, y, dx=40, dy=0):
    ev('MOUSEMOVE', 'NOTHING', x, y); yield from wait(3)
    ev('LEFTMOUSE', 'PRESS', x, y); yield from wait(3)
    for k in range(1, 5):
        ev('MOUSEMOVE', 'NOTHING', x + dx * k / 4, y + dy * k / 4); yield from wait(2)
    ev('LEFTMOUSE', 'RELEASE', x + dx, y + dy); yield from wait(10)


def undo():
    with ov():
        bpy.ops.ed.undo()
    yield from wait(10)


SHOTS = os.environ.get('HM_SHOTS')


def shot(name, window=False):
    if not SHOTS:
        return
    os.makedirs(SHOTS, exist_ok=True)
    with ov():
        try:
            if window:
                bpy.ops.screen.screenshot(filepath=os.path.join(SHOTS, name + '.png'))
            else:
                bpy.ops.screen.screenshot_area(filepath=os.path.join(SHOTS, name + '.png'))
        except Exception as e:
            log('screenshot failed', repr(e))


def gen_main():
    ok = setup()
    if not check('애드온(포크 사본) 켜짐', ok):
        return
    yield from wait(5)
    _a, _r = view3d()
    for _ in range(2):
        ev('ESC', 'PRESS', _r.width // 2, _r.height // 2); ev('ESC', 'RELEASE', _r.width // 2, _r.height // 2)
        yield from wait(5)
    with ov():
        r = bpy.ops.hairmesh.import_project(filepath=EXAMPLE)
    check('Wolfcut 예제 불러오기', r == {'FINISHED'}, str(r))
    yield from wait(5)
    tool = m('blender.tool'); BRU = m('blender.brush'); sel_mod = m('blender.select'); Selection = m('core.selection').Selection
    G = m('core.groups'); session = m('blender.session'); live = m('blender.live'); pick = m('blender.pick'); AB = m('core.anchorbrush')
    from mathutils import Vector
    with ov():
        bpy.ops.wm.tool_set_by_id(name=tool.TOOL_ID)
        bpy.ops.view3d.view_axis(type='FRONT')
    hm = bpy.context.scene.hairmesh
    root, P = root_and_P()
    cx = P.S.center.x
    with ov():
        rv3d = bpy.context.region_data
        rv3d.view_location = root.matrix_world @ Vector(m('blender.coords').to_blender(P.S.center))
        rv3d.view_distance = P.S.scale * 1.3 * sum(root.matrix_world.to_scale()) / 3
    yield from wait(10)
    b = bp(); b.brush_radius = 40; b.brush_hardness = 0.5; b.brush_anchor_limit = 'SELECTION'

    # Bang_05 (one side only): Symmetry on, then Apply: two real halves
    g = next(x for x in P.groups() if x.name == 'Bang_05')
    g.sym = {'on': True, 'axis': 'x'}
    session.save_project(root, P); live.touch(root, [x.id for x in P.curves()])
    with ov():
        live.update(bpy.context, root)
    yield from wait(5)
    sel_mod.store(hm, Selection([g.id], [])); yield from wait(5)
    with ov():
        r = bpy.ops.hairmesh.apply_symmetry('EXEC_DEFAULT')
    check('Bang_05 Apply Symmetry', r == {'FINISHED'}, str(r))
    yield from wait(10)
    _r, P = root_and_P(); g = P.items[g.id]
    mg = next(x for x in P.groups() if x.name == g.name + ' mirror')
    gids = {a.id for c in G.curvesIn(P, g) for a in c.anchors}
    mids = {a.id for c in G.curvesIn(P, mg) for a in c.anchors}
    c = max((c for c in G.curvesIn(P, g) if not c.ring), key=lambda c: len(c.anchors))
    a = c.anchors[len(c.anchors) // 2]
    A = {x.id: x for cc in P.curves() for x in cc.anchors}
    tol = AB.mirrorTol(P)
    pair = {}
    for i in gids:
        p = A[i].pos
        best = min(mids, key=lambda j: (A[j].pos.x - (2 * cx - p.x)) ** 2 + (A[j].pos.y - p.y) ** 2 + (A[j].pos.z - p.z) ** 2)
        q = A[best].pos
        if ((q.x - (2 * cx - p.x)) ** 2 + (q.y - p.y) ** 2 + (q.z - p.z) ** 2) ** 0.5 <= tol:
            pair[i] = best
    check('Apply 뒤 Bang_05 앵커마다 mirror 쪽 짝', len(pair) == len(gids), f'{len(pair)} / {len(gids)}')

    def proj():
        _area, region = view3d()
        with ov():
            rv = bpy.context.region_data
        return pick.region_projector(region, rv, root.matrix_world)

    def paint(label, mirror, axis='X', shot_name=None):
        hm = bpy.context.scene.hairmesh                             # (an undo rebuilt the scene: never an old reference)
        hm.subtool = 'SELECT'; yield from wait(5)
        sel_mod.store(hm, Selection([c.id], [])); yield from wait(5)
        b.brush_mirror = mirror; b.brush_mirror_axis = axis
        hm.subtool = 'BRUSH'; yield from wait(10)
        _r, P = root_and_P()
        q = proj()(P.items[c.id].anchors[len(c.anchors) // 2].pos)
        x, y = q[0], q[1]
        ev('MOUSEMOVE', 'NOTHING', x, y); yield from wait(10)
        if BRU.running('ANCHOR') is None:
            with ov():
                bpy.ops.hairmesh.brush('INVOKE_DEFAULT', kind='ANCHOR')
            yield from wait(5)
        b.brush_anchor_mode = 'SCREEN'; yield from wait(3)
        check(f'{label}: Brush 실행', BRU.running('ANCHOR') is not None)
        if shot_name:
            ev('MOUSEMOVE', 'NOTHING', x, y); yield from wait(5)
            shot(shot_name + '_before')
        before = positions()
        yield from stroke(x, y, 25, 35)
        after = positions()
        if shot_name:
            shot(shot_name + '_after')
        return before, after, moved(before, after)

    # ---- Mirror X: every moved anchor's partner moves, mirrored ----
    before, after, mv = yield from paint('Mirror X', True, 'X', shot_name='mirror_x')
    side = mv & gids
    check('Mirror X: 칠한 쪽 1개 이상 이동', side, f'{len(side)}')
    bad = []
    for i in side:
        j = pair.get(i)
        if j is None:
            bad.append((i, 'no pair')); continue
        d = [after[i][k] - before[i][k] for k in range(3)]
        e = [after[j][k] - before[j][k] for k in range(3)]
        if max(abs(d[0] + e[0]), abs(d[1] - e[1]), abs(d[2] - e[2])) > 1e-3 * max(1.0, max(abs(t) for t in d)):
            bad.append((i, j, d, e))
    check('Mirror X: 짝이 X 반대·Y Z 같게 이동', not bad, str(bad[:3]))
    check('Mirror X: 움직인 앵커 = 칠한 쪽 + 그 짝뿐', mv <= side | {pair[i] for i in side if i in pair}, f'범위 밖 {len(mv - side - {pair.get(i) for i in side})}')
    _r, P = root_and_P()
    check('Mirror X: 헤더에 "Mirror X"', 'Mirror X' in BRU.STATE['op'].values(bpy.context), BRU.STATE['op'].values(bpy.context))
    # (the D pop-up's Brush page: the Mirror row; a screenshot)
    _a, region = view3d()
    px_, py_ = int(region.width * 0.3), int(region.height * 0.75)
    ev('MOUSEMOVE', 'NOTHING', px_, py_); yield from wait(3)
    ev('D', 'PRESS', px_, py_); ev('D', 'RELEASE', px_, py_); yield from wait(12)
    shot('d_popup_brush_mirror', window=True)
    ev('ESC', 'PRESS', px_, py_); ev('ESC', 'RELEASE', px_, py_); yield from wait(6)
    # (no undo: each stroke compares its own before and after)

    # ---- Mirror off: the other half stays (as before; the Mirror X stroke ran first, on a symmetric pair) ----
    before, after, mv = yield from paint('Mirror 끔', False)
    check('Mirror 끔: 칠한 쪽 1개 이상 이동', mv & gids, f'{len(mv & gids)}')
    check('Mirror 끔: mirror 쪽 그대로', not (mv & mids), f'{len(mv & mids)}')
    # (no undo: each stroke compares its own before and after)

    # ---- Mirror Y on this side-only lock: no anchor at the mirror spot, so the other half stays ----
    before, after, mv = yield from paint('Mirror Y', True, 'Y')
    check('Mirror Y: 칠한 쪽 이동, mirror(X) 쪽 그대로', (mv & gids) and not (mv & mids), f'{len(mv & gids)} / {len(mv & mids)}')
    # (no undo: each stroke compares its own before and after)
    b.brush_mirror = False
    bpy.context.scene.hairmesh.subtool = 'SELECT'; yield from wait(5)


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
