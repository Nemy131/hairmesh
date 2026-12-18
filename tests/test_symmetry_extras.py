# SPDX-License-Identifier: GPL-3.0-or-later
"""Apply Symmetry with Profile extras (fork.33), using Blender 5.3's bundled Python."""
from copy import deepcopy
import json
import math
from pathlib import Path
import sys
from types import SimpleNamespace as NS
import unittest

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(1, str(Path(__file__).resolve().parent))

from tube_baseline import lock
from hairmesh.core import curves, symmetry, tube, tubeanchor as TA
from hairmesh.core.convert import mirrorPt


NOISE = dict(rot0=34, rot1=-12, rot2=80, sy=0.7, seed=7)
CURL = dict(follow=True, phase=40, spin=-25)
MASKED = [('mask', {}, True), ('curl', CURL, False), ('noise', NOISE, False)]
CASES = {
    'none': [],
    'paint': [('thick', {}, True), ('twist', {'deg': 125}, True)],
    'legacy': [('twist', {'deg': None}, True)],
    'noise': [('noise', NOISE, False)],
    'plane': [('noise', dict(NOISE, plane=True), False)],
    'pure': [('noise', dict(NOISE, pure=1), False)],
    'curl': [('curl', {}, False)],
    'follow': [('curl', CURL, False)],
    'partial': [('curl', dict(CURL, followAmt=0.6, followFrom=0.3), False)],
    'smooth': [('curl', dict(smooth=0.4, shrink=0.5, thin=0.8), False)],
    'quarters': [('curl', dict(d0=0, d1=3, d2=None, d3=0.5), False)],
    'anchor': [('curl', CURL, False)],
    'tilt': [('curl', CURL, False), ('noise', NOISE, False)],
    'masked': MASKED,
}


def rings(P, t):
    return tube.tubeRings(P, t, P.items[t.src], tube.TUBE_NR)


class Apply(unittest.TestCase):
    def mirrored(self, P, axis):
        originals = P.tubes()
        before = [rings(P, t) for t in originals]
        def params():
            return [(x.p, x.mask) for t in originals for x in tube.extrasOf(P, t)]
        saved = deepcopy(params())
        g = P.groups()[0]
        g.sym = {'on': True, 'axis': axis}
        symmetry.applySymmetry(P, g)
        curves.rebuild_dirty(P)
        clones = [next(n for n in P.tubes() if n.name == t.name + ' mirror') for t in originals]
        self.assertEqual(len(P.tubes()), 2 * len(originals))
        for t, n, src in zip(originals, clones, before):
            for rows, mirrored in [(rings(P, t), False), (rings(P, n), True)]:
                self.assertEqual(len(rows), len(src))
                for row, got in zip(src, rows):
                    self.assertEqual(len(row), len(got))
                    for j, v in enumerate(row):
                        if mirrored:
                            self.assertLess(mirrorPt(P, v, axis).distanceTo(got[len(row)-1-j]), 1e-9)
                        else:
                            self.assertEqual(v.distanceTo(got[j]), 0)
        self.assertEqual(params(), saved)
        return clones

    def test_rings(self):
        for axis in 'xyz':
            for name, extras in CASES.items():
                with self.subTest(axis=axis, case=name):
                    P, c, t = lock('bend', extras=extras, rot1=31)
                    if name == 'anchor':
                        t.p = TA.edited(c, t.p, [c.anchors[1].id], f=0.3)
                    elif name == 'tilt':
                        t.p = TA.edited(c, t.p, [c.anchors[1].id], r=40)
                    self.mirrored(P, axis)

    def test_flat(self):
        P, c, t = lock('bend', extras=MASKED)
        for a in c.anchors:
            a.pos.x = P.S.center.x
        c.dirty = True
        curves.rebuild_dirty(P)
        n, = self.mirrored(P, 'x')
        self.assertEqual(n.src, c.id)

    def test_convert(self):
        P, c, t = lock('bend', extras=CASES['follow'])
        n, = self.mirrored(P, 'x')
        src, _ = tube.convertTube(P, t)
        dst, _ = tube.convertTube(P, n)
        self.assertTrue(src)
        self.assertEqual(len(src), len(dst))
        for a, b in zip(src, reversed(dst)):
            self.assertEqual(len(a.anchors), len(b.anchors))
            for u, v in zip(a.anchors, b.anchors):
                self.assertLess(mirrorPt(P, u.pos, 'x').distanceTo(v.pos), 1e-9)

    def test_only(self):
        for mode in ('list', 'legacy', 'ignore', 'vanished'):
            with self.subTest(mode=mode):
                P, c, t = lock('bend', extras=MASKED)
                other = tube.newTube(P, c, tube.builtinProfile('Triangle'))
                other.name = 'Second profile'
                for kind, p, _ in MASKED:
                    tube.newExtra(P, other, kind).p.update(p)
                sources = []
                for s in (t, other):
                    m, curl, noise = tube.extrasOf(P, s)
                    m.mask = [0.2 + i % 3 * 0.25 for i in range(len(m.mask))]
                    only = [curl.id, 999999] if mode == 'vanished' else [curl.id]
                    m.p.update(only=curl.id if mode == 'legacy' else only, ignore=mode == 'ignore')
                    sources.append(m)
                for m, n in zip(sources, self.mirrored(P, 'x')):
                    mask, curl, noise = tube.extrasOf(P, n)
                    self.assertEqual(curl.kind, 'curl')
                    self.assertEqual(mask.p, dict(m.p, only=[curl.id]))
                    self.assertEqual(mask.mask, m.mask)
                    self.assertIsNot(mask.mask, m.mask)
                    self.assertIsNot(mask.p['only'], m.p['only'])


class Helpers(unittest.TestCase):
    def test_mirror(self):
        keep_zero = {'d0', 'd1', 'd2', 'd3', 'sy'}
        for kind, p in [('twist', dict(deg=0.0)), ('twist', dict(deg=0)),
                        ('noise', dict(NOISE, rot0=0.0, rot1=0, plane=True)),
                        ('curl', dict(CURL, phase=0, spin=0.0, d0=0.0, d1=1, d2=2, d3=3, thick=0.8)),
                        ('mask', dict(only=[3]))]:
            saved = deepcopy(p)
            q = tube.mirroredExtra(kind, p)
            self.assertIsNot(q, p)
            self.assertEqual(p, saved)
            restored = tube.mirroredExtra(kind, q)
            self.assertEqual(restored, saved)
            for k, v in q.items():
                if v == 0 and not isinstance(v, bool):
                    want_sign = -1 if k in keep_zero else 1
                    self.assertEqual(math.copysign(1, v), want_sign, (kind, k, v))
                    if k not in keep_zero:
                        self.assertIs(type(v), type(saved[k]), (kind, k))
            for k, v in restored.items():
                if v == 0 and not isinstance(v, bool):
                    self.assertEqual(math.copysign(1, v), 1, (kind, k, v))

    def test_zero_roundtrip(self):
        p = dict(sy=0.0)
        q = tube.mirroredExtra('noise', p)
        self.assertEqual(q['sy'], 0.0)
        self.assertEqual(math.copysign(1, q['sy']), -1)
        loaded = json.loads(json.dumps(q))
        self.assertEqual(math.copysign(1, loaded['sy']), -1)
        r = tube.mirroredExtra('noise', loaded)
        self.assertEqual(r['sy'], 0.0)
        self.assertEqual(math.copysign(1, r['sy']), 1)

        zeros = dict(d0=0, d1=0, d2=0, d3=0)
        self.assertEqual(tube.curlHand(zeros), 1)
        mq = tube.mirroredExtra('curl', zeros)
        self.assertEqual(tube.curlHand(mq), -1)
        for k in ('d0', 'd1', 'd2', 'd3'):
            self.assertEqual(mq[k], 0.0)
            self.assertEqual(math.copysign(1, mq[k]), -1)
        self.assertEqual(tube.signedLike(mq, 'd0', 1.5), -1.5)
        mr = tube.mirroredExtra('curl', mq)
        self.assertEqual(tube.curlHand(mr), 1)
        for k in ('d0', 'd1', 'd2', 'd3'):
            self.assertEqual(mr[k], 0.0)
            self.assertEqual(math.copysign(1, mr[k]), 1)

    def test_defaults(self):
        for p in ({}, {'deg': None}):
            self.assertEqual(tube.mirroredExtra('twist', p), {'deg': -180})
        self.assertEqual(tube.mirroredExtra('noise', dict(plane=True)), dict(plane=True, sy=-1))
        self.assertEqual(tube.mirroredExtra('curl', dict(d1=None)), dict(d0=-1, d1=-1, d2=-1, d3=-1))

    def test_turns(self):
        for ds, turns, hand in [([], 4, 1), ([0, None, 0, 2], 3, 1), ([0]*4, 0, 1),
                                ([-0.0]*4, 0, -1), ([0, 0, -0.0, 0], 0, -1),
                                ([-2, -1, 0, -1], 4, -1), ([2, None, -1, 1], 3, -1)]:
            p = {'d' + str(i): d for i, d in enumerate(ds)}
            self.assertEqual(tube.curlTurns(NS(p=p)), turns)
            self.assertEqual(tube.curlHand(p), hand)

    def test_signed(self):
        for key, p, v, want in [('d0', dict(d0=2, d1=3), 2.5, 2.5), ('d0', dict(d0=-2, d1=-1), 2.5, -2.5),
                                ('d0', dict(d0=2, d1=-1), 2.5, 2.5), ('d1', dict(d0=2, d1=-1), .5, -.5),
                                ('d0', dict(d0=0, d1=-1), 2, -2), ('d0', dict(d0=0, d1=1), 2, 2),
                                ('d0', dict(d0=None, d1=-1), 2, 2), ('d1', dict(d1=-1), 0, -0.0),
                                ('d0', dict(d0=1), 0, 0),
                                ('sy', dict(sy=.5), .25, .25), ('sy', dict(sy=-.5), .25, -.25),
                                ('sy', dict(sy=0), .25, .25), ('sy', dict(sy=-0.0), .25, -.25),
                                ('sy', {}, .25, .25), ('sy', dict(sy=None), .25, .25),
                                ('sy', dict(sy=-.5), 0, -0.0), ('sy', dict(sy=.5), 0, 0),
                                ('deg', dict(deg=-180), 90, -90), ('deg', dict(deg=180), 90, 90),
                                ('deg', {}, 90, 90), ('deg', dict(deg=None), 90, 90),
                                ('deg', dict(deg=-180), 0, -0.0), ('deg', dict(deg=-0.0), 90, -90),
                                ('deg', dict(deg=0), 90, 90), ('deg', dict(deg=180), 0, 0)]:
            got = tube.signedLike(p, key, v)
            self.assertEqual(got, want, (key, p, v))
            if want == 0:
                self.assertEqual(math.copysign(1, got), math.copysign(1, want), (key, p, v))

        p = dict(sy=-0.5)
        p = {**p, 'sy': tube.signedLike(p, 'sy', 0)}
        self.assertEqual(math.copysign(1, p['sy']), -1)
        p = {**p, 'sy': tube.signedLike(p, 'sy', 0.25)}
        self.assertEqual(p['sy'], -0.25)

        p = dict(sy=0.5)
        p = {**p, 'sy': tube.signedLike(p, 'sy', 0)}
        self.assertEqual(math.copysign(1, p['sy']), 1)
        p = {**p, 'sy': tube.signedLike(p, 'sy', 0.25)}
        self.assertEqual(p['sy'], 0.25)

    def test_sum(self):
        def old(ds):
            return sum((1 if d is None else d) for d in ds)
        for ds in ([1, 1, 1, 1], [2, -1, 0, 0.5], [3, -1, None, 1], [0.5, 0.5, -0.25, 0], [None] * 4, [0, 0, 0, 0]):
            x = NS(p={'d' + str(i): d for i, d in enumerate(ds)})
            self.assertGreaterEqual(old(ds), 0)
            self.assertEqual(tube.curlTurns(x), old(ds))
            self.assertEqual(tube.extraRings(None, [NS(kind='curl', p=x.p)], 12), min(900, round(max(12, old(ds) * 24 + 24))))
        for ds in ([-1, -1, -1, -1], [-2, 1, 0, -0.5], [-3, 1, None, 1]):
            x = NS(p={'d' + str(i): d for i, d in enumerate(ds)})
            flipped = NS(p={'d' + str(i): -(1 if d is None else d) for i, d in enumerate(ds)})
            self.assertEqual(tube.curlTurns(x), abs(old(ds)))
            self.assertEqual(tube.curlTurns(x), tube.curlTurns(flipped))


if __name__ == '__main__':
    unittest.main()
