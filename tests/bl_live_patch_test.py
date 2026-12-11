# SPDX-License-Identifier: GPL-3.0-or-later
# Fork (Nemy131/hairmesh) 1.2.0+fork.14: live test of the Patch item (operator hairmesh.make_patch, live preview mesh,
# viewport click picking, delete, Ctrl+Z undo, group Symmetry mirroring). Blender 5.3.0 only:
#   powershell -ExecutionPolicy Bypass -File tests/run_live.ps1 -Test tests/bl_live_patch_test.py -Log <log>
# Environment: HM_SRC = the hairmesh add-on folder (default: ../hairmesh), HM_EXAMPLE = the Wolfcut .hairmesh,
# HM_SHOTS = a folder for screenshots of the 3D View (optional).
# Output: "[LIVE] PASS|FAIL <check> | detail", then "[LIVE] SUMMARY 통과 n / 실패 m"; exit code 0 only when all passed.
import sys
sys.dont_write_bytecode = True
import importlib
import math
import os
import shutil
import tempfile
import traceback

import bpy
from bpy_extras import view3d_utils
from mathutils import Euler, Vector

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.environ.get('HM_SRC') or os.path.join(os.path.dirname(HERE), 'hairmesh')
EXAMPLE = os.environ.get('HM_EXAMPLE') or r'D:\work\아무거나\ZN\Stylized HairMesh Creator HTML V1.0.2\Examples\ExampleProject-Wolfcut.hairmesh'
SHOTS = os.environ.get('HM_SHOTS')
REPO_MOD = 'patch_test'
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
    TMP = tempfile.mkdtemp(prefix='patch_')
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


# ---------------- patch helpers ----------------

def patch_face_count(ob, pid):
    live = m('blender.live')
    me = ob.data if ob is not None else None
    if me is None or not len(me.polygons):
        return 0
    attr = me.attributes.get(live.FACE_ATTR)
    if attr is None:
        return 0
    vals = [0] * len(me.polygons)
    attr.data.foreach_get('value', vals)
    return sum(1 for v in vals if v == pid)


def frame_front(root, target_model, dist_model):
    """Frame the 3D View on `target_model` (model space) looking from +Z (Blender -Y) at `dist_model`."""
    coords = m('blender.coords')
    area, _r = view3d()
    rv3d = area.spaces.active.region_3d
    rv3d.view_location = root.matrix_world @ Vector(coords.to_blender(target_model))
    rv3d.view_rotation = Euler((math.pi / 2.0, 0.0, 0.0)).to_quaternion()
    rv3d.view_distance = dist_model * coords.root_scale(root)
    rv3d.view_perspective = 'PERSP'
    rv3d.update()


def gen_main():
    ok = setup()
    if not check('애드온(포크 사본) 켜짐', ok):
        return
    yield from wait(5)
    _a, _r = view3d()
    for _ in range(2):
        ev('ESC', 'PRESS', _r.width // 2, _r.height // 2); ev('ESC', 'RELEASE', _r.width // 2, _r.height // 2)
        yield from wait(5)

    # 1. Import Wolfcut, activate HairMesh tool, subtool SELECT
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

    # 2. Build a 4-curve patch boundary in a NEW group on the +X side of the symmetry plane, in front of the head
    root, P = project_state()
    edit = m('core.edit')
    CM = m('core.curves')
    G = m('core.groups')
    PT = m('core.patches')
    V3 = m('core.vec3').V3
    Selection = m('core.selection').Selection
    sel_mod = m('blender.select')
    live = m('blender.live')
    coords = m('blender.coords')
    ops_groups = m('blender.ops_groups')

    grp = G.createGroup(P, None, 'Patch Test')
    gid = grp.id
    c0 = P.S.center; sc = P.S.scale
    x0 = c0.x + 0.35 * sc; x1 = c0.x + 0.60 * sc
    y0 = c0.y - 0.12 * sc; y1 = c0.y + 0.13 * sc
    z0 = c0.z + 0.55 * sc
    bulge_z = 0.04 * sc
    A0 = edit.newAnchor(P, V3(x0, y0, z0))
    A1 = edit.newAnchor(P, V3(x1, y0, z0))
    A2 = edit.newAnchor(P, V3(x1, y1, z0))
    A3 = edit.newAnchor(P, V3(x0, y1, z0))

    def mk_curve(a, b):
        c = edit.makeCurve(P, gid)
        mpos = a.pos.clone().add(b.pos).multiplyScalar(0.5).add(V3(0.0, 0.0, bulge_z))
        c.anchors = [a, edit.newAnchor(P, mpos), b]
        c.dirty = True
        return c

    cs = [mk_curve(A0, A1), mk_curve(A1, A2), mk_curve(A2, A3), mk_curve(A3, A0)]
    cids = [c.id for c in cs]
    CM.rebuild_dirty(P)
    with ov():
        sel_mod.commit(bpy.context, root, P, Selection(cids, []),
                       after_save=lambda: ops_groups.sync_collections(bpy.context, root, P))
        bpy.ops.ed.undo_push(message='Patch boundary')
    yield from redraw()

    # 3. Make the patch via hairmesh.make_patch
    with ov():
        r = bpy.ops.hairmesh.make_patch()
    yield from redraw()
    root, P = project_state()
    check('make_patch 연산자 FINISHED', r == {'FINISHED'}, str(r))
    pts = P.patches()
    if not check('Patch 1개 생성됨', len(pts) == 1, len(pts)):
        return
    pt = pts[0]
    pid = pt.id
    expected_faces = pt.rows * pt.cols
    sel_now = sel_mod.load(hm).prune(P)
    check('생성 직후 Patch가 선택됨', sel_now.items == [pid] and not sel_now.anchors, (sel_now.items, sel_now.anchors))
    ob = live.live_objects(root).get(gid)
    n_faces = patch_face_count(ob, pid)
    check('라이브 메시에 Patch 면이 rows*cols개 들어감', ob is not None and n_faces == expected_faces,
          f'got {n_faces}, want {expected_faces} ({pt.rows}x{pt.cols})')

    d = PT.patchData(P, pt)
    cen = V3()
    for p in d.pos:
        cen.add(p)
    cen.divideScalar(len(d.pos))
    frame_front(root, cen, sc * 1.1)
    yield from redraw()
    shot('patch_made')

    # 4. Click a patch face with event_simulate
    face_centres = []
    for f in d.faces:
        fc = V3()
        for vi in f:
            fc.add(d.pos[vi])
        fc.divideScalar(len(f))
        face_centres.append(fc)
    face_centres.sort(key=lambda p: p.distanceToSquared(cen))       # (interior faces first, away from the boundary curves)
    clicked = False
    tried = 0
    for fc in face_centres[:16]:
        area, region = view3d()
        rv3d = area.spaces.active.region_3d
        wpos = root.matrix_world @ Vector(coords.to_blender(fc))
        xy = view3d_utils.location_3d_to_region_2d(region, rv3d, wpos)
        if xy is None or not (2 <= xy.x < region.width - 2 and 2 <= xy.y < region.height - 2):
            continue
        tried += 1
        sel_mod.store(hm, Selection([], []))
        yield from wait(3)
        ev('MOUSEMOVE', 'NOTHING', xy.x, xy.y)
        yield from wait(2)
        ev('LEFTMOUSE', 'PRESS', xy.x, xy.y)
        yield from wait(2)
        ev('LEFTMOUSE', 'RELEASE', xy.x, xy.y)
        yield from wait(5)
        sel_now = sel_mod.load(hm).prune(P)
        if sel_now.items == [pid] and not sel_now.anchors:
            clicked = True
            break
    check('패치 면 클릭으로 Patch 선택됨', clicked, f'sel={sel_now.items} tried={tried}')
    if not clicked:
        sel_mod.store(hm, Selection([pid], []))
        yield from wait(3)

    # 5. Delete via keymap (DEL -> hairmesh.delete_now; fallback delete_selected)
    del_via = 'DEL'
    key('DEL')
    yield from redraw()
    root, P = project_state()
    if pid in P.items:
        del_via = 'delete_selected'
        with ov():
            bpy.ops.hairmesh.delete_selected()
        yield from redraw()
        root, P = project_state()
    n_after_del = patch_face_count(live.live_objects(root).get(gid), pid)
    check('삭제 후 Patch 제거됨', pid not in P.items and not P.patches(), f'via={del_via}')
    check('삭제 후 라이브 메시에서 Patch 면 제거됨', n_after_del == 0, n_after_del)
    check('삭제 후 경계 곡선 4개는 유지됨', all(cid in P.items for cid in cids), [cid in P.items for cid in cids])

    # 6. Ctrl+Z (Undo)
    with ov():
        r_undo = bpy.ops.ed.undo()
    yield from redraw()
    yield from wait(5)
    root, P = project_state()
    n_after_undo = patch_face_count(live.live_objects(root).get(gid), pid)
    check('Ctrl+Z(Undo) 후 Patch 복원됨', r_undo == {'FINISHED'} and pid in P.items and P.items[pid].type == 'patch',
          f'{r_undo} in_items={pid in P.items}')
    check('Ctrl+Z(Undo) 후 라이브 메시에 Patch 면 복원됨', n_after_undo == expected_faces,
          f'got {n_after_undo}, want {expected_faces}')

    # 7. Group Symmetry on -> 2 * rows * cols faces owned by patch id, mirrored vertices across plane
    if pid not in P.items or gid not in P.items:
        return
    G.setSym(P, P.items[gid], on=True, axis='x')
    with ov():
        sel_mod.commit(bpy.context, root, P)
    yield from redraw()
    root, P = project_state()
    ob = live.live_objects(root).get(gid)
    n_sym = patch_face_count(ob, pid)
    check('Symmetry 켜면 라이브 메시 Patch 면이 2*rows*cols개', ob is not None and n_sym == 2 * expected_faces,
          f'got {n_sym}, want {2 * expected_faces}')
    d2 = PT.patchData(P, P.items[pid])
    me = ob.data if ob is not None else None
    nv = len(d2.pos) if d2 is not None else 0
    cx = P.S.center.x
    tol = 1e-4 * max(1.0, sc)
    if me is not None and nv > 0 and len(me.vertices) == 2 * nv:
        max_err = 0.0
        for i in range(nv):
            vo = me.vertices[i].co
            vm = me.vertices[nv + i].co
            err = max(abs((vo.x + vm.x) - 2.0 * cx), abs(vo.y - vm.y), abs(vo.z - vm.z))
            if err > max_err:
                max_err = err
        mir_ok = max_err < tol
        mir_det = f'nv={nv} max_err={max_err:.2e}'
    else:
        mir_ok = False
        mir_det = f'verts={len(me.vertices) if me else 0}, want {2 * nv}'
    check('Symmetry: 대칭 정점이 대칭면(X) 기준 원본의 거울상', mir_ok, mir_det)
    frame_front(root, V3(c0.x, cen.y, cen.z), sc * 2.0)
    yield from redraw()
    shot('patch_symmetry')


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
