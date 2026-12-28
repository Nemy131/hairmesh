# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Riel
# Ported from Stylized HairMesh Creator 1.0.3 by catarackta (https://catarackta.netlify.app/), used with the author's permission.
"""Walls: one flat (optionally bulged) surface between two curves of a lock, from the lock's row table
(hair-modeler.clean.html:2718-2830, 2861-2865, 8890)."""
import math
from math import sin as _sin

from . import model as M
from .crown import connT
from .geom import ease, pointOnCurve, segPos   # noqa: F401 (segPos re-exported: it lives in geom to avoid an import cycle with crown.py)
from .js import at, clamp, includes, js_max, js_or, js_sign, nullish, to_int32, truthy
from .trace import br as _br, dec as _dec
from .vec3 import V3, Vec3


def wallCrownRoot(P, sf, crowns=None):
    # port of wallCrownRoot (hair-modeler.clean.html:2718): is this wall rooted on a crown's lower connector?
    # (`crowns`: P.crowns() when the caller already has it — a loop over every wall, lot 3.7-estab)
    ca = P.items.get(sf.a); cb = P.items.get(sf.b)
    if not ca or not cb or ca.type != 'curve' or cb.type != 'curve':
        return None
    for k in (P.crowns() if crowns is None else crowns):
        # (exclZone is always null since 10.10: no "Exclude influence" border check)
        low = P.items.get(k.low)
        if not low or not low.arc or len(low.samples) < 2:
            continue

        def end(c):
            for a in (at(c.anchors, 0), at(c.anchors, len(c.anchors) - 1)):
                if a and ((a.att and a.att.c == low.id) or includes(low.anchors, a)):
                    return a
            return None
        ea = end(ca); eb = end(cb)
        if ea and eb and ea is not eb:
            return {'low': low, 'ea': ea, 'eb': eb, 'ua': connT(low, ea), 'ub': connT(low, eb)}
    return None


# One flat wall (optionally slightly bulged) between two curves
def surfaceData(P, sf, T):
    # port of surfaceData (hair-modeler.clean.html:2740)
    S = P.S
    TA = T.get(sf.a); TB = T.get(sf.b)
    if not TA or not TB:
        return None
    A = TA.rows; B = TB.rows; R = len(A); comp = TA.comp
    segs = js_max(1, to_int32(nullish(sf.p.get('segs'), 0))); Mw = segs + 1
    pos = []; nr = []; wd = []; prev = None
    for k in range(R):
        # w = B[k] - A[k], n = t × w with t = A[k1] + B[k1] - A[k0] - B[k0]
        a = A[k]; b = B[k]; wx = b.x - a.x; wy = b.y - a.y; wz = b.z - a.z; wd.append(math.sqrt(wx * wx + wy * wy + wz * wz))
        k0 = k - 1 if k else 0; k1 = k + 1 if k < R - 1 else k
        a = A[k1]; b = B[k1]; c = A[k0]; d = B[k0]
        tx = a.x + b.x - c.x - d.x; ty = a.y + b.y - c.y - d.y; tz = a.z + b.z - c.z - d.z
        n = Vec3(ty * wz - tz * wy, tz * wx - tx * wz, tx * wy - ty * wx)
        if _dec('surfaceData.nLengthSq', n.lengthSq(), 1e-16) < 1e-16:
            _br('surfaceData.degenerateNormal')
            n = prev.clone() if prev else V3(0, 0, 1)
        n.normalize(); prev = n; nr.append(n)
    # Decide "outward" once, on the widest row, then keep the side continuous along the wall.
    # (Per-row tests flip near the tip where the width collapses and fold the mesh.)
    kr = 0
    for k, w in enumerate(wd):
        if w > wd[kr]:
            kr = k
    midR = A[kr].clone().add(B[kr]).multiplyScalar(0.5)
    out = midR.clone().sub(comp.cent[kr])
    if comp.n <= 2 or _dec('surfaceData.outLengthSq', out.lengthSq(), 1e-8 * S.scale * S.scale) < 1e-8 * S.scale * S.scale:
        _br('surfaceData.outFromCenter')
        out = midR.clone().sub(S.center)
    if _dec('surfaceData.outSide', nr[kr].dot(out), 0) < 0:
        nr[kr].negate()
    for k in range(kr + 1, R):
        if _dec('surfaceData.flipNext', nr[k].dot(nr[k - 1]), 0) < 0:
            nr[k].negate()
    for k in range(kr - 1, -1, -1):
        if _dec('surfaceData.flipPrev', nr[k].dot(nr[k + 1]), 0) < 0:
            nr[k].negate()
    if truthy(sf.p.get('flip')):
        for n in nr:
            n.negate()
    # A wall rooted on a crown's lower connector: its bulge fades out towards the root, and the root row lies ON the
    # connector at the crown's loop positions (no gap between the lock and the crown), blending back to the plain wall
    cr = wallCrownRoot(P, sf)
    fade = lambda k: 1; delta = None
    if cr:
        _br('surfaceData.crownRoot')
        # Bulge fade (p.bfade, share of the lock length, 0.2 by default): over how long the bulge grows from the root
        kRoot = 0 if A[0].distanceTo(cr['ea'].pos) <= A[R - 1].distanceTo(cr['ea'].pos) else R - 1
        Lf = js_max(1, (R - 1) * clamp(nullish(sf.p.get('bfade'), 0.2), 0.02, 1))
        fade = lambda k, kRoot=kRoot, Lf=Lf: ease(clamp(abs(k - kRoot) / Lf, 0, 1))
        if not sf.twin:
            w0 = B[kRoot].clone().sub(A[kRoot])
            delta = []
            for j in range(Mw):
                s = segPos(j / segs, sf.p, segs); p = pointOnCurve(cr['low'], cr['ua'] + (cr['ub'] - cr['ua']) * s)
                delta.append(p.sub(A[kRoot].clone().addScaledVector(w0, s)) if p else V3())
    # A junction wall (Unite locks, p.jfade = share of the length): the bulge fades out towards where the wall closes
    # to zero width (the junction line and the trunk), so it meets the other lock's junction wall without crossing it
    if sf.p.get('jfade') is not None and R > 1:
        _br('surfaceData.jfade')
        mx = js_max(*wd); Lf = js_max(1, (R - 1) * clamp(sf.p['jfade'], 0.02, 1)); dz = [math.inf] * R
        last = -math.inf
        for k in range(R):
            if wd[k] < 0.03 * mx:
                last = k
            dz[k] = k - last
        last = math.inf
        for k in range(R - 1, -1, -1):
            if wd[k] < 0.03 * mx:
                last = k
            dz[k] = min(dz[k], last - k)
        f0 = fade
        fade = lambda k, f0=f0, dz=dz, Lf=Lf: f0(k) * ease(clamp(dz[k] / Lf, 0, 1))
    # Bulge fade towards the free tip (p.tfade, share of the lock length, 0 by default): only scales the bulge
    tfade = sf.p.get('tfade')
    tf = None
    if isinstance(tfade, (int, float)) and not isinstance(tfade, bool) and tfade > 0 and R > 1:
        _br('surfaceData.tfade')
        if cr:
            kTip = (R - 1) - kRoot
        else:
            ca = P.items.get(sf.a); cb = P.items.get(sf.b)
            if ca and cb and ca.anchors and cb.anchors:
                la = ca.anchors[-1].pos; lb = cb.anchors[-1].pos
                tipA = R - 1 if A[R - 1].distanceTo(la) <= A[0].distanceTo(la) else 0
                tipB = R - 1 if B[R - 1].distanceTo(lb) <= B[0].distanceTo(lb) else 0
                kTip = tipA if tipA == tipB else R - 1
            else:
                kTip = R - 1
        Lf2 = js_max(1, (R - 1) * clamp(tfade, 0.02, 1))
        toff = sf.p.get('toff')
        if isinstance(toff, (int, float)) and not isinstance(toff, bool) and toff > 0:
            Off = (R - 1) * clamp(toff, 0, 1)
            tf = lambda k, kTip=kTip, Lf2=Lf2, Off=Off: ease(clamp((abs(k - kTip) - Off) / Lf2, 0, 1))
        else:
            tf = lambda k, kTip=kTip, Lf2=Lf2: ease(clamp(abs(k - kTip) / Lf2, 0, 1))
    bulge = nullish(sf.p.get('bulge'), math.nan)
    cols = [(s, _sin(math.pi * s)) for s in (segPos(j / segs, sf.p, segs) for j in range(Mw))]   # (the same on every row)
    for k in range(R):
        a = A[k]; b = B[k]; n = nr[k]; ax = a.x; ay = a.y; az = a.z; wx = b.x - ax; wy = b.y - ay; wz = b.z - az; nx = n.x; ny = n.y; nz = n.z
        f = fade(k); ft = f if tf is None else f * tf(k); up = bulge * ft * wd[k]
        for j, (s, sn) in enumerate(cols):
            u = up * sn; q = Vec3(ax + wx * s + nx * u, ay + wy * s + ny * u, az + wz * s + nz * u)
            if delta:
                q.addScaledVector(delta[j], 1 - f)
            pos.append(q)
    if Mw > 2 and R > 2:
        from .relax import relaxGrid
        relaxGrid(P, sf, A, B, pos, Mw)
    faces = []; vote = 0
    for k in range(R - 1):
        n = nr[k]; nx = n.x; ny = n.y; nz = n.z
        for j in range(segs):
            i = k * Mw + j; q = [i, i + 1, i + Mw + 1, i + Mw]
            a = pos[i]; b = pos[i + 1]; c = pos[i + Mw + 1]; d = pos[i + Mw]
            ax = c.x - a.x; ay = c.y - a.y; az = c.z - a.z; bx = d.x - b.x; by = d.y - b.y; bz = d.z - b.z   # its diagonals
            vote += js_sign((ay * bz - az * by) * nx + (az * bx - ax * bz) * ny + (ax * by - ay * bx) * nz)
            faces.append(q)
    if _dec('surfaceData.vote', vote, 0) < 0:                       # one consistent outward winding per wall
        for q in faces:
            q.reverse()
    return M.MeshData(pos=pos, faces=faces)


class WeldInfo:
    """`info` of mergeWeld: vsrc = source parts per welded vertex, fsrc = source part per face, vmap = index maps."""
    def __init__(self, alone=None):
        self.vmap = {}; self.vsrc = {}; self.fsrc = []
        self.alone = alone                                          # 1.0.2: alone(p) — such a vertex is shared only within its own part


def _cell(x, eps):
    # Math.floor(x / eps) as a dict key; eps is never 0 in practice (levelH() * 0.04)
    q = x / eps if eps != 0 else (math.inf if x > 0 else -math.inf if x < 0 else math.nan)
    return math.floor(q) if q == q and q not in (math.inf, -math.inf) else repr(q)


def mergeWeld(datas, eps, info=None):
    # port of mergeWeld (hair-modeler.clean.html:4072): weld vertices closer than eps across parts, drop degenerate faces
    pos = []; faces = []; grid = {}; cells = []; e2 = eps * eps
    alone = info.alone if info is not None else None

    # info.alone(p): such a vertex is shared only within its own part (lock tips — never welded to another lock)
    def ok(i, v, di):
        vs = info.vsrc.get(i)
        return not vs or (len(vs) == 1 and di in vs) or not alone(v)

    # The first vertex near enough, looking through the 27 cells around v's in ascending order and each cell in the order
    # its vertices came. (speed: `grid` holds blocks of 4 × 4 × 4 cells — one to eight of them have the 27 —, and the
    # first in that order is the least (cell, vertex) of those near enough)
    def find(v, di):
        x = v.x; y = v.y; z = v.z
        cx = _cell(x, eps); cy = _cell(y, eps); cz = _cell(z, eps); k = (cx, cy, cz)
        if isinstance(cx, int) and isinstance(cy, int) and isinstance(cz, int):
            best = -1; first = None
            y0 = cy - 1 >> 2; y1 = cy + 1 >> 2; z0 = cz - 1 >> 2; z1 = cz + 1 >> 2
            for bx in range(cx - 1 >> 2, (cx + 1 >> 2) + 1):
                for by in (y0, y1) if y1 != y0 else (y0,):
                    for bz in (z0, z1) if z1 != z0 else (z0,):
                        for i in grid.get((bx, by, bz), ()):
                            p = pos[i]; dx = p.x - x; dy = p.y - y; dz = p.z - z
                            if dx * dx + dy * dy + dz * dz <= e2:
                                c = cells[i]
                                if ((best < 0 or c < first or c == first and i < best) and abs(c[0] - cx) < 2 and abs(c[1] - cy) < 2 and abs(c[2] - cz) < 2
                                        and (alone is None or ok(i, v, di))):
                                    best = i; first = c
            if best >= 0:
                return best
            b = (cx >> 2, cy >> 2, cz >> 2)
        else:
            b = ('far', *k)                                         # (a coordinate that is no finite number: its own cell alone)
            for i in grid.get(b, ()):
                if pos[i].distanceToSquared(v) <= e2 and (alone is None or ok(i, v, di)):
                    return i
        i = len(pos); pos.append(v.clone()); cells.append(k)
        grid.setdefault(b, []).append(i)
        return i

    for di, d in enumerate(datas):
        mp = {}; dpos = d.pos                                       # only vertices used by faces survive
        if info is not None:
            info.vmap[di] = mp
        for f in d.faces:
            for i in f:
                if i not in mp:
                    j = mp[i] = find(dpos[i], di)
                    if info is not None:
                        info.vsrc.setdefault(j, {})[di] = True
            g0 = [mp[i] for i in f]
            g = [x for k, x in enumerate(g0) if x != g0[k - 1]]
            if len(set(g)) >= 3 and len(g) == len(set(g)):          # quad or collapsed -> tri
                faces.append(g)
                if info is not None:
                    info.fsrc.append(di)
    return M.MeshData(pos=pos, faces=faces)


def concatMeshes(parts):
    # port of concatMeshes (hair-modeler.clean.html:8890)
    pos = []; faces = []
    for m in parts:
        o = len(pos); pos.extend(m.pos); faces.extend([i + o for i in f] for f in m.faces)
    return M.MeshData(pos=pos, faces=faces)


# Second surface on the same two curves (p.b2on — available while Bulge ≠ 0): a wall back from b to a with its own
# bulge / segments / side, so two curves make a closed (lens or triangular) lock
def hasTwin(sf):
    # port of hasTwin (hair-modeler.clean.html:2861)
    return truthy(sf.p.get('b2on')) and truthy(sf.p.get('bulge'))


def twinWall(sf):
    # port of twinWall (hair-modeler.clean.html:2862)
    p = sf.p
    return M.Surface(id=sf.id, type='surface', name=sf.name, parent=sf.parent, visible=sf.visible, twin=True, a=sf.b, b=sf.a,
                     p={'segs': js_or(p.get('b2segs'), 1), 'bulge': nullish(p.get('b2bulge'), p.get('bulge')),
                        'flip': nullish(p.get('b2flip'), not truthy(p.get('flip'))), 'bfade': p.get('bfade'),
                        'tfade': p.get('tfade'), 'toff': p.get('toff')})


def wallsOf(surfs):
    # port of wallsOf (hair-modeler.clean.html:2864)
    out = []
    for s in surfs:
        out.append(s)
        if hasTwin(s):
            out.append(twinWall(s))
    return out
