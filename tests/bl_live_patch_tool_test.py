# SPDX-License-Identifier: GPL-3.0-or-later
# Fork (Nemy131/hairmesh) 1.2.0+fork.16: live test of the Patch tool (hairmesh.patch_tool): modal creation (wheel /
# Shift+wheel / Ctrl+wheel / F / Enter), single-step Undo / Redo, Edit + Esc revert, Patch sheet (D pop-up), Walls
# menu item, and 2-curve loop corner clicks. Blender 5.3.0 only:
#   powershell -ExecutionPolicy Bypass -File tests/run_live.ps1 -Test tests/bl_live_patch_tool_test.py -Log <log>
# Environment: HM_SRC = the hairmesh add-on folder (default: ../hairmesh), HM_EXAMPLE = the Wolfcut .hairmesh,
# HM_SHOTS = a folder for screenshots (optional).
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
REPO_MOD = 'patch_tool_test'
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
    TMP = tempfile.mkdtemp(prefix='patch_tool_')
    shutil.copytree(SRC, os.path.join(TMP, 'hairmesh'), ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    repo = bpy.context.preferences.extensions.repos.new(name=REPO_MOD, module=REPO_MOD, custom_directory=TMP, source='USER')
    if hasattr(repo, 'use_custom_directory'):
        repo.use_custom_directory = True
    with ov():
        bpy.ops.preferences.addon_enable(module=OUR)
    cube = bpy.data.objects.get('Cube')                             # (review: factory startup's Cube hid the lower part of the shots)
    if cube is not None:
        bpy.data.objects.remove(cube, do_unlink=True)
    return OUR in bpy.context.preferences.addons


def evw(t, v, wx, wy, **k):
    """x, y: window pixels (a Quad View's quadrant is a region of its own)"""
    win.event_simulate(type=t, value=v, x=int(round(wx)), y=int(round(wy)), **k)


def press(t, x, y, **k):
    ev(t, 'PRESS', x, y, **k); ev(t, 'RELEASE', x, y, **k)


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


def shot_win(name):
    if not SHOTS:
        return
    os.makedirs(SHOTS, exist_ok=True)
    with ov():
        try:
            bpy.ops.screen.screenshot(filepath=os.path.join(SHOTS, name + '.png'))
        except Exception as e:
            log('screenshot failed', repr(e))


def popup_shot(name):
    """the D pop-up (the Selection sheet of the selected patch), as a window screenshot"""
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


def proj_2d(root, pos_model):
    coords = m('blender.coords')
    area, region = view3d()
    rv3d = area.spaces.active.region_3d
    wpos = root.matrix_world @ Vector(coords.to_blender(pos_model))
    return view3d_utils.location_3d_to_region_2d(region, rv3d, wpos)


def gen_main():
    ok = setup()
    if not check('애드온(포크 사본) 켜짐', ok):
        return
    yield from wait(5)
    _a, _r = view3d()
    for _ in range(2):                                              # (the splash screen)
        ev('ESC', 'PRESS', _r.width // 2, _r.height // 2); ev('ESC', 'RELEASE', _r.width // 2, _r.height // 2)
        yield from wait(5)

    # a. Import Wolfcut, HairMesh tool, subtool SELECT; 4-curve boundary on +X, commit + undo_push, frame in front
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
    edit = m('core.edit')
    CM = m('core.curves')
    G = m('core.groups')
    IO = m('core.hairmesh_io')
    PT = m('core.patches')
    PTool = m('core.patchtool')
    V3 = m('core.vec3').V3
    Selection = m('core.selection').Selection
    sel_mod = m('blender.select')
    live = m('blender.live')
    modal_keys = m('blender.modal_keys')
    ops_groups = m('blender.ops_groups')
    ops_walls = m('blender.ops_walls')
    patch_tool_mod = m('blender.patch_tool')
    prefs = m('blender.prefs')
    state = m('blender.state')

    grp = G.createGroup(P, None, 'Patch Tool Test')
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
    cen0 = V3((x0 + x1) * 0.5, (y0 + y1) * 0.5, z0 + bulge_z * 0.5)
    frame_front(root, cen0, sc * 1.1)
    yield from redraw()

    # b. Invoke hairmesh.patch_tool -> RUNNING_MODAL, 1 patch, header & status bar, window screenshot
    _a, region = view3d()
    cx, cy = region.width // 2, region.height // 2
    ev('MOUSEMOVE', 'NOTHING', cx, cy)
    yield from wait(3)
    with ov():
        r = bpy.ops.hairmesh.patch_tool('INVOKE_DEFAULT')
    yield from redraw()
    check('patch_tool 호출 RUNNING_MODAL', r == {'RUNNING_MODAL'}, str(r))
    root, P = project_state()
    pts = P.patches()
    if not check('모달 시작 직후 Patch 1개 생성됨', len(pts) == 1, len(pts)):
        return
    pt = pts[0]
    rows0, cols0 = pt.rows, pt.cols
    hdr = PTool.headerText(pt)
    check('모달 상태(draw handler + status bar keys + headerText)',
          state.has(patch_tool_mod.DRAW) and modal_keys._keys[0] == PTool.KEYS and hdr.startswith('Patch 4 sides'),
          hdr)
    shot_win('patch_tool_modal')

    # review C1: other keys and clicks are the tool's while it runs (X, Delete, G, Ctrl+Z, D), the sheet's fields refuse
    n_items = len(P.items); P_run = P
    for k_ in ('X', 'DEL', 'G'):
        press(k_, cx, cy); yield from wait(3)
    press('Z', cx, cy, ctrl=True); yield from wait(3)
    press('D', cx, cy); yield from wait(4)
    root, P = project_state()
    check('모달 중 X/Del/G/Ctrl+Z/D는 소비됨(모달 유지, 모델 그대로)',
          state.has(patch_tool_mod.DRAW) and P is P_run and len(P.items) == n_items and len(P.patches()) == 1 and all(cid in P.items for cid in cids),
          f'running={state.has(patch_tool_mod.DRAW)} same={P is P_run} items={len(P.items)}/{n_items}')
    rows_b = pt.rows
    with ov():
        hm.patch_rows = rows_b + 3
    check('모달 중 시트 Rows 변경은 거부됨', pt.rows == rows_b and state.has(patch_tool_mod.DRAW), f'{rows_b} -> {pt.rows}')

    # c. Wheel x2 (cols+2), Shift+Wheel x1 (rows+1), Ctrl+Wheel x3 (bulge 0.15), F (flip True), RET (confirm)
    for _ in range(2):
        ev('WHEELUPMOUSE', 'PRESS', cx, cy)
        yield from wait(3)
    ev('WHEELUPMOUSE', 'PRESS', cx, cy, shift=True)
    yield from wait(3)
    for _ in range(3):
        ev('WHEELUPMOUSE', 'PRESS', cx, cy, ctrl=True)
        yield from wait(3)
    ev('F', 'PRESS', cx, cy)
    yield from wait(2)
    ev('F', 'RELEASE', cx, cy)
    yield from wait(3)
    ev('RET', 'PRESS', cx, cy)
    yield from wait(2)
    ev('RET', 'RELEASE', cx, cy)
    yield from redraw()

    check('Enter 확정 후 모달 종료', not state.has(patch_tool_mod.DRAW) and modal_keys._keys[0] is None)
    root, P = project_state()
    pts = P.patches()
    if not check('확정 후 Patch 1개 존재', len(pts) == 1, len(pts)):
        return
    pt = pts[0]
    pid = pt.id
    want_rows, want_cols = rows0 + 1, cols0 + 2
    check('확정 후 rows / cols / bulge / flip 일치',
          pt.rows == want_rows and pt.cols == want_cols and abs(pt.bulge - 0.15) < 1e-9 and pt.flip is True,
          f'rows={pt.rows}/{want_rows} cols={pt.cols}/{want_cols} bulge={pt.bulge} flip={pt.flip}')
    sel_now = sel_mod.load(hm).prune(P)
    check('확정 후 원래 선택(4커브) 유지 + Patch 추가', sel_now.items == cids + [pid] and not sel_now.anchors, (sel_now.items, sel_now.anchors))
    ob = live.live_objects(root).get(gid)
    n_faces = patch_face_count(ob, pid)
    check('라이브 메시에 Patch 면이 rows*cols개', ob is not None and n_faces == want_rows * want_cols,
          f'got {n_faces}, want {want_rows * want_cols}')

    # d. Undo once -> empty patches, 4 curves remain; Redo -> patch back with same values
    with ov():
        r_undo = bpy.ops.ed.undo()
    yield from redraw()
    yield from wait(5)
    root, P = project_state()
    check('Undo 1회로 Patch 생성 전체 되돌림(단일 undo 스텝)',
          r_undo == {'FINISHED'} and len(P.patches()) == 0 and all(cid in P.items for cid in cids),
          f'{r_undo} patches={len(P.patches())} curves={[cid in P.items for cid in cids]}')
    with ov():
        r_redo = bpy.ops.ed.redo()
    yield from redraw()
    yield from wait(5)
    root, P = project_state()
    pt_r = P.items.get(pid)
    check('Redo 후 같은 값의 Patch 복원',
          r_redo == {'FINISHED'} and pt_r is not None and pt_r.rows == want_rows and pt_r.cols == want_cols
          and abs(pt_r.bulge - 0.15) < 1e-9 and pt_r.flip is True,
          f'{r_redo} pt={(pt_r.rows, pt_r.cols, pt_r.bulge, pt_r.flip) if pt_r else None}')

    # e. Edit + Esc: select patch, invoke EDIT mode, wheel up x2, Ctrl+wheel x1, ESC -> unchanged in memory & saved text
    if pid not in P.items:
        return
    with ov():
        sel_mod.commit(bpy.context, root, P, Selection([pid], []))
    yield from redraw()
    root, P = project_state()
    pt = P.items[pid]
    before = (pt.rows, pt.cols, pt.bulge, pt.flip, [dict(sd) for sd in pt.sides])

    ev('MOUSEMOVE', 'NOTHING', cx, cy)
    yield from wait(3)
    with ov():
        r_edit = bpy.ops.hairmesh.patch_tool('INVOKE_DEFAULT')
    yield from redraw()
    check('EDIT 모드 호출 RUNNING_MODAL', r_edit == {'RUNNING_MODAL'}, str(r_edit))
    for _ in range(2):
        ev('WHEELUPMOUSE', 'PRESS', cx, cy)
        yield from wait(3)
    ev('WHEELUPMOUSE', 'PRESS', cx, cy, ctrl=True)
    yield from wait(3)
    ev('ESC', 'PRESS', cx, cy)
    yield from wait(2)
    ev('ESC', 'RELEASE', cx, cy)
    yield from redraw()

    check('EDIT 모드 Esc 후 모달 종료', not state.has(patch_tool_mod.DRAW))
    root, P = project_state()
    pt_after = P.items.get(pid)
    after = (pt_after.rows, pt_after.cols, pt_after.bulge, pt_after.flip, [dict(sd) for sd in pt_after.sides]) if pt_after else None
    check('EDIT 모드 Esc 후 메모리 상태 복원', after == before, f'before={before[:4]} after={after[:4] if after else None}')
    txt = bpy.data.texts.get(root.get('hairmesh_text') or '')
    P_saved = IO.load_project_text(txt.as_string()) if txt is not None else None
    pt_saved = P_saved.items.get(pid) if P_saved is not None else None
    saved = (pt_saved.rows, pt_saved.cols, pt_saved.bulge, pt_saved.flip, [dict(sd) for sd in pt_saved.sides]) if pt_saved else None
    check('EDIT 모드 Esc 후 저장 프로젝트도 동일', saved == before, f'saved={saved[:4] if saved else None}')

    # f. Patch sheet: D pop-up screenshot, tool.patch_rows check, hm.patch_rows = pt.rows + 1
    p_prefs = prefs.get(bpy.context)
    if p_prefs is not None:
        p_prefs.menu_tab = 'SELECTION'
    yield from popup_shot('patch_sheet')
    with ov():
        flat = tool.flat_items(tool.patch_rows(bpy.context, P, pt_after))
    has_edit_op = any(it[0] == 'op' and it[1] == 'hairmesh.patch_tool' and it[2] == 'Edit Patch' for it in flat)
    prop_attrs = {it[1] for it in flat if it[0] == 'prop'}
    want_props = {'patch_rows', 'patch_cols', 'patch_bulge', 'patch_flip'}
    check('Patch 시트에 Edit Patch와 4개 필드 포함', has_edit_op and want_props.issubset(prop_attrs),
          f'edit_op={has_edit_op} props={sorted(prop_attrs)}')
    rows_pre = pt_after.rows
    with ov():
        hm.patch_rows = rows_pre + 1
    yield from redraw()
    root, P = project_state()
    pt_sheet = P.items[pid]
    check('Patch 시트 patch_rows 변경 반영', pt_sheet.rows == rows_pre + 1, f'{rows_pre} -> {pt_sheet.rows}')

    # g. Menu item: select 4 curves, open HAIRMESH_MT_walls, screenshot window, check CREATE['patch'], close with ESC
    with ov():
        sel_mod.commit(bpy.context, root, P, Selection(cids, []))
    yield from redraw()
    check("ops_walls.CREATE['patch'] == hairmesh.patch_tool",
          ops_walls.CREATE['patch'][0] == 'hairmesh.patch_tool' and ops_walls.CREATE['patch'][1] == 'MESH_GRID',
          str(ops_walls.CREATE['patch']))
    with ov():
        menu_items = ops_walls.walls_menu_items(bpy.context)
    has_patch_item = any(it[0] == 'op' and it[1] == 'hairmesh.patch_tool' and it[2] == 'Patch (Quad Grid)' and it[3] == 'MESH_GRID'
                         for it in menu_items)
    check("Walls 메뉴에 'Patch (Quad Grid)' 항목 포함", has_patch_item, str([it[:4] for it in menu_items if it[0] == 'op']))
    mx, my = int(region.width * 0.35), int(region.height * 0.65)
    ev('MOUSEMOVE', 'NOTHING', mx, my)
    yield from wait(3)
    with ov():
        bpy.ops.wm.call_menu(name='HAIRMESH_MT_walls')
    yield from wait(10)
    shot_win('patch_menu_item')
    ev('ESC', 'PRESS', mx, my); ev('ESC', 'RELEASE', mx, my)
    yield from wait(6)

    # h. Corners on a 2-curve loop: new group, 2 curves of 5 anchors sharing both ends (arch over flatter base),
    #    PENDING -> click arch mid anchor -> click base mid anchor -> 4-sided patch -> screenshot -> RET
    root, P = project_state()
    if gid in P.items:
        P.items[gid].visible = False                                # (hide first group so the 2-curve markers are unobstructed)
    grp2 = G.createGroup(P, None, 'Patch Corners Test')
    gid2 = grp2.id
    ax0 = c0.x + 0.30 * sc; ax1 = c0.x + 0.66 * sc; adx = ax1 - ax0
    ay_mid = c0.y
    az = c0.z + 0.58 * sc
    E0 = edit.newAnchor(P, V3(ax0, ay_mid, az))
    E1 = edit.newAnchor(P, V3(ax1, ay_mid, az))
    U1 = edit.newAnchor(P, V3(ax0 + 0.25 * adx, ay_mid + 0.14 * sc, az + 0.02 * sc))
    U2 = edit.newAnchor(P, V3(ax0 + 0.50 * adx, ay_mid + 0.20 * sc, az + 0.03 * sc))   # arch middle anchor
    U3 = edit.newAnchor(P, V3(ax0 + 0.75 * adx, ay_mid + 0.14 * sc, az + 0.02 * sc))
    B1 = edit.newAnchor(P, V3(ax0 + 0.25 * adx, ay_mid - 0.04 * sc, az + 0.01 * sc))
    B2 = edit.newAnchor(P, V3(ax0 + 0.50 * adx, ay_mid - 0.06 * sc, az + 0.015 * sc))  # base middle anchor
    B3 = edit.newAnchor(P, V3(ax0 + 0.75 * adx, ay_mid - 0.04 * sc, az + 0.01 * sc))

    c_arch = edit.makeCurve(P, gid2); c_arch.anchors = [E0, U1, U2, U3, E1]; c_arch.dirty = True
    c_base = edit.makeCurve(P, gid2); c_base.anchors = [E0, B1, B2, B3, E1]; c_base.dirty = True
    CM.rebuild_dirty(P)
    with ov():
        sel_mod.commit(bpy.context, root, P, Selection([c_arch.id, c_base.id], []),
                       after_save=lambda: ops_groups.sync_collections(bpy.context, root, P))
    frame_front(root, V3((ax0 + ax1) * 0.5, ay_mid + 0.07 * sc, az), sc * 1.1)
    yield from redraw()

    root, P = project_state()
    ids_before = {p.id for p in P.patches()}
    ev('MOUSEMOVE', 'NOTHING', cx, cy)
    yield from wait(3)
    with ov():
        r_pend = bpy.ops.hairmesh.patch_tool('INVOKE_DEFAULT')
    yield from redraw()
    root, P = project_state()
    new_pend = [p for p in P.patches() if p.id not in ids_before]
    check('2곡선 루프: PENDING 상태로 모달 시작(아직 Patch 없음)',
          r_pend == {'RUNNING_MODAL'} and state.has(patch_tool_mod.DRAW) and len(new_pend) == 0,
          f'{r_pend} new={len(new_pend)}')

    xy_arch = proj_2d(root, U2.pos)
    xy_base = proj_2d(root, B2.pos)
    if check('2곡선 루프: 두 중간 앵커 화면 투영 유효', xy_arch is not None and xy_base is not None, (xy_arch, xy_base)):
        ev('MOUSEMOVE', 'NOTHING', xy_arch.x, xy_arch.y); yield from wait(2)
        ev('LEFTMOUSE', 'PRESS', xy_arch.x, xy_arch.y); yield from wait(2)
        ev('LEFTMOUSE', 'RELEASE', xy_arch.x, xy_arch.y); yield from redraw()

        ev('MOUSEMOVE', 'NOTHING', xy_base.x, xy_base.y); yield from wait(2)
        ev('LEFTMOUSE', 'PRESS', xy_base.x, xy_base.y); yield from wait(2)
        ev('LEFTMOUSE', 'RELEASE', xy_base.x, xy_base.y); yield from redraw()

        root, P = project_state()
        new_now = [p for p in P.patches() if p.id not in ids_before]
        check('2곡선 루프: 두 중간 앵커 클릭 후 4변 Patch 생성',
              len(new_now) == 1 and len(new_now[0].sides) == 4,
              f'count={len(new_now)} sides={len(new_now[0].sides) if new_now else None}')
        shot_win('patch_tool_corners')

        ev('MOUSEMOVE', 'NOTHING', cx, cy); yield from wait(2)
        ev('RET', 'PRESS', cx, cy); yield from wait(2)
        ev('RET', 'RELEASE', cx, cy); yield from redraw()

        root, P = project_state()
        new_done = [p for p in P.patches() if p.id not in ids_before]
        pt2 = new_done[0] if len(new_done) == 1 else None
        d2 = PT.patchData(P, pt2) if pt2 is not None else None
        check('2곡선 루프: 확정 후 4변 Patch와 유효한 patchData',
              not state.has(patch_tool_mod.DRAW) and pt2 is not None and len(pt2.sides) == 4 and d2 is not None,
              f'sides={len(pt2.sides) if pt2 else None} faces={len(d2.faces) if d2 else None}')


def gen_more():
    """review: EDIT corner toggle + Esc, no-change Enter, a save meanwhile, the D pop-up path, a Quad View quadrant"""
    root, P = project_state()
    PT = m('core.patches'); coords = m('blender.coords'); state = m('blender.state'); patch_tool_mod = m('blender.patch_tool')
    Selection = m('core.selection').Selection; sel_mod = m('blender.select'); session = m('blender.session'); IO = m('core.hairmesh_io')
    hm = bpy.context.scene.hairmesh
    pts = [p for p in P.patches() if p.name and len(p.sides) == 4 and P.items.get(p.sides[0]['c']) is not None and P.items[p.sides[0]['c']].parent != P.patches()[0].parent]
    two = [p for p in P.patches() if p.parent == P.patches()[-1].parent]
    if not check('추가 검사용 2곡선 Patch 있음', two, len(P.patches())):
        return
    pid2 = two[-1].id
    _a, region = view3d()
    cx, cy = region.width // 2, region.height // 2

    def cur():
        r_, P_ = project_state()
        return r_, P_, P_.items.get(pid2)

    def vals(q):
        return (q.rows, q.cols, q.bulge, q.flip, [dict(sd) for sd in q.sides]) if q is not None else None

    def saved_vals(r_):
        txt = bpy.data.texts.get(r_.get('hairmesh_text') or '')
        Q = IO.load_project_text(txt.as_string()) if txt is not None else None
        return vals(Q.items.get(pid2)) if Q is not None else None

    def middle_corner(P_, q):
        """a corner of q that is no curve junction (the click on it removes it)"""
        lp = PT.patchLoop(P_, q)
        return next((sd['a0'] for sd in q.sides if sd['a0'] not in lp[1]), None) if lp else None

    def select_only(r_, P_):
        with ov():
            sel_mod.commit(bpy.context, r_, P_, Selection([pid2], []))

    # i. EDIT: click a middle corner (3 sides), Esc -> the 4 sides back
    root, P, q = cur(); select_only(root, P); yield from redraw()
    root, P, q = cur(); before = vals(q)
    aid = middle_corner(P, q)
    ev('MOUSEMOVE', 'NOTHING', cx, cy); yield from wait(3)
    with ov():
        r = bpy.ops.hairmesh.patch_tool('INVOKE_DEFAULT')
    yield from redraw()
    xy = view3d_utils.location_3d_to_region_2d(region, view3d()[0].spaces.active.region_3d, root.matrix_world @ Vector(coords.to_blender(P.anchors[aid].pos))) if aid else None
    if xy is not None:
        ev('MOUSEMOVE', 'NOTHING', xy.x, xy.y); yield from wait(2)
        press('LEFTMOUSE', xy.x, xy.y); yield from redraw()
    root, P, q = cur()
    check('EDIT: 중간 코너 클릭 -> 3변', r == {'RUNNING_MODAL'} and q is not None and len(q.sides) == 3, f'{r} aid={aid} sides={len(q.sides) if q else None}')
    press('ESC', cx, cy); yield from redraw()
    root, P, q = cur()
    check('EDIT: 코너 토글 후 Esc -> 4변·값 복원(메모리·저장본)', not state.has(patch_tool_mod.DRAW) and vals(q) == before and saved_vals(root) == before,
          f'{vals(q)[:4] if q else None} / {before[:4]}')

    # j. EDIT, nothing changed, Enter -> no undo step (one undo then takes the patch's creation away)
    ev('MOUSEMOVE', 'NOTHING', cx, cy); yield from wait(3)
    with ov():
        bpy.ops.hairmesh.patch_tool('INVOKE_DEFAULT')
    yield from redraw()
    press('RET', cx, cy); yield from redraw()
    check('EDIT 변경 없이 Enter -> 모달 종료', not state.has(patch_tool_mod.DRAW))
    with ov():
        bpy.ops.ed.undo()
    yield from redraw(); yield from wait(5)
    root, P, q = cur()
    check('EDIT 변경 없는 Enter는 undo 스텝을 남기지 않음(Undo 1회 = Patch 생성 취소)', q is None, vals(q)[:4] if q else None)
    with ov():
        bpy.ops.ed.redo()
    yield from redraw(); yield from wait(5)
    root, P, q = cur()
    if not check('Redo로 2곡선 Patch 복원', q is not None and vals(q) == before, vals(q)[:4] if q else None):
        return

    # k. a save by something else while the tool runs -> the tool cancels and the patch is saved back as it was
    select_only(root, P); yield from redraw()
    ev('MOUSEMOVE', 'NOTHING', cx, cy); yield from wait(3)
    with ov():
        bpy.ops.hairmesh.patch_tool('INVOKE_DEFAULT')
    yield from redraw()
    press('WHEELUPMOUSE', cx, cy); yield from redraw()
    root, P, q = cur()
    changed_now = q is not None and q.cols == before[1] + 1
    with ov():
        session.save_project(root, P)                               # (as a button of the D or another tool would)
    ev('MOUSEMOVE', 'NOTHING', cx + 5, cy); yield from redraw()
    root, P, q = cur()
    check('모달 중 외부 저장 -> 모달 안전 취소, 값·저장본 원래대로', changed_now and not state.has(patch_tool_mod.DRAW) and vals(q) == before and saved_vals(root) == before,
          f'changed={changed_now} running={state.has(patch_tool_mod.DRAW)} now={vals(q)[:4] if q else None} saved={(saved_vals(root) or ())[:4]}')

    # l. the D pop-up open (its Edit Patch button's path: the tool runs under the pop-up), wheel over the viewport, Esc
    px, py = int(region.width * 0.3), int(region.height * 0.75)
    ev('MOUSEMOVE', 'NOTHING', px, py); yield from wait(3)
    press('D', px, py); yield from wait(12)
    with ov():
        flat = tool_rows = m('blender.tool').flat_items(m('blender.tool').patch_rows(bpy.context, P, q))
    has_btn = any(it[0] == 'op' and it[1] == 'hairmesh.patch_tool' and it[2] == 'Edit Patch' for it in flat)
    with ov():
        r = bpy.ops.hairmesh.patch_tool('INVOKE_DEFAULT')
    yield from redraw()
    wx, wy = int(region.width * 0.8), int(region.height * 0.4)
    ev('MOUSEMOVE', 'NOTHING', wx, wy); yield from wait(2)
    press('WHEELUPMOUSE', wx, wy); yield from redraw()
    root, P, q = cur()
    ok_l = r == {'RUNNING_MODAL'} and q is not None and q.cols == before[1] + 1
    press('ESC', wx, wy); yield from redraw()
    root, P, q = cur()
    check('D 팝업 열린 채 Edit Patch 경로: 휠 반영, Esc 복원', has_btn and ok_l and not state.has(patch_tool_mod.DRAW) and vals(q) == before, f'btn={has_btn} {r} ok={ok_l}')
    press('ESC', px, py); yield from wait(6)

    # m. Quad View: a click in a quadrant (its own view, region.data) toggles the corner under it
    with ov():
        bpy.ops.screen.region_quadview()
    yield from wait(10)
    area = view3d()[0]
    front = Euler((math.pi / 2.0, 0.0, 0.0)).to_quaternion()
    quads = [r_ for r_ in area.regions if r_.type == 'WINDOW' and r_.data is not None]
    qr = next((r_ for r_ in quads if r_.data != area.spaces.active.region_3d and r_.data.view_rotation.rotation_difference(front).angle < 0.05), None)
    if check('Quad View: 정면 사분면 찾음', len(quads) == 4 and qr is not None, f'quads={len(quads)}'):
        root, P, q = cur()
        d = PT.patchData(P, q)
        cen = m('core.vec3').V3()
        for p_ in d.pos:
            cen.add(p_)
        cen.divideScalar(len(d.pos))
        qr.data.view_location = root.matrix_world @ Vector(coords.to_blender(cen))
        qr.data.view_distance = P.S.scale * 1.1 * coords.root_scale(root)
        qr.data.update()
        area.tag_redraw(); yield from wait(8)
        aid = middle_corner(P, q)
        pq = view3d_utils.location_3d_to_region_2d(qr, qr.data, root.matrix_world @ Vector(coords.to_blender(P.anchors[aid].pos))) if aid else None
        evw('MOUSEMOVE', 'NOTHING', qr.x + qr.width // 2, qr.y + qr.height // 2); yield from wait(3)
        with ov():
            r = bpy.ops.hairmesh.patch_tool('INVOKE_DEFAULT')
        yield from redraw()
        if pq is not None:
            evw('MOUSEMOVE', 'NOTHING', qr.x + pq.x, qr.y + pq.y); yield from wait(2)
            evw('LEFTMOUSE', 'PRESS', qr.x + pq.x, qr.y + pq.y); evw('LEFTMOUSE', 'RELEASE', qr.x + pq.x, qr.y + pq.y); yield from redraw()
        root, P, q = cur()
        check('Quad View 사분면 클릭 -> 그 사분면 뷰로 코너 토글(3변)', r == {'RUNNING_MODAL'} and q is not None and len(q.sides) == 3, f'{r} pq={pq} sides={len(q.sides) if q else None}')
        shot_win('patch_tool_quadview')
        evw('ESC', 'PRESS', qr.x + 10, qr.y + 10); evw('ESC', 'RELEASE', qr.x + 10, qr.y + 10); yield from redraw()
        root, P, q = cur()
        check('Quad View Esc -> 복원', not state.has(patch_tool_mod.DRAW) and vals(q) == before)
    with ov():
        bpy.ops.screen.region_quadview()
    yield from wait(6)

    # A different tool welds a corner and saves while the modal wheel edit is still live.
    root, P, q = cur()
    select_only(root, P)
    yield from redraw()
    ev('MOUSEMOVE', 'NOTHING', cx, cy); yield from wait(3)
    with ov():
        bpy.ops.hairmesh.patch_tool('INVOKE_DEFAULT')
    yield from redraw()
    press('WHEELUPMOUSE', cx, cy); yield from redraw()
    root, P, q = cur()
    changed = q.cols == before[1] + 1
    old = P.anchors[q.sides[0]['a0']]
    new = m('core.edit').newAnchor(P, old.pos.clone())
    m('core.weld').weldInto(P, old, new)
    with ov():
        session.save_project(root, P)
    ev('MOUSEMOVE', 'NOTHING', cx + 5, cy); yield from redraw()
    root, P, q = cur()
    check('모달 중 외부 용접 저장 -> 휠만 취소하고 새 연결 유지',
          changed and not state.has(patch_tool_mod.DRAW) and q is not None and PT.validPatch(P, q)
          and q.cols == before[1] and q.sides[0]['a0'] == new.id and saved_vals(root) == vals(q))


def gen_all():
    try:
        yield from gen_main()
        yield from gen_more()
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
