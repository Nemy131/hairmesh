# SPDX-License-Identifier: GPL-3.0-or-later
"""Root-local guide projection and even spacing without bpy."""
import math
from pathlib import Path
import sys
import unittest

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from hairmesh.core import curves, edit, groups
from hairmesh.core.anchorcoords import align_to_curve, alignment_curves
from hairmesh.core.model import Attachment
from hairmesh.core.vec3 import V3


class GuideAlign(unittest.TestCase):
    def setUp(self):
        self.P = edit.new_project()
        self.g = groups.createGroup(self.P, None, 'Guides')
        self.guide = self.curve((0, 0, 0), (6, 0, 0))
        self.source = self.curve((5, 2, 1), (2, -1, 1), (8, -2, -3))
        self.a, self.b, self.c = self.source.anchors

    def curve(self, *points):
        c = edit.makeCurve(self.P, self.g.id)
        c.anchors = [edit.newAnchor(self.P, V3(*p)) if isinstance(p, tuple) else p for p in points]
        return c

    def move(self, selected, mode='PROJECT'):
        return align_to_curve(self.P, selected, self.guide.id, mode)

    def test_project_coincident_rounded_anchors_stay_finite(self):
        c = edit.newCurveLook(self.curve((1, 2, 0), (1, -1, 0), (2, 1, 0)))
        curves.rebuild_dirty(self.P)
        self.assertTrue(self.move(c.anchors[:2]))
        curves.rebuild_dirty(self.P)
        self.assertTrue(c.anchors[0].pos.equals(c.anchors[1].pos))
        self.assertTrue(all(math.isfinite(v) for s in c.samples for v in s.p.toArray()))
        self.assertTrue(all(math.isfinite(d) for d in c.arc))
        self.assertGreater(c.arc[-1], 0)
        self.assertFalse(self.move(c.anchors[:2]))

    def test_project_shared_and_idempotent(self):
        link = self.curve(self.b, (0, 4, 0))
        saved = self.b.pos
        rev = self.P.rev
        self.assertTrue(self.move([self.a, self.b, self.b, self.c]))
        self.assertIs(self.b.pos, saved)
        self.assertIs(link.anchors[0], self.source.anchors[1])
        self.assertTrue(link.dirty and self.source.dirty)
        for a, x in zip(self.source.anchors, (5, 2, 6)):
            self.assertAlmostEqual(a.pos.distanceTo(V3(x, 0, 0)), 0)
        self.assertFalse(self.move(self.source.anchors))
        self.assertEqual(self.P.rev, rev + 1)

    def test_open_first_selection_order_and_protection(self):
        first, last = self.guide.anchors
        ring = self.curve((0, 3, 4), (2, 3, 4))
        ring.ring = 123
        attached = self.curve((0, 2, 0), (0, 2, 3)).anchors[0]
        attached.att = Attachment(c=self.guide.id, t=0.5)
        fixed = [first, last, attached, *ring.anchors]
        before = [a.pos.toArray() for a in fixed]
        selected = [self.c, *fixed, self.a, self.c, self.b]
        self.assertTrue(self.move(selected, 'EVEN'))
        self.assertEqual(before, [a.pos.toArray() for a in fixed])
        self.assertEqual([a.pos.x for a in (self.c, self.a, self.b)], [0, 3, 6])
        self.assertFalse(self.move(selected, 'EVEN'))
        self.assertFalse(self.move([self.a, self.a, *fixed], 'EVEN'))

    def test_closed_seam_appears_once(self):
        points = [(1, 2, 0), (3, 2, 0), (3, 4, 0), (1, 4, 0)]
        self.guide = self.curve(*points)
        self.guide.closed = True
        targets = [self.b, self.c, self.a, edit.newAnchor(self.P, V3())]
        self.assertTrue(self.move(targets, 'EVEN'))
        for a, p in zip(targets, points):
            self.assertLess(a.pos.distanceTo(V3(*p)), 1e-12)
        self.assertFalse(self.move(targets, 'EVEN'))

    def test_attachment_chain_hosts_stay_fixed(self):
        host = self.curve((0, 2, 1), (2, 4, 0))
        mid = self.curve((1, 3, 0.5), (2, 2, 0))
        mid.anchors[0].att = Attachment(c=host.id, t=0.5)
        self.guide.anchors[0].att = Attachment(c=mid.id, t=1)
        protected = host.anchors + mid.anchors + self.guide.anchors
        before = [a.pos.toArray() for a in protected]
        self.assertTrue(self.move([*protected, self.a]))
        self.assertEqual([a.pos.toArray() for a in protected], before)
        self.assertFalse(self.move(protected))

    def test_junction_tangent_protects_only_contributing_neighbours(self):
        joint = self.guide.anchors[0]
        host = self.curve((-1, 1, 0), joint, (1, 1, 0), (2, 2, 0))
        branch = self.curve(joint, (-3, 3, 0))
        curves.rebuild_dirty(self.P)
        shape = [s.p.toArray() for s in self.guide.samples]
        self.assertTrue(self.move([*host.anchors, branch.anchors[1]]))
        curves.rebuild_dirty(self.P)
        self.assertEqual([s.p.toArray() for s in self.guide.samples], shape)
        self.assertEqual([a.pos.y for a in host.anchors], [1, 0, 1, 0])
        self.assertNotEqual(branch.anchors[1].pos.y, 3)

    def test_invalid_guide_and_samples_are_atomic(self):
        rev = self.P.rev
        for bad in (None, -1, self.g.id, True, self.guide.id + 0.0):
            self.assertFalse(align_to_curve(self.P, [self.a], bad, 'PROJECT'))
        self.assertFalse(self.move([self.a], 'UNKNOWN'))
        self.g.visible = False
        self.assertFalse(self.move([self.a]))
        self.g.visible = True
        self.guide.ring = 333
        self.assertFalse(self.move([self.a]))
        self.guide.ring = None
        curves.rebuild_dirty(self.P)
        self.guide.samples[1].p.x = float('nan')
        self.assertFalse(self.move([self.a, self.b], 'EVEN'))
        self.guide = self.curve((2, 3, 4), (2, 3, 4))
        self.assertFalse(self.move([self.a]))
        self.assertEqual(self.P.rev, rev)
        self.assertEqual(self.a.pos.toArray(), [5, 2, 1])

    def test_group_hide_overrides_eye_and_selection(self):
        self.g.guides = 'hide'
        self.assertTrue(edit.isVisible(self.P, self.guide))
        self.assertNotIn(self.guide, alignment_curves(self.P, [self.guide.id], [self.a.id]))
        rev = self.P.rev
        self.assertFalse(align_to_curve(self.P, [self.a], self.guide.id, 'PROJECT', [self.guide.id]))
        self.assertEqual(self.P.rev, rev)
        self.g.guides = 'show'
        self.assertIn(self.guide, alignment_curves(self.P))
        self.assertTrue(self.move([self.a]))

    def test_auto_uses_current_items_and_anchor_groups(self):
        self.g.guides = 'auto'
        edit.addItem(self.P, 'surface', self.g.id, {'a': self.guide.id, 'b': self.source.id})
        other = edit.makeCurve(self.P, None)
        other.anchors = [edit.newAnchor(self.P, V3(2, y)) for y in (1, 2)]
        self.assertNotIn(self.guide, alignment_curves(self.P, [], [other.anchors[0].id]))
        self.assertFalse(self.move(other.anchors))
        self.assertIn(self.guide, alignment_curves(self.P, [], [self.a.id]))
        self.assertTrue(self.move([self.a]))
        self.assertIn(self.guide, alignment_curves(self.P, [self.g.id]))
        self.assertTrue(align_to_curve(self.P, other.anchors, self.guide.id, 'EVEN', [self.g.id]))

    def test_service_curves_are_not_ordinary_guides(self):
        self.g.guides = 'show'
        self.guide.junc = True
        self.assertNotIn(self.guide, alignment_curves(self.P, [self.guide.id]))
        self.guide.junc = False
        self.guide.conn = 'part'
        self.assertNotIn(self.guide, alignment_curves(self.P, [self.guide.id]))

    def test_oblique_projection_is_idempotent(self):
        self.guide = self.curve((3, 7, 0), (0.1, 1.3, -7), (6.5, -4, 0.8))
        self.assertTrue(self.move(self.source.anchors))
        self.assertFalse(self.move(self.source.anchors))


if __name__ == '__main__':
    unittest.main()
