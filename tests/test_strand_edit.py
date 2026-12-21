# SPDX-License-Identifier: GPL-3.0-or-later
"""Run with python -B -X utf8 tests/test_strand_edit.py. No bpy required."""
import math
import os
import sys
import unittest
from copy import deepcopy
from types import ModuleType, SimpleNamespace
from unittest.mock import patch

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from hairmesh.core import attach, curves, edit, hairmesh_io, handleedit, tube as TB, tubesub as SUB
from hairmesh.core.mat4 import Mat4, Quat, applyMatrix4, applyQuaternion
from hairmesh.core.vec3 import V3

package = ModuleType('hairmesh.blender')
package.__path__ = [os.path.join(sys.path[0], 'hairmesh', 'blender')]
with patch.dict(sys.modules, {'hairmesh.blender': package}):
    from hairmesh.blender import strand_edit as SE


def about(p, M):
    return (Mat4().makeTranslation(p.x, p.y, p.z).multiply(M)
            .multiply(Mat4().makeTranslation(-p.x, -p.y, -p.z)))


class StrandEdit(unittest.TestCase):
    def setUp(self):
        self.P = P = edit.new_project()
        self.c = c = edit.makeCurve(P, None)
        points = ((.2, 0, 0), (.3, .5, .1), (.5, 1, 0), (.4, 1.5, -.2))
        c.anchors = [edit.newAnchor(P, V3(*p)) for p in points]
        host = edit.makeCurve(P, None)
        host.anchors = [edit.newAnchor(P, V3(x, 0, 0)) for x in (0, .4)]
        P.gen += 1
        attach.attachTip(P, c.anchors[0], host, .5)
        handleedit.freeze(P, c.anchors[1])
        curves.rebuild_dirty(P)
        self.t = t = TB.newTube(P, c, TB.builtinProfile('Diamond'))
        t.p['bend'] = 0
        t.p = SUB.made(P, t, 6)
        self.ids = ids = [r[0] for r in SUB.rows(t.p)]
        self.sel = SimpleNamespace(items=[t.id], anchors=[], strand=(t.id, [ids[4], ids[0], ids[2]]))

    def strand(self):
        return TB.strand(self.P, self.t, self.c)

    def assertNear(self, a, b):
        self.assertLess(a.distanceTo(b), 1e-6, (a, b))

    def test_target(self):
        P, t, sel = self.P, self.t, self.sel
        ids = [self.ids[4], self.ids[1]]
        sel.strand = (t.id, [ids[0], -1, ids[1]])
        self.assertEqual(SE.target(P, sel), (t, self.c, ids))
        self.assertTrue(SE.is_strand(sel))
        self.assertIsNone(SE.target(None, sel))
        self.assertIsNone(SE.target(P, SimpleNamespace(items=[t.id], anchors=[])))
        for key, picks in ((-1, ids), (self.c.id, ids), (t.id, [-1])):
            sel.strand = (key, picks)
            self.assertIsNone(SE.target(P, sel))
        sel.strand = (t.id, ids)
        t.p = {k: v for k, v in t.p.items() if k != 'sub'}
        self.assertIsNone(SE.target(P, sel))
        self.assertIsNone(SE.gizmo_frame(P, sel, 'LOCAL'))

    def test_target_hidden_modifier(self):
        # fork.36: hidden modifier or modifier inside a hidden group yields target=None.
        P, t, sel = self.P, self.t, self.sel
        self.assertIsNotNone(SE.target(P, sel))
        t.visible = False
        self.assertIsNone(SE.target(P, sel))
        self.assertIsNone(SE.for_selection(P, sel))
        self.assertIsNone(SE.gizmo_frame(P, sel, 'WORLD'))
        t.visible = True
        g = edit.addItem(P, 'group', None)
        t.parent = g.id
        g.visible = False
        self.assertIsNone(SE.target(P, sel))
        g.visible = True
        self.assertIsNotNone(SE.target(P, sel))

    def test_move(self):
        before = deepcopy(self.t.p)
        starts = {i: p.clone() for i, p in self.strand().at.items()}
        e = SE.for_selection(self.P, self.sel)
        self.assertIs(self.t.p, e.p0)
        delta = V3(.1, -.05, .2)
        e.move(delta)
        after = self.strand()
        for i, p in starts.items():
            self.assertNear(after.at[i], p.add(delta) if i in e.ids else p)
        self.assertIsNot(self.t.p, e.p0)
        self.assertEqual(e.p0, before)
        self.assertTrue(e.moved)

    def test_from_start(self):
        e = SE.for_selection(self.P, self.sel)
        M = Mat4().makeTranslation(.1, -.2, .3)
        e.apply(Mat4().makeScale(2, 1, .5))
        e.apply(M)
        both = deepcopy(self.t.p)
        e.restore()
        SE.for_selection(self.P, self.sel).apply(M)
        self.assertEqual(self.t.p, both)

    def check_matrix(self, M):
        e = SE.for_selection(self.P, self.sel)
        M = about(e.pivot('median'), M)
        expected = {i: applyMatrix4(p.clone(), M) for i, p in e.start.items()}
        e.apply(M)
        after = self.strand()
        for i, p in expected.items():
            self.assertNear(after.at[i], p)

    def test_rotate(self):
        q = Quat().setFromAxisAngle(V3(0, 1, 0), math.pi / 2)
        self.check_matrix(Mat4().makeRotationFromQuaternion(q))

    def test_scale(self):
        self.check_matrix(Mat4().makeScale(1.5, 1.5, 1.5))

    def test_local_axes(self):
        e = SE.for_selection(self.P, self.sel)
        last = e.ids[-1]
        N, B, T = self.strand().frame[last]
        q = e.quat('local')
        self.assertAlmostEqual(q.length(), 1)
        self.assertEqual(e.quat('world').toArray(), Quat().toArray())
        for k, v in (('X', N), ('Z', T), ('Y', B.clone().negate())):
            self.assertNear(applyQuaternion(edit.AXIS_LOCAL[k].clone(), q), v)
        self.assertAlmostEqual(Mat4().makeRotationFromQuaternion(q).determinant(), 1)
        self.assertEqual(q.toArray(), e.quat('LOCAL').toArray())

    def test_pivots(self):
        e = SE.for_selection(self.P, self.sel)
        p = e.pivot('active')
        self.assertIsNot(p, e.start[e.ids[-1]])
        self.assertNear(p, e.start[e.ids[-1]])
        mean = V3(*(sum(xs) / len(e.ids) for xs in zip(*(v.toArray() for v in e.start.values()))))
        self.assertNear(e.pivot('median'), mean)
        pivot, q = SE.gizmo_frame(self.P, self.sel, 'LOCAL')
        self.assertNear(pivot, mean)
        self.assertEqual(q.toArray(), e.quat('local').toArray())

    def test_restore(self):
        e = SE.for_selection(self.P, self.sel)
        rev = self.P.rev
        e.move((.1, 0, 0))
        self.assertTrue(e.moved)
        e.restore()
        self.assertIs(self.t.p, e.p0)
        self.assertFalse(e.moved)
        self.assertTrue(self.t.dirty)
        self.assertEqual(self.P.rev, rev + 2)

    def test_off(self):
        self.t.p = SUB.switched(self.t.p, False)
        self.assertTrue(SE.for_selection(self.P, self.sel).off)

    def test_only_sub_changes(self):
        def snapshot():
            d = deepcopy(hairmesh_io.project_to_dict(self.P))
            tube = next(it for it in d['items'] if it['id'] == self.t.id)
            return d, tube['p'].pop('sub')

        before, sub = snapshot()
        SE.for_selection(self.P, self.sel).move((.1, -.05, .2))
        self.check_matrix(Mat4().makeRotationFromQuaternion(Quat().setFromAxisAngle(V3(1, 0, 0), .7)))
        after, moved = snapshot()
        self.assertNotEqual(sub, moved)
        self.assertEqual(before, after)

    def test_main_curve(self):
        def geometry():
            return ([a.pos.toArray() for a in self.c.anchors],
                    {i: (o.in_.toArray(), o.out.toArray()) for i, o in self.c.ovr.items()})

        before = geometry()
        self.assertTrue(self.c.ovr)
        SE.for_selection(self.P, self.sel).move((.1, 0, 0))
        self.assertEqual(geometry(), before)

    def test_closed_tip_stays(self):
        self.c.closed = True; self.c.dirty = True
        curves.rebuild_dirty(self.P)
        tip = self.ids[-1]
        self.sel.strand = (self.t.id, [self.ids[2], tip])
        e = SE.for_selection(self.P, self.sel)
        self.assertEqual(e.fixed, {tip})
        e.move((.1, 0, 0))
        rows = {r[0]: r[2:] for r in SUB.rows(self.t.p)}
        self.assertEqual(rows[tip], (0.0, 0.0, 0.0))
        self.assertNotEqual(rows[self.ids[2]], (0.0, 0.0, 0.0))

    def test_still(self):
        self.assertEqual(SE.still('rotate', 1), 'ROTATE')
        self.assertEqual(SE.still('SCALE', 1), 'SCALE')
        self.assertIsNone(SE.still('translate', 1))
        self.assertIsNone(SE.still('rotate', 2))

    def test_zero_and_tiny_move_not_moved(self):
        # fork.36: zero move and <= 1e-12 offset noise leave moved False and t.p == p0; larger moves set moved True.
        self.t.p = SUB.placed(self.t.p, {self.ids[0]: (0.05, -0.02, 0.01)})
        e = SE.for_selection(self.P, self.sel)
        e.move((0, 0, 0))
        self.assertFalse(e.moved)
        self.assertIs(self.t.p, e.p0)

        rows0 = {r[0]: r[2:] for r in SUB.rows(e.p0)}
        sid = self.ids[0]
        dn, db, dt = rows0[sid]
        zero = next(r[0] for r in SUB.rows(e.p0) if r[2:] == (0.0, 0.0, 0.0))
        # (placed keeps 9 significant digits: noise on a zero offset, as a move by (0, 0, 0) leaves, survives it)
        e._set({zero: (2e-17, -3e-17, 5e-13)})
        self.assertFalse(e.moved)
        self.assertIs(self.t.p, e.p0)

        e._set({sid: (dn + 1e-6, db, dt)})
        self.assertTrue(e.moved)
        self.assertIsNot(self.t.p, e.p0)

    def test_touched_tracks_prior_move(self):
        # fork.36: touched turns True once moved and stays True after returning to start or restoring.
        e = SE.for_selection(self.P, self.sel)
        self.assertFalse(e.touched)
        e.move((0, 0, 0))
        self.assertFalse(e.moved)
        self.assertFalse(e.touched)

        e2 = SE.for_selection(self.P, self.sel)
        self.assertFalse(e2.touched)
        e2.move((.1, -.05, .2))
        self.assertTrue(e2.moved)
        self.assertTrue(e2.touched)
        e2.move((0, 0, 0))
        self.assertFalse(e2.moved)
        self.assertTrue(e2.touched)
        self.assertIs(self.t.p, e2.p0)
        e2.restore()
        self.assertFalse(e2.moved)
        self.assertTrue(e2.touched)

    def test_zero_move_ignores_9_sigfig_rounding(self):
        # fork.36: unrounded offsets (e.g. from SUB.scaled) must not report moved=True on move((0, 0, 0)).
        P, t, c = self.P, self.t, self.c
        t.p = SUB.scaled(SUB.placed(SUB.made(P, t, 2), {1: (.1, 0, 0)}), 4 / 3)
        ids = [r[0] for r in SUB.rows(t.p)]
        e = SE.Edit(P, t, c, ids)
        e.move((0, 0, 0))
        self.assertFalse(e.moved)
        self.assertFalse(e.touched)
        self.assertIs(t.p, e.p0)

    def test_small_move_on_a_large_offset(self):
        # fork.36: the noise allowance follows the row's length, so a real small move on a large offset counts, and the
        # round-trip noise of a zero move on it does not.
        P, t, c = self.P, self.t, self.c
        t.p = SUB.placed(SUB.made(P, t, 4), {1: (100.0, 0, 0)})
        e = SE.Edit(P, t, c, [1])
        e.move((1e-6, 0, 0))
        self.assertTrue(e.moved)
        self.assertNotEqual(SUB.rows(t.p)[0][2:], (100.0, 0.0, 0.0))
        t.p = SUB.placed(SUB.made(P, t, 4), {1: (99999.0, 0, 0)})
        e = SE.Edit(P, t, c, [1])
        e.move((0, 0, 0))
        self.assertFalse(e.moved)
        self.assertIs(t.p, e.p0)


if __name__ == '__main__':
    unittest.main(verbosity=2)
