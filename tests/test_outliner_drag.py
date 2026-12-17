# SPDX-License-Identifier: GPL-3.0-or-later
"""Fork (fork.30): Outliner drags without bpy. Run with Blender 5.3 bundled Python."""
import os
import sys
import unittest

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from hairmesh.core import edit, groups, model
from hairmesh.core.outliner import NOWHERE, Slots, can_drop, drag_ids, drag_texts


class OutlinerDrag(unittest.TestCase):
    def setUp(self):
        self.P = P = edit.new_project()
        self.bang = groups.createGroup(P, None, 'Bang').id
        self.twin = groups.createGroup(P, None, 'Twintail').id
        self.sub = groups.createGroup(P, self.twin).id
        self.a, self.b = [edit.makeCurve(P, self.bang).id for _ in range(2)]
        edit.addItem(P, 'surface', self.bang, {'a': self.a, 'b': self.b})
        self.mod = edit.addItem(P, 'tube', self.bang).id

    def test_pick_order(self):
        P = self.P
        P.items[0] = model.Item(id=0, type='head', name='Head')
        sel = [self.b, 999, 0, self.a]
        self.assertEqual(drag_ids(P, sel, self.a), [self.b, self.a])
        self.assertEqual(drag_ids(P, sel, self.mod), [self.mod])
        self.assertEqual(drag_ids(P, sel, 0), [])
        self.assertEqual(drag_ids(P, sel, 999), [])
        self.assertEqual(drag_ids(P, [], 999), [])

    def test_destinations(self):
        P = self.P
        self.assertTrue(can_drop(P, [self.sub], None))
        self.assertFalse(can_drop(P, [self.twin], None))
        self.assertFalse(can_drop(P, [self.mod], self.bang))
        self.assertFalse(can_drop(P, [self.twin], self.twin))
        self.assertFalse(can_drop(P, [self.twin], self.sub))
        self.assertFalse(can_drop(P, [self.mod, self.twin], self.sub))
        self.assertTrue(can_drop(P, [self.twin, self.sub], self.bang))
        self.assertTrue(can_drop(P, [self.twin, self.mod], self.twin))
        self.assertTrue(can_drop(P, [self.a, self.sub], self.bang))

    def test_bar(self):
        P = self.P
        one = drag_texts(P, [self.mod], self.twin)
        self.assertEqual(one[0], 'Move Modifier 1 to Twintail')
        self.assertIn('To Twintail', one)
        P.items[self.mod].name = 'A modifier with a long name'
        self.assertEqual(drag_texts(P, [self.mod], self.twin)[1], 'Move 1 item to Twintail')
        P.items[self.mod].name = 'Modifier 1'
        self.assertEqual(drag_texts(P, [self.twin, self.mod], self.twin), one)
        waiting = drag_texts(P, [self.mod], NOWHERE)
        self.assertEqual(waiting[0], 'Move Modifier 1: pick a group')
        self.assertIn('Pick a group', waiting)
        several = drag_texts(P, [self.a, self.b], self.twin)
        self.assertEqual(several[0], 'Move Curve 1 + 2 more to Twintail')
        root = drag_texts(P, [self.a, self.b], None)
        self.assertIn('Move 3 items to the root level', root)
        for texts in (one, waiting, several, root):
            self.assertEqual(texts, sorted(texts, key=len, reverse=True))

    def test_slots(self):
        slots = Slots(2)
        a, b, c = self.a, self.b, self.mod
        self.assertEqual(slots.slot(a, {a}), 0)
        self.assertEqual(slots.slot(b, {b}), 1)                    # still room, keep a's slot
        self.assertEqual(slots.slot(a, {a, b}), 0)
        self.assertIsNone(slots.slot(c, {a, b, c}))
        self.assertEqual(slots.slot(c, {b, c}), 0)
        self.assertEqual(slots.slot(b, {b, c}), 1)
        self.assertIsNone(slots.slot(a, {a, b, c}))
        self.assertEqual(slots.items, [c, b])


if __name__ == '__main__':
    unittest.main()
