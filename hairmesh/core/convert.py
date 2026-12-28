# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Riel
# Ported from Stylized HairMesh Creator 1.0.3 by catarackta (https://catarackta.netlify.app/), used with the author's permission.
"""Conversion of locks into meshes (hair-modeler.clean.html:8466-9152, 9153-9190, 9312-9360): the lock grid,
gradual tips, caps, seams, Merge shared trunks, the mesh of one group and the Convert button."""
import math
from collections import Counter
from math import cos as _cos, sin as _sin, hypot
from dataclasses import dataclass, field
from itertools import product

import numpy as np

from . import model as M
from .curves import juncLine, rebuildCurve
from .geom import arcLengths, faceCenter, faceNormal, nearestF
from .hairmesh_io import defaultStep
from .js import at, clamp, includes, index_of, js_max, js_min, js_or, js_sign, nullish, to_int32, truthy
from .raycast import Box3
from .rowbase import convOf, settings_conv
from .rows import tailMates
from .surfaces import _cell, concatMeshes, mergeWeld, surfaceData, wallsOf, WeldInfo
from .trace import br as _br, dec as _dec, dec_near
from .vec3 import V3
from .weld import distToSeg


def levelH_of(P, CP):
    # levelH (1597) for a given parameter set: CP.step || defaultStep()
    return js_or(CP.get('step'), defaultStep(P))


def collect(P, gid, checked, types):
    # port of collect (hair-modeler.clean.html:8466): items of the given types under group gid, not descending into
    # sub-groups that are ticked themselves (they get their own mesh)
    out = []

    def walk(ids):
        for iid in ids:
            it = P.items[iid]
            if it.type in types:
                out.append(it)
            elif it.type == 'group' and iid not in checked:
                walk(it.children)
    walk(P.items[gid].children)
    return out


# walls connected through shared curves (and junction curves through the curves they run down along) = one lock
def lockGroups(P, surfs):
    # port of lockGroups (hair-modeler.clean.html:13250)
    par = {}

    def find(x):
        while par[x] != x:
            x = par[x]
        return x
    for s in surfs:
        for cid in (s.a, s.b):
            if cid not in par:
                par[cid] = cid
        ra = find(s.a); rb = find(s.b)
        if ra != rb:
            par[ra] = rb
    for a, b in tailMates(P, list(par)):
        ra = find(a); rb = find(b)
        if ra != rb:
            par[ra] = rb
    m = {}
    for s in surfs:
        m.setdefault(find(s.a), []).append(s)
    return list(m.values())


@dataclass(eq=False, kw_only=True)
class Grid:
    """a closed lock as rows x columns (lockGrid, 8486); capGrid adds the bevel rows and the cap faces"""
    pos: list = field(default_factory=list)
    faces: list = field(default_factory=list)
    R: int = 0
    M: int = 0
    flip: bool = False
    area: float = 0.0
    capFaces: list | None = None
    capAdded: int = 0
    capStart: int = 0
    loops: list | None = None           # lockQuery's cache
    pairs: list | None = None           # lockQuery's cache: the loop pairs' centres and normals as scalars


# a closed lock (its walls form one ring of curves) as a rows × columns grid; None for open locks
def lockGrid(P, walls, T, columns=None):
    # port of lockGrid (hair-modeler.clean.html:8486)
    deg = {}
    for s in walls:
        for cid in (s.a, s.b):
            deg[cid] = deg.get(cid, 0) + 1
    if len(walls) < 2 or len(deg) != len(walls) or any(d != 2 for d in deg.values()):   # 2 = a wall and its second surface
        return None
    order = []; used = set(); cur = walls[0].a
    for n in range(len(walls)):
        w = next((s for s in walls if s not in used and (s.a == cur or s.b == cur)), None)
        if w is None:
            return None
        used.add(w); order.append((w, w.a == cur)); cur = w.b if w.a == cur else w.a
    cols = []; R = None
    for w, fwd in order:
        d = surfaceData(P, w, T)
        if not d:
            return None
        Mw = js_max(1, to_int32(nullish(w.p.get('segs'), 0))) + 1; r = len(d.pos) / Mw
        if R is None:
            R = r
        elif R != r:
            return None
        if columns is not None:
            columns[w.a if fwd else w.b] = len(cols)
        for jj in range(Mw - 1):
            j = jj if fwd else Mw - 1 - jj
            cols.append([d.pos[k * Mw + j] for k in range(math.ceil(R))])
    Mc = len(cols); pos = []
    Ri = math.ceil(R)
    for k in range(Ri):
        for j in range(Mc):
            pos.append(cols[j][k].clone())
    faces = []
    for k in range(Ri - 1):
        for j in range(Mc):
            j1 = (j + 1) % Mc
            faces.append([k * Mc + j, k * Mc + j1, (k + 1) * Mc + j1, (k + 1) * Mc + j])
    vote = 0
    for i, f in enumerate(faces):
        k = i // Mc; c = V3()
        for j in range(Mc):
            c.add(pos[k * Mc + j])
        c.divideScalar(Mc)
        vote += js_sign(faceNormal(pos, f).dot(faceCenter(pos, f).sub(c)))
    flip = _dec('lockGrid.vote', vote, 0) < 0
    if flip:
        for f in faces:
            f.reverse()
    area = 0
    for f in faces:
        area += faceNormal(pos, f).length()
    return Grid(pos=pos, faces=faces, R=int(R) if R == int(R) else R, M=Mc, flip=flip, area=area)


# Gradual tip: towards a closed tip one column disappears per loop. Columns are merged by moving their
# vertices together; welding then turns each such quad into the single triangle seen in hand-made locks.
def taperTip(g):
    # port of taperTip (hair-modeler.clean.html:8516)
    R = g.R; Mc = g.M; pos = g.pos
    if Mc < 4 or R < 4:
        return g

    def spread(r):
        mx = 0
        for j in range(1, Mc):
            mx = js_max(mx, pos[r * Mc + j].distanceTo(pos[r * Mc]))
        return mx
    ref = js_max(spread(R // 2), 1e-9)
    tipRow = R - 1 if _dec('taperTip.endSpread', spread(R - 1), 0.05 * ref) < 0.05 * ref else 0 if _dec('taperTip.startSpread', spread(0), 0.05 * ref) < 0.05 * ref else -1
    if tipRow < 0:
        return g                                                    # open end: nothing to taper
    _br('taperTip.tapered')
    dir_ = -1 if tipRow == R - 1 else 1; ln = min(Mc - 2, R - 2); startRow = tipRow + dir_ * ln

    def gpos(grp, r):
        c = V3()
        for j in grp:
            c.add(pos[r * Mc + j])
        return c.divideScalar(len(grp))
    groups = [[j] for j in range(Mc)]
    snaps = {Mc: groups}
    while len(groups) > 1:                                          # merge the closest neighbours first
        bi = 0; bd = math.inf
        for i in range(len(groups)):
            d = gpos(groups[i], startRow).distanceTo(gpos(groups[(i + 1) % len(groups)], startRow))
            if d < bd:
                bd = d; bi = i
        a = groups[bi]; b = groups[(bi + 1) % len(groups)]
        nxt = [x for x in groups if x is not a and x is not b]; nxt.insert(min(bi, len(nxt)), a + b)
        groups = nxt; snaps[len(groups)] = groups
    np_ = [p.clone() for p in pos]
    for i in range(ln + 1):
        r = tipRow + dir_ * i; s = 1 if i == 0 else min(Mc, i + 2)
        if s >= Mc:
            continue
        for grp in snaps[s]:
            c = gpos(grp, r)
            for j in grp:
                np_[r * Mc + j].copy(c)
    return Grid(pos=np_, faces=g.faces, R=g.R, M=g.M, flip=g.flip, area=g.area)


# ---- Cap modifier: a 'cap' item in a group closes the open ends of every closed lock in it ----
def capOf(P, it):
    # port of capOf (hair-modeler.clean.html:8547): the nearest visible Cap item up the hierarchy
    g = P.parentOf(it)
    while g:
        k = next((x for x in (P.items.get(i) for i in g.children) if x and x.type == 'cap' and x.visible), None) if g.type == 'group' else None
        if k:
            return k
        g = P.parentOf(g)
    return None


def centroidOf(ps):
    # port of centroidOf (8554)
    c = V3()
    for q in ps:
        c.add(q)
    return c.divideScalar(len(ps))


# Bevel of the last row of `rows` (loops of M points): new rings past the end loop, out by `size` and in towards the
# middle (at most 85% of the way); round 0 — a straight chamfer, 1 — a quarter circle. Returns the rows.
def bevelEnd(rows, p):
    # port of bevelEnd (hair-modeler.clean.html:8558)
    R = len(rows); Mc = len(rows[0]); E = rows[R - 1]; n = js_max(1, to_int32(nullish(p.get('segs'), 0))); s = js_or(p.get('size'), 0)
    if not (s > 1e-9) or R < 2:
        return rows
    cen = centroidOf(E); d = cen.clone().sub(centroidOf(rows[R - 2]))   # outwards along the lock
    if d.lengthSq() < 1e-18:
        return rows
    d.normalize()
    inw = []
    for q in E:
        v = cen.clone().sub(q); v.addScaledVector(d, -v.dot(d)); Lv = v.length()
        inw.append(v.multiplyScalar(js_min(s / Lv, 0.85)) if Lv > 1e-12 else v)
    rd = clamp(nullish(p.get('round'), 1), 0, 1); out = list(rows)
    for i in range(1, n + 1):
        f = i / n; th = f * math.pi / 2
        a = rd * _sin(th) + (1 - rd) * f; b = rd * (1 - _cos(th)) + (1 - rd) * f   # along / inwards
        out.append([q.clone().addScaledVector(d, s * a).addScaledVector(inw[j], b) for j, q in enumerate(E)])
    return out


# Fill a loop of vertex indices L (its order = the winding of the new faces). New vertices are pushed into pos.
def capFill(L, pos, mode):
    # port of capFill (hair-modeler.clean.html:8574)
    n = len(L); Pp = lambda i: pos[i]; faces = []
    if n < 3:
        return faces
    if mode == 'point':
        c = len(pos); pos.append(centroidOf([Pp(i) for i in L]))
        for i in range(n):
            faces.append([L[i], L[(i + 1) % n], c])
        return faces
    if mode == 'tris':                                              # n - 2 triangles, a zigzag strip across the short way
        def rung(r):
            t = 0; i = 0; j = n - 1
            while j - i >= 2:
                t += Pp(L[(r + i + 1) % n]).distanceTo(Pp(L[(r + j) % n])); i += 1; j -= 1
            return t
        best = 0; bl = math.inf
        for r in range(n):
            t = rung(r)
            if t < bl:
                bl = t; best = r
        Q = [L[(best + k) % n] for k in range(n)]
        i = 0; j = n - 1; left = True
        while j - i >= 2:
            if left:
                faces.append([Q[i], Q[i + 1], Q[j]]); i += 1
            else:
                faces.append([Q[i], Q[j - 1], Q[j]]); j -= 1
            left = not left
        return faces
    # quads: an odd loop first loses one triangle (at its shortest diagonal), then a grid patch (Coons) fills the rest
    Q = list(L)
    if n % 2:
        bk = 0; bd = math.inf
        for k in range(n):
            d = Pp(Q[(k + n - 1) % n]).distanceTo(Pp(Q[(k + 1) % n]))
            if d < bd:
                bd = d; bk = k
        faces.append([Q[(bk + n - 1) % n], Q[bk], Q[(bk + 1) % n]]); del Q[bk]
    m = len(Q)
    if m < 4:
        return faces
    if m == 4:
        faces.append(list(Q)); return faces
    a = m // 4; b = m // 2 - a

    def patch(r):                                                   # grid (a+1) × (b+1); boundary = Q from r on
        q = lambda k: Pp(Q[(r + k) % m]).clone(); idx = lambda k: Q[(r + k) % m]
        bnd = lambda u, v: u if v == 0 else a + v if u == a else a + b + (a - u) if v == b else (2 * a + b + (b - v)) % m
        pt = []; ids = []; newP = []
        for v in range(b + 1):
            for u in range(a + 1):
                if u == 0 or v == 0 or u == a or v == b:
                    pt.append(q(bnd(u, v))); ids.append(idx(bnd(u, v))); continue
                s = u / a; t = v / b
                c = q(bnd(u, 0)).multiplyScalar(1 - t).addScaledVector(q(bnd(u, b)), t) \
                    .addScaledVector(q(bnd(0, v)), 1 - s).addScaledVector(q(bnd(a, v)), s) \
                    .addScaledVector(q(bnd(0, 0)), -(1 - s) * (1 - t)).addScaledVector(q(bnd(a, 0)), -s * (1 - t)) \
                    .addScaledVector(q(bnd(0, b)), -(1 - s) * t).addScaledVector(q(bnd(a, b)), -s * t)
                pt.append(c); ids.append(-1 - len(newP)); newP.append(c)
        ln = 0; at_ = lambda u, v: pt[v * (a + 1) + u]
        for v in range(1, b):
            for u in range(a):
                ln += at_(u, v).distanceTo(at_(u + 1, v))
        for u in range(1, a):
            for v in range(b):
                ln += at_(u, v).distanceTo(at_(u, v + 1))
        return {'id': ids, 'newP': newP, 'len': ln}
    # the loop's own normal (Newell) and its long / short extent: a long narrow end gets a ladder of quads
    QP = [Pp(i) for i in Q]; nrm = V3()
    for i in range(m):
        p0 = QP[i]; p1 = QP[(i + 1) % m]
        nrm.x += (p0.y - p1.y) * (p0.z + p1.z); nrm.y += (p0.z - p1.z) * (p0.x + p1.x); nrm.z += (p0.x - p1.x) * (p0.y + p1.y)

    def ladder():
        def rung(r):
            t = 0; i = 0; j = m - 1
            while j - i >= 3:
                t += QP[(r + i + 1) % m].distanceTo(QP[(r + j - 1) % m]); i += 1; j -= 1
            return t
        br_ = 0; bl = math.inf
        for r in range(m):
            t = rung(r)
            if t < bl:
                bl = t; br_ = r
        Z = [Q[(br_ + k) % m] for k in range(m)]; i = 0; j = m - 1
        while j - i >= 3:
            faces.append([Z[i], Z[i + 1], Z[j - 1], Z[j]]); i += 1; j -= 1
        if j - i == 2:
            faces.append([Z[i], Z[i + 1], Z[j]])
        _br('capFill.ladder')
        return faces
    cen = centroidOf(QP); lo = math.inf; hi = 0
    for i in range(m):
        for k in range(i + 1, m):
            hi = js_max(hi, QP[i].distanceTo(QP[k]))
    for q in QP:
        lo = js_min(lo, q.distanceTo(cen))
    if _dec('capFill.narrow', hi, 5 * lo) > 5 * lo:
        return ladder()
    best = None
    for r in range(m):
        p = patch(r)
        if not best or p['len'] < best['len'] - 1e-12:
            best = p
    at2 = lambda u, v: pos[best['id'][v * (a + 1) + u]] if best['id'][v * (a + 1) + u] >= 0 else best['newP'][-1 - best['id'][v * (a + 1) + u]]
    for v in range(b):
        for u in range(a):                                          # a folded quad -> the ladder instead
            f = [at2(u, v), at2(u + 1, v), at2(u + 1, v + 1), at2(u, v + 1)]
            fn = V3().crossVectors(f[2].clone().sub(f[0]), f[3].clone().sub(f[1]))
            if _dec('capFill.fold', fn.dot(nrm), 0) <= 0:
                return ladder()
    base = len(pos)
    for c in best['newP']:
        pos.append(c)
    vi = lambda u, v: best['id'][v * (a + 1) + u] if best['id'][v * (a + 1) + u] >= 0 else base + (-1 - best['id'][v * (a + 1) + u])
    for v in range(b):
        for u in range(a):
            faces.append([vi(u, v), vi(u + 1, v), vi(u + 1, v + 1), vi(u, v + 1)])
    _br('capFill.patch')
    return faces


# A lock grid with its open ends capped: the grid with the bevel rows, faces + cap faces, capFaces; or None
def capGrid(g, p):
    # port of capGrid (hair-modeler.clean.html:8647)
    if not g or g.R < 2 or g.M < 3:
        return None
    R = g.R; Mc = g.M
    rows = [g.pos[k * Mc:(k + 1) * Mc] for k in range(R)]

    def spread(r):
        c = centroidOf(r); return js_max(*[q.distanceTo(c) for q in r])
    ref = js_max(*[spread(r) for r in rows], 1e-9)
    doS = p.get('start') is not False and spread(rows[0]) > 0.05 * ref; doE = p.get('end') is not False and spread(rows[R - 1]) > 0.05 * ref
    if not doS and not doE:
        return None
    R0 = len(rows)
    addS = 0; addE = 0
    if doE:
        r = bevelEnd(rows, p); addE = len(r) - R0; rows = r
    if doS:
        n0 = len(rows); r = bevelEnd(list(reversed(rows)), p)[::-1]; addS = len(r) - n0; rows = r
    R2 = len(rows); pos = [q.clone() for row in rows for q in row]; faces = []; capFaces = []
    bev = js_max(1, to_int32(nullish(p.get('segs'), 0))) if truthy(p.get('size')) and p.get('size') > 0 else 0   # quad rows of a bevel
    bevS = min(R2 - 1, bev) if doS else 0; bevE = min(R2 - 1, bev) if doE else 0
    for k in range(R2 - 1):
        for j in range(Mc):
            j1 = (j + 1) % Mc; f = [k * Mc + j, k * Mc + j1, (k + 1) * Mc + j1, (k + 1) * Mc + j]
            if g.flip:
                f.reverse()
            faces.append(f)
            if k < bevS or k >= R2 - 1 - bevE:
                capFaces.append(f)
    loop = lambda k: [k * Mc + j for j in range(Mc)]
    if doS:
        Lp = loop(0)
        if not g.flip:
            Lp.reverse()
        fs = capFill(Lp, pos, p.get('mode')); faces.extend(fs); capFaces.extend(fs); _br('capGrid.start')
    if doE:
        Lp = loop(R2 - 1)
        if g.flip:
            Lp.reverse()
        fs = capFill(Lp, pos, p.get('mode')); faces.extend(fs); capFaces.extend(fs); _br('capGrid.end')
    return Grid(pos=pos, faces=faces, R=R2, M=Mc, flip=g.flip, area=g.area, capFaces=capFaces, capAdded=addS + addE, capStart=addS)


# Union of vertices (from `list_`) closer than tol whose pair passes ok(u, v); clusters move to their average.
# faces (optional): two clusters holding vertices of one face are never merged.
def weldClusters(list_, pos, tol, ok, faces=None):
    # port of weldClusters (hair-modeler.clean.html:9030)
    par = {v: v for v in list_}

    def fd(x):
        while par[x] != x:
            par[x] = par[par[x]]; x = par[x]
        return x
    fs = {}
    if faces is not None:
        inL = set(list_)
        for i, f in enumerate(faces):
            for v in f:
                if v in inL:
                    fs.setdefault(v, {})[i] = True

    def disjoint(a, b):
        A = fs.get(a); B = fs.get(b)
        if not A or not B:
            return True
        small, big = (A, B) if len(A) < len(B) else (B, A)
        return not any(x in big for x in small)

    def join(a, b):
        par[a] = b
        if faces is not None:
            A = fs.get(a)
            if A:
                fs.setdefault(b, {}).update(A)
    grid = {}
    cell = lambda p: (math.floor(p.x / tol), math.floor(p.y / tol), math.floor(p.z / tol))
    for v in list_:
        grid.setdefault(cell(pos[v]), []).append(v)
    merged = 0
    for v in list_:
        x, y, z = cell(pos[v])
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for dz in (-1, 0, 1):
                    for u in grid.get((x + dx, y + dy, z + dz), []):
                        if u <= v or dec_near('weldClusters.dist', pos[u].distanceTo(pos[v]), tol) >= tol or not ok(u, v):
                            continue
                        a = fd(u); b = fd(v)
                        if a != b and (faces is None or disjoint(a, b)):
                            join(a, b); merged += 1
    cl = {}
    for v in list_:
        cl.setdefault(fd(v), []).append(v)
    for r, l in cl.items():
        if len(l) > 1:
            c = V3()
            for v in l:
                c.add(pos[v])
            pos[r] = c.divideScalar(len(l))
    return {'rep': lambda v: fd(v) if v in par else v, 'merged': merged}


def _ekey(a, b):
    return (a, b) if a <= b else (b, a)


def _edgeCount(faces):
    """{_ekey of an edge: how many times the faces have it}, the edges as they come"""
    ec = {}; get = ec.get
    for f in faces:
        a = f[0] if f else None
        for b in (*f[1:], a) if f else ():
            key = (a, b) if a <= b else (b, a); ec[key] = get(key, 0) + 1; a = b
    return ec


def _remapBorders(borders, remap, split=None):
    """Keep each source column's order through a weld, edge split or reindex.
    A removed vertex breaks the chain. Never bridge it by proximity."""
    for cid, path in borders or ():
        out = []
        for i, (p, a) in enumerate(path):
            if split and i and a is not None and path[i - 1][1] is not None:
                q, b = path[i - 1]
                for v, t in sorted(split.get(_ek(a, b), ()), key=lambda x: x[1], reverse=b > a):
                    out.append((q.clone().lerp(p, t if b < a else 1 - t), remap(v)))
            out.append((p, remap(a) if a is not None else None))
        path[:] = out


def sewSeams(d, tol, borders=None):
    # port of sewSeams (hair-modeler.clean.html:8876): boundary vertices welded within tol, duplicate faces dropped
    ec = {}
    for f in d.faces:
        for k, a in enumerate(f):
            key = _ekey(a, f[(k + 1) % len(f)]); ec[key] = ec.get(key, 0) + 1
    bv = {}
    for key, c in ec.items():
        if c == 1:
            bv[key[0]] = True; bv[key[1]] = True
    pos = [p.clone() for p in d.pos]
    w = weldClusters(list(bv), pos, tol, lambda u, v: True, d.faces)
    seen = set(); faces = []
    for f in d.faces:
        g0 = [w['rep'](i) for i in f]; g = [x for k, x in enumerate(g0) if x != g0[(k + len(g0) - 1) % len(g0)]]
        if len(g) < 3 or len(set(g)) != len(g):
            continue
        key = tuple(sorted(g))
        if key in seen:
            continue
        seen.add(key); faces.append(g)
    mp = {}; out = []
    nf = []
    for f in faces:
        g = []
        for i in f:
            if i not in mp:
                mp[i] = len(out); out.append(pos[i])
            g.append(mp[i])
        nf.append(g)
    _remapBorders(borders, lambda i: mp.get(w['rep'](i)))
    _br('sewSeams')
    return M.MeshData(pos=out, faces=nf)


# Close boundary loops (skipping loops that touch `keepOpen` vertices) with a ladder of quads (+1 triangle when
# odd), starting where the rungs come out shortest. Winding follows the surrounding faces.
def fillHoles(faces, pos, keepOpen):
    # port of fillHoles (hair-modeler.clean.html:8918)
    cnt = _edgeCount(faces); nxt = {}; bad = set()
    free = {v for key, c in cnt.items() if c == 1 for v in key}    # (the ends of the open edges: the other faces have none)
    for f in faces:
        if free.isdisjoint(f):
            continue
        for k, a in enumerate(f):
            b = f[(k + 1) % len(f)]
            if cnt.get(_ekey(a, b)) != 1:
                continue
            if b in nxt:
                bad.add(b)
            nxt[b] = a                                              # hole edge runs opposite to the face edge
    out = []; seen = set()
    for s in list(nxt):
        if s in seen:
            continue
        Lp = []; v = s
        while v is not None and v not in seen:
            seen.add(v); Lp.append(v); v = nxt.get(v)
        if v != s or len(Lp) < 3 or len(Lp) > 24 or any(i in keepOpen or i in bad for i in Lp):
            continue
        n = len(Lp)

        def rung(r):
            t = 0; i = 0; j = n - 1
            while j - i >= 3:
                t += pos[Lp[(r + i + 1) % n]].distanceTo(pos[Lp[(r + j - 1) % n]]); i += 1; j -= 1
            return t
        best = 0; bl = math.inf
        for r in range(n):
            t = rung(r)
            if t < bl:
                bl = t; best = r
        Q = [Lp[(best + k) % n] for k in range(n)]
        i = 0; j = n - 1
        while j - i >= 3:
            out.append([Q[i], Q[i + 1], Q[j - 1], Q[j]]); i += 1; j -= 1
        if j - i == 2:
            out.append([Q[i], Q[i + 1], Q[j]])
        _br('fillHoles.filled')
    return out


# Small holes (3…maxN open edges) whose vertices all pass `ok` — also at vertices where several holes meet.
def closeSmallHoles(faces, ok, maxN):
    # port of closeSmallHoles (hair-modeler.clean.html:8943)
    cnt = {}
    for f in faces:
        for k, a in enumerate(f):
            kk = _ekey(a, f[(k + 1) % len(f)]); cnt[kk] = cnt.get(kk, 0) + 1
    adj = {}; dir_ = {}                                             # open edges (undirected) + their face direction (a dict: the Set's insertion order, which the cracks' loop follows)
    for f in faces:
        for k, a in enumerate(f):
            b = f[(k + 1) % len(f)]
            if cnt.get(_ekey(a, b)) != 1 or not ok(a) or not ok(b):
                continue
            dir_[(a, b)] = True
            adj.setdefault(a, []).append(b); adj.setdefault(b, []).append(a)
    used = set(); res = []

    def dfsL(s, path, lim):
        v = path[-1]; n = len(path); back = path[-2] if n > 1 else None
        for w in adj[v]:
            if w == back or (used and _ekey(v, w) in used):
                continue
            if w == s and n >= 3:
                return path
            if n >= lim or w in path:
                continue
            r = dfsL(s, path + [w], lim)
            if r:
                return r
        return None

    def dfs(s, path):                                               # shortest cycles first (iterative deepening)
        for lim in range(3, maxN + 1):
            r = dfsL(s, path, lim)
            if r:
                return r
        return None
    # (speed: a vertex on no cycle of up to maxN open edges finds none however often it is tried. Where every open edge
    # around it belongs to one chain — each vertex on two of them —, that chain is followed instead)
    skip = set()
    for s in adj:
        if s in skip or len(adj[s]) != 2:
            continue
        chain = [s]; prev = s; v = adj[s][0]
        while v != s and len(adj[v]) == 2:
            chain.append(v); a, b = adj[v]; prev, v = v, b if a == prev else a
        if v == s and len(chain) > maxN:
            skip.update(chain)
    for s in list(adj):
        if s in skip:
            continue
        found = dfs(s, [s])
        while found:
            for k, v in enumerate(found):
                used.add(_ekey(v, found[(k + 1) % len(found)]))
            if (found[0], found[1]) in dir_:
                found.reverse()                                     # a hole runs opposite to its neighbours' edges
            n = len(found); i = 0; j = n - 1                        # a ladder of quads (+1 triangle)
            while j - i >= 3:
                res.append([found[i], found[i + 1], found[j - 1], found[j]]); i += 1; j -= 1
            if j - i == 2:
                res.append([found[i], found[i + 1], found[j]])
            found = dfs(s, [s])
    # cracks left at folded corners: an open edge u–v whose ends are both joined to one vertex w -> triangle
    all_ = {}
    for f in faces:
        for k, a in enumerate(f):
            b = f[(k + 1) % len(f)]
            all_.setdefault(a, {})[b] = True; all_.setdefault(b, {})[a] = True
    tri = {tuple(sorted(f)) for f in faces if len(f) == 3}
    for u, v in dir_:
        if _ekey(u, v) in used:
            continue
        best = None; bd = math.inf
        for w in all_.get(u, {}):
            if w != v and v in all_ and w in all_[v] and tuple(sorted((u, v, w))) not in tri:
                s = 0 if len(adj.get(w, [])) else 1
                if s < bd:
                    bd = s; best = w
        if best is None:
            continue
        used.add(_ekey(u, v)); tri.add(tuple(sorted((u, v, best)))); res.append([v, u, best])
        for x in (u, v):
            if x in adj and best in adj and x in adj[best]:
                used.add(_ekey(x, best))
    return res


# Where is p relative to a closed lock (rows × columns grid)? Returns { inside, dist, n }.
def lockQuery(G, p):
    # port of lockQuery (hair-modeler.clean.html:8992)
    pos = G.pos; R = G.R; Mc = G.M
    if G.loops is None:
        G.loops = []
        for k in range(R):
            pts = [pos[k * Mc + j] for j in range(Mc)]
            c = V3()
            for q in pts:
                c.add(q)
            c.divideScalar(Mc)
            n = V3()
            for j in range(Mc):
                a = pts[j]; b = pts[(j + 1) % Mc]
                n.x += (a.y - b.y) * (a.z + b.z); n.y += (a.z - b.z) * (a.x + b.x); n.z += (a.x - b.x) * (a.y + b.y)
            G.loops.append({'pts': pts, 'c': c, 'n': n.normalize() if n.lengthSq() > 1e-16 else None})
        # the (centre, normal) of every loop pair as scalars for the test below, which runs for every pair on every query
        G.pairs = []
        for k in range(R - 1):
            A = G.loops[k]; B = G.loops[k + 1]
            nA = A['n'] or B['n']; nB = B['n'] or A['n']
            G.pairs.append(None if not nA else (A['c'].x, A['c'].y, A['c'].z, nA.x, nA.y, nA.z, B['c'].x, B['c'].y, B['c'].z, nB.x, nB.y, nB.z, nA, nB))
    Ls = G.loops; best = {'inside': False, 'dist': math.inf, 'n': None}
    p_x = p.x; p_y = p.y; p_z = p.z                                 # (px / py are reused below for the 2-D projection)
    for k in range(R - 1):
        pr = G.pairs[k]
        if pr is None:
            continue
        # da = p.clone().sub(A.c).dot(nA), db likewise, on scalars; the loop pair is used only when p lies between its planes
        da = (p_x - pr[0]) * pr[3] + (p_y - pr[1]) * pr[4] + (p_z - pr[2]) * pr[5]
        db = (p_x - pr[6]) * pr[9] + (p_y - pr[7]) * pr[10] + (p_z - pr[8]) * pr[11]
        if da * db > 0:
            continue
        A = Ls[k]; B = Ls[k + 1]; nA = pr[12]; nB = pr[13]
        t = da / (da - db) if abs(da - db) > 1e-12 else 0.5
        n = nA.clone().lerp(nB, t).normalize(); c = A['c'].clone().lerp(B['c'], t)
        u = V3(1, 0, 0)
        if abs(n.x) > 0.9:
            u.set(0, 1, 0)
        u.addScaledVector(n, -u.dot(n)).normalize(); v = V3().crossVectors(n, u)
        Pp = []
        for j, q in enumerate(A['pts']):
            w = q.clone().lerp(B['pts'][j], t).sub(c); Pp.append([w.dot(u), w.dot(v)])
        area = 0; j = Mc - 1
        for i in range(Mc):
            area += Pp[j][0] * Pp[i][1] - Pp[i][0] * Pp[j][1]; j = i
        if abs(area) < 1e-14:
            continue
        x = p.clone().sub(c); px = x.dot(u); py = x.dot(v)
        inside = False; dmin = math.inf; en = None; j = Mc - 1
        for i in range(Mc):
            xi, yi = Pp[i]; xj, yj = Pp[j]
            if (yi > py) != (yj > py) and px < (xj - xi) * (py - yi) / (yj - yi) + xi:
                inside = not inside
            ex = xi - xj; ey = yi - yj; l2 = ex * ex + ey * ey; s = clamp(((px - xj) * ex + (py - yj) * ey) / l2, 0, 1) if l2 > 0 else 0
            d = hypot(xj + ex * s - px, yj + ey * s - py)
            if d < dmin and l2 > 0:
                dmin = d; sg = 1 if area > 0 else -1; en = [ey * sg, -ex * sg]   # outward edge normal
            j = i
        n3 = u.clone().multiplyScalar(en[0]).addScaledVector(v, en[1]).normalize() if en else None
        if (inside and not best['inside']) or (inside == best['inside'] and dmin < best['dist']):
            best = {'inside': inside, 'dist': dmin, 'n': n3}
    return best


def _trunkTips(lockCurves):
    # lock tips (the curves' last anchors) never take part: within a loop step of one nothing is welded across locks
    tipA = {}
    for cs in lockCurves:
        for c in cs:
            a = at(c.anchors, len(c.anchors) - 1)
            if a is not None:
                tipA[id(a)] = a
    return [a.pos for a in tipA.values()]


def _trunkRuns(lockCurves):
    # Shared by Convert and live: locks connected through welded anchors and samples of their welded runs.
    aLocks = {}
    for li, cs in enumerate(lockCurves):
        for c in cs:
            for a in c.anchors:
                aLocks.setdefault(a, {})[li] = True
    conn = [{} for _ in lockCurves]; trunk = [[] for _ in lockCurves]
    for li, cs in enumerate(lockCurves):
        for c in cs:
            for k in range(len(c.anchors) - 1):
                A = aLocks[c.anchors[k]]; B = aLocks[c.anchors[k + 1]]
                other = [x for x in A if x != li and x in B]
                if not other:
                    continue
                for o in other:
                    conn[li][o] = True; conn[o][li] = True
                for s in range(0, 25, 4):
                    q = at(c.samples, min(k * 24 + s, len(c.samples) - 1))
                    if q:
                        trunk[li].append(q.p)
    return conn, trunk


def _lockCurves(P, walls):
    return [c for c in (P.items.get(i) for i in dict.fromkeys(x for s in walls for x in (s.a, s.b))) if c and len(c.samples)]


def liveTrunkTol(P, CP):
    if not truthy(CP.get('mergeTrunks')):
        return None
    md = CP.get('mergeDist')
    return md * 1.4 if _num(md) and md > 0 else levelH_of(P, CP) * 0.35


# A weld along the surface barely turns its faces. Pulls through the surface can fold them.
LIVE_WELD_MAX_TURN_DEG = 25
# Keep thin faces from pinching even when their normals barely turn.
LIVE_WELD_MIN_AREA = 0.6
# A gap opens past the boundary. Sideways or inward pulls drag it along or into its own lock.
LIVE_WELD_MIN_OUTWARD = 0.2
# An outward pull can still land on a folded or doubled wall of the same lock.
LIVE_WELD_OVERLAP_H = 0.1
# A weld bridges empty space. Coplanar double walls z-fight in live meshes; only Convert removes them.
LIVE_WELD_COPLANAR_DEG = 20


def _liveFaceOverlap(point, positions, face, distance):
    normal = faceNormal(positions, face).normalize()
    if not normal.lengthSq():
        return False
    offset = point.clone().sub(faceCenter(positions, face)).dot(normal)
    if abs(offset) >= distance:
        return False
    projected = point.clone().addScaledVector(normal, -offset)
    return _liveFaceContains(projected, positions, face, normal)


def _liveFaceContains(projected, positions, face, normal, edgeTol=0):
    # Drop the dominant axis for the point-in-polygon test on the face plane.
    axes = ('x', 'y', 'z')
    drop = max(axes, key=lambda axis: abs(getattr(normal, axis)))
    x, y = (axis for axis in axes if axis != drop)
    px, py = getattr(projected, x), getattr(projected, y)
    inside = False
    for i, v in enumerate(face):
        a, b = positions[face[i - 1]], positions[v]
        ax, bx = getattr(a, x), getattr(b, x)
        ay, by = getattr(a, y), getattr(b, y)
        # A joined boundary is allowed to touch the other face's perimeter.
        if (edgeTol and min(ax, bx) - edgeTol <= px <= max(ax, bx) + edgeTol
                and min(ay, by) - edgeTol <= py <= max(ay, by) + edgeTol):
            dx, dy = bx - ax, by - ay
            if abs(dx * (py - ay) - dy * (px - ax)) <= edgeTol * hypot(dx, dy):
                return False
        if (ay > py) != (by > py):
            if px < ax + (bx - ax) * (py - ay) / (by - ay):
                inside = not inside
    return inside


def liveTrunkWeld(P, surfs, datas, CP, locks=None, keep=None):
    """Snap open lock boundaries along welded runs, keeping the cached grids and their topology intact."""
    tol = liveTrunkTol(P, CP)
    if tol is None:
        return {}
    if locks is None:
        locks = lockGroups(P, surfs)
    if len(locks) < 2:
        return {}
    lockCurves = [_lockCurves(P, walls) for walls in locks]
    conn, trunk = _trunkRuns(lockCurves)
    if not any(conn):
        return {}
    tips = _trunkTips(lockCurves)
    h = levelH_of(P, CP)
    hh = h * h
    # Live has no lock grid, so use h as the lock radius, as Convert does for an open lock.
    trunkRadius = 3 * h
    trunkRadius2 = trunkRadius * trunkRadius
    seamTol = 1e-6 * max(1, P.S.scale or 1)
    seamTol2 = seamTol * seamTol
    if tol <= seamTol:
        return {}
    wallLock = {s.id: li for li, walls in enumerate(locks) for s in walls}
    pos = {}
    boundaryEdges = []
    vertexEdges = {}
    validFaces = {}

    def cell(p, size):
        return tuple(math.floor(n / size) for n in (p.x, p.y, p.z))

    def neighbours(key):
        return product(*(range(k - 1, k + 2) for k in key))

    def finite(p):
        return math.isfinite(p.x) and math.isfinite(p.y) and math.isfinite(p.z)

    def sampleGrid(points, radius):
        grid = {}
        for p in points:
            if finite(p):
                grid.setdefault(cell(p, radius), []).append(p)
        return grid

    def nearSamples(p, grid, radius, radius2):
        return any(p.distanceToSquared(q) < radius2
                   for key in neighbours(cell(p, radius)) for q in grid.get(key, ()))

    for s in surfs:
        wid = s.id
        li = wallLock[wid]
        d = datas.get(wid)
        if d is None or not conn[li]:
            continue
        finiteVerts = [finite(p) for p in d.pos]
        valid = validFaces[wid] = {fi: face for fi, face in enumerate(d.faces)
                                   if len(face) >= 3 and all(finiteVerts[i] for i in face)}
        edges = {}
        for fi, f in enumerate(d.faces):
            for k, a in enumerate(f):
                edge = _ekey(a, f[k - 1])
                edges[edge] = None if edge in edges else fi
        boundary = {}
        for (a, b), fi in edges.items():
            if fi not in valid:
                continue
            face = valid[fi]
            boundaryEdges.append(((wid, a), (wid, b)))
            boundary.setdefault(a, []).append((a, b, face))
            boundary.setdefault(b, []).append((a, b, face))
        for i in sorted(boundary):
            pos[wid, i] = d.pos[i]
            vertexEdges[wid, i] = boundary[i]

    parent = {v: v for v in pos}
    seams = {v: [v] for v in pos}

    def find(v):
        while parent[v] != v:
            parent[v] = parent[parent[v]]
            v = parent[v]
        return v

    def nearPairs(vertices, distance, includeSameLock=False):
        grid = {}
        distance2 = distance * distance
        for v in vertices:
            p = pos[v]
            li = wallLock[v[0]]
            key = cell(p, distance)
            for other in neighbours(key):
                for u in grid.get(other, ()):
                    lj = wallLock[u[0]]
                    if lj not in conn[li] and not (includeSameLock and li == lj):
                        continue
                    d2 = p.distanceToSquared(pos[u])
                    if d2 < distance2:
                        yield u, v, d2
            grid.setdefault(key, []).append(v)

    closed = set()
    for u, v, _ in nearPairs(pos, seamTol, includeSameLock=True):
        if wallLock[u[0]] != wallLock[v[0]]:
            closed.update((u, v))
            continue
        a, b = find(u), find(v)
        # Compare whole seams so a chain cannot collapse a face or join non-coincident rows.
        if a != b and all(pos[i].distanceToSquared(pos[j]) < seamTol2 for i in seams[a] for j in seams[b]):
            parent[b] = a
            seams[a].extend(seams.pop(b))

    # Two walls of one lock can already close an edge. Keep their seam vertices as followers.
    edgeCounts = {}
    edgesBySeam = []
    for u, v in boundaryEdges:
        a, b = find(u), find(v)
        if a != b:
            edge = _ekey(a, b)
            edgeCounts[edge] = edgeCounts.get(edge, 0) + 1
            edgesBySeam.append((edge, u, v))
    openSeams = {v for edge, n in edgeCounts.items() if n == 1 for v in edge}

    tipGrid = sampleGrid(tips, h)
    trunkGrids = [sampleGrid(run, trunkRadius) for run in trunk]
    gaps = {}
    for a, members in seams.items():
        # A protected mirror vertex, a closed seam or a tip holds the whole seam in place.
        if a not in openSeams or any(v in closed or (keep is not None and keep(pos[v]))
                                    or nearSamples(pos[v], tipGrid, h, hh) for v in members):
            continue
        run = trunkGrids[wallLock[a[0]]]
        for v in members:
            if nearSamples(pos[v], run, trunkRadius, trunkRadius2):
                gaps[v] = a

    nearest = {}
    # Use the nearest pair of gap vertices for each seam. Ties keep the first pair in grid order.
    for u, v, d2 in nearPairs(gaps, tol):
        a, b = gaps[u], gaps[v]
        for src, dst in ((a, b), (b, a)):
            if src not in nearest or d2 < nearest[src][1]:
                nearest[src] = dst, d2

    welded = {}
    tol2 = tol * tol
    paired = set()
    faceIndices = {}
    minNormal2 = (2e-6 * hh) ** 2
    minAreaRatio2 = LIVE_WELD_MIN_AREA ** 2
    minNormalCos = math.cos(math.radians(LIVE_WELD_MAX_TURN_DEG))
    coplanarCos = math.cos(math.radians(LIVE_WELD_COPLANAR_DEG))
    overlapDist = LIVE_WELD_OVERLAP_H * h
    cellSize = max(tol, h)
    faceGrids = {}
    seamDirections = {}

    def spans(box):
        return [range(a, b + 1) for a, b in zip(cell(box.min, cellSize), cell(box.max, cellSize))]

    def shown(wid, i):
        return welded.get(wid, datas[wid].pos)[i]

    def seamDirection(seam):
        if seam not in seamDirections:
            direction = V3()
            for wid, i in seams[seam]:
                positions = datas[wid].pos
                vertexDirection = V3()
                for a, b, face in vertexEdges[wid, i]:
                    p, q = positions[a], positions[b]
                    # The cross product stays in the original face plane and perpendicular to the edge.
                    out = faceNormal(positions, face).cross(q.clone().sub(p)).normalize()
                    towardEdge = p.clone().lerp(q, 0.5).sub(faceCenter(positions, face))
                    vertexDirection.addScaledVector(out, js_sign(out.dot(towardEdge)))
                direction.add(vertexDirection.normalize())
            seamDirections[seam] = direction.normalize()
        return seamDirections[seam]

    def lockFaceGrid(li):
        grid = {}
        large = []
        for wall in locks[li]:
            d = datas.get(wall.id)
            if d is None:
                continue
            for fi, face in validFaces.get(wall.id, {}).items():
                # Accepted moves stay within tol. The original bounds still cover the moved face.
                box = Box3().setFromPoints(d.pos[i] for i in face).expandByScalar(tol + overlapDist)
                ranges = spans(box)
                entry = box, wall.id, fi
                if math.prod(map(len, ranges)) > 64:
                    large.append(entry)
                    continue
                for key in product(*ranges):
                    grid.setdefault(key, []).append(entry)
        return grid, large

    def nearbyFaces(li, bounds):
        if li not in faceGrids:
            faceGrids[li] = lockFaceGrid(li)
        grid, large = faceGrids[li]
        ranges = spans(bounds)
        cells = (product(*ranges) if math.prod(map(len, ranges)) <= len(grid)
                 else (key for key in grid if all(k in r for k, r in zip(key, ranges))))
        seen = set()
        for bucket in (large, *(grid.get(c, ()) for c in cells)):
            for box, wid, fi in bucket:
                key = wid, fi
                if key not in seen:
                    seen.add(key)
                    if box.intersectsBox(bounds):
                        yield wid, datas[wid].faces[fi]

    def clearsBoundary(seam, point):
        members = seams[seam]
        direction = seamDirection(seam)
        for v in members:
            delta = point.clone().sub(pos[v])
            if delta.dot(direction) <= LIVE_WELD_MIN_OUTWARD * delta.length():
                return False
        li = wallLock[seam[0]]
        moving = set(members)
        for wid, face in nearbyFaces(li, Box3(min=point, max=point)):
            if (not any((wid, i) in moving for i in face)
                    and _liveFaceOverlap(point, welded.get(wid, datas[wid].pos), face, overlapDist)):
                return False
        return True

    def areaNormal(points):
        # The length is twice the area of the polygon projected onto its normal.
        normal = V3()
        origin = points[0]
        for i in range(1, len(points) - 1):
            normal.add(points[i].clone().sub(origin).cross(points[i + 1].clone().sub(origin)))
        return normal

    def faceSamples(points, center):
        return [center, *points, *(p.clone().lerp(points[i - 1], 0.5) for i, p in enumerate(points))]

    def projectsInside(p, offset, points, normal):
        projected = p.clone().addScaledVector(normal, -offset)
        # Put warped quads and the test point on the same plane so shared edges stay on the perimeter.
        outline = [q.clone().addScaledVector(normal, projected.clone().sub(q).dot(normal)) for q in points]
        return _liveFaceContains(projected, outline, range(len(outline)), normal, seamTol)

    def safeMove(members, point):
        moving = set(members)

        def tentative(wid, i):
            return point if (wid, i) in moving else shown(wid, i)

        def overlapsConnected(wid, face, points, normal):
            bounds = Box3().setFromPoints(points)
            center = faceCenter(points, range(len(points)))
            samples = faceSamples(points, center)
            movedEdges = [1 + len(points) + k for k, i in enumerate(face)
                          if (wid, i) in moving or (wid, face[k - 1]) in moving]
            for li in conn[wallLock[wid]]:
                for otherWid, otherFace in nearbyFaces(li, bounds):
                    other = [tentative(otherWid, i) for i in otherFace]
                    otherNormal = areaNormal(other).normalize()
                    if abs(normal.dot(otherNormal)) < coplanarCos:
                        continue
                    otherCenter = faceCenter(other, range(len(other)))
                    offsets = [p.clone().sub(otherCenter).dot(otherNormal) for p in samples]
                    # Test the plane where the face was pulled. The far side of a curved face can leave it.
                    if abs(offsets[0]) >= overlapDist or any(abs(offsets[k]) >= overlapDist for k in movedEdges):
                        continue
                    if any(abs(d) < overlapDist and projectsInside(p, d, other, otherNormal)
                           for p, d in zip(samples, offsets)):
                        return True
                    # A contained face can sit between all samples of the larger face.
                    reverseOffsets = [p.clone().sub(center).dot(normal) for p in other]
                    if all(abs(d) < overlapDist and projectsInside(p, d, points, normal)
                           for p, d in zip(other, reverseOffsets)):
                        return True
            return False

        affected = {}
        for wid, i in members:
            if wid not in faceIndices:
                byVertex = {}
                for fi, face in validFaces[wid].items():
                    for j in face:
                        byVertex.setdefault(j, []).append(fi)
                faceIndices[wid] = byVertex
            for fi in faceIndices[wid].get(i, ()):
                affected[wid, fi] = datas[wid].faces[fi]
        for (wid, _), face in affected.items():
            before = areaNormal([datas[wid].pos[i] for i in face])
            before2 = before.lengthSq()
            points = [tentative(wid, i) for i in face]
            after = areaNormal(points)
            after2 = after.lengthSq()
            if before2 > minNormal2 and (after2 < before2 * minAreaRatio2
                                         or before.dot(after) < minNormalCos * math.sqrt(before2 * after2)):
                return False
            if after2 and overlapsConnected(wid, face, points, after.divideScalar(math.sqrt(after2))):
                return False
        return True

    def move(members, point):
        for wid, i in members:
            if point.distanceToSquared(pos[wid, i]) > 0:
                if wid not in welded:
                    welded[wid] = [p.clone() for p in datas[wid].pos]
                welded[wid][i] = point.clone()

    for a, (b, _) in nearest.items():
        # Pair mutual neighbours once. Each side belongs to one lock, so faces stay disjoint across the pair.
        if a in paired or nearest[b][0] != a:
            continue
        members = seams[a] + seams[b]
        # Count each position once so twin walls do not bias the average.
        points = {tuple(pos[v].toArray()): pos[v] for v in members}
        if len(points) < 2:
            continue
        center = V3()
        for p in points.values():
            center.add(p)
        center.divideScalar(len(points))
        if (any(center.distanceToSquared(p) > tol2 for p in points.values())
                or not clearsBoundary(a, center) or not clearsBoundary(b, center) or not safeMove(members, center)):
            continue
        paired.update((a, b))
        move(members, center)

    if all(a in paired for a in gaps.values()):
        return welded

    # Index the full reach of each edge. Read its current endpoints, then freeze them on an accepted projection.
    edgeGrid = {}
    longEdges = []
    frozen = set()

    for order, (edge, u, v) in enumerate(edgesBySeam):
        if edgeCounts[edge] != 1:
            continue
        edge = (order, wallLock[u[0]], u, v)
        ranges = spans(Box3().setFromPoints((pos[u], pos[v])).expandByScalar(tol))
        if math.prod(map(len, ranges)) > 64:
            longEdges.append(edge)
            continue
        for key in product(*ranges):
            edgeGrid.setdefault(key, []).append(edge)

    def nearestEdge(p, li):
        edges = {edge[0]: edge for edge in longEdges}
        for key in neighbours(cell(p, cellSize)):
            edges.update((edge[0], edge) for edge in edgeGrid.get(key, ()))
        best, match = (tol2, -1), None
        for order, lj, u, v in edges.values():
            if lj not in conn[li]:
                continue
            q, r = shown(*u), shown(*v)
            direction = r.clone().sub(q)
            length2 = direction.lengthSq()
            t = clamp(p.clone().sub(q).dot(direction) / length2, 0, 1) if length2 else 0
            target = q.clone().addScaledVector(direction, t)
            rank = p.distanceToSquared(target), order
            if rank < best:
                best, match = rank, (target, u, v)
        return match if best[0] > seamTol2 else None

    for v in pos:
        a = gaps.get(v)
        if a is None or a in paired or a in frozen:
            continue
        match = nearestEdge(pos[v], wallLock[v[0]])
        if match is None:
            continue
        point, u, w = match
        members = seams[a]
        if (all(pos[m].distanceToSquared(point) <= tol2 for m in members)
                and clearsBoundary(a, point) and safeMove(members, point)):
            move(members, point)
            paired.add(a)
            frozen.update((find(u), find(w)))
    return welded


# Merge shared trunks (only between locks of one converted group that run along welded curves); the original's
# comment block at 9050-9056 describes the three steps.
def mergeTrunks(P, parts, grids, lockCurves, h, dbg=None, mergeDist=None, partBorders=None, src=None, guard=(), welded=None):
    # port of mergeTrunks (hair-modeler.clean.html:13933); mergeDist: CP.mergeDist of the original (the group's conv)
    # fork.42: src gets each face's lock (-1: a filled hole), welded the faces and their locks after the first weld; the
    # locks in guard are not welded within themselves
    dbg = dbg if dbg is not None else {'mergeOpts': {}, 'mergeWhy': {}}
    opts = dbg.setdefault('mergeOpts', {})
    # Merge distance (Convert → Merge distance; typed in or picked with the brush): how far apart vertices of connected
    # locks may lie to be welded; auto — ¼ loop step (the open edges after removing double walls: ×1.4)
    md = mergeDist if _num(mergeDist) and mergeDist > 0 else None
    gapTol = md if md is not None else h * nullish(opts.get('gap'), 0.25); snapTol = md * 1.4 if md else h * 0.35
    tips = [(t.x, t.y, t.z) for t in _trunkTips(lockCurves)]
    hh = h * h

    def nearTip(p):
        px = p.x; py = p.y; pz = p.z
        for x, y, z in tips:
            x -= px; y -= py; z -= pz
            if x * x + y * y + z * z < hh:
                return True
        return False
    info = WeldInfo(alone=nearTip)
    m = _weldApart(parts, h * 0.06, info, guard) if guard else mergeWeld(parts, h * 0.06, info)
    if welded is not None:
        welded[:] = m, info.fsrc
    borders = []
    for di, paths in enumerate(partBorders or ()):
        _remapBorders(paths, info.vmap[di].get)
        borders.extend(paths)
    why = {'gapWelds': 0, 'identical': 0, 'inside': 0, 'snapped': 0, 'filled': 0}; dbg['mergeWhy'] = why
    conn, trunk = _trunkRuns(lockCurves)
    lockRad = []
    for G in grids:
        if not G:
            lockRad.append(h); continue
        r = 0
        for k in range(G.R):
            c = V3()
            for j in range(G.M):
                c.add(G.pos[k * G.M + j])
            c.divideScalar(G.M)
            for j in range(G.M):
                r = js_max(r, G.pos[k * G.M + j].distanceTo(c))
        lockRad.append(r)

    def nearTrunk(li, p):
        Rr = (lockRad[li] + h) * 1.5
        for q in trunk[li]:
            if q.distanceTo(p) < Rr:
                return True
        return False
    linked = lambda a, b: any(any(x != y and y in conn[x] for y in info.vsrc.get(b, {})) for x in info.vsrc.get(a, {}))
    # junction curves (Unite locks): open edges along them are seams between the united locks, not lock ends
    jPts = []
    for cs in lockCurves:
        for c in cs:
            if c.junc:
                jPts.extend(juncLine(P, c))
    # lock ends (roots, tips) stay protected even near a junction: around every curve end, 0.6 × the gap to the next end
    ends = []
    for cs in lockCurves:
        E = [a.pos for c in cs for a in (at(c.anchors, 0), at(c.anchors, len(c.anchors) - 1)) if a]
        for p in E:
            d = math.inf
            for q in E:
                x = p.distanceTo(q)
                if 1e-6 < x < d:
                    d = x
            ends.append((p, 0.6 * d if math.isfinite(d) else h))
    nearJunc = lambda p: any(q.distanceToSquared(p) < 6.25 * h * h for q in jPts) and not any(q.distanceTo(p) < r for q, r in ends)
    # vertices on the open ends of their own lock (roots, open tips) — never welded across or closed
    wasOpen = set()
    for di, d in enumerate(parts):
        for key, c in _edgeCount(d.faces).items():
            if c == 1:
                for i in key:
                    j = info.vmap[di].get(i)
                    if j is not None and not (jPts and nearJunc(m.pos[j])):
                        wasOpen.add(j)
    F = [{'v': v, 'src': info.fsrc[i]} for i, v in enumerate(m.faces)]

    def remap(rep):
        nonlocal F, wasOpen
        _remapBorders(borders, rep)
        nf = []; to = {}                                            # (vertex -> rep of it)
        for f in F:
            g0 = []
            for i in f['v']:
                r = to.get(i)
                if r is None:
                    r = to[i] = rep(i)
                g0.append(r)
            g = [x for k, x in enumerate(g0) if x != g0[k - 1]]
            if len(g) >= 3 and len(set(g)) == len(g):
                nf.append({'v': g, 'src': f['src']})
        F = nf
        vs = {}
        for v, s in info.vsrc.items():
            if not s:
                continue
            r = rep(v); vs.setdefault(r, {}).update(s)
        info.vsrc = vs
        wasOpen = {rep(v) for v in wasOpen}
    # 1) small gaps along the trunk: vertices of connected locks closer than ¼ step become one
    cand = [v for v, p in enumerate(m.pos) if (s := info.vsrc.get(v)) and not nearTip(p) and any(len(conn[li]) and nearTrunk(li, p) for li in s)]
    gw = weldClusters(cand, m.pos, gapTol, linked, [f['v'] for f in F])
    why['gapWelds'] = gw['merged']; remap(gw['rep'])
    # 2) identical faces, then trunk faces inside a connected lock
    same = {}
    for i, f in enumerate(F):
        same.setdefault(tuple(sorted(f['v'])), []).append(i)
    drop = {}
    for l in same.values():
        if len(l) < 2 or opts.get('identical') is False:
            continue
        ns = [faceNormal(m.pos, F[i]['v']) for i in l]; used = set()
        for x in range(len(l)):
            for y in range(x + 1, len(l)):
                if x not in used and y not in used and ns[x].dot(ns[y]) < 0:
                    used.add(x); used.add(y); drop[l[x]] = True; drop[l[y]] = True
        for i in [i for x, i in enumerate(l) if x not in used][1:]:
            drop[i] = True
    why['identical'] = len(drop)
    shared = lambda i: i in info.vsrc and len(info.vsrc[i]) > 1
    tolIn = h * 0.02
    for fi, f in enumerate(F):
        if opts.get('inside') is False or fi in drop or sum(1 for v in f['v'] if shared(v)) < 2 or not len(conn[f['src']]):
            continue
        c = faceCenter(m.pos, f['v'])
        for lj in conn[f['src']]:
            G = grids[lj]
            if not G:
                continue
            q = lockQuery(G, c)
            if q['inside'] and _dec('mergeTrunks.insideDist', q['dist'], tolIn) > tolIn:
                drop[fi] = True; why['inside'] += 1; break
    # never open the surface: a face whose removal would leave a kept neighbour with a free edge stays
    if opts.get('keepClosed') is not False:
        changed = True
        while changed and drop:
            changed = False
            cnt = _edgeCount(f['v'] for i, f in enumerate(F) if i not in drop)
            for i in list(drop):
                f = F[i]
                if any(cnt.get(_ekey(a, f['v'][(k + 1) % len(f['v'])])) == 1 for k, a in enumerate(f['v'])):
                    del drop[i]; why['kept'] = why.get('kept', 0) + 1; changed = True
    F = [f for i, f in enumerate(F) if i not in drop]
    # 3) open edges across small gaps between connected locks are welded, remaining holes get quads
    bv = {}
    for key, c in _edgeCount(f['v'] for f in F).items():
        if c == 1:
            for i in key:
                if i not in wasOpen and not nearTip(m.pos[i]):
                    bv[i] = True
    if opts.get('snap') is not False:
        sn = weldClusters(list(bv), m.pos, snapTol, linked, [f['v'] for f in F]); why['snapped'] = sn['merged']; remap(sn['rep'])
    if jPts and opts.get('snap') is not False:                      # along junction lines the locks' loops land further apart
        jv = {}
        for key, c in _edgeCount(f['v'] for f in F).items():
            if c == 1:
                for i in key:
                    if i not in wasOpen and not nearTip(m.pos[i]) and nearJunc(m.pos[i]):
                        jv[i] = True
        sn = weldClusters(list(jv), m.pos, h * 0.55, linked, [f['v'] for f in F]); why['snapped'] += sn['merged']; remap(sn['rep'])
    seen = set(); faces = []; fsrc = []
    for f in F:
        k = tuple(sorted(f['v']))
        if k in seen:
            continue
        seen.add(k); faces.append(f['v']); fsrc.append(f['src'])
    fill = fillHoles(faces, m.pos, wasOpen); why['filled'] = len(fill)
    faces.extend(fill)
    if jPts:
        sm = closeSmallHoles(faces, lambda i: i not in wasOpen and nearJunc(m.pos[i]), 6); why['filled'] += len(sm); faces.extend(sm)
    mp = {}; pos = []
    nf = []
    for f in faces:
        g = []
        for i in f:
            if i not in mp:
                mp[i] = len(pos); pos.append(m.pos[i])
            g.append(mp[i])
        nf.append(g)
    _remapBorders(borders, mp.get)
    if src is not None:
        src[:] = fsrc + [-1] * (len(nf) - len(fsrc))
    return M.MeshData(pos=pos, faces=nf)


# ---- ours (fork.42): the weld guard. A tight bend or a thin section puts vertices of one lock closer together than the
# welds' tolerances: the lock is pinched into edges of 3+ faces, or collapses to nothing. Only a mesh with such a defect
# is built again, those locks (`guard`) with smaller tolerances within themselves.

TINY = 2 ** -20                                                     # × a weld's tolerance: only points in the same place
AWAY = 0.3                                                          # × h: no face this near where a wall was: it is gone
SHORT = 0.75                                                        # a lock that keeps less of its faces is cut short


def _weldApart(datas, eps, info, guard):
    """mergeWeld, but two vertices of one part in `guard` never become one (each such part is already welded)."""
    pos = []; faces = []; grid = {}
    for di, d in enumerate(datas):
        mp = info.vmap[di] = {}; apart = di in guard
        for f in d.faces:
            for i in f:
                if i in mp:
                    continue
                v = d.pos[i]; own = info.alone is not None and info.alone(v); j = None
                c = [_cell(x, eps) for x in (v.x, v.y, v.z)]
                near = product(*((x - 1, x, x + 1) for x in c)) if all(isinstance(x, int) for x in c) else [tuple(c)]
                for u in (u for k in near for u in grid.get(k, ())):
                    vs = info.vsrc[u]
                    if pos[u].distanceToSquared(v) <= eps * eps and not (apart and di in vs) and (not own or (len(vs) == 1 and di in vs)):
                        j = u; break
                if j is None:
                    j = len(pos); pos.append(v.clone()); grid.setdefault(tuple(c), []).append(j)
                mp[i] = j; info.vsrc.setdefault(j, {})[di] = True
            g0 = [mp[i] for i in f]; g = [x for k, x in enumerate(g0) if x != g0[k - 1]]
            if len(set(g)) >= 3 and len(g) == len(set(g)):
                faces.append(g); info.fsrc.append(di)
    return M.MeshData(pos=pos, faces=faces)


def _pinches(faces, src):
    """(the edges of 3+ faces, {lock: those where 3+ faces are its own}): where locks merely meet, no lock is pinched.
    Faces that filled a hole count for the lock around them."""
    cnt = {}
    for f in faces:
        a = f[-1]
        for b in f:
            k = (a, b) if a < b else (b, a); cnt[k] = cnt.get(k, 0) + 1; a = b
    if not cnt or max(cnt.values()) < 3:
        return 0, {}
    by = {k: {} for k, c in cnt.items() if c > 2}
    for f, l in zip(faces, src):
        for k, b in enumerate(f):
            e = by.get(_ekey(f[k - 1], b))
            if e is not None:
                e[l] = e.get(l, 0) + 1
    out = {}
    for e in by.values():
        fill = e.pop(-1, 0)
        for l, n in e.items():
            if n + (fill if len(e) == 1 else 0) > 2:
                out[l] = out.get(l, 0) + 1
    return len(by), out


def _openEdges(faces, src):
    """The open edges of each lock: {lock: edges}."""
    own = {}
    for f, l in zip(faces, src):
        for k, b in enumerate(f):
            e = _ekey(f[k - 1], b); own[e] = None if e in own else l
    out = {}
    for l in own.values():
        if l is not None:
            out[l] = out.get(l, 0) + 1
    return out


def _farFrom(points, d, t):
    """The indices of the points that lie farther than t from every face of mesh d."""
    size = 4 * t; grid = {}; large = []
    at_ = lambda p: tuple(_cell(x, size) for x in (p.x, p.y, p.z))
    cells = [(i, c, p) for i, c, p in ((i, at_(p), p) for i, p in enumerate(points)) if all(isinstance(x, int) for x in c)]
    want = {c for _i, c, _p in cells}
    for f in d.faces:
        box = Box3().setFromPoints(d.pos[i] for i in f).expandByScalar(t); lo = at_(box.min); hi = at_(box.max)
        if not all(isinstance(x, int) for x in lo + hi):
            continue
        if math.prod(b - a + 1 for a, b in zip(lo, hi)) > 64:
            large.append((box, f)); continue
        for c in product(*(range(a, b + 1) for a, b in zip(lo, hi))):
            if c in want:
                grid.setdefault(c, []).append((box, f))

    def near(p, f):
        return _liveFaceOverlap(p, d.pos, f, t) or any(distToSeg(p, d.pos[f[k - 1]], d.pos[b]) <= t for k, b in enumerate(f))
    return [i for i, c, p in cells if not any(box.containsPoint(p) and near(p, f) for fs in (grid.get(c, ()), large) for box, f in fs)]


class _WeldGuard:
    """What the walls of a group's locks are before any tolerance (`locks`: (sources, weld distance) of each, `walls`:
    their walls, none for a grid), to tell a defect the welds made from one the walls have (three walls on one curve)."""

    def __init__(self, locks, walls, T, h):
        self.locks = locks; self.surfs = walls; self.T = T; self.h = h; self.raw = {}
        self.parts = None; self.welded = []                         # of the first build: each lock's mesh, mergeTrunks' first weld

    def joints(self, l):
        """the edges along the curves that three or more walls of the lock share (walls() at next to no cost)"""
        deg = {}
        for s in self.surfs[l]:
            for cid in (s.a, s.b):
                deg[cid] = deg.get(cid, 0) + 1
        eps = self.locks[l][1] * TINY
        return sum(1 for cid, n in deg.items() if n > 2 for a, b in zip(self.T[cid].rows, self.T[cid].rows[1:]) if a.distanceTo(b) > eps)

    def walls(self, l):
        """the walls of the lock, only points in the same place welded: (pinches, open edges, faces, their centres, their
        sizes: the longest edge in h, at most 1)"""
        if l not in self.raw:
            datas, eps = self.locks[l]; d = mergeWeld(datas, eps * TINY); src = [l] * len(d.faces)
            edge = lambda f: max(d.pos[a].distanceTo(d.pos[f[k - 1]]) for k, a in enumerate(f))
            self.raw[l] = (_pinches(d.faces, src)[0], _openEdges(d.faces, src).get(l, 0), len(d.faces),
                           [faceCenter(d.pos, f) for f in d.faces], [min(1, edge(f) / self.h) if self.h > 0 else 1 for f in d.faces])
        return self.raw[l]

    def gone(self, l, d):
        """the faces of the lock's walls with no face of mesh d near them: {(lock, face): its size}"""
        _pin, _open, _n, centres, sizes = self.walls(l)
        return {(l, i): sizes[i] for i in _farFrom(centres, d, AWAY * self.h)}

    def short(self, l, d, n):
        """whether mesh d, with n faces of the lock, lacks much of it (welded rows alone, their place still covered, are
        no loss)"""
        if n >= SHORT * sum(len(s.faces) for s in self.locks[l][0]):
            return False
        whole = self.walls(l)[2]
        return whole > 0 and (n == 0 or (n < SHORT * whole and
                                         math.fsum(self.gone(l, d).values()) > (1 - SHORT) * math.fsum(self.walls(l)[4])))

    def cut(self, l, d):
        """whether the welds of the lock's own mesh d take half of its faces, or cut it short"""
        return len(d.faces) * 2 < self.walls(l)[2] or self.short(l, d, len(d.faces))

    def faults(self, d, src):
        """the locks to guard: with a defect (edges of 3+ faces the walls don't have, much of them gone, a tube left as an
        open strip) that their own welds make"""
        _n, pin = _pinches(d.faces, src); left = Counter(src); own = Counter(self.welded[1]) if self.welded else {}
        bad = {l for l, k in pin.items() if k > self.joints(l) and k > self.walls(l)[0]}
        for l, (datas, _eps) in enumerate(self.locks):
            # (merging with other locks takes faces too: only a lock whose own welds took them, or that lost most, is looked at)
            n = sum(len(s.faces) for s in datas); kept = min(len(self.parts[l].faces), own.get(l, 0) if self.welded else n)
            if (kept < SHORT * n or left[l] * 2 < n) and (self.short(l, d, left[l]) or (
                    left[l] * 2 < self.walls(l)[2] and _openEdges(d.faces, src).get(l, 0) > self.walls(l)[1])):
                bad.add(l)
        return {l for l in bad if self.selfMade(l)}

    def selfMade(self, l):
        """whether the lock's welds with itself break it; else merging it with other locks does, which no guard mends"""
        pin = self.walls(l)[0]; part = self.parts[l]; src = [l] * len(part.faces)

        def stages():
            yield part, src
            if self.welded:
                yield self.welded
            yield sewAnchorSeams(part, self.h, src=src), src
        for d, of in stages():
            mine = M.MeshData(pos=d.pos, faces=[f for f, s in zip(d.faces, of) if s == l])
            if self.cut(l, mine) or _pinches(mine.faces, [l] * len(mine.faces))[0] > pin:
                return True
        return False

    def score(self, d, src):
        """how bad a mesh is: (faces of the walls that are gone, by size, edges of 3+ faces within a lock, open edges the
        walls don't have and faces of 5+ sides together; all the edges of 3+ faces, for those where locks meet are not for a
        guard to mend; then the edges of 3+ faces within a lock and the faces of 5+ sides), and the faces that are gone"""
        n, pin = _pinches(d.faces, src); gone = {k: size for l in range(len(self.locks)) for k, size in self.gone(l, d).items()}
        holes = sum(max(0, k - (self.walls(l)[1] if l >= 0 else 0)) for l, k in _openEdges(d.faces, src).items())
        own = sum(pin.values()); ngons = sum(1 for f in d.faces if len(f) > 4)
        return (math.fsum(gone.values()) + own + holes + ngons, n, own, ngons), gone

    def weld(self, l, info):
        """mergeWeld of one lock: its distance halved until the weld makes no defect (nor cuts it short)"""
        datas, eps = self.locks[l]; pin, open_ = self.walls(l)[:2]
        for _k in range(20):
            d = mergeWeld(datas, eps, info); src = [l] * len(d.faces)
            if (_pinches(d.faces, src)[0] <= pin and _openEdges(d.faces, src).get(l, 0) <= open_
                    and not self.cut(l, d)):
                return d
            eps /= 2
            if info is not None:
                info.__init__()
        return mergeWeld(datas, eps, info)

    def sew(self, d, h, dbg, borders, src, guard):
        """sewAnchorSeams, the reach of the guarded locks onto themselves halved until it makes no defect there (nor a
        face of 5+ sides); as it is when that reach is not what makes them"""
        if not guard:
            return sewAnchorSeams(d, h, dbg, borders, src)

        def state(faces, fs):
            left = set(fs)
            return (sum(n for l, n in _pinches(faces, fs)[1].items() if l in guard), sum(1 for l in guard if l not in left),
                    sum(1 for f in faces if len(f) > 4))

        def run(reach):
            s = list(src); bs = [(cid, list(path)) for cid, path in borders] if borders is not None else None; info = {}
            out = sewAnchorSeams(d, h, info, bs, s, guard, reach)
            return state(out.faces, s), out, bs, s, info
        fine = lambda st: all(a <= b for a, b in zip(st, goal))
        goal = state(d.faces, src); best = run(1)
        if not fine(best[0]):
            none = run(0); goal = [max(a, b) for a, b in zip(goal, none[0])]   # (what its fills make stays)
            if not fine(best[0]):
                best = next((r for r in map(run, (0.5, 0.25, 0.125, 0.0625)) if fine(r[0])), none)
        _st, out, bs, src[:], info = best
        dbg.update(info)
        if borders is not None:
            borders[:] = bs
        return out


# Every lock is welded within itself (its walls, its tip). Neighbouring locks are not stitched — they get matching
# loops instead. Exception ("Merge shared trunks"): where locks run along welded curves, their geometry coincides.
def buildGroupMesh(P, surfs, T, dbg=None, borders=None):
    # port of buildGroupMesh (hair-modeler.clean.html:13769); T must come from buildRowTables (computed once per
    # project, where the original recomputes it per call — same table)
    locks = []
    for walls in lockGroups(P, wallsOf(surfs)):
        CP = convOf(P, P.items.get(walls[0].a) or walls[0]); hL = levelH_of(P, CP)
        columns = {} if borders is not None else None
        g = lockGrid(P, walls, T, columns)
        if g and CP.get('tipMode') == 'gradual':
            g = taperTip(g)
        cap = capOf(P, walls[0]) if g else None                      # Cap modifier of the group: open ends closed
        if cap:
            g = capGrid(g, cap.p) or g
        sources = [(s, d) for s in walls if (d := surfaceData(P, s, T))] if not g else []
        locks.append((walls, hL, columns, g, sources))
    CP = convOf(P, surfs[0]) if surfs else settings_conv(P)
    # fork.42: the original's mesh, unless its welds broke a lock: then it is built again with those locks guarded, and
    # the better one is kept (_WeldGuard.score), unless walls that were there are gone from it (and not twice as many back)
    wg = _WeldGuard([([g] if g else [d for s, d in sources], hL * 0.04) for _w, hL, _c, g, sources in locks],
                    [[s for s, d in sources] for _w, _h, _c, _g, sources in locks], T, levelH_of(P, CP))
    dbg = dbg if dbg is not None else {}

    def build(guard):
        info = {k: v for k, v in dbg.items() if k == 'mergeOpts'}
        return *_weldLocks(P, locks, T, CP, info, borders is not None, wg, guard), info
    out, paths, src, info = build(set()); guard = set(); best = None
    for _try in range(3):
        bad = wg.faults(out, src)
        if bad <= guard:
            break
        score, gone = best or wg.score(out, src)
        guard = guard | bad; new = build(guard); best = wg.score(new[0], new[2])
        less = lambda a, b: math.fsum(size for k, size in a.items() if k not in b)
        lost, back = less(best[1], gone), less(gone, best[1])       # (by the faces' sizes, not their areas)
        if best[0][:2] >= score[:2] or lost * 2 > back or (back < 1 and any(b > a for a, b in zip(score[1:], best[0][1:]))):
            break                                                   # (no wall back: then no defect may grow for another to shrink)
        out, paths, src, info = new
    dbg.update(info)
    if borders is not None:
        borders.extend(paths)
    return out


def _weldLocks(P, locks, T, CP, dbg, wantBorders, wg, guard):
    # the welds of buildGroupMesh (fork.42: apart from the grids, to run again): (mesh, borders, the lock of each face)
    parts = []; grids = []; lockCurves = []; partBorders = []
    for li, (walls, hL, columns, g, sources) in enumerate(locks):
        info = WeldInfo() if wantBorders else None
        part = wg.weld(li, info) if li in guard else mergeWeld(*wg.locks[li], info)
        paths = []
        if info is not None:
            if g:
                start = g.capStart
                for cid, j in columns.items():
                    paths.append((cid, [(p, info.vmap[0].get((r + start) * g.M + j))
                                        for r, p in enumerate(T[cid].rows)]))
            else:
                for di, (s, d) in enumerate(sources):
                    width = max(1, to_int32(nullish(s.p.get('segs'), 0))) + 1
                    for cid, j in ((s.a, 0), (s.b, width - 1)):
                        paths.append((cid, [(p, info.vmap[di].get(r * width + j))
                                            for r, p in enumerate(T[cid].rows)]))
            partBorders.append(paths)
        if not g and any(s.p.get('jfade') is not None for s in walls):
            part = sewSeams(part, hL * 0.4, paths)                  # a lock with junction walls
        parts.append(part); grids.append(g)
        lockCurves.append(_lockCurves(P, walls))
    src = [li for li, part in enumerate(parts) for _f in part.faces]
    if wg.parts is None:
        wg.parts = parts
    if truthy(CP.get('mergeTrunks')) and len(parts) > 1:
        _br('buildGroupMesh.mergeTrunks')
        out = mergeTrunks(P, parts, grids, lockCurves, levelH_of(P, CP), dbg, CP.get('mergeDist'), partBorders, src, guard,
                          None if guard else wg.welded)
    else:
        out = concatMeshes(parts)
        offset = 0
        for paths, part in zip(partBorders, parts):
            _remapBorders(paths, lambda v: offset + v)
            offset += len(part.pos)
    borders = [path for paths in partBorders for path in paths] if wantBorders else None
    opts = dbg.get('mergeOpts', {})
    if opts.get('sew') is not False:                                # seams along shared anchors; slivers; seams again
        h = levelH_of(P, CP)
        out = wg.sew(out, h, dbg, borders, src, guard)
        for _pass in range(2):
            if opts.get('slivers') is False:
                break
            o2 = dropSliverFaces(out, h, src)
            if o2 is out:
                break
            out = wg.sew(o2, h, dbg, borders, src, guard)
    return out, borders, src


def _num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def _ek(a, b):
    # the original's edge key `Math.min(a, b) + '_' + Math.max(a, b)`: a tuple serves the same lookups
    return (a, b) if a < b else (b, a)


# Open edges of the mesh lying on other open edges (seams along anchors two locks share, each lock with loops of its
# own there) are sewn: a vertex close along the other edge is welded to it, else it is put into that edge.
def sewAnchorSeams(d, h, dbg=None, borders=None, src=None, guard=(), reach=1):
    # port of sewAnchorSeams (hair-modeler.clean.html:13669)
    # fork.42: src (the lock of each face) follows the faces; the locks in guard reach `reach` × as far onto themselves
    onTol = 0.06 * h; tolS = 0.4 * h
    ec = {}; get = ec.get
    for f in d.faces:
        a = f[0]
        for b in (*f[1:], a):
            kk = (a, b) if a < b else (b, a); ec[kk] = get(kk, 0) + 1; a = b   # (_ek)
    # every open edge: only the ones lying on another open edge get sewn (a lock's own open end lies on nothing)
    edges = [kk for kk, c in ec.items() if c == 1]
    if not edges:
        return d
    at_ = {}                                                        # fork.42: vertex -> the guarded locks whose open edges it is on
    if guard:
        for f, l in zip(d.faces, src):
            if l in guard:
                for k, a in enumerate(f):
                    if ec[_ek(a, f[k - 1])] == 1:
                        at_.setdefault(a, set()).add(l); at_.setdefault(f[k - 1], set()).add(l)
    within = lambda *vs: bool(at_) and bool(set.intersection(*(at_.get(v, set()) for v in vs)))
    # chains: open edges along curves joined end to end (a vertex with more than two such edges ends them)
    adj = {}
    for a, b in edges:
        adj.setdefault(a, []).append(b)
        adj.setdefault(b, []).append(a)
    usedE = set(); chains = []

    def walk(s0, nx):
        vs = [s0]; cur = nx; usedE.add(_ek(s0, nx))
        while True:
            vs.append(cur)
            lc = adj[cur]
            nb = [w for w in lc if _ek(cur, w) not in usedE]
            if len(lc) != 2 or not nb:
                break
            usedE.add(_ek(cur, nb[0])); cur = nb[0]
            if cur == s0:
                vs.append(s0); break
        return vs
    for v, l in adj.items():
        if len(l) != 2:
            for w in l:
                if _ek(v, w) not in usedE:
                    chains.append(walk(v, w))
    for v, l in adj.items():                                        # (closed loops)
        for w in l:
            if _ek(v, w) not in usedE:
                chains.append(walk(v, w))
    pos0 = d.pos
    C = []
    for vs in chains:
        C.append((vs, arcLengths([pos0[v] for v in vs])))

    # where vertex v lies on chain B: its position along B, or None (farther than onTol). On its own chain (the two
    # sides of a slit are one chain, joined at the slit's ends) the edges at v itself don't count
    # (speed: the distances of all of chain A's vertices to all of B's edges at once, on numpy arrays — the same
    # operations on doubles, in the same order —, then the test for the few near enough. Per chain, as arrays: its
    # points, its edges' starts, directions and squared lengths)
    arr = []
    for vs, _L in C:
        X = np.array([(q.x, q.y, q.z) for q in (pos0[v] for v in vs)], dtype=float).reshape(-1, 3)
        x, y, z = X.T; bx, by, bz = (X[1:] - X[:-1]).T
        arr.append((x[:, None], y[:, None], z[:, None], x[:-1], y[:-1], z[:-1], bx, by, bz, bx * bx + by * by + bz * bz))

    def onChain(j, i):
        """[(v, where it lies on chain j: (along it, its edge, how far))] of chain i's vertices that do"""
        Bv, BL = C[j]; Av = C[i][0]
        ax, ay, az, bx, by, bz, l2 = arr[j][3:]
        near = []; rows = max(1, 100000 // len(Bv))                 # (so many of A's vertices at a time: long chains stay small in memory)
        for a0 in range(0, len(Av), rows):
            px, py, pz = (q[a0:a0 + rows] for q in arr[i][:3])
            with np.errstate(all='ignore'):
                t = ((px - ax) * bx + (py - ay) * by + (pz - az) * bz) / np.where(l2 > 0, l2, 1.0)
                t = np.where(l2 > 0, np.maximum(np.minimum(t, 1.0), 0.0), 0.0)   # clamp(…, 0, 1)
                dx = ax + bx * t - px; dy = ay + by * t - py; dz = az + bz * t - pz
                dist = np.sqrt(dx * dx + dy * dy + dz * dz)
            A, E = np.nonzero(dist < onTol)                         # (vertex by vertex, each one's edges in order)
            near.extend(zip((A + a0).tolist(), E.tolist(), dist[A, E].tolist(), t[A, E].tolist()))
        out = []; last = -1; best = None
        for a, e, dd, tt in near:
            if a != last:
                if best is not None:
                    out.append((Av[last], best))
                last = a; best = None
            v = Av[a]
            if Bv[e] == v or Bv[e + 1] == v:
                continue
            if (best is None or dd < best[2]) and (dd < onTol * reach or not within(v, Bv[e], Bv[e + 1])):
                best = (BL[e] + tt * (BL[e + 1] - BL[e]), e, dd)
        if best is not None:
            out.append((Av[last], best))
        return out
    boxes = [Box3().setFromPoints([pos0[v] for v in vs]).expandByScalar(onTol) for vs, _L in C]
    par = {}

    def fd(x):
        while x in par and par[x] != x:
            x = par[x]
        return x
    split = {}                                                      # edge key -> [(v, t (0..1 along the edge from its smaller id))]
    nC = len(C)
    for i in range(nC):
        for j in range(nC):
            if not boxes[i].intersectsBox(boxes[j]):
                continue
            B = C[j]; self_ = i == j
            Bv, BL = B
            # A's vertices lying on B, in B's terms
            hits = onChain(j, i)
            if len(hits) < (1 if self_ else 2):
                continue
            nB = len(Bv); closed = Bv[0] == Bv[nB - 1]
            for xv, on in hits:
                if fd(xv) == fd(Bv[on[1]]) or fd(xv) == fd(Bv[on[1] + 1]):
                    continue
                # a B vertex close along B (on its own chain: not v nor its neighbours there): weld; else into B's edge i
                kv = index_of(Bv, xv) if self_ else -1
                near = None; nd = 0
                for k in range(nB):
                    if self_ and (Bv[k] == xv or abs(k - kv) <= 1 or (closed and abs(k - kv) >= nB - 2)):
                        continue
                    dk = abs(BL[k] - on[0])
                    if dk < tolS and (near is None or dk < nd) and (dk < tolS * reach or not within(xv, Bv[k])):
                        near = k; nd = dk
                if near is not None and i <= j:
                    a_ = fd(xv); b_ = fd(Bv[near])
                    if a_ != b_:
                        par[a_] = b_
                    continue
                if near is not None:
                    continue                                        # (the pair is welded from the other side)
                e0 = Bv[on[1]]; e1 = Bv[on[1] + 1]; kk = _ek(e0, e1); ln = BL[on[1] + 1] - BL[on[1]]
                t = (on[0] - BL[on[1]]) / ln if ln > 0 else 0.5
                tt = t if e0 < e1 else 1 - t
                if tt <= 1e-6 or tt >= 1 - 1e-6:
                    continue
                split.setdefault(kk, []).append((xv, tt))
    if dbg is not None:
        dbg['sew'] = {'edges': len(edges), 'chains': [len(vs) for vs, _L in C], 'welds': len(par), 'splits': len(split)}
    pos = [q.clone() for q in pos0]
    groups = {}
    for v in par:
        r = fd(v)
        if r not in groups:
            groups[r] = [r]
        if v != r:
            groups[r].append(v)
    for r, l in groups.items():
        acc = V3()
        for v in l:
            acc.add(pos0[v])
        pos[r] = acc.divideScalar(len(l))
    faces = []
    cut = {v for kk in split for v in kk}                           # (the ends of the edges that get vertices)
    for f in d.faces:
        if cut.isdisjoint(f):
            faces.append(f); continue
        out = []; n = len(f)
        for k in range(n):
            a = f[k]; b = f[(k + 1) % n]; out.append(a)
            ins = split.get(_ek(a, b))
            if not ins:
                continue
            for q in sorted(ins, key=lambda q: q[1], reverse=not (a < b)):
                out.append(q[0])
        faces.append(out)
    seen = set(); kept = []; ksrc = []
    for fi, f in enumerate(faces):
        if par.keys().isdisjoint(f):
            g0 = f                                                  # (fd of a vertex not in par: itself)
        else:
            g0 = [fd(x) for x in f]
        n = len(g0)
        g = [x for k, x in enumerate(g0) if x != g0[k - 1]]
        if len(g) < 3 or len(set(g)) != len(g):
            continue
        key = tuple(sorted(g))
        if key in seen:
            continue
        seen.add(key); kept.append(g)
        if src is not None:
            ksrc.append(src[fi])
    faces = kept
    sv = set()
    for vs, _L in C:
        for v in vs:
            sv.add(fd(v))
    faces.extend(closeSmallHoles(faces, lambda i: i in sv, 6))
    mp = {}; outp = []
    nf = []
    for f in faces:
        g = []
        for i in f:
            j = mp.get(i)
            if j is None:
                j = len(outp); mp[i] = j; outp.append(pos[i])
            g.append(j)
        nf.append(g)
    if src is not None:
        src[:] = ksrc + [-1] * (len(nf) - len(ksrc))
    _remapBorders(borders, lambda i: mp.get(fd(i)), split)
    return M.MeshData(pos=outp, faces=nf)


# A small face on an edge of three or more faces lying on top of one of them (nearly parallel, its centre close to that
# face's plane) is a sliver of a seam: dropped.
def dropSliverFaces(d, h, src=None):
    # port of dropSliverFaces (hair-modeler.clean.html:13743)
    ef = {}
    for i, f in enumerate(d.faces):
        n = len(f)
        for k, a in enumerate(f):
            ef.setdefault(_ek(a, f[(k + 1) % n]), []).append(i)
    N = [faceNormal(d.pos, f) for f in d.faces]; C = [faceCenter(d.pos, f) for f in d.faces]

    # f lies on face g of one of its 3+-face edges: nearly parallel, its centre close to g's plane
    def onTop(i, g):
        a = N[i].clone().normalize(); b = N[g].clone().normalize()
        return abs(a.dot(b)) > 0.85 and abs(C[i].clone().sub(d.pos[d.faces[g][0]]).dot(b)) < 0.15 * h
    drop = set()
    big = 0.6 * h * h; tiny = 0.05 * h * h; mid = 0.15 * h * h
    for i, f in enumerate(d.faces):
        A = N[i].length() / 2; n = len(f)
        es = [ef[_ek(a, f[(k + 1) % n])] for k, a in enumerate(f)]
        if A >= big or not any(len(l) > 2 for l in es):
            continue
        open_ = any(len(l) == 1 for l in es)
        if A < tiny:                                                # (next to nothing: its normal means nothing)
            drop.add(i); continue
        if A >= mid and not open_:                                  # (a bigger face only when it hangs: an open edge too)
            continue
        if any(len(l) > 2 and any(g != i and g not in drop and onTop(i, g) for g in l) for l in es):
            drop.add(i)
    if drop and src is not None:                                    # fork.42: the lock of each face
        src[:] = [l for i, l in enumerate(src) if i not in drop]
    return M.MeshData(pos=d.pos, faces=[f for i, f in enumerate(d.faces) if i not in drop]) if drop else d


def mergeUnits(P, surfs, rootId):
    # port of mergeUnits (hair-modeler.clean.html:9312): `container` labelled groups are converted each on its own
    units = {}
    for s in surfs:
        chain = []; p = P.parentOf(s)
        while p:
            chain.insert(0, p)
            if p.id == rootId:
                break
            p = P.parentOf(p)
        key = 'all'
        for i, g in enumerate(chain):
            if g.labels and g.labels.get('container'):
                key = chain[i + 1].id if i + 1 < len(chain) else str(g.id) + ':own'
        # (exclZone is always null since 10.10)
        units.setdefault(key, []).append(s)
    return list(units.values())


def symOf(P, it):
    # port of symOf (hair-modeler.clean.html:9153): nearest group (itself or an ancestor) with symmetry on
    p = it if it.type == 'group' else P.parentOf(it)
    while p:
        if getattr(p, 'sym', None) and p.sym.get('on'):
            return p.sym
        p = P.parentOf(p)
    return None


def mirrorPt(P, p, axis):
    # port of mirrorPt (9157)
    q = p.clone(); setattr(q, axis, 2 * getattr(P.S.center, axis) - getattr(q, axis)); return q


def planeEps(P):
    """the distance within which a point lies in the mirror plane: applySymmetry's (cpA, 14092: an anchor that close is
    shared by both halves)"""
    return P.S.scale * 1e-4


def curveOnPlane(P, c, axis):
    """ours (lot 1.4c): a curve lying in the mirror plane — anchors, every one within planeEps of S.center[axis], and no
    handle override with a component on the axis (one bends the curve out of the plane: its mirror is another arc).
    Apply Symmetry does not copy it (the mirrored side's walls and modifiers use it), the live mirror does not draw its
    copy on top of it"""
    if c is None or not c.anchors:
        return False
    c0 = getattr(P.S.center, axis); eps = planeEps(P)
    if any(abs(getattr(a.pos, axis) - c0) >= eps for a in c.anchors):
        return False
    return all(abs(getattr(v, axis)) < eps for o in c.ovr.values() for v in (o.in_, o.out) if v is not None)


def wallOnPlane(P, s, axis):
    """ours (lot 1.4c): a wall whose two curves lie in the mirror plane (curveOnPlane): not copied by Apply Symmetry,
    not mirrored in the live preview"""
    return curveOnPlane(P, P.items.get(s.a), axis) and curveOnPlane(P, P.items.get(s.b), axis)


def seamWeldDefault(P):
    """fork.12: the Weld Seam distance when the group sets none: a tenth of the project loop step (smaller than the auto
    Merge Distance's quarter: a vertex this close to the plane is moved onto it), never under planeEps"""
    return js_max(0.1 * defaultStep(P), planeEps(P))


def seamWeldDist(P, sym):
    """fork.12 (the owner's request): the distance within which a vertex near the mirror plane is welded to its own mirror
    image, the two halves joined on the plane without Apply Symmetry; None when the group's Weld Seam is off. `weld`
    missing = on (a project of before fork.12 too); `weldDist` missing or 0 = seamWeldDefault"""
    if not sym or sym.get('weld') is False:
        return None
    d = sym.get('weldDist')
    return js_max(float(d), planeEps(P)) if _num(d) and d > 0 else seamWeldDefault(P)


def seamNear(P, pos, axis, dist):
    """fork.12, pure: for each point, whether it is within `dist` of the mirror plane (axis = S.center[axis])"""
    c0 = getattr(P.S.center, axis)
    return [abs(getattr(p, axis) - c0) < dist for p in pos]


def onPlane(P, p, axis):
    """fork.12: the point moved onto the mirror plane (a clone)"""
    q = p.clone(); setattr(q, axis, getattr(P.S.center, axis)); return q


def mirrorData(P, data, axis, weld=None):
    # port of mirrorData (hair-modeler.clean.html:9184): the mirrored half as a separate piece. Ours (lot 1.4c): a face
    # whose every vertex lies in the plane (a flat wall between two curves in it) is not mirrored onto itself, and the
    # mirrored half keeps only the vertices its faces use; with no such face, the original's half.
    # fork.12 `weld` (seamWeldDist): each vertex within it of the plane goes onto the plane and is shared by both halves
    # (welded to its own mirror image only, never to another vertex); a face all of whose vertices are welded is not
    # mirrored (it would lie on the original's)
    if weld is not None:
        near = seamNear(P, data.pos, axis, weld)
        if any(near):
            n = len(data.pos)
            pos = [onPlane(P, p, axis) if near[i] else p for i, p in enumerate(data.pos)]
            keep = [f for f in data.faces if not all(near[i] for i in f)]
            # An interior edge on the seam already supports two faces. Keep its
            # mirror separate (at the same snapped coordinates) instead of adding
            # a third or fourth face, e.g. a closed twin wall touching the plane.
            seen = set()
            blocked = set()
            for f in data.faces:
                for k, a in enumerate(f):
                    b = f[k - 1]
                    if near[a] and near[b]:
                        key = _ek(a, b)
                        if key in seen:
                            blocked.update(key)
                        seen.add(key)
            used = sorted({i for f in keep for i in f if not near[i] or i in blocked})
            at = {i: n + k for k, i in enumerate(used)}
            return M.MeshData(pos=[*pos, *(mirrorPt(P, pos[i], axis) for i in used)],
                              faces=[*data.faces, *([at.get(i, i) for i in f][::-1] for f in keep)], mirrored=used)
    n = len(data.pos)
    c0 = getattr(P.S.center, axis); eps = planeEps(P)
    on = [abs(getattr(p, axis) - c0) < eps for p in data.pos]
    keep = [f for f in data.faces if not all(on[i] for i in f)]
    if len(keep) == len(data.faces):
        return M.MeshData(pos=[*data.pos, *(mirrorPt(P, p, axis) for p in data.pos)], faces=[*data.faces, *([i + n for i in f][::-1] for f in data.faces)], mirrored=range(n))
    used = sorted({i for f in keep for i in f}); at = {i: n + k for k, i in enumerate(used)}
    return M.MeshData(pos=[*data.pos, *(mirrorPt(P, data.pos[i], axis) for i in used)], faces=[*data.faces, *([at[i] for i in f][::-1] for f in keep)], mirrored=used)


def patchJoinEps(P):
    """fork.16: join tolerance for patch boundary vertices onto the converted mesh (1e-4 * defaultStep).
    The vertices of walls and patches on a shared curve both lie on that curve's samples, so a coincident
    point differs only by float noise; 1e-4 of the loop step is far below the smallest spacing between two
    distinct vertices of a converted mesh (about one step) and far above float noise, and it scales with
    the project like the step does."""
    return 1e-4 * defaultStep(P)


def _finite(p):
    return math.isfinite(p.x) and math.isfinite(p.y) and math.isfinite(p.z)


class PatchJoiner:
    """fork.16: incremental patch joiner over one base MeshData. Builds the spatial hash and directed-edge index
    once over the base mesh, then joins each patch in turn without re-cloning or rehashing earlier vertices."""

    def __init__(self, base, eps, seam=None):
        self.seam = seam
        self.base_count = len(base.pos)
        self.eps = eps
        self.pos = [p.clone() for p in base.pos]
        self.faces = [list(f) for f in base.faces]
        self.grid = {}
        self.edges = {}
        for bi, p in enumerate(self.pos):
            k = self._cell_key(p)
            if k is not None:
                self.grid.setdefault(k, []).append(bi)
        self._add_edges(self.faces)

    def _cell_key(self, p):
        if not _finite(p) or not (self.eps > 0 and math.isfinite(self.eps)):
            return None
        cx = _cell(p.x, self.eps); cy = _cell(p.y, self.eps); cz = _cell(p.z, self.eps)
        if not (isinstance(cx, int) and isinstance(cy, int) and isinstance(cz, int)):
            return None
        return (cx, cy, cz)

    def _add_edges(self, faces):
        for f in faces:
            n = len(f)
            for k in range(n):
                e = (f[k], f[(k + 1) % n])
                self.edges[e] = self.edges.get(e, 0) + 1

    def _open(self, a, b):
        return (self.edges.get((a, b), 0) + self.edges.get((b, a), 0) == 1 and
                not (self.seam and self.seam(self.pos[a]) and self.seam(self.pos[b])))

    def _border(self, P, sd, path):
        """Select the source run, then read only its surviving, consecutive mesh edges."""
        from . import patches as PT
        return PT.borderRun(P, sd, path, self.pos, self._open)

    def _split(self, cuts):
        for f in self.faces:
            out = []
            for k, a in enumerate(f):
                b = f[(k + 1) % len(f)]
                out.append(a)
                ins = cuts.get(_ek(a, b))
                if ins:
                    del self.edges[a, b]
                    prev = a
                    for t, v in sorted(ins, reverse=a > b):
                        self.edges[prev, v] = 1
                        out.append(v)
                        prev = v
                    self.edges[prev, b] = 1
            f[:] = out

    def _cornerCuts(self, pt, chains, sp):
        """When a run ends inside an edge, insert the adjacent wall's existing
        corner there. Plan only: patchData may still reject a side or the grid."""
        plans = {}
        for i in range(len(pt.sides)):
            j = (i + 1) % len(pt.sides)
            if i not in sp or j not in sp or pt.sides[i]['a1'] != pt.sides[j]['a0']:
                continue
            end = chains[i][0][-1]
            start = chains[j][0][0]
            left_cut = sp[i][-1].distanceToSquared(self.pos[end]) > 0
            right_cut = sp[j][0].distanceToSquared(self.pos[start]) > 0
            if left_cut == right_cut:
                # Separate existing indices cannot both be pinned to one
                # corner without rewelding the walls. Prefer the first side.
                if not left_cut and end != start:
                    del sp[j]
                elif left_cut and (_ek(*chains[i][0][-2:]) != _ek(*chains[j][0][:2])
                                   or sp[i][-1].distanceTo(sp[j][0]) > self.eps):
                    del sp[j]
                continue
            side, k, v = (i, -1, start) if left_cut else (j, 0, end)
            ids = chains[side][0]
            a, b = ids[-2:] if k == -1 else ids[:2]
            edge = _ek(a, b)
            # An existing edge or repeated face vertex would create a
            # non-manifold or degenerate face. Keep the uncut wall matched.
            if (v in ids or any((u, v) in self.edges or (v, u) in self.edges for u in edge)
                    or any(v in f and a in f and b in f for f in self.faces)
                    or (self.seam and self.seam(self.pos[v]) and any(self.seam(self.pos[u]) for u in edge))):
                del sp[side]
                continue
            t = nearestF([self.pos[u] for u in edge], sp[side][k])
            if not 0 < t < 1:
                del sp[side]
                continue
            plans[side, k] = (edge, t, v)
            sp[side][k] = self.pos[v]
        return plans

    def patch(self, P, pt, borders):
        """Bind accepted sides by mesh index. Unmatched sides may only weld to
        their own open wall columns or to a previously added patch."""
        from . import patches as PT
        chains = {}
        allowed = {}
        for si, sd in enumerate(pt.sides):
            for path in borders.get(sd['c'], ()):
                found = self._border(P, sd, path)
                if found:
                    chains[si] = found
                    break
        sp = {i: list(pts) for i, (_, pts) in chains.items()} if pt.match else {}
        plans = self._cornerCuts(pt, chains, sp)
        d = PT.patchData(P, pt, sp)
        if d is None and sp:
            # A corner displaced by sewing can make a matched grid fold.
            # Try dropping just one match before returning to stored counts.
            for skip in sp:
                d = PT.patchData(P, pt, {i: pts for i, pts in sp.items() if i != skip})
                if d is not None:
                    break
            if d is None:
                d = PT.patchData(P, pt)
        if d is None or not d.faces:
            return None, None
        pins = {}
        cuts = {}
        for (si, k), (edge, t, v) in plans.items():
            if si in d.matched:
                corner = d.bmap[si, 0] if k == 0 else d.bmap[(si + 1) % len(pt.sides), 0]
                pins[corner] = v
                cuts.setdefault(edge, []).append((t, v))
        # Keep the curve-specific lookup bounded even for an over-limit column
        # (it cannot drive patch counts, but coincident points may still join).
        lookup = {i: set(ids) for i, (ids, _) in chains.items()}
        coords = {i: [self.pos[v] for v in chains[i][0]] for i in d.matched}
        for (si, k), vi in sorted(d.bmap.items()):
            choices = allowed.setdefault(vi, [])
            if si not in chains:
                continue
            ids, _ = chains[si]
            choices.append(lookup[si])
            if si not in d.matched or vi in pins:
                continue
            p = d.pos[vi]
            f = nearestF(coords[si], p)
            j = min(int(f), len(ids) - 2)
            a, b = ids[j:j + 2]
            if p.distanceTo(self.pos[a]) == 0:
                pins[vi] = a
            elif p.distanceTo(self.pos[b]) == 0:
                pins[vi] = b
            else:
                v = pins[vi] = len(self.pos)
                self.pos.append(p.clone())
                cuts.setdefault(_ek(a, b), []).append((f - j if a < b else 1 - (f - j), v))
        if cuts:
            self._split(cuts)
            # A later patch may use the rest of a partially consumed edge.
            split = {key: [(v, t) for t, v in ins] for key, ins in cuts.items()}
            for cid in {sd['c'] for sd in pt.sides}:
                _remapBorders([(cid, path) for path in borders.get(cid, ())], lambda v: v, split)
        return d, self.add(d, flip=bool(pt.flip), pins=pins, allowed=allowed)

    def add(self, d, flip=False, pins=None, allowed=None):
        """Join one patch MeshData `d` onto the mesh built so far. Only boundary vertices (`d.bmap.values()`)
        join to the nearest existing finite vertex within `eps`; non-finite vertices never join. Winding follows
        the joined neighbours' directed edges, with the user's `flip` applied on top. Returns stats
        {'joined', 'open', 'dropped', 'sides', 'reoriented'}."""
        bmap = getattr(d, 'bmap', None) or {}
        bverts = set(bmap.values())
        n_existing = len(self.pos)
        vmap = {}
        joined = 0
        open_ = 0
        joined_vs = set()
        added = []
        for vi, p in enumerate(d.pos):
            if vi in bverts:
                best = pins.get(vi, -1) if pins else -1
                best_d = self.eps
                key = self._cell_key(p) if self.grid and best < 0 else None
                if key is not None:
                    cx, cy, cz = key
                    for dx in (-1, 0, 1):
                        for dy in (-1, 0, 1):
                            for dz in (-1, 0, 1):
                                for bi in self.grid.get((cx + dx, cy + dy, cz + dz), ()):
                                    if allowed is not None and bi < self.base_count and not any(bi in ids for ids in allowed[vi]):
                                        continue
                                    dist = p.distanceTo(self.pos[bi])
                                    if dist <= best_d and (best < 0 or dist < best_d):
                                        best = bi
                                        best_d = dist
                if best >= 0:
                    vmap[vi] = best
                    joined += 1
                    joined_vs.add(vi)
                    continue
                open_ += 1
            idx = len(self.pos)
            vmap[vi] = idx
            self.pos.append(p.clone())
            added.append(idx)
        # A positional match alone does not make a join safe. Count the
        # patch's own incidences too (a one-row strip has internal edges
        # between boundary vertices). Detach both ends of conflicting edges.
        incidence = {}
        for f in d.faces:
            for k, u in enumerate(f):
                v = f[k - 1]
                if u in joined_vs and v in joined_vs:
                    incidence.setdefault(_ek(vmap[u], vmap[v]), []).append((u, v))
        detach = set()
        for (a, b), pairs in incidence.items():
            if ((a, b) in self.edges or (b, a) in self.edges) and (len(pairs) > 1 or not self._open(a, b)):
                for pair in pairs:
                    detach.update(pair)
        for vi in sorted(detach):
            joined_vs.remove(vi)
            joined -= 1
            open_ += 1
            vmap[vi] = len(self.pos)
            added.append(len(self.pos))
            self.pos.append(d.pos[vi].clone())
        for idx in added:
            k = self._cell_key(self.pos[idx])
            if k is not None:
                self.grid.setdefault(k, []).append(idx)
        new_faces = []
        dropped = 0
        for f in d.faces:
            g = [vmap[i] for i in (reversed(f) if flip else f)]
            if len(set(g)) != len(g):
                dropped += 1
                continue
            new_faces.append(g)
        flip_votes = 0
        keep_votes = 0
        if self.edges and joined > 1:
            for g in new_faces:
                n = len(g)
                for k in range(n):
                    u = g[k]; v = g[(k + 1) % n]
                    if u < n_existing and v < n_existing:
                        if (u, v) in self.edges:
                            flip_votes += 1
                        if (v, u) in self.edges:
                            keep_votes += 1
        reoriented = flip_votes > keep_votes
        if reoriented != bool(flip):
            for g in new_faces:
                g.reverse()
        self.faces.extend(new_faces)
        self._add_edges(new_faces)
        side_counts = {}
        for (si, _k), vi in bmap.items():
            jc, tc = side_counts.get(si, (0, 0))
            side_counts[si] = (jc + (1 if vi in joined_vs else 0), tc + 1)
        return {
            'joined': joined,
            'open': open_,
            'dropped': dropped,
            'sides': {si: side_counts[si] for si in sorted(side_counts)},
            'reoriented': reoriented,
        }

    def data(self):
        return M.MeshData(pos=list(self.pos), faces=list(self.faces))


def joinPatch(base, d, eps):
    """fork.16: join patch MeshData `d` into `base`, welding only boundary vertices of `d` (d.bmap.values())
    to the nearest vertex of `base` within Euclidean distance `eps` via a spatial hash. Does not modify inputs.
    Sets `.joined`, `.open`, `.dropped` and `.sides` ({side index: (joined, total)}) on the returned MeshData."""
    j = PatchJoiner(base, eps)
    st = j.add(d)
    out = j.data()
    out.joined = st['joined']
    out.open = st['open']
    out.dropped = st['dropped']
    out.sides = st['sides']
    out.reoriented = st['reoriented']
    return out


def buildConvMesh(P, mesh, T, dbg=None, crown_data=None):
    # port of buildConvMesh (hair-modeler.clean.html:9323); crown_data(P, k) -> MeshData | None (crown.py, subphase e)
    surfs = [s for s in (P.items.get(i) for i in mesh.srcSurfs) if s]
    units = mergeUnits(P, surfs, mesh.parent)
    pts = [pt for pt in (P.items.get(i) for i in (mesh.srcPatches or ())) if pt is not None and pt.type == 'patch']
    g = P.items.get(mesh.parent); sym = symOf(P, g) if g else None
    borders = {}
    pieces = []
    offset = 0
    if len(units) > 1:
        _br('buildConvMesh.units')
    for u in units:
        paths = [] if pts else None
        piece = buildGroupMesh(P, u, T, dbg, paths)
        _remapBorders(paths, lambda v: offset + v)
        for cid, path in paths or ():
            borders.setdefault(cid, []).append(path)
        pieces.append(piece)
        offset += len(piece.pos)
    mesh.data = pieces[0] if len(pieces) == 1 else concatMeshes(pieces)
    crs = [k for k in (P.items.get(i) for i in (mesh.srcCrowns or [])) if k]
    if crs:
        if crown_data is None:
            raise NotImplementedError('crownData is ported in subphase (e)')
        pieces = [d for d in (crown_data(P, k) for k in crs) if d]   # crowns: their own piece each
        if pieces:
            mesh.data = concatMeshes([mesh.data, *pieces])
    if pts:
        dist = seamWeldDist(P, sym)
        seam = None
        if dist is not None:
            axis = sym['axis']
            plane = getattr(P.S.center, axis)
            seam = lambda p: abs(getattr(p, axis) - plane) < dist
        joiner = PatchJoiner(mesh.data, patchJoinEps(P), seam)
        matched = {}; counts = {}; notes = {}
        J = 0; O = 0; sides = {}
        for pt in pts:
            d, st = joiner.patch(P, pt, borders)
            if st is None:
                continue
            J += st['joined']; O += st['open']
            sides[pt.id] = {si: [jc, tc] for si, (jc, tc) in st['sides'].items()}
            if dbg is not None:
                matched[pt.id] = list(d.matched); counts[pt.id] = list(d.counts); notes[pt.id] = list(d.notes)
        mesh.data = joiner.data()
        if dbg is not None:
            dbg['patchJoin'] = {'joined': J, 'open': O, 'sides': sides, 'matched': matched, 'counts': counts, 'notes': notes}
    mesh.symBaked = bool(sym)
    if sym:
        mesh.data = mirrorData(P, mesh.data, sym['axis'], seamWeldDist(P, sym))   # the original: a separate piece, no auto stitching; fork.12: Weld Seam joins them on the plane
    return mesh


def fillConvs(P, mesh):
    """ours (3.7): what buildConvMesh (14231) does to the model besides the mesh — convOf (1596) on the first wall of
    every lock of every merge unit and on the unit's first wall, as buildGroupMesh does: groupConv fills the conv of
    those groups (and may bump gen). For a mesh whose data is reused instead of built (conversion.startConversion), so
    the project comes out as the original's."""
    if mesh.srcStrands:                                             # fork.43
        from .strandmesh import fillStrandConvs
        fillStrandConvs(P, mesh)
    surfs = [s for s in (P.items.get(i) for i in mesh.srcSurfs) if s]
    if not surfs:
        return
    units = mergeUnits(P, surfs, mesh.parent)
    for u in (units if len(units) > 1 else [surfs]):
        for walls in lockGroups(P, wallsOf(u)):
            convOf(P, P.items.get(walls[0].a) or walls[0])
        convOf(P, u[0])


def convPatches(P, gid, checked):
    """fork.16: valid patches collected under group `gid` (not descending into ticked sub-groups);
    broken patches (not validPatch) make no mesh."""
    from . import patches as PT
    return [pt for pt in collect(P, gid, checked, ['patch']) if PT.validPatch(P, pt)]


def convParts(P, gid, checked, srcs):
    """fork.43: what the mesh of group `gid` is made from — (walls, crowns, valid patches, strands) — or None when there
    is nothing: the one collect of Convert, its plan and the menus. `srcs`: strandmesh.sources(P)"""
    from .strandmesh import under
    parts = (collect(P, gid, checked, ['surface']), collect(P, gid, checked, ['crown']), convPatches(P, gid, checked),
             under(P, gid, checked, srcs) if srcs else [])
    return parts if any(parts) else None


NO_WALLS = 'The ticked groups contain no walls or strands'         # (10023; fork.43: strands convert too)


def conversionPlan(P, gids=None):
    """ours (U7 A, docs/fase-3-ux-revisao.md): the meshes Convert makes, without building any — the loop of
    startConversion (14243) on ids alone: [(group, walls, crowns)] for each ticked group whose collect (13214) finds a
    wall, crown, valid patch (fork.16) or strand (fork.43), in the order convert_groups makes them (tests: the same names)"""
    from . import strandmesh as SM
    gids = [i for i in (gids if gids is not None else P.settings.convChecked) if i in P.items]
    checked = set(gids)
    srcs = SM.sources(P)
    out = []
    for gid in gids:
        parts = convParts(P, gid, checked, srcs)                    # fork.43
        if parts is not None:
            out.append((P.items[gid], len(parts[0]), len(parts[1])))
    return out


def meshPieces(P, g):
    """ours (U7 A): how the walls of g's mesh come out, with the current ticks — (pieces, carried): the units
    mergeUnits (14220) makes of what collect (13214) finds (1: one piece; more: a Container on the way), and whether
    some of those walls (fork.43: or strands) lie in a sub-group (they came with g). Ids only, nothing built."""
    checked = {i for i in P.settings.convChecked if i in P.items}
    from .effects import _curves, _units
    from .strandmesh import under
    surfs = collect(P, g.id, checked, ['surface']) + _curves(P, under(P, g.id, checked))   # fork.43: a strand's walls come where its curve is
    if not surfs:
        return 0, False
    return len(_units(P, surfs, g.id)), any(P.parentOf(s) is not g for s in surfs)


def convert_groups(P, T, gids=None, dbg_per_mesh=None, crown_data=None, register=False, strands=None):
    """port of startConversion (hair-modeler.clean.html:9335), minus UI: one mesh per ticked group (default: the
    project's convChecked), groups whose own content has no surface, crown or patch skipped (fork.43: strands count too). Returns the MeshItems; with
    register=True they are added to the project like addItem does (pending until confirmed)."""
    gids = [i for i in (gids if gids is not None else P.settings.convChecked) if i in P.items]
    checked = set(gids)
    for c in P.curves():
        if c.dirty:
            rebuildCurve(P, c)
    from . import strandmesh as SM
    srcs = SM.sources(P)
    if srcs and strands is None:
        strands = SM.StrandBuilder()
    meshes = []
    plan = [(gid, *parts) for gid in gids if (parts := convParts(P, gid, checked, srcs)) is not None]   # fork.43
    ids = {s.id for *_p, sts in plan for s in sts}
    for gid, surfs, crs, pts, sts in plan:
        mesh = M.MeshItem(id=P.uid, type='mesh', name=P.items[gid].name + ' mesh', parent=gid, pending=True,
                          srcSurfs=[s.id for s in surfs], srcCrowns=[k.id for k in crs], srcPatches=[p.id for p in pts],   # fork.16
                          srcStrands=[s.id for s in sts])           # fork.43
        P.uid += 1
        dbg = {'mergeOpts': {}, 'mergeWhy': {}}
        if SM.through(P, mesh, ids):
            SM.buildStrandMesh(P, mesh, strands, crown_data, dbg, ids)
        else:
            buildConvMesh(P, mesh, T, dbg, crown_data)
        if dbg_per_mesh is not None:
            dbg_per_mesh[mesh.id] = dbg
        if register:
            P.items[mesh.id] = mesh; P.childrenOf(mesh.parent).append(mesh.id)
        meshes.append(mesh)
    return meshes
