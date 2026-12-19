# SPDX-License-Identifier: GPL-3.0-or-later
"""fork.39: the anchor Brush on the anchors of the strand curves shown (strands.py), beside the main curves' anchors
(core/anchorbrush.py). No bpy: the unit tests run it as it is.

Each strand anchor is a Point with a .pos, so the core's capture (Screen / Surface, Radius, Hardness), the drag's step
and the Mirror's pairs (mirrorFollow) read it as an anchor. The places are written back as the strand curve's
adjustments through strand_edit.Edit, as a G drag writes them: one Edit per modifier holds the stroke's start, the
closed curve's fixed tip stays, and the rows the stroke never touched keep their values (so they follow the main curve).

A touched anchor goes where the brush puts it, whatever the main curve under it does in the same stroke: its
adjustment is read in the axes the main curve gives now (the curve rebuilt first when the stroke moved it), so a
strand anchor and the main anchors under the circle move by the same step instead of the strand anchor moving twice.
Smooth (Shift+Alt) pulls each strand anchor under the circle towards the middle of its neighbours on the strand curve
(the root for the first one; the tip stays, as a curve's end). Inflate and shrink scale about the lock's centre line,
which is where the strand curve lies: they leave it alone, as does the Handles target."""
from dataclasses import dataclass

from ..core import anchorbrush as AB, curves as CM, tube as TB, tubesub as SUB
from ..core.brush import brushWeight
from ..core.edit import isVisible, planeHit
from ..core.vec3 import V3
from .strand_edit import Edit

KINDS = {'move': 'brush', 'smooth': 'brushSmooth'}                  # the presses that move strand anchors (AB.anchorOp)


@dataclass(eq=False)
class Point:
    """a strand anchor as the brush reads it: .pos is its place in the model, `tube` its Tube, `sid` its local id"""
    pos: object
    tube: object
    sid: int


class Tube:
    """one modifier's strand curve through a stroke"""

    def __init__(self, P, t, c, S):
        self.t, self.c = t, c
        self.edit = Edit(P, t, c, list(S.at))                       # (ValueError: no strand curve or no anchors)
        self.order = [r[0] for r in SUB.rows(t.p) if r[0] in S.at]  # (by share: the root's side first)
        self.pts = {sid: Point(S.at[sid].clone(), self, sid) for sid in self.order}
        self.root = S.line[0].clone()
        self.samples = None                                         # the main curve's samples the axes were read on
        self.axes = None                                            # {sid: (base, (N, B, T))}
        self.touched = set()

    def movable(self, sid):
        return sid in self.pts and sid not in self.edit.fixed

    def axes_now(self, P):
        """the axes of the main curve as it is now (rebuilt first when the main brush moved it): read again only when
        its samples changed"""
        c = self.c
        if c.dirty:
            CM.rebuildCurve(P, c)
        if self.axes is None or c.samples is not self.samples:
            got = TB.strandAxes(P, self.t, c)
            if got is None:
                return None
            base, frame, root = got
            self.axes = {i: (base[i], frame[i]) for i in base}
            self.root = root.clone()
            self.samples = c.samples
        return self.axes

    def read(self, P):
        """the places drawn now (Strand.at: the base moved by the stored adjustment) from the axes and the rows"""
        axes = self.axes_now(P)
        if axes is None:
            return False
        on = SUB.on(self.t.p)
        for aid, _t, n, b, u in SUB.rows(self.t.p):
            pt = self.pts.get(aid)
            if pt is None or aid not in axes:
                continue
            base, (N, B, T) = axes[aid]
            pt.pos.copy(base)
            if on and aid not in self.edit.fixed and (n or b or u):
                pt.pos.addScaledVector(N, n).addScaledVector(B, b).addScaledVector(T, u)
        return True


@dataclass(eq=False)
class Stroke:
    type: str
    tubes: dict
    points: list
    main: list
    shown: set
    R: float
    hard: float
    mode: str
    scale: float
    px: float = 1
    cap: list = None
    n: object = None
    mirror: object = None
    moved: bool = False


def main_selected(P, sel):
    """whether the selection limits the main anchors under Selection (AB.selectionAnchors: anchors, curves, walls or a
    NURBS disc selected), rather than falling back to every anchor shown (a modifier or an Extra alone; a group alone
    shows no strand curve: strands.shown)"""
    return bool(sel.anchors) or any(it.type in ('curve', 'surface') or getattr(it, 'kind', None) == 'disc'
                                    for it in (P.items.get(i) for i in sel.items) if it is not None)


def _limited(P, t, c, sel, limit):
    if limit == 'ALL':
        return True
    if limit == 'SELECTION':                                        # (strand anchors selected: targets() takes those alone)
        return not main_selected(P, sel)
    if limit == 'GROUP':                                            # (as the main anchors: the groups of the selection; a lock
        if AB.limitAnchors(P, 'GROUP', sel.items, sel.anchors, c.anchors):   # outside any group, selected itself: its own)
            return True
        return t.id in sel.items and AB._nearestGroup(P, t) is None
    return False


def targets(P, shown, sel, limit):
    """[(t, c, S, ids)]: the anchors of the strand curves `shown` (strands.shown) the Affect lets the stroke move, as
    the main anchors' rules go. Selection: the selected strand anchors when some are selected (the main anchors then
    stay: brush.anchor_limit); nothing of the strand curves when main anchors, curves, walls or a disc are selected;
    with only the Profile modifier or an Extra selected, every strand anchor shown. All: every strand anchor shown.
    Selected Anchors: the selected strand anchors. Selected Groups: a strand curve whose main curve is in the groups of
    the selection. A strand curve whose adjustments are off is left out (G refuses it too)."""
    out = []
    for t, c, S in shown:
        if not SUB.on(t.p) or not S.at:
            continue
        if limit == 'ANCHORS' or (limit == 'SELECTION' and sel.strand):
            ids = [i for i in sel.strand_ids if i in S.at] if sel.strand and sel.strand[0] == t.id else []
        else:
            ids = list(S.at) if _limited(P, t, c, sel, limit) else []
        if ids:
            out.append((t, c, S, ids))
    return out


def _box(c):
    """the box of a curve's samples (lo, hi), or None"""
    if not c.samples:
        return None
    xs = [q.p.x for q in c.samples]; ys = [q.p.y for q in c.samples]; zs = [q.p.z for q in c.samples]
    return (min(xs), min(ys), min(zs)), (max(xs), max(ys), max(zs))


def _out(box, p):
    """how far p lies outside the box"""
    lo, hi = box
    d = [max(lo[k] - v, 0.0, v - hi[k]) for k, v in enumerate(p)]
    return (d[0] * d[0] + d[1] * d[1] + d[2] * d[2]) ** 0.5


def _all_strands(P, tubes, axis):
    """the Tubes the Mirror may reach: the stroke's, and the other strand curves (shown or not, as the main anchors'
    partners) whose main curve lies near the mirror image of a stroke's strand anchor. A partner lies as far from its
    own main curve as the anchor it mirrors from its (Apply Symmetry mirrors both), so the box of the curve's samples
    grown by the stroke's farthest strand anchor (and the pairing distance) holds every partner; the others are never
    read (no strand curve made for them)"""
    out = dict(tubes)
    k = 'xyz'.index(axis); c0 = getattr(P.S.center, axis)
    images = []; reach = 0.0
    for tube in tubes.values():
        box = _box(tube.c)
        for pt in tube.pts.values():
            p = [pt.pos.x, pt.pos.y, pt.pos.z]
            if box is not None:
                reach = max(reach, _out(box, p))
            p[k] = 2 * c0 - p[k]
            images.append(p)
    if not images:
        return out
    reach += 2 * AB.mirrorTol(P)
    for t in P.tubes():
        if t.id in out or not SUB.on(t.p) or not SUB.rows(t.p) or not isVisible(P, t):
            continue
        c = P.items.get(t.src)
        if c is None or c.type != 'curve':
            continue
        if c.dirty:
            CM.rebuildCurve(P, c)
        box = _box(c)
        if box is None or not any(_out(box, q) <= reach for q in images):
            continue
        S = TB.strand(P, t, c)
        if S is None or not S.at:
            continue
        try:
            out[t.id] = Tube(P, t, c, S)
        except ValueError:
            continue
    return out


def mirror_map(P, tubes, axis):
    """AB.MirrorMap over strand anchors alone (a strand anchor pairs with a strand anchor, never with a main one): the
    strand curve of the copy Apply Symmetry made is the mirror image of the original's"""
    tol = AB.mirrorTol(P)
    cells = {}; start = {}
    for tube in tubes.values():
        for sid, pt in tube.pts.items():
            if not tube.movable(sid):
                continue
            p = (pt.pos.x, pt.pos.y, pt.pos.z)
            start[pt] = p
            cells.setdefault(AB._cell(tol, *p), []).append(pt)
    return AB.MirrorMap(axis, getattr(P.S.center, axis), tol, cells, start)


def prepare(P, how, tg, R, hard, mode, main, shown, scale, px=1, mirror=None):
    """the press, before the main anchors' stroke starts (a smooth press moves them at once, and the places, the
    strand curves and the Mirror's pairs are read as they were before it): the Stroke, or None when the press does not
    move strand anchors (inflate, shrink, handles) or none may move. `main`: the main anchors the stroke works on
    (Surface: what the circle touches is read with them), `shown`: the curves on screen (AB.brushVisible), `tg`:
    targets(), `mirror`: the Mirror's axis ('x', 'y', 'z') or None. begin() follows the main anchors' press"""
    kind = KINDS.get(how)
    if kind is None or not tg:
        return None
    tubes = {}; points = []
    for t, c, S, ids in tg:
        try:
            tube = Tube(P, t, c, S)
        except ValueError:
            continue
        tubes[t.id] = tube
        points += [tube.pts[i] for i in ids if tube.movable(i)]
    if not points:
        return None
    st = Stroke(kind, tubes, points, list(main), shown, R, hard, mode, scale, px)
    if mirror is not None:
        st.tubes = _all_strands(P, tubes, mirror)
        st.mirror = mirror_map(P, st.tubes, mirror)
    return st


def begin(P, view, m, st):
    """the press, after the main anchors' (AB.startStroke): a smooth press moves its first step (as smoothStep at the
    press), a drag captures what is under the circle. Returns st"""
    if st is None:
        return None
    if st.type == 'brushSmooth':
        _smooth(P, view, m, st)
        return st
    st.n = view.cam_dir.clone()
    ray = view.ray(m)
    st.cap = [(a, w, a.pos.clone(), planeHit(ray, a.pos, st.n)) for a, w in capture(P, view, m, st)]
    return st


def start(P, view, m, how, R, hard, mode, main, shown, scale, px, tg, mirror=None):
    """prepare() and begin() at once, for a stroke without main anchors moving at its press"""
    return begin(P, view, m, prepare(P, how, tg, R, hard, mode, main, shown, scale, px, mirror))


def capture(P, view, m, st):
    """[(Point, weight)] under the circle, as AB.brushCapture: Screen by the pixels, Surface around the point the
    circle touches (read with the main anchors and the strand anchors together)"""
    if st.mode != AB.SURFACE:
        return AB.brushCapture(P, view, m, st.R, st.hard, AB.SCREEN, st.points, st.shown, st.scale)
    c = AB.brushCenter3D(P, view, m, st.R, [*st.main, *st.points], st.shown, AB.NEAR_PX * st.px)
    if c is None:
        return []
    Rw = st.R * AB.worldPerPixelAt(view, c, st.scale)
    out = []
    for a in st.points:
        d = a.pos.distanceTo(c) / Rw * st.R
        if d < st.R:
            out.append((a, brushWeight(d, st.R, st.hard)))
    return out


def _smooth(P, view, m, st):
    for tube in st.tubes.values():                                  # (the places drawn now: the last step, the main curve's)
        tube.read(P)
    moves = []
    for a, w in capture(P, view, m, st):
        tube = a.tube; k = tube.order.index(a.sid)
        if k + 1 >= len(tube.order):                                # (the tip: the curve's end stays)
            continue
        prev = tube.root if k == 0 else tube.pts[tube.order[k - 1]].pos
        mid = V3().add(prev).add(tube.pts[tube.order[k + 1]].pos).divideScalar(2)
        moves.append((a, mid, w * AB.SMOOTH_SHARE))
    if not moves:
        return False
    pre = {a: a.pos.clone() for a, _t, _w in moves} if st.mirror is not None else None
    for a, mid, w in moves:
        a.pos.lerp(mid, w)
    moved = [x[0] for x in moves]
    if pre is not None:
        moved += AB.mirrorFollow(st.mirror, pre)
    return _write(P, st, moved)


def move(P, view, m, st):
    """a move of the stroke, after the main anchors' (AB.moveStroke): whether a strand anchor moved"""
    if st.type == 'brushSmooth':
        return _smooth(P, view, m, st)
    if not st.cap:
        return False
    pre = {x[0]: x[0].pos.clone() for x in st.cap} if st.mirror is not None else None
    ray = view.ray(m)
    for a, w, p0, hit0 in st.cap:
        h = planeHit(ray, p0, st.n)
        if h is not None and hit0 is not None:
            a.pos.copy(p0).addScaledVector(h.sub(hit0), w)
    moved = [x[0] for x in st.cap]
    if pre is not None:
        moved += AB.mirrorFollow(st.mirror, pre)
    return _write(P, st, moved)


def _write(P, st, moved):
    """each modifier a step moved: every anchor the stroke touched so far put at its place, read in the main curve's
    axes of now (rebuilt first when the main brush moved that curve)"""
    tubes = {}
    for a in moved:
        if a.tube.movable(a.sid):
            a.tube.touched.add(a.sid)
            tubes[a.tube.t.id] = a.tube
    for tube in tubes.values():
        axes = tube.axes_now(P)                                     # (the touched places stay where the brush put them)
        if axes is not None:
            tube.edit.place({i: tube.pts[i].pos for i in tube.touched}, axes)
    if tubes:
        st.moved = True
    return bool(tubes)
