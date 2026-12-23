# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Riel
"""The Freehand mode of the Draw page (ours, docs/features-adicionadas.md; the original has no such thing): a stroke of
screen points -> one polyline on the surface -> one curve through fitPolyline, and only that finished curve goes off the
surface. Pure Python; the viewport only supplies the rays and the hit functions.

The search for a point follows the steps of surfacePoint (hair-modeler.clean.html:9493) without its pickCurve: the nearest
of the `hits` (Project On: the head and the meshes, or the head alone), then the plane. A point that hits nothing keeps the
depth of the last point that hit (the plane facing the view through it); before the first hit, the plane through the pivot,
as planeHit(m, pivot, camDir()).

The lift: a point moved along its own normal carries the surface's noise out with it, more the farther it goes (at 8 % the
stroke runs from side to side), so the fit works on the points ON the surface and each anchor it keeps moves along the
normals averaged over the stroke around it, in a window that grows with the lift.

The filter: a screen sample counts when it lies MIN_PX pixels or more from the last one that counted. The press counts,
the release is one more sample. Fingers shake by a pixel or two and fitPolyline keeps every turn over 50 degrees as a
corner, so samples a pixel apart would turn the shake into corners; six pixels apart it takes a real turn."""
import math
from math import hypot
from dataclasses import dataclass, field

from . import edit
from .curves import sampleCurve
from .fit import FIT_TOL, fitPolyline
from .js import clamp, js_pow
from .vec3 import Vec3

MIN_PX = 6.0                                                        # the filter, in region pixels at UI scale 1
LIFT = 1.2                                                          # Distance from Head's default, % of the model size: placePoint's 0.012 (4647)
SIMPLIFY_SPAN = 6.0                                                 # Simplify 1 is 2^6 times the original's tolerance
NORMAL_SPAN = 2.5                                                   # the window the lift averages the normals over, in lifts on each side


@dataclass(eq=False)
class Stroke:
    """a stroke in course: the points kept, on the surface; the normal each one is lifted by, None off the surface; the
    last one that hit something and the last screen sample that counted"""
    pts: list = field(default_factory=list)
    normals: list = field(default_factory=list)
    last: Vec3 | None = None
    screen: tuple | None = None


def farEnough(stroke, x, y, min_px=MIN_PX):
    """the filter: True when (x, y) counts, and then it is the new reference"""
    s = stroke.screen
    if s is not None and hypot(x - s[0], y - s[1]) < min_px:
        return False
    stroke.screen = (x, y)
    return True


def lifted(p, n, lift):
    return p.clone().addScaledVector(n, lift)


def landing(ray, hits):
    """the answer of `hits` (each hit(ray) -> (point, unit normal or None) or None) nearest along the ray, or None: hair over
    the head wins, as pickObjects over pickables() (surfacePoint, 9493)"""
    best = None; near = math.inf
    for hit in hits:
        h = hit(ray)
        if h is not None:
            d = h[0].distanceTo(ray.origin)
            if d < near:
                best = h; near = d
    return best


def strokePoint(stroke, ray, cam_dir, pivot, hits):
    """where the ray lands: the nearest of `hits`, and that is the last hit, with its normal, or back along the ray where
    the surface gives none (the meshes); else the plane facing the view through the last hit, or the pivot, with no
    normal. Appended to the stroke and returned; None (nothing appended) when the plane is behind the ray."""
    h = landing(ray, hits)
    if h is not None:
        p = stroke.last = h[0].clone()
        n = h[1] if h[1] is not None else ray.direction.clone().multiplyScalar(-1)
    else:
        p = edit.planeHit(ray, stroke.last if stroke.last is not None else pivot, cam_dir)
        n = None
    if p is not None:
        stroke.pts.append(p); stroke.normals.append(n)
    return p


def headHit(P, ray):
    """the head as a hit function, by the three.js raycaster's port"""
    h = edit.pickHead(P, ray)
    return None if h is None else (h['point'].clone(), h['normal'].clone().normalize())


def simplifyTol(simplify):
    """Simplify (0..1) -> fitPolyline's share of the length: 0 is the original's tolerance, bit by bit; more, fewer anchors"""
    return FIT_TOL if simplify <= 0 else FIT_TOL * js_pow(2.0, simplify * SIMPLIFY_SPAN)


def isLine(pts):
    """at least 2 distinct points: less than that is no stroke"""
    return any(p.x != pts[0].x or p.y != pts[0].y or p.z != pts[0].z for p in pts)


def filledNormals(normals):
    """a normal for every point: off the surface the one before it, before the first hit the first one; None with no hit
    at all (a stroke on the plane has nothing to rise from)"""
    cur = next((n for n in normals if n is not None), None)
    if cur is None:
        return None
    out = []
    for n in normals:
        if n is not None:
            cur = n
        out.append(cur)
    return out


def smoothNormal(pts, normals, along, i, reach):
    """the normals around point i, weighted by a triangle `reach` long on each side of it along the stroke, as a unit vector
    (the point's own where they cancel out)"""
    x = y = z = 0.0
    for step in (-1, 1):
        j = i if step > 0 else i - 1
        while 0 <= j < len(pts):
            w = 1.0 - abs(along[j] - along[i]) / reach
            if w <= 0.0:
                break
            n = normals[j]
            x += n.x * w; y += n.y * w; z += n.z * w
            j += step
    v = Vec3(x, y, z)
    return v.normalize() if v.lengthSq() > 0 else normals[i]


def liftedAnchors(pts, normals, fit, lift):
    """the points of `fit` (clones of `pts`, in order), `lift` off the surface along the smoothed normals; as they are with
    no lift or no hit"""
    ns = filledNormals(normals) if lift > 0 and normals else None
    if ns is None:
        return [p for p, _corner in fit]
    along = [0.0]
    for k in range(1, len(pts)):
        along.append(along[k - 1] + pts[k].distanceTo(pts[k - 1]))
    out = []; i = 0
    for p, _corner in fit:
        while pts[i].x != p.x or pts[i].y != p.y or pts[i].z != p.z:
            i += 1
        out.append(lifted(p, smoothNormal(pts, ns, along, i, lift * NORMAL_SPAN), lift))
    return out


def evenStroke(pts, normals, n):
    """(points, normals, k): the stroke redrawn with (n - 1) * k + 1 points evenly spaced along its length, so that every
    k-th of them is one of n anchors spread evenly over it (Simplify By Count, lot 1.4b); k keeps at least the stroke's
    own density, for the lift's smoothing of the normals. The points lie on the stroke's segments; a normal is the
    blend of its segment's two (one of them alone when the other is missing: off the head)"""
    k = max(1, math.ceil((len(pts) - 1) / (n - 1)))
    m = (n - 1) * k + 1
    along = [0.0]
    for i in range(1, len(pts)):
        along.append(along[i - 1] + pts[i].distanceTo(pts[i - 1]))
    tot = along[-1]
    out, ns = [], []
    j = 0
    for q in range(m):
        d = tot * q / (m - 1)
        while j < len(pts) - 2 and along[j + 1] < d:
            j += 1
        seg = along[j + 1] - along[j]
        t = 0.0 if seg <= 0 else min(max((d - along[j]) / seg, 0.0), 1.0)
        out.append(pts[j].clone().lerp(pts[j + 1], t))
        if normals:
            a, b = normals[j], normals[j + 1]
            ns.append(None if a is None and b is None else b.clone() if a is None else a.clone() if b is None or t == 0 else a.clone().lerp(b, t).normalize())
    return out, (ns if normals else None), k


def strokeCurve(P, pts, parent=None, simplify: float = 0, sharp=False, normals=None, lift: float = 0, count: int = 0):
    """the stroke as one open curve in `parent`, the way a drawing ends (addDrawPointAt, finishDrawing), or None with
    nothing touched: the fit over the points on the surface, then the lift; a corner of the fit is smoothness 0, and every
    anchor with `sharp` (New Anchors). `count` (Simplify By Count, ours): 2 or more, that many anchors spread evenly
    along the stroke, no corner kept apart; 0, By Tolerance (`simplify`)"""
    if not pts or not isLine(pts):
        return None
    if count >= 2:
        pts, normals, k = evenStroke(pts, normals, count)
        fit = [(pts[i * k], False) for i in range(count)]
    else:
        fit = fitPolyline(pts, False, simplifyTol(simplify))
    state = edit.DrawState()
    for q, (_p, corner) in zip(liftedAnchors(pts, normals, fit, lift), fit):
        a = edit.addDrawPointAt(P, state, q, parent)
        if corner or sharp:
            a.smooth = 0
    return edit.finishDrawing(P, state)


# ======================= fork.45: Strand, a stroke made one lock =======================
STRAND_MIN = 64                                                     # points a Strand stroke is redrawn with, at least and (every k-th) at most
STRAND_MAX = 400
STRAND_SPAN = 0.3                                                   # Smoothing 1: the reach of the average on each side, in stroke lengths
STRAND_FIT = 0.5                                                    # the fit loosens no further than Simplify at this value
STRAND_NEAR = 0.03                                                  # an anchor this near (share of the length) stands for a place asked for
SURFACE_REACH = 0.15                                                # how far from the head its normals still count, in model sizes
ON_SURFACE = 1e-4                                                   # this near a point is on the head, in model sizes


def strokeAlong(pts):
    """the length of the stroke up to every point"""
    along = [0.0]
    for a, b in zip(pts, pts[1:]):
        along.append(along[-1] + b.distanceTo(a))
    return along


def strokeMiddle(pts):
    """the point half way along the stroke"""
    along = strokeAlong(pts); d = along[-1] / 2
    for i in range(1, len(pts)):
        if along[i] >= d and along[i] > along[i - 1]:
            return pts[i - 1].clone().lerp(pts[i], (d - along[i - 1]) / (along[i] - along[i - 1]))
    return pts[0].clone()


def surfaceNormals(P, pts, normals, nearest):
    """the normals a Strand is lifted along: within reach of the head the head's own, also over the meshes (which give
    the way back along the ray) and beside its outline; the others as they are. On the head itself the side the ray came
    from counts (a card is seen from both sides). `nearest`: pick.head_outward(P)"""
    out = list(normals) if normals else [None] * len(pts)
    if nearest is None:
        return out
    for i, p in enumerate(pts):
        h = nearest(p)
        if h is None:
            continue
        d = p.distanceTo(h[0])
        if d <= SURFACE_REACH * P.S.scale:
            turned = d <= ON_SURFACE * P.S.scale and out[i] is not None and out[i].dot(h[1]) < 0
            out[i] = h[1].clone().multiplyScalar(-1 if turned else 1)
    return out


def _averaged(rows, reach):
    """each row of three numbers averaged over `reach` rows on each side (a Gaussian cut at 2.5 sigma). Past an end the
    rows go on mirrored through it, so both ends stay where they are"""
    r = int(reach); n = len(rows)
    if r < 1:
        return rows
    w = [math.exp(-0.5 * (2.5 * j / reach) ** 2) for j in range(r + 1)]
    total = w[0] + 2 * sum(w[1:])
    a, b = rows[0], rows[-1]
    far = [[2 * x - y for x, y in zip(a, rows[i])] for i in range(r, 0, -1)] + rows + [[2 * x - y for x, y in zip(b, rows[n - 1 - i])] for i in range(1, r + 1)]
    out = [a]
    for i in range(r + 1, r + n - 1):
        out.append([(w[0] * far[i][k] + sum(w[j] * (far[i - j][k] + far[i + j][k]) for j in range(1, r + 1))) / total for k in range(3)])
    out.append(b)
    return out


def smoothStroke(pts, normals, reach):
    """the points of an even stroke averaged over `reach` points on each side. An average cuts the corner of a round
    surface and sinks into it: what it lost along the normals is averaged too and given back. (What it gained is kept:
    where a stroke leaves the head for the air, taking it back pulled the bend into the head)"""
    r = min(reach, len(pts) - 1)
    q = _averaged([p.toArray() for p in pts], r)
    for _pass in range(3 if normals and any(n is not None for n in normals) else 0):
        lost = []
        for p, s, n in zip(pts, q, normals):
            d = 0.0 if n is None else max(0.0, (p.x - s[0]) * n.x + (p.y - s[1]) * n.y + (p.z - s[2]) * n.z)
            lost.append([d * n.x, d * n.y, d * n.z] if d else [0.0, 0.0, 0.0])
        q = [[x + y for x, y in zip(s, v)] for s, v in zip(q, _averaged(lost, r))]
    return [Vec3(*s) for s in q]


def _raise(P, c, want, normals, along, keep, on, most):
    """the fit leaves the curve up to its tolerance under the line wanted (`want`, the points `keep` its anchors), which is
    more than the lift: the anchors on both sides of a low place go out along their normals until it is there, `most` at
    the most. The root stays; only the places in `on` count, and no bend whose anchors look elsewhere (they would pass each
    other)"""
    left = [most] * len(keep)
    for _pass in range(4):
        spans = [[] for _k in keep]
        for s in sampleCurve(P, c):
            spans[s.seg].append(s.p)
        up = [0.0] * len(keep)
        for k, (a, b) in enumerate(zip(keep, keep[1:])):
            line = spans[k] + spans[k + 1][:1]; at = strokeAlong(line); i = 0
            for j in range(a + 1, b):
                f = (along[j] - along[a]) / (along[b] - along[a]); d = f * at[-1]
                while i < len(at) - 2 and at[i + 1] < d:
                    i += 1
                if not on[j] or at[i + 1] <= at[i] or min(normals[a].dot(normals[j]), normals[b].dot(normals[j])) < 0.5:
                    continue
                low = want[j].clone().sub(line[i].clone().lerp(line[i + 1], (d - at[i]) / (at[i + 1] - at[i]))).dot(normals[j])
                if low <= 0:
                    continue
                if k == 0:
                    up[1] = max(up[1], low / max(f, 0.35))          # (near the root one anchor alone does it: not too far)
                else:
                    low /= (1 - f) ** 2 + f * f
                    up[k] = max(up[k], low * (1 - f)); up[k + 1] = max(up[k + 1], low * f)
        if max(up) < 1e-3 * along[-1]:
            break
        for k, a in enumerate(c.anchors):
            v = min(up[k], left[k]); left[k] -= v
            a.pos.addScaledVector(normals[keep[k]], v)


def strandCurve(P, pts, parent=None, smoothing=0.5, sharp=False, normals=None, lift=0, at=()):
    """the stroke as the curve of one strand in `parent`, or None with nothing touched. Unlike strokeCurve no shake of
    the hand is kept as a corner: the stroke is redrawn evenly and averaged (`smoothing` 0..1: over how much of it), then
    fitted; every anchor is smooth, or none with `sharp`. `lift`: a length, or a function giving it from the share of the
    length (0 root .. 1 tip). `at`: shares of the length where an anchor is wanted."""
    if not pts or not isLine(pts):
        return None
    end = pts[-1]
    pts, normals, k = evenStroke(pts, normals, min(max(len(pts), STRAND_MIN), STRAND_MAX))
    pts = pts[::k]; pts[-1] = end.clone()
    normals = normals[::k] if normals else None
    pts = smoothStroke(pts, normals, clamp(smoothing, 0, 1) * STRAND_SPAN * (len(pts) - 1))
    along = strokeAlong(pts); tot = along[-1]
    keep = []; i = 0; tol = simplifyTol(min(smoothing, STRAND_FIT))
    for p, _corner in fitPolyline(pts, False, tol):
        while pts[i].x != p.x or pts[i].y != p.y or pts[i].z != p.z:
            i += 1
        keep.append(i); i += 1
    for u in at:
        if all(abs(along[j] / tot - u) > STRAND_NEAR for j in keep):
            keep.append(min(range(len(pts)), key=lambda j: abs(along[j] / tot - u)))
    keep = sorted(set(keep))
    ns = filledNormals(normals) if normals else None
    up = [0 if ns is None else lift(a / tot) if callable(lift) else lift for a in along]
    ways = [smoothNormal(pts, ns, along, j, u * NORMAL_SPAN) if u > 0 else ns and ns[j] for j, u in enumerate(up)]
    want = [lifted(p, n, u) if u > 0 else p for p, n, u in zip(pts, ways, up)]
    state = edit.DrawState()
    for j in keep:                                                  # (the anchors alone go off the surface, as in liftedAnchors)
        a = edit.addDrawPointAt(P, state, want[j].clone(), parent)
        if sharp:
            a.smooth = 0
    c = edit.finishDrawing(P, state)
    if c is not None and ns is not None:
        _raise(P, c, want, ways, along, keep, [n is not None for n in normals], 1.5 * tol * tot)
        c.dirty = True
    return c
