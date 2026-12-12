# SPDX-License-Identifier: GPL-3.0-or-later
"""Run with the Python bundled with Blender 5.3."""
import os
import sys
import unittest

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from hairmesh.core import edit, junction_preview as JP, weld
from hairmesh.core.vec3 import V3


class JunctionPreview(unittest.TestCase):
    def setUp(self):
        self.P = edit.new_project()
        self.a, self.left, self.right, self.top = [
            edit.newAnchor(self.P, V3(x, y, 0)) for x, y in ((0, 0), (-2, 0), (2, 0), (1, 2))]
        self.main = edit.makeCurve(self.P, None)
        self.main.anchors = [self.left, self.a, self.right]
        self.branch = edit.makeCurve(self.P, None)
        self.branch.anchors = [self.a, self.top]

    def test_initial_and_duplicates(self):
        self.assertEqual(JP.choices(self.P, self.left), [])
        reverse = edit.makeCurve(self.P, None)
        reverse.anchors = self.main.anchors[::-1]
        options = JP.choices(self.P, self.a)
        self.assertEqual(options[0], ('Automatic', None))
        self.assertEqual(len(options), 3)
        first = (self.right.id, self.left.id)
        weld.setPass(self.P, self.a, first)
        options = JP.choices(self.P, self.a)
        self.assertEqual(options[0][1], first)
        self.assertEqual(options[-1][1], None)
        self.assertEqual(len(options), 3)
        self.assertEqual(self.a.pass_, list(first))

    def test_closed_only_keeps_direct_choices_but_has_no_preview(self):
        self.main.closed = self.branch.closed = True
        self.branch.anchors = [self.top, self.a, edit.newAnchor(self.P, V3(0, -1, 0))]
        self.assertTrue(weld.junctionChoices(self.P, self.a))
        self.assertEqual(JP.choices(self.P, self.a), [])
        self.assertEqual(list(JP.segments(self.P, self.a)), [])

    def test_mixed_only_open_stretches_and_legacy_choice(self):
        self.branch.closed = True
        self.branch.anchors = [self.top, self.a, edit.newAnchor(self.P, V3(0, -1, 0))]
        old = (self.top.id, self.left.id)
        weld.setPass(self.P, self.a, old)
        pairs = [p for _, p in JP.choices(self.P, self.a)]
        self.assertEqual(pairs, [None, (self.left.id, self.right.id)])
        self.assertEqual(set(dict(JP.segments(self.P, self.a))), {self.left.id, self.right.id})
        self.assertEqual(self.a.pass_, list(old))
        weld.setPass(self.P, self.a, None)
        self.assertTrue(JP.restore(self.P, self.a, old, None))
        self.assertEqual(self.a.pass_, list(old))

    def test_closed_host_single_open_branch(self):
        self.main.closed = True
        self.assertFalse(JP.choices(self.P, self.a))

    def test_current_pair_not_generated(self):
        first = (self.top.id, self.right.id)
        weld.setPass(self.P, self.a, first)
        self.assertNotIn(set(first), [set(p or ()) for _, p in weld.junctionChoices(self.P, self.a)])
        self.assertEqual(JP.choices(self.P, self.a)[0][1], first)

    def test_segments_follow_samples_and_restore(self):
        old = dict(JP.segments(self.P, self.a))
        self.assertEqual(set(old), {self.left.id, self.right.id, self.top.id})
        self.assertEqual(old[self.left.id][-1].distanceTo(self.a.pos), 0)
        self.assertEqual(old[self.top.id][-1].distanceTo(self.top.pos), 0)
        preview = (self.left.id, self.top.id)
        weld.setPass(self.P, self.a, preview)
        new = dict(JP.segments(self.P, self.a))
        self.assertGreater(new[self.left.id][12].distanceTo(old[self.left.id][12]), 0.001)
        self.assertTrue(JP.restore(self.P, self.a, None, preview))
        self.assertIsNone(self.a.pass_)
        restored = dict(JP.segments(self.P, self.a))
        self.assertEqual(restored[self.left.id][12].distanceTo(old[self.left.id][12]), 0)

    def test_foreign_pass_and_removal(self):
        preview = (self.left.id, self.top.id)
        external = (self.left.id, self.right.id)
        weld.setPass(self.P, self.a, external)
        self.assertFalse(JP.restore(self.P, self.a, None, preview))
        self.assertEqual(self.a.pass_, list(external))
        self.P.anchors.pop(self.a.id)
        self.assertFalse(JP.restore(self.P, self.a, None, external))

    def test_removed_direction_not_resurrected(self):
        old = (self.left.id, self.top.id)
        preview = (self.left.id, self.right.id)
        weld.setPass(self.P, self.a, preview)
        self.branch.anchors = [self.left, self.top]
        self.assertTrue(JP.restore(self.P, self.a, old, preview))
        self.assertIsNone(self.a.pass_)


if __name__ == '__main__':
    unittest.main()
