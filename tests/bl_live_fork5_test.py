# SPDX-License-Identifier: GPL-3.0-or-later
# Fork (Nemy131/hairmesh): live test of 1.2.0+fork.5 in a real Blender window with simulated events. Blender 5.3.0 only:
#   blender --factory-startup --enable-event-simulate --window-geometry 0 3240 1600 900 --python tests/bl_live_fork5_test.py
# (tests/run_live.ps1 -Test tests/bl_live_fork5_test.py keeps it off the primary monitor.)
# Environment: HM_SRC = the hairmesh add-on folder (default: ../hairmesh), HM_EXAMPLE = the Wolfcut .hairmesh,
# HM_SHOTS = a folder for screenshots (optional).
# What it checks: the add-on registers and unregisters with no Enable Updates and no repository added; the preferences'
# Updates box (a notice) and the toolbar, header and D pop-up with Blender's own icons (screenshots); Ctrl + drag
# (paint selection) over a dome's rim, on its last stretch (across the seam) and on another, with a curve welded along
# the seam. Output: "[LIVE] PASS|FAIL <check> | detail", then "[LIVE] SUMMARY 통과 n / 실패 m"; exit 0 only when all passed.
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
REPO_MOD = 'fork5_test'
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
    TMP = tempfile.mkdtemp(prefix='fork5_')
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




def shot_area(area, name):
    if not SHOTS:
        return
    os.makedirs(SHOTS, exist_ok=True)
    region = next(r for r in area.regions if r.type == 'WINDOW')
    with bpy.context.temp_override(window=win, area=area, region=region):
        try:
            bpy.ops.screen.screenshot_area(filepath=os.path.join(SHOTS, name + '.png'))
        except Exception as e:
            log('screenshot failed', repr(e))


def repo_urls():
    return [r.remote_url for r in bpy.context.preferences.extensions.repos]


def paint(x0, y0, x1, y1, steps=4):
    """(a generator) Ctrl + left drag from (x0, y0) to (x1, y1): Select's paint selection of curves"""
    ev('MOUSEMOVE', 'NOTHING', x0, y0); yield from wait(3)
    ev('LEFT_CTRL', 'PRESS', x0, y0, ctrl=True); yield from wait(2)
    ev('LEFTMOUSE', 'PRESS', x0, y0, ctrl=True); yield from wait(3)
    for k in range(1, steps + 1):
        ev('MOUSEMOVE', 'NOTHING', x0 + (x1 - x0) * k / steps, y0 + (y1 - y0) * k / steps, ctrl=True); yield from wait(2)
    ev('LEFTMOUSE', 'RELEASE', x1, y1, ctrl=True); yield from wait(3)
    ev('LEFT_CTRL', 'RELEASE', x1, y1); yield from wait(6)


def seam_pixels(v, c, seg, a0, a1):
    """two region pixels along segment `seg` of curve c, between the shares a0 and a1 of its samples (clear of the
    anchors at its ends), or None when either is off screen"""
    ss = [s for s in c.samples if s.seg == seg]
    if len(ss) < 6:
        return None
    p0 = v.project(ss[int(len(ss) * a0)].p); p1 = v.project(ss[int(len(ss) * a1)].p)
    if p0 is None or p1 is None:
        return None
    return (int(round(p0[0])), int(round(p0[1])), int(round(p1[0])), int(round(p1[1])))


ORIG_URL = 'https://riel-gab.github.io/hairmesh/extensions/index.json'


def orig_state():
    """the stand-in for an original repository added by an earlier Enable Updates: (url, enabled, sync on start-up)"""
    r = next((r for r in bpy.context.preferences.extensions.repos if r.name == 'HairMesh (original, test)'), None)
    return None if r is None else (r.remote_url, r.enabled, r.use_sync_on_startup)


def gen_main():
    # (an original repository as an earlier Enable Updates left it: disabled here, so that nothing is fetched)
    orig = bpy.context.preferences.extensions.repos.new(name='HairMesh (original, test)', module='hm_original_test', remote_url=ORIG_URL)
    orig.enabled = False; orig.use_sync_on_startup = True
    orig0 = orig_state()
    before_repos = repo_urls()
    ok = setup()
    if not check('애드온(포크 사본) 켜짐', ok):
        return
    yield from wait(5)
    # ---- 1. no Enable Updates: nothing registers the original's repository ----
    check('[Updates] hairmesh.enable_updates 오퍼레이터가 없음', 'enable_updates' not in dir(bpy.ops.hairmesh))
    check('[Updates] 등록만으로 확장 저장소가 늘지 않음(우리 시험용 저장소 하나만)', len(repo_urls()) == len(before_repos) + 1 and sum('riel-gab' in u for u in repo_urls()) == 1, str(repo_urls()))
    check('[Updates] 예전에 등록된 원본 저장소 항목이 그대로(주소·켜짐·시작 시 동기화)', orig_state() == orig0, f'{orig_state()} / {orig0}')
    check('[Updates] 상자가 그 저장소를 원본으로 알아봄(경고 대상)', m('blender.updates').original_repos(bpy.context) == ['HairMesh (original, test)'])
    upd = m('blender.updates')
    check('[Updates] 원본 저장소 주소·등록 코드가 모듈에 없음', not hasattr(upd, 'INDEX_URL') and not hasattr(upd, 'HAIRMESH_OT_enable_updates'))
    tool = m('blender.tool'); icons = m('blender.icons')
    check('[아이콘] 도구 아이콘 = 내장 ops.curve.draw, 로고 자리 = OUTLINER_OB_CURVES', tool.HAIRMESH_WT_tool.bl_icon == 'ops.curve.draw' and tool.LOGO == 'OUTLINER_OB_CURVES'
          and icons.icon_kw(tool.LOGO) == {'icon': 'OUTLINER_OB_CURVES'}, f'{tool.HAIRMESH_WT_tool.bl_icon} {tool.LOGO}')
    check('[아이콘] 원본 로고 파일이 애드온에 없음', not any(os.path.exists(os.path.join(TMP, 'hairmesh', 'blender', 'icons', f)) for f in ('hairmesh.png', 'hairmesh.dat'))
          and 'hairmesh' not in icons.NAMES)
    _a, _r = view3d()
    for _ in range(2):
        ev('ESC', 'PRESS', _r.width // 2, _r.height // 2); ev('ESC', 'RELEASE', _r.width // 2, _r.height // 2)
        yield from wait(5)
    with ov():
        r = bpy.ops.hairmesh.import_project(filepath=EXAMPLE)
    check('Wolfcut 예제 불러오기', r == {'FINISHED'}, str(r))
    yield from wait(5)
    with ov():
        bpy.ops.wm.tool_set_by_id(name=tool.TOOL_ID)
    yield from wait(10)
    ts = bpy.context.workspace.tools.from_space_view3d_mode('OBJECT')
    check('[아이콘] HairMesh 도구가 켜짐', ts is not None and ts.idname == tool.TOOL_ID, str(ts and ts.idname))
    shot('toolbar_and_header', window=True)
    # (the D pop-up: the logo button on its top row)
    _a, region = view3d()
    px, py = int(region.width * 0.3), int(region.height * 0.75)
    ev('MOUSEMOVE', 'NOTHING', px, py); yield from wait(3)
    ev('D', 'PRESS', px, py); ev('D', 'RELEASE', px, py); yield from wait(12)
    shot('d_popup', window=True)
    ev('ESC', 'PRESS', px, py); ev('ESC', 'RELEASE', px, py); yield from wait(6)
    # ---- 3. paint selection across a dome's rim ----
    root, P = project_state()
    for g in list(P.groups()):
        if g.parent is None:
            g.visible = False
    with ov():
        m('blender.select').commit(bpy.context, root, P, full=True)
    yield from redraw(10)
    V3 = m('core.vec3').V3; edit = m('core.edit'); Box3 = m('core.raycast').Box3; CT = m('core.crowntool')
    B = Box3().setFromPoints(edit.head_trimesh(P).pos)
    p = side_point(P, 0.22, 0.62)
    hit = CT.headHit(P, V3(B.max.x + P.S.scale, p.y, p.z), V3(-1, 0, 0))
    hm = HM(); hm.dome_curves = 8; hm.dome_radius = 12.0; hm.dome_height = 1.0; hm.dome_walls = False; hm.crown_sym = False
    with ov():
        r = bpy.ops.hairmesh.crown_tool(point=tuple(hit['point'].toArray()), normal=tuple(hit['normal'].toArray()), dome=True)
    yield from redraw()
    root, P = project_state()
    g = next((x for x in P.groups() if x.name.startswith('Dome')), None)
    if not check('[페인트] 돔을 만듦(관자놀이, 커브 8개, Walls 끔)', r == {'FINISHED'} and g is not None, str(r)):
        return
    cs = [c for c in P.curves() if c.parent == g.id]
    rim = next(c for c in cs if c.closed); rad = [c for c in cs if not c.closed]
    chord = edit.makeCurve(P, g.id); chord.name = 'Seam chord'
    chord.anchors = [rim.anchors[-1], rim.anchors[0]]               # (welded along the rim's seam: the last anchor to the first)
    with ov():
        m('blender.select').commit(bpy.context, root, P, full=True)
        bpy.ops.ed.undo_push(message='fork5: dome and chord')
    hm = HM(); hm.subtool = 'SELECT'
    top = rad[0].anchors[0].pos
    yield from look('RIGHT', top, P.S.scale * 0.12 * 3.2)
    root, P = project_state()
    rim = P.items[rim.id]; chord = P.items[chord.id]
    v = view_of()
    sel_mod = m('blender.select'); Selection = m('core.selection').Selection
    last = len(rim.anchors) - 1
    for label, seg, want in (('마지막 구간(이음매)', last, {rim.id, chord.id}), ('세 번째 구간', 2, {rim.id})):
        sel_mod.store(HM(), Selection([], [])); yield from redraw(4)
        px4 = seam_pixels(v, rim, seg, 0.35, 0.6)
        if not check(f'[페인트] 테두리 {label}이 화면에 보임', px4 is not None):
            continue
        x0, y0, x1, y1 = px4
        yield from paint(x0, y0, x1, y1)
        got = set(sel_mod.load(HM()).items)
        check(f'[페인트] 테두리 {label}을 Ctrl+드래그하면 {"테두리와 이음매를 따라 용접된 커브" if len(want) > 1 else "테두리만"} 선택', got == want, f'{sorted(got)} (want {sorted(want)})')
        shot(f'paint_rim_{"seam" if seg == last else "other"}')
    # (a disc ring and open curves: core unit tests, tests/test_crown_dome.py)
    # ---- 1b. the preferences' Updates box (the 3D View turned into the Preferences for the screenshot) ----
    area, _r = view3d()
    area.ui_type = 'PREFERENCES'
    bpy.context.preferences.active_section = 'ADDONS'
    yield from wait(6)
    region = next(r for r in area.regions if r.type == 'WINDOW')
    with bpy.context.temp_override(window=win, area=area, region=region):
        try:
            bpy.ops.preferences.addon_expand(module=OUR)
        except Exception as e:
            log('addon_expand', repr(e))
        wm.addon_search = 'HairMesh'
    area.tag_redraw(); yield from wait(10)
    for k in range(4):                                              # (scroll down to the Updates box: the add-on's preferences come under its line)
        shot_area(area, f'prefs_updates_{k}')
        with bpy.context.temp_override(window=win, area=area, region=region):
            bpy.ops.view2d.scroll_down(deltay=12)
        area.tag_redraw(); yield from wait(6)
    check('[Updates] 환경설정 화면을 그려도 저장소가 늘지 않고 원본 항목이 그대로', len(repo_urls()) == len(before_repos) + 1 and orig_state() == orig0, str(repo_urls()))
    # ---- unregister ----
    bpy.ops.preferences.addon_disable(module=OUR)
    yield from wait(4)
    check('[등록 해제] 애드온 끄기가 오류 없이 끝나고 저장소가 그대로(원본 항목 포함)', OUR not in bpy.context.preferences.addons and len(repo_urls()) == len(before_repos) + 1 and orig_state() == orig0, str(repo_urls()))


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

