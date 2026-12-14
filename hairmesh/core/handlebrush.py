# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Nemy131 (HairMesh fork)
# Fork (Nemy131/hairmesh): this module is an addition of the fork, not part of HairMesh 1.2.0.
"""(fork.25) The Brush's Handles target. Capture tips once, freeze on the first drag, then work from the press."""
from dataclasses import dataclass, field
from math import cos, hypot, radians

from . import anchorbrush as AB, handleedit as HE
from .brush import brushWeight
from .edit import planeHit
from .vec3 import V3

ALIGNED_COS = cos(radians(1))


def handleTargets(P, anchors, shown_ids):
    """One tip per visible segment at an editable anchor. A zero-length handle has no direction to brush."""
    out = []
    eps = 1e-9 * P.S.scale
    for a in anchors:
        tips = HE.handles_of(P, a)                                  # includes can_edit
        if not tips:
            continue
        # The first holder of a welded trunk may be hidden.
        visible = {nb for h in HE.holders(P, a) if h.id in shown_ids
                   for nb in HE._sides(h, a).values() if nb is not None}
        out.extend(hd for hd in tips if hd.nb in visible and hd.pos.distanceTo(a.pos) > eps)
    return out


class HandleCache:
    project = None
    key = None
    batch = None

    def get(self, P, anchors, shown, selection=None, nearby=None, batch=None):
        """(fork.25) Fill nearby anchors lazily. The press asks for all tips, including long handles.
        Reuse those tips through the drag except at the batch, then refresh automatic neighbours on release."""
        key = (P.gen, selection, tuple(a.id for a in anchors), frozenset(shown))
        if (P is not self.project or key != self.key
                or (batch is None and (self.batch is not None or P.rev != self.rev))
                or any(P.anchors.get(a.id) is not a for a in self.by_anchor)):
            self.project = P                                        # (fork.25: undo may load a new project at the same revision)
            self.by_anchor = {}
            self.handles = None
            self.key = key
        elif batch is not None and (batch is not self.batch or P.rev != self.rev):
            for a in batch.anchors:
                self.by_anchor.pop(a, None)
            self.handles = None
        self.batch = batch
        self.rev = P.rev
        if nearby is None and self.handles is not None:
            return self.handles
        out = []
        for a in anchors:
            if nearby is not None and not nearby(a):
                continue
            if a not in self.by_anchor:
                self.by_anchor[a] = handleTargets(P, [a], shown)
            out.extend(self.by_anchor[a])
        if nearby is not None:
            return out
        self.handles = out
        return self.handles


def captureHandles(P, view, m, R, hard, mode, handles, anchors, shown, scale, near_px=AB.NEAR_PX):
    """The preview and the press use the same capture, strongest first, then nearest on screen."""
    if mode != AB.SURFACE:
        cap = AB.brushCapture(P, view, m, R, hard, mode, handles, shown, scale, near_px)
    else:
        c = AB.brushCenter3D(P, view, m, R, anchors, shown, near_px)
        if c is None:
            return []
        Rw = R * AB.worldPerPixelAt(view, c, scale)
        cap = []
        for hd in handles:
            d = hd.pos.distanceTo(c) / Rw * R
            if d < R:
                cap.append((hd, brushWeight(d, R, hard)))

    def priority(item):
        hd, w = item
        s = view.screen(hd.pos)
        d = hypot(s[0] - m[0], s[1] - m[1]) if s is not None else float('inf')
        return -w, d, hd.a.id, hd.nb.id
    return sorted(cap, key=priority)


@dataclass(eq=False)
class HStroke:
    drivers: list                                                   # [(Handle, weight, press tip, press plane hit)]
    n: V3
    mm: AB.MirrorMap | None
    axis: str | None
    press: tuple
    px: float
    batch: HE.Batch | None = None
    moved: bool = False
    followers: dict = field(default_factory=dict)                   # driver Handle -> mirror Handle at the press
    planar: set = field(default_factory=set)                        # segments lying in the mirror plane
    corners: set = field(default_factory=set)                       # (fork.25: preserve a Shift corner throughout the stroke)


def startHandleStroke(P, view, m, R, hard, mode, handles, anchors, shown, scale, px=1, mirror=None):
    n = view.cam_dir.clone(); ray = view.ray(m)
    cap = captureHandles(P, view, m, R, hard, mode, handles, anchors, shown, scale, AB.NEAR_PX * px)
    drivers = [(hd, w, hd.pos.clone(), planeHit(ray, hd.pos, n)) for hd, w in cap]
    st = HStroke(drivers, n, mirror, mirror.axis if mirror else None, m, px)
    if mirror is not None:
        tips = {}
        for hd, *_ in drivers:
            b = AB.partnerOf(mirror, hd.a); nb2 = AB.partnerOf(mirror, hd.nb)
            if b is None or nb2 is None:
                continue
            if b is hd.a and nb2 is hd.nb:
                st.planar.add(hd)
                continue
            if b not in tips:                                       # followers may be hidden or outside Affect
                tips[b] = {h.nb: h for h in HE.handles_of(P, b)}
            if nb2 in tips[b]:
                st.followers[hd] = tips[b][nb2]
    return st


def _flip(delta, axis):
    d = delta.clone()
    setattr(d, axis, -getattr(d, axis))
    return d


def _corner(P, a, off0):
    """Compare the two offsets of each line at the press, never unrelated arms of a junction."""
    for h in HE.holders(P, a):
        if not HE.editable(h):
            continue
        u = off0.get((h.id, a.id, 'in'))
        v = off0.get((h.id, a.id, 'out'))
        if u is not None and v is not None and -u.dot(v) < ALIGNED_COS * u.length() * v.length():
            return True
    return False


def _writes(P, st, ray):
    base = {}; writes = {}

    def put(hd, start, delta, direct=False):
        a = hd.a; key = hd.nb.id
        sides = base.setdefault(a, {})
        if key in sides or (not direct and key in writes.get(a, ())):
            return
        sides[key] = start.clone().add(delta).sub(a.pos)
        # A second tip of this line follows the stronger one at its own length. Independent Y branches still drive.
        writes[a] = HE.line_writes(P, a, st.batch.off0, sides, corner=a in st.corners)

    for hd, w, start, hit0 in st.drivers:
        h = planeHit(ray, start, st.n)
        if h is None or hit0 is None:
            continue
        delta = h.sub(hit0).multiplyScalar(w)
        other = st.followers.get(hd)
        on_plane = other is not None and other.a is hd.a
        if hd in st.planar:
            setattr(delta, st.axis, 0)
        elif on_plane:                                              # two tips of one anchor mirror one another
            component = getattr(delta, st.axis)
            delta.set(0, 0, 0)
            setattr(delta, st.axis, component)
        put(hd, start, delta)
        if other is not None:
            put(other, other.pos, _flip(delta, st.axis), direct=on_plane)
    return writes


def moveHandleStroke(P, view, m, st, threshold_px):
    if not st.drivers:
        return False
    if st.batch is None:
        if hypot(m[0] - st.press[0], m[1] - st.press[1]) < threshold_px or m == st.press:
            return False
        xs = [hd.a for hd, *_ in st.drivers] + [hd.a for hd in st.followers.values()]
        st.batch = HE.begin_batch(P, xs)
        st.corners = {a for a in st.batch.anchors if _corner(P, a, st.batch.off0)}
    b = st.batch
    # Returning to the press restores even a corner or a slightly asymmetric pair exactly.
    writes = {} if m == st.press else _writes(P, st, view.ray(m))
    mirrors = {}
    for a in writes:
        pair = b.pairs.get(a.id)
        if pair is not None and pair[0] not in writes:
            mirrors.setdefault(pair[0], (a, pair))
    for x in b.anchors:
        if x in mirrors:
            a, pair = mirrors[x]
            HE.mirror_writes(P, a, pair, b.off0, writes[a])
        else:
            HE.apply_writes(P, b.off0, x, writes.get(x, {}))
    HE.mark(P, b)
    st.moved = True
    return True


def cancelHandleStroke(P, st):
    """A cut-short stroke only. Esc in the brush session commits, as for Anchors."""
    if st.batch is not None:
        HE.restore_batch(P, st.batch)
