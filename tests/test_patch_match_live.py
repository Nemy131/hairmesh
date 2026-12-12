# SPDX-License-Identifier: GPL-3.0-or-later
"""fork.18. Live uses the same wall rows and interpolated corner cuts as Convert."""
from pathlib import Path
from types import SimpleNamespace
import sys
import unittest

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from hairmesh.core import convert as CV, edit, groups, model, patches as PT
from hairmesh.core.vec3 import V3


class LiveMatch(unittest.TestCase):
    def setUp(self):
        self.P = edit.new_project()
        self.P.settings.step = 0.2
        self.g = groups.createGroup(self.P, None, 'Live')
        self.c = edit.makeCurve(self.P, self.g.id)

    def anchor(self, x, y):
        return edit.newAnchor(self.P, V3(x, y, 0))

    def match(self, sd, source, shown, count=1, twin=False, seam=None):
        walls = [SimpleNamespace(id=i, type='surface', a=self.c.id, b=-1,
                                 p={'segs': 1, 'bulge': 0.2, 'b2on': twin}) for i in range(count)]
        grid = SimpleNamespace(pos=[p for q in shown for p in (q, V3())])
        pt = SimpleNamespace(match=True, sides=[sd])
        table = {self.c.id: SimpleNamespace(rows=source)}
        return PT.sideMatches(self.P, pt, walls, table, grid=lambda sf: grid, source_rows=True, seam=seam)

    def test_partial_corner_cut_preserves_close_row(self):
        a, b, c = [self.anchor(x, 0) for x in (0, 0.49, 1)]
        self.c.anchors = [a, b, c]
        sd = {'c': self.c.id, 'a0': b.id, 'a1': c.id}
        source = [V3(x, 0, 0) for x in (0, 0.25, 0.5, 0.75, 1)]
        shown = [V3(x, 0.1, 0) for x in (0, 0.22, 0.51, 0.8, 1.02)]
        pts = self.match(sd, source, shown)[0]
        self.assertEqual(len(pts), 4)
        self.assertAlmostEqual(pts[0].x, 0.22 + (0.51 - 0.22) * 0.96)
        self.assertEqual(pts[0].y, 0.1)
        self.assertEqual([p.x for p in pts[1:]], [0.51, 0.8, 1.02])
        base = model.MeshData(pos=shown, faces=[list(range(len(shown)))])
        path = list(zip(source, range(len(source))))
        converted = CV.PatchJoiner(base, 1e-6)._border(self.P, sd, path)[1]
        self.assertEqual([p.toArray() for p in pts], [p.toArray() for p in converted])

    def test_closed_wrap_both_orientations(self):
        a, b, c, d = [self.anchor(x, y) for x, y in ((0, 0), (1, 0), (1, 1), (0, 1))]
        self.c.anchors = [a, b, c, d, a]
        self.c.closed = True
        for anchors in ([a, b, c, d, a], [a, d, c, b, a]):
            source = [p.pos for p in anchors]
            shown = [p.clone().add(V3(0, 0, 0.1)) for p in source]
            for direction, middle in ((1, a), (-1, c)):
                sd = {'c': self.c.id, 'a0': d.id, 'a1': b.id, 'dir': direction}
                pts = self.match(sd, source, shown)[0]
                self.assertEqual([p.toArray() for p in pts], [[q.pos.x, q.pos.y, 0.1] for q in (d, middle, b)])

    def test_partial_cut_meets_neighboring_wall_vertex(self):
        from hairmesh.core import curves, rows, walls
        self.P.settings.step = 0.5

        def curve(*anchors):
            c = edit.makeCurve(self.P, self.g.id)
            c.anchors = list(anchors)
            return c

        def point(x, z):
            return edit.newAnchor(self.P, V3(x, 1, z))

        a, b, d, lo, hi = [point(x, z) for x, z in ((0, 0), (0, 2), (2, 0), (0.1, 0.8), (2, 0.8))]
        left, mid, right, bottom = curve(a, lo, b), curve(lo, hi), curve(hi, d), curve(d, a)
        first = walls.makeSurface(self.P, left, curve(point(-1, 0), point(-1, 2)))
        first.p['segs'] = 2
        second = walls.makeSurface(self.P, mid, curve(point(0.1, 1.6), point(2, 1.6)))
        curves.rebuild_dirty(self.P)
        sides = [{'c': c.id, 'a0': u.id, 'a1': v.id} for c, u, v in
                 ((left, a, lo), (mid, lo, hi), (right, hi, d), (bottom, d, a))]
        pt = model.Patch(id=999, type='patch', name='Partial', parent=self.g.id, rows=3, cols=4, sides=sides)
        T = rows.buildRowTables(self.P).T
        sp = PT.sideMatches(self.P, pt, [first, second], T, source_rows=True)
        self.assertEqual(set(sp), {0, 1})
        self.assertLess(sp[0][-1].distanceTo(lo.pos), 1e-12)
        self.assertLess(sp[0][-1].distanceTo(sp[1][0]), 1e-12)
        self.assertIsNotNone(PT.patchData(self.P, pt, sp))

    def test_two_sided_edges(self):
        a, b = self.anchor(0, 0), self.anchor(1, 0)
        self.c.anchors = [a, b]
        sd = {'c': self.c.id, 'a0': a.id, 'a1': b.id}
        pts = [a.pos, V3(0.5, 0, 0), b.pos]
        self.assertTrue(self.match(sd, pts, pts))
        self.assertFalse(self.match(sd, pts, pts, count=2))
        self.assertFalse(self.match(sd, pts, pts, twin=True))
        self.assertFalse(self.match(sd, pts, pts, seam=lambda p: p.x <= 0.5))
        self.assertTrue(self.match(sd, pts, pts, seam=lambda p: p.x == 0))


if __name__ == '__main__':
    unittest.main(verbosity=2)
