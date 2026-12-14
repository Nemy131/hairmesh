# SPDX-License-Identifier: GPL-3.0-or-later
# Fork (Nemy131/hairmesh): live test of the wall sheet's Bulge Fade (Tip) slider (1.2.0+fork.15) and Tip Fade Offset (fork.22), in a
# real Blender window with simulated events. Blender 5.3.0 only:
#   tests/run_live.ps1 -Test tests/bl_live_bulge_tip_test.py     (keeps the window off the primary monitor)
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
REPO_MOD = 'bulgetip_test'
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
    TMP = tempfile.mkdtemp(prefix='bulgetip_')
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


def mesh_sig(root, live):
    out = []
    for ob in live.live_objects(root).values():
        me = ob.data
        out.append((ob.name, len(me.vertices), tuple(round(c, 6) for v in me.vertices for c in v.co)))
    return sorted(out)


def sheet_flat(P, sf):
    return repr(m('blender.ops_walls').wall_actions(bpy.context.scene.hairmesh, P, sf)['blocks'])


def popup_shot(name):
    """the D pop-up (the Selection sheet of the selected walls), as a window screenshot"""
    if not SHOTS:
        return
    _a, region = view3d()
    px, py = int(region.width * 0.3), int(region.height * 0.75)
    ev('MOUSEMOVE', 'NOTHING', px, py); yield from wait(3)
    ev('D', 'PRESS', px, py); ev('D', 'RELEASE', px, py); yield from wait(12)
    os.makedirs(SHOTS, exist_ok=True)
    with ov():
        try:
            bpy.ops.screen.screenshot(filepath=os.path.join(SHOTS, name + '.png'))
        except Exception as e:
            log('screenshot failed', repr(e))
    ev('ESC', 'PRESS', px, py); ev('ESC', 'RELEASE', px, py); yield from wait(6)


def gen_main():
    ok = setup()
    if not check('애드온(포크 사본) 켜짐', ok):
        return
    yield from wait(5)
    _a, _r = view3d()
    for _ in range(2):                                              # (the splash screen)
        ev('ESC', 'PRESS', _r.width // 2, _r.height // 2); ev('ESC', 'RELEASE', _r.width // 2, _r.height // 2)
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
    hm = bpy.context.window_manager.hairmesh_slide
    live = m('blender.live'); session = m('blender.session'); WL = m('core.walls'); SU = m('core.surfaces')
    root, P = project_state()
    W = [w for w in walls_of(P) if not SU.wallCrownRoot(P, w) and w.p.get('jfade') is None]
    if not check('일반 벽 3개 이상', len(W) >= 3, str(len(W))):
        return
    ids = [w.id for w in W[:2]]; other = W[2].id
    for i in ids + [other]:
        WL.setWallProp(P, P.items[i], 'segs', 5)
        WL.setWallProp(P, P.items[i], 'bulge', 0.4)
    with ov():
        session.save_project(root, P)
        bpy.ops.ed.undo_push(message='bulgetip: start')
    yield from settle()
    root, P = project_state()
    check('기존 벽에는 tfade 키 없음', all('tfade' not in P.items[i].p for i in ids + [other]))

    select_store(ids, [])
    yield from settle()
    root, P = project_state()
    flat = sheet_flat(P, P.items[ids[-1]])
    check('벽 시트에 Bulge Fade (Tip) 슬라이더', 'wall_tfade' in flat and 'Bulge Fade (Tip)' in flat, '')
    check('슬라이더 표시값 0', abs(hm.wall_tfade) < 1e-9, str(hm.wall_tfade))
    j0 = flat.find("'wall_toff'")
    check('Bulge Fade (Tip) 0이면 Tip Fade Offset 흐림', j0 >= 0 and "'active': False" in flat[j0:j0 + 60], flat[j0:j0 + 60])
    sig0 = mesh_sig(root, live)
    other0 = dict(P.items[other].p)

    with ov():
        hm.wall_tfade = 0.5
    yield from settle()
    root, P = project_state()
    v = [P.items[i].p.get('tfade') for i in ids]
    check('선택한 벽 2개 모두 tfade 0.5', all(x is not None and abs(float(x) - 0.5) < 1e-6 for x in v), str(v))
    check('선택 안 한 벽은 그대로', P.items[other].p == other0)
    sig1 = mesh_sig(root, live)
    check('라이브 메시가 바뀜', sig1 != sig0, '')
    yield from popup_shot('sheet_tfade_05')
    _t = bpy.data.texts.get(root.get('hairmesh_text') or '')
    check('저장 텍스트에 tfade', _t is not None and '"tfade"' in _t.as_string(), '')

    # fork.22: Tip Fade Offset (p.toff), under Bulge Fade (Tip)
    flat = sheet_flat(P, P.items[ids[-1]])
    i0 = flat.find("'wall_toff'")
    check('벽 시트에 Tip Fade Offset 슬라이더(활성)', i0 >= 0 and 'Tip Fade Offset' in flat and "'active': False" not in flat[i0:i0 + 60], flat[i0:i0 + 60])
    check('Tip Fade Offset 표시값 0', abs(hm.wall_toff) < 1e-9, str(hm.wall_toff))
    with ov():
        hm.wall_toff = 0.3
    yield from settle()
    root, P = project_state()
    vo = [P.items[i].p.get('toff') for i in ids]
    check('선택한 벽 2개 모두 toff 0.3', all(x is not None and abs(float(x) - 0.3) < 1e-6 for x in vo), str(vo))
    check('toff: 선택 안 한 벽은 그대로', P.items[other].p == other0)
    check('toff: 라이브 메시가 바뀜', mesh_sig(root, live) != sig1, '')
    yield from popup_shot('sheet_toff_03')

    # .hairmesh round trip
    path = os.path.join(TMP, 'rt.hairmesh')
    with ov():
        r = bpy.ops.hairmesh.export_project(filepath=path)
    check('Save As(.hairmesh) 성공', r == {'FINISHED'}, str(r))
    IO = m('core.hairmesh_io')
    P2 = IO.read_project(path)
    v2 = [P2.items[i].p.get('tfade') for i in ids]
    check('불러온 파일에 tfade 유지', all(x is not None and abs(float(x) - 0.5) < 1e-6 for x in v2), str(v2))
    v3 = [P2.items[i].p.get('toff') for i in ids]
    check('불러온 파일에 toff 유지', all(x is not None and abs(float(x) - 0.3) < 1e-6 for x in v3), str(v3))

    undo_back()
    yield from settle()
    root, P = project_state()
    check('Undo로 toff 되돌림, tfade는 남음', all(not P.items[i].p.get('toff') and P.items[i].p.get('tfade') for i in ids), str([P.items[i].p for i in ids]))
    check('toff Undo 후 메시가 tfade 0.5 상태', mesh_sig(root, live) == sig1, '')
    undo_back()
    yield from settle()
    root, P = project_state()
    check('Undo로 tfade 되돌림', all(not P.items[i].p.get('tfade') for i in ids), str([P.items[i].p.get('tfade') for i in ids]))
    check('Undo 후 메시가 원래대로', mesh_sig(root, live) == sig0, '')

    # 0 = the same mesh as without the key (the baseline: a rebuild through the sliders, no tfade key)
    select_store(ids, [])
    yield from settle()
    with ov():
        hm.wall_bulge = 0.3
    yield from settle()
    with ov():
        hm.wall_bulge = 0.4
    yield from settle()
    root, P = project_state()
    check('기준 상태: tfade 키 없음', all('tfade' not in P.items[i].p for i in ids), str([P.items[i].p for i in ids]))
    sig0 = mesh_sig(root, live)
    with ov():
        hm.wall_tfade = 0.3
    yield from settle()
    with ov():
        hm.wall_tfade = 0.0
    yield from settle()
    root, P = project_state()
    sig2 = mesh_sig(root, live)
    diff = [(a[0], a[1], b[1], max((abs(x - y) for x, y in zip(a[2], b[2])), default=0)) for a, b in zip(sig0, sig2) if a != b]
    check('tfade 0이면 메시 동일', sig2 == sig0, str(diff[:5]) + f' n0={len(sig0)} n2={len(sig2)} ' + str([P.items[i].p for i in ids]))

    # dimmed with one quad across (Width Segments 0)
    WL.setWallProp(P, P.items[other], 'segs', 1)
    with ov():
        session.save_project(root, P)
    select_store([other], [])
    yield from settle()
    root, P = project_state()
    flat = sheet_flat(P, P.items[other])
    i0 = flat.find("'wall_tfade'")
    check('Width Segments 0이면 슬라이더 흐림', i0 >= 0 and "'active': False" in flat[i0:i0 + 80], flat[i0:i0 + 80])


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
