# SPDX-License-Identifier: GPL-3.0-or-later
"""fork.29: profile editor tools in frame pixels and profile units."""
from copy import deepcopy
import math
from pathlib import Path
import sys
import unittest

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from hairmesh.core import profedit as PE


def all_points(Ps, glue=True):
    return PE.transform_start(Ps, [(k, i) for k, pts in enumerate(Ps) for i in range(len(pts))], glue)


class ProfileTools(unittest.TestCase):
    def points(self, actual, expected):
        self.assertEqual(len(actual), len(expected))
        for (x, y), (a, b) in zip(actual, expected):
            self.assertAlmostEqual(x, a, places=12)
            self.assertAlmostEqual(y, b, places=12)

    def test_box_across_frames(self):
        a = [[0, 0], [0.6, 0], [0.6, 0], [0, 0.6]]
        b = [[-0.6, -0.6], [0.6, 0], [0, 0]]
        # One box, frame origins 252 px apart. The corners include the points on them.
        picked = [(0, i) for i in PE.box_points(a, 371, 141, 119, 94)]
        picked += [(1, i) for i in PE.box_points(b, -133, 94, 119, 141)]
        self.assertEqual(picked, [(0, 0), (0, 1), (0, 2), (1, 0), (1, 2)])
        before = [(1, 2), (1, 1), (0, 3), (0, 1)]
        self.assertEqual(PE.box_select(before, picked * 2, 'new'), picked)
        self.assertEqual(PE.box_select(before, picked, 'add'), before + [(0, 0), (0, 2), (1, 0)])
        self.assertEqual(PE.box_select(before, picked, 'sub'), [(1, 1), (0, 3)])
        self.assertEqual(PE.box_select(before, [], 'new'), [])

    def test_runs_and_start(self):
        pts = [[-1, 0], [1, 0], [1, 0], [0, 0.9], [-1, 0]]
        self.assertEqual(PE.runs(pts, True), [[4, 0], [1, 2], [3]])
        self.assertEqual(PE.runs(pts, False), [[0], [1], [2], [3], [4]])
        self.assertEqual(PE.runs([[0, 0]] * 3, True), [[0, 1, 2]])
        self.assertEqual(PE.runs([], True), [])
        Ps = [pts, [[0, 0]]]
        sel = [(0, 2), (0, 3), (0, 1), (0, -1), (1, 1), (-1, 0), (2, 0)]
        tf = PE.transform_start(Ps, sel, True)
        self.assertEqual(tf, {0: {'runs': [[1, 2], [3]], 'start': {1: [1, 0], 2: [1, 0], 3: [0, 0.9]},
                                  'centre': (0.5, 0.45)}})
        self.assertTrue(PE.turns(tf))
        self.assertFalse(PE.turns(PE.transform_start(Ps, [(0, 1), (0, 2), (1, 0)], True)))
        self.assertTrue(PE.turns(PE.transform_start(Ps, [(0, 1), (0, 2)], False)))
        PE.translate(Ps, PE.transform_start(Ps, [(0, 0)], False), 0.1, 0)
        self.assertEqual(pts[4], [-1, 0])

    def test_translate_cut_together_and_restore(self):
        Ps = [[[0, 0], [0, 0], [-1, 0.8]], [[1, -1], [0, 0]]]
        before = deepcopy(Ps)
        tf = PE.transform_start(Ps, [(0, 1), (0, 2), (1, 0)], True)
        dx, dy = PE.translate(Ps, tf, 1, 1)
        self.points([(dx, dy)], [(0.2, 0.3)])
        self.points(Ps[0], [[0.2, 0.3], [0.2, 0.3], [-0.8, 1.1]])
        self.points(Ps[1], [[1.2, -0.7], [0, 0]])
        self.assertFalse(PE.unchanged(Ps, tf))
        PE.translate(Ps, tf, -2, -2)
        self.points(Ps[0], [[-0.2, -0.1], [-0.2, -0.1], [-1.2, 0.7]])
        PE.translate(Ps, tf, 0, 0)
        self.assertEqual(Ps, before)
        Ps[0][0][0] += 1e-10
        self.assertTrue(PE.unchanged(Ps, tf))
        self.assertFalse(PE.unchanged(Ps, tf, 0))
        self.assertEqual(list(PE.changed_points(Ps, tf)), [(0, 0)])
        PE.restore(Ps, tf)
        self.assertEqual(Ps, before)

    def test_changed_points_only_includes_moved_coordinates(self):
        original = [[[0, 0], [0, 0], [1, 0]], [[0, 1], [0, -1]]]
        work = deepcopy(original)
        tf = all_points(work)
        PE.scale_by(work, tf, 0.5, 'X')
        self.assertEqual(list(PE.changed_points(work, tf)), [(0, 0), (0, 1), (0, 2)])
        PE.scale_by(work, tf, 1, 'X')
        self.assertEqual(list(PE.changed_points(work, tf)), [])

    def test_axes_negative_scale_and_common_cut(self):
        Ps = [[[-0.5, 0], [-0.5, 0], [0.5, 0.5]], [[0, -0.5], [1, 0.5]]]
        tf = all_points(Ps)
        self.assertAlmostEqual(PE.scale_by(Ps, tf, 8, None), 1.4)
        self.points(Ps[0], [[-0.7, -0.1], [-0.7, -0.1], [0.7, 0.6]])
        self.points(Ps[1], [[-0.2, -0.7], [1.2, 0.7]])
        self.assertAlmostEqual(PE.scale_by(Ps, tf, -5, 'X'), -1.4)
        self.points(Ps[1], [[1.2, -0.5], [-0.2, 0.5]])
        self.assertAlmostEqual(PE.scale_by(Ps, tf, 5, 'Y'), 2.2)
        self.points(Ps[1], [[0, -1.1], [1, 1.1]])
        self.assertEqual(PE.scale_by(Ps, tf, -0.001, None), -0.01)
        self.assertEqual(PE.scale_by(Ps, tf, 0, None), 0.01)
        self.points(Ps[0], [[-0.005, 0.2475], [-0.005, 0.2475], [0.005, 0.2525]])

    def test_pointer_scale_at_pivot(self):
        original = [[[-0.41, 0.13], [0.41, -0.13]]]
        for ui in (1, 1.25, 1.5):
            for distance in (0, 0.5, 12):
                with self.subTest(ui=ui, distance=distance):
                    Ps = deepcopy(original)
                    tf = all_points(Ps)
                    c = tuple(v * ui for v in PE.to_screen(tf[0]['centre']))
                    m = (c[0] + distance, c[1])
                    d0 = max(math.dist(m, c), 1)
                    f = PE.pointer_scale(m, c, d0)
                    self.assertEqual(f, 1)
                    PE.scale_by(Ps, tf, f, 'X')
                    self.assertEqual(Ps, original)
                    self.assertEqual(PE.pointer_scale((c[0] + 6, c[1]), c, d0), 6 / d0)

    def test_rotate_separate_centres(self):
        Ps = [[[0, 0], [0, 0], [1, 0]], [[-1, 0], [-1, 0.4]]]
        tf = all_points(Ps)
        self.assertEqual(PE.rotate(Ps, tf, math.pi / 2), math.pi / 2)
        self.points(Ps[0], [[0.5, -0.5], [0.5, -0.5], [0.5, 0.5]])
        self.points(Ps[1], [[-0.8, 0.2], [-1.2, 0.2]])
        PE.rotate(Ps, tf, -math.pi / 2)
        self.points(Ps[1], [[-1.2, 0.2], [-0.8, 0.2]])

    def test_typed_90_after_9_and_snap(self):
        Ps = [[[-1.2, 0], [1.2, 0]], [[0, -0.6], [0, 0.6]]]
        tf = all_points(Ps)
        self.assertEqual(PE.rotate(Ps, tf, math.radians(9)), math.radians(9))
        edge = math.asin(11 / 12)
        self.assertAlmostEqual(PE.rotate(Ps, tf, math.pi / 2), edge)
        self.points(Ps[0], [[-math.sqrt(0.23), -1.1], [math.sqrt(0.23), 1.1]])
        self.points(Ps[1], [[0.55, -math.sqrt(0.23) / 2], [-0.55, math.sqrt(0.23) / 2]])
        self.assertAlmostEqual(PE.rotate(Ps, tf, -5 * math.pi / 2), -math.tau - edge)
        self.assertAlmostEqual(PE.rotate(Ps, tf, -math.pi / 2, math.radians(5)), math.radians(-65))
        self.assertEqual(PE.rotate(Ps, tf, math.pi), math.pi)       # fits again beyond the gap

    def test_last_fitting_arc_and_full_turn(self):
        Ps = [[[-0.9, -0.9], [0.9, 0.9]]]
        tf = all_points(Ps)
        expected = 3 * math.pi / 4 - math.acos(1.2 / math.hypot(0.9, 0.9))
        self.assertAlmostEqual(PE.rotate(Ps, tf, 3 * math.pi / 4), expected)
        self.points(Ps[0], [[1.2, -math.sqrt(0.18)], [-1.2, math.sqrt(0.18)]])
        Ps = [[[-1.2, -1.1], [1.2, 1.1]]]
        tf = all_points(Ps)
        self.assertEqual(PE.rotate(Ps, tf, math.tau + 0.1), math.tau)
        self.assertTrue(PE.unchanged(Ps, tf, 0))

    def test_nearly_glued_and_exact_identities(self):
        Ps = [[[0.13, 0.2], [0.1300000001, 0.2], [0.8, 0.13]]]
        before = deepcopy(Ps)
        tf = all_points(Ps)
        for op, change, identity in [(PE.translate, (0.1, 0), (0, 0)), (PE.rotate, (0.3,), (0,)),
                                     (PE.rotate, (0.3,), (-math.tau,)), (PE.scale_by, (0.6, None), (1, None))]:
            op(Ps, tf, *change)
            self.assertEqual(Ps[0][0], Ps[0][1])
            self.assertIsNot(Ps[0][0], Ps[0][1])
            op(Ps, tf, *identity)
            self.assertEqual(Ps, before)

    def test_imported_outside(self):
        Ps = [[[-1.4, 0], [1.4, 0]]]
        tf = all_points(Ps)
        self.assertEqual(PE.translate(Ps, tf, 3, 0.2), (0, 0.2))
        self.points(Ps[0], [[-1.4, 0.2], [1.4, 0.2]])
        self.assertEqual(PE.scale_by(Ps, tf, 2, None), 1)
        self.assertEqual(PE.scale_by(Ps, tf, -2, None), -1.2 / 1.4)
        self.assertEqual(PE.rotate(Ps, tf, 0.1), 0.1)
        self.assertLess(Ps[0][0][0], -1.2)
        self.assertAlmostEqual(PE.rotate(Ps, tf, math.pi / 2), math.asin(11 / 14))
        start = [[1.5, -1.3]]
        pts = deepcopy(start)
        PE.brush_move(pts, start, {0: 1}, 1, -1, True)
        self.assertEqual(pts, start)
        PE.brush_move(pts, start, {0: 1}, -0.1, 0.1, True)
        self.points(pts, [[1.4, -1.2]])

    def test_brush_falloff_and_weighted_cut(self):
        pts = [[0, 0], [0.3, 0], [0.45, 0], [0, -0.6], [1, 0]]
        self.assertEqual(PE.brush_weights(pts, 119, 94, 47, 0.5), {0: 1, 1: 1, 2: 0.5})
        start = [[0, 0], [0, 0], [1, 0], [0, 1], [0.5, 0]]
        pts = deepcopy(start)
        w = {0: 1, 1: 1, 2: 0.5, 3: 0.25}
        PE.brush_move(pts, start, w, 2, 2, True)
        self.points(pts, [[0.4, 0.4], [0.4, 0.4], [1.2, 0.2], [0.1, 1.1], [0.5, 0]])
        PE.brush_move(pts, start, w, -0.1, 0, True)
        self.points(pts, [[-0.1, 0], [-0.1, 0], [0.95, 0], [-0.025, 1], [0.5, 0]])
        PE.brush_move(pts, start, w, 0, 0, True)
        self.assertEqual(pts, start)

    def test_nonfinite_point_isolated(self):
        for bad in ([math.nan, 0], [0, math.inf], [-math.inf, 0]):
            original = [bad, [0.5, 0], [0, 0.5], [-0.5, 0]]
            for glue in (True, False):
                for tool in ('G', 'R', 'S', 'move', 'smooth'):
                    with self.subTest(bad=bad, glue=glue, tool=tool):
                        pts = deepcopy(original)
                        untouched = pts[0]
                        if tool in ('G', 'R', 'S'):
                            tf = all_points([pts], glue)
                            self.assertNotIn(0, tf[0]['start'])
                            if tool == 'G':
                                PE.translate([pts], tf, 0.1, 0.1)
                            elif tool == 'R':
                                PE.rotate([pts], tf, 0.3)
                            else:
                                PE.scale_by([pts], tf, 1.2, None)
                        elif tool == 'move':
                            weights = PE.brush_weights(original, 119, 94, 100, 1)
                            self.assertNotIn(0, weights)
                            PE.brush_move(pts, original, weights, 0.1, 0.1, glue)
                        else:
                            PE.brush_smooth(pts, 119, 94, 100, 1, 0.5, glue)
                            self.assertEqual(pts[1::2], original[1::2])
                        self.assertIs(pts[0], untouched)
                        self.assertEqual(pts[0], bad)
                        self.assertTrue(all(math.isfinite(v) for p in pts[1:] for v in p))
                        self.assertNotEqual(pts[2], original[2])

    def test_unchanged_nonfinite_stroke(self):
        tf = {0: {'start': {0: [math.nan, math.inf], 1: [-math.inf, 0]}}}
        pts = [[float('nan'), math.inf], [-math.inf, 0]]
        self.assertTrue(PE.unchanged([pts], tf))
        self.assertEqual(list(PE.changed_points([pts], tf)), [])
        for i, a, value in [(0, 0, 0), (0, 1, -math.inf), (1, 0, math.nan), (1, 1, 0.1)]:
            changed = deepcopy(pts)
            changed[i][a] = value
            self.assertFalse(PE.unchanged([changed], tf))

    def test_simultaneous_smoothing(self):
        pts = [[0, 0], [1, 0], [0, 1], [0, 0]]
        self.assertTrue(PE.brush_smooth(pts, 119, 94, 100, 1, 0.5, True))
        self.points(pts, [[0.25, 0.25], [0.5, 0.25], [0.25, 0.5], [0.25, 0.25]])
        pts = [[0, 0], [0, 0], [1, 0]]
        self.assertFalse(PE.brush_smooth(pts, 119, 94, 100, 1, 1, True))
        self.assertFalse(PE.brush_smooth(pts, 0, 0, 10, 1, 1, False))
        self.assertTrue(PE.brush_smooth(pts, 139, 94, 40, 0, 0.2, False))
        self.points(pts, [[0.05, 0], [0.05, 0], [1, 0]])

    def test_keys(self):
        typed = ''
        for ch, expected in zip(['BACK', '-', '.', '.', '2', '5', '-', 'BACK', 'BACK'],
                                ['', '-', '-.', '-.', '-.2', '-.25', '.25', '.2', '.']):
            typed = PE.type_key(typed, ch)
            self.assertEqual(typed, expected)
        for s in ('', '-', '.', '-.'):
            self.assertIsNone(PE.typed_value(s))
        self.assertEqual(PE.typed_value('-.25'), -0.25)
        self.assertEqual(PE.typed_value('0'), 0)
        self.assertEqual(PE.snap_to(0.24, 0.05), 0.25)
        self.assertEqual(PE.snap_to(-17, 5), -15)
        self.assertAlmostEqual(PE.snap_to(1.26, 0.1), 1.3)
        self.assertEqual(PE.snap_to(1.26, 0), 1.26)

    def test_drag_selected_glued_pair(self):
        sel = [(0, 0), (0, 1), (0, 2)]
        for ctrl, glue, group, others in [(True, True, [0], [2]), (False, True, [0, 1], [2]),
                                           (True, False, [0], [1, 2])]:
            with self.subTest(ctrl=ctrl, glue=glue):
                pts = [[0, 0], [0, 0], [0.5, 0.2], [-0.5, 0]]
                actual = PE.drag_group(pts, sel, 0, 0, ctrl, glue)
                self.assertEqual(actual, (group, others))
                start = PE.drag_start(pts, 0, others)
                PE.move_many(pts, 0, *actual, start, *PE.to_screen([0.3, 0.1]), False, ctrl, glue)
                neighbour = [0, 0] if ctrl and glue else [0.3, 0.1]
                self.points(pts, [[0.3, 0.1], neighbour, [0.8, 0.3], [-0.5, 0]])

    def test_old_drag(self):
        pts = [[0, 0], [0, 0], [0.9, -1], [-0.4, 0.4]]
        start = PE.drag_start(pts, 0, [2])
        q = PE.move_many(pts, 0, [0, 1], [2], start, 166, 141, False, False)
        self.points([q], [[0.3, -0.1]])
        self.points(pts, [[0.3, -0.1], [0.3, -0.1], [1.2, -1.1], [-0.4, 0.4]])
        PE.move_many(pts, 0, [0, 1], [2], start, 90, 63, True, False)
        self.points(pts, [[-0.4, 0.4], [-0.4, 0.4], [0.5, -0.6], [-0.4, 0.4]])


if __name__ == '__main__':
    unittest.main()
