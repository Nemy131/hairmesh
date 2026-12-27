# SPDX-License-Identifier: GPL-3.0-or-later
"""The speed work after fork.45 changes no bit: the functions written out on scalars or numpy arrays, and whole random
projects (their previews' plans, row tables and converted meshes), against the same code before it. Without bpy:
"<Blender 5.3>/5.3/python/bin/python.exe" -X utf8 tests/test_speed_exact.py

HM_BASE: a folder with fork.45's `hairmesh` package; without it only what the code still has in both forms is compared."""
import importlib
import importlib.util
import math
import os
from pathlib import Path
import random
import sys
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
BASE = os.environ.get('HM_BASE')


def package(folder, name):
    """the `hairmesh` package of `folder` under another name"""
    f = Path(folder) / 'hairmesh'
    spec = importlib.util.spec_from_file_location(name, f / '__init__.py', submodule_search_locations=[str(f)])
    m = importlib.util.module_from_spec(spec); sys.modules[name] = m; spec.loader.exec_module(m)
    return name


NEW = 'hairmesh'
OLD = package(BASE, 'hairmesh_base') if BASE else None
mod = lambda pkg, name: importlib.import_module(f'{pkg}.core.{name}')


def bits(x):
    """a value to compare bit for bit: floats by their hex (a NaN is a NaN, -0.0 is not 0.0), an int as the double it is"""
    if isinstance(x, bool) or x is None or isinstance(x, str):
        return x
    if isinstance(x, (int, float)):
        return float(x).hex()
    if hasattr(x, 'z'):
        return bits(x.x), bits(x.y), bits(x.z)
    if isinstance(x, dict):
        return [(bits(k), bits(v)) for k, v in x.items()]
    if isinstance(x, (set, frozenset)):
        return sorted(x)
    return [bits(v) for v in x]


SPECIAL = [0.0, -0.0, math.nan, math.inf, -math.inf, 1e-200, 1e200]


def outcome(fn):
    try:
        return fn()
    except Exception as e:                                          # (the same error counts as the same)
        return 'raised', type(e).__name__


class Case(unittest.TestCase):
    maxDiff = 400

    def both(self, fn, n, seed):
        """fn(package, random.Random) gives the same in both packages, n times"""
        if OLD is None:
            self.skipTest('HM_BASE is not set')
        errors = {}
        for i in range(n):
            a = bits(outcome(lambda: fn(OLD, random.Random(seed * 100003 + i)))); b = bits(outcome(lambda: fn(NEW, random.Random(seed * 100003 + i))))
            if a != b:
                self.fail(f'case {i}: {str(a)[:180]} != {str(b)[:180]}')
            if isinstance(a, list) and a[:1] == ['raised']:
                errors[a[1]] = errors.get(a[1], 0) + 1
        self.assertLessEqual(sum(errors.values()), n * .1, errors)  # (nearly every case is one that works)


def cloud(pkg, r, n, size=1.0, odd=0.0, twice=0.15):
    """n points of a walk: some twice, some coordinates -0.0, and with `odd` a few that are no numbers"""
    V = mod(pkg, 'vec3').Vec3; out = []; p = [r.uniform(-size, size) for _ in range(3)]
    for _ in range(n):
        if out and r.random() < twice:
            q = r.choice(out[-3:]); out.append(V(q.x, q.y, q.z)); continue
        p = [x + r.gauss(0, size / 5) for x in p]
        c = [r.choice(SPECIAL) if r.random() < odd else r.choice((0.0, -0.0)) if r.random() < 0.05 else x for x in p]
        out.append(V(*c))
    return out


class Functions(Case):
    def test_polylines(self):
        def one(pkg, r):
            G = mod(pkg, 'geom'); P = cloud(pkg, r, r.randint(2, 40), odd=r.choice((0, 0, 0.02)))
            return G.polyLen(P), G.resample(P, r.randint(2, 50))
        self.both(one, 400, 1)

    def test_vectors(self):
        def one(pkg, r):
            a, b = cloud(pkg, r, 2, odd=0.1, twice=0); d = a.distanceTo(b)
            return d, a.clone().normalize(), mod(pkg, 'js').js_or(r.choice((0, 0.0, -0.0, math.nan, 2, 2.5, None, '', 'a', True)), 7)
        self.both(one, 2000, 2)

    def test_box(self):
        self.both(lambda pkg, r: (lambda b: (b.min, b.max))(mod(pkg, 'raycast').Box3().setFromPoints(cloud(pkg, r, r.randint(0, 9), odd=0.05))), 500, 3)

    def test_frames(self):
        """sharp and opposite turns, points twice, first normal along the curve"""
        def one(pkg, r):
            T = mod(pkg, 'tube'); P = mod(pkg, 'edit').new_project(); pts = cloud(pkg, r, r.randint(2, 30), odd=r.choice((0, 0, 0.01)))
            if r.random() < 0.3:
                pts = pts + pts[::-1]
            if r.random() < 0.2:
                V = mod(pkg, 'vec3').Vec3; pts = [V(0.0, float(i % 3), 0.0) for i in range(len(pts))]
            return [(f.p, f.T, f.N, f.B) for f in T.framesAlong(P, pts)]
        self.both(one, 400, 4)

    def test_turns(self):
        def one(pkg, r):
            R = mod(pkg, 'rows'); pts = cloud(pkg, r, r.randint(3, 40)); n = len(pts)
            L = [0.0]
            for a, b in zip(pts, pts[1:]):
                L.append(L[-1] + a.distanceTo(b))
            return R.bendSteps(pts, L, 0.3, [r.uniform(.05, .4) for _ in range(n)], [r.choice((0, .5)) for _ in range(n)], [1] * n, r.uniform(1, 40)), \
                mod(pkg, 'tube').bendSections(pts, sorted(r.random() for _ in range(7)))
        self.both(one, 300, 5)

    def test_rounding(self):
        def one(pkg, r):
            S = mod(pkg, 'sections'); x = r.choice((r.uniform(-9, 9), r.randint(-9, 9) / 2, r.randint(-9, 9) / 2 + r.uniform(-3e-9, 3e-9), r.uniform(-1e12, 1e12), *SPECIAL))
            return S.bRound(x), S.bFloor(x)
        self.both(one, 5000, 6)

    def test_detail(self):
        """tubes of 3 to 9 curves with dents, forks, folds, a spine that stands still, no numbers"""
        def one(pkg, r):
            M = mod(pkg, 'model'); V = mod(pkg, 'vec3').Vec3; C = r.randint(3, 9); N = r.choice((8, 40, 160))
            dent = r.randrange(C) if r.random() < 0.5 else -1; fork = r.random() < 0.3; still = r.random() < 0.1; odd = r.choice((0, 0, 0, 0.0005)); wob = r.choice((0, .02, .2))
            Ps = []
            for c in range(C):
                P = []
                for i in range(N):
                    s = i / (N - 1); a = 2 * math.pi * (c - (1 if fork and c == 1 and s < .5 else 0)) / C; q = .3 * (1 - .7 * s) * (.4 if c == dent and .3 < s < .6 else 1) * (1 + r.uniform(-wob, wob))
                    z = 0.0 if still and s < .3 else 3 * s
                    v = [q * math.cos(a) + .4 * math.sin(2 * s), q * math.sin(a), z]
                    P.append(V(*(r.choice(SPECIAL) if r.random() < odd else x for x in v)))
                Ps.append(P)
            sp = []
            for i in range(N):
                m = V(0.0, 0.0, 0.0)
                for P in Ps:
                    m.add(P[i])
                sp.append(m.divideScalar(C))
            cs = [M.Curve(id=c + 1, type='curve', name='', anchors=[]) for c in range(C)]
            L = mod(pkg, 'rowbase').Lock(cs=cs, Ps=Ps, sp=sp, rad=.3, para=r.random() < .5)
            d = mod(pkg, 'detail').lockDetail(L)
            return d and [d[k] for k in ('d', 'w', 's', 'sps', 't', 'extra', 'dev', 'concEx')]
        # (the sign of a zero in these is read by nothing: every one goes through a comparison or a product added to 1)
        zero = lambda x: [zero(v) for v in x] if isinstance(x, (list, tuple)) else 0.0 if isinstance(x, float) and x == 0 else x
        self.both(lambda pkg, r: (lambda d: d and [zero(d[0]), zero(d[1]), zero(d[2]), d[3], d[4], d[5], zero(d[6]), zero(d[7])])(one(pkg, r)), 260, 7)

    def test_weld(self):
        """points nearer and farther than eps, in many parts, with lock tips that weld within their own part alone"""
        def one(pkg, r):
            S = mod(pkg, 'surfaces'); M = mod(pkg, 'model'); V = mod(pkg, 'vec3').Vec3; eps = r.choice((.1, .02, .5)); odd = r.choice((0, 0, .02)); datas = []
            for _ in range(r.randint(1, 4)):
                pos = [V(*(r.choice(SPECIAL[:5]) if r.random() < odd else r.randint(-4, 4) * .1 + r.choice((0, 0, r.uniform(-.06, .06))) for _ in range(3))) for _ in range(40)]
                datas.append(M.MeshData(pos=pos, faces=[r.sample(range(40), r.choice((3, 4))) for _ in range(30)]))
            info = r.choice((None, S.WeldInfo(), S.WeldInfo(alone=lambda p: p.x > .1)))
            m = S.mergeWeld(datas, eps, info)
            return m.pos, m.faces, info and (info.vmap, [(k, list(v)) for k, v in info.vsrc.items()], info.fsrc)
        self.both(one, 250, 8)

    def test_holes(self):
        """grids with faces missing, rings, and vertices where several holes meet"""
        def one(pkg, r):
            C = mod(pkg, 'convert'); w = r.randint(3, 9); h = r.randint(3, 9); pos = cloud(pkg, r, w * h, twice=0); closed = r.random() < .4
            faces = [[k * w + j, k * w + (j + 1) % w, (k + 1) * w + (j + 1) % w, (k + 1) * w + j] for k in range(h - 1) for j in range(w if closed else w - 1)]
            faces = [f if r.random() < .9 else f[:3] for f in faces if r.random() < .8]
            keep = {i for i in range(w * h) if r.random() < .1}
            return C.closeSmallHoles(faces, lambda i: i not in keep, r.choice((4, 6, 8))), C.fillHoles(faces, pos, keep)
        self.both(one, 300, 9)

    def test_slivers(self):
        """dropSliverFaces on strips one over the other (sewAnchorSeams, mergeTrunks: the projects below)"""
        def one(pkg, r):
            C = mod(pkg, 'convert'); M = mod(pkg, 'model'); V = mod(pkg, 'vec3').Vec3; pos = []; faces = []
            for s in range(r.randint(2, 4)):                        # strips side by side, their loops at other heights
                n = r.randint(4, 12); o = len(pos); shift = r.uniform(-.05, .05)
                for k in range(n):
                    s *= r.choice((1, 0)); pos += [V(s + shift * .2, 3 * k / (n - 1), 0.0), V(s + 1 + r.uniform(-.02, .02), 3 * k / (n - 1), r.uniform(-.01, .01))]
                faces += [[o + 2 * k, o + 2 * k + 1, o + 2 * k + 3, o + 2 * k + 2] for k in range(n - 1)]
            d = M.MeshData(pos=pos, faces=faces)
            e = C.dropSliverFaces(d, .3)
            return e.pos, e.faces
        self.both(one, 150, 10)

    def test_names(self):
        """the number of a new item, whatever the names are"""
        def one(pkg, r):
            E = mod(pkg, 'edit'); P = E.new_project()
            for _ in range(r.randint(0, 8)):
                E.addItem(P, r.choice(('group', 'curve')), None).name = r.choice(('Curve 7', 'Curve 12\n', 'x\nCurve 99', 'Curve 3 ', 'curve 40', 'Curve 0012', 'Group 5', '', 'Curve ', 'Curve 1\nCurve 50'))
            return E.nextNumber(P, 'curve')
        self.both(one, 600, 11)


# ---------------- whole projects ----------------

def scene(pkg, r):
    """a random project: walls sharing curves (trunks, forks, closed locks), modifiers with and without Bend Angle and own
    profiles, Extras, round and smoothed curves, a guide, detail"""
    E = mod(pkg, 'edit'); T = mod(pkg, 'tube'); W = mod(pkg, 'walls'); K = mod(pkg, 'curves'); V = mod(pkg, 'vec3').Vec3
    P = E.new_project(); P.settings.step = r.choice((.15, .25, .4)); P.settings.dev = r.choice((0, .3, 1))

    def line(g, x, y, n=5, amp=.15, share=()):
        c = E.makeCurve(P, g.id); c.anchors = list(share)
        for i in range(len(share), n):
            c.anchors.append(E.newAnchor(P, V(x + amp * math.sin(i * 1.7) + r.uniform(-.03, .03), y + r.uniform(-.1, .1) + .1 * i, 2.0 - .5 * i)))
        c.round = r.choice((None, 0, .5, 1)); c.fair = r.choice((None, 0, .7))
        return c
    for gi in range(r.randint(1, 3)):
        g = E.addItem(P, 'group', None); P.settings.convChecked.append(g.id); y = gi * 3.0
        kind = r.choice(('strip', 'tube', 'fork'))
        if kind == 'strip':
            cs = [line(g, x * .5, y, r.randint(3, 6)) for x in range(r.randint(2, 5))]; pairs = list(zip(cs, cs[1:]))
        elif kind == 'tube':
            n = r.randint(3, 5); cs = [line(g, .4 * math.cos(2 * math.pi * k / n), y + .4 * math.sin(2 * math.pi * k / n)) for k in range(n)]; pairs = list(zip(cs, cs[1:] + cs[:1]))
        else:
            a = line(g, 0, y, 6); b = line(g, .6, y, 6); t = line(g, 1.2, y, 6); u = line(g, 1.6, y + .5, 6, share=t.anchors[:3]); v = line(g, 2.2, y + .5, 6); pairs = [(a, b), (b, t), (u, v)]
        for a, b in pairs:
            s = W.makeSurface(P, a, b)
            s.p.update({'segs': r.choice((1, 2, 3)), 'bulge': r.choice((0, .2, -.1)), 'flip': r.random() < .2, 'clean': r.random() < .2})
            if r.random() < .3:
                s.p['tfade'] = .4
        for k in range(r.randint(0, 3)):
            c = line(g, 5 + k, y, r.randint(2, 6), r.choice((.1, .5))); K.rebuild_dirty(P)
            t = T.newTube(P, c, T.builtinProfile(r.choice(('Quad', 'Diamond', 'Circle'))))
            t.p = {**t.p, 'r1': r.choice((.05, .15)), 'rot2': r.choice((0, 90)), 'bend': r.choice((0, 0, 8, 15, 40))}
            if r.random() < .3:
                T.ownProfs(t)[2] = [[x * .5, y_ * 1.3] for x, y_ in t.profile]
            if r.random() < .4:
                T.newExtra(P, t, r.choice(('twist', 'curl', 'noise', 'thick')))
    return P


def built(pkg, r):
    P = scene(pkg, r); T = mod(pkg, 'tube'); S = mod(pkg, 'scene'); R = mod(pkg, 'rows'); C = mod(pkg, 'conversion'); I = mod(pkg, 'hairmesh_io')
    S.settle(P); out = []
    for t in P.tubes():
        m, wrote = T.rebuildTube(P, t); p = T.tubePlan(P, t)
        out.append((m and (m.pos, m.faces, m.colors), wrote, t.cl, p and (p.loops, p.faces, p.fs, p.fr, p.state), T.tubeRows(P, t)))
    ctx = R.buildRowTables(P); tables = [(k, v.rows, v.comp.cent) for k, v in ctx.T.items()]
    said = C.startConversion(P, ctx.T)[1]
    ms = [(m.name, m.data.pos, m.data.faces) for m in P.of_type('mesh') if m.data is not None]
    sig = [C.meshSignature(P, m, {s.id: 1 for s in P.surfaces()}) for m in P.of_type('mesh')]
    return out, tables, said, ms, sig, I.project_json_text(I.project_to_dict(P))


class Projects(Case):
    def test_projects(self):
        self.both(built, int(os.environ.get('HM_CASES', 60)), 20)

    def test_no_case_is_an_error(self):
        """the projects above are built, not refused"""
        for i in range(8):
            out = built(NEW, random.Random(20 * 100003 + i))
            self.assertTrue(out[1])


class TwoForms(Case):
    """what the code has in two forms: the plain one and the fast one"""
    def test_sections(self):
        S = mod(NEW, 'sections'); used = 0
        for i in range(60):
            r = random.Random(i); P = scene(NEW, r); mod(NEW, 'scene').settle(P)
            for t in list(P.tubes()):
                made = mod(NEW, 'tube')._convertTube(P, t)[0]
                if not made:
                    continue
                mod(NEW, 'scene').settle(P); sec = S.lockSecs(made)
                if sec is None:
                    continue
                for n in (2, 40, 160, 333):
                    a = []; b = []; memo = {}
                    fast = S.resampleParallel(made, n, sec, a, memo); used += memo['A'] is not None
                    with patch.object(S, '_plain', lambda q: False):
                        slow = S.resampleParallel(made, n, sec, b)
                    self.assertEqual((bits(fast), bits(a)), (bits(slow), bits(b)))
        self.assertGreater(used, 50)

    def test_held(self):
        M = mod(NEW, 'strandmesh'); n = [0, 0]
        for i in range(60):
            r = random.Random(1000 + i); P = scene(NEW, r); cs = P.curves()
            for c in cs:                                            # ends attached to other curves, stretches along others
                if r.random() < .1:
                    c.anchors[0].att = mod(NEW, 'model').Attachment(c=r.choice(cs).id, t=.5)
                if r.random() < .1:
                    h = r.choice(cs); c.path = [[h.id, 0, 0]]
            holders = M._holders(P)
            for c in cs:
                a = bool(M._held(P, c)); n[a] += 1
                self.assertEqual(a, bool(M._held(P, c, holders)))
        self.assertTrue(n[0] and n[1], n)


if __name__ == '__main__':
    unittest.main(verbosity=2)
