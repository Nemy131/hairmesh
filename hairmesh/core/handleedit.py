# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Nemy131 (HairMesh fork)
# Fork (Nemy131/hairmesh): this module is an addition of the fork, not part of HairMesh 1.2.0.
"""Fork: drag the Bezier handles of an anchor in the viewport (as Blender's Bezier points, as a 3ds Max spline vertex).

HairMesh 1.2.0 never stores a handle: curveHandles derives them from the anchors, the neighbouring curves, the anchor's
Smoothness and the curve's Roundness and Smoothing, except the frozen offsets of c.ovr (anchor id -> in / out offset
from the anchor, times the anchor's smoothness). A handle edited here is such a frozen offset.

The first edit of an anchor FREEZES it (freeze): every handle any curve has at it is written to that curve's c.ovr as
it is now, the anchor's smoothness becomes 1 (the offsets are written for 1: the shape does not change) and a.man marks
it. From then on:
- moving the anchor carries its handles (offsets): the shape around it stays;
  since fork.28 Move and the Anchors Brush turn and stretch them by default (Handles Follow, core/handlefollow.py). With it off they are only carried.
- Smoothness leaves it (edit.smoothDrag / setSmooth skip a.man: the smoothness stays 1); Roundness and Smoothing never
  touch a frozen side (curves.roundAt only turns the automatic direction, the Smoothing skips c.ovr);
- Recalculate Handles (edit.autoHandles) drops the offsets and the mark: automatic again.
The file keeps s = 1 and the offsets, so HairMesh 1.2.0 opens it with the same shape (the mark, `hd`, is ignored there).

Which curve's handle: a handle is the control point at anchor `a` of the segment a -> nb (nb: the neighbouring anchor on
that side). Curves welded along that segment (a common trunk) share it: it is one handle, written to all of them, so
their shared stretch stays one curve. At a Y junction the host's two sides and the branch's end are three handles.

Aligned (the default, Max's Bezier): the opposite handle of the same curve turns to stay on one line, keeping its
length; a curve welded on one of the two segments and leaving the anchor by another (the fork of a trunk) turns its
other handle the same way. Corner (Shift, Max's Bezier Corner): only the dragged handle moves.

A symmetric crown: the pair of the anchor (crowntool._symCrowns) gets the mirrored handles.

Pure Python, no bpy: the operator (blender/ops_select.py) only turns the cursor into the dragged handle's position."""
from dataclasses import dataclass, field

from . import model as M
from .curves import curveHandles, markAnchorsDirty
from .js import index_of
from .vec3 import V3

SAME_PLACE = 1e-6                                                   # (of the head's scale) an anchor this near the mirror of another is its mirror


def _neighbour(h, i, side):
    """the anchor next to index i of curve h on `side` ('in' / 'out'), a closed curve wrapping; None at an open end"""
    A = h.anchors; n = len(A)
    if side == 'in':
        if i > 0:
            return A[i - 1]
        return A[n - 1] if h.closed and n > 2 else None
    if i < n - 1:
        return A[i + 1]
    return A[0] if h.closed and n > 2 else None


def _once(h, a):
    return sum(1 for x in h.anchors if x is a) == 1


def holders(P, a):
    """the curves whose handles at `a` are their own (a junction or edge curve copies those of the curves it runs along)"""
    return [h for h in P.anchor_curves().get(a.id, ()) if not h.junc and not h.path and len(h.anchors) >= 2]


def editable(h):
    """a curve whose handles the user edits here: a hair curve (a disc's ring, a crown's connector, a junction or an edge
    curve are shaped by their own rules)"""
    return not (h.ring or h.junc or h.conn or h.path) and len(h.anchors) >= 2


def can_edit(P, a):
    """whether the handles of `a` may be edited: not a disc's point, on at least one hair curve, and on every curve
    holding it once (a curve through the same anchor twice has no one handle there)"""
    hs = holders(P, a)
    if not hs or any(h.ring for h in hs) or any(not _once(h, a) for h in hs):
        return False
    return any(editable(h) for h in hs)


@dataclass(eq=False)
class Handle:
    a: M.Anchor                                                     # the anchor
    nb: M.Anchor                                                    # the neighbour the handle points to (its segment a -> nb)
    curve: M.Curve                                                  # the first curve with that segment
    side: str                                                       # 'in' / 'out' of `curve` at a
    pos: V3                                                         # where the handle is (the model's space)
    man: bool                                                       # the anchor's handles are frozen by hand


def handles_of(P, a):
    """the handles of anchor `a` the viewport shows and lets drag: one per neighbour on the hair curves through it (a
    welded trunk once); [] when they may not be edited"""
    if not can_edit(P, a):
        return []
    out = []; seen = set()
    for h in holders(P, a):
        if not editable(h):
            continue
        i = index_of(h.anchors, a); H = None
        for side in ('in', 'out'):
            nb = _neighbour(h, i, side)
            if nb is None or nb.id in seen:
                continue
            seen.add(nb.id)
            if H is None:
                H = curveHandles(P, h, i)
            out.append(Handle(a=a, nb=nb, curve=h, side=side, pos=(H['hin'] if side == 'in' else H['hout']).clone(), man=bool(a.man)))
    return out


def _set(h, a, side, off):
    o = h.ovr.get(a.id)
    if o is None:
        o = M.HandleOverride()
    if side == 'in':
        o.in_ = off
    else:
        o.out = off
    h.ovr[a.id] = o


def _get(h, a, side):
    o = h.ovr.get(a.id)
    if o is None:
        return None
    return o.in_ if side == 'in' else o.out


def freeze(P, a):
    """every handle at `a` (each curve holding it) into that curve's c.ovr as it is now, the smoothness 1, a.man: the shape
    stays exactly as it was. Returns the curves written."""
    vals = _freeze_values(P, a)
    _freeze(a, vals)
    markAnchorsDirty(P, [a])
    return list(dict.fromkeys(h for h, _s, _o in vals))


def _freeze_values(P, a):
    vals = []
    for h in holders(P, a):
        if not _once(h, a):
            continue
        i = index_of(h.anchors, a); H = curveHandles(P, h, i)
        for side in ('in', 'out'):
            if _neighbour(h, i, side) is not None:
                vals.append((h, side, (H['hin'] if side == 'in' else H['hout']).clone().sub(a.pos)))
    return vals


def _freeze(a, vals):
    a.smooth = 1; a.man = True
    for h, side, off in vals:
        _set(h, a, side, off)
        h.dirty = True


def _pair(P, a):
    """the symmetric crown's pair of `a` and how to map a's neighbours to the pair's: (b, {id: mirror id}, {ids that are
    their own mirror}, the crown's mirror plane (crowntool.symPlane), {ids of the crown's curves}), or None. An end of
    a crown curve attached to a connector has no pair in the crown's list (crownMakeSymmetric attaches a new copy): the
    same end of the mirror curve (crowntool._mirrorCurve) is its pair."""
    from . import crowntool as CT
    from .crown import crownCurves
    for k, pm, mid in CT._symCrowns(P):
        rads = [r['c'] for r in crownCurves(P, k)]
        mine = {c.id for c in rads}
        if not any(c.id in mine for c in P.anchor_curves().get(a.id, ())):
            continue
        b = P.anchors.get(pm.get(a.id)) if pm.get(a.id) not in (None, a.id) else None
        if b is None and a.att is not None:
            for c in rads:
                i = next((j for j, x in enumerate(c.anchors) if x is a), None)
                if i is None or i not in (0, len(c.anchors) - 1):
                    continue
                h = CT._mirrorCurve(P, k, pm, mid, c, rads)
                if h is not None and len(h.anchors) == len(c.anchors) and h.anchors[i].att is not None and h.anchors[i] is not a:
                    b = h.anchors[i]
                    break
        if b is None:
            continue
        part = P.items.get(k.part)
        own = set(mid) | ({x.id for x in part.anchors} if part is not None else set())
        return b, pm, own, CT.symPlane(P, k), mine                  # fork.44
    return None


@dataclass(eq=False)
class HandleDrag:
    """one handle being dragged: the anchor, the handle (its segment), what Esc puts back, the offsets as the press found
    them (every move starts from these: switching between aligned and corner never jumps)"""
    a: M.Anchor
    nb: M.Anchor
    curve: M.Curve
    side: str
    pos0: V3                                                        # the handle where the press found it
    snap: dict = field(default_factory=dict)                        # ownslide.snapshot of every curve through the anchor (and its pair)
    anchors0: list = field(default_factory=list)                    # [(anchor, smooth, man)] before the freeze
    off0: dict = field(default_factory=dict)                        # (curve id, anchor id, side) -> offset after the freeze
    pair: tuple | None = None                                       # _pair(P, a)
    moved: bool = False


@dataclass(eq=False)
class Batch:
    """(fork.25: one snapshot and one dirty set for the whole handle brush stroke)"""
    anchors: list
    pairs: dict
    snap: dict
    anchors0: list
    off0: dict
    dirty: list


def begin_batch(P, anchors):
    from . import ownslide as OS
    xs = list(dict.fromkeys(anchors))
    pairs = {}
    for x in xs:
        pr = _pair(P, x)
        pairs[x.id] = pr if pr is not None and can_edit(P, pr[0]) else None
    xs = list(dict.fromkeys(xs + [pr[0] for pr in pairs.values() if pr is not None]))
    through = P.anchor_curves()
    curves = list(dict.fromkeys(h for x in xs for h in through.get(x.id, ())))
    dirty = dict.fromkeys(curves)
    for h in curves:
        for x in h.anchors:
            dirty.update(dict.fromkeys(through.get(x.id, ())))
    b = Batch(xs, pairs, OS.snapshot(curves), [(x, x.smooth, x.man) for x in xs], {}, list(dirty))
    # Read even the automatic ends before writing anything: their tangents depend on the next anchor's handles.
    vals = [(x, _freeze_values(P, x)) for x in xs]
    for x, sides in vals:
        _freeze(x, sides)
    for x, sides in vals:
        for h, side, off in sides:
            b.off0[(h.id, x.id, side)] = off.clone()
    return b


def mark(P, b):
    for h in b.dirty:
        h.dirty = True
    P.rev += 1


def restore_batch(P, b):
    from . import ownslide as OS
    OS.restore(P, b.snap)                                           # increments rev
    for x, smooth, man in b.anchors0:
        x.smooth = smooth; x.man = man
    for h in b.dirty:
        h.dirty = True


def begin(P, hd):
    """the press on handle `hd` (handles_of): the anchor (and its crown pair) frozen, the state of the drag"""
    b = begin_batch(P, [hd.a])
    mark(P, b)
    return HandleDrag(a=hd.a, nb=hd.nb, curve=hd.curve, side=hd.side, pos0=hd.pos.clone(), snap=b.snap,
                      anchors0=b.anchors0, off0=b.off0, pair=b.pairs[hd.a.id])


def _sides(h, a):
    i = index_of(h.anchors, a)
    return {side: _neighbour(h, i, side) for side in ('in', 'out')}


def _opp(side):
    return 'out' if side == 'in' else 'in'


def drag(P, st, target, corner=False):
    """the dragged handle to `target` (the model's space): its segment's handle on every curve that has it, and unless
    `corner` the handles that stay on one line with it (see the module). Every offset from the press's (off0)."""
    a = st.a
    if target.distanceTo(st.pos0) <= 1e-12 * max(P.S.scale, 1e-9):    # (back where the press found it: nothing changed)
        _apply(P, st, a, {})
        if st.pair is not None:
            _apply(P, st, st.pair[0], {})
        markAnchorsDirty(P, [x for x, _s, _m in st.anchors0]); P.rev += 1
        return
    writes = line_writes(P, a, st.off0, {st.nb.id: target.clone().sub(a.pos)}, corner)
    _apply(P, st, a, writes)
    if st.pair is not None:
        _mirror(P, st, writes)
    st.moved = True
    markAnchorsDirty(P, [x for x, _s, _m in st.anchors0]); P.rev += 1


def line_writes(P, a, off0, base, corner=False):
    """(fork.25) Keep every direct write. Propagate each in priority order along the opposite sides of welded curves."""
    writes = dict(base)
    if corner or not base:
        return writes
    opposites = {}
    for h in holders(P, a):
        if not editable(h):
            continue
        s = _sides(h, a)
        for side, x in s.items():
            y = s[_opp(side)]
            if x is not None and y is not None:
                opposites.setdefault(x.id, []).append((y.id, (h.id, a.id, _opp(side))))
    for key, off in base.items():
        if off.lengthSq() <= 1e-24:
            continue
        todo = [key]
        for src in todo:
            for dst, side in opposites.get(src, ()):
                if dst not in writes:
                    L = off0.get(side, V3()).length()
                    writes[dst] = writes[src].clone().normalize().multiplyScalar(-L)
                    todo.append(dst)
    return writes


def _apply(P, st, x, writes, only=None):
    apply_writes(P, st.off0, x, writes, only)


def apply_writes(P, off0, x, writes, only=None):
    """the offsets `writes` (neighbour id -> offset) to the handles of anchor x on every hair curve (`only`: the ids of
    the curves that may take them); every other handle of x back to the press's"""
    for h in holders(P, x):
        s = _sides(h, x)
        for side in ('in', 'out'):
            nb = s[side]
            if nb is None:
                continue
            v = writes.get(nb.id) if editable(h) and (only is None or h.id in only) else None
            if v is None:
                v = off0.get((h.id, x.id, side))
                if v is None:
                    continue
            _set(h, x, side, v.clone())
        h.dirty = True


def _mirror(P, st, writes):
    mirror_writes(P, st.a, st.pair, st.off0, writes)


def mirror_writes(P, a, pair, off0, writes):
    """the pair b of a symmetric crown's anchor a gets a's handles mirrored: b's neighbour n maps to a's neighbour whose
    mirror n is (the pairs; the parting line's and the middle anchors are their own mirror; else the one at n's mirrored
    place: a curve end attached to a connector has no pair)"""
    from .crowntool import flipIn, mirrorIn
    b, pm, own, plane, mine = pair
    near = {}
    for h in holders(P, a):
        for nb in _sides(h, a).values():
            if nb is not None:
                near[nb.id] = nb
    tol = SAME_PLACE * max(P.S.scale, 1e-9)
    bw = {}
    for h in holders(P, b):
        if h.id not in mine:
            continue                                                # (only the crown's curves mirror: a lock rooted there keeps its own)
        for nb in _sides(h, b).values():
            if nb is None or nb.id in bw:
                continue
            m = pm.get(nb.id)
            if m is None and nb.id in own:
                m = nb.id
            if m is None:
                mp = mirrorIn(plane, nb.pos)
                best = min(near.values(), key=lambda q: q.pos.distanceTo(mp), default=None)
                if best is not None and best.pos.distanceTo(mp) <= tol * 100:
                    m = best.id
            v = writes.get(m) if m is not None else None
            if v is not None:
                bw[nb.id] = flipIn(plane, v)
    apply_writes(P, off0, b, bw, only=mine)


def restore(P, st):
    """Esc: the curves' frozen handles and the anchors' smoothness as the press found them"""
    from . import ownslide as OS
    OS.restore(P, st.snap)
    for x, s, man in st.anchors0:
        x.smooth = s; x.man = man
    markAnchorsDirty(P, [x for x, _s, _m in st.anchors0]); P.rev += 1
