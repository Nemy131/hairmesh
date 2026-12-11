# SPDX-License-Identifier: GPL-3.0-or-later
# Fork (Nemy131/hairmesh) 1.2.0+fork.10: live test of the brush in a quad view and in a second window (as 3ds Max
# PolyTools' split view and Floating Viewport): the session follows the pointer to the quarter / window it is over
# (hairmesh.brush_follow) and paints there. Blender 5.3.0 only:
#   powershell -ExecutionPolicy Bypass -File tests/run_live.ps1 -Test tests/bl_live_brush_follow_test.py -Log <log>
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
REPO_MOD = 'brushfollow_test'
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
    TMP = tempfile.mkdtemp(prefix='brushfollow_')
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


def positions():
    _root, P = root_and_P()
    return {a.id: (a.pos.x, a.pos.y, a.pos.z) for c in P.curves() for a in c.anchors}


def moved(before, after):
    return {i for i, p in after.items() if i in before and max(abs(p[k] - before[i][k]) for k in range(3)) > 1e-6}


def evw(w, region, t, v, x, y, **k):
    """x, y: pixels of `region` in window `w`"""
    w.event_simulate(type=t, value=v, x=int(round(region.x + x)), y=int(round(region.y + y)), **k)


def stroke_in(w, region, dx=40):
    x, y = region.width // 2, region.height // 2
    evw(w, region, 'MOUSEMOVE', 'NOTHING', x - 5, y); yield from wait(3)
    evw(w, region, 'MOUSEMOVE', 'NOTHING', x, y); yield from wait(5)
    evw(w, region, 'LEFTMOUSE', 'PRESS', x, y); yield from wait(3)
    for k in range(1, 5):
        evw(w, region, 'MOUSEMOVE', 'NOTHING', x + dx * k / 4, y); yield from wait(2)
    evw(w, region, 'LEFTMOUSE', 'RELEASE', x + dx, y); yield from wait(10)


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
    tool = m('blender.tool'); BRU = m('blender.brush'); BR = m('core.brush')
    with ov():
        bpy.ops.wm.tool_set_by_id(name=tool.TOOL_ID)
        bpy.ops.view3d.view_axis(type='FRONT')
        bpy.ops.view3d.view_all()
    hm = bpy.context.scene.hairmesh
    b = bp(); b.brush_radius = BR.R_MAX; b.brush_hardness = 1.0; b.brush_anchor_mode = 'SCREEN'; b.brush_anchor_limit = 'SELECTION'
    check('brush_follow 연산자 등록', hasattr(bpy.types, 'HAIRMESH_OT_brush_follow'))
    sel_mod = m('blender.select'); Selection = m('core.selection').Selection
    _root, P = root_and_P()
    G = m('core.groups')
    grp = next(g for g in G.groupsOf(P) if len(G.curvesIn(P, g)) >= 2)
    sel_mod.store(hm, Selection([grp.id], [])); yield from wait(5)
    b.brush_anchor_limit = 'GROUP'                                  # (the example's groups are Auto: with nothing selected no hair is shown to paint)
    check('follow_target: 획·조절 중이면 안 옮김', hasattr(BRU, 'follow_target') and not BRU.follow_target(type('O', (), {'stroke': {}, 'adjust': None, 'region_ptr': 1})(), 2)
          and not BRU.follow_target(type('O', (), {'stroke': None, 'adjust': {}, 'region_ptr': 1})(), 2)
          and not BRU.follow_target(type('O', (), {'stroke': None, 'adjust': None, 'region_ptr': 1})(), 1)
          and BRU.follow_target(type('O', (), {'stroke': None, 'adjust': None, 'region_ptr': 1})(), 2))

    # ---- 1. quad view (PolyTools' split view: Blender's Toggle Quad View) ----
    area, region = view3d()
    with ov():
        bpy.ops.screen.region_quadview()
    yield from wait(10)
    quads = [r for r in area.regions if r.type == 'WINDOW']
    check('4분할 뷰: WINDOW 영역 4개', len(quads) == 4, len(quads))
    hm.subtool = 'BRUSH'; yield from wait(10)
    q0 = quads[0]
    evw(win, q0, 'MOUSEMOVE', 'NOTHING', q0.width // 2, q0.height // 2); yield from wait(10)
    if BRU.running('ANCHOR') is None:
        with bpy.context.temp_override(window=win, area=area, region=q0):
            bpy.ops.hairmesh.brush('INVOKE_DEFAULT', kind='ANCHOR')
        yield from wait(5)
    check('브러시 실행', BRU.running('ANCHOR') is not None)
    seen = set()
    for q in quads:
        sig = positions()
        yield from stroke_in(win, q)
        o = BRU.running('ANCHOR')
        seen.add(getattr(o, 'region_ptr', None))
        check(f'4분할 {quads.index(q) + 1}번: 브러시가 이 영역으로 옴', o is not None and getattr(o, 'region_ptr', None) == q.as_pointer(), f'{getattr(o, 'region_ptr', None)} / {q.as_pointer()}')
        check(f'4분할 {quads.index(q) + 1}번: 칠하면 앵커가 움직임', moved(sig, positions()), len(moved(sig, positions())))
    check('4분할: 네 영역 모두 거침', len(seen) == 4, len(seen))
    with bpy.context.temp_override(window=win, area=area, region=quads[0]):
        bpy.ops.screen.region_quadview()
    yield from wait(10)

    # ---- 2. a second window (PolyTools' Floating Viewport: a window with a 3D View) ----
    n0 = len(wm.windows)
    with ov():
        bpy.ops.wm.window_new()
    yield from wait(20)
    w2 = next((w for w in wm.windows if w != win), None)
    check('새 창 열림', len(wm.windows) == n0 + 1 and w2 is not None, len(wm.windows))
    if w2 is not None:
        a2 = max((a for a in w2.screen.areas if a.type == 'VIEW_3D'), key=lambda a: a.width * a.height, default=None)
        if check('새 창에 3D View', a2 is not None):
            r2 = next(r for r in a2.regions if r.type == 'WINDOW')
            log('window 2', w2.x, w2.y, w2.width, w2.height)
            sig = positions()
            yield from stroke_in(w2, r2)
            o = BRU.running('ANCHOR')
            check('새 창: 브러시가 새 창으로 옴', o is not None and getattr(o, 'region_ptr', None) == r2.as_pointer(), f'{getattr(o, 'region_ptr', None)} / {r2.as_pointer()}')
            check('새 창: 칠하면 앵커가 움직임', moved(sig, positions()), len(moved(sig, positions())))
            area, region = view3d()
            sig = positions()
            yield from stroke_in(win, region)
            o = BRU.running('ANCHOR')
            check('원래 창으로 돌아오면 브러시도 돌아옴', o is not None and getattr(o, 'region_ptr', None) == region.as_pointer())
            check('원래 창: 칠하면 앵커가 움직임', moved(sig, positions()), len(moved(sig, positions())))
        with bpy.context.temp_override(window=w2):
            bpy.ops.wm.window_close()
        yield from wait(10)

    # ---- 3. PolyTools' Floating Viewport itself: Duplicate Area into New Window (screen.area_dupli, a temporary screen) ----
    area, region = view3d()
    before = {w.as_pointer() for w in wm.windows}
    with bpy.context.temp_override(window=win, area=area):
        r = bpy.ops.screen.area_dupli('INVOKE_DEFAULT')
    yield from wait(20)
    w3 = next((w for w in wm.windows if w.as_pointer() not in before), None)
    check('area_dupli 새 창', w3 is not None, str(r))
    if w3 is not None:
        a3 = next((a for a in w3.screen.areas if a.type == 'VIEW_3D'), None)
        if check('area_dupli 창에 3D View', a3 is not None):
            r3 = next(x for x in a3.regions if x.type == 'WINDOW')
            log('window 3', w3.x, w3.y, w3.width, w3.height)
            sig = positions()
            yield from stroke_in(w3, r3)
            o = BRU.running('ANCHOR')
            check('area_dupli 창: 브러시가 옴', o is not None and getattr(o, 'region_ptr', None) == r3.as_pointer(), f'{getattr(o, "region_ptr", None)} / {r3.as_pointer()}')
            check('area_dupli 창: 칠하면 앵커가 움직임', moved(sig, positions()), len(moved(sig, positions())))
        with bpy.context.temp_override(window=w3):
            bpy.ops.wm.window_close()
        yield from wait(10)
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
