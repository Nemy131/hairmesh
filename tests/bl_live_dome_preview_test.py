# SPDX-License-Identifier: GPL-3.0-or-later
# Fork (Nemy131/hairmesh): live test of the Dome's preview under the cursor (Crown, Click Creates: Dome) in a real
# Blender window with simulated events. Blender 5.3.0 only:
#   blender --factory-startup --enable-event-simulate --window-geometry 0 3240 1600 900 --python tests/bl_live_dome_preview_test.py
# (tests/run_live.ps1 -Test tests/bl_live_dome_preview_test.py keeps it off the primary monitor.)
# Environment: HM_SRC = the hairmesh add-on folder (default: ../hairmesh), HM_EXAMPLE = the Wolfcut .hairmesh,
# HM_SHOTS = a folder for screenshots (optional).
# What it checks: moving the pointer over the head shows the dome a click there would make (and changes nothing in the
# project); the panel's Radius, Height, Curves and Symmetric redraw it; the click makes the dome on the preview's
# lines; no preview off the head, on an anchor, with Click Creates: Crown or in another sub-tool; unregister clears it.
# Output: "[LIVE] PASS|FAIL <check> | detail", then "[LIVE] SUMMARY 통과 n / 실패 m"; exit 0 only when all passed.
import sys
sys.dont_write_bytecode = True
import importlib
import json
import math
import os
import shutil
import tempfile
import traceback

import bpy

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.environ.get('HM_SRC') or os.path.join(os.path.dirname(HERE), 'hairmesh')
EXAMPLE = os.environ.get('HM_EXAMPLE') or r'D:\work\아무거나\ZN\Stylized HairMesh Creator HTML V1.0.2\Examples\ExampleProject-Wolfcut.hairmesh'
SHOTS = os.environ.get('HM_SHOTS')
REPO_MOD = 'dome_preview_test'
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


def HM():
    """the scene's HairMesh properties (read each time: an undo may make the scene anew)"""
    return bpy.context.scene.hairmesh


def ev(t, v, x, y, **k):
    """x, y: region pixels"""
    _a, r = view3d()
    win.event_simulate(type=t, value=v, x=int(round(r.x + x)), y=int(round(r.y + y)), **k)


def click(x, y, drag=0):
    """a left click at (x, y); `drag`: the pixels the pointer moves before the release"""
    for k in range(2):
        ev('MOUSEMOVE', 'NOTHING', x + 10 - 10 * k, y); yield from wait(3)
    ev('LEFTMOUSE', 'PRESS', x, y); yield from wait(3)
    if drag:
        ev('MOUSEMOVE', 'NOTHING', x + drag, y); yield from wait(3)
    ev('LEFTMOUSE', 'RELEASE', x + drag, y); yield from wait(8)


def setup():
    global TMP
    TMP = tempfile.mkdtemp(prefix='domeprev_')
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


def shot(name, window=False):
    if not SHOTS:
        return
    os.makedirs(SHOTS, exist_ok=True)
    with ov():
        try:
            if window:
                bpy.ops.screen.screenshot(filepath=os.path.join(SHOTS, name + '.png'))
            else:
                bpy.ops.screen.screenshot_area(filepath=os.path.join(SHOTS, name + '.png'))
        except Exception as e:
            log('screenshot failed', repr(e))


def redraw(n=6):
    area, _r = view3d()
    area.tag_redraw()
    yield from wait(n)


def undo_back():
    with ov():
        bpy.ops.ed.undo()


def rv3d():
    area, _r = view3d()
    return area.spaces.active.region_3d


def look(axis, centre, span):
    """(a generator) an orthographic view along `axis` ('RIGHT', 'LEFT', 'BACK', 'TOP', 'FRONT') centred on the model
    point `centre`, about `span` model units across the region's height"""
    from mathutils import Vector
    coords = m('blender.coords')
    root, _P = project_state()                                      # (read again: an undo makes a new object)
    with ov():
        bpy.ops.view3d.view_axis(type=axis)
    rv = rv3d()
    rv.view_perspective = 'ORTHO'
    rv.view_location = root.matrix_world @ Vector(coords.to_blender(centre))
    rv.view_distance = span * root.matrix_world.to_scale()[0] * 1.2
    yield from redraw(8)


def turn(centre, span, yaw, pitch):
    """(a generator) a view from the side turned by `yaw` about the up axis and `pitch` down, centred on `centre`"""
    from mathutils import Euler, Vector
    coords = m('blender.coords')
    root, _P = project_state()
    rv = rv3d()
    rv.view_perspective = 'ORTHO'
    rv.view_rotation = Euler((math.radians(90 - pitch), 0.0, math.radians(yaw)), 'XYZ').to_quaternion()
    rv.view_location = root.matrix_world @ Vector(coords.to_blender(centre))
    rv.view_distance = span * root.matrix_world.to_scale()[0] * 1.2
    yield from redraw(8)


def view_of():
    with ov():
        return m('blender.ops_select').View.of(bpy.context)


def head_at(x, y):
    """what the Crown's click finds at region pixel (x, y): (the hit on the head or None, whether an anchor is under
    the pointer — the click is Select's then)"""
    pick = m('blender.pick'); edit = m('core.edit'); select = m('blender.select'); OS = m('blender.ops_select')
    v = view_of()
    area, region = view3d()
    hm = HM()
    anchor = pick.pick_anchor(v.anchors(select.load(hm).prune(v.P)), v.project, x, y, v.px(OS.PICK_ANCHOR_PX)) is not None
    hit = edit.pickHead(v.P, pick.model_ray(v.root, region, area.spaces.active.region_3d, (x, y)))
    return hit, anchor


def pixel_for(p, reach=60, step=6):
    """a region pixel near the image of model point p where a click is the Crown's and hits the head: (x, y, the hit)"""
    v = view_of()
    s = v.project(p)
    if s is None:
        return None
    _a, region = view3d()
    cands = sorted(((dx, dy) for dx in range(-reach, reach + 1, step) for dy in range(-reach, reach + 1, step)), key=lambda d: d[0] * d[0] + d[1] * d[1])
    for dx, dy in cands:
        x = int(round(s[0] + dx)); y = int(round(s[1] + dy))       # (whole pixels: the event's are)
        if not (20 < x < region.width - 20 and 20 < y < region.height - 20):
            continue
        hit, anchor = head_at(x, y)
        if hit is not None and not anchor:
            return x, y, hit
    return None


def side_point(P, fy, fz):
    """a point of the head's +X side: the hit of a ray along -X at the share fy of the head's height (from its top) and
    fz of its depth (0: the back, 1: the front)"""
    edit = m('core.edit'); V3 = m('core.vec3').V3; Box3 = m('core.raycast').Box3; CT = m('core.crowntool')
    B = Box3().setFromPoints(edit.head_trimesh(P).pos)
    y = B.max.y - (B.max.y - B.min.y) * fy; z = B.min.z + (B.max.z - B.min.z) * fz
    h = CT.headHit(P, V3(B.max.x + P.S.scale, y, z), V3(-1, 0, 0))
    return h['point'].clone() if h else None




def cyan(name, side=None):
    """how many pixels of the screenshot `name` have the preview's colour (ops_crown.PREVIEW_COLOR: blue-green, light),
    or None without HM_SHOTS"""
    if not SHOTS:
        return None
    path = os.path.join(SHOTS, name + '.png')
    if not os.path.exists(path):
        return -1                                                   # (asked for and not taken: the check fails)
    img = bpy.data.images.load(path, check_existing=False)
    SIZE[name] = tuple(img.size)
    try:
        px = list(img.pixels)
    finally:
        bpy.data.images.remove(img)
    n = 0
    W, H = SIZE.get(name, (0, 0))
    for i in range(0, len(px), 4):
        if side is not None and W:
            col = (i // 4) % W
            if (col < W // 2) != (side == 'left'):
                continue
        r, g, b = px[i], px[i + 1], px[i + 2]
        if b > 0.75 and g > 0.55 and r < 0.55 and b - r > 0.3:
            n += 1
    return n


SIZE = {}


def state(P):
    return (len(P.items), P.gen)


def gen_main():
    ok = setup()
    if not check('애드온(포크 사본) 켜짐', ok):
        return
    yield from wait(5)
    _a, _r = view3d()
    for _ in range(2):
        ev('ESC', 'PRESS', _r.width // 2, _r.height // 2); ev('ESC', 'RELEASE', _r.width // 2, _r.height // 2)
        yield from wait(5)
    tool = m('blender.tool')
    with ov():
        r = bpy.ops.hairmesh.import_project(filepath=EXAMPLE)
    check('Wolfcut 예제 불러오기', r == {'FINISHED'}, str(r))
    yield from wait(5)
    with ov():
        bpy.ops.wm.tool_set_by_id(name=tool.TOOL_ID)
    yield from wait(8)
    # ---- 0. the cost of a move with the example's hair shown (its anchors projected for the anchor test) ----
    import time
    root, P = project_state()
    hm = HM(); hm.subtool = 'CROWN'; hm.crown_click = 'DOME'
    OC = m('blender.ops_crown'); CD = m('core.crowndome'); V3 = m('core.vec3').V3; draw = m('blender.draw')
    pick = m('blender.pick'); edit_ = m('core.edit'); select = m('blender.select'); OS = m('blender.ops_select')
    p0 = side_point(P, 0.22, 0.62)
    yield from look('RIGHT', p0, P.S.scale * 0.6)
    got0 = pixel_for(p0, reach=120)
    if got0 is not None:
        t0 = time.perf_counter()
        v = view_of(); area, region = view3d()
        hit0 = edit_.pickHead(v.P, pick.model_ray(v.root, region, area.spaces.active.region_3d, got0[:2]))
        t1 = time.perf_counter()
        pick.pick_anchor(v.anchors(select.load(hm).prune(v.P)), v.project, got0[0], got0[1], v.px(OS.PICK_ANCHOR_PX))
        t2 = time.perf_counter()
        CD.domeOutline(v.P, hit0['point'].clone(), hit0['normal'].clone().normalize(), CD.domeRadius(v.P, 0.08))
        t3 = time.perf_counter()
        log(f'cost with the hair shown ({len(v.P.anchors)} anchors): view + head pick {1000 * (t1 - t0):.1f} ms, anchor pick {1000 * (t2 - t1):.1f} ms, lines {1000 * (t3 - t2):.1f} ms')
        check('[성능] 머리카락이 보이는 예제에서 한 지점의 미리보기 비용(뷰 + 머리 피킹 + 앵커 피킹 + 선 계산)이 0.1초 안', t3 - t0 < 0.1, f'{1000 * (t3 - t0):.0f} ms')
    root, P = project_state()
    for g in list(P.groups()):                                      # (the example's hair hidden: the head and the dome alone)
        if g.parent is None:
            g.visible = False
    with ov():
        m('blender.select').commit(bpy.context, root, P, full=True)
    hm = HM(); hm.subtool = 'CROWN'; hm.crown_click = 'DOME'
    hm.dome_curves = 8; hm.dome_radius = 8.0; hm.dome_height = 1.0; hm.dome_walls = True; hm.crown_sym = False
    yield from redraw(8)
    p = side_point(P, 0.22, 0.62)
    yield from look('RIGHT', p, P.S.scale * 0.6)
    got = pixel_for(p)
    if not check('관자놀이 근처에서 머리를 가리키는 화면 위치를 찾음', got is not None):
        return
    x, y, hit = got
    root, P = project_state(); s0 = state(P)
    ev('MOUSEMOVE', 'NOTHING', 8, 8); yield from redraw(6)
    shot('no_preview')
    # ---- 1. the pointer over the head: the preview ----
    for k in range(2):
        ev('MOUSEMOVE', 'NOTHING', x + 6 - 6 * k, y); yield from wait(3)
    yield from redraw(6)
    hv = OC.hover
    check('[미리보기] 머리 위로 포인터를 옮기면 그 지점을 따라감', hv is not None and hv[0] == root.name and V3(*hv[1]).distanceTo(hit['point']) < P.S.scale * 1e-4,
          str(hv and [round(c, 3) for c in hv[1]]))
    check('[미리보기] 선이 그려짐(그리기에서 계산, 오류 없음)', OC._preview[0] == OC.preview_key(hm, P) and len(OC._preview[1]) == 1 and not draw._outline_error, str(draw._outline_error))
    check('[미리보기] 프로젝트를 바꾸지 않음(항목 수·gen)', state(P) == s0, f'{state(P)} / {s0}')
    shot('preview_8')
    c0, c1 = cyan('no_preview'), cyan('preview_8')
    if c0 is not None and c1 is not None:
        check('[미리보기] 화면에 미리보기 색 선이 실제로 보임(스크린샷 픽셀)', c1 > c0 + 300, f'미리보기 색 픽셀 {c0} -> {c1}')
    # ---- 2. the panel's settings redraw it ----
    key8 = OC._preview[0]
    hm.dome_curves = 12; hm.dome_radius = 12.0; hm.dome_height = 0.6
    yield from wait(6)
    key12 = OC._preview[0]
    check('[미리보기] Curves·Radius·Height를 바꾸면 포인터를 움직이지 않아도 다시 그림', key12 != key8 and dict(key12[1])['dome_curves'] == 12 and dict(key12[1])['dome_radius'] == 12.0,
          str(key12 and key12[1]))
    shot('preview_12_wide_low')
    c2 = cyan('preview_12_wide_low')
    if c1 is not None and c2 is not None:
        check('[미리보기] 반지름을 키우면 화면의 선도 늘어남', c2 > c1, f'{c1} -> {c2}')
    hm.crown_sym = True
    yield from wait(6)
    check('[미리보기] Symmetric을 켜면 다시 그림', OC._preview[0] != key12 and dict(OC._preview[0][1])['dome_sym'] is True)
    yield from look('FRONT', V3(P.S.center.x, p.y, p.z), P.S.scale * 0.9)
    fx = pixel_for(p)
    if fx is not None:
        ev('MOUSEMOVE', 'NOTHING', fx[0] + 6, fx[1]); ev('MOUSEMOVE', 'NOTHING', fx[0], fx[1]); yield from redraw(6)
        hv = OC.hover
        mirror = CD.domeOutline(P, V3(*hv[1]), V3(*hv[2]), CD.domeRadius(P, hm.dome_radius / 100.0), hm.dome_height, hm.dome_curves, sym=True) if hv else []
        check('[미리보기] Symmetric: 머리 옆에서는 반대편 거울상까지 계산', len(mirror) == 2 * (hm.dome_curves + 1), str(len(mirror)))
    shot('preview_symmetric_front')
    cl, cr = cyan('preview_symmetric_front', 'left'), cyan('preview_symmetric_front', 'right')
    if cl is not None:
        check('[미리보기] Symmetric: 화면의 왼쪽·오른쪽 모두에 미리보기 선이 보임(스크린샷 픽셀)', cl > 300 and cr > 300, f'왼쪽 {cl}, 오른쪽 {cr}')
    hm.crown_sym = False
    yield from look('RIGHT', p, P.S.scale * 0.6)
    # ---- 3. the click makes the dome on the preview's lines ----
    hm.dome_walls = False                                           # (no wall: nothing raised, the dome made is the preview's exactly)
    ev('MOUSEMOVE', 'NOTHING', x + 6, y); ev('MOUSEMOVE', 'NOTHING', x, y); yield from redraw(6)
    check('[미리보기] 시점을 바꾼 뒤 포인터를 움직이면 그 자리로 따라감', OC.hover is not None and V3(*OC.hover[1]).distanceTo(hit['point']) < P.S.scale * 1e-4)
    hv0 = OC.hover
    lines = CD.domeOutline(P, V3(*OC.hover[1]), V3(*OC.hover[2]), CD.domeRadius(P, hm.dome_radius / 100.0), hm.dome_height, hm.dome_curves)
    yield from click(x, y)
    root, P = project_state()
    g = next((g for g in P.groups() if g.name.startswith('Dome')), None)
    if not check('[클릭] 미리보기 자리에 돔이 생김', g is not None, str([g.name for g in P.groups()][-3:])):
        return
    rad = [c for c in P.curves() if c.parent == g.id and not c.closed]
    tops = rad[0].anchors[0].pos
    rims = [c.anchors[2].pos for c in rad]
    near = max(min(q.distanceTo(L[-1]) for L in lines[:-1]) for q in rims)
    r = CD.domeRadius(P, hm.dome_radius / 100.0)
    check('[클릭] 만든 돔의 테두리 앵커 = 미리보기 커브 끝(벽 없음, 반지름의 0.1% 안)', near < r * 1e-3, f'{near / r:.4f} r')
    check('[클릭] 만든 돔의 꼭대기 = 미리보기 꼭대기(반지름의 0.1% 안)', tops.distanceTo(lines[0][0]) < r * 1e-3, f'{tops.distanceTo(lines[0][0]) / r:.4f} r')
    check('[클릭] 클릭하면 미리보기 상태가 비워짐(다음 이동부터 다시)', OC.hover is None and OC._preview == (None, None) and hv0 is not None)
    shot('after_click')
    # ---- 4. no preview off the head, on an anchor, in Crown mode, in another sub-tool ----
    root, P = project_state()
    free = pixel_for(side_point(P, 0.45, 0.35), reach=150)          # (a place of the head with no anchor: where the dome was made its top anchor is now under the pointer)
    if free is not None:
        ev('MOUSEMOVE', 'NOTHING', free[0] + 6, free[1]); ev('MOUSEMOVE', 'NOTHING', free[0], free[1]); yield from redraw(4)
    check('[미리보기] 만든 돔의 앵커 위에서는 그리지 않고, 앵커 없는 머리 위에서는 그림', free is not None and OC.hover is not None)
    seen = OC.hover is not None
    area, region = view3d(); brush = m('blender.brush')
    empty = None
    for ex in range(region.width - 80, 80, -40):                    # (a pixel of the viewport itself, not the toolbar or a header, off the head)
        for ey in (region.height // 2, region.height // 3, 2 * region.height // 3):
            if not brush.over_ui_at(area, region, region.x + ex, region.y + ey) and head_at(ex, ey)[0] is None:
                empty = (ex, ey); break
        if empty:
            break
    if empty is not None:
        ev('MOUSEMOVE', 'NOTHING', empty[0], empty[1]); yield from wait(4)
    check('[미리보기] 머리 밖(빈 곳)으로 가면 사라짐(직전에는 보임)', empty is not None and seen and OC.hover is None, str(empty))
    if free is not None:
        ev('MOUSEMOVE', 'NOTHING', free[0], free[1]); yield from redraw(4)
    left = (8, region.height // 2)                                  # (over the toolbar: the preview stays, for the N panel's sliders the same)
    ev('MOUSEMOVE', 'NOTHING', left[0], left[1]); yield from wait(4)
    check('[미리보기] 툴바(UI) 위로 가면 미리보기가 그대로 남음', OC.hover is not None and brush.over_ui_at(area, region, region.x + left[0], region.y + left[1]))
    v = view_of()
    s = v.project(rad[0].anchors[1].pos)
    if s is not None:
        ev('MOUSEMOVE', 'NOTHING', int(round(s[0])), int(round(s[1]))); yield from wait(4)
        check('[미리보기] 앵커 위(클릭하면 선택)에서는 그리지 않음', OC.hover is None, str(s))
    ev('MOUSEMOVE', 'NOTHING', x + 6, y); ev('MOUSEMOVE', 'NOTHING', x, y); yield from wait(4)
    yield from redraw(4)
    check('[미리보기] 다시 머리 위로 오면 나타남', OC.hover is not None and len(OC.overlay(hm, P, root)) == 1)
    hm.crown_click = 'CROWN'; yield from wait(4)
    check('[미리보기] Click Creates: Crown에서는 그리지 않음', OC.overlay(hm, P, root) == [])
    hm.crown_click = 'DOME'; hm.subtool = 'SELECT'; yield from wait(4)
    check('[미리보기] 다른 서브툴(Select)에서는 그리지 않음', OC.overlay(hm, P, root) == [])
    hm.subtool = 'CROWN'
    # ---- 5. Ctrl held, the view turned without a move, after an undo ----
    ev('MOUSEMOVE', 'NOTHING', x + 6, y); ev('MOUSEMOVE', 'NOTHING', x, y); yield from redraw(4)
    ev('MOUSEMOVE', 'NOTHING', x + 6, y, ctrl=True); yield from wait(4)
    check('[미리보기] Ctrl을 누른 채 움직이면(칠하기 선택) 그리지 않음', OC.hover is None)
    ev('MOUSEMOVE', 'NOTHING', x, y); yield from redraw(4)
    root, P = project_state()
    check('[미리보기] Ctrl을 떼고 움직이면 다시 나타남', OC.hover is not None and len(OC.overlay(hm, P, root, rv3d(), view3d()[0])) == 1)
    ev('LEFT_CTRL', 'PRESS', x, y, ctrl=True); yield from wait(4)
    check('[미리보기] 포인터를 멈춘 채 Ctrl을 누르면 숨김(클릭해도 돔이 아님)', OC.hover is None)
    ev('LEFT_CTRL', 'RELEASE', x, y); yield from redraw(4)
    check('[미리보기] 멈춘 채 Ctrl을 떼면 다시 나타남', OC.hover is not None and len(OC.overlay(hm, P, root, rv3d(), view3d()[0])) == 1)
    # (a dense head: lines that took long stay while the pointer moves, worked out again once it rests)
    key_old = OC._preview[0]
    OC._cost[0] = 1.0                                               # (as if the last lines had taken a second)
    ev('MOUSEMOVE', 'NOTHING', x - 25, y); area_, _r = view3d(); area_.tag_redraw(); yield from wait(1)
    moving = OC._preview[0]
    yield from wait(8)
    check('[성능] 조밀한 머리(선 계산이 오래 걸림): 움직이는 동안 직전 선 유지, 멈추면 새 자리로 다시 계산', moving == key_old and OC._preview[0] == OC.preview_key(hm, P) and OC._preview[0] != key_old,
          f'{moving == key_old} {OC._preview[0] != key_old}')
    ev('MOUSEMOVE', 'NOTHING', x + 6, y); ev('MOUSEMOVE', 'NOTHING', x, y); yield from redraw(4)
    rv = rv3d(); rv.view_distance *= 1.3; yield from redraw(4)
    check('[미리보기] 포인터를 움직이지 않고 시점만 확대/축소하면 숨김(클릭 자리가 달라짐)', OC.overlay(hm, P, root, rv3d(), view3d()[0]) == [])
    ev('MOUSEMOVE', 'NOTHING', x + 6, y); ev('MOUSEMOVE', 'NOTHING', x, y); yield from redraw(4)
    check('[미리보기] 확대/축소 뒤 움직이면 다시 나타남', len(OC.overlay(hm, P, root, rv3d(), view3d()[0])) == 1)
    # (the project changed under the preview — another dome made elsewhere, as an Undo or an edit changes it: worked out anew)
    key0 = OC._preview[0]
    q = side_point(P, 0.40, 0.30)
    hq = m('core.crowntool').headHit(P, V3(q.x + P.S.scale, q.y, q.z), V3(-1, 0, 0))
    with ov():
        bpy.ops.hairmesh.crown_tool(point=tuple(hq['point'].toArray()), normal=tuple(hq['normal'].toArray()), dome=True)
    yield from redraw(6)
    root, P = project_state()
    check('[미리보기] 프로젝트가 바뀌면(다른 곳에 돔 추가) 포인터를 움직일 때까지 숨김(클릭 대상이 바뀌었을 수 있음)', key0 is not None and OC.overlay(hm, P, root, rv3d(), view3d()[0]) == [])
    ev('MOUSEMOVE', 'NOTHING', x + 6, y); ev('MOUSEMOVE', 'NOTHING', x, y); yield from redraw(6)
    check('[미리보기] 움직이면 바뀐 프로젝트로 다시 그림', OC._preview[0] == OC.preview_key(hm, P) and len(OC._preview[1]) == 1)
    hm.subtool = 'SELECT'; yield from wait(2)
    check('[미리보기] 다른 서브툴로 바꾸면 상태가 비워짐', OC.hover is None and OC._preview == (None, None))
    hm.subtool = 'CROWN'
    check('[미리보기] 그리기 오류 없음', not draw._outline_error, str(draw._outline_error))
    ev('MOUSEMOVE', 'NOTHING', x + 6, y); ev('MOUSEMOVE', 'NOTHING', x, y); yield from redraw(6)
    seen = OC.hover is not None and OC._preview[0] is not None
    # ---- unregister ----
    bpy.ops.preferences.addon_disable(module=OUR)
    yield from wait(4)
    check('[등록 해제] 애드온 끄기가 오류 없이 끝나고 미리보기 상태가 비워짐(직전에는 보임)', seen and OUR not in bpy.context.preferences.addons and OC.hover is None and OC._preview == (None, None))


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

