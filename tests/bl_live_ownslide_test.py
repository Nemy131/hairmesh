# SPDX-License-Identifier: GPL-3.0-or-later
# Fork (Nemy131/hairmesh): live test of the slide along its own curve (Ctrl while dragging one anchor, and in the Move
# gizmo), in a real Blender window with simulated events. Blender 5.3.0 only:
#   blender --factory-startup --enable-event-simulate --window-geometry 0 3240 1600 900 --python tests/bl_live_ownslide_test.py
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
REPO_MOD = 'ownslide_test'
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
    TMP = tempfile.mkdtemp(prefix='ownslide_')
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


def ovr_sig(P, ids):
    out = {}
    for cid in ids:
        c = P.items.get(cid)
        if c is None:
            continue
        out[cid] = tuple(sorted((k, None if o.in_ is None else tuple(round(v, 9) for v in o.in_.toArray()),
                                 None if o.out is None else tuple(round(v, 9) for v in o.out.toArray())) for k, o in c.ovr.items()))
    return out


def dist_poly(p, pts):
    bd = math.inf
    for j in range(len(pts) - 1):
        a = pts[j]; ab = pts[j + 1].clone().sub(a); l2 = ab.lengthSq()
        f = 0 if l2 <= 0 else min(1, max(0, p.clone().sub(a).dot(ab) / l2))
        bd = min(bd, a.clone().addScaledVector(ab, f).distanceTo(p))
    return bd


_FINE = {}


def fine(W):
    """the window's exact curve, densely: the anchor now sits on the cubic itself, not on the 48-per-segment polyline"""
    if id(W) not in _FINE:
        OS = m('core.ownslide')
        _FINE[id(W)] = (W, [OS.point_at(W, W.total() * k / 3000)[0] for k in range(3001)])
    return _FINE[id(W)][1]


def choose(P):
    """an interior anchor with one window (one curve through it, open), the window long in the model"""
    OS = m('core.ownslide')
    best = None
    for c in P.curves():
        if c.closed:
            continue
        for k, a in enumerate(c.anchors):
            if not (0 < k < len(c.anchors) - 1):
                continue
            hosts = OS.windows(P, a)
            if len(hosts) != 1 or hosts[0] is not c or len(P.anchor_curves().get(a.id, ())) != 1:
                continue
            W = OS.open_window(P, c, a)
            OS.restore(P, W.snap)
            bend = W.pts[0].distanceTo(W.pts[-1]) / W.total()       # (a bent window shows the slide better: not a straight line)
            score = W.total() * (1.5 - bend)
            if best is None or score > best[0]:
                best = (score, c.id, a.id)
    return best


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
    area, region = view3d()
    root, P, proj = project_state()
    sel_mod = m('blender.select'); ops_select = m('blender.ops_select'); OS_ = m('core.ownslide')
    got = choose(P)
    if not check('시험할 앵커 찾음(커브 하나에만 속한 내부 앵커)', got is not None, str(got)):
        return
    _score, cid, aid = got
    Wc = OS_.open_window(P, P.items[cid], P.anchors[aid]); OS_.restore(P, Wc.snap)
    yield from frame_on(root, aid, 500, Wc.total())
    sel_mod.store(hm, m('core.selection').Selection([cid], []))     # (the anchors show with their curve)
    yield from wait(10)
    root, P, proj = project_state()
    with ov():
        v = ops_select.View.of(bpy.context)
    sa = proj(P.anchors[aid].pos)
    clickable = m('blender.pick').pick_anchor(v.anchors(sel_mod.load(hm)), proj, sa[0], sa[1], 10) is P.anchors[aid]
    if not check('시험 앵커가 화면에서 클릭 가능', clickable, f'{sa}'):
        return
    Lpx = 0
    log('anchor', aid, 'curve', cid, 'window px', round(Lpx))
    OS = m('core.ownslide')

    def kept():
        """the window as Ctrl will find it, from the current model (restored at once)"""
        _r, P_, pr = project_state()
        c_ = P_.items[cid]; a_ = P_.anchors[aid]
        W_ = OS.open_window(P_, c_, a_); OS.restore(P_, W_.snap)
        return P_, pr, W_

    P0, pr, W0 = kept()
    pos0 = P0.anchors[aid].pos.clone()
    neigh = (W0.prev.id, W0.nxt.id)
    curves0 = [h.id for h in P0.curves() if any(x.id in (aid, *neigh) for x in h.anchors)]
    sig0 = ovr_sig(P0, curves0)
    S = [pr(p) for p in W0.pts]
    log('window on screen px', round(sum(math.hypot(S[k][0] - S[k - 1][0], S[k][1] - S[k - 1][1]) for k in range(1, len(S)))))

    def at_frac(f):
        s = f * W0.total()
        p, _t = OS.point_at(W0, s)
        q = pr(p)
        return q[0], q[1], s

    sx, sy = pr(pos0)[0], pr(pos0)[1]

    # ---- 1. drag, Ctrl, along the curve, then Esc ----
    for k in range(3):                                              # (the window takes its first events to wake up)
        ev('MOUSEMOVE', 'NOTHING', sx + 20 - 10 * k, sy); yield from wait(4)
    ev('LEFTMOUSE', 'PRESS', sx, sy); yield from wait(3)
    log('after press: tool', win.workspace.tools.from_space_view3d_mode('OBJECT', create=False).idname, 'ops', [o.bl_idname for o in wm.operators][-3:], 'win', win.x, win.y, win.width, win.height, 'region', region.x, region.y)
    check('LMB 드래그가 시작됨(모달)', any(o.bl_idname == 'HAIRMESH_OT_select' for o in win.modal_operators), str([o.bl_idname for o in win.modal_operators]))
    ev('LEFT_CTRL', 'PRESS', sx, sy, ctrl=True); yield from wait(3)
    on_ok = True; between = True; worst = 0.0; trace = []
    for f in (0.2, 0.35, 0.65, 0.8, 0.97):
        x, y, s_exp = at_frac(f)
        ev('MOUSEMOVE', 'NOTHING', x, y, ctrl=True); yield from wait(3)
        _r, P1, _p = project_state()
        a1 = P1.anchors[aid]
        d = dist_poly(a1.pos, fine(W0)); worst = max(worst, d)
        s_now = OS.s_from_point(W0, a1.pos)
        trace.append((f, round(s_now / W0.total(), 3)))
        on_ok = on_ok and d < 1e-5 * max(W0.total(), 1)
        between = between and W0.lo - 1e-9 <= s_now <= W0.hi + 1e-9
    check('Ctrl 드래그: 앵커가 같은 커브(Ctrl 때의 모양) 위에 있음', on_ok, f'최대 거리 {worst:.2e}')
    check('Ctrl 드래그: 앵커가 이웃 앵커 사이에 머묾', between, str(trace))
    check('Ctrl 드래그: 커서를 따라감(창 비율 0.2→0.8 순서대로)', trace[0][1] < trace[1][1] < trace[2][1] < trace[3][1], str(trace))
    x, y, _s = at_frac(1.0)
    ev('MOUSEMOVE', 'NOTHING', x + (x - S[-2][0]) * 20, y + (y - S[-2][1]) * 20, ctrl=True); yield from wait(3)
    _r, P1, _p = project_state(); s_end = OS.s_from_point(W0, P1.anchors[aid].pos)
    check('Ctrl 드래그: 이웃 앵커 너머로 끌어도 앞에서 멈춤', abs(s_end - W0.hi) < 1e-6 * W0.total() + 1e-9, f'{s_end:.5f} / hi {W0.hi:.5f}')
    ev('ESC', 'PRESS', x, y, ctrl=True); yield from wait(2); ev('ESC', 'RELEASE', x, y, ctrl=True)
    ev('LEFT_CTRL', 'RELEASE', x, y); yield from wait(2)
    ev('LEFTMOUSE', 'RELEASE', x, y); yield from wait(5)
    _r, P2, _p = project_state()
    check('Esc: 앵커가 원래 자리', P2.anchors[aid].pos.distanceTo(pos0) < 1e-9, f'{P2.anchors[aid].pos.distanceTo(pos0):.2e}')
    check('Esc: 고정 핸들(ovr)도 원래대로', ovr_sig(P2, curves0) == sig0)
    check('Esc 뒤 모달 없음', not any(o.bl_idname.startswith('HAIRMESH') for o in win.modal_operators), str([o.bl_idname for o in win.modal_operators]))

    # ---- 2. drag, Ctrl, release: committed; Undo ----
    with ov():
        bpy.ops.ed.undo_push(message='ownslide test mark')
    yield from wait(2)
    ev('MOUSEMOVE', 'NOTHING', sx, sy); yield from wait(2)
    ev('LEFTMOUSE', 'PRESS', sx, sy); yield from wait(3)
    ev('LEFT_CTRL', 'PRESS', sx, sy, ctrl=True); yield from wait(2)
    x, y, s_exp = at_frac(0.75)
    ev('MOUSEMOVE', 'NOTHING', x, y, ctrl=True); yield from wait(3)
    ev('LEFTMOUSE', 'RELEASE', x, y, ctrl=True); yield from wait(3)
    ev('LEFT_CTRL', 'RELEASE', x, y); yield from wait(8)
    _r, P3, _p = project_state()
    a3 = P3.anchors[aid]; s3 = OS.s_from_point(W0, a3.pos)
    check('놓기: 저장된 프로젝트에서 앵커가 같은 커브 위', dist_poly(a3.pos, fine(W0)) < 1e-5 * W0.total(), f'{dist_poly(a3.pos, fine(W0)):.2e}')
    check('놓기: 이웃 앵커 사이', W0.lo - 1e-9 <= s3 <= W0.hi + 1e-9 and s3 > W0.s0, f's {s3 / W0.total():.3f}, s0 {W0.s0 / W0.total():.3f}')
    c3 = P3.items[cid]
    check('놓기: 커브의 앵커 순서와 이웃 그대로', [x.id for x in c3.anchors].index(aid) == [x.id for x in P0.items[cid].anchors].index(aid))
    check('놓기: 용접 파이가 뜨지 않음', not any(o.bl_idname == 'WM_OT_call_menu_pie' for o in win.modal_operators))
    # the shape: the curve's samples near the kept window
    from_c = max(dist_poly(sm.p, W0.pts) for sm in c3.samples if sm.seg in (c3.anchors.index(a3) - 1, c3.anchors.index(a3)))
    check('놓기: 창 안 모양 유지(창 길이의 2% 이내)', from_c < 0.02 * W0.total(), f'최대 이탈 {from_c:.4f} / 창 {W0.total():.3f}')
    with ov():
        bpy.ops.ed.undo()
    yield from wait(8)
    _r, P4, _p = project_state()
    check('Undo 1번: 앵커와 핸들이 원래대로', P4.anchors[aid].pos.distanceTo(pos0) < 1e-6 and ovr_sig(P4, curves0) == sig0,
          f'{P4.anchors[aid].pos.distanceTo(pos0):.2e}')

    # ---- 3. Ctrl let go mid-drag: free again from there, no jump ----
    ev('MOUSEMOVE', 'NOTHING', sx, sy); yield from wait(2)
    ev('LEFTMOUSE', 'PRESS', sx, sy); yield from wait(3)
    ev('LEFT_CTRL', 'PRESS', sx, sy, ctrl=True); yield from wait(2)
    x, y, _s = at_frac(0.3)
    ev('MOUSEMOVE', 'NOTHING', x, y, ctrl=True); yield from wait(3)
    _r, P5, _p = project_state(); before = P5.anchors[aid].pos.clone()
    ev('LEFT_CTRL', 'RELEASE', x, y); yield from wait(3)
    _r, P5, _p = project_state(); after = P5.anchors[aid].pos.clone()
    check('Ctrl 떼기: 그 자리에서 튀지 않음', before.distanceTo(after) < 1e-6 * W0.total() + 1e-9, f'{before.distanceTo(after):.2e}')
    ev('MOUSEMOVE', 'NOTHING', x + 30, y + 30); yield from wait(3)
    _r, P5, _p = project_state(); free = P5.anchors[aid].pos.clone()
    check('Ctrl 떼기: 이후 자유 이동(커브를 벗어남)', dist_poly(free, W0.pts) > 1e-4 * W0.total(), f'{dist_poly(free, W0.pts):.3e}')
    ev('ESC', 'PRESS', x + 30, y + 30); ev('ESC', 'RELEASE', x + 30, y + 30); yield from wait(2)
    ev('LEFTMOUSE', 'RELEASE', x + 30, y + 30); yield from wait(5)
    _r, P6, _p = project_state()
    check('Ctrl 떼고 Esc: 원래대로', P6.anchors[aid].pos.distanceTo(pos0) < 1e-9 and ovr_sig(P6, curves0) == sig0)

    # ---- 4. plain drag (no Ctrl) unchanged: the anchor leaves the curve ----
    ev('MOUSEMOVE', 'NOTHING', sx, sy); yield from wait(2)
    ev('LEFTMOUSE', 'PRESS', sx, sy); yield from wait(3)
    ev('MOUSEMOVE', 'NOTHING', sx + 25, sy + 40); yield from wait(3)
    _r, P7, _p = project_state()
    check('Ctrl 없이: 평소처럼 평면 드래그', dist_poly(P7.anchors[aid].pos, W0.pts) > 1e-4 * W0.total() and not ovr_sig(P7, curves0) != sig0)
    ev('ESC', 'PRESS', sx + 25, sy + 40); ev('ESC', 'RELEASE', sx + 25, sy + 40); yield from wait(2)
    ev('LEFTMOUSE', 'RELEASE', sx + 25, sy + 40); yield from wait(5)

    # ---- 5. the Move gizmo: Ctrl on one anchor ----
    sel = m('core.selection').Selection([], [aid])
    hm = bpy.context.scene.hairmesh                                  # (again: an undo frees the old one)
    sel_mod.store(hm, sel)
    hm.gizmo_mode = 'TRANSLATE'
    yield from wait(5)
    ev('MOUSEMOVE', 'NOTHING', sx, sy); yield from wait(2)
    with ov():
        r = bpy.ops.hairmesh.gizmo_drag('INVOKE_DEFAULT', mode='TRANSLATE', axis='VIEW')
    yield from wait(2)
    check('기즈모 드래그 시작', 'RUNNING_MODAL' in r, str(r))
    ev('LEFT_CTRL', 'PRESS', sx, sy, ctrl=True); yield from wait(2)
    x, y, _s = at_frac(0.7)
    ev('MOUSEMOVE', 'NOTHING', x, y, ctrl=True); yield from wait(3)
    _r, P8, _p = project_state(); a8 = P8.anchors[aid]; s8 = OS.s_from_point(W0, a8.pos)
    check('기즈모 Ctrl: 같은 커브 위, 이웃 사이', dist_poly(a8.pos, fine(W0)) < 1e-5 * W0.total() and W0.lo - 1e-9 <= s8 <= W0.hi + 1e-9,
          f'거리 {dist_poly(a8.pos, fine(W0)):.2e}, s {s8 / W0.total():.3f}')
    ev('ESC', 'PRESS', x, y, ctrl=True); ev('ESC', 'RELEASE', x, y, ctrl=True); yield from wait(2)
    ev('LEFT_CTRL', 'RELEASE', x, y); yield from wait(5)
    _r, P9, _p = project_state()
    check('기즈모 Esc: 원래대로', P9.anchors[aid].pos.distanceTo(pos0) < 1e-9 and ovr_sig(P9, curves0) == sig0,
          f'{P9.anchors[aid].pos.distanceTo(pos0):.2e}')
    # the non-modal form (Adjust Last Operation): the move along the view, then onto its own curve
    tgt, _t = OS.point_at(W0, 0.7 * W0.total())
    delta = tgt.clone().sub(pos0)
    with ov():
        bpy.ops.ed.undo_push(message='ownslide test: before the gizmo exec')
        r = bpy.ops.hairmesh.gizmo_drag(mode='TRANSLATE', delta=delta.toArray(), own_slide=True)
    yield from wait(5)
    _r, P10, _p = project_state(); a10 = P10.anchors[aid]
    check('기즈모 비모달(own_slide): 커브 위의 그 자리', r == {'FINISHED'} and a10.pos.distanceTo(tgt) < 1e-4 * W0.total(),
          f'{r} {a10.pos.distanceTo(tgt):.2e}')
    with ov():
        bpy.ops.ed.undo()
    yield from wait(5)
    bpy.context.scene.hairmesh.gizmo_mode = 'NONE'
    yield from wait(2)
    _r, P11, _p = project_state()
    check('기즈모 비모달 Undo: 원래대로(불러온 프로젝트는 그대로)', P11.anchors[aid].pos.distanceTo(pos0) < 1e-6)
    STATE['case1'] = (cid, aid)


STATE = {}


def find(P, want):
    """an anchor for a case: 'end' (the last anchor of an open curve of its own) or 'fork' (an anchor where curves
    part: two or more windows)"""
    OS = m('core.ownslide')
    best = None; ac = P.anchor_curves()
    for c in P.curves():
        for k, a in enumerate(c.anchors):
            if a.att is not None:
                continue
            ws = OS.windows(P, a)
            if want == 'end':
                if c.closed or k != len(c.anchors) - 1 or ws != [c] or len(ac.get(a.id, ())) != 1:
                    continue
            elif len(OS.open_windows(P, a)) < 2:                     # (two windows it may really slide in)
                continue
            W = OS.open_window(P, ws[0], a)
            if W.bad:
                continue
            score = W.total()
            if want == 'fork':                                      # (the windows that part most, for the size of the first)
                Ws = OS.open_windows(P, a); W = Ws[0]

                def far(Wi, Wj):                                    # (how far Wi gets from Wj: both must leave the other)
                    return max(dist_poly(OS.point_at(Wi, (0.05 + 0.1 * k) * Wi.total())[0], Wj.pts) for k in range(10))
                score = max(min(far(Wi, Wj), far(Wj, Wi)) for Wi in Ws for Wj in Ws if Wi is not Wj) / max(W.total(), 1e-9)
            if best is None or score > best[0]:
                best = (score, c.id, a.id)
    return best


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
    area, region = view3d()
    root, P, proj = project_state()
    sel_mod = m('blender.select'); ops_select = m('blender.ops_select'); OS_ = m('core.ownslide')
    got = choose(P)
    if not check('시험할 앵커 찾음(커브 하나에만 속한 내부 앵커)', got is not None, str(got)):
        return
    _score, cid, aid = got
    Wc = OS_.open_window(P, P.items[cid], P.anchors[aid]); OS_.restore(P, Wc.snap)
    yield from frame_on(root, aid, 500, Wc.total())
    sel_mod.store(hm, m('core.selection').Selection([cid], []))     # (the anchors show with their curve)
    yield from wait(10)
    root, P, proj = project_state()
    with ov():
        v = ops_select.View.of(bpy.context)
    sa = proj(P.anchors[aid].pos)
    clickable = m('blender.pick').pick_anchor(v.anchors(sel_mod.load(hm)), proj, sa[0], sa[1], 10) is P.anchors[aid]
    if not check('시험 앵커가 화면에서 클릭 가능', clickable, f'{sa}'):
        return
    Lpx = 0
    log('anchor', aid, 'curve', cid, 'window px', round(Lpx))
    OS = m('core.ownslide')

    def kept():
        """the window as Ctrl will find it, from the current model (restored at once)"""
        _r, P_, pr = project_state()
        c_ = P_.items[cid]; a_ = P_.anchors[aid]
        W_ = OS.open_window(P_, c_, a_); OS.restore(P_, W_.snap)
        return P_, pr, W_

    P0, pr, W0 = kept()
    pos0 = P0.anchors[aid].pos.clone()
    neigh = (W0.prev.id, W0.nxt.id)
    curves0 = [h.id for h in P0.curves() if any(x.id in (aid, *neigh) for x in h.anchors)]
    sig0 = ovr_sig(P0, curves0)
    S = [pr(p) for p in W0.pts]
    log('window on screen px', round(sum(math.hypot(S[k][0] - S[k - 1][0], S[k][1] - S[k - 1][1]) for k in range(1, len(S)))))

    def at_frac(f):
        s = f * W0.total()
        p, _t = OS.point_at(W0, s)
        q = pr(p)
        return q[0], q[1], s

    sx, sy = pr(pos0)[0], pr(pos0)[1]

    # ---- 1. drag, Ctrl, along the curve, then Esc ----
    for k in range(3):                                              # (the window takes its first events to wake up)
        ev('MOUSEMOVE', 'NOTHING', sx + 20 - 10 * k, sy); yield from wait(4)
    ev('LEFTMOUSE', 'PRESS', sx, sy); yield from wait(3)
    log('after press: tool', win.workspace.tools.from_space_view3d_mode('OBJECT', create=False).idname, 'ops', [o.bl_idname for o in wm.operators][-3:], 'win', win.x, win.y, win.width, win.height, 'region', region.x, region.y)
    check('LMB 드래그가 시작됨(모달)', any(o.bl_idname == 'HAIRMESH_OT_select' for o in win.modal_operators), str([o.bl_idname for o in win.modal_operators]))
    ev('LEFT_CTRL', 'PRESS', sx, sy, ctrl=True); yield from wait(3)
    on_ok = True; between = True; worst = 0.0; trace = []
    for f in (0.2, 0.35, 0.65, 0.8, 0.97):
        x, y, s_exp = at_frac(f)
        ev('MOUSEMOVE', 'NOTHING', x, y, ctrl=True); yield from wait(3)
        _r, P1, _p = project_state()
        a1 = P1.anchors[aid]
        d = dist_poly(a1.pos, fine(W0)); worst = max(worst, d)
        s_now = OS.s_from_point(W0, a1.pos)
        trace.append((f, round(s_now / W0.total(), 3)))
        on_ok = on_ok and d < 1e-5 * max(W0.total(), 1)
        between = between and W0.lo - 1e-9 <= s_now <= W0.hi + 1e-9
    check('Ctrl 드래그: 앵커가 같은 커브(Ctrl 때의 모양) 위에 있음', on_ok, f'최대 거리 {worst:.2e}')
    check('Ctrl 드래그: 앵커가 이웃 앵커 사이에 머묾', between, str(trace))
    check('Ctrl 드래그: 커서를 따라감(창 비율 0.2→0.8 순서대로)', trace[0][1] < trace[1][1] < trace[2][1] < trace[3][1], str(trace))
    x, y, _s = at_frac(1.0)
    ev('MOUSEMOVE', 'NOTHING', x + (x - S[-2][0]) * 20, y + (y - S[-2][1]) * 20, ctrl=True); yield from wait(3)
    _r, P1, _p = project_state(); s_end = OS.s_from_point(W0, P1.anchors[aid].pos)
    check('Ctrl 드래그: 이웃 앵커 너머로 끌어도 앞에서 멈춤', abs(s_end - W0.hi) < 1e-6 * W0.total() + 1e-9, f'{s_end:.5f} / hi {W0.hi:.5f}')
    ev('ESC', 'PRESS', x, y, ctrl=True); yield from wait(2); ev('ESC', 'RELEASE', x, y, ctrl=True)
    ev('LEFT_CTRL', 'RELEASE', x, y); yield from wait(2)
    ev('LEFTMOUSE', 'RELEASE', x, y); yield from wait(5)
    _r, P2, _p = project_state()
    check('Esc: 앵커가 원래 자리', P2.anchors[aid].pos.distanceTo(pos0) < 1e-9, f'{P2.anchors[aid].pos.distanceTo(pos0):.2e}')
    check('Esc: 고정 핸들(ovr)도 원래대로', ovr_sig(P2, curves0) == sig0)
    check('Esc 뒤 모달 없음', not any(o.bl_idname.startswith('HAIRMESH') for o in win.modal_operators), str([o.bl_idname for o in win.modal_operators]))

    # ---- 2. drag, Ctrl, release: committed; Undo ----
    with ov():
        bpy.ops.ed.undo_push(message='ownslide test mark')
    yield from wait(2)
    ev('MOUSEMOVE', 'NOTHING', sx, sy); yield from wait(2)
    ev('LEFTMOUSE', 'PRESS', sx, sy); yield from wait(3)
    ev('LEFT_CTRL', 'PRESS', sx, sy, ctrl=True); yield from wait(2)
    x, y, s_exp = at_frac(0.75)
    ev('MOUSEMOVE', 'NOTHING', x, y, ctrl=True); yield from wait(3)
    ev('LEFTMOUSE', 'RELEASE', x, y, ctrl=True); yield from wait(3)
    ev('LEFT_CTRL', 'RELEASE', x, y); yield from wait(8)
    _r, P3, _p = project_state()
    a3 = P3.anchors[aid]; s3 = OS.s_from_point(W0, a3.pos)
    check('놓기: 저장된 프로젝트에서 앵커가 같은 커브 위', dist_poly(a3.pos, fine(W0)) < 1e-5 * W0.total(), f'{dist_poly(a3.pos, fine(W0)):.2e}')
    check('놓기: 이웃 앵커 사이', W0.lo - 1e-9 <= s3 <= W0.hi + 1e-9 and s3 > W0.s0, f's {s3 / W0.total():.3f}, s0 {W0.s0 / W0.total():.3f}')
    c3 = P3.items[cid]
    check('놓기: 커브의 앵커 순서와 이웃 그대로', [x.id for x in c3.anchors].index(aid) == [x.id for x in P0.items[cid].anchors].index(aid))
    check('놓기: 용접 파이가 뜨지 않음', not any(o.bl_idname == 'WM_OT_call_menu_pie' for o in win.modal_operators))
    # the shape: the curve's samples near the kept window
    from_c = max(dist_poly(sm.p, W0.pts) for sm in c3.samples if sm.seg in (c3.anchors.index(a3) - 1, c3.anchors.index(a3)))
    check('놓기: 창 안 모양 유지(창 길이의 2% 이내)', from_c < 0.02 * W0.total(), f'최대 이탈 {from_c:.4f} / 창 {W0.total():.3f}')
    with ov():
        bpy.ops.ed.undo()
    yield from wait(8)
    _r, P4, _p = project_state()
    check('Undo 1번: 앵커와 핸들이 원래대로', P4.anchors[aid].pos.distanceTo(pos0) < 1e-6 and ovr_sig(P4, curves0) == sig0,
          f'{P4.anchors[aid].pos.distanceTo(pos0):.2e}')

    # ---- 3. Ctrl let go mid-drag: free again from there, no jump ----
    ev('MOUSEMOVE', 'NOTHING', sx, sy); yield from wait(2)
    ev('LEFTMOUSE', 'PRESS', sx, sy); yield from wait(3)
    ev('LEFT_CTRL', 'PRESS', sx, sy, ctrl=True); yield from wait(2)
    x, y, _s = at_frac(0.3)
    ev('MOUSEMOVE', 'NOTHING', x, y, ctrl=True); yield from wait(3)
    _r, P5, _p = project_state(); before = P5.anchors[aid].pos.clone()
    ev('LEFT_CTRL', 'RELEASE', x, y); yield from wait(3)
    _r, P5, _p = project_state(); after = P5.anchors[aid].pos.clone()
    check('Ctrl 떼기: 그 자리에서 튀지 않음', before.distanceTo(after) < 1e-6 * W0.total() + 1e-9, f'{before.distanceTo(after):.2e}')
    ev('MOUSEMOVE', 'NOTHING', x + 30, y + 30); yield from wait(3)
    _r, P5, _p = project_state(); free = P5.anchors[aid].pos.clone()
    check('Ctrl 떼기: 이후 자유 이동(커브를 벗어남)', dist_poly(free, W0.pts) > 1e-4 * W0.total(), f'{dist_poly(free, W0.pts):.3e}')
    ev('ESC', 'PRESS', x + 30, y + 30); ev('ESC', 'RELEASE', x + 30, y + 30); yield from wait(2)
    ev('LEFTMOUSE', 'RELEASE', x + 30, y + 30); yield from wait(5)
    _r, P6, _p = project_state()
    check('Ctrl 떼고 Esc: 원래대로', P6.anchors[aid].pos.distanceTo(pos0) < 1e-9 and ovr_sig(P6, curves0) == sig0)

    # ---- 4. plain drag (no Ctrl) unchanged: the anchor leaves the curve ----
    bp = wm.hairmesh_brush
    was_follow = bp.brush_follow
    bp.brush_follow = False
    try:
        _, current, project = project_state()
        sx, sy = project(current.anchors[aid].pos)[:2]
        ev('MOUSEMOVE', 'NOTHING', sx, sy); yield from wait(2)
        ev('LEFTMOUSE', 'PRESS', sx, sy); yield from wait(3)
        ev('MOUSEMOVE', 'NOTHING', sx + 25, sy + 40); yield from wait(3)
        _r, P7, _p = project_state()
        check('Ctrl 없이: 평소처럼 평면 드래그', dist_poly(P7.anchors[aid].pos, W0.pts) > 1e-4 * W0.total() and not ovr_sig(P7, curves0) != sig0)
        ev('ESC', 'PRESS', sx + 25, sy + 40); ev('ESC', 'RELEASE', sx + 25, sy + 40); yield from wait(2)
        ev('LEFTMOUSE', 'RELEASE', sx + 25, sy + 40); yield from wait(5)
    finally:
        bp.brush_follow = was_follow

    # ---- 5. the Move gizmo: Ctrl on one anchor ----
    sel = m('core.selection').Selection([], [aid])
    hm = bpy.context.scene.hairmesh                                  # (again: an undo frees the old one)
    sel_mod.store(hm, sel)
    hm.gizmo_mode = 'TRANSLATE'
    yield from wait(5)
    ev('MOUSEMOVE', 'NOTHING', sx, sy); yield from wait(2)
    with ov():
        r = bpy.ops.hairmesh.gizmo_drag('INVOKE_DEFAULT', mode='TRANSLATE', axis='VIEW')
    yield from wait(2)
    check('기즈모 드래그 시작', 'RUNNING_MODAL' in r, str(r))
    ev('LEFT_CTRL', 'PRESS', sx, sy, ctrl=True); yield from wait(2)
    x, y, _s = at_frac(0.7)
    ev('MOUSEMOVE', 'NOTHING', x, y, ctrl=True); yield from wait(3)
    _r, P8, _p = project_state(); a8 = P8.anchors[aid]; s8 = OS.s_from_point(W0, a8.pos)
    check('기즈모 Ctrl: 같은 커브 위, 이웃 사이', dist_poly(a8.pos, fine(W0)) < 1e-5 * W0.total() and W0.lo - 1e-9 <= s8 <= W0.hi + 1e-9,
          f'거리 {dist_poly(a8.pos, fine(W0)):.2e}, s {s8 / W0.total():.3f}')
    ev('ESC', 'PRESS', x, y, ctrl=True); ev('ESC', 'RELEASE', x, y, ctrl=True); yield from wait(2)
    ev('LEFT_CTRL', 'RELEASE', x, y); yield from wait(5)
    _r, P9, _p = project_state()
    check('기즈모 Esc: 원래대로', P9.anchors[aid].pos.distanceTo(pos0) < 1e-9 and ovr_sig(P9, curves0) == sig0,
          f'{P9.anchors[aid].pos.distanceTo(pos0):.2e}')
    # the non-modal form (Adjust Last Operation): the move along the view, then onto its own curve
    tgt, _t = OS.point_at(W0, 0.7 * W0.total())
    delta = tgt.clone().sub(pos0)
    with ov():
        bpy.ops.ed.undo_push(message='ownslide test: before the gizmo exec')
        r = bpy.ops.hairmesh.gizmo_drag(mode='TRANSLATE', delta=delta.toArray(), own_slide=True)
    yield from wait(5)
    _r, P10, _p = project_state(); a10 = P10.anchors[aid]
    check('기즈모 비모달(own_slide): 커브 위의 그 자리', r == {'FINISHED'} and a10.pos.distanceTo(tgt) < 1e-4 * W0.total(),
          f'{r} {a10.pos.distanceTo(tgt):.2e}')
    with ov():
        bpy.ops.ed.undo()
    yield from wait(5)
    bpy.context.scene.hairmesh.gizmo_mode = 'NONE'
    yield from wait(2)
    _r, P11, _p = project_state()
    check('기즈모 비모달 Undo: 원래대로(불러온 프로젝트는 그대로)', P11.anchors[aid].pos.distanceTo(pos0) < 1e-6)
    STATE['case1'] = (cid, aid)


STATE = {}


def find(P, want):
    """an anchor for a case: 'end' (the last anchor of an open curve of its own) or 'fork' (an anchor where curves
    part: two or more windows)"""
    OS = m('core.ownslide')
    best = None; ac = P.anchor_curves()
    for c in P.curves():
        for k, a in enumerate(c.anchors):
            if a.att is not None:
                continue
            ws = OS.windows(P, a)
            if want == 'end':
                if c.closed or k != len(c.anchors) - 1 or ws != [c] or len(ac.get(a.id, ())) != 1:
                    continue
            elif len(OS.open_windows(P, a)) < 2:                     # (two windows it may really slide in)
                continue
            W = OS.open_window(P, ws[0], a); OS.restore(P, W.snap)
            score = W.total()
            if want == 'fork':                                      # (the windows that part most, for the size of the first)
                Ws = OS.open_windows(P, a)
                def far(Wi, Wj):                                    # (how far Wi gets from Wj: both must leave the other)
                    return max(dist_poly(OS.point_at(Wi, (0.05 + 0.1 * k) * Wi.total())[0], Wj.pts) for k in range(10))
                score = max(min(far(Wi, Wj), far(Wj, Wi)) for Wi in Ws for Wj in Ws if Wi is not Wj) / max(W.total(), 1e-9)
            if best is None or score > best[0]:
                best = (score, W.host.id, a.id)
    return best


def press_drag(x, y, button='LEFTMOUSE'):
    for k in range(2):
        ev('MOUSEMOVE', 'NOTHING', x + 10 - 10 * k, y); yield from wait(3)
    ev(button, 'PRESS', x, y); yield from wait(3)


def end_drag(x, y, button='LEFTMOUSE', cancel=False):
    if cancel:
        ev('ESC', 'PRESS', x, y, ctrl=True); ev('ESC', 'RELEASE', x, y, ctrl=True); yield from wait(2)
    ev(button, 'RELEASE', x, y, ctrl=True); yield from wait(3)
    ev('LEFT_CTRL', 'RELEASE', x, y); yield from wait(6)


def gen_more():
    OS = m('core.ownslide'); sel_mod = m('blender.select'); Selection = m('core.selection').Selection
    drawmod = m('blender.draw')

    # ---- 6. an end anchor: inward only (shorter); dragging past the end stops at the end ----
    root, P, proj = project_state()
    got = find(P, 'end')
    if check('끝 앵커 찾음', got is not None, str(got)):
        _l, cid, aid = got
        W = OS.open_window(P, P.items[cid], P.anchors[aid]); OS.restore(P, W.snap)
        n0 = len(P.items[cid].anchors); pos0 = P.anchors[aid].pos.clone()
        yield from frame_on(root, aid, 500, W.total())
        sel_mod.store(bpy.context.scene.hairmesh, Selection([cid], [])); yield from wait(5)
        root, P, pr = project_state()
        W = OS.open_window(P, P.items[cid], P.anchors[aid]); OS.restore(P, W.snap)
        sx, sy = pr(pos0)[:2]
        yield from press_drag(sx, sy)
        ev('LEFT_CTRL', 'PRESS', sx, sy, ctrl=True); yield from wait(2)
        res = []
        beyond = pr(pos0.clone().addScaledVector(OS.point_at(W, W.total())[1], 0.5 * W.total()))
        for f in (0.25, 0.6, None):                                 # (the last anchor: [0, s0] its segment; None = out past the end)
            q = pr(OS.point_at(W, f * W.total())[0]) if f is not None else beyond
            ev('MOUSEMOVE', 'NOTHING', q[0], q[1], ctrl=True); yield from wait(3)
            _r, P1, _p = project_state(); a1 = P1.anchors[aid]
            res.append((f, round(OS.s_from_point(W, a1.pos) / W.total(), 3), dist_poly(a1.pos, fine(W))))
        check('끝 앵커: 안쪽으로 줄어들며 커서를 따라감', abs(res[0][1] - 0.25) < 0.03 and abs(res[1][1] - 0.6) < 0.03 and max(r[2] for r in res) < 1e-5 * W.total(), str(res))
        check('끝 앵커: 끝 너머로 끌면 원래 끝에서 멈춤(연장 없음)', abs(res[2][1] - 1.0) < 1e-3 and res[2][2] < 1e-5 * W.total(), str(res[2]))
        yield from end_drag(q[0], q[1])
        _r, P2, _p = project_state()
        a2 = P2.anchors[aid]; c2 = P2.items[cid]
        check('끝 앵커 놓기: 여전히 그 커브의 끝, 앵커 수 그대로', c2.anchors[-1] is a2 and len(c2.anchors) == n0)
        with ov():
            bpy.ops.ed.undo()
        yield from wait(6)
        _r, P3, _p = project_state()
        check('끝 앵커 Undo: 원래 자리', P3.anchors[aid].pos.distanceTo(pos0) < 1e-6)

    # ---- 7. an anchor where curves part: the cursor picks the curve ----
    root, P, proj = project_state()
    got = find(P, 'fork')
    if check('갈라지는 앵커 찾음(창 2개 이상)', got is not None, str(got)):
        _l, cid, aid = got
        STATE['fork'] = aid                                         # (fork: replay a group pick below)
        ws = [w.host for w in OS.open_windows(P, P.anchors[aid])]
        yield from frame_on(root, aid, 500, OS.open_window(P, ws[0], P.anchors[aid]).total())
        sel_mod.store(bpy.context.scene.hairmesh, Selection([ws[0].id], [])); yield from wait(5)
        root, P, pr = project_state()
        a = P.anchors[aid]; pos0 = a.pos.clone()
        Ws = OS.open_windows(P, a)
        ids = sorted({h.id for w in Ws for h in w.trunk} | {h.id for h in P.anchor_curves().get(aid, ())})
        sig0 = ovr_sig(P, ids)
        # two windows whose far ends part on screen
        pick2 = None
        for i in range(len(Ws)):
            for j in range(len(Ws)):
                if i != j:
                    qi = pr(OS.point_at(Ws[i], 0.85 * Ws[i].total())[0]); qj = pr(OS.point_at(Ws[j], 0.15 * Ws[j].total())[0])
                    gap = min(math.hypot(qi[0] - pr(p)[0], qi[1] - pr(p)[1]) for p in Ws[j].pts)
                    print(f'[LIVE] fork windows {i}->{j}: {Ws[i].host.name} s0 {Ws[i].s0 / Ws[i].total():.2f} / {Ws[j].host.name} s0 {Ws[j].s0 / Ws[j].total():.2f}, gap {gap:.1f}px', flush=True)
                    if gap > 25 and (pick2 is None or gap > pick2[0]):
                        pick2 = (gap, i, j)
        if check('갈라지는 앵커: 화면에서 갈라지는 두 창', pick2 is not None, str(pick2)):
            _g, i, j = pick2
            sx, sy = pr(pos0)[:2]
            yield from press_drag(sx, sy)
            ev('LEFT_CTRL', 'PRESS', sx, sy, ctrl=True); yield from wait(2)
            out = []
            def apart(w, other):                                    # (where w is far from the other window on screen: not on a shared part)
                S = [pr(p)[:2] for p in other.pts]

                def gap(f):
                    q = pr(OS.point_at(w, f * w.total())[0])
                    return min(math.hypot(q[0] - p[0], q[1] - p[1]) for p in S)
                return max((0.05 + 0.1 * k for k in range(10)), key=gap)
            fi = apart(Ws[i], Ws[j]); fj = apart(Ws[j], Ws[i])
            log(f'fork picks {Ws[i].host.name} {fi:.2f}, {Ws[j].host.name} {fj:.2f}')
            for w, f in ((Ws[i], fi), (Ws[j], fj), (Ws[i], fi)):
                q = pr(OS.point_at(w, f * w.total())[0])
                ev('MOUSEMOVE', 'NOTHING', q[0], q[1], ctrl=True); yield from wait(3)
                _r, P1, _p = project_state()
                out.append((w.host.name, drawmod.snap_curve == w.host.id, dist_poly(P1.anchors[aid].pos, fine(w)) < 1e-5 * w.total()))
            check('갈라지는 앵커: 커서가 가는 커브를 따라 미끄러지고 바꿔 탐', all(o[1] and o[2] for o in out), str(out))
            yield from end_drag(q[0], q[1], cancel=True)
            _r, P2, _p = project_state()
            check('갈라지는 앵커 Esc: 위치와 모든 관련 커브의 핸들 원래대로', P2.anchors[aid].pos.distanceTo(pos0) < 1e-9 and ovr_sig(P2, ids) == sig0)

    # ---- 8. right-click Insert Anchor, then Ctrl: the new anchor slides between its neighbours ----
    if 'case1' in STATE:
        cid, aid = STATE['case1']
        root, P, proj = project_state()
        c = P.items[cid]; k = [x.id for x in c.anchors].index(aid)
        n0 = len(c.anchors)
        seg = [s for s in c.samples if s.seg == k]
        mid = seg[len(seg) // 2].p.clone()
        yield from frame_on(root, aid, 500, c.anchors[k].pos.distanceTo(c.anchors[k + 1].pos) * 2)
        sel_mod.store(bpy.context.scene.hairmesh, Selection([cid], [])); yield from wait(5)
        root, P, pr = project_state()
        q = pr(mid)
        yield from press_drag(q[0], q[1], 'RIGHTMOUSE')
        check('RMB: 앵커 삽입 드래그 시작', any(o.bl_idname == 'HAIRMESH_OT_insert_anchor' for o in win.modal_operators), str([o.bl_idname for o in win.modal_operators]))
        root, P1, pr = project_state()
        c1 = P1.items[cid]; new = c1.anchors[k + 1]
        W = OS.open_window(P1, c1, new); OS.restore(P1, W.snap)
        ev('LEFT_CTRL', 'PRESS', q[0], q[1], ctrl=True); yield from wait(2)
        t = pr(OS.point_at(W, 0.8 * W.total())[0])
        ev('MOUSEMOVE', 'NOTHING', t[0], t[1], ctrl=True); yield from wait(3)
        _r, P2, _p = project_state(); a2 = P2.anchors[new.id]; s2 = OS.s_from_point(W, a2.pos)
        check('RMB 삽입 + Ctrl: 새 앵커가 이웃 사이에서 커브를 따라감', dist_poly(a2.pos, fine(W)) < 1e-5 * W.total() and abs(s2 / W.total() - 0.8) < 0.03,
              f's {s2 / W.total():.3f}')
        yield from end_drag(t[0], t[1], 'RIGHTMOUSE')
        _r, P3, _p = project_state()
        check('RMB 삽입 + Ctrl 놓기: 앵커가 하나 늘고 그 자리', len(P3.items[cid].anchors) == n0 + 1 and new.id in P3.anchors
              and dist_poly(P3.anchors[new.id].pos, fine(W)) < 1e-5 * W.total())
        with ov():
            bpy.ops.ed.undo()
        yield from wait(6)
        _r, P4, _p = project_state()
        check('RMB 삽입 Undo: 앵커 수 원래대로', len(P4.items[cid].anchors) == n0)

    # ---- 9. Ctrl+click (Ctrl down before the button), Ctrl let go first: no move; the next Ctrl slides ----
    if 'case1' in STATE:
        cid, aid = STATE['case1']
        root, P, proj = project_state()
        W = OS.open_window(P, P.items[cid], P.anchors[aid]); OS.restore(P, W.snap)
        yield from frame_on(root, aid, 500, W.total())
        sel_mod.store(bpy.context.scene.hairmesh, Selection([cid], [])); yield from wait(5)
        root, P, pr = project_state()
        W = OS.open_window(P, P.items[cid], P.anchors[aid]); OS.restore(P, W.snap)
        pos0 = P.anchors[aid].pos.clone(); sx, sy = pr(pos0)[:2]
        for k in range(2):
            ev('MOUSEMOVE', 'NOTHING', sx + 10 - 10 * k, sy); yield from wait(3)
        ev('LEFT_CTRL', 'PRESS', sx, sy, ctrl=True); yield from wait(2)
        ev('LEFTMOUSE', 'PRESS', sx, sy, ctrl=True); yield from wait(3)
        ev('LEFT_CTRL', 'RELEASE', sx, sy); yield from wait(3)
        _r, P1, _p = project_state()
        check('Ctrl+클릭 후 Ctrl 먼저 떼기: 앵커 움직이지 않음', P1.anchors[aid].pos.distanceTo(pos0) < 1e-9, f'{P1.anchors[aid].pos.distanceTo(pos0):.2e}')
        ev('LEFT_CTRL', 'PRESS', sx, sy, ctrl=True); yield from wait(2)
        t = pr(OS.point_at(W, 0.3 * W.total())[0])
        ev('MOUSEMOVE', 'NOTHING', t[0], t[1], ctrl=True); yield from wait(3)
        _r, P2, _p = project_state(); a2 = P2.anchors[aid]
        moved = a2.pos.distanceTo(pos0) > 1e-4 * W.total()
        check('Ctrl+클릭 뒤 다시 누른 Ctrl: 미끄러짐', moved and dist_poly(a2.pos, fine(W)) < 1e-5 * W.total(),
              f'이동 {a2.pos.distanceTo(pos0):.3e}, 거리 {dist_poly(a2.pos, fine(W)):.2e}' if moved else '드래그가 시작되지 않음(선택 토글만)')
        yield from end_drag(t[0], t[1], cancel=True)
        _r, P3, _p = project_state()
        check('Ctrl+클릭 케이스 Esc: 원래 자리', P3.anchors[aid].pos.distanceTo(pos0) < 1e-9)


def multi_pair(P, pr, aid):
    """(fork: group slide) a second visible interior anchor on another curve and a screen move along both"""
    OS = m('core.ownslide')
    a = P.anchors[aid]; A = OS.open_windows(P, a)[0]
    sx, sy = pr(a.pos)[:2]
    _, region = view3d()
    best = None
    for c in P.curves():
        if c is A.host or c.closed:
            continue
        for b in c.anchors[1:-1]:
            q = pr(b.pos)
            if q is None or not (60 < q[0] < region.width - 60 and 60 < q[1] < region.height - 60):
                continue
            if math.hypot(q[0] - sx, q[1] - sy) < 30 or len(P.anchor_curves().get(b.id, ())) != 1:
                continue
            if OS.windows(P, b) != [c]:
                continue
            B = OS.open_window(P, c, b)
            if B.bad or min(B.s0, B.total() - B.s0) < 0.08 * A.total():
                continue
            # A direction between the two projected tangents, reversing one when they point opposite ways.
            dirs = []
            for W in (A, B):
                t = OS.point_at(W, W.s0)[1]
                x, y = pr(W.pos0)[:2]; u, v = pr(W.pos0.clone().addScaledVector(t, W.total()))[:2]
                length = math.hypot(u - x, v - y)
                if length < 90:
                    break
                dirs.append(complex(u - x, v - y) / length)
            if len(dirs) != 2:
                continue
            d = max((dirs[0] + dirs[1], dirs[0] - dirs[1]), key=abs)
            score = abs(d) * min(A.total(), B.total())
            if best is None or score > best[0]:
                d *= 44 / abs(d)
                best = (score, b.id, round(d.real), round(d.imag))
    return best


def multi_select(ids, gizmo=False):
    hm = bpy.context.scene.hairmesh
    m('blender.select').store(hm, m('core.selection').Selection([], list(ids)))
    hm.gizmo_mode = 'TRANSLATE' if gizmo else 'NONE'
    yield from wait(5)


def multi_undo():
    with ov():
        bpy.ops.ed.undo()
    yield from wait(8)


def start_gizmo(sx, sy):
    ev('MOUSEMOVE', 'NOTHING', sx, sy); yield from wait(3)
    with ov():
        r = bpy.ops.hairmesh.gizmo_drag('INVOKE_DEFAULT', mode='TRANSLATE', axis='VIEW')
    yield from wait(2)
    check('다중 기즈모 시작', 'RUNNING_MODAL' in r, str(r))


def replay_state(P, kept):
    """copy positions, overrides and samples before Undo (operator properties go through float32)"""
    m('core.curves').rebuild_dirty(P)
    lengths = {}
    for w in kept.values():
        for cid in w.snap:
            lengths[cid] = min(lengths.get(cid, math.inf), w.total())
    positions = {i: P.anchors[i].pos.clone() for i in kept}
    samples = {cid: [s.p.toArray() for s in P.items[cid].samples] for cid in lengths}
    return positions, ovr_sig(P, lengths), samples, lengths


def check_replay(label, result, P, kept, modal):
    positions, sig, samples, lengths = modal
    now, handles, points, _ = replay_state(P, kept)
    errors = [now[i].distanceTo(p) / kept[i].total() for i, p in positions.items()]
    check(label + ': 앵커 위치 일치', result == {'FINISHED'} and max(errors) <= 1e-6, str(errors))

    def close(p, q, tol):
        return p is q if p is None or q is None else math.dist(p, q) <= tol

    for cid, length in lengths.items():
        tol = 1e-6 * length
        a, b = sig[cid], handles[cid]
        if len(a) != len(b) or any(i != j or not close(u, x, tol) or not close(v, y, tol)
                                   for (i, u, v), (j, x, y) in zip(a, b)):
            check(label + ': 핸들 서명 일치', False, str(cid))
            break
    else:
        check(label + ': 핸들 서명 일치', True)
    bad = [cid for cid, old in samples.items() if len(old) != len(points[cid]) or
           any(math.dist(p, q) > 1e-6 * lengths[cid] for p, q in zip(old, points[cid]))]
    check(label + ': 관련 커브의 샘플 수와 좌표 일치', not bad and any(samples.values()), str(bad))


def fork_pick(P, a):
    """a target just across the boundary at a fork: the previous host still wins, the nearest alone would differ"""
    from types import SimpleNamespace
    OS = m('core.ownslide'); pick = m('blender.ops_gizmo').own_pick
    ws = OS.open_windows(P, a); level = m('core.hairmesh_io').defaultStep(P)
    for prev in ws:
        for other in ws:
            if other is prev:
                continue
            # Bisect between the two separate arms, not along the stretch they share.
            lo = max(prev.pts, key=lambda p: dist_poly(p, other.pts)).clone()
            hi = max(other.pts, key=lambda p: dist_poly(p, prev.pts)).clone()
            for _ in range(24):
                q = lo.clone().lerp(hi, 0.5)
                target = SimpleNamespace(pos=q)
                nearest, s = pick(ws, target)
                if nearest is prev:
                    lo = q
                    continue
                kept, t = pick(ws, target, prev, level)
                if kept is prev and OS.point_at(kept, t)[0].distanceTo(OS.point_at(nearest, s)[0]) > 0.001 * kept.total():
                    return q.clone().sub(a.pos), kept, t
                hi = q
    return None


def gen_multi():
    """(fork: Ctrl after the press) two anchors, each on its own kept curve"""
    OS = m('core.ownslide'); gizmo = m('blender.ops_gizmo'); live = m('blender.live')
    root, P, pr = project_state()
    cid, aid = STATE['case1']
    A = OS.open_window(P, P.items[cid], P.anchors[aid])
    yield from frame_on(root, aid, 360, A.total())
    root, P, pr = project_state()
    pair = multi_pair(P, pr, aid)
    if not check('다중 선택: 화면에 보이는 다른 커브의 앵커 찾음', pair is not None, str(pair)):
        return
    _, bid, dx, dy = pair
    ids = [aid, bid]
    yield from multi_select(ids)
    G = OS.open_group(P, [P.anchors[i] for i in ids])
    if not check('다중 선택: 두 앵커 모두 이동 가능', G is not None and len(G.moving) == 2):
        return
    windows = {i: G.ws[i][0] for i in ids}
    curves = {k for snap in G.snaps for k in snap}
    sig0 = ovr_sig(P, curves)
    sx, sy = map(round, pr(G.pos0[aid])[:2])
    x, y = sx + dx, sy + dy

    def restored():
        _, now, _ = project_state()
        return all(now.anchors[i].pos.distanceTo(G.pos0[i]) < 1e-6 for i in ids) and ovr_sig(now, curves) == sig0

    def on_curves(ws, mx, my):
        _, now, project = project_state()
        for i, W in ws.items():
            p = now.anchors[i].pos
            u, v = project(p)[:2]; u0, v0 = project(W.pos0)[:2]
            if dist_poly(p, fine(W)) >= 1e-5 * W.total() or (u - u0) * mx + (v - v0) * my <= 0:
                return False
        return True

    # ---- 10. drag, let go of Ctrl and press again; Esc unwinds both slides ----
    yield from press_drag(sx, sy)
    ev('LEFT_CTRL', 'PRESS', sx, sy, ctrl=True); yield from wait(2)
    ev('MOUSEMOVE', 'NOTHING', x, y, ctrl=True); yield from wait(3)
    check('다중 Ctrl 드래그: 두 앵커 모두 자기 커브 위에서 목표 방향으로 이동', on_curves(windows, dx, dy))
    ev('LEFT_CTRL', 'RELEASE', x, y); yield from wait(3)
    _, P, _ = project_state()
    again = {i: OS.open_windows(P, P.anchors[i])[0] for i in ids}
    ev('LEFT_CTRL', 'PRESS', x, y, ctrl=True); yield from wait(2)
    ev('MOUSEMOVE', 'NOTHING', sx, sy, ctrl=True); yield from wait(3)
    check('다중 Ctrl 재진입: 새 보관 곡선에서 반대 방향으로 이동', on_curves(again, -dx, -dy))
    yield from end_drag(sx, sy, cancel=True)
    check('다중 드래그 Esc: 두 앵커와 관련 핸들 복원', restored())

    # ---- 11. commit and undo ----
    yield from multi_select(ids)
    with ov():
        bpy.ops.ed.undo_push(message='ownslide: before group drag')
    root, P, _ = project_state()
    text0 = bpy.data.texts[root['hairmesh_text']].as_string()
    yield from press_drag(sx, sy)
    ev('LEFT_CTRL', 'PRESS', sx, sy, ctrl=True); yield from wait(2)
    ev('MOUSEMOVE', 'NOTHING', x, y, ctrl=True); yield from wait(3)
    yield from end_drag(x, y)
    root, P, _ = project_state()
    check('다중 드래그 놓기: 두 앵커 이동 저장', on_curves(windows, dx, dy) and bpy.data.texts[root['hairmesh_text']].as_string() != text0)
    yield from multi_undo()
    check('다중 드래그 Undo: 위치와 핸들 복원', restored())

    # ---- 12. Move gizmo, Ctrl before the first move (the matrix sent to converted meshes), Esc ----
    yield from multi_select(ids, True)
    yield from start_gizmo(sx, sy)
    shown = []; show = gizmo.MeshFollow.show

    def record_show(follow, matrix):
        shown.append(matrix.e[:])
        return show(follow, matrix)

    gizmo.MeshFollow.show = record_show
    try:
        ev('LEFT_CTRL', 'PRESS', sx, sy, ctrl=True); yield from wait(2)
        ev('MOUSEMOVE', 'NOTHING', x, y, ctrl=True); yield from wait(3)
    finally:
        gizmo.MeshFollow.show = show
    check('다중 기즈모 첫 이동 전 Ctrl: 메시 표시 행렬은 단위행렬', bool(shown) and all(e == m('core.mat4').Mat4().e for e in shown))
    check('다중 기즈모 Ctrl: 두 앵커가 각자 보관 곡선 위에서 이동', on_curves(windows, dx, dy))
    ev('LEFT_CTRL', 'RELEASE', x, y); yield from wait(2)
    # (a free move across the old curves before taking the next snapshot)
    u, v = x - dy, y + dx
    ev('MOUSEMOVE', 'NOTHING', u, v); yield from wait(3)
    _, P, _ = project_state()
    m('core.curves').rebuild_dirty(P)
    again = {i: OS.open_windows(P, P.anchors[i])[0] for i in ids}
    ev('LEFT_CTRL', 'PRESS', u, v, ctrl=True); yield from wait(2)
    ev('MOUSEMOVE', 'NOTHING', u - dx, v - dy, ctrl=True); yield from wait(3)
    check('다중 기즈모 Ctrl 재진입: 새 보관 곡선 위에서 이동', on_curves(again, -dx, -dy) and
          any(dist_poly(P.anchors[i].pos, fine(windows[i])) > 1e-4 * windows[i].total() for i in ids))
    yield from end_drag(u - dx, v - dy, cancel=True)
    check('다중 기즈모 Esc: 위치와 핸들 복원', restored())

    # ---- 13. Move a little before Ctrl, then replay the operator's actual properties after Undo ----
    with ov():
        bpy.ops.ed.undo_push(message='ownslide: before group gizmo')
    yield from start_gizmo(sx, sy)
    ev('MOUSEMOVE', 'NOTHING', sx + 9, sy + 5); yield from wait(3)
    _, P, _ = project_state()
    kept = {i: OS.open_windows(P, P.anchors[i])[0] for i in ids}
    ev('LEFT_CTRL', 'PRESS', sx + 9, sy + 5, ctrl=True); yield from wait(2)
    ev('MOUSEMOVE', 'NOTHING', x + 9, y + 5, ctrl=True); yield from wait(3)
    yield from end_drag(x + 9, y + 5)
    _, P, _ = project_state()
    modal = replay_state(P, kept)
    check('다중 기즈모 놓기: Ctrl 진입 때의 커브 위에 저장', on_curves(kept, dx, dy))
    props = next(o.properties for o in reversed(list(wm.operators)) if o.bl_idname == 'HAIRMESH_OT_gizmo_drag')
    delta, start, hosts = tuple(props.delta), tuple(props.own_from), props.own_hosts
    check('다중 기즈모: 진입 이동량과 최종 커브 기록', props.own_slide and props.own_group and any(start) and
          set(hosts.split(';')) == {f'{i}:{W.host.id}' for i, W in kept.items()}, hosts)
    yield from multi_undo()
    check('다중 기즈모 Undo: 위치와 핸들 복원', restored())
    yield from multi_select(ids, True)
    with ov():
        bpy.ops.ed.undo_push(message='ownslide: before group replay')
        r = bpy.ops.hairmesh.gizmo_drag(mode='TRANSLATE', delta=delta, own_slide=True, own_group=True, own_from=start, own_hosts=hosts)
    yield from wait(5)
    _, P, _ = project_state()
    check_replay('다중 기즈모 F9: 모달과 일치', r, P, kept, modal)
    yield from multi_undo()
    check('다중 기즈모 F9 Undo: 위치와 핸들 복원', restored())

    # ---- 14. F9 at a fork where own_pick kept the previous curve over a nearer one ----
    _, P, _ = project_state()
    fid = STATE['fork']; a = P.anchors[fid]
    picked = fork_pick(P, a)
    if check('갈림길: 직전 창을 유지하는 목표 찾음', picked is not None):
        delta, W, s = picked
        want = OS.point_at(W, s)[0]
        other = next(i for i in ids if i != fid and not OS.adjacent(P, a, P.anchors[i]))
        group = OS.open_group(P, [a, P.anchors[other]])
        picks = {fid: (W, s)}
        for b in group.moving:
            if b.id != fid:
                from types import SimpleNamespace
                picks[b.id] = gizmo.own_pick(group.ws[b.id], SimpleNamespace(pos=b.pos.clone().add(delta)))
        kept = {i: w for i, (w, _) in picks.items()}
        OS.place_group(P, group, picks)
        expected = replay_state(P, kept)
        OS.place_group(P, group, {i: (w, w.s0) for i, w in kept.items()})
        m('core.curves').rebuild_dirty(P)
        yield from multi_select([fid, other], True)
        with ov():
            bpy.ops.ed.undo_push(message='ownslide: before fork replay')
            r = bpy.ops.hairmesh.gizmo_drag(mode='TRANSLATE', delta=delta.toArray(), own_slide=True, own_group=True,
                                           own_from=(0, 0, 0), own_hosts=f'{fid}:{W.host.id}')
        yield from wait(5)
        _, P, _ = project_state()
        check('다중 기즈모 갈림길 F9: 최근접 창보다 기록한 창 우선', r == {'FINISHED'} and P.anchors[fid].pos.distanceTo(want) < 1e-4 * W.total())
        check_replay('다중 기즈모 갈림길 F9', r, P, kept, expected)
        yield from multi_undo()

    # ---- 15. both fixed: refusal and ordinary plane drag ----
    neighbour = A.nxt.id
    yield from multi_select([aid, neighbour])
    _, P, _ = project_state()
    pos = P.anchors[neighbour].pos.clone()
    yield from press_drag(sx, sy)
    headers = []; header = live.header

    def record_header(area, text, keys=None):
        headers.append(text)
        return header(area, text, keys)

    live.header = record_header
    try:
        ev('LEFT_CTRL', 'PRESS', sx, sy, ctrl=True); yield from wait(2)
        ev('MOUSEMOVE', 'NOTHING', x, y, ctrl=True); yield from wait(3)
    finally:
        live.header = header
    check('다중 선택 전부 고정: 거절 머리글 한 번', headers.count(m('blender.ops_select').OWN_NONE_MANY) == 1, str(headers))
    _, P, _ = project_state()
    shift = P.anchors[aid].pos.clone().sub(G.pos0[aid])
    check('거절 후 평면 드래그: 두 앵커 같은 거리 이동', shift.length() > 1e-5 and
          P.anchors[neighbour].pos.clone().sub(pos).distanceTo(shift) < 1e-6 and ovr_sig(P, curves) == sig0)
    yield from end_drag(x, y, cancel=True)
    _, P, _ = project_state()
    check('거절 후 Esc: 원래대로', restored() and P.anchors[neighbour].pos.distanceTo(pos) < 1e-6)

    yield from multi_select([aid, neighbour], True)
    yield from start_gizmo(sx, sy)
    headers.clear()
    live.header = record_header
    try:
        ev('LEFT_CTRL', 'PRESS', sx, sy, ctrl=True); yield from wait(2)
        ev('MOUSEMOVE', 'NOTHING', x, y, ctrl=True); yield from wait(3)
        ev('MOUSEMOVE', 'NOTHING', x + 5, y, ctrl=True); yield from wait(2)
        refused = list(headers)
        ev('LEFT_CTRL', 'RELEASE', x + 5, y); yield from wait(2)
    finally:
        live.header = header
    check('다중 기즈모 전부 고정: 거절 머리글 한 번', refused.count(gizmo.OWN_NONE_MANY) == 1, str(headers))
    check('다중 기즈모 거절 후 Ctrl 떼기: 기본 머리글 복원', headers[len(refused):] == [gizmo.HEADER], str(headers))
    ev('ESC', 'PRESS', x, y); ev('ESC', 'RELEASE', x, y); yield from wait(5)


def gen_switch():
    """two perpendicular arms in front view (the difference between the two distances is dy - dx)"""
    root, P, _ = project_state()
    edit = m('core.edit'); V3 = m('core.vec3').V3
    unit = 0.1 * P.S.scale

    def anchor(x, y):
        return edit.newAnchor(P, V3((20 + x) * unit, y * unit, 0))

    a = anchor(0, 0); b = anchor(0, -0.6)
    for start, end in ((a, anchor(1, 0)), (a, anchor(0, 1)), (b, anchor(1, -0.6))):
        c = edit.makeCurve(P, None)
        c.anchors = [start, end]
    P.gen += 1
    m('core.curves').rebuild_dirty(P)
    m('blender.session').save_project(root, P)
    yield from frame_on(root, a.id, 160, unit)
    yield from multi_select([a.id, b.id])
    _, P, pr = project_state()
    x0, y0 = pr(a.pos)[:2]
    bx = pr(b.pos)[0]
    sx, sy = round(x0), round(y0)
    margin = m('blender.ops_select').OWN_SWITCH_PX * m('blender.pick').ui_scale(bpy.context)
    near = max(1, round(margin) - 1)
    far = round(margin) + 1
    yield from press_drag(sx, sy)
    ev('LEFT_CTRL', 'PRESS', sx, sy, ctrl=True); yield from wait(2)
    for dy, horizontal, label in ((0, True, '가로 창 선택'), (42 + near, True, '6px 이내로 가까운 세로 창 대신 가로 창 유지'),
                                  (42 + far, False, '6px 밖으로 더 가까운 세로 창으로 전환')):
        ev('MOUSEMOVE', 'NOTHING', sx + 42, sy + dy, ctrl=True); yield from wait(3)
        _, now, project = project_state()
        x, y = project(now.anchors[a.id].pos)[:2]
        want = (42, 0) if horizontal else (0, dy)
        check('다중 드래그 갈림길: ' + label, math.dist((x - x0, y - y0), want) < 0.5, str((x - x0, y - y0)))
    check('다중 드래그 갈림길: 다른 앵커도 같은 가로 이동량 적용', abs(project(now.anchors[b.id].pos)[0] - bx - 42) < 0.5)
    yield from end_drag(sx + 42, sy + dy, cancel=True)


def gen_detach():
    """(front view) a vertical host and two ends pointing right, far enough apart to move independently"""
    root, P, _ = project_state()
    edit = m('core.edit'); V3 = m('core.vec3').V3
    unit = 0.1 * P.S.scale

    def curve(points):
        c = edit.makeCurve(P, None)
        c.anchors = [edit.newAnchor(P, V3(x * unit, y * unit, 0)) for x, y in points]
        P.gen += 1
        return c

    host = curve([(0, -1), (0, 1)])
    a = curve([(0, 0), (1, 0.2), (2, 0)]).anchors[0]
    b = curve([(0, -0.6), (1, -0.8), (2, -0.6)]).anchors[0]
    m('core.attach').attachTip(P, a, host, 0.5)
    m('blender.session').save_project(root, P)
    ids = [a.id, b.id]
    yield from frame_on(root, a.id, 160, unit)
    yield from multi_select(ids, True)
    _, P, pr = project_state()
    sx, sy = map(round, pr(a.pos)[:2])
    check('다중 기즈모 분리 전: 첫 끝만 호스트에 부착', a.att is not None and a.att.c == host.id and b.att is None)
    with ov():
        bpy.ops.ed.undo_push(message='ownslide: before detaching the end')
    yield from start_gizmo(sx, sy)
    # (one quarter of 128 px before Ctrl, three quarters at release)
    ev('MOUSEMOVE', 'NOTHING', sx + 32, sy); yield from wait(3)
    if not check('다중 기즈모 자유 이동: Ctrl 전에 붙은 끝 분리', a.att is None):
        ev('ESC', 'PRESS', sx, sy); ev('ESC', 'RELEASE', sx, sy); yield from wait(5)
        return
    kept = {i: m('core.ownslide').open_windows(P, P.anchors[i])[0] for i in ids}
    ev('LEFT_CTRL', 'PRESS', sx + 32, sy, ctrl=True); yield from wait(2)
    ev('MOUSEMOVE', 'NOTHING', sx + 96, sy, ctrl=True); yield from wait(3)
    yield from end_drag(sx + 96, sy)
    _, P, _ = project_state()
    modal = replay_state(P, kept)
    props = next(o.properties for o in reversed(list(wm.operators)) if o.bl_idname == 'HAIRMESH_OT_gizmo_drag')
    delta, start, hosts, group = tuple(props.delta), tuple(props.own_from), props.own_hosts, props.own_group
    check('다중 기즈모 분리 후 두 끝 모두 슬라이드', props.own_slide and group and
          set(hosts.split(';')) == {f'{i}:{w.host.id}' for i, w in kept.items()} and
          all(P.anchors[i].pos.distanceTo(kept[i].pos0) > 0.1 * unit for i in ids))
    yield from multi_undo()
    _, P, _ = project_state()
    check('다중 기즈모 분리 Undo: 부착 복원', P.anchors[a.id].att is not None)
    yield from multi_select(ids, True)
    with ov():
        bpy.ops.ed.undo_push(message='ownslide: before replaying detachment')
        r = bpy.ops.hairmesh.gizmo_drag(mode='TRANSLATE', delta=delta, own_slide=True, own_group=group,
                                       own_from=start, own_hosts=hosts)
    yield from wait(5)
    _, P, _ = project_state()
    check('다중 기즈모 분리 F9: 부착 해제', P.anchors[a.id].att is None)
    check_replay('다중 기즈모 분리 F9: 두 끝 모두 모달과 일치', r, P, kept, modal)
    yield from multi_undo()
    yield from gen_mesh(b.id, unit)


def gen_mesh(aid, unit):
    """one sliding anchor and a converted mesh in the same item selection"""
    root, P, pr = project_state()
    edit = m('core.edit'); V3 = m('core.vec3').V3
    # (explicit anchor selection takes priority over items, so select a one-point curve sharing the end)
    ref = edit.makeCurve(P, None)
    ref.anchors = [P.anchors[aid]]
    data = m('core.model').MeshData(pos=[V3(), V3(unit, 0, 0), V3(0, unit, 0)], faces=[[0, 1, 2]])
    mesh = edit.addItem(P, 'mesh', None, {'data': data, 'token': m('core.conversion').new_token()})
    m('core.curves').rebuild_dirty(P)
    m('blender.session').save_project(root, P)
    with ov():
        m('blender.meshes').sync(bpy.context, root, P)
    selection = m('core.selection').Selection([ref.id, mesh.id], [])
    hm = bpy.context.scene.hairmesh
    m('blender.select').store(hm, selection)
    hm.gizmo_mode = 'TRANSLATE'
    yield from wait(5)
    sx, sy = map(round, pr(P.anchors[aid].pos)[:2])
    with ov():
        bpy.ops.ed.undo_push(message='ownslide: before the mesh drag')
    yield from start_gizmo(sx, sy)
    ev('MOUSEMOVE', 'NOTHING', sx + 16, sy); yield from wait(3)
    kept = {aid: m('core.ownslide').open_windows(P, P.anchors[aid])[0]}
    ev('LEFT_CTRL', 'PRESS', sx + 16, sy, ctrl=True); yield from wait(2)
    ev('MOUSEMOVE', 'NOTHING', sx + 60, sy, ctrl=True); yield from wait(3)
    yield from end_drag(sx + 60, sy)
    _, P, _ = project_state()
    modal = replay_state(P, kept)
    props = next(o.properties for o in reversed(list(wm.operators)) if o.bl_idname == 'HAIRMESH_OT_gizmo_drag')
    delta, start, hosts, group = tuple(props.delta), tuple(props.own_from), props.own_hosts, props.own_group
    check('기즈모 앵커 하나와 변환 메시: 그룹 슬라이드 기록', props.own_slide and group and
          P.anchors[aid].pos.distanceTo(kept[aid].pos0) > 0.1 * unit)

    def baked(now):
        pts = now.items[mesh.id].data.pos
        return (math.dist(start, delta) > 0.1 * unit and any(start) and len(pts) == len(data.pos) and
                all(p.distanceTo(q.clone().add(V3(*start))) < 1e-6 * unit for p, q in zip(pts, data.pos)))

    check('기즈모 놓기: 변환 메시에 Ctrl 진입까지의 이동만 적용', baked(P))
    yield from multi_undo()
    m('blender.select').store(bpy.context.scene.hairmesh, selection)
    with ov():
        bpy.ops.ed.undo_push(message='ownslide: before mesh replay')
        r = bpy.ops.hairmesh.gizmo_drag(mode='TRANSLATE', delta=delta, own_slide=True, own_group=group,
                                       own_from=start, own_hosts=hosts)
    yield from wait(5)
    _, P, _ = project_state()
    check('기즈모 F9: 변환 메시에 Ctrl 진입까지의 이동만 적용', baked(P))
    check_replay('기즈모 앵커 하나와 변환 메시 F9', r, P, kept, modal)
    yield from multi_undo()


def gen_all():
    try:
        yield from gen_main()
        yield from gen_more()
        yield from gen_multi()
        yield from gen_switch()
        yield from gen_detach()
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
