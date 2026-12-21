# SPDX-License-Identifier: GPL-3.0-or-later
"""Per-anchor Profile thickness, tilt and curl twist (fork.32), using Blender 5.3's bundled Python."""
import ast
import copy
import importlib.util
import json
import math
from copy import deepcopy
from pathlib import Path
import random
import sys
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(1, str(Path(__file__).resolve().parent))

import tube_baseline
from tube_baseline import CASES, DATA, lock, outputs
from hairmesh.core import crowntool, curves, duplicate, edit, groups, hairmesh_io, migrate, modifier, scene, scissors, symmetry, tube, union, weld
from hairmesh.core import tubeanchor as TA, zip as zipper
from hairmesh.core.vec3 import V3


class Baseline(unittest.TestCase):
    def test_original_and_reset(self):
        expected = json.loads(DATA.read_text(encoding='utf8'))
        self.assertEqual(set(expected), set(CASES))

        def reset(**kw):
            P, c, t = lock(**kw)
            original = deepcopy(t.p)
            t.p = TA.edited(c, t.p, [c.anchors[1].id], s=2, r=-45, f=0.25)
            self.assertIn('k', t.p)
            t.p = TA.cleared(c, t.p)
            self.assertNotIn('k', t.p)
            self.assertEqual(t.p, original)
            return P, c, t

        for case in CASES:
            with self.subTest(case=case):
                self.assertEqual(outputs(case), expected[case])
            # outputs builds a fresh project for conversion and again for symmetry.
            with self.subTest(case=case, reset=True), patch.object(tube_baseline, 'lock', reset):
                self.assertEqual(outputs(case), expected[case])


A, B, C, D = (1, -30, 0.25), (3, 90, 0.75), (4, 60, 0.5), (0.5, -80, 0)
DEFAULT = (1, 0, 1)


def curve(P, points, parent=None):
    c = edit.makeCurve(P, parent)
    c.anchors = [p if hasattr(p, 'id') else edit.newAnchor(P, V3(*p)) for p in points]
    return c


def line(ys=(0, 1, 2)):
    P = edit.new_project()
    c = curve(P, [(1, y, 0) for y in ys])
    curves.rebuild_dirty(P)
    t = tube.newTube(P, c, tube.builtinProfile('Diamond'))
    t.p.update(collapse=False, r0=0.2, r1=0.2, r2=0.2, bend=0)     # fork.40: these tests pin the fork.39 path (Bend Angle 0)
    return P, c, t


def table(c, vals):
    return {str(a.id): dict(zip('srf', v)) for a, v in zip(c.anchors, vals, strict=True) if v is not None}


def channel_knots(closed, xs, vals):
    return closed, *(tuple(zip(xs, channel, strict=True)) for channel in zip(*vals, strict=True))


def set_values(c, t, *vals):
    t.p = {**t.p, 'k': table(c, vals)}


def check_values(test, c, t, expected):
    for a, got, want in zip(c.anchors, TA.atAnchors(c, t.p), expected, strict=True):
        for x, y in zip(got, want, strict=True):
            test.assertAlmostEqual(x, y, places=10, msg=f'anchor {a.id}: {got} != {want}')


def mix(a, b, u):
    return tuple((1 - u) * x + u * y for x, y in zip(a, b))


def pchip(xs, vals, t, loop=False):
    """Reference PCHIP via cubic Bezier controls. Index periodic neighbours modulo n."""
    n = len(xs)
    if n == 1 or (not loop and t <= xs[0]):
        return vals[0]
    if not loop and t >= xs[-1]:
        return vals[-1]
    if loop:
        t = xs[0] + (t - xs[0]) % 1

    def x(i):
        return xs[i % n] + i // n

    j = max(i for i in range(n) if xs[i] <= t)
    h = x(j + 1) - x(j)
    u = (t - x(j)) / h
    if n == 2 and not loop:
        return mix(*vals, u)

    def channel(y):
        def slope(i):
            return (y[(i + 1) % n] - y[i % n]) / (x(i + 1) - x(i))

        def derivative(i):
            if not loop and i in (0, n - 1):
                k, step = (0, 1) if i == 0 else (n - 2, -1)
                # The first three Bezier ordinates form an arithmetic progression.
                return (3 * slope(k) - derivative(i + step)) / 2
            a, b = slope(i - 1), slope(i)
            if a * b <= 0:
                return 0
            # Differentiate the Newton polynomial, then bound both controls.
            second = (b - a) / (x(i + 1) - x(i - 1))
            tangent = a + second * (x(i) - x(i - 1))
            return min(tangent, 3*a, 3*b) if a > 0 else max(tangent, 3*a, 3*b)

        a, b = y[j], y[(j + 1) % n]
        l, r = a + h * derivative(j) / 3, b - h * derivative(j + 1) / 3
        return (1 - u)**3 * a + 3 * u * (1 - u)**2 * l + 3 * u**2 * (1 - u) * r + u**3 * b

    return tuple((1-u)*y[j] + u*y[(j+1) % n] if i == 2 else channel(y)
                 for i, y in enumerate(zip(*vals)))


class Interpolation(unittest.TestCase):
    def check_curve(self, c, t, xs, vals, loop=False):
        ev = TA.evaluator(c, t.p)
        for x, v in zip(xs, vals):
            self.assertEqual(ev(x), v)
        for i, (a, b) in enumerate(zip(xs, xs[1:] + ([xs[0] + 1] if loop else []))):
            for k in range(1, 64):
                u = a + (b - a) * k / 64
                want = pchip(xs, vals, u, loop)
                for y, z, lo, hi in zip(ev(u), want, vals[i], vals[(i + 1) % len(vals)], strict=True):
                    self.assertAlmostEqual(y, z, places=10)
                    self.assertLessEqual(min(lo, hi), y)
                    self.assertGreaterEqual(max(lo, hi), y)

    def test_uneven_extrema_flat_and_missing(self):
        _, c, t = line((0, 1, 4, 5, 6, 7, 9, 10))
        xs = [c.arc[i * 24] / c.arc[-1] for i in (1, 2, 4, 5, 6)]
        vals = [A, (1.1, -20, 0.25), B, D, (0.6, -70, 0.1)]
        set_values(c, t, None, *vals[:2], None, *vals[2:], None)
        self.check_curve(c, t, xs, vals)
        ev = TA.evaluator(c, t.p)
        self.assertEqual((ev(0), ev(1)), (vals[0], vals[-1]))
        check_values(self, c, t, [pchip(xs, vals, d / c.arc[-1]) for d in c.arc[::24]])
        set_values(c, t, None, A, *([None] * 6))
        self.assertEqual(TA.atAnchors(c, t.p), [A] * 8)

    def test_arc_and_fallback(self):
        _, c, _ = lock('bend')
        self.assertEqual(TA.fractions(c), [d / c.arc[-1] for d in c.arc[::24]])
        _, c, _ = line((0, 1, 4))
        for c.arc in ([0, 1], [0] * 49, []):
            self.assertEqual(TA.fractions(c), [0, 0.25, 1])
        for a in c.anchors:
            a.pos = V3()
        self.assertEqual(TA.fractions(c), [0, 0.5, 1])
        c.closed = True
        self.assertEqual(TA.fractions(c), [0, 1/3, 2/3])

    def test_two_even_when_closed(self):
        for closed in (False, True):
            _, c, t = lock('two', closed=closed)
            set_values(c, t, A, B)
            self.assertEqual(TA.knots(c, t.p), channel_knots(False, [0, 1], [A, B]))
            self.check_curve(c, t, [0, 1], [A, B])

    def test_closed_seam(self):
        for repeat in (False, True):
            P, c, t = lock('bend', closed=True)
            vals = [A, B, C, B, D]
            if repeat:
                c.anchors.append(c.anchors[0])
                c.dirty = True
                curves.rebuild_dirty(P)
            set_values(c, t, *(vals + [A] if repeat else vals))
            xs = [d / c.arc[-1] for d in c.arc[:120:24]]
            self.assertEqual(TA.knots(c, t.p), channel_knots(True, xs, vals))
            self.check_curve(c, t, xs, vals, True)
            ev = TA.evaluator(c, t.p)
            self.assertEqual(ev(1), A)
            h = 1e-3
            for k in range(3):
                # Four points give the exact derivative of the cubic on each side.
                right = (-11*A[k] + 18*ev(h)[k] - 9*ev(2*h)[k] + 2*ev(3*h)[k]) / (6*h)
                left = (11*A[k] - 18*ev(1-h)[k] + 9*ev(1-2*h)[k] - 2*ev(1-3*h)[k]) / (6*h)
                self.assertNotEqual(right, 0)
                if k == 2:
                    self.assertAlmostEqual(left, (A[k]-D[k])/(1-xs[-1]), delta=1e-5)
                    self.assertAlmostEqual(right, (B[k]-A[k])/xs[1], delta=1e-5)
                else:
                    self.assertAlmostEqual(left, right, delta=1e-5)
            set_values(c, t, None, *vals[1:], *([None] if repeat else []))
            self.check_curve(c, t, xs[1:], vals[1:], True)

    def test_coincident_first_wins(self):
        for gap in (0, 1e-10):
            _, c, t = line((0, 1, 1 + gap, 2))
            c.arc = []
            set_values(c, t, A, B, C, D)
            self.assertEqual(TA.atAnchors(c, t.p), [A, B, C, D])
            self.assertEqual(TA.knots(c, t.p), channel_knots(False, [0, 0.5, 1], [A, B, D]))
            self.check_curve(c, t, [0, 0.5, 1], [A, B, D])

    def test_malformed_and_limits(self):
        _, c, t = line()
        i = c.anchors[0].id
        bad = [None, [], 'k', {i: {}, '3.5': {}, 'x': {}, str(i): []}, {'9999': {'r': 10}}]
        bad += [{str(i): {key: v}} for key in 'srf' for v in (None, False, '1', [], math.nan, math.inf, -math.inf)]
        for k in bad:
            p = {'k': k}
            self.assertIsNone(TA.evaluator(c, p))
            self.assertIsNone(TA.knots(c, p))
            self.assertEqual(TA.atAnchors(c, p), [DEFAULT] * 3)
        set_values(c, t, (-1, 4000, 3), (200, -4000, -1), ())
        self.assertEqual(TA.atAnchors(c, t.p), [(0.01, 3600, 1), (100, -3600, 0), (100, -3600, 0)])
        self.assertIsNone(TA.evaluator(None, t.p))


class Rings(unittest.TestCase):
    def test_scale_and_signed_angle(self):
        P, c, t = line()
        t.p.update(rot0=0, rot1=0, rot2=0)
        base = tube.tubeRings(P, t, c, 9)
        t.p['rot0'] = 30
        reference = tube.tubeRings(P, t, c, 9)
        t.p['rot0'] = 0

        def angle(a, b):
            # The straight lock runs along +Y. Measure about -Y, as for positive rot0.
            return math.degrees(math.atan2(a.x * b.z - a.z * b.x, a.dot(b)))

        center = t.cl[0]
        self.assertAlmostEqual(angle(base[0][0].clone().sub(center), reference[0][0].clone().sub(center)), 30)
        vals = [(2, 30, 1), (0.4, -72, 0), (3, 115, 0.5)]
        set_values(c, t, *vals)
        rings = tube.tubeRings(P, t, c, 9)
        for i, (s, r, _) in zip((0, 4, 8), vals):
            for a, b in zip(base[i], rings[i], strict=True):
                self.assertAlmostEqual(b.distanceTo(t.cl[i]) / a.distanceTo(t.cl[i]), s, places=12)
                self.assertAlmostEqual(angle(a.clone().sub(t.cl[i]), b.clone().sub(t.cl[i])), r, places=10)


class Editing(unittest.TestCase):
    def test_set_scale_turn_and_clear(self):
        _, c, t = line((0, 1, 2, 3, 4))
        set_values(c, t, A, None, None, None, B)
        t.p = {**t.p, 'k': {**t.p['k'], '999': {'s': 8}}}
        original = deepcopy(t.p)
        shallow = dict(t.p)
        ids = [c.anchors[2].id, 999]
        p = TA.edited(c, t.p, ids, s=1.23456789, r=80, f=0.4)
        vals = [mix(A, B, i / 4) for i in range(5)]
        vals[2] = (1.234568, 80, 0.4)
        self.assertEqual(p['k'], table(c, vals))
        q = TA.edited(c, p, ids, scale=2, turn=-30)
        self.assertEqual(p['k'], table(c, vals))
        vals[2] = (2.469136, 50, 0.4)
        self.assertEqual(q['k'], table(c, vals))
        self.assertEqual(TA.atAnchors(c, TA.edited(c, q, ids, scale=100, turn=-4000, f=7))[2], (100, -3600, 1))
        z = TA.cleared(c, q, ids, s=False, f=False)
        self.assertEqual(q['k'], table(c, vals))
        vals[2] = (2.469136, 0, 0.4)
        self.assertEqual(z['k'], table(c, vals))
        z = TA.cleared(c, z, ids)
        vals[2] = DEFAULT
        self.assertEqual(TA.atAnchors(c, z), vals)
        self.assertEqual(z['k'][str(ids[0])]['f'], 1)
        self.assertNotIn('k', TA.cleared(c, z))
        self.assertEqual(shallow, original)
        self.assertEqual(t.p, original)

    def test_prune_put_rename_and_bake(self):
        P, c, t = line()
        set_values(c, t, A, None, B)
        p = t.p
        before = deepcopy(p)
        self.assertIs(TA.pruned(c, p), p)
        stale = TA.put(p, 999, C)
        self.assertEqual(TA.pruned(c, stale), p)
        self.assertIn('999', stale['k'])
        self.assertEqual(TA.pruned(c, {'k': {'999': {}}}), {})
        a, m, b = c.anchors
        self.assertEqual(TA.values(TA.renamed(p, {a.id: b.id})), {b.id: B})
        self.assertEqual(TA.values(TA.put(p, m.id, DEFAULT))[m.id], DEFAULT)
        TA.bake(P, c)
        self.assertEqual(TA.values(t.p), {a.id: A, m.id: (2, 30, 0.5), b.id: B})
        baked = t.p
        TA.bake(P, c)
        self.assertIs(t.p, baked)
        self.assertEqual(p, before)


def curl(P, t, **kw):
    x = tube.newExtra(P, t, 'curl')
    x.p.update(dict(follow=True, d0=1.5, d1=1.5, d2=1.5, d3=1.5))
    x.p.update(kw)
    return x


def angles(P, c, t, n=101):
    # applyExtras takes exactly n frames (tubeRings can increase the count).
    _, twist, _ = tube.applyExtras(P, t, tube.activeExtras(P, t), tube.sweepFrames(P, c, n))
    return [math.degrees(v) for v in twist]


def valley_area(u):
    # Integral of the symmetric 1, 0, 1 share from the middle.
    z = 2*u-1
    return z*abs(z)/4


class Curls(unittest.TestCase):
    def test_switch_files_and_explicit_endpoints(self):
        expected = json.loads(DATA.read_text(encoding='utf8'))
        for case in ('curl', 'curl_thin', 'curl_follow', 'curl_still', 'curl_masked'):
            modes = ('explicit', 'legacy', 'zero') if case == 'curl_still' else ('explicit', 'legacy')
            for mode in modes:
                def build(**kw):
                    P, c, t = lock(**kw)
                    for x in tube.activeExtras(P, t):
                        if x.kind == 'curl':
                            if mode == 'explicit':
                                x.p.update(followAmt=int(x.p['follow']), followFrom=0)
                            elif mode == 'zero':
                                x.p.update(follow=True, followAmt=0)
                            elif not x.p['follow']:
                                del x.p['follow']
                    return P, c, t

                with self.subTest(case=case, mode=mode), patch.object(tube_baseline, 'lock', build):
                    self.assertEqual(outputs(case), expected[case])
        for switch in (True, False):
            P, c, t = line()
            curl(P, t, follow=switch, phase=45)
            Q = hairmesh_io.load_project_text(hairmesh_io.project_file_text(P))
            curves.rebuild_dirty(Q)
            x = tube.activeExtras(Q, Q.items[t.id])[0]
            self.assertIs(x.p['follow'], switch)
            self.assertTrue({'followAmt', 'followFrom'}.isdisjoint(x.p))
            for i, angle in enumerate(angles(Q, Q.items[c.id], Q.items[t.id])):
                self.assertAlmostEqual(angle, (45 + 2160*i/100) * switch)

    def test_settings(self):
        p = {'follow': True, 'followAmt': 0.4, 'followFrom': 0.2}
        self.assertEqual(tube.curlTwist({}), (0, 0))
        self.assertEqual(tube.curlTwist(dict(p, follow=False)), (0, 0.2))
        self.assertEqual(tube.curlTwist(dict(p, followAmt=math.inf, followFrom=math.nan)), (1, 0))
        self.assertEqual(tube.curlTwist(dict(p, followAmt=-1, followFrom=2)), (0, 1))
        self.assertEqual(tube.withCurlTwist(p, 0), {'follow': False, 'followFrom': 0.2})
        self.assertEqual(tube.withCurlTwist(p, 1), {'follow': True, 'followFrom': 0.2})
        self.assertEqual(tube.withCurlTwist(p, 0.5), dict(p, followAmt=0.5))
        self.assertEqual(tube.withCurlStart(p, 0), {'follow': True, 'followAmt': 0.4})
        self.assertEqual(tube.withCurlStart(p, 0.7), dict(p, followFrom=0.7))
        self.assertEqual(p, {'follow': True, 'followAmt': 0.4, 'followFrom': 0.2})

    def test_half_zero_shares_and_center_line(self):
        P, c, t = line()
        x = curl(P, t, phase=60)
        tube.tubeRings(P, t, c, 361)
        center = [(p.x, p.y, p.z) for p in t.cl]
        for amount, start in ((0.5, 0), (0, 0), (1, 0.371), (0.3, 1)):
            x.p.update(followAmt=amount, followFrom=start)
            twist = angles(P, c, t, 361)
            for i, angle in enumerate(twist):
                self.assertAlmostEqual(angle, amount * (60 + 2160 * max(0, i/360 - start)), places=9)
            tube.tubeRings(P, t, c, 361)
            self.assertEqual([(p.x, p.y, p.z) for p in t.cl], center)
            if amount == 0.5:
                # The coil starts at zero radius. Compare each subsequent turn around the Y axis.
                coil = [math.degrees(math.atan2(p.z, p.x - 1)) for p in t.cl[1:]]
                for i, (a, b) in enumerate(zip(coil, coil[1:]), 1):
                    self.assertAlmostEqual(twist[i+1] - twist[i], math.remainder(b-a, 360) / 2, places=9)
        x.p.update(followAmt=1, followFrom=0)
        set_values(c, t, DEFAULT, (1, 0, 0), DEFAULT)
        tube.tubeRings(P, t, c, 361)
        self.assertEqual([(p.x, p.y, p.z) for p in t.cl], center)
        twist = angles(P, c, t, 361)
        self.assertAlmostEqual(twist[0], 60)
        for i, (a, b) in enumerate(zip(twist, twist[1:])):
            self.assertGreaterEqual(b - a, 0)
            self.assertLessEqual(b - a, 6)
            self.assertAlmostEqual(b - a, 2160 * (valley_area((i+1)/360) - valley_area(i/360)), places=10)

    def test_start_continuity_and_phase(self):
        P, c, t = line()
        x = curl(P, t, phase=-75)
        original = angles(P, c, t)
        previous = None
        for start in (0, 0.001, 0.399, 0.4, 0.401, 1):
            x.p['followFrom'] = start
            now = angles(P, c, t)
            if start == 0:
                self.assertEqual(now, original)
            for i, angle in enumerate(now):
                self.assertAlmostEqual(angle, -75 + 2160 * max(0, i/100 - start), places=9)
                if i/100 <= start:
                    self.assertEqual(angle, now[0])
                if previous is not None:
                    self.assertLessEqual(abs(angle - previous[i]), 2160 * (start - last) + 1e-10)
            last, previous = start, now

    def test_spin_mask_and_partial_interval(self):
        P, c, t = line((0, 2))
        set_values(c, t, A, B)
        x = curl(P, t, followAmt=0.6, phase=50, followFrom=0.233)
        for masked in (False, True):
            if masked:
                tube.newExtra(P, t, 'mask').mask = [0, 1]
            x.p['spin'] = 0
            plain = angles(P, c, t)
            x.p['spin'] = -80
            spun = angles(P, c, t)
            total = 0.6 * 50 * 0.25
            for i, (a, b) in enumerate(zip(plain, spun, strict=True)):
                u = i/100
                w = 1 - u if masked else 1
                lo = max((i-1)/100, 0.233)
                if u > lo:
                    # Integral of 0.25 + t/2, with this ring's mask weight.
                    total += 2160 * w * 0.6 * (u - lo) * (1 + u + lo) / 4
                self.assertAlmostEqual(a, total, places=9)
                self.assertAlmostEqual(b - a, -80 * w, places=9)

    def test_two_curls_add(self):
        P, c, t = line()
        set_values(c, t, A, B, C)
        x = curl(P, t, phase=55, followAmt=0.2, followFrom=0.17)
        first = angles(P, c, t)
        x.visible = False
        curl(P, t, phase=-80, followAmt=0.7, followFrom=0.61)
        second = angles(P, c, t)
        x.visible = True
        for a, b, both in zip(first, second, angles(P, c, t), strict=True):
            self.assertAlmostEqual(both, a + b, places=10)

    def test_ring_count_linear_share(self):
        P, c, t = line((0, 2))
        set_values(c, t, A, B)
        curl(P, t, phase=20, followAmt=0.7, followFrom=0.123)
        for w in (1, 0.625):
            if w != 1:
                tube.newExtra(P, t, 'mask').mask = [1-w, 1-w]
            expected = 0.7 * (20 * 0.25 + 2160 * w * (2 - 0.123 - 0.123**2) / 4)
            totals = [angles(P, c, t, n)[-1] for n in (48, 96, 200)]
            for v in totals:
                self.assertAlmostEqual(v, expected, places=9)
            self.assertLessEqual(max(totals) - min(totals), 0.2)


def profiled(P, c, *vals):
    curves.rebuild_dirty(P)
    t = tube.newTube(P, c, tube.builtinProfile('Triangle'))
    t.p['bend'] = 0                                                 # fork.40: the fork.39 path
    set_values(c, t, *vals)
    return t


def flipped(vals):
    return [(s, -r, f) for s, r, f in vals]


def chords(anchors):
    d = [0]
    for a, b in zip(anchors, anchors[1:]):
        d.append(d[-1] + math.dist((a.pos.x, a.pos.y, a.pos.z), (b.pos.x, b.pos.y, b.pos.z)))
    return [v / d[-1] for v in d]


class CarryOver(unittest.TestCase):
    def written(self, c, t, vals):
        self.assertEqual(t.src, c.id)
        self.assertEqual(TA.values(t.p), {a.id: v for a, v in zip(c.anchors, vals, strict=True)})
        self.assertEqual(TA.atAnchors(c, t.p), list(vals))

    def test_insert_delete_extrude_split(self):
        P, c, t = line((0, 4))
        set_values(c, t, A, B)
        m = edit.insertAnchorAt(P, c, 0, V3(1, 1, 0))
        self.assertNotIn(str(m.id), t.p['k'])
        check_values(self, c, t, [A, mix(A, B, 0.25), B])
        curves.rebuild_dirty(P)
        t.p = TA.edited(c, t.p, [m.id], s=6, r=19, f=0.6)
        self.assertEqual(edit.deleteAnchors(P, [m], False), [c.id])
        check_values(self, c, t, [A, B])
        end = edit.extrudeEnd(P, c, c.anchors[-1])
        end.pos.y = 6
        curves.rebuild_dirty(P)
        check_values(self, c, t, [A, B, B])
        self.assertEqual(len(weld.splitAtAnchor(P, c.anchors[1])), 2)
        self.assertIs(P.items[t.id], t)
        self.assertEqual(TA.atAnchors(c, t.p), [A, B])

    def test_reverse_rings(self):
        P, c, t = line()
        set_values(c, t, A, C, B)
        before = tube.tubeRings(P, t, c, 49)
        edit.reverseCurves(P, [c])
        curves.rebuild_dirty(P)
        self.written(c, t, flipped([B, C, A]))
        # N stays +X on this line, B reverses. Diamond is symmetric in B.
        for old, new in zip(reversed(before), tube.tubeRings(P, t, c, 49), strict=True):
            for i, j in enumerate((2, 1, 0, 3)):
                self.assertLess(old[i].distanceTo(new[j]), 1e-10)

    def test_join(self):
        for both in (False, True):
            P, c, t = line((0, 2))
            if both:
                set_values(c, t, A, B)
            else:
                edit.deleteItem(P, t.id)
            h = curve(P, [(1, 2, 0), (1, 4, 0)])
            u = profiled(P, h, C, D)
            self.assertIs(weld.joinCurves(P, c.anchors[-1], h.anchors[0]), c)
            self.assertEqual(P.tubes(), [t if both else u])
            self.assertEqual(P.tubes()[0].src, c.id)
            check_values(self, c, P.tubes()[0], [A, B, B] if both else [C, C, D])

    def test_weld_live_and_stale_destination(self):
        P, c, t = line((0, 1, 2, 3))
        set_values(c, t, A, B, C, D)
        a, b, m, end = c.anchors
        weld.weldInto(P, b, m)
        self.written(c, t, [A, C, D])
        # A split now prunes D immediately, just as a reload would. Inject a stale destination to still test the weld.
        weld.splitAtAnchor(P, m)
        self.assertEqual(c.anchors, [a, m])
        self.written(c, t, [A, C])
        t.p = TA.put(t.p, end.id, D)
        self.assertEqual(TA.values(t.p)[end.id], D)
        weld.weldInto(P, m, end)
        self.written(c, t, [A, C])

    def test_merge_and_unweld(self):
        P, c, t = line((0, 1))
        set_values(c, t, A, B)
        h = curve(P, [(1, 1, 0), (2, 2, 0)])
        u = profiled(P, h, D, C)
        self.assertEqual(weld.mergeCoincident(P, [c, h], 1e-6), 1)
        m = c.anchors[-1]
        self.assertIs(h.anchors[0], m)
        self.assertEqual(TA.tubesAt(P, m), [(t, c), (u, h)])
        self.written(h, u, [D, C])
        self.assertEqual(weld.unweldAnchor(P, m, [c.id]), [c])
        self.assertIsNot(c.anchors[-1], m)
        self.written(c, t, [A, B])
        self.written(h, u, [D, C])

    def test_detach_group_and_connector(self):
        for connector in (False, True):
            P, c, t = lock('two')
            set_values(c, t, A, B)
            a = c.anchors[0]
            h = curve(P, [a, (3, 0, 0)])
            u = profiled(P, h, C, D)
            if connector:
                h.conn = 'low'
                self.assertTrue(crowntool.detachFromConnector(P, NS(), a))
            else:
                groups.detachGroup(P, P.groups()[0])
            self.assertIsNot(c.anchors[0], a)
            self.assertIs(h.anchors[0], a)
            self.written(c, t, [A, B])
            self.written(h, u, [C, D])

    def test_split_ends_both_replacements(self):
        P, c, t = line((0, 1, 2, 3))
        set_values(c, t, A, B, C, D)
        m, end = c.anchors[2:]
        curve(P, [m, (4, 2, 0)])
        h = curve(P, [(-2, 2, 0), end])
        u = profiled(P, h, D, B)
        # Click on anchor 1. The tip is off screen, so the split uses the scene scale.
        view = NS(cam_dir=V3(0, 0, -1), screen=lambda p: (100*p.x, 100*p.y, 0) if p.y < 3 else None)
        result = scissors.splitEnds(P, dict(curve=c, i=24, t=0, seg=1), (100, 100), view, 10, 1)
        self.assertIsNot(c.anchors[2], m)
        self.assertIsNot(h.anchors[-1], end)
        self.assertIs(h.anchors[-1], result['branch'].anchors[-1])
        self.written(c, t, [A, B, C, D])
        self.written(h, u, [D, B])

    def test_union_rejoin(self):
        P, c, t = line((0, 2))
        set_values(c, t, A, B)
        h = curve(P, [c.anchors[0], (1.001, 1, 0), c.anchors[1]])
        u = profiled(P, h, B, D, C)
        mid = h.anchors[1]
        self.assertEqual(union.weldRejoins(P, [c, h], 0.01), 1)
        self.assertIsNot(h.anchors[1], mid)
        self.assertIs(h.anchors[1], c.anchors[1])
        self.written(h, u, [B, D, C])
        check_values(self, c, t, [A, mix(A, B, 0.5), B])

    def stretch(self, c, t, old, vals, left, right):
        # Outside the replacement, retained anchors pin their own values. Within it use local chord share.
        xs = chords(old)
        lo, hi = left, len(c.anchors) - (len(old) - right)
        us = chords(c.anchors[lo:hi+1])
        want = [pchip(xs, vals, xs[left] + u * (xs[right] - xs[left])) for u in us]
        check_values(self, c, t, vals[:left] + want + vals[right+1:])
        self.assertEqual(set(TA.values(t.p)), {a.id for a in c.anchors})
        for a in c.anchors:
            if a in old:
                self.assertEqual(TA.values(t.p)[a.id], vals[old.index(a)])

    def test_union_band(self):
        for full in (False, True):
            P, c, t = line(range(7))
            h = curve(P, [(4, i, 0) for i in range(7)])
            v, w = [A, B, C, D, B, D, A], [C, A, D, B, A, B, C]
            set_values(c, t, *v)
            u = profiled(P, h, *w)
            first, second = c.anchors[:], h.anchors[:]
            band = (0, 1) if full else (1/3, 2/3)
            union.weldBand(P, c, h, band, band)
            self.assertEqual(c.anchors[2:5], h.anchors[2:5])
            self.assertNotIn(c.anchors[2], first + second)
            l, r = (0, 6) if full else (1, 5)
            self.stretch(c, t, first, v, l, r)
            self.stretch(h, u, second, w, l, r)

    def test_band_preserves_unwritten_values(self):
        P, c, t = lock('bend')
        set_values(c, t, A, None, None, None, B)
        h = curve(P, [(2, i, 0) for i in range(5)])
        curves.rebuild_dirty(P)
        old = c.anchors[:]
        fr = [d / c.arc[-1] for d in c.arc[::24]]
        self.assertNotAlmostEqual(fr[1], chords(old)[1])
        union.weldBand(P, c, h, (0.5, 0.7), (0.5, 0.7))
        self.assertIn(old[1], c.anchors)
        self.assertNotEqual(old, c.anchors)
        for a, u in zip(old, fr, strict=True):
            if a in c.anchors:
                for x, y in zip(TA.values(t.p)[a.id], mix(A, B, u), strict=True):
                    self.assertAlmostEqual(x, y, places=10)

    def test_zip_average_and_target(self):
        for target in (False, True):
            P, c, t = line((-2, 0, 1, 3, 4))
            j = c.anchors[1]
            h = curve(P, [(6, 7, 0), (3, 2, 0), j, (0, -3, 0)])
            first, second = c.anchors[:], h.anchors[:]
            v, w = [A, C, D, B, A], [B, D, A, C]
            set_values(c, t, *v)
            u = profiled(P, h, *w)
            self.assertTrue(zipper.zipApply(P, j, 'up', h if target else None))
            self.assertEqual(c.anchors[1:], h.anchors[-2::-1])
            self.assertEqual(c.anchors[-1] is second[0], target)
            self.assertIs(c.anchors[0], first[0])
            self.assertIs(h.anchors[-1], second[-1])
            self.stretch(c, t, first, v, 1, 4)
            if target:
                self.written(h, u, w)
            else:
                self.stretch(h, u, second, w, 0, 2)

    def test_zip_preserves_unwritten_values(self):
        P, c, t = lock('bend')
        set_values(c, t, A, None, None, None, B)
        old = c.anchors[:]
        fr = [d / c.arc[-1] for d in c.arc[::24]]
        self.assertNotAlmostEqual(fr[3], chords(old)[3], places=4)
        h = curve(P, [(2, 2.5, 0), old[2]])
        curves.rebuild_dirty(P)
        self.assertTrue(zipper.zipApply(P, old[2], 'up', h))
        self.assertIs(c.anchors[0], h.anchors[0])
        self.assertIs(c.anchors[-2], old[3])
        for x, y in zip(TA.values(t.p)[old[3].id], mix(A, B, fr[3]), strict=True):
            self.assertAlmostEqual(x, y, places=10)

    def test_duplicate_with_and_without_curve(self):
        for together in (True, False):
            P, c, t = line()
            set_values(c, t, A, B, C)
            duplicate.duplicateSelection(P, [c.id, t.id] if together else [t.id], [])
            u, = [x for x in P.tubes() if x is not t]
            h = P.items[u.src]
            self.assertEqual(h is not c, together)
            if together:
                self.assertTrue(set(TA.values(t.p)).isdisjoint(TA.values(u.p)))
            self.written(h, u, [A, B, C])
            u.p = TA.edited(h, u.p, [h.anchors[0].id], f=0.9)
            self.written(c, t, [A, B, C])

    def test_symmetry_shared_and_flat(self):
        for shared in (0, 1, 2, 5):
            flat = shared == 5
            P, c, t = lock('bend', collapse=False, rot0=20, rot1=-50, rot2=15)
            t.profile = [[-1, -0.2], [0.8, -0.6], [0.4, 1], [-0.7, 0.3]]
            for a in c.anchors[:shared]:
                a.pos.x = P.S.center.x
            c.dirty = True
            curves.rebuild_dirty(P)
            vals = [B, D, C, A, C]
            set_values(c, t, *vals)
            before = tube.tubeRings(P, t, c, 81)
            g = P.groups()[0]
            g.sym = {'on': True, 'axis': 'x'}
            symmetry.applySymmetry(P, g)
            curves.rebuild_dirty(P)
            u, = [x for x in P.tubes() if x is not t]
            h = P.items[u.src]
            self.assertEqual(h is c, flat)
            for i, (a, b) in enumerate(zip(c.anchors, h.anchors, strict=True)):
                self.assertEqual(a is b, i < shared)
            self.written(c, t, vals)
            self.written(h, u, flipped(vals))
            # A shared segment becomes a welded trunk. Its junction changes the source handles too.
            source = tube.tubeRings(P, t, c, 81)
            if shared != 2:
                for old, current in zip(before, source, strict=True):
                    for a, b in zip(old, current, strict=True):
                        self.assertLessEqual(a.distanceTo(b), 1e-6)
            for old, new in zip(source, tube.tubeRings(P, u, h, 81), strict=True):
                for a, b in zip(old, reversed(new), strict=True):
                    self.assertLessEqual(b.distanceTo(V3(2*P.S.center.x - a.x, a.y, a.z)), 1e-6)

    def test_migrate_overlapping_ids(self):
        P, c, t = line()
        set_values(c, t, D, C, A)
        Q, h, u = line(range(12))
        vals = [A, C, B, D] * 3
        set_values(h, u, *vals)
        data = json.loads(hairmesh_io.project_file_text(Q))
        params = next(o['p'] for o in data['items'] if o['type'] == 'tube')
        params['k']['999999'] = {'s': 50}
        old_ids = {a.id for a in h.anchors}
        self.assertTrue(old_ids.intersection(P.anchors))
        count = len(P.anchors)
        result = migrate.migrateData(P, data, 'other', fit={'k': 2, 'from': V3(), 'to': V3()})
        self.assertTrue(result.ok, result.msg)
        v, = [x for x in P.tubes() if x is not t]
        dest = P.items[v.src]
        self.assertTrue(old_ids.intersection(a.id for a in dest.anchors))
        self.assertEqual(len(P.anchors), count + len(vals))
        self.assertNotIn(999999, P.anchors)
        self.assertAlmostEqual(v.p['r0'], 0.4)
        self.written(dest, v, vals)
        self.written(c, t, [D, C, A])

    def test_copy_paste_modifier(self):
        P, c, t = line()
        set_values(c, t, A, C, B)
        clip, _ = modifier.copyModifier(t, c)
        self.assertNotIn('k', clip['p'])
        self.assertEqual(clip['k'], channel_knots(False, [0, 0.5, 1], [A, C, B]))
        t.p = TA.cleared(c, t.p)
        self.assertEqual(modifier.pasteModifier(P, [c.id], clip)[0], [t])
        self.written(c, t, [A, C, B])
        h = curve(P, [(2, y, 0) for y in (0, 1, 3, 4)])
        u = profiled(P, h, B, D, C, A)
        self.assertEqual(modifier.pasteModifier(P, [h.id], clip)[0], [u])
        check_values(self, h, u, [pchip([0, 0.5, 1], [A, C, B], y/4) for y in (0, 1, 3, 4)])
        self.assertEqual(set(TA.values(u.p)), {a.id for a in h.anchors})
        empty, _ = modifier.copyModifier(t)
        self.assertIsNone(empty['k'])
        self.assertNotIn('k', empty['p'])
        self.assertEqual(modifier.pasteModifier(P, [h.id], empty)[0], [u])
        self.assertNotIn('k', u.p)
        empty, _ = modifier.copyModifier(u, h)
        self.assertEqual(modifier.pasteModifier(P, [c.id], empty)[0], [t])
        self.assertNotIn('k', t.p)

    def test_profile_apply_and_auto_radius(self):
        P, c, t = line()
        set_values(c, t, A, B, D)
        h = curve(P, [(2, 1, 0), (2, 2, 0)])
        u = profiled(P, h, C, A)
        clip, _ = modifier.copyProfile(u)
        self.assertEqual(modifier.pasteProfile(P, [c.id], clip)[0], [t])
        self.assertEqual(t.profile, u.profile)
        self.written(c, t, [A, B, D])
        quad = tube.builtinProfile('Quad')
        self.assertEqual(tube.applyModifier(P, [c.id], quad)[0], [t])
        self.assertEqual(t.profile, quad)
        self.written(c, t, [A, B, D])
        t.p = {**t.p, 'rRef': 0}  # Auto Radius resets the reference before ensureTubeRef.
        self.assertTrue(tube.ensureTubeRef(P, t))
        for key in ('r0', 'r1', 'r2', 'rRef'):
            self.assertAlmostEqual(t.p[key], 0.12)
        self.written(c, t, [A, B, D])

    def test_optimize(self):
        P, c, t = line(range(7))
        vals = [A, B, C, D, A, C, B]
        set_values(c, t, *vals)
        old = dict(zip(c.anchors, vals))
        self.assertGreater(weld.optimizeAnchors(P, [c], only=set(c.anchors[2:5])), 0)
        self.assertGreaterEqual(len(c.anchors), 4)
        self.assertEqual(TA.atAnchors(c, t.p), [old[a] for a in c.anchors])

    def test_crown_connector(self):
        P = edit.new_project()
        sel = NS()
        k, _ = crowntool.createCrown(P, sel, sym=False, head_shown=False)
        c = P.items[k.low]
        old = {a: (1+i, 10*i, (i % 4)/4) for i, a in enumerate(c.anchors)}
        t = profiled(P, c, *old.values())
        self.assertTrue(crowntool.crownMakeSymmetric(P, sel, k, 1))
        curves.rebuild_dirty(P)
        fr = [d / c.arc[-1] for d in c.arc[::24]]
        known = [(u, old[a]) for a, u in zip(c.anchors, fr) if a in old]
        self.assertGreater(len(known), 1)
        self.assertLess(len(known), len(c.anchors))
        xs, vals = zip(*known)
        for a, v in zip(c.anchors, TA.atAnchors(c, t.p), strict=True):
            if a in old:
                self.assertEqual(v, old[a])
            else:
                self.assertNotIn(str(a.id), t.p['k'])
        check_values(self, c, t, [pchip(xs, vals, u) for u in fr[:len(c.anchors)]])


class File(unittest.TestCase):
    def test_round_trip(self):
        P, c, t = lock('bend')
        plain = hairmesh_io.project_file_text(P)
        Q = hairmesh_io.load_project_text(plain)
        self.assertNotIn('k', Q.items[t.id].p)
        self.assertEqual(hairmesh_io.project_file_text(Q).encode(), plain.encode())
        set_values(c, t, A, None, D, C, B)
        x = curl(P, t, followAmt=0.3, followFrom=0.25)
        saved = hairmesh_io.project_file_text(P)
        Q = hairmesh_io.load_project_text(saved)
        self.assertEqual(Q.items[t.id].p['k'], table(c, [A, None, D, C, B]))
        self.assertEqual(tube.curlTwist(Q.items[x.id].p), (0.3, 0.25))

    def test_reused_id(self):
        P, c, t = line((0, 4))
        old = edit.insertAnchorAt(P, c, 0, V3(1, 2, 0))
        set_values(c, t, A, D, B)
        edit.deleteAnchors(P, [old], False)
        saved = hairmesh_io.project_file_text(P)
        params = next(o['p'] for o in json.loads(saved)['items'] if o['type'] == 'tube')
        self.assertEqual(params['k'], table(c, [A, B]))
        Q = hairmesh_io.load_project_text(saved)
        h = Q.items[c.id]
        new = edit.insertAnchorAt(Q, h, 0, V3(1, 1, 0))
        self.assertEqual(new.id, old.id)
        check_values(self, h, Q.items[t.id], [A, mix(A, B, 0.25), B])

    def test_stale_on_read_and_missing_source(self):
        P, c, t = line()
        set_values(c, t, A, B, C)
        data = json.loads(hairmesh_io.project_file_text(P))
        data['items'].sort(key=lambda o: o['type'] != 'tube')
        params = data['items'][0]['p']
        params['k']['87654'] = {'s': 9}
        Q = hairmesh_io.load_project_text(json.dumps(data))
        self.assertEqual(Q.items[t.id].p['k'], table(c, [A, B, C]))
        params['k'] = {'87654': {'s': 9}}
        Q = hairmesh_io.load_project_text(json.dumps(data))
        self.assertNotIn('k', Q.items[t.id].p)
        t.src = 100000
        Q = hairmesh_io.load_project_text(hairmesh_io.project_file_text(P))
        self.assertEqual(Q.items[t.id].p, t.p)


class Cutting(unittest.TestCase):
    def test_cut_between_and_at_unwritten(self):
        for inserted in (False, True):
            P, c, t = line((0, 4))
            set_values(c, t, A, B)
            if inserted:
                m = edit.insertAnchorAt(P, c, 0, V3(1, 2, 0))
                curves.rebuild_dirty(P)
                self.assertNotIn(str(m.id), t.p['k'])
            before = tube.tubeRings(P, t, c, 201)
            hit = dict(c=c, seg=0, u=1 if inserted else 0.5)
            n, _, ids = scissors.cutCurves(P, [hit], 'up')
            self.assertEqual((n, ids), (1, [c.id]))
            self.assertIs(P.items[t.id], t)
            curves.rebuild_dirty(P)
            self.assertIn(str(c.anchors[-1].id), t.p['k'])
            check_values(self, c, t, [A, (2, 30, 0.5)])
            after = tube.tubeRings(P, t, c, 101)
            for old, new in zip(before[95:101], after[-6:], strict=True):
                for a, b in zip(old, new, strict=True):
                    self.assertLess(a.distanceTo(b), 1e-9)

    def test_shared_insert_arc_and_stale_arc(self):
        for stale in (False, True):
            P, c, t = lock('bend')
            h = curve(P, list(reversed(c.anchors)))
            c.dirty = True
            u = profiled(P, h, C, None, None, None, D)
            v = profiled(P, c, B, None, None, None, A)
            set_values(c, t, A, None, None, None, B)

            def fraction(src, k, z):
                if stale:
                    src.arc = src.arc[:25]
                    fr = chords(src.anchors)
                    return (1-z)*fr[k] + z*fr[k+1]
                i, w = divmod(z*24, 1)
                a, b = src.arc[24*k+int(i):24*k+int(i)+2]
                return ((1-w)*a + w*b) / src.arc[-1]

            f = fraction(c, 1, 0.37)
            g = fraction(h, 2, 0.63)
            a = scissors.insertKeepShape(P, c, 1, 0.37)
            self.assertIs(a, h.anchors[3])
            for mod, want in ((t, mix(A, B, f)), (v, mix(B, A, f)), (u, mix(C, D, g))):
                for x, y in zip(TA.values(mod.p)[a.id], want, strict=True):
                    self.assertAlmostEqual(x, y, places=10)

    def test_identical_trunks_both_directions(self):
        for length in (2, 3):
            for reverse in (False, True):
                with self.subTest(length=length, reverse=reverse):
                    P = edit.new_project()
                    trunk = [edit.newAnchor(P, V3(1, i, 0)) for i in range(length)]
                    j = trunk[-1]
                    # The second curve keeps its longer piece (first on a tie), then loses it to the first curve.
                    if reverse:
                        curve(P, [(0, 4, 0), *reversed(trunk)])
                    else:
                        curve(P, [*trunk, (0, 4, 0)])
                    h = curve(P, [*trunk, (2, 4, 0)])
                    vals = [A, B, C][:length]
                    t = profiled(P, h, *vals, D)
                    self.assertEqual(len(weld.splitAtAnchor(P, j)), 3)
                    self.assertNotIn(h.id, P.items)
                    self.assertIs(P.items[t.id], t)
                    c = P.items[t.src]
                    self.assertEqual(c.anchors, trunk[::-1] if reverse else trunk)
                    self.assertEqual(TA.atAnchors(c, t.p), flipped(vals[::-1]) if reverse else vals)

    def test_path_reverse_settle(self):
        P, c, t = line()
        base = curve(P, c.anchors)
        c.path = [[base.id, base.anchors[0].id, base.anchors[-1].id]]
        c.junc = True
        set_values(c, t, A, D, B)
        edit.reverseCurves(P, [c])
        self.assertEqual(c.anchors, base.anchors[::-1])
        scene.settle(P)
        self.assertEqual(c.anchors, base.anchors)
        self.assertEqual(TA.atAnchors(c, t.p), [A, D, B])


class Cache(unittest.TestCase):
    def test_equal_anchor_values_different_knots(self):
        for thin in (False, True):
            P, c, t = line((0, 1, 2, 4))
            curl(P, t, follow=not thin, thin=int(thin))
            ex = tube.activeExtras(P, t)
            # Only thickness changes neighbouring slopes at the exact quarter value.
            end, mid, quarter = ((2, 0, 1), (3, 0, 1), (2.6875, 0, 1)) if thin else ((1, 0, 0), DEFAULT, (1, 0, 0.5))
            results = []
            for memo in (False, True):
                with self.subTest(thin=thin, memo=memo), patch.object(tube, 'MEMO_EXTRAS', [memo]):
                    pair = []
                    for value in (None, quarter):
                        set_values(c, t, end, value, mid, end)
                        self.assertEqual(TA.atAnchors(c, t.p), [end, quarter, mid, end])
                        frames = tube._extras_frames(P, t, c, ex, 201)
                        again = tube._extras_frames(P, t, c, ex, 201)
                        self.assertEqual(frames is again, memo)
                        rings = tube.tubeRings(P, t, c, 201)
                        pair.append((frames[2 if thin else 1], [(p.x, p.y, p.z) for ring in rings for p in ring]))
                    compare = self.assertNotEqual if thin else self.assertEqual
                    compare(pair[0][0], pair[1][0])
                    compare(pair[0][1], pair[1][1])
                    results.append(pair)
            self.assertEqual(len(results), 2)
            self.assertEqual(results[0], results[1])

    def test_only_active_channels_in_frames(self):
        P, c, t = line()
        x = curl(P, t, follow=False)
        ex = [x]

        def frames():
            return tube._extras_frames(P, t, c, ex, 48)

        with patch.object(tube, 'MEMO_EXTRAS', [True]):
            plain = frames()
            set_values(c, t, A, C, B)
            self.assertIs(frames(), plain)
            for thin, follow in ((0, True), (1, False), (1, True)):
                x.p.update(thin=thin, follow=follow)
                set_values(c, t, A, C, B)
                initial = frames()
                set_values(c, t, A, (4, -35, 0.5), B)
                self.assertIs(frames(), initial)
                set_values(c, t, A, (2, -35, 0.5), B)
                sized = frames()
                self.assertEqual(sized is not initial, bool(thin))
                set_values(c, t, A, (2, -35, 0.4), B)
                self.assertEqual(frames() is not sized, follow)

    @staticmethod
    def live_module():
        path = Path(__file__).resolve().parents[1] / 'hairmesh' / 'blender' / 'live.py'
        spec = importlib.util.spec_from_file_location('hairmesh.stub.live', path)
        live = importlib.util.module_from_spec(spec)
        stubs = {'bpy': NS(types=NS(Operator=object)), 'bpy.app.handlers': NS(persistent=lambda f: f),
                 'hairmesh.stub': NS(errorlog=None, modal_keys=None, naming=None, owner=None, session=None, slow=None, wire_sync=None),
                 'hairmesh.stub.coords': NS(to_blender=None), 'hairmesh.stub.smoothing': NS(apply_smoothing=None, option_on=None)}
        with patch.dict(sys.modules, stubs):
            spec.loader.exec_module(live)
        return live

    def test_live_key(self):
        live = self.live_module()
        P, c, t = line((0, 1, 2, 4))
        plain = live._tube_key(P, t)
        # Legacy key for a modifier without extras. No knot data is needed here.
        samples = c.sample_key if c.sample_key is not None else tuple((s.p.x, s.p.y, s.p.z) for s in c.samples)
        legacy = (json.dumps(t.p, sort_keys=True), json.dumps(t.profile), json.dumps(t.profs), t.visible, t.src, [],
                  json.dumps(tube.tubeConv(P, t), sort_keys=True), samples, len(c.samples), P.S.center.x, P.S.center.y, P.S.center.z, P.S.scale)
        self.assertIn(plain, (live._stamp(legacy), live._stamp(legacy + (None,))))
        set_values(c, t, (1, 0, 0), (1, 0, 0.5), DEFAULT, (1, 0, 0))
        dense = live._tube_key(P, t)
        self.assertNotEqual(dense, plain)
        # Same settings, samples and effective values. Replacing just the anchor drops its explicit knot.
        params = deepcopy(t.p)
        c.anchors[1] = edit.newAnchor(P, c.anchors[1].pos)
        self.assertEqual(t.p, params)
        self.assertEqual(TA.atAnchors(c, t.p)[1], (1, 0, 0.5))
        self.assertNotEqual(live._tube_key(P, t), dense)
        t.p = TA.cleared(c, t.p)
        self.assertEqual(live._tube_key(P, t), plain)


class Convert(unittest.TestCase):
    def test_edges_on_rings_and_uneven_anchors(self):
        for kinds in (('curl',), ('twist',), ('thick',), ('thick', 'twist'), ('curl', 'thick'), ('curl', 'twist'), ('curl', 'twist', 'thick')):
            with self.subTest(extras=kinds):
                P, c, t = lock('bend', collapse=False, rot0=-15, rot1=40, rot2=5)
                vals = [(1, 0, 1), (2, 25, 0.1), (1.5, 5, 0.2), (0.8, -20, 0.8), (1, 10, 0.5)]
                set_values(c, t, *vals)
                for kind in kinds:
                    if kind == 'curl':
                        curl(P, t, followAmt=0.7, followFrom=0.23, phase=30)
                    else:
                        tube.newExtra(P, t, kind).mask = [0, 0.5, -0.4, 0.1]
                # Take the frame data before conversion. These extras need at most 168 frames, below CONVERT_NR.
                frames, turns, sizes = tube.applyExtras(P, t, tube.activeExtras(P, t), tube.sweepFrames(P, c, tube.CONVERT_NR))
                # Under 45 degrees between source anchors. Six turns give 48 intervals of detail, paint adds six each.
                count = 4 + sum(48 if k == 'curl' else 6 for k in kinds)
                keep = [d / c.arc[-1] for d in c.arc[::24]]
                grid = [i/(count-1) for i in range(1, count-1)]
                fr = sorted(keep + [x for x in grid if min(abs(x-y) for y in keep) >= 0.25/(count-1)])

                def corner(u, j):
                    z = u * (len(frames)-1)
                    i, k = math.floor(z), math.ceil(z)
                    w = z-i

                    def blend(a, b):
                        return a.clone().multiplyScalar(1-w).addScaledVector(b, w)

                    def setting(key):
                        h = int(u >= 0.5)
                        v = 2*u - h
                        f = 3*v**2 - 2*v**3
                        return (1-f)*t.p[key+str(h)] + f*t.p[key+str(h+1)]

                    a, b = frames[i], frames[k]
                    center = blend(a.p, b.p)
                    normal = blend(a.N, b.N).normalize()
                    side = blend(a.B, b.B)
                    side.addScaledVector(normal, -side.dot(normal)).normalize()
                    scale, tilt, _ = pchip(keep, vals, u)
                    radius = scale * setting('r') * ((1-w)*sizes[i] + w*sizes[k])
                    angle = math.radians(setting('rot') + tilt) + (1-w)*turns[i] + w*turns[k]
                    # Rotate the Quad's coordinates in the section plane, then place the corner in world space.
                    x, y = t.profile[j]
                    ca, sa = math.cos(angle), math.sin(angle)
                    return center.addScaledVector(normal, radius*(y*ca-x*sa)).addScaledVector(side, radius*(x*ca+y*sa))

                expected = [[corner(u, j) for u in fr] for j in range(len(t.profile))]
                made, msg = tube.convertTube(P, t)
                self.assertEqual(len(made), len(t.profile), msg)
                for j, edge in enumerate(made):
                    self.assertEqual([a.sec for a in edge.anchors], list(range(len(fr))))
                    for a, point in zip(edge.anchors, expected[j], strict=True):
                        self.assertLess(a.pos.distanceTo(point), 1e-10)

    def test_section_turns(self):
        for tilts in ((0, 360), (0, 900, 0)):
            P, c, t = line(range(len(tilts)))
            set_values(c, t, *((1, r, 1) for r in tilts))
            edges, _ = tube.convertTube(P, t)
            self.assertEqual(len(edges), 4)
            edge = edges[0]
            # The first Diamond corner starts along -Z. Its Y coordinate gives the original fraction.
            us = [a.pos.y / (len(tilts)-1) for a in edge.anchors]
            self.assertAlmostEqual(us[0], 0)
            self.assertAlmostEqual(us[-1], 1)
            if len(tilts) == 3:
                self.assertAlmostEqual(min(abs(u-0.5) for u in us), 0)
            if len(tilts) == 2:
                expected = [360*u for u in us]
            else:
                expected = [900*(1 - 1.5*z*z + 0.5*z**3) for z in map(lambda u: abs(2*u-1), us)]
            measured = [math.degrees(math.atan2(a.pos.x - 1, -a.pos.z)) for a in edge.anchors]
            for i in range(1, len(us)):
                self.assertGreater(us[i], us[i-1])
                delta = math.remainder(measured[i] - measured[i-1], 360)
                turn = expected[i] - expected[i-1]  # catch entire missed turns too
                self.assertLessEqual(abs(turn), 46)
                self.assertLessEqual(abs(delta), 46)
                self.assertAlmostEqual(delta, turn, delta=0.1)

    def test_cap_and_mandatory_sections(self):
        P, c, t = line()
        set_values(c, t, (1, -3600, 1), (2, 3600, 0.25), (1, -3600, 1))
        edges, _ = tube.convertTube(P, t)
        self.assertEqual(len(edges), 4)
        for edge in edges:
            self.assertEqual(len(edge.anchors), 160)
            ys = [a.pos.y for a in edge.anchors]
            for i in range(9):
                self.assertAlmostEqual(min(abs(y-i/4) for y in ys), 0)
        # The cap only limits added sections, never mandatory ones.
        grid = [i/200 for i in range(201)]
        self.assertEqual(TA.sections(grid, grid, lambda u: (1, 3600*u, 1)), grid)

    def test_preview_uses_source_ids(self):
        P, c, t = line()
        set_values(c, t, A, C, B)
        convert = tube.convertTube
        ids = [a.id for a in c.anchors]

        def preview(Q, u):
            h = Q.items[u.src]
            self.assertIsNot(h, c)
            self.assertEqual([a.id for a in h.anchors], ids)
            self.assertEqual(TA.atAnchors(h, u.p), [A, C, B])
            return convert(Q, u)

        with patch.object(tube, 'convertTube', side_effect=preview) as called:
            self.assertTrue(tube.tubeRows(P, t))
            called.assert_called_once()
        self.assertIs(P.items[t.id], t)


class FixRound4(unittest.TestCase):
    def test_sparse_values_and_invalid_entry(self):
        p = {'k': {'2': {'s': 200}, '3': {'r': -5000}, '4': {'f': -1}, '5': {'s': 2, 'f': False},
                   '6': {'r': math.inf, 's': 0.5}, '7': {'s': 0, 'f': 3}}}
        self.assertEqual(TA.values(p), {2: (100, None, None), 3: (None, -3600, None), 4: (None, None, 0), 7: (0.01, None, 1)})

    def test_independent_knots_and_values(self):
        _, c, t = line(range(5))
        a, b, m, d, e = [str(x.id) for x in c.anchors]
        t.p = {**t.p, 'k': {a: {'s': 1, 'f': 0}, b: {'r': -90}, m: {'s': 3}, d: {'r': 90}, e: {'f': 1}}}
        self.assertEqual(TA.knots(c, t.p), (False, ((0, 1), (0.5, 3)), ((0.25, -90), (0.75, 90)), ((0, 0), (1, 1))))
        self.assertEqual(TA.atAnchors(c, t.p), [(1, -90, 0), (2, -90, 0.25), (3, 0, 0.5), (3, 90, 0.75), (3, 90, 1)])
        ev = TA.evaluator(c, t.p)
        self.assertTrue(ev.shares)
        self.assertEqual(ev(0.375), (2.5, -45, 0.375))

    def test_default_only_knots(self):
        P, c, t = line()
        curl(P, t, phase=47)
        plain = self.points(tube.tubeRings(P, t, c, 48))
        set_values(c, t, DEFAULT, DEFAULT, DEFAULT)
        self.assertIsNone(TA.knots(c, t.p))
        self.assertIsNone(TA.evaluator(c, t.p))
        self.assertEqual(self.points(tube.tubeRings(P, t, c, 48)), plain)
        self.assertNotIn('k', TA.pruned(c, t.p))

    def test_prune_and_clean_all_modifiers(self):
        P, c, t = line()
        u = profiled(P, c, DEFAULT, None, DEFAULT)
        key = str(c.anchors[1].id)
        t.p = {**t.p, 'k': {key: {'r': -12, 'f': 1}, '999': {'s': 2, 'f': 0}}}
        old = t.p
        t.dirty = u.dirty = False
        TA.clean(P, c)
        self.assertEqual(t.p['k'], {key: {'r': -12}})
        self.assertNotIn('k', u.p)
        self.assertTrue(t.dirty and u.dirty)
        self.assertIn('999', old['k'])
        t.dirty = False
        TA.clean(P, c)
        self.assertFalse(t.dirty)
        self.assertIs(TA.pruned(c, t.p), t.p)

    def test_bake_and_put_only_active_channels(self):
        P, c, t = line()
        a, m, b = c.anchors
        t.p = {**t.p, 'k': {str(a.id): {'s': 2}, str(m.id): {'r': 45}, str(b.id): {'s': 4}}}
        before = t.p
        TA.bake(P, c)
        self.assertEqual(t.p['k'], {str(x.id): {'s': i, 'r': 45} for i, x in enumerate(c.anchors, 2)})
        self.assertEqual(before['k'][str(m.id)], {'r': 45})
        p = TA.put(t.p, m.id, D)
        self.assertEqual(p['k'][str(m.id)], {'s': 0.5, 'r': -80})
        self.assertEqual(t.p['k'][str(m.id)], {'s': 3, 'r': 45})

    def test_first_edit_then_selective_clear(self):
        _, c, t = line()
        a, m, b = c.anchors
        p = TA.edited(c, t.p, [m.id], r=33)
        self.assertEqual(p['k'], {str(a.id): {'r': 0}, str(m.id): {'r': 33}, str(b.id): {'r': 0}})
        q = TA.edited(c, p, [b.id], f=0.2)
        self.assertEqual(q['k'], {str(a.id): {'r': 0, 'f': 1}, str(m.id): {'r': 33, 'f': 1}, str(b.id): {'r': 0, 'f': 0.2}})
        self.assertEqual(TA.cleared(c, q, [b.id], s=False, r=False), p)
        self.assertEqual(TA.cleared(c, p, [m.id]), t.p)

    def test_edit_pins_until_stable(self):
        _, c, t = line(range(9))
        # The first edit changes slopes up to anchor 4. Pinning 3 moves 5 and pinning 5 moves 7.
        t.p = {**t.p, 'k': {str(c.anchors[i].id): {'s': 2**(i//2)} for i in range(0, 9, 2)}}
        before = TA.atAnchors(c, t.p)
        p = TA.edited(c, t.p, [c.anchors[0].id], s=3)
        self.assertEqual(TA.atAnchors(c, p), [(3, 0, 1), *before[1:]])
        self.assertEqual(p['k'], {str(a.id): {'s': v} for a, v in zip(c.anchors, [3, *(x[0] for x in before[1:])], strict=True)})

    def test_edit_threshold_and_stale_id(self):
        _, c, t = line()
        a, m, b = c.anchors
        p = {'k': {str(a.id): {'r': 0}, str(b.id): {'r': 2}, '999': {'s': 9}}}
        q = TA.edited(c, p, [a.id], r=1e-9)
        self.assertEqual(q['k'], {str(a.id): {'r': 1e-9}, str(b.id): {'r': 2}})
        self.assertEqual(TA.edited(c, p, [a.id], r=3e-9)['k'][str(m.id)], {'r': 1})

    def test_clear_pins_only_changed_channel(self):
        _, c, t = line(range(5))
        a, b, m, d, e = [str(x.id) for x in c.anchors]
        p = {'k': {a: {'s': 1, 'r': 5}, m: {'s': 3}, e: {'s': 1, 'r': 85}}}
        q = TA.cleared(c, p, [int(m)], r=False, f=False)
        self.assertEqual(q['k'], {a: {'s': 1, 'r': 5}, b: {'s': 2.375}, m: {'s': 1}, d: {'s': 2.375}, e: {'s': 1, 'r': 85}})
        self.assertEqual(TA.cleared(c, q, r=False, f=False)['k'], {a: {'r': 5}, e: {'r': 85}})

    def test_weld_merges_channels_and_preserves_survivor(self):
        P, c, t = line(range(5))
        a, m, src, dest, end = c.anchors
        t.p = {**t.p, 'k': {str(a.id): {'s': 1, 'r': 0}, str(src.id): {'s': 3, 'r': 80},
                            str(dest.id): {'r': 30, 'f': 0.2}, str(end.id): {'s': 2, 'f': 1}}}
        before = TA.atAnchors(c, t.p)
        weld.weldInto(P, src, dest)
        curves.rebuild_dirty(P)
        self.assertEqual(c.anchors, [a, m, dest, end])
        self.assertEqual(TA.atAnchors(c, t.p), [*before[:2], (3, 30, 0.2), before[-1]])
        self.assertNotIn(str(src.id), t.p['k'])

    def test_rename_swap_and_stationary_destination(self):
        p = {'k': {'3': {'r': 20, 's': 2}, '5': {'r': 80, 'f': 0.3}}}
        self.assertEqual(TA.renamed(p, {3: 5, 5: 3})['k'], {'3': {'r': 80, 'f': 0.3}, '5': {'r': 20, 's': 2}})
        self.assertEqual(TA.renamed(p, {3: 5, 5: 5})['k'], {'5': {'r': 80, 'f': 0.3, 's': 2}})

    def test_apply_symmetry_swaps_outside_ends(self):
        P, c, t = lock('two')
        a, b = c.anchors
        a.pos.set(-1, 0, 0)
        b.pos.set(1, 0, 0)
        curve(P, [a, (0, 2, 0), b])
        c.dirty = True
        curves.rebuild_dirty(P)
        set_values(c, t, A, B)
        g = P.groups()[0]
        g.sym = {'on': True, 'axis': 'x'}
        symmetry.applySymmetry(P, g)
        u, = [v for v in P.tubes() if v is not t]
        h = P.items[u.src]
        self.assertEqual(h.anchors, [b, a])
        self.assertEqual(TA.atAnchors(h, u.p), flipped([A, B]))
        self.assertEqual(TA.atAnchors(c, t.p), [A, B])

    def test_apply_symmetry_prunes_before_reuse(self):
        P, c, t = lock('two')
        a, b = c.anchors
        outside = curve(P, [a, (-a.pos.x, a.pos.y, a.pos.z)])
        dest = outside.anchors[-1]
        set_values(c, t, B, C)
        t.p = {**t.p, 'k': {**t.p['k'], str(dest.id): {'s': 99}}}
        g = P.groups()[0]
        g.sym = {'on': True, 'axis': 'x'}
        symmetry.applySymmetry(P, g)
        u, = [v for v in P.tubes() if v is not t]
        self.assertIs(P.items[u.src].anchors[0], dest)
        self.assertEqual(TA.atAnchors(P.items[u.src], u.p), flipped([B, C]))

    def test_carry_independent_channels(self):
        P, c, t = line(range(5))
        a, _, m, _, b = c.anchors
        t.p = {**t.p, 'k': {str(a.id): {'s': 1}, str(m.id): {'f': 0.4}, str(b.id): {'s': 3}}}
        h = curve(P, [(2, i, 0) for i in range(5)])
        curves.rebuild_dirty(P)
        union.weldBand(P, c, h, (0, 1), (0, 1))
        self.assertEqual(c.anchors, h.anchors)
        self.assertNotIn(m, c.anchors)
        check_values(self, c, t, [(1 + i/2, 0, 0.4) for i in range(5)])
        self.assertTrue(all(set(v) == {'s', 'f'} for v in t.p['k'].values()))

    def test_tubes_at_visits_only_sources(self):
        P, c, t = line()
        a = c.anchors[1]
        h = curve(P, [a, (2, 1, 0)])
        u = profiled(P, h, A, B)
        for i in range(20):
            curve(P, [(i, 0, 0), (i, 1, 0)])
        with patch.object(P, 'curves', wraps=P.curves) as all_curves:
            self.assertEqual(TA.tubesAt(P, a), [(t, c), (u, h)])
            all_curves.assert_not_called()

    def test_paste_open_to_closed(self):
        P, c, t = line((0, 2))
        set_values(c, t, A, B)
        h = curve(P, [(0, 0, 0), (2, 0, 0), (2, 2, 0), (0, 2, 0)])
        h.closed = True
        curves.rebuild_dirty(P)
        clip, _ = modifier.copyModifier(t, c)
        made, _ = modifier.pasteModifier(P, [h.id], clip)
        u, = made
        check_values(self, h, u, [mix(A, B, s/h.arc[-1]) for s in h.arc[:-1:24]])

    def test_paste_closed_to_open(self):
        P, c, t = lock('bend', closed=True)
        vals = [A, B, C, D, B]
        set_values(c, t, *vals)
        h = curve(P, [(0, y, 0) for y in range(8)])
        curves.rebuild_dirty(P)
        clip, _ = modifier.copyModifier(t, c)
        made, _ = modifier.pasteModifier(P, [h.id], clip)
        u, = made
        xs = [s/c.arc[-1] for s in c.arc[:-1:24]]
        check_values(self, h, u, [pchip(xs, vals, i/7, True) for i in range(8)])
        self.assertEqual(TA.atAnchors(h, u.p)[-1], A)

    def test_paste_uses_sparse_source_knots(self):
        P, c, t = line(range(5))
        a, _, m, _, b = c.anchors
        t.p = {**t.p, 'k': {str(a.id): {'s': 1, 'r': 10}, str(m.id): {'s': 3}, str(b.id): {'s': 1, 'r': 90}}}
        clip, _ = modifier.copyModifier(t, c)
        self.assertEqual(clip['k'], (False, ((0, 1), (0.5, 3), (1, 1)), ((0, 10), (1, 90)), ()))
        h = curve(P, [(0, y, 0) for y in range(9)])
        curves.rebuild_dirty(P)
        made, _ = modifier.pasteModifier(P, [h.id], clip)
        u, = made
        sizes = [1, 1.734375, 2.375, 2.828125, 3, 2.828125, 2.375, 1.734375, 1]
        check_values(self, h, u, [(s, 10 + 10*i, 1) for i, s in enumerate(sizes)])
        self.assertTrue(all('f' not in e for e in u.p['k'].values()))

    @staticmethod
    def points(rings):
        return [tube_baseline.points(ring) for ring in rings]

    def tilt_fixture(self):
        P, c, t = line((0, 0.1, 1))
        t.p = TA.edited(c, t.p, [c.anchors[1].id], r=900)
        edit.insertAnchorAt(P, c, 0, V3(1, 0.098, 0))
        curves.rebuild_dirty(P)
        curl(P, t)
        return P, c, t

    def check_tilt(self, key, value):
        P, c, t = self.tilt_fixture()
        original = deepcopy(t.p)
        rings = self.points(tube.tubeRings(P, t, c, 501))
        before = TA.evaluator(c, t.p)
        p = TA.edited(c, t.p, [c.anchors[-1].id], **{key: value})
        self.assertEqual(t.p, original)
        t.p = p
        after = TA.evaluator(c, p)
        self.assertEqual([before(i/1000)[1] for i in range(1001)], [after(i/1000)[1] for i in range(1001)])
        new = self.points(tube.tubeRings(P, t, c, 501))
        self.assertEqual(new[:51], rings[:51])
        self.assertNotEqual(new[-1], rings[-1])
        self.assertEqual(TA.cleared(c, p, [c.anchors[-1].id], s=key == 's', f=key == 'f', r=False), original)

    def test_share_does_not_change_tilt(self):
        self.check_tilt('f', 0.99)

    def test_size_does_not_change_tilt(self):
        self.check_tilt('s', 1.01)

    def test_end_edit_distant_rings_bit_exact(self):
        P, c, t = line(range(7))
        t.p = TA.edited(c, t.p, [c.anchors[1].id], r=90)
        t.p = TA.edited(c, t.p, [c.anchors[-1].id], r=30)
        a = edit.insertAnchorAt(P, c, 0, V3(1, 0.4, 0))
        curves.rebuild_dirty(P)
        before = self.points(tube.tubeRings(P, t, c, 301))
        t.p = TA.edited(c, t.p, [c.anchors[-1].id], turn=60)
        after = self.points(tube.tubeRings(P, t, c, 301))
        self.assertEqual(after[:201], before[:201])
        self.assertNotEqual(after[-1], before[-1])
        self.assertNotIn(str(a.id), t.p['k'])

    def test_rings_at_even_frames_and_memo(self):
        P, c, t = lock('bend', collapse=False)
        set_values(c, t, A, D, B, A, C)
        curl(P, t, followAmt=0.6, phase=22, thin=0.3)
        with patch.object(tube, 'MEMO_EXTRAS', [True]), patch.object(tube, 'applyExtras', wraps=tube.applyExtras) as apply:
            rings = tube.tubeRings(P, t, c, 48)
            cl = t.cl
            ts = [i/(len(rings)-1) for i in range(len(rings))]
            got = tube.ringsAt(P, t, c, ts, 48)
            self.assertIs(t.cl, cl)
            apply.assert_called_once()
        for r, s in zip(got, rings, strict=True):
            for p, q in zip(r, s, strict=True):
                self.assertLess(p.distanceTo(q), 1e-9)

    def test_rings_at_varying_profiles(self):
        P, c, t = line((0, 1))
        t.p.update(r0=0.1, r1=0.3, r2=0.2, rot0=-20, rot1=60, rot2=30)
        set_values(c, t, A, B)
        t.profs = [[[scale*x, scale*y] for x, y in t.profile] for scale in (1, 3, 2)]
        ts = [0.82, 0.13, 0.5, 0.13]
        rings = tube.ringsAt(P, t, c, ts, 4)
        self.assertIsNone(t.cl)
        for u, ring in zip(ts, rings, strict=True):
            v = 2*u if u < 0.5 else 2*u - 1
            w = 3*v**2 - 2*v**3
            scale = 1 + 2*w if u < 0.5 else 3 - w
            angle = math.radians((-20 + 80*w if u < 0.5 else 60 - 30*w) - 30 + 120*u)
            radius = scale**2 * 0.1 * (1 + 2*u)
            want = V3(1 + radius*math.sin(angle), u, -radius*math.cos(angle))
            self.assertLess(want.distanceTo(ring[0]), 1e-10)

    def test_convert_short_full_turn(self):
        P, c, t = line((0, 0.005, 1))
        set_values(c, t, DEFAULT, (1, 360, 1), (1, 360, 1))
        edges, _ = tube.convertTube(P, t)
        self.assertEqual(len(edges), 4)
        for edge in edges:
            turns = [math.degrees(math.atan2(a.pos.x-1, -a.pos.z)) for a in edge.anchors]
            steps = [math.remainder(b-a, 360) for a, b in zip(turns, turns[1:])]
            self.assertLessEqual(max(map(abs, steps)), 46)
            self.assertAlmostEqual(sum(steps), 360, places=9)

    def test_convert_narrow_peak(self):
        P, c, t = line((0, 0.499, 0.5, 0.501, 1))
        t.p = TA.edited(c, t.p, [c.anchors[2].id], s=4)
        edges, _ = tube.convertTube(P, t)
        self.assertEqual(len(edges), 4)
        for (x, y), edge in zip(t.profile, edges, strict=True):
            center, = [a for a in edge.anchors if abs(a.pos.y-0.5) < 1e-10]
            self.assertAlmostEqual(center.pos.distanceTo(V3(1, 0.5, 0)), 0.8*math.hypot(x, y), places=10)

    def test_live_rows_at_fractions(self):
        live = Cache.live_module()
        P, c, t = line((0, 2))
        t.p = TA.edited(c, t.p, [c.anchors[-1].id], r=360)
        m, _ = tube.rebuildTube(P, t)
        data = live._tube_rows_mesh(P, t, m)
        self.assertGreater(len(data['fs']), 2)
        for u, p in zip(data['fs'], data['pos'][::4], strict=True):
            angle = 2*math.pi*u
            self.assertLess(p.distanceTo(V3(1 + 0.2*math.sin(angle), 2*u, -0.2*math.cos(angle))), 1e-9)

    def test_exact_integral_across_knots(self):
        _, c, t = line(range(5))
        t.p = {**t.p, 'k': {str(c.anchors[i].id): {'f': v} for i, v in ((1, 0), (2, 1), (3, 0))}}
        ev = TA.evaluator(c, t.p)
        # Integrate 1 - |z| from the peak.
        def area(u):
            z = min(1, max(-1, 4*u-2))
            return (z - z*abs(z)/2) / 4
        for a, b in ((0, 1), (0.29, 0.72), (0.2, 0.6), (0.55, 0.9), (0.5, 0.5)):
            self.assertAlmostEqual(ev.integral(a, b), area(b)-area(a), places=14)

    def test_closed_integral(self):
        P, c, t = line((0, 1, 2, 3))
        c.closed = True
        c.arc = []
        t.p = {**t.p, 'k': {str(c.anchors[1].id): {'f': 0}, str(c.anchors[-1].id): {'f': 1}}}
        ev = TA.evaluator(c, t.p)
        # The closing line falls from 1/4 to zero over the first sixth.
        self.assertAlmostEqual(ev.integral(0, 1), 0.5, places=14)
        self.assertAlmostEqual(ev.integral(0, 1/6), 1/48, places=14)

    def test_curl_no_share_direct(self):
        P, c, t = line()
        curl(P, t, phase=31)
        old = angles(P, c, t, 201)
        t.p = TA.edited(c, t.p, [c.anchors[1].id], s=2)
        ev = TA.evaluator(c, t.p)
        self.assertFalse(ev.shares)
        self.assertEqual(ev.integral(0.25, 0.75), 0.5)
        self.assertEqual(angles(P, c, t, 201), old)

    def test_curl_huge_integers(self):
        big = 10**1000
        for v, expected in ((big, (1, 0)), (-big, (0, 1))):
            self.assertEqual(tube.curlTwist(dict(follow=True, followAmt=v, followFrom=-v)), expected)

    def test_partial_start_masked_nonlinear_share(self):
        P, c, t = line()
        set_values(c, t, DEFAULT, (1, 0, 0), DEFAULT)
        curl(P, t, followAmt=0.7, followFrom=0.287)
        tube.newExtra(P, t, 'mask').mask = [0, 1]
        total = 0
        for i, angle in enumerate(angles(P, c, t, 48)):
            lo, hi = max(0.287, (i-1)/47), i/47
            if hi > lo:
                total += 2160 * 0.7 * (1-hi) * (valley_area(hi) - valley_area(lo))
            self.assertAlmostEqual(angle, total, places=10)

    def check_start(self, rising):
        h = 0.001
        P, c, t = line((0, h, 1))
        x = curl(P, t)
        set_values(c, t, *((1, 0, v) for v in ((0, 1, 1) if rising else (1, 0, 0))))
        # A linear rise followed by a plateau.
        def area(u):
            z = min(1, u/h)
            return h*z**2/2 + max(0, u-h)
        for n in (48, 96, 200):
            prev = math.inf
            for start in (0, 0.0001, 0.0005, 0.0009, h, 0.002, 0.01, 0.2, 1):
                x.p['followFrom'] = start
                total = angles(P, c, t, n)[-1]
                self.assertLessEqual(total, prev)
                share = area(1)-area(start)
                self.assertAlmostEqual(total, 2160*(share if rising else 1-start-share), places=9)
                prev = total

    def test_start_rising_share(self):
        self.check_start(True)

    def test_start_falling_share(self):
        self.check_start(False)

    def test_insert_then_delete_neighbor(self):
        P, c, t = line((0, 2))
        set_values(c, t, A, B)
        end = c.anchors[-1]
        m = edit.insertAnchorAt(P, c, 0, V3(1, 1, 0))
        curves.rebuild_dirty(P)
        self.assertNotIn(str(m.id), t.p['k'])
        self.assertEqual(edit.deleteAnchors(P, [end], False), [c.id])
        curves.rebuild_dirty(P)
        self.assertEqual(TA.atAnchors(c, t.p), [A, (2, 30, 0.5)])
        self.assertEqual(t.p['k'], table(c, [A, (2, 30, 0.5)]))

    def extruded(self):
        P, c, t = line((0, 2))
        end = c.anchors[-1]
        t.p = TA.edited(c, t.p, [end.id], s=3, r=90)
        new = edit.extrudeEnd(P, c, end)
        new.pos.y = 4
        curves.rebuild_dirty(P)
        self.assertNotIn(str(new.id), t.p['k'])
        self.assertEqual(TA.atAnchors(c, t.p)[-1], (3, 90, 1))
        return P, c, t, end

    def test_extrude_delete_old_end(self):
        P, c, t, end = self.extruded()
        self.assertEqual(edit.deleteAnchors(P, [end], True), [c.id])
        curves.rebuild_dirty(P)
        self.assertEqual(TA.atAnchors(c, t.p), [DEFAULT, (3, 90, 1)])

    def test_extrude_optimize_old_end(self):
        P, c, t, end = self.extruded()
        self.assertEqual(weld.optimizeAnchors(P, [c], only={end}), 1)
        curves.rebuild_dirty(P)
        self.assertEqual(TA.atAnchors(c, t.p), [DEFAULT, (3, 90, 1)])
        self.assertNotIn(str(end.id), t.p['k'])

    def test_optimize_shared_trunk_before_removal(self):
        P, c, t, end = self.extruded()
        h = curve(P, list(reversed(c.anchors)))
        u = profiled(P, h, None, D, C)
        snapshots = []
        bake = TA.bake

        def record(project, source):
            snapshots.append((source, tuple(source.anchors)))
            bake(project, source)

        wanted = [(s, tuple(s.anchors)) for s in (c, h)]
        with patch.object(TA, 'bake', side_effect=record):
            self.assertEqual(weld.optimizeAnchors(P, [c], only={end}), 1)
        self.assertEqual(snapshots, wanted)
        self.assertEqual(TA.atAnchors(c, t.p), [DEFAULT, (3, 90, 1)])
        self.assertEqual(TA.atAnchors(h, u.p), [D, C])

    def test_optimize_rejected_trial(self):
        P, c, t = lock('bend')
        set_values(c, t, A, None, C, None, D)
        old = t.p
        t.dirty = False
        with patch.object(TA, 'bake', wraps=TA.bake) as bake, patch.object(weld, 'removeAnchorFromCurve', wraps=edit.removeAnchorFromCurve) as remove:
            self.assertEqual(weld.optimizeAnchors(P, [c], only={c.anchors[2]}), 0)
            remove.assert_called_once()
            self.assertTrue(remove.call_args.kwargs['trial'])
            bake.assert_not_called()
        self.assertIs(t.p, old)
        self.assertFalse(t.dirty)

    def test_delete_last_nondefault(self):
        P, c, t = line((0, 1, 2, 4))
        curl(P, t)
        old = dict(t.p)
        m = c.anchors[1]
        t.p = TA.edited(c, t.p, [m.id], r=90)
        edit.deleteAnchors(P, [m], False)
        self.assertEqual(t.p, old)
        curves.rebuild_dirty(P)
        edges, _ = tube.convertTube(P, t)
        self.assertEqual([len(e.anchors) for e in edges], [52]*4)

    def test_optimize_several_removals(self):
        P, c, t = line(range(9))
        set_values(c, t, A, None, C, None, B, None, D, None, A)
        old = dict(zip(c.anchors, TA.atAnchors(c, t.p)))
        gone = set(c.anchors[2:7:2])
        self.assertEqual(weld.optimizeAnchors(P, [c], only=gone), 3)
        curves.rebuild_dirty(P)
        self.assertEqual(c.anchors, [a for a in old if a not in gone])
        self.assertEqual(t.p['k'], table(c, [old[a] for a in c.anchors]))

    def test_multiple_deletions_before_rebuild(self):
        P, c, t = lock('long')
        set_values(c, t, A, None, C, None, B, None, D, None, A)
        old = dict(zip(c.anchors, TA.atAnchors(c, t.p)))
        gone = c.anchors[2:7:2]
        self.assertEqual(edit.deleteAnchors(P, gone, True), [c.id])
        curves.rebuild_dirty(P)
        self.assertEqual(c.anchors, [a for a in old if a not in gone])
        self.assertEqual(t.p['k'], table(c, [old[a] for a in c.anchors]))

    def test_cut_bent_between_anchors(self):
        P, c, t = lock('bend')
        set_values(c, t, A, None, C, None, D)
        old = TA.atAnchors(c, t.p)
        x = [s/c.arc[-1] for s in c.arc[::48]]
        value = pchip(x, [A, C, D], c.arc[60]/c.arc[-1])
        n, _, ids = scissors.cutCurves(P, [dict(c=c, seg=2, u=0.5)], 'split')
        self.assertEqual((n, len(ids)), (1, 2))
        curves.rebuild_dirty(P)
        check_values(self, c, t, [*old[:3], value])
        self.assertEqual(set(TA.values(t.p)), {a.id for a in c.anchors})

    def test_repeated_insert_same_segment_and_reversed_neighbor(self):
        P, c, t = lock('bend')
        h = curve(P, list(reversed(c.anchors)))
        c.dirty = True
        u = profiled(P, h, D, None, A, None, B)
        set_values(c, t, A, None, C, None, D)
        old = {}
        for src, mod in ((c, t), (h, u)):
            old[src] = dict(zip(src.anchors, TA.atAnchors(src, mod.p)))
        a = scissors.insertKeepShape(P, c, 1, 0.75)
        b = scissors.insertKeepShape(P, c, 1, 1/3)
        d = scissors.insertKeepShape(P, c, 2, 0.5)
        for src, mod, vals in ((c, t, [A, C, D]), (h, u, [D, A, B])):
            xs = [s/src.arc[-1] for s in src.arc[::48]]
            for point, i in ((a, 42), (b, 30), (d, 36)):
                old[src][point] = pchip(xs, vals, src.arc[i if src is c else 96-i]/src.arc[-1])
            self.assertEqual(set(src.anchors), set(old[src]))
            check_values(self, src, mod, [old[src][x] for x in src.anchors])
        curves.rebuild_dirty(P)
        for src, mod in ((c, t), (h, u)):
            check_values(self, src, mod, [old[src][x] for x in src.anchors])

    def test_repeated_insert_different_segments(self):
        P, c, t = lock('bend')
        set_values(c, t, A, None, B, None, C)
        old = TA.atAnchors(c, t.p)
        xs = [s/c.arc[-1] for s in c.arc[::48]]
        first, last = [pchip(xs, [A, B, C], c.arc[i]/c.arc[-1]) for i in (12, 84)]
        scissors.insertKeepShape(P, c, 0, 0.5)
        scissors.insertKeepShape(P, c, 4, 0.5)
        curves.rebuild_dirty(P)
        check_values(self, c, t, [old[0], first, *old[1:4], last, old[-1]])

    def test_rejoin_multiple_cuts(self):
        P, c, t = line((0, 4, 8))
        set_values(c, t, A, C, D)
        a, m, b = c.anchors
        h = curve(P, [a, (1, 1, 0), (1, 3, 0), m])
        curves.rebuild_dirty(P)
        self.assertEqual(union.weldRejoins(P, [c, h], 0.01), 1)
        self.assertEqual(c.anchors, [*h.anchors, b])
        check_values(self, c, t, [pchip([0, 0.5, 1], [A, C, D], y/8) for y in (0, 1, 3, 4, 8)])

    def test_rejoin_projected_anchors_keep_old_values(self):
        P, c, t = line((0, 4, 8))
        set_values(c, t, A, C, D)
        a, m, b = c.anchors
        h = curve(P, [a, (1.005, 1.001, 0), (1.002, 3.005, 0), m])
        u = profiled(P, h, A, None, None, D)
        old = TA.atAnchors(h, u.p)
        self.assertEqual(union.weldRejoins(P, [c, h], 0.02), 1)
        curves.rebuild_dirty(P)
        self.assertEqual(c.anchors, [*h.anchors, b])
        self.assertEqual(u.p['k'], table(h, old))

    def test_insert_after_rebuild_uses_new_arc(self):
        P, c, t = lock('bend')
        set_values(c, t, A, None, C, None, D)
        scissors.insertKeepShape(P, c, 1, 0.75)
        c.anchors[1].pos.x += 2
        curves.rebuild_dirty(P)
        old = TA.atAnchors(c, t.p)
        xs = [s/c.arc[-1] for s in c.arc[::24]]
        value = pchip(xs, old, c.arc[36]/c.arc[-1])
        scissors.insertKeepShape(P, c, 1, 0.5)
        check_values(self, c, t, [*old[:2], value, *old[2:]])

    def test_split_unweld_join_after_reload(self):
        def joined(reload):
            P, c, t = line()
            set_values(c, t, A, B, D)
            ids = weld.splitAtAnchor(P, c.anchors[1])
            self.assertEqual(len(ids), 2)
            if reload:
                P = hairmesh_io.load_project_text(hairmesh_io.project_file_text(P))
            c, h = [P.items[i] for i in ids]
            self.assertEqual(weld.unweldAnchor(P, c.anchors[-1], [h.id]), [h])
            curves.rebuild_dirty(P)
            self.assertIs(weld.joinCurves(P, c.anchors[-1], h.anchors[0]), c)
            curves.rebuild_dirty(P)
            return P.items[t.id].p, TA.atAnchors(c, P.items[t.id].p)
        plain = joined(False)
        self.assertEqual(plain, joined(True))
        self.assertEqual(plain[1], [A, B, B])

    def test_crown_replaces_side(self):
        P = edit.new_project()
        k, _ = crowntool.createCrown(P, NS(), sym=False, head_shown=False)
        c = P.items[k.low]
        t = profiled(P, c, A, *([None]*(len(c.anchors)-2)), B)
        old = dict(zip(c.anchors, TA.atAnchors(c, t.p)))
        self.assertTrue(crowntool.crownMakeSymmetric(P, NS(), k, 1))
        kept = set(old).intersection(c.anchors)
        self.assertGreater(len(kept), 1)
        self.assertLess(len(kept), len(old))
        self.assertEqual(TA.values(t.p), {a.id: old[a] for a in kept})

    def test_frame_sync_shorter_path(self):
        P, c, t = line(range(4))
        a, m, gone, b = c.anchors
        base = curve(P, [a, m, b])
        c.junc = True
        c.path = [[base.id, a.id, b.id]]
        set_values(c, t, A, None, C, B)
        old = TA.atAnchors(c, t.p)
        crowntool.frameSync(P)
        self.assertEqual(c.anchors, [a, m, b])
        self.assertEqual(t.p['k'], table(c, [old[0], old[1], old[3]]))


class FixRound5(unittest.TestCase):
    def test_inserted_share_tip(self):
        P, c, t = line((0, 0.1, 1))
        set_values(c, t, DEFAULT, (1, 0, 0), DEFAULT)
        a = edit.insertAnchorAt(P, c, 0, V3(1, 0.098, 0))
        curves.rebuild_dirty(P)
        curl(P, t)
        p = t.p
        share = TA.atAnchors(c, p)[1][2]
        tip = angles(P, c, t)[-1]
        limit = 5
        for target in (0, share/2, share*0.9):
            t.p = TA.edited(c, p, [a.id], f=target)
            change = abs(angles(P, c, t)[-1] - tip)
            self.assertLess(change, limit)
            limit = change

    def test_paste_same_curve(self):
        P, c, t = line((0, 0.1, 1))
        set_values(c, t, DEFAULT, (1, 900, 1), DEFAULT)
        edit.insertAnchorAt(P, c, 0, V3(1, 0.098, 0))
        curves.rebuild_dirty(P)
        before = TA.evaluator(c, t.p)
        clip, _ = modifier.copyModifier(t, c)
        self.assertEqual(modifier.pasteModifier(P, [c.id], clip)[0], [t])
        after = TA.evaluator(c, t.p)
        fr = TA.fractions(c)
        for a, b in zip(fr, fr[1:]):
            us = (a + (b-a)*i/1000 for i in range(1001))
            self.assertLess(max(abs(before(u)[1] - after(u)[1]) for u in us), 5)

    def test_monotone_random_intervals(self):
        rng = random.Random(532)
        for loop in (False, True):
            for _ in range(40):
                xs = sorted(i/1024 for i in rng.sample(range(1024), 8))
                ys = [rng.randrange(-5, 6) for x in xs]
                ev = TA._pchip(loop, list(zip(xs, ys)), 0)
                vals = [(y,) for y in ys]
                for i, (a, b) in enumerate(zip(xs, xs[1:] + ([xs[0]+1] if loop else []))):
                    samples = [ev(a + (b-a)*j/64) for j in range(65)]
                    self.assertEqual(samples, sorted(samples, reverse=ys[i] > ys[(i+1) % len(ys)]))
                    # Monotonicity alone also holds for the old harmonic slopes.
                    self.assertAlmostEqual(samples[32], pchip(xs, vals, (a+b)/2, loop)[0], places=10)

    def test_settle_shorter_path(self):
        P, c, t = line(range(4))
        a, m, gone, b = c.anchors
        base = curve(P, [a, m, b])
        c.junc = True
        c.path = [[base.id, a.id, b.id]]
        set_values(c, t, A, None, C, B)
        old = TA.atAnchors(c, t.p)
        scene.settle(P)
        self.assertEqual(c.anchors, [a, m, b])
        self.assertEqual(t.p['k'], table(c, [old[0], old[1], old[3]]))

    def test_default_only_rows(self):
        live = Cache.live_module()
        P, c, t = lock(shape='bend')
        m, _ = tube.rebuildTube(P, t)
        plain = live._tube_rows_mesh(P, t, m)
        self.assertTrue(plain['fs'])
        set_values(c, t, *([DEFAULT]*len(c.anchors)))
        rows = live._tube_rows_mesh(P, t, m)
        for data in (plain, rows):
            data['pos'] = tube_baseline.points(data['pos'])
        self.assertEqual(rows, plain)

    def test_ascending_rows(self):
        live = Cache.live_module()
        P, c, t = line((0, 0.001, 1))
        set_values(c, t, DEFAULT, (1, 900, 1), DEFAULT)
        m, _ = tube.rebuildTube(P, t)
        fs = sorted(set(tube.tubeRows(P, t)))
        rows = live._tube_rows_mesh(P, t, m)
        self.assertEqual(rows['fs'], fs)
        points = [p for ring in tube.ringsAt(P, t, c, fs) for p in ring]
        self.assertEqual(tube_baseline.points(rows['pos']), tube_baseline.points(points))

    @staticmethod
    def operator_function(module, name, **bindings):
        # Load just the function, without Blender's operator registration and UI imports.
        path = Path(__file__).resolve().parents[1] / 'hairmesh' / 'blender' / (module + '.py')
        tree = ast.parse(path.read_text(encoding='utf8'))
        fn, = [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == name]
        exec(compile(ast.Module(body=[fn], type_ignores=[]), str(path), 'exec'), bindings)
        return bindings[name]

    def test_cancel_dragged_insertion(self):
        restore = self.operator_function('ops_select', '_drag_restore', CM=curves, CT=crowntool, edit=edit)
        P, c, t = line()
        original = [(s.p.x, s.p.y, s.p.z) for s in c.samples]
        a = edit.insertAnchorAt(P, c, 0, V3(1, 0.5, 0))
        drag = NS(view=NS(P=P), drag=NS(list=[a], inserted=True), starts0=[a.pos.clone()], mover=None, sync0=None)
        a.pos.x += 1
        scene.settle(P)
        self.assertEqual(len(c.samples), 73)
        self.assertTrue(restore(drag))
        scene.settle(P)
        self.assertEqual(len(c.samples), 49)
        self.assertEqual([(s.p.x, s.p.y, s.p.z) for s in c.samples], original)

    def test_wire_short_turn(self):
        class Identity:
            def __matmul__(self, p):
                return p

        wire = self.operator_function('ops_tubeanchor', '_wire', TA=TA, TB=tube, copy=copy,
                                      Vector=tuple, to_blender=lambda p: (p.x, p.y, p.z))
        P, c, t = line((0, 0.001, 1))
        set_values(c, t, DEFAULT, (1, 900, 1), DEFAULT)
        lines = wire(P, [(t, c, set())], Identity())
        corner = lines[0]
        self.assertGreater(len(corner), 49)
        for ring, f in zip(lines[-3:], TA.fractions(c), strict=True):
            self.assertIn(ring[0], corner)
            self.assertAlmostEqual(ring[0][1], f)
        ev = TA.evaluator(c, t.p)
        turns = [ev(y)[1] for x, y, z in corner]
        self.assertLessEqual(max(abs(b-a) for a, b in zip(turns, turns[1:])), 45 + 1e-9)


class FixRound6(unittest.TestCase):
    def test_close_anchor_tip(self):
        P, c, t = line((0, 0.001, 1))
        set_values(c, t, (1, 0, 0), (1, 0, 0.003), DEFAULT)
        curl(P, t)
        tip = angles(P, c, t)[-1]
        t.p = TA.edited(c, t.p, [c.anchors[0].id], f=0.0005)
        self.assertLess(abs(angles(P, c, t)[-1] - tip), 0.01)

    def test_b4_tip(self):
        P, c, t = line((0, 0.1, 1))
        set_values(c, t, DEFAULT, (1, 0, 0), DEFAULT)
        a = edit.insertAnchorAt(P, c, 0, V3(1, 0.098, 0))
        curves.rebuild_dirty(P)
        curl(P, t)
        p = t.p
        tip = angles(P, c, t)[-1]
        # The edited share is a triangle over 0 to .1, and 6 turns are 2160 degrees.
        for less in (0.0005, 0.02):
            with self.subTest(less=less):
                t.p = TA.edited(c, p, [a.id], f=0.02 - less)
                self.assertAlmostEqual(tip - angles(P, c, t)[-1], 2160 * 0.1 * less / 2, places=3)

    def test_on_line_knot(self):
        for closed in (False, True):
            for op in ('edit', 'paste', 'bake', 'cut'):
                with self.subTest(closed=closed, op=op):
                    P, c, t = line(range(7))
                    c.closed = closed
                    c.dirty = True
                    curves.rebuild_dirty(P)
                    set_values(c, t, (1, 0, 0), None, None, DEFAULT, None, None, (1, 0, 0.2))
                    before = TA.evaluator(c, t.p)
                    if op == 'edit':
                        a = c.anchors[1]
                        t.p = TA.edited(c, t.p, [a.id], f=1/3)
                        self.assertIn(str(a.id), t.p['k'])
                        self.assertEqual(len(t.p['k']), 4)
                    elif op == 'paste':
                        clip, _ = modifier.copyModifier(t, c)
                        self.assertEqual(modifier.pasteModifier(P, [c.id], clip)[0], [t])
                    elif op == 'bake':
                        TA.bake(P, c)
                    else:
                        scissors.insertKeepShape(P, c, 1, 0.5)
                        curves.rebuild_dirty(P)
                        self.assertEqual(len(c.anchors), 8)
                    if op != 'edit':
                        self.assertEqual(len(t.p['k']), len(c.anchors))
                    after = TA.evaluator(c, t.p)
                    for j in range(301):
                        self.assertAlmostEqual(before.f(j/300), after.f(j/300), places=14)

    def test_two_intervals(self):
        _, c, t = line(range(7))
        set_values(c, t, *((1, 0, i/6) for i in range(7)))
        before = TA.evaluator(c, t.p)
        after = TA.evaluator(c, TA.edited(c, t.p, [c.anchors[3].id], f=0.6))
        for j in range(61):
            self.assertEqual(before.f(j/60) != after.f(j/60), 20 < j < 40)

    def test_straight_seam(self):
        _, c, t = line(range(5))
        c.closed = True
        c.arc = []
        set_values(c, t, None, (1, 0, 0), None, DEFAULT, None)
        ev = TA.evaluator(c, t.p)
        # The seam runs from 3/8 to 9/8.
        for j in range(6, 19):
            self.assertAlmostEqual(ev.f(j/16), (18-j)/12, places=14)

    def test_integral(self):
        _, c, t = line((0, 1, 3, 4))
        set_values(c, t, (1, 0, 0), DEFAULT, (1, 0, 0.5), DEFAULT)
        ev = TA.evaluator(c, t.p)
        # Widths 1/8, 1/2, 1/8 and heights 1/2, 1, 1/2, 3/4.
        self.assertEqual(ev.integral(1/8, 7/8), 35/64)

    def test_equal_rows_have_area(self):
        live = Cache.live_module()
        P, c, t = line((0, 0.005, 1))
        set_values(c, t, DEFAULT, (1, 360, 1), (1, 360, 1))
        m, _ = tube.rebuildTube(P, t)
        fs = tube.tubeRows(P, t)
        self.assertEqual(len(fs), len(set(fs)) + 1)
        rows = live._tube_rows_mesh(P, t, m)
        self.assertTrue(rows['faces'])
        for face in rows['faces']:
            a, b, d, e = (rows['pos'][i] for i in face)
            diagonal = d.clone().sub(a)
            area = b.clone().sub(a).cross(diagonal).length() + e.clone().sub(a).cross(diagonal).length()
            self.assertGreater(area, 0)

    def test_nested_paths(self):
        for sync in (scene.settle, crowntool.frameSync):
            for dirty in (False, True):
                with self.subTest(sync=sync.__name__, dirty=dirty):
                    P, src, _ = line(range(6))
                    inner = curve(P, src.anchors[1:])
                    outer = curve(P, inner.anchors[:4])
                    side = curve(P, src.anchors[:3])
                    for c, base in ((inner, src), (outer, inner), (side, src)):
                        c.junc = True
                        c.path = [[base.id, c.anchors[0].id, c.anchors[-1].id]]
                    t = profiled(P, outer, A, None, C, B)
                    u = profiled(P, side, A, None, B)
                    u.dirty = dirty
                    p = u.p
                    with patch.object(TA, 'bake', wraps=TA.bake) as bake:
                        self.assertEqual(crowntool.syncPaths(P), [])
                        bake.assert_not_called()
                    old = TA.atAnchors(outer, t.p)
                    src.anchors.pop(3)
                    src.dirty = True
                    sync(P)
                    self.assertIs(u.p, p)
                    self.assertEqual(u.dirty, dirty)
                    self.assertEqual(outer.anchors, src.anchors[1:4])
                    self.assertEqual(t.p['k'], table(outer, [old[0], old[1], old[3]]))

    def test_wire_sections_only_for_tilt(self):
        class Identity:
            def __matmul__(self, p):
                return p

        wire = FixRound5.operator_function('ops_tubeanchor', '_wire', TA=TA, TB=tube, copy=copy,
                                           Vector=tuple, to_blender=lambda p: (p.x, p.y, p.z))
        P, c, t = line()
        with patch.object(TA, 'sections', wraps=TA.sections) as sections:
            set_values(c, t, DEFAULT, (2, 0, 1), DEFAULT)
            wire(P, [(t, c, set())], Identity())
            sections.assert_not_called()
            set_values(c, t, DEFAULT, (2, 360, 1), DEFAULT)
            wire(P, [(t, c, set())], Identity())
            sections.assert_called_once()
            ts, keep, _ = sections.call_args.args
            self.assertIs(ts, keep)


if __name__ == '__main__':
    unittest.main()
