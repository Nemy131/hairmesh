# SPDX-License-Identifier: GPL-3.0-or-later
# Fork (Nemy131/hairmesh): live test of the wall sheet's Shape sliders over several selected walls (1.2.0+fork.2), in a
# real Blender window with simulated events. Blender 5.3.0 only:
#   tests/run_live.ps1 -Test tests/bl_live_multiwall_test.py     (keeps the window off the primary monitor)
# Environment: HM_SRC = the hairmesh add-on folder (default: ../hairmesh), HM_EXAMPLE = the Wolfcut .hairmesh.
# Output: "[LIVE] PASS|FAIL <check> | detail", then "[LIVE] SUMMARY 통과 n / 실패 m"; exit code 0 only when all passed.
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
SHOTS = os.environ.get('HM_SHOTS')
REPO_MOD = 'multiwall_test'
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


def key(t, **k):
    _a, r = view3d()
    ev('MOUSEMOVE', 'NOTHING', r.width // 2, r.height // 2)
    ev(t, 'PRESS', r.width // 2, r.height // 2, **k); ev(t, 'RELEASE', r.width // 2, r.height // 2, **k)


def setup():
    global TMP
    TMP = tempfile.mkdtemp(prefix='multiwall_')
    shutil.copytree(SRC, os.path.join(TMP, 'hairmesh'), ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    repo = bpy.context.preferences.extensions.repos.new(name=REPO_MOD, module=REPO_MOD, custom_directory=TMP, source='USER')
    if hasattr(repo, 'use_custom_directory'):
        repo.use_custom_directory = True
    with ov():
        bpy.ops.preferences.addon_enable(module=OUR)
    return OUR in bpy.context.preferences.addons


def project_state():
    session = m('blender.session')
    with ov():
        root = session.find_root(bpy.context)
    if root is None:
        root = next(o for o in bpy.context.scene.objects if o.get('hairmesh_text'))
        bpy.context.view_layer.objects.active = root
    return root, session.get_project(root)


def shot(name):
    if not SHOTS:
        return
    os.makedirs(SHOTS, exist_ok=True)
    with ov():
        try:
            bpy.ops.screen.screenshot_area(filepath=os.path.join(SHOTS, name + '.png'))
        except Exception as e:
            log('screenshot failed', repr(e))


def redraw():
    area, _r = view3d()
    area.tag_redraw()
    yield from wait(6)
def select_store(items, anchors):
    sel_mod = m('blender.select'); Selection = m('core.selection').Selection
    sel_mod.store(bpy.context.scene.hairmesh, Selection(list(items), list(anchors)))


def undo_back():
    with ov():
        bpy.ops.ed.undo()



def walls_of(P):
    return [s for s in P.surfaces() if len(s.p) and s.a in P.items and s.b in P.items]


def vals(P, ids, key):
    return [P.items[i].p.get(key) for i in ids]


def settle():
    yield from wait(25)                                             # (the deferred commit: a timer after the interaction)
    yield from redraw()


def gen_main():
    ok = setup()
    if not check('애드온(포크 사본) 켜짐', ok):
        return
    yield from wait(5)
    with ov():
        r = bpy.ops.hairmesh.import_project(filepath=EXAMPLE)
    check('Wolfcut 예제 불러오기', r == {'FINISHED'}, str(r))
    yield from wait(5)
    tool = m('blender.tool')
    with ov():
        bpy.ops.wm.tool_set_by_id(name=tool.TOOL_ID)
    bpy.context.scene.hairmesh.subtool = 'SELECT'
    yield from wait(10)
    hm = bpy.context.window_manager.hairmesh_slide             # (the sheets' sliders)
    root, P = project_state()
    W = walls_of(P)
    log('walls', len(W))
    if not check('벽이 4개 이상(3개 선택 + 선택 안 한 1개)', len(W) >= 4):
        return
    ids = [w.id for w in W[:3]]
    other = W[3].id                                                 # (not selected: must stay as it is)
    curve = next(c.id for c in P.curves())
    WL = m('core.walls')
    # give the three walls different values, the last one is the one shown
    for i, v in zip(ids, (2, 3, 4)):
        WL.setWallProp(P, P.items[i], 'segs', v)
    for i, v in zip(ids, (0.1, 0.2, 0.3)):
        WL.setWallProp(P, P.items[i], 'bulge', v)
    with ov():
        m('blender.session').save_project(root, P)
        bpy.ops.ed.undo_push(message='multiwall: start')
    yield from redraw()
    root, P = project_state()
    other0 = dict(P.items[other].p)

    # ---- 1. several walls, with a curve in the selection (only walls count) ----
    select_store([curve] + ids, [])   # (a curve first: the last selected item is a wall, the sheet shows it)
    yield from redraw()
    root, P = project_state()
    check('표시값은 마지막 선택 벽(Width Segments 4 → 슬라이더 3)', hm.wall_segs == 3, str(hm.wall_segs))
    with ov():
        hm.wall_segs = 5
    yield from settle()
    root, P = project_state()
    check('Width Segments: 선택한 벽 3개 모두 6(=5+1)', vals(P, ids, 'segs') == [6, 6, 6], str(vals(P, ids, 'segs')))
    check('선택하지 않은 벽은 그대로', P.items[other].p == other0)
    check('Width Segments를 바꿔도 Bulge는 벽마다 그대로', vals(P, ids, 'bulge') == [0.1, 0.2, 0.3], str(vals(P, ids, 'bulge')))
    live = m('blender.live')
    lo = live.live_objects(root)
    bad = [i for i in ids if not any(i in set(_owners(ob, live)) for ob in lo.values())]
    check('라이브 메시가 모든 대상 벽에 대해 갱신됨(면이 있음)', not bad, str(bad))
    undo_back()
    yield from redraw()
    root, P = project_state()
    check('Undo 한 번에 세 벽 모두 원래 값', vals(P, ids, 'segs') == [2, 3, 4], str(vals(P, ids, 'segs')))

    # ---- 2. Bulge and the offset sliders reach all of them too ----
    select_store(ids, [])
    yield from redraw()
    with ov():
        hm.wall_bulge = 0.5
    yield from settle()
    root, P = project_state()
    check('Bulge: 세 벽 모두 0.5', all(abs(float(v) - 0.5) < 1e-6 for v in vals(P, ids, 'bulge')), str(vals(P, ids, 'bulge')))
    undo_back()
    yield from redraw()
    root, P = project_state()
    check('Bulge Undo 한 번에 복원', vals(P, ids, 'bulge') == [0.1, 0.2, 0.3], str(vals(P, ids, 'bulge')))
    select_store(ids, [])
    yield from redraw()
    with ov():
        hm.wall_seg_off = 0.25
    yield from settle()
    root, P = project_state()
    check('Segment Offset: 세 벽 모두 0.25', all(abs(float(v or 0) - 0.25) < 1e-6 for v in vals(P, ids, 'segOff')), str(vals(P, ids, 'segOff')))
    undo_back()
    yield from redraw()

    # Spread from Center reaches all (the last wall has segs 4: the slider is there)
    select_store(ids, [])
    yield from redraw()
    with ov():
        hm.wall_seg_spread = -0.4
    yield from settle()
    root, P = project_state()
    check('Spread from Center: 세 벽 모두 -0.4', all(abs(float(v or 0) + 0.4) < 1e-6 for v in vals(P, ids, 'segSpread')), str(vals(P, ids, 'segSpread')))
    undo_back()
    yield from redraw()

    # the last wall has too few segments for Offset / Spread: the sheet still offers them while another selected wall has them
    root, P = project_state()
    WL.setWallProp(P, P.items[ids[2]], 'segs', 1)
    with ov():
        m('blender.session').save_project(root, P)
    select_store(ids, [])
    yield from redraw()
    root, P = project_state()
    acts = m('blender.ops_walls').wall_actions(bpy.context.scene.hairmesh, P, P.items[ids[2]])
    flat = repr(acts['blocks'])
    check('마지막 벽 segs=1이어도 다른 벽이 있으면 Offset·Spread 슬라이더 표시', 'wall_seg_off' in flat and 'wall_seg_spread' in flat, '')
    select_store([ids[2]], [])
    yield from redraw()
    root, P = project_state()
    flat = repr(m('blender.ops_walls').wall_actions(bpy.context.scene.hairmesh, P, P.items[ids[2]])['blocks'])
    check('벽 하나(segs=1)면 Offset·Spread 없음(기존)', 'wall_seg_off' not in flat, '')
    WL.setWallProp(P, P.items[ids[2]], 'segs', 4)
    with ov():
        m('blender.session').save_project(root, P)

    # ---- 3. one wall: as before ----
    select_store([ids[1]], [])
    yield from redraw()
    root, P = project_state()
    with ov():
        hm.wall_segs = 7
    yield from settle()
    root, P = project_state()
    check('벽 하나만 선택: 그 벽만 바뀜', vals(P, ids, 'segs') == [2, 8, 4], str(vals(P, ids, 'segs')))
    undo_back()
    yield from redraw()
    root, P = project_state()
    check('벽 하나 Undo 복원', vals(P, ids, 'segs') == [2, 3, 4], str(vals(P, ids, 'segs')))

    # ---- 4. the sheet says how many ----
    select_store(ids, [])
    yield from redraw()
    root, P = project_state()
    ctx = bpy.context
    with ov():
        rows = m('blender.tool').wall_rows(ctx, P, P.items[ids[-1]])
    texts = [it[1] for r in rows for it in (r if isinstance(r, list) else [r]) if isinstance(it, tuple) and it and it[0] == 'label']
    check('시트에 "3 walls selected" 줄', any('3 walls selected' in t and 'differ' in t for t in texts), str(texts[:4]))
    select_store([ids[0]], [])
    yield from redraw()
    root, P = project_state()
    with ov():
        rows = m('blender.tool').wall_rows(ctx, P, P.items[ids[0]])
    texts = [it[1] for r in rows for it in (r if isinstance(r, list) else [r]) if isinstance(it, tuple) and it and it[0] == 'label']
    check('한 벽이면 그 줄이 없음', not any('walls selected' in t for t in texts), str(texts[:4]))


def _owners(ob, live):
    me = ob.data
    attr = me.attributes.get(live.FACE_ATTR)
    if attr is None:
        return []
    return [d.value for d in attr.data]


def gen_all():
    try:
        yield from gen_main()
    except Exception:
        check('예외 없음', False, traceback.format_exc().replace('\n', ' / '))
    check('처리되지 않은 예외 0건', not ERRORS, ' || '.join(e[-400:] for e in ERRORS))
    yield


G_ = gen_all()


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
        return 0.05
    BUSY[0] = True
    try:
        next(G_)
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
