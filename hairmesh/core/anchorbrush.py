# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Riel
# Ported from Stylized HairMesh Creator 1.0.3 by catarackta (https://catarackta.netlify.app/), used with the author's permission.
"""Lot 4.9, item M: the anchor brush (S.tool 'brush'), pure Python: what the press captures (Screen or Surface), a move of
the stroke (the plain drag, Shift+Alt's smoothing, Ctrl+Shift+Alt's inflate and Ctrl+Alt's shrink).
Ctrl+Shift routes the stroke to handlebrush. The projection, the cursor's ray and
what the cursor touches come in a BrushView, so the same code runs with the camera the harness recorded and with a 3D
View (blender/brush.py: the session, the circle, the undo step per stroke). Line numbers refer to
reference/hair-modeler.clean.html, 1.0.1.

Bits: the formulas keep the original's order of operations (docs/js-para-python.md). What is ours only leaves work out,
and never a result: a squared distance rules out an anchor far from the circle before hypot; `through` answers
curvesWith for the whole stroke (no item changes in one) and `dirty` is the fixed capture's markAnchorsDirty."""
from dataclasses import dataclass, field

from . import handlefollow
from .brush import brushWeight
from .edit import isVisible, planeHit
from math import hypot, tan
from .groups import activeGroups, curvesIn, guidesShown, looseCurveIds, shownCurves, visibleCurves
from .guides import discRings
from .js import js_max
from .rows import surfaceComponents
from .vec3 import V3, Vec3

SCREEN = 'screen'
SURFACE = 'surface'                                                 # S.brushMode (701, 9006-9007)
SELECTED = 'SELECTED'                                               # fork.34: Select's Ctrl+Shift handle brush, not an Affect item
NEAR_PX = 14                                                        # brushCenter3D's near(14): the curve under the cursor (6092)
SMOOTH_SHARE = 0.15                                                 # smoothStep: w * 0.15 (6114)
STROKE_PX = 250                                                     # the inflate's pixels per 100 % (5948)
NO_LOCK = 'No lock anchors under the brush'                         # startInflate's hud (8978)
DEG2RAD = 3.141592653589793 / 180                                   # THREE.MathUtils.DEG2RAD


def tanHalf(fov):
    """Math.tan(THREE.MathUtils.degToRad(camera.fov / 2)) (6084), the fov in degrees"""
    return tan(fov / 2 * DEG2RAD)


@dataclass(eq=False)
class BrushView:
    """the camera of the original as the brush reads it. screen(p): toScreen (x, y, z), None for what a 3D View's
    projector cannot place (behind the camera); ray(m): rayAt; hit(m): the front-most thing under the cursor as
    (point, distance), else None: pickObjects(m.x, m.y, pickables() minus the reference objects); near(m, r): optional, the
    samples of the curves to look at for a radius, in the order of brushCenter3D's loops (a shortcut: any sample left
    out must be farther than r). tan_half: tanHalf(camera.fov), ortho: (camera.top - camera.bottom) / camera.zoom."""
    screen: object
    ray: object
    cam_dir: Vec3
    cam_pos: Vec3
    H: float
    tan_half: float | None = None
    ortho: float | None = None
    hit: object = None
    near: object = None


@dataclass(eq=False)
class Stroke:
    """the original's drag = { type: 'brush' | 'brushSmooth' | 'inflate', ... } (6135, 6139, 6142), and what stays the same
    through a stroke: the anchors the brush works on, the curves through each, the settings of the press"""
    type: str
    anchors: list
    through: dict
    shown: set
    R: float
    hard: float
    mode: str
    scale: float
    px: float = 1
    cap: list = field(default_factory=list)                         # 'brush': (a, w, start, hit0); 'inflate': (a, w, start, cen)
    n: Vec3 | None = None
    sign: int = 1
    last: tuple | None = None
    dist: float = 0
    moved: bool = False
    dirty: list = field(default_factory=list)                       # the curves markAnchorsDirty(the capture) marks: every move of a fixed capture
    mirror: object = None                                           # fork.14: a MirrorMap when the Brush's Mirror is on (mirrorFollow)
    follow: object = None                                           # fork.28: frozen handles at the press


def anchorOp(shift, ctrl, alt):
    """what a left press of the Brush does (5761, 5768, 5822): 'shrink' (Ctrl+Alt, not orbit), 'move' (no key).
    Fork.6 (the owner's 3ds Max keys, brush.anchorDragKey, checked before this): Ctrl alone drags the radius and Shift
    alone the hardness. Ctrl+Shift brushes handles, Ctrl+Shift+Alt inflates and Shift+Alt smooths.
    Single modifiers return None for adjustments or navigation."""
    if shift and ctrl and alt:
        return 'inflate'
    if ctrl and alt:
        return 'shrink'
    if shift and ctrl:
        return 'handles'
    if shift and alt:
        return 'smooth'
    if alt or ctrl or shift:
        return None
    return 'move'


def _ringAnchors(P):
    return {a for c in P.curves() if c.ring for a in c.anchors}


def brushAnchors(P, sel_items, anchor_list):
    """port of brushAnchors (hair-modeler.clean.html:8918): with curves (or a NURBS disc) selected the brush works only on
    their anchors; else on every anchor shown but a disc's rings. `anchor_list`: S.anchorList (edit.anchorList)"""
    items = [it for it in (P.items.get(i) for i in sel_items) if it is not None]
    sc = [it for it in items if it.type == 'curve']
    discs = [g for g in items if getattr(g, 'kind', None) == 'disc']
    if not sc and not discs:
        ring = _ringAnchors(P)
        return [a for a in anchor_list if a not in ring]
    keep = set()
    for c in sc:
        keep.update(c.anchors)
    for g in discs:
        for c in discRings(P, g):
            keep.update(c.anchors)
    return [a for a in anchor_list if a in keep]


NOTHING_TO_LIMIT = {'GROUP': 'Brush: nothing selected for Selected Groups (select a group, a curve or an anchor first)',
                    'ANCHORS': 'Brush: no anchors selected for Selected Anchors'}   # (fork.8)


def _nearestGroup(P, it):
    p = P.parentOf(it)
    while p is not None and p.type != 'group':
        p = P.parentOf(p)
    return p


def selectionAnchors(P, sel_items, sel_anchors, anchor_list):
    """fork.11, Affect: Selection: brushAnchors (selected curves or a NURBS disc: their anchors; nothing selected: every
    anchor shown), and the selected walls and anchors limit it too: a wall gives its two curves' anchors, a selected
    anchor itself. With walls or anchors selected the stroke moves only what the selection holds (curves, discs,
    walls, anchors together), never every anchor"""
    items = [it for it in (P.items.get(i) for i in sel_items) if it is not None]
    walls = [it for it in items if it.type == 'surface']
    if not walls and not sel_anchors:
        return brushAnchors(P, sel_items, anchor_list)
    keep = set(sel_anchors)
    for it in items:
        if it.type == 'curve':
            keep.update(a.id for a in it.anchors)
        elif getattr(it, 'kind', None) == 'disc':
            for c in discRings(P, it):
                keep.update(a.id for a in c.anchors)
    for w in walls:
        for cid in (w.a, w.b):
            c = P.items.get(cid)
            if c is not None and c.type == 'curve':
                keep.update(a.id for a in c.anchors)
    return [a for a in anchor_list if a.id in keep]


def limitAnchors(P, limit, sel_items, sel_anchors, anchor_list):
    """fork.8, the Brush's Affect: which anchors of `anchor_list` (edit.anchorList, the ones on screen) the stroke may
    move. 'SELECTION': selectionAnchors (the original's brushAnchors, fork.11: walls and anchors too). 'GROUP': every anchor of every curve in the groups of the
    selection, nested groups too: a selected group itself, else the nearest group above a selected item or above a
    curve holding a selected anchor (an item outside any group: its own curves). 'ANCHORS': the selected anchors only.
    GROUP and ANCHORS give [] when nothing fits (they never fall back to every anchor). 'ALL' (fork.13, the owner's
    request): the selection is ignored, every anchor of `anchor_list` moves but a NURBS disc's ring anchors (as
    brushAnchors with nothing selected); `anchor_list` is what the viewport shows, so a curve a group's Auto mode hides
    stays out. SELECTED gives only the selection's anchors, never the fallback to every anchor."""
    if limit == 'ALL':                                              # fork.13: every anchor shown, whatever is selected
        ring = _ringAnchors(P)
        return [a for a in anchor_list if a not in ring]
    if limit == 'ANCHORS':
        asel = set(sel_anchors)
        return [a for a in anchor_list if a.id in asel]
    if limit == SELECTED:
        if not sel_anchors and not any(it.type in ('curve', 'surface') or getattr(it, 'kind', None) == 'disc'
                                       for it in (P.items.get(i) for i in sel_items) if it is not None):
            return []
        return selectionAnchors(P, sel_items, sel_anchors, anchor_list)
    if limit != 'GROUP':
        return selectionAnchors(P, sel_items, sel_anchors, anchor_list)
    groups = {}; loose = []
    for iid in sel_items:
        it = P.items.get(iid)
        if it is None or it.type == 'head':
            continue
        g = it if it.type == 'group' else _nearestGroup(P, it)
        if g is not None:
            groups[g.id] = g
        else:
            loose.append(it)
    if sel_anchors:
        asel = set(sel_anchors)
        for c in P.curves():
            if any(a.id in asel for a in c.anchors):
                g = _nearestGroup(P, c)
                if g is not None:
                    groups[g.id] = g
                else:
                    loose.append(c)
    keep = set()
    for g in groups.values():
        for c in curvesIn(P, g):
            keep.update(a.id for a in c.anchors)
    for it in loose:
        if it.type == 'curve':
            keep.update(a.id for a in it.anchors)
        else:
            for cid in (getattr(it, 'a', None), getattr(it, 'b', None)):   # (a wall outside any group: its two curves)
                c = P.items.get(cid) if cid is not None else None
                if c is not None and c.type == 'curve':
                    keep.update(a.id for a in c.anchors)
    ring = _ringAnchors(P)
    return [a for a in anchor_list if a.id in keep and a not in ring]


def brushVisible(P, sel_items, sel_anchors, drawing=None, active_group=None):
    """the ids of the curves c.obj.visible says are on screen (syncVisuals 11945-11952, brushCenter3D's `near`): the hair
    curves their group's mode shows, and a disc's rings while the disc is"""
    out = {c.id for c in visibleCurves(shownCurves(P, sel_items, sel_anchors, drawing, active_group)[0], sel_items)}
    act = None
    for c in P.curves():
        if c.ring:
            d = P.items.get(c.ring)
            if d is None or not isVisible(P, d):
                continue
            if act is None:
                act = activeGroups(P, [i for i in sel_items if (it := P.items.get(i)) is None or isVisible(P, it)], sel_anchors, drawing, active_group)
                loose = looseCurveIds(P)
            if guidesShown(P, d, act, loose):
                out.add(c.id)
    return out


def anchorCurves(P):
    """curvesWith for every anchor at once: {anchor: its curves, in scene order}"""
    out = {}
    for c in P.curves():
        for a in c.anchors:
            cs = out.get(a)
            if cs is None:
                out[a] = [c]
            elif cs[-1] is not c:                                   # (a closed curve that lists an anchor twice: curvesWith has it once)
                cs.append(c)
    return out


def worldPerPixelAt(view, p, scale):
    """port of worldPerPixelAt (hair-modeler.clean.html:8923); `scale`: S.scale"""
    if view.ortho is not None:
        return view.ortho / view.H
    d = js_max(p.clone().sub(view.cam_pos).dot(view.cam_dir), scale * 1e-3)
    return 2 * d * view.tan_half / view.H


def brushCenter3D(P, view, m, R, anchors, shown, near_px=NEAR_PX):
    """port of brushCenter3D (hair-modeler.clean.html:8930): the 3D point the brush touches: the front-most thing under the
    cursor, a nearer curve within near_px of it, else the nearest anchor under the circle. `anchors`: brushAnchors.
    Returns a new point, or None."""
    best = None; bd = float('inf')
    h = view.hit(m) if view.hit is not None else None
    if h is not None:
        best = h[0].clone(); bd = h[1]
    x = m[0]; y = m[1]; cam = view.cam_pos; screen = view.screen
    if view.near is not None:
        samples = view.near(m, near_px)
    else:
        samples = (s for c in P.curves() if c.id in shown for s in c.samples)
    for s in samples:
        q = screen(s.p)
        if q is None or q[2] > 1 or hypot(q[0] - x, q[1] - y) > near_px:
            continue
        d = s.p.distanceTo(cam)
        if d < bd:
            bd = d; best = s.p.clone()
    if best is None:
        for a in anchors:
            q = screen(a.pos)
            if q is None or q[2] > 1 or hypot(q[0] - x, q[1] - y) > R:
                continue
            d = a.pos.distanceTo(cam)
            if d < bd:
                bd = d; best = a.pos.clone()
    return best


def brushCapture(P, view, m, R, hard, mode, anchors, shown, scale, near_px=NEAR_PX):
    """port of brushCapture (hair-modeler.clean.html:8938): [(anchor, weight)] under the brush"""
    out = []
    if mode != SURFACE:
        x = m[0]; y = m[1]; screen = view.screen
        far = R * R * 1.0001                                        # (past this squared the anchor is out whatever the hypot rounds to)
        for a in anchors:
            s = screen(a.pos)
            if s is None:
                continue
            dx = s[0] - x; dy = s[1] - y
            if dx * dx + dy * dy > far:
                continue
            d = hypot(dx, dy)
            if d < R and s[2] < 1:
                out.append((a, brushWeight(d, R, hard)))
        return out
    c = brushCenter3D(P, view, m, R, anchors, shown, near_px)
    if c is None:
        return out
    Rw = R * worldPerPixelAt(view, c, scale)
    for a in anchors:
        d = a.pos.distanceTo(c) / Rw * R
        if d < R:
            out.append((a, brushWeight(d, R, hard)))
    return out


def _marked(st, anchors):
    """markAnchorsDirty (1504) over st.through: the curves through the anchors, and the curves touching those"""
    dirty = {}
    for a in anchors:
        for c in st.through[a]:
            dirty[c] = True
    for c in list(dirty):
        for b in c.anchors:
            for k in st.through[b]:
                dirty[k] = True
    return list(dirty)


def _capture(P, view, m, st):
    return brushCapture(P, view, m, st.R, st.hard, st.mode, st.anchors, st.shown, st.scale, NEAR_PX * st.px)


def smoothStep(P, view, m, st):
    """port of smoothStep (hair-modeler.clean.html:8947): Shift+Alt + brush — every anchor under the brush moves towards the
    middle of its neighbours on each curve through it (curve ends stay, rings wrap around). Returns whether one moved."""
    moves = []
    for a, w in _capture(P, view, m, st):
        t = V3(); n = 0
        for c in st.through[a]:
            cs = c.anchors
            k = cs.index(a); L = len(cs)
            if not c.closed and (k <= 0 or k >= L - 1):
                continue
            t.add(cs[(k + L - 1) % L].pos).add(cs[(k + 1) % L].pos); n += 2
        if n:
            moves.append((a, t.divideScalar(n), w * SMOOTH_SHARE))
    pre = {a: a.pos.clone() for a, _t, _w in moves} if st.mirror is not None else None
    for a, t, w in moves:
        a.pos.lerp(t, w)
    if moves:
        followed = mirrorFollow(st.mirror, pre) if pre is not None else []
        moved = [x[0] for x in moves] + followed
        if st.follow is not None:
            handlefollow.follow(st.follow, moved)
        for c in _marked(st, moved):
            c.dirty = True
        P.rev += 1
        st.moved = True
    return bool(moves)


def startStroke(P, view, m, op, R, hard, mode, anchors, shown, scale, px=1, mirror=None, follow=False):
    """the press (5761, 5822): `op` from anchorOp except 'handles', `anchors`: brushAnchors, `shown`: brushVisible, `px`: the
    viewport's pixels per pixel of the original (the UI scale). Returns the Stroke; a smooth press has moved its first
    step already (startBrush 9050). Fork.14: `mirror`, a MirrorMap (mirrorMap) when the Brush's Mirror is on: every
    step moves the mirror partners too (mirrorFollow)"""
    st = Stroke('brushSmooth' if op == 'smooth' else 'brush' if op == 'move' else 'inflate', anchors, anchorCurves(P), shown, R, hard, mode, scale, px)
    st.mirror = mirror
    if follow:                                                      # fork.28: smoothStep already moves at the press
        st.follow = handlefollow.begin(P, st.through)
    if op == 'smooth':
        smoothStep(P, view, m, st)
        return st
    if op == 'move':
        _startBrush(P, view, m, st)
    else:
        _startInflate(P, view, m, st, 1 if op == 'inflate' else -1)
    cap = [x[0] for x in st.cap]
    if mirror is not None:
        cap += [b for a in cap if (b := partnerOf(mirror, a)) is not None and b is not a]
    st.dirty = _marked(st, cap)
    return st


def _startBrush(P, view, m, st):
    # port of startBrush (hair-modeler.clean.html:9050), the plain drag
    n = st.n = view.cam_dir.clone()
    ray = view.ray(m)
    st.cap = [(a, w, a.pos.clone(), planeHit(ray, a.pos, n)) for a, w in _capture(P, view, m, st)]


def _startInflate(P, view, m, st, sign):
    # port of startInflate (hair-modeler.clean.html:8965): Ctrl+Shift+Alt + brush, inflate (sign 1), Ctrl+Alt, shrink (sign -1). Every
    # anchor under the brush is scaled away from / towards the middle of its lock's cross-section there: the average of
    # the nearest points of all curves of the lock. Curves outside locks and the shared tip stay.
    lockOf = {}
    for ids in surfaceComponents(P):
        for i in ids:
            lockOf[i] = ids
    cap = []
    for a, w in _capture(P, view, m, st):
        c = next((x for x in st.through[a] if x.id in lockOf), None)
        if c is None:
            continue
        cen = V3(); n = 0
        for i in lockOf[c.id]:
            o = P.items.get(i)
            if o is None or not o.samples:
                continue
            best = None; bd = float('inf')
            for s in o.samples:
                d = s.p.distanceToSquared(a.pos)
                if d < bd:
                    bd = d; best = s.p
            cen.add(best); n += 1
        if n >= 2:
            cap.append((a, w, a.pos.clone(), cen.divideScalar(n)))
    st.cap = cap; st.sign = sign; st.last = m


def moveStroke(P, view, m, st):
    """a move of the stroke (the cases 'brush', 'brushSmooth', 'inflate' of pointermove, 5938-5953). Returns whether
    something moved."""
    if st.type == 'brushSmooth':
        return smoothStep(P, view, m, st)
    pre = {x[0]: x[0].pos.clone() for x in st.cap} if st.mirror is not None else None
    if st.type == 'brush':
        ray = view.ray(m); n = st.n; cap = st.cap
        for a, w, start, hit0 in cap:
            h = planeHit(ray, start, n)
            if h is not None and hit0 is not None:
                a.pos.copy(start).addScaledVector(h.sub(hit0), w)
    else:
        # the longer the stroke, the stronger: Ctrl+Shift+Alt fatter, Ctrl+Alt thinner
        st.dist += hypot(m[0] - st.last[0], m[1] - st.last[1]) / st.px; st.last = m
        s = 1 + st.dist / STROKE_PX if st.sign > 0 else js_max(0, 1 - st.dist / STROKE_PX)
        for a, w, start, cen in st.cap:
            a.pos.copy(cen).addScaledVector(start.clone().sub(cen), 1 + (s - 1) * w)
    if not st.cap:
        return False
    followed = mirrorFollow(st.mirror, pre) if pre is not None else []
    if st.follow is not None:
        handlefollow.follow(st.follow, [x[0] for x in st.cap] + followed)
    for c in st.dirty:
        c.dirty = True
    P.rev += 1
    st.moved = True
    return True


def onSync(st):
    """Fork.28: follow anchors moved by a sync before its next rebuild."""
    if st.follow is None:
        return None

    def update(moved):
        handlefollow.follow(st.follow, moved)
    return update


# ---- fork.14 (the owner's request): the Brush's Mirror ----
# Painting one side moves the mirror partner of every anchor the stroke moves: the anchor nearest the moved anchor's
# mirror image across the plane through the head center (S.center) on the chosen axis, within MIRROR_TOL of S.scale.
# So it works on curves that are not mirrored live: the halves an Apply Symmetry made real, curves drawn symmetric by
# hand. (A group's live Symmetry already follows its real half; a symmetric crown's pairs follow with live._drag_sync.)
# Pairs are mutual (each the anchor nearest the other's image); an anchor nearer its own image than any other lies on
# the plane: it keeps its place on the axis and slides in the plane. A partner moves whatever the Affect, shown or hidden (not a NURBS disc's ring anchor).

MIRROR_TOL = 0.005                                                  # the partner's search radius, a share of S.scale


def mirrorTol(P):
    """the distance within which an anchor is the mirror partner of another, never under convert.planeEps"""
    return js_max(P.S.scale * MIRROR_TOL, P.S.scale * 1e-4)


@dataclass(eq=False)
class MirrorMap:
    """the anchors as the press found them, in cells of `tol`: partnerOf looks up the start places (a stroke moves
    them; the pairs stay as they were)"""
    axis: str
    c0: float
    tol: float
    cells: dict
    start: dict
    found: dict = field(default_factory=dict)
    near: dict = field(default_factory=dict)


def _cell(tol, x, y, z):
    return (int(x // tol), int(y // tol), int(z // tol))


def mirrorMap(P, axis='x'):
    """the MirrorMap of a stroke: every anchor of a curve but a NURBS disc's rings"""
    tol = mirrorTol(P); ring = _ringAnchors(P)
    cells = {}; start = {}
    for c in P.curves():
        if c.ring:
            continue
        for a in c.anchors:
            if a in start or a in ring:
                continue
            p = (a.pos.x, a.pos.y, a.pos.z)
            start[a] = p
            cells.setdefault(_cell(tol, *p), []).append(a)
    return MirrorMap(axis, getattr(P.S.center, axis), tol, cells, start)


def mirrorPoint(mm, p):
    """(x, y, z) mirrored across the map's plane"""
    k = 'xyz'.index(mm.axis)
    q = list(p); q[k] = 2 * mm.c0 - q[k]
    return tuple(q)


def _nearest(mm, a):
    """the anchor nearest a's mirror image within mm.tol, a itself among them (its image's distance to it), or None"""
    if a in mm.near:
        return mm.near[a]
    p = mm.start.get(a); b = None
    if p is not None:
        q = mirrorPoint(mm, p); t = mm.tol
        bd = sum((u - v) ** 2 for u, v in zip(p, q))
        if bd <= t * t:
            b = a
        else:
            bd = t * t
        i, j, k = _cell(t, *q)
        for di in (-1, 0, 1):
            for dj in (-1, 0, 1):
                for dk in (-1, 0, 1):
                    for o in mm.cells.get((i + di, j + dj, k + dk), ()):
                        if o is a:
                            continue
                        r = mm.start[o]
                        d = (r[0] - q[0]) ** 2 + (r[1] - q[1]) ** 2 + (r[2] - q[2]) ** 2
                        if d < bd:
                            bd = d; b = o
    mm.near[a] = b
    return b


def partnerOf(mm, a):
    """a's mirror partner: another anchor when each is the other's nearest to its mirror image (_nearest: within
    mm.tol, the anchor itself counting); a itself when it is its own nearest (an anchor on the plane: two anchors close
    to the plane but apart are a pair, not two plane anchors) or when its nearest is not mutual but its image is
    within mm.tol of it; else None (no anchor there; one the press did not know: a ring's)"""
    if a in mm.found:
        return mm.found[a]
    b = _nearest(mm, a)
    if b is not None and b is not a and _nearest(mm, b) is not a:   # (not mutual: never two anchors on one partner)
        p = mm.start[a]; q = mirrorPoint(mm, p)
        b = a if sum((u - v) ** 2 for u, v in zip(p, q)) <= mm.tol * mm.tol else None
    mm.found[a] = b
    return b


def mirrorWarnings(mm, targets, visible):
    """Warn only for brush targets. Affect limits the stroke, not mirrorFollow's partners."""
    shown = set(visible)
    warnings = []
    for source in dict.fromkeys(targets):
        if source not in mm.start:  # mirrorMap excludes ring anchors, even on a shared curve.
            continue
        partner = partnerOf(mm, source)
        if partner is None:
            warnings.append(('MISSING', source, None))
        elif partner is not source and partner not in shown:
            warnings.append(('HIDDEN', source, partner))
    return warnings


def _flip(d, axis):
    setattr(d, axis, -getattr(d, axis))
    return d


def mirrorFollow(mm, pre):
    """after a step moved the anchors of `pre` ({anchor: its place before the step}): each one's partner moves by the
    mirrored step. Both of a pair moved (both under the circle): each gets the mean of its own step and its partner's
    mirrored, so a pair that was symmetric stays so. An anchor on the plane keeps its coordinate on the axis. A partner
    two moved anchors share follows the first. Returns the partners moved that were not in `pre`."""
    ax = mm.axis; done = set(); out = []
    for a, p0 in pre.items():
        if a in done:
            continue
        done.add(a)
        b = partnerOf(mm, a)
        if b is a:
            setattr(a.pos, ax, getattr(p0, ax))
            continue
        if b is None or b in done:
            continue
        done.add(b)
        da = a.pos.clone().sub(p0)
        q0 = pre.get(b)
        if q0 is None:
            b.pos.add(_flip(da, ax)); out.append(b)
            continue
        db = b.pos.clone().sub(q0)
        a.pos.copy(p0).addScaledVector(da.clone().add(_flip(db.clone(), ax)), 0.5)
        b.pos.copy(q0).addScaledVector(db.add(_flip(da, ax)), 0.5)
    return out


def mirrorCursor(view, m, center, axis):
    """the screen point of the mirrored circle (the Brush's Mirror): the cursor's ray meets the plane through the
    head center facing the camera, that point mirrored across the axis' plane and projected; None when it does not
    project or lands on the cursor itself (the plane seen edge-on: nothing else to show)"""
    ray = view.ray(m)
    p = planeHit(ray, center, view.cam_dir) if ray is not None else None
    if p is None:
        return None
    setattr(p, axis, 2 * getattr(center, axis) - getattr(p, axis))
    q = view.screen(p)
    if q is None or hypot(q[0] - m[0], q[1] - m[1]) < 1:
        return None
    return q[0], q[1]
