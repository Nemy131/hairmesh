# SPDX-License-Identifier: GPL-3.0-or-later
# Live trunk weld geometry and Convert parity, using Blender's bundled Python without bpy.
from bisect import bisect_left, bisect_right
from copy import deepcopy
import hashlib
import json
import math
import os
from pathlib import Path
import sys
import time

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from hairmesh.core import convert as CV, curves, edit, effects, groups, hairmesh_io as IO, rows, scene as SC, surfaces as SF  # noqa: E402
from hairmesh.core.geom import faceNormal  # noqa: E402
from hairmesh.core.model import MeshData  # noqa: E402
from hairmesh.core.rowbase import convOf  # noqa: E402
from hairmesh.core.vec3 import V3  # noqa: E402

EXAMPLE = os.environ.get('HM_EXAMPLE') or r'D:\work\아무거나\ZN\Stylized HairMesh Creator HTML V1.0.2\Examples\ExampleProject-Wolfcut.hairmesh'
CONVERT_BASELINE = Path(__file__).with_name('data') / 'trunk_convert_baseline.json'
STEP = 0.13
MERGE_DIST = 0.03
SMALL_DIST = 0.001
GAP_EPS = 1e-5
RESULTS = []
# Wolfcut group id: (moved vertices, remaining open boundary vertices within snap distance).
WOLFCUT_LIVE = {
    586: (0, 0), 603: (0, 0), 892: (0, 0), 1069: (0, 0), 1275: (0, 0), 3878: (0, 0),
    4192: (0, 0), 4193: (0, 11), 10424: (0, 0), 22363: (0, 0), 23549: (0, 2),
    63160: (1, 0), 75944: (0, 0), 75945: (0, 0), 95490: (0, 0),
    141382: (0, 0), 155219: (0, 2), 240519: (0, 0),
}


def check(name, ok, detail=''):
    RESULTS.append((bool(ok), name))
    print('PASS' if ok else 'FAIL', name, '|', detail, flush=True)


def make_wedge():
    P = edit.new_project()
    group = groups.createGroup(P, None, 'Trunk weld')
    groups.setGroupConv(P, group, 'step', STEP)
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
    return P, group, walls


def rebuild_tables(P):
    curves.rebuild_dirty(P)
    return rows.buildRowTables(P).T


def live_grid(P, wall, T):
    d = SF.surfaceData(P, wall, T)
    if d is not None and SF.hasTwin(wall):
        twin = SF.surfaceData(P, SF.twinWall(wall), T)
        if twin is not None:
            d = SF.concatMeshes([d, twin])
    return d


def edge_counts(faces):
    counts = {}
    for f in faces:
        for i, v in enumerate(f):
            edge = tuple(sorted((v, f[i - 1])))
            counts[edge] = counts.get(edge, 0) + 1
    return counts


def boundary_indices(d):
    boundary = {v for edge, n in edge_counts(d.faces).items() if n == 1 for v in edge}
    return sorted(boundary)


def middle_boundary(d):
    return [i for i in boundary_indices(d) if 0.3 < d.pos[i].y < 0.7 and abs(d.pos[i].x - 1) < 0.03]


def max_face_turn(d, positions, h):
    maximum = 0
    for face in d.faces:
        before = faceNormal(d.pos, face)
        if before.length() <= 2e-6 * h * h:
            continue
        after = faceNormal(positions, face)
        turn = math.degrees(math.atan2(before.clone().cross(after).length(), before.dot(after)))
        maximum = max(maximum, turn)
    return maximum


def wedge_checks():
    P, group, walls = make_wedge()
    a, b = [w.id for w in walls]
    CP = dict(convOf(P, walls[0]), mergeTrunks=True, mergeDist=MERGE_DIST)
    T = rebuild_tables(P)
    datas = {w.id: live_grid(P, w, T) for w in walls}
    before = {wid: [p.toArray() for p in d.pos] for wid, d in datas.items()}
    faces = {wid: [f.copy() for f in d.faces] for wid, d in datas.items()}
    middle_a, middle_b = [middle_boundary(datas[wid]) for wid in (a, b)]

    def middle_gap(welded):
        pa, pb = [welded.get(wid, datas[wid].pos) for wid in (a, b)]
        return max(min(pa[i].distanceTo(pb[j]) for j in middle_b) for i in middle_a)

    welded = CV.liveTrunkWeld(P, walls, datas, CP)
    gap_before, gap_after = middle_gap({}), middle_gap(welded)
    check('Middle boundaries meet', 0 < gap_before < CV.liveTrunkTol(P, CP) and gap_after < 1e-9,
          f'{gap_before:.6g} -> {gap_after:.6g}, {len(middle_a)} vertices')
    small = CV.liveTrunkWeld(P, walls, datas, dict(CP, mergeDist=SMALL_DIST))
    check('Small distance keeps the middle gap', middle_gap(small) == gap_before)

    tips = [c.anchors[-1].pos for c in P.curves()]
    tip_verts = [(wid, i) for wid, d in datas.items() for i, p in enumerate(d.pos)
                 if any(p.distanceTo(tip) < STEP for tip in tips)]
    check('Tip vertices stay put', bool(tip_verts) and all(
        welded.get(wid, datas[wid].pos)[i].toArray() == before[wid][i] for wid, i in tip_verts), len(tip_verts))

    close = [edit.makeCurve(P, group.id) for _ in range(2)]
    for c, x in zip(close, (1, 1.23)):
        c.anchors = [edit.newAnchor(P, V3(x, y, 0.01)) for y in (0, 1)]
    third = edit.addItem(P, 'surface', group.id, {
        'a': close[0].id, 'b': close[1].id, 'dirty': True, 'p': {'segs': 4, 'bulge': 0},
    })
    T = rebuild_tables(P)
    third_grid = live_grid(P, third, T)
    combined = CV.liveTrunkWeld(P, [*walls, third], {**datas, third.id: third_grid}, CP)
    near = min(p.distanceTo(datas[a].pos[i]) for p in third_grid.pos for i in middle_a)
    check('Nearby unconnected lock stays put', near < CV.liveTrunkTol(P, CP) and third.id not in combined,
          f'nearest={near:.6g}')

    check('Returned walls keep their vertex counts', bool(welded) and all(
        len(ps) == len(before[wid]) for wid, ps in welded.items()))
    check('Input grids stay intact', all([p.toArray() for p in d.pos] == before[wid] and d.faces == faces[wid]
                                        for wid, d in datas.items()))
    check('Disabled weld returns no changes', CV.liveTrunkWeld(P, walls, datas, dict(CP, mergeTrunks=False)) == {})
    check('Missing and empty grids are skipped', all(
        CV.liveTrunkWeld(P, walls, grids, CP) == {} for grids in ({a: datas[a]}, {a: datas[a], b: None})))


def coincident_checks():
    P, _, walls = make_wedge()
    a, b = walls
    # Sharing one curve item makes one lock. Separate curves with the same anchors give two coincident boundaries.
    P.items[b.b].anchors = P.items[a.b].anchors.copy()
    CP = dict(convOf(P, a), mergeTrunks=True, mergeDist=STEP)
    tol = CV.liveTrunkTol(P, CP)
    T = rebuild_tables(P)
    datas = {w.id: live_grid(P, w, T) for w in walls}
    pa, pb = [datas[w.id].pos for w in walls]
    ia, ib = [middle_boundary(datas[w.id]) for w in walls]
    check('Coincident fixture has two locks and a nearby row', len(CV.lockGroups(P, walls)) == 2 and bool(ia and ib)
          and all(any(pa[i].distanceTo(pb[j]) < GAP_EPS for j in ib) for i in ia)
          and any(GAP_EPS < pa[i].distanceTo(pb[j]) < tol for i in ia for j in ib))
    welded = CV.liveTrunkWeld(P, walls, datas, CP)
    check('Coincident rows stay put near another row', all(
        welded.get(w.id, datas[w.id].pos)[i].toArray() == datas[w.id].pos[i].toArray()
        for w, indices in zip(walls, (ia, ib)) for i in indices), f'{len(ia) + len(ib)} vertices')


def protected_and_missing_settings_checks():
    P, group, walls = make_wedge()
    T = rebuild_tables(P)
    datas = {w.id: live_grid(P, w, T) for w in walls}
    P.S.center.x = 1
    P.settings.mergeTrunks = True
    P.settings.mergeDist = MERGE_DIST
    group.conv = {'density': P.S.headH / STEP}
    before = deepcopy(group.conv)
    CP = effects.liveMergeConv(P, walls[0])
    tol = CV.liveTrunkTol(P, CP)
    welded = CV.liveTrunkWeld(P, walls, datas, CP)
    acts = effects.liveMergeActs(P, group)
    check('Live trunk settings leave missing group values unstored',
          acts and group.conv == before and tol == MERGE_DIST * 1.4 and math.isclose(CV.levelH_of(P, CP), STEP))

    sym = {'axis': 'x', 'weld': True, 'weldDist': 0.02}
    dist = CV.seamWeldDist(P, sym)
    keeps = [(wid, i) for wid, d in datas.items() for i, near in enumerate(CV.seamNear(P, d.pos, 'x', dist)) if near]
    protected = CV.liveTrunkWeld(P, walls, datas, CP, keep=lambda p: abs(p.x - P.S.center.x) < dist)
    check('Weld Seam protects vertices on both sides of the plane',
          any(welded.get(wid, datas[wid].pos)[i].distanceTo(datas[wid].pos[i]) > GAP_EPS for wid, i in keeps)
          and all(protected.get(wid, datas[wid].pos)[i].toArray() == datas[wid].pos[i].toArray() for wid, i in keeps),
          f'{len(keeps)} protected vertices')

    a = walls[0].id
    d = datas[a]
    bad = MeshData(pos=[V3(math.nan, 0.4, 0), V3(1, 0.4, 0), V3(1, 0.5, 0)], faces=[[0, 1, 2]])
    with_nan = CV.liveTrunkWeld(P, walls, {**datas, a: SF.concatMeshes([d, bad])}, CP)
    check('A non-finite face leaves other welds intact', bool(welded) and a in with_nan and all(
        wid in with_nan and [p.toArray() for p in with_nan[wid][:len(ps)]] == [p.toArray() for p in ps]
        for wid, ps in welded.items()) and math.isnan(with_nan[a][len(d.pos)].x))


def staggered_strip_checks():
    P, _, walls = make_wedge()
    rebuild_tables(P)
    CP = dict(convOf(P, walls[0]), mergeTrunks=True, mergeDist=MERGE_DIST)
    a, b = [w.id for w in walls]

    def strip(x0, x1, ys):
        return MeshData(pos=[V3(x, y, 0) for y in ys for x in (x0, x1)],
                        faces=[[i, i + 1, i + 3, i + 2] for i in range(0, 2 * (len(ys) - 1), 2)])

    # Half-row staggering puts all opposite vertices outside snapTol, but the edge interiors are in reach.
    datas = {a: strip(0.77, 0.99, (0.3, 0.4, 0.5, 0.6)), b: strip(1.01, 1.23, (0.35, 0.45, 0.55, 0.65))}
    welded = CV.liveTrunkWeld(P, walls, datas, CP)
    pa, pb = [welded.get(wid, datas[wid].pos) for wid in (a, b)]
    check('Staggered edges project to the shared boundary without overlap',
          all(math.isclose(pa[i].x, 1.01, abs_tol=1e-9) for i in (3, 5, 7))
          and max(p.x for p in pa) <= min(p.x for p in pb) + 1e-9)
    check('Accepted edge targets freeze their endpoints', all(
        p.toArray() == q.toArray() for p, q in zip(pb, datas[b].pos)))

    # Leave one B row free to project after A's first move has tilted its target edge.
    datas[b] = strip(1.01, 1.23, (0.315, 0.35, 0.45, 0.55, 0.65))
    welded = CV.liveTrunkWeld(P, walls, datas, CP, keep=lambda p: p.y == 0.3)
    pa, pb = [welded.get(wid, datas[wid].pos) for wid in (a, b)]
    p, q = pa[1], pa[3]
    tangent = q.clone().sub(p)
    t = datas[b].pos[0].clone().sub(p).dot(tangent) / tangent.lengthSq()
    current_target = p.clone().addScaledVector(tangent, t)
    check('Later projections use the moved target edge', 0 < t < 1 and q.x > datas[a].pos[3].x
          and pb[0].distanceTo(current_target) < 1e-9 and pb[0].x > datas[a].pos[1].x,
          f'target {current_target.toArray()}, got {pb[0].toArray()}')


def distortion_checks():
    P, _, walls = make_wedge()
    rebuild_tables(P)
    CP = dict(convOf(P, walls[0]), mergeTrunks=True, mergeDist=MERGE_DIST)
    a, b = [w.id for w in walls]
    # Parallel thin faces inside the welded run. The facing corners can pair or project onto the other edge.
    datas = {
        a: MeshData(pos=[V3(1, 0.49, 0), V3(0.99, 0.49, 0), V3(1, 0.505, 0)], faces=[[0, 1, 2]]),
        b: MeshData(pos=[V3(1, 0.49, 0.035), V3(1.01, 0.49, 0.035), V3(1, 0.505, 0.035)], faces=[[0, 1, 2]]),
    }
    p, q = datas[a].pos[0], datas[b].pos[0]
    pair_turn = max_face_turn(datas[a], [p.clone().lerp(q, 0.5), *datas[a].pos[1:]], STEP)
    edge_turn = max_face_turn(datas[a], [q, *datas[a].pos[1:]], STEP)
    welded = CV.liveTrunkWeld(P, walls, datas, CP)
    check('Cross-surface pulls are rejected in both phases', p.distanceTo(q) < CV.liveTrunkTol(P, CP)
          and pair_turn > 25 and edge_turn > 25 and welded == {},
          f'pair {pair_turn:.2f} deg, projection {edge_turn:.2f} deg, {len(welded)} changed walls')


def overlap_checks():
    P, _, walls = make_wedge()
    rebuild_tables(P)
    CP = dict(convOf(P, walls[0]), mergeTrunks=True, mergeDist=MERGE_DIST)
    a, b = [w.id for w in walls]

    def strip(x0, x1, y0, y1, z):
        return MeshData(pos=[V3(x0, y0, z), V3(x1, y0, z), V3(x1, y1, z), V3(x0, y1, z)],
                        faces=[[0, 1, 2, 3]])

    # Both facing boundaries lie just above or below the other lock's strip.
    overlapping = {a: strip(0.77, 1.0175, 0.46, 0.54, 0), b: strip(0.9825, 1.23, 0.46, 0.54, 0.004)}
    check('Overlapping strips reject inward pulls', CV.liveTrunkWeld(P, walls, overlapping, CP) == {})

    # The facing boundaries can move outward, but a second wall covers the gap on each side.
    open_strips = {a: strip(0.77, 0.9825, 0.46, 0.54, 0), b: strip(1.0175, 1.23, 0.46, 0.54, 0)}
    covered = {wid: SF.concatMeshes([d, strip(0.7, 1.3, 0.3, 0.7, 0.006)]) for wid, d in open_strips.items()}
    welded = CV.liveTrunkWeld(P, walls, open_strips, CP)
    check('Outward pulls that land on double walls are rejected',
          bool(welded) and CV.liveTrunkWeld(P, walls, covered, CP) == {})

    # Leave a gap at the top of the strips and overlap their lower ends on parallel planes.
    # Aligned top rows can pair; staggering them puts the nearest point inside an edge.
    for y1, method in ((0.54, 'Mutual pair'), (0.56, 'Edge projection')):
        strips = {a: strip(0.77, 1, 0.46, 0.54, 0), b: strip(1.02, 1.23, 0.46, y1, 0.004)}
        control = CV.liveTrunkWeld(P, walls, strips, CP)
        strips[b].pos[0].x = 0.97
        check(f'{method} rejects partially overlapping strips', bool(control)
              and CV.liveTrunkWeld(P, walls, strips, CP) == {})

    # The small face sits inside the area swept by A's face, between its vertices and midpoints.
    gap = {a: strip(0.77, 0.985, 0.46, 0.54, 0), b: strip(1.015, 1.23, 0.46, 0.54, 0)}
    control = CV.liveTrunkWeld(P, walls, gap, CP)
    blocker = strip(0.987, 0.989, 0.492, 0.496, 0.007)
    blocked = CV.liveTrunkWeld(P, walls, {**gap, b: SF.concatMeshes([gap[b], blocker])}, CP)
    check('A small face between the strips blocks the weld over it', a in control and a not in blocked)


def walls_by_group(P):
    groups = {g.id: [] for g in P.groups()}
    for s in P.surfaces():
        groups.setdefault(s.parent, []).append(s)
    return groups


def gap_count(boundaries, conn, tol):
    # Scan for the nearest vertex, trimming the scan to the window along X.
    ordered = [sorted(points, key=lambda p: p.x) for points in boundaries]
    axes = [[p.x for p in points] for points in ordered]
    count = 0
    tol2 = tol * tol
    for li, points in enumerate(ordered):
        for p in points:
            nearest = tol2
            for lj in conn[li]:
                lo = bisect_left(axes[lj], p.x - tol)
                hi = bisect_right(axes[lj], p.x + tol)
                nearest = min(nearest, min((p.distanceToSquared(q) for q in ordered[lj][lo:hi]), default=tol2))
            count += GAP_EPS ** 2 < nearest < tol2
    return count


def open_boundary(lock, datas, tol):
    walls = [w for w in lock if datas[w.id] is not None]
    info = SF.WeldInfo()
    mesh = SF.mergeWeld([datas[w.id] for w in walls], tol, info)
    indices = set(boundary_indices(mesh))
    return {(w.id, i): datas[w.id].pos[i] for j, w in enumerate(walls)
            for i, v in info.vmap[j].items() if v in indices}


def wolfcut_checks():
    if not os.path.isfile(EXAMPLE):
        print(f'SKIP Wolfcut example missing: {EXAMPLE}', flush=True)
        return
    # (the live preview settles the project first, guides included — live.row_tables: SC.settle; rebuild_dirty alone
    # leaves the example's two dirty guides as they were and gives other grids)
    P = IO.read_project(EXAMPLE)
    SC.settle(P)
    T = rows.buildRowTables(P).T
    groups = walls_by_group(P)
    check('Wolfcut live baseline group ids match', groups.keys() == WOLFCUT_LIVE.keys())
    total_moved = 0
    for gid, walls in groups.items():
        name = P.items[gid].name if gid is not None else 'Ungrouped'
        datas = {w.id: live_grid(P, w, T) for w in walls}
        CP = dict(convOf(P, walls[0] if walls else None), mergeTrunks=True)
        tol = CV.liveTrunkTol(P, CP)
        t0 = time.perf_counter()
        welded = CV.liveTrunkWeld(P, walls, datas, CP)
        ms = (time.perf_counter() - t0) * 1000
        displacements = [p.distanceTo(q) for wid, ps in welded.items() for p, q in zip(ps, datas[wid].pos)]
        moved = sum(d > GAP_EPS for d in displacements)
        max_move = max(displacements, default=0)
        h = CV.levelH_of(P, CP)
        max_turn = max((max_face_turn(datas[wid], ps, h) for wid, ps in welded.items()), default=0)
        total_moved += moved
        locks = CV.lockGroups(P, walls)
        conn, _ = CV._trunkRuns([CV._lockCurves(P, lock) for lock in locks])
        seam_tol = 1e-6 * max(1, P.S.scale or 1)
        exposed = [open_boundary(lock, datas, seam_tol) for lock in locks]
        gap_before = gap_count([boundary.values() for boundary in exposed], conn, tol)
        gap_after = gap_count([[welded.get(wid, datas[wid].pos)[i] for wid, i in boundary]
                               for boundary in exposed], conn, tol)
        expected = WOLFCUT_LIVE.get(gid)
        check(f'Wolfcut live {name} ({gid})', max_move <= tol and max_turn <= 25 + 1e-6 and gap_after <= gap_before
              and (moved, gap_after) == expected and all(len(ps) == len(datas[wid].pos) for wid, ps in welded.items()),
              f'{ms:.2f} ms, {moved} moved vertices, max {max_move:.6g} (limit {tol:.6g}), '
              f'max normal turn {max_turn:.6g} deg, open boundary vertices {gap_before} -> {gap_after}, expected {expected}')
        if gid == 63160:
            check('Wolfcut Base_02 keeps its boundary weld', moved == 1 and math.isclose(max_move, 2.86006, abs_tol=5e-6),
                  f'{moved} moved vertices, max {max_move:.8g}')

    check('Wolfcut total moved vertices', total_moved <= 40, f'{total_moved} (limit 40)')
    P = IO.read_project(EXAMPLE)                                     # (Convert parity: the baseline's path, rebuild_dirty)
    T = rebuild_tables(P)
    convert_checks(P, T, walls_by_group(P))


def mesh_hash(mesh):
    coords = '\n'.join(','.join(f'{v:.6f}' for v in p.toArray()) for p in mesh.pos)
    faces = json.dumps(mesh.faces, separators=(',', ':'))
    return hashlib.sha256(f'{coords}\n{faces}'.encode('ascii')).hexdigest()


def original_meshes():
    original_parent = os.environ.get('HM_ORIG_PKG_PARENT')
    if not original_parent:
        return None
    sys.path.insert(0, original_parent)
    from hairmesh_orig.core import convert as original, curves as original_curves, hairmesh_io as original_io
    from hairmesh_orig.core import rows as original_rows

    old_P = original_io.read_project(EXAMPLE)
    original_curves.rebuild_dirty(old_P)
    old_T = original_rows.buildRowTables(old_P).T
    return {gid: original.buildGroupMesh(old_P, walls, old_T) for gid, walls in walls_by_group(old_P).items()}


def convert_checks(P, T, groups):
    original = original_meshes()
    if os.environ.get('HM_WRITE_BASELINE') == '1':
        if original is None:
            raise SystemExit('HM_WRITE_BASELINE requires HM_ORIG_PKG_PARENT')
        hashes = {str(gid): mesh_hash(mesh) for gid, mesh in original.items()}
        CONVERT_BASELINE.parent.mkdir(exist_ok=True)
        CONVERT_BASELINE.write_text(json.dumps(hashes, indent=2) + '\n', encoding='utf-8')
        print(f'Wrote {CONVERT_BASELINE}', flush=True)
    baseline = json.loads(CONVERT_BASELINE.read_text(encoding='utf-8'))
    check('Wolfcut Convert baseline group ids match', baseline.keys() == {str(gid) for gid in groups})
    if original is None:
        print('SKIP Wolfcut direct Convert comparison: HM_ORIG_PKG_PARENT is unset', flush=True)
    else:
        check('Wolfcut original Convert group ids match', groups.keys() == original.keys())
    for gid, walls in groups.items():
        new = CV.buildGroupMesh(P, walls, T)
        name = P.items[gid].name if gid is not None else 'Ungrouped'
        digest = mesh_hash(new)
        check(f'Wolfcut Convert baseline {name} ({gid})', digest == baseline.get(str(gid)), digest)
        if original is not None and gid in original:
            old = original[gid]
            check(f'Wolfcut Convert parity {name} ({gid})',
                  new.faces == old.faces and [p.toArray() for p in new.pos] == [p.toArray() for p in old.pos],
                  f'{len(new.pos)} vertices, {len(new.faces)} faces')


if __name__ == '__main__':
    wedge_checks()
    coincident_checks()
    protected_and_missing_settings_checks()
    staggered_strip_checks()
    distortion_checks()
    overlap_checks()
    wolfcut_checks()
    passed = sum(ok for ok, _ in RESULTS)
    failed = len(RESULTS) - passed
    print(f'SUMMARY pass {passed} / fail {failed}', flush=True)
    sys.exit(1 if failed else 0)
