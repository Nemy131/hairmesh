# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Riel
# Ported from Stylized HairMesh Creator 1.0.3 by catarackta (https://catarackta.netlify.app/), used with the author's permission.
"""Detail proxy (1.0.3; hair-modeler.clean.html 2774-2961 of reference/v1.0.3): lockDetail and proxyLoops.

Detail on a simple tube (a dent, a groove, curves forking inside the lock — X / Y): there the loops are placed by a
PROXY — the simple tube round the detail — and only carried over to the detailed curves (proxyLoops), so the detail
doesn't skew them. A simple tube is built as before. Called by buildRowTables (rows.py); the conversion parameter
`proxy` (on unless it is False) turns it off."""
import math
from math import hypot

import numpy as np

from .geom import atF, atF3, polyLen
from .js import INF, NAN, clamp, js_max, js_or, js_pow, js_round, truthy
from .vec3 import V3

DETAIL_DENS = 0.15                                                  # (2785) the loops get up to this much denser in a detailed stretch (spineRows)

# Speed, without changing a bit (tests/test_speed_exact.py judges it against an earlier version, NaN and signed zeros too):
#  - everything along the spine is a numpy array, one operation of the original after the other (_lockDetail); hypot, the
#    square and the hull stay Python's own, whose last bit numpy's may not share;
#  - the hull is scanned only where the cross-section is not plainly a convex ring (_convexRings);
#  - the crossing of each curve with the cross-section plane is searched outward from i (_crossing).


def _crossing(Px, Py, Pz, i, j0, j1, ox, oy, oz, nx, ny, nz):
    """The fractional index of the crossing of curve P (its coordinates) with the plane through o square to n nearest
    to i, over the segments j0 .. j1 (lockDetail, 2818-2826), or -1. The original scans j0 .. j1 upward and keeps a
    crossing when |f - i| < bd: the least |f - i|, and of equal ones the smallest j. Each segment's test is a function of
    its own two points (d at a point is the same expression whether it is the scan's d0 or d1), and its crossing
    f = j + d0 / (d0 - d1) lies in [j, j + 1] (d0, d1 apart or one of them 0: the quotient's magnitude is at most 1,
    and rounding is monotonic), so |f - i| >= lb(j) = j - i for j >= i, i - j - 1 below (exact small integers). Here the
    segments are tried by lb (j = i, i - 1, i + 1, i - 2, ...) and the search stops once lb > bd: no segment left can
    reach bd, or tie it. Ties keep the smaller j, NaN never wins (as in the scan): the same crossing, bit for bit."""
    bd = INF; bf = -1; bj = -1; k = 0
    while k <= bd:
        jr = i + k; jl = i - 1 - k
        if jr > j1 and jl < j0:
            break
        for j in (jr, jl):
            if j < j0 or j > j1:
                continue
            d0 = (Px[j] - ox) * nx + (Py[j] - oy) * ny + (Pz[j] - oz) * nz
            d1 = (Px[j + 1] - ox) * nx + (Py[j + 1] - oy) * ny + (Pz[j + 1] - oz) * nz
            if d0 == d1 or d0 * d1 > 0:
                continue
            dx = Px[j] - Px[j + 1]; dy = Py[j] - Py[j + 1]; dz = Pz[j] - Pz[j + 1]   # P[j].distanceTo(P[j + 1])
            if abs(d1 - d0) < 0.35 * math.sqrt(dx * dx + dy * dy + dz * dz):
                continue
            f = j + d0 / (d0 - d1); df = abs(f - i)
            if df < bd or (df == bd and j < bj):
                bd = df; bf = f; bj = j
        k += 1
    return bf


def _avg(n, w, val):
    """lockDetail's avg (2792): moving average over ±w by prefix sums (the window shrinks at the ends: they stay put).
    val and the result: numpy arrays (cumsum adds one after the other, as the loop did: the same doubles)"""
    S = np.cumsum(np.concatenate(([0.0], val))); i = np.arange(n)
    r = np.minimum(np.minimum(w, i), n - 1 - i)
    return (S[i + r + 1] - S[i - r]) / (2 * r + 1)


def _hypot(x, y):
    """math.hypot per element (np.hypot rounds some values otherwise)"""
    return np.array(list(map(hypot, x.tolist(), y.tolist())))


def _convexRings(X, Y):
    """Per spine point, whether the C points (X[c][i], Y[c][i]) are surely the corners of a strictly convex ring: every one on
    the hull, so (b) of lockDetail has nothing to do there. The ring's order is guessed at one spine point (any order will
    do: a wrong one only fails the test). A ring whose every three neighbours turn the same way, once round (its edges
    change side in x twice), is convex, and no three of its corners span less than the least three neighbours do; when
    that is far over the rounding of _cr, the hull's scan reads every turn right and keeps every point. False where in
    doubt (a zero, a NaN, a thin or folded ring): there the scan itself decides."""
    m = X.shape[1] // 2
    o = np.argsort(np.arctan2(Y[:, m] - Y[:, m].mean(), X[:, m] - X[:, m].mean()), kind='stable')
    x = X[o]; y = Y[o]
    dx = np.roll(x, -1, 0) - x; dy = np.roll(y, -1, 0) - y
    turn = dx * np.roll(dy, -1, 0) - dy * np.roll(dx, -1, 0)
    big = np.maximum(np.abs(x).max(0), np.abs(y).max(0)); lim = 1e-9 * big * big
    side = dx > 0
    return (((turn > lim).all(0) | (turn < -lim).all(0)) & (dx != 0).all(0) & ((side != np.roll(side, -1, 0)).sum(0) == 2)
            & (big > 1e-100) & (big < 1e100))


def _cr(o, a, b):
    return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])


def lockDetail(L):
    # port of lockDetail (hair-modeler.clean.html:2787, 1.0.3): the detailed stretches of lock L, found before its rows
    # are made — every curve's cross-section point at each spine point (a converted modifier: its own point of that
    # section; else cut by the plane square to the smoothed spine), in a frame carried along the spine. A curve is
    # detailed where its point (a) leaves the smooth course of its own neighbourhood along the lock (a dent, a bump:
    # high-pass over ~2 radii), or (b) lies inside the convex hull of the cross-section deeper than along most of the
    # lock (a groove; a lock concave all along is a simple tube of its own shape), or (c) is an extra curve of an
    # X / Y fork inside the lock, where it runs on its own.
    # -> None (a simple tube) or {'d': per curve, detail at each spine point (0…1), 'w': the zone (0…1, faded at its
    # ends), 's': its strength (0…1), 'sps' / 't': the smoothed spine and its tangents, 'extra', 'dev', 'concEx'}
    C = len(L.Ps); N = len(L.sp)
    if C < 3 or N < 8 or not (L.rad > 0):
        return None
    with np.errstate(all='ignore'):                                 # (a NaN or an infinity goes through as in the scalar form)
        return _lockDetail(L, C, N)


def _lockDetail(L, C, N):
    # (numpy arrays along the spine, one operation of the original after the other: the same doubles. np.minimum and
    # np.maximum hand a NaN on, as Math.min / Math.max; the sums over the curves are added curve by curve)
    sp = L.sp; rad = L.rad
    unit = js_or(polyLen(sp), 1e-9) / (N - 1)
    wS = clamp(js_round(1.5 * rad / unit), 2, math.floor(N / 6)); wH = clamp(js_round(2 * rad / unit), 3, math.floor(N / 4))
    Sx, Sy, Sz = (_avg(N, wS, q) for q in np.array([(p.x, p.y, p.z) for p in sp], dtype=float).T)
    i1 = np.minimum(np.arange(N) + 1, N - 1); i0 = np.maximum(np.arange(N) - 1, 0)
    tx = Sx[i1] - Sx[i0]; ty = Sy[i1] - Sy[i0]; tz = Sz[i1] - Sz[i0]
    l2 = tx * tx + ty * ty + tz * tz; ok = l2 > 1e-16; inv = 1 / np.where(ok, np.sqrt(l2), 1.0)
    t = list(zip((tx * inv).tolist(), (ty * inv).tolist(), (tz * inv).tolist()))
    if not ok.all():                                                # no direction there: the one before it (at the start, the first there is)
        t = [q if o else None for q, o in zip(t, ok.tolist())]
        for i in range(N):
            if t[i] is None:
                t[i] = t[i - 1] if i else (next((x for x in t if x is not None), None) or (0, 1, 0))
    # the frame: u carried along (projected onto each cross-section plane), v = t × u
    u = []; v = []; sqrt = math.sqrt
    px, py, pz = (1, 0, 0) if abs(0 * t[0][0] + 1 * t[0][1] + 0 * t[0][2]) > 0.9 else (0, 1, 0)
    for nx, ny, nz in t:
        k = -(px * nx + py * ny + pz * nz)
        qx = px + nx * k; qy = py + ny * k; qz = pz + nz * k
        if qx * qx + qy * qy + qz * qz < 1e-12:
            qx = px; qy = py; qz = pz
        k = sqrt(qx * qx + qy * qy + qz * qz); k = 1 / k if k and k == k else 1.0
        px = qx * k; py = qy * k; pz = qz * k
        u.append((px, py, pz))
        qx = ny * pz - nz * py; qy = nz * px - nx * pz; qz = nx * py - ny * px
        k = sqrt(qx * qx + qy * qy + qz * qz); k = 1 / k if k and k == k else 1.0
        v.append((qx * k, qy * k, qz * k))
    # cross-section points, in the frame
    win = math.ceil(N * 0.15)
    para = L.para
    spx = Sx.tolist(); spy = Sy.tolist(); spz = Sz.tolist()
    ux, uy, uz = np.array(u, dtype=float).T; vx, vy, vz = np.array(v, dtype=float).T
    X = []; Y = []                                                  # (per curve, along the spine)
    for P in L.Ps:
        if para:
            out = [(q.x, q.y, q.z) for q in P]
        else:
            out = []
            Px = [q.x for q in P]; Py = [q.y for q in P]; Pz = [q.z for q in P]
            for i in range(N):
                bf = _crossing(Px, Py, Pz, i, max(0, i - win), min(N - 2, i + win), spx[i], spy[i], spz[i], *t[i])
                out.append(atF3(P, bf) if bf >= 0 else (Px[i], Py[i], Pz[i]))
        qx, qy, qz = np.array(out[:N], dtype=float).T
        ex = qx - Sx; ey = qy - Sy; ez = qz - Sz                    # q.clone().sub(sps[i]), then .dot(u[i]) / .dot(v[i])
        X.append(ex * ux + ey * uy + ez * uz); Y.append(ex * vx + ey * vy + ez * vz)
    X = np.array(X); Y = np.array(Y)
    # ring radius (mean); where the tube is thin (a pointed tip) the shape counts less
    m = np.zeros(N)
    for c in range(C):
        m = m + _hypot(X[c], Y[c])
    m = m / C; Rm = np.maximum(m, 1e-9); fade = np.maximum(np.minimum(m / (0.4 * rad), 1.0), 0.0)
    Rr = np.maximum(Rm, 0.3 * rad)
    # (a) high-pass of the cross-section's SHAPE (scaled by the ring radius): the ring against its smoothed course, less
    # what moves the whole ring alike — the best affine fit (a bend: the smoothed spine cuts its corner; a tube narrowing
    # to its tip, a flat lock widening, a twist). What is left moves single curves: a dent, a bump, a curve forking off.
    Bx = X / Rm; By = Y / Rm
    Ax = [_avg(N, wH, q) for q in Bx]; Ay = [_avg(N, wH, q) for q in By]
    ax = 0; ay = 0; bx = 0; by = 0
    for c in range(C):
        ax = ax + Ax[c]; ay = ay + Ay[c]; bx = bx + Bx[c]; by = by + By[c]
    ax = ax / C; ay = ay / C; bx = bx / C; by = by / C
    saa = 0; sab = 0; sbb = 0; pxa = 0; pxb = 0; pya = 0; pyb = 0       # Σ a'a'ᵀ and Σ b'a'ᵀ
    for c in range(C):
        a0 = Ax[c] - ax; a1 = Ay[c] - ay; b0 = Bx[c] - bx; b1 = By[c] - by
        saa = saa + a0 * a0; sab = sab + a0 * a1; sbb = sbb + a1 * a1
        pxa = pxa + b0 * a0; pxb = pxb + b0 * a1; pya = pya + b1 * a0; pyb = pyb + b1 * a1
    eps = 1e-6 * (saa + sbb + 1e-12); saa = saa + eps; sbb = sbb + eps   # (a flat ring: collinear points)
    det2 = saa * sbb - sab * sab; i00 = sbb / det2; i01 = -sab / det2; i11 = saa / det2
    m00 = pxa * i00 + pxb * i01; m01 = pxa * i01 + pxb * i11; m10 = pya * i00 + pyb * i01; m11 = pya * i01 + pyb * i11
    dev = []
    for c in range(C):
        a0 = Ax[c] - ax; a1 = Ay[c] - ay
        dev.append(_hypot(Bx[c] - bx - (m00 * a0 + m01 * a1), By[c] - by - (m10 * a0 + m11 * a1)) * fade)
    # (b) depth inside the hull of the cross-section, minus the curve's usual depth (20th percentile along the lock)
    conc: list[list[float]] = [[0] * N for _ in range(C)]
    rows = np.flatnonzero(~_convexRings(X, Y)).tolist()             # (elsewhere every point is on the hull)
    XT = list(zip(*(list(zip(x, y)) for x, y in zip(X.tolist(), Y.tolist())))) if rows else ()   # XT[i][c]: the point of curve c
    for i in rows:
        pts = sorted(((p[0], p[1], ci) for ci, p in enumerate(XT[i])), key=_xy)   # (a.x - b.x || a.y - b.y; both sorts are stable)
        lo = []; hi = []
        for p in pts:
            while len(lo) > 1 and _cr(lo[-2], lo[-1], p) <= 0:
                lo.pop()
            lo.append(p)
        for j in range(len(pts) - 1, -1, -1):
            p = pts[j]
            while len(hi) > 1 and _cr(hi[-2], hi[-1], p) <= 0:
                hi.pop()
            hi.append(p)
        H = lo[:-1] + hi[:-1]
        if len(H) < 3:
            continue                                                # (a flat cross-section: no inside)
        on = {p[2] for p in H}
        if len(on) == C:
            continue                                                # (every point on the hull: nothing inside)
        nH = len(H); edges = []
        for e in range(nH):
            a = H[e]; b = H[(e + 1) % nH]; ex = b[0] - a[0]; ey = b[1] - a[1]; h = hypot(ex, ey)
            edges.append((a[0], a[1], ex, ey, h if h != 0 and h == h else 1e-12))   # js_or(hypot(...), 1e-12)
        rr = float(Rr[i])
        for p in pts:
            if p[2] in on:
                continue
            p0 = p[0]; p1 = p[1]; m = INF
            for a0, a1, ex, ey, ab in edges:
                val = abs(ex * (p1 - a1) - ey * (p0 - a0)) / ab        # abs(_cr(a, b, p)) / ab
                if val != val or m != m:                            # m = js_min(m, val)
                    m = NAN
                elif val < m:
                    m = val
            conc[p[2]][i] = m / rr
    concEx = []
    for c in conc:
        if not any(c):                                              # (nothing inside all along; a NaN counts as something)
            concEx.append(np.zeros(N)); continue
        q = sorted(c)[math.floor(0.2 * (N - 1))]
        row = []
        for x in c:
            y = x - q
            row.append(NAN if y != y else y if y > 0 else 0)        # js_max(0, x - q)
        concEx.append(np.array(row, dtype=float))
    # (c) X / Y forks inside the lock: curves running together over a stretch (one point of the cross-section) and
    # parting — a cut across a wall (a V on it), a strand forking off. The extra curves go (`extra`): while some curve
    # still runs together with another one left, the one doing so over most of its length is dropped (on a tie, one with
    # anchors put in later — no section number); what's left is the simple tube. An extra curve is detail where it runs
    # on its own (the diagonal); where it lies on a curve of the tube it is that curve. (Only where the tube is thick: at
    # a pointed tip every curve meets.)
    extra = set(); dT = [np.zeros(N) for _ in range(C)]
    tolC = 0.04; with_ = [[0] * C for _ in range(C)]; co = {}         # co[a, b]: a and b share the point, at every spine point
    thick = ~(fade < 1); t2 = np.array([js_pow(x, 2) for x in (tolC * Rr).tolist()])
    for a in range(C):
        for b in range(a + 1, C):
            dx = X[a] - X[b]; dy = Y[a] - Y[b]
            co[a, b] = co[b, a] = near = thick & (dx * dx + dy * dy < t2)
            with_[a][b] = with_[b][a] = int(near.sum())
    minRun = max(3, math.ceil(0.05 * int(thick.sum())))

    def onAny(a):
        on = np.zeros(N, dtype=bool)
        for b in range(C):
            if b != a and b not in extra:
                on |= co[a, b]
        return on
    while True:
        live = [c for c in range(C) if c not in extra]
        cand = [a for a in live if any(b != a and with_[a][b] >= minRun for b in live)]
        if not cand or len(live) <= 3:
            break
        # (the share of the curve lying on ANY other: a curve two cut curves start from runs with both, but only before the fork)
        noSec = [sum(1 for a in c.anchors if a.sec is None) for c in L.cs]
        share = {a: int(onAny(a).sum()) for a in cand}
        cand.sort(key=lambda a: (-share[a], -noSec[a], -a))         # share.get(b) - share.get(a) || noSec[b] - noSec[a] || b - a
        extra.add(cand[0])
    for e in extra:
        dT[e][(fade >= 1) & ~onAny(e)] = 1
    r2 = math.ceil(wH / 2)
    d = []
    ba1 = 0.3 - 0.15; ba2 = 0.2 - 0.08                               # (_sstep's b - a, the same value on every call)
    for ci in range(C):
        # (hand-drawn curves wobble by up to ~0.15 of the radius — no detail)
        # raw[i] = js_max(sstep(dev, 0.15, 0.3), sstep(concEx, 0.08, 0.2), dT), sstep(x, a, b) = t * t * (3 - 2 * t)
        # with t = clamp((x - a) / (b - a), 0, 1); then the most in the window of ±r2
        x1 = _unit((dev[ci] - 0.15) / ba1); x2 = _unit((concEx[ci] - 0.08) / ba2)
        raw = np.maximum(np.maximum(x1 * x1 * (3 - 2 * x1), x2 * x2 * (3 - 2 * x2)), dT[ci])
        if raw.any():                                               # (a NaN counts)
            pad = np.zeros(r2)
            raw = np.lib.stride_tricks.sliding_window_view(np.concatenate((pad, raw, pad)), 2 * r2 + 1).max(axis=1)
        d.append(raw)
    w0 = d[0]
    for x in d[1:]:
        w0 = np.maximum(w0, x)
    if w0.max() < 0.05:                                             # (a NaN: not under it)
        return None
    w = _avg(N, r2, w0)
    s0 = np.zeros(N)
    for ci in range(C):
        # js_max(s0, d * clamp(js_max((dev - 0.15) / 0.35, (concEx - 0.08) / 0.3, dT), 0, 1))
        s0 = np.maximum(s0, d[ci] * _unit(np.maximum(np.maximum((dev[ci] - 0.15) / 0.35, (concEx[ci] - 0.08) / 0.3), dT[ci])))
    s = _avg(N, r2, s0) * np.where(w > 0.01, 1.0, 0.0)
    lists = lambda rows: [x.tolist() for x in rows]
    return {'d': lists(d), 'w': w.tolist(), 's': s.tolist(), 'sps': [V3(*p) for p in zip(spx, spy, spz)], 't': [V3(*p) for p in t],
            'extra': extra, 'dev': lists(dev), 'concEx': lists(concEx)}


def _unit(x):
    """clamp(x, 0, 1): a NaN stays"""
    return np.maximum(np.minimum(x, 1.0), 0.0)


def _xy(p):
    return (p[0], p[1])


def proxyLoops(L, rows, Fs, det):
    # port of proxyLoops (hair-modeler.clean.html:2928, 1.0.3): loops in the detailed stretches (lockDetail) — the
    # curves of the simple tube there (no detail at that loop: the proxy) keep their points; the loop's plane goes
    # through them (their centre, square to their mean direction) and the detailed curves are cut by it (the crossing
    # nearest to where the loop is now), by the zone weight. With fewer than two such curves the plane is the smoothed
    # spine's. Loops where locks part or meet are not touched: on a neighbour's trunk, at a fork (forkSnap), across a
    # gap; on a guide hit or a Y junction of this lock only the held points stay.
    R = len(rows); C = len(L.Ps); N = len(L.sp); win = math.ceil(N * 0.15)
    dd = det['d']; dw = det['w']; dt = det['t']; extra = det['extra']
    for k in range(1, R - 1):
        r = rows[k]; i = clamp(js_round(r.f), 0, N - 1); w = dw[i]
        if w < 0.01 or truthy(r.shell):
            continue                                                # (a proxy shell rules there)
        if L.shellSpan and r.f >= L.shellSpan[0] and r.f <= L.shellSpan[1]:
            continue                                                # (loops put in between its rings too)
        if r.tm or r.tgap or r.forkC or r.exactC:                   # sz(r.tm) || r.tgap || sz(r.forkC) || sz(r.exactC)
            continue
        # (a Y junction loop of this lock or a guide hit: the points held there stay, the other detailed curves still go)
        base = []; move = []
        for ci in range(C):
            if dd[ci][i] < 0.25 and ci not in extra:
                base.append(ci)
            elif not ((r.jfix is not None and ci in r.jfix) or (r.fixed is not None and ci in r.fixed)):
                move.append(ci)
        if not move:
            continue
        if len(base) >= 2:
            p = V3(); n = V3()
            for ci in base:
                P = L.Ps[ci]; f = Fs[ci][k]; j = clamp(math.floor(f), 0, len(P) - 2); tg = P[j + 1].clone().sub(P[j])
                p.add(atF(P, f))
                if tg.lengthSq() > 1e-16:
                    tg.normalize(); n.addScaledVector(tg, -1 if tg.dot(dt[i]) < 0 else 1)
            p.divideScalar(len(base))
            if n.lengthSq() < 1e-12:
                n.copy(dt[i])
            n.normalize()
        else:
            p = atF(det['sps'], r.f); n = dt[i]
        px = p.x; py = p.y; pz = p.z; nx = n.x; ny = n.y; nz = n.z
        for ci in move:
            P = L.Ps[ci]; F = Fs[ci]; f0 = F[k]; best = None; bd = math.inf
            for j in range(max(0, math.floor(f0 - win)), min(len(P) - 2, math.ceil(f0 + win)) + 1):
                a = P[j]; b = P[j + 1]
                d0 = (a.x - px) * nx + (a.y - py) * ny + (a.z - pz) * nz   # P[j].clone().sub(p).dot(n)
                d1 = (b.x - px) * nx + (b.y - py) * ny + (b.z - pz) * nz
                if d0 == d1 or d0 * d1 > 0 or abs(d1 - d0) < 0.35 * a.distanceTo(b):
                    continue
                f = j + d0 / (d0 - d1)
                if abs(f - f0) < bd:
                    bd = abs(f - f0); best = f
            if best is not None:
                F[k] = clamp(f0 + (best - f0) * w, F[k - 1] + 0.05, js_max(F[k + 1] - 0.05, F[k - 1] + 0.05))
