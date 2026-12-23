# SPDX-License-Identifier: GPL-3.0-or-later
"""Draw > Strand (fork.45): the stroke as a curve, its lift off the head, the turn to the head and the width, without bpy.

The head is a unit sphere (P.S.scale 2, center 0). test_strand_preset.py uses the strokes from here; heads as files bring
them, with their faces twice or turned inside out: test_strand_head_live.py."""
from collections import Counter
import math
from pathlib import Path
import random
import sys
import unittest

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from hairmesh.core import conversion, curves, edit, freehand as FH, rows, scene, strand_presets as SP, tube
from hairmesh.core.fit import segDist3
from hairmesh.core.geom import polyLen, resample
from hairmesh.core.headobj import obj_text
from hairmesh.core.meshdata import mesh_problems
from hairmesh.core.vec3 import V3

DISTANCE = 0.012                                                    # Distance from Head's default, in model sizes


def sphere(n=48, m=24):
    v = []; f = []
    for j in range(m + 1):
        for i in range(n):
            a = 2 * math.pi * i / n; b = math.pi * j / m
            v += [math.sin(b) * math.sin(a), math.cos(b), math.sin(b) * math.cos(a)]
    for j in range(m):
        for i in range(n):
            f.append([j * n + i, (j + 1) * n + i, (j + 1) * n + (i + 1) % n, j * n + (i + 1) % n])
    return obj_text(v, f)


HEAD = {'ext': 'obj', 'text': sphere()}


def project():
    P = edit.new_project()
    edit.set_head(P, 'head', HEAD)
    g = edit.addItem(P, 'group', None)
    if g.id not in P.settings.convChecked:
        P.settings.convChecked.append(g.id)
    return P, g


def nearest(p):
    """what pick.head_outward(P) gives: (the closest point, its normal out of the head)"""
    q = p.clone().normalize()
    return q, q.clone()


def on_head(points):
    ps = [p.normalize() for p in points]
    return ps, [p.clone() for p in ps]


def polar(f, n=61):
    out = []
    for i in range(n):
        a, b = f(i / (n - 1))
        out.append(V3(math.sin(a) * math.sin(b), math.cos(a), math.sin(a) * math.cos(b)))
    return on_head(out)


def twintail():
    ps, ns = polar(lambda u: (0.6 + 0.9 * u, 1.4 + 0.1 * u))
    a = ps[-1]
    for i in range(1, 50):
        ps.append(V3(a.x + 0.15 * math.sin(2 * i / 49), a.y - 1.6 * i / 49, a.z)); ns.append(None)
    return ps, ns


STROKES = {
    'down': lambda: polar(lambda u: (0.3 + 1.6 * u, 2.6 + 0.2 * math.sin(3 * u))),
    'crown': lambda: on_head(V3(-0.1 + 0.9 * i / 60, 0.8, 0.55) for i in range(61)),   # sideways: starts turned from the head
    'bangs': lambda: polar(lambda u: (0.35 + 1.1 * u, 0.1 + 0.5 * u * u)),
    'twintail': twintail,
}


def draw(P, g, stroke, preset, R=0.12, smoothing=0.5, nearest=nearest, distance=DISTANCE):
    pts, normals = STROKES[stroke]()
    at = SP.depthAt(preset)
    c = FH.strandCurve(P, pts, g.id, smoothing, False, FH.surfaceNormals(P, pts, normals, nearest),
                       lambda u: P.S.scale * distance + R * at(u), at=SP.fractions(preset))
    return c, SP.build(P, c, preset, R, nearest)


def tilt(P, t, c, i, n=97):
    """degrees between the outer side of ring i (its outward corner over the inward one, Diamond Lock) and the direction
    out of the sphere there, both seen along the lock: from the points alone"""
    ring = tube.tubeRings(P, t, c, n)
    a, b = c_of(ring[i - 1 if i else 0]), c_of(ring[i + 1 if i else 1])
    way = b.sub(a).normalize(); out = c_of(ring[i])
    out.addScaledVector(way, -out.dot(way)).normalize()
    up = ring[i][3].clone().sub(ring[i][1])
    return math.degrees(up.angleTo(out))


def c_of(ring):
    return V3(*(sum(getattr(q, k) for q in ring) / len(ring) for k in 'xyz'))


def convert(P):
    scene.settle(P)
    made, msg = conversion.startConversion(P, rows.buildRowTables(P).T)
    assert len(made) == 1, msg
    return P.items[made[0]].data


# ---------------- flat strokes: 80 long, a sample every 1 ----------------

def arc(u):
    return math.sin(0.6 * math.pi * u), math.cos(0.6 * math.pi * u)


def ess(u):
    return u, 0.18 * math.sin(2 * math.pi * u)


def jay(u):
    if u < 0.65:
        return 0.0, -u
    a = (u - 0.65) / 0.35 * math.pi * 0.9
    return 0.22 - 0.22 * math.cos(a), -0.65 - 0.22 * math.sin(a)


def flat(f, length=80, n=81):
    line = [V3(*f(i / 2000), 0.0) for i in range(2001)]
    k = length / polyLen(line)
    return resample([p.multiplyScalar(k) for p in line], n)


def shaken(pts, seed, size=0.3, gauss=False):
    """a hand that shakes by `size`: at the most, or (gauss) as the standard deviation"""
    r = random.Random(seed)
    d = (lambda: r.gauss(0, size)) if gauss else (lambda: r.uniform(-size, size))
    return [V3(p.x + d(), p.y + d(), p.z) for p in pts]


def away(A, B):
    return max(min(segDist3(p, a, b) for a, b in zip(B, B[1:])) for p in A)


def curve(pts, **kw):
    P = edit.new_project()
    c = FH.strandCurve(P, pts, **kw)
    curves.rebuild_dirty(P)
    return c


class Curve(unittest.TestCase):
    def test_few_anchors_on_the_line(self):
        for f in (arc, ess, jay):
            base = flat(f)
            for seed in range(40):
                with self.subTest(f=f.__name__, seed=seed):
                    c = curve(shaken(base, seed, gauss=seed % 2 == 1))
                    line = [s.p for s in c.samples]
                    self.assertLessEqual(len(c.anchors), 8)
                    self.assertLessEqual(max(away(line[::3], base), away(base, line)), 0.02 * 80)
                    self.assertTrue(all(a.smooth == 1 for a in c.anchors))

    def test_strokeCurve_keeps_the_shake(self):
        # why Strand has a curve of its own
        c = FH.strokeCurve(edit.new_project(), shaken(flat(ess), 1, gauss=True), simplify=0.5)
        self.assertGreater(len(c.anchors), 20)

    def test_ends_stay(self):
        for s in (0, 0.5, 1):
            pts = shaken(flat(jay), 3)
            c = curve(pts, smoothing=s)
            self.assertEqual(c.anchors[0].pos.toArray(), pts[0].toArray())
            self.assertEqual(c.anchors[-1].pos.toArray(), pts[-1].toArray())

    def test_smoothing_smooths(self):
        pts = shaken(flat(ess), 5)
        n = [len(curve(pts, smoothing=s).anchors) for s in (0, 0.25, 0.5)]
        self.assertGreater(n[0], n[1]); self.assertGreater(n[1], n[2])

    def test_sharp_and_parent(self):
        P, g = project()
        c = FH.strandCurve(P, flat(arc), g.id, sharp=True)
        self.assertEqual(c.parent, g.id)
        self.assertTrue(all(a.smooth == 0 for a in c.anchors))

    def test_no_stroke(self):
        P = edit.new_project()
        before = P.uid, P.gen, P.rev
        for pts in ([], [V3(1, 1, 1)], [V3(1, 1, 1)] * 5):
            self.assertIsNone(FH.strandCurve(P, pts))
        self.assertEqual((P.uid, P.gen, P.rev), before)
        self.assertEqual(len(FH.strandCurve(P, [V3(), V3(1, 0, 0)]).anchors), 2)

    def test_long_stroke(self):
        c = curve(shaken(flat(ess, n=1500), 2, 0.05))
        self.assertLessEqual(len(c.anchors), 8)

    def test_anchors_asked_for(self):
        pts = flat(arc)
        c = curve(pts); plain = [a / c.arc[-1] for a in c.arc[::24]]
        at = [0, 0.13, 0.5, 0.52, 0.9, 1]
        c = curve(pts, at=at); got = [a / c.arc[-1] for a in c.arc[::24]]
        for u in at:
            self.assertLess(min(abs(u - v) for v in got), FH.STRAND_NEAR + 0.01)
        self.assertLess(len(got), len(plain) + len(at))
        self.assertEqual(len(curve(pts, at=plain).anchors), len(plain))   # (there already)

    def test_middle(self):
        self.assertEqual(FH.strokeMiddle([V3(), V3(1, 0, 0), V3(1, 0, 0), V3(1, 5, 0)]).toArray(), [1, 2, 0])
        self.assertEqual(FH.strokeMiddle([V3(3, 0, 0)]).toArray(), [3, 0, 0])


class Head(unittest.TestCase):
    def test_normals(self):
        P, _g = project()
        up = V3(0, 0, 1)
        pts = [V3(0, 1, 0), V3(0, 1.25, 0), V3(0, 1.35, 0), V3(0, 1.35, 0), V3(1.2, 0, 0)]
        given = [V3(0, 1, 0), up, up, None, None]
        got = FH.surfaceNormals(P, pts, given, nearest)             # (the reach: 0.15 x 2)
        self.assertEqual([n and n.toArray() for n in got], [[0, 1, 0], [0, 1, 0], [0, 0, 1], None, [1, 0, 0]])
        self.assertEqual(FH.surfaceNormals(P, pts, given, None), given)
        self.assertIs(given[1], up)

    def test_on_the_surface(self):
        """right on the head the side the ray came from counts: a card, a fold; off it the head's normal alone"""
        P, _g = project()
        up = V3(0, 0, 1); given = [V3(0, 0.8, 0.6), V3(0, 0.8, -0.6), None]
        for z, want in ((0, [1, -1, 1]), (1e-4, [1, -1, 1]), (-1e-4, [1, -1, 1]), (0.001, [1, 1, 1]), (-0.001, [1, 1, 1])):   # (1e-4 x 2)
            got = FH.surfaceNormals(P, [V3(0, 0, z) for _i in given], given, lambda p: (V3(p.x, p.y, 0), up))
            self.assertEqual([n.toArray() for n in got], [[0, 0, k] for k in want], z)
        self.assertEqual(up.toArray(), [0, 0, 1])                   # (nearest's own answer stays)

    def test_over_a_ridge(self):
        """thin hair over a sharp ridge, whose normals turn by more than 90 degrees: both sides are lifted out of the head"""
        for slope in (0.9, 1.1, 1.5, 2.5):
            k = math.hypot(1, slope)

            def near(p, slope=slope, k=k):                          # the head is z < 1 - slope |x|
                n = V3(math.copysign(slope, p.x) / k, 0, 1 / k)
                q = p.clone().addScaledVector(n, (1 - slope * abs(p.x) - p.z) / k)
                return (q if q.x * p.x >= 0 else V3(0, p.y, 1)), n
            for hair in (0, 0.01, 0.03):
                P, g = project(); preset = SP.BUILTINS[1]; at = SP.depthAt(preset)
                pts = [V3(-0.6 + 0.02 * i, 0.005 * i, 1 - slope * abs(-0.6 + 0.02 * i) + hair * k) for i in range(61)]
                ns = FH.surfaceNormals(P, pts, [V3(0, 0, 1)] * 61, near)
                self.assertGreater(min(n.z for n in ns), 0)
                c = FH.strandCurve(P, pts, g.id, 0.5, False, ns, lambda u: 0.024 + 0.1 * at(u))
                t = SP.build(P, c, preset, 0.1, near)
                q = [p for ring in tube.tubeRings(P, t, c, 65) for p in ring]
                self.assertLess(sum(p.z < 1 - slope * abs(p.x) for p in q) / len(q), 0.02, (slope, hair))

    def test_apply_on_the_skin(self):
        """a Freehand curve drawn at Distance from Head 0 lies on the head, or a little in it: a preset looks out all the same"""
        for distance in (0, 0.002, DISTANCE):
            for simplify in (0, 0.3, 0.6):
                for stroke in ('down', 'crown', 'bangs'):
                    P, g = project(); pts, normals = STROKES[stroke]()
                    c = FH.strokeCurve(P, pts, g.id, simplify, False, normals, distance * P.S.scale); curves.rebuild_dirty(P)
                    (t,), _msg = SP.applyPreset(P, [c.id], SP.BUILTINS[0], nearest)
                    for i in (0, 24, 48, 72, 90):
                        self.assertLess(tilt(P, t, c, i), 5, (distance, simplify, stroke, i))

    def test_outside_the_head(self):
        for preset in SP.BUILTINS:
            for stroke in STROKES:
                for s in (0, 0.5, 1):
                    with self.subTest(preset=preset['name'], stroke=stroke, smoothing=s):
                        P, g = project()
                        c, t = draw(P, g, stroke, preset, smoothing=s)
                        low = min(q.length() for ring in tube.tubeRings(P, t, c, tube.TUBE_NR) for q in ring)
                        self.assertGreater(low, 1)

    def test_the_root_lies_on_the_head(self):
        """the inner side of the first ring is Distance from Head off it, however thick the middle is"""
        for preset in SP.BUILTINS:
            for stroke in STROKES:
                for R in (0.12, 0.4):
                    P, g = project()
                    c, t = draw(P, g, stroke, preset, R=R)
                    ring = tube.tubeRings(P, t, c, tube.TUBE_NR)[0]
                    gap = min(ring[j - 1].clone().lerp(q, k / 16).length() for j, q in enumerate(ring) for k in range(16)) - 1
                    self.assertLess(gap, 1.3 * DISTANCE * P.S.scale, (preset['name'], stroke, R))
                    self.assertGreater(gap, 0.7 * DISTANCE * P.S.scale, (preset['name'], stroke, R))

    def test_lift_by_place(self):
        for f in (lambda u: 0.05, lambda u: 0.02 + 0.1 * u, lambda u: 0.02 + 0.3 * math.sin(math.pi * u)):
            pts, normals = STROKES['down']()
            c = curve(pts, normals=normals, smoothing=0, lift=f)
            flat_ = curve(pts, normals=normals, smoothing=0)
            along = FH.strokeAlong([a.pos for a in flat_.anchors])
            self.assertLessEqual(len(c.anchors) - len(flat_.anchors), 1)
            if len(c.anchors) == len(flat_.anchors):
                for a, d in zip(c.anchors, along):
                    self.assertAlmostEqual(a.pos.length() - 1, f(d / along[-1]), 2)
        pts, normals = STROKES['down']()
        a, b = (curve(pts, normals=normals, lift=v) for v in (0.05, lambda u: 0.05))
        self.assertEqual([x.pos.toArray() for x in a.anchors], [x.pos.toArray() for x in b.anchors])

    def test_no_anchor_for_the_lift(self):
        """the lift moves anchors, it adds none"""
        for preset in SP.BUILTINS:
            for stroke in STROKES:
                pts, normals = STROKES[stroke](); at = SP.depthAt(preset)
                n = {len(curve(pts, normals=normals, lift=v).anchors) for v in (0, 0.05, lambda u: 0.024 + 0.4 * at(u))}
                self.assertEqual(len(n), 1, (preset['name'], stroke))

    def test_over_the_fit(self):
        """the fit leaves the curve lower than the stroke: the anchors go out until the curve is as high as the lift wants,
        and no farther than that asks for"""
        for f in (lambda u: 0.02, lambda u: 0.02 + 0.1 * math.sin(math.pi * u)):
            for stroke in ('down', 'crown', 'bangs'):
                for s in (0.25, 0.5, 1):
                    pts, normals = STROKES[stroke]()
                    c = curve(pts, normals=normals, smoothing=s, lift=f)
                    over = [q.p.length() - 1 - f(a / c.arc[-1]) for q, a in zip(c.samples, c.arc)]
                    self.assertGreater(min(over), -0.004, (stroke, s)); self.assertLess(max(over), 0.05, (stroke, s))
                    self.assertAlmostEqual(over[0], 0, 5)           # (the root stays where it was)

    def test_raise_limits(self):
        """an anchor goes out no farther than allowed, and not at all for a place that looks elsewhere"""
        up, side = V3(0, 0, 1), V3(1, 0, 0)
        for middle, most, moved in ((up, 9, True), (up, 0.05, True), (side, 9, False)):
            P, g = project()
            pts = [V3(i / 10, 0, 0) for i in range(11)]
            c = edit.makeCurve(P, g.id); c.anchors = [edit.newAnchor(P, pts[j].clone()) for j in (0, 3, 7, 10)]
            curves.rebuild_dirty(P)
            normals = [middle if 3 < i < 7 else up for i in range(11)]
            want = [p.clone().addScaledVector(n, 0.3 if 3 < i < 7 else 0) for i, (p, n) in enumerate(zip(pts, normals))]
            FH._raise(P, c, want, normals, [i / 10 for i in range(11)], [0, 3, 7, 10], [True] * 11, most)
            high = [a.pos.z for a in c.anchors]
            self.assertEqual(high[0], 0)
            self.assertLessEqual(max(high), most + 1e-9)
            self.assertEqual(max(high) > 0.04, moved)

    def test_off_the_edge(self):
        """down the head and then straight out into the air: the bend is not pulled into the head"""
        ps, ns = polar(lambda u: (0.2 + 1.2 * u, 0.3))
        a = ps[-1]
        for i in range(1, 50):
            ps.append(V3(a.x + 0.02 * i, a.y, a.z + 0.05 * i)); ns.append(None)
        for s in (0.5, 1):
            pts, normals, _k = FH.evenStroke(ps, ns, 100)
            self.assertGreater(min(q.length() for q in FH.smoothStroke(pts, normals, s * FH.STRAND_SPAN * 99)), 0.995)

    def test_half_way_around_the_head(self):
        for s in (0, 0.5, 1):
            pts, normals = polar(lambda u: (math.pi * u, 0.2))
            c = curve(pts, smoothing=s, normals=normals, lift=2 * DISTANCE)
            self.assertGreater(min(q.p.length() for q in c.samples), 1)

    def test_turned_to_the_head(self):
        for R, distance in ((0.12, DISTANCE), (0.4, 0.1), (0.12, 0)):   # (0.1: Distance from Head's soft limit)
            for stroke in ('down', 'crown', 'bangs'):
                P, g = project()
                c, t = draw(P, g, stroke, SP.BUILTINS[0], R=R, distance=distance)
                for i in (0, 24, 48, 72, 90):                       # (at 96 the tip is a point)
                    self.assertLess(tilt(P, t, c, i), 5, (R, distance, stroke, i))
        P, g = project()
        c, t = draw(P, g, 'crown', SP.BUILTINS[0])
        t.p.update(rot0=0, rot1=0, rot2=0)
        self.assertGreater(tilt(P, t, c, 0), 45)

    def test_low_head(self):
        """a head of 12 x 6 faces: its nearest normals jump from face to face"""
        v, f = [], []
        for line in sphere(12, 6).splitlines():
            w = line.split()
            if w and w[0] == 'v':
                v.append(V3(*map(float, w[1:4])))
            elif w and w[0] == 'f':
                f.append([int(x.split('/')[0]) - 1 for x in w[1:]])
        tris = [tuple(v[q[k]] for k in (0, i, i + 1)) for q in f for i in range(1, len(q) - 1)]
        tris = [(a, b, c, n.normalize()) for a, b, c in tris if (n := V3().crossVectors(b.clone().sub(a), c.clone().sub(a))).length() > 1e-9]

        def near(p):
            best = None
            for a, b, c, n in tris:                                 # (a convex head from outside: on the plane of the face, or on its edges)
                q = p.clone().addScaledVector(n, -p.clone().sub(a).dot(n))
                if any(V3().crossVectors(y.clone().sub(x), q.clone().sub(x)).dot(n) < 0 for x, y in ((a, b), (b, c), (c, a))):
                    q = min((x.clone().addScaledVector(y.clone().sub(x), max(0, min(1, p.clone().sub(x).dot(y.clone().sub(x)) / y.distanceToSquared(x))))
                             for x, y in ((a, b), (b, c), (c, a))), key=p.distanceToSquared)
                d = p.distanceToSquared(q)
                if best is None or d < best[0]:
                    best = d, q, n
            return best[1], best[2].clone()
        for stroke in ('down', 'crown', 'bangs'):
            pts, ns = [], []
            for p in STROKES[stroke]()[0][::3]:
                q, n = near(p)
                pts.append(q); ns.append(n)
            P, g = project(); preset = SP.BUILTINS[0]; at = SP.depthAt(preset)
            c = FH.strandCurve(P, pts, g.id, 0.5, False, FH.surfaceNormals(P, pts, ns, near), lambda u: 0.024 + 0.12 * at(u))
            t = SP.build(P, c, preset, 0.12, near)
            for i in (0, 24, 48, 72, 90):
                self.assertLess(tilt(P, t, c, i), 20, (stroke, i))
            low = min(max(q.dot(n) - a.dot(n) for a, _b, _c, n in tris) for ring in tube.tubeRings(P, t, c, 33) for q in ring)
            self.assertGreater(low, 0, stroke)

    def test_width(self):
        for preset in SP.BUILTINS:
            for stroke in STROKES:
                P, g = project()
                c, t = draw(P, g, stroke, preset, R=0.1)
                Q = preset['profs'][0]
                a = min(range(len(Q)), key=lambda j: Q[j][0]); b = max(range(len(Q)), key=lambda j: Q[j][0])
                rings = tube.ringsAt(P, t, c, [i / 4000 for i in range(4001)])
                wide = max(r[a].distanceTo(r[b]) for r in rings)
                self.assertLess(abs(wide / 0.2 - 1), 1e-6, (preset['name'], stroke))
                self.assertLess(abs(SP.halfWidth(P, t) / 0.1 - 1), 1e-12)

    def test_converts(self):
        for preset in SP.BUILTINS:
            for stroke in STROKES:
                with self.subTest(preset=preset['name'], stroke=stroke):
                    P, g = project()
                    draw(P, g, stroke, preset)
                    m = convert(P)
                    edges = Counter(frozenset((f[i], f[i - 1])) for f in m.faces for i in range(len(f)))
                    self.assertEqual([n for n in edges.values() if n != 2], [])
                    self.assertLessEqual(max(map(len, m.faces)), 4)
                    self.assertEqual(mesh_problems([p.toArray() for p in m.pos], m.faces), [])
                    volume = sum(m.pos[f[0]].dot(V3().crossVectors(m.pos[f[i]], m.pos[f[i + 1]])) for f in m.faces for i in range(1, len(f) - 1))
                    self.assertGreater(volume, 0)                   # the faces look out


class Turn(unittest.TestCase):
    """surfaceTurn alone"""
    def line(self, pts):
        P, g = project()
        c = edit.makeCurve(P, g.id); c.anchors = [edit.newAnchor(P, V3(*p)) for p in pts]
        curves.rebuild_dirty(P)
        return P, c

    def test_sign(self):
        P, c = self.line([(-0.1, 1.0, 0.5), (0.3, 1.0, 0.5)])
        F = tube.sweepFrames(P, c, 3)[0]
        for deg in (-170, -90, -20, 0, 35, 90, 160):
            a = math.radians(deg)
            n = F.N.clone().multiplyScalar(math.cos(a)).addScaledVector(F.B, math.sin(a))
            near = lambda p, n=n: (p.clone().addScaledVector(n, -0.05), n)   # noqa: E731
            for d in SP.surfaceTurn(P, c, near):
                self.assertAlmostEqual(d, deg, 9)
            t = SP.build(P, c, SP.BUILTINS[0], 0.1, near)           # the outward corner of the ring points along the normal
            r = tube.tubeRings(P, t, c, 5)[2]
            self.assertAlmostEqual(r[3].clone().sub(r[1]).normalize().dot(n), 1, 9)
            edit.deleteItem(P, t.id)

    def test_continuous(self):
        P, c = self.line([(-2, 0, 1.5), (0, 0, 1.5), (2, 0, 1.5)])
        F = tube.sweepFrames(P, c, SP._FRAMES)

        def turning(total):
            def near(p):
                a = math.radians(-150 + total * (p.x + 2) / 4)
                return p.clone(), F[0].N.clone().multiplyScalar(math.cos(a)).addScaledVector(F[0].B, math.sin(a))
            return near
        for total in (-300, -100, 100, 300):
            d = SP.surfaceTurn(P, c, turning(total))
            self.assertLessEqual(abs(d[1] - d[0]), 180); self.assertLessEqual(abs(d[2] - d[1]), 180)
            self.assertLessEqual(abs(d[1]), 180)
            self.assertAlmostEqual(d[2] - d[0], total, delta=0.06 * abs(total))   # (the averaged ends)

    def test_whole_turns(self):
        self.assertEqual(SP._settled(170, 190, 200), (-190, -170, -160))   # (they do not fit together: the middle one)
        self.assertEqual(SP._settled(190, 200, 210), (-170, -160, -150))
        self.assertEqual(SP._settled(-180, 0, 180), (-180, 0, 180))
        self.assertEqual(SP._settled(200, 0, -200), (200, 0, -200))

    def test_off_the_head(self):
        P, c = self.line([(0, 0, 1.1), (0, 0, 1.5), (0, 0, 9)])
        side = V3(1, 0, 0)

        def near(lo, hi):
            return lambda p: (p.clone() if lo <= p.z <= hi else V3(99, 0, 0), side)
        root = SP.surfaceTurn(P, c, near(0, 1.6))                    # near the head at the root alone: carried on
        self.assertAlmostEqual(root[0], root[1]); self.assertAlmostEqual(root[0], root[2])
        self.assertNotEqual(root[0], 0)
        for a, b in zip(SP.surfaceTurn(P, c, near(8, 10)), root):    # at the tip alone: carried back
            self.assertAlmostEqual(a, b, 9)
        self.assertEqual(SP.surfaceTurn(P, c, near(50, 60)), (0, 0, 0))
        self.assertEqual(SP.surfaceTurn(P, c, lambda p: None), (0, 0, 0))
        self.assertEqual(SP.surfaceTurn(P, c, None), (0, 0, 0))
        self.assertEqual(SP.surfaceTurn(P, c, lambda p: (p.clone(), V3(0, 0, 1))), (0, 0, 0))   # the hair stands on it
        self.assertEqual(SP.surfaceTurn(P, c, lambda p: (p.clone(), V3(0.1, 0, 1))), (0, 0, 0))   # nearly

    def test_window(self):
        """the normals of a rough head are averaged"""
        P, c = self.line([(-1, 0, 1.5), (0, 0, 1.5), (1, 0, 1.5)])
        F = tube.sweepFrames(P, c, SP._FRAMES); N, B = F[0].N, F[0].B

        def rough(p):
            i = min(range(len(F)), key=lambda j: F[j].p.distanceTo(p)); a = math.radians(40 if i % 2 else -40)
            n = N.clone().multiplyScalar(math.cos(a)).addScaledVector(B, math.sin(a))
            return p.clone().addScaledVector(n, -0.05), n
        for d in SP.surfaceTurn(P, c, rough):
            self.assertLess(abs(d), 15)

    def test_sunk(self):
        """a stretch of the curve in the head, a root tucked into the skin or a curve right on it is not turned over"""
        deep = [(-0.9, 1.3), (-0.5, 1.02), (0, 0.94), (0.5, 1.02), (0.9, 1.3)]
        for line in (deep, deep[:-1] + [(0.9, 1.7)], [(-1.5, 0.95), (-0.5, 1), (0.5, 1.2), (1.5, 1.3)], [(-1.5, 1), (0, 1), (1.5, 1)], [(-1.5, 0.9), (0, 0.95), (1.5, 0.9)]):
            P, c = self.line([(x, y, 0) for x, y in line])
            t = SP.build(P, c, SP.BUILTINS[0], 0.1, lambda p: (V3(p.x, 1, p.z), V3(0, 1, 0)))
            for i, r in enumerate(tube.tubeRings(P, t, c, 33)[:-1]):
                self.assertGreater(r[3].y - r[1].y, 0, (line, i))

    def test_past_an_ear(self):
        """an ear in the middle of the way, its side out to the side: the strand lies on the head on both sides of it, and
        does not turn over to it"""
        for turned in (100, -100, 150):
            for lo, hi in ((-0.15, 0.15), (0.2, 0.6), (-0.95, -0.7), (-0.8, -0.2), (0.4, 0.9)):
                P, c = self.line([(-1, 1.1, 0), (0, 1.1, 0), (1, 1.1, 0)])
                a = math.radians(turned)

                def near(p, lo=lo, hi=hi, a=a):
                    n = V3(0, math.cos(a), math.sin(a)) if lo < p.x < hi else V3(0, 1, 0)
                    return p.clone().addScaledVector(n, -0.1), n
                plain = SP.surfaceTurn(P, c, lambda p: (V3(p.x, 1, p.z), V3(0, 1, 0)))
                for d, e in zip(SP.surfaceTurn(P, c, near), plain):
                    self.assertLess(abs(d - e), 12, (turned, lo))

    def test_hanging(self):
        """on the head for the first third, then hanging: the part on the head counts for more than its length"""
        P, c = self.line([(-2, 0, 1.5), (0, 0, 1.5), (2, 0, 1.5)])
        f = tube.sweepFrames(P, c, SP._FRAMES)[0]

        def near(p):
            u = (p.x + 2) / 4; a = math.radians(min(u / 0.3, 1) * 40)
            n = f.N.clone().multiplyScalar(math.cos(a)).addScaledVector(f.B, math.sin(a))
            return (p.clone() if u <= 0.3 else V3(99, 0, 0)), n
        d = SP.surfaceTurn(P, c, near)
        for i in range(11):
            self.assertLess(abs(tube.tri(*d, 0.03 * i) - 4 * i), 16)
        self.assertAlmostEqual(d[2], 40, delta=8)

    def test_reach_and_width(self):
        """a wide strand far from the head still counts as near it"""
        P, c = self.line([(-0.2, 1.6, 0.2), (0.2, 1.6, 0.2)])
        near = lambda p: (V3(p.x, 1.0, p.z), V3(0, 1, 0.3))         # noqa: E731
        self.assertEqual(SP.surfaceTurn(P, c, near), (0, 0, 0))
        self.assertEqual(SP.surfaceTurn(P, c, near, 0.29), (0, 0, 0))
        d = SP.surfaceTurn(P, c, near, 0.31)
        self.assertNotEqual(d, (0, 0, 0))
        t = SP.build(P, c, SP.BUILTINS[0], 0.31, near)              # build, capture and Apply go by the same reach
        for k, v in zip(SP._ROT, d):
            self.assertAlmostEqual(t.p[k], v)
            self.assertAlmostEqual(SP.capture(P, t, 'Mine', near)['p'][k], 0)
        t.p.update(rot0=0, rot1=0, rot2=0)
        SP.applyPreset(P, [c.id], SP.BUILTINS[0], near)
        for k, v in zip(SP._ROT, d):
            self.assertAlmostEqual(t.p[k], v)

    def test_reach(self):
        P, c = self.line([(-0.2, 1.29, 0.2), (0.2, 1.29, 0.2)])
        self.assertNotEqual(SP.surfaceTurn(P, c, lambda p: (V3(p.x, 1.0, p.z), V3(0, 1, 0.3))), (0, 0, 0))
        self.assertEqual(SP.surfaceTurn(P, c, lambda p: (V3(p.x, 0.98, p.z), V3(0, 1, 0.3))), (0, 0, 0))


if __name__ == '__main__':
    unittest.main()
