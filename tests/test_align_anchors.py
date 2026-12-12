# SPDX-License-Identifier: GPL-3.0-or-later
"""Align in the Blender adapter without starting bpy. Run with Blender 5.3 bundled Python."""
import math
import os
import sys
import unittest
from types import ModuleType, SimpleNamespace
from unittest.mock import patch

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from hairmesh.core import curves, edit
from hairmesh.core.model import Attachment
from hairmesh.core.vec3 import V3

package = ModuleType('hairmesh.blender')
package.__path__ = [os.path.join(sys.path[0], 'hairmesh', 'blender')]
with patch.dict(sys.modules, {'hairmesh.blender': package}):
    from hairmesh.blender.anchorcoords import align, position


class AlignAnchors(unittest.TestCase):
    def setUp(self):
        self.P = edit.new_project()
        self.root = SimpleNamespace(matrix_world=[[1.2, -2.4, 0, 10], [1.6, 1.8, 0, 8],
                                                 [0, 0, -0.5, -7], [0, 0, 0, 1]])
        self.anchors = [edit.newAnchor(self.P, V3(x, x + 2, -x * 3)) for x in (5, -2, 1)]
        self.a, self.b, self.c = self.anchors
        self.left, self.right = [edit.makeCurve(self.P, None) for _ in range(2)]
        self.left.anchors = [self.a, self.b]
        self.right.anchors = [self.b, self.c]

    def test_align_x_coincident_rounded_anchors_stay_finite(self):
        c = edit.newCurveLook(edit.makeCurve(self.P, None))
        c.anchors = [edit.newAnchor(self.P, V3(x, y, 0)) for x, y in ((0, 0), (1, 0), (2, 1))]
        curves.rebuild_dirty(self.P)
        self.assertIsNotNone(curves.circleThrough(*(a.pos for a in c.anchors)))
        self.assertTrue(align(self.root, self.P, c.anchors[:2], 'LOCAL', 0, 'LAST'))
        curves.rebuild_dirty(self.P)
        self.assertTrue(c.anchors[0].pos.equals(c.anchors[1].pos))
        self.assertTrue(all(math.isfinite(v) for s in c.samples for v in s.p.toArray()))
        self.assertTrue(all(math.isfinite(d) for d in c.arc))
        self.assertGreater(c.arc[-1], 0)
        self.assertIsNone(curves.circleThrough(*(a.pos for a in c.anchors)))

    def test_modes_axes_spaces(self):
        for space in ('WORLD', 'LOCAL'):
            for axis in range(3):
                for mode in ('MIN', 'MAX', 'AVERAGE', 'LAST'):
                    with self.subTest(space=space, axis=axis, mode=mode):
                        self.setUp()
                        old = [position(self.root, a, space) for a in self.anchors]
                        values = [xyz[axis] for xyz in old]
                        target = dict(MIN=min(values), MAX=max(values), LAST=values[-1],
                                      AVERAGE=sum(values) / 3)[mode]
                        selection = [self.b, self.a, self.b, self.c]
                        self.assertTrue(align(self.root, self.P, selection, space, axis, mode))
                        for a, xyz in zip(self.anchors, old):
                            for i, v in enumerate(position(self.root, a, space)):
                                self.assertAlmostEqual(v, target if i == axis else xyz[i], places=12)
                        self.assertIs(self.left.anchors[1], self.right.anchors[0])
                        self.assertEqual(selection, [self.b, self.a, self.b, self.c])
                        self.assertFalse(align(self.root, self.P, selection, space, axis, mode))

    def test_rotated_repeat(self):
        self.root.matrix_world = [[-2.122464080023586, -0.17809310911164258, 0, 0],
                                  [0.3175245827734952, -1.190447125975202, 0, 0],
                                  [0, 0, 1, 0], [0, 0, 0, 1]]
        self.assertTrue(align(self.root, self.P, self.anchors, 'WORLD', 0, 'LAST'))
        self.assertFalse(align(self.root, self.P, self.anchors, 'WORLD', 0, 'LAST'))

    def test_attached_reference(self):
        self.c.att = att = Attachment(c=self.left.id, t=.3)
        self.assertTrue(align(self.root, self.P, self.anchors, 'LOCAL', 0, 'AVERAGE'))
        self.assertEqual([a.pos.x for a in self.anchors], [4 / 3, 4 / 3, 1])
        self.assertTrue(align(self.root, self.P, self.anchors, 'LOCAL', 0, 'LAST'))
        self.assertEqual([a.pos.x for a in self.anchors], [1, 1, 1])
        self.assertIs(self.c.att, att)

    def test_reject_invalid(self):
        before = self.P.rev
        self.assertFalse(align(self.root, self.P, [self.a, self.a], 'LOCAL', 0, 'MIN'))
        self.root.matrix_world[2][2] = 0
        self.assertFalse(align(self.root, self.P, self.anchors, 'WORLD', 0, 'MIN'))
        self.c.pos.y = float('nan')
        self.assertFalse(align(self.root, self.P, self.anchors, 'LOCAL', 0, 'MIN'))
        self.assertEqual(self.P.rev, before)

    def test_no_ui_rounding(self):
        self.a.pos.x = 100.0004
        self.b.pos.x = 100.0
        self.assertTrue(align(self.root, self.P, [self.a, self.b], 'LOCAL', 0, 'LAST'))
        self.assertEqual(self.a.pos.x, 100.0)


if __name__ == '__main__':
    unittest.main(verbosity=2)
