# SPDX-License-Identifier: GPL-3.0-or-later
"""Convert with Profile strands and flat locks, the originals kept (fork.43, core/strandmesh.py), without bpy:
"<Blender 5.3>/5.3/python/bin/python.exe" -X utf8 tests/test_strand_convert.py

"Addendum n" below: the item of the design's addendum the test stands for. HM_BASE: a folder with fork.41's `hairmesh`
package, for test_no_strand_as_before (skipped without it)."""
import copy
import dataclasses
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import time
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
HERE = str(Path(__file__).resolve().parents[1])
sys.path.insert(0, os.environ.get('HM_CORE') or HERE)

from hairmesh.core import (attach, conversion as CONV, convert as CV, curves, duplicate, edit, effects as E, hairmesh_io as IO,
                           patches as PT, rib, rows, scene, symmetry, topology, tube, walls as WL)
from hairmesh.core.meshdata import mesh_problems
from hairmesh.core.model import Attachment
from hairmesh.core.rib import MASK_N
from hairmesh.core.vec3 import V3
try:
    from hairmesh.core import strandmesh as SM
except ImportError:                                                 # (fork.41: --plain)
    SM = None


# ---------------- models ----------------

def project(step=0.4):
    P = edit.new_project(); P.settings.step = step
    return P


def group(P, name, parent=None, tick=True):
    g = edit.addItem(P, 'group', parent); g.name = name
    ch = P.settings.convChecked
    if g.id in ch and not tick:
        ch.remove(g.id)
    if g.id not in ch and tick:
        ch.append(g.id)
    return g


def line(P, g, pts):
    c = edit.makeCurve(P, g.id if g is not None else None)
    c.anchors = [p if hasattr(p, 'pos') else edit.newAnchor(P, V3(*p)) for p in pts]
    c.dirty = True
    return c


def at(x, z=0.0, n=4, sway=0.15):
    return [(x + sway * (i % 2), 2.0 - 0.6 * i, z + 0.1 * i) for i in range(n)]


def wall(P, g, x, z=0.0):
    a = line(P, g, at(x, z)); b = line(P, g, at(x + 0.6, z))
    s = WL.makeSurface(P, a, b)
    assert s is not None
    return s, a, b


def strand(P, g, pts, profile='Quad', extras=(), **p):
    c = pts if hasattr(pts, 'anchors') else line(P, g, pts)
    curves.rebuild_dirty(P)
    t = tube.newTube(P, c, tube.builtinProfile(profile))
    t.p = {**t.p, 'r0': 0.12, 'r1': 0.12, 'r2': 0.07, 'rRef': 0.12, **p}
    for kind, xp in extras:
        x = tube.newExtra(P, t, kind); x.p = {**x.p, **xp}
    return t, c


def ribbon(c, ends=None):
    c.rib = {'k': {str(a.id): {'w': 0.15, 'r': 0} for a in c.anchors}, 'smooth': 0.4, 'tip': 0.25, 'view': [0.0, 0.0, 1.0],
             'ends': [a.id for a in ends] if ends else None}
    c.ribDirty = True
    return c


def flat(P, g, pts, ends=None, ext=False):
    c = ribbon(line(P, g, pts), ends)
    if ext:
        c.rib['ext'] = [1.0] * MASK_N
    return c


def ready(P):
    scene.settle(P)
    return rows.buildRowTables(P).T


def clone(P):
    Q = IO.load_project_text(IO.project_file_text(P))
    ready(Q)
    return Q


def convert(P, strands=None):
    made, _msg = CONV.startConversion(P, ready(P), strands=strands)
    return [P.items[i] for i in made]


def bits(data):
    return [tuple(float(x).hex() for x in p.toArray()) for p in data.pos], [list(f) for f in data.faces]


def shape(data):
    """the geometry of a mesh, whatever the order of its vertices and faces"""
    ps, faces = bits(data)

    def turn(f):
        f = [ps[i] for i in f]; k = f.index(min(f))
        return tuple(f[k:] + f[:k])
    return sorted(ps), sorted(turn(f) for f in faces)


def by_button(P):
    """the way before fork.43, on a copy: Convert to Curves & Walls on every strand inside a group, then Convert"""
    Q = copy.deepcopy(P)
    for it, c in sorted(SM.sources(Q), key=lambda e: e[0].type == 'tube'):
        if c.parent is None:
            continue
        assert (tube.convertTube(Q, it) if it.type == 'tube' else rib.ribConvert(Q, c))[0]
        scene.settle(Q)
    return Q, {Q.items[m.parent].name: m for m in convert(Q)}


def mixed():
    """a ticked group with a wall and an extruded lock, an unticked sub-group with a strand and a flat lock, one more
    strand outside every group"""
    P = project()
    top = group(P, 'Top'); sub = group(P, 'Sub', top.id, tick=False)
    s, _a, _b = wall(P, top, 0.0)
    t, _c = strand(P, sub, at(3.0), bend=15)
    f = flat(P, sub, at(5.0)); v = flat(P, top, at(7.0), ext=True)
    out, _oc = strand(P, None, at(9.0))
    ready(P)
    return P, top, sub, s, t, f, v, out


# ---------------- tests ----------------

class Result(unittest.TestCase):
    def same_as_button(self, P):
        _Q, want = by_button(P)
        got = {P.items[m.parent].name: m for m in convert(P)}
        self.assertEqual(set(got), set(want))
        for n in want:
            self.assertTrue(want[n].data.faces)
            self.assertEqual(shape(got[n].data), shape(want[n].data), n)
            self.assertEqual(self.problems(got[n].data), self.problems(want[n].data))
        return got

    @staticmethod
    def problems(data):
        return mesh_problems([p.toArray() for p in data.pos], data.faces)

    def test_mixed(self):
        P, _top, _sub, s, t, f, v, out = mixed()
        self.assertIsNotNone(v.ribX)
        n = set(P.items)
        m = self.same_as_button(P)['Top']
        self.assertEqual((m.srcSurfs, set(m.srcStrands)), ([s.id], {t.id, f.id, v.id}))
        self.assertEqual([x.id for x in SM.outside(P)], [out.id])
        self.assertEqual(set(P.items) - n, {m.id}); self.assertLessEqual(n, set(P.items))   # (every original is still there)
        self.assertFalse(any(len(q) > 4 for q in m.data.faces))
        self.assertFalse(any(x.visible for x in (t, f, v, P.items[t.src], s)))
        self.assertTrue(out.visible and P.items[out.src].visible)

    def test_strands_only(self):
        P = project(); g = group(P, 'A'); strand(P, g, at(0.0)); ready(P)
        self.assertEqual([(x.name, w, k) for x, w, k in CV.conversionPlan(P)], [('A', 0, 0)])
        self.same_as_button(P)

    def test_settings(self):
        for name, kw in {'closed': dict(closed=True), 'collapse off': dict(collapse=False), 'extras': dict(extras=(('noise', {'freq': 3}), ('curl', {'smooth': 0.4}))),
                         'step': dict(step=0.15), 'bend 0': dict(bend=0), 'circle': dict(profile='Circle')}.items():
            with self.subTest(name):
                P = project(); g = group(P, 'A')
                c = line(P, g, at(0.0)); c.closed = kw.pop('closed', False)
                strand(P, g, c, **kw); wall(P, g, 3.0); ready(P)
                self.same_as_button(P)

    def test_branch(self):
        """a volume branch from three anchors, two of them on a wall's curves"""
        P = project(); g = group(P, 'A'); s, a, b = wall(P, g, 0.0)
        c = line(P, g, [(0.3, 1.9, 0.9), (0.3, 1.4, 0.8), (0.3, 0.9, 0.9)])
        ends = [a.anchors[1], b.anchors[1], c.anchors[1]]
        root = V3()
        for e in ends:
            root.add(e.pos.clone().multiplyScalar(1 / 3))
        f = flat(P, g, [root.toArray(), (0.4, 0.3, 1.0), (0.5, -0.4, 1.4)], ends=ends)
        ready(P)
        self.assertIsNotNone(f.ribRings)
        self.same_as_button(P)

    def test_symmetry(self):
        for weld in (False, True):
            P = project(); g = group(P, 'A'); g.sym = {'on': True, 'axis': 'x', 'weld': weld}
            strand(P, g, at(1.0)); wall(P, g, 2.0); ready(P)
            self.same_as_button(P)

    def test_container(self):
        P = project(); top = group(P, 'Top'); top.labels = {'container': True}
        a = group(P, 'A', top.id, tick=False); b = group(P, 'B', top.id, tick=False)
        strand(P, a, at(0.0)); wall(P, b, 0.0, 0.05); strand(P, top, at(3.0), step=0.2); ready(P)
        self.assertEqual(CV.meshPieces(P, top)[0], 3)
        self.same_as_button(P)

    def test_no_strand_as_before(self):
        """a model without strands: the meshes, signatures and files of fork.41, to the byte (but for the images of a
        Symmetry in the record of its meshes, plain)"""
        base = os.environ.get('HM_BASE')
        if not base:
            self.skipTest('HM_BASE not set')
        runs = [subprocess.run([sys.executable, '-X', 'utf8', __file__, '--plain'], env={**os.environ, 'HM_CORE': p}, capture_output=True, text=True, encoding='utf8')
                for p in (base, HERE)]
        for r in runs:
            self.assertEqual(r.returncode, 0, r.stderr)
        self.assertGreater(len(runs[0].stdout), 1000)
        self.assertEqual(runs[0].stdout, runs[1].stdout)


class Kept(unittest.TestCase):
    """Addendum 4"""
    @staticmethod
    def state(P):
        """everything of P, the session's caches too"""
        return (IO.project_file_text(P), P.uid, P.gen, P.rev, repr({g.id: g.conv for g in P.groups()}), repr(P.conv), repr(P.iso), repr(P.counters),
                {i: id(it) for i, it in P.items.items()}, {i: id(a) for i, a in P.anchors.items()},
                {c.id: (id(c.samples), id(c.ribF), id(c.ribRings), id(c.ribX), c.dirty, c.ribDirty) for c in P.curves()},
                {t.id: (t.dirty, repr(t.p), id(t.p)) for t in P.tubes()})

    def test_building_reads_only(self):
        P, *_ = mixed()
        m = convert(P)[0]
        P.iso = {'ids': [m.id]}
        before = self.state(P); made = bits(m.data)
        data, baked = SM.StrandBuilder().data(P, m)
        SM.strandSignature(P, m); SM.outside(P); CV.conversionPlan(P); CONV.hiddenStrands(P)
        self.assertEqual(self.state(P), before)
        self.assertEqual((bits(data), baked), (made, m.symBaked))

    def test_only_what_convert_changes(self):
        """uid by the meshes, the eyes, the groups' conv — as with a wall alone"""
        P, *_ = mixed(); Q = project(); g = group(Q, 'Top'); wall(Q, g, 0.0)
        for X in (P, Q):
            T = ready(X); was = X.uid, X.gen, X.rev
            CONV.startConversion(X, T)
            X.moved = X.uid - was[0], X.rev - was[2]
        self.assertEqual(P.moved, Q.moved)

    def test_copy_shares_nothing(self):
        P, *_ = mixed(); m = convert(P)[0]
        self.assertTrue(P._memo and P.conv)
        Q = SM.projectCopy(P)
        self.assertEqual((Q._memo, Q.conv, Q.iso, Q.items[m.id].data), ({}, None, None, None))
        self.assertIsNotNone(m.data)
        self.assertFalse({id(x) for x in (*P.items.values(), *P.anchors.values())} & {id(x) for x in (*Q.items.values(), *Q.anchors.values())})
        self.assertIs(next(a for c in Q.curves() for a in c.anchors), Q.anchors[next(a.id for c in Q.curves() for a in c.anchors)])

    def test_one_copy(self):
        P = project()
        for i in range(3):
            g = group(P, f'G{i}'); strand(P, g, at(4.0 * i), bend=0); wall(P, g, 4.0 * i + 2)
        b = SM.StrandBuilder()
        self.assertEqual(len(convert(P, b)), 3)
        self.assertEqual(b.stats['copies'], 1)
        P = project(); wall(P, group(P, 'A'), 0.0)
        b = SM.StrandBuilder(); convert(P, b)
        self.assertEqual(b.stats['copies'], 0)

    def test_file(self):
        P, *_ = mixed(); m = convert(P)[0]
        Q = clone(P)
        self.assertEqual(Q.items[m.id].srcStrands, m.srcStrands)
        self.assertTrue(set(m.srcStrands) <= set(P.items))
        P = project(); wall(P, group(P, 'A'), 0.0); convert(P)
        self.assertNotIn('srcStrands', IO.project_file_text(P))


class Shared(unittest.TestCase):
    """Addendum 1: what else uses a strand's source curve is converted as if the strand were not there"""
    def holds(self, P, m):
        """the walls and patches of the mesh by themselves, from P's own tables, are in it: every vertex, bit for bit"""
        Q = copy.deepcopy(P)
        n = edit.addItem(Q, 'mesh', m.parent, {'srcSurfs': list(m.srcSurfs), 'srcPatches': list(m.srcPatches)})
        CV.buildConvMesh(Q, n, ready(Q), None, None)
        self.assertTrue(n.data.faces)
        self.assertLessEqual(set(bits(n.data)[0]), set(bits(m.data)[0]))
        self.assertGreater(len(m.data.faces), len(n.data.faces))

    def test_wall(self):
        P = project(); g = group(P, 'A'); s, a, _b = wall(P, g, 0.0); t, _c = strand(P, g, a, bend=0)
        m = convert(P)[0]
        self.assertEqual((m.srcSurfs, m.srcStrands), ([s.id], [t.id]))
        self.holds(P, m)

    def test_patch(self):
        P = project(); g = group(P, 'A')
        k = [edit.newAnchor(P, V3(*p)) for p in ((0, 0, 0), (0, 2, 0), (1.5, 2, 0), (1.5, 0, 0))]
        q = [line(P, g, (k[i], k[(i + 1) % 4])) for i in range(4)]
        ready(P)
        pt, msg = PT.makePatch(P, q, rows=3, cols=4)
        self.assertIsNotNone(pt, msg)
        t, _c = strand(P, g, q[0], bend=0)
        m = convert(P)[0]
        self.assertEqual((m.srcPatches, m.srcStrands), ([pt.id], [t.id]))
        self.holds(P, m)

    def test_attached_end(self):
        """a wall's curve attached to the strand's curve"""
        P = project(); g = group(P, 'A'); t, c = strand(P, g, at(0.0), bend=0); s, a, _b = wall(P, g, 1.5)
        ready(P)
        a.anchors[0].att = Attachment(c=c.id, t=0.5); attach.updateAttachments(P)
        a.dirty = True; ready(P)
        m = convert(P)[0]
        self.assertEqual((m.srcSurfs, m.srcStrands), ([s.id], [t.id]))
        self.holds(P, m)

    def test_several_on_a_curve(self):
        """two modifiers and a flat lock on one curve: all in the mesh, each recorded"""
        P = project(); g = group(P, 'A'); t, c = strand(P, g, at(0.0), bend=0)
        t2, _ = strand(P, g, c, bend=0, r0=0.3, r1=0.3, r2=0.3)
        ribbon(c); ready(P)
        ids = (t.id, t2.id, c.id); parts = 0
        for keep in ids:
            Q = copy.deepcopy(P)
            for i in ids[:2]:
                if i != keep:
                    edit.deleteItem(Q, i)
            if c.id != keep:
                Q.items[c.id].rib = None
            parts += len(convert(Q)[0].data.faces)
        m = convert(P)[0]
        self.assertEqual(set(m.srcStrands), set(ids))
        self.assertEqual(len(m.data.faces), parts)
        self.assertEqual({x.id for x in SM.shownWith(P, m)}, set(ids))

    def test_rib_from_a_strands_curve(self):
        """a flat lock started from an anchor of a strand's curve still runs back along it"""
        P = project(); g = group(P, 'A'); t, c = strand(P, g, at(0.0), bend=0); d = line(P, g, at(0.6))
        mid = c.anchors[1].pos.clone().add(d.anchors[1].pos).multiplyScalar(0.5)
        f = flat(P, g, [mid.toArray(), (0.8, 0.6, 0.8), (0.8, 0.0, 1.2)], ends=[c.anchors[1], d.anchors[1]])
        m = convert(P)[0]
        self.assertEqual(set(m.srcStrands), {t.id, f.id})
        b = SM.StrandBuilder(); b.build(P)
        self.assertEqual((len(b.made[f.id][1]), len(b.made[t.id][1])), (1, 4))
        roots = {b.Q.items[e].anchors[0].id for e in b.made[f.id][0]}
        self.assertEqual(roots, {c.anchors[0].id, d.anchors[0].id})  # (the common trunks)
        self.assertIn(c.id, b.Q.items)

    def test_shapes_settled(self):
        """a flat lock from a wall, its own curve used by a guide, a wall, a curve on its anchor: the curves it shares
        anchors with take their new shape, whether a strand that has nothing to do with them is there or not"""
        for held in ('nothing', 'guide', 'wall', 'curve'):
            for attached in (False, True):
                with self.subTest(held, attached=attached):
                    got = []
                    for far in (False, True):
                        P = project(0.15); g = group(P, 'A')
                        a = line(P, g, [(0, 2, 0), (.1, 1.4, .1), (0, .8, .2), (.1, .2, .3)]); b = line(P, g, [(.5, 2, 0), (.6, 1.4, .1), (.5, .8, .2), (.6, .2, .3)])
                        curves.rebuild_dirty(P); WL.makeSurface(P, a, b)
                        f = flat(P, g, [(.35, 1.4, .1), (.45, 1.1, .5), (.55, .6, .7)], ends=[a.anchors[1], b.anchors[1]])
                        ready(P)
                        if held == 'guide':
                            duplicate.makeGuide(P, None, [{'c': a.id, 't': 0.8}, {'c': f.id, 't': 0.6}])
                        elif held == 'wall':
                            WL.makeSurface(P, f, line(P, g, [(1.2, 1.4, .1), (1.3, 1.1, .5), (1.4, .6, .7)]))
                        elif held == 'curve':
                            line(P, g, [f.anchors[2], (1., .3, .9), (1.2, 0, 1.)])
                        if attached:
                            _s, p, _q = wall(P, g, -1.5); ready(P); p.anchors[0].att = Attachment(c=a.id, t=0.4); attach.updateAttachments(P)
                        if far:
                            strand(P, g, [(9, 2, 0), (9.1, 1.3, .1), (9, .6, .2)], bend=0)
                        for c in P.curves():
                            c.dirty = True
                        P.gen += 1
                        d = convert(P)[0].data
                        pos, faces = bits(d); near = {i for i, p in enumerate(d.pos) if p.x < 6}
                        order = {i: n for n, i in enumerate(sorted(near))}
                        got.append(([pos[i] for i in sorted(near)], [[order[i] for i in q] for q in faces if near.issuperset(q)]))
                    self.assertTrue(got[0][1]); self.assertEqual(got[0], got[1])

    def test_unused_curves_go(self):
        P, _top, _sub, _s, t, f, _v, out = mixed()
        b = SM.StrandBuilder(); b.build(P)
        self.assertFalse({t.id, t.src, f.id} & set(b.Q.items))
        self.assertIn(out.id, b.Q.items)


class Angle(unittest.TestCase):
    """Addendum 2: the Bend Angle the button itself picks"""
    def same(self, P, t):
        ready(P)
        b = SM.StrandBuilder(); b.build(P)
        Q = copy.deepcopy(P); made, _ = tube.convertTube(Q, Q.items[t.id])
        got = [b.Q.items[i] for i in b.made[t.id][0]]
        self.assertEqual([(e.bend, [(a.sec, a.pos.toArray()) for a in e.anchors]) for e in got], [(e.bend, [(a.sec, a.pos.toArray()) for a in e.anchors]) for e in made])
        return {e.bend for e in got}

    def test_angles_and_steps(self):
        seen = set()
        for deg in (0, 5, 15, 45):
            for step in (0, 0.02, 0.2):
                for curl in ((), (('curl', {'smooth': 0.4}),)):
                    with self.subTest(deg=deg, step=step, curl=bool(curl)):
                        P = project(); t, _c = strand(P, group(P, 'A'), at(0.0, sway=0.5), bend=deg, step=step, extras=curl)
                        seen |= self.same(P, t)
        self.assertLessEqual({0, 15, 45}, seen)

    def test_even_loops(self):
        P = project(); g = group(P, 'A'); t, _c = strand(P, g, at(0.0), bend=15); wall(P, g, 3.0)
        (k,), _ = topology.addEvens(P, [g.id]); k.mask = {t.src: [1.0] * MASK_N}
        self.assertEqual(self.same(P, t), {0})
        _Q, want = by_button(P)
        self.assertEqual(shape(convert(P)[0].data), shape(want['A'].data))

    def test_proxy_shell(self):
        for x, covered in ((0.05, True), (6.0, False)):
            P = project(); g = group(P, 'A'); _s, a, b = wall(P, g, 0.0)
            t, _c = strand(P, g, at(x, 0.02), bend=15)
            (k,), _ = topology.addShells(P, [g.id]); k.baked = True; k.mask = {a.id: [1.0] * MASK_N, b.id: [1.0] * MASK_N}
            ready(P)
            self.assertEqual(tube._shellCovers(P, t, P.items[t.src]), covered)
            self.assertEqual(self.same(P, t), {0} if covered else {15})

    def test_no_automatic_radius(self):
        def model(**p):
            P = project(); g = group(P, 'A'); wall(P, g, 3.0); t, c = strand(P, g, at(0.0), bend=15, **p); ready(P)
            return P, t, c
        P, t, c = model()
        for k in ('rRef', 'r0', 'r1', 'r2'):
            t.p.pop(k)
        r = tube.autoTubeRadius(P, c)
        m = convert(P)[0]
        self.assertNotIn('rRef', t.p)                               # (the copy alone gets it)
        self.assertTrue(all(math.isfinite(x) for p in m.data.pos for x in p.toArray()))
        P2, _t, _c = model(r0=r, r1=r, r2=r, rRef=r)
        self.assertEqual(shape(convert(P2)[0].data), shape(m.data))
        self.assertIsNotNone(CONV.meshSignature(P, m, Signature.grids(P)))


class Step(unittest.TestCase):
    """Addendum 3: Convert twice without an edit makes one mesh, reopened too"""
    def test_twice(self):
        for own in (0, 0.1):
            with self.subTest(step=own):
                P = edit.new_project(); g = group(P, 'A'); strand(P, g, at(0.0), step=own, bend=15); wall(P, g, 3.0)
                P = clone(P); P.settings.step = None                # (read from a file: the head's place is worked out then)
                b = SM.StrandBuilder(); b.build(P)
                self.assertEqual(IO.defaultStep(b.Q), IO.defaultStep(P))
                first = bits(convert(P)[0].data); CONV.confirmConversion(P)
                self.assertEqual(bits(convert(P)[0].data), first); CONV.confirmConversion(P)
                self.assertEqual(bits(convert(clone(P))[0].data), first)


def busy():
    """a model with most of what a strand's lock reads"""
    P = project(0.5)
    top = group(P, 'Top'); sub = group(P, 'Sub', top.id, tick=False); far = group(P, 'Far')
    _s, a, _b = wall(P, top, 0.0)
    _t, c = strand(P, sub, [a.anchors[1], (0.9, 0.6, 0.6), (1.1, 0.0, 0.9)], bend=15, extras=(('noise', {'freq': 2}), ('thick', {}), ('mask', {})))
    _t2, c2 = strand(P, sub, at(3.0), step=0.3, bend=0)
    flat(P, top, at(5.0)); flat(P, top, at(6.0), ext=True)
    for x in P.of_type('xmod'):
        if x.mask:
            x.mask = [0.4] * len(x.mask)
    duplicate.makeGuide(P, None, [{'c': c.id, 't': 0.5}, {'c': c2.id, 't': 0.4}])
    (k,), _ = topology.addEvens(P, [sub.id]); k.p = {'str': 0.5}; k.mask = {c2.id: [0.7] * MASK_N}
    wall(P, far, 12.0)
    top.sym = {'on': True, 'axis': 'x'}
    ready(P)
    return P, top


SKIP = {'id', 'type', 'name', 'parent', 'children', 'raw', 'dirty', 'src', 'tube', 'a', 'b', 'samples', 'arc', 'anchors', 'ovr', 'rings', 'path', 'mirOf', 'expanded', 'color',
        'ribDirty', 'mesh', 'rib_geom', 'rib_key', 'ribF', 'ribRings', 'ribX', 'cl', 'center', 'nrm', 'segCount', 'hitPts', 'kind', 'conn', 'junc', 'ring', 'baked', 'twin'}


def other(v):
    if isinstance(v, bool):
        return not v
    return v * 1.17 + 0.07 if isinstance(v, (int, float)) else None


def deep(P, get, name):
    """an edit of each number inside a dict / list, one at a time (a long list: the middle one)"""
    v = get(P)
    for k in list(v) if isinstance(v, dict) else [len(v) // 2] if len(v) > 4 else range(len(v)):
        if isinstance(v[k], (dict, list)):
            yield from deep(P, lambda Q, k=k: get(Q)[k], f'{name}.{k}')
        elif other(v[k]) is not None and k not in ('c', 'only', 'ends'):
            def put(Q, k=k):
                d = get(Q); d[k] = other(d[k])
            yield f'{name}.{k}', put


def edits(P):
    """(name, edit(Q)) for the values of every item, the settings and the head, one at a time"""
    for it in list(P.items.values()):
        i = it.id; who = f'{it.type} {i} {it.name}'

        def put(k, v, i=i):
            return lambda Q: setattr(Q.items[i], k, v)
        for k, v in vars(it).items():
            if k in SKIP or k.startswith('_') or it.type == 'mesh':
                continue
            if isinstance(v, (dict, list)):
                yield from deep(P, lambda Q, i=i, k=k: getattr(Q.items[i], k), f'{who} {k}')
            elif other(v) is not None:
                yield f'{who} {k}', put(k, other(v))
        if it.type == 'curve':
            for ax in 'xz':
                yield f'{who} anchor {ax}', lambda Q, i=i, ax=ax: setattr(Q.items[i].anchors[1].pos, ax, getattr(Q.items[i].anchors[1].pos, ax) + 0.05)
            yield f'{who} smooth', lambda Q, i=i: setattr(Q.items[i].anchors[1], 'smooth', not Q.items[i].anchors[1].smooth)
            yield f'{who} round', put('round', 0.7)
            yield f'{who} fair', put('fair', 0.7)
        if it.type == 'tube':
            for k, v in dict(collapse=False, sx=0.5, sy=0.5, rot0=33, rot1=33, rot2=33, tipLen=0.6, step=0.22, bend=30).items():
                yield f'{who} + {k}', lambda Q, i=i, k=k, v=v: Q.items[i].p.update({k: v})
        if it.type == 'group':
            yield f'{who} container', put('labels', {'container': True})
            yield f'{who} name', put('name', 'Other')
            yield f'{who} density', lambda Q, i=i: setattr(Q.items[i], 'conv', {**(Q.items[i].conv or {}), 'step': None, 'density': 20})
            yield f'{who} out of its parent', lambda Q, i=i: Tree.move(Q, Q.items[i], None)
        if it.type in ('xmod', 'even', 'tube', 'guide', 'surface') or (it.type == 'curve' and it.rib):
            yield f'{who} deleted', lambda Q, i=i: edit.deleteItem(Q, i)
    for k, v in list(vars(P.settings).items()):
        if other(v) is not None:
            yield f'settings {k}', lambda Q, k=k, v=v: setattr(Q.settings, k, other(v))
    for k in ('scale', 'headH', 'yRef'):
        yield f'head {k}', lambda Q, k=k: setattr(Q.S, k, getattr(Q.S, k) * 1.3 + 0.1)
    yield 'head center', lambda Q: setattr(Q.S.center, 'z', Q.S.center.z + 0.5)


class Signature(unittest.TestCase):
    """Addendum 5"""
    @staticmethod
    def grids(P):
        """a wall's grid revision here: all its lock's tables can read, by content"""
        sig = scene.tables_signature(P)
        text = json.dumps([sig, [[repr(x) for q in c.samples for x in q.p.toArray()] for c in P.curves()]])
        return {s.id: hashlib.sha256((text + json.dumps(s.p)).encode()).hexdigest() for s in P.surfaces()}

    def strands(self, sig):
        """the strands' part of a mesh signature, alone"""
        return next(x for x in json.loads(sig) if isinstance(x, list) and x and x[0] == 'strands') if sig else None

    def test_one_at_a_time(self):
        """each value changed alone: the signature moves, or the mesh is the same to the bit"""
        P, top = busy(); convert(P)
        P = clone(P); P.conv = None
        for x in [x for x in P.of_type('mesh') if x.parent != top.id]:
            edit.deleteItem(P, x.id)
        m = P.of_type('mesh')[0]
        m.srcSurfs = []                                             # (the strands' part has to tell by itself; the walls' own is fork.41's)
        for s in [s for s in P.surfaces() if s.parent == top.id]:
            s.visible = True
        ready(P)
        SM.buildStrandMesh(P, m, None)
        sig, data = self.strands(CONV.meshSignature(P, m, {})), bits(m.data)
        full = CONV.meshSignature(P, m, {})
        moved = same = 0; blind = []
        for name, fn in edits(P):
            Q = copy.deepcopy(P); Q._memo = {}
            fn(Q); Q.gen += 1
            for it in Q.items.values():
                if hasattr(it, 'dirty'):
                    it.dirty = True
                if it.type == 'curve' and it.rib:
                    it.ribDirty = True
            ready(Q)
            n = Q.items[m.id]
            if CONV.meshSignature(Q, n, {}) != full:
                moved += 1
                continue
            SM.buildStrandMesh(Q, n, None); same += 1
            if bits(n.data) != data:
                blind.append(name)
        self.assertEqual(blind, [])
        print(f'\nedits: the signature moved {moved}, the same mesh {same}')
        self.assertIsNotNone(sig); self.assertGreater(moved, 60); self.assertGreater(same, 10)

    def test_content(self):
        """the same text read again: the same; a rename: the same; a strand gone: a None in its place"""
        P = clone(busy()[0]); top = P.groups()[0]; m = next(x for x in convert(P) if x.parent == top.id)   # (read once: the head's place is worked out)
        s = json.dumps(SM.strandSignature(P, m))
        for _ in range(2):
            Q = clone(P)
            self.assertEqual(json.dumps(SM.strandSignature(Q, Q.items[m.id])), s)
        top.name = 'Else'; P.gen += 1
        self.assertEqual(json.dumps(SM.strandSignature(P, m)), s)
        edit.deleteItem(P, m.srcStrands[0]); ready(P)
        self.assertIsNone(SM.strandSignature(P, m)[0][0])
        self.assertIsNotNone(CONV.meshSignature(P, m, self.grids(P)))

    def test_read_again(self):
        """a model made here, its defaults and all, and its text read again (an undo): the same signature, to the letter"""
        for make in (busy, mixed):
            with self.subTest(make.__name__):
                P = make()[0]; P.S = clone(P).S                     # (the head's place is worked out when a file is read)
                for c in P.curves():
                    c.dirty = True
                m = convert(P)[0]; grids = self.grids(P); s = CONV.meshSignature(P, m, grids)
                Q = clone(P)
                self.assertTrue(any(type(c.bend) is int for c in P.curves()) and m.srcStrands)
                self.assertEqual(CONV.meshSignature(Q, Q.items[m.id], grids), s)

    def test_unknown_only_on_an_exception(self):
        P, *_ = mixed(); m = convert(P)[0]
        self.assertIsNotNone(CONV.meshSignature(P, m, self.grids(P)))
        with patch.object(SM, '_held', side_effect=RuntimeError):
            self.assertIsNone(CONV.meshSignature(P, m, self.grids(P)))

    def test_history(self):
        """after an edit of one strand the others' locks come from the builder's history, with the mesh of a new one"""
        P = project(); g = group(P, 'A')
        ts = [strand(P, g, at(3.0 * i), bend=0)[0] for i in range(5)]; ready(P)
        b = SM.StrandBuilder(); m = convert(P, b)[0]
        ts[2].p['r0'] *= 1.2; b.clear()
        SM.buildStrandMesh(P, m, b)
        self.assertGreater(b.stats['restored'], 0)
        got = bits(m.data)
        SM.buildStrandMesh(P, m, None)
        self.assertEqual(got, bits(m.data))


class Tree(unittest.TestCase):
    @staticmethod
    def move(P, it, g):
        P.childrenOf(it.parent).remove(it.id)
        it.parent = g.id if g is not None else None
        P.childrenOf(it.parent).append(it.id); P.gen += 1

    def test_group_of_the_source_curve(self):
        """Addendum 6"""
        def two():
            P = project(); a = group(P, 'A'); b = group(P, 'B'); t, c = strand(P, a, at(0.0)); ready(P)
            return P, b, t, c
        for what, where in (('curve', 'B'), ('tube', 'A'), ('both', 'B')):
            with self.subTest(what):
                P, b, t, c = two()
                for it in {'curve': (c,), 'tube': (t,), 'both': (c, t)}[what]:
                    self.move(P, it, b)
                ready(P)
                self.assertEqual([g.name for g, _w, _k in CV.conversionPlan(P)], [where])
                self.assertEqual([(g.name, [x.id for x in w]) for g, w in E._meshes(P)], [(where, [c.id])])
                m = convert(P)[0]
                self.assertEqual((P.items[m.parent].name, m.srcStrands), (where, [t.id]))
                self.assertTrue(CONV.convertedHere(P, m))
                self.assertLessEqual({t.id, c.id}, {x.id for x in CONV.meshSources(P, m)})
                self.assertFalse(t.visible or c.visible)
        P, _b, t, c = two()
        self.move(P, c, None)
        self.assertEqual(([x.id for x in SM.outside(P)], CV.conversionPlan(P)), ([t.id], []))

    def test_a_flat_lock_moved(self):
        """Addendum 9: a flat lock and a plain curve in the group, the lock alone moved, the new group converted"""
        P = project(); a = group(P, 'A'); b = group(P, 'B')
        f = flat(P, a, at(0.0)); line(P, a, at(2.0))
        m = convert(P)[0]; CONV.confirmConversion(P)
        self.move(P, f, b); ready(P)
        self.assertTrue(CONV.convertedHere(P, m))                   # (the plain curve does not make it a copy)
        self.assertEqual([P.items[x.parent].name for x in convert(P)], ['B'])
        self.assertIn(m.id, P.conv['replaced'])

    def test_shift_d(self):
        """Addendum 9: a copied group's mesh stands over strands of its own"""
        P = project(); a = group(P, 'A'); strand(P, a, at(0.0)); flat(P, a, at(3.0))
        m = convert(P)[0]; CONV.confirmConversion(P)
        duplicate.duplicateSelection(P, [a.id], []); ready(P)
        copies = [x for x in P.of_type('mesh') if x is not m]
        mine = {x.id for x, c in SM.sources(P) if c.parent == copies[0].parent}
        self.assertEqual([set(x.srcStrands) for x in copies], [mine]); self.assertFalse(mine & set(m.srcStrands))
        self.assertNotEqual(copies[0].token, m.token)               # (the data of other strands to the session)
        self.assertEqual([CONV.convertedHere(P, x) for x in (m, *copies)], [True, True])
        for what in ('live', 'baked'):
            CONV.setView(P, what)
            self.assertEqual({y.visible for x, c in SM.sources(P) for y in (x, c)}, {what == 'live'})

    def test_shift_d_then_one_converted(self):
        """a copied group of strands alone; a strand of either made into walls by its button; the original alone converted:
        the copy's mesh stays"""
        for which in (0, 1):
            with self.subTest(which):
                P = project(); a = group(P, 'A'); strand(P, a, at(0.0)); m = convert(P)[0]; CONV.confirmConversion(P)
                duplicate.duplicateSelection(P, [a.id], []); ready(P)
                n = next(x for x in P.of_type('mesh') if x is not m); t = P.items[(m, n)[which].srcStrands[0]]
                self.assertTrue(SM.relinked(P, P.items[t.src], lambda: tube.convertTube(P, t))[0])
                P.settings.convChecked[:] = [a.id]
                convert(P); self.assertEqual(P.conv['replaced'], [m.id]); CONV.confirmConversion(P)
                self.assertIn(n.id, P.items)

    def test_copy_of_the_mesh_alone(self):
        """a strand that is not copied with the mesh stays the copy's"""
        P = project(); a = group(P, 'A'); strand(P, a, at(0.0)); m = convert(P)[0]; CONV.confirmConversion(P)
        duplicate.duplicateSelection(P, [m.id], [])
        n = next(x for x in P.of_type('mesh') if x is not m)
        self.assertEqual((n.srcStrands, n.token), (m.srcStrands, m.token))

    def test_copy_says_the_same(self):
        """the copy of a mesh alone keeps how it is laid out and how far it is from its curves, in the file too: converted
        again, the work on it stays"""
        P = project(); a = group(P, 'A'); strand(P, a, at(0.0)); wall(P, a, 3.0); m = convert(P)[0]; CONV.confirmConversion(P)
        m.away = [0.0, 1.0, 0.0, 0.0, -1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0]
        duplicate.duplicateSelection(P, [m.id], [])
        n = next(x for x in P.of_type('mesh') if x is not m)
        for x in (n, IO.load_project_text(IO.project_file_text(P)).items[n.id]):
            self.assertTrue(x.srcOrder['strands']); self.assertEqual((x.srcOrder, x.away), (m.srcOrder, m.away))
            self.assertIs(CONV.sameSources(x, m), True)

    def test_the_mesh_moved(self):
        """a mesh with strands moved out of every group, or to another one: nothing it is made from changed, and it is still
        built from its strands, in the same order"""
        for to in (None, 'B', 'late'):                              # ('late': below other strands of the mesh, with one of them)
            with self.subTest(to):
                P = project(); a = group(P, 'A'); s = group(P, 'S', a.id, tick=False); b = group(P, 'B', tick=False)
                late = group(P, 'Late', a.id, tick=False); strand(P, late, at(9.0))
                strand(P, s, at(0.0)); wall(P, a, 3.0); flat(P, a, at(6.0)); m = convert(P)[0]; was = bits(m.data); order = m.srcOrder
                grids = Signature.grids(P); sig = CONV.meshSignature(P, m, grids); self.assertIsNotNone(sig)
                self.move(P, m, {'B': b, 'late': late}.get(to))
                self.assertEqual(CONV.meshSignature(P, m, grids), sig)
                CONV.regenConversion(P, ready(P)); self.assertEqual((bits(m.data), m.srcOrder), (was, order))

    def test_dragged_out(self):
        """a strand of a pending mesh dragged out of every group stays in it, as a wall does; the next Convert leaves it
        out and shows it again"""
        for kind in ('tube', 'rib'):
            for confirmed in (False, True):
                with self.subTest(kind, confirmed=confirmed):
                    P = project(); a = group(P, 'A'); wall(P, a, 0.0)
                    t, c = strand(P, a, at(3.0)) if kind == 'tube' else (flat(P, a, at(3.0)),) * 2
                    m = convert(P)[0]; was = bits(m.data)
                    if confirmed:
                        CONV.confirmConversion(P)
                    self.move(P, c, None); T = ready(P)
                    if not confirmed:
                        CONV.regenConversion(P, T); self.assertEqual(bits(m.data), was)
                        CONV.confirmConversion(P)
                    self.assertFalse(c.visible)
                    n = convert(P)[0]; self.assertEqual(n.srcStrands, [])
                    CONV.confirmConversion(P)
                    self.assertTrue(t.visible and c.visible)
                    CONV.setView(P, 'baked'); self.assertTrue(t.visible and c.visible)

    def test_no_longer_a_strand(self):
        """a sub-group confirmed, its flat lock made into walls, the parent alone converted: one mesh"""
        P = project(); top = group(P, 'Top', tick=False); sub = group(P, 'Sub', top.id); f = flat(P, sub, at(0.0)); wall(P, sub, 6.0); wall(P, top, 3.0)
        m = convert(P)[0]; CONV.confirmConversion(P)
        f.rib = None; f.dirty = True; ready(P)                      # (the item is there, a plain curve)
        P.settings.convChecked[:] = [top.id]
        n = convert(P)[0]
        self.assertEqual(P.conv['replaced'], [m.id])
        CONV.confirmConversion(P); self.assertEqual([x.id for x in P.of_type('mesh')], [n.id])

    def test_empty_replacement(self):
        """Confirm keeps the mesh that was there only when nothing that was to replace it has a face"""
        P = project(); top = group(P, 'Top', tick=False); sub = group(P, 'Sub', top.id); far = group(P, 'Far')
        t, c = strand(P, sub, at(0.0)); fs = wall(P, far, 6.0)
        convert(P); CONV.confirmConversion(P)
        P.settings.convChecked[:] = [top.id, far.id]
        convert(P); self.assertEqual(len(P.conv['replaced']), 2)
        for x in fs:
            edit.deleteItem(P, x.id)
        CONV.regenConversion(P, ready(P)); CONV.confirmConversion(P)
        self.assertEqual({P.items[m.parent].name: bool(m.data.faces) for m in P.of_type('mesh')}, {'Top': True, 'Far': True})
        P.settings.convChecked[:] = [sub.id]; convert(P); CONV.confirmConversion(P)
        P.settings.convChecked[:] = [top.id]
        convert(P)
        edit.deleteItem(P, t.id); edit.deleteItem(P, c.id); CONV.regenConversion(P, ready(P)); CONV.confirmConversion(P)
        self.assertTrue(all(m.data.faces and m.visible for m in P.of_type('mesh')))   # (no mesh of Top without a face beside it)

    def test_words(self):
        """Addendum 10"""
        P = project(); a = group(P, 'A')
        self.assertEqual(CONV.startConversion(P, ready(P)), ([], CV.NO_WALLS)); self.assertIn('strands', CV.NO_WALLS)
        strand(P, a, at(0.0)); ready(P)
        self.assertEqual([g.name for g, _w, _k in CV.conversionPlan(P)], [g.name for g, _w in E._meshes(P)])
        self.assertEqual(E.convReaders(P, {a.id})[0], 1)
        from hairmesh.core import groups as G
        self.assertEqual(G.defaultsUsers(P), (0, 0, 1))             # (as with a wall in its place)


class Partners(unittest.TestCase):
    """the strands of the other groups: which of them shape a mesh"""
    def pair(self, ticked, own=False):
        """a wall in A, a flat lock in B that starts from it"""
        P = project(0.15); a = group(P, 'A'); b = group(P, 'B', tick=ticked)
        x = line(P, a, [(0, 2, 0), (.1, 1.4, .1), (0, .8, .2), (.1, .2, .3)]); y = line(P, a, [(.5, 2, 0), (.6, 1.4, .1), (.5, .8, .2), (.6, .2, .3)])
        curves.rebuild_dirty(P); WL.makeSurface(P, x, y)
        if own:
            strand(P, a, at(5.0), bend=0)
        f = flat(P, b, [(.35, 1.4, .1), (.45, 1.1, .5), (.55, .6, .7)], ends=[x.anchors[1], y.anchors[1]])
        ready(P)
        return P, a, b, f

    def test_not_converted(self):
        """a flat lock of a group that is not ticked changes no mesh"""
        for own in (False, True):
            with self.subTest(own=own):
                P, a, _b, f = self.pair(False, own); m = convert(P)[0]
                Q = copy.deepcopy(P); CONV.cancelConversion(Q); edit.deleteItem(Q, f.id)
                self.assertEqual(bits(m.data), bits(convert(Q)[0].data))
                grids = Signature.grids(P); s = CONV.meshSignature(P, m, grids)
                f.anchors[1].pos.x += 0.2; f.dirty = f.ribDirty = True; P.gen += 1; scene.settle(P)
                self.assertEqual(CONV.meshSignature(P, m, grids), s)

    def test_seam(self):
        """both ticked: the two meshes meet along the common trunk, as with the button; confirmed, they are up to date"""
        P, a, b, f = self.pair(True)
        ms = {m.parent: m for m in convert(P)}; _Q, want = by_button(P)
        for g in (a, b):
            self.assertEqual(shape(ms[g.id].data), shape(want[g.name].data))
        trunk = [p for p in ms[b.id].data.pos if p.y > 1.41]
        self.assertTrue(trunk)
        for p in trunk:
            self.assertLess(min(p.distanceTo(q) for q in ms[a.id].data.pos), 1e-3)
        grids = Signature.grids(P); was = {i: CONV.meshSignature(P, m, grids) for i, m in ms.items()}
        CONV.confirmConversion(P)
        self.assertEqual({i: CONV.meshSignature(P, m, grids) for i, m in ms.items()}, was)
        # A alone again, B's confirmed mesh staying beside it: A still meets it
        P.settings.convChecked[:] = [a.id]
        n = convert(P)[0]; self.assertEqual(bits(n.data), bits(ms[a.id].data)); CONV.confirmConversion(P)
        edit.deleteItem(P, f.id); P.gen += 1; ready(P)              # (the wall's mesh reads the lock)
        self.assertNotEqual(CONV.meshSignature(P, n, grids), was[a.id])
        self.assertNotEqual(bits(convert(P)[0].data), bits(n.data))

    def test_what_changes_nothing(self):
        """the edits beside a mesh that leave it as it is leave its signature"""
        def curve(P, g): line(P, g['A'], at(20.0))
        def sub(P, g): group(P, 'New', g['A'].id, tick=False)
        def strand_beside(P, g): strand(P, g['A'], at(20.0))
        def copied(P, g): duplicate.duplicateSelection(P, [g['A'].id], [])
        def guide(P, g): duplicate.makeGuide(P, None, [{'c': g['far'].id, 't': 0.5}])
        def defaults(P, g): P.settings.guideDefaults = {**(P.settings.guideDefaults or {}), 'density': 9}
        def tip(P, g): topology.addTips(P, [g['B'].id])
        for fn in (curve, sub, strand_beside, copied, guide, defaults, tip):
            with self.subTest(fn.__name__):
                P = project(); g = {n: group(P, n) for n in 'AB'}
                wall(P, g['A'], 0.0); strand(P, g['A'], at(3.0)); _t, g['far'] = strand(P, g['B'], at(9.0))
                m = next(m for m in convert(P) if m.parent == g['A'].id); CONV.confirmConversion(P)
                s = json.dumps(SM.strandSignature(P, m)); was = bits(m.data)
                fn(P, g); P.gen += 1; ready(P)
                self.assertEqual(json.dumps(SM.strandSignature(P, m)), s)
                Q = copy.deepcopy(P); n = Q.items[m.id]; SM.buildStrandMesh(Q, n, None)
                self.assertEqual(bits(n.data), was)


class Laid(unittest.TestCase):
    """fork.41's record of how a mesh is laid out, for its strands (conversion.sourceOrder, strandmesh.record)"""
    def model(self, first=0):
        """a wall, two strands in sub-groups and a flat lock that starts from the wall; `first`: the ids start later"""
        P = project(); P.uid += first; a = group(P, 'A'); s1 = group(P, 'S1', a.id, tick=False); s2 = group(P, 'S2', a.id, tick=False)
        _s, x, y = wall(P, s2, 0.0); t, c = strand(P, s1, at(3.0), bend=0); t2, _c2 = strand(P, a, at(5.0), profile='Triangle')
        mid = x.anchors[2].pos.clone().add(y.anchors[2].pos).multiplyScalar(0.5)
        f = flat(P, a, [mid.toArray(), (0.3, 0.3, 1.0), (0.3, -0.4, 1.4)], ends=[x.anchors[2], y.anchors[2]])
        ready(P)
        return P, a, (s1, s2), (x, y), t, c, t2, f

    @staticmethod
    def record(P):
        CONV.cancelConversion(P)
        return convert(P)[0]

    def test_names(self):
        P, a, _s, (x, y), t, c, t2, f = self.model(); m = self.record(P); o = m.srcOrder
        self.assertEqual([r[0] for r in o['of']], [t.id] * 4 + [m.srcSurfs[0], f.id] + [t2.id] * 3)
        self.assertEqual(o['of'][0], [t.id, f'{t.id}.0', f'{t.id}.1', 1]); self.assertEqual(o['of'][5], [f.id, f'{f.id}.0', f'{f.id}.1', 1])
        self.assertEqual(o['strands'], [[t.id, c.id, [t.profile]], [t2.id, t2.src, [t2.profile]], [f.id, f.id, [x.anchors[2].id, y.anchors[2].id]]])
        self.assertEqual({i for i, _a in o['curves']}, {x.id, y.id, c.id, t2.src, f.id})
        P.uid += 5000; self.record(P)                               # (what else the project was given since)
        line(P, a, at(20.0)); n = self.record(P)
        self.assertEqual(n.srcOrder, o); self.assertTrue(CONV.sameSources(n, m))
        text = IO.project_file_text(P); Q = IO.load_project_text(text)
        self.assertEqual(Q.items[n.id].srcOrder, o); self.assertEqual(IO.project_file_text(Q), text)

    def test_without_strands(self):
        """a mesh with no strand of its own says what fork.41 wrote, the one a flat lock starts from too"""
        P = project(); a = group(P, 'A'); b = group(P, 'B'); s, x, y = wall(P, a, 0.0)
        mid = x.anchors[1].pos.clone().add(y.anchors[1].pos).multiplyScalar(0.5)
        f = flat(P, b, [mid.toArray(), (0.3, 0.3, 1.0), (0.3, -0.4, 1.4)], ends=[x.anchors[1], y.anchors[1]])
        ms = {m.parent: m for m in convert(P)}
        whole = lambda c: [c.id, [k.id for k in c.anchors]]
        self.assertEqual(ms[a.id].srcOrder, {'of': [[s.id, x.id, y.id, 1]], 'curves': [whole(x), whole(y)]})
        self.assertEqual({i: k for i, k in ms[b.id].srcOrder['curves']}, {f.id: whole(f)[1], x.id: whole(x)[1][:2], y.id: whole(y)[1][:2]})   # (the trunks)

    def test_same(self):
        def radius(P, t, c, *_): t.p['r0'] *= 1.3
        def rotation(P, t, c, *_): t.p['rot0'] = 90
        def corner(P, t, c, *_): t.profile[2][0] += 0.4
        def wider(P, t, c, *_): t.profile[:] = [[q[0] * 1.3, q[1] * 1.3] for q in t.profile]
        def three(P, t, c, *_): tube.ownProfs(t)[2][:] = [[q[0] * 0.5, q[1] * 0.5] for q in t.profile]
        def anchor(P, t, c, *_): c.anchors.insert(2, edit.newAnchor(P, c.anchors[1].pos.clone().lerp(c.anchors[2].pos, 0.5)))
        def bend(P, t, c, *_): c.anchors[1].pos.x += 0.1
        def twice(P, t, c, *_): edit.reverseCurves(P, [c]); edit.reverseCurves(P, [c])
        def renamed(P, t, c, *_): t.name = 'Else'
        def lock(P, t, c, f, *_): f.rib['smooth'] = 0.0
        def listed(P, t, c, f, xy, subs):                           # (the flat lock before the strand of the same group in the tree: the locks are made first anyway)
            ch = P.items[f.parent].children; ch.remove(f.id); ch.insert(0, f.id)
        for fn in (radius, rotation, corner, wider, three, anchor, bend, twice, renamed, lock, listed):
            with self.subTest(fn.__name__):
                P, _a, subs, xy, t, c, _t2, f = self.model(); was = copy.copy(self.record(P))
                fn(P, t, c, f, xy, subs)
                for k in P.curves():
                    k.dirty = True
                P.gen += 1
                self.assertIs(CONV.sameSources(self.record(P), was), True)

    def test_other(self):
        """as many vertices and the same faces may come out, of other parts: not the same"""
        def replaced(P, t, *_): pts = t.profile; pts.pop(1); pts.insert(2, [0.2, 0.5])   # (a point deleted, another added)
        def next_corner(P, t, *_): t.profile[:] = t.profile[1:] + t.profile[:1]
        def turned_round(P, t, *_): t.profile[:] = t.profile[::-1]
        def another(P, t, *_): t.profile[:] = tube.builtinProfile('Diamond')
        def reverse(P, t, c, *_): edit.reverseCurves(P, [c])
        def reverse_lock(P, t, c, f, *_): edit.reverseCurves(P, [f])
        def trunk(P, t, c, f, xy, _s): edit.reverseCurves(P, [xy[0]])
        def ends(P, t, c, f, *_): f.rib['ends'].reverse()
        def order(P, t, c, f, xy, subs):
            ch = P.items[subs[0].parent].children; ch.remove(subs[0].id); ch.insert(ch.index(subs[1].id) + 1, subs[0].id)
        def container(P, t, c, f, xy, subs): subs[1].labels = {'container': True}
        def source(P, t, c, *_): t.src = line(P, P.items[c.parent], at(3.0)).id
        for fn in (replaced, next_corner, turned_round, another, reverse, reverse_lock, trunk, ends, order, container, source):
            with self.subTest(fn.__name__):
                P, _a, subs, xy, t, c, _t2, f = self.model(); was = copy.copy(self.record(P))
                fn(P, t, c, f, xy, subs)
                for k in P.curves():
                    k.dirty = True; k.ribDirty = True
                P.gen += 1
                m = self.record(P)
                self.assertEqual((m.srcSurfs, m.srcStrands), (was.srcSurfs, was.srcStrands))   # (the ids do not say it)
                self.assertIs(CONV.sameSources(m, was), False)

    def test_order_of_the_strands(self):
        """two strands of one group change places in the tree: the same mesh, for they are made in the order of the file; one
        goes to a sub-group: its walls come first now"""
        for profile in ('Quad', None):
            for sub in (False, True):
                with self.subTest(profile, sub=sub):
                    P = project(); a = group(P, 'A'); s = group(P, 'S', a.id, tick=False)
                    c1, c2 = ((strand(P, a, at(x), bend=0)[1] if profile else flat(P, a, at(x))) for x in (0.0, 3.0))
                    m = convert(P)[0]; was = copy.copy(m); CONV.confirmConversion(P)
                    if sub:
                        a.children.remove(c2.id); s.children.append(c2.id); c2.parent = s.id
                    else:
                        a.children.remove(c1.id); a.children.insert(a.children.index(c2.id) + 1, c1.id)
                    P.gen += 1; n = convert(P)[0]
                    self.assertEqual((n.srcStrands, n.data.faces), (was.srcStrands[::-1], was.data.faces))
                    self.assertEqual(bits(n.data) == bits(was.data), not sub); self.assertIs(CONV.sameSources(n, was), not sub)

    def test_mirror(self):
        """what lies in the mirror plane has no image: another part there gives the image to another part"""
        def strips(P, g, kind, xs):
            out = []
            for x in xs:
                pts = [(x, 2 - 0.5 * i, 0.2) for i in range(4)]
                if kind == 'flat':
                    c = flat(P, g, pts); c.rib['view'] = [1.0, 0.0, 0.0]; c.rib['tip'] = 0.0; out.append([c])
                else:
                    e = [line(P, g, pts), line(P, g, [(x, y, 0.7) for x, y, _z in pts])]; curves.rebuild_dirty(P); WL.makeSurface(P, *e); out.append(e)
            return out

        def put(P, cs, x):
            for c in cs:
                for a in c.anchors:
                    a.pos.x = x
                c.dirty = c.ribDirty = True
            P.gen += 1
        for kind in ('flat', 'wall'):
            for weld in (False, True):
                with self.subTest(kind, weld=weld):
                    P = project(); g = group(P, 'A'); g.sym = {'on': True, 'axis': 'x', 'weld': weld}
                    one, two = strips(P, g, kind, (0.0, -1.0))
                    P.S.center.x = 0.0; m = convert(P)[0]; was = copy.copy(m); n = len(m.data.pos) // 3
                    self.assertEqual(m.srcOrder['mirror'], [[n, 2 * n]])
                    Q = IO.load_project_text(IO.project_file_text(P)); self.assertEqual(Q.items[m.id].srcOrder, m.srcOrder)
                    CONV.confirmConversion(P)
                    put(P, two, -1.2); near = convert(P)[0]; self.assertIs(CONV.sameSources(near, was), True)
                    CONV.cancelConversion(P)
                    put(P, one, -1.0); put(P, two, 0.0); other = convert(P)[0]
                    self.assertEqual((other.data.faces, other.srcOrder['of']), (was.data.faces, was.srcOrder['of']))   # (nothing else says it)
                    self.assertIs(CONV.sameSources(other, was), False)
                    old = copy.copy(was); old.srcOrder = {k: v for k, v in was.srcOrder.items() if k != 'mirror'}   # (fork.41's)
                    self.assertIsNone(CONV.sameSources(near, old)); self.assertIsNone(CONV.sameSources(old, near))
        P = project(); g = group(P, 'A'); strand(P, g, at(1.0)); self.assertNotIn('mirror', convert(P)[0].srcOrder)
        g.sym = {'on': True, 'axis': 'x'}; P.gen += 1; m = convert(P)[0]
        self.assertEqual(m.srcOrder['mirror'], [[0, len(m.data.pos) // 2]])

    def test_other_end_first(self):
        """a wall whose rows take the way of the flat lock that starts at its end, from another group: turned over by a
        mirrored edit, it has the faces it had, its vertices from the other end"""
        P = project(0.15); a = group(P, 'A'); b = group(P, 'B'); wd = 0.33
        pts = [(-0.31, 2 - 1.6 * k / 3, -0.69 + 0.1 * k) for k in range(4)]
        e = [line(P, a, pts), line(P, a, [(x + wd, y, z) for x, y, z in pts])]; curves.rebuild_dirty(P)
        WL.makeSurface(P, *e).p['segs'] = 1
        x, y, z = pts[-1]; x += wd / 2
        f = flat(P, b, [(x, y, z + 0.1), (x, y - 0.4, z + 0.6), (x + 0.1, y - 1, z + 0.9)], ends=[c.anchors[-1] for c in e])
        for k, r in zip(f.rib['k'].values(), (0, 3, -30)):          # (turned: the lock ends up the other way about)
            k['r'] = r
        line(P, None, [(-4, 2, -2), (4, 0, 2)]); P = IO.load_project_text(IO.project_file_text(P))
        def again():
            """converted again with nothing changed: not made again, the record stays"""
            CONV.confirmConversion(P); had = {m.parent: m for m in P.of_type('mesh')}
            CONV.startConversion(P, ready(P), reuse=lambda m: (had[m.parent].data, False, had[m.parent].token, had[m.parent].srcOrder))
            for m in map(P.items.get, P.conv['entries']):
                self.assertEqual(m.srcOrder, had[m.parent].srcOrder); self.assertIs(CONV.sameSources(m, had[m.parent]), True)
            return had
        convert(P); was = again(); CONV.confirmConversion(P)
        z0 = P.S.center.z
        for q in {q.id: q for c in P.curves() for q in c.anchors}.values():
            q.pos.z = 2 * z0 - q.pos.z
        for c in P.curves():
            c.dirty = c.ribDirty = True
        P.gen += 1; P.rev += 1
        new = {m.parent: m for m in convert(P)}; u, v = was[a.id], new[a.id]
        self.assertEqual(u.data.faces, v.data.faces)
        self.assertGreater(max(abs(p.y - q.y) for p, q in zip(u.data.pos, v.data.pos)), 1.0)
        self.assertIsNone(CONV.sameSources(v, u))                   # (moved: made again)
        self.assertIn('-', u.srcOrder['of'][0]); self.assertNotIn('-', v.srcOrder['of'][0])
        again()

    def test_one_row_of_faces(self):
        """a lock of one row of faces turned over begins at its other end: the side is its grid's, not a wall's"""
        said = []
        for bulge in (0.4, -0.4):
            P = project(); a = group(P, 'A')
            line(P, None, [(-4, 2, -2), (4, 0, 2)]); e = [line(P, a, [(x, 1.8, 0.8), (x, 1.3, 0.9)]) for x in (0.5, 0.9)]; curves.rebuild_dirty(P)
            WL.makeSurface(P, *e).p.update(segs=2, b2on=True, b2segs=2, bulge=bulge)
            P = IO.load_project_text(IO.project_file_text(P)); said.append(convert(P)[0])
        u, v = said
        self.assertEqual(u.data.faces, v.data.faces)
        self.assertGreater(max(abs(p.y - q.y) for p, q in zip(u.data.pos, v.data.pos)), 0.3)
        self.assertIsNone(CONV.sameSources(v, u))
        old = copy.deepcopy(u if '-' in u.srcOrder['of'][0] else v)   # (fork.41 and 42 wrote no mark: only what did not move is safe)
        new = copy.deepcopy(old); old.srcOrder['of'][0].remove('-')
        self.assertIsNone(CONV.sameSources(new, old)); self.assertIs(CONV.sameSources(new, new), True)
        root = v if new.srcOrder['of'] == u.srcOrder['of'] else u; self.assertIn('+', root.srcOrder['of'][0])
        self.assertIsNone(CONV.sameSources(root, old))              # (nor what says nothing and is turned to the usual way)
        new.srcOrder['of'][0][3] += 1; self.assertIs(CONV.sameSources(new, old), False)

    def test_far_curve_of_the_lock(self):
        """a flat lock on two curves of a closed lock of another group: every curve of that lock places its rows"""
        P = project(0.25); a = group(P, 'A'); b = group(P, 'B')
        cs = [line(P, a, [(x, 2 - 0.5 * k, z) for k in range(4)]) for x, z in ((0, 0), (0.6, 0), (0.6, 0.6), (0, 0.6))]; curves.rebuild_dirty(P)
        for i in range(4):
            WL.makeSurface(P, cs[i], cs[(i + 1) % 4])
        f = flat(P, b, [(0.3, 1.0, -0.1), (0.3, 0.5, -0.5), (0.3, 0.0, -0.7)], ends=[cs[0].anchors[2], cs[1].anchors[2]])
        m = {m.parent: m for m in convert(P)}[b.id]; grids = Signature.grids(P); sig = CONV.meshSignature(P, m, grids)
        self.assertEqual(SM.roster(P, [m], {f.id}), {f.id})
        q = cs[2].anchors[1].pos; q.x += 0.2; q.y -= 0.2; cs[2].dirty = True; P.gen += 1
        self.assertNotEqual(CONV.meshSignature(P, m, Signature.grids(P)), sig)
        self.assertIn(cs[2].id, SM._reach(P, m, SM.sources(P)))

    def test_attached_end(self):
        """a strand whose end is attached to a wall of another group reads that curve, not the far one of the wall"""
        P = project(0.25); a = group(P, 'A'); b = group(P, 'B'); wall(P, a, 1.0); s = P.surfaces()[0]; t, c = strand(P, b, at(0.0), bend=0)
        c.anchors[0].att = Attachment(c=s.a, t=0.5); c.dirty = True
        m = {m.parent: m for m in convert(P)}[b.id]; r = SM._reach(P, m, SM.sources(P))
        self.assertIn(s.a, r); self.assertNotIn(s.b, r)
        P.items[s.b].anchors[0] = P.items[s.a].anchors[0]    # (the far one shares an anchor with it: reached)
        self.assertIn(s.b, SM._reach(P, m, SM.sources(P)))

    def test_mirror_reused(self):
        """a mesh not built again keeps the images it was built with, also when its data was read from a file"""
        for make in (lambda P, g: strand(P, g, at(1.0)), lambda P, g: wall(P, g, 1.0)):
            P = project(); g = group(P, 'A'); g.sym = {'on': True, 'axis': 'x'}; make(P, g); m = convert(P)[0]; CONV.confirmConversion(P)
            for said in (m.srcOrder, {k: v for k, v in m.srcOrder.items() if k != 'mirror'}):
                got = dataclasses.replace(m.data, mirrored=None), True, m.token, said; T = ready(P)
                CONV.startConversion(P, T, reuse=lambda _m: got)
                self.assertEqual(P.items[P.conv['entries'][0]].srcOrder, said)

    def test_glued_corners(self):
        """two corners glued along the whole strand are one edge: which two is in the names"""
        got = []
        for i, j in ((0, 1), (2, 3)):
            P = project(); t, _c = strand(P, group(P, 'A'), at(0.0), bend=0); t.profile[j] = list(t.profile[i])
            got.append([r[1:3] for r in convert(P)[0].srcOrder['of']])
        self.assertEqual(len(got[0]), len(got[1])); self.assertNotEqual(got[0], got[1])

    def test_reused(self):
        """a mesh not built again keeps the order it was built with, and no copy of the project is made for it"""
        P, *_ = self.model(); m = convert(P)[0]; got = m.data, m.symBaked, m.token, m.srcOrder; CONV.confirmConversion(P)
        T = ready(P)
        for was, want in ((got, m.srcOrder), ((*got[:3], None), None), (got[:3], None)):
            b = SM.StrandBuilder()
            CONV.startConversion(P, T, reuse=lambda _m: was, strands=b)
            n = P.items[P.conv['entries'][0]]
            self.assertEqual((n.srcOrder, b.stats['copies']), (want, 0)); self.assertIs(n.data, m.data)

    def test_away(self):
        """a drag tells a mesh from its curves as it does once the strands are walls"""
        from hairmesh.core.mat4 import Quat
        for lock_alone in (False, True):
            for what in ('mesh', 'curves', 'one', *(() if lock_alone else ('group',))):   # (a lock dragged alone leaves its trunk; made walls, it takes it along)
                got = []
                for walls_ in (False, True):
                    P = project(); a = group(P, 'A'); b = group(P, 'B') if lock_alone else a; _s, x, y = wall(P, a, 0.0)
                    mid = x.anchors[2].pos.clone().add(y.anchors[2].pos).multiplyScalar(0.5)
                    f = flat(P, b, [mid.toArray(), (0.3, 0.3, 1.0), (0.3, -0.4, 1.4)], ends=[x.anchors[2], y.anchors[2]])
                    ready(P)
                    if walls_:
                        rib.ribConvert(P, f)
                    m = next(m for m in convert(P) if m.parent == b.id); CONV.confirmConversion(P)
                    cs = [c.id for c in CONV.sourceCurves(P, m)] if walls_ or not lock_alone else [f.id, x.id, y.id]
                    ids = {'group': [b.id], 'mesh': [m.id], 'curves': cs, 'one': cs[:1]}[what]
                    st = edit.startGizmo(P, edit.gizmoTargets(P, ids), 'rotate')
                    edit.bakeMeshes(P, st, edit.gizmoMatrix(st, st.pos, Quat().setFromAxisAngle(V3(0, 1, 0), 0.5), V3(1, 1, 1)))
                    got.append(m.away and [round(v, 9) + 0.0 for v in m.away])
                with self.subTest(what, lock_alone=lock_alone):
                    self.assertEqual(got[0], got[1]); self.assertEqual(got[0] is None, what in ('group', 'one'))


class Panel(unittest.TestCase):
    """what the Conversion panel says of a setting against what it does to the mesh"""
    @staticmethod
    def models():
        for strands_in, walls_in in (('Sub', 'A'), ('A', 'Sub'), ('A', 'A'), ('Sub', 'Sub')):
            for late in (False, True):
                P = project(); a = group(P, 'A'); g = {'A': a}
                if not late:
                    g['Sub'] = group(P, 'Sub', a.id, tick=False)
                elif walls_in == 'Sub':
                    continue
                _s, x, y = wall(P, g[walls_in], 0.0)
                if late:
                    g['Sub'] = group(P, 'Sub', a.id, tick=False)
                mid = x.anchors[2].pos.clone().add(y.anchors[2].pos).multiplyScalar(0.5)
                flat(P, g[strands_in], [mid.toArray(), (0.3, 0.3, 1.0), (0.3, -0.4, 1.4)], ends=[x.anchors[2], y.anchors[2]])
                for h in g.values():
                    h.conv = {'mergeTrunks': True, 'mergeDist': 0.1}
                ready(P)
                yield f'strand in {strands_in}, wall in {walls_in}, {late}', P, g

    def test_merge(self):
        acts = 0
        for name, P, g in self.models():
            base = bits(convert(copy.deepcopy(P))[0].data)
            for h in g.values():
                with self.subTest(name, group=h.name):
                    Q = copy.deepcopy(P); Q.items[h.id].conv['mergeTrunks'] = False
                    changes = bits(convert(Q)[0].data) != base
                    self.assertEqual(bool(E.mergeReaders(P, {h.id})), changes)
                    self.assertEqual(E.mergeWhy(P, h) is None, changes); acts += changes
        self.assertGreater(acts, 5)
        # a lone strand: one lock, nothing to merge
        P = project(); a = group(P, 'A'); strand(P, a, at(0.0)); ready(P)
        self.assertEqual((E.mergeReaders(P, {a.id}), E.mergeWhy(P, a)[0]), (0, 'one'))

    def test_order(self):
        """the walls and strands in the order the copy of the project takes them"""
        P = project(); a = group(P, 'A'); s = group(P, 'Sub', a.id, tick=False)
        wall(P, a, 0.0); t, _c = strand(P, a, at(3.0)); f = flat(P, a, at(5.0)); own, _c = strand(P, a, at(7.0), step=0.2)
        t2, _c = strand(P, s, at(9.0)); wall(P, s, 11.0); late = group(P, 'Late', a.id, tick=False); wall(P, late, 13.0); wall(P, a, 15.0)
        ready(P)
        b = SM.StrandBuilder(); b.build(P)
        by = {i: SM.curveOf(P, P.items[k]).id for k, (_e, ws, _k) in b.made.items() for i in ws}
        real = list(dict.fromkeys(by.get(x.id, x.id) for x in CV.collect(b.Q, a.id, {a.id}, ['surface'])))
        self.assertEqual([x.id for x in E._meshes(P)[0][1]], real)
        self.assertEqual(len(real), 8); self.assertTrue({t.id, f.id, own.id, t2.id} <= set(b.made))

    def test_order_of_the_groups(self):
        """a sub-group moved after a wall: another lock comes first, the mesh takes its settings, the signature says so"""
        _name, P, g = next(self.models()); g['A'].conv['mergeTrunks'] = False
        m = convert(P)[0]; was = bits(m.data); grids = Signature.grids(P); s = CONV.meshSignature(P, m, grids)
        g['A'].children.remove(g['Sub'].id); g['A'].children.append(g['Sub'].id); P.gen += 1
        self.assertNotEqual(CONV.meshSignature(P, m, grids), s)
        CONV.regenConversion(P, ready(P)); self.assertNotEqual(bits(m.data), was)

    def test_gradual(self):
        for name, make, acts in (('Quad', lambda P, g: strand(P, g, at(0.0), bend=0), True), ('flat', lambda P, g: flat(P, g, at(0.0)), False)):
            with self.subTest(name):
                P = project(); a = group(P, 'A'); make(P, a); ready(P); got = []
                for mode in ('point', 'gradual'):
                    a.conv = {**(a.conv or {}), 'tipMode': mode}
                    Q = copy.deepcopy(P); got.append(bits(convert(Q)[0].data))
                self.assertEqual((got[0] != got[1], E.gradualActs(P, {a.id})), (acts, acts))


class Eyes(unittest.TestCase):
    """Addendum 7"""
    def test_live_baked_cancel(self):
        P, _top, _sub, s, t, f, v, out = mixed()
        x = tube.newExtra(P, t, 'noise'); x.visible = False; y = tube.newExtra(P, t, 'thick'); c = P.items[t.src]
        mine = (t, c, f, v, s)

        def seen():
            self.assertEqual((x.visible, y.visible, out.visible), (False, True, True))
            return {i.visible for i in mine}
        m = convert(P)[0]
        self.assertEqual((seen(), CONV.viewOf(P)), ({False}, 'baked'))
        CONV.setView(P, 'live'); self.assertEqual((seen(), m.visible), ({True}, False))
        CONV.setView(P, 'baked'); self.assertEqual((seen(), m.visible), ({False}, True))
        CONV.cancelConversion(P); self.assertEqual(seen(), {True})

    def test_a_mesh_without_the_list(self):
        """an older version's mesh, or a file that went through one: Baked leaves the strands, Live brings hidden ones back"""
        P, _top, _sub, s, t, f, v, _out = mixed()
        m = convert(P)[0]; CONV.confirmConversion(P)
        CONV.setView(P, 'live'); m.srcStrands = []
        CONV.setView(P, 'baked')
        self.assertEqual((t.visible, f.visible, v.visible, s.visible, CONV.viewOf(P)), (True, True, True, False, 'baked'))
        for i in (t, f, v):
            i.visible = False
        self.assertEqual({i.id for i in CONV.hiddenStrands(P)}, {t.id, f.id, v.id})
        CONV.setView(P, 'live')
        self.assertTrue(t.visible and f.visible and v.visible and s.visible)

    def test_apply_symmetry(self):
        P = project(); g = group(P, 'A'); t, _c = strand(P, g, at(1.0))
        convert(P); CONV.confirmConversion(P)
        g.sym = {'on': True, 'axis': 'x'}
        for m in P.of_type('mesh'):
            m.symBaked = False
        mg, _msg = symmetry.applySymmetry(P, g); ready(P)
        n = next(x for x in P.of_type('mesh') if x.parent == mg.id)
        t2 = next(x for x in P.tubes() if x is not t)
        self.assertEqual(n.srcStrands, [t2.id])
        CONV.setView(P, 'live'); self.assertEqual((t2.visible, P.items[t2.src].visible, n.visible), (True, True, False))
        CONV.setView(P, 'baked'); self.assertEqual((t2.visible, P.items[t2.src].visible, n.visible), (False, False, True))


    def test_cancel_over_a_confirmed_one(self):
        """converted again, a view used or not, the file reopened or not, then Cancel: as with walls in their place, and
        without a view used what was on screen before"""
        def run(make, view, use, reopened):
            P = project(); g = group(P, 'A'); mine = make(P, g)
            m = convert(P)[0]; CONV.confirmConversion(P); CONV.setView(P, view)
            was = m.visible, {x.visible for x in mine}
            convert(P)
            if use:
                CONV.setView(P, use)
            if reopened:
                P = clone(P); CONV.restoreConv(P)
            CONV.cancelConversion(P)
            return was, (P.items[m.id].visible, {P.items[x.id].visible for x in mine})
        for view in ('baked', 'live'):
            for use in (None, 'live', 'baked'):
                for reopened in (False, True):
                    with self.subTest(view, use=use, reopened=reopened):
                        was, now = run(lambda P, g: (*strand(P, g, at(0.0)), flat(P, g, at(3.0))), view, use, reopened)
                        self.assertEqual(now, run(lambda P, g: wall(P, g, 0.0), view, use, reopened)[1])
                        if use is None:
                            self.assertEqual(now, was)

    def test_partly_empty_replacement(self):
        """a mesh replaced by two, one of them without a face: the other one covers it, so it goes"""
        P = project(); top = group(P, 'Top'); sub = group(P, 'Sub', top.id, tick=False); t, c = strand(P, top, at(0.0)); strand(P, sub, at(3.0))
        m = convert(P)[0]; CONV.confirmConversion(P)
        P.settings.convChecked[:] = [top.id, sub.id]; ready(P); convert(P)
        self.assertEqual(P.conv['replaced'], [m.id])
        edit.deleteItem(P, t.id); edit.deleteItem(P, c.id); CONV.regenConversion(P, ready(P)); CONV.confirmConversion(P)
        self.assertNotIn(m.id, P.items)
        self.assertTrue(next(x for x in P.of_type('mesh') if x.parent == sub.id).data.faces)

    def test_apply_symmetry_flat(self):
        """the mirror of a flat lock is one, of the mirrored shape: turned, seen from anywhere, extruded, branched"""
        for axis in 'xyz':
            for kind in ('flat', 'ext', 'branch'):
                if kind == 'branch' and axis != 'x':
                    continue
                with self.subTest(kind, axis=axis):
                    P = project(); g = group(P, 'A'); ends = None; pts = at(1.5, 1.0)
                    if kind == 'branch':
                        _s, a, b = wall(P, g, 1.2); ends = [a.anchors[1], b.anchors[1]]
                        pts = [a.anchors[1].pos.clone().add(b.anchors[1].pos).multiplyScalar(0.5).toArray(), (1.6, 0.3, 1.0), (1.7, -0.4, 1.4)]
                    f = flat(P, g, pts, ends=ends, ext=kind == 'ext')
                    for i, a in enumerate(f.anchors):
                        f.rib['k'][str(a.id)] = {'w': 0.12 + 0.03 * i, 'r': 35 - 20 * i}
                    f.rib['view'] = [0.4, -0.3, 0.8]; f.rib['offL'] = [0.04] * MASK_N; f.rib['offR'] = [0.01] * MASK_N; f.ribDirty = True
                    ready(P); g.sym = {'on': True, 'axis': axis}
                    mg, _msg = symmetry.applySymmetry(P, g); P.settings.convChecked[:] = [g.id, mg.id]
                    ms = {m.parent: m for m in convert(P)}
                    self.assertEqual(len(ms[mg.id].srcStrands), 1)
                    k = 'xyz'.index(axis); mid = getattr(P.S.center, axis)

                    def key(p):
                        p = p.toArray(); return tuple(round(v, 7) + 0.0 for v in p)

                    def flip(p):
                        p = p.toArray(); p[k] = 2 * mid - p[k]; return tuple(round(v, 7) + 0.0 for v in p)

                    def faces(d, at_, step):
                        out = []
                        for q in d.faces:
                            q = [at_(d.pos[i]) for i in q][::step]; i = q.index(min(q)); out.append(tuple(q[i:] + q[:i]))
                        return sorted(out)
                    self.assertEqual(faces(ms[mg.id].data, key, 1), faces(ms[g.id].data, flip, -1))

    def test_apply_symmetry_confirmed_flat(self):
        """the mirror mesh of a confirmed one is made from the mirrored lock"""
        P = project(); g = group(P, 'A'); f = flat(P, g, at(1.0)); convert(P); CONV.confirmConversion(P)
        g.sym = {'on': True, 'axis': 'x'}
        for m in P.of_type('mesh'):
            m.symBaked = False
        mg, _msg = symmetry.applySymmetry(P, g); ready(P)
        n = next(x for x in P.of_type('mesh') if x.parent == mg.id)
        f2 = next(c for c in P.curves() if c is not f)
        self.assertTrue(SM.isStrand(f2)); self.assertEqual(n.srcStrands, [f2.id])
        CONV.setView(P, 'live'); self.assertTrue(f2.visible)
        CONV.setView(P, 'baked'); self.assertFalse(f2.visible)


class Button(unittest.TestCase):
    """Addendum 8: Convert to Curves & Walls by its own button, with meshes made from the strand around"""
    def press(self, P, t):
        c = P.items[t.src] if t.type == 'tube' else t
        made, _msg = SM.relinked(P, c, lambda: tube.convertTube(P, t) if t.type == 'tube' else rib.ribConvert(P, c))
        self.assertTrue(made)
        ready(P)

    def test_while_pending(self):
        P, _top, _sub, _s, t, f, v, _out = mixed()
        m = convert(P)[0]; before = shape(m.data)
        self.press(P, t); self.press(P, f)
        self.assertEqual((m.srcStrands, len(m.srcSurfs)), ([v.id], 1 + 4 + 1))
        CONV.regenConversion(P, ready(P))
        self.assertEqual(shape(m.data), before)
        CONV.setView(P, 'baked'); self.assertFalse(any(x.visible for x in P.surfaces()))
        CONV.cancelConversion(P); self.assertTrue(all(x.visible for x in P.surfaces()))

    def test_hidden_under_the_mesh(self):
        """the walls of a hidden strand whose mesh is on screen would lie on it: hidden too, and Live / Cancel show them"""
        for kind in ('tube', 'rib'):
            for confirmed in (False, True):
                for view in ('baked', 'live'):
                    with self.subTest(kind, confirmed=confirmed, view=view):
                        P = project(); a = group(P, 'A'); t = strand(P, a, at(0.0))[0] if kind == 'tube' else flat(P, a, at(0.0)); convert(P)
                        if confirmed:
                            CONV.confirmConversion(P)
                        CONV.setView(P, view); had = set(P.items); self.press(P, t)
                        new = [x for x in P.items.values() if x.id not in had and x.type in ('curve', 'surface') and not (x.type == 'curve' and x.junc)]
                        self.assertEqual(({x.type for x in new}, {x.visible for x in new}, CONV.viewOf(P)), ({'curve', 'surface'}, {view == 'live'}, view))
                        if not confirmed:
                            CONV.cancelConversion(P)
                        else:
                            CONV.setView(P, 'live')
                        self.assertEqual({x.visible for x in new}, {True})

    def test_after_confirm_then_the_parent(self):
        P = project(); top = group(P, 'Top', tick=False); sub = group(P, 'Sub', top.id); t, _c = strand(P, sub, at(0.0))
        m = convert(P)[0]; CONV.confirmConversion(P)
        self.press(P, t)
        self.assertEqual((m.srcStrands, len(m.srcSurfs)), ([], 4))
        P.settings.convChecked[:] = [top.id]
        n = convert(P)[0]
        self.assertEqual(P.conv['replaced'], [m.id])
        CONV.confirmConversion(P)
        self.assertEqual([x.id for x in P.of_type('mesh')], [n.id])

    def test_no_face_replaces_nothing(self):
        P = project(); g = group(P, 'A'); t, c = strand(P, g, at(0.0))
        m = convert(P)[0]; CONV.confirmConversion(P); had = bits(m.data)
        n = convert(P)[0]
        self.assertEqual(P.conv['replaced'], [m.id])
        edit.deleteItem(P, t.id); edit.deleteItem(P, c.id)
        CONV.regenConversion(P, ready(P))
        self.assertFalse(n.data.faces)
        self.assertEqual(CONV.adoptions(P), {})
        CONV.confirmConversion(P)
        self.assertEqual([x.id for x in P.of_type('mesh')], [m.id])
        self.assertEqual((bits(m.data), m.visible, m.pending), (had, True, False))


class Time(unittest.TestCase):
    def test_forty(self):
        P = project(0.3); g = group(P, 'A')
        for i in range(40):
            strand(P, g, at(1.5 * (i % 8), 1.5 * (i // 8), n=5), profile='Circle', bend=15)
        T = ready(P); t0 = time.perf_counter()
        CONV.startConversion(P, T); t1 = time.perf_counter() - t0
        print(f'\n40 strands: {t1:.2f} s, {len(P.of_type("mesh")[0].data.faces)} faces')
        self.assertLess(t1, 15)                                     # (the target is 5 s: room for a loaded machine)


def plain():
    """models without strands, for test_no_strand_as_before: everything Convert, Confirm and Cancel make of them"""
    def show(P):
        for m in P.of_type('mesh'):
            print(m.name, hashlib.sha256(json.dumps(bits(m.data)).encode()).hexdigest(), CONV.meshSignature(P, m, {s.id: 1 for s in P.surfaces()}))
            m.token = None
            if m.srcOrder:
                m.srcOrder = {k: v for k, v in m.srcOrder.items() if k != 'mirror'}   # (fork.43's: test_mirror)
        print(P.uid, P.gen, P.rev, json.dumps(P.conv), [g.conv for g in P.groups()])
        print(IO.project_file_text(P))
    for sym in (None, {'on': True, 'axis': 'x'}):
        P = project(); top = group(P, 'Top'); sub = group(P, 'Sub', top.id, tick=False); far = group(P, 'Other')
        wall(P, top, 0.3); wall(P, sub, 2.0); wall(P, far, 5.0); line(P, far, at(8.0)); line(P, None, at(9.0))
        top.sym = sym
        CONV.startConversion(P, ready(P)); show(P)
        CONV.setView(P, 'live'); CONV.setView(P, 'baked'); CONV.confirmConversion(P); show(P)
        P.curves()[0].anchors[1].pos.x += 0.1; P.curves()[0].dirty = True
        CONV.startConversion(P, ready(P)); show(P); CONV.cancelConversion(P); show(P)


if __name__ == '__main__':
    if '--plain' in sys.argv:
        plain()
    else:
        unittest.main(verbosity=1)
