# SPDX-License-Identifier: GPL-3.0-or-later
"""Strand presets (fork.45, core/strand_presets.py): capture, build, apply and validation, without bpy."""
import copy
import json
import math
from pathlib import Path
import sys
import unittest

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(1, str(Path(__file__).resolve().parent))

import test_strand_stroke as ST
from hairmesh.core import curves, edit, hairmesh_io, strand_presets as SP, symmetry, tube, tubeanchor as TA, tubesub as SUB
from hairmesh.core.density import MASK_N
from hairmesh.core.vec3 import V3

BEND = [(0.2, 2.0, 0.0), (0.7, 1.8, 0.3), (1.1, 1.1, 0.2), (0.8, 0.5, -0.1), (1.0, -0.2, 0.3)]
CURL = dict(follow=True, phase=40, spin=-25, smooth=0.4, shrink=0.5, thin=0.8)
NOISE = dict(rot0=34, rot1=-12, rot2=80, sy=0.7, seed=7)
ALL = [('mask', {}), ('curl', CURL), ('noise', NOISE), ('thick', {}), ('twist', {'deg': 125})]
SECTIONS = [tube.builtinProfile('Diamond'), [[-0.5, 0], [0.2, -0.8], [0.6, 0.1], [0, 0.5]], tube.builtinProfile('Quad')]


def line(P, g, pts=BEND, k=1):
    c = edit.makeCurve(P, g.id)
    c.anchors = [edit.newAnchor(P, V3(*(x * k for x in q))) for q in pts]
    curves.rebuild_dirty(P)
    return c


def empty():
    P = edit.new_project()
    P.S.center = V3()
    return P, edit.addItem(P, 'group', None)


def extra(P, t, kind, p):
    x = tube.newExtra(P, t, kind)
    x.p = {**x.p, **p}
    if x.mask:
        lo = -1 if tube.SIGNED(kind) else 0
        x.mask = [max(lo, ((i * 7) % 11 - 5) / 10) for i in range(MASK_N)]
    return x


def strand(extras=(), at_anchors=False, profs=None, **p):
    P, g = empty()
    c = line(P, g)
    t = tube.newTube(P, c, tube.builtinProfile('Trapezoid'))
    if profs:
        t.profs = copy.deepcopy(profs); t.profile = t.profs[0]
    t.p = {**t.p, 'r0': 0.2, 'r1': 0.12, 'r2': 0.07, 'rot0': 20, 'rot1': -35, 'rot2': 80, **p}
    if at_anchors:
        t.p = TA.edited(c, t.p, [c.anchors[1].id], s=1.7, r=40)
        t.p = TA.edited(c, t.p, [c.anchors[3].id], s=0.6, f=0.3)
    return P, g, c, t, [extra(P, t, kind, xp) for kind, xp in extras]


def rings(P, t, n=tube.TUBE_NR):
    return tube.tubeRings(P, t, P.items[t.src], n)


class Case(unittest.TestCase):
    def same(self, a, b, places=9):
        """two presets alike to `places` (a float of one may come back an ulp away)"""
        if isinstance(a, dict):
            self.assertEqual(set(a), set(b))
            for k in a:
                self.same(a[k], b[k])
        elif isinstance(a, (list, tuple)):
            self.assertEqual(len(a), len(b))
            for x, y in zip(a, b):
                self.same(x, y)
        elif type(a) in (int, float):
            self.assertAlmostEqual(a, b, places)
        else:
            self.assertEqual(a, b)

    def near(self, A, B, tol=1e-9, k=1.0):
        self.assertEqual([len(r) for r in A], [len(r) for r in B])
        self.assertLess(max(p.clone().multiplyScalar(k).distanceTo(q) for a, b in zip(A, B) for p, q in zip(a, b)), tol)


class RoundTrip(Case):
    CASES = {
        'plain': {}, 'bend 0': {'bend': 0}, 'step': {'step': 0.15}, 'open tip': {'collapse': False}, 'tip': {'tipLen': 0.7},
        'sections': {'profs': SECTIONS}, 'extras': {'extras': ALL}, 'values': {'at_anchors': True},
        'all': {'profs': SECTIONS, 'extras': ALL, 'at_anchors': True, 'step': 0.2, 'tipLen': 0.5},
    }

    def test_same_strand_again(self):
        for name, kw in self.CASES.items():
            with self.subTest(name):
                P, g, c, t, _x = strand(**kw)
                q = SP.capture(P, t, 'Mine')
                self.assertEqual(SP.validate(json.loads(json.dumps(q))), q)
                other = line(P, g)
                n = SP.build(P, other, q, SP.halfWidth(P, t))
                self.near(rings(P, t), rings(P, n))
                self.same(SP.capture(P, n, 'Mine'), q)
                m = SP.build(P, line(P, g), q, 3.0)
                self.same(SP.capture(P, m, 'Mine'), q)

    def test_scale(self):
        for name, kw in self.CASES.items():
            with self.subTest(name):
                P, _g, _c, t, _x = strand(**kw)
                q = SP.capture(P, t, 'Mine')
                got = []
                for k in (1, 2):
                    Q, h = empty()
                    got.append(rings(Q, SP.build(Q, line(Q, h, k=k), q, 0.1 * k)))
                self.near(*got, k=2)

    def test_lengths_are_shares(self):
        P, _g, _c, t, _x = strand(extras=ALL, r0=0.1, r1=0.2, r2=0.1, rRef=0.4, step=0.5)
        t.p['future'] = 0.7                                         # a number of a later version stays as it is
        amp = _x[2].p['amp']
        q = SP.capture(P, t, 'Mine')
        self.assertEqual((q['p']['r1'], q['p']['rRef'], q['p']['step'], q['p']['future']), (1.0, 2.0, 2.5, 0.7))
        self.assertAlmostEqual(q['x'][2]['p']['amp'], amp * 5); self.assertEqual(q['x'][2]['p']['freq'], 3)
        self.assertEqual(q['x'][1]['p']['d0'], 1.5)
        self.assertAlmostEqual(q['x'][1]['p']['r2'], _x[1].p['r2'] * 5)

    def test_width_with_values_elsewhere(self):
        """values at the anchors land on other anchors: still 2R wide"""
        P, _g, _c, t, _x = strand(at_anchors=True)
        q = SP.capture(P, t, 'Mine')
        self.assertEqual(len(SP.fractions(q)), 5)
        for pts in (BEND[:2], BEND[1:], [(0, 0, 0), (0, 1, 0), (0, 1.1, 0), (0, 5, 0)]):
            Q, h = empty()
            n = SP.build(Q, line(Q, h, pts), q, 0.3)
            self.assertAlmostEqual(SP.halfWidth(Q, n), 0.3, 12)

    def test_mirrored(self):
        """Apply Symmetry's copy turns the sign of the angles, turns and spreads: kept, and built again as it is"""
        P, g, c, t, _x = strand(extras=ALL, at_anchors=True)
        g.sym = {'on': True, 'axis': 'x'}
        symmetry.applySymmetry(P, g)
        curves.rebuild_dirty(P)
        n = next(x for x in P.tubes() if x.name.endswith(' mirror'))
        q = SP.capture(P, n, 'Mirror')
        self.assertLess(q['x'][1]['p']['d0'], 0); self.assertLess(q['x'][4]['p']['deg'], 0)
        m = SP.build(P, line(P, g, [a.pos.toArray() for a in P.items[n.src].anchors]), q, SP.halfWidth(P, n))
        self.near(rings(P, n), rings(P, m))
        self.same(SP.capture(P, m, 'Mirror'), q)

    def test_strand_curve_is_not_kept(self):
        P, _g, _c, t, _x = strand()
        t.p = SUB.placed(SUB.made(P, t, 4), {2: (0.1, 0.0, 0.0)})
        q = SP.capture(P, t, 'Mine')
        self.assertNotIn('sub', q['p'])

    def test_old_settings(self):
        """a modifier from before rRef, tipLen and bend; a mask of another length with a missing weight"""
        P, _g, _c, t, xs = strand(extras=[('thick', {})])
        t.p = {'r0': 1, 'r1': 1, 'r2': 1, 'rot0': None, 'rot1': 0, 'rot2': 0}
        xs[0].mask = [0, None, 1]
        q = SP.capture(P, t, 'Old')
        self.assertEqual((q['p']['collapse'], q['p']['tipLen'], q['p']['rot0'], q['p']['r0']), (False, 0.25, 0, 1.0))
        self.assertEqual((len(q['x'][0]['mask']), q['x'][0]['mask'][-1]), (MASK_N, 1))


class Turned(Case):
    """the rotation of a preset is counted from the head (C1)"""
    def test_drawn_saved_drawn(self):
        for start in (SP.BUILTINS[0], {**SP.BUILTINS[3], 'p': {**SP.BUILTINS[3]['p'], 'rot0': 30, 'rot1': -170, 'rot2': 90}}):
            for stroke in ST.STROKES:
                with self.subTest(preset=start['name'], stroke=stroke):
                    P, g = ST.project()
                    c, t = ST.draw(P, g, stroke, start)
                    first = rings(P, t); p = dict(t.p); q = start
                    for _again in range(3):
                        q = SP.capture(P, t, 'Mine', ST.nearest)
                        for k in ('rot0', 'rot1', 'rot2'):
                            self.assertAlmostEqual(math.remainder(q['p'][k] - start['p'][k], 360), 0, 7)
                        edit.deleteItem(P, t.id)
                        t = SP.build(P, c, q, 0.12, ST.nearest)
                    self.near(first, rings(P, t), 1e-8)
                    for k in ('rot0', 'rot1', 'rot2'):
                        self.assertAlmostEqual(t.p[k], p[k], 7)

    def test_far_from_the_head(self):
        """drawn far from it (Distance from Head 10 %, a wide strand): the same rotation there and back"""
        q = {**SP.BUILTINS[3], 'p': {**SP.BUILTINS[3]['p'], 'rot0': 30, 'rot1': -170, 'rot2': 90}}
        for stroke in ST.STROKES:
            P, g = ST.project()
            _c, t = ST.draw(P, g, stroke, q, R=0.4, distance=0.1)
            one = SP.capture(P, t, 'Mine', ST.nearest)
            for k in SP._ROT:
                self.assertAlmostEqual(math.remainder(one['p'][k] - q['p'][k], 360), 0, 7, (stroke, k))

    def test_turn_is_there(self):
        P, g = ST.project()
        _c, t = ST.draw(P, g, 'crown', SP.BUILTINS[0])
        self.assertGreater(abs(t.p['rot0']), 45)
        without = SP.capture(P, t, 'Mine')                          # no head to count from: as it stands
        self.assertAlmostEqual(without['p']['rot0'], t.p['rot0'])

    def test_depth(self):
        for name, d in (('Diamond Lock', 0.35), ('Side Lock', 0.25)):
            self.assertAlmostEqual(SP.depth(SP.find(SP.PREFIX + name)), d)
        q = copy.deepcopy(SP.find(SP.PREFIX + 'Diamond Lock'))
        q['p'].update(rot0=90, rot1=90, rot2=90)                    # on its edge
        self.assertAlmostEqual(SP.depth(q), 1)
        q['p'].update(r0=3, r1=4, r2=1)                             # a share, whatever the sizes
        self.assertAlmostEqual(SP.depth(q), 1)
        q['p'].update(rot0=0, rot1=0, rot2=0)
        q['k'] = [False, [], [[0.5, 90.0]], []]                     # the tilt at an anchor counts
        self.assertAlmostEqual(SP.depth(q), 1)

    def test_depth_of_the_rings(self):
        """depthAt is how far the ring really goes to the inner side of the curve; depth the most of it"""
        prof = [[-1.0, -0.2], [0.3, -0.5], [0.6, 0.1], [0.1, 0.9]]  # (nothing alike on its four sides)
        base = SP.find(SP.PREFIX + 'Side Lock')
        for rot in ((0, 0, 0), (90, 90, 90), (-90, -90, -90), (180, 180, 180), (20, 90, 160)):
            for k in (None, [False, [[0.0, 1.0], [0.4, 1.6], [1.0, 1.0]], [[0.0, 30.0], [0.4, 0.0], [1.0, -20.0]], []]):
                q = {**base, 'profs': [prof], 'p': {**base['p'], **dict(zip(SP._ROT, rot))}}
                if k:
                    q['k'] = k
                P, g = empty()
                c = line(P, g, [(0, 0, 0), (0.2, -1, 0), (0, -2, 0.1), (0.1, -3, 0)] if k is None else [(0, 0, 0), (0, -0.4, 0), (0, -1, 0)])   # (anchors where the values are)
                t = SP.build(P, c, q, 0.2)
                n = 201; F = tube.sweepFrames(P, c, n); at = SP.depthAt(q); most = 0
                for i, ring in enumerate(rings(P, t, n)):
                    low = max(0.0, *(-v.clone().sub(F[i].p).dot(F[i].N) for v in ring)) / 0.2
                    self.assertAlmostEqual(at(i / (n - 1)), low, 9, (rot, k, i)); most = max(most, low)
                self.assertAlmostEqual(SP.depth(q), most, 3)
                self.assertGreaterEqual(SP.depth(q), most - 1e-9)


class Masks(Case):
    def one(self, only, ignore):
        P, g, c, t, xs = strand(extras=[('mask', {}), ('curl', {}), ('noise', {})])
        other = tube.newTube(P, line(P, g), tube.builtinProfile('Quad'))
        far = extra(P, other, 'noise', {})
        ids = {'curl': xs[1].id, 'noise': xs[2].id, 'far': far.id, 'gone': 9999}
        xs[0].p = {'only': None if only is None else [ids[k] for k in only], 'ignore': ignore}
        q = SP.capture(P, t, 'Mine')
        n = SP.build(P, line(P, g), q, SP.halfWidth(P, t))
        self.near(rings(P, t), rings(P, n))                         # whatever is written, the strand is the same
        self.same(SP.capture(P, n, 'Mine'), q)
        return [e['kind'] for e in q['x']], next((e['p']['only'] for e in q['x'] if e['kind'] == 'mask'), 'no mask')

    def test_only(self):
        every = ['mask', 'curl', 'noise']
        for ignore in (False, True):
            self.assertEqual(self.one(None, ignore), (every, None))
            self.assertEqual(self.one(['noise'], ignore), (every, [2]))
            self.assertEqual(self.one(['far', 'curl'], ignore), (every, [1]))
            self.assertEqual(self.one(['gone'], ignore), (every, []))   # (nothing left in the list: it works on all)
        self.assertEqual(self.one(['far'], False), (every[1:], 'no mask'))   # it worked on nothing here
        self.assertEqual(self.one(['far'], True), (every, []))

    def test_only_a_mask_left_out(self):
        P, _g, _c, t, xs = strand(extras=[('mask', {}), ('mask', {}), ('curl', {})])
        other = tube.newTube(P, line(P, _g), tube.builtinProfile('Quad'))
        xs[0].p = {'only': [extra(P, other, 'noise', {}).id], 'ignore': False}
        xs[1].p = {'only': [xs[0].id], 'ignore': False}
        self.assertEqual([e['kind'] for e in SP.capture(P, t, 'Mine')['x']], ['curl'])

    def test_eyes(self):
        P, g, _c, t, xs = strand(extras=ALL)
        xs[1].visible = False
        q = SP.capture(P, t, 'Mine')
        self.assertEqual([e.get('off') for e in q['x']], [None, True, None, None, None])
        n = SP.build(P, line(P, g), q, 0.1)
        self.assertEqual([x.visible for x in tube.extrasOf(P, n)], [True, False, True, True, True])


class Apply(Case):
    def test_new_and_existing(self):
        P, g, c, t, _x = strand()
        t.p['step'] = 0.3
        d = line(P, g)
        q = SP.find(SP.PREFIX + 'Twintail')
        R = SP.halfWidth(P, t); auto = tube.autoTubeRadius(P, d)
        t.dirty = False                                             # (its mesh is up to date: Apply has to ask for a new one)
        made, msg = SP.applyPreset(P, [t.id, d.id, c.id], q)
        self.assertEqual([m.src for m in made], [c.id, d.id]); self.assertIs(made[0], t)
        self.assertEqual(msg, 'Twintail applied to 2 strands')
        self.assertAlmostEqual(SP.halfWidth(P, t), R); self.assertAlmostEqual(SP.halfWidth(P, made[1]), auto)
        self.assertEqual((t.p['step'], t.p['tipLen'], len(t.profile), t.p['rot2']), (0.3, 0.5, 6, 0))
        self.assertNotIn('step', made[1].p)
        self.assertEqual(made[1].name, f'Modifier 1 ({d.name})')
        kids = P.items[g.id].children
        self.assertEqual(kids.index(made[1].id), kids.index(d.id) + 1)
        self.assertTrue(all(m.dirty for m in made))
        t.dirty = False; gen = P.gen
        SP.applyPreset(P, [c.id], q)                                # the same again, on the strand alone
        self.assertTrue(t.dirty); self.assertGreater(P.gen, gen)

    def test_extras(self):
        P, _g, c, t, xs = strand(extras=[('curl', {}), ('noise', {})], at_anchors=True)
        full = SP.capture(P, t, 'Mine')
        made, msg = SP.applyPreset(P, [c.id], SP.BUILTINS[0])       # a preset without Extras leaves them
        self.assertEqual((tube.extrasOf(P, t), msg), (xs, 'Diamond Lock applied to 1 strand'))
        self.assertNotIn('k', t.p)                                  # (the values at the anchors are of the sizes)
        made, msg = SP.applyPreset(P, [c.id], full)
        self.assertEqual(msg, 'Mine applied to 1 strand, 2 Extras replaced')
        new = tube.extrasOf(P, t)
        self.assertEqual([x.kind for x in new], ['curl', 'noise'])
        self.assertFalse({x.id for x in new} & {x.id for x in xs})
        self.assertFalse(any(x.id in P.items for x in xs))
        self.same(SP.capture(P, t, 'Mine'), full)

    def test_strand_curve_stays(self):
        P, _g, c, t, _x = strand()
        t.p = SUB.placed(SUB.made(P, t, 4), {2: (0.1, 0.0, 0.0)})
        sub = copy.deepcopy(t.p['sub'])
        SP.applyPreset(P, [c.id], {**SP.BUILTINS[0], 'p': {**SP.BUILTINS[0]['p'], 'step': 2.0}})
        self.assertEqual(t.p['sub'], sub)
        self.assertAlmostEqual(t.p['step'], 2 * SP.halfWidth(P, t))

    def test_no_width_yet(self):
        P, _g, c, t, _x = strand(r0=0, r1=0, r2=0)
        with self.assertRaisesRegex(ValueError, 'no width'):
            SP.capture(P, t, 'Mine')
        SP.applyPreset(P, [c.id], SP.BUILTINS[0])
        self.assertAlmostEqual(SP.halfWidth(P, t), tube.autoTubeRadius(P, c))

    def test_nothing_selected(self):
        P, g, _c, _t, _x = strand()
        made, msg = SP.applyPreset(P, [g.id, 9999], SP.BUILTINS[0])
        self.assertEqual(made, []); self.assertTrue(msg)

    def test_project_file(self):
        P, g, _c, t, _x = strand(extras=ALL, at_anchors=True, profs=SECTIONS)
        n = SP.build(P, line(P, g), SP.capture(P, t, 'Mine'), 0.1)
        before = rings(P, n)
        Q = hairmesh_io.load_project_text(hairmesh_io.project_file_text(P))
        Q.S.center = V3()                                           # (empty(): a file without a head has the start-up frame)
        curves.rebuild_dirty(Q)
        self.near(before, rings(Q, Q.items[n.id]))


class Validate(Case):
    def test_builtins(self):
        self.assertEqual([q['name'] for q in SP.BUILTINS], ['Diamond Lock', 'Ridge Lock', 'Bangs', 'Side Lock', 'Twintail', 'Wisp'])
        for q in SP.BUILTINS:
            self.assertEqual(SP.validate(q), q)
            self.assertAlmostEqual(SP._widest(q), 1, 12)
            self.assertTrue(q['p']['collapse'])
            self.assertNotIn('step', q['p']); self.assertNotIn('x', q)

    def test_find(self):
        mine = {**SP.BUILTINS[2], 'name': 'Bangs', 'v': 1}
        self.assertIs(SP.find('Bangs', [mine]), mine)
        self.assertIs(SP.find('builtin:Bangs', [mine]), SP.BUILTINS[2])
        self.assertEqual(SP.find('Gone', [mine])['name'], 'Diamond Lock')
        self.assertEqual(SP.find('Bangs')['name'], 'Diamond Lock')

    def test_a_copy(self):
        P, _g, _c, t, _x = strand(extras=ALL, at_anchors=True)
        q = SP.capture(P, t, 'Mine'); r = SP.validate(q)
        self.assertEqual(q, r)
        r['profs'][0][0][0] = 9; r['x'][0]['mask'][0] = 9; r['p']['r0'] = 9; r['k'][1][0][1] = 9
        self.assertNotEqual(q['profs'], r['profs']); self.assertNotEqual(q['x'], r['x']); self.assertNotEqual(q['p'], r['p']); self.assertNotEqual(q['k'], r['k'])
        self.assertNotEqual(t.profile, r['profs'][0])

    def test_wrong(self):
        P, g, _c, t, _x = strand(extras=ALL, at_anchors=True)
        good = json.loads(json.dumps(SP.capture(P, t, 'Mine')))
        nan = math.nan

        def but(path, v):
            q = copy.deepcopy(good); d = q
            for k in path[:-1]:
                d = d[k]
            if v is KeyError:
                del d[path[-1]]
            else:
                d[path[-1]] = v
            return q
        wrong = [None, [], 'x', {}, but(['v'], 2), but(['v'], True), but(['name'], ''), but(['name'], ' '), but(['name'], 3), but(['name'], 'builtin:Mine'),
                 but(['profs'], []), but(['profs'], good['profs'] * 2), but(['profs', 0], good['profs'][0][:2]), but(['profs', 0, 0], [1]),
                 but(['profs', 0, 0, 0], nan), but(['profs', 0, 0, 0], '1'), but(['profs'], [good['profs'][0], good['profs'][0], good['profs'][0][:3]]),
                 but(['profs', 0], [[0, 0], [0, 1], [0, 2]]), but(['p'], []), but(['p', 'r0'], KeyError), but(['p', 'r0'], -1), but(['p', 'r0'], math.inf),
                 but(['p', 'r0'], 10 ** 400), but(['p', 'rRef'], 0), but(['p', 'step'], 0), but(['p', 'rot1'], True), but(['p', 'rot1'], 1000), but(['p', 'collapse'], 1),
                 but(['p', 'tipLen'], 1.5), but(['p', 'bend'], 120), but(['p', 'other'], nan), but(['p', 'other'], [1]), but(['p', 'k'], None), but(['p', 'sub'], None),
                 but(['k'], []), but(['k', 0], 1), but(['k', 1, 0], [2, 1]), but(['k', 1, 0, 1], 0), but(['k', 1], good['k'][1][::-1]), but(['k', 1, 0, 1], nan),
                 but(['k'], [True, [[0, 1.5], [1, 0.5]], [], []]), but(['k'], [True, [], [[0, 10], [0.5, 0], [1, 5]], []]), but(['k'], [True, [], [], [[0.0, 0], [1.0, 1]]]),
                 but(['x'], {}), but(['x', 0], 1), but(['x', 0, 'kind'], 'xform'), but(['x', 0, 'kind'], []), but(['x', 0, 'mask'], KeyError), but(['x', 0, 'mask'], [0] * 95),
                 but(['x', 0, 'mask', 3], -0.5), but(['x', 0, 'mask', 3], None), but(['x', 3, 'mask', 3], -1.5), but(['x', 0, 'p', 'only'], [5]), but(['x', 0, 'p', 'only'], [True]),
                 but(['x', 0, 'p', 'only'], 1), but(['x', 0, 'p', 'ignore'], 0), but(['x', 1, 'p', 'd0'], -5), but(['x', 1, 'p', 'r0'], -1), but(['x', 1, 'p', 'thick'], 0),
                 but(['x', 2, 'p', 'freq'], 30), but(['x', 2, 'p', 'amp'], nan), but(['x', 4, 'p', 'deg'], -721), but(['x', 1, 'off'], 1)]
        SP.validate(good)
        c = line(P, g)
        before = hairmesh_io.snapshot(P), P.uid, P.gen, P.rev
        for i, q in enumerate(wrong):
            with self.subTest(i=i):
                with self.assertRaises(ValueError):
                    SP.validate(q)
                with self.assertRaises(ValueError):
                    SP.build(P, c, q, 0.1)
                with self.assertRaises(ValueError):
                    SP.applyPreset(P, [t.id, c.id], q)
        for R in (0, -1, nan, math.inf, None, '1'):
            with self.assertRaises(ValueError):
                SP.build(P, c, good, R)
        self.assertEqual((hairmesh_io.snapshot(P), P.uid, P.gen, P.rev), before)
        SP.validate(but(['k'], [False, [[0, 1.5], [1, 0.5]], [], []]))   # (an open curve has values at both its ends)
        SP.validate(but(['k'], [True, [[0, 1.5], [0.999, 0.5]], [[1, 5]], []]))
        for path, v in ((['x', 1, 'p', 'd0'], -4), (['x', 2, 'p', 'sy'], -1), (['x', 4, 'p', 'deg'], -720), (['x', 3, 'mask', 3], -1)):
            SP.validate(but(path, v))                               # (a mirrored strand's)

    def test_capture_says_why(self):
        P, _g, c, t, xs = strand(extras=ALL)
        xs[2].p['freq'] = 99
        with self.assertRaisesRegex(ValueError, 'noise freq'):
            SP.capture(P, t, 'Mine')
        xs[2].p['freq'] = 3
        for name in ('', 'builtin:Mine'):
            with self.assertRaisesRegex(ValueError, 'name'):
                SP.capture(P, t, name)
        del P.items[c.id]
        with self.assertRaisesRegex(ValueError, 'curve'):
            SP.capture(P, t, 'Mine')


if __name__ == '__main__':
    unittest.main()
