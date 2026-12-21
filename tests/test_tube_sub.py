# SPDX-License-Identifier: GPL-3.0-or-later
"""fork.36: strand offsets, local frame changes, the mirrored copy and conversion."""
import copy
import math
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(1, str(Path(__file__).resolve().parent))

from tube_baseline import CASES, SHAPES, lock
from hairmesh.core import curves, edit, symmetry, tube
from hairmesh.core import tubeanchor as TA, tubesub as SUB
from hairmesh.core.vec3 import V3

NR = tube.TUBE_NR
ZERO = (0.0, 0.0, 0.0)
DELTA = (0.075, -0.043, 0.019)


def xyz(q):
    return tuple(float(v).hex() for v in (q.x, q.y, q.z))


def axes(f):
    return tuple(map(xyz, (f.p, f.N, f.B, f.T)))


def frames(P, c, t, nr=NR):
    return tube._frames(P, t, c, nr, TA.evaluator(c, t.p))


def values(c, t):
    t.p = TA.edited(c, t.p, [c.anchors[1].id], s=1.3, r=82, f=0.35)


class Data(unittest.TestCase):
    def test_bad_data(self):
        P, c, t = lock('two')
        for sub in (None, [], 'x', {}, {'v': 1, 'a': ()}, *({'v': v, 'a': []} for v in (True, 1.0, 2, '1'))):
            t.p = p = {'sub': sub}
            self.assertFalse(SUB.has(p) or SUB.on(p) or SUB.moved(p))
            self.assertEqual(SUB.rows(p), ())
            self.assertIsNone(SUB.field(p))
            self.assertIsNone(SUB.key(p))
            for q in (SUB.made(P, t), SUB.placed(p, {}), SUB.removed(p, [1]), SUB.reset(p),
                      SUB.switched(p, True), SUB.resampled(p, 8, False), SUB.without(p)):
                self.assertIs(q, p)
            q, aid = SUB.inserted(p, 0.2, False)
            self.assertIs(q, p)
            self.assertIsNone(aid)
        bad = [None, {}, [1, 0.2], [1, 0.2, 0, 0, 0, 0], [1.0, 0.2, 1, 2, 3], [True, 1, 0, 0, 0]]
        for v in (False, '2', None, float('nan'), math.inf, -math.inf, 10**400):
            for i in range(1, 5):
                r = [123, 0.1, 1, 2, 3]; r[i] = v
                bad.append(r)
        bad.extend([[9, t, 0, 0, 0] for t in (0, -0.1, 1.01)])
        a = bad + [[4, 0.8, 1, 1, 1], (4, 0.25, 2, 1, 0), [1, 0.25, 2, 2, 2], [2, 0.2500009, 1, 1, 1],
                   [2, 0.2500011, 2, 3, 4], [1, 1, 0, 0, 0]]
        p = {'sub': {'v': 1, 'a': a, 'off': 1}}
        before = copy.deepcopy(p)
        self.assertTrue(SUB.on(p))
        self.assertEqual(SUB.rows(p), ((4, 0.25, 2, 1, 0), (2, 0.2500011, 2, 3, 4), (1, 1, 0, 0, 0)))
        self.assertTrue(all(type(x) is float for r in SUB.rows(p) for x in r[1:]))
        self.assertEqual(len(SUB.reset(p)['sub']['a']), 3)
        self.assertEqual(p, before)

    def test_extreme_values(self):
        # fork.36: reject out-of-range ids (incl. bool, <=0, >2**31-1) and offsets > 1e12 on read (> 1e6 on placed); keep field/resampled finite.
        id_max = (1 << 31) - 1
        bad_rows = [
            [10**400, 0.1, 0.1, 0, 0],
            [True, 0.15, 0.1, 0, 0],
            [False, 0.16, 0.1, 0, 0],
            [0, 0.17, 0.1, 0, 0],
            [-5, 0.18, 0.1, 0, 0],
            [id_max + 1, 0.19, 0.1, 0, 0],
            [10, 0.2, 1e308, 0, 0],
            [11, 0.25, 0, -1e308, 0],
            [12, 0.3, 0, 0, 1e13],
            [13, 0.35, -1e13, 0, 0],
        ]
        good_rows = [
            [1, 0.4, 1e6, -1e6, 0.5],
            [2, 0.6, 1.5e6, -1e12, 1e12],
            [id_max, 1.0, -5e5, 1e6, -1e6],
        ]
        p = {'sub': {'v': 1, 'a': bad_rows + good_rows}}
        before = copy.deepcopy(p)
        rows = SUB.rows(p)
        self.assertEqual(rows, ((1, 0.4, 1e6, -1e6, 0.5), (2, 0.6, 1.5e6, -1e12, 1e12), (id_max, 1.0, -5e5, 1e6, -1e6)))
        for closed in (False, True):
            f = SUB.field(p, closed)
            self.assertIsNotNone(f)
            for k in range(21):
                vals = f(k / 20)
                self.assertTrue(all(math.isfinite(x) for x in vals))
            res = SUB.resampled(p, 8, closed)
            self.assertEqual(len(res['sub']['a']), 8)
            r_rows = SUB.rows(res)
            self.assertEqual(len(r_rows), 8)
            for aid, t, n, b, u in r_rows:
                self.assertIs(type(aid), int)
                self.assertTrue(1 <= aid <= id_max)
                self.assertTrue(all(math.isfinite(x) for x in (t, n, b, u)))
                self.assertTrue(all(abs(x) <= 1e12 for x in (n, b, u)))
        ins, aid = SUB.inserted(p, 0.7, False)
        self.assertIs(type(aid), int)
        self.assertTrue(1 <= aid <= id_max)
        self.assertEqual(len(SUB.rows(ins)), 4)
        # placed ignores offsets above the 1e6 input limit without dropping the anchor.
        pl = SUB.placed(p, {1: (1e308, 0, 0), 2: (1e6 + 1, 0, 0), id_max: (0, -1e6 - 1, 0)})
        self.assertEqual(SUB.rows(pl), rows)
        # All-unreadable v1 drops bad rows on next write and yields finite resampled output.
        only_bad = {'sub': {'v': 1, 'a': [[10**400, 0.5, 1, 0, 0], [True, 0.6, 1, 0, 0], [1, 0.7, 1e308, 0, 0]]}}
        self.assertEqual(SUB.rows(only_bad), ())
        self.assertIsNone(SUB.field(only_bad))
        cleaned = SUB.resampled(only_bad, 4, False)
        self.assertEqual(len(SUB.rows(cleaned)), 4)
        self.assertTrue(all(all(math.isfinite(x) for x in r[1:]) for r in SUB.rows(cleaned)))
        # Unknown version stays untouched.
        v2 = {'sub': {'v': 2, 'a': [[10**400, 0.5, 1e308, 0, 0]]}}
        self.assertIs(SUB.resampled(v2, 4, False), v2)
        self.assertEqual(p, before)

    def test_made_empty_v1_and_v2(self):
        # fork.36: made populates empty v1 sub (preserving off=True) and leaves unknown v2 sub intact.
        P, c, t = lock('two')
        for raw, want_off in (({'v': 1, 'a': []}, False),
                              ({'v': 1, 'a': [['bad']], 'off': True}, True),
                              ({'v': 1, 'a': [], 'off': 1}, False)):
            t.p = p = {'sub': raw}
            before = copy.deepcopy(p)
            out = SUB.made(P, t, 4)
            self.assertEqual(p, before)
            self.assertEqual(len(SUB.rows(out)), 4)
            if want_off:
                self.assertIs(out['sub'].get('off'), True)
            else:
                self.assertNotIn('off', out['sub'])
        t.p = v2 = {'sub': {'v': 2, 'a': []}}
        self.assertIs(SUB.made(P, t, 4), v2)

    def test_counts_and_limits(self):
        P, c, t = lock('two')
        self.assertEqual(SUB.suggested(P, t), 4)
        noise = tube.newExtra(P, t, 'noise')
        noise.p['freq'] = 5.1
        self.assertEqual(SUB.suggested(P, t), 11)
        x = tube.newExtra(P, t, 'curl')
        y = tube.newExtra(P, t, 'curl')
        self.assertEqual(SUB.suggested(P, t), 32)
        y.visible = False
        x.p['d0'] = 1.51
        self.assertEqual(len(SUB.rows(SUB.made(P, t))), 25)
        x.p['d0'] = math.inf; noise.p['freq'] = math.nan
        self.assertEqual(SUB.suggested(P, t), 4)
        p = SUB.made(P, t, 0)
        self.assertEqual(SUB.rows(p), ((1, 1, *ZERO),))
        self.assertEqual(len(SUB.rows(SUB.resampled(p, 99, False))), 48)
        self.assertEqual(len(SUB.rows(SUB.made(P, t, 99))), 48)
        full = {'sub': {'v': 1, 'a': [[i, i/100, *ZERO] for i in range(1, 49)]}}
        for q, u in [(p, u) for u in (None, True, -1, 0, 0.019, 0.981, 1, 1.01, math.nan, math.inf)] + [(full, 0.9)]:
            out, aid = SUB.inserted(q, u, False)
            self.assertIs(out, q)
            self.assertIsNone(aid)
        self.assertEqual(SUB.inserted(p, 0.02, False)[1], 2)

    def test_copy_on_write_and_edits(self):
        P, c, t = lock('two')
        self.assertIs(SUB.without(t.p), t.p)
        p = SUB.made(P, t, 4)
        p = SUB.placed(p, {1: (1.2345678912, -0.0, 1e-12), 2: (1, 2), 3: (math.inf, 0, 0), 4: DELTA, 20: DELTA})
        self.assertEqual(SUB.rows(p)[0][2:], (1.23456789, 0, 1e-12))
        self.assertEqual(SUB.rows(p)[0][3].hex(), 0.0.hex())
        self.assertEqual([r[2:] for r in SUB.rows(p)[1:3]], [ZERO, ZERO])
        self.assertEqual(SUB.key(p), tuple(r[1:] for r in SUB.rows(p)))
        f = SUB.field(p)
        p = t.p = SUB.switched(p, False)
        p['sub']['other'] = 13
        before = copy.deepcopy(p)
        self.assertTrue(SUB.has(p))
        self.assertFalse(SUB.on(p) or SUB.moved(p))
        self.assertIsNone(SUB.key(p))
        self.assertIsNone(SUB.field(p))
        ins, aid = SUB.inserted(p, 0.125, False)
        self.assertEqual(aid, 5)
        self.assertEqual(SUB.rows(ins)[0][:2], (5, 0.125))
        sample = SUB.resampled(p, 8, False)
        self.assertEqual([r[0] for r in SUB.rows(sample)], list(range(5, 13)))
        for _, u, *d in SUB.rows(sample) + SUB.rows(ins)[:1]:
            self.assertEqual(d, [float(f'{v:.9g}') for v in f(u)])
        gone = SUB.removed(p, [1, 4])
        self.assertEqual(SUB.rows(gone), ((2, 0.5, *ZERO), (3, 0.75, *ZERO), (4, 1, *ZERO)))
        self.assertEqual(SUB.rows(SUB.reset(p, [1]))[-1][2:], DELTA)
        self.assertTrue(all(r[2:] == ZERO for r in SUB.rows(SUB.reset(p))))
        enabled = SUB.switched(p, True)
        self.assertNotIn('off', enabled['sub'])
        self.assertTrue(SUB.moved(enabled))
        for q in (ins, sample, gone, SUB.made(P, t, 3), SUB.reset(p, [1]), SUB.reset(p), enabled,
                  SUB.placed(p, {3: DELTA}), SUB.switched(p, False)):
            self.assertIsNot(q, p)
            self.assertIsNot(q['sub'], p['sub'])
            self.assertEqual(q['sub']['other'], 13)
            if q is not enabled:
                self.assertIs(q['sub']['off'], True)
            a = q['sub']['a']
            self.assertIsNot(a, p['sub']['a'])
            self.assertTrue(all(type(r) is list and all(r is not old for old in p['sub']['a']) for r in a))
            self.assertEqual(len(set(map(id, a))), len(a))
        self.assertNotIn('sub', SUB.without(p))
        self.assertEqual(p, before)

    def test_hermite_root_tip_and_closed_seam(self):
        p = {'sub': {'v': 1, 'a': [[1, 1, 2, 4, -1]]}}
        self.assertEqual(SUB.field(p)(0.5), (0.625, 1.25, -0.3125))
        self.assertEqual(SUB.field(p, True)(0.5), ZERO)
        p['sub']['a'][:0] = [[2, 0.2, 0.3, -1, 2], [3, 0.7, 1.2, 0, -1]]
        f = SUB.field(p); loop = SUB.field(p, True)
        for _, t, n, b, u in SUB.rows(p):
            self.assertEqual(f(t), (n, b, u))
            self.assertEqual(loop(t), (n, b, u) if t < 1 else ZERO)
        self.assertEqual(f(-1), ZERO)
        self.assertEqual(f(2), (2, 4, -1))
        # First component has a nonzero interior slope from fork.32's parabola.
        m = TA._slopes([0.2, 0.5, 0.3], [0, 0.3, 1.2, 2])
        self.assertAlmostEqual(f(0.1)[0], 0.15 - 0.025 * m[1])
        h = 1e-8
        for v in (*f(h), *loop(h), *loop(1 - h)):
            self.assertLess(abs(v) / h, 2e-6)
        p['sub']['a'].pop()
        self.assertEqual(SUB.field(p)(1), ZERO)


def snapshot(case, mode):
    P, c, t = lock(**CASES[case if case != 'values' else 'curl_thin'])
    if case == 'values':
        values(c, t)
    if mode != 'none':
        t.p = SUB.made(P, t, 8)
        if mode == 'off':
            t.p = SUB.switched(SUB.placed(t.p, {3: DELTA, 8: DELTA}), False)
    out = []
    for nr in (NR, tube.CONVERT_NR):
        F, twist, thick = frames(P, c, t, nr)
        rings = tube.tubeRings(P, t, c, nr)
        out.append(([list(map(xyz, r)) for r in rings], list(map(axes, F)), list(map(xyz, t.cl)),
                    *([float(x).hex() for x in seq] if seq is not None else None for seq in (twist, thick))))
    edges, _ = tube.convertTube(P, t)
    out.append([[(xyz(a.pos), a.sec) for a in e.anchors] for e in edges])
    return out


class Evaluation(unittest.TestCase):
    def test_no_change_bit_for_bit(self):
        for case in (*CASES, 'values'):
            ref = snapshot(case, 'none')
            for mode in ('zero', 'off'):
                with self.subTest(case=case, mode=mode):
                    self.assertEqual(snapshot(case, mode), ref)

    def test_strand_handles_and_projection(self):
        P, c, t = lock('bend', extras=(('noise', {}, False),))
        self.assertIsNone(tube.strand(P, t, None))
        self.assertEqual(tube.strandShare(P, t, None, V3()), 0)
        s0 = tube.strand(P, t, c)
        self.assertEqual(s0.at, {})
        self.assertEqual(len(s0.line), NR)
        t.p = SUB.placed(SUB.made(P, t, 4), {1: DELTA, 4: (0.01, 0.02, 0.03)})
        t.p, aid = SUB.inserted(t.p, 38 / 95, False)
        s = tube.strand(P, t, c)
        self.assertIs(tube.strand(P, t, c), s)
        self.assertEqual(s.share, sorted(set(s.share)))
        self.assertEqual(len(s.share), NR + 3)
        self.assertIs(s.at[aid], s.line[s.share.index(38 / 95)])
        tube.tubeRings(P, t, c, NR)
        self.assertEqual([xyz(q) for q in t.cl], [xyz(s.line[s.share.index(i / 95)]) for i in range(NR)])
        for k, share, n, b, u in SUB.rows(t.p):
            i = min(94, int(share * 95))
            base = s0.line[i].clone().lerp(s0.line[i + 1], share * 95 - i)
            self.assertLess(base.distanceTo(s.base[k]), 1e-14)
            N, B, T = s.frame[k]
            self.assertLess(V3().crossVectors(N, T).distanceTo(B), 1e-12)
            want = base.addScaledVector(N, n).addScaledVector(B, b).addScaledVector(T, u)
            self.assertLess(want.distanceTo(s.at[k]), 1e-14)
            self.assertIs(s.at[k], s.line[s.share.index(share)])
            self.assertAlmostEqual(tube.strandShare(P, t, c, s.at[k]), share)
        i = s.share.index(0.25)
        point = s.line[i].clone().lerp(s.line[i + 1], 0.37)
        self.assertAlmostEqual(tube.strandShare(P, t, c, point), 0.25 + 0.37 * (s.share[i + 1] - 0.25))
        t.p = SUB.switched(t.p, False)
        off = tube.strand(P, t, c)
        self.assertEqual(off.share, s.share)
        for k in s.at:
            self.assertEqual(xyz(off.at[k]), xyz(s.base[k]))
        c.arc = None
        self.assertIsNone(tube.strand(P, t, c))

    def test_fixed_root_and_local_change(self):
        P, c, t = lock('bend', collapse=False)
        before = frames(P, c, t)[0]
        rings = tube.tubeRings(P, t, c, NR)
        t.p = SUB.placed(SUB.made(P, t, 8), {4: DELTA})
        after = frames(P, c, t)[0]
        changed = tube.tubeRings(P, t, c, NR)
        self.assertEqual(len(rings), len(changed))
        self.assertEqual(axes(before[0]), axes(after[0]))
        self.assertNotEqual(xyz(before[47].p), xyz(after[47].p))
        for i in range(NR):
            if (i + 1) / 95 <= 3/8 or (i - 1) / 95 >= 5/8:
                self.assertEqual(axes(before[i]), axes(after[i]))
                self.assertEqual(list(map(xyz, rings[i])), list(map(xyz, changed[i])))
        # Moving the first handle still gives a zero derivative at the root.
        t.p = SUB.placed(t.p, {1: DELTA})
        self.assertEqual(xyz(frames(P, c, t)[0][0].p), xyz(before[0].p))
        self.assertLess(math.hypot(*SUB.field(t.p)(1e-8)) / 1e-8, 2e-7)

    def test_root_and_closed_seam_frame_preserved(self):
        # fork.36: zero slope at the root (and closed seam) keeps the end frame direction unchanged.
        P, c, t = lock('two')
        before = {nr: frames(P, c, t, nr)[0][0] for nr in (NR, tube.CONVERT_NR)}
        t.p = SUB.placed(SUB.made(P, t, 48), {1: (0.1, 0, 0)})
        for nr in (NR, tube.CONVERT_NR):
            f0 = before[nr]
            f1 = frames(P, c, t, nr)[0][0]
            self.assertEqual(f1.p.distanceTo(f0.p), 0.0)
            self.assertGreaterEqual(f1.T.dot(f0.T), 1 - 1e-9)
            self.assertGreaterEqual(f1.N.dot(f0.N), 1 - 1e-9)
            self.assertGreaterEqual(f1.B.dot(f0.B), 1 - 1e-9)

        Q, cq, tq = lock('bend', closed=True, collapse=False)
        before_q = {nr: (frames(Q, cq, tq, nr)[0][0], frames(Q, cq, tq, nr)[0][-1]) for nr in (NR, tube.CONVERT_NR)}
        tq.p = SUB.placed(SUB.made(Q, tq, 48), {1: (0.1, 0, 0), 47: (0.1, 0, 0)})
        for nr in (NR, tube.CONVERT_NR):
            F = frames(Q, cq, tq, nr)[0]
            for f0, f1 in zip(before_q[nr], (F[0], F[-1])):
                self.assertEqual(f1.p.distanceTo(f0.p), 0.0)
                self.assertGreaterEqual(f1.T.dot(f0.T), 1 - 1e-9)
                self.assertGreaterEqual(f1.N.dot(f0.N), 1 - 1e-9)
                self.assertGreaterEqual(f1.B.dot(f0.B), 1 - 1e-9)

    def test_large_edit_does_not_turn_later_sections(self):
        P, c, t = lock(**CASES['curl_follow'])
        ts = [0.51, 0.623, 0.89, 0.97]
        before = tube.ringsAt(P, t, c, ts)
        t.p = SUB.placed(SUB.made(P, t, 8), {3: (1.1, -0.6, 0.3)})
        after = tube.ringsAt(P, t, c, ts)
        for a, b in zip(before, after, strict=True):
            self.assertEqual(list(map(xyz, a)), list(map(xyz, b)))

    def test_first_edit_on_tight_curls(self):
        for turns in (6, 16):
            with self.subTest(turns=turns):
                P, c, t = lock('bend')
                x = tube.newExtra(P, t, 'curl')
                x.p.update({f'd{k}': turns / 4 for k in range(4)}, follow=True)
                before = tube.tubeRings(P, t, c, NR)
                t.p = SUB.made(P, t)
                count = len(SUB.rows(t.p)); k = count // 2
                self.assertEqual(count, min(32, turns * 4))
                t.p = SUB.placed(t.p, {k: DELTA})
                after = tube.tubeRings(P, t, c, NR)
                F = frames(P, c, t)[0]
                base = tube._extras_frames(P, t, c, [x], NR, thin=False)[0]
                last = len(before) - 1
                self.assertEqual(len(after), len(before))
                for i in range(last + 1):
                    if (i + 1) / last <= (k - 1) / count or (i - 1) / last >= (k + 1) / count:
                        self.assertIs(F[i], base[i])
                        self.assertEqual(list(map(xyz, before[i])), list(map(xyz, after[i])))

    def test_opposite_tangents(self):
        P, c, t = lock('two')
        t.p = SUB.placed(SUB.made(P, t, 4), {2: (0.001, 0, -2.0)})
        F = frames(P, c, t)[0]
        base = tube.sweepFrames(P, c, NR)
        self.assertTrue(any(a.T.dot(b.T) < -0.98 for a, b in zip(base, F)))
        for f in F:
            for v in (f.T, f.N, f.B):
                self.assertTrue(all(math.isfinite(x) for x in (v.x, v.y, v.z)))
                self.assertAlmostEqual(v.length(), 1, places=12)
            self.assertAlmostEqual(f.T.dot(f.N), 0, places=12)
            self.assertLess(V3().crossVectors(f.N, f.T).distanceTo(f.B), 1e-12)

    def test_display_axes_at_convert_count(self):
        with patch.dict(SHAPES, flip=[(1, 0, 0), (1.0036, 0.001, 0), (1.0036, 1, 0)]):
            P, c, t = lock('flip')
        E = tube.editFrames(P, t, c)
        self.assertIs(tube.editFrames(P, t, c), E)
        self.assertLess(E[-1].N.dot(tube.sweepFrames(P, c, 200)[-1].N), -0.99)
        t.p = SUB.placed(SUB.made(P, t, 3), {3: DELTA})
        want = tube.strand(P, t, c).at[3]
        for nr in (96, 200):
            self.assertEqual(xyz(frames(P, c, t, nr)[0][-1].p), xyz(want))
        P.S.center.x += 0.1
        self.assertIsNot(tube.editFrames(P, t, c), E)

    def test_thin_reads_moved_line_and_preserves_base(self):
        P, c, t = lock(**CASES['curl_thin'])
        values(c, t)
        old = frames(P, c, t)[2]
        t.p = SUB.placed(SUB.made(P, t, 6), {3: (0.4, 0.2, -0.35)})
        ex = tube.activeExtras(P, t)
        base = tube._extras_frames(P, t, c, ex, NR, thin=False)
        original = list(base[2])
        with patch.object(tube, 'thinCrowded', wraps=tube.thinCrowded) as thin:
            tube.tubeRings(P, t, c, NR)
            thin.assert_called_once()
            self.assertEqual(thin.call_args.args[3], t.cl)
            self.assertIsNot(thin.call_args.args[4], base[2])
        self.assertEqual(base[2], original)
        expected = list(original)
        tube.thinCrowded(P, t, ex[0], t.cl, expected, ex)
        self.assertEqual(frames(P, c, t)[2], expected)
        self.assertNotEqual(expected, old)

    def test_base_and_preview_memo(self):
        P, c, t = lock(**CASES['curl_thin'])
        with patch.object(tube, 'applyExtras', wraps=tube.applyExtras) as apply:
            t.p = SUB.placed(SUB.made(P, t, 8), {3: DELTA})
            a = frames(P, c, t)
            t.p = SUB.placed(t.p, {4: DELTA})
            b = frames(P, c, t)
            self.assertIsNot(a, b)
            self.assertIs(a[1], b[1])
            tube.strand(P, t, c)
            preview = copy.copy(t); preview.p = dict(t.p)
            preview.profs = [tube.builtinProfile('Diamond') for _ in range(3)]
            preview.profile = preview.profs[0]
            tube.rebuildTube(P, preview)
            self.assertIs(frames(P, c, preview), b)
            apply.assert_called_once()
            t.p = SUB.reset(t.p)
            ordinary = frames(P, c, t)
            t.p = SUB.without(t.p)
            self.assertIs(frames(P, c, t), ordinary)
            self.assertEqual(apply.call_count, 2)

    def test_mask_hidden_target_deleted(self):
        P, c, t = lock(**CASES['noise'])
        hidden = tube.newExtra(P, t, 'curl'); hidden.visible = False
        mask = tube.newExtra(P, t, 'mask')
        mask.mask = [1, 1]; mask.p['only'] = [hidden.id]
        t.p = SUB.placed(SUB.made(P, t, 5), {2: DELTA})
        before = tube.strand(P, t, c)
        edit.deleteItem(P, hidden.id)
        self.assertEqual(mask.p['only'], [hidden.id])
        after = tube.strand(P, t, c)
        self.assertIsNot(after, before)
        self.assertGreater(before.base[2].distanceTo(after.base[2]), 1e-4)
        self.assertAlmostEqual(after.at[2].distanceTo(after.base[2]), math.hypot(*DELTA))
        self.assertEqual(xyz(after.base[2]), xyz(tube.sweepFrames(P, c, NR)[38].p))


def reflected(q, cx):
    return V3(2 * cx - q.x, q.y, q.z)


def mirror(P, c, t):
    """Apply Symmetry's copy of a lock without extras (fork.33 mirrors the extras): sub through SUB.mirrored"""
    def profile(prof):
        return [[-x, y] for x, y in prof][::-1]

    other = edit.makeCurve(P, c.parent)
    other.anchors = [edit.newAnchor(P, reflected(a.pos, P.S.center.x)) for a in c.anchors]
    curves.rebuild_dirty(P)
    m = tube.newTube(P, other, profile(t.profile))
    m.profs = [profile(prof) for prof in t.profs]
    amap = {a.id: b.id for a, b in zip(c.anchors, other.anchors)}
    m.p = SUB.mirrored(TA.renamed(t.p, amap, -1))
    for k in ('rot0', 'rot1', 'rot2'):
        m.p[k] *= -1
    return other, m


class Mirror(unittest.TestCase):
    def test_mirrored_data(self):
        p = {'r0': 1, 'sub': {'v': 1, 'off': True, 'x': [1], 'a': [[3, 0.5, 1, 0.0, 2], [1, 1, -1, -0.25, 0], [7, 0.2, 0, 2.5, 0]]}}
        before = copy.deepcopy(p)
        q = SUB.mirrored(p)
        self.assertEqual(p, before)
        self.assertIsNot(q, p); self.assertIsNot(q['sub'], p['sub']); self.assertIsNot(q['sub']['a'], p['sub']['a'])
        self.assertTrue(all(all(r is not old for old in p['sub']['a']) for r in q['sub']['a']))
        self.assertEqual(SUB.rows(q), ((7, 0.2, 0, -2.5, 0), (3, 0.5, 1, 0, 2), (1, 1, -1, 0.25, 0)))
        self.assertTrue(all(math.copysign(1, r[3]) == 1 for r in SUB.rows(q) if r[3] == 0))
        self.assertIs(q['sub']['off'], True); self.assertEqual(q['r0'], 1)
        self.assertEqual(SUB.rows(SUB.mirrored(q)), SUB.rows(p))
        self.assertIs(SUB.mirrored({'r0': 1}).get('sub'), None)
        bad = {'sub': {'v': 2, 'a': [[1, 0.5, 0, 1, 0]]}}
        out = SUB.mirrored(bad)
        self.assertEqual(out, bad); self.assertIsNot(out['sub'], bad['sub']); self.assertIsNot(out['sub']['a'][0], bad['sub']['a'][0])

    def test_live_mirror_line_and_corners(self):
        for case in ('sub', 'tilt'):
            with self.subTest(case=case):
                P, c, t = lock('bend', profile='Trapezoid', rot0=12, rot1=-29, rot2=41, collapse=False)
                P.S.center.x = cx = 0.125
                tube.ownProfs(t)[1][0] = [-0.84, -0.25]
                if case == 'tilt':
                    values(c, t)
                t.p = SUB.placed(SUB.made(P, t, 7), {1: DELTA, 4: (-0.12, 0.2, 0.08), 7: DELTA})
                other, m = mirror(P, c, t)
                A = tube.tubeRings(P, t, c, NR); B = tube.tubeRings(P, m, other, NR)
                tol = 1e-9 * c.arc[-1]
                for p, q in zip(t.cl, m.cl, strict=True):
                    self.assertLess(reflected(p, cx).distanceTo(q), tol)
                for a, b in zip(A, B, strict=True):
                    for p, q in zip(a, reversed(b), strict=True):
                        self.assertLess(reflected(p, cx).distanceTo(q), tol)
                s = tube.strand(P, t, c); z = tube.strand(P, m, other)
                for k in s.at:
                    self.assertLess(reflected(s.at[k], cx).distanceTo(z.at[k]), tol)
                    (N, B_, T), (N2, B2, T2) = s.frame[k], z.frame[k]
                    self.assertLess(reflected(N, 0).distanceTo(N2), tol)
                    self.assertLess(reflected(T, 0).distanceTo(T2), tol)
                    self.assertLess(reflected(B_, 0).multiplyScalar(-1).distanceTo(B2), tol)   # right-handed frames


def distance(p, line):
    best = math.inf
    for a, b in zip(line, line[1:]):
        d = b.clone().sub(a)
        u = p.clone().sub(a).dot(d) / d.lengthSq() if d.lengthSq() else 0
        best = min(best, p.distanceTo(a.clone().lerp(b, max(0, min(1, u)))))
    return best


class Convert(unittest.TestCase):
    def test_sections_and_folded_tip(self):
        for anchored in (False, True):
            with self.subTest(anchored=anchored):
                P, c, t = lock(**CASES['curl_follow'])
                if anchored:
                    values(c, t)
                t.p = SUB.placed(SUB.made(P, t, 7), {3: DELTA, 7: (0.12, 0.05, -0.04)})
                end = frames(P, c, t, tube.CONVERT_NR)[0][-1].p
                self.assertGreater(end.distanceTo(c.samples[-1].p), 0.01)
                required = set(TA.fractions(c))
                for k in (3, 7):
                    required.update(((k - 1) / 7, k / 7, ((k - 1) / 7 + k / 7) / 2))
                    if k < 7:
                        required.update(((k + 1) / 7, (k / 7 + (k + 1) / 7) / 2))
                expected = tube.ringsAt(P, t, c, sorted(required), tube.CONVERT_NR)
                edges, _ = tube.convertTube(P, t)
                tip = edges[0].anchors[-1]
                self.assertEqual(xyz(tip.pos), xyz(end))
                self.assertIsNot(tip.pos, end)
                for j, edge in enumerate(edges):
                    self.assertIs(edge.anchors[-1], tip)
                    self.assertEqual([a.sec for a in edge.anchors], list(range(len(edge.anchors))))
                    positions = [xyz(a.pos) for a in edge.anchors]
                    for ring in expected[:-1]:
                        self.assertIn(xyz(ring[j]), positions)

    def test_edge_distance(self):
        # Constant radius on a straight source isolates the error of following the edited strand.
        P, c, t = lock('two', collapse=False)
        radius = t.p['r0']
        t.p = SUB.placed(SUB.made(P, t, 6), {3: (0.022, -0.012, 0.004), 6: (0.012, 0.01, 0)})
        rings = tube.tubeRings(P, t, c, tube.CONVERT_NR)
        edges, _ = tube.convertTube(P, t)
        curves.rebuild_dirty(P)
        worst = 0
        self.assertEqual(len(edges), len(rings[0]))
        for j, edge in enumerate(edges):
            ps = [s.p for s in edge.samples]; qs = [r[j] for r in rings]
            worst = max(worst, max(distance(p, qs) for p in ps), max(distance(q, ps) for q in qs))
        print(f'Convert max edge distance {worst:.9g} ({worst / radius:.3%} of radius)')
        # Allow at most 1% of the full profile width, measured in both directions.
        self.assertLess(worst, 0.02 * radius)

    def test_mid_ring_anchor_exact_rings_and_convert(self):
        # fork.36: ringsAt and convertTube evaluate the offset field directly at t between rings.
        P, c, t = lock('two', collapse=False)
        p0, p1 = c.anchors[0].pos, c.anchors[1].pos
        src_p = p0.clone().lerp(p1, 0.5)
        src_T = p1.clone().sub(p0).normalize()
        h = V3(p0.x - P.S.center.x, 0.0, p0.z - P.S.center.z)
        src_N = tube._perp(h, src_T).normalize()
        src_B = V3().crossVectors(src_N, src_T).normalize()
        n0, b0, u0 = 0.1, 0.0, 0.0
        want = src_p.clone().addScaledVector(src_N, n0).addScaledVector(src_B, b0).addScaledVector(src_T, u0)

        t.p = SUB.placed(SUB.made(P, t, 48), {24: (n0, b0, u0)})
        st = tube.strand(P, t, c)
        self.assertLess(st.at[24].distanceTo(want), 1e-12)

        def center(pts):
            q = V3()
            for p in pts:
                q.add(p)
            return q.multiplyScalar(1 / len(pts))

        for nr in (NR, tube.CONVERT_NR):
            ring = tube.ringsAt(P, t, c, [0.5], nr)[0]
            c_ring = center(ring)
            self.assertLess(c_ring.distanceTo(want), 1e-6)
            self.assertLess(c_ring.distanceTo(st.at[24]), 1e-6)

        edges, _ = tube.convertTube(P, t)
        centers = [center([e.anchors[k].pos for e in edges]) for k in range(len(edges[0].anchors))]
        nearest = min(centers, key=lambda q: q.distanceTo(want))
        self.assertLess(nearest.distanceTo(want), 1e-6)
        self.assertLess(nearest.distanceTo(st.at[24]), 1e-6)

    def test_convert_section_cap_160(self):
        # fork.36: moved strand knots + dense curl grid stay within the 160-section cap while keeping moved knots.
        P, c, t = lock('two', collapse=False, extras=(('curl', {'d0': 5, 'd1': 5, 'd2': 5, 'd3': 5}, False),))
        t.p = SUB.placed(SUB.made(P, t, 48), {i: (0.1, 0, 0) for i in range(1, 49)})
        moved_shares = [r[1] for r in SUB.rows(t.p)]
        expected = tube.ringsAt(P, t, c, moved_shares, tube.CONVERT_NR)
        edges, _ = tube.convertTube(P, t)
        for j, edge in enumerate(edges):
            self.assertLessEqual(len(edge.anchors), 160)
            self.assertEqual([a.sec for a in edge.anchors], list(range(len(edge.anchors))))
            positions = {xyz(a.pos) for a in edge.anchors}
            for ring in expected:
                self.assertIn(xyz(ring[j]), positions)

    def test_convert_dedups_near_duplicate_must_sections(self):
        # fork.36 [S14]: near-coincident main anchor arc shares and sub-curve knots merge within 1e-9.
        for anchored in (False, True):
            with self.subTest(anchored=anchored):
                with patch.dict(SHAPES, four=[(1, 2 - i / 3, 0) for i in range(4)]):
                    P, c, t = lock('four', collapse=False)
                if anchored:
                    values(c, t)
                t.p = SUB.placed(SUB.made(P, t, 3), {1: (0.01, 0, 0)})
                anc = TA.fractions(c)
                self.assertNotEqual(anc[1], 1 / 3)
                self.assertLess(abs(anc[1] - 1 / 3), 1e-9)
                self.assertNotEqual(anc[2], 2 / 3)
                self.assertLess(abs(anc[2] - 2 / 3), 1e-9)

                want_ring = tube.ringsAt(P, t, c, [1 / 3], tube.CONVERT_NR)[0]
                want_center = tube.strand(P, t, c).at[1]
                edges, _ = tube.convertTube(P, t)

                self.assertGreater(len(edges), 0)
                for edge in edges:
                    self.assertEqual([a.sec for a in edge.anchors], list(range(len(edge.anchors))))
                    for a, b in zip(edge.anchors, edge.anchors[1:]):
                        self.assertGreater(a.pos.distanceTo(b.pos), 1e-6)

                sec_count = len(edges[0].anchors)
                best_k = min(
                    range(sec_count),
                    key=lambda k: max(edges[j].anchors[k].pos.distanceTo(want_ring[j]) for j in range(len(edges))),
                )
                for j, edge in enumerate(edges):
                    self.assertLess(edge.anchors[best_k].pos.distanceTo(want_ring[j]), 1e-6)
                center = V3()
                for edge in edges:
                    center.add(edge.anchors[best_k].pos)
                center.multiplyScalar(1 / len(edges))
                self.assertLess(center.distanceTo(want_center), 1e-6)

    def test_convert_keeps_distinct_sections_within_tol(self):
        # fork.36 [M13]: near-coincident arc shares whose evaluated sections differ stay distinct.
        with patch.dict(SHAPES, turn=[(1, 0, 0), (1, 0.3, 0), (1, 0, 0)]):
            P, c, t = lock('turn', collapse=False)
        t.p = SUB.placed(SUB.made(P, t, 2), {1: (0, 0, 0.1)})
        anc_mid = c.arc[24] / c.arc[-1]
        self.assertNotEqual(anc_mid, 0.5)
        self.assertLess(abs(anc_mid - 0.5), 1e-9)
        want = [tube.ringsAt(P, t, c, [x], tube.CONVERT_NR)[0] for x in (anc_mid, 0.5)]
        edges, _ = tube.convertTube(P, t)
        self.assertEqual(len(edges), len(want[0]))
        for j, edge in enumerate(edges):
            self.assertEqual(len(edge.anchors), 10)
            self.assertEqual([a.sec for a in edge.anchors], list(range(len(edge.anchors))))
            for ring in want:
                nearest = min(a.pos.distanceTo(ring[j]) for a in edge.anchors)
                self.assertLess(nearest, 1e-6)

    def test_bend_close_sections_and_mirror(self):
        # The anchor and strand knot coincide to round-off. Only the fold has two distinct rings.
        for shape, pts, n, offset in (
            ('turn', [(1, 0, 0), (1, 0.3, 0), (1, 0, 0)], 2, (0, 0, 0.1)),
            ('four', [(1, 2 - i / 3, 0) for i in range(4)], 3, (0.01, 0, 0)),
        ):
            with self.subTest(shape=shape), patch.dict(SHAPES, {shape: pts}):
                P, c, t = lock(shape, collapse=False, bend=15)
                t.p = SUB.placed(SUB.made(P, t, n), {1: offset})
                anchor, knot = c.arc[24] / c.arc[-1], 1 / n
                self.assertNotEqual(anchor, knot)
                self.assertLess(abs(anchor - knot), 1e-9)
                g = P.items[c.parent]
                g.sym = {'on': True, 'axis': 'x'}
                symmetry.applySymmetry(P, g)
                curves.rebuild_dirty(P)
                other = next(x for x in P.tubes() if x.id != t.id)
                plan = tube.tubePlan(P, t)
                self.assertEqual(plan.bend, 15)
                self.assertEqual(plan.fr, tube.tubePlan(P, other).fr)
                required = [anchor, knot] if shape == 'turn' else [anchor]
                self.assertEqual([f for f in plan.fr if abs(f - knot) < 1e-9], sorted(required))
                want = tube.ringsAt(P, t, c, required, tube.bendRingCount(P, t, c))
                edges, _ = tube.convertTube(P, t)
                rings = list(zip(*(e.anchors for e in edges)))
                self.assertEqual(len(rings), len(plan.fr))
                for f, ring in zip(required, want):
                    self.assertEqual([xyz(a.pos) for a in rings[plan.fr.index(f)]], list(map(xyz, ring)))
                for a, b in zip(rings, rings[1:]):
                    self.assertGreater(max(p.pos.distanceTo(q.pos) for p, q in zip(a, b)), 1e-9 * max(1, P.S.scale))

    def test_convert_keeps_7f429f6_sections_when_no_merge(self):
        # fork.36 [S17]: without near-duplicate must merges or cap overflow, keep original fr/gap filtering.
        with patch.dict(SHAPES, u=[(1, 1, 0), (1, 0.95, 0), (1, 0, 0)]):
            P, c, t = lock('u', collapse=False)
        t.p = SUB.placed(SUB.made(P, t, 2), {1: (0.1, 0, 0)})
        want = [0.0, 0.050000000000000044, 0.25, 0.28750000000000003, 0.5, 0.75, 1.0]
        with patch.object(tube, 'ringsAt', wraps=tube.ringsAt) as rings_at:
            edges, _ = tube.convertTube(P, t)
        rings_at.assert_called_once()
        self.assertEqual(list(rings_at.call_args.args[3]), want)
        self.assertGreater(len(edges), 0)
        for edge in edges:
            self.assertEqual(len(edge.anchors), len(want))
            self.assertEqual([a.sec for a in edge.anchors], list(range(len(want))))


if __name__ == '__main__':
    unittest.main()
