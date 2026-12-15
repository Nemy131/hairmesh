# SPDX-License-Identifier: GPL-3.0-or-later
"""Fork.28: free moves, slide references and cancellation. Run with Python, no bpy."""
import math
import os
import sys
import unittest

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from test_brush_handle_follow import auto_error, curve, freeze, offsets, reflect, scene
from hairmesh.core import attach, crowntool as CT, curves as CM, duplicate, edit, rib
from hairmesh.core import handleedit as HE, handlefollow as HF
from hairmesh.core.crown import crownCurves
from hairmesh.core.selection import Selection
from hairmesh.core.vec3 import V3


def move(m, anchors, delta):
    edit.moveAnchors(m.press.P, anchors, delta)
    m.step(anchors)


def translated_scene():
    # Cross a binary exponent boundary so neighbouring points round differently.
    return scene([(1023 + i*math.pi*1e-5, 1000 + math.sin(i)*1e-5, 1010 - i*1e-5)
                  for i in range(9)])


DELTA = V3(math.sqrt(2), -math.pi, math.e)


class Move(unittest.TestCase):
    def test_translation_bessel_flip(self):
        P, h = scene([(0, 0, 0), (1, 0, 0), (1e-7, 0, 0)])
        freeze(P, h)
        before = offsets(h)
        move(HF.mover(P, True), h.anchors, V3(1, 0, 0))
        self.assertEqual(offsets(h), before)

    def test_translation_local_x_bessel_flip(self):
        P, h = scene([(0, 0, 0), (1, 0, 0), (1e-7, 0, 0)])
        h.q = edit.Quat(1, 1, 2, 2).normalize().toArray()
        freeze(P, h)
        before = offsets(h)
        st = edit.startGizmo(P, h.anchors, 'translate', 'local')
        m = HF.mover(P, True)
        axis = edit.applyQuaternion(edit.AXIS_LOCAL['X'].clone(), st.quat)
        pos = st.pos.clone().addScaledVector(axis, 1)
        edit.gizmoStep(P, st, edit.gizmoMatrix(st, pos, st.quat.clone(), V3(1, 1, 1)))
        self.assertTrue(m.step(st.list))
        self.assertEqual(offsets(h), before)

    def test_small_neighbour_stretch(self):
        for base in (0, 100):
            with self.subTest(base=base):
                P, h = scene([(base+i, base, base) for i in (-1, 0, 1)])
                _, a, b = h.anchors
                HE.freeze(P, a)
                c0 = a.pos.distanceTo(b.pos)
                L0 = h.ovr[a.id].out.length()
                self.assertTrue(0 < L0 <= c0)
                move(HF.mover(P, True), [b], V3(1e-6, 0, 0))
                c1 = a.pos.distanceTo(b.pos)
                length = h.ovr[a.id].out.length()
                self.assertGreater(length, L0)
                self.assertAlmostEqual(length, L0*c1/c0, delta=1e-12*max(1, base))

    def assert_translated(self, P):
        curves = P.curves()
        anchors = list(dict.fromkeys(a for c in curves for a in c.anchors))
        before = [offsets(c) for c in curves]
        old = [(o, o.in_, o.out) for c in curves for o in c.ovr.values()]
        m = HF.mover(P, True)
        edit.moveAnchors(P, anchors, DELTA)
        for c in curves:
            c.dirty = False
        self.assertTrue(m.step(anchors))
        self.assertEqual([offsets(c) for c in curves], before)
        self.assertEqual(m.press.touched, set(curves))
        self.assertTrue(all(c.dirty for c in curves))
        for o, left, right in old:
            if left is not None:
                self.assertIsNot(o.in_, left)
            if right is not None:
                self.assertIsNot(o.out, right)

    def test_translation_topology(self):
        for kind in ('plain', 'near', 'weld', 'Y', 'pass', 'closed', 'natural'):
            with self.subTest(kind=kind):
                P, h = translated_scene()
                A = h.anchors
                if kind == 'near':
                    A[3].pos.copy(A[2].pos).x += 1e-9
                elif kind == 'weld':
                    curve(P, [(1023.001, 1000.001, 1010), *reversed(A[:5])])
                elif kind in ('Y', 'pass'):
                    g = curve(P, [A[4], (1023.00015, 1000.0001, 1010)])
                    if kind == 'pass':
                        A[4].pass_ = [A[3].id, g.anchors[1].id]
                elif kind == 'closed':
                    h.closed = True
                if kind == 'natural':
                    HE.freeze(P, A[0])
                    HE.freeze(P, A[-1])
                else:
                    for c in P.curves():
                        freeze(P, c)
                self.assert_translated(P)

    def test_translation_one_side(self):
        for mode in ('round', 'fair'):
            for automatic in ('in_', 'out'):
                with self.subTest(mode=mode, automatic=automatic):
                    P, h = translated_scene()
                    setattr(h, mode, 1)
                    for a in h.anchors[1:-1]:
                        HE.freeze(P, a)
                        setattr(h.ovr[a.id], automatic, None)
                    self.assert_translated(P)

    def test_smoothing_end_follows_a_far_anchor(self):
        """Smoothing lets every anchor turn the handle an end aims at, also while the end's own neighbourhood rests."""
        for frozen in (None, 'in_', 'out'):
            with self.subTest(frozen=frozen):
                P, h = scene([(0, 0, 0), (2, 1, 0), (4, 0, 0), (6, 1, 0), (8, 0, 0)])
                h.fair = 1
                a, k = h.anchors[:2]
                HE.freeze(P, a)
                if frozen:
                    HE.freeze(P, k)
                    setattr(h.ovr[k.id], 'out' if frozen == 'in_' else 'in_', None)

                def aim():
                    return CM.curveHandles(P, h, 1)['hin'].sub(a.pos)

                press, before = h.ovr[a.id].out.clone(), aim()
                angle = press.angleTo(before)
                m = HF.mover(P, True)
                move(m, [h.anchors[4]], V3(0, 6, 0))
                turned = before.angleTo(aim())
                self.assertGreater(turned, .01)
                self.assertAlmostEqual(press.angleTo(h.ovr[a.id].out), turned, 9)
                self.assertAlmostEqual(h.ovr[a.id].out.angleTo(aim()), angle, 7)
                rest = h.ovr[a.id].out.clone()
                move(m, [h.anchors[2]], V3(1e-6, 0, 0))             # (no jump when the neighbourhood starts to move)
                self.assertLess(rest.distanceTo(h.ovr[a.id].out), 1e-5)

    def test_translation_border_and_return(self):
        P, h = translated_scene()
        freeze(P, h)
        before = offsets(h)
        m = HF.mover(P, True)
        move(m, h.anchors[3:6], DELTA)
        partial = offsets(h)
        self.assertEqual([i for i, a in enumerate(h.anchors) if partial[a.id] != before[a.id]], [2, 3, 5, 6])
        move(m, h.anchors[:3] + h.anchors[6:], DELTA)
        self.assertEqual(offsets(h), before)

    def test_collapsed_automatic_side(self):
        points = [(0, 0, 0), (2, 0, 0), (4, .5, 0), (6, 0, 0)]
        for mode in ('round', 'fair'):
            for frozen, automatic, j in [('out', 'in_', 0), ('in_', 'out', 2)]:
                for opening in (True, False):
                    with self.subTest(mode=mode, frozen=frozen, opening=opening):
                        P, c = scene(points)
                        setattr(c, mode, 1)
                        a, b = c.anchors[1], c.anchors[j]
                        chord = b.pos.clone().sub(a.pos)
                        if opening:
                            b.pos.copy(a.pos)
                        HE.freeze(P, a)
                        o = c.ovr[a.id]
                        setattr(o, automatic, None)
                        press = getattr(o, frozen).clone()
                        m = HF.mover(P, True)
                        for i in range(1, 9):
                            b.pos.copy(a.pos).addScaledVector(chord, i/8 if opening else 1-i/8)
                            CM.markAnchorsDirty(P, [b])
                            m.step([b])
                            v = getattr(o, frozen)
                            self.assertTrue(all(map(math.isfinite, (v.x, v.y, v.z))))
                            self.assertGreater(v.dot(press), 0, i)

    def test_single_and_several(self):
        for frozen, selected in [([2], [2]), (range(5), [1, 2])]:
            P, h = scene()
            self.assertIsNone(HF.mover(P, False))
            self.assertFalse(HF.begin(P).start)
            for i in frozen:
                HE.freeze(P, h.anchors[i])
            before = offsets(h)
            m = HF.mover(P, True)
            move(m, [h.anchors[i] for i in selected], V3(.7, -.3, 1))
            self.assertNotEqual(before, offsets(h))
            self.assertLess(auto_error(P, h), 1e-9)

    def test_translation(self):
        P, h = scene([(100 + i*math.pi, 98 + math.sin(i), 105 - i) for i in range(5)])
        g = curve(P, [h.anchors[2], (106, 103, 101), (105, 110, 103)])
        disc = duplicate.makeDisc(P, V3(93, 101, 99), V3(0, 1, 0), 4, 2)
        ring = P.items[disc.rings[0]]
        curves = [h, g, ring]
        for c in curves:
            freeze(P, c)
        h.ovr[h.anchors[1].id].out = V3(.73, .11, -.83)
        CM.rebuild_dirty(P)
        off = [offsets(c) for c in curves]
        samples = [[s.p.clone() for s in c.samples] for c in curves]
        delta = V3(math.sqrt(2), -math.pi, math.e)
        move(HF.mover(P, True), list(dict.fromkeys(a for c in curves for a in c.anchors)), delta)
        CM.rebuild_dirty(P)
        self.assertEqual(off, [offsets(c) for c in curves])
        for c, old in zip(curves, samples):
            self.assertTrue(old)
            self.assertEqual(len(old), len(c.samples))
            for p, s in zip(old, c.samples):
                self.assertLess(p.add(delta).distanceTo(s.p), 1e-11)

    def test_border(self):
        P, h = scene([(i, 0, 0) for i in range(9)])
        freeze(P, h)
        old = offsets(h)
        move(HF.mover(P, True), h.anchors[3:6], V3(0, 2, 1))
        new = offsets(h)
        self.assertEqual([i for i, a in enumerate(h.anchors) if old[a.id] != new[a.id]], [2, 3, 5, 6])

    def test_junction_and_weld(self):
        P, h = scene([(0, 0), (2, 0), (4, 0), (6, 2)])
        root, mid, fork, tip = h.anchors
        g = curve(P, [(6, -2), fork, mid, root])
        freeze(P, h)
        old = offsets(h)
        move(HF.mover(P, True), h.anchors, V3(1, 1, 0))
        self.assertEqual(old[mid.id], offsets(h)[mid.id])
        self.assertNotEqual(old[fork.id], offsets(h)[fork.id])
        self.assertTrue(h.ovr[fork.id].in_.equals(g.ovr[fork.id].out))

        P, h = scene([(-3, 0), (0, 0), (3, 0)])
        a = h.anchors[1]
        g = curve(P, [a, (1, 3)])
        HE.freeze(P, a)
        old = offsets(g)
        move(HF.mover(P, True), [h.anchors[2]], V3(0, 1, 0))
        self.assertNotEqual(old, offsets(g))
        self.assertAlmostEqual(abs(g.ovr[a.id].out.clone().normalize().dot(CM.autoTangent(h.anchors, 1))), 1)

    def test_rebase_and_restore(self):
        P, h = scene()
        g = curve(P, [(0, 3), (2, 4), (4, 3)])
        spare = curve(P, [(0, 8), (2, 8)])
        for c in P.curves():
            freeze(P, c)
        CM.rebuild_dirty(P)
        old = [(c, offsets(c), c.samples, c.sample_key, c.arc) for c in (h, g)]
        a, b = h.anchors[2], g.anchors[1]
        pa, pb = a.pos.clone(), b.pos.clone()
        m = HF.mover(P, True)
        move(m, [a], V3(1, 2, 0))
        CM.rebuild_dirty(P)
        # A slide leaves a new position and new overrides.
        a.pos.x += .2
        h.ovr[a.id].out.y += .17
        after_slide = offsets(h)
        m.rebase()
        m.step([a])
        self.assertEqual(after_slide, offsets(h))
        move(m, [b], V3(1, -2, 0))
        CM.rebuild_dirty(P)
        self.assertEqual(m.press.touched, {h, g})
        self.assertEqual(m.press.went, {a, b})
        spare.samples = untouched = []
        spare.ovr[spare.anchors[0].id].out.z = 17
        m.restore()
        self.assertTrue(a.pos.equals(pa) and b.pos.equals(pb))
        for c, off, samples, key, arc in old:
            self.assertEqual(offsets(c), off)
            self.assertIs(c.samples, samples)
            self.assertIs(c.sample_key, key)
            self.assertIs(c.arc, arc)
            self.assertTrue(c.dirty)
        self.assertIs(spare.samples, untouched)
        self.assertEqual(spare.ovr[spare.anchors[0].id].out.z, 17)
        h.ovr.pop(a.id)
        m.restore()
        self.assertNotIn(a.id, h.ovr)

    def test_crown(self):
        P = edit.new_project()
        k, _ = CT.createCrown(P, Selection([], []), sym=True, head_shown=False)
        CM.rebuild_dirty(P)
        CT.crownSymSync(P)
        pairs = dict(k.p['sym']['pairs'])
        a = next(row['c'].anchors[1] for row in crownCurves(P, k)
                 if all(x.id in pairs for x in row['c'].anchors[:3]))
        b = P.anchors[pairs[a.id]]
        HE.freeze(P, a)
        HE.freeze(P, b)
        m = HF.mover(P, True)
        move(m, [a], V3(.5, -.5, 0))
        CT.frameSync(P, on_moved=m.step)
        self.assertIn(b, m.press.went)
        tips = [x.pos for x in HE.handles_of(P, b)]
        self.assertEqual(len(tips), 2)
        for x in HE.handles_of(P, a):
            self.assertLess(min(reflect(x.pos, 'x').distanceTo(y) for y in tips), 1e-9)

    def test_attachment_and_lock(self):
        P, h = scene([(0, 0), (2, 0), (4, 0)])
        g = curve(P, [(0, 0), (3, 4), (5, 6)])
        end = g.anchors[0]
        attach.attachTip(P, end, h, .4)
        CT.frameSync(P)
        lock = curve(P, [(1, 0), (1, 2), (2, 4)])
        lock.rib = {'ends': [a.id for a in h.anchors[:2]]}
        root = lock.anchors[0]
        for c in (g, lock):
            freeze(P, c)
        old = offsets(g), offsets(lock), end.pos.clone(), root.pos.clone()
        m = HF.mover(P, True)
        move(m, [h.anchors[1]], V3(1, -1, 0))
        CT.frameSync(P, on_moved=m.step)
        rib.followFrames(P, [], on_moved=m.step)
        self.assertTrue({end, root} <= m.press.went)
        self.assertLess(end.pos.distanceTo(attach.tipPoint(P, end.att)), 1e-9)
        for c, off in zip((g, lock), old):
            self.assertNotEqual(offsets(c), off)
            self.assertLess(auto_error(P, c), 1e-9)
        m.restore()
        self.assertEqual((offsets(g), offsets(lock)), old[:2])
        self.assertTrue(end.pos.equals(old[2]) and root.pos.equals(old[3]))


if __name__ == '__main__':
    unittest.main()
