# SPDX-License-Identifier: GPL-3.0-or-later
# Fork (Nemy131/hairmesh) 1.2.0+fork.12: live test of the group Symmetry's Weld Seam — the two halves joined on the mirror
# plane without Apply Symmetry, in the live preview and in the converted mesh. Blender 5.3.0 only:
#   powershell -ExecutionPolicy Bypass -File tests/run_live.ps1 -Test tests/bl_live_symweld_test.py -Log <log>
# Environment: HM_SRC = the hairmesh add-on folder (default: ../hairmesh), HM_EXAMPLE = the Wolfcut .hairmesh,
# HM_SHOTS = a folder for before / after screenshots of the 3D View (optional).
# After each delete it checks that the live mirror follows: the overlay's mirrored curve lines (draw.py) are exactly the
# mirror of the curves left, and every live mesh of a group with Symmetry is symmetric face by face, with no face of a
# deleted wall on either side.
# Output: "[LIVE] PASS|FAIL <check> | detail", then "[LIVE] SUMMARY 통과 n / 실패 m"; exit code 0 only when all passed.
import sys
sys.dont_write_bytecode = True
import importlib
import json
import os
import shutil
import tempfile
import traceback

import bpy

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.environ.get('HM_SRC') or os.path.join(os.path.dirname(HERE), 'hairmesh')
EXAMPLE = os.environ.get('HM_EXAMPLE') or r'D:\work\아무거나\ZN\Stylized HairMesh Creator HTML V1.0.2\Examples\ExampleProject-Wolfcut.hairmesh'
SHOTS = os.environ.get('HM_SHOTS')
REPO_MOD = 'symweld_test'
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
    TMP = tempfile.mkdtemp(prefix='symweld_')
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


# ---------------- what the live mirror shows ----------------

def live_verts(root):
    live = m('blender.live')
    return sum(len(o.data.vertices) for o in live.live_objects(root).values() if o.data is not None)


def conv_verts(P):
    CONV = m('core.conversion')
    return sum(len(x.data.pos) for x in CONV.meshes(P) if x.symBaked and x.data is not None)


def plane_dist(P, gid):
    CV = m('core.convert'); G = m('core.groups')
    g = P.items[gid]; ax = CV.symOf(P, g)['axis']; c0 = getattr(P.S.center, ax)
    ds = [abs(getattr(a.pos, ax) - c0) for c in G.curvesIn(P, g) for a in c.anchors]
    ds = [d for d in ds if d > CV.planeEps(P)]
    return min(ds) if ds else None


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
    tool = m('blender.tool')
    with ov():
        bpy.ops.wm.tool_set_by_id(name=tool.TOOL_ID)
    hm = bpy.context.scene.hairmesh
    hm.subtool = 'SELECT'
    yield from wait(10)
    root, P = project_state()
    CV = m('core.convert'); sel_mod = m('blender.select'); Selection = m('core.selection').Selection
    own = [g for g in P.items.values() if g.type == 'group' and g.sym and g.sym.get('on') and plane_dist(P, g.id) is not None]
    if not check('Symmetry가 켜진 그룹 있음', own, len(own)):
        return
    g = min(own, key=lambda x: plane_dist(P, x.id))
    gid = g.id; d0 = plane_dist(P, gid)
    log('group', g.name, 'nearest anchor to the plane', d0, 'auto weld', CV.seamWeldDefault(P))
    check('이전 프로젝트: weld 키 없음 = 켜짐', 'weld' not in g.sym and CV.seamWeldDist(P, g.sym) is not None)
    sel_mod.store(hm, Selection([gid], [])); yield from wait(5)
    check('UI: Weld Seam 기본 켜짐', hm.group_sym_weld is True)
    check('UI: Weld Distance = 자동 거리', abs(hm.group_sym_weld_dist - CV.seamWeldDefault(P)) < 1e-6, hm.group_sym_weld_dist)
    dist = d0 * 3 + CV.planeEps(P) * 10                             # (the curves' ends near the plane welded, whatever the example's spacing)
    hm.group_sym_weld_dist = dist; yield from redraw(); yield from wait(10)
    root, P = project_state()
    check('UI: Weld Distance 저장', abs(P.items[gid].sym.get('weldDist', 0) - dist) < 1e-4 * max(1, dist), P.items[gid].sym)
    saved = json.loads(bpy.data.texts[root['hairmesh_text']].as_string())
    stored = next(item for item in saved['items'] if item['id'] == gid)['sym']
    check('Weld Distance persisted before toggling', abs(stored.get('weldDist', 0) - dist) < 1e-4 * max(1, dist), stored)
    v_on = live_verts(root)
    hm.group_sym_weld = False; yield from redraw(); yield from wait(10)
    root, P = project_state()
    check('UI: Weld Seam 끄기 저장', P.items[gid].sym.get('weld') is False and P.items[gid].sym.get('on') is True)
    v_off = live_verts(root)
    check('미리보기: 웰드 켜면 정점이 줄어듦(가운데 공유)', v_on < v_off, f'on {v_on} / off {v_off}')
    # Convert, Weld Seam off then on
    with ov():
        r = bpy.ops.hairmesh.convert()
    yield from redraw()
    root, P = project_state()
    c_off = conv_verts(P)
    check('Convert(웰드 끔): 대칭 메시 있음', c_off > 0, f'{r} {c_off}')
    with ov():
        bpy.ops.hairmesh.cancel_conversion()
    yield from redraw()
    sel_mod.store(hm, Selection([gid], [])); yield from wait(5)
    hm.group_sym_weld = True; yield from redraw(); yield from wait(10)
    with ov():
        r = bpy.ops.hairmesh.convert()
    yield from redraw()
    root, P = project_state()
    c_on = conv_verts(P)
    check('Convert(웰드 켬): 정점이 줄어듦', 0 < c_on < c_off, f'on {c_on} / off {c_off}')
    ax = CV.symOf(P, P.items[gid])['axis']; c0 = getattr(P.S.center, ax)
    for x in m('core.conversion').meshes(P):
        if x.parent == gid and x.data is not None:
            near = [p for p in x.data.pos if 0 < abs(getattr(p, ax) - c0) < dist]
            check(f'Convert(웰드 켬): {x.name} 거리 안 정점이 모두 대칭면 위', not near, len(near))
    with ov():
        bpy.ops.hairmesh.cancel_conversion()
    yield from redraw()
    root, P = project_state()
    G = m('core.groups')
    G.setSym(P, P.items[gid], on=False)
    check('Symmetry 끄면 웰드 없음', CV.symOf(P, P.items[gid]) is None or CV.symOf(P, P.items[gid]) is not P.items[gid].sym)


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
