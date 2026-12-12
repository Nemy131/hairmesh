# SPDX-License-Identifier: GPL-3.0-or-later
"""fork.18 regression tests for the Match Walls grid, independent of Blender."""
import os
import sys
from types import SimpleNamespace

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from hairmesh.core import edit, groups, patches as PT
from hairmesh.core.geom import faceNormal
from hairmesh.core.vec3 import V3


def make(x=1, y=1, n=6):
    P = edit.new_project()
    g = groups.createGroup(P, None, 'grid')
    anchors = [edit.newAnchor(P, V3(a, b, 1)) for a, b in ((0, 0), (1, 0), (x, y), (0, 1))]
    cs = []
    for a, b in zip(anchors, anchors[1:] + anchors[:1]):
        c = edit.makeCurve(P, g.id)
        c.anchors = [a, b]
        c.dirty = True
        cs.append(c)
    pt, msg = PT.makePatch(P, cs, rows=n, cols=n)
    assert pt, msg
    return P, pt, cs


def coords(points):
    return [p.toArray() for p in points]


P, pt, cs = make()
P.settings.step = 0.2
# A reversed column with two tightly spaced rows and both ends shifted off
# the curve. The second wall sharing that curve must not inject extra rows.
column = [V3(x, -0.02, 1) for x in (0, 0.001, 0.24, 0.4, 0.8, 1)]
walls = [SimpleNamespace(id=i, type='surface', a=cs[0].id, b='other', p={'segs': 1}) for i in range(2)]
T = {cs[0].id: SimpleNamespace(rows=column)}


def grid(sf):
    return SimpleNamespace(pos=[v for p in reversed(column) for v in (V3(p.x, p.y - 0.01 * sf.id, 1), V3())])


sp = PT.sideMatches(P, pt, walls, T, grid=grid)
assert set(sp) == {0} and coords(sp[0]) == coords(column)
d = PT.patchData(P, pt, sp)
assert d.counts == (6, 5)
assert coords(d.pos[d.bmap[0, k]] for k in range(6)) == coords(column)
assert d.bmap[3, 6] == d.bmap[0, 0] and d.bmap[0, 5] == d.bmap[1, 0]
right = PT.sidePoints(P, pt.sides[1], 6)
assert PT.patchData(P, pt, {0: column, 1: right}) is None
right[0] = column[-1].clone()
assert PT.patchData(P, pt, {0: column, 1: right}) is not None
print('PASS ordered, independent wall columns and shared corners')

rev = P.rev
for v in (PT.MAX_COUNT + 1, float('inf'), float('nan'), 10**500):
    assert PT.setPatchProp(P, pt, 'rows', v) == PT.BAD_COUNT
for v in (float('nan'), float('inf'), 10**500):
    assert PT.setPatchProp(P, pt, 'bulge', v) == PT.BAD_BULGE
assert P.rev == rev
P.settings.step = 1e-320
assert PT.defaultCounts(P, pt.sides) == (PT.MAX_COUNT, PT.MAX_COUNT)
pt.rows = PT.MAX_COUNT + 1
assert PT.patchData(P, pt) is None
pt.rows = 6
for bad in ([], None, [V3()], [V3(), V3()], [V3(), None], [V3(), V3(float('nan'), 1, 1)],
            [V3(i, 0, 1) for i in range(PT.MAX_COUNT + 2)]):
    d = PT.patchData(P, pt, {0: bad})
    assert not d.matched and not d.fixed and d.counts == (6, 6)
pt.bulge = float('nan')
assert PT.patchData(P, pt) is None
pt.bulge = 0
cs[0].anchors[0].pos.x = float('nan')
assert PT.patchData(P, pt) is None
print('PASS bounds, nonfinite inputs and corrupt or oversize borders')

P, pt, cs = make(0.35, 0.35)
sp = {i: PT.sidePoints(P, sd, 6) for i, sd in enumerate(pt.sides)}
raw, faces, _, _ = PT._quad(6, 6, list(sp.values()))
assert min(faceNormal(raw, face).z for face in faces) < 0
d = PT.patchData(P, pt, sp)
assert d and min(faceNormal(d.pos, face).z for face in d.faces) > 0
assert all(d.pos[v].distanceTo(sp[i][k]) == 0 for (i, k), v in d.bmap.items())
P, pt, cs = make(-1, 1, n=1)  # crossed boundary with no free vertex
assert PT.patchData(P, pt) is None
print('PASS concave grid corrected without moving boundary, bow tie rejected')

# Uneven wall rows fold an interior block even on a planar triangle.
P = edit.new_project()
group = groups.createGroup(P, None, 'triangle')
a, b, c = [edit.newAnchor(P, V3(*xyz)) for xyz in ((0, 1, 0), (0, 1, 2), (2, 1, 2))]
cs = []
for start, end in ((a, b), (b, c), (c, a)):
    curve = edit.makeCurve(P, group.id)
    curve.anchors = [start, end]
    curve.dirty = True
    cs.append(curve)
pt, msg = PT.makePatch(P, cs, rows=6, cols=8)
assert pt, msg
sp = {0: [a.pos.clone().lerp(b.pos, t) for t in (0, .1, .2, .3, .4, .5, 1)],
      1: [b.pos.clone().lerp(c.pos, t) for t in (0, .65, .72, .79, .86, .93, 1)]}
raw, faces, _, _ = PT._tri(6, 8, [sp[0], sp[1], PT.sidePoints(P, pt.sides[2], 8)])
assert min(faceNormal(raw, face).y for face in faces) < 0
for pt.flip, pt.bulge in ((False, 0.0), (True, 0.1)):
    d = PT.patchData(P, pt, sp)
    assert d and d.counts == (6, 8) and d.matched == (0, 1)
    sign = -1 if pt.flip else 1
    assert min(sign * faceNormal(d.pos, face).y for face in d.faces) > 0
    assert all(d.pos[d.bmap[i, k]].distanceTo(p) == 0 for i, side in sp.items() for k, p in enumerate(side))
print('PASS triangular blocks repaired with wall rows preserved, including Flip and Bulge')
