# SPDX-License-Identifier: GPL-3.0-or-later
# Fork (Nemy131/hairmesh) 1.2.0+fork.8: live test of the anchor Brush's Affect (Selection / Selected Groups / Selected
# Anchors; fork.13: All) in a real Blender window with simulated events: a stroke over the whole Wolfcut example moves only the
# anchors the Affect allows. Blender 5.3.0 only:
#   powershell -ExecutionPolicy Bypass -File tests/run_live.ps1 -Test tests/bl_live_brush_limit_test.py -Log <log>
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
REPO_MOD = 'brushlimit_test'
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
    TMP = tempfile.mkdtemp(prefix='brushlimit_')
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
    G = m('core.groups'); BR = m('core.brush')
    with ov():
        bpy.ops.wm.tool_set_by_id(name=tool.TOOL_ID)
        bpy.ops.view3d.view_axis(type='FRONT')
        bpy.ops.view3d.view_all()
    hm = bpy.context.scene.hairmesh
    area, region = view3d()
    x, y = region.width // 2, region.height // 2
    b = bp(); b.brush_radius = BR.R_MAX; b.brush_hardness = 1.0; b.brush_anchor_mode = 'SCREEN'

    root, P = root_and_P()
    AB = m('core.anchorbrush')
    inner, grp = next((c, g) for c in P.curves() if not c.ring and (g := AB._nearestGroup(P, c)) is not None
                      and not g.guidesGroup and 2 <= len(G.curvesIn(P, g)) < len(list(P.curves())))
    gcurves = G.curvesIn(P, grp)
    allowed_group = {a.id for c in gcurves for a in c.anchors}
    sel_anchors = [a.id for a in inner.anchors[:3]]
    log('group', grp.name, 'curves', len(gcurves), 'anchors', len(allowed_group), 'of', len(positions()))

    wall = next(s for s in P.surfaces() if not s.twin)
    wall_anchors = {a.id for cid in (wall.a, wall.b) for a in P.items[cid].anchors}
    cases = (('SELECTION 커브 선택', 'SELECTION', Selection([inner.id], []), {a.id for a in inner.anchors}),
             ('SELECTION wall 선택 (fork.11)', 'SELECTION', Selection([wall.id], []), wall_anchors),
             ('SELECTION 앵커 선택 (fork.11)', 'SELECTION', Selection([], sel_anchors), set(sel_anchors)),
             ('GROUP 커브 선택', 'GROUP', Selection([inner.id], []), allowed_group),
             ('GROUP 그룹 선택', 'GROUP', Selection([grp.id], []), allowed_group),
             ('GROUP 앵커 선택', 'GROUP', Selection([], sel_anchors[:1]), allowed_group),
             ('ANCHORS 앵커 선택', 'ANCHORS', Selection([], sel_anchors), set(sel_anchors)),
             ('GROUP 선택 없음', 'GROUP', Selection([], []), set()),
             ('ANCHORS 선택 없음', 'ANCHORS', Selection([inner.id], []), set()),
             ('ALL 커브 선택 (fork.13)', 'ALL', Selection([inner.id], []), 'shown'),
             ('ALL wall 선택 (fork.13)', 'ALL', Selection([wall.id], []), 'shown'),
             ('ALL 앵커 선택 (fork.13)', 'ALL', Selection([], sel_anchors), 'shown'),
             ('ALL 선택 없음 (fork.13)', 'ALL', Selection([], []), 'shown'))
    edit = m('core.edit')

    def shown_anchors(P, sel):
        """the anchors the viewport shows with `sel` (the draw's anchorList), a disc's rings left out"""
        hair = {c.id for c in G.shownCurves(P, sel.items, sel.anchors)[0]}
        return {a.id for a in edit.anchorList(P, sel.items, sel.anchors, shown=hair) if not edit.isRingAnchor(P, a)}
    for label, limit, sel, allowed in cases:
        hm.subtool = 'SELECT'; yield from wait(5)
        sel_mod.store(hm, sel); yield from wait(5)
        b.brush_anchor_limit = limit
        hm.subtool = 'BRUSH'; yield from wait(10)
        ev('MOUSEMOVE', 'NOTHING', x, y); yield from wait(10)
        if BRU.running('ANCHOR') is None:
            with ov():
                bpy.ops.hairmesh.brush('INVOKE_DEFAULT', kind='ANCHOR')
            yield from wait(5)
        if not check(f'{label}: Brush 실행', BRU.running('ANCHOR') is not None):
            continue
        own = None
        if allowed == 'shown':                                      # (All: every anchor on screen, whatever is selected)
            _r, P = root_and_P()
            own = set(sel.anchors)
            for i in sel.items:
                it = P.items[i]
                cids = [i] if it.type == 'curve' else [it.a, it.b] if it.type == 'surface' else []
                own |= {a.id for cid in cids for a in P.items[cid].anchors}
            allowed = shown_anchors(P, sel)
            log(label, '화면의 앵커', len(allowed), '/ 전체', len(positions()))
        before = positions(); sig = text_sig()
        yield from stroke(x, y)
        mv = moved(before, positions())
        if own is not None:                                         # (an anchor attached to a moved curve follows it: _drag_sync, not the brush)
            _r, P = root_and_P()
            moved_curves = {c.id for c in P.curves() if any(a.id in mv for a in c.anchors)}
            allowed = allowed | {a.id for c in P.curves() for a in c.anchors if a.id in mv and a.att is not None and a.att.c in moved_curves}
        if allowed:
            check(f'{label}: 움직인 앵커 ⊆ 허용 범위, 1개 이상', mv and mv <= allowed, f'움직임 {len(mv)}, 범위 밖 {len(mv - allowed)}, 허용 {len(allowed)}')
            if own is not None:
                check(f'{label}: 선택 밖 앵커도 움직임', mv - own, f'선택 밖 {len(mv - own)}, 선택 {len(own)}')
        else:
            check(f'{label}: 아무것도 안 움직임', not mv and text_sig() == sig, f'움직임 {len(mv)}')
    hm.subtool = 'SELECT'; yield from wait(5)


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
