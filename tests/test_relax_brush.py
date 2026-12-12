# SPDX-License-Identifier: GPL-3.0-or-later
"""Relax mode of painted Even Loops. Run with Blender 5.3's bundled Python."""
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from hairmesh.core import convert, curves, edit, groups, hairmesh_io, relax, rowhist, rows, scene, shell, surfaces, topology, walls
from hairmesh.core.density import MASK_N
from hairmesh.core.vec3 import V3


class RelaxBrush(unittest.TestCase):
    def setUp(self):
        P = self.P = edit.new_project()
        self.parent = groups.createGroup(P, None, 'Parent')
        self.g = groups.createGroup(P, self.parent.id, 'Wall')
        self.a, self.b = [edit.makeCurve(P, self.g.id) for _ in range(2)]
        self.T = {}
        for x, c in enumerate((self.a, self.b)):
            c.anchors = [edit.newAnchor(P, V3(x, y)) for y in ((0, 1) if not x else (1, 0))]
            self.T[c.id] = SimpleNamespace(rows=[V3(x, y) for y in (0, 0.1, 0.4, 0.9, 1)],
                                           comp=SimpleNamespace(n=2, cent=[V3()] * 5))
        curves.rebuild_dirty(P)
        self.wall = walls.makeSurface(P, self.a, self.b)
        self.wall.p.update(segs=4, bulge=0)
        self.base = self.grid()
        self.k = topology.addEvens(P, [self.parent.id], {'relax': True})[0][0]
        self.k.mask = {c.id: [1.0] * MASK_N for c in (self.a, self.b)}

    def grid(self):
        return surfaces.surfaceData(self.P, self.wall, self.T)

    @staticmethod
    def coords(grid):
        return [p.toArray() for p in grid.pos]

    def test_border_and_strength(self):
        original = hairmesh_io.snapshot(self.P)
        for strength in (0, 0.25, 1):
            self.k.p['str'] = strength
            result = self.grid()
            self.assertEqual(result.faces, self.base.faces)
            self.assertEqual(len(result.pos), 25)
            for i, p in enumerate(result.pos):
                row, col = divmod(i, 5)
                q = self.base.pos[i]
                if row in (0, 4) or col in (0, 4):
                    self.assertEqual(p.toArray(), q.toArray())
                else:
                    self.assertAlmostEqual(p.y, q.y + (row / 4 - q.y) * strength)
        self.assertEqual(hairmesh_io.snapshot(self.P), original)

    def test_short_legacy_mask_keeps_fixed_arc_domain(self):
        self.k.mask = {self.a.id: [1.0]}
        path = self.T[self.a.id].rows
        self.assertEqual(relax._weights(self.a, path, self.k.mask), [1, 0, 0, 0, 0])
        sample = V3(0, 0.5 / (MASK_N - 1))
        self.assertAlmostEqual(relax._weights(self.a, [sample], self.k.mask)[0], 0.5)
        self.assertEqual(self.coords(self.grid()), self.coords(self.base))
        self.assertEqual(self.k.mask, {self.a.id: [1.0]})

    def test_mask_arc_reversed_and_cross_wall_interpolation(self):
        # Only B is painted. Its y=0.1 is at 90% on the original, reversed curve.
        self.k.mask = {self.b.id: [float(i > 0.8 * (MASK_N - 1)) for i in range(MASK_N)]}
        result = self.grid()
        for j in range(1, 4):
            self.assertAlmostEqual(result.pos[5 + j].y, 0.1 + j / 4 * 0.1)
        self.assertEqual(self.coords(result)[10:], self.coords(self.base)[10:])
        for table in self.T.values():
            table.rows.reverse()
        self.assertAlmostEqual(self.grid().pos[17].y, 0.15)

    def test_off_hidden_empty_nearest_and_single_segment(self):
        for flag in ('off', 'hidden', 'empty', 'classic'):
            self.k.visible = flag != 'hidden'
            self.k.p.update(off=flag == 'off', relax=flag != 'classic')
            mask = self.k.mask
            if flag == 'empty':
                self.k.mask = None
            self.assertEqual(self.coords(self.grid()), self.coords(self.base))
            self.k.mask = mask
        self.k.p['relax'] = True
        self.assertNotEqual(self.coords(self.grid()), self.coords(self.base))
        topology.addEvens(self.P, [self.g.id])
        self.assertEqual(self.coords(self.grid()), self.coords(self.base))
        self.wall.p['segs'] = 1
        self.assertEqual(len(self.grid().pos), 10)

    def test_mode_reuses_mask_and_excludes_shell_parts(self):
        self.assertEqual(shell.evenParts(None, self.k), [])
        mask = self.k.mask
        for defaults, expected in (({'relax': False, 'str': 0.2}, False), ({'relax': True}, True),
                                   ({'str': 0.2}, True)):
            k = topology.addEvens(self.P, [self.parent.id], defaults)[0][0]
            self.assertIs(k, self.k)
            self.assertIs(k.mask, mask)
            self.assertEqual(k.p, {'str': 0.2, 'relax': expected})
        self.assertEqual(len(self.P.evens()), 1)

    def test_twin_and_convert_lock_grid(self):
        self.wall.p.update(bulge=0.1, b2on=True, b2segs=2)
        twin = surfaces.twinWall(self.wall)
        for sf in (self.wall, twin):
            d = surfaces.surfaceData(self.P, sf, self.T)
            self.assertAlmostEqual(d.pos[sf.p['segs'] + 2].y, 0.25)
        grid = convert.lockGrid(self.P, [self.wall, twin], self.T)
        self.assertEqual((grid.R, grid.M), (5, 6))
        self.assertAlmostEqual(grid.pos[7].y, 0.25)
        self.assertAlmostEqual(grid.pos[11].y, 0.25)

    def test_partial_mask_cannot_reverse_rows(self):
        for table in self.T.values():
            for p, y in zip(table.rows, (0, 0.01, 0.02, 0.03, 1)):
                p.y = y
        for cid in self.k.mask:
            self.k.mask[cid] = [1.0, 1.0] + [0.001] * (MASK_N - 2)
        column = [p.y for p in self.grid().pos[2::5]]
        self.assertTrue(all(a < b for a, b in zip(column, column[1:])))
        self.assertGreater(column[1], 0.01)

    def test_fold_guard_and_original_polyline(self):
        for table in self.T.values():
            table.rows[2].z = 0.4
        self.k.visible = False
        initial = self.grid().pos
        self.k.visible = True
        moved = self.grid().pos
        self.assertTrue(relax._unfolded(initial, moved, 5))
        self.assertGreater(moved[7].distanceTo(initial[7]), 0.01)
        self.assertAlmostEqual(moved[7].distanceTo(initial[7]) + moved[7].distanceTo(initial[12]),
                               initial[7].distanceTo(initial[12]))
        folded = initial.copy()
        folded[7] = V3(0.5, -1)
        self.assertFalse(relax._unfolded(initial, folded, 5))

    def test_live_row_tables_keep_counts_and_reduce_spacing_error(self):
        groups.setGroupConv(self.P, self.g, 'step', 0.14)
        for x, c in enumerate((self.a, self.b)):
            c.anchors = [edit.newAnchor(self.P, V3(x, y, z)) for y, z in
                         ((0, 0), (0.3, 0), (0.5, 0.3), (1.4, 0.1), (2, 0))]
            c.dirty = True
        curves.rebuild_dirty(self.P)
        metrics = []
        for visible in (False, True):
            self.k.visible = visible
            self.T = rows.buildRowTables(self.P).T
            column = self.grid().pos[2::5]
            gaps = [p.distanceTo(q) for p, q in zip(column, column[1:])]
            mean = sum(gaps) / len(gaps)
            metrics.append((len(gaps), sum((gap - mean) ** 2 for gap in gaps)))
        self.assertEqual(metrics[0][0], metrics[1][0])
        self.assertLess(metrics[1][1], metrics[0][1])

    def test_snapshot_undo_fingerprints(self):
        def state():
            sig = scene.tables_signature(self.P)
            return sig, rowhist.component_fp(self.P, [self.a, self.b], sig, rowhist.global_part(self.P, sig), {})
        before, fp = state()
        copy = hairmesh_io.project_from_dict(hairmesh_io.project_to_dict(self.P), load=False)
        self.assertEqual(copy.items[self.k.id].p, self.k.p)
        self.assertEqual(copy.items[self.k.id].mask, self.k.mask)
        for key, value in (('relax', False), ('str', 0.5)):
            previous = self.k.p[key]
            self.k.p[key] = value
            after, new = state()
            self.assertNotEqual(fp, new)
            self.assertEqual(set(scene.signature_changes(before, after, self.P)), {self.a.id, self.b.id})
            self.k.p[key] = previous
            self.assertEqual(state()[1], fp)
        self.k.mask[self.a.id][20] = 0
        self.assertNotEqual(state()[1], fp)


if __name__ == '__main__':
    unittest.main()
