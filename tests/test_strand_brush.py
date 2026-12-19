# SPDX-License-Identifier: GPL-3.0-or-later
"""fork.39: the anchor Brush on strand-curve anchors (blender/strand_brush.py). No bpy:
    "<Blender 5.3>/5.3/python/bin/python.exe" -B -X utf8 tests/test_strand_brush.py"""
import os
import sys
import time
import unittest
from types import ModuleType, SimpleNamespace
from unittest.mock import patch

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from hairmesh.core import anchorbrush as AB, curves, edit, groups, tube as TB, tubesub as SUB   # noqa: E402
from hairmesh.core.raycast import Ray                               # noqa: E402
from hairmesh.core.selection import Selection                       # noqa: E402
from hairmesh.core.vec3 import V3                                   # noqa: E402

package = ModuleType('hairmesh.blender')
package.__path__ = [os.path.join(sys.path[0], 'hairmesh', 'blender')]
with patch.dict(sys.modules, {'hairmesh.blender': package}):
    from hairmesh.blender import strand_brush as SB, strand_edit as SE

# a front orthographic view: K px per unit, the origin at (O, O), the camera looking down -Z
K = 100.0; O = 400.0


def screen(p):
    return (O + K * p.x, O + K * p.y, 0.5)


def ray(m):
    return Ray(V3((m[0] - O) / K, (m[1] - O) / K, 100), V3(0, 0, -1))


VIEW = AB.BrushView(screen, ray, V3(0, 0, -1), V3(0, 0, 100), 800, None, 8.0)


def px(p):
    q = screen(p)
    return (q[0], q[1])


def lock(P, pts, count=6, group=None):
    c = edit.makeCurve(P, group)
    c.anchors = [edit.newAnchor(P, V3(*p)) for p in pts]
    P.gen += 1
    curves.rebuild_dirty(P)
    t = TB.newTube(P, c, TB.builtinProfile('Diamond'))
    t.p = SUB.made(P, t, count)
    return c, t


def at(P, t):
    c = P.items[t.src]
    curves.rebuild_dirty(P)
    return {i: p.clone() for i, p in TB.strand(P, t, c).at.items()}


def stroke(P, t, sel, m, how='move', limit='SELECTION', mode=AB.SCREEN, R=30, hard=1.0, main=(), shown=None, mirror=None):
    c = P.items[t.src]
    S = TB.strand(P, t, c)
    tg = SB.targets(P, [(t, c, S)], sel, limit)
    return SB.start(P, VIEW, m, how, R, hard, mode, list(main), shown if shown is not None else {c.id}, P.S.scale, 1, tg, mirror)


class Base(unittest.TestCase):
    def setUp(self):
        self.P = P = edit.new_project()
        P.S.scale = 10.0; P.S.center = V3(0, 0, 0)
        self.c, self.t = lock(P, ((1, 0, 0), (1.2, 1, 0), (1, 2, 0), (1.1, 3, 0)))
        self.ids = [r[0] for r in SUB.rows(self.t.p)]
        self.sel = Selection([self.t.id], [])

    def near(self, a, b, eps=1e-6):
        self.assertLess(a.distanceTo(b), eps, (a, b))


class Targets(Base):
    def test_affect(self):
        P, t, c, sel = self.P, self.t, self.c, self.sel
        S = TB.strand(P, t, c)
        for limit in ('SELECTION', 'ALL'):
            self.assertEqual(SB.targets(P, [(t, c, S)], sel, limit), [(t, c, S, self.ids)])
        self.assertEqual(SB.targets(P, [(t, c, S)], sel, 'ANCHORS'), [])
        sel.select_strand(t.id, [self.ids[3], self.ids[1]])
        self.assertEqual(SB.targets(P, [(t, c, S)], sel, 'ANCHORS'), [(t, c, S, [self.ids[3], self.ids[1]])])
        self.assertEqual(SB.targets(P, [(t, c, S)], sel, AB.SELECTED), [])

    def test_groups(self):
        P = self.P
        g = groups.createGroup(P, None, 'G')
        c2, t2 = lock(P, ((3, 0, 0), (3, 1, 0), (3, 2, 0)), group=g.id)
        S1, S2 = TB.strand(P, self.t, self.c), TB.strand(P, t2, c2)
        shown = [(self.t, self.c, S1), (t2, c2, S2)]
        got = SB.targets(P, shown, Selection([g.id], []), 'GROUP')
        self.assertEqual([x[0] for x in got], [t2])
        got = SB.targets(P, shown, Selection([c2.id], []), 'GROUP')
        self.assertEqual([x[0] for x in got], [t2])
        self.assertEqual(SB.targets(P, shown, Selection([], []), 'GROUP'), [])
        got = SB.targets(P, shown, Selection([self.t.id], []), 'GROUP')     # (a lock outside any group: its own)
        self.assertEqual([x[0] for x in got], [self.t])

    def test_off_left_out(self):
        P, t, c = self.P, self.t, self.c
        t.p = SUB.switched(t.p, False)
        self.assertEqual(SB.targets(P, [(t, c, TB.strand(P, t, c))], self.sel, 'ALL'), [])

    def test_presses_that_do_not_move_strands(self):
        P, t = self.P, self.t
        m = px(at(P, t)[self.ids[2]])
        for how in ('inflate', 'shrink', 'handles'):
            self.assertIsNone(stroke(P, t, self.sel, m, how))


class Drag(Base):
    def test_screen_drag_matches_g(self):
        P, t, ids = self.P, self.t, self.ids
        sid = ids[2]
        before = at(P, t)
        p0 = t.p
        m = px(before[sid])
        st = stroke(P, t, self.sel, m, R=10)                       # (only this anchor inside: neighbours are 50 px away)
        self.assertEqual([x[0].sid for x in st.cap], [sid])
        self.assertTrue(SB.move(P, VIEW, (m[0] + 20, m[1] - 10), st))
        after = at(P, t)
        self.near(after[sid], before[sid].clone().add(V3(0.2, -0.1, 0)))
        for i in ids:
            if i != sid:
                self.near(after[i], before[i])
        brushed = SUB.rows(t.p)
        t.p = p0; t.dirty = True; P.rev += 1                       # the same move with G: the same rows
        e = SE.Edit(P, t, self.c, [sid])
        e.move((0.2, -0.1, 0))
        for r0, r1 in zip(brushed, SUB.rows(t.p)):
            self.assertEqual(r0[:2], r1[:2])
            for a, b in zip(r0[2:], r1[2:]):
                self.assertAlmostEqual(a, b, places=7)

    def test_falloff_and_back(self):
        P, t, ids = self.P, self.t, self.ids
        before = at(P, t)
        m = px(before[ids[2]])
        st = stroke(P, t, self.sel, m, R=80, hard=0.0)
        w = {x[0].sid: x[1] for x in st.cap}
        self.assertEqual(set(w), {ids[1], ids[2], ids[3]})
        self.assertGreater(w[ids[2]], w[ids[1]])
        SB.move(P, VIEW, (m[0] + 30, m[1]), st)
        after = at(P, t)
        for i, k in w.items():
            self.assertAlmostEqual(after[i].x - before[i].x, 0.3 * k, places=6)
        SB.move(P, VIEW, m, st)                                    # (back to the press: the rows as they were)
        self.assertFalse(SUB.moved(t.p))
        self.assertFalse(st.tubes[t.id].edit.moved)

    def test_root_and_closed_tip(self):
        P = self.P
        c, t = lock(P, ((5, 0, 0), (6, 1, 0), (5, 2, 0), (4, 1, 0)), count=5)
        c.closed = True; c.dirty = True; P.gen += 1
        curves.rebuild_dirty(P)
        ids = [r[0] for r in SUB.rows(t.p)]
        before = at(P, t)
        m = px(before[ids[-1]])
        st = stroke(P, t, Selection([t.id], []), m, R=10)
        self.assertEqual(st.cap, [])                               # (the seam's tip alone under the circle: nothing to move)
        m = px(before[ids[0]])
        st = stroke(P, t, Selection([t.id], []), m, R=10)
        SB.move(P, VIEW, (m[0], m[1] + 20), st)
        after = at(P, t)
        self.near(after[ids[0]], before[ids[0]].clone().add(V3(0, 0.2, 0)))
        self.near(after[ids[-1]], before[ids[-1]])
        self.assertEqual(SUB.rows(t.p)[-1][2:], (0.0, 0.0, 0.0))

    def test_with_the_main_curve(self):
        # the main anchors under the circle move too: the strand anchor under it moves once, by the brush's step
        P, t, c, ids = self.P, self.t, self.c, self.ids
        before = at(P, t)
        a = c.anchors[1]
        sid = min(ids, key=lambda i: before[i].distanceTo(a.pos))
        m = px(a.pos)
        main = AB.startStroke(P, VIEW, m, 'move', 60, 1.0, AB.SCREEN, c.anchors, {c.id}, P.S.scale)
        st = stroke(P, t, self.sel, m, R=60, main=c.anchors)
        far = [i for i in ids if i not in {x[0].sid for x in st.cap}]
        self.assertTrue(far)
        q = (m[0] + 25, m[1])
        AB.moveStroke(P, VIEW, q, main)
        SB.move(P, VIEW, q, st)
        after = at(P, t)
        for p, w, p0, _h in st.cap:
            self.near(after[p.sid], p0.clone().add(V3(0.25 * w, 0, 0)), 1e-6)
        self.assertAlmostEqual(after[sid].x - before[sid].x, 0.25, places=6)
        cap = {x[0].sid for x in st.cap}
        rows = {r[0]: r for r in SUB.rows(t.p)}
        self.assertTrue(all(rows[i][2:] == (0.0, 0.0, 0.0) for i in ids if i not in cap))   # (the others follow the main curve)

    def test_surface(self):
        P, t, c, ids = self.P, self.t, self.c, self.ids
        before = at(P, t)
        m = px(c.anchors[2].pos)
        st = stroke(P, t, self.sel, m, mode=AB.SURFACE, R=20)
        Rw = 20 * AB.worldPerPixelAt(VIEW, c.anchors[2].pos, P.S.scale)
        expect = {i for i in ids if before[i].distanceTo(c.anchors[2].pos) < Rw}
        self.assertEqual({x[0].sid for x in st.cap}, expect)
        self.assertTrue(expect)


class Axes(Base):
    def test_axes_match_the_strand(self):
        # strandAxes gives what strand() reads, without Extras (one sweep) and with Curls (the memoised base frames)
        for curl in (False, True):
            with self.subTest(curl=curl):
                P, t, c = self.P, self.t, self.c
                if curl:
                    x = TB.newExtra(P, t, 'curl')
                    x.p.update(d0=.5, d1=.5, d2=.5, d3=.5, r0=.1, r1=.1, r2=.1, r3=0.)
                t.p = SUB.placed(t.p, {self.ids[2]: (.05, -.02, .01)}); t.dirty = True; P.rev += 1
                S = TB.strand(P, t, c)
                base, frame, root = TB.strandAxes(P, t, c)
                self.assertEqual(set(base), set(S.base))
                for i in base:
                    self.assertLess(base[i].distanceTo(S.base[i]), 1e-12)
                    for u, v in zip(frame[i], S.frame[i]):
                        self.assertLess(u.distanceTo(v), 1e-12)
                self.assertLess(root.distanceTo(S.line[0]), 1e-12)

    def test_with_curls_and_the_main_curve(self):
        P, t, c, ids = self.P, self.t, self.c, self.ids
        x = TB.newExtra(P, t, 'curl')
        x.p.update(d0=.5, d1=.5, d2=.5, d3=.5, r0=.1, r1=.1, r2=.1, r3=0.)
        t.dirty = True; P.rev += 1
        before = at(P, t)
        m = px(c.anchors[2].pos)
        main = AB.startStroke(P, VIEW, m, 'move', 70, 0.3, AB.SCREEN, c.anchors, {c.id}, P.S.scale)
        st = stroke(P, t, self.sel, m, R=70, hard=0.3, main=c.anchors)
        self.assertTrue(st.cap)
        for k in range(1, 6):
            q = (m[0] - 6 * k, m[1] + 3 * k)
            AB.moveStroke(P, VIEW, q, main)
            SB.move(P, VIEW, q, st)
        after = at(P, t)
        for p, w, p0, _h in st.cap:
            self.near(after[p.sid], p0.clone().add(V3(-0.3 * w, 0.15 * w, 0)), 1e-6)
        self.assertTrue(any(before[i].distanceTo(after[i]) > 1e-4 for i in ids if i not in {x[0].sid for x in st.cap})
                        or len(st.cap) == len(ids))


class Smooth(Base):
    def test_smooth(self):
        P, t, c, ids = self.P, self.t, self.c, self.ids
        e = SE.Edit(P, t, c, [ids[2]])
        e.move((0.4, 0, 0))
        before = at(P, t)
        m = px(before[ids[2]])
        st = stroke(P, t, self.sel, m, 'smooth', R=10)
        after = at(P, t)
        mid = before[ids[1]].clone().add(before[ids[3]]).divideScalar(2)
        self.near(after[ids[2]], before[ids[2]].clone().lerp(mid, AB.SMOOTH_SHARE))
        self.assertTrue(st.moved)
        d0 = before[ids[2]].distanceTo(mid)
        for _ in range(5):
            SB.move(P, VIEW, m, st)
        self.assertLess(at(P, t)[ids[2]].distanceTo(mid), d0)

    def test_tip_stays(self):
        P, t, ids = self.P, self.t, self.ids
        before = at(P, t)
        st = stroke(P, t, self.sel, px(before[ids[-1]]), 'smooth', R=10)
        self.assertFalse(st.moved)
        self.near(at(P, t)[ids[-1]], before[ids[-1]])


class Mirror(unittest.TestCase):
    def test_partner(self):
        P = edit.new_project()
        P.S.scale = 10.0; P.S.center = V3(0, 0, 0)
        cr, tr = lock(P, ((1, 0, 0), (1.2, 1, 0), (1, 2, 0)), 4)
        cl, tl = lock(P, ((-1, 0, 0), (-1.2, 1, 0), (-1, 2, 0)), 4)
        R0, L0 = at(P, tr), at(P, tl)
        ids = [r[0] for r in SUB.rows(tr.p)]
        sid = ids[1]
        m = px(R0[sid])
        st = stroke(P, tr, Selection([tr.id], []), m, R=10, mirror='x')
        self.assertIn(tl.id, st.tubes)                             # (the partner's strand curve, not shown)
        SB.move(P, VIEW, (m[0] + 20, m[1] + 10), st)
        R1, L1 = at(P, tr), at(P, tl)
        self.assertLess(R1[sid].distanceTo(R0[sid].clone().add(V3(0.2, 0.1, 0))), 1e-6)
        lid = min(L0, key=lambda i: L0[i].distanceTo(V3(-R0[sid].x, R0[sid].y, R0[sid].z)))
        self.assertLess(L1[lid].distanceTo(V3(-R1[sid].x, R1[sid].y, R1[sid].z)), 1e-6)
        for i in L0:
            if i != lid:
                self.assertLess(L1[i].distanceTo(L0[i]), 1e-9)

    def test_no_mirror(self):
        P = edit.new_project()
        P.S.scale = 10.0; P.S.center = V3(0, 0, 0)
        cr, tr = lock(P, ((1, 0, 0), (1.2, 1, 0), (1, 2, 0)), 4)
        cl, tl = lock(P, ((-1, 0, 0), (-1.2, 1, 0), (-1, 2, 0)), 4)
        L0 = at(P, tl)
        ids = [r[0] for r in SUB.rows(tr.p)]
        m = px(at(P, tr)[ids[1]])
        st = stroke(P, tr, Selection([tr.id], []), m, R=10)
        SB.move(P, VIEW, (m[0] + 20, m[1]), st)
        self.assertNotIn(tl.id, st.tubes)
        self.assertEqual(at(P, tl).keys(), L0.keys())
        self.assertFalse(SUB.moved(tl.p))


class Cost(Base):
    def test_dab_cost(self):
        # a stroke of 60 moves, the main curve moving too: the strand anchors' share of a dab stays small
        P, t, c = self.P, self.t, self.c
        m = px(c.anchors[1].pos)
        main = AB.startStroke(P, VIEW, m, 'move', 120, 0.5, AB.SCREEN, c.anchors, {c.id}, P.S.scale)
        st = stroke(P, t, self.sel, m, R=120, hard=0.5, main=c.anchors)
        tm = ts = 0.0
        for k in range(1, 61):
            q = (m[0] + k, m[1] + k / 2)
            t0 = time.perf_counter(); AB.moveStroke(P, VIEW, q, main); curves.rebuild_dirty(P)
            t1 = time.perf_counter(); SB.move(P, VIEW, q, st)
            t2 = time.perf_counter()
            tm += t1 - t0; ts += t2 - t1
        print(f'\n  per dab: main {tm / 60 * 1e3:.2f} ms (with its curve rebuilt), strand {ts / 60 * 1e3:.2f} ms', file=sys.stderr)
        self.assertLess(ts / 60, 0.02)


if __name__ == '__main__':
    unittest.main(verbosity=1)
