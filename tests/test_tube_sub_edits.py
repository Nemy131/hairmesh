# SPDX-License-Identifier: GPL-3.0-or-later
"""fork.36: keep strand sub-curve offsets in place through curve edits, copies and migration."""
import copy
import json
import math
from pathlib import Path
import sys
import unittest

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(1, str(Path(__file__).resolve().parent))

from tube_baseline import SHAPES, lock
from hairmesh.core import curves, duplicate, edit, hairmesh_io, migrate, model, modifier, scissors, tube, weld
from hairmesh.core import tubeanchor as TA, tubesub as SUB
from hairmesh.core.vec3 import V3

ZERO = (0.0, 0.0, 0.0)
OFFSETS = {
    1: (0.06, -0.05, 0.02),
    2: (-0.08, 0.07, -0.03),
    3: (0.09, 0.06, 0.04),
    4: (-0.07, -0.09, 0.05),
    5: (0.11, -0.06, -0.04),
    6: (0.08, 0.09, -0.05),
}


def make_curve(P, parent, pts, closed=False):
    c = edit.makeCurve(P, parent)
    c.anchors = [p if hasattr(p, 'pos') else edit.newAnchor(P, V3(*p)) for p in pts]
    c.closed = closed
    return c


def with_sub(shape='bend', offsets=OFFSETS, count=6, **kw):
    P, c, t = lock(shape, **kw)
    t.p = SUB.placed(SUB.made(P, t, count), offsets)
    curves.rebuild_dirty(P)
    return P, c, t


def place(P, t, c, s):
    return tube._frameAt(tube.editFrames(P, t, c), s)[0].clone().add(SUB.capture(P, t).at(s))


def arc_of(P, c):
    S = curves.sampleCurve(P, c)
    L = [0.0]
    for i in range(1, len(S)):
        L.append(L[i - 1] + S[i].p.distanceTo(S[i - 1].p))
    return L


def hit_at(c, target):
    L = c.arc; goal = target * L[-1]
    for i in range(len(L) - 1):
        if L[i + 1] >= goal:
            seg = c.samples[i].seg
            u = (goal - L[i]) / (L[i + 1] - L[i]) if L[i + 1] > L[i] else 0.0
            return dict(c=c, seg=seg, u=(i - seg * 24 + u) / 24)
    raise AssertionError('target out of range')


def measured_cut_share(shape, hit):
    Q, cq, _ = lock(shape)
    seg, u = hit['seg'], hit['u']
    if u < 0.03:
        J = cq.anchors[seg]
    elif u > 0.97:
        J = cq.anchors[seg + 1]
    else:
        J = scissors.insertKeepShape(Q, cq, seg, u)
    L = arc_of(Q, cq)
    i = cq.anchors.index(J)
    return L[i * 24] / L[-1]


class SubCurveEdits(unittest.TestCase):
    def assert_sub_independent(self, a, b):
        self.assertEqual(a, b)
        self.assertIsNot(a, b)
        self.assertIsNot(a['a'], b['a'])
        for r1, r2 in zip(a['a'], b['a'], strict=True):
            self.assertIsNot(r1, r2)

    def test_cut_share_after_insert(self):
        # Fails with the old buggy cf = 1.0 when c.arc still belonged to the 2-anchor curve.
        P, c, t = with_sub('two')
        old_s = SUB.rows(t.p)[0][1]                                 # 1/6, inside 0..0.25
        old_place = place(P, t, c, old_s)
        J = scissors.insertKeepShape(P, c, 0, 0.25)
        L = arc_of(P, c)
        cf = L[24] / L[-1]
        self.assertAlmostEqual(cf, 0.25, places=3)
        weld.splitAtAnchor(P, J)
        curves.rebuild_dirty(P)
        by_id = {r[0]: r for r in SUB.rows(t.p)}
        self.assertIn(1, by_id)
        self.assertAlmostEqual(by_id[1][1], old_s / cf, places=6)
        self.assertLess(tube.strand(P, t, c).at[1].distanceTo(old_place), 1e-3)

        # Also check guide hits without a sub-curve use the fresh cut share.
        Q, cq, _ = lock('two')
        g = edit.addItem(Q, 'guide', None, {'kind': 'line', 'hits': [{'c': cq.id, 't': 0.5}], 'p': {}, 'samples': [], 'dirty': True})
        J2 = scissors.insertKeepShape(Q, cq, 0, 0.25)
        L2 = arc_of(Q, cq)
        cf2 = L2[24] / L2[-1]
        pairs = weld.splitAtAnchor(Q, J2, silent=True)
        self.assertEqual(g.hits[0]['c'], pairs[0][1])
        self.assertAlmostEqual(g.hits[0]['t'], (0.5 - cf2) / (1 - cf2), places=6)

    def test_cut_curves_modes_and_pieces(self):
        for target, keeps_root in ((0.25, False), (0.75, True)):
            for mode in ('split', 'up', 'down'):
                with self.subTest(target=target, mode=mode):
                    P, c, t = with_sub('bend')
                    old_cap = SUB.capture(P, t)
                    old_vecs = {aid: v for aid, _s, v in old_cap.rows}
                    old_shares = {aid: s for aid, s, _v in old_cap.rows}
                    old_places = {aid: place(P, t, c, s) for aid, s in old_shares.items()}
                    hit = hit_at(c, target)
                    cf = measured_cut_share('bend', hit)
                    cut_vec = old_cap.at(cf)
                    cut_place = place(P, t, c, cf)

                    n, _, _ = scissors.cutCurves(P, [hit], mode)
                    self.assertEqual(n, 1)
                    survives = mode == 'split' or (mode == 'down' if keeps_root else mode == 'up')
                    if not survives:
                        self.assertNotIn(t.id, P.items)
                        continue

                    self.assertIn(t.id, P.items)
                    curves.rebuild_dirty(P)
                    new_cap = SUB.capture(P, t)
                    new_vecs = {aid: v for aid, _s, v in new_cap.rows}
                    new_shares = {aid: s for aid, s, _v in new_cap.rows}
                    st = tube.strand(P, t, c)

                    if keeps_root:
                        expected = [aid for aid, s in old_shares.items() if s <= cf]
                        for aid in expected:
                            self.assertIn(aid, new_shares)
                            self.assertAlmostEqual(new_shares[aid], old_shares[aid] / cf, places=6)
                            self.assertLess(new_vecs[aid].distanceTo(old_vecs[aid]), 1e-7)
                            self.assertLess(st.at[aid].distanceTo(old_places[aid]), 1e-3)
                        tip = SUB.rows(t.p)[-1]
                        self.assertEqual(tip[1], 1.0)
                        self.assertLess(new_vecs[tip[0]].distanceTo(cut_vec), 1e-7)
                        self.assertLess(st.at[tip[0]].distanceTo(cut_place), 1e-3)
                    else:
                        expected = [aid for aid, s in old_shares.items() if s >= cf]
                        for aid in expected:
                            self.assertIn(aid, new_shares)
                            self.assertAlmostEqual(new_shares[aid], (old_shares[aid] - cf) / (1 - cf), places=6)
                            self.assertLess(new_vecs[aid].distanceTo(old_vecs[aid]), 1e-7)
                            self.assertLess(st.at[aid].distanceTo(old_places[aid]), 1e-3)
                        self.assertEqual(SUB.rows(t.p)[-1][1], 1.0)
                        self.assertEqual(SUB.rows(t.p)[-1][0], 6)

    def test_split_opposite_trunk_merge(self):
        P = edit.new_project()
        g = edit.addItem(P, 'group', None)
        A0 = edit.newAnchor(P, V3(0, 3, 0))
        A1 = edit.newAnchor(P, V3(0, 2, 0))
        A2 = edit.newAnchor(P, V3(0, 1, 0))
        A3 = edit.newAnchor(P, V3(-1, 0, 0))
        B0 = edit.newAnchor(P, V3(1, 0, 0))
        a = make_curve(P, g.id, [A0, A1, A2, A3])
        b = make_curve(P, g.id, [B0, A2, A1, A0])
        curves.rebuild_dirty(P)
        t = tube.newTube(P, b, tube.builtinProfile('Quad'))
        t.p = SUB.placed(SUB.made(P, t, 6), OFFSETS)
        curves.rebuild_dirty(P)
        old_places = {r[0]: place(P, t, b, r[1]) for r in SUB.rows(t.p)}

        weld.splitAtAnchor(P, A2)
        curves.rebuild_dirty(P)
        self.assertIn(t.id, P.items)
        self.assertEqual(t.src, a.id)
        st = tube.strand(P, t, a)
        for aid in (3, 4, 5):
            self.assertIn(aid, st.at)
            self.assertLess(st.at[aid].distanceTo(old_places[aid]), 1e-3)

    def test_split_same_direction_trunk_merge(self):
        # fork.36: merging same-direction trunks with different handles reprojects sub offsets into the surviving frame.
        P = edit.new_project()
        g = edit.addItem(P, 'group', None)
        A = edit.newAnchor(P, V3(1, 3, 0))
        B = edit.newAnchor(P, V3(1, 2, 0))
        J = edit.newAnchor(P, V3(1, 1, 0))
        c1 = make_curve(P, g.id, [A, B, J, (2, 0, 0)])
        c2 = make_curve(P, g.id, [A, B, J, (0, 0, 0)])
        c2.ovr[B.id] = model.HandleOverride(in_=V3(0.5, 0, 0.3), out=V3(-0.5, 0, -0.3))
        curves.rebuild_dirty(P)
        t = tube.newTube(P, c2, tube.builtinProfile('Quad'))
        t.p = SUB.placed(SUB.made(P, t, 8), {i: (0.1, 0.0, 0.0) for i in range(1, 9)})
        curves.rebuild_dirty(P)

        cf = c2.arc[2 * 24] / c2.arc[-1]
        old_cap = SUB.capture(P, t)
        old_vecs = {aid: v for aid, _s, v in old_cap.rows}
        old_shares = {aid: s for aid, s, _v in old_cap.rows}

        weld.splitAtAnchor(P, J)
        curves.rebuild_dirty(P)
        self.assertIn(t.id, P.items)
        self.assertEqual(t.src, c1.id)

        new_cap = SUB.capture(P, t)
        self.assertGreaterEqual(len(new_cap.rows), 4)
        new_vecs = {aid: v for aid, _s, v in new_cap.rows}
        for aid, u, vec in new_cap.rows:
            self.assertLess(vec.distanceTo(old_cap.at(u * cf)), 1e-6)
        for aid, s in old_shares.items():
            if s < cf - SUB.GAP * cf:
                self.assertIn(aid, new_vecs)
                self.assertLess(new_vecs[aid].distanceTo(old_vecs[aid]), 1e-6)

    def test_reverse_straight_line(self):
        P = edit.new_project()
        g = edit.addItem(P, 'group', None)
        c = make_curve(P, g.id, [(0, 2, 0), (0, 0, 0)])
        curves.rebuild_dirty(P)
        t = tube.newTube(P, c, tube.builtinProfile('Quad'))
        t.p = SUB.placed(SUB.made(P, t, 6), {**OFFSETS, 6: ZERO})
        curves.rebuild_dirty(P)
        old_rows = SUB.rows(t.p)
        old_places = {r[0]: place(P, t, c, r[1]) for r in old_rows}

        edit.reverseCurves(P, [c])
        curves.rebuild_dirty(P)
        after = SUB.rows(t.p)
        ids = {r[0] for r in after}
        self.assertNotIn(6, ids)
        self.assertEqual(after[-1][1], 1.0)
        self.assertEqual(after[-1][2:], ZERO)
        by_id = {r[0]: r for r in after}
        st = tube.strand(P, t, c)
        for aid, s, *_ in old_rows[:-1]:
            self.assertIn(aid, by_id)
            self.assertAlmostEqual(by_id[aid][1], 1.0 - s, places=7)
            self.assertLess(st.at[aid].distanceTo(old_places[aid]), 1e-7)

    def test_reverse_reprojected_offset_above_input_limit(self):
        # fork.36 [M10]: a valid <=1e6 offset can exceed 1e6 in one component after reprojection; rows still read it.
        P, c, t = lock('two')
        t.p = SUB.placed(SUB.made(P, t, 2), {1: (1e6, 1e6, 1e6)})
        curves.rebuild_dirty(P)
        old_cap = SUB.capture(P, t)
        old_vecs = {aid: v for aid, _s, v in old_cap.rows}
        old_shares = {aid: s for aid, s, _v in old_cap.rows}

        edit.reverseCurves(P, [c])
        curves.rebuild_dirty(P)
        after = SUB.rows(t.p)
        self.assertEqual(len(after), 2)
        by_id = {r[0]: r for r in after}
        self.assertIn(1, by_id)
        self.assertAlmostEqual(by_id[1][1], 1.0 - old_shares[1], places=9)
        self.assertTrue(any(abs(x) > 1e6 for x in by_id[1][2:]))
        self.assertEqual(after[-1][1], 1.0)
        self.assertEqual(after[-1][2:], ZERO)
        new_vecs = {aid: v for aid, _s, v in SUB.capture(P, t).rows}
        self.assertLess(new_vecs[1].distanceTo(old_vecs[1]), 1e-7 * old_vecs[1].length())
        self.assertEqual(new_vecs[after[-1][0]].length(), 0.0)

        # Even a row at the read limit (1e12) stays readable after remap.
        Q, cq, tq = lock('two')
        tq.p = {**tq.p, 'sub': {'v': 1, 'a': [[1, 0.5, 1e12, 1e12, 1e12], [2, 1.0, 0.0, 0.0, 0.0]]}}
        curves.rebuild_dirty(Q)
        edit.reverseCurves(Q, [cq])
        curves.rebuild_dirty(Q)
        q_rows = SUB.rows(tq.p)
        self.assertEqual(len(q_rows), 2)
        self.assertTrue(all(all(math.isfinite(x) and abs(x) <= 1e12 for x in r[2:]) for r in q_rows))

    def test_reverse_twice_with_curl(self):
        for tip_zero in (True, False):
            with self.subTest(tip_zero=tip_zero):
                offs = {**OFFSETS, 6: ZERO} if tip_zero else OFFSETS
                P, c, t = with_sub('bend', offsets=offs)
                tube.newExtra(P, t, 'curl')
                curves.rebuild_dirty(P)
                rows_before = SUB.rows(t.p)
                rings_before = tube.tubeRings(P, t, c, 96)

                edit.reverseCurves(P, [c])
                curves.rebuild_dirty(P)
                edit.reverseCurves(P, [c])
                curves.rebuild_dirty(P)
                rings_after = tube.tubeRings(P, t, c, 96)

                self.assertEqual(len(rings_before), len(rings_after))
                limit = len(rings_before) if tip_zero else int(rows_before[-3][1] * 95) + 1
                for i in range(limit):
                    for p0, p1 in zip(rings_before[i], rings_after[i], strict=True):
                        self.assertLess(p0.distanceTo(p1), 1e-6)

    def test_reverse_closed_and_path(self):
        P, c, t = with_sub('bend', closed=True)
        f = TA.fractions(c)[-1]                                     # the old share of the new root
        old_cap = SUB.capture(P, t)
        old_places = {r[0]: place(P, t, c, r[1]) for r in SUB.rows(t.p)}
        edit.reverseCurves(P, [c])
        curves.rebuild_dirty(P)
        st = tube.strand(P, t, c)
        new_vecs = {aid: v for aid, _s, v in SUB.capture(P, t).rows}
        by_id = {r[0]: r for r in SUB.rows(t.p)}
        for aid, s, v in old_cap.rows:
            self.assertIn(aid, st.at)
            self.assertAlmostEqual(by_id[aid][1], f - s if s <= f else 1 + f - s, places=9)
            self.assertLess(new_vecs[aid].distanceTo(v), 1e-8)
            # Places are read between the display rings, which now sit elsewhere on the loop.
            self.assertLess(st.at[aid].distanceTo(old_places[aid]), 5e-3)
        self.assertEqual(SUB.rows(t.p)[-1][1], 1.0)                 # (a closed strand ignores the tip's value)
        self.assertEqual(by_id[6][1], f)                            # the old seam knot lands on the old seam

        Q, cq, tq = with_sub('bend')
        cq.path = [[cq.id, cq.anchors[0].id, cq.anchors[-1].id]]
        before = SUB.rows(tq.p)
        edit.reverseCurves(Q, [cq])
        self.assertEqual(SUB.rows(tq.p), before)

    def test_join(self):
        for mode in ('front', 'back', 'both'):
            with self.subTest(mode=mode):
                P = edit.new_project()
                g = edit.addItem(P, 'group', None)
                c = make_curve(P, g.id, [(1, 0, 0), (1, 2, 0)])    # LE = 2
                h = make_curve(P, g.id, [(1, 2, 0), (1, 5, 0)])    # LS = 3, tot = 5
                curves.rebuild_dirty(P)
                LE = c.arc[-1]; LS = h.arc[-1]; tot = LE + LS
                t = u = None
                if mode in ('front', 'both'):
                    t = tube.newTube(P, c, tube.builtinProfile('Quad'))
                    t.p = SUB.placed(SUB.made(P, t, 6), OFFSETS)
                if mode in ('back', 'both'):
                    u = tube.newTube(P, h, tube.builtinProfile('Quad'))
                    u.p = SUB.placed(SUB.made(P, u, 6), OFFSETS)
                curves.rebuild_dirty(P)
                src_t = t if mode in ('front', 'both') else u
                old_cap = SUB.capture(P, src_t)
                old_vecs = {aid: v for aid, _s, v in old_cap.rows}
                old_shares = {aid: s for aid, s, _v in old_cap.rows}
                old_tip_vec = old_cap.at(1.0)
                old_places = {aid: place(P, src_t, P.items[src_t.src], s) for aid, s in old_shares.items()}

                joined = weld.joinCurves(P, c.anchors[-1], h.anchors[0])
                self.assertIs(joined, c)
                curves.rebuild_dirty(P)

                if mode == 'both':
                    self.assertNotIn(u.id, P.items)
                self.assertEqual(P.tubes(), [src_t])
                self.assertEqual(src_t.src, c.id)

                after = SUB.rows(src_t.p)
                by_id = {r[0]: r for r in after}
                new_vecs = {aid: v for aid, _s, v in SUB.capture(P, src_t).rows}
                st = tube.strand(P, src_t, c)
                for aid, q in old_places.items():                   # one straight line: the places stay
                    self.assertLess(st.at[aid].distanceTo(q), 1e-7)
                if mode in ('front', 'both'):
                    for aid, s in old_shares.items():
                        self.assertIn(aid, by_id)
                        self.assertAlmostEqual(by_id[aid][1], s * LE / tot, places=6)
                        self.assertLess(new_vecs[aid].distanceTo(old_vecs[aid]), 1e-7)
                    joint = next(r for r in after if abs(r[1] - LE / tot) < 1e-6)
                    self.assertLess(new_vecs[joint[0]].distanceTo(old_tip_vec), 1e-7)
                    self.assertEqual(after[-1][1], 1.0)
                    self.assertEqual(after[-1][2:], ZERO)
                else:
                    for aid, s in old_shares.items():
                        self.assertIn(aid, by_id)
                        self.assertAlmostEqual(by_id[aid][1], LE / tot + s * LS / tot, places=6)
                        self.assertLess(new_vecs[aid].distanceTo(old_vecs[aid]), 1e-7)
                    joint = next(r for r in after if abs(r[1] - LE / tot) < 1e-6)
                    self.assertEqual(joint[2:], ZERO)

    def test_join_short_tail_keeps_tip(self):
        # fork.36: joining a short tail (< GAP share) still produces a u=1.0 tip inheriting the near-tip offset.
        P = edit.new_project()
        g = edit.addItem(P, 'group', None)
        c = make_curve(P, g.id, [(1, 0, 0), (1, 10, 0)])
        h = make_curve(P, g.id, [(1, 10, 0), (1, 10.1, 0)])
        curves.rebuild_dirty(P)
        t = tube.newTube(P, c, tube.builtinProfile('Quad'))
        t.p = SUB.placed(SUB.made(P, t, 6), OFFSETS)
        curves.rebuild_dirty(P)
        old_cap = SUB.capture(P, t)
        old_tip_vec = old_cap.at(1.0)
        old_tip_place = place(P, t, c, 1.0)

        joined = weld.joinCurves(P, c.anchors[-1], h.anchors[0])
        self.assertIs(joined, c)
        curves.rebuild_dirty(P)

        after = SUB.rows(t.p)
        shares = [r[1] for r in after]
        self.assertEqual(shares[-1], 1.0)
        self.assertEqual(shares, sorted(shares))
        self.assertLessEqual(len(after), SUB.CAP)
        for a, b in zip(shares, shares[1:]):
            self.assertGreaterEqual(b - a, SUB.GAP - 1e-12)
        new_tip_vec = SUB.capture(P, t).rows[-1][2]
        self.assertLess(new_tip_vec.distanceTo(old_tip_vec), 1e-7)
        # The old tip's place moves by less than half the tip offset: the knot carried its value 0.1 further out,
        # where a tip reset to zero would move it by the whole offset.
        self.assertLess(place(P, t, c, 10.0 / 10.1).distanceTo(old_tip_place), .5 * old_tip_vec.length())

    def test_remap_direct_near_tip(self):
        # fork.36: direct remap with a knot landing at u=0.99 promotes it to u=1.0 with its offset.
        P, c, t = with_sub('two')
        cap = SUB.capture(P, t)
        want_vec = cap.at(1.0)
        SUB.remap(P, t, cap, 0.0, 1.0, 0.0, 0.99)
        after = SUB.rows(t.p)
        self.assertEqual(after[-1][1], 1.0)
        self.assertEqual(after[-1][0], 6)
        new_tip_vec = SUB.capture(P, t).rows[-1][2]
        self.assertLess(new_tip_vec.distanceTo(want_vec), 1e-7)

    def test_gap_boundary_tolerance(self):
        # fork.36: anchors exactly GAP apart survive float rounding in reverse/remap and inserted.
        P, c, t = lock('two')
        t.p = {**t.p, 'sub': {'v': 1, 'a': [[1, 0.06, 0.1, 0.0, 0.0],
                                            [2, 0.08, 0.2, 0.0, 0.0],
                                            [3, 1.0, 0.0, 0.0, 0.0]]}}
        curves.rebuild_dirty(P)
        old_places = {r[0]: place(P, t, c, r[1]) for r in SUB.rows(t.p)}
        edit.reverseCurves(P, [c])
        curves.rebuild_dirty(P)
        after = SUB.rows(t.p)
        by_id = {r[0]: r for r in after}
        self.assertIn(1, by_id)
        self.assertIn(2, by_id)
        self.assertAlmostEqual(by_id[2][1], 0.92, places=9)
        self.assertAlmostEqual(by_id[1][1], 0.94, places=9)
        self.assertEqual(after[-1][1], 1.0)
        st = tube.strand(P, t, c)
        for aid in (1, 2):
            self.assertLess(st.at[aid].distanceTo(old_places[aid]), 1e-7)

        p = SUB.made(P, t, 4)                                       # knots at 0.25, 0.5, 0.75, 1.0
        out, aid = SUB.inserted(p, 0.23, False)
        self.assertIsNotNone(aid)
        self.assertIn(0.23, [r[1] for r in SUB.rows(out)])

    def test_reverse_then_weld(self):
        def setup():
            P = edit.new_project()
            g = edit.addItem(P, 'group', None)
            st = make_curve(P, g.id, SHAPES['two'])
            other = make_curve(P, g.id, [(-0.5, 3.0, 0.0), SHAPES['two'][0]])
            curves.rebuild_dirty(P)
            t = tube.newTube(P, st, tube.builtinProfile('Quad'))
            t.p = SUB.placed(SUB.made(P, t, 6), OFFSETS)
            curves.rebuild_dirty(P)
            return P, st, other, t

        P, st, other, t = setup()
        Q, st_q, _, t_q = setup()
        before = SUB.rows(t.p)

        choice = weld.weld_choice(P, st.anchors[0], other.anchors[-1])
        self.assertEqual(choice[0], 'startEnd')
        self.assertIs(choice[1], st)
        self.assertIs(choice[2], other)

        weld.reverseThenWeld(P, st.anchors[0], other.anchors[-1], st, other)
        edit.reverseCurves(Q, [st_q])
        self.assertEqual(SUB.rows(t.p), SUB.rows(t_q.p))
        self.assertNotEqual(SUB.rows(t.p), before)

    def test_y_extension(self):
        for start_at_j in (True, False):
            with self.subTest(start_at_j=start_at_j):
                P = edit.new_project()
                g = edit.addItem(P, 'group', None)
                host = make_curve(P, g.id, [(0, 5, 0), (0, 3.5, 0), (0, 2, 0), (0, 1, 0), (0, 0, 0)])
                pts = [(0, 2, 0), (1, 1, 0), (1.5, 0, 0)]
                if not start_at_j:
                    pts.reverse()
                short = make_curve(P, g.id, pts)
                curves.rebuild_dirty(P)
                t = tube.newTube(P, short, tube.builtinProfile('Quad'))
                t.p = SUB.placed(SUB.made(P, t, 6), OFFSETS)
                curves.rebuild_dirty(P)
                old_cap = SUB.capture(P, t)
                old_vecs = {aid: v for aid, _s, v in old_cap.rows}
                old_shares = {aid: s for aid, s, _v in old_cap.rows}

                J = host.anchors[2]
                end = short.anchors[0] if start_at_j else short.anchors[-1]
                ext = weld.weld(P, end, J)
                self.assertEqual(ext, [short.name])
                curves.rebuild_dirty(P)
                fJ = TA.fractions(short)[short.anchors.index(J)]
                after = SUB.rows(t.p)
                by_id = {r[0]: r for r in after}
                new_vecs = {aid: v for aid, _s, v in SUB.capture(P, t).rows}

                for aid, s in old_shares.items():
                    self.assertIn(aid, by_id)
                    want_u = fJ + s * (1 - fJ) if start_at_j else s * fJ
                    self.assertAlmostEqual(by_id[aid][1], want_u, places=6)
                    self.assertLess(new_vecs[aid].distanceTo(old_vecs[aid]), 1e-7)
                if start_at_j:
                    joint = next(r for r in after if abs(r[1] - fJ) < 1e-6)
                    self.assertEqual(joint[2:], ZERO)
                else:
                    self.assertEqual(after[-1][1], 1.0)
                    self.assertEqual(after[-1][2:], ZERO)

    def test_copy_paste_and_duplicate(self):
        P, c, t = with_sub('bend')
        h = make_curve(P, c.parent, [(2, 2, 0), (2, 0, 0)])
        curves.rebuild_dirty(P)

        clip, _ = modifier.copyModifier(t, c)
        self.assert_sub_independent(clip['p']['sub'], t.p['sub'])

        made, _ = modifier.pasteModifier(P, [h.id], clip)
        u = made[0]
        self.assert_sub_independent(u.p['sub'], t.p['sub'])
        self.assert_sub_independent(u.p['sub'], clip['p']['sub'])

        duplicate.duplicateSelection(P, [c.id], [])
        v, = [x for x in P.tubes() if x not in (t, u)]
        self.assert_sub_independent(v.p['sub'], t.p['sub'])

    def test_save_and_load(self):
        P, c, t = with_sub('bend')
        loaded = hairmesh_io.load_project_text(hairmesh_io.project_file_text(P))
        u, = loaded.tubes()
        self.assertEqual(SUB.rows(u.p), SUB.rows(t.p))
        self.assertEqual(SUB.on(u.p), SUB.on(t.p))

    def test_migrate_with_scale(self):
        P, c, t = with_sub('two')
        before_t = SUB.rows(t.p)
        Q, h, u = with_sub('bend')
        data = json.loads(hairmesh_io.project_file_text(Q))
        sub = next(o['p']['sub'] for o in data['items'] if o['type'] == 'tube')
        bad_row = ['bad', 0.5, 1, 2, 3]
        sub['a'].append(bad_row)

        res = migrate.migrateData(P, data, 'other', fit={'k': 2, 'from': V3(), 'to': V3()})
        self.assertTrue(res.ok, res.msg)
        v, = [x for x in P.tubes() if x is not t]
        for old_r, new_r in zip(SUB.rows(u.p), SUB.rows(v.p), strict=True):
            self.assertEqual(new_r[:2], old_r[:2])
            for x, y in zip(old_r[2:], new_r[2:], strict=True):
                self.assertAlmostEqual(y, x * 2, places=12)
        self.assertIn(bad_row, v.p['sub']['a'])
        self.assertEqual(SUB.rows(t.p), before_t)

        # Overflow or non-finite scale leaves rows / params unchanged.
        huge = {'sub': {'v': 1, 'a': [[1, 0.5, 1e308, 0, 0]]}}
        self.assertEqual(SUB.scaled(huge, 2.0)['sub']['a'][0], [1, 0.5, 1e308, 0, 0])
        self.assertIs(SUB.scaled(huge, math.nan), huge)

    def test_scaled_only_v1(self):
        # fork.36: SUB.scaled multiplies only v==1 (int) and leaves unknown versions untouched.
        v1 = {'sub': {'v': 1, 'a': [[1, 0.5, 0.1, -0.2, 0.3]]}}
        v1_before = copy.deepcopy(v1)
        out1 = SUB.scaled(v1, 2.0)
        self.assertEqual(v1, v1_before)
        self.assertIsNot(out1, v1)
        for a, b in zip(out1['sub']['a'][0][2:], (0.2, -0.4, 0.6), strict=True):
            self.assertAlmostEqual(a, b, places=12)

        for raw in ({'sub': {'v': 2, 'a': [[1, 0.5, 0.1, -0.2, 0.3]]}},
                    {'sub': {'a': [[1, 0.5, 0.1, -0.2, 0.3]]}},
                    {'sub': {'v': True, 'a': [[1, 0.5, 0.1, -0.2, 0.3]]}}):
            before = copy.deepcopy(raw)
            out = SUB.scaled(raw, 2.0)
            self.assertEqual(out, before)
            self.assertEqual(raw, before)

    def test_scaled_above_input_limit_no_partial(self):
        # fork.36 [M10]: SUB.scaled checks the read limit (1e12), not the 1e6 input limit, and never scales partially.
        p = {'sub': {'v': 1, 'a': [[1, 0.5, 600000, 1, 0], [2, 1.0, 10, 0, 0]]}}
        before = copy.deepcopy(p)
        out = SUB.scaled(p, 2)
        self.assertEqual(p, before)
        self.assertIsNot(out, p)
        self.assertEqual(out['sub']['a'][0], [1, 0.5, 1200000.0, 2.0, 0.0])
        self.assertEqual(SUB.rows(out), ((1, 0.5, 1200000.0, 2.0, 0.0), (2, 1.0, 20.0, 0.0, 0.0)))

        # Exceeding the read limit leaves all rows untouched (no partial scaling).
        near_max = {'sub': {'v': 1, 'a': [[1, 0.5, 10, 0, 0], [2, 1.0, 6e11, 1, 0]]}}
        before_nm = copy.deepcopy(near_max)
        out_nm = SUB.scaled(near_max, 2)
        self.assertEqual(out_nm, before_nm)
        self.assertEqual(near_max, before_nm)

    def test_shares_kept_on_other_edits(self):
        P, c, t = with_sub('bend')
        before = SUB.rows(t.p)

        a = edit.insertAnchorAt(P, c, 1, V3(0.9, 1.5, 0.25))
        self.assertEqual(SUB.rows(t.p), before)

        edit.deleteAnchors(P, [a], False)
        self.assertEqual(SUB.rows(t.p), before)

        end = edit.extrudeEnd(P, c, c.anchors[-1])
        end.pos.y -= 0.5
        self.assertEqual(SUB.rows(t.p), before)

        Q = edit.new_project()
        g = edit.addItem(Q, 'group', None)
        line = make_curve(Q, g.id, [(0, i, 0) for i in range(7)])
        curves.rebuild_dirty(Q)
        u = tube.newTube(Q, line, tube.builtinProfile('Quad'))
        u.p = SUB.placed(SUB.made(Q, u, 6), OFFSETS)
        curves.rebuild_dirty(Q)
        before_u = SUB.rows(u.p)
        self.assertGreater(weld.optimizeAnchors(Q, [line]), 0)
        self.assertEqual(SUB.rows(u.p), before_u)

    def test_no_sub_unchanged(self):
        P, c, t = lock('bend')
        self.assertNotIn('sub', t.p)
        weld.splitAtAnchor(P, c.anchors[2])
        self.assertNotIn('sub', t.p)

        P = edit.new_project()
        g = edit.addItem(P, 'group', None)
        c = make_curve(P, g.id, [(1, 0, 0), (1, 2, 0)])
        h = make_curve(P, g.id, [(1, 2, 0), (1, 4, 0)])
        curves.rebuild_dirty(P)
        t = tube.newTube(P, c, tube.builtinProfile('Quad'))
        weld.joinCurves(P, c.anchors[-1], h.anchors[0])
        self.assertNotIn('sub', t.p)

        P, c, t = lock('bend')
        edit.reverseCurves(P, [c])
        self.assertNotIn('sub', t.p)

        h = make_curve(P, c.parent, [(2, 2, 0), (2, 0, 0)])
        curves.rebuild_dirty(P)
        clip, _ = modifier.copyModifier(t, c)
        self.assertNotIn('sub', clip['p'])
        made, _ = modifier.pasteModifier(P, [h.id], clip)
        self.assertNotIn('sub', made[0].p)

        duplicate.duplicateSelection(P, [c.id], [])
        for x in P.tubes():
            self.assertNotIn('sub', x.p)


if __name__ == '__main__':
    unittest.main()
