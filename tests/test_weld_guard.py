# SPDX-License-Identifier: GPL-3.0-or-later
"""fork.42: Convert's weld guard (core/convert.py _WeldGuard): a lock pinched into edges of 3+ faces, or welded away, is
built again with smaller tolerances; every other mesh stays exactly the original's.

Run without bpy using Blender's bundled Python:
    python -X utf8 tests/test_weld_guard.py

SOUND holds hashes of the meshes made before fork.42. HM_ORIG_CONVERT = the convert.py of before (git show
<commit>:hairmesh/core/convert.py > file) also compares with it bit by bit; HM_WRITE_BASELINE = 1 prints its hashes.
"""
from collections import Counter
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from hairmesh.core import convert as CV, curves, edit, groups, patches as PT, rows, scene, surfaces, tube, walls
from hairmesh.core.vec3 import V3

CONV = {'step': 1.0, 'dev': 0.3, 'straighten': 1.0, 'loopOrient': 1.0, 'tipMode': 'point', 'relax': 0.0,
        'mergeTrunks': True, 'mergeDist': None, 'proxy': True}
BEND = [(0, 80, 5), (3, 80, 5), (3.6, 79, 5), (3, 78, 5), (0, 78, 5), (-6, 77, 5)]

SOUND = {
    'circle': '707765c62a35ca13',
    'quad': '2edaece1a28de4b9',
    'half circle': '7c68d4ad61ec6ada',
    'diamond, gradual tip': '531e2338c5019cd4',
    'triangle on the bend': '71007c30bc855138',
    'two locks': '31a61e34f98b1d70',
    'two locks, no merge': '31a61e34f98b1d70',
    'symmetry': 'd9ba3f60e1e356d4',
    'three walls on a curve': 'c5db964be8a26cc4',
    'five walls on a curve, a lock beside': '5a2ce3b1984b1fdf',
}


def line(x=0.0, bow=0.0, length=20, z=5.0):
    return [(x + bow * math.sin(math.pi * k / 4), 80 - length * k / 4, z) for k in range(5)]


def strands(*locks, **conv):
    """(P, group) with one converted Profile strand per (profile, radius or three, points)"""
    P = edit.new_project()
    g = edit.addItem(P, 'group', None)
    g.conv = {**CONV, **conv}
    ts = []
    for prof, r, pts in locks:
        c = edit.makeCurve(P, g.id)
        c.anchors = [edit.newAnchor(P, V3(*q)) for q in pts]
        c.dirty = True
        curves.rebuild_dirty(P)
        t = tube.newTube(P, c, tube.builtinProfile(prof))
        r = r if isinstance(r, tuple) else (r, r, r)
        t.p.update(r0=r[0], r1=r[1], r2=r[2])
        ts.append(t)
    for t in ts:
        tube.convertTube(P, t)
    curves.rebuild_dirty(P)
    scene.settle(P)
    return P, g


def fan(n, near=0.0):
    """n walls on one curve (an edge of n faces from the start), and a curve of one more lock `near` it"""
    P = edit.new_project()
    g = edit.addItem(P, 'group', None)
    g.conv = dict(CONV)

    def curve(x, z):
        c = edit.makeCurve(P, g.id)
        c.anchors = [edit.newAnchor(P, V3(x, 80 - 2 * k, z)) for k in range(4)]
        c.dirty = True
        return c
    mid = curve(0, 5)
    for i in range(n):
        a = 2 * math.pi * i / n
        walls.makeSurface(P, mid, curve(3 * math.cos(a), 5 + 3 * math.sin(a))).p['segs'] = 2
    if near:
        walls.makeSurface(P, curve(6, 5), curve(9, 5))
    curves.rebuild_dirty(P)
    scene.settle(P)
    return P, g


def tables(P):
    curves.rebuild_dirty(P)
    return rows.buildRowTables(P).T


def uses(d):
    return Counter(tuple(sorted((f[k - 1], v))) for f in d.faces for k, v in enumerate(f))


def pinched(d):
    return sum(n > 2 for n in uses(d).values())


def digest(d):
    text = '\n'.join(','.join(f'{v + 0.0:.6f}' for v in p.toArray()) for p in d.pos) + json.dumps(d.faces)
    return hashlib.sha256(text.replace('-0.000000', '0.000000').encode('ascii')).hexdigest()[:16]


def original():
    path = os.environ.get('HM_ORIG_CONVERT')
    if not path:
        return None
    name = 'hairmesh.core._convert_before'
    if name not in sys.modules:
        spec = importlib.util.spec_from_file_location(name, path)
        sys.modules[name] = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(sys.modules[name])
    return sys.modules[name]


def sound_shapes():
    two = [('Circle', 1.0, line()), ('Quad', 1.0, line(1.2, 1.0))]
    sym = strands(('Circle', 0.8, line(1.0)))
    groups.setSym(sym[0], sym[1], on=True, axis='x')
    return {
        'circle': strands(('Circle', 1.0, line(bow=2))),
        'quad': strands(('Quad', 0.5, line(bow=5))),
        'half circle': strands(('Half circle', 0.6, line())),
        'diamond, gradual tip': strands(('Diamond', 0.7, line(bow=2)), tipMode='gradual'),
        'triangle on the bend': strands(('Triangle', 0.4, BEND)),
        'two locks': strands(*two),
        'two locks, no merge': strands(*two, mergeTrunks=False),
        'symmetry': sym,
        'three walls on a curve': fan(3),
        'five walls on a curve, a lock beside': fan(5, near=1),
    }


class WeldGuard(unittest.TestCase):
    def mesh(self, made, **kw):
        P, g = made
        out, = CV.convert_groups(P, tables(P), gids=[g.id], **kw)
        return out.data

    def whole(self, d, open_edges=None):
        self.assertTrue(d.faces)
        self.assertEqual(pinched(d), 0)
        self.assertLessEqual(max(map(len, d.faces)), 4)
        self.assertTrue(all(len(set(f)) == len(f) for f in d.faces))
        if open_edges is not None:
            self.assertEqual(sum(n == 1 for n in uses(d).values()), open_edges)

    def at_root(self, d, y=80.0):
        for e, n in uses(d).items():
            if n == 1:
                for v in e:
                    self.assertAlmostEqual(d.pos[v].y, y, places=6)

    def unguarded(self, made):
        """the mesh of the first build alone: what Convert gave before"""
        with patch.object(CV._WeldGuard, 'faults', lambda self, d, src: set()):
            return self.mesh(made)

    def test_thin_strand(self):
        made = strands(('Circle', 0.07, line()))
        self.assertGreater(pinched(self.unguarded(made)), 0)
        d = self.mesh(made)
        self.whole(d, 8)
        self.at_root(d)

    def test_tight_bend(self):
        made = strands(('Circle', 2.0, BEND))
        self.assertGreater(pinched(self.unguarded(made)), 0)
        d = self.mesh(made)
        self.whole(d, 8)
        root = V3(*BEND[0])
        self.assertLess(max(d.pos[v].distanceTo(root) for e, n in uses(d).items() if n == 1 for v in e), 2.1)

    def test_vanishing_strand(self):
        for r in (0.03, 0.05):
            made = strands(('Quad', r, line()))
            self.assertFalse(self.unguarded(made).faces)
            d = self.mesh(made)
            self.whole(d)
            self.assertGreaterEqual(len(d.faces), 80)               # 20 rows of 4

    def test_strand_cut_short(self):
        # The thin part of a strand welded away: not all of its faces, but half its length.
        for prof in ('Quad', 'Diamond'):
            for r in ((0.04, 0.04, 0.1), (0.04, 0.04, 0.3)):
                with self.subTest(prof, r=r):
                    made = strands((prof, r, line()))
                    ys = [p.y for p in self.unguarded(made).pos]
                    self.assertTrue(ys)
                    self.assertLess(max(ys) - min(ys), 12)
                    d = self.mesh(made)
                    self.whole(d)
                    self.assertGreaterEqual(len(d.faces), 80)
                    ys = [p.y for p in d.pos]
                    self.assertAlmostEqual(min(ys), 60, places=4)
                    self.assertAlmostEqual(max(ys), 80, places=4)

    def test_strand_left_as_a_strip(self):
        # Two sides of the tube welded together: a face or none per row, open along both edges.
        made = strands(('Circle', 1.0, line(0, 1.0)), ('Quad', 0.04, line(20)), mergeTrunks=False)
        before = self.unguarded(made)
        self.assertEqual(pinched(before), 0)
        self.assertLess(sum(before.pos[f[0]].x > 15 for f in before.faces), 40)
        d = self.mesh(made)
        self.whole(d)
        self.assertGreaterEqual(sum(d.pos[f[0]].x > 15 for f in d.faces), 80)
        self.assertEqual([f for f in d.faces if d.pos[f[0]].x < 15], [f for f in before.faces if before.pos[f[0]].x < 15])

    def test_welded_rows_are_no_loss(self):
        # Most faces of the lock gone, but others stand where they were: nothing is missing.
        P, _g = strands(('Circle', 1.0, line()))
        grid = CV.lockGrid(P, list(P.surfaces()), tables(P))
        part = surfaces.mergeWeld([grid], 0.04)
        guard = CV._WeldGuard([([grid], 0.04)], [[]], {}, 1.0)
        n = len(part.faces)
        self.assertFalse(guard.short(0, part, n // 4))
        half = CV.M.MeshData(pos=part.pos, faces=[f for f in part.faces if part.pos[f[0]].y > 70])
        self.assertTrue(guard.short(0, half, len(half.faces)))
        self.assertFalse(guard.short(0, half, n))
        self.assertTrue(guard.short(0, part, 0))
        third = CV.M.MeshData(pos=part.pos, faces=part.faces[::3])
        with patch.object(guard, 'gone', lambda l, d: {}):
            self.assertFalse(guard.short(0, third, len(third.faces)))
            self.assertTrue(guard.cut(0, third))                    # (its own welds must leave half of the faces)

    def test_far_from(self):
        quad = [V3(0, 0, 0), V3(9, 0, 0), V3(9, 9, 0), V3(0, 9, 0)]
        d = CV.M.MeshData(pos=quad, faces=[[0, 1, 2, 3]])
        pts = [V3(4, 4, 0.9), V3(4, 4, 1.1), V3(-0.9, 5, 0), V3(-0.8, -0.8, 0), V3(math.nan, 0, 0), V3(1e300, 0, 0), V3(8, 1, -0.5)]
        self.assertEqual(CV._farFrom(pts, d, 1.0), [1, 3, 5])
        self.assertEqual(CV._farFrom(pts, d, 0.01), [0, 1, 2, 3, 5, 6])     # (a face over many cells)
        self.assertEqual(CV._farFrom(pts[:2], CV.M.MeshData(pos=[], faces=[]), 1.0), [0, 1])
        self.assertEqual(CV._farFrom([], d, 1.0), [])
        d.pos += [V3(math.nan, 0, 0), V3(1e300, 0, 0), V3(math.inf, 0, 0)]
        d.faces += [[0, 1, 4], [0, 1, 5], [0, 1, 6], [0, 0, 1]]
        self.assertEqual(CV._farFrom(pts[:4], d, 1.0), [1, 3])

    def test_locks_that_meet_hold_no_other_back(self):
        # Vanishing strands so close that they meet in edges of 3+ faces once they are back, and one far from them.
        made = strands(*[('Quad', 0.04, line(0.02 * k, 1.0)) for k in range(3)], ('Quad', 0.04, line(20)), mergeTrunks=False)
        self.assertFalse(self.unguarded(made).faces)
        d = self.mesh(made)
        self.assertGreaterEqual(sum(d.pos[f[0]].x > 15 for f in d.faces), 80)
        self.assertGreaterEqual(sum(d.pos[f[0]].x < 15 for f in d.faces), 200)

    def test_symmetry(self):
        made = strands(('Circle', 0.07, line(3.0)))
        groups.setSym(*made, on=True, axis='x')
        self.assertGreater(pinched(self.unguarded(made)), 0)
        d = self.mesh(made)
        self.whole(d, 16)
        self.at_root(d)
        cx = made[0].S.center.x
        left = Counter((round(2 * cx - p.x, 6), round(p.y, 6), round(p.z, 6)) for p in d.pos if p.x < cx)
        self.assertEqual(left, Counter(tuple(round(v, 6) for v in p.toArray()) for p in d.pos if p.x > cx))

    def test_other_locks_stay(self):
        # A sound strand, a pinched one and a vanishing one apart from each other: the sound one comes out as it did.
        made = strands(('Triangle', 1.0, BEND), ('Circle', 1.0, line(-20, 1.0)), ('Quad', 0.04, line(20)))
        before = self.unguarded(made)
        self.assertGreater(pinched(before), 0)
        self.assertFalse(any(p.x > 15 for p in before.pos))
        d = self.mesh(made)
        self.whole(d)
        self.assertTrue(any(p.x > 15 for p in d.pos))

        def sound(m):
            return [[m.pos[v].toArray() for v in f] for f in m.faces if m.pos[f[0]].x < -15]
        self.assertGreater(len(sound(d)), 100)
        self.assertEqual(sound(d), sound(before))

    def test_no_merge_trunks(self):
        made = strands(('Circle', 0.07, line()), ('Circle', 1.0, line(-20, 1.0)), mergeTrunks=False)
        self.assertGreater(pinched(self.unguarded(made)), 0)
        self.whole(self.mesh(made), 16)

    def test_pinched_by_the_trunk_weld(self):
        # The weld of mergeTrunks reaches further than each lock's own, which leaves this one whole.
        made = strands(('Triangle', 1.0, BEND), ('Circle', 1.0, line(-20, 1.0)))
        P, _g = made
        T = tables(P)
        for w in CV.lockGroups(P, list(P.surfaces())):
            self.assertEqual(pinched(surfaces.mergeWeld([CV.lockGrid(P, w, T)], 0.04)), 0)
        self.assertGreater(pinched(self.unguarded(made)), 0)
        self.whole(self.mesh(made), 8)

    def test_trunk_shared_by_locks_is_no_defect(self):
        # Two sound strands on one trunk: the faces that meet there are not a lock's own, nothing is built again.
        guard = CV._WeldGuard([([], 0.04), ([], 0.04)], [[], []], {}, 1.0)
        faces = [[0, 1, 2], [1, 0, 3], [0, 1, 4], [1, 0, 5]]
        d = CV.M.MeshData(pos=[V3(0, 0, 0), V3(1, 0, 0), V3(0, 1, 0), V3(0, -1, 0), V3(0, 0, 1), V3(0, 0, -1)], faces=faces)
        guard.parts = [CV.M.MeshData(pos=d.pos, faces=f) for f in (faces[:2], faces[2:])]
        self.assertEqual(guard.faults(d, [0, 0, 1, 1]), set())
        self.assertEqual(guard.score(d, [0, 0, 1, 1])[0][1], 1)
        self.assertEqual(CV._pinches(faces, [0, 0, 0, 1]), (1, {0: 1}))
        self.assertEqual(CV._pinches(faces, [0, 0, -1, -1]), (1, {0: 1}))
        self.assertEqual(CV._pinches(faces, [0, 0, 1, -1]), (1, {}))
        self.assertEqual(CV._pinches(faces[:2], [0, 0]), (0, {}))

    def test_only_what_a_lock_does_to_itself(self):
        # Three faces of one lock on an edge: a reason to build again only when its own welds put them there.
        P, _g = strands(('Circle', 1.0, line()))
        T = tables(P)
        grid = CV.lockGrid(P, list(P.surfaces()), T)
        part = surfaces.mergeWeld([grid], 0.04)
        fin = [*part.faces, [part.faces[0][1], part.faces[0][2], len(part.pos) - 3]]
        for own, expect in ((part.faces, set()), (fin, {0})):
            guard = CV._WeldGuard([([grid], 0.04)], [[]], T, 1.0)
            guard.parts = [CV.M.MeshData(pos=part.pos, faces=own)]
            d = CV.M.MeshData(pos=part.pos, faces=fin)
            self.assertEqual(guard.faults(d, [0] * len(fin)), expect)
            self.assertFalse(guard.score(d, [0] * len(fin))[1])     # (nothing gone)

    def test_weld_apart_is_merge_weld(self):
        # With no lock guarded it is mergeWeld to the bit; a guarded part keeps every vertex.
        P, g = strands(('Circle', 0.1, line()), ('Quad', 0.6, line(0.3, 1.0)))
        T = tables(P)
        parts = [CV.lockGrid(P, w, T) for w in CV.lockGroups(P, list(P.surfaces()))]
        near = V3(0, 60, 5)
        for alone in (None, lambda p: p.distanceTo(near) < 2):
            a, b, c = (surfaces.WeldInfo(alone) for _ in range(3))
            x = surfaces.mergeWeld(parts, 0.1, a)
            y = CV._weldApart(parts, 0.1, b, ())
            self.assertEqual(x.faces, y.faces)
            self.assertEqual([p.toArray() for p in x.pos], [p.toArray() for p in y.pos])
            self.assertEqual((a.vmap, a.vsrc, a.fsrc), (b.vmap, b.vsrc, b.fsrc))
            CV._weldApart(parts, 0.1, c, {0})
            self.assertEqual(len(set(c.vmap[0].values())), len(c.vmap[0]))
            self.assertLess(len(set(a.vmap[0].values())), len(a.vmap[0]))

    def test_walls_of_three_faces_are_no_defect(self):
        for made in (fan(3), fan(5, near=1)):
            with patch.object(CV, '_weldLocks', wraps=CV._weldLocks) as weld, \
                    patch.object(CV._WeldGuard, 'walls', side_effect=AssertionError('no need to weld the walls again')):
                d = self.mesh(made)
            self.assertEqual(weld.call_count, 1)
            self.assertGreater(pinched(d), 0)

    def test_pinch_beside_such_walls(self):
        # The three walls keep their edges of three faces; the thin strand of the same group is mended.
        P, g = fan(3)
        g.conv['mergeTrunks'] = False
        d0 = self.mesh((P, g))
        c = edit.makeCurve(P, g.id)
        c.anchors = [edit.newAnchor(P, V3(*q)) for q in line(20)]
        c.dirty = True
        curves.rebuild_dirty(P)
        t = tube.newTube(P, c, tube.builtinProfile('Circle'))
        t.p.update(r0=0.07, r1=0.07, r2=0.07)
        tube.convertTube(P, t)
        curves.rebuild_dirty(P)
        scene.settle(P)
        self.assertGreater(pinched(self.unguarded((P, g))), pinched(d0))
        d = self.mesh((P, g))
        self.assertEqual(pinched(d), pinched(d0))
        self.assertTrue(all(d.pos[a].x < 10 for (a, _b), n in uses(d).items() if n > 2))

    def test_better_result_only(self):
        # Guarding that does not help leaves the first mesh, its borders and its numbers.
        P, g = strands(('Circle', 0.07, line()))
        T = tables(P)
        S = list(P.surfaces())
        real = CV._weldLocks
        first = []

        def useless(P, locks, T, CP, dbg, want, wg, guard):
            r = real(P, locks, T, CP, dbg, want, wg, ())
            first.append((r, dict(dbg)))
            return r
        dbg = {}
        borders = []
        with patch.object(CV, '_weldLocks', side_effect=useless):
            d = CV.buildGroupMesh(P, S, T, dbg, borders)
        self.assertGreater(len(first), 1)
        (out, paths, _src), info = first[0]
        self.assertIs(d, out)
        self.assertEqual(borders, paths)
        self.assertEqual(dbg, info)

    def test_score(self):
        # Walls that are gone and what a lock has of its own (pinches, holes, 5+ sides) count; where locks meet, last.
        P, _g = strands(('Circle', 1.0, line()), ('Quad', 1.0, line(10)))
        T = tables(P)
        grids = [CV.lockGrid(P, w, T) for w in CV.lockGroups(P, list(P.surfaces()))]
        guard = CV._WeldGuard([([g], 0.04) for g in grids], [[], []], T, 1.0)
        a, b = (surfaces.mergeWeld([g], 0.04) for g in grids)
        both = surfaces.concatMeshes([a, b])
        src = [0] * len(a.faces) + [1] * len(b.faces)

        def score(faces, of):
            (own, n, *_), gone = guard.score(CV.M.MeshData(pos=both.pos, faces=faces), of)
            return own, n, len(gone)
        F = both.faces
        k = len(a.faces) // 2
        e = F[k][:2]
        good = score(F, src)
        self.assertEqual(good, (0, 0, 0))
        pinch = score(F + [[*e, len(a.pos)]], src + [0])            # (the fin itself has two open edges)
        meet = score(F + [[*e, len(a.pos)]], src + [1])
        hole = score(F[:k] + F[k + 1:], src[:k] + src[k + 1:])
        lost = score(a.faces, src[:len(a.faces)])
        self.assertEqual((pinch, meet, hole[0] - hole[2], hole[1]), ((3, 1, 0), (2, 1, 0), 4, 0))
        self.assertEqual(lost, (len(b.faces), 0, len(b.faces)))
        both.pos.append(both.pos[F[k][0]].clone().lerp(both.pos[F[k][-1]], 0.5))
        ngon = score(F[:k] + [[*F[k], len(both.pos) - 1]] + F[k + 1:], src)
        self.assertEqual(ngon, (1 + 1 + 2, 0, 0))                   # (its two new edges and the neighbour's old one are open)

    def test_fewer_meeting_edges_are_no_reason(self):
        # A build with fewer edges of 3+ faces where locks meet, but more holes, is not the better one; nor is one without
        # some wall, whatever its score (Wolfcut's Sideburns_03; its hash is in test_live_trunk_weld.py).
        P, _g = strands(('Circle', 0.07, line()), ('Circle', 1.0, line(20)), mergeTrunks=False)
        T = tables(P)
        S = list(P.surfaces())
        def build(score=None, cut=False):
            made = []
            real = CV._weldLocks

            def weld(P, locks, T, CP, dbg, want, wg, guard):
                out, paths, src = real(P, locks, T, CP, dbg, want, wg, guard)
                if guard and cut:
                    keep = [i for i, f in enumerate(out.faces) if out.pos[f[0]].x < 15 or out.pos[f[0]].y < 78]
                    out = CV.M.MeshData(pos=out.pos, faces=[out.faces[i] for i in keep])
                    src = [src[i] for i in keep]
                made.append(out)
                return out, paths, src
            scores = iter(score or ())
            rank = CV._WeldGuard.score
            with patch.object(CV, '_weldLocks', side_effect=weld), \
                    patch.object(CV._WeldGuard, 'score', lambda self, d, src: next(scores) if score else rank(self, d, src)):
                d = CV.buildGroupMesh(P, S, T)
            return next(i for i, m in enumerate(made) if m is d)
        no = {}
        self.assertEqual(build([((5, 60, 3, 0), {1: 1}), ((4, 90, 8, 1), no)]), 1)   # (a wall is back)
        self.assertEqual(build([((5, 60, 3, 0), no), ((4, 60, 3, 0), no)]), 1)
        for worse in ((4, 61, 3, 0), (4, 50, 4, 0), (4, 50, 3, 1)):  # (none is: no kind of defect may grow)
            self.assertEqual(build([((5, 60, 3, 0), no), (worse, no)]), 0, worse)
        self.assertEqual(build([((5, 60), no), ((5, 59), no)]), 1)
        self.assertEqual(build([((5, 60), no), ((8, 50), no)]), 0)
        self.assertEqual(build([((5, 60), no), ((5, 60), no)]), 0)
        self.assertEqual(build([((50, 60), no), ((9, 0), {1: 1})]), 0)  # (a wall is gone)
        self.assertEqual(build([((50, 60), {1: 1, 2: 1, 3: 1}), ((9, 0), {3: 1, 4: 1})]), 1)    # (but twice as many are back)
        self.assertEqual(build([((50, 60), {1: 1, 2: 1}), ((9, 0), {2: 1, 3: 1})]), 0)
        self.assertEqual(build([((50, 60), {1: 0.1, 2: 0.1}), ((9, 0), {3: 1})]), 0)            # (small ones)
        self.assertEqual(build(), 1)
        self.assertEqual(build(cut=True), 0)                        # (and so with a real score: rows of the other lock)

    def test_no_new_ngon_beside_a_guarded_lock(self):
        # A reach of the guarded lock that puts a 5th vertex into a face of its neighbour is halved as well.
        d = CV.M.MeshData(pos=[V3(i, i * i, 0) for i in range(9)], faces=[[0, 1, 2, 3], [4, 5, 6, 7]])
        guard = CV._WeldGuard([([], 0.04)] * 2, [[], []], {}, 1.0)
        reaches = []

        def sew(d, h, dbg=None, borders=None, src=None, guard=(), reach=1):
            reaches.append(reach)
            return d if reach < 0.5 else CV.M.MeshData(pos=d.pos, faces=[d.faces[0], [4, 5, 6, 7, 8]])
        with patch.object(CV, 'sewAnchorSeams', side_effect=sew):
            out = guard.sew(d, 1.0, {}, None, [0, 1], {0})
        self.assertEqual(out.faces, d.faces)
        self.assertEqual(reaches, [1, 0, 0.5, 0.25])

    def test_borders_follow_the_second_build(self):
        P, g = strands(('Quad', 0.04, line()), ('Triangle', 1.0, BEND))
        T = tables(P)
        S = list(P.surfaces())
        borders = []
        dbg = {}
        d = CV.buildGroupMesh(P, S, T, dbg, borders)
        self.whole(d)
        self.assertEqual(d.faces, CV.buildGroupMesh(P, S, T).faces)
        self.assertEqual(len(borders), 7)                           # each edge of the strands once
        for cid, path in borders:
            self.assertEqual([p.toArray() for p, _v in path], [p.toArray() for p in T[cid].rows])
            on = [d.pos[v].distanceTo(p) for p, v in path if v is not None]
            self.assertGreaterEqual(len(on), len(path) - 1)
            self.assertLess(max(on), 0.04)
        self.assertIn('sew', dbg)
        self.assertIn('gapWelds', dbg['mergeWhy'])

    def channel(self, width, depth, strand=False):
        """an open lock of three walls (a channel) with a patch on its first curve"""
        P = edit.new_project()
        g = edit.addItem(P, 'group', None)
        g.conv = dict(CONV)

        def at(x, y, z):
            return edit.newAnchor(P, V3(x, y, z))

        def curve(*anchors):
            c = edit.makeCurve(P, g.id)
            c.anchors = list(anchors)
            c.dirty = True
            return c
        cs = [curve(*(at(x, y, z) for y in (80, 76, 72)))
              for x, z in ((0, 5), (-width, 5), (-width, 5 + depth), (0, 5 + depth))]
        for a, b in zip(cs, cs[1:]):
            walls.makeSurface(P, a, b)
        a, b = cs[0].anchors[0], cs[0].anchors[-1]
        c, d = at(4, 72, 5), at(4, 80, 5)
        sides = [cs[0], curve(b, c), curve(c, d), curve(d, a)]
        curves.rebuild_dirty(P)
        pt, err = PT.makePatch(P, sides, rows=6, cols=3)
        self.assertIsNone(err)
        if strand:
            k = curve(*(at(*q) for q in line(-20)))
            curves.rebuild_dirty(P)
            t = tube.newTube(P, k, tube.builtinProfile('Quad'))
            t.p.update(r0=0.04, r1=0.04, r2=0.04)
            tube.convertTube(P, t)
            curves.rebuild_dirty(P)
        scene.settle(P)
        dbg = {}
        d = self.mesh((P, g), dbg_per_mesh=dbg)
        info, = dbg.values()
        return (P, g), d, info['patchJoin']['sides'][pt.id][0], info['patchJoin']['matched'][pt.id]

    def test_patch_on_a_mended_lock(self):
        made, d, side, matched = self.channel(0.05, 0.07)
        self.assertGreater(pinched(self.unguarded(made)), 0)
        self.whole(d)
        self.assertEqual((side, matched), ([9, 9], [0]))
        self.assertEqual(self.channel(1.0, 1.0)[2:], (side, matched))   # as on a sound channel

    def test_patch_beside_a_mended_lock(self):
        _made, plain, side, matched = self.channel(1.0, 1.0)
        made, d, side2, matched2 = self.channel(1.0, 1.0, strand=True)
        self.assertFalse(any(p.x < -10 for p in self.unguarded(made).pos))
        self.assertTrue(any(p.x < -10 for p in d.pos))
        self.whole(d)
        self.assertEqual((side2, matched2), (side, matched))
        near = [[d.pos[v].toArray() for v in f] for f in d.faces if d.pos[f[0]].x > -10]
        self.assertEqual(near, [[plain.pos[v].toArray() for v in f] for f in plain.faces])

    def test_sound_meshes_unchanged(self):
        before = original()
        for name, made in sound_shapes().items():
            with self.subTest(name):
                P, g = made
                T = tables(P)
                d = self.mesh(made)
                if before is not None:
                    old, = before.convert_groups(P, T, gids=[g.id])
                    self.assertEqual(d.faces, old.data.faces)
                    self.assertEqual([p.toArray() for p in d.pos], [p.toArray() for p in old.data.pos])
                    for ask in (False, True):
                        res = []
                        for mod in (before, CV):
                            b = [] if ask else None
                            dbg = {}
                            m = mod.buildGroupMesh(P, list(P.surfaces()), T, dbg, b)
                            res.append((m.faces, [p.toArray() for p in m.pos], dbg,
                                        [(c, [(p.toArray(), v) for p, v in path]) for c, path in b or ()]))
                        self.assertEqual(res[0], res[1])
                    if os.environ.get('HM_WRITE_BASELINE') == '1':
                        print(f'    {name!r}: {digest(old.data)!r},')
                        continue
                self.assertEqual(digest(d), SOUND.get(name))


if __name__ == '__main__':
    unittest.main(verbosity=2)
