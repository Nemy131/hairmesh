# SPDX-License-Identifier: GPL-3.0-or-later
"""fork.18. Exercise real wall conversion and inspect edge incidences after patch joining."""
from collections import Counter
import os
import sys
import unittest

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from hairmesh.core import convert as CV, curves, edit, groups, model as M, patches as PT, rows, walls
from hairmesh.core.vec3 import V3


def edges(data):
    return Counter(tuple(sorted((f[i - 1], v))) for f in data.faces for i, v in enumerate(f))


class PatchConversion(unittest.TestCase):
    def anchor(self, x, z, y=1):
        return edit.newAnchor(self.P, V3(x, y, z))

    def curve(self, *anchors):
        c = edit.makeCurve(self.P, self.g.id)
        c.anchors = list(anchors)
        c.dirty = True
        return c

    def setUp(self):
        self.P = edit.new_project()
        self.P.settings.step = 0.5
        self.g = groups.createGroup(self.P, None, 'Match')
        a, b, c, d = [self.anchor(x, z) for x, z in ((0, 0), (0, 2), (2, 2), (2, 0))]
        self.cs = [self.curve(a, b), self.curve(b, c), self.curve(c, d), self.curve(d, a)]
        self.left = self.curve(self.anchor(-1, 0), self.anchor(-1, 2))
        self.wall = walls.makeSurface(self.P, self.cs[0], self.left)
        self.wall.p['segs'] = 2
        curves.rebuild_dirty(self.P)
        self.pt, err = PT.makePatch(self.P, self.cs, rows=3, cols=4)
        self.assertIsNone(err)

    def tables(self):
        curves.rebuild_dirty(self.P)
        return rows.buildRowTables(self.P).T

    def convert(self, T):
        debug = {}
        mesh, = CV.convert_groups(self.P, T, gids=[self.g.id], dbg_per_mesh=debug)
        self.assertLessEqual(max(edges(mesh.data).values()), 2)
        self.assertTrue(all(len(set(f)) == len(f) for f in mesh.data.faces))
        self.debug = debug[mesh.id]
        self.stats = self.debug['patchJoin']
        self.assertIn(self.pt.id, self.stats['sides'])
        return mesh.data

    def check_chain(self, data, x, n):
        ids = sorted((v for v, p in enumerate(data.pos) if abs(p.x - x) < 1e-8), key=lambda v: data.pos[v].z)
        self.assertEqual(len(ids), n)
        uses = edges(data)
        for a, b in zip(ids, ids[1:]):
            self.assertEqual(uses[tuple(sorted((a, b)))], 2)

    def curved_corner(self):
        a, b = self.cs[0].anchors
        d = self.cs[3].anchors[0]
        lo, hi = self.anchor(0.6, 0.8), self.anchor(2, 0.8)
        left = self.cs[0]
        left.anchors = [a, lo, b]
        left.dirty = True
        mid = self.curve(lo, hi)
        right = self.curve(hi, d)
        other = walls.makeSurface(self.P, mid, self.curve(self.anchor(0.6, 1.6), self.anchor(2, 1.6)))
        self.pt.sides = [{'c': c.id, 'a0': u.id, 'a1': v.id} for c, u, v in
                         ((left, a, lo), (mid, lo, hi), (right, hi, d), (self.cs[3], d, a))]
        return self.tables(), other, lo

    def test_curved_cut_uses_adjacent_wall_corner(self):
        T, other, lo = self.curved_corner()
        data = self.convert(T)
        self.assertEqual(self.stats['matched'][self.pt.id], [0, 1])
        for i in (0, 1):
            joined, total = self.stats['sides'][self.pt.id][i]
            self.assertEqual(joined, total)
        v, = [v for v, p in enumerate(data.pos) if p.distanceTo(lo.pos) < 1e-9]
        # At the corner exactly two edges join the patch to the walls.
        rows_, cols = self.stats['counts'][self.pt.id]
        wall_faces = data.faces[:-rows_ * cols]
        patch_faces = data.faces[-rows_ * cols:]
        def incident(faces):
            return {w for f in faces for i, u in enumerate(f) if u == v
                    for w in (f[i - 1], f[(i + 1) % len(f)])}
        self.assertEqual(len(incident(wall_faces) & incident(patch_faces)), 2)

    def test_incompatible_existing_centres_keep_patch(self):
        T, other, lo = self.curved_corner()
        # Both walls have an existing corner, but the second lock's first
        # row was shifted past sewing tolerance. Do not weld through the gap.
        T[self.cs[0].id].rows[4] = lo.pos.clone()
        T[other.a].rows[0] = V3(0.69, 1, 0.8)
        self.convert(T)
        self.assertEqual(self.stats['matched'][self.pt.id], [0])

    def test_curved_cut_on_first_point(self):
        T, other, lo = self.curved_corner()
        self.pt.sides = [dict(c=s['c'], a0=s['a1'], a1=s['a0']) for s in reversed(self.pt.sides)]
        data = self.convert(T)
        self.assertEqual(self.stats['matched'][self.pt.id], [2, 3])
        self.assertEqual(sum(p.distanceTo(lo.pos) < 1e-9 for p in data.pos), 1)

    def test_uneven(self):
        right = self.curve(self.anchor(3, 2), self.anchor(3, 0))
        walls.makeSurface(self.P, self.cs[2], right)
        T = self.tables()
        # Two more loop rows on the second lock. Both walls are really built.
        for c in [self.cs[2], right]:
            a, b = T[c.id].rows[0], T[c.id].rows[-1]
            T[c.id].rows = [a.clone().lerp(b, k / 6) for k in range(7)]
        data = self.convert(T)
        self.assertEqual(self.stats['matched'][self.pt.id], [0, 2])
        for side in (0, 2):
            self.assertEqual(self.stats['sides'][self.pt.id][side], [7, 7])
        self.check_chain(data, 0, 7)
        self.check_chain(data, 2, 7)
        self.assertTrue(any(len(f) > 4 for f in data.faces))

    def test_weld_collapsed_rows(self):
        T = self.tables()
        for c in (self.cs[0], self.left):
            pts = T[c.id].rows
            pts[2] = pts[1].clone().lerp(pts[2], 0.01)
        data = self.convert(T)
        self.assertEqual(self.stats['counts'][self.pt.id], [3, 3])
        self.check_chain(data, 0, 4)

    def test_sewn_corner(self):
        # A second wall shares the first wall's root line within sewing
        # distance. Its longer side goes away from the patch.
        self.g.conv['mergeTrunks'] = False
        a = self.curve(self.anchor(0, -0.01), self.anchor(0, -2))
        b = self.curve(self.anchor(-1, -0.01), self.anchor(-1, -2))
        other = walls.makeSurface(self.P, a, b)
        other.p['segs'] = 2
        T = self.tables()
        data = self.convert(T)
        self.assertGreater(self.debug['sew']['welds'], 0)
        self.assertEqual(self.stats['sides'][self.pt.id][0], [5, 5])
        self.assertTrue(any(abs(p.z + 0.005) < 1e-8 and abs(p.x) < 1e-8 for p in data.pos))
        self.assertFalse(any(abs(p.z) < 1e-8 and abs(p.x) < 1e-8 for p in data.pos))

    def test_merge_trunks_representative(self):
        self.g.conv['mergeTrunks'] = True
        a = self.curve(self.anchor(0, -0.01), self.anchor(0, -2))
        b = self.curve(self.anchor(-1, -0.01), self.anchor(-1, -2))
        other = walls.makeSurface(self.P, a, b)
        other.p['segs'] = 2
        # The first lock supplies mergeWeld's representative at the root.
        self.g.children.remove(other.id)
        self.g.children.insert(0, other.id)
        data = self.convert(self.tables())
        self.assertIn('gapWelds', self.debug['mergeWhy'])
        self.assertEqual(self.stats['sides'][self.pt.id][0], [5, 5])
        self.assertTrue(any(abs(p.z + 0.01) < 1e-8 and abs(p.x) < 1e-8 for p in data.pos))
        self.assertFalse(any(abs(p.z) < 1e-8 and abs(p.x) < 1e-8 for p in data.pos))

    def test_closed_taper_and_twin(self):
        self.g.conv['tipMode'] = 'gradual'
        self.left.anchors[-1] = self.cs[0].anchors[-1]
        self.left.dirty = True
        self.wall.p.update(bulge=0.3, b2on=True, b2segs=3)
        T = self.tables()
        grid = CV.lockGrid(self.P, CV.wallsOf([self.wall]), T)
        self.assertTrue(any(a.distanceTo(b) > 1e-6 for a, b in zip(grid.pos, CV.taperTip(grid).pos)))
        for self.pt.match in (True, False):
            self.convert(T)
            self.assertEqual(self.stats['sides'][self.pt.id][0], [0, 5])
            self.assertFalse(self.stats['matched'][self.pt.id])

    def test_weld_seam(self):
        groups.setSym(self.P, self.g, on=True, axis='x')
        T = self.tables()
        for self.pt.match in (True, False):
            self.convert(T)
            self.assertEqual(self.stats['joined'], 0)
        self.wall.p.update(bulge=0.3, b2on=True, b2segs=2)
        self.convert(T)

    def test_same_wall_partial_runs(self):
        # Two patches meet at a corner at z=.8, inside a converted edge.
        a, b = self.cs[0].anchors
        c, d = self.cs[2].anchors
        lo, hi = self.anchor(0, 0.8), self.anchor(2, 0.8)
        self.cs[0].anchors = [a, lo, b]
        self.cs[0].dirty = True
        mid = self.curve(lo, hi)
        lower, upper = self.curve(hi, d), self.curve(c, hi)
        T = self.tables()
        def side(curve, u, v):
            return {'c': curve.id, 'a0': u.id, 'a1': v.id}
        self.pt.sides = [side(self.cs[0], a, lo), side(mid, lo, hi),
                         side(lower, hi, d), side(self.cs[3], d, a)]
        other = M.Patch(id=999, type='patch', name='Upper', parent=self.g.id, rows=3, cols=4,
                        sides=[side(self.cs[0], lo, b), side(self.cs[1], b, c),
                               side(upper, c, hi), side(mid, hi, lo)])
        self.P.items[other.id] = other
        self.g.children.append(other.id)
        data = self.convert(T)
        self.assertEqual(self.stats['matched'][other.id], [0])
        self.assertEqual(self.stats['matched'][self.pt.id], [0])
        self.check_chain(data, 0, 6)

    def test_closed_column_both_directions(self):
        a, b, c, d = [s.anchors[0] for s in self.cs]
        ring = self.curve(a, b, c, d, a)
        ring.closed = True
        base = M.MeshData(pos=[a.pos, b.pos, c.pos, d.pos], faces=[[0, 1, 2, 3]])
        joiner = CV.PatchJoiner(base, 1e-6)
        path = [(base.pos[v], v) for v in (0, 1, 2, 3, 0)]
        for source in (path, path[::-1]):
            for direction, expected in ((1, [3, 0, 1]), (-1, [3, 2, 1])):
                sd = {'c': ring.id, 'a0': d.id, 'a1': b.id, 'dir': direction}
                self.assertEqual(joiner._border(self.P, sd, source)[0], expected)

    def test_generic_joiner_rejects_two_sided_edge(self):
        base = M.MeshData(pos=[V3(0, 0, 0), V3(1, 0, 0), V3(0, 1, 0), V3(0, -1, 0)],
                          faces=[[0, 1, 2], [1, 0, 3]])
        extra = M.MeshData(pos=[*base.pos[:2], V3(0, 0, 1)], faces=[[0, 1, 2]])
        extra.bmap = {(0, 0): 0, (0, 1): 1}
        joined = CV.joinPatch(base, extra, 1e-6)
        self.assertEqual(joined.joined, 0)
        self.assertEqual(max(edges(joined).values()), 2)

    def test_no_unrelated_wall_or_crown(self):
        # An identical column on a different curve must not steal the join.
        duplicate = self.curve(*self.cs[0].anchors)
        self.wall.a = duplicate.id
        T = self.tables()
        self.convert(T)
        self.assertEqual(self.stats['joined'], 0)
        data = CV.buildGroupMesh(self.P, [self.wall], T)
        mesh = M.MeshItem(id=999, type='mesh', parent=self.g.id, name='Crown',
                          srcSurfs=[], srcPatches=[self.pt.id], srcCrowns=[self.wall.id])
        debug = {}
        CV.buildConvMesh(self.P, mesh, T, debug, lambda P, item: data)
        self.assertEqual(debug['patchJoin']['joined'], 0)


if __name__ == '__main__':
    unittest.main(verbosity=2)
