# SPDX-License-Identifier: GPL-3.0-or-later
# Fork (Nemy131/hairmesh): live test of the Crown sub-tool's Dome (core/crowndome.py, blender/ops_crown.make_dome) in a
# real Blender window with simulated events. Blender 5.3.0 only:
#   blender --factory-startup --enable-event-simulate --window-geometry 0 3240 1600 900 --python tests/bl_live_crown_dome_test.py
# (tests/run_live.ps1 -Test tests/bl_live_crown_dome_test.py keeps it off the primary monitor.)
# Environment: HM_SRC = the hairmesh add-on folder (default: ../hairmesh), HM_EXAMPLE = the Wolfcut .hairmesh,
# HM_SHOTS = a folder for screenshots of the 3D View (optional).
# It clicks on the example's head with Click Creates: Dome — over the ear, on the temple, on the back of the side, on
# the top — and checks what the click made: one top anchor, the curves, the closed rim, 2 n + 1 anchors, no curve
# inside the head, the walls and their live mesh, Symmetric on and off, the sliders, one undo step. Then that
# Click Creates: Crown and Create Crown still make HairMesh's own crown (the same anchors as core/crowntool gives).
# Output: "[LIVE] PASS|FAIL <check> | detail", then "[LIVE] SUMMARY 통과 n / 실패 m"; exit code 0 only when all passed.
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
GOLDEN = os.path.join(HERE, 'data', 'crown_golden.json')
REPO_MOD = 'crown_dome_test'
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
    TMP = tempfile.mkdtemp(prefix='crown_dome_')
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


# ---------------- what a dome must be ----------------

def domes(P):
    import re
    return [g for g in P.groups() if re.match(r'Dome [0-9]+\Z', g.name)]


def dome_parts(P, g):
    cs = [c for c in P.curves() if c.parent == g.id]
    rim = [c for c in cs if c.closed]
    rad = [c for c in cs if not c.closed]
    walls = [s for s in P.surfaces() if s.parent == g.id]
    return rad, rim, walls


def dome_check(label, P, g, hit, count, radius, height, walls_on):
    """the structure and the place of dome g made by a click that hit the head at `hit`"""
    CD = m('core.crowndome'); V3 = m('core.vec3').V3
    rad, rim, walls = dome_parts(P, g)
    ok = check(f'[{label}] 방사 커브 {count}개, 닫힌 테두리 1개', len(rad) == count and len(rim) == 1, f'{len(rad)} / {len(rim)}')
    if not ok:
        return
    rim = rim[0]
    tops = {c.anchors[0].id for c in rad}
    anchors = {a.id for c in rad + [rim] for a in c.anchors}
    check(f'[{label}] 커브마다 앵커 3개, 가운데 앵커 1개를 모두 공유', all(len(c.anchors) == 3 for c in rad) and len(tops) == 1, f'{[len(c.anchors) for c in rad]} tops {len(tops)}')
    check(f'[{label}] 테두리가 끝 앵커 {count}개를 순서대로 지남(공유)', [a.id for a in rim.anchors] == [c.anchors[2].id for c in rad])
    check(f'[{label}] 앵커 합계 {2 * count + 1}개', len(anchors) == 2 * count + 1, str(len(anchors)))
    top = rad[0].anchors[0]
    pts = CD.domePoints(P, hit['point'], hit['normal'].clone().normalize(), radius, height, count)
    n = pts['axis']; lift = pts['lift']
    d0 = top.pos.clone().sub(pts['top']); z0 = d0.dot(n)
    check(f'[{label}] 꼭대기가 클릭 지점의 축 위, 계획한 높이(반지름 x 높이 + 띄움) 이상', d0.addScaledVector(n, -z0).length() < 1e-6 * P.S.scale and z0 >= -1e-6 * P.S.scale,
          f'계획보다 {z0:.3g} 높음, 축과 면 법선 사이 {math.degrees(n.angleTo(hit["normal"])):.1f}도')
    # the rim: at the radius from the axis, on the head (lifted), under the top
    rr = []; over = []
    for a in rim.anchors:
        d = a.pos.clone().sub(hit['point']); z = d.dot(n); d.addScaledVector(n, -z)
        rr.append(d.length()); over.append(CD.headOver(P, a.pos, n))
    check(f'[{label}] 테두리 앵커가 축에서 반지름만큼 떨어짐', max(abs(x - radius) for x in rr) < 1e-6 * P.S.scale, f'{min(rr):.3f} ~ {max(rr):.3f} (반지름 {radius:.3f})')
    found = [h for h in over if h is not None]
    check(f'[{label}] 테두리 앵커가 머리 겉면 바로 밖(띄움)', len(found) == len(over) and all(-6 * lift <= h <= -0.2 * lift for h in found),
          f'겉면에서 {min(-h for h in found):.2f} ~ {max(-h for h in found):.2f} (띄움 {lift:.2f})')
    # no curve inside the head
    worst = max((CD.headOver(P, s.p, n) or -1e9) for c in rad + [rim] for s in c.samples)
    check(f'[{label}] 커브 표본이 모두 머리 밖', worst <= 1e-6 * P.S.scale, f'가장 깊은 표본 {worst:.3f} (음수 = 밖)')
    # the ends: flat at the top, no hook along the rim
    slope = []; hook = []
    for c, e in zip(rad, pts['dirs']):
        S_ = [s.p for s in c.samples]
        d0 = S_[1].clone().sub(S_[0]).normalize(); slope.append(abs(math.degrees(math.asin(max(-1.0, min(1.0, d0.dot(n)))))))
        d1 = S_[-1].clone().sub(S_[-3]).normalize(); side = V3().crossVectors(n, e).normalize()
        hook.append(abs(math.degrees(math.asin(max(-1.0, min(1.0, d1.dot(side)))))))
    check(f'[{label}] 꼭대기에서 수평으로 출발, 테두리에서 옆으로 꺾이지 않음', max(slope) < 6 and max(hook) < 3, f'꼭대기 기울기 최대 {max(slope):.1f}도, 테두리 꺾임 최대 {max(hook):.1f}도')
    if walls_on:
        pairs = {frozenset((s.a, s.b)) for s in walls}
        want = {frozenset((rad[i].id, rad[(i + 1) % count].id)) for i in range(count)}
        check(f'[{label}] 이웃 커브 사이 벽 {count}개(한 바퀴)', pairs == want and len(walls) == count, f'{len(walls)}')
    else:
        check(f'[{label}] Walls 끔: 벽 없음', not walls, str(len(walls)))


def live_mesh_check(label, root, P, g, hit, radius, height, count):
    """the live mesh of dome g's walls: there, a closed band with one open edge loop (the rim), outside the head"""
    live = m('blender.live'); coords = m('blender.coords'); CD = m('core.crowndome'); V3 = m('core.vec3').V3
    ob = live.live_objects(root).get(g.id)
    if not check(f'[{label}] 벽의 라이브 메시 오브젝트가 있음', ob is not None and len(ob.data.polygons) > 0, str(ob and len(ob.data.polygons))):
        return
    me = ob.data
    n = CD.domePoints(P, hit['point'], hit['normal'].clone().normalize(), radius, height, count)['axis']
    pos = [V3(*coords.from_blender(*v.co)) for v in me.vertices]
    side = 1 if hit['point'].x >= P.S.center.x else -1
    if m('core.convert').symOf(P, g) is not None:                   # (the group's Symmetry: the mirrored half is the other side's)
        own = [p for p in pos if (p.x - P.S.center.x) * side > 0]
        check(f'[{label}] 라이브 메시의 절반은 반대쪽 거울상', len(own) * 2 == len(pos), f'{len(own)} / {len(pos)}')
        pos = own
    col = [c for c in ob.users_collection if c.get('hairmesh_id') == g.id]
    check(f'[{label}] 라이브 메시 오브젝트가 돔 그룹의 컬렉션에 있음', len(col) == 1, str([c.name for c in ob.users_collection]))
    worst = max((CD.headOver(P, p, n) or -1e9) for p in pos)
    far = max(p.distanceTo(hit['point']) for p in pos)
    check(f'[{label}] 라이브 메시 정점이 모두 머리 밖, 돔 범위 안', worst <= 1e-6 * P.S.scale and far < (radius * (1 + height) + P.S.scale * 0.03) * 1.2,
          f'faces {len(me.polygons)}, 가장 깊은 정점 {worst:.3f}, 클릭에서 가장 먼 정점 {far:.1f}')


def snapshot(P):
    return ({i: (it.type, it.name, it.parent) for i, it in P.items.items()}, {c.id: [a.id for a in c.anchors] for c in P.curves()}, len(P.anchors))


def gen_dome_case(label, p, count=8, radius_pct=8.0, height=1.0, walls=True, sym=False, expect_sym=None, shots=True, keep=False):
    """Click Creates: Dome, a click near model point p: the dome, then one undo (unless `keep`)"""
    hm = HM()
    hm.subtool = 'CROWN'; hm.crown_click = 'DOME'; hm.crown_sym = sym
    hm.dome_radius = radius_pct; hm.dome_height = height; hm.dome_curves = count; hm.dome_walls = walls
    yield from redraw()
    root, P = project_state()
    got = pixel_for(p)
    if not check(f'[{label}] 클릭할 화면 지점을 찾음(머리 위, 앵커 없음)', got is not None):
        return None
    x, y, hit = got
    with ov():
        bpy.ops.ed.undo_push(message=f'dome: before {label}')
    snap0 = snapshot(P); before = {g.id for g in domes(P)}
    yield from click(x, y)
    yield from redraw()
    root, P = project_state()
    new = [g for g in domes(P) if g.id not in before]
    if not check(f'[{label}] 클릭 한 번에 돔 그룹 1개가 생김', len(new) == 1, str([g.name for g in new])):
        return None
    g = new[0]
    radius = P.S.scale * radius_pct / 100.0
    dome_check(label, P, g, hit, count, radius, height, walls)
    V3 = m('core.vec3').V3
    sel = m('blender.select').load(HM())
    check(f'[{label}] 새 돔 그룹이 선택됨', list(sel.items) == [g.id] and not sel.anchors, f'{list(sel.items)}')
    CV = m('core.convert')
    on = CV.symOf(P, g) is not None
    want = sym if expect_sym is None else expect_sym
    check(f'[{label}] 그룹 Symmetry {"켜짐" if want else "꺼짐"}', on == want, str(g.sym))
    if walls:
        yield from redraw(10)
        root, P = project_state()
        live_mesh_check(label, root, P, P.items[g.id], hit, radius, height, count)
    if shots:
        shot(f'{label}_click_view')
        top = dome_parts(P, g)[0][0].anchors[0].pos
        yield from turn(top, radius * 7, 55 if top.x >= P.S.center.x else -55, 20)
        shot(f'{label}_angled')
    op = bpy.context.window_manager.operators[-1] if bpy.context.window_manager.operators else None
    check(f'[{label}] 오퍼레이터에 클릭 지점이 남음(Repeat Last용)', op is not None and op.bl_idname == 'HAIRMESH_OT_crown_tool' and op.properties.dome
          and (V3(*op.properties.point).distanceTo(hit['point']) < 1e-3), str(op and op.bl_idname))
    if keep:
        return g.id
    undo_back()
    yield from redraw()
    root, P = project_state()
    check(f'[{label}] Undo 한 번으로 돔이 통째로 사라짐', snapshot(P) == snap0 and not [x for x in domes(P) if x.id not in before])
    sel = m('blender.select').load(HM())
    gone = [c.name for c in bpy.data.collections if c.get('hairmesh_id') == g.id] + [o.name for o in m('blender.live').live_objects(root).values() if o.get('hairmesh_group_id') == g.id]
    check(f'[{label}] Undo 뒤 돔의 컬렉션·라이브 오브젝트가 없고 선택이 돔이 아님', not gone and g.id not in sel.items, f'{gone} {list(sel.items)}')
    return None


def crown_curves_of(P, k):
    return [(c.name, c.conn, [(a.pos.x, a.pos.y, a.pos.z) for a in c.anchors]) for c in P.curves() if c.parent == k.parent]


def crown_same(a, b):
    """two lists of crown_curves_of: (the same curves and anchor counts, the largest difference of a coordinate)"""
    if [(x[0], x[1], len(x[2])) for x in a] != [(x[0], x[1], len(x[2])) for x in b]:
        return False, None
    return True, max((abs(float(u) - float(v)) for x, y in zip(a, b) for p, q in zip(x[2], y[2]) for u, v in zip(p, q)), default=0.0)


def gen_crown_regress(p_top):
    """Click Creates: Crown still makes HairMesh's crown: the click's as core/crowntool gives for the same hit, Create
    Crown's as the golden file (written from the code before the dome)"""
    CT = m('core.crowntool'); CM = m('core.curves'); Selection = m('core.selection').Selection; session = m('blender.session')
    pickm = m('blender.pick')
    hm = HM()
    hm.subtool = 'CROWN'; hm.crown_click = 'CROWN'; hm.crown_sym = True
    yield from redraw()
    root, P = project_state()
    got = pixel_for(p_top)
    if not check('[크라운 클릭] 클릭할 화면 지점을 찾음', got is not None):
        return
    x, y, hit = got
    with ov():
        bpy.ops.ed.undo_push(message='dome: before crown click')
    # what the core makes for this hit on the same model (a second read of the scene's text)
    IO = m('core.hairmesh_io')
    P2 = IO.load_project_text(IO.project_file_text(P))
    CM.rebuild_dirty(P2)
    shown = pickm.head_visible(root)
    k2, _msg = CT.createCrown(P2, Selection([], []), hit['point'].clone(), hit['normal'].clone().normalize(), sym=True, head_shown=shown,
                              s0=CT.fitStart(P2, shown), bare=CT.fitSeed(P2) if P2.head is not None else 1)
    CM.rebuild_dirty(P2)
    CT.frameSync(P2, []); CM.rebuild_dirty(P2)                      # (the operator's end, session.sync: the attached ends sit on their connector)
    P3 = IO.load_project_text(IO.project_file_text(P))              # Create Crown's, the same way
    CM.rebuild_dirty(P3)
    k3, _msg = CT.createCrown(P3, Selection([], []), None, None, sym=True, head_shown=shown, s0=CT.fitStart(P3, shown), bare=CT.fitSeed(P3) if P3.head is not None else 1)
    CM.rebuild_dirty(P3)
    gold_now = crown_curves_of(P3, k3)                              # (before the frame: what the golden file holds)
    CT.frameSync(P3, []); CM.rebuild_dirty(P3)
    n0 = len(P.crowns()); snap0 = snapshot(P)
    yield from click(x, y)
    yield from redraw()
    root, P = project_state()
    ks = P.crowns()
    if check('[크라운 클릭] Click Creates: Crown은 크라운을 만듦(돔 아님)', len(ks) == n0 + 1 and not domes(P), f'{n0} -> {len(ks)}'):
        k = ks[-1]
        same, worst = crown_same(crown_curves_of(P, k), crown_curves_of(P2, k2))
        check('[크라운 클릭] 결과가 core의 createCrown과 같음(같은 히트)', same and worst < 1e-6 * P.S.scale,
              f'{len(crown_curves_of(P, k))} curves, sym {bool((k.p.get("sym") or {}).get("on"))}, 최대 차이 {worst}')
        shot('crown_click_unchanged')
    undo_back()
    yield from redraw()
    root, P = project_state()
    check('[크라운 클릭] Undo로 돌아옴', snapshot(P) == snap0)
    # Create Crown, with Click Creates: Dome on — the button is the crown's
    HM().crown_click = 'DOME'
    with ov():
        bpy.ops.ed.undo_push(message='dome: before Create Crown')
        r = bpy.ops.hairmesh.crown_create()
    yield from redraw()
    root, P = project_state()
    ks = P.crowns()
    ok = check('[Create Crown] 돔 모드에서도 버튼은 크라운을 만듦', r == {'FINISHED'} and len(ks) == n0 + 1 and not domes(P), f'{r} {n0} -> {len(ks)}')
    if ok and os.path.isfile(GOLDEN):
        with open(GOLDEN, encoding='utf-8') as f:
            want = json.load(f)['create/sym=1/head=1']
        gold = [(c['name'], c['conn'], [tuple(a[1:4]) for a in c['anchors']]) for c in want['curves']]
        same, worst = crown_same(gold_now, gold)
        check('[Create Crown] 이 장면의 core 결과가 변경 전 코드의 결과(골든 파일)와 같음', same and worst == 0.0, f'{len(gold)} curves, 최대 차이 {worst}')
        same, worst = crown_same(crown_curves_of(P, ks[-1]), crown_curves_of(P3, k3))
        check('[Create Crown] 버튼의 결과가 core의 createCrown + 프레임 동기화와 같음', same and worst < 1e-6 * P.S.scale, f'최대 차이 {worst}')
    undo_back()
    yield from redraw()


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
    hm = HM()
    hm.subtool = 'CROWN'
    yield from wait(10)
    root, P = project_state()
    V3 = m('core.vec3').V3; edit = m('core.edit'); Box3 = m('core.raycast').Box3; CT = m('core.crowntool')
    B = Box3().setFromPoints(edit.head_trimesh(P).pos)
    centre = V3((B.min.x + B.max.x) / 2, B.max.y - (B.max.y - B.min.y) * 0.3, (B.min.z + B.max.z) / 2)
    span = (B.max.y - B.min.y) * 0.9
    check('기본값: Click Creates = Crown, 반지름 8 %, 높이 1, 커브 8, Walls 켬',
          hm.crown_click == 'CROWN' and abs(hm.dome_radius - 8.0) < 1e-6 and abs(hm.dome_height - 1.0) < 1e-6 and hm.dome_curves == 8 and hm.dome_walls)
    spots = {'귀 위': side_point(P, 0.30, 0.42), '관자놀이': side_point(P, 0.22, 0.62), '뒤쪽 옆': side_point(P, 0.28, 0.22)}
    top_hit = CT.headHit(P, V3(P.S.center.x, B.max.y + P.S.scale, P.S.center.z), V3(0, -1, 0))
    log('spots', {k: (round(v.x, 1), round(v.y, 1), round(v.z, 1)) if v else None for k, v in spots.items()})
    # ---- with the example's hair as it is ----
    yield from look('RIGHT', centre, span)
    shot('00_example_right_view')
    for name, p in spots.items():
        if check(f'[{name}] 머리 옆쪽 지점', p is not None):
            yield from gen_dome_case(f'{name}(머리카락 있음)', p, shots=False)
            yield from look('RIGHT', centre, span)
    # ---- the head alone (the example's groups hidden): what the dome looks like ----
    root, P = project_state()
    for g in list(P.groups()):
        if g.parent is None:
            g.visible = False
    with ov():
        m('blender.select').commit(bpy.context, root, P, full=True)
        bpy.ops.ed.undo_push(message='dome: hair hidden')
    yield from redraw(10)
    for name, p in spots.items():
        if p is None:
            continue
        yield from look('RIGHT', centre, span)
        yield from gen_dome_case(name, p)
    yield from look('RIGHT', centre, span)
    p = spots['관자놀이']
    yield from gen_dome_case('관자놀이, Walls 끔', p, walls=False)
    yield from look('RIGHT', centre, span)
    yield from gen_dome_case('관자놀이, 커브 4개', p, count=4, shots=False)
    yield from look('RIGHT', centre, span)
    yield from gen_dome_case('관자놀이, 커브 16개 반지름 5 % 높이 0.5', p, count=16, radius_pct=5.0, height=0.5)
    yield from look('RIGHT', centre, span)
    yield from gen_dome_case('뒤쪽 옆, 반지름 14 % 높이 1.5', spots['뒤쪽 옆'], radius_pct=14.0, height=1.5)
    # ---- Symmetric (New Domes): the group's Symmetry, off the middle plane only ----
    yield from look('RIGHT', centre, span)
    yield from gen_dome_case('관자놀이, Symmetric 켬', p, sym=True, expect_sym=True, shots=False, keep=True)
    root, P = project_state()
    g = domes(P)[-1]
    yield from look('FRONT', centre, span)
    yield from redraw(10)
    draw = m('blender.draw')
    c = draw._cache.get(root.name)
    mids = set(c[1].get('mirror_ids', [])) if c else set()
    rad, rim, walls = dome_parts(P, g)
    check('[관자놀이, Symmetric 켬] 반대쪽에 커브의 거울상이 그려짐', all(x.id in mids for x in rad + rim), f'{len(mids & {x.id for x in rad + rim})} / {len(rad) + len(rim)}')
    ob = m('blender.live').live_objects(root).get(g.id)
    if ob is not None and len(ob.data.vertices):
        coords = m('blender.coords')
        xs = [coords.from_blender(*v.co)[0] for v in ob.data.vertices]
        check('[관자놀이, Symmetric 켬] 라이브 메시가 양쪽에 있음', min(xs) < P.S.center.x - 1 and max(xs) > P.S.center.x + 1, f'x {min(xs):.1f} ~ {max(xs):.1f}')
    shot('관자놀이_symmetric_front')
    undo_back()
    yield from redraw()
    if top_hit is not None:
        yield from look('TOP', V3(centre.x, B.max.y, centre.z), span)
        yield from gen_dome_case('정수리, Symmetric 켬(대칭면에 걸침)', top_hit['point'].clone(), sym=True, expect_sym=False)
    # ---- what makes nothing ----
    HM().crown_click = 'DOME'
    yield from look('RIGHT', centre, span)
    root, P = project_state()
    snap0 = snapshot(P)
    got = pixel_for(p)
    if got is not None:
        yield from click(got[0], got[1], drag=40)
        root, P = project_state()
        check('[드래그] 5픽셀 넘게 끌면 아무것도 만들지 않음', snapshot(P) == snap0)
    _a, region = view3d()
    ex, ey = int(region.width * 0.86), int(region.height * 0.5)     # (clear of the header, the toolbar and the gizmos)
    if check('[빈 곳 클릭] 머리도 앵커도 없는 화면 지점', head_at(ex, ey) == (None, False)):
        yield from click(ex, ey)
        root, P = project_state()
        check('[빈 곳 클릭] 머리 밖을 클릭하면 아무것도 만들지 않음', snapshot(P) == snap0)
    # ---- Repeat Last: the same dome again, with the settings of the click (not the panel's since) ----
    yield from look('RIGHT', centre, span)
    gid = yield from gen_dome_case('관자놀이, 커브 5개(Repeat Last)', p, count=5, radius_pct=6.0, height=0.8, shots=False, keep=True)
    if gid is not None:
        root, P = project_state()
        top0 = dome_parts(P, P.items[gid])[0][0].anchors[0].pos.clone()
        n0 = len(domes(P))
        HM().dome_curves = 12; HM().dome_radius = 15.0; HM().dome_height = 2.0
        with ov():
            r = bpy.ops.screen.repeat_last()                        # (its own answer is CANCELLED: the operator it repeats is what counts)
        yield from redraw()
        root, P = project_state()
        new = [g for g in domes(P) if g.id != gid]
        ok = check('[Repeat Last] 같은 자리에 돔이 하나 더 생김', len(domes(P)) == n0 + 1 and len(new) == 1, f'{r} {n0} -> {len(domes(P))}')
        if ok:
            rad, rim, _w = dome_parts(P, new[0])
            top1 = rad[0].anchors[0].pos
            check('[Repeat Last] 클릭 때 설정(커브 5개, 반지름 6 %, 높이 0.8) 그대로, 패널 값(12개, 15 %, 2) 아님', len(rad) == 5 and top1.distanceTo(top0) < 1e-6 * P.S.scale,
                  f'커브 {len(rad)}, 꼭대기 차이 {top1.distanceTo(top0):.3g}')
        undo_back(); yield from redraw()
        undo_back(); yield from redraw()
        HM().dome_curves = 8; HM().dome_radius = 8.0; HM().dome_height = 1.0
    # ---- the operator's non-modal form ----
    hit = CT.headHit(P, V3(B.max.x + P.S.scale, p.y, p.z), V3(-1, 0, 0))
    with ov():
        bpy.ops.ed.undo_push(message='dome: before non-modal')
        r = bpy.ops.hairmesh.crown_tool(point=tuple(hit['point'].toArray()), normal=tuple(hit['normal'].toArray()), dome=True)
    yield from redraw()
    root, P = project_state()
    check('[비모달] hairmesh.crown_tool(point, normal, dome=True)가 돔을 만듦', r == {'FINISHED'} and len(domes(P)) == 1, str(r))
    undo_back()
    yield from redraw()
    # ---- the crown as before ----
    if top_hit is not None:
        yield from look('TOP', V3(centre.x, B.max.y, centre.z), span)
        yield from gen_crown_regress(top_hit['point'].clone())
    # ---- the Crown page, in the HairMesh Menu (D): its rows with Click Creates: Dome, then Crown (screenshots only) ----
    _a, region = view3d()
    for mode in ('DOME', 'CROWN'):
        HM().crown_click = mode
        yield from redraw(6)
        px, py = int(region.width * 0.3), int(region.height * 0.75)
        ev('MOUSEMOVE', 'NOTHING', px, py); yield from wait(3)
        ev('D', 'PRESS', px, py); ev('D', 'RELEASE', px, py); yield from wait(12)
        shot(f'panel_{mode.lower()}', window=True)
        ev('ESC', 'PRESS', px, py); ev('ESC', 'RELEASE', px, py); yield from wait(6)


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
