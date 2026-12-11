# SPDX-License-Identifier: GPL-3.0-or-later
# Fork (Nemy131/hairmesh) 1.2.0+fork.16: live test of Patch conversion (phase 2b: make_patch -> tick group ->
# hairmesh.convert -> mesh object & srcPatches & patchJoin stats -> hairmesh.confirm_conversion -> screenshot).
# Blender 5.3.0 only:
#   powershell -ExecutionPolicy Bypass -File tests/run_live.ps1 -Test tests/bl_live_patch_convert_test.py -Log <log>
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
from mathutils import Euler, Vector

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.environ.get('HM_SRC') or os.path.join(os.path.dirname(HERE), 'hairmesh')
EXAMPLE = os.environ.get('HM_EXAMPLE') or r'D:\work\아무거나\ZN\Stylized HairMesh Creator HTML V1.0.2\Examples\ExampleProject-Wolfcut.hairmesh'
SHOTS = os.environ.get('HM_SHOTS')
REPO_MOD = 'patch_conv_test'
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
    TMP = tempfile.mkdtemp(prefix='patch_conv_')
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

    # 2. Build a 4-curve patch boundary in a NEW group (same geometry as bl_live_patch_test.py)
    root, P = project_state()
    edit = m('core.edit')
    CM = m('core.curves')
    CV = m('core.convert')
    G = m('core.groups')
    M = m('core.model')
    PT = m('core.patches')
    RW = m('core.rows')
    V3 = m('core.vec3').V3
    Selection = m('core.selection').Selection
    sel_mod = m('blender.select')
    meshes_mod = m('blender.meshes')
    ops_groups = m('blender.ops_groups')

    grp = G.createGroup(P, None, 'Patch Convert Test')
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
    W0 = edit.newAnchor(P, V3(x1 + 0.12 * sc, y0, z0))             # (the wall to the right of side 1: in view from the front)
    W1 = edit.newAnchor(P, V3(x1 + 0.12 * sc, y1, z0))
    c5 = mk_curve(W0, W1)
    wall = m('core.walls').makeSurface(P, cs[1], c5)
    check('공유 곡선 벽 생성', wall is not None, wall.id if wall else None)
    wall_id = wall.id if wall is not None else -1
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

    # 4. Tick only the patch group for conversion
    with ov():
        r_tick = bpy.ops.hairmesh.tick_group(group=gid, only=True)
    yield from redraw()
    root, P = project_state()
    check('패치 그룹 변환 체크(only)', r_tick == {'FINISHED'} and P.settings.convChecked == [gid],
          f'{r_tick}, checked={P.settings.convChecked}')

    # 5. Run Convert operator (modal in GUI; wait until P.conv is set)
    with ov():
        r_conv = bpy.ops.hairmesh.convert('INVOKE_DEFAULT')
    check('hairmesh.convert 실행', r_conv in ({'RUNNING_MODAL'}, {'FINISHED'}), str(r_conv))
    for _ in range(200):
        yield from wait(2)
        root, P = project_state()
        if P.conv:
            break
    yield from redraw()
    root, P = project_state()
    if not check('변환 완료 (P.conv 설정됨)', bool(P.conv) and bool(P.conv.get('entries')), str(P.conv)):
        return

    # 6. Verify converted mesh item, Blender object, polygon count, and patchJoin stats
    mid = next((i for i in P.conv['entries'] if i in P.items and P.items[i].parent == gid), None)
    mesh_item = P.items.get(mid) if mid is not None else None
    if not check('변환 메시 아이템 생성 및 srcPatches에 패치 id 포함',
                 mesh_item is not None and pid in (mesh_item.srcPatches or ()),
                 f'mid={mid}, srcPatches={mesh_item.srcPatches if mesh_item else None}'):
        return
    check('변환 중 원본 패치 숨김(visible=False)',
          pid in P.items and P.items[pid].visible is False,
          P.items[pid].visible if pid in P.items else None)
    T = RW.buildRowTables(P).T
    SF = m('core.surfaces')
    wall_item = P.items.get(wall_id)
    wall_data = SF.surfaceData(P, wall_item, T) if wall_item is not None else None
    wall_faces = len(wall_data.faces) if wall_data is not None else 0
    mob = meshes_mod.mesh_objects(root, clean=False).get(mid)
    n_poly = len(mob.data.polygons) if mob is not None and mob.data is not None else 0
    check('변환 메시 오브젝트 존재 및 폴리곤 수 >= rows*cols + 벽 면 수',
          mob is not None and wall_faces > 0 and n_poly >= expected_faces + wall_faces and n_poly > expected_faces,
          f'ob={mob.name if mob else None}, polys={n_poly}, want>={expected_faces + wall_faces} (patch={expected_faces} [{pt.rows}x{pt.cols}], wall={wall_faces})')

    dbg_direct = {'mergeOpts': {}, 'mergeWhy': {}}
    probe = M.MeshItem(id=-1, type='mesh', name='probe', parent=gid,
                       srcSurfs=list(mesh_item.srcSurfs), srcCrowns=list(mesh_item.srcCrowns),
                       srcPatches=list(mesh_item.srcPatches))
    CV.buildConvMesh(P, probe, T, dbg_direct)
    pj = dbg_direct.get('patchJoin')
    check('core buildConvMesh patchJoin 통계 확인',
          pj is not None and 'joined' in pj and 'open' in pj and 'sides' in pj,
          f'joined={pj["joined"] if pj else None}, open={pj["open"] if pj else None}, sides={pj["sides"] if pj else None}')

    # Whole-project per-side join stats for every patch side sharing a wall curve in the same mesh
    dbg_by_mesh = {mid: dbg_direct}
    all_meshes = [P.items[i] for i in P.conv['entries'] if i in P.items]
    for p_it in P.patches():
        owner = next((mi for mi in all_meshes if p_it.id in (mi.srcPatches or ())), None)
        if owner is None:
            continue
        wall_cids = set()
        for sid in (owner.srcSurfs or ()):
            s_it = P.items.get(sid)
            if s_it is not None and s_it.type == 'surface':
                wall_cids.add(s_it.a)
                wall_cids.add(s_it.b)
        if not wall_cids:
            continue
        if owner.id not in dbg_by_mesh:
            d_o = {'mergeOpts': {}, 'mergeWhy': {}}
            pr_o = M.MeshItem(id=-1, type='mesh', name='probe', parent=owner.parent,
                              srcSurfs=list(owner.srcSurfs), srcCrowns=list(owner.srcCrowns),
                              srcPatches=list(owner.srcPatches))
            CV.buildConvMesh(P, pr_o, T, d_o)
            dbg_by_mesh[owner.id] = d_o
        psides = (dbg_by_mesh[owner.id].get('patchJoin') or {}).get('sides', {}).get(p_it.id, {})
        for si, sd in enumerate(p_it.sides):
            if sd.get('c') in wall_cids and si in psides:
                jc, tc = psides[si]
                log(f'STAT side {si}: joined {jc} / total {tc}')

    # 7. Confirm conversion
    with ov():
        r_conf = bpy.ops.hairmesh.confirm_conversion()
    yield from redraw()
    root, P = project_state()
    check('confirm_conversion 완료',
          r_conf == {'FINISHED'} and P.conv is None and mid in P.items and not P.items[mid].pending,
          f'{r_conf}, conv={P.conv}')
    mob = meshes_mod.mesh_objects(root, clean=False).get(mid)
    check('확정 후 변환 메시 오브젝트 유지 및 표시',
          mob is not None and not mob.hide_viewport and len(mob.data.polygons) >= expected_faces + wall_faces,
          f'ob={mob.name if mob else None}, hidden={mob.hide_viewport if mob else None}, polys={len(mob.data.polygons) if mob else 0}')

    # 8. Solid shading + wireframe overlay, frame both wall and patch, screenshot
    area, _r = view3d()
    space = area.spaces.active
    space.shading.type = 'SOLID'
    space.overlay.show_wireframes = True
    mesh_pos = P.items[mid].data.pos if (mid in P.items and P.items[mid].data and P.items[mid].data.pos) else PT.patchData(P, P.items[pid]).pos
    lo = V3(min(p.x for p in mesh_pos), min(p.y for p in mesh_pos), min(p.z for p in mesh_pos))
    hi = V3(max(p.x for p in mesh_pos), max(p.y for p in mesh_pos), max(p.z for p in mesh_pos))
    cen = lo.add(hi).multiplyScalar(0.5)
    frame_front(root, cen, sc * 1.1)
    yield from redraw()
    shot('patch_convert')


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
