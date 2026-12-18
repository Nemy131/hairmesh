# SPDX-License-Identifier: GPL-3.0-or-later
"""Apply Symmetry with a strand curve (fork.36), using Blender 5.3's bundled Python."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(1, str(Path(__file__).resolve().parent))

from tube_baseline import lock
from hairmesh.core import curves, symmetry, tube, tubeanchor as TA, tubesub as SUB
from hairmesh.core.convert import mirrorPt

NOISE = dict(rot0=34, rot1=-12, rot2=80, sy=0.7, seed=7)
CURL = dict(follow=True, phase=40, spin=-25)
CASES = {
    'none': [],
    'twist': [('twist', {'deg': 125}, True)],
    'noise': [('noise', NOISE, False)],
    'curl': [('curl', CURL, False)],
    'thin': [('curl', dict(smooth=0.4, shrink=0.5, thin=0.8), False)],
    'all': [('mask', {}, True), ('curl', CURL, False), ('noise', NOISE, False), ('twist', {'deg': 125}, True)],
}
OFFSETS = {2: (0.031, -0.047, 0.012), 3: (-0.02, 0.026, -0.009), 5: (0.015, 0.04, 0.02), 6: (0.0, -0.018, 0.0)}
TOL = 1e-9


def rings(P, t):
    return tube.tubeRings(P, t, P.items[t.src], tube.TUBE_NR)


def edited(P, t, count=6, offsets=OFFSETS, off=False):
    t.p = SUB.placed(SUB.made(P, t, count), offsets)
    if off:
        t.p = SUB.switched(t.p, False)
    t.dirty = True
    return t.p


class Apply(unittest.TestCase):
    def mirrored(self, P, t, axis):
        c = P.items[t.src]
        before = rings(P, t); p0 = deepcopy(t.p)
        s0 = tube.strand(P, t, c); line0 = [p.clone() for p in s0.line]; at0 = {i: p.clone() for i, p in s0.at.items()}
        g = P.groups()[0]
        g.sym = {'on': True, 'axis': axis}
        symmetry.applySymmetry(P, g)
        curves.rebuild_dirty(P)
        n = next(x for x in P.tubes() if x.name == t.name + ' mirror')
        self.assertEqual(t.p, p0)                                   # the original keeps its values
        self.assertIsNot(n.p['sub'], t.p['sub'])
        for a, b in zip(n.p['sub']['a'], t.p['sub']['a']):
            self.assertIsNot(a, b)
        worst = 0.0
        for rows, flip in ((rings(P, t), False), (rings(P, n), True)):
            self.assertEqual(len(rows), len(before))
            for row, got in zip(before, rows):
                for j, v in enumerate(row):
                    d = mirrorPt(P, v, axis).distanceTo(got[len(row) - 1 - j]) if flip else v.distanceTo(got[j])
                    worst = max(worst, d)
                    self.assertLess(d, TOL if flip else 1e-300)
        s1 = tube.strand(P, n, P.items[n.src])                      # the line and the handles the user sees
        self.assertEqual(len(s1.line), len(line0))
        for p, q in zip(line0, s1.line):
            self.assertLess(mirrorPt(P, p, axis).distanceTo(q), TOL)
        self.assertEqual(set(s1.at), set(at0))
        for i, p in at0.items():
            self.assertLess(mirrorPt(P, p, axis).distanceTo(s1.at[i]), TOL)
        return n

    def test_rings(self):
        for axis in 'xyz':
            for name, extras in CASES.items():
                for tilt in (False, True):
                    with self.subTest(axis=axis, case=name, tilt=tilt):
                        P, c, t = lock('bend', extras=extras, rot1=31)
                        if tilt:                                    # fork.32 values beside the strand curve
                            t.p = TA.edited(c, t.p, [c.anchors[1].id], r=40, s=1.4)
                        edited(P, t)
                        self.assertTrue(SUB.moved(t.p))
                        self.mirrored(P, t, axis)

    def test_changes_shape(self):
        # the comparison above means something: without the sign the copy is not the mirror image
        P, c, t = lock('bend', extras=CASES['curl'], rot1=31)
        edited(P, t)
        src = rings(P, t)
        g = P.groups()[0]; g.sym = {'on': True, 'axis': 'x'}
        symmetry.applySymmetry(P, g); curves.rebuild_dirty(P)
        n = next(x for x in P.tubes() if x.name == t.name + ' mirror')
        n.p = {**n.p, 'sub': deepcopy(t.p['sub'])}; n.dirty = True
        got = rings(P, n)
        worst = max(mirrorPt(P, v, 'x').distanceTo(g2[len(row) - 1 - j]) for row, g2 in zip(src, got) for j, v in enumerate(row))
        self.assertGreater(worst, 0.01)

    def test_flat(self):
        for axis in 'xyz':
            with self.subTest(axis=axis):
                P, c, t = lock('bend', extras=CASES['all'])
                for a in c.anchors:
                    setattr(a.pos, axis, getattr(P.S.center, axis))
                c.dirty = True
                curves.rebuild_dirty(P)
                edited(P, t)
                n = self.mirrored(P, t, axis)
                self.assertEqual(n.src, c.id)

    def test_start_normal_on_a_fixed_axis(self):
        # The start normal of these roots is a fixed axis, not the direction out from the model's vertical axis; the
        # mirror that turns that axis needs the sign on n, not on b (without it the copy sits 0.06 to 0.2 away).
        from hairmesh.core.vec3 import V3
        roots = {
            'out along x': [(1, 0, 0), (2, 0, 0)],
            'out along z': [(0, 0, 1), (0, 0, 2)],
            'out, diagonal': [(1, 0, 1), (2, 0, 2)],
            'out, then down': [(1, 0, 0), (2, -0.8, 0)],
            'down beside the axis': [(1, 1, 0), (1, -1, 0)],
            'up on the axis': [(0, 0, 0), (0, 1, 0)],
            'down on the axis': [(0, 1, 0), (0, -1, 0)],
            'from the axis, leaning out': [(0, 1, 0), (0.6, 0, 0.2)],
        }
        for name, pts in roots.items():
            for axis in 'xyz':
                with self.subTest(root=name, axis=axis):
                    P, c, t = lock('two')
                    ctr = P.S.center
                    for a, q in zip(c.anchors, pts):
                        a.pos.copy(V3(ctr.x + q[0], ctr.y + q[1], ctr.z + q[2]))
                    c.dirty = True
                    curves.rebuild_dirty(P)
                    edited(P, t, 4, {2: (0.1, 0.0, 0.0), 3: (0.0, 0.07, 0.02)})
                    s0 = tube.strand(P, t, c); line0 = [p.clone() for p in s0.line]
                    at0 = {i: p.clone() for i, p in s0.at.items()}
                    g = P.groups()[0]
                    g.sym = {'on': True, 'axis': axis}
                    symmetry.applySymmetry(P, g)
                    curves.rebuild_dirty(P)
                    n = next(x for x in P.tubes() if x.name == t.name + ' mirror')
                    s1 = tube.strand(P, n, P.items[n.src])
                    # The centre line and the anchors: the profile's own turn in such a copy is not the strand curve's.
                    self.assertEqual(len(s1.line), len(line0))
                    for p, q in zip(line0, s1.line):
                        self.assertLess(mirrorPt(P, p, axis).distanceTo(q), TOL)
                    self.assertEqual(set(s1.at), set(at0))
                    for i, p in at0.items():
                        self.assertLess(mirrorPt(P, p, axis).distanceTo(s1.at[i]), TOL)

    def test_start_normal_with_more_rings(self):
        # An Extra raises the ring count, and with it the first tangent: the sign follows the frames that are used.
        import tube_baseline
        from hairmesh.core.vec3 import V3
        tube_baseline.SHAPES['flip'] = [(1, 0, 0), (1.0036, 0.001, 0), (1.0036, 1, 0)]
        try:
            P, c, t = lock('flip', extras=(('noise', {'freq': 11, 'amp': 0}, False),))
        finally:
            del tube_baseline.SHAPES['flip']
        ctr = P.S.center
        for a in c.anchors:
            a.pos.add(V3(ctr.x, ctr.y, ctr.z))
        c.dirty = True
        curves.rebuild_dirty(P)
        self.assertGreater(len(tube.editFrames(P, t, c)), tube.TUBE_NR)
        edited(P, t, 4, {2: (0.1, 0.0, 0.0)})
        at0 = {i: p.clone() for i, p in tube.strand(P, t, c).at.items()}
        g = P.groups()[0]
        g.sym = {'on': True, 'axis': 'y'}
        symmetry.applySymmetry(P, g)
        curves.rebuild_dirty(P)
        n = next(x for x in P.tubes() if x.name == t.name + ' mirror')
        s1 = tube.strand(P, n, P.items[n.src])
        for i, p in at0.items():
            self.assertLess(mirrorPt(P, p, 'y').distanceTo(s1.at[i]), TOL)

    def test_large_offsets(self):
        # Offsets above the input limit (a scaled project) keep their sign rule: nothing on the way re-applies that limit.
        import tube_baseline
        from hairmesh.core.vec3 import V3
        for pts, axis in (([(1, 0, 0), (2, 0, 0)], 'y'), ([(0.3, 2.0, 0.1), (0.9, 0.2, 0.4)], 'x')):
            with self.subTest(axis=axis):
                P, c, t = lock('two')
                ctr = P.S.center
                for a, q in zip(c.anchors, pts):
                    a.pos.copy(V3(ctr.x + q[0], ctr.y + q[1], ctr.z + q[2]))
                c.dirty = True
                curves.rebuild_dirty(P)
                t.p = SUB.scaled(SUB.placed(SUB.made(P, t, 2), {1: (600000.0, 300000.0, 0.0)}), 2)
                self.assertEqual(SUB.rows(t.p)[0][2:4], (1200000.0, 600000.0))
                at0 = {i: p.clone() for i, p in tube.strand(P, t, c).at.items()}
                g = P.groups()[0]
                g.sym = {'on': True, 'axis': axis}
                symmetry.applySymmetry(P, g)
                curves.rebuild_dirty(P)
                n = next(x for x in P.tubes() if x.name == t.name + ' mirror')
                s1 = tube.strand(P, n, P.items[n.src])
                for i, p in at0.items():
                    self.assertLess(mirrorPt(P, p, axis).distanceTo(s1.at[i]), 1e-6 * max(1.0, p.length()))

    def test_off_and_unreadable(self):
        P, c, t = lock('bend', extras=CASES['curl'])
        edited(P, t, off=True)
        n = self.mirrored(P, t, 'x')
        self.assertIs(n.p['sub'].get('off'), True)
        self.assertEqual([r[3] for r in SUB.rows(n.p)], [-r[3] for r in SUB.rows(t.p)])
        n.p = SUB.switched(n.p, True); t.p = SUB.switched(t.p, True); n.dirty = t.dirty = True
        for row, got in zip(rings(P, t), rings(P, n)):
            for j, v in enumerate(row):
                self.assertLess(mirrorPt(P, v, 'x').distanceTo(got[len(row) - 1 - j]), TOL)
        P, c, t = lock('bend')
        t.p = {**t.p, 'sub': {'v': 9, 'a': 'later'}}
        g = P.groups()[0]; g.sym = {'on': True, 'axis': 'x'}
        symmetry.applySymmetry(P, g)
        n = next(x for x in P.tubes() if x.name == t.name + ' mirror')
        self.assertEqual(n.p['sub'], t.p['sub'])
        self.assertIsNot(n.p['sub'], t.p['sub'])

    def test_no_sub(self):
        P, c, t = lock('bend', extras=CASES['curl'])
        g = P.groups()[0]; g.sym = {'on': True, 'axis': 'x'}
        symmetry.applySymmetry(P, g)
        n = next(x for x in P.tubes() if x.name == t.name + ' mirror')
        self.assertNotIn('sub', n.p)

    def test_convert(self):
        P, c, t = lock('bend', extras=CASES['curl'])
        edited(P, t)
        n = self.mirrored(P, t, 'x')
        src, _ = tube.convertTube(P, t)
        dst, _ = tube.convertTube(P, n)
        self.assertTrue(src)
        self.assertEqual(len(src), len(dst))
        for a, b in zip(src, reversed(dst)):
            self.assertEqual(len(a.anchors), len(b.anchors))
            for u, v in zip(a.anchors, b.anchors):
                self.assertLess(mirrorPt(P, u.pos, 'x').distanceTo(v.pos), TOL)


if __name__ == '__main__':
    unittest.main(verbosity=1)
