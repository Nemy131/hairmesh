# SPDX-License-Identifier: GPL-3.0-or-later
"""Run with the Python bundled with Blender 5.3."""
from pathlib import Path
from struct import pack, unpack
import sys
from types import SimpleNamespace
import unittest

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from hairmesh.core import convert as CV, edit, groups, model, walls
from hairmesh.core.topology_check import inspect
from hairmesh.core.vec3 import V3


def panel(x, owner, width=1, reverse=False):
    points = [V3(x, 0), V3(x + width, 0), V3(x + width, 1), V3(x, 1)]
    return points, [(3, 2, 1, 0) if reverse else (0, 1, 2, 3)], [owner]


class TopologyCheck(unittest.TestCase):
    def setUp(self):
        self.P = edit.new_project()
        self.g = groups.createGroup(self.P, None, 'Check')

    def report(self, *meshes):
        return inspect(self.P, meshes, {}, {}, {})

    def curve(self, x, ys=(0, 1)):
        c = edit.makeCurve(self.P, self.g.id)
        c.anchors = [edit.newAnchor(self.P, V3(x, y)) for y in ys]
        return c

    def test_open_and_near_coincident_edges(self):
        r = self.report(panel(0, 10), panel(1 - 2e-7, 11))
        self.assertEqual((r.issues, r.open_edges), ([], 6))
        r = self.report(panel(0, 10), panel(1.001, 11))
        self.assertEqual((r.issues, r.open_edges), ([], 8))

    def test_flip(self):
        r = self.report(panel(0, 10), panel(1, 11, reverse=True))
        self.assertEqual([(i.kind, i.owners) for i in r.issues], [('FLIP', (10, 11))])
        self.assertEqual(len(r.issues[0].points), 2)

    def test_join(self):
        third = ([V3(1, 0), V3(1, 1), V3(1, 0, 1)], [(0, 1, 2)], [12])
        r = self.report(panel(0, 10), panel(1, 11), third)
        self.assertEqual([(i.kind, i.owners) for i in r.issues], [('JOIN', (10, 11, 12))])

    def test_overlap(self):
        for reverse in (True, False):
            r = self.report(panel(0, 10), panel(0, 11, reverse=reverse))
            self.assertEqual([(i.kind, i.owners) for i in r.issues], [('OVERLAP', (10, 11))])
            self.assertEqual(r.issues[0].points[0], r.issues[0].points[-1])

    def test_partial_overlap_and_contact(self):
        for shift in (0.5, 1.0, 1.5):
            r = self.report(panel(0, 10), panel(shift, 11))
            self.assertEqual([i.kind for i in r.issues], ['OVERLAP'] if shift < 1 else [])
        # A small polygon inside a much larger one, and a parallel sheet above it.
        small = panel(0.1, 11, width=0.1)
        for p in small[0]:
            p.y = 0.1 + p.y * 0.1
        self.assertEqual([i.kind for i in self.report(small, panel(0, 10)).issues], ['OVERLAP'])
        for p in small[0]:
            p.z += 0.0001
        self.assertFalse(self.report(small, panel(0, 10)).issues)
        # Slanted edge contact in a plane that is not axis-aligned.
        a, b, c, d = V3(), V3(1, 0, 1), V3(1, 1, 2), V3(0, 1, 1)
        r = self.report(([a, b, c, d], [(0, 1, 2), (0, 2, 3)], [10, 11]))
        self.assertFalse(r.issues)

    def test_collapsed_quad_and_triangle(self):
        r = self.report(panel(0, 10, width=1e-7))
        self.assertEqual([i.kind for i in r.issues], ['QUAD'])
        r = self.report(([V3(), V3(0, 1), V3(1e-7, 1)], [(0, 1, 2)], [11]))
        self.assertEqual([i.kind for i in r.issues], ['JOIN'])

    def test_quad(self):
        folded = panel(0, 10)
        folded[0][2].set(0.2, 0.2, 0)
        for mesh in (folded, panel(0, 10, width=0.01)):
            self.assertEqual([i.kind for i in self.report(mesh).issues], ['QUAD'])
        tip = panel(0, 10)
        tip[0][2].copy(tip[0][3])
        self.assertFalse(self.report(tip).issues)

    def test_mirror(self):
        sf = walls.makeSurface(self.P, self.curve(1), self.curve(2))
        self.g.sym = {'on': True, 'axis': 'x'}
        self.P.S.center.x = 0.25
        first = panel(1, sf.id)
        second = ([CV.mirrorPt(self.P, p, 'x') for p in first[0]], [(3, 2, 1, 0)], [sf.id])
        self.assertEqual([i.kind for i in self.report(first).issues], ['MIRROR'])
        self.assertFalse(self.report(first, second).issues)
        second[0][1].z = 0.01
        self.assertIn('MIRROR', [i.kind for i in self.report(first, second).issues])
        self.g.sym['on'] = False
        self.assertFalse(self.report(first).issues)

    def test_mirror_requires_reversed_cyclic_order(self):
        sf = walls.makeSurface(self.P, self.curve(1), self.curve(2))
        self.g.sym = {'on': True, 'axis': 'x'}
        first = panel(1, sf.id)
        for ring in ((1, 0, 3, 2), (0, 1, 2, 3)):
            second = ([CV.mirrorPt(self.P, p, 'x') for p in first[0]], [ring], [sf.id])
            kinds = [i.kind for i in self.report(first, second).issues]
            self.assertEqual(kinds, [] if ring[0] else ['MIRROR', 'MIRROR'])

    def test_mirror_roundoff_does_not_relax_other_axes(self):
        sf = walls.makeSurface(self.P, self.curve(1), self.curve(2))
        self.g.sym = {'on': True, 'axis': 'x'}
        self.P.S.scale = 1
        self.P.S.center.x = 100.0004
        first = panel(101.1238, sf.id)
        second = ([CV.mirrorPt(self.P, p, 'x') for p in first[0]], [(2, 1, 0, 3)], [sf.id])
        for p in first[0] + second[0]:
            p.x = unpack('f', pack('f', p.x))[0]
        self.assertFalse(self.report(first, second).issues)
        second[0][0].z += 3e-6
        self.assertIn('MIRROR', [i.kind for i in self.report(first, second).issues])

    def test_shared_curve_wall_gap(self):
        a, b, c = (self.curve(x) for x in range(3))
        left = walls.makeSurface(self.P, a, b)
        right = walls.makeSurface(self.P, b, c)
        T = {curve.id: SimpleNamespace(rows=[v.pos for v in curve.anchors]) for curve in (a, b, c)}
        for delta in (0, 0.05):
            meshes = [panel(0, left.id), panel(1 + delta, right.id)]
            grids = {owner: model.MeshData(pos=[pos[i] for i in (0, 1, 3, 2)])
                     for pos, _, (owner,) in meshes}
            r = inspect(self.P, meshes, grids, {}, T)
            self.assertEqual(r.open_edges, 6)
            self.assertEqual([i.kind for i in r.issues], ['GAP'] if delta else [])

    def test_patch_shared_route_excludes_complementary_arc(self):
        c = self.curve(1, (0, 0.5, 1, 1.5))
        c.anchors.append(c.anchors[0])
        c.closed = True
        a, b = c.anchors[0].id, c.anchors[2].id
        p, q = [edit.addItem(self.P, 'patch', self.g.id, {'sides': [sd]}) for sd in
                ({'c': c.id, 'a0': a, 'a1': b, 'dir': 1},
                 {'c': c.id, 'a0': b, 'a1': a, 'dir': -1})]
        first = panel(0, p.id)
        second = ([V3(1, 1), V3(1, 0.5), V3(1, 0), V3(2, 0), V3(2, 1)],
                  [(0, 1, 2, 3, 4)], [q.id])
        d = model.MeshData(pos=first[0])
        d.bmap = {(0, 0): 1, (0, 1): 2}
        e = model.MeshData(pos=second[0])
        e.bmap = {(0, i): i for i in range(3)}
        for direction in (-1, 1):
            q.sides[0]['dir'] = direction
            r = inspect(self.P, [first, second], {}, {p.id: d, q.id: e}, {})
            self.assertEqual([i.kind for i in r.issues], ['GAP'] if direction < 0 else [])

    def test_shared_end_rows_require_both_anchor_ids(self):
        a, b = self.curve(0), self.curve(1)
        c, d = self.curve(1, (2, 1)), self.curve(0, (2, 1))
        c.anchors[-1] = b.anchors[-1]
        first = walls.makeSurface(self.P, a, b)
        second = walls.makeSurface(self.P, c, d)
        second.p['segs'] = 2
        mesh = panel(0, first.id)
        upper = [V3(x, y) for y in (1, 2) for x in (1, 0.5, 0)]
        grids = {first.id: model.MeshData(pos=[mesh[0][i] for i in (0, 1, 3, 2)]),
                 second.id: model.MeshData(pos=upper)}
        meshes = [mesh, (upper, [(1, 0, 3, 4), (2, 1, 4, 5)], [second.id] * 2)]
        for both in (False, True):
            if both:
                d.anchors[-1] = a.anchors[-1]
            T = {v.id: SimpleNamespace(rows=sorted((p.pos for p in v.anchors), key=lambda p: p.y))
                 for v in (a, b, c, d)}
            r = inspect(self.P, meshes, grids, {}, T)
            self.assertEqual([i.kind for i in r.issues], ['GAP'] if both else [])
            self.assertEqual(r.open_edges, 7 if both else 10)

    def test_patch_partial_reversed_run_and_subdivision(self):
        c = self.curve(1, (0, 0.5, 1))
        sf = walls.makeSurface(self.P, c, self.curve(0))
        sd = {'c': c.id, 'a0': c.anchors[-1].id, 'a1': c.anchors[1].id}
        pt = edit.addItem(self.P, 'patch', self.g.id, {'sides': [sd]})
        T = {c.id: SimpleNamespace(rows=[v.pos for v in c.anchors])}
        grid = model.MeshData(pos=[V3(x, y) for y in (0, 0.5, 1) for x in (1, 0)])
        mesh = (grid.pos, [(1, 0, 2, 3), (3, 2, 4, 5)], [sf.id] * 2)
        for ys in ((1, 0.5), (1, 0.7), (1, 0.75, 0.5)):
            data = model.MeshData(pos=[V3(1, y) for y in ys] + [V3(2, 0.5), V3(2, 1)])
            data.bmap = {(0, i): i for i in range(len(ys))}
            pt.match = len(ys) == 2
            patch = (data.pos, [tuple(range(len(data.pos)))], [pt.id])
            r = inspect(self.P, [mesh, patch], {sf.id: grid}, {pt.id: data}, T)
            self.assertEqual([i.kind for i in r.issues], [] if ys == (1, 0.5) else ['GAP'])
            self.assertEqual(r.open_edges, 8)
            self.assertFalse(inspect(self.P, [mesh], {sf.id: grid}, {pt.id: data}, T).issues)


if __name__ == '__main__':
    unittest.main()
