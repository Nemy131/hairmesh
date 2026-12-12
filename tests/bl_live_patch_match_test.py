# SPDX-License-Identifier: GPL-3.0-or-later
# Fork (Nemy131/hairmesh) 1.2.0+fork.18: the shared patch edge follows its live wall grid, including after an edit,
# then joins the same vertices during Convert. Both views are captured with the wire overlay.
# Blender 5.3.0 only:
#   powershell -ExecutionPolicy Bypass -File tests/run_live.ps1 -Test tests/bl_live_patch_match_test.py -Log <log>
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
REPO_MOD = 'patch_match_test'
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
    cube = bpy.data.objects.get('Cube')
    if cube is not None:
        bpy.data.objects.remove(cube, do_unlink=True)
    TMP = tempfile.mkdtemp(prefix='patch_match_')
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
        path = os.path.join(SHOTS, name + '.png')
        r = bpy.ops.screen.screenshot_area(filepath=path)
        check(name + ' screenshot', r == {'FINISHED'} and os.path.isfile(path) and os.path.getsize(path) > 0, path)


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
    live = m('blender.live')
    RW = m('core.rows')
    V3 = m('core.vec3').V3
    Selection = m('core.selection').Selection
    sel_mod = m('blender.select')
    meshes_mod = m('blender.meshes')
    ops_groups = m('blender.ops_groups')

    grp = G.createGroup(P, None, 'Patch Match Test')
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
    i = next(i for i, sd in enumerate(pt.sides) if sd['c'] == cids[1])
    dim = 'cols' if i % 2 == 0 else 'rows'

    def check_live(root, P):
        pt = P.items[pid]; sf = P.items[wall_id]
        grid = live.grid_of(root, P, wall_id)
        d = live.patch_previews(root, P)[pid][1]
        R = len(m('blender.session').state(root, P)['rows'].T[sf.a].rows)
        js = m('core.js')
        Mw = js.js_max(1, js.to_int32(js.nullish(sf.p.get('segs'), 0))) + 1
        j = 0 if sf.a == cids[1] else Mw - 1
        border = [grid.pos[k * Mw + j] for k in range(R)]
        edge = [d.pos[v] for (s, k), v in sorted(d.bmap.items()) if s == i]
        if border[-1].distanceTo(edge[0]) < border[0].distanceTo(edge[0]):
            border.reverse()
        log(f'STAT live side {i}: {len(edge)} patch / {R} wall')
        eps = 1e-4 * m('core.hairmesh_io').defaultStep(P)
        check('live boundary follows the wall rows', len(edge) == R and R > 2 and
              all(p.distanceTo(q) <= eps for p, q in zip(edge, border)))
        info = live.patch_match_info(root, P, pt)
        check('live dimension follows its wall', dim in info[2] and info[:2] == d.counts)
        return R, grid

    n, before = check_live(root, P)
    manual = 3 if n - 1 != 3 else 4
    field = 'patch_' + dim
    with ov():
        sel_mod.store(hm, Selection([pid], []))
        hm.patch_match = False
        setattr(hm, field, manual)
        check('Match OFF uses the stored count', not hm.patch_match and getattr(hm, field) == manual)
        hm.patch_match = True
        check('Sheet shows the effective count', hm.patch_match and getattr(hm, field) == n - 1)
    root, P = project_state()
    check('Match ON preserves the manual count', getattr(P.items[pid], dim) == manual)
    for visible in (False, True):
        P.items[wall_id].visible = visible
        P.rev += 1
        with ov():
            m('blender.session').save_project(root, P)
            live.update(bpy.context, root)
            root, P = project_state()
            d = live.patch_previews(root, P)[pid][1]
            check('Wall eye updates the sheet and patch ' + str(visible),
                  (dim in d.fixed) == visible and getattr(hm, field) == (n - 1 if visible else manual)
                  and d.counts[0 if dim == 'rows' else 1] == getattr(hm, field))

    # Move both ends of the far curve. The shared curve itself is untouched; the wall must supply a fresh grid.
    far = P.items[c5.id]
    for anchor in (far.anchors[0], far.anchors[-1]):
        anchor.pos.x += 0.03 * sc
    far.dirty = True
    CM.rebuild_dirty(P)
    with ov():
        m('blender.session').save_project(root, P)
        live.update(bpy.context, root)
    yield from redraw()
    root, P = project_state()
    n, after = check_live(root, P)
    check('far curve edit refreshed the wall grid', after is not before and
          (len(after.pos) != len(before.pos) or any(p.distanceTo(q) > 1e-8 * sc for p, q in zip(after.pos, before.pos))))

    # Use one view of the seam for both screenshots, so row alignment is directly comparable.
    space = view3d()[0].spaces.active
    space.shading.type = 'SOLID'
    space.overlay.show_overlays = True
    space.overlay.show_wireframes = True
    centre = V3(x1, (y0 + y1) * 0.5, z0 + bulge_z)
    frame_front(root, centre, sc * 0.85)
    yield from redraw()
    shot('patch_match_live')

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

    mid = next(i for i in P.conv['entries'] if P.items[i].parent == gid)
    mesh = P.items[mid]
    check('Convert includes wall and patch', mesh.srcSurfs == [wall_id] and mesh.srcPatches == [pid])
    probe = M.MeshItem(id=-1, type='mesh', name='probe', parent=gid, srcSurfs=list(mesh.srcSurfs),
                       srcCrowns=list(mesh.srcCrowns), srcPatches=list(mesh.srcPatches))
    dbg = {'mergeOpts': {}, 'mergeWhy': {}}
    CV.buildConvMesh(P, probe, RW.buildRowTables(P).T, dbg)
    joined, total = dbg['patchJoin']['sides'][pid][i]
    log(f'STAT convert side {i}: joined {joined} / total {total}')
    check('every live boundary vertex joined in Convert', [joined, total] == [n, n])
    check('operator mesh has the probed topology', len(mesh.data.pos) == len(probe.data.pos) and mesh.data.faces == probe.data.faces)

    # The pending mesh must follow Match edits even when none of its source walls changed.
    original_faces = mesh.data.faces
    for match in (False, True):
        m('core.patches').setPatchProp(P, P.items[pid], 'match', match)
        with ov():
            m('blender.session').save_project(root, P)
            live.update(bpy.context, root)
        root, P = project_state()
        check('Pending conversion follows Match ' + str(match), (P.items[mid].data.faces == original_faces) == match)

    with ov():
        r_conf = bpy.ops.hairmesh.confirm_conversion()
    yield from redraw()
    root, P = project_state()
    check('Confirm keeps the converted mesh', r_conf == {'FINISHED'} and P.conv is None and not P.items[mid].pending)
    with ov():
        if m('core.conversion').viewOf(P) != 'baked':
            bpy.ops.hairmesh.conversion_view(mode='BAKED')
    yield from redraw()
    root, P = project_state()
    mob = meshes_mod.mesh_objects(root, clean=False).get(mid)
    check('converted mesh visible in Baked view', m('core.conversion').viewOf(P) == 'baked' and mob is not None and mob.visible_get())
    frame_front(root, centre, sc * 0.85)
    yield from redraw()
    shot('patch_match_baked')

    # A second project isolates a pair of connected locks with a genuine live trunk gap.
    with ov():
        result = bpy.ops.hairmesh.new_project(name='Patch trunk', use_head=False)
    if not check('New trunk project', result == {'FINISHED'}, result):
        return
    root, P = project_state()
    grp = G.createGroup(P, None, 'Patch trunk')
    for key, val in [('step', 0.13), ('mergeDist', 0.03), ('mergeTrunks', True)]:
        G.setGroupConv(P, grp, key, val)
    start, lo, hi, tip = [edit.newAnchor(P, V3(1, y, 0)) for y in (0, 0.2, 0.8, 1)]
    walls = []
    for sign in (-1, 1):
        outer = edit.makeCurve(P, grp.id)
        outer.anchors = [edit.newAnchor(P, V3(1 + sign * 0.23, y, 0)) for y in (0, 1)]
        inner = edit.makeCurve(P, grp.id)
        inner.anchors = [start, lo, edit.newAnchor(P, V3(1 + sign * 0.0175, 0.5, 0)), hi, tip]
        walls.append(edit.addItem(P, 'surface', grp.id, {
            'a': outer.id, 'b': inner.id, 'dirty': True, 'p': {'segs': 4, 'bulge': 0},
        }))
    a, b = [edit.newAnchor(P, V3(1, y, 0.35)) for y in (1, 0)]
    cs = [P.items[walls[0].b]]
    for u, v in [(tip, a), (a, b), (b, start)]:
        c = edit.makeCurve(P, grp.id)
        c.anchors = [u, v]
        cs.append(c)
    CM.rebuild_dirty(P)
    pt, msg = m('core.patches').makePatch(P, cs, rows=4, cols=4)
    if not check('Trunk patch created', pt is not None, msg):
        return
    with ov():
        sel_mod.commit(bpy.context, root, P, Selection([pt.id], []),
                       after_save=lambda: ops_groups.sync_collections(bpy.context, root, P))
    yield from redraw()
    root, P = project_state()
    coords = m('blender.coords')
    wid = walls[0].id
    for enabled in (True, False, True):
        G.setGroupConv(P, P.items[grp.id], 'mergeTrunks', enabled)
        with ov():
            m('blender.session').save_project(root, P)
            live.update(bpy.context, root)
        root, P = project_state()
        raw = live.grids(root, P)[0][wid]
        d = live.patch_previews(root, P)[pt.id][1]
        edge = [d.pos[v] for (side, k), v in sorted(d.bmap.items()) if side == 0]
        wall = live.live_objects(root)[grp.id].data
        picked = m('blender.pick').wall_meshes(root, P)[wid]
        indices = list(range(4, len(raw.pos), 5))
        delta = max(p.distanceTo(raw.pos[j]) for p, j in zip(edge, indices))
        check('Trunk movement matches setting ' + str(enabled), (delta > 0.01) == enabled, delta)
        check('Displayed wall, picking and patch share the trunk edge ' + str(enabled),
              len(edge) == len(indices) and all(p.distanceTo(picked.pos[j]) < 1e-8 and
                  (Vector(coords.to_blender(p)) - wall.vertices[j].co).length < 1e-6
                  for p, j in zip(edge, indices)))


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
