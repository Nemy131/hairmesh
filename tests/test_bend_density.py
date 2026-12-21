# SPDX-License-Identifier: GPL-3.0-or-later
"""fork.40: Bend Angle curvature-based loop density, plan/Convert parity, caching, persistence and edits.

Run without bpy using Blender's bundled Python:
    python -X utf8 tests/test_bend_density.py
"""
import copy
import json
import math
from pathlib import Path
import random
import sys
import unittest
from unittest.mock import patch                                     # fork.40:

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(1, str(Path(__file__).resolve().parent))

import bend_baseline
import test_symmetry_extras                                         # fork.40:
from tube_baseline import SHAPES
from hairmesh.core import (anchorbrush, crowntool, curves, duplicate, edit, groups, hairmesh_io as IO,
                           model, modifier, raycast, rows, scene, scissors, sections, selection, surfaces,
                           symmetry, topology, tube, tubeanchor, walls, weld)
from hairmesh.core.convert import mirrorPt
from hairmesh.core.js import clamp, js_max, js_or
from hairmesh.core.scene import settle
from hairmesh.core.vec3 import V3

PX = 0.0417 / 165
SCREEN_PTS = [(-1500, 420), (-900, 200), (0, 158), (780, 327), (1327, 1020), (1180, 1100)]
ASYM_PROFILE = [[-1.0, -0.35], [0.4, -0.5], [1.0, 0.1], [0.2, 0.7], [-0.8, 0.2]]
GLUED_PROFILE = [[-1.0, -0.35], [1.0, -0.35], [1.0, -0.35], [0.5, 0.4], [-0.5, 0.4]]
_UNSET = object()
SYM_NOISE_TOL = 1e-9                                                # fork.40: BEND_EPS level — a discrete flip shows up at >= 1e-6, round-off amplification stays far below


def xyz(q):
    return (float(q.x).hex(), float(q.y).hex(), float(q.z).hex())


def screen_points(pts=SCREEN_PTS, dx=0.0, dz=0.0):
    return [V3(0.3 + dx + x * PX, 1.2 - y * PX, 0.2 + dz) for x, y in pts]


def make_lock(pts, profile='Circle', closed=False, extras=(), bend=_UNSET, dev=None, **p):
    """Build (P, group, curve, modifier) for one lock; bend=_UNSET omits the 'bend' key."""
    P = edit.new_project()
    g = edit.addItem(P, 'group', None)
    if dev is not None:
        g.conv = {'dev': dev}
    c = edit.makeCurve(P, g.id)
    c.anchors = [edit.newAnchor(P, q.clone() if hasattr(q, 'clone') else V3(*q)) for q in pts]
    c.closed = closed
    curves.rebuild_dirty(P)
    prof = [list(q) for q in profile] if isinstance(profile, (list, tuple)) else tube.builtinProfile(profile)
    t = tube.newTube(P, c, prof)
    if bend is not _UNSET:
        t.p = {**t.p, 'bend': bend}
    if p:
        t.p = {**t.p, **p}
    for kind, xp, mask in extras:
        x = tube.newExtra(P, t, kind)
        x.p = {**x.p, **xp}
        if mask is True:
            n = len(x.mask)
            x.mask = [((i * 7) % 11) / 10 if kind == 'mask' else ((i * 7) % 11 - 5) / 10 for i in range(n)]
        elif isinstance(mask, (list, tuple)):
            x.mask = list(mask)
    return P, g, c, t


def screen_lock(bend=15.0, profile='Circle', closed=False, extras=(), dev=None, dx=0.0, dz=0.0, **p):
    """Circle strand matching design section 10."""
    r = 45 * PX
    kw = dict(r0=r, r1=r, r2=r, rRef=r, tipLen=0.35)
    kw.update(p)
    return make_lock(screen_points(dx=dx, dz=dz), profile=profile, closed=closed, extras=extras,
                     bend=bend, dev=dev, **kw)


def convert_and_rows(P, t):
    """Run real Convert + settle + buildRowTables on a deep copy of P.
    Re-runs buildRowTables when legacy Tip migration marks ctx.STALE_CURVES (matching live.row_tables)."""
    Q = copy.deepcopy(P)
    old_surfs = {s.id for s in Q.surfaces()}
    made, _msg = tube.convertTube(Q, Q.items[t.id])
    curves.rebuild_dirty(Q)
    for g in Q.guides():
        g.dirty = True
    settle(Q)
    ctx = rows.buildRowTables(Q)
    if ctx.STALE_CURVES:                                            # fork.40: Fix 1 — match live.row_tables Tip migration pass
        ctx = rows.buildRowTables(Q, changed=sorted(scene.spread_changed(Q, sorted(ctx.STALE_CURVES))), ctx=ctx)
    surfs = [s for s in Q.surfaces() if s.id not in old_surfs]
    return Q, made, surfs, ctx


def add_screen_disc(P, density=2.5, priority=0.4):
    """Add a NURBS disc perpendicular to screen_lock around P2 (x=0.3, y~1.16, z=0.2)."""
    gd = duplicate.makeDisc(P, V3(0.3, 1.01, 0.2), V3(1.0, 0.0, 0.0), 0.30, 0.05)
    gd.p['density'] = density
    gd.p['priority'] = priority
    curves.rebuild_dirty(P)
    settle(P)
    return gd


def max_row_gap(ctx, made):
    """Maximum consecutive row spacing across the spine and every edge of `made`."""
    best = 0.0
    cent = ctx.T[made[0].id].comp.cent
    for a, b in zip(cent, cent[1:]):
        best = max(best, a.distanceTo(b))
    for e in made:
        rs = ctx.T[e.id].rows
        for a, b in zip(rs, rs[1:]):
            best = max(best, a.distanceTo(b))
    return best


def legacy_resample_parallel(cs, n, sec):
    """Pre-fork.40 resampleParallel using linear scan in where(), for bit-exact bisect parity."""
    per = []
    for c in cs:
        out = []
        for s in c.samples:
            while len(out) <= s.seg:
                out.append(None)
            if out[s.seg] is None:
                out[s.seg] = []
            out[s.seg].append(s.p)
        for si, Pp in enumerate(out):
            if Pp is None:
                continue
            nx = out[si + 1] if si + 1 < len(out) else None
            if nx:
                Pp.append(nx[0])
        segs = []
        for Pp in out:
            if Pp is None:
                segs.append(None)
                continue
            L = [0]
            for i in range(1, len(Pp)):
                L.append(L[i - 1] + Pp[i].distanceTo(Pp[i - 1]))
            segs.append((Pp, L))
        C = [0]
        for g in segs:
            if g is not None:
                C.append(C[len(C) - 1] + g[1][len(g[1]) - 1])
        per.append((segs, C, [sec.get(a.id) for a in c.anchors]))

    def where(q, s):
        S = q[2]
        k = 0
        while k < len(S) - 2 and S[k + 1] < s:
            k += 1
        return k, clamp((s - S[k]) / js_or(S[k + 1] - S[k], 1), 0, 1)

    def length(q, s):
        k, t = where(q, s)
        C = q[1]
        return C[k] + t * (C[k + 1] - C[k])

    def at(g, t):
        Pp, L = g
        if len(Pp) < 2:
            return Pp[0].clone()
        d = t * L[len(L) - 1]
        j = 0
        while j < len(Pp) - 2 and L[j + 1] < d:
            j += 1
        sl = L[j + 1] - L[j]
        return Pp[j].clone().lerp(Pp[j + 1], clamp((d - L[j]) / sl, 0, 1) if sl > 0 else 0)

    S = per[0][2]
    s0 = S[0]
    s1 = S[len(S) - 1]
    K = js_max(400, n * 4)
    Ls = [0]
    Ss = [s0]
    for i in range(1, K + 1):
        s = s0 + (s1 - s0) * i / K
        Ss.append(s)
        acc = 0
        for q in per:
            acc = acc + length(q, s)
        Ls.append(acc / len(per))
    tot = js_or(Ls[K], 1e-9)
    out = [[] for _ in cs]
    j = 0
    for i in range(n):
        d = tot * i / (n - 1)
        while j < K - 1 and Ls[j + 1] < d:
            j += 1
        s = Ss[j] + (Ss[j + 1] - Ss[j]) * clamp((d - Ls[j]) / js_or(Ls[j + 1] - Ls[j], 1), 0, 1)
        for ci, q in enumerate(per):
            k, t = where(q, s)
            out[ci].append(at(q[0][k], t))
    return out


class BendAngleCore(unittest.TestCase):
    def test_a_bend_of(self):
        """Merge condition 5 / parameter validation: bendOf defaults, clamping and invalid inputs."""
        self.assertEqual(tube.bendOf({}), 15.0)
        self.assertEqual(tube.bendOf(None), 15.0)
        self.assertEqual(tube.bendOf({'bend': None}), 15.0)
        self.assertEqual(tube.bendOf({'bend': 0}), 0.0)
        self.assertEqual(tube.bendOf({'bend': 0.0}), 0.0)
        self.assertEqual(math.copysign(1.0, tube.bendOf({'bend': -0.0})), 1.0)
        for bad in ('7', '15', True, False, [], float('nan'), math.inf, -math.inf, 10**400):
            with self.subTest(bad=bad):
                self.assertEqual(tube.bendOf({'bend': bad}), 15.0)
        self.assertEqual(tube.bendOf({'bend': 120}), 90.0)
        self.assertEqual(tube.bendOf({'bend': -5}), 0.0)
        self.assertEqual(tube.bendOf({'bend': 22.5}), 22.5)

    def test_bend_extreme_loop_steps(self):
        P, _, _, t = screen_lock(profile='Quad')
        expected = tube.tubePlan(P, t).fs
        for step in (5e-324, 10**309, 1e-12, 1e-300, math.inf, math.nan, -1, True, 'bad', None, 1e308):
            with self.subTest(step=step):
                P, _, c, t = screen_lock(profile='Quad', step=step)
                self.assertLessEqual(tube.bendRingCount(P, t, c), 640)
                plan = tube.tubePlan(P, t)
                self.assertLessEqual(len(plan.loops), rows.BEND_CAP)
                if step != 1e308:
                    self.assertEqual(plan.fs, expected)
                self.assertIsNotNone(tube.rebuildTube(P, t)[0])
                _, made, _, ctx = convert_and_rows(P, t)
                self.assertEqual(len(made), 4)
                self.assertEqual(len(ctx.T[made[0].id].rows), len(plan.loops))

    def test_b_zero_baseline_and_persistence(self):
        """Merge conditions 5 & 7: explicit bend=0 matches fork.39 baseline bit-for-bit; IO `bd` round-trip."""
        want = json.loads(bend_baseline.DATA.read_text(encoding='utf8'))
        got = bend_baseline.everything()
        self.assertEqual(set(got), set(want))
        for case in want:
            with self.subTest(case=case):
                self.assertEqual(got[case], want[case])

        # Legacy fork.39 save (no 'bd' key): loads with bend == 0, re-saves identically, stays off in buildRowTables.
        P0, _g0, _c0, t0 = screen_lock(bend=0)
        made0, _ = tube.convertTube(P0, t0)
        self.assertTrue(all(e.bend == 0 for e in made0))
        settle(P0)
        # Canonicalize once through load_project_text so load=True fixups (S, conv) are settled.
        legacy_text = IO.project_file_text(IO.load_project_text(IO.project_file_text(P0)))
        raw0 = json.loads(legacy_text)
        for item in raw0['items']:
            if item['type'] == 'curve':
                self.assertNotIn('bd', item)
        reloaded0 = IO.load_project_text(legacy_text)
        self.assertTrue(all(c.bend == 0 for c in reloaded0.curves()))
        self.assertEqual(IO.project_file_text(reloaded0), legacy_text)
        settle(reloaded0)
        ctx0 = rows.buildRowTables(reloaded0)
        self.assertEqual(ctx0.BEND_STATE, {})

        # Sanitization of malformed 'bd' values on load.
        for bad_bd, expect in (('7', 0.0), (-5, 0.0), (True, 0.0), (None, 0.0), (120, 90.0)):
            mut = json.loads(legacy_text)
            for item in mut['items']:
                if item['type'] == 'curve':
                    item['bd'] = bad_bd
                    break
            Qbad = IO.project_from_dict(mut, load=False)
            first_curve = next(c for c in Qbad.curves())
            self.assertEqual(first_curve.bend, expect)

        # Converted bend=15 edges write 'bd' and reload with identical bend.
        P15, _g15, _c15, t15 = screen_lock(bend=15.0)
        made15, _ = tube.convertTube(P15, t15)
        self.assertTrue(all(e.bend == 15.0 for e in made15))
        text15 = IO.project_file_text(P15)
        raw15 = json.loads(text15)
        curve_items = [it for it in raw15['items'] if it['type'] == 'curve']
        self.assertEqual(len(curve_items), len(made15))
        self.assertTrue(all(it.get('bd') == 15.0 for it in curve_items))
        reloaded15 = IO.load_project_text(text15)
        self.assertTrue(all(c.bend == 15.0 for c in reloaded15.curves()))

    def test_c_bend_sections_counterexample_and_straight(self):
        """Merge condition 2: bendSections solves the non-monotone counterexample within cap 160 and ratio 3."""
        cl = [V3(min(i, 477), max(0, i - 477), 0) for i in range(481)]
        fr = [470 * i / (156 * 480) for i in range(157)] + [479.1 / 480, 1.0]
        res = tube.bendSections(cl, fr, cap=160)
        self.assertEqual(len(res), 160)
        self.assertTrue(all(a < b for a, b in zip(res, res[1:])))
        for f in fr:
            self.assertIn(f, res)
        widths = [b - a for a, b in zip(res, res[1:])]
        max_ratio = max(max(a / b, b / a) for a, b in zip(widths, widths[1:]))
        self.assertLessEqual(max_ratio, 3.0 + 1e-9)

        # Straight centre line without turns -> fr unchanged.
        straight_cl = [V3(0.0, float(i), 0.0) for i in range(100)]
        straight_fr = [0.0, 0.25, 0.6, 1.0]
        self.assertEqual(tube.bendSections(straight_cl, straight_fr), straight_fr)

        # Unsatisfiable budget (no room for any extra section) -> fr unchanged.
        self.assertEqual(tube.bendSections(cl, fr, cap=len(fr)), fr)

    def test_d_three_states_and_mandatory_max_gap(self):
        """Merge conditions 1 & 3: 'on', 'none', 'off' state split, c.bend=0 on 'off', and no skipped max-gap fill."""
        # 1) 'on' state on screen strand.
        P15, _g15, _c15, t15 = screen_lock(bend=15.0)
        P0, _g0, _c0, t0 = screen_lock(bend=0.0)
        plan15 = tube.tubePlan(P15, t15)
        self.assertIsNotNone(plan15)
        self.assertEqual(plan15.state, 'on')
        self.assertEqual(plan15.bend, 15.0)
        _Q15, made15, _s15, ctx15 = convert_and_rows(P15, t15)
        _Q0, made0, _s0, ctx0 = convert_and_rows(P0, t0)
        for e in made15:
            self.assertEqual(e.bend, 15.0)
            self.assertEqual(ctx15.BEND_STATE.get(e.id), 'on')
        for e in made0:
            self.assertEqual(e.bend, 0.0)
            self.assertNotIn(e.id, ctx0.BEND_STATE)
        self.assertGreater(len(ctx15.T[made15[0].id].rows), len(ctx0.T[made0[0].id].rows))

        # 2) 'none' state on 3-point straight strand (both default dev and group conv dev=0).
        straight_pts = screen_points([(0, 0), (0, 1500), (0, 3000)])
        r = 45 * PX
        for dev in (None, 0):
            with self.subTest(state='none', dev=dev):
                Ps15, _gs15, _cs15, ts15 = make_lock(straight_pts, profile='Circle', bend=15.0, dev=dev,
                                                     r0=r, r1=r, r2=r, rRef=r, tipLen=0.35)
                Ps0, _gs0, _cs0, ts0 = make_lock(straight_pts, profile='Circle', bend=0.0, dev=dev,
                                                 r0=r, r1=r, r2=r, rRef=r, tipLen=0.35)
                pl_s = tube.tubePlan(Ps15, ts15)
                self.assertIsNotNone(pl_s)
                self.assertEqual(pl_s.state, 'none')
                _Qs15, ms15, _ss15, ctxs15 = convert_and_rows(Ps15, ts15)
                _Qs0, ms0, _ss0, ctxs0 = convert_and_rows(Ps0, ts0)
                for e in ms15:
                    self.assertEqual(ctxs15.BEND_STATE.get(e.id), 'none')
                if dev == 0:
                    self.assertLessEqual(len(ctxs15.T[ms15[0].id].rows), len(ctxs0.T[ms0[0].id].rows))

        # 3) 'off' state on dense Curls strand (> 385 rows even at bend 0).
        curl_pts = screen_points([(0, 0), (0, 2000), (0, 4000)])
        curl_ex = (('curl', {'d0': 4, 'd1': 4, 'd2': 4, 'd3': 4}, False),)
        Pc15, _gc15, _cc15, tc15 = make_lock(curl_pts, profile='Circle', extras=curl_ex, bend=15.0,
                                             r0=r, r1=r, r2=r, rRef=r, step=0.002)
        Pc0, _gc0, _cc0, tc0 = make_lock(curl_pts, profile='Circle', extras=curl_ex, bend=0.0,
                                         r0=r, r1=r, r2=r, rRef=r, step=0.002)
        pl_c = tube.tubePlan(Pc15, tc15)
        self.assertIsNotNone(pl_c)
        self.assertEqual(pl_c.state, 'off')
        self.assertEqual(pl_c.bend, 0.0)
        _Qc15, mc15, _sc15, ctxc15 = convert_and_rows(Pc15, tc15)
        _Qc0, mc0, _sc0, ctxc0 = convert_and_rows(Pc0, tc0)
        self.assertGreater(len(ctxc0.T[mc0[0].id].rows), rows.BEND_CAP)
        self.assertEqual(len(mc15), len(mc0))
        for e15, e0 in zip(mc15, mc0):
            self.assertEqual(e15.bend, 0.0)
            self.assertNotIn(e15.id, ctxc15.BEND_STATE)
            self.assertEqual([xyz(p) for p in ctxc15.T[e15.id].rows], [xyz(p) for p in ctxc0.T[e0.id].rows])
        self.assertEqual(max_row_gap(ctxc15, mc15), max_row_gap(ctxc0, mc0))

        # Also verify buildRowTables itself reports 'off' when given edges directly carrying c.bend > 0.
        Qdir = copy.deepcopy(Pc15)
        mdir, _msg, _info = tube._convertTube(Qdir, Qdir.items[tc15.id], bend=15.0, want_info=False)
        curves.rebuild_dirty(Qdir)
        settle(Qdir)
        ctx_dir = rows.buildRowTables(Qdir)
        for e in mdir:
            self.assertEqual(ctx_dir.BEND_STATE.get(e.id), 'off')

        # 4) 'on' state never skips mandatory max-gap fill: uniformly curved arc has max gap <= bend 0 (+1e-9),
        #    and enforceMaxGap fills gaps within budget or triggers bendOff_ when room is exhausted.
        arc_R = 0.09
        arc_pts = [V3(0.3 + arc_R * math.cos(i * math.pi / 6), 1.2 + arc_R * math.sin(i * math.pi / 6), 0.2)
                   for i in range(7)]
        Pa15, _ga15, _ca15, ta15 = make_lock(arc_pts, profile='Circle', bend=15.0,
                                             r0=r, r1=r, r2=r, rRef=r, collapse=False)
        Pa0, _ga0, _ca0, ta0 = make_lock(arc_pts, profile='Circle', bend=0.0,
                                         r0=r, r1=r, r2=r, rRef=r, collapse=False)
        _Qa15, ma15, _sa15, ctxa15 = convert_and_rows(Pa15, ta15)
        _Qa0, ma0, _sa0, ctxa0 = convert_and_rows(Pa0, ta0)
        self.assertEqual(ctxa15.BEND_STATE.get(ma15[0].id), 'on')
        self.assertGreater(len(ctxa15.T[ma15[0].id].rows), len(ctxa0.T[ma0[0].id].rows))
        self.assertLessEqual(max_row_gap(ctxa15, ma15), max_row_gap(ctxa0, ma0) + 1e-9)

        # Direct enforceMaxGap check: in-budget fills mandatory gap; over-budget flags bendOff_.
        Pgap = edit.new_project()
        ctx_g = rows.RowBuild(Pgap)
        ctx_g.CP = {'step': 0.1, 'dev': 0.3}
        Ps = [[V3(0.0, i * 0.01, 0.0) for i in range(101)]]
        sp = Ps[0]
        r0 = rows.Row(f=0.0, tgt=0.1); r0.bend_ = True
        r1 = rows.Row(f=100.0, tgt=0.1); r1.bend_ = True
        L_ok = rows.Lock(); L_ok.bendState_ = 'on'; L_ok.bendOff_ = False
        out_r, _out_f = rows.enforceMaxGap(ctx_g, [r0, r1], [[0.0, 100.0]], Ps, sp, 0.3, None, L=L_ok)
        self.assertFalse(L_ok.bendOff_)
        self.assertGreater(len(out_r), 2)
        self.assertLessEqual(len(out_r), rows.BEND_CAP)

        big_rows = []
        big_f = []
        for k in range(rows.BEND_CAP - 2):
            rk = rows.Row(f=k * 50.0 / (rows.BEND_CAP - 3), tgt=0.1); rk.bend_ = True
            big_rows.append(rk); big_f.append(rk.f)
        rend = rows.Row(f=100.0, tgt=0.1); rend.bend_ = True
        big_rows.append(rend); big_f.append(100.0)
        L_ov = rows.Lock(); L_ov.bendState_ = 'on'; L_ov.bendOff_ = False
        rows.enforceMaxGap(ctx_g, big_rows, [big_f], Ps, sp, 0.3, None, L=L_ov)
        self.assertTrue(L_ov.bendOff_)

    def _assert_plan_matches_convert(self, P, t, has_painted=False):
        plan = tube.tubePlan(P, t)
        self.assertIsNotNone(plan)
        Q, made, surfs, ctx = convert_and_rows(P, t)
        K = len(ctx.T[made[0].id].rows)
        n = len(t.profile)
        self.assertEqual(len(plan.fs), K)
        self.assertEqual(len(plan.loops), K)
        self.assertEqual(plan.fs[0], 0.0)
        self.assertEqual(plan.fs[-1], 1.0)
        self.assertTrue(all(a < b for a, b in zip(plan.fs, plan.fs[1:])))
        self.assertEqual(len(plan.edge_of), n)
        for k in range(K):
            self.assertEqual(len(plan.loops[k]), n)
            for j in range(n):
                want_pt = ctx.T[made[plan.edge_of[j]].id].rows[k]
                self.assertEqual(plan.loops[k][j].distanceTo(want_pt), 0.0)
        # Exact face count and vertex index order (winding) from converted walls' surfaceData.
        edge_idx = {e.id: i for i, e in enumerate(made)}
        first_corner = {}
        for j, ei in enumerate(plan.edge_of):
            if ei not in first_corner:
                first_corner[ei] = j
        want_faces = []
        for s in surfs:
            d = surfaces.surfaceData(Q, s, ctx.T)
            self.assertIsNotNone(d)
            cols = (first_corner[edge_idx[s.a]], first_corner[edge_idx[s.b]])
            for q in d.faces:
                f = [(v // 2) * n + cols[v % 2] for v in q]
                if len(set(f)) >= 3:
                    want_faces.append(f)
        self.assertEqual(len(plan.faces), len(want_faces))
        self.assertEqual(plan.faces, want_faces)
        # Painted colours at plan.fs.
        colors = tube.tubeColorsAt(P, t, plan.fs)
        if has_painted:
            self.assertIsNotNone(colors)
            self.assertEqual(len(colors), K)
            self.assertTrue(all(len(c3) == 3 and all(math.isfinite(v) for v in c3) for c3 in colors))
        else:
            self.assertIsNone(colors)
        return plan

    def test_e_preview_matches_convert(self):
        """Merge condition 4: tubePlan matches Convert rows, faces, winding, fs and colours across strand variants."""
        closed_pts = [V3(0.3 + 0.15 * math.cos(k * 2 * math.pi / 6),
                         1.2 + 0.15 * math.sin(k * 2 * math.pi / 6), 0.2) for k in range(6)]
        partial_mask = [0.0] * (tube.MASK_N // 2) + [1.0] * (tube.MASK_N - tube.MASK_N // 2)

        def edited_screen(how, collapse):                           # fork.40: Fix 10
            P, g, c, t = screen_lock(bend=15.0, collapse=collapse)
            bend_baseline.edited(P, c, t, how)
            return P, g, c, t

        cases = [
            ('screen_circle', lambda: screen_lock(bend=15.0, profile='Circle', collapse=True), False),
            ('screen_open_tip', lambda: screen_lock(bend=15.0, profile='Circle', collapse=False), False),
            ('closed_quad', lambda: make_lock(closed_pts, profile='Quad', closed=True, bend=15.0,
                                              r0=45 * PX, r1=45 * PX, r2=45 * PX, rRef=45 * PX, collapse=False), False),
            ('triangle', lambda: screen_lock(bend=15.0, profile='Triangle', collapse=True), False),
            ('quad', lambda: screen_lock(bend=15.0, profile='Quad', collapse=False), False),
            ('asymmetric', lambda: screen_lock(bend=15.0, profile=ASYM_PROFILE, collapse=False), False),
            ('glued_vertex', lambda: screen_lock(bend=15.0, profile=GLUED_PROFILE, collapse=False), False),
            ('curls', lambda: screen_lock(bend=15.0, extras=(('curl', {'smooth': 0.3, 'shrink': 0.4}, False),)), False),
            ('noise', lambda: screen_lock(bend=15.0, extras=(('noise', {'freq': 3}, False),)), False),
            ('partial_mask_painted', lambda: screen_lock(
                bend=15.0,
                extras=(('mask', {}, partial_mask), ('noise', {'freq': 3}, False), ('thick', {}, True))), True),
            ('tilt_open', lambda: edited_screen('tilt', False), False),       # fork.40: Fix 10
            ('tilt_collapse', lambda: edited_screen('tilt', True), False),    # fork.40: Fix 10
            ('moved_open', lambda: edited_screen('moved', False), False),     # fork.40: Fix 10
            ('moved_collapse', lambda: edited_screen('moved', True), False),  # fork.40: Fix 10
        ]
        for name, make_fn, painted in cases:
            with self.subTest(case=name):
                P, _g, _c, t = make_fn()
                plan = self._assert_plan_matches_convert(P, t, has_painted=painted)
                if name == 'glued_vertex':
                    self.assertEqual(plan.edge_of, [0, 1, 1, 2, 3])

        # Disc Guide cases: active, large ID, hidden (still active), off, group-excluded.
        P_base, _gb, _cb, t_base = screen_lock(bend=15.0)
        base_plan = self._assert_plan_matches_convert(P_base, t_base)
        base_key = tube.planKey(P_base, t_base)

        with self.subTest(case='disc_active'):
            P, _g, _c, t = screen_lock(bend=15.0)
            gd = add_screen_disc(P, density=2.5)
            self.assertTrue(gd.hits)
            self.assertNotEqual(tube.planKey(P, t), base_key)
            self._assert_plan_matches_convert(P, t)

        with self.subTest(case='disc_large_id'):
            P, _g, _c, t = screen_lock(bend=15.0)
            P.uid = 50000
            gd = add_screen_disc(P, density=2.5)
            self.assertGreaterEqual(gd.id, 50000)
            self.assertTrue(gd.hits)
            self._assert_plan_matches_convert(P, t)

        with self.subTest(case='disc_hidden'):
            P, _g, _c, t = screen_lock(bend=15.0)
            gd = add_screen_disc(P, density=2.5)
            tube.tubePlan(P, t)
            k_vis = tube.planKey(P, t)
            c_vis = tube.PLAN_STATS['computed']
            gd.visible = False
            self.assertEqual(tube.planKey(P, t), k_vis)             # fork.40: Fix 13 — hiding a disc keeps planKey
            tube.tubePlan(P, t)
            self.assertEqual(tube.PLAN_STATS['computed'], c_vis)
            self._assert_plan_matches_convert(P, t)

        with self.subTest(case='disc_off'):
            P, _g, _c, t = screen_lock(bend=15.0)
            gd = add_screen_disc(P, density=2.5)
            k_on = tube.planKey(P, t)
            gd.off = True
            self.assertNotEqual(tube.planKey(P, t), k_on)
            plan_off = self._assert_plan_matches_convert(P, t)
            self.assertEqual(len(plan_off.fs), len(base_plan.fs))

        with self.subTest(case='disc_group_excluded'):
            P, g, _c, t = screen_lock(bend=15.0)
            gd = add_screen_disc(P, density=2.5)
            k_inc = tube.planKey(P, t)
            gd.p['excl'] = [g.id]
            gd.p['exclMode'] = 'excl'
            self.assertNotEqual(tube.planKey(P, t), k_inc)
            plan_ex = self._assert_plan_matches_convert(P, t)
            self.assertEqual(len(plan_ex.fs), len(base_plan.fs))

        # Mask targeting a hidden Extra that is then deleted -> planKey changes and plan matches Convert.
        with self.subTest(case='mask_hidden_deleted'):
            P, _g, _c, t = screen_lock(bend=15.0, extras=(('noise', {'freq': 3}, False),))
            hidden = tube.newExtra(P, t, 'curl')
            hidden.visible = False
            mask = tube.newExtra(P, t, 'mask')
            mask.mask = [1.0] * tube.MASK_N
            mask.p['only'] = [hidden.id]
            key_before = tube.planKey(P, t)
            plan_before = self._assert_plan_matches_convert(P, t, has_painted=True)
            edit.deleteItem(P, hidden.id)
            key_after = tube.planKey(P, t)
            self.assertNotEqual(key_after, key_before)
            plan_after = self._assert_plan_matches_convert(P, t, has_painted=True)
            # Deleting the hidden target makes the full mask apply to noise, changing the loop positions.
            def ring_center(pts):
                q = V3()
                for p in pts:
                    q.add(p)
                return q.multiplyScalar(1 / len(pts))

            moved = 0.0
            for frac in (0.25, 0.5, 0.75):
                k1 = int(frac * (len(plan_before.loops) - 1))
                k2 = int(frac * (len(plan_after.loops) - 1))
                moved = max(moved, ring_center(plan_before.loops[k1]).distanceTo(ring_center(plan_after.loops[k2])))
            self.assertGreater(moved, 1e-4)

    def test_f_cache_and_resample_parallel_bisect(self):
        """Merge condition 6: tubePlan LRU cache hits/invalidation and bit-exact resampleParallel bisect."""
        tube._PLAN_CACHE.clear()
        P, _g, _c, t = screen_lock(bend=15.0)
        c0 = tube.PLAN_STATS['computed']
        h0 = tube.PLAN_STATS['hits']

        p1 = tube.tubePlan(P, t)
        self.assertEqual(tube.PLAN_STATS['computed'], c0 + 1)
        self.assertEqual(tube.PLAN_STATS['hits'], h0)

        p2 = tube.tubePlan(P, t)
        self.assertIs(p2, p1)
        self.assertEqual(tube.PLAN_STATS['computed'], c0 + 1)
        self.assertEqual(tube.PLAN_STATS['hits'], h0 + 1)

        # Changing Disc density invalidates cache.
        gd = add_screen_disc(P, density=2.0)
        tube.tubePlan(P, t)
        self.assertEqual(tube.PLAN_STATS['computed'], c0 + 2)
        gd.p['density'] = 3.5
        tube.tubePlan(P, t)
        self.assertEqual(tube.PLAN_STATS['computed'], c0 + 3)

        # Changing Mask 'only' invalidates cache.
        noise = tube.newExtra(P, t, 'noise')
        mask = tube.newExtra(P, t, 'mask')
        mask.mask = [1.0] * tube.MASK_N
        mask.p['only'] = [noise.id]
        tube.tubePlan(P, t)
        c_mask = tube.PLAN_STATS['computed']
        mask.p['only'] = []
        tube.tubePlan(P, t)
        self.assertEqual(tube.PLAN_STATS['computed'], c_mask + 1)

        # resampleParallel bisect == legacy linear scan bit-for-bit across open, closed and curls locks.
        closed_pts = [V3(0.3 + 0.15 * math.cos(k * 2 * math.pi / 6),
                         1.2 + 0.15 * math.sin(k * 2 * math.pi / 6), 0.2) for k in range(6)]
        lock_specs = [
            ('screen', lambda: screen_lock(bend=15.0)),
            ('closed', lambda: make_lock(closed_pts, profile='Quad', closed=True, bend=15.0,
                                         r0=45 * PX, r1=45 * PX, r2=45 * PX, rRef=45 * PX, collapse=False)),
            ('curls', lambda: screen_lock(bend=15.0, profile='Triangle',
                                          extras=(('curl', {'smooth': 0.2}, False),))),
        ]
        for name, make_fn in lock_specs:
            P_r, _g_r, _c_r, t_r = make_fn()
            made, _ = tube.convertTube(P_r, t_r)
            if name == 'screen' and len(made[0].anchors) > 4:
                made[0].anchors[2].sec = None                       # also exercise interpolated fractional sec
            curves.rebuild_dirty(P_r)
            sec = sections.lockSecs(made)
            self.assertIsNotNone(sec)
            for n in (160, 320):
                with self.subTest(lock=name, n=n):
                    places = []
                    got = sections.resampleParallel(made, n, sec, places)
                    want = legacy_resample_parallel(made, n, sec)
                    self.assertEqual(len(places), n)
                    self.assertTrue(all(a <= b for a, b in zip(places, places[1:])))
                    self.assertEqual(
                        [[xyz(p) for p in curve_pts] for curve_pts in got],
                        [[xyz(p) for p in curve_pts] for curve_pts in want],
                    )

    def test_g_noise_freq8_budget(self):
        """Merge condition 1 / budget: Noise freq=8 strands stay within max(385, N_off)."""
        pts = screen_points([(0, 0), (0, 1500), (0, 3000)])
        r = 45 * PX
        configs = [
            (0.005, 0.03, 1, None),
            (0.0035, 0.04, 2, None),
            (0.0025, 0.05, 3, None),
            (0.004, 0.035, 7, 0),
        ]
        for step, amp, seed, dev in configs:
            with self.subTest(step=step, amp=amp, seed=seed, dev=dev):
                ex = (('noise', {'freq': 8, 'amp': amp, 'seed': seed}, False),)
                Pon, _g1, _c1, ton = make_lock(pts, profile='Quad', extras=ex, bend=15.0, dev=dev,
                                               r0=r, r1=r, r2=r, rRef=r, step=step)
                Poff, _g0, _c0, toff = make_lock(pts, profile='Quad', extras=ex, bend=0.0, dev=dev,
                                                 r0=r, r1=r, r2=r, rRef=r, step=step)
                _Qon, mon, _son, ctx_on = convert_and_rows(Pon, ton)
                _Qoff, moff, _soff, ctx_off = convert_and_rows(Poff, toff)
                n_on = len(ctx_on.T[mon[0].id].rows)
                n_off = len(ctx_off.T[moff[0].id].rows)
                self.assertLessEqual(n_on, max(rows.BEND_CAP, n_off))

    def test_h_edit_propagation_bend_on_and_off(self):
        """Merge condition 5: bend/sec/para propagation on bend>0 edges vs unchanged fork.39 rules on bend==0."""
        # 1) unweldAnchor: copies sec on bend>0 (rows unchanged); leaves sec=None on bend==0 (fork.39 rule).
        for deg in (15.0, 0.0):
            with self.subTest(op='unweld', deg=deg):
                P, g, _c, t = screen_lock(bend=deg, collapse=False)
                made, _ = tube.convertTube(P, t)
                curves.rebuild_dirty(P); settle(P)
                ctx_before = rows.buildRowTables(P)
                a = made[0].anchors[2]
                a_sec = a.sec
                self.assertIsNotNone(a_sec)
                helper = edit.makeCurve(P, g.id)
                helper.anchors = [a, edit.newAnchor(P, a.pos.clone().add(V3(0.2, 0.0, 0.0)))]
                P.gen += 1
                res = weld.unweldAnchor(P, a, [made[0].id])
                self.assertEqual(res, [made[0]])
                new_a = made[0].anchors[2]
                self.assertIsNot(new_a, a)
                edit.deleteItem(P, helper.id)
                curves.rebuild_dirty(P); settle(P)
                ctx_after = rows.buildRowTables(P)
                if deg > 0:
                    self.assertEqual(new_a.sec, a_sec)
                    for e in made:
                        self.assertEqual([xyz(p) for p in ctx_after.T[e.id].rows],
                                         [xyz(p) for p in ctx_before.T[e.id].rows])
                else:
                    self.assertIsNone(new_a.sec)
                    # Verify fork.39 behaviour: identical to a copy with new anchor having sec=None.
                    Qref = copy.deepcopy(P)
                    Qref.items[made[0].id].anchors[2].sec = None
                    curves.rebuild_dirty(Qref); settle(Qref)
                    ctx_ref = rows.buildRowTables(Qref)
                    for e in made:
                        self.assertEqual([xyz(p) for p in ctx_after.T[e.id].rows],
                                         [xyz(p) for p in ctx_ref.T[e.id].rows])

        # 2) detachGroup: copies sec on bend>0; leaves sec=None on bend==0.
        for deg in (15.0, 0.0):
            with self.subTest(op='detach', deg=deg):
                P, g, _c, t = screen_lock(bend=deg, collapse=False)
                made, _ = tube.convertTube(P, t)
                g2 = edit.addItem(P, 'group', None)
                a = made[0].anchors[2]
                a_sec = a.sec
                helper = edit.makeCurve(P, g2.id)
                helper.anchors = [a, edit.newAnchor(P, a.pos.clone().add(V3(0.2, 0.0, 0.0)))]
                P.gen += 1
                detached = groups.detachGroup(P, g)
                self.assertIsNotNone(detached)
                new_a = made[0].anchors[2]
                self.assertIsNot(new_a, a)
                if deg > 0:
                    self.assertEqual(new_a.sec, a_sec)
                else:
                    self.assertIsNone(new_a.sec)

        # 3) splitAtAnchor: new curve gets para & bend on bend>0; stays para=False, bend=0 on bend==0.
        for deg in (15.0, 0.0):
            with self.subTest(op='split', deg=deg):
                P, _g, _c, t = screen_lock(bend=deg, collapse=False)
                made, _ = tube.convertTube(P, t)
                curves.rebuild_dirty(P)
                orig = made[0]
                pids = weld.splitAtAnchor(P, orig.anchors[2])
                self.assertEqual(len(pids), 2)
                other = P.items[pids[1] if pids[0] == orig.id else pids[0]]
                if deg > 0:
                    self.assertTrue(other.para)
                    self.assertEqual(other.bend, deg)
                else:
                    self.assertFalse(other.para)
                    self.assertEqual(other.bend, 0)

        # 4) joinCurves: keeps bend when both match; resets to 0 when they differ.
        for b1, b2, want_b in ((15.0, 15.0, 15.0), (15.0, 30.0, 0.0), (15.0, 0.0, 0.0)):
            with self.subTest(op='join', b1=b1, b2=b2):
                P = edit.new_project()
                g = edit.addItem(P, 'group', None)
                c1 = edit.makeCurve(P, g.id); c1.para = True; c1.bend = b1
                c1.anchors = [edit.newAnchor(P, V3(0, y, 0)) for y in (0.0, 0.2, 0.4)]
                c2 = edit.makeCurve(P, g.id); c2.para = True; c2.bend = b2
                c2.anchors = [edit.newAnchor(P, V3(0, y, 0)) for y in (0.4, 0.6, 0.8)]
                curves.rebuild_dirty(P)
                joined = weld.joinCurves(P, c1.anchors[-1], c2.anchors[0])
                self.assertIsNotNone(joined)
                self.assertEqual(joined.bend, want_b)

        # 5) duplicateSelection and applySymmetry copy bend on converted curves.
        for deg in (15.0, 0.0):
            with self.subTest(op='dup_sym', deg=deg):
                P, g, _c, t = screen_lock(bend=deg, dx=0.5, dz=0.1, collapse=False)
                made, _ = tube.convertTube(P, t)
                curves.rebuild_dirty(P)
                copies, _sel, _asel = duplicate.duplicateSelection(P, [e.id for e in made], [])
                dup_curves = [it for it in copies if it.type == 'curve']
                self.assertEqual(len(dup_curves), len(made))
                self.assertTrue(all(c.bend == deg for c in dup_curves))

                g.sym = {'on': True, 'axis': 'x'}
                mg, _msg = symmetry.applySymmetry(P, g)
                self.assertIsNotNone(mg)
                sym_curves = groups.curvesIn(P, mg)
                self.assertGreaterEqual(len(sym_curves), len(made))
                self.assertTrue(all(c.bend == deg for c in sym_curves))

        # 6) copyModifier / pasteModifier preserves unset (-> 15) and explicit 0 (-> 0).
        P = edit.new_project()
        g = edit.addItem(P, 'group', None)
        c_src = edit.makeCurve(P, g.id); c_src.anchors = [edit.newAnchor(P, q) for q in screen_points()]
        c_dst = edit.makeCurve(P, g.id); c_dst.anchors = [edit.newAnchor(P, q) for q in screen_points(dz=0.3)]
        curves.rebuild_dirty(P)
        t_src = tube.newTube(P, c_src, tube.builtinProfile('Circle'))
        clip_unset, _ = modifier.copyModifier(t_src, c_src)
        pasted, _ = modifier.pasteModifier(P, [c_dst.id], clip_unset)
        self.assertNotIn('bend', pasted[0].p)
        self.assertEqual(tube.bendOf(pasted[0].p), 15.0)
        t_src.p = {**t_src.p, 'bend': 0}
        clip_zero, _ = modifier.copyModifier(t_src, c_src)
        pasted0, _ = modifier.pasteModifier(P, [c_dst.id], clip_zero)
        self.assertEqual(pasted0[0].p.get('bend'), 0)
        self.assertEqual(tube.bendOf(pasted0[0].p), 0.0)

        # 7) Fix 4: splitEnds copies sec on bend>0, leaves sec=None on bend==0; new branch never inherits bend.
        for deg in (15.0, 0.0):
            with self.subTest(op='split_ends', deg=deg):
                P, _g, _c, t = screen_lock(bend=deg, collapse=False)
                made, _ = tube.convertTube(P, t)
                curves.rebuild_dirty(P)
                c = made[0]
                k_fork = 2
                orig_secs = [a.sec for a in c.anchors]
                self.assertTrue(all(s is not None for s in orig_secs))
                scale_px = 10000.0
                view = anchorbrush.BrushView(
                    screen=lambda p: (p.x * scale_px, p.y * scale_px, 0.5),
                    ray=lambda m: raycast.Ray(V3(m[0] / scale_px, m[1] / scale_px, 10.0), V3(0.0, 0.0, -1.0)),
                    cam_dir=V3(0.0, 0.0, -1.0), cam_pos=V3(0.0, 0.0, 10.0), H=scale_px,
                )
                pt = c.anchors[k_fork].pos
                m = view.screen(pt)[:2]
                ch = {'curve': c, 'i': k_fork * 24, 't': 0.0, 'point': pt.clone(), 'seg': k_fork}
                res = scissors.splitEnds(P, ch, m, view, 30.0, P.S.scale)
                self.assertIn('branch', res)
                nb = res['branch']
                self.assertEqual(nb.bend, 0)
                self.assertEqual(len(nb.anchors), len(orig_secs))
                for new_a, orig_a, want_sec in zip(nb.anchors[k_fork + 1:], c.anchors[k_fork + 1:], orig_secs[k_fork + 1:]):
                    self.assertIsNot(new_a, orig_a)
                    if deg > 0:
                        self.assertEqual(new_a.sec, want_sec)
                    else:
                        self.assertIsNone(new_a.sec)

        # 8) Fix 4: cutWall keeps para and bend on bend>0 locks; fork.39 rules (para=F['para'], bend=0) on bend==0.
        for deg in (15.0, 0.0):
            with self.subTest(op='cut_wall', deg=deg):
                P, _g, _c, t = screen_lock(bend=deg, collapse=False)
                made, _ = tube.convertTube(P, t)
                curves.rebuild_dirty(P); settle(P)
                ctx = rows.buildRowTables(P)
                sf = P.surfaces()[0]
                cut, err = scissors.startSurfCut(P, sf, ctx.T)
                self.assertIsNone(err)
                self.assertIsNotNone(cut)
                cut.start = {'side': 0, 'c': cut.A, 'a': cut.A.anchors[1], 'pos': cut.A.anchors[1].pos}
                cut.end = {'side': 1, 'c': cut.B, 'a': cut.B.anchors[-2], 'pos': cut.B.anchors[-2].pos}
                res = scissors.cutWall(P, cut)
                self.assertIsInstance(res, dict)
                new_c = res['c']
                self.assertTrue(new_c.para)
                self.assertEqual(new_c.bend, deg)

        # 9) Fix 4: detachFromConnector on shared converted anchor keeps sec & rows on bend>0; sec=None on bend==0.
        for deg in (15.0, 0.0):
            with self.subTest(op='detach_conn', deg=deg):
                P, g, _c, t = screen_lock(bend=deg, collapse=True)
                made, _ = tube.convertTube(P, t)
                curves.rebuild_dirty(P); settle(P)
                ctx_before = rows.buildRowTables(P)
                a = made[0].anchors[-1]
                a_sec = a.sec
                self.assertIsNotNone(a_sec)
                self.assertGreater(len(edit.curvesWith(P, a)), 1)
                conn = edit.makeCurve(P, g.id); conn.conn = 'low'
                conn.anchors = [edit.newAnchor(P, a.pos.clone().add(V3(-0.1, 0.0, 0.0))),
                                a, edit.newAnchor(P, a.pos.clone().add(V3(0.1, 0.0, 0.0)))]
                P.gen += 1
                sel = selection.Selection()
                toast = crowntool.detachFromConnector(P, sel, a)
                self.assertIsNotNone(toast)
                new_a = made[0].anchors[-1]
                self.assertIsNot(new_a, a)
                self.assertTrue(all(e.anchors[-1] is new_a for e in made))
                edit.deleteItem(P, conn.id)
                curves.rebuild_dirty(P); settle(P)
                ctx_after = rows.buildRowTables(P)
                if deg > 0:
                    self.assertEqual(new_a.sec, a_sec)
                    for e in made:
                        self.assertEqual([xyz(p) for p in ctx_after.T[e.id].rows],
                                         [xyz(p) for p in ctx_before.T[e.id].rows])
                else:
                    self.assertIsNone(new_a.sec)

        # 10) Fix 4: splitAtAnchor identical-piece merge (P.merged_into) keeps bend only when both pieces match.
        for b1, b2, want_b in ((15.0, 15.0, 15.0), (15.0, 30.0, 0.0), (15.0, 0.0, 0.0), (0.0, 15.0, 0.0), (0.0, 0.0, 0.0)):
            with self.subTest(op='split_merge', b1=b1, b2=b2):
                P = edit.new_project()
                g = edit.addItem(P, 'group', None)
                a0 = edit.newAnchor(P, V3(0.0, 0.0, 0.0))
                a1 = edit.newAnchor(P, V3(0.0, 0.2, 0.0))
                J = edit.newAnchor(P, V3(0.0, 0.4, 0.0))
                c1 = edit.makeCurve(P, g.id); c1.para = True; c1.bend = b1
                c1.anchors = [a0, a1, J, edit.newAnchor(P, V3(-0.2, 0.6, 0.0))]
                c2 = edit.makeCurve(P, g.id); c2.para = True; c2.bend = b2
                c2.anchors = [a0, a1, J, edit.newAnchor(P, V3(0.2, 0.6, 0.0))]
                curves.rebuild_dirty(P)
                pids = weld.splitAtAnchor(P, J)
                self.assertEqual(len(pids), 3)
                self.assertEqual(len(P.merged_into), 1)
                survivor = P.items[next(iter(P.merged_into.values()))]
                self.assertEqual(survivor.bend, want_b)

        # 11) Fix 4: deleting a wall disables Bend Angle on the open lock; restoring it returns 'on' and exact rows.
        for deg in (15.0, 0.0):
            with self.subTest(op='wall_delete_restore', deg=deg):
                P, _g, _c, t = screen_lock(bend=deg, collapse=False)
                made, _ = tube.convertTube(P, t)
                curves.rebuild_dirty(P); settle(P)
                ctx_before = rows.buildRowTables(P)
                if deg > 0:
                    self.assertTrue(all(ctx_before.BEND_STATE.get(e.id) == 'on' for e in made))
                else:
                    self.assertTrue(all(e.id not in ctx_before.BEND_STATE for e in made))

                sf = P.surfaces()[-1]
                sa, sb = sf.a, sf.b
                edit.deleteItem(P, sf.id)
                P.gen += 1; P.rev += 1
                settle(P)
                ctx_del = rows.buildRowTables(P)
                self.assertTrue(all(e.id not in ctx_del.BEND_STATE for e in made))

                s2 = walls.makeSurface(P, P.items[sa], P.items[sb])
                self.assertIsNotNone(s2)
                s2.p['bulge'] = 0
                P.gen += 1; P.rev += 1
                settle(P)
                ctx_restored = rows.buildRowTables(P)
                if deg > 0:
                    self.assertTrue(all(ctx_restored.BEND_STATE.get(e.id) == 'on' for e in made))
                    for e in made:
                        self.assertEqual([xyz(p) for p in ctx_restored.T[e.id].rows],
                                         [xyz(p) for p in ctx_before.T[e.id].rows])
                else:
                    self.assertTrue(all(e.id not in ctx_restored.BEND_STATE for e in made))

    def test_i_mixed_bend_incremental_equals_full(self):
        """Merge condition 5 / incremental rebuild: mixed bend locks match full buildRowTables after edit."""
        P = edit.new_project()
        g = edit.addItem(P, 'group', None)
        r = 45 * PX
        bends = (_UNSET, 0.0, 5.0, 15.0, 45.0)
        tubes = []
        for idx, b in enumerate(bends):
            c = edit.makeCurve(P, g.id)
            c.anchors = [edit.newAnchor(P, q) for q in screen_points(dz=idx * 0.35)]
            curves.rebuild_dirty(P)
            t = tube.newTube(P, c, tube.builtinProfile('Circle'))
            t.p.update(r0=r, r1=r, r2=r, rRef=r, tipLen=0.35)
            if b is not _UNSET:
                t.p['bend'] = b
            tubes.append(t)

        locks_made = []
        for t in tubes:
            made, _ = tube.convertTube(P, t)
            locks_made.append(made)
        curves.rebuild_dirty(P)
        settle(P)

        # Verify expected converted bends.
        for made, expect in zip(locks_made, (15.0, 0.0, 5.0, 15.0, 45.0)):
            self.assertTrue(all(e.bend == expect for e in made))

        ctx_inc = rows.RowBuild(P)
        ctx_inc.HISTORY = {}
        ctx_inc = rows.buildRowTables(P, ctx=ctx_inc)
        self.assertTrue(all(e.id not in ctx_inc.BEND_STATE for e in locks_made[1]))
        for idx in (0, 2, 3):
            self.assertTrue(all(ctx_inc.BEND_STATE.get(e.id) == 'on' for e in locks_made[idx]))
        self.assertTrue(all(ctx_inc.BEND_STATE.get(e.id) in ('on', 'none') for e in locks_made[4]))

        # Move one anchor of the bend=15 lock and run incremental buildRowTables(changed=...).
        target = locks_made[3][0]
        orig_pos = target.anchors[2].pos.clone()
        target.anchors[2].pos.y += 0.025
        target.dirty = True
        P.rev += 1
        changed = settle(P)['changed']
        self.assertIn(target.id, changed)
        ctx_inc = rows.buildRowTables(P, changed=changed, ctx=ctx_inc)
        ctx_full = rows.buildRowTables(P)

        self.assertEqual(set(ctx_inc.T), set(ctx_full.T))
        self.assertEqual(ctx_inc.BEND_STATE, ctx_full.BEND_STATE)
        for cid in ctx_full.T:
            self.assertEqual([xyz(p) for p in ctx_inc.T[cid].rows],
                             [xyz(p) for p in ctx_full.T[cid].rows])

        # Restore to test history recall keeps BEND_STATE and exact rows.
        target.anchors[2].pos.copy(orig_pos)
        target.dirty = True
        P.rev += 1
        changed2 = settle(P)['changed']
        ctx_inc = rows.buildRowTables(P, changed=changed2, ctx=ctx_inc)
        ctx_full2 = rows.buildRowTables(P)
        self.assertEqual(ctx_inc.BEND_STATE, ctx_full2.BEND_STATE)
        for cid in ctx_full2.T:
            self.assertEqual([xyz(p) for p in ctx_inc.T[cid].rows],
                             [xyz(p) for p in ctx_full2.T[cid].rows])

    def test_j_apply_symmetry_bend15(self):
        """Merge condition 5 / Fix 5 / Apply Symmetry (design 8, 17): the preview plans of a Bend Angle 15 modifier
        and of its Apply Symmetry copy agree within a normalized distance of 1e-12 (row shares and mirrored loop
        points). On converted row tables, the residual left/right difference under inherited default steps comes from
        the two groups' default step rounding (`usedStep`, 6 digits; kept under a 1e-6 guard here), whereas equal
        explicit group steps (and modifiers with their own `step`, such as `curl_bend15`) agree within 1e-12."""
        sym_cases = [
            ('screen_bend15', lambda: screen_lock(bend=15.0, dx=0.5, dz=0.1, collapse=False)),
            ('curl_bend15', lambda: make_lock(SHAPES['bend'], profile='Quad', bend=15.0, step=0.1,
                                              extras=(('curl', {'d0': 0.5, 'd1': 0.5, 'd2': 0.5, 'd3': 0.5,
                                                                'follow': True, 'phase': 40, 'spin': -25}, False),),
                                              rot1=31, collapse=False)),
        ]
        for name, make_fn in sym_cases:
            with self.subTest(case=name, mode='preview'):
                P, g, _c, t = make_fn()
                g.sym = {'on': True, 'axis': 'x'}
                symmetry.applySymmetry(P, g)
                curves.rebuild_dirty(P)
                m = next(x for x in P.tubes() if x.id != t.id)
                self.assertEqual(tube.bendOf(m.p), 15.0)
                a, b = tube.tubePlan(P, t), tube.tubePlan(P, m)
                self.assertEqual((a.state, len(a.fs)), (b.state, len(b.fs)))
                self.assertLessEqual(max(abs(x - y) for x, y in zip(a.fs, b.fs)), 1e-12)
                length = sum(p[0].distanceTo(q[0]) for p, q in zip(a.loops, a.loops[1:]))
                worst = min(max(mirrorPt(P, p, 'x').distanceTo(q) for k in range(len(a.loops))
                                for p, q in zip(a.loops[k], b.loops[k][::step])) for step in (1, -1))
                self.assertLessEqual(worst / length, 1e-12)
            with self.subTest(case=name, mode='converted'):
                made_L, _ = tube.convertTube(P, t)
                made_R, _ = tube.convertTube(P, m)
                curves.rebuild_dirty(P)
                settle(P)
                ctx = rows.buildRowTables(P)
                self.assertEqual(len(made_L), len(made_R))
                self.assertEqual(ctx.BEND_STATE.get(made_L[0].id), 'on')
                self.assertEqual(ctx.BEND_STATE.get(made_R[0].id), 'on')
                cent = ctx.T[made_L[0].id].comp.cent
                lock_len = sum(p.distanceTo(q) for p, q in zip(cent, cent[1:]))
                worst = min(max(mirrorPt(P, p, 'x').distanceTo(q) for e, f in zip(made_L, R)
                                for p, q in zip(ctx.T[e.id].rows, ctx.T[f.id].rows))
                            for R in (made_R, made_R[::-1]))
                for e, f in zip(made_L, made_R):
                    self.assertEqual(len(ctx.T[e.id].rows), len(ctx.T[f.id].rows))
                self.assertLessEqual(worst / lock_len, 1e-12 if name == 'curl_bend15' else 1e-6)

        for st in (0.0123, 0.02):                                   # fork.40: Fix 5 — strict equal-step symmetry
            with self.subTest(case='screen_bend15', mode='converted_equal_step', step=st):
                P, g, _c, t = screen_lock(bend=15.0, dx=0.5, dz=0.1, collapse=False)
                g.sym = {'on': True, 'axis': 'x'}
                symmetry.applySymmetry(P, g)
                curves.rebuild_dirty(P)
                m = next(x for x in P.tubes() if x.id != t.id)
                for gg in (g, P.items[P.items[m.src].parent]):
                    gg.conv = {**(gg.conv or {}), 'step': st}
                P.gen += 1
                made_L, _ = tube.convertTube(P, t)
                made_R, _ = tube.convertTube(P, m)
                curves.rebuild_dirty(P)
                settle(P)
                ctx = rows.buildRowTables(P)
                self.assertEqual(len(made_L), len(made_R))
                self.assertEqual(ctx.BEND_STATE.get(made_L[0].id), 'on')
                self.assertEqual(ctx.BEND_STATE.get(made_R[0].id), 'on')
                for e, f in zip(made_L, made_R):
                    self.assertEqual(len(ctx.T[e.id].rows), len(ctx.T[f.id].rows))
                cent = ctx.T[made_L[0].id].comp.cent
                lock_len = sum(p.distanceTo(q) for p, q in zip(cent, cent[1:]))
                worst = min(max(mirrorPt(P, p, 'x').distanceTo(q) for e, f in zip(made_L, R)
                                for p, q in zip(ctx.T[e.id].rows, ctx.T[f.id].rows))
                            for R in (made_R, made_R[::-1]))
                self.assertLessEqual(worst / lock_len, 1e-12)

    def test_k_legacy_tip_density(self):
        """Fix 1: legacy Tip Density (no `v: 2`) stays in sync between tubePlan and Convert after tipConvert."""
        for dens, radius in ((5, 0.7), (5, 0.4)):
            with self.subTest(dens=dens, radius=radius):
                P, g, _c, t = screen_lock(bend=15.0, step=0.00566)
                k = edit.addItem(P, 'tip', g.id)
                k.p = {'dens': dens, 'radius': radius}              # fork.40: legacy Tip Density (no 'v' key)
                plan = self._assert_plan_matches_convert(P, t)
                _Q, made, _s, ctx = convert_and_rows(P, t)
                self.assertEqual(made[0].bend, plan.bend)
                if plan.state == 'off':
                    self.assertNotIn(made[0].id, ctx.BEND_STATE)
                    self.assertTrue(all(e.bend == 0 for e in made))
                else:
                    self.assertEqual(ctx.BEND_STATE.get(made[0].id), plan.state)
                if (dens, radius) == (5, 0.7):
                    self.assertEqual(plan.state, 'off')

    def test_l_extras_keep_anchors_and_cap(self):
        """Fix 2: Extras under Bend Angle preserve source anchor sections and respect SEC_CAP."""
        with self.subTest(case='noise_anchors'):
            P, _g, c, t = screen_lock(bend=15.0, extras=(('noise', {'freq': 3}, False),))
            anc = [c.arc[min(k * 24, len(c.arc) - 1)] / c.arc[-1] for k in range(len(c.anchors))]
            plan = self._assert_plan_matches_convert(P, t)
            for a in anc:
                self.assertLessEqual(min(abs(f - a) for f in plan.fr), 1e-12)
            _Q, made, _s, _ctx = convert_and_rows(P, t)
            self.assertEqual(len(made[0].anchors), len(plan.fr))

        with self.subTest(case='noise4_tilt90_cap'):
            P, _g, c, t = screen_lock(bend=15.0, extras=tuple(('noise', {'freq': 8}, False) for _ in range(4)))
            t.p = tubeanchor.edited(c, t.p, [c.anchors[1].id], r=90)
            t.dirty = True
            anc = [c.arc[min(k * 24, len(c.arc) - 1)] / c.arc[-1] for k in range(len(c.anchors))]
            plan = tube.tubePlan(P, t)
            self.assertIsNotNone(plan)
            self.assertLessEqual(len(plan.fr), tube.SEC_CAP)
            for a in anc:
                self.assertLessEqual(min(abs(f - a) for f in plan.fr), 1e-12)
            self._assert_plan_matches_convert(P, t)
            _Q, made, _s, _ctx = convert_and_rows(P, t)
            for e in made:
                self.assertLessEqual(len(e.anchors), tube.SEC_CAP)

    def test_m_even_loops_proxy_shell_cover(self):
        """Fix 3 (round 2): conservative Even Loops and baked Proxy Shell cover checks in tubePlan and Convert.

        Known limitation: near Even Loops or a Proxy Shell, preview may still differ from Convert (as at bend 0).
        """
        def make_base():
            P, g, _c, t = screen_lock(bend=15.0, collapse=False)
            made, _ = tube.convertTube(P, t)
            curves.rebuild_dirty(P); settle(P)
            return P, g, made, t.p['r0']

        def add_strand(P, g, r, dz=0.002):
            c2 = edit.makeCurve(P, g.id)
            c2.anchors = [edit.newAnchor(P, q) for q in screen_points(dz=dz)]
            curves.rebuild_dirty(P)
            t2 = tube.newTube(P, c2, tube.builtinProfile('Circle'))
            t2.p.update(r0=r, r1=r, r2=r, rRef=r, tipLen=0.35, collapse=False, bend=15.0)
            return c2, t2

        def assert_covered_convert_matches_zero(P, t_mod):          # fork.40: covered Convert matches bend=0 Convert exactly
            Q15 = copy.deepcopy(P)
            m15, _ = tube.convertTube(Q15, Q15.items[t_mod.id])
            self.assertIsNotNone(m15)
            self.assertTrue(all(e.bend == 0 for e in m15))
            raw15 = json.loads(IO.project_file_text(Q15))
            m15_ids = {e.id for e in m15}
            self.assertTrue(all('bd' not in it for it in raw15['items'] if it['id'] in m15_ids))
            Q0 = copy.deepcopy(P)
            t0 = Q0.items[t_mod.id]
            t0.p = {**t0.p, 'bend': 0}
            m0, _ = tube.convertTube(Q0, t0)
            self.assertIsNotNone(m0)
            self.assertEqual(len(m15), len(m0))
            for e15, e0 in zip(m15, m0):
                self.assertEqual(
                    [(a.pos.x, a.pos.y, a.pos.z, a.sec) for a in e15.anchors],
                    [(a.pos.x, a.pos.y, a.pos.z, a.sec) for a in e0.anchors],
                )

        for kind in ('even', 'shell'):
            with self.subTest(kind=kind):
                P, g, made, r = make_base()
                (k,), _ = topology.addEvens(P, [g.id]) if kind == 'even' else topology.addShells(P, [g.id])
                if kind == 'shell':
                    k.baked = True
                k.mask = {e.id: [1.0] * len(e.samples) for e in made}
                _c2, t2 = add_strand(P, g, r, dz=0.002)

                plan = tube.tubePlan(P, t2)
                self.assertIsNotNone(plan)
                self.assertEqual(plan.state, 'off')
                self.assertEqual(plan.bend, 0.0)
                assert_covered_convert_matches_zero(P, t2)          # fork.40:

                key_shown = tube.planKey(P, t2)
                k.visible = False
                self.assertNotEqual(tube.planKey(P, t2), key_shown)
                plan_h = self._assert_plan_matches_convert(P, t2)
                self.assertEqual(plan_h.state, 'on')
                _Qh, mh, _sh, _ctxh = convert_and_rows(P, t2)
                self.assertTrue(all(e.bend == 15.0 for e in mh))    # fork.40:

                if kind == 'even':
                    with self.subTest(kind='even_relax'):
                        k.visible = True
                        k.p = {**k.p, 'relax': True}
                        plan_r = tube.tubePlan(P, t2)
                        self.assertIsNotNone(plan_r)
                        self.assertEqual(plan_r.state, 'on')
                        _Qr, mr, _sr, _ctxr = convert_and_rows(P, t2)
                        self.assertTrue(all(e.bend == 15.0 for e in mr))   # fork.40:

        # fork.40: Even Loops in an unrelated root group does not cover strands in g.
        with self.subTest(kind='even_other_group'):
            P, g, made, r = make_base()
            g2 = edit.addItem(P, 'group', None)
            (k,), _ = topology.addEvens(P, [g2.id])
            k.mask = {e.id: [1.0] * len(e.samples) for e in made}
            _c2, t2 = add_strand(P, g, r, dz=0.002)
            plan = self._assert_plan_matches_convert(P, t2)
            self.assertEqual(plan.state, 'on')
            _Q, m2, _s, ctx = convert_and_rows(P, t2)
            self.assertTrue(all(e.bend == 15.0 for e in m2))        # fork.40:
            self.assertTrue(all(ctx.BEND_STATE.get(e.id) == 'on' for e in m2))

        # fork.40: Even Loops in an ancestor group covers strands in descendant group g.
        with self.subTest(kind='even_ancestor_group'):
            P, g, made, r = make_base()
            g2 = edit.addItem(P, 'group', None)
            (k,), _ = topology.addEvens(P, [g2.id])
            k.mask = {e.id: [1.0] * len(e.samples) for e in made}
            _c2, t2 = add_strand(P, g, r, dz=0.002)
            key_other = tube.planKey(P, t2)
            moved_ids, err = groups.moveItems(P, [g.id], g2.id, 'into')
            self.assertIsNone(err)
            self.assertEqual(moved_ids, [g.id])
            self.assertNotIn(g.id, P.roots)
            self.assertEqual(g.parent, g2.id)
            self.assertNotEqual(tube.planKey(P, t2), key_other)
            plan_anc = tube.tubePlan(P, t2)
            self.assertIsNotNone(plan_anc)
            self.assertEqual(plan_anc.state, 'off')
            self.assertEqual(plan_anc.bend, 0.0)
            assert_covered_convert_matches_zero(P, t2)              # fork.40:

        # fork.40: baked Proxy Shell leaves distant strands in the same group enabled.
        with self.subTest(kind='shell_distant'):
            P, g, made, r = make_base()
            (k,), _ = topology.addShells(P, [g.id])
            k.baked = True
            k.mask = {e.id: [1.0] * len(e.samples) for e in made}
            _c3, t3 = add_strand(P, g, r, dz=1.0)
            plan3 = self._assert_plan_matches_convert(P, t3)
            self.assertEqual(plan3.state, 'on')
            _Q, m3, _s, ctx3 = convert_and_rows(P, t3)
            self.assertTrue(all(e.bend == 15.0 for e in m3))        # fork.40:
            self.assertTrue(all(ctx3.BEND_STATE.get(e.id) == 'on' for e in m3))

        # fork.40: distant strand sharing an anchor with a shell's painted edge turns Bend Angle off.
        with self.subTest(kind='shell_welded'):
            P, g, made, r = make_base()
            (k,), _ = topology.addShells(P, [g.id])
            k.baked = True
            k.mask = {e.id: [1.0] * len(e.samples) for e in made}
            c3, t3 = add_strand(P, g, r, dz=1.0)
            key_far = tube.planKey(P, t3)
            c3.anchors[0] = made[0].anchors[0]
            c3.dirty = True
            P.gen += 1
            curves.rebuild_dirty(P)
            self.assertNotEqual(tube.planKey(P, t3), key_far)
            plan_w = tube.tubePlan(P, t3)
            self.assertIsNotNone(plan_w)
            self.assertEqual(plan_w.state, 'off')
            self.assertEqual(plan_w.bend, 0.0)
            assert_covered_convert_matches_zero(P, t3)              # fork.40:

    def test_n_rref_less_modifier_off_equals_bend0(self):
        """Fix 6: legacy modifier without `rRef` falling back to 'off' matches bend=0 bit-for-bit."""
        for step in (0.0015,):
            with self.subTest(step=step):
                out = {}
                for b in (0.0, 15.0):
                    P, _g, _c, t = screen_lock(bend=b, step=step, collapse=False)
                    t.p.pop('rRef', None)
                    _Q, made, _s, ctx = convert_and_rows(P, t)
                    out[b] = (made, ctx)
                made0, ctx0 = out[0.0]
                made15, ctx15 = out[15.0]
                self.assertTrue(all(e.bend == 0 for e in made15))
                self.assertEqual(len(made15), len(made0))
                for e15, e0 in zip(made15, made0):
                    self.assertEqual([xyz(a.pos) for a in e15.anchors], [xyz(a.pos) for a in e0.anchors])
                    self.assertEqual([xyz(p) for p in ctx15.T[e15.id].rows], [xyz(p) for p in ctx0.T[e0.id].rows])

                P15, _g15, _c15, t15 = screen_lock(bend=15.0, step=step, collapse=False)
                t15.p.pop('rRef', None)
                plan = tube.tubePlan(P15, t15)
                self.assertIsNotNone(plan)
                self.assertEqual(plan.state, 'off')
                self.assertEqual(len(plan.fs), len(ctx0.T[made0[0].id].rows))

    def test_o_bd_overflow_loads(self):
        """Fix 8: huge integer `bd` in JSON loads as bend=0.0 without OverflowError; other edges stay 15."""
        P, _g, _c, t = screen_lock(bend=15.0)
        made, _ = tube.convertTube(P, t)
        self.assertGreater(len(made), 1)
        raw = json.loads(IO.project_file_text(P))
        target_id = None
        for item in raw['items']:
            if item['type'] == 'curve':
                item['bd'] = 10**400
                target_id = item['id']
                break
        self.assertIsNotNone(target_id)
        loaded = IO.load_project_text(json.dumps(raw))
        self.assertEqual(loaded.items[target_id].bend, 0.0)
        others = [c for c in loaded.curves() if c.id != target_id]
        self.assertEqual(len(others), len(made) - 1)
        self.assertTrue(all(c.bend == 15.0 for c in others))

    def test_p_shared_anchor_sec_all_bend(self):
        """Fix 11: detachFromConnector and detachGroup copy `sec` only when every detached user has bend > 0."""
        for h_bend in (0.0, 15.0):
            with self.subTest(op='detachFromConnector', h_bend=h_bend):
                P, g, _c, t = screen_lock(bend=15.0, collapse=False)
                made, _ = tube.convertTube(P, t)
                e = made[0]
                a = e.anchors[2]
                a_sec = a.sec
                self.assertIsNotNone(a_sec)
                h = edit.makeCurve(P, g.id)
                h.bend = h_bend
                h.anchors = [a, edit.newAnchor(P, a.pos.clone().add(V3(0.2, 0.0, 0.0)))]
                conn = edit.makeCurve(P, g.id); conn.conn = 'low'
                conn.anchors = [edit.newAnchor(P, a.pos.clone().add(V3(-0.1, 0.0, 0.0))),
                                a, edit.newAnchor(P, a.pos.clone().add(V3(0.1, 0.0, 0.0)))]
                curves.rebuild_dirty(P)
                P.gen += 1
                sel = selection.Selection()
                toast = crowntool.detachFromConnector(P, sel, a)
                self.assertIsNotNone(toast)
                new_a = e.anchors[2]
                self.assertIsNot(new_a, a)
                self.assertIs(h.anchors[0], new_a)
                if h_bend > 0:
                    self.assertEqual(new_a.sec, a_sec)
                else:
                    self.assertIsNone(new_a.sec)

        for h_bend, zero_first in ((0.0, False), (0.0, True), (15.0, False), (15.0, True)):
            with self.subTest(op='detachGroup', h_bend=h_bend, zero_first=zero_first):
                P, g, _c, t = screen_lock(bend=15.0, collapse=False)
                made, _ = tube.convertTube(P, t)
                e = made[0]
                a = e.anchors[2]
                a_sec = a.sec
                self.assertIsNotNone(a_sec)
                h = edit.makeCurve(P, g.id)
                h.bend = h_bend
                h.anchors = [a, edit.newAnchor(P, a.pos.clone().add(V3(0.2, 0.0, 0.0)))]
                if zero_first:
                    g.children.remove(h.id)
                    g.children.insert(0, h.id)
                inside = groups.curvesIn(P, g)
                self.assertEqual(inside.index(h) < inside.index(e), zero_first)
                g2 = edit.addItem(P, 'group', None)
                ext = edit.makeCurve(P, g2.id)
                ext.anchors = [a, edit.newAnchor(P, a.pos.clone().add(V3(-0.2, 0.0, 0.0)))]
                P.gen += 1
                detached = groups.detachGroup(P, g)
                self.assertIsNotNone(detached)
                new_a = e.anchors[2]
                self.assertIsNot(new_a, a)
                self.assertIs(h.anchors[0], new_a)
                self.assertIs(ext.anchors[0], a)
                if h_bend > 0:
                    self.assertEqual(new_a.sec, a_sec)
                else:
                    self.assertIsNone(new_a.sec)

    def test_q_plan_key_ignores_unrelated_edits(self):
        """Fix 3 (round 2): planKey ignores edits to unrelated curves and invalidates when a painted shell curve moves."""
        with self.subTest(case='with_shell_and_even'):               # fork.40: baked shell + even + unrelated curve u
            P, g, _c, t = screen_lock(bend=15.0, collapse=False)
            made, _ = tube.convertTube(P, t)
            curves.rebuild_dirty(P); settle(P)
            (sh,), _ = topology.addShells(P, [g.id])
            sh.baked = True
            sh.mask = {e.id: [1.0] * len(e.samples) for e in made}
            (ev,), _ = topology.addEvens(P, [g.id])
            ev.mask = {e.id: [1.0] * len(e.samples) for e in made}
            c2 = edit.makeCurve(P, g.id)
            c2.anchors = [edit.newAnchor(P, q) for q in screen_points(dz=0.002)]
            curves.rebuild_dirty(P)
            t2 = tube.newTube(P, c2, tube.builtinProfile('Circle'))
            r = t.p['r0']
            t2.p.update(r0=r, r1=r, r2=r, rRef=r, tipLen=0.35, collapse=False, bend=15.0)

            gu = edit.addItem(P, 'group', None)
            u = edit.makeCurve(P, gu.id)
            u.anchors = [edit.newAnchor(P, q) for q in screen_points(dz=2.0)]
            curves.rebuild_dirty(P)

            k1 = tube.planKey(P, t2)
            u.anchors[1].pos.x += 0.05
            u.dirty = True
            curves.rebuild_dirty(P)
            self.assertEqual(tube.planKey(P, t2), k1)

            tube._PLAN_CACHE.clear()
            c0 = tube.PLAN_STATS['computed']
            h0 = tube.PLAN_STATS['hits']
            p1 = tube.tubePlan(P, t2)
            self.assertIsNotNone(p1)
            self.assertEqual(tube.PLAN_STATS['computed'], c0 + 1)
            self.assertEqual(tube.PLAN_STATS['hits'], h0)

            u.anchors[2].pos.y += 0.05
            u.dirty = True
            curves.rebuild_dirty(P)
            p2 = tube.tubePlan(P, t2)
            self.assertIs(p2, p1)
            self.assertEqual(tube.PLAN_STATS['computed'], c0 + 1)
            self.assertEqual(tube.PLAN_STATS['hits'], h0 + 1)

            # Moving an anchor on a painted shell edge changes the shell box and invalidates planKey.
            made[0].anchors[0].pos.z += 0.1
            made[0].dirty = True
            curves.rebuild_dirty(P)
            self.assertNotEqual(tube.planKey(P, t2), k1)

        with self.subTest(case='no_shell'):                         # fork.40: no shells/evens -> moving u keeps planKey
            P0, _g0, _c0, t0 = screen_lock(bend=15.0, collapse=False)
            gu0 = edit.addItem(P0, 'group', None)
            u0 = edit.makeCurve(P0, gu0.id)
            u0.anchors = [edit.newAnchor(P0, q) for q in screen_points(dz=2.0)]
            curves.rebuild_dirty(P0)
            k0 = tube.planKey(P0, t0)
            u0.anchors[1].pos.x += 0.05
            u0.dirty = True
            curves.rebuild_dirty(P0)
            self.assertEqual(tube.planKey(P0, t0), k0)

    def test_r_pick_optional_symmetry(self):
        """E-1 (fork.40): quantized tie-breaking in _pickOptional keeps mirrored tubePlan counts and shares equal."""
        pts = [(0.2 * i, 1.0, 0.1) for i in range(6)]
        P, g, _c, t = make_lock(pts, profile='Quad', bend=15.0, step=0.1,
                                extras=[('noise', {'freq': 8}, False)] * 4, rot1=31, collapse=False)
        P.S.center.x = 0.25
        g.sym = {'on': True, 'axis': 'x'}
        symmetry.applySymmetry(P, g)
        curves.rebuild_dirty(P)
        m = next(x for x in P.tubes() if x.id != t.id)
        a, b = tube.tubePlan(P, t), tube.tubePlan(P, m)
        self.assertIsNotNone(a)
        self.assertIsNotNone(b)
        self.assertEqual(len(a.fs), len(b.fs))
        self.assertEqual(len(a.faces), len(b.faces))
        self.assertEqual(len(a.fr), len(b.fr))
        self.assertLessEqual(max(abs(x - y) for x, y in zip(a.fr, b.fr)), 1e-12)

        # Direct _pickOptional checks with 1e-16 noise (single span and equal-width split spans).
        pool = [0.1, 0.2, 0.3, 0.4, 0.6, 0.7, 0.8, 0.9]
        pool_m = [v + (1e-16 if i % 2 else -1e-16) for i, v in enumerate(pool)]
        for M_a, M_b in (([0.0, 1.0], [0.0, 1.0]), ([0.0, 0.5, 1.0], [0.0, 0.5 - 1e-16, 1.0])):
            with self.subTest(M=M_a):
                ra = tube._pickOptional(M_a, pool, 3)
                rb = tube._pickOptional(M_b, pool_m, 3)
                self.assertEqual(len(ra), len(rb))
                self.assertEqual([pool.index(v) for v in ra if v not in M_a],
                                 [pool_m.index(v) for v in rb if v not in M_b])

    def test_s_close_must_points_keep_tilt(self):
        """E-2 (fork.40): close required anchors (5e-6 apart) survive _bendFr's tol merge and keep Tilt on Convert."""
        xs = [0.0, 0.3, 0.300005, 0.300009, 0.6, 1.0]
        pts = [(x, 1.0, 0.1) for x in xs]

        def build(deg):
            P, _g, c, t = make_lock(pts, profile='Quad', bend=deg, step=0.07,
                                    r0=0.01, r1=0.01, r2=0.01, rRef=0.01, collapse=False)
            t.p = tubeanchor.edited(c, t.p, [c.anchors[2].id], r=90)
            t.dirty = True
            return P, c, t

        P0, _c0, t0 = build(0.0)
        P15, c15, t15 = build(15.0)
        anc_fr = tubeanchor.fractions(c15)
        self.assertEqual(len(anc_fr), 6)

        plan = tube.tubePlan(P15, t15)
        self.assertIsNotNone(plan)
        self.assertEqual(plan.state, 'on')
        for f_anc in anc_fr:
            self.assertLessEqual(min(abs(f - f_anc) for f in plan.fr), 1e-9)

        made0, _ = tube.convertTube(P0, t0)
        made15, _ = tube.convertTube(P15, t15)
        self.assertIsNotNone(made0)
        self.assertIsNotNone(made15)

        def near_band(made):
            return {
                (round(a.pos.x, 9), round(a.pos.y, 9), round(a.pos.z, 9))
                for e in made for a in e.anchors
                if 0.2999 <= a.pos.x <= 0.3001
            }

        band0 = near_band(made0)
        band15 = near_band(made15)
        self.assertGreater(len(band0), 4)
        self.assertEqual(band15, band0)

    def test_t_symmetry_center_offset(self):
        """E-3 / C (fork.40): atan2 turn angles and float-converged bisection keep off-center symmetry <= 1e-12."""
        for name in ('none', 'paint', 'legacy'):
            tol = 1e-12
            P, g, _c, t = make_lock(SHAPES['bend'], profile='Quad', bend=15.0, step=0.1,
                                    extras=test_symmetry_extras.CASES[name], rot1=31, collapse=False)
            P.S.center.x = 0.25
            g.sym = {'on': True, 'axis': 'x'}
            symmetry.applySymmetry(P, g)
            curves.rebuild_dirty(P)
            m = next(x for x in P.tubes() if x.id != t.id)
            self.assertEqual(tube.bendOf(m.p), 15.0)
            with self.subTest(case=name, mode='preview'):
                a, b = tube.tubePlan(P, t), tube.tubePlan(P, m)
                self.assertIsNotNone(a)
                self.assertIsNotNone(b)
                self.assertEqual((a.state, len(a.fs)), (b.state, len(b.fs)))
                self.assertLessEqual(max(abs(x - y) for x, y in zip(a.fs, b.fs)), tol)
                length = sum(p[0].distanceTo(q[0]) for p, q in zip(a.loops, a.loops[1:]))
                worst = min(max(mirrorPt(P, p, 'x').distanceTo(q) for k in range(len(a.loops))
                                for p, q in zip(a.loops[k], b.loops[k][::step])) for step in (1, -1))
                self.assertLessEqual(worst / length, tol)
            with self.subTest(case=name, mode='converted'):
                made_L, _ = tube.convertTube(P, t)
                made_R, _ = tube.convertTube(P, m)
                curves.rebuild_dirty(P)
                settle(P)
                ctx = rows.buildRowTables(P)
                self.assertEqual(len(made_L), len(made_R))
                self.assertEqual(ctx.BEND_STATE.get(made_L[0].id), 'on')
                self.assertEqual(ctx.BEND_STATE.get(made_R[0].id), 'on')
                for e, f in zip(made_L, made_R):
                    self.assertEqual(len(ctx.T[e.id].rows), len(ctx.T[f.id].rows))
                cent = ctx.T[made_L[0].id].comp.cent
                lock_len = sum(p.distanceTo(q) for p, q in zip(cent, cent[1:]))
                worst = min(max(mirrorPt(P, p, 'x').distanceTo(q) for e, f in zip(made_L, R)
                                for p, q in zip(ctx.T[e.id].rows, ctx.T[f.id].rows))
                            for R in (made_R, made_R[::-1]))
                self.assertLessEqual(worst / lock_len, tol)

    def test_u_shell_cover_memo(self):
        """E-4 (fork.40): per-shell cover memo avoids repeated O(m^2) work and invalidates on shell/even edits."""
        P, g, _c, t = screen_lock(bend=15.0, collapse=False)
        r = t.p['r0']
        made, _ = tube.convertTube(P, t)
        curves.rebuild_dirty(P); settle(P)
        (sh,), _ = topology.addShells(P, [g.id])
        sh.baked = True
        sh.mask = {e.id: [1.0] * len(e.samples) for e in made}

        def add_strand(dz):
            c2 = edit.makeCurve(P, g.id)
            c2.anchors = [edit.newAnchor(P, q) for q in screen_points(dz=dz)]
            curves.rebuild_dirty(P)
            t2 = tube.newTube(P, c2, tube.builtinProfile('Circle'))
            t2.p.update(r0=r, r1=r, r2=r, rRef=r, tipLen=0.35, collapse=False, bend=15.0)
            return c2, t2

        _c_near, t_near = add_strand(0.002)
        _c_far, t_far = add_strand(1.0)
        tube._PLAN_CACHE.clear()
        P._memo.pop('cover_shells', None)

        # (1) Repeated planKey and tubePlan across both strands compute the shell box only once.
        with patch.object(tube, '_computeCoverShell', wraps=tube._computeCoverShell) as comp:
            k_near_1 = tube.planKey(P, t_near)
            tube.planKey(P, t_far)
            p_near_1 = tube.tubePlan(P, t_near)
            p_far_1 = tube.tubePlan(P, t_far)
            tube.planKey(P, t_near)
            tube.planKey(P, t_far)
            tube.tubePlan(P, t_near)
            tube.tubePlan(P, t_far)
            self.assertEqual(comp.call_count, 1)
        self.assertEqual(p_near_1.state, 'off')
        self.assertEqual(p_far_1.state, 'on')

        # (2) In-place weight edit recomputes the shell, changes planKey and switches the near strand to 'on'.
        with patch.object(tube, '_computeCoverShell', wraps=tube._computeCoverShell) as comp:
            for W in sh.mask.values():
                W[:] = [0.0] * len(W)
            k_near_2 = tube.planKey(P, t_near)
            p_near_2 = tube.tubePlan(P, t_near)
            self.assertEqual(comp.call_count, 1)
        self.assertNotEqual(k_near_2, k_near_1)
        self.assertEqual(p_near_2.state, 'on')

        # (3) Replacing a painted curve's sample list recomputes the shell.
        for W in sh.mask.values():
            W[:] = [1.0] * len(W)
        k_before_move = tube.planKey(P, t_near)
        old_samples = made[0].samples
        with patch.object(tube, '_computeCoverShell', wraps=tube._computeCoverShell) as comp:
            made[0].anchors[0].pos.z += 0.05
            made[0].dirty = True
            curves.rebuild_dirty(P)
            self.assertIsNot(made[0].samples, old_samples)
            k_after_move = tube.planKey(P, t_near)
            self.assertEqual(comp.call_count, 1)
        self.assertNotEqual(k_after_move, k_before_move)

        # (4) Changing k.def_ (new ShellDef or in-place grid mutation, active or hidden) changes planKey.
        k_def_0 = tube.planKey(P, t_near)
        sh.def_ = model.ShellDef(ns=4, na=4, d=[0.0] * (4 * 4 * 3), v=2)
        k_def_1 = tube.planKey(P, t_near)
        self.assertNotEqual(k_def_1, k_def_0)
        sh.def_.d[0] = 0.25
        k_def_2 = tube.planKey(P, t_near)
        self.assertNotEqual(k_def_2, k_def_1)
        sh.visible = False
        k_hid_0 = tube.planKey(P, t_near)
        sh.def_.d[1] = 0.5
        k_hid_1 = tube.planKey(P, t_near)
        self.assertNotEqual(k_hid_1, k_hid_0)
        sh.def_ = model.ShellDef(ns=4, na=4, d=[0.0] * (4 * 4 * 3), v=1)
        k_hid_2 = tube.planKey(P, t_near)
        self.assertNotEqual(k_hid_2, k_hid_1)

        # (5) Even Loops mask value edits keep planKey unchanged; toggling mask None <-> dict changes planKey.
        (ev,), _ = topology.addEvens(P, [g.id])
        ev.mask = None
        k_ev_none = tube.planKey(P, t_near)
        ev.mask = {made[0].id: [1.0] * len(made[0].samples)}
        k_ev_dict = tube.planKey(P, t_near)
        self.assertNotEqual(k_ev_dict, k_ev_none)
        ev.mask[made[0].id][:] = [0.0] * len(made[0].samples)
        self.assertEqual(tube.planKey(P, t_near), k_ev_dict)
        ev.mask = {made[1].id: [0.5] * len(made[1].samples)}
        self.assertEqual(tube.planKey(P, t_near), k_ev_dict)
        ev.mask = None
        self.assertEqual(tube.planKey(P, t_near), k_ev_none)

    def test_v_split_ends_collapse_tip_sec(self):
        """E-5 (fork.40): splitEnds copies tip `sec` onto E2 only when c and every moved tip user have bend > 0."""
        scale_px = 10000.0
        view = anchorbrush.BrushView(
            screen=lambda p: (p.x * scale_px, p.y * scale_px, 0.5),
            ray=lambda m: raycast.Ray(V3(m[0] / scale_px, m[1] / scale_px, 10.0), V3(0.0, 0.0, -1.0)),
            cam_dir=V3(0.0, 0.0, -1.0), cam_pos=V3(0.0, 0.0, 10.0), H=scale_px,
        )

        for other_bend, c_bend in ((0.0, 15.0), (15.0, 0.0), (15.0, 15.0)):
            with self.subTest(other_bend=other_bend, c_bend=c_bend):
                P, _g, _c, t = screen_lock(bend=15.0, collapse=True)
                made, _ = tube.convertTube(P, t)
                curves.rebuild_dirty(P)
                c = made[0]
                E = c.anchors[-1]
                E_sec = E.sec
                self.assertIsNotNone(E_sec)
                c.bend = c_bend
                for h in edit.curvesWith(P, E):
                    if h is not c:
                        h.bend = other_bend
                k_fork = 2
                pt = c.anchors[k_fork].pos
                m = view.screen(pt)[:2]
                ch = {'curve': c, 'i': k_fork * 24, 't': 0.0, 'point': pt.clone(), 'seg': k_fork}
                res = scissors.splitEnds(P, ch, m, view, 30.0, P.S.scale)
                self.assertIn('branch', res)
                nb = res['branch']
                E2 = nb.anchors[-1]
                self.assertIsNot(E2, E)
                users = [h for h in edit.curvesWith(P, E2) if h is not nb]
                self.assertTrue(users)
                if other_bend == 0.0:
                    self.assertTrue(any(h.bend == 0 for h in users))
                if c_bend > 0 and all(h.bend > 0 for h in users):
                    self.assertEqual(E2.sec, E_sec)
                else:
                    self.assertIsNone(E2.sec)

    def test_w_symmetry_discrete_decisions(self):
        """A (round 4): tolerant discrete decisions keep all four mirror repros and direct helpers symmetric."""
        repros = [
            ('repro1_02_noise4', [(0.2 * i, 1.0, 0.1) for i in range(6)], 0.1, [('noise', {'freq': 8}, False)] * 4),
            ('repro2_025_noise4', [(0.25 * i, 1.0, 0.1) for i in range(5)], 0.1, [('noise', {'freq': 8}, False)] * 4),
            ('repro3_halfquantum_noise4',
             [(x, 1.0, 0.1) for x in ([0.1999999995 * i for i in range(5)] + [1.0])],
             0.1, [('noise', {'freq': 8}, False)] * 4),
            ('repro4_250rings_noise3', [(i / 2, 1.0, 0.1) for i in range(3)], 0.04, [('noise', {'freq': 3}, False)]),
        ]
        for name, pts, step, extras in repros:
            with self.subTest(repro=name):
                P, g, _c, t = make_lock(pts, profile='Quad', bend=15.0, step=step, extras=extras, rot1=31, collapse=False)
                P.S.center.x = 0.25
                g.sym = {'on': True, 'axis': 'x'}
                symmetry.applySymmetry(P, g)
                curves.rebuild_dirty(P)
                m = next(x for x in P.tubes() if x.id != t.id)
                a, b = tube.tubePlan(P, t), tube.tubePlan(P, m)
                self.assertIsNotNone(a)
                self.assertIsNotNone(b)
                self.assertEqual(a.state, b.state)
                self.assertEqual(len(a.fs), len(b.fs))
                self.assertEqual(len(a.faces), len(b.faces))
                self.assertEqual(len(a.fr), len(b.fr))
                self.assertEqual(a.nr, b.nr)
                self.assertLessEqual(max(abs(x - y) for x, y in zip(a.fr, b.fr)), 1e-12)
                self.assertLessEqual(max(abs(x - y) for x, y in zip(a.fs, b.fs)), 1e-12)
                length = sum(p[0].distanceTo(q[0]) for p, q in zip(a.loops, a.loops[1:]))
                worst = min(max(mirrorPt(P, p, 'x').distanceTo(q) for k in range(len(a.loops))
                                for p, q in zip(a.loops[k], b.loops[k][::step_dir])) for step_dir in (1, -1))
                self.assertLessEqual(worst / length, 1e-12)

        # Direct unit checks of sections.py tolerance helpers.
        self.assertEqual(sections.bTol(), 1e-9)
        self.assertEqual(sections.bTol(0.5), 1e-9)
        self.assertAlmostEqual(sections.bTol(250.0), 2.5e-7, places=18)
        self.assertAlmostEqual(sections.bTol(math.inf, 2.0), 2e-9, places=18)
        self.assertEqual(sections.bCeil(250.0000000001), 250)
        self.assertEqual(sections.bCeil(249.9999999999), 250)
        self.assertEqual(sections.bCeil(250.001), 251)
        self.assertEqual(sections.bCeil(2.0 + 1e-14), 2)
        self.assertEqual(sections.bFloor(3.0 - 1e-13), 3)
        self.assertEqual(sections.bFloor(3.0 + 1e-13), 3)
        self.assertEqual(sections.bFloor(2.999), 2)
        self.assertEqual(sections.bRound(2.5 - 1e-13), 3)
        self.assertEqual(sections.bRound(2.5 + 1e-13), 3)
        self.assertEqual(sections.bRound(2.4), 2)
        self.assertEqual(sections.bRound(-0.5 - 1e-13), 0)
        self.assertEqual(sections.bRound(-0.5 + 1e-13), 0)
        self.assertTrue(sections.bLe(3.0 + 1e-13, 3.0, 3.0))
        self.assertFalse(sections.bLt(3.0 - 1e-13, 3.0, 3.0))
        self.assertTrue(sections.bLt(3.0 - 1e-6, 3.0, 3.0))
        self.assertFalse(sections.bGt(3.0 + 1e-13, 3.0, 3.0))
        self.assertTrue(sections.bGt(3.0 + 1e-6, 3.0, 3.0))
        self.assertTrue(sections.bGe(0.25 / 159 - 1e-16, 0.25 / 159, 1.0))
        self.assertTrue(math.isinf(sections.bCeil(math.inf)))
        self.assertTrue(math.isnan(sections.bRound(math.nan)))
        self.assertFalse(sections.bLt(math.inf, 1.0, 1.0))
        self.assertTrue(sections.bLt(1.0, math.inf, 1.0))
        self.assertIsNone(sections.bArgBest([], lambda x: x))
        self.assertIsNone(sections.bArgLeast([], lambda x: x))
        self.assertEqual(sections.bArgBest([(0, 1.0), (1, 1.0 + 1e-13)], lambda x: x[1], tie=lambda x: -x[0]), (0, 1.0))
        self.assertEqual(sections.bArgLeast([(0, 1.0 + 1e-13), (1, 1.0)], lambda x: x[1], tie=lambda x: x[0]), (0, 1.0 + 1e-13))

        # Direct _pickOptional check at half-quantum width 0.1999999995 vs ± 1e-16.
        for M_a in (
            [0.1999999995 * i for i in range(6)],
            [0.1999999995 * i for i in range(5)] + [1.0],
        ):
            with self.subTest(pick_M=M_a[-1]):
                M_b = [M_a[0]] + [v + (1e-16 if i % 2 else -1e-16) for i, v in enumerate(M_a[1:-1], 1)] + [M_a[-1]]
                pool = [k / 159 for k in range(1, 159) if all(abs(k / 159 - u) >= 0.005 for u in M_a)]
                pool_b = [v + (1e-16 if i % 2 else -1e-16) for i, v in enumerate(pool)]
                ra = tube._pickOptional(M_a, pool, 30)
                rb = tube._pickOptional(M_b, pool_b, 30)
                ma, mb = set(M_a), set(M_b)
                self.assertEqual([pool.index(v) for v in ra if v not in ma],
                                 [pool_b.index(v) for v in rb if v not in mb])

        # Direct bendSections plateau check: two equal 30° corners inside one span, perturbed by ± 1e-15.
        a30 = math.radians(30.0)
        a60 = math.radians(60.0)
        dirs = (V3(1.0, 0.0, 0.0), V3(math.cos(a30), math.sin(a30), 0.0), V3(math.cos(a60), math.sin(a60), 0.0))
        cl = [V3(0.0, 0.0, 0.0)]
        for d in dirs:
            for _ in range(20):
                cl.append(cl[-1].clone().addScaledVector(d, 0.05))
        rng = random.Random(37)
        cl_p = [V3(p.x + rng.choice((-1.0, 1.0)) * 1e-15,
                   p.y + rng.choice((-1.0, 1.0)) * 1e-15,
                   p.z + rng.choice((-1.0, 1.0)) * 1e-15) for p in cl]
        for kw in ({'cap': 3}, {'angles': (30.0,)}):
            with self.subTest(plateau=kw):
                res_a = tube.bendSections(cl, [0.0, 1.0], **kw)
                res_b = tube.bendSections(cl_p, [0.0, 1.0], **kw)
                self.assertEqual(len(res_a), 3)
                self.assertEqual(len(res_b), 3)
                self.assertLessEqual(max(abs(x - y) for x, y in zip(res_a, res_b)), 1e-12)

    def test_x_symmetry_stress(self):
        """A (round 4): seeded stress (>= 100 cases) for X-symmetry invariance across Bend Angle > 0.
        Hard tiers: exact discrete counts/state and <= SYM_NOISE_TOL (1e-9) mirror error (skipping fork.39 'off' fallbacks); <= 12 cases may exceed 1e-12."""
        rng = random.Random(37)
        steps = (0.04, 0.07, 0.1, 0.0123)
        profiles = ('Quad', 'Circle')
        centers = (0.0, 0.25, 0.1, 1.0 / 3.0)

        def make_closed(n_pts, rx=0.25, ry=0.25):
            return [(0.85 + rx * math.cos(2 * math.pi * k / n_pts),
                     1.2 + ry * math.sin(2 * math.pi * k / n_pts), 0.15) for k in range(n_pts)]

        def make_random_pts():
            k = rng.randint(3, 7)
            pts = []
            y = 1.0
            for _ in range(k):
                pts.append((rng.uniform(0.45, 1.25), y + rng.uniform(-0.04, 0.04), rng.uniform(0.1, 0.45)))
                y += 0.25
            return pts

        structured = [
            ('k025_5', [(0.25 * k, 1.0, 0.1) for k in range(5)], False),
            ('k025_4', [(0.25 * k, 1.0, 0.1) for k in range(4)], False),
            ('k02_6', [(0.2 * k, 1.0, 0.1) for k in range(6)], False),
            ('i_half', [(i / 2.0, 1.0, 0.1) for i in range(3)], False),
            ('right_angle', [(0.5, 1.0, 0.15), (0.5, 1.5, 0.15), (1.0, 1.5, 0.15), (1.0, 2.0, 0.15)], False),
            ('zigzag', [(0.5 + 0.25 * i, 1.0 + 0.25 * (i % 2), 0.15) for i in range(6)], False),
            ('bend_shape', list(SHAPES['bend']), False),
            ('closed_5', make_closed(5), True),
            ('closed_6', make_closed(6), True),
        ]

        extras_pool = [
            ('none', ()),
            ('noise3', (('noise', {'freq': 3}, False),)),
            ('noise8_1', (('noise', {'freq': 8}, False),)),
            ('noise8_2', (('noise', {'freq': 8}, False),) * 2),
            ('noise8_3', (('noise', {'freq': 8}, False),) * 3),
            ('noise8_4', (('noise', {'freq': 8}, False),) * 4),
            ('curl_1', (('curl', {'d0': 0.5, 'd1': 0.5, 'd2': 0.5, 'd3': 0.5,
                                  'follow': True, 'phase': 40, 'spin': -25}, False),)),
            ('mask_only', (('mask', {}, True),)),
            ('mask_noise3', (('mask', {}, True), ('noise', {'freq': 3}, False))),
        ]
        sym_case_items = list(test_symmetry_extras.CASES.items())
        for cname, cex in sym_case_items:
            extras_pool.append((f'sym_{cname}', cex))

        cases = []
        for idx, (cname, cex) in enumerate(sym_case_items):
            sname, pts, closed = structured[idx % len(structured)]
            step = steps[idx % len(steps)]
            prof = profiles[idx % len(profiles)]
            collapse = False if closed else bool(idx % 2)
            rot1 = (0, 31)[idx % 2]
            cx = centers[idx % len(centers)]
            cases.append((f'{sname}/{cname}', pts, closed, f'sym_{cname}', cex, step, prof, collapse, rot1, cx))

        while len(cases) < 112:
            if rng.random() < 0.55:
                sname, pts, closed = rng.choice(structured)
            else:
                pts = make_random_pts()
                sname, closed = f'rand_{len(pts)}', False
            ename, cex = rng.choice(extras_pool)
            step = rng.choice(steps)
            prof = rng.choice(profiles)
            collapse = False if closed else rng.choice((True, False))
            rot1 = rng.choice((0, 31))
            cx = rng.choice(centers)
            cases.append((f'{sname}/{ename}', pts, closed, ename, cex, step, prof, collapse, rot1, cx))

        tube._PLAN_CACHE.clear()
        failures = []
        worst_dists = []
        for idx, (label, pts, closed, ename, cex, step, prof, collapse, rot1, cx) in enumerate(cases):
            desc = (f'case {idx} [{label} closed={closed} step={step} prof={prof} '
                    f'collapse={collapse} rot1={rot1} cx={cx}]')
            P, g, c, t = make_lock(pts, profile=prof, closed=closed, bend=15.0, step=step,
                                   extras=cex, rot1=rot1, collapse=collapse)
            if ename == 'sym_anchor' and len(c.anchors) > 1:
                t.p = tubeanchor.edited(c, t.p, [c.anchors[1].id], f=0.3)
                t.dirty = True
            elif ename == 'sym_tilt' and len(c.anchors) > 1:
                t.p = tubeanchor.edited(c, t.p, [c.anchors[1].id], r=90)
                t.dirty = True
            P.S.center.x = cx
            g.sym = {'on': True, 'axis': 'x'}
            symmetry.applySymmetry(P, g)
            curves.rebuild_dirty(P)
            m = next(x for x in P.tubes() if x.id != t.id)
            a, b = tube.tubePlan(P, t), tube.tubePlan(P, m)
            if a is None or b is None:
                failures.append(f'{desc}: plan is None (a={a is not None}, b={b is not None})')
                continue
            if a.state != b.state:
                failures.append(f'{desc}: state {a.state!r} != {b.state!r}')
            if a.state == 'off' and b.state == 'off':
                # Both plans fell back to the untouched fork.39 path (bend == 0), so check only tier (a) state equality.
                continue
            if len(a.fs) != len(b.fs):
                failures.append(f'{desc}: len(fs) {len(a.fs)} != {len(b.fs)}')
            if len(a.faces) != len(b.faces):
                failures.append(f'{desc}: len(faces) {len(a.faces)} != {len(b.faces)}')
            if len(a.fr) != len(b.fr):
                failures.append(f'{desc}: len(fr) {len(a.fr)} != {len(b.fr)}')
            if a.nr != b.nr:
                failures.append(f'{desc}: nr {a.nr} != {b.nr}')
            worst_dist = 0.0
            if len(a.fr) == len(b.fr):
                d_fr = max(abs(x - y) for x, y in zip(a.fr, b.fr))
                if not (d_fr <= SYM_NOISE_TOL):
                    failures.append(f'{desc}: max|fr|={d_fr:.3e}')
            if len(a.fs) == len(b.fs):
                d_fs = max(abs(x - y) for x, y in zip(a.fs, b.fs))
                if not (d_fs <= SYM_NOISE_TOL):
                    failures.append(f'{desc}: max|fs|={d_fs:.3e}')
                length = sum(p[0].distanceTo(q[0]) for p, q in zip(a.loops, a.loops[1:]))
                worst = min(max(mirrorPt(P, p, 'x').distanceTo(q) for k in range(len(a.loops))
                                for p, q in zip(a.loops[k], b.loops[k][::step_dir])) for step_dir in (1, -1))
                prev_dist = worst / length
                if prev_dist > worst_dist:
                    worst_dist = prev_dist
                if not (prev_dist <= SYM_NOISE_TOL):
                    failures.append(f'{desc}: preview worst/len={prev_dist:.3e}')
            if idx % 5 == 0:
                made_L, _ = tube.convertTube(P, t)
                made_R, _ = tube.convertTube(P, m)
                curves.rebuild_dirty(P)
                settle(P)
                ctx = rows.buildRowTables(P)
                if len(made_L) != len(made_R):
                    failures.append(f'{desc}: convert len(made) {len(made_L)} != {len(made_R)}')
                elif any(len(ctx.T[e.id].rows) != len(ctx.T[f.id].rows) for e, f in zip(made_L, made_R)):
                    failures.append(f'{desc}: convert row counts {[len(ctx.T[e.id].rows) for e in made_L]} != '
                                    f'{[len(ctx.T[f.id].rows) for f in made_R]}')
                else:
                    cent = ctx.T[made_L[0].id].comp.cent
                    lock_len = sum(p.distanceTo(q) for p, q in zip(cent, cent[1:]))
                    worst_c = min(max(mirrorPt(P, p, 'x').distanceTo(q) for e, f in zip(made_L, R)
                                      for p, q in zip(ctx.T[e.id].rows, ctx.T[f.id].rows))
                                  for R in (made_R, made_R[::-1]))
                    conv_dist = worst_c / lock_len
                    if conv_dist > worst_dist:
                        worst_dist = conv_dist
                    if not (conv_dist <= SYM_NOISE_TOL):
                        failures.append(f'{desc}: convert worst/len={conv_dist:.3e}')
            worst_dists.append((desc, worst_dist))
        self.assertEqual(failures, [], '\n' + '\n'.join(failures))
        # Pins the measured level (5 of 112 after R1.1) with headroom so that a new amplification source is noticed;
        # the residue is round-off amplified in the fork.39 stages and in the curvature estimate of bendSteps (no discrete flip).
        above_strict = [f'{d}: worst/len={v:.3e}' for d, v in worst_dists if v > 1e-12]
        self.assertLessEqual(len(above_strict), 12,
                             f'{len(above_strict)} cases > 1e-12:\n' + '\n'.join(above_strict))

    def test_y_convert_exact_shell_cover(self):
        """B (round 4): Convert checks real Even Loops / Proxy Shell cover without changing preview or mutating P."""
        P, g, _c, t = screen_lock(bend=15.0, collapse=False, r0=0.08, r1=0.08, r2=0.08, rRef=0.08)
        made, _ = tube.convertTube(P, t)
        curves.rebuild_dirty(P); settle(P)
        (k,), _ = topology.addShells(P, [g.id])
        k.baked = True
        k.mask = {made[0].id: [1.0] * len(made[0].samples)}
        c2 = edit.makeCurve(P, g.id)
        c2.anchors = [edit.newAnchor(P, q) for q in screen_points()]
        curves.rebuild_dirty(P)
        t2 = tube.newTube(P, c2, tube.builtinProfile('Circle'))
        t2.p.update(r0=0.005, r1=0.005, r2=0.005, rRef=0.005, tipLen=0.35, collapse=False, bend=15.0)

        # Preview stays conservative ('on').
        plan = tube.tubePlan(P, t2)
        self.assertIsNotNone(plan)
        self.assertEqual(plan.state, 'on')
        self.assertEqual(plan.bend, 15.0)

        # Exact check detects cover and leaves P untouched.
        before_text = IO.project_file_text(P)
        before_meta = (P.uid, P.gen, P.rev)
        self.assertTrue(tube._convertCovered(P, t2, 15.0))
        self.assertEqual(IO.project_file_text(P), before_text)
        self.assertEqual((P.uid, P.gen, P.rev), before_meta)

        # Convert on deep copy matches explicit bend=0 Convert bit-for-bit (anchors, no 'bd', saved text, rows).
        Q15 = copy.deepcopy(P)
        m15, _ = tube.convertTube(Q15, Q15.items[t2.id])
        self.assertIsNotNone(m15)
        self.assertTrue(all(e.bend == 0 for e in m15))
        text15 = IO.project_file_text(Q15)
        raw15 = json.loads(text15)
        m15_ids = {e.id for e in m15}
        self.assertTrue(all('bd' not in it for it in raw15['items'] if it['id'] in m15_ids))

        Q0 = copy.deepcopy(P)
        t0 = Q0.items[t2.id]
        t0.p = {**t0.p, 'bend': 0}
        m0, _ = tube.convertTube(Q0, t0)
        self.assertIsNotNone(m0)
        self.assertEqual(len(m15), len(m0))
        for e15, e0 in zip(m15, m0):
            self.assertEqual(
                [(a.pos.x, a.pos.y, a.pos.z, a.sec) for a in e15.anchors],
                [(a.pos.x, a.pos.y, a.pos.z, a.sec) for a in e0.anchors],
            )
        self.assertEqual(text15, IO.project_file_text(Q0))

        Q15.items[k.id].visible = False; Q15.gen += 1
        curves.rebuild_dirty(Q15); settle(Q15)
        ctx15 = rows.buildRowTables(Q15)
        Q0.items[k.id].visible = False; Q0.gen += 1
        curves.rebuild_dirty(Q0); settle(Q0)
        ctx0 = rows.buildRowTables(Q0)
        for e15, e0 in zip(m15, m0):
            r15 = ctx15.T[e15.id].rows
            r0 = ctx0.T[e0.id].rows
            self.assertEqual(len(r15), len(r0))
            for p, q in zip(r15, r0):
                self.assertEqual((p.x, p.y, p.z), (q.x, q.y, q.z))

        # Far strand (dz=1.0) is not covered and still converts with bend == 15.0 and BEND_STATE == 'on'.
        c3 = edit.makeCurve(P, g.id)
        c3.anchors = [edit.newAnchor(P, q) for q in screen_points(dz=1.0)]
        curves.rebuild_dirty(P)
        t3 = tube.newTube(P, c3, tube.builtinProfile('Circle'))
        t3.p.update(r0=0.005, r1=0.005, r2=0.005, rRef=0.005, tipLen=0.35, collapse=False, bend=15.0)
        self.assertFalse(tube._convertCovered(P, t3, 15.0))
        _Q3, m3, _s3, ctx3 = convert_and_rows(P, t3)
        self.assertTrue(all(e.bend == 15.0 for e in m3))
        self.assertTrue(all(ctx3.BEND_STATE.get(e.id) == 'on' for e in m3))

        # Without any shell or Even Loops item, _convertCovered returns False immediately.
        P_plain, _gp, _cp, t_plain = screen_lock(bend=15.0, collapse=False)
        self.assertFalse(tube._convertCovered(P_plain, t_plain, 15.0))

    def test_z_closed_end_section(self):
        """D (round 4): closed curve with near-duplicate last anchor keeps exact end section 1.0."""
        for eps in (1e-6, 1e-8, 1e-3):
            with self.subTest(eps=eps):
                pts = [(0.0, 1.0, 0.1), (1.0, 1.0, 0.1), (1.0, 2.0, 0.1), (0.0, 2.0, 0.1), (0.0, 1.0 + eps, 0.1)]
                P, _g, c, t = make_lock(pts, profile='Quad', closed=True, bend=15.0, step=0.1,
                                        r0=0.05, r1=0.05, r2=0.05, rRef=0.05, collapse=False)
                t.p = tubeanchor.edited(c, t.p, [c.anchors[-1].id], r=90)
                t.dirty = True
                plan = tube.tubePlan(P, t)
                self.assertIsNotNone(plan)
                self.assertEqual(plan.fr[-1], 1.0)
                self.assertTrue(all(a < b for a, b in zip(plan.fr, plan.fr[1:])))
                self.assertLessEqual(len(plan.fr), tube.SEC_CAP)
                end_ring = tube.ringsAt(P, t, c, [1.0], tube.bendRingCount(P, t, c))[0]
                Q = copy.deepcopy(P)
                made, _ = tube.convertTube(Q, Q.items[t.id])
                self.assertIsNotNone(made)
                self.assertEqual(len(made), len(end_ring))
                used = set()
                for e in made:
                    pt = e.anchors[-1].pos
                    best_j = min((j for j in range(len(end_ring)) if j not in used),
                                 key=lambda j: pt.distanceTo(end_ring[j]))
                    self.assertLessEqual(pt.distanceTo(end_ring[best_j]), 1e-9)
                    used.add(best_j)

    def test_y2_cover_check_failure_converts_at_zero(self):
        """Codex final review P1-B: a failing exact cover check never leaves Bend on; Convert falls back to 0°."""
        P, g, _c, t = screen_lock(bend=15.0, collapse=False, r0=0.08, r1=0.08, r2=0.08, rRef=0.08)
        made, _ = tube.convertTube(P, t)
        curves.rebuild_dirty(P); settle(P)
        (k,), _ = topology.addShells(P, [g.id])
        k.baked = True
        k.mask = {made[0].id: [1.0] * len(made[0].samples)}
        c2 = edit.makeCurve(P, g.id)
        c2.anchors = [edit.newAnchor(P, q) for q in screen_points()]
        curves.rebuild_dirty(P)
        t2 = tube.newTube(P, c2, tube.builtinProfile('Circle'))
        t2.p.update(r0=0.005, r1=0.005, r2=0.005, rRef=0.005, tipLen=0.35, collapse=False, bend=15.0)
        Q0 = copy.deepcopy(P)
        t0 = Q0.items[t2.id]; t0.p = {**t0.p, 'bend': 0}
        m0, _ = tube.convertTube(Q0, t0)
        real = copy.deepcopy

        def boom(x, memo=None, _nil=[]):
            if x is P:
                raise RecursionError('injected')
            return real(x, memo)
        copy.deepcopy = boom
        try:
            self.assertTrue(tube._convertCovered(P, t2, 15.0))
            m15, _ = tube.convertTube(P, t2)
        finally:
            copy.deepcopy = real
        self.assertTrue(all(e.bend == 0 for e in m15))
        self.assertEqual(IO.project_file_text(P), IO.project_file_text(Q0))

    def test_y3_cover_check_skips_inert_sets(self):
        """An unbaked Proxy Shell or a Relax-only Even Loops cannot cover a lock: no copy, no row pass."""
        P, g, _c, t = screen_lock(bend=15.0, collapse=False)
        (k,), _ = topology.addShells(P, [g.id])
        k.baked = False
        k.mask = {}
        real = copy.deepcopy
        calls = []

        def spy(x, memo=None, _nil=[]):
            if x is P:
                calls.append(1)
            return real(x, memo)
        copy.deepcopy = spy
        try:
            self.assertFalse(tube._convertCovered(P, t, 15.0))
        finally:
            copy.deepcopy = real
        self.assertEqual(calls, [])


if __name__ == '__main__':
    unittest.main()
