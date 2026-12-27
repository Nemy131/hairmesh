# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Riel
# Ported from Stylized HairMesh Creator 1.0.3 by catarackta (https://catarackta.netlify.app/), used with the author's permission.
"""Cross-sections of a converted modifier's lock (1.0.1): the curves `para` made by Convert to curves & walls, every
anchor with its section number (a.sec, file key `sc`). Pure Python, no bpy.

  lockSecs (1599)          anchor id -> section number of the lock's curves, or None
  curveSecAt (1628)        the section number at a point of one curve
  resampleParallel (1637)  the lock's curves resampled by section (buildRowTables' `para` branch, 2601-2619)

lockSecs and curveSecAt lived in scissors.py (3.8a, the wall cut of such a lock); they moved here in 4.1 so that the
row tables (rows.py) read them without importing the scissors (which import edit / weld)."""
from bisect import bisect_left
import math
from functools import cmp_to_key

import numpy as np

from .geom import CHUNK, arcLengths
from .js import clamp, js_max, js_or
from .vec3 import Vec3

INF = math.inf


def _cmp(v):
    # a comparator's result as Array.prototype.sort reads it (only the sign; NaN as 0)
    return -1 if v < 0 else 1 if v > 0 else 0


# Cross-sections of a converted modifier's lock (c.para curves): every anchor has a section number (a.sec — anchor k of
# the edges made by Convert is section k, a cut's anchors get the section they lie in). Anchors without one (put in
# later — RMB, a cut's end, Insert…) lie between their curve's neighbours that have one: by arc length. Files from
# before a.sec: the curves with the most common anchor count number theirs by index. → Map anchor → section, or null
# when the curves don't make one lock of sections (not increasing along a curve, different first / last section).
def lockSecs(cs):
    """port of lockSecs (hair-modeler.clean.html:1599): anchor id -> section number, or None when the curves don't
    make one lock of sections (not increasing along a curve, different first / last section)"""
    sec = {}
    for c in cs:
        for a in c.anchors:
            if a.sec is not None:
                sec[a.id] = a.sec
    if not sec:
        cnt = {}
        for c in cs:
            cnt[len(c.anchors)] = cnt.get(len(c.anchors), 0) + 1
        n = sorted(cnt.items(), key=cmp_to_key(lambda x, y: _cmp((y[1] - x[1]) or (y[0] - x[0]))))[0][0]
        for c in cs:
            if len(c.anchors) == n:
                for k, a in enumerate(c.anchors):
                    if a.id not in sec:
                        sec[a.id] = k
    for c in cs:
        A = c.anchors
        if all(a.id in sec for a in A):
            continue
        if c.arc is None or len(c.samples) != (len(A) - 1) * 24 + 1:
            return None
        for k in range(len(A)):
            if A[k].id in sec:
                continue
            i = k - 1; j = k + 1
            while i >= 0 and A[i].id not in sec:
                i -= 1
            while j < len(A) and A[j].id not in sec:
                j += 1
            if i < 0 or j >= len(A):
                return None
            si = sec[A[i].id]; sj = sec[A[j].id]
            ak = c.arc[k * 24]; ai = c.arc[i * 24]; aj = c.arc[j * 24]
            sec[A[k].id] = si + (sj - si) * (ak - ai) / js_or(aj - ai, 1)
    f = cs[0].anchors; s0 = sec.get(f[0].id); s1 = sec.get(f[len(f) - 1].id)
    for c in cs:
        S = [sec.get(a.id) for a in c.anchors]
        if abs(S[0] - s0) > 1e-3 or abs(S[len(S) - 1] - s1) > 1e-3:
            return None
        for k in range(1, len(S)):
            if not (S[k] > S[k - 1]):
                return None
    return sec


def curveSecAt(c, sec, p):
    # port of curveSecAt (hair-modeler.clean.html:1628): the section number at point p of curve c (its nearest sample)
    bi = 0; bd = INF
    for i, s in enumerate(c.samples):
        d = s.p.distanceToSquared(p)
        if d < bd:
            bd = d; bi = i
    k = min(c.samples[bi].seg, len(c.anchors) - 2); a0 = c.arc[k * 24]; a1 = c.arc[(k + 1) * 24]
    s0 = sec[c.anchors[k].id]; s1 = sec[c.anchors[k + 1].id]
    return s0 + (s1 - s0) * clamp((c.arc[bi] - a0) / js_or(a1 - a0, 1), 0, 1)


# The curves of such a lock, n points each, resampled by section: point i is the same cross-section on every curve
# (inside a segment each curve goes by its own arc length). The spacing follows the mean arc length per section.
# (Plain resample by arc length slides the edges of a curl apart: the outer edge of a turn is far longer than the inner.)
def resampleParallel(cs, n, sec, places=None, memo=None):
    """port of resampleParallel (hair-modeler.clean.html:1637). `sec`: lockSecs(cs) (anchor id -> section).
    fork.40: optional `places` list receives each sample's section-space coordinate `s`. memo (speed only): a dict the
    caller keeps for further calls on the same curves and sections, another n; memo['A'] is then the points of this call
    as one n × 3 array per curve, or None when they were not made on arrays.

    The original groups the samples into a sparse array by segment (`out[s.seg]`); forEach and the sum of the
    segment lengths skip its holes, map keeps them: a hole is None here, with the same skips."""
    if memo is None:
        memo = {}
    memo['A'] = None
    if 'per' in memo:                                               # (only kept for the array form)
        return _resampleArrays(memo['per'], n, places, memo)
    per = []
    for c in cs:
        out = []
        for s in c.samples:                                         # (out[s.seg] = out[s.seg] || []).push(s.p)
            while len(out) <= s.seg:
                out.append(None)
            if out[s.seg] is None:
                out[s.seg] = []
            out[s.seg].append(s.p)
        for si, Pp in enumerate(out):                               # a segment ends where the next starts
            if Pp is None:
                continue
            nx = out[si + 1] if si + 1 < len(out) else None
            if nx:
                Pp.append(nx[0])
        segs = []
        for Pp in out:
            if Pp is None:
                segs.append(None); continue
            segs.append((Pp, arcLengths(Pp)))
        C = [0]
        for g in segs:
            if g is not None:
                C.append(C[len(C) - 1] + g[1][len(g[1]) - 1])
        per.append((segs, C, [sec.get(a.id) for a in c.anchors]))

    if n > 1 and all(_plain(q) for q in per):
        memo['per'] = [_arrays(q) for q in per]
        return _resampleArrays(memo['per'], n, places, memo)

    def where(q, s):
        S = q[2]; k = max(min(bisect_left(S, s, 1) - 1, len(S) - 2), 0)   # fork.40: first k with S[k + 1] >= s, as the walk found it
        return k, clamp((s - S[k]) / js_or(S[k + 1] - S[k], 1), 0, 1)

    def length(q, s):
        k, t = where(q, s); C = q[1]
        return C[k] + t * (C[k + 1] - C[k])

    def at(g, t):
        Pp, L = g
        if len(Pp) < 2:
            return Pp[0].clone()
        d = t * L[len(L) - 1]; j = 0
        while j < len(Pp) - 2 and L[j + 1] < d:
            j += 1
        sl = L[j + 1] - L[j]
        return Pp[j].clone().lerp(Pp[j + 1], clamp((d - L[j]) / sl, 0, 1) if sl > 0 else 0)
    # mean arc length against the section, finely sampled, then read back at n even steps
    S = per[0][2]; s0 = S[0]; s1 = S[len(S) - 1]; K = js_max(400, n * 4); Ls = [0]; Ss = [s0]
    for i in range(1, K + 1):
        s = s0 + (s1 - s0) * i / K; Ss.append(s)
        acc = 0
        for q in per:                                               # per.reduce((a, q) => a + len(q, s), 0), in order
            acc = acc + length(q, s)
        Ls.append(acc / len(per))
    tot = js_or(Ls[K], 1e-9); out = [[] for _ in cs]
    j = 0
    for i in range(n):
        d = tot * i / (n - 1)
        while j < K - 1 and Ls[j + 1] < d:
            j += 1
        s = Ss[j] + (Ss[j + 1] - Ss[j]) * clamp((d - Ls[j]) / js_or(Ls[j + 1] - Ls[j], 1), 0, 1)
        if places is not None:
            places.append(s)
        for ci, q in enumerate(per):
            k, t = where(q, s)
            out[ci].append(at(q[0][k], t))
    return out


def _plain(q):
    """whether curve q of resampleParallel is one _resampleArrays takes: no hole, two points or more in every segment,
    a finite, rising section number at every anchor, finite lengths"""
    segs, C, S = q
    if len(S) < 2 or len(segs) < len(S) - 1 or any(g is None or len(g[0]) < 2 for g in segs):
        return False
    if any(isinstance(s, bool) or not isinstance(s, (int, float)) or not abs(s) < 1e9 for s in S):
        return False
    return all(a < b for a, b in zip(S, S[1:])) and C[-1] - C[-1] == 0


def _arrays(q):
    """curve q as _resampleArrays reads it: its section numbers and segment ends; per segment (a row) its points, the
    lengths up to them, those the walk may pass, the whole length"""
    segs, C, S = q
    m = max(len(g[0]) for g in segs); r = len(segs)
    XYZ = np.zeros((r, m, 3)); L = np.full((r, m), INF); find = np.full((r, m), INF); end = np.empty(r)
    for i, (Pp, Lp) in enumerate(segs):
        h = len(Pp)
        XYZ[i, :h] = [(p.x, p.y, p.z) for p in Pp]; L[i, :h] = Lp; end[i] = Lp[-1]
        find[i, 1:h - 1] = Lp[1:h - 1]                              # (the last length is no stop: j goes up to len(Pp) - 2)
    return np.array(S, dtype=float), np.array(C, dtype=float), XYZ, L, find, end


def _resampleArrays(per, n, places, memo):
    """the second half of resampleParallel on numpy arrays, bit for bit: every expression is one rounded + - * / of
    doubles, in the scalar form's order (no np.sum, whose pairwise sums round otherwise: the curves are added one by
    one). The walks to the first j with L[j + 1] >= d are counts of the smaller entries: the lengths never fall, and
    where a rounding makes the mean length fall the running maximum stops the search where the walk stops."""
    nC = len(per)

    def unit(v):                                                    # clamp(v, 0, 1)
        v = np.where(v < 1, v, 1.0)
        return np.where(v > 0, v, 0.0)

    def where(q, s):
        S = q[0]
        k = np.minimum(np.searchsorted(S[1:], s, side='left'), len(S) - 2)
        return k, unit((s - S[k]) / (S[k + 1] - S[k]))              # (rising sections: js_or never takes its 1 ...)
    s0 = float(per[0][0][0]); s1 = float(per[0][0][-1]); K = max(400, n * 4)
    Ss = np.empty(K + 1); Ss[0] = s0; Ss[1:] = s0 + (s1 - s0) * np.arange(1.0, K + 1) / K
    acc = np.zeros(K)
    for q in per:
        k, t = where(q, Ss[1:]); C = q[1]
        acc = acc + (C[k] + t * (C[k + 1] - C[k]))
    Ls = np.empty(K + 1); Ls[0] = 0.0; Ls[1:] = acc / nC
    tot = js_or(float(Ls[K]), 1e-9)
    d = tot * np.arange(float(n)) / (n - 1)
    j = np.minimum(np.searchsorted(np.maximum.accumulate(Ls[1:]), d, side='left'), K - 1)
    gap = Ls[j + 1] - Ls[j]
    s = Ss[j] + (Ss[j + 1] - Ss[j]) * unit((d - Ls[j]) / np.where(gap != 0, gap, 1.0))   # (... here it may: two equal lengths)
    if places is not None:
        places.extend(s.tolist())
    out = memo['A'] = []
    for q in per:
        XYZ, L, find, end = q[2:]; k, t = where(q, s)
        dk = t * end[k]
        j = (find[k] < dk[:, None]).sum(axis=1)
        a = L[k, j]; sl = L[k, j + 1] - a
        u = np.where(sl > 0, unit((dk - a) / np.where(sl > 0, sl, 1.0)), 0.0)
        A = XYZ[k, j]
        out.append(A + (XYZ[k, j + 1] - A) * u[:, None])
    return [points(A) for A in out]


def points(A):
    """the rows of an n × 3 array as Vec3"""
    return [Vec3(x, y, z) for x, y, z in A.tolist()]


def polylineArray(A):
    """(polyIndex, polyLen) of the finite points of an n × 3 array, as geom.py gives them for the Vec3 list"""
    n = len(A) - 1; i0 = np.arange(0, n, CHUNK); i1 = np.minimum(i0 + CHUNK, n)
    box = A[np.minimum(i0[:, None] + np.arange(CHUNK + 1), i1[:, None])]   # (a shorter last stretch: its last point again)
    lo = box.min(axis=1); hi = box.max(axis=1)
    mag = np.maximum(np.abs(lo), np.abs(hi)).max(axis=1)
    d = A[1:] - A[:-1]; x, y, z = d.T
    index = [(a, b, *p, *q, m) for a, b, p, q, m in zip(i0.tolist(), i1.tolist(), lo.tolist(), hi.tolist(), mag.tolist())]
    return index, float(np.cumsum(np.sqrt(x * x + y * y + z * z))[-1])


def spineArray(As):
    """(the mean of the curves point by point, the farthest any point lies from its mean) of n × 3 arrays"""
    m = 0.0
    for A in As:
        m = m + A
    m = m * (1 / len(As)); rad = 0.0
    for A in As:
        x, y, z = (A - m).T
        rad = max(rad, float(np.sqrt(x * x + y * y + z * z).max()))
    return m, rad


BEND_EPS = 1e-9                                                     # fork.40: tolerance of every discrete decision on the Bend Angle (> 0) path


def bTol(*v) -> float:
    """fork.40: tolerance BEND_EPS * max(1.0, |v|...) for discrete decisions on the Bend Angle (> 0) path."""
    m = 1.0
    for x in v:
        if x is not None and math.isfinite(x):
            ax = abs(x)
            if ax > m:
                m = ax
    return BEND_EPS * m


def _bScaleTol(a, b, s) -> float:
    if s is None:
        return bTol(a, b)
    return BEND_EPS * abs(s) if math.isfinite(s) else bTol(a, b)


def bLt(a, b, s=None) -> bool:
    """fork.40: a is less than b beyond tolerance (a < b - tol)."""
    return a < b - _bScaleTol(a, b, s)


def bLe(a, b, s=None) -> bool:
    """fork.40: a is less than or equal within tolerance (a <= b + tol)."""
    return a <= b + _bScaleTol(a, b, s)


def bGt(a, b, s=None) -> bool:
    """fork.40: a is greater than b beyond tolerance (bLt(b, a, s))."""
    return bLt(b, a, s)


def bGe(a, b, s=None) -> bool:
    """fork.40: a is greater than or equal within tolerance (bLe(b, a, s))."""
    return bLe(b, a, s)


def bCeil(x):
    """fork.40: nearest integer when |x - round(x)| <= bTol(x), else math.ceil(x)."""
    if not math.isfinite(x):
        return x
    n = round(x)
    return n if abs(x - n) <= bTol(x) else math.ceil(x)


def bFloor(x):
    """fork.40: nearest integer when |x - round(x)| <= bTol(x), else math.floor(x)."""
    if x - x != 0:                                                  # (not finite)
        return x
    n = round(x); m = x if x > 1.0 else -x if x < -1.0 else 1.0     # (bTol(x), written out)
    return n if abs(x - n) <= BEND_EPS * m else math.floor(x)


def bRound(x):
    """fork.40: JS Math.round (half up) snapping ties within bTol of a half-integer to the upper integer."""
    return bFloor(x + 0.5) if x - x == 0 else x                     # (x - x: 0 for a finite number, else NaN)


def _bArg(items, score, tie, sign, s):
    cand = list(items)
    if not cand:
        return None
    scores = (score,) if callable(score) else tuple(score)
    for fn in scores:
        vals = [(fn(x), x) for x in cand]
        valid = [v for v, _ in vals if v == v]
        if not valid:
            continue
        best_v = max(valid) if sign > 0 else min(valid)
        if math.isinf(best_v):
            cand = [x for v, x in vals if v == best_v]
        else:
            tol = bTol(best_v) if s is None else (BEND_EPS * abs(s) if math.isfinite(s) else bTol(best_v))
            if sign > 0:
                cand = [x for v, x in vals if v == v and v >= best_v - tol]
            else:
                cand = [x for v, x in vals if v == v and v <= best_v + tol]
        if len(cand) <= 1:
            return cand[0] if cand else None
    if not tie:
        return cand[0]
    key = tie if callable(tie) else (lambda x: tuple(fn(x) for fn in tie))
    return max(cand, key=key) if sign > 0 else min(cand, key=key)


def bArgBest(items, score, tie=(), s=None):
    """fork.40: item maximizing tolerant `score` (callable or sequence of callables), breaking ties by max exact
    `tie` (callable or tuple of callables), then first in iteration order. Returns None for empty `items`."""
    return _bArg(items, score, tie, 1, s)


def bArgLeast(items, score, tie=(), s=None):
    """fork.40: item minimizing tolerant `score` (callable or sequence of callables), breaking ties by min exact
    `tie` (callable or tuple of callables), then first in iteration order. Returns None for empty `items`."""
    return _bArg(items, score, tie, -1, s)
