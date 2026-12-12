# SPDX-License-Identifier: GPL-3.0-or-later
"""Run with Blender 5.3's bundled Python. No bpy or open scene required."""
import os
import sys
import unittest
from types import ModuleType
from unittest.mock import patch

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from hairmesh.core import anchorcoords as AC, edit
from hairmesh.core.model import Attachment
from hairmesh.core.vec3 import V3


class AnchorTransform(unittest.TestCase):
    def setUp(self):
        self.P = P = edit.new_project()
        self.a, self.b, self.c, self.d = [edit.newAnchor(P, V3(i, i + 1, i + 2)) for i in range(4)]
        self.left, self.right, self.other = [edit.makeCurve(P, None) for _ in range(3)]
        self.left.anchors = [self.a, self.b]
        self.right.anchors = [self.b, self.c]
        self.other.anchors = [self.d, edit.newAnchor(P, V3(6, 7, 8))]
        for curve in P.curves():
            curve.dirty = False
        self.rev = P.rev

    def test_absolute_input_uses_rna_precision(self):
        # Load the coordinate adapter without running the UI package's bpy registration imports.
        package = ModuleType('hairmesh.blender')
        package.__path__ = [os.path.join(sys.path[0], 'hairmesh', 'blender')]
        with patch.dict(sys.modules, {'hairmesh.blender': package}):
            from hairmesh.blender.anchorcoords import set_axis
        self.a.pos.x = 100.0004
        self.assertTrue(set_axis(None, self.P, [self.a], 'LOCAL', 0, 100.0))
        self.assertEqual(self.a.pos.x, 100.0)
        self.a.pos.x = 100.0000001
        self.assertFalse(set_axis(None, self.P, [self.a], 'LOCAL', 0, 100.0))
        self.assertEqual(self.a.pos.x, 100.0000001)
        self.assertEqual(self.P.rev, self.rev + 1)

    def test_shared_point_and_group_offset(self):
        old = self.b.pos
        self.assertTrue(AC.translate(self.P, [self.b, self.a, self.b], (1, -2, 4)))
        self.assertIs(old, self.right.anchors[0].pos)
        self.assertEqual(self.b.pos.toArray(), [2, 0, 7])
        self.assertEqual(self.a.pos.toArray(), [1, -1, 6])
        self.assertEqual(self.c.pos.toArray(), [2, 3, 4])
        self.assertEqual(self.P.rev, self.rev + 1)
        self.assertTrue(self.left.dirty and self.right.dirty)
        self.assertFalse(self.other.dirty)

    def test_attached(self):
        self.b.att = att = Attachment(c=self.other.id, t=0.2)
        self.assertFalse(AC.translate(self.P, [self.a, self.b], (2, 0, 0)))
        self.assertEqual(self.P.rev, self.rev)
        self.assertTrue(AC.translate(self.P, [self.b, self.a], (2, 0, 0)))
        self.assertIs(self.b.att, att)
        self.assertEqual(self.b.pos.toArray(), [1, 2, 3])
        self.assertEqual(self.a.pos.toArray(), [2, 1, 2])
        self.assertTrue(self.right.dirty)  # junction neighbour

    def test_atomic_rejection(self):
        for bad in (float('inf'), float('nan'), -float('inf'), 1e40):
            self.assertFalse(AC.translate(self.P, [self.a, self.b], (1, bad, 0)))
            self.assertFalse(AC.apply_positions(self.P, [(self.a, (1, 2, 3)), (self.b, (0, 0, bad))]))
        self.b.pos.x = 3e38
        self.assertFalse(AC.translate(self.P, [self.a, self.b], (1e38, 0, 0)))
        self.assertEqual(self.a.pos.toArray(), [0, 1, 2])
        self.assertEqual(self.P.rev, self.rev)
        self.assertFalse(self.left.dirty)

    def test_stale_or_unchanged(self):
        self.assertFalse(AC.translate(self.P, [], (1, 2, 3)))
        self.assertFalse(AC.translate(self.P, [self.b], (0, 0, 0)))
        self.P.anchors.pop(self.b.id)
        self.assertFalse(AC.translate(self.P, [self.a, self.b], (2, 0, 0)))
        self.assertEqual(self.a.pos.toArray(), [0, 1, 2])
        self.assertEqual(self.P.rev, self.rev)


if __name__ == '__main__':
    unittest.main(verbosity=2)
