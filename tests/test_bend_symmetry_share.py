# SPDX-License-Identifier: GPL-3.0-or-later
"""fork.40 (P1-C): Apply Symmetry's two halves of a Bend Angle Profile modifier take the same discrete decisions.

The half on the negative side of the symmetry plane plays the decisions of the half on the positive side: the frame
count and sections (tube.bendDecisions, kept in p['bendShare'] once the partner is converted) and the row decisions of
its lock (rows.BendTape). Tolerance alone left inputs placed on a decision boundary split (308 / 307 loops, 250 / 251
frames); here both halves must always match.

Run without bpy using Blender's bundled Python:
    python -X utf8 tests/test_bend_symmetry_share.py
    HM_STRESS=0 python -X utf8 tests/test_bend_symmetry_share.py     (skips the 1,112-case stress)
"""
import copy
import math
import os
from pathlib import Path
import random
import sys
import unittest

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(1, str(Path(__file__).resolve().parent))

import test_symmetry_extras
from test_bend_density import SYM_NOISE_TOL, make_lock
from tube_baseline import SHAPES
from hairmesh.core import curves, rows, symmetry, tube, tubeanchor
from hairmesh.core.convert import mirrorPt
from hairmesh.core.scene import settle
from hairmesh.core.vec3 import V3

NOISE8 = ('noise', {'freq': 8}, False)
P1C_XS = [0.24999999975 * i for i in range(4)] + [1.0]


def mirrored(pts, cx, step, prof='Quad', extras=(), rot1=31, collapse=False, closed=False):
    """(P, t, m): a Bend Angle lock and its Apply Symmetry half across x = cx"""
    P, g, _c, t = make_lock(pts, profile=prof, closed=closed, bend=15.0, step=step, extras=extras, rot1=rot1,
                            collapse=collapse)
    P.S.center.x = cx
    g.sym = {'on': True, 'axis': 'x'}
    symmetry.applySymmetry(P, g)
    curves.rebuild_dirty(P)
    m = next(x for x in P.tubes() if x.id != t.id)
    return P, t, m


def plan_pair(tc, P, t, m):
    a, b = tube.tubePlan(P, t), tube.tubePlan(P, m)
    tc.assertIsNotNone(a)
    tc.assertIsNotNone(b)
    return a, b


def loops_mirror_err(P, a, b):
    length = sum(p[0].distanceTo(q[0]) for p, q in zip(a.loops, a.loops[1:])) or 1.0
    return min(max(mirrorPt(P, p, 'x').distanceTo(q) for k in range(len(a.loops))
                   for p, q in zip(a.loops[k], b.loops[k][::d])) for d in (1, -1)) / length


def convert_pair(P, t, m, first='L'):
    """convert both halves (in the order given), settle, build the row tables: (made L, made R, ctx)"""
    if first == 'L':
        made_L, _ = tube.convertTube(P, t)
        made_R, _ = tube.convertTube(P, m)
    else:
        made_R, _ = tube.convertTube(P, m)
        made_L, _ = tube.convertTube(P, t)
    curves.rebuild_dirty(P)
    settle(P)
    ctx = rows.buildRowTables(P)
    return made_L, made_R, ctx


def rows_mirror_err(P, ctx, made_L, made_R):
    cent = ctx.T[made_L[0].id].comp.cent
    length = sum(p.distanceTo(q) for p, q in zip(cent, cent[1:])) or 1.0
    return min(max(mirrorPt(P, p, 'x').distanceTo(q) for e, f in zip(made_L, R)
                   for p, q in zip(ctx.T[e.id].rows, ctx.T[f.id].rows))
               for R in (made_R, made_R[::-1])) / length


class SymmetryShare(unittest.TestCase):
    def setUp(self):
        tube._PLAN_CACHE.clear()
        tube._DEC_CACHE.clear()

    def test_a_p1c_rows_308(self):
        """P1-C repro 1: xs = 0.24999999975 * i (+ 1.0), centre x = 0.1 — 308 / 307 loops before the shared decisions."""
        for prof in ('Quad', 'Circle'):
            for step in (0.1, 0.07, 0.04):
                with self.subTest(prof=prof, step=step):
                    P, t, m = mirrored([(x, 1.0, 0.1) for x in P1C_XS], 0.1, step, prof, (NOISE8,) * 4)
                    a, b = plan_pair(self, P, t, m)
                    self.assertEqual(a.state, b.state)
                    self.assertEqual(a.nr, b.nr)
                    self.assertEqual(a.fr, b.fr)                    # shared: the very same shares
                    self.assertEqual(len(a.fs), len(b.fs))
                    self.assertEqual(len(a.faces), len(b.faces))
                    self.assertLessEqual(loops_mirror_err(P, a, b), SYM_NOISE_TOL)
                    self.assertEqual(tube.bendDecisions(P, m, P.items[m.src])[2], ('live', t.id))
                    self.assertIsNone(tube.bendDecisions(P, t, P.items[t.src])[2])
                    made_L, made_R, ctx = convert_pair(P, t, m)
                    self.assertEqual(len(made_L), len(made_R))
                    self.assertEqual([len(ctx.T[e.id].rows) for e in made_L], [len(ctx.T[e.id].rows) for e in made_R])
                    self.assertEqual(len(ctx.T[made_L[0].id].rows), len(a.fs))
                    self.assertLessEqual(rows_mirror_err(P, ctx, made_L, made_R), SYM_NOISE_TOL)
        # the case of the report itself
        P, t, m = mirrored([(x, 1.0, 0.1) for x in P1C_XS], 0.1, 0.1, 'Quad', (NOISE8,) * 4)
        a, b = plan_pair(self, P, t, m)
        self.assertEqual((len(a.fs), len(b.fs)), (308, 308))

    def test_b_p1c_frames_250(self):
        """P1-C repro 2: step 0.03999999996 — 250 / 251 frames before the shared decisions."""
        P, t, m = mirrored([(i / 2, 1.0, 0.1) for i in range(3)], 0.25, 0.03999999996, 'Quad',
                           (('noise', {'freq': 3}, False),))
        self.assertEqual(tube.bendRingCount(P, t, P.items[t.src]), 250)
        self.assertEqual(tube.bendRingCount(P, m, P.items[m.src]), 250)
        a, b = plan_pair(self, P, t, m)
        self.assertEqual((a.nr, b.nr), (250, 250))
        self.assertEqual(a.fr, b.fr)
        self.assertEqual(len(a.fs), len(b.fs))
        self.assertLessEqual(loops_mirror_err(P, a, b), SYM_NOISE_TOL)
        made_L, made_R, ctx = convert_pair(P, t, m)
        self.assertEqual(len(ctx.T[made_L[0].id].rows), len(ctx.T[made_R[0].id].rows))
        self.assertLessEqual(rows_mirror_err(P, ctx, made_L, made_R), SYM_NOISE_TOL)

    def test_c_convert_order_and_stash(self):
        """Either half converted first: the other keeps the shared decisions (p['bendShare'] or the live partner), its
        preview matches, and both converted locks have the same loops."""
        for first in ('L', 'R'):
            with self.subTest(first=first):
                P, t, m = mirrored([(x, 1.0, 0.1) for x in P1C_XS], 0.1, 0.1, 'Quad', (NOISE8,) * 4)
                a, b = plan_pair(self, P, t, m)
                if first == 'L':
                    made_L, _ = tube.convertTube(P, t)
                    self.assertIn('bendShare', m.p)
                    curves.rebuild_dirty(P); settle(P)
                    ctx = rows.buildRowTables(P)
                    self.assertIsNotNone(getattr(made_L[0], 'bendTape_', None))
                    nr, fr, src = tube.bendDecisions(P, m, P.items[m.src])
                    self.assertEqual(src, ('stash', tuple(e.id for e in made_L)))
                    self.assertEqual((nr, fr), (a.nr, a.fr))
                    b2 = tube.tubePlan(P, m)
                    self.assertEqual(len(b2.fs), len(a.fs))
                    self.assertLessEqual(max(abs(x - y) for x, y in zip(b2.fs, b.fs)), SYM_NOISE_TOL)
                    made_R, _ = tube.convertTube(P, m)
                else:
                    made_R, _ = tube.convertTube(P, m)
                    self.assertNotIn('bendShare', t.p)              # the positive half decides on its own
                    made_L, _ = tube.convertTube(P, t)
                curves.rebuild_dirty(P); settle(P)
                ctx = rows.buildRowTables(P)
                self.assertEqual(len(ctx.T[made_L[0].id].rows), len(a.fs))
                self.assertEqual(len(ctx.T[made_R[0].id].rows), len(a.fs))
                self.assertLessEqual(rows_mirror_err(P, ctx, made_L, made_R), SYM_NOISE_TOL)
                e_R = ctx.LOCK_CACHE[next(L.key for L in ctx.locks if made_R[0] in L.cs)]
                e_L = ctx.LOCK_CACHE[next(L.key for L in ctx.locks if made_L[0] in L.cs)]
                self.assertIsNone(e_L['play'])
                self.assertEqual(e_R['play'], e_L['tape'])
                self.assertEqual(e_R['tape'], e_L['tape'])

    def test_d_asymmetric_edit_decides_alone(self):
        """A half that is no longer the mirror image (a moved anchor, another noise) takes its own decisions."""
        P, t, m = mirrored([(x, 1.0, 0.1) for x in P1C_XS], 0.1, 0.1, 'Quad', (NOISE8,) * 4)
        cm = P.items[m.src]
        cm.anchors[2].pos = cm.anchors[2].pos.clone().add(V3(0.0, 0.01, 0.0))
        cm.dirty = True
        curves.rebuild_dirty(P)
        self.assertIsNone(tube.bendDecisions(P, m, cm)[2])
        P, t, m = mirrored([(x, 1.0, 0.1) for x in P1C_XS], 0.1, 0.1, 'Quad', (NOISE8,) * 4)
        x = next(x for x in P.items.values() if x.type == 'xmod' and x.tube == m.id)
        x.p = {**x.p, 'freq': 7}
        self.assertIsNone(tube.bendDecisions(P, m, P.items[m.src])[2])
        # a stashed share whose edges moved is not used either
        P, t, m = mirrored([(x, 1.0, 0.1) for x in P1C_XS], 0.1, 0.1, 'Quad', (NOISE8,) * 4)
        made_L, _ = tube.convertTube(P, t)
        self.assertIn('bendShare', m.p)
        a0 = made_L[0].anchors[3]
        a0.pos = a0.pos.clone().add(V3(0.0, 0.0, 0.01))
        self.assertIsNone(tube.bendDecisions(P, m, P.items[m.src])[2])

    def test_e_incremental_partner_change(self):
        """Converted halves: an edit of the positive half rebuilds the negative one (its played decisions changed), and
        the incremental tables equal a full build."""
        P, t, m = mirrored([(x, 1.0, 0.1) for x in P1C_XS], 0.1, 0.1, 'Quad', (NOISE8,) * 4)
        made_L, made_R, ctx = convert_pair(P, t, m)
        key_R = next(L.key for L in ctx.locks if made_R[0] in L.cs)
        self.assertIsNotNone(ctx.LOCK_CACHE[key_R]['play'])
        a = made_L[0].anchors[5]
        a.pos = a.pos.clone().add(V3(0.0, 0.02, 0.0))
        for e in made_L:
            e.dirty = True
        curves.rebuild_dirty(P); settle(P)
        ctx = rows.buildRowTables(P, changed=[e.id for e in made_L], ctx=ctx)
        self.assertIn(made_R[0].id, ctx.LOCKS_REBUILT)
        self.assertIsNone(ctx.LOCK_CACHE[key_R]['play'])
        full = rows.buildRowTables(copy.deepcopy(P))
        for e in made_L + made_R:
            self.assertEqual([q.toArray() for q in ctx.T[e.id].rows], [q.toArray() for q in full.T[e.id].rows])

    def test_f_bend_zero_untouched(self):
        """Bend 0 halves never share (fork.36 path): no decisions, no tape."""
        P, g, _c, t = make_lock([(x, 1.0, 0.1) for x in P1C_XS], profile='Quad', bend=0.0, step=0.1,
                                extras=(NOISE8,) * 4, rot1=31, collapse=False)
        P.S.center.x = 0.1
        g.sym = {'on': True, 'axis': 'x'}
        symmetry.applySymmetry(P, g)
        curves.rebuild_dirty(P)
        m = next(x for x in P.tubes() if x.id != t.id)
        self.assertIsNone(tube.tubePlan(P, m))
        made_L, made_R, ctx = convert_pair(P, t, m)
        self.assertNotIn('bendShare', m.p)
        self.assertEqual(ctx.BEND_TAPES, {})

    @unittest.skipIf(os.environ.get('HM_STRESS') == '0', 'HM_STRESS=0')
    def test_g_symmetry_stress_1112(self):
        """1,112 seeded cases (the 112 of test_bend_density.test_x_symmetry_stress and 1,000 more, with boundary-placed
        inputs): exact discrete counts and sections, <= SYM_NOISE_TOL mirror error, both convert orders."""
        failures = run_stress(self, 1112, seed=37)
        self.assertEqual(failures, [], '\n' + '\n'.join(failures[:60]))


def stress_cases(n, seed):
    rng = random.Random(seed)
    steps = (0.04, 0.07, 0.1, 0.0123, 0.03999999996, 0.09999999999)
    profiles = ('Quad', 'Circle')
    centers = (0.0, 0.25, 0.1, 1.0 / 3.0)

    def make_closed(n_pts, rx=0.25, ry=0.25):
        return [(0.85 + rx * math.cos(2 * math.pi * k / n_pts), 1.2 + ry * math.sin(2 * math.pi * k / n_pts), 0.15)
                for k in range(n_pts)]

    def make_random_pts():
        k = rng.randint(3, 7)
        pts = []; y = 1.0
        for _ in range(k):
            pts.append((rng.uniform(0.45, 1.25), y + rng.uniform(-0.04, 0.04), rng.uniform(0.1, 0.45)))
            y += 0.25
        return pts

    structured = [
        ('k025_5', [(0.25 * k, 1.0, 0.1) for k in range(5)], False),
        ('k025_4', [(0.25 * k, 1.0, 0.1) for k in range(4)], False),
        ('k02_6', [(0.2 * k, 1.0, 0.1) for k in range(6)], False),
        ('i_half', [(i / 2.0, 1.0, 0.1) for i in range(3)], False),
        ('p1c', [(x, 1.0, 0.1) for x in P1C_XS], False),
        ('halfq', [(x, 1.0, 0.1) for x in ([0.1999999995 * i for i in range(5)] + [1.0])], False),
        ('right_angle', [(0.5, 1.0, 0.15), (0.5, 1.5, 0.15), (1.0, 1.5, 0.15), (1.0, 2.0, 0.15)], False),
        ('zigzag', [(0.5 + 0.25 * i, 1.0 + 0.25 * (i % 2), 0.15) for i in range(6)], False),
        ('bend_shape', list(SHAPES['bend']), False),
        ('closed_5', make_closed(5), True),
        ('closed_6', make_closed(6), True),
    ]
    extras_pool = [
        ('none', ()),
        ('noise3', (('noise', {'freq': 3}, False),)),
        ('noise8_1', (NOISE8,)),
        ('noise8_2', (NOISE8,) * 2),
        ('noise8_3', (NOISE8,) * 3),
        ('noise8_4', (NOISE8,) * 4),
        ('curl_1', (('curl', {'d0': 0.5, 'd1': 0.5, 'd2': 0.5, 'd3': 0.5, 'follow': True, 'phase': 40, 'spin': -25}, False),)),
        ('mask_only', (('mask', {}, True),)),
        ('mask_noise3', (('mask', {}, True), ('noise', {'freq': 3}, False))),
    ]
    sym_items = list(test_symmetry_extras.CASES.items())
    extras_pool += [(f'sym_{k}', v) for k, v in sym_items]
    cases = []
    for idx, (cname, cex) in enumerate(sym_items):
        sname, pts, closed = structured[idx % len(structured)]
        cases.append((f'{sname}/{cname}', pts, closed, f'sym_{cname}', cex, steps[idx % len(steps)],
                      profiles[idx % 2], False if closed else bool(idx % 2), (0, 31)[idx % 2], centers[idx % len(centers)]))
    while len(cases) < n:
        if rng.random() < 0.55:
            sname, pts, closed = rng.choice(structured)
        else:
            pts = make_random_pts(); sname, closed = f'rand_{len(pts)}', False
        ename, cex = rng.choice(extras_pool)
        cases.append((f'{sname}/{ename}', pts, closed, ename, cex, rng.choice(steps), rng.choice(profiles),
                      False if closed else rng.choice((True, False)), rng.choice((0, 31)), rng.choice(centers)))
    return cases


def run_stress(tc, n, seed):
    failures = []
    for idx, (label, pts, closed, ename, cex, step, prof, collapse, rot1, cx) in enumerate(stress_cases(n, seed)):
        desc = f'case {idx} [{label} closed={closed} step={step} prof={prof} collapse={collapse} rot1={rot1} cx={cx}]'
        P, g, c, t = make_lock(pts, profile=prof, closed=closed, bend=15.0, step=step, extras=cex, rot1=rot1,
                               collapse=collapse)
        if ename == 'sym_anchor' and len(c.anchors) > 1:
            t.p = tubeanchor.edited(c, t.p, [c.anchors[1].id], f=0.3); t.dirty = True
        elif ename == 'sym_tilt' and len(c.anchors) > 1:
            t.p = tubeanchor.edited(c, t.p, [c.anchors[1].id], r=90); t.dirty = True
        P.S.center.x = cx
        g.sym = {'on': True, 'axis': 'x'}
        symmetry.applySymmetry(P, g)
        curves.rebuild_dirty(P)
        m = next(x for x in P.tubes() if x.id != t.id)
        a, b = tube.tubePlan(P, t), tube.tubePlan(P, m)
        if a is None or b is None:
            failures.append(f'{desc}: plan is None'); continue
        if a.state != b.state:
            failures.append(f'{desc}: state {a.state!r} != {b.state!r}')
        if a.state == 'off' and b.state == 'off':
            continue                                                # (both the fork.36 result)
        if a.nr != b.nr or a.fr != b.fr:
            failures.append(f'{desc}: nr {a.nr}/{b.nr}, fr shared={a.fr == b.fr}')
        if len(a.fs) != len(b.fs) or len(a.faces) != len(b.faces):
            failures.append(f'{desc}: fs {len(a.fs)}/{len(b.fs)} faces {len(a.faces)}/{len(b.faces)}')
            continue
        d_fs = max(abs(x - y) for x, y in zip(a.fs, b.fs))
        if not d_fs <= SYM_NOISE_TOL:
            failures.append(f'{desc}: max|fs|={d_fs:.3e}')
        err = loops_mirror_err(P, a, b)
        if not err <= SYM_NOISE_TOL:
            failures.append(f'{desc}: preview worst/len={err:.3e}')
        if idx % 5 == 0:
            made_L, made_R, ctx = convert_pair(P, t, m, first='L' if idx % 10 == 0 else 'R')
            nl = [len(ctx.T[e.id].rows) for e in made_L]; nr_ = [len(ctx.T[e.id].rows) for e in made_R]
            if len(made_L) != len(made_R) or nl != nr_:
                failures.append(f'{desc}: convert rows {nl} != {nr_}')
            elif nl[0] != len(a.fs):
                failures.append(f'{desc}: convert rows {nl[0]} != preview {len(a.fs)}')
            else:
                err = rows_mirror_err(P, ctx, made_L, made_R)
                if not err <= SYM_NOISE_TOL:
                    failures.append(f'{desc}: convert worst/len={err:.3e}')
    return failures


if __name__ == '__main__':
    unittest.main(verbosity=2)
