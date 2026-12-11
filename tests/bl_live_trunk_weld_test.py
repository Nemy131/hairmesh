# SPDX-License-Identifier: GPL-3.0-or-later
# Blender 5.3.0 live test of Merge Shared Trunks, including the conversion property setters.
#   powershell -ExecutionPolicy Bypass -File tests/run_live.ps1 -Test tests/bl_live_trunk_weld_test.py -Log <log>
# HM_SRC is the add-on folder (default: ../hairmesh). HM_EXAMPLE is the Wolfcut project.
# HM_SHOTS is an optional screenshot folder.
# Wolfcut close-ups cover up to three groups with the largest live weld displacement.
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
from mathutils import Quaternion, Vector

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.environ.get('HM_SRC') or os.path.join(os.path.dirname(HERE), 'hairmesh')
EXAMPLE = os.environ.get('HM_EXAMPLE') or r'D:\work\아무거나\ZN\Stylized HairMesh Creator HTML V1.0.2\Examples\ExampleProject-Wolfcut.hairmesh'
SHOTS = os.environ.get('HM_SHOTS')
REPO_MOD = 'trunk_weld_test'
OUR = f'bl_ext.{REPO_MOD}.hairmesh'
STEP = 0.13
MERGE_DIST = 0.03
SMALL_DIST = 0.001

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
    area = max((a for a in win.screen.areas if a.type == 'VIEW_3D'), key=lambda a: a.width * a.height)
    return area, next(r for r in area.regions if r.type == 'WINDOW')


def ov():
    area, region = view3d()
    return bpy.context.temp_override(window=win, area=area, region=region)


def m(name):
    return importlib.import_module(f'{OUR}.{name}')


def setup():
    global TMP
    cube = bpy.context.scene.objects.get('Cube')
    if cube is not None:
        bpy.data.objects.remove(cube, do_unlink=True)
    TMP = tempfile.mkdtemp(prefix='trunk_weld_')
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
    return root, session.get_project(root)


def make_wedge(P):
    edit = m('core.edit')
    groups = m('core.groups')
    V3 = m('core.vec3').V3
    group = groups.createGroup(P, None, 'Trunk weld')
    groups.setGroupConv(P, group, 'step', STEP)
    groups.setGroupConv(P, group, 'mergeTrunks', False)
    # Shared consecutive pairs at the ends give both locks a welded run around the wedge.
    root, start, end, tip = [edit.newAnchor(P, V3(1, y, 0)) for y in (0, 0.2, 0.8, 1)]
    walls = []
    for side in (-1, 1):
        outer = edit.makeCurve(P, group.id)
        outer.anchors = [edit.newAnchor(P, V3(1 + side * 0.23, y, 0)) for y in (0, 1)]
        inner = edit.makeCurve(P, group.id)
        inner.anchors = [root, start, edit.newAnchor(P, V3(1 + side * 0.0175, 0.5, 0)), end, tip]
        walls.append(edit.addItem(P, 'surface', group.id, {
            'a': outer.id, 'b': inner.id, 'dirty': True, 'p': {'segs': 4, 'bulge': 0},
        }))
    return group.id, [w.id for w in walls]


def frame_gap():
    area, _r = view3d()
    space = area.spaces.active
    space.region_3d.view_rotation = Quaternion((1, 0, 0), math.pi / 2)
    space.region_3d.view_location = (1, 0, 0.5)
    space.region_3d.view_distance = 0.8
    space.region_3d.view_perspective = 'ORTHO'
    space.overlay.show_overlays = False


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


def wait_settings():
    pending = m('blender.deferred').pending
    until = time.monotonic() + 5
    while pending() and time.monotonic() < until:
        yield
    if pending():
        raise RuntimeError('The conversion setting did not commit')
    yield from redraw()


def edge_counts(faces):
    counts = {}
    for f in faces:
        for i, v in enumerate(f):
            edge = tuple(sorted((v, f[i - 1])))
            counts[edge] = counts.get(edge, 0) + 1
    return counts


def mesh_state(root, gid):
    live = m('blender.live')
    me = live.live_objects(root)[gid].data
    attr = me.attributes.get(live.FACE_ATTR)
    return (me[live.SHOWN_KEY], [tuple(v.co) for v in me.vertices], [tuple(f.vertices) for f in me.polygons],
            [x.value for x in attr.data] if attr is not None else [])


def middle_gap(state, walls, center):
    _key, pos, faces, owners = state
    sides = []
    for wid in walls:
        edges = edge_counts(f for f, owner in zip(faces, owners) if owner == wid)
        boundary = {i for edge, n in edges.items() if n == 1 for i in edge}
        sides.append([pos[i] for i in sorted(boundary) if abs(pos[i][0] - center) < 0.03 and 0.3 < pos[i][2] < 0.7])
    if not all(sides):
        return math.inf
    return max(min(math.dist(a, b) for b in sides[1]) for a in sides[0])


def wolfcut_gap(P, walls, grids):
    CV = m('core.convert')
    SF = m('core.surfaces')
    convOf = m('core.rowbase').convOf
    tol = CV.liveTrunkTol(P, dict(convOf(P, walls[0]), mergeTrunks=True))
    locks = CV.lockGroups(P, walls)
    conn, _ = CV._trunkRuns([CV._lockCurves(P, lock) for lock in locks])
    seam_tol = 1e-6 * max(1, P.S.scale or 1)
    boundaries = []
    for lock in locks:
        info = SF.WeldInfo()
        mesh = SF.mergeWeld([grids[w.id] for w in lock], seam_tol, info)
        open_verts = {i for edge, n in edge_counts(mesh.faces).items() if n == 1 for i in edge}
        boundaries.append([(w.id, i) for j, w in enumerate(lock) for i, v in info.vmap[j].items() if v in open_verts])

    def point(k):
        return grids[k[0]].pos[k[1]]

    best = 1e-5 ** 2
    gap = None
    for li, boundary in enumerate(boundaries):
        others = [v for lj in conn[li] for v in boundaries[lj]]
        if not others:
            continue
        for u in boundary:
            p = point(u)
            d2, v = min((p.distanceToSquared(point(v)), v) for v in others)
            if best < d2 < tol ** 2:
                best, gap = d2, (u, v, others)
    return gap


def frame_wolfcut_gap(ob, positions, i, j, faces):
    world = ob.matrix_world
    p, q = (world @ Vector(positions[k]) for k in (i, j))
    edge = next(k for face in faces if i in face for k in face if k != i and positions[k] != positions[i])
    tangent = world @ Vector(positions[edge]) - p
    direction = (q - p).cross(tangent)
    area, _r = view3d()
    space = area.spaces.active
    if direction.length_squared > 0:
        space.region_3d.view_rotation = direction.to_track_quat('Z', 'Y')
    space.region_3d.view_location = (p + q) / 2
    space.region_3d.view_distance = (q - p).length * 12
    space.region_3d.view_perspective = 'ORTHO'
    space.overlay.show_overlays = False
    for other in bpy.context.view_layer.objects:
        if other.type == 'MESH' and other != ob:
            other.hide_set(True)


def max_face_turn(off, on, h):
    V3 = m('core.vec3').V3
    face_normal = m('core.geom').faceNormal
    before, after = [[V3(*p) for p in state[1]] for state in (off, on)]
    maximum = 0
    for face in off[2]:
        a = face_normal(before, face)
        if a.length() <= 2e-6 * h * h:
            continue
        b = face_normal(after, face)
        turn = math.degrees(math.atan2(a.clone().cross(b).length(), a.dot(b)))
        maximum = max(maximum, turn)
    return maximum


def wolfcut_checks():
    if not os.path.isfile(EXAMPLE):
        log('SKIP Wolfcut example missing', EXAMPLE)
        return
    with ov():
        result = bpy.ops.hairmesh.import_project(filepath=EXAMPLE)
    if not check('Imported Wolfcut', result == {'FINISHED'}, result):
        return
    yield from redraw()
    root, P = project_state()
    group = next((g for g in P.groups() if g.name == 'Sideburns_01'), None)
    if not check('Found Wolfcut Sideburns_01', group is not None):
        return
    gid = group.id
    hm = bpy.context.scene.hairmesh
    select = m('blender.select')
    Selection = m('core.selection').Selection
    live = m('blender.live')
    with ov():
        select.store(hm, Selection([gid], []))
        wm.hairmesh_conv.group_merge_trunks = False
    yield from wait_settings()

    root, P = project_state()
    grids, _changed = live.grids(root, P)
    walls = [w for w in P.surfaces() if w.parent == gid and live.own(P, w) and grids.get(w.id) is not None]
    gap = wolfcut_gap(P, walls, grids) if walls else None
    if not check('Found an open Wolfcut boundary in the grids', gap is not None):
        return
    u, v, others = gap
    offsets = {}
    total = 0
    for w in walls:
        offsets[w.id] = total
        total += len(grids[w.id].pos)
    i, j = [offsets[wid] + index for wid, index in (u, v)]
    targets = [offsets[wid] + index for wid, index in others]

    def gap_size(positions):
        return min(math.dist(positions[i], positions[k]) for k in targets)

    off = mesh_state(root, gid)
    if SHOTS:
        frame_wolfcut_gap(live.live_objects(root)[gid], off[1], i, j, off[2])
        yield from redraw()
        shot('wolfcut_off')

    with ov():
        wm.hairmesh_conv.group_merge_trunks = True
    yield from wait_settings()
    on = mesh_state(root, gid)
    if not check('Wolfcut keeps the live vertex count, faces and owners',
                 len(on[1]) == len(off[1]) and on[2:] == off[2:]):
        return
    gap_off, gap_on = gap_size(off[1]), gap_size(on[1])
    CP = m('core.rowbase').convOf(P, walls[0])
    h = m('core.convert').levelH_of(P, CP)
    turn = max_face_turn(off, on, h)
    distance = max((math.dist(p, q) for p, q in zip(off[1], on[1])), default=0)
    check('Wolfcut live weld limits face normal turn', turn <= 25 + 1e-6 and on[0] != off[0],
          f'max turn {turn:.6g} deg, max displacement {distance:.6g}, gap {gap_off:.6g} -> {gap_on:.6g}')
    shot('wolfcut_on')
    yield from wolfcut_move_checks(root, P)


def frame_wolfcut_displacement(ob, P, before, after, index, h):
    coords = m('blender.coords')
    world = ob.matrix_world
    p, q = (world @ Vector(co) for co in (before, after))
    midpoint = (p + q) / 2
    outward = midpoint - world @ Vector(coords.to_blender(P.S.center))
    normal_matrix = world.to_3x3().inverted().transposed()
    normals = [(normal_matrix @ f.normal).normalized() for f in ob.data.polygons if index in f.vertices]
    direction = sum(normals, Vector((0, 0, 0)))
    if direction.length_squared == 0:
        direction = normals[0] if normals else outward
    if direction.dot(outward) < 0:
        direction.negate()

    ob.hide_set(False)
    area, _r = view3d()
    space = area.spaces.active
    view = space.region_3d
    if direction.length_squared > 0:
        view.view_rotation = direction.to_track_quat('Z', 'Y')
    view.view_location = midpoint
    view.view_distance = max(12 * (q - p).length, 3 * h * coords.root_scale(ob))
    view.view_perspective = 'ORTHO'
    space.overlay.show_overlays = False


def wolfcut_move_checks(root, P):
    CV = m('core.convert')
    convOf = m('core.rowbase').convOf
    live = m('blender.live')
    select = m('blender.select')
    Selection = m('core.selection').Selection
    grids, _changed = live.grids(root, P)
    objects = live.live_objects(root)
    by_group = {}
    for wall in P.surfaces():
        if wall.parent in objects and grids.get(wall.id) is not None and live.own(P, wall):
            by_group.setdefault(wall.parent, []).append(wall)
    candidates = []
    for group in P.groups():
        walls = by_group.get(group.id, ())
        if not walls:
            continue
        CP = dict(convOf(P, walls[0]), mergeTrunks=True)
        welded = CV.liveTrunkWeld(P, walls, grids, CP)
        distance = max((p.distanceTo(q) for wid, ps in welded.items() for p, q in zip(grids[wid].pos, ps)), default=0)
        if distance > 1e-5:
            candidates.append((distance, group.id, group.name, CV.levelH_of(P, CP)))
    if not candidates:
        log('No moved Wolfcut vertices for close-ups')

    for _, gid, name, h in sorted(candidates, key=lambda entry: -entry[0])[:3]:
        with ov():
            select.store(bpy.context.scene.hairmesh, Selection([gid], []))
            wm.hairmesh_conv.group_merge_trunks = False
        yield from wait_settings()
        off = mesh_state(root, gid)
        with ov():
            wm.hairmesh_conv.group_merge_trunks = True
        yield from wait_settings()
        on = mesh_state(root, gid)

        if not check(f'Wolfcut {name} keeps the live vertex count, faces and owners',
                     len(on[1]) == len(off[1]) and on[2:] == off[2:] and len(on[2]) == len(on[3])):
            continue
        distances = [math.dist(p, q) for p, q in zip(off[1], on[1])]
        index, distance = max(enumerate(distances), key=lambda item: item[1], default=(0, 0))
        moved = sum(d > 1e-5 for d in distances)
        turn = max_face_turn(off, on, h)
        check(f'Wolfcut {name} limits face normal turn', turn <= 25 + 1e-6 and on[0] != off[0] and moved > 0,
              f'{moved} moved vertices, max displacement {distance:.6g}, max turn {turn:.6g} deg')
        if not SHOTS or moved == 0:
            continue

        ob = live.live_objects(root)[gid]
        frame_wolfcut_displacement(ob, P, off[1][index], on[1][index], index, h)
        prefix = 'wolfcut_' + name.replace(' ', '_')
        try:
            with ov():
                wm.hairmesh_conv.group_merge_trunks = False
            yield from wait_settings()
            shot(prefix + '_off')
        finally:
            with ov():
                wm.hairmesh_conv.group_merge_trunks = True
        yield from wait_settings()
        shot(prefix + '_on')


def gen_main():
    if not check('Add-on enabled', setup()):
        return
    yield from wait(5)
    _area, region = view3d()
    for _ in range(2):
        x, y = region.x + region.width // 2, region.y + region.height // 2
        win.event_simulate(type='ESC', value='PRESS', x=x, y=y)
        win.event_simulate(type='ESC', value='RELEASE', x=x, y=y)
        yield from wait(5)
    with ov():
        result = bpy.ops.hairmesh.new_project(name='Trunk weld', use_head=False)
    if not check('Created the project', result == {'FINISHED'}, result):
        return
    live = m('blender.live')
    session = m('blender.session')
    select = m('blender.select')
    Selection = m('core.selection').Selection
    root, P = project_state()
    gid, walls = make_wedge(P)
    hm = bpy.context.scene.hairmesh
    hm.subtool = 'SELECT'
    conv = wm.hairmesh_conv
    with ov():
        hm.live_preview = True
        session.save_project(root, P)
        m('blender.ops_groups').sync_collections(bpy.context, root, P)
        select.store(hm, Selection([gid], []))
        live.update(bpy.context, root)
        conv.conv_merge_dist = MERGE_DIST
    frame_gap()
    yield from wait_settings()

    off = mesh_state(root, gid)
    grids, _changed = live.grids(root, session.get_project(root))
    coords = m('blender.coords')
    expected_pos = [tuple(Vector(coords.to_blender(p))) for wid in walls for p in grids[wid].pos]
    expected_owners = [wid for wid in walls for _ in grids[wid].faces]
    gap_off = middle_gap(off, walls, 1)
    check('OFF shows the original grids and a gap', off[1] == expected_pos and 0.01 < gap_off < 0.042, gap_off)
    shot('trunk_off')

    with ov():
        conv.group_merge_trunks = True
    yield from wait_settings()
    on = mesh_state(root, gid)
    gap_on = middle_gap(on, walls, 1)
    check('Group setting closes the middle gap', gap_on < 1e-5 and on[0].startswith(off[0] + '|trunks '), gap_on)
    check('Welding preserves faces and owners', len(on[1]) == len(off[1]) and on[2] == off[2]
          and len(on[2]) == len(on[3]) == len(expected_owners) and on[3] == off[3] == expected_owners)
    shot('trunk_on')

    with ov():
        conv.conv_merge_dist = SMALL_DIST
    yield from wait_settings()
    small = mesh_state(root, gid)
    gap_small = middle_gap(small, walls, 1)
    check('Smaller distance changes the shown key and restores the gap', small[0] != on[0]
          and small[0].startswith(off[0] + '|trunks ') and abs(gap_small - gap_off) < 1e-5, gap_small)

    with ov():
        conv.group_merge_trunks = False
    yield from wait_settings()
    check('Switching OFF restores the original mesh and key', mesh_state(root, gid) == off)

    with ov():
        conv.conv_merge_dist = MERGE_DIST
        conv.conv_merge_trunks = True
    yield from wait_settings()
    check('Conversion tab also closes the gap', middle_gap(mesh_state(root, gid), walls, 1) < 1e-5)

    with ov():
        del live.live_objects(root)[gid].data[live.SHOWN_KEY]
        t0 = time.perf_counter()
        live.update(bpy.context, root)
        log('live.update refill', f'{(time.perf_counter() - t0) * 1000:.2f} ms')
        result = bpy.ops.hairmesh.convert()
    yield from redraw()
    root, P = project_state()
    converted = [x.data for x in m('core.conversion').meshes(P) if x.parent == gid and x.data is not None]
    middle_edges = [n for d in converted for edge, n in edge_counts(d.faces).items()
                    if all(abs(d.pos[i].x - 1) < 0.03 and 0.3 < d.pos[i].y < 0.7 for i in edge)]
    check('Convert stitches the middle edges', result == {'FINISHED'} and 2 in middle_edges and 1 not in middle_edges,
          f'{len(converted)} meshes, {middle_edges}')

    with ov():
        bpy.ops.hairmesh.cancel_conversion()
        select.store(hm, Selection([gid], []))
        hm.group_sym_on = True
    yield from redraw()
    root, P = project_state()
    mirrored = mesh_state(root, gid)
    gap_mirror = middle_gap(mirrored, walls, 2 * P.S.center.x - 1)
    check('Symmetry keeps both gaps closed', len(mirrored[1]) == 2 * len(on[1])
          and middle_gap(mirrored, walls, 1) < 1e-5 and gap_mirror < 1e-5, gap_mirror)

    # The welded wedge can move vertices into the mirror distance, but the original grid fixes the seam mask.
    with ov():
        P.S.center.x = 1
        session.save_project(root, P)
        hm.group_sym_weld = True
        hm.group_sym_weld_dist = 0.01
        conv.group_merge_trunks = False
        live.update(bpy.context, root)
    yield from wait_settings()
    seam_off = mesh_state(root, gid)
    with ov():
        conv.group_merge_trunks = True
    yield from wait_settings()
    seam_on = mesh_state(root, gid)
    check('Weld Seam keeps the mirror topology when trunk welding changes positions',
          len(seam_on[1]) == len(seam_off[1]) < len(mirrored[1]) and seam_on[2:] == seam_off[2:]
          and seam_on[1] != seam_off[1] and seam_on[0] != seam_off[0],
          f'{len(seam_off[1])} -> {len(seam_on[1])} vertices')
    yield from wolfcut_checks()


def gen_all():
    try:
        yield from gen_main()
    except Exception:
        check('No test exception', False, traceback.format_exc().replace('\n', ' / '))
    check('No unhandled exceptions', not ERRORS, ' || '.join(e[-400:] for e in ERRORS))
    yield


G_ = gen_all()


def finish():
    failed = [n for ok, n in RESULTS if not ok]
    if not RESULTS:
        failed = ['no checks ran']
    print(f'[LIVE] SUMMARY 통과 {len(RESULTS) - len(failed)} / 실패 {len(failed)}', flush=True)
    for n in failed:
        log('  failed:', n)
    if TMP and os.path.isdir(TMP):
        shutil.rmtree(TMP, ignore_errors=True)
    sys.stdout.flush()
    sys.stderr.flush()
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
        check('No timer exception', False, traceback.format_exc().replace('\n', ' / '))
        finish()
    finally:
        BUSY[0] = False
    return None


bpy.app.timers.register(tick, first_interval=1.0, persistent=True)
