# SPDX-License-Identifier: GPL-3.0-or-later
# Fork (Nemy131/hairmesh): live test of dragging the Bezier handles of a selected anchor (core/handleedit.py,
# blender/handles.py), in a real Blender window with simulated events. Blender 5.3.0 only:
#   blender --factory-startup --enable-event-simulate --window-geometry 0 3240 1600 900 --python tests/bl_live_handleedit_test.py
# (tests/run_live.ps1 -Test tests/bl_live_handleedit_test.py keeps it off the primary monitor.) HM_SHOTS = a folder for
# screenshots of the 3D View (optional).
# Environment: HM_SRC = the hairmesh add-on folder (default: ../hairmesh), HM_EXAMPLE = the Wolfcut .hairmesh.
# The add-on is copied into a temporary extension repository and enabled from there; preferences are never saved.
# Output: "[LIVE] PASS|FAIL <check> | detail", then "[LIVE] SUMMARY 통과 n / 실패 m"; exit code 0 only when all passed.
import sys
sys.dont_write_bytecode = True
import importlib
import math
import os
import shutil
import tempfile
import time
import traceback

import bpy

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.environ.get('HM_SRC') or os.path.join(os.path.dirname(HERE), 'hairmesh')
EXAMPLE = os.environ.get('HM_EXAMPLE') or r'D:\work\아무거나\ZN\Stylized HairMesh Creator HTML V1.0.2\Examples\ExampleProject-Wolfcut.hairmesh'
REPO_MOD = 'handleedit_test'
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
    TMP = tempfile.mkdtemp(prefix='handleedit_')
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


def shot(name, walls=True):
    """a screenshot of the 3D View; walls=False: the live walls hidden for it (the curve and its handles in clear sight)"""
    if not SHOTS:
        return
    if not walls:
        hidden = [o for o in bpy.context.scene.objects if o.get('hairmesh_type') == 'live' and not o.hide_get()]
        for o in hidden:
            o.hide_set(True)
        view3d()[0].tag_redraw()
        bpy.ops.wm.redraw_timer(type='DRAW_WIN_SWAP', iterations=1)
        try:
            shot(name)
        finally:
            for o in hidden:
                o.hide_set(False)
        return
    os.makedirs(SHOTS, exist_ok=True)
    with ov():
        try:
            bpy.ops.screen.screenshot_area(filepath=os.path.join(SHOTS, name + '.png'))
        except Exception as e:
            log('screenshot failed', repr(e))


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


def screen_handles(P, proj, sel):
    HM = m('blender.handles')
    HM._cache.clear()
    return [(h, proj(h.pos)) for h in HM.shown(P, sel)]


def offsets(P, cid, aid):
    from_c = m('core.curves')
    c = P.items[cid]; a = P.anchors[aid]
    H = from_c.curveHandles(P, c, [x.id for x in c.anchors].index(aid))
    return H['hin'].clone().sub(a.pos), H['hout'].clone().sub(a.pos)


def live_sig():
    """the vertices of the live walls (what Convert also builds from the curves' samples)"""
    out = []
    for o in bpy.context.scene.objects:
        if o.get('hairmesh_type') == 'live' and o.type == 'MESH':
            out.append(round(sum(v.co.x * 1.3 + v.co.y * 0.7 + v.co.z for v in o.data.vertices), 6))
    return tuple(out)


def gen_main():
    ok = setup()
    if not check('애드온(포크 사본) 켜짐', ok):
        return
    yield from wait(5)
    _a, _r = view3d()
    for _ in range(2):                                              # (--factory-startup shows the splash: the first click would close it)
        ev('ESC', 'PRESS', _r.width // 2, _r.height // 2); ev('ESC', 'RELEASE', _r.width // 2, _r.height // 2)
        yield from wait(5)
    with ov():
        r = bpy.ops.hairmesh.import_project(filepath=EXAMPLE)
    check('Wolfcut 예제 불러오기', r == {'FINISHED'}, str(r))
    yield from wait(5)
    tool = m('blender.tool')
    with ov():
        bpy.ops.wm.tool_set_by_id(name=tool.TOOL_ID)
        bpy.ops.view3d.view_axis(type='FRONT')
        bpy.ops.view3d.view_all()
    hm = bpy.context.scene.hairmesh
    hm.subtool = 'SELECT'
    yield from wait(10)
    root, P, proj = project_state()
    sel_mod = m('blender.select'); Sel = m('core.selection').Selection; V3 = m('core.vec3').V3
    got = choose(P)
    if not check('시험할 앵커 찾음(커브 하나에만 속한 안쪽 앵커)', got is not None, str(got)):
        return
    _s, cid, aid = got
    c0 = P.items[cid]; k0 = [x.id for x in c0.anchors].index(aid)
    span = c0.anchors[k0 - 1].pos.distanceTo(c0.anchors[k0 + 1].pos)
    yield from frame_on(root, aid, 900, span)
    sel_mod.store(hm, Sel([], [aid]))
    yield from wait(10)
    root, P, proj = project_state()
    sel = sel_mod.load(hm)
    hs = screen_handles(P, proj, sel)
    check('앵커 선택: 핸들 2개 표시', len(hs) == 2 and all(s is not None for _h, s in hs), str([(h.side, s) for h, s in hs]))
    shot('01_handles_shown'); shot('01b_handles_no_walls', walls=False)
    in0, out0 = offsets(P, cid, aid)
    live0 = live_sig()
    hout = next(h for h, _s in hs if h.side == 'out'); sx, sy = proj(hout.pos)[0], proj(hout.pos)[1]
    ax, ay = proj(P.anchors[aid].pos)[0], proj(P.anchors[aid].pos)[1]
    log('anchor px', round(ax), round(ay), 'out handle px', round(sx), round(sy))

    # ---- 1. drag the out handle (aligned), then Shift (corner), release: committed ----
    with ov():
        bpy.ops.ed.undo_push(message='handleedit test mark')
    yield from wait(2)
    for k in range(3):
        ev('MOUSEMOVE', 'NOTHING', sx + 12 - 6 * k, sy); yield from wait(4)
    ev('LEFTMOUSE', 'PRESS', sx, sy); yield from wait(3)
    HM = m('blender.handles')
    check('핸들 클릭: 핸들 드래그 시작(모달)', any(o.bl_idname == 'HAIRMESH_OT_select' for o in win.modal_operators) and HM.dragging == (aid, hout.nb.id),
          f'{[o.bl_idname for o in win.modal_operators]} {HM.dragging}')
    tx, ty = sx + 45, sy + 60
    for f in (0.3, 0.6, 1.0):
        ev('MOUSEMOVE', 'NOTHING', sx + (tx - sx) * f, sy + (ty - sy) * f); yield from wait(3)
    _r, P1, pr1 = project_state()
    i1, o1 = offsets(P1, cid, aid); a1 = P1.anchors[aid]
    q = pr1(a1.pos.clone().add(o1))
    check('정렬 드래그: 핸들이 커서를 따라감(2px 이내)', q is not None and math.hypot(q[0] - tx, q[1] - ty) < 2.0, f'{q} vs ({tx}, {ty})')
    dot = i1.clone().normalize().dot(o1.clone().normalize())
    check('정렬 드래그: 반대 핸들이 일직선, 길이 유지', dot < -1 + 1e-6 and abs(i1.length() - in0.length()) < 1e-6 * max(in0.length(), 1e-9), f'dot {dot:.8f}, 길이 {i1.length():.5f} / {in0.length():.5f}')
    shot('02_drag_aligned'); shot('02b_drag_aligned_no_walls', walls=False)
    ev('LEFT_SHIFT', 'PRESS', tx, ty, shift=True); yield from wait(3)
    _r, P2a, _p = project_state()
    check('Shift 누르는 즉시(마우스 정지) 코너로 전환', offsets(P2a, cid, aid)[0].distanceTo(in0) < 1e-6 * max(in0.length(), 1e-9),
          f'{offsets(P2a, cid, aid)[0].distanceTo(in0):.2e}')
    ev('MOUSEMOVE', 'NOTHING', tx + 2, ty + 1, shift=True); yield from wait(3)
    _r, P2, _p = project_state()
    i2, o2 = offsets(P2, cid, aid)
    check('Shift(코너): 반대 핸들이 눌렀을 때 자리로', i2.distanceTo(in0) < 1e-6 * max(in0.length(), 1e-9) and o2.distanceTo(o1) > 0, f'{i2.distanceTo(in0):.2e}')
    shot('03_drag_corner_shift'); shot('03b_drag_corner_no_walls', walls=False)
    ev('LEFTMOUSE', 'RELEASE', tx + 2, ty + 1, shift=True); yield from wait(3)
    ev('LEFT_SHIFT', 'RELEASE', tx + 2, ty + 1); yield from wait(8)
    _r, P3, pr3 = project_state()
    i3, o3 = offsets(P3, cid, aid)
    check('놓기: 저장된 프로젝트에 고친 핸들(코너) 유지, 앵커 고정 표시', P3.anchors[aid].man and i3.distanceTo(in0) < 1e-6 * max(in0.length(), 1e-9) and o3.distanceTo(o2) < 1e-9,
          f'man {P3.anchors[aid].man}')
    check('놓기 뒤 모달 없음', not any(o.bl_idname.startswith('HAIRMESH') for o in win.modal_operators))
    yield from wait(10)
    live1 = live_sig()
    if live0:
        check('라이브 벽(변환과 같은 샘플)이 핸들 편집을 반영', live1 != live0, f'{live0[:3]} -> {live1[:3]}')
    else:
        log('INFO 라이브 벽 없음: 메시 반영 확인 생략')
    shot('04_released')

    # ---- 2. Undo: back to automatic handles ----
    with ov():
        bpy.ops.ed.undo()
    yield from wait(8)
    _r, P4, _p = project_state()
    i4, o4 = offsets(P4, cid, aid)
    check('Undo 1번: 핸들 원래대로, 고정 표시 없음', not P4.anchors[aid].man and i4.distanceTo(in0) < 1e-9 and o4.distanceTo(out0) < 1e-9,
          f'{i4.distanceTo(in0):.2e} {o4.distanceTo(out0):.2e}')

    # ---- 3. Esc mid drag ----
    hm = bpy.context.scene.hairmesh
    sel_mod.store(hm, Sel([], [aid])); yield from wait(5)
    _r, P5, pr5 = project_state()
    hs = screen_handles(P5, pr5, sel_mod.load(hm))
    hin = next(h for h, _s in hs if h.side == 'in'); sx, sy = pr5(hin.pos)[0], pr5(hin.pos)[1]
    ev('MOUSEMOVE', 'NOTHING', sx, sy); yield from wait(3)
    ev('LEFTMOUSE', 'PRESS', sx, sy); yield from wait(3)
    ev('MOUSEMOVE', 'NOTHING', sx - 40, sy + 30); yield from wait(3)
    _r, P6, _p = project_state()
    moved = offsets(P6, cid, aid)[0].distanceTo(in0) > 1e-6
    ev('ESC', 'PRESS', sx - 40, sy + 30); ev('ESC', 'RELEASE', sx - 40, sy + 30); yield from wait(3)
    ev('LEFTMOUSE', 'RELEASE', sx - 40, sy + 30); yield from wait(5)
    _r, P7, _p = project_state()
    i7, o7 = offsets(P7, cid, aid)
    check('Esc: 드래그 중 움직였다가 원래대로', moved and not P7.anchors[aid].man and i7.distanceTo(in0) < 1e-9 and o7.distanceTo(out0) < 1e-9)

    # ---- 4. a click on a handle that moves nothing changes nothing ----
    ev('MOUSEMOVE', 'NOTHING', sx, sy); yield from wait(3)
    ev('LEFTMOUSE', 'PRESS', sx, sy); yield from wait(3)
    ev('LEFTMOUSE', 'RELEASE', sx, sy); yield from wait(5)
    _r, P8, _p = project_state()
    check('핸들 클릭만: 아무것도 안 바뀜(고정 안 됨), 선택 유지', not P8.anchors[aid].man and sel_mod.load(bpy.context.scene.hairmesh).anchors == [aid])

    # ---- 5. edit again, then move the anchor and Smoothness: the handles stay; Recalculate: automatic ----
    ev('MOUSEMOVE', 'NOTHING', sx, sy); yield from wait(3)
    ev('LEFTMOUSE', 'PRESS', sx, sy); yield from wait(3)
    ev('MOUSEMOVE', 'NOTHING', sx - 30, sy - 35); yield from wait(3)
    ev('LEFTMOUSE', 'RELEASE', sx - 30, sy - 35); yield from wait(8)
    _r, P9, _p = project_state()
    i9, o9 = offsets(P9, cid, aid)
    with ov():
        bpy.ops.hairmesh.move_anchors(delta=(0.5 * span / 3, 0.3 * span / 3, 0.0), handles_follow=False)
    yield from wait(5)
    _r, P10, _p = project_state()
    i10, o10 = offsets(P10, cid, aid)
    check('앵커 이동: 고친 핸들 방향·길이 유지', i10.distanceTo(i9) < 1e-6 * span and o10.distanceTo(o9) < 1e-6 * span, f'{i10.distanceTo(i9):.2e} {o10.distanceTo(o9):.2e}')
    bpy.context.scene.hairmesh.anchor_smooth = 0.2
    yield from wait(5)
    _r, P11, _p = project_state()
    i11, o11 = offsets(P11, cid, aid)
    check('Smoothness 슬라이더: 고친 앵커에 무영향', P11.anchors[aid].smooth == 1 and i11.distanceTo(i10) < 1e-9 and o11.distanceTo(o10) < 1e-9)
    shot('05_after_move')
    with ov():
        r = bpy.ops.hairmesh.move_anchors(delta=(-0.5 * span / 3, -0.3 * span / 3, 0.0), handles_follow=True)
    yield from wait(5)
    _r, moved, _p = project_state()
    changed = moved.items[cid].ovr[aid]
    check('Handles Follow 켜고 이동: 고정 핸들이 따라감', r == {'FINISHED'} and moved.anchors[aid].man
          and max(changed.in_.distanceTo(i11), changed.out.distanceTo(o11)) > 1e-6 * span)
    with ov():
        r = bpy.ops.hairmesh.recalc_handles()
    yield from wait(5)
    _r, P12, _p = project_state()
    check('Recalculate Handles: 자동 핸들로 복귀', r == {'FINISHED'} and not P12.anchors[aid].man and cid in P12.items and aid not in P12.items[cid].ovr, str(r))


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
