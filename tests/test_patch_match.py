# SPDX-License-Identifier: GPL-3.0-or-later
# Fork (Nemy131/hairmesh) 1.2.0+fork.17: Match Walls, from actual wall columns through PatchJoiner and the tool.
#   "<Blender 5.3>/5.3/python/bin/python.exe" -X utf8 tests/test_patch_match.py
import json
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from hairmesh.core import conversion, convert as CV, curves, edit, groups, hairmesh_io as IO, patches as PT, patchtool
from hairmesh.core import rows, surfaces as SF, walls
from hairmesh.core.meshdata import mesh_problems
from hairmesh.core.rowhist import _sample_digest
from hairmesh.core.vec3 import V3

RESULTS = []


def check(name, ok, detail=''):
    RESULTS.append((bool(ok), name))
    print('PASS' if ok else 'FAIL', name, '|', detail, flush=True)


def curve(P, group, *anchors):
    c = edit.makeCurve(P, group.id); c.anchors = list(anchors); c.dirty = True
    return c


def coords(points):
    return [p.toArray() for p in points]


def side(d, i):
    return [d.pos[v] for (j, k), v in sorted(d.bmap.items()) if j == i]


def converted():
    dbg = {}
    mesh, = CV.convert_groups(P, T, gids=[group.id], dbg_per_mesh=dbg)
    return mesh.data, dbg[mesh.id]['patchJoin']


# a) A bent side and a straight opposite side; the stored columns deliberately miss the wall rows.
P = edit.new_project(); P.settings.step = 0.2
group = groups.createGroup(P, None, 'Match')
A, B, C, D = [edit.newAnchor(P, V3(x, 1.0, z)) for x, z in ((2.0, 0.0), (2.0, 2.0), (3.5, 2.0), (3.5, 0.0))]
lift = edit.newAnchor(P, V3(2.0, 1.42, 0.87))
cs = [curve(P, group, A, lift, B), curve(P, group, B, C), curve(P, group, C, D), curve(P, group, D, A)]
far = curve(P, group, edit.newAnchor(P, V3(1.0, 1.0, 0.0)), edit.newAnchor(P, V3(1.0, 1.0, 2.0)))
wall = walls.makeSurface(P, cs[0], far)
wall.p['segs'] = 3
curves.rebuild_dirty(P)
T = rows.buildRowTables(P).T
n = len(T[wall.a].rows); eps = CV.patchJoinEps(P)
pt, msg = PT.makePatch(P, cs, rows=4, cols=n - 1 + 3)
assert pt is not None, msg
sp = PT.sideMatches(P, pt, [wall], T)
d = PT.patchData(P, pt, sp)
check('curved side takes every wall row', set(sp) == {0} and len(sp[0]) == n and
      all(p.distanceTo(q) <= eps for p, q in zip(side(d, 0), T[wall.a].rows)), n)
check('effective columns and opposite side', d.counts == (4, n - 1) and d.fixed == {'cols'} and len(side(d, 2)) == n)
check('counts query agrees with mesh', PT.patchCounts(P, pt, sp) == (*d.counts, d.fixed, d.notes))
# Project onto the straight opposite edge: its vertices, read backwards, pair with the curved side by arc fraction.
arc = [0.0]
for a, b in zip(sp[0], sp[0][1:]):
    arc.append(arc[-1] + a.distanceTo(b))
opp = side(d, 2)[::-1]
check('opposite side mirrors the wall spacing', all(p.distanceTo(opp[0].clone().lerp(opp[-1], s / arc[-1])) < 1e-10
                                                    for p, s in zip(opp, arc)))
mesh, pj = converted()
check('Convert joins the entire curved edge', pj['sides'][pt.id][0] == [n, n] and pj['joined'] == n, pj['sides'][pt.id][0])
check('Convert reports matching decisions', pj['matched'][pt.id] == [0] and pj['counts'][pt.id] == [4, n - 1] and pj['notes'][pt.id] == [])
edges = [(v, face[(k + 1) % len(face)]) for face in mesh.faces for k, v in enumerate(face)]
check('converted mesh is clean', mesh_problems(coords(mesh.pos), mesh.faces) == [] and len(set(edges)) == len(edges))
check('no duplicate vertex at join tolerance', all(p.distanceTo(q) > eps for i, p in enumerate(mesh.pos) for q in mesh.pos[:i]))

wall.p.update(b2on=True, bulge=0.25, b2segs=2)
twin = SF.twinWall(wall)
primary = SF.surfaceData(P, wall, T)
live_grid = SF.concatMeshes([primary, SF.surfaceData(P, twin, T)])
calls = []; cache = {}


def grid(sf):
    calls.append(sf.id)
    return live_grid


for cid, j in ((wall.a, 0), (wall.b, 3)):
    live = PT.wallBorderPoints(P, [wall, twin], cid, T, grid=grid, cache=cache)
    baked = PT.wallBorderPoints(P, [wall], cid, T)
    check('primary column from twin grid, curve ' + str(cid), coords(live) == coords(baked) == coords(primary.pos[j::4]))
check('grid memoised once for both columns', calls == [wall.id])
wall.p['b2on'] = False

# b) The saved count comes back immediately; even passing old matches cannot override the switch.
PT.setPatchProp(P, pt, 'match', False)
off = PT.patchData(P, pt, sp); plain = PT.patchData(P, pt)
check('match off restores the stored mesh', not PT.sideMatches(P, pt, [wall], T) and off.counts == (pt.rows, pt.cols)
      and not off.fixed and not off.matched and coords(off.pos) == coords(plain.pos) and off.faces == plain.faces and off.bmap == plain.bmap)
mesh, pj = converted()
check('match off joins only the two corners', pj['sides'][pt.id][0] == [2, pt.cols + 1], pj['sides'][pt.id][0])
PT.setPatchProp(P, pt, 'match', True)

# c) An odd base count must be dropped; keep the rows if possible, then try the columns alone.
diag = curve(P, group, C, A)
tri, msg = PT.makePatch(P, [cs[0], cs[1], diag], rows=4, cols=4)
assert tri is not None, msg
odd = {0: PT.sidePoints(P, tri.sides[0], 5), 2: PT.sidePoints(P, tri.sides[2], 3)}
td = PT.patchData(P, tri, odd)
check('triangle rejects odd columns and keeps rows', td.counts == (5, 4) and td.matched == (0,) and td.fixed == {'rows'}
      and td.notes == (PT.MATCH_TRI.format(i=2),) and PT.countsError(3, *td.counts) is None)
odd[2] = PT.sidePoints(P, tri.sides[2], 6)
td = PT.patchData(P, tri, odd)
check('triangle accepts compatible matches', td.counts == (5, 6) and td.matched == (0, 2) and not td.notes)
odd[0] = PT.sidePoints(P, tri.sides[0], 1)
td = PT.patchData(P, tri, odd)
check('triangle can retain only columns', td.counts == (4, 6) and td.matched == (2,) and td.notes == (PT.MATCH_TRI.format(i=0),))

# d) Uneven opposite walls keep all original points. Added points subdivide their straight edges.
uneven = {i: PT.sidePoints(P, pt.sides[i], count) for i, count in ((0, 5), (2, 8))}
ud = PT.patchData(P, pt, uneven)
check('uneven walls make a clean quad grid', ud.counts == (pt.rows, 8) and all(len(f) == 4 for f in ud.faces)
      and mesh_problems(coords(ud.pos), ud.faces) == [])
check('shorter wall keeps its six vertices', all(p in coords(side(ud, 0)) for p in coords(uneven[0]))
      and ud.notes == (PT.MATCH_UNEVEN.format(a=0, b=2, na=5, nb=8, s=0, k=3),))

# e) Missing far end, off-curve points, duplicate wall columns and near-corner slivers.
sd = pt.sides[0]
check('partial coverage and missing grids', PT.matchSide(P, sd, sp[0][:3]) is None and
      PT.sideMatches(P, pt, [], T) == PT.sideMatches(P, pt, [wall], None) == {})
short = [sp[0][0], sp[0][-1]]
sliver = short[0].clone().lerp(sp[0][1], 0.01)
check('corners alone cover a one-face side', coords(PT.matchSide(P, sd, [sliver, *short])) == coords(short))
check('duplicate rows deduped; distant points ignored', coords(PT.matchSide(P, sd, [*sp[0], V3(50, 50, 50), *sp[0]])) == coords(sp[0]))

# f) The default has the pre-fork.17 signature shape and file bytes; an explicit saved False survives a reload.
legacy_sig = [pt.id, conversion._j(pt.sides), pt.rows, pt.cols, repr(pt.bulge), bool(pt.flip),
              [_sample_digest({}, P.items[sd['c']]) for sd in pt.sides], P.S.center.toArray()]
check('default signature retains every old field', conversion.patchSignature(P, pt) == legacy_sig)
for project in (edit.new_project(), P):
    saved = IO.project_file_text(project)
    check('default file round-trips byte for byte, patches=' + str(len(project.patches())),
          '"match"' not in saved and IO.project_file_text(IO.load_project_text(saved)) == saved)
PT.setPatchProp(P, pt, 'match', False)
saved = IO.project_file_text(P)
record = next(it for it in json.loads(saved)['items'] if it['id'] == pt.id)
loaded = IO.load_project_text(saved)
check('explicit False round-trips', record.get('match') is False and loaded.items[pt.id].match is False)
PT.setPatchProp(loaded, loaded.items[pt.id], 'match', True)
check('reenabling omits the key from the original raw record', '"match"' not in IO.project_file_text(loaded))
check('disabled signature carries opt-out', conversion.patchSignature(P, pt) == [*legacy_sig, ['match', False]])

# g, h) Tool feedback, rejection without edits, and Esc with old and new snapshots.
snap = patchtool.snapshot(pt); rev = P.rev; pt.dirty = False
for act, dim, label in (('cols+', 'cols', 'Columns'), ('rows-', 'rows', 'Rows')):
    check('fixed wheel ' + act, patchtool.apply(P, pt, act, fixed={dim}) == PT.MATCH_FIXED.format(what=label)
          and patchtool.snapshot(pt) == snap and P.rev == rev and not pt.dirty)
check('matched header', '11 (matched) × 9' in patchtool.headerText(pt, info=(11, 9, frozenset({'rows'}))))
check('original header', patchtool.headerText(pt) ==
      f'Patch 4 sides · {pt.rows} × {pt.cols} · Bulge 0.00 — Wheel: columns · Shift+Wheel: rows · Ctrl+Wheel: bulge · F: flip · Click anchor: corner · Enter: confirm · Esc: cancel')
check('reject invalid switch', PT.setPatchProp(P, pt, 'match', 'x') == PT.BAD_MATCH and not pt.match and P.rev == rev and not pt.dirty)
PT.setPatchProp(P, pt, 'match', 1)
check('accept 1 and mark dirty', pt.match is True and pt.dirty and P.rev == rev + 1)
patchtool.restore(P, pt, snap)
check('restore disabled switch', pt.match is False)
del snap['match']
patchtool.restore(P, pt, snap)
check('legacy snapshot defaults on', pt.match is True)

bad = [name for ok, name in RESULTS if not ok]
print(f'SUMMARY 통과 {len(RESULTS) - len(bad)} / 실패 {len(bad)}')
sys.exit(1 if bad else 0)
