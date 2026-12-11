# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Nemy131 (HairMesh fork)
# Fork (Nemy131/hairmesh): this module is an addition of the fork, not part of HairMesh 1.2.0.
"""Fork: the Crown sub-tool's Dome — a click on the head makes a small dome of curves there, standing out of the head.
The crown of HairMesh 1.2.0 (crowntool.createCrown) is the reference crown moved and scaled onto the clicked point: it
is never turned to the face clicked and its size is the head's width, so on the side of the head its curves run
through the head. The dome is made for the place clicked instead:

  the top      one anchor, off the head along the dome's axis (the head's surface there, not the one face clicked);
  the curves   `count` of them (8) from the top down to the rim, evenly spread around the axis: the top (shared by
               all), a middle anchor, an end on the rim;
  the rim      one closed curve through the ends of the curves (shared anchors), lying on the head, lifted off it as a
               click of Draw lifts a point (1.2 % of the model size).

  17 anchors for 8 curves. Seen along the axis: a wheel of `count` spokes.

It is a group of plain curves, not a crown item: a crown needs a parting LINE (crownData wants two samples of it at
least), its mesh does not go round a closed connector, and its symmetry puts the parting line on the head's middle
plane — none of which fits a dome on the side of the head. Walls between the curves (a closed lock, its tip at the
top), a lock's end attached to the rim and the group's Symmetry all work as on any curve.

The handles at the two ends of every curve are frozen (c.ovr), as after "delete, keep shape": left to themselves the
end on the rim would leave along the rim (curves.junctionTangent: the rim holds that anchor in its middle) and the top
would be a cone's tip (eight natural ends). Frozen, a curve is a quarter of an ellipse: flat at the top, straight up
from the rim.

The curves from the top are numbered as cross-sections (c.para; the top 0, the middle anchors 1, the rim 2), as the
edges of a converted modifier are: the walls' loops then go through the same share of every curve (rows.buildRowTables'
`para` branch). Counted by plane cuts, as an ordinary lock's, a curve shorter than the longest would be continued back
along the rim (rows.extendAlongHost: the rim holds its end in its middle, a Y junction's host) and its loops would
start on the rim beside its own end.

Pure Python, no bpy: ops_crown's click calls createDome."""
import re
from math import cos, pi, sin, tan

from . import crowntool as CT, curves as CM, edit
from .model import HandleOverride
from .raycast import DoubleSide, Raycaster, TriMesh
from .vec3 import V3

RADIUS = 0.08                                                       # the dome's radius, as a share of the model size (S.scale): the panel's default
HEIGHT = 1.0                                                        # the top's height over the clicked point, in radii (1: half a sphere)
COUNT = 8                                                           # the curves from the top to the rim
COUNT_MIN = 4
COUNT_MAX = 16
LIFT = 0.012                                                        # the rim over the head, as a share of the model size: edit.headPoint's (placePoint, 6766)
AXIS_RAYS = 16                                                      # the points of the head around the click the axis is read from
AXIS_PASSES = 2                                                     # (the second pass turns the axis by a degree or so: the third changes nothing to see)
AXIS_REACH = 1.5                                                    # a point of the head farther than this many radii over or under the click is not the same surface
AXIS_SHARE = 0.75                                                   # the share of AXIS_RAYS that must find the head for the axis to be read from them
AXIS_TURN = 0.3                                                     # the axis stays within this cosine of the clicked face's normal (about 72 degrees)
OUT_PASSES = 4                                                      # how many times the anchors next to a stretch of curve inside the head are raised
OUT_STEP = 0.5                                                      # the most an anchor is raised in one pass, in radii
WALL_SEGS_UNDER = 7                                                 # a dome of fewer curves gets walls of 2 width segments: its rim is then an opening of 8 edges or more (convert.sewAnchorSeams closes one of 6 or fewer with a face, lying on the head)
TOP_OVER_RIM = 0.25                                                 # the top stands at least this many radii x Height over the highest rim anchor (the curves come down to the rim)
KAPPA = 4 / 3 * tan(pi / 16)                                        # the Bezier handle of an arc of 45 degrees of radius 1 (curves.arcHandle)
DOME_MADE = 'Dome created — drag its anchors to shape it; lock ends attach to its rim (drag an end onto it)'
DOME_MIRRORED = 'Dome created with Symmetry on its group: the other side of the head shows its mirror'
DOME_ON_PLANE = "Dome created — it reaches the head's middle, so its group has no Symmetry (its mirror would overlap it)"
DOME_INSIDE = 'Dome created, but a part of it runs inside the head here (a hollow, or under an overhang): move its anchors out, or undo and click a rounder place'


def domeRadius(P, share=RADIUS):
    """the dome's radius in the model's units from the panel's share of the model size"""
    return P.S.scale * share


def domeFrame(n):
    """the two directions across the axis n the curves are spread in, (e1, e2): e1 is the world's up (Y) laid on the
    plane across n — the front (+Z) when n is the up itself, the top of the head —, e2 = e1 × n. Curve 1 leaves the
    top along e1 and the next ones follow clockwise, seen from outside the head"""
    up = V3(0, 1, 0)
    e1 = up.addScaledVector(n, -up.dot(n))
    if e1.lengthSq() < 0.01:                                        # (within 6 degrees of the up)
        e1 = V3(0, 0, 1); e1.addScaledVector(n, -e1.dot(n))
    e1.normalize()
    return e1, V3().crossVectors(e1, n).normalize()


def domeDirs(n, count):
    """the `count` directions across the axis n, evenly spread (domeFrame)"""
    e1, e2 = domeFrame(n)
    return [e1.clone().multiplyScalar(cos(2 * pi * i / count)).addScaledVector(e2, sin(2 * pi * i / count)) for i in range(count)]


def headOver(P, p, n, reach=None):
    """how far over p, along n, the head's surface is on the line through p (under p: negative; p is inside the head
    when it is positive), or None when that line misses the head. The ray comes against n from `reach` over p (None:
    from outside the whole head — its outermost surface): the first of the head's front faces it meets. With a
    reach, a surface farther over p (the chin over the neck, a brow over the eye) is not seen: only the one near p"""
    mesh = edit.head_trimesh(P)
    if mesh is None:
        return None
    big = P.S.scale * 2 if reach is None else reach
    rc = Raycaster()
    rc.set(p.clone().addScaledVector(n, big), n.clone().negate())
    hits = rc.intersectObject(mesh)                                 # (no box as crowntool._head_hits': the axis is no axis of the world, its box would hold half the head; TriMesh.ray_candidates is as quick in any direction)
    return big - hits[0]['distance'] if hits else None


def headDepth(P, p, n, reach):
    """how deep p is inside the head along n (0: outside): a ray from p out along n through the head seen from both
    sides, within `reach` — when the first face it meets is a back face, p is inside and that face is where it comes
    out (how far to raise p). Unlike headOver it is a test of inside or out: under an overhang p is in the air (the
    overhang's underside is a front face seen from p), in a thick bump it is inside"""
    mesh = edit.head_trimesh(P)
    if mesh is None:
        return 0.0
    memo = P._memo.get('dome_double')
    if memo is None or memo[0] is not mesh:
        memo = (mesh, TriMesh(mesh.pos, mesh.index, DoubleSide)); P._memo['dome_double'] = memo
    rc = Raycaster()
    rc.set(p.clone(), n)
    rc.far = reach
    hits = rc.intersectObject(memo[1])
    return hits[0]['distance'] if hits and hits[0]['normal'].dot(n) > 0 else 0.0


def domeAxis(P, target, normal, radius):
    """the dome's axis at the clicked point `target`: the normal of the head's surface around it, not of the one face
    clicked (`normal`) — on a small face (an ear, a low-poly head) that one may point 40 degrees away. AXIS_RAYS points
    of the head on a circle of the dome's radius around the click (headOver, along the axis so far) make a polygon;
    its normal (Newell's) is the next axis, AXIS_PASSES times. The axis stays the face's normal when too few of the
    rays find the head near the click (its edge, the neck) or when the polygon's normal turns too far from it."""
    n0 = normal.clone().normalize(); n = n0.clone()
    for _pass in range(AXIS_PASSES):
        Q = []
        for e in domeDirs(n, AXIS_RAYS):
            p = target.clone().addScaledVector(e, radius)
            h = headOver(P, p, n, radius * AXIS_REACH)
            if h is not None and abs(h) <= radius * AXIS_REACH:
                Q.append(p.addScaledVector(n, h))
        if len(Q) < AXIS_RAYS * AXIS_SHARE:
            break
        m = V3()
        for i, q in enumerate(Q):                                   # (Newell: the sum of the cross products of the polygon's corners, about the click)
            m.add(V3().crossVectors(q.clone().sub(target), Q[(i + 1) % len(Q)].clone().sub(target)))
        if m.lengthSq() < 1e-18:
            break
        m.normalize()
        if m.dot(n) < 0:
            m.negate()
        if m.dot(n0) < AXIS_TURN:
            break
        n = m
    return n


def domePoints(P, target, normal, radius, height=HEIGHT, count=COUNT, head_shown=True):
    """where the dome's anchors go for a click at `target` (the face's normal there: `normal`): {'axis', 'dirs' (the
    curves' directions across the axis), 'top', 'mid' (one per curve), 'rim' (one per curve), 'lift'}.

    The rim: on the circle of `radius` around the click across the axis, each point on the head's surface along the
    axis within AXIS_REACH radii (headOver) and lifted off it; a point whose line finds no head there (the click near
    its edge) is as high as the others on average. The top: `height` radii over the click, never under the head's
    surface there, and over the highest rim anchor (TOP_OVER_RIM: in a hollow the rim stands higher than the click).
    The middle anchors: half way round a quarter of an ellipse from the rim to the top (45 degrees), raised onto the
    head where the head is higher. Without a head shown (the operator's non-modal form): the same on the plane across
    `normal`."""
    S = P.S; lift = S.scale * LIFT
    on_head = CT.headVisible(P, head_shown)
    n = domeAxis(P, target, normal, radius) if on_head else normal.clone().normalize()
    dirs = domeDirs(n, count)

    def over(p):
        h = headOver(P, p, n, radius * AXIS_REACH) if on_head else None
        return h if h is not None and abs(h) <= radius * AXIS_REACH else None
    base = [target.clone().addScaledVector(e, radius) for e in dirs]
    hs = [over(p) for p in base]
    found = [h for h in hs if h is not None]
    mean = sum(found) / len(found) if found else 0.0
    zr = [(h if h is not None else mean) + lift for h in hs]        # the rim's heights over the click, along the axis
    h0 = over(target)
    top = max(lift + radius * height, (h0 or 0.0) + lift, max(zr) + radius * height * TOP_OVER_RIM)
    c45 = cos(pi / 4); s45 = sin(pi / 4)
    mids = []
    for e, z in zip(dirs, zr):
        p = target.clone().addScaledVector(e, radius * c45)
        zm = z + (top - z) * s45
        hm = over(p)
        if hm is not None and zm < hm + lift:
            zm = hm + lift
        mids.append(p.addScaledVector(n, zm))
    return {'axis': n, 'dirs': dirs, 'top': target.clone().addScaledVector(n, top), 'mid': mids,
            'rim': [p.addScaledVector(n, z) for p, z in zip(base, zr)], 'lift': lift}


def _freeze(c, top, rim, n, e, radius, drop):
    """the frozen handles of dome curve c (top, middle, rim): at the top it leaves flat, toward its own direction e; at
    the rim it arrives straight down the axis n — a quarter of the ellipse of half-axes `radius` (across) and `drop`
    (the top over this rim anchor), in two arcs of 45 degrees. The middle anchor keeps its automatic handles (the
    tangent of three points of an ellipse there is the ellipse's)"""
    c.ovr[top.id] = HandleOverride(in_=None, out=e.clone().multiplyScalar(radius * KAPPA))
    c.ovr[rim.id] = HandleOverride(in_=n.clone().multiplyScalar(drop * KAPPA), out=None)


def _depths(P, n, c, reach):
    """{segment: how deep its deepest sample is inside the head}, for the samples of curve c inside it (headDepth)"""
    out = {}
    for s in c.samples:
        h = headDepth(P, s.p, n, reach)
        if h is not None and h > 1e-9 * P.S.scale and h > out.get(s.seg, 0.0):
            out[s.seg] = h
    return out


WALL_TS = (0.125, 0.25, 0.375, 0.5, 0.625, 0.75, 0.875)             # where across the gap between two curves a wall is looked at
WALL_BULGE = 0.15                                                   # walls.createSurfaces' bulge: with 2 width segments the middle column stands off the straight line by this share of the gap


def _wallDepths(P, n, curves, reach, segs=1):
    """{(i, segment): how deep the deepest point of the wall between curve i and the next is inside the head}: the
    straight lines between the two curves' samples of the same index (the curves are cross-sections, every one
    sampled alike: the wall's rows run near them — they are laid by arc length, not exactly there), at WALL_TS across,
    and with 2 width segments the middle pushed either way across the wall by its bulge. With few curves and a large
    radius the walls cut across the head's curve between them though the curves are out. An approximation of the
    mesh the walls make, not that mesh: the tests check the converted mesh itself"""
    out = {}
    m = len(curves)
    for i in range(m):
        A = curves[i].samples; B = curves[(i + 1) % m].samples
        for k in range(min(len(A), len(B))):
            gap = B[k].p.clone().sub(A[k].p)
            side = V3().crossVectors(gap, n)
            side = V3().crossVectors(side, gap).normalize() if side.lengthSq() > 1e-18 else n.clone()
            for t in WALL_TS:
                q = A[k].p.clone().lerp(B[k].p, t)
                qs = [q]
                if segs > 1:
                    off = gap.length() * WALL_BULGE * (1 - abs(2 * t - 1))
                    qs += [q.clone().addScaledVector(side, off), q.clone().addScaledVector(side, -off)]
                h = max(headDepth(P, x, n, reach) for x in qs)
                key = (i, A[k].seg)
                if h is not None and h > 1e-9 * P.S.scale and h > out.get(key, 0.0):
                    out[key] = h
    return out


def _inside(P, n, curves, rimc, reach, walls, segs=1):
    """how deep the deepest sample of the curves (and with `walls`, the deepest point of a wall) is inside the head
    (0: none is)"""
    h = max((h for c in (*curves, rimc) for h in _depths(P, n, c, reach).values()), default=0.0)
    return max(h, max(_wallDepths(P, n, curves, reach, segs).values(), default=0.0)) if walls else h


def _raiseOut(P, n, curves, rimc, lift, radius, reach, walls=False, segs=1):
    """the anchors next to a stretch of a dome's curve that is inside the head (_depths) go up along the axis n by how
    deep that stretch is and a quarter of the lift, at most OUT_STEP radii at a time; returns whether any moved. A rim
    on a bump of the head (an ear) between two of its anchors, a curve grazing the head between the rim and its middle
    anchor, the stretch from the top in a hollow (the top goes up then: every curve passes there). With `walls`, a
    stretch of wall inside the head (_wallDepths) raises the anchors of both its curves there"""
    up = {}

    def lift_(a, h):
        up[a.id] = (a, max(h, up.get(a.id, (a, 0.0))[1]))
    for c in curves:                                                # (top, middle, rim): segment 0 the top to the middle, 1 the middle to the rim
        for seg, h in _depths(P, n, c, reach).items():
            for a in (c.anchors[:2] if seg == 0 else c.anchors[1:]):
                lift_(a, h)
    A = rimc.anchors
    for seg, h in _depths(P, n, rimc, reach).items():
        for a in (A[seg], A[(seg + 1) % len(A)]):
            lift_(a, h)
    if walls:
        for (i, seg), h in _wallDepths(P, n, curves, reach, segs).items():
            for c in (curves[i], curves[(i + 1) % len(curves)]):
                for a in c.anchors[seg:seg + 2]:
                    lift_(a, h)
    for a, h in up.values():
        a.pos.addScaledVector(n, min(h + lift * 0.25, radius * OUT_STEP))
    return bool(up)


def _offPlane(P, curves, margin):
    """whether the dome's curves (their samples) lie on one side of the head's middle plane (X = S.center.x), `margin`
    clear of it: the group's Symmetry mirrors them there as they are"""
    cx = P.S.center.x
    xs = [s.p.x - cx for c in curves for s in c.samples]
    return bool(xs) and (min(xs) > margin or max(xs) < -margin)


PREVIEW_STEPS = 24                                                  # the points per Bezier segment of a preview's line: curves.sampleCurve's, so that Symmetric's test of the middle plane reads the same points


class _At:
    """a position as curves.autoTangent reads an anchor"""
    __slots__ = ('pos',)

    def __init__(self, pos):
        self.pos = pos


def _span(p0, h0, h1, p1, steps):
    """the points of the Bezier segment p0 h0 h1 p1 (curves.bez), p0 left out"""
    return [CM.bez(p0, h0, h1, p1, k / steps) for k in range(1, steps + 1)]


def _auto(prev, p, nxt):
    """a free anchor's handles between two neighbours (curves._curveHandles, smooth 1): along autoTangent, a third of
    the distance to each neighbour — (in, out)"""
    d = CM.autoTangent([_At(prev), _At(p), _At(nxt)], 1)
    return p.clone().addScaledVector(d, -p.distanceTo(prev) / 3), p.clone().addScaledVector(d, p.distanceTo(nxt) / 3)


def domeOutline(P, target, normal, radius, height=HEIGHT, count=COUNT, head_shown=True, sym=False):
    """Fork (Nemy131/hairmesh): the lines of the dome a click at `target` would make, for the Crown tool's preview
    under the cursor: [polyline (a list of V3, model space)] — the `count` curves from the top down to the rim, then the
    closed rim (its first point again at its end); with `sym` and the dome off the head's middle plane, their mirror
    across X as well. domePoints' anchors with the top raised as createDome's freeze raises it, and the Bezier segments
    the made curves get there (their frozen end handles, the automatic ones of curves._curveHandles elsewhere). Quick (no wall, no pass raising a stretch out of the head: what takes the click its
    time), so the dome made can stand higher where its curves or walls would cut into the head"""
    count = max(COUNT_MIN, min(COUNT_MAX, int(count)))
    if normal.lengthSq() < 1e-18:
        normal = V3(0, 1, 0)
    pts = domePoints(P, target, normal, radius, height, count, head_shown)
    n = pts['axis']; top = pts['top'].clone()
    rise = max(max(r.clone().sub(top).dot(n) + radius * height * TOP_OVER_RIM, m.clone().sub(top).dot(n)) for r, m in zip(pts['rim'], pts['mid']))
    if rise > 0:                                                    # (createDome's freeze: the top over every rim and middle anchor)
        top.addScaledVector(n, rise)
    lines = []
    for e, m, r in zip(pts['dirs'], pts['mid'], pts['rim']):        # (the handles createDome's curves get: _freeze at the ends, automatic in the middle)
        drop = max(top.clone().sub(r).dot(n), radius * height * TOP_OVER_RIM)
        h_top = top.clone().addScaledVector(e, radius * KAPPA)
        h_rim = r.clone().addScaledVector(n, drop * KAPPA)
        m_in, m_out = _auto(top, m, r)
        lines.append([top.clone(), *_span(top, h_top, m_in, m, PREVIEW_STEPS), *_span(m, m_out, h_rim, r, PREVIEW_STEPS)])
    R = pts['rim']; k = len(R)
    H = [_auto(R[(i - 1) % k], R[i], R[(i + 1) % k]) for i in range(k)]   # (a closed curve: its neighbours wrap round)
    ring = [R[0].clone()]
    for i in range(k):
        ring += _span(R[i], H[i][1], H[(i + 1) % k][0], R[(i + 1) % k], PREVIEW_STEPS)
    lines.append(ring)
    if sym:
        cx = P.S.center.x; eps = P.S.scale * 1e-4
        xs = [q.x - cx for line in lines for q in line]
        if min(xs) > eps or max(xs) < -eps:                         # (createDome's _offPlane: a dome reaching the middle plane gets no Symmetry)
            lines += [[V3(2 * cx - q.x, q.y, q.z) for q in line] for line in lines]
    return lines


def domeName(P):
    """'Dome N': one more than the highest N of the groups named so"""
    ns = [int(m.group(1)) for m in (re.match(r'Dome ([0-9]+)\Z', g.name) for g in P.groups()) if m]
    return f'Dome {max(ns, default=0) + 1}'


def createDome(P, sel, target, normal, radius=None, height=HEIGHT, count=COUNT, sym=False, walls=False, head_shown=True):
    """Fork (Nemy131/hairmesh): a new group "Dome N" with a dome of curves on the clicked point `target` of the head
    (the face normal there: `normal`), domePoints: the top anchor, `count` curves "Dome curve i" from it down to the
    rim (top, middle, rim: the top shared by all, their end handles frozen, _freeze), and the closed "Dome rim"
    through their ends (shared). `radius` in the model's units (None: domeRadius), `height` in radii.
    `walls`: a wall between each curve and the next, all round (a closed lock with its tip at the top; its loops by
    cross-section: the curves are `para`, their anchors numbered 0, 1, 2); 2 width segments under WALL_SEGS_UNDER
    curves.
    `sym` (the tool's Symmetric): the group's Symmetry on, across X — unless the dome reaches the head's middle
    plane (_offPlane: its curves as made, not the click), where its mirror would lie on it.
    With the head shown, the stretches of curve (and of wall, with `walls`) inside the head are raised out
    (_raiseOut); one still inside after
    OUT_PASSES (a hollow, an overhang) is left and the toast says so (DOME_INSIDE). The group is the
    selection. Like
    createCrown it reads the curves' samples as the frame left them. Returns (the group, the toast)."""
    from . import groups as G, walls as W
    count = max(COUNT_MIN, min(COUNT_MAX, int(count)))
    r = radius if radius is not None else domeRadius(P)
    if normal.lengthSq() < 1e-18:                                   # (a script's normal of nothing: the up)
        normal = V3(0, 1, 0)
    pts = domePoints(P, target, normal, r, height, count, head_shown)
    n = pts['axis']
    g = G.createGroup(P, None, domeName(P))
    top = edit.newAnchor(P, pts['top']); top.sec = 0
    curves = []
    for i in range(count):
        c = edit.makeCurve(P, g.id); c.name = f'Dome curve {i + 1}'
        c.anchors = [top, edit.newAnchor(P, pts['mid'][i]), edit.newAnchor(P, pts['rim'][i])]
        c.anchors[1].sec = 1; c.anchors[2].sec = 2; c.para = True   # cross-sections (sections.lockSecs): no curve is continued along the rim
        curves.append(c)
    rimc = edit.makeCurve(P, g.id); rimc.name = 'Dome rim'; rimc.closed = True
    rimc.anchors = [c.anchors[2] for c in curves]                   # the rim runs through the curves' ends (shared anchors), as a crown's lower connector

    def freeze():
        rise = max(max(c.anchors[2].pos.clone().sub(top.pos).dot(n) + r * height * TOP_OVER_RIM, c.anchors[1].pos.clone().sub(top.pos).dot(n))
                   for c in curves)
        if rise > 0:                                                # (a rim or middle anchor raised out of the head over the top: the top goes up too)
            top.pos.addScaledVector(n, rise)
        for c, e in zip(curves, pts['dirs']):                       # (the drop never under a little: the handle at the rim points up the axis)
            _freeze(c, top, c.anchors[2], n, e, r, max(top.pos.clone().sub(c.anchors[2].pos).dot(n), r * height * TOP_OVER_RIM))
            c.dirty = True
        rimc.dirty = True
    freeze()
    reach = r * (AXIS_REACH + height) + pts['lift']                 # (the deepest a dome's point can be: from the head's surface out to its top)
    segs = 2 if walls and count < WALL_SEGS_UNDER else 1
    inside = 0.0
    if CT.headVisible(P, head_shown):                               # no curve runs inside the head
        for _pass in range(OUT_PASSES):
            for c in (*curves, rimc):
                CM.rebuildCurve(P, c)
            if not _raiseOut(P, n, curves, rimc, pts['lift'], r, reach, walls, segs):
                break                                               # (nothing in the head: nothing to look at again)
            freeze()
        else:
            for c in (*curves, rimc):
                CM.rebuildCurve(P, c)
            inside = _inside(P, n, curves, rimc, reach, walls, segs)
    for c in (*curves, rimc):                                       # (the last pass may have moved anchors; without a head nothing sampled them yet)
        if c.dirty or not c.samples:
            CM.rebuildCurve(P, c)
    if walls:
        made, _m = W.createSurfaces(P, curves, True, exact=True)
        if segs > 1:
            for s in made:
                s.p['segs'] = segs; s.dirty = True
    msg = DOME_MADE
    if sym:
        if _offPlane(P, (*curves, rimc), P.S.scale * 1e-4):         # (convert.planeEps: a point that close lies in the plane)
            G.setSym(P, g, on=True, axis='x'); msg = DOME_MIRRORED
        else:
            msg = DOME_ON_PLANE
    if inside > P.S.scale * 1e-6:                                   # (raised OUT_PASSES times and still in: say so, the dome is left as it is)
        msg = DOME_INSIDE
    G.panelsRendered(P, g.id)
    sel.anchors = []; sel.items = [g.id]
    P.gen += 1
    return g, msg
