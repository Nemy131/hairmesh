# SPDX-License-Identifier: GPL-3.0-or-later
"""Brush Mirror preflight uses the stroke's partner and visibility rules."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from hairmesh.core import anchorbrush as AB, edit, groups
from hairmesh.core.vec3 import V3


class MirrorCheck(unittest.TestCase):
    def setUp(self):
        self.P = edit.new_project()
        self.P.S.center = V3(4, 5, 6)
        self.P.S.scale = 10
        self.g = groups.createGroup(self.P, None, 'Brush')

    def curve(self, x=0, y=0, z=0, group=None):
        c = edit.makeCurve(self.P, (group or self.g).id)
        c.anchors = [edit.newAnchor(self.P, self.P.S.center.clone().add(V3(x, y, z)))]
        return c

    def test_axes_and_plane(self):
        for axis in 'xyz':
            a = self.curve(**{axis: 2}).anchors[0]
            b = self.curve(**{axis: -2}).anchors[0]
            plane = self.curve(**{axis: 0.01}).anchors[0]
            mm = AB.mirrorMap(self.P, axis)
            self.assertFalse(AB.mirrorWarnings(mm, [a, b, plane], [a, b, plane]))
            self.assertEqual(AB.mirrorWarnings(mm, [a, plane], [a, plane]), [('HIDDEN', a, b)])
            self.assertEqual(AB.mirrorWarnings(mm, [b], [b]), [('HIDDEN', b, a)])

    def test_affect_filter_is_not_visibility(self):
        group = groups.createGroup(self.P, None, 'Other')
        right = self.curve(1)
        a = right.anchors[0]
        self.curve(-1, group=group)
        missing = self.curve(3, group=group).anchors[0]
        shown = edit.anchorList(self.P)
        mm = AB.mirrorMap(self.P)
        for limit in ('SELECTION', 'ANCHORS', 'GROUP'):
            targets = AB.limitAnchors(self.P, limit, [right.id], [a.id], shown)
            self.assertEqual(targets, [a])
            self.assertFalse(AB.mirrorWarnings(mm, targets, shown))
        targets = AB.limitAnchors(self.P, 'ALL', [], [], shown)
        self.assertEqual(AB.mirrorWarnings(mm, targets, shown), [('MISSING', missing, None)])
        self.assertFalse(AB.mirrorWarnings(mm, [], shown))

    def test_hidden_and_isolated_partners_really_follow(self):
        right = self.curve(1)
        left = self.curve(-1)
        a, b = right.anchors[0], left.anchors[0]
        for mode in ('eye', 'isolation', 'auto'):
            left.visible = mode != 'eye'
            self.P.iso = {'keep': {right.id}} if mode == 'isolation' else None
            visible = edit.anchorList(self.P, shown={right.id} if mode == 'auto' else None)
            self.assertEqual(visible, [a])
            mm = AB.mirrorMap(self.P)
            original = a.pos.clone(), b.pos.clone()
            self.assertEqual(AB.mirrorWarnings(mm, visible, visible), [('HIDDEN', a, b)])
            self.assertTrue(a.pos.equals(original[0]) and b.pos.equals(original[1]))
            a.pos.add(V3(1, 2, 3))
            self.assertEqual(AB.mirrorFollow(mm, {a: original[0]}), [b])
            self.assertTrue(b.pos.equals(original[1].clone().add(V3(-1, 2, 3))))
            a.pos.copy(original[0])
            b.pos.copy(original[1])

    def test_shared_ring_excluded_and_duplicate_targets(self):
        a = self.curve(1).anchors[0]
        ring = self.curve(-1)
        ring.ring = 999
        b = ring.anchors[0]
        self.curve(3).anchors.append(b)
        mm = AB.mirrorMap(self.P)
        self.assertEqual(AB.mirrorWarnings(mm, [a, b, a, b], [a, b]), [('MISSING', a, None)])
        other = self.curve(-1).anchors[0]
        self.assertEqual(AB.mirrorWarnings(AB.mirrorMap(self.P), [a, a, b], [a]), [('HIDDEN', a, other)])

    def test_limit_scans_rings_once_even_on_large_selection(self):
        ring = self.curve(-1)
        ring.ring = 999
        c = self.curve(1)
        c.anchors.extend(edit.newAnchor(self.P, V3(i, 0, 0)) for i in range(11998))
        c.anchors.extend(ring.anchors)  # Even a point shared by a regular curve is a ring point.
        visible = list(c.anchors)
        for limit, selection in (('ALL', []), ('SELECTION', []), ('GROUP', [self.g.id])):
            with patch.object(self.P, 'curves', wraps=self.P.curves) as scan:
                result = AB.limitAnchors(self.P, limit, selection, [], visible)
                self.assertEqual(result, visible[:-1])
                self.assertEqual(scan.call_count, 1)
        # Explicit selection of a curve or anchor keeps a selected ring point.
        self.assertEqual(AB.limitAnchors(self.P, 'SELECTION', [c.id], [], visible), visible)
        self.assertEqual(AB.limitAnchors(self.P, 'ANCHORS', [], [visible[-1].id], visible), visible[-1:])

    def test_only_mutual_nearest_partner_is_hidden(self):
        a = self.curve(1).anchors[0]
        farther = self.curve(1.02).anchors[0]
        b = self.curve(-1).anchors[0]
        targets = [farther, a]
        self.assertEqual(AB.mirrorWarnings(AB.mirrorMap(self.P), targets, targets),
                         [('MISSING', farther, None), ('HIDDEN', a, b)])


if __name__ == '__main__':
    unittest.main()
