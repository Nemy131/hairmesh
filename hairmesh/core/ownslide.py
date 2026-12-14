# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Nemy131 (HairMesh fork)
# Fork (Nemy131/hairmesh): this module is an addition of the fork, not part of HairMesh 1.2.0.
"""Fork: slide anchors along their OWN curves (Ctrl while dragging, or while moving with the Move gizmo),
the curve keeping its shape. Shift slides it onto ANOTHER curve (pick.snap_drag_to_curve, edit.gizmoSlide); nothing
of HairMesh 1.2.0 slid an anchor along the curve it belongs to.

How the shape stays: when Ctrl goes down, the two Bezier segments around the anchor (its window, from the anchor
before it to the one after it) are kept, as control points and as a dense polyline for picking. The anchor then moves
only along them, between its two neighbours, and lands exactly on the kept curve. Of the two new segments, the one
that lies inside one kept segment is that segment cut there (de Casteljau, as scissors.insertKeepShape): exact. The
other one now spans the anchor's old place, two kept segments in one cubic: its handles are fitted to them (fitHandles,
as the "delete, keep shape" of removeAnchorFromCurve). Every other handle that moving the anchor would change (the
automatic tangents of the neighbours, a branch leaving from a neighbour, the curve's Smoothing, Roundness) is frozen
where it was (c.ovr), so nothing outside the window moves. An end anchor slides inward only, along its last segment
(the curve gets shorter; back out as far as where it was while Ctrl stays down).

(several anchors) each follows the same displacement from Ctrl, choosing its own window at a fork
(selected neighbours, anchors without a window and those beside an end attached to another candidate's curve
stay where Ctrl found them). Only the active windows write handles, then freeze the rest together.

Pure Python, no bpy: the operators (ops_select, ops_gizmo) only pick the place on the window from the cursor."""
import math
from copy import deepcopy
from dataclasses import dataclass, field

from . import model as M
from .curves import bez, curveHandles, curveSegs, fitHandles, markAnchorsDirty
from .js import index_of, js_max
from .vec3 import V3

PER_SEG = 48                                                        # polyline points of each kept segment (sampleCurve takes 24)
MARGIN = 0.02                                                       # the anchor stays this share of a segment away from that neighbour
MARGIN_MIN = 1e-6                                                   # ... and at least this far (the head's units)
SAME = 1e-9                                                         # a handle that moved less than this (squared, in units of the window) is the same


def side_of(h, x, y):
    """'out' when the segment x -> y of curve h leaves x by its out handle, 'in' when by its in handle, else None (the
    two are not neighbours in h; a closed curve wraps)"""
    A = h.anchors; n = len(A); i = index_of(A, x); j = index_of(A, y)
    if i < 0 or j < 0:
        return None
    if j == i + 1 or (h.closed and n > 2 and i == n - 1 and j == 0):
        return 'out'
    if j == i - 1 or (h.closed and n > 2 and i == 0 and j == n - 1):
        return 'in'
    return None


def _set(h, an, side, off):
    o = h.ovr.get(an.id)
    if o is None:
        o = M.HandleOverride()
    if side == 'in':
        o.in_ = off
    else:
        o.out = off
    h.ovr[an.id] = o


def _copy_ovr(ovr):
    return {k: M.HandleOverride(in_=o.in_.clone() if o.in_ is not None else None, out=o.out.clone() if o.out is not None else None)
            for k, o in ovr.items()}


def snapshot(curves):
    """the frozen handles of `curves` as they are, every key and side (to put back: restore)"""
    return {h.id: (h, _copy_ovr(h.ovr)) for h in curves}


def restore(P, snap):
    """puts back a snapshot of frozen handles (Esc, another curve chosen at a fork, back where Ctrl found it); the
    curves become dirty (resampled with the key they had: their very samples come back, sampleKey)"""
    cs = []
    for h, ovr in snap.values():
        new = {}
        for k, o in ovr.items():                                    # (into the objects there: the gizmo's undo holds them)
            x = h.ovr.get(k)
            if x is None:
                x = M.HandleOverride()
            x.in_ = o.in_.clone() if o.in_ is not None else None
            x.out = o.out.clone() if o.out is not None else None
            new[k] = x
        h.ovr = new; h.dirty = True; cs.append(h)
    P.rev += 1
    return cs


def _crown_curve(P, c):
    """a curve of a crown (its group's curves, its connectors): the crown's frame step moves them by its own rules
    (crowntool.frameSync: the symmetric pairs, the connectors), which copy no handle; the fork's slide leaves them alone"""
    for k in P.crowns():
        if c.parent == k.parent or c.id in (getattr(k, 'part', None), getattr(k, 'low', None)):
            return True
    return False


def can_host(P, c, a):
    """whether anchor `a` may slide along curve `c`: a hair curve shown (not a junction or edge curve, which follow
    the curves they run along), with its samples, holding `a` once"""
    from .edit import isVisible
    if c.ring or c.junc or c.conn or c.path:
        return False
    if len(c.anchors) < 2 or len(c.samples) < 2 or not isVisible(P, c):
        return False
    return sum(1 for x in c.anchors if x is a) == 1


def can_slide(P, a):
    """the curves anchor `a` may slide along with Ctrl, or [] when it may not slide at all: an end attached to a curve
    (it slides along that one already, ops_gizmo.slide_held), a point of a NURBS disc, an anchor of a crown's curve or
    connector (the crown's symmetric pair would follow it without its handles)"""
    if a.att is not None:
        return []
    from .rib import ribEnds
    cs = P.anchor_curves().get(a.id, ())
    if any(c.ring or c.conn or _crown_curve(P, c) for c in cs):
        return []
    if any(c.anchors and c.anchors[0] is a and ribEnds(P, c) is not None for c in cs):
        return []                                                   # (the root of a lock started from anchors: rib.followRoots puts it back)
    return [c for c in cs if can_host(P, c, a)]


def _neighbours(c, a):
    A = c.anchors; n = len(A); i = index_of(A, a); closed = c.closed and n > 2
    prev = A[i - 1] if i > 0 else (A[n - 1] if closed else None)
    nxt = A[i + 1] if i < n - 1 else (A[0] if closed else None)
    return i, prev, nxt


def windows(P, a):
    """the curves `a` may slide along, one per window: curves with the same two neighbours (a welded trunk) once"""
    out = []; seen = set()
    for c in can_slide(P, a):
        _i, p, q = _neighbours(c, a)
        key = (frozenset(x.id for x in (p, q) if x is not None), p is None or q is None)
        if key in seen:
            continue
        seen.add(key); out.append(c)
    return out


def _arc(pts):
    L = [0.0]
    for k in range(1, len(pts)):
        L.append(L[k - 1] + pts[k].distanceTo(pts[k - 1]))
    return L


def _unit(v, fallback):
    if v.lengthSq() < 1e-20:
        v = fallback
    return v.clone().normalize()


def _finite(v):
    return math.isfinite(v.x) and math.isfinite(v.y) and math.isfinite(v.z)


def _dup(h):
    return len({x.id for x in h.anchors}) != len(h.anchors)


def handle_point(P, h, k, side):
    H = curveHandles(P, h, k)
    return H['hin'] if side == 'in' else H['hout']


def _sides(h, k):
    n = len(h.anchors); closed = h.closed and n > 2
    if k > 0 or closed:
        yield 'in'
    if k < n - 1 or closed:
        yield 'out'


@dataclass(eq=False)
class Window:
    """What Ctrl kept of the curve around the anchor: the two segments as control points (`seg_in` prev -> anchor,
    `seg_out` anchor -> next; None beyond an end), the dense polyline `pts` along them with its running lengths `L`, the
    anchor's own place `s0`, the range it may slide in [lo, hi], and what the move writes and keeps."""
    host: M.Curve
    a: M.Anchor
    prev: M.Anchor | None                                           # the neighbours in the host (None beyond an end)
    nxt: M.Anchor | None
    seg_in: list | None
    seg_out: list | None
    pts: list
    L: list
    s0: float
    lo: float
    hi: float
    pos0: object = None                                             # the anchor where Ctrl found it
    trunk: list = field(default_factory=list)                       # every curve running along a segment of the window (the host first)
    frozen: list = field(default_factory=list)                      # (curve, index, anchor, side, handle point kept): handles the move may change
    snap: dict = field(default_factory=dict)                        # the ovr of every curve the move may write, as Ctrl found them
    align: list = field(default_factory=list)                       # (written toward, [(curve, side)], straight, length or offset): see open_window
    bad: str = ''                                                   # why the window cannot be used ('' = it can)

    def total(self):
        return self.L[len(self.L) - 1]


def open_window(P, c, a):
    """Ctrl went down with `a` on host `c`: the window kept (see the module's text), the handles the move may change
    and the snapshot of the curves it may write (restore)"""
    i, prev, nxt = _neighbours(c, a)
    n = len(c.anchors); closed = c.closed and n > 2
    segs = curveSegs(P, c)
    k_in = i - 1 if i > 0 else (n - 1 if closed else None)
    k_out = i if i < n - 1 else (n - 1 if closed else None)
    seg_in = [q.clone() for q in segs[k_in]] if k_in is not None else None
    seg_out = [q.clone() for q in segs[k_out]] if k_out is not None else None
    pts = []
    if seg_in is not None:
        pts += [bez(*seg_in, t / PER_SEG) for t in range(PER_SEG + 1)]
    s0_idx = len(pts) - 1 if seg_in is not None else 0
    if seg_out is not None:
        pts += [bez(*seg_out, t / PER_SEG) for t in range(1 if seg_in is not None else 0, PER_SEG + 1)]
    pts[s0_idx] = a.pos.clone()
    L = _arc(pts); tot = L[len(L) - 1]; s0 = L[s0_idx]
    lo = js_max(MARGIN * s0, MARGIN_MIN) if prev is not None else s0     # (an end: inward only)
    hi = tot - js_max(MARGIN * (tot - s0), MARGIN_MIN) if nxt is not None else s0
    lo = min(lo, s0); hi = max(hi, s0)                              # (where it is always counts)
    W = Window(host=c, a=a, prev=prev, nxt=nxt, seg_in=seg_in, seg_out=seg_out, pts=pts, L=L, s0=s0, lo=lo, hi=hi, pos0=a.pos.clone())
    W.trunk = [c] + [h for h in P.curves() if h is not c and not (h.ring or h.junc or h.path)    # (a junction curve copies its handles: juncHandles)
                     and any(side_of(h, x, y) for x, y in ((prev, a), (a, nxt)) if x is not None and y is not None)]
    if not all(_finite(q) for q in pts) or not math.isfinite(tot) or tot <= MARGIN_MIN:
        W.bad = 'degenerate'                                        # (points on top of each other: no length to slide along)
    ac = P.anchor_curves()
    if any(_dup(h) for x in (a, prev, nxt) if x is not None for h in ac.get(x.id, ())):
        W.bad = W.bad or 'twice'                                    # (a curve passing an anchor twice: which handle is which?)
    # curves leaving the anchor away from the window, toward r: their handle at the anchor toward r keeps what it was to
    # the handle written on their other side at Ctrl: straight on through the anchor (its length kept) if it was, else
    # where it was (a kink on purpose: Rotate Junction); the same in every curve along a - r, so they stay together.
    # Leaving toward two anchors (S - a - R, or two branches) is not followed: refused.
    extra = []
    win = {x.id for x in (prev, nxt) if x is not None}
    leave = {}
    for g in ac.get(a.id, ()) if not W.bad else ():
        if g.ring or g.junc or g.path:
            continue
        _k, gp, gn = _neighbours(g, a)
        outs = [x for x in (gp, gn) if x is not None and x.id not in win]
        if not outs:
            continue
        if len(outs) > 1 or (leave and outs[0].id not in leave):
            W.bad = 'branches'
            break
        leave.setdefault(outs[0].id, (outs[0], []))[1].append(g)
    for r, gs in leave.values() if not W.bad else ():
        rel = []; ent = []
        for g in gs:
            k = index_of(g.anchors, a); sd = side_of(g, a, r)
            f0 = handle_point(P, g, k, sd).clone().sub(a.pos)
            ins = [(side_of(g, a, y), y) for y in (prev, nxt) if y is not None and side_of(g, a, y) is not None]
            y_w = None
            if ins:                                                 # (it runs along the window on its other side)
                w0 = handle_point(P, g, k, ins[0][0]).clone().sub(a.pos); y_w = ins[0][1]
                rel.append(w0.lengthSq() > 1e-20 and f0.lengthSq() > 1e-20 and _unit(w0, w0).dot(_unit(f0, f0)) < -0.9999)
            ent.append((g, sd, y_w, f0))
        if not rel:
            continue                                                # (only branches starting at the anchor: automatic, as ever)
        if any(rel) and not all(rel):
            W.bad = 'branches'                                      # (smooth through in one curve, a kink in another)
            break
        straight = rel[0]
        y_any = next(e[2] for e in ent if e[2] is not None)
        W.align.append((straight, [(g, sd, y_w or y_any, f0.length() if straight else f0) for g, sd, y_w, f0 in ent]))
        extra += gs
    fitted = set()
    for h in W.trunk:
        for x, y in ((prev, a), (nxt, a)):
            if x is not None and side_of(h, x, y) is not None:
                fitted.add((h.id, x.id, side_of(h, x, y)))
    # the handles the move may change (the others only read anchors that stay): every handle of a curve through the
    # anchor (Smoothing solves the whole curve: fairSpline), and at each neighbour of the anchor, in every curve through
    # that neighbour (its automatic tangent, sharedTangent, roundAt and passRule read the anchor; a branch leaving from
    # it, junctionTangent). A junction curve copies the handles of the curves it runs along (juncHandles): none of its
    # own. A natural end aims at its neighbour's handle: those are checked last, once the neighbours are kept.
    ac = P.anchor_curves(); near = []; seen = set(); ends = []; rest = []

    def record(h, k, x):
        nk = len(h.anchors)
        for sd in _sides(h, k):
            key = (h.id, x.id, sd)
            if key in fitted or key in seen:
                continue
            seen.add(key)
            rec = (h, k, x, sd, handle_point(P, h, k, sd).clone())
            (ends if not h.closed and k in (0, nk - 1) else rest).append(rec)
    for h in ac.get(a.id, ()):
        if h.junc or h.ring:
            continue
        _k, p, q = _neighbours(h, a)
        near += [x for x in (p, q) if x is not None]
        for k, x in enumerate(h.anchors):
            if x is not a:
                record(h, k, x)
    for x in dict.fromkeys(near):
        for h in ac.get(x.id, ()):
            if not (h.junc or h.ring):
                record(h, index_of(h.anchors, x), x)
    W.frozen = rest + ends
    if not all(_finite(r[4]) for r in W.frozen) or not all(_finite(e[3]) if not al[0] else math.isfinite(e[3]) for al in W.align for e in al[1]):
        W.bad = W.bad or 'degenerate'                               # (a handle there not a number: points on top of each other)
    if any(h.conn or _crown_curve(P, h) for h, *_r in W.frozen):
        W.bad = W.bad or 'crown'                                    # (a crown's connector at a neighbour: its frame step copies no handle)
    W.snap = snapshot(dict.fromkeys([*W.trunk, *extra, *(r[0] for r in W.frozen)]))
    return W


def open_windows(P, a):
    """every window `a` may slide in now (one per curve, ownslide.windows), each kept from the shape now; those that
    cannot be used (W.bad) left out"""
    return [W for W in (open_window(P, c, a) for c in windows(P, a)) if not W.bad]


def written_keys(W):
    """(fork: group slide) every (curve, anchor, side) place may write before freezing, including aligned branches"""
    keys = {(g.id, W.a.id, sd) for _, ent in W.align for g, sd, _, _ in ent}
    for h in W.trunk:
        for b in (W.prev, W.nxt):
            if b is not None:
                for x, y in ((W.a, b), (b, W.a)):
                    sd = side_of(h, x, y)
                    if sd is not None:
                        keys.add((h.id, x.id, sd))
    return keys


def adjacent(P, a, b):
    """neighbours on any curve, including a welded branch"""
    return any(side_of(h, a, b) is not None for h in P.anchor_curves().get(a.id, ()))


@dataclass(eq=False)
class Group:
    """what Ctrl kept for the selection (all windows opened before any anchor moved) and the picks so far"""
    moving: list                                                    # the anchors free to slide
    fixed: list                                                     # the rest of the selection (kept at pos0)
    ws: dict                                                        # the candidate windows by anchor id
    pos0: dict                                                      # each selected anchor's position at Ctrl, by id
    snaps: list                                                     # the windows' handle snapshots (each move and Esc)
    sync: list                                                      # attached ends and lock roots (position, attachment, attPos, attSig)
    cur: dict = field(default_factory=dict)                         # the current window by anchor id (at a fork)
    last: dict = field(default_factory=dict)                        # the last (window, length) by anchor id (off screen)


def _sync_snapshot(P):
    """what the frame after a move can change (attach.updateAttachments, rib.followFrames)"""
    from .rib import ribEnds
    keep = dict.fromkeys(a for a in P.anchors.values() if a.att is not None)
    for c in P.curves():
        if c.anchors and ribEnds(P, c) is not None:
            keep[c.anchors[0]] = None
    return [(a, a.pos.clone(), a.att.copy() if a.att is not None else None,
             a.attPos.clone() if a.attPos is not None else None, deepcopy(a.attSig)) for a in keep]


def open_group(P, anchors):
    """keep all windows before moving anything (None leaves the ordinary drag running)"""
    selected = {a.id: a for a in anchors}
    # (walk each curve once for selected neighbours, even for a whole selected curve)
    fixed = set()
    for c in P.curves():
        A = c.anchors
        for i in range(0 if c.closed and len(A) > 2 else 1, len(A)):
            a, b = A[i - 1], A[i]
            if a is not b and a.id in selected and b.id in selected:
                fixed.update((a.id, b.id))
    ws = {}; snaps = []; owners = {}
    for i, a in selected.items():
        if i in fixed:
            continue
        ws[i] = open_windows(P, a)
        if not ws[i]:
            fixed.add(i)                                            # (no usable window)
            continue
        for h in P.anchor_curves().get(i, ()):
            if not (h.junc or h.ring or h.path):
                owners.setdefault(h, set()).add(i)
        for W in ws[i]:
            snaps.append(W.snap)
            for _, ent in W.align:
                for g, _, _, _ in ent:
                    owners.setdefault(g, set()).add(i)
    for i, choices in ws.items():                                   # (an attached neighbour: count all candidates before exclusions)
        if any(owners.get(P.items.get(b.att.c), set()) - {i}
               for W in choices for b in (W.prev, W.nxt) if b is not None and b.att is not None):
            fixed.add(i)
    moving = [a for i, a in selected.items() if i not in fixed]
    if not moving:
        for snap in reversed(snaps):
            restore(P, snap)
        return None
    return Group(moving, [a for i, a in selected.items() if i in fixed], ws,
                 {i: a.pos.clone() for i, a in selected.items()}, snaps, _sync_snapshot(P))


def _restore_sync(G):
    """put back only what changed since Ctrl (leave unrelated attached ends and their curves alone)"""
    dirty = []
    for a, pos, att, attPos, sig in G.sync:
        changed = False
        if not a.pos.equals(pos):
            a.pos.copy(pos)
            changed = True
        if (a.att.key() if a.att is not None else None) != (att.key() if att is not None else None):
            a.att = att.copy() if att is not None else None
            changed = True
        if (a.attPos is None) != (attPos is None) or (attPos is not None and not a.attPos.equals(attPos)):
            a.attPos = attPos.clone() if attPos is not None else None
            changed = True
        if a.attSig != sig:
            a.attSig = deepcopy(sig)
            changed = True
        if changed and a.id not in G.pos0:
            dirty.append(a)
    return dirty


def place_group(P, G, choices):
    """replay one Ctrl step from scratch (a missing pick keeps that anchor's last pick or its starting place)"""
    curves = restore(P, {i: entry for snap in G.snaps for i, entry in snap.items()})
    dirty = _restore_sync(G)
    selected = G.fixed + G.moving
    for a in selected:
        a.pos.copy(G.pos0[a.id])
    used = {}; active = []
    for a in G.moving:
        i = a.id
        pick = choices.get(i, G.last.get(i))
        if pick is None:
            used[i] = None
            continue
        W, s = pick
        s = clamp_s(W, s)
        if abs(s - W.s0) <= 1e-12 * js_max(W.total(), 1e-12):
            s = W.s0
        else:
            active.append(W)
        G.cur[i] = W; G.last[i] = (W, s); used[i] = s
    keys = set()
    for W in active:
        place(P, W, used[W.a.id], alone=False)
        keys.update(written_keys(W))
    if active:
        freeze_changed(P, active, skip=(keys, {W.a.id for W in active}))
    for h in curves:
        h.fair_cache = None
    markAnchorsDirty(P, selected + dirty); P.rev += 1
    return used


def locate(W, s):
    """length s along the window -> (kept segment, u): 'in' (prev -> anchor) or 'out' (anchor -> next)"""
    L = W.L; j = 0
    while j < len(L) - 2 and L[j + 1] < s:
        j += 1
    sl = L[j + 1] - L[j]; f = (s - L[j]) / sl if sl > 0 else 0.0
    f = 0.0 if f < 0 else 1.0 if f > 1 else f
    if W.seg_in is not None and j < PER_SEG:
        return 'in', (j + f) / PER_SEG
    j0 = PER_SEG if W.seg_in is not None else 0
    return 'out', (j - j0 + f) / PER_SEG


def _lerp(a, b, u):
    return a.clone().lerp(b, u)


def _split(Q, u):
    """de Casteljau: the cubic Q cut at u -> (left control points, right control points)"""
    a1 = _lerp(Q[0], Q[1], u); b1 = _lerp(Q[1], Q[2], u); c1 = _lerp(Q[2], Q[3], u)
    a2 = _lerp(a1, b1, u); b2 = _lerp(b1, c1, u); p = _lerp(a2, b2, u)
    return [Q[0].clone(), a1, a2, p], [p.clone(), b2, c1, Q[3].clone()]


def point_at(W, s):
    """the point of the kept curve at length s of the window (on the cubic itself), and the unit tangent there (from
    prev toward next)"""
    s = W.lo if s < W.lo else W.hi if s > W.hi else s
    which, u = locate(W, s)
    Q = W.seg_in if which == 'in' else W.seg_out
    left, right = _split(Q, u)
    p = left[3]
    t = right[1].clone().sub(p)
    if t.lengthSq() < 1e-20:
        t = p.clone().sub(left[2])
    if t.lengthSq() < 1e-20:
        t = Q[3].clone().sub(Q[0])
    return p, _unit(t, V3(1, 0, 0))


def clamp_s(W, s):
    return W.lo if s < W.lo else W.hi if s > W.hi else s


def _write(P, W, x, y, point):
    """the handle of x toward y, in every curve running along x - y, at the absolute `point`"""
    sm = x.smooth
    if not (sm > 1e-9) or not _finite(point):
        return                                                      # (no smoothness: the handles sit on the anchor whatever the offset)
    off = point.clone().sub(x.pos).divideScalar(sm)                 # (the real smoothness: curveHandles multiplies by it)
    for h in W.trunk:
        sd = side_of(h, x, y)
        if sd is not None:
            _set(h, x, sd, off.clone())


def _poly(W, s, before):
    """the kept polyline from the window's start to s (before) or from s to its end, through the anchor's point there"""
    p, _t = point_at(W, s)
    if before:
        return [q for q, l in zip(W.pts, W.L) if l < s] + [p]
    return [p] + [q for q, l in zip(W.pts, W.L) if l > s]


def place(P, W, s, alone=True):
    """the anchor at length s of the window (clamped to [lo, hi]) on the kept curve: the segment that lies inside one
    kept segment cut from it exactly, the one across the old place fitted, every other handle the move changed frozen
    where it was. Returns the s used (in a group only place and write, restore and freeze once for the group)"""
    s = clamp_s(W, s)
    a = W.a
    if abs(s - W.s0) <= 1e-12 * js_max(W.total(), 1e-12):
        if not alone:
            a.pos.copy(W.pos0)
            return W.s0
        restore(P, W.snap)                                          # back where Ctrl found it: the very handles
        a.pos.copy(W.pos0)
        markAnchorsDirty(P, [a]); P.rev += 1
        return W.s0
    which, u = locate(W, s)
    p, t = point_at(W, s)
    a.pos.copy(p)
    at = {}                                                         # the anchor's handle points written, by neighbour
    if which == 'out':                                              # toward next: anchor -> next is seg_out cut at u
        _left, right = _split(W.seg_out, u)
        _write(P, W, a, W.nxt, right[1]); _write(P, W, W.nxt, a, right[2]); at[W.nxt.id] = right[1]
        if W.prev is not None:                                      # prev -> anchor spans the old place: fitted
            pc = _poly(W, s, True)
            d1 = _unit(W.seg_in[1].clone().sub(W.seg_in[0]), pc[1].clone().sub(pc[0]))
            f = fitHandles(pc, W.prev.pos, p, d1, t.clone().negate())
            _write(P, W, W.prev, a, W.prev.pos.clone().addScaledVector(d1, f['a']))
            at[W.prev.id] = p.clone().addScaledVector(t, -f['b']); _write(P, W, a, W.prev, at[W.prev.id])
    else:                                                           # toward prev: prev -> anchor is seg_in cut at u
        left, _right = _split(W.seg_in, u)
        _write(P, W, W.prev, a, left[1]); _write(P, W, a, W.prev, left[2]); at[W.prev.id] = left[2]
        if W.nxt is not None:
            pc = _poly(W, s, False)
            d2 = _unit(W.seg_out[2].clone().sub(W.seg_out[3]), pc[len(pc) - 2].clone().sub(pc[len(pc) - 1]))
            f = fitHandles(pc, p, W.nxt.pos, t, d2)
            at[W.nxt.id] = p.clone().addScaledVector(t, f['a']); _write(P, W, a, W.nxt, at[W.nxt.id])
            _write(P, W, W.nxt, a, W.nxt.pos.clone().addScaledVector(d2, f['b']))
    if a.smooth > 1e-9:
        for straight, ent in W.align:
            for g, sd, y, v in ent:
                if straight:
                    q = at.get(y.id)
                    if q is None or q.distanceToSquared(p) < 1e-24:
                        continue
                    off = p.clone().sub(q).normalize().multiplyScalar(v / a.smooth)   # (straight on through the anchor)
                else:
                    off = v.clone().divideScalar(a.smooth)          # (where it was)
                _set(g, a, sd, off)
    if not alone:
        return s
    for h in W.trunk:
        h.fair_cache = None
    markAnchorsDirty(P, [a])
    freeze_changed(P, W)
    P.rev += 1
    return s


def _group_frozen(windows, skip):
    """one record per handle, the tightest tolerance of its windows, natural ends last"""
    keys, moving = skip
    records = {}; tolerances = {}
    for W in windows:
        tol = SAME * js_max(W.total() * W.total(), 1e-12)
        for rec in W.frozen:
            h, _, x, sd, _ = rec
            key = (h.id, x.id, sd)
            if key in keys or x.id in moving:
                continue
            records[key] = rec
            tolerances[key] = min(tol, tolerances.get(key, tol))
    rest = []; ends = []
    for h, k, x, sd, q in records.values():
        (ends if not h.closed and k in (0, len(h.anchors) - 1) else rest).append((h, k, x, sd, q))
    return rest + ends, tolerances


def freeze_changed(P, W, rounds=3, skip=None):
    """every handle recorded at Ctrl (W.frozen) that the move changed goes back where it was, as a frozen handle of its
    curve (ovr); the natural ends last (they aim at a neighbour's handle, kept by then); repeated, since a handle kept
    can change one that reads it (with skip=(written keys, moving ids), W may be all active windows)"""
    if skip is None:
        tol = SAME * js_max(W.total() * W.total(), 1e-12)
        records = W.frozen
    else:
        records, tolerances = _group_frozen([W] if isinstance(W, Window) else W, skip)
    for _ in range(rounds):
        changed = False
        for h, k, x, sd, q in records:
            if skip is not None:
                tol = tolerances[h.id, x.id, sd]
            if handle_point(P, h, k, sd).distanceToSquared(q) <= tol:
                continue
            sm = x.smooth
            if not (sm > 1e-9):
                continue
            _set(h, x, sd, q.clone().sub(x.pos).divideScalar(sm))
            h.fair_cache = None; h.dirty = True
            changed = True
        if not changed:
            return


def s_from_point(W, q):
    """the length along the window of its point nearest to q (3D: the gizmo)"""
    best = 0.0; bd = math.inf; pts = W.pts; L = W.L
    for j in range(len(pts) - 1):
        a = pts[j]; ab = pts[j + 1].clone().sub(a); l2 = ab.lengthSq()
        f = 0.0 if l2 <= 0 else min(1.0, max(0.0, q.clone().sub(a).dot(ab) / l2))
        d = a.clone().addScaledVector(ab, f).distanceToSquared(q)
        if d < bd:
            bd = d; best = L[j] + f * (L[j + 1] - L[j])
    return best


def s_from_screen(W, project, x, y, prefer=None, tie=1e-6):
    """the length along the window of its point nearest to the cursor (x, y) on screen, and that distance in px
    (None when the window is not on screen); `project(p)` -> (x, y, z) or None. Points as near within `tie` px (a
    stretch seen end on) give the one nearest to `prefer` (where the anchor is)"""
    S = [project(p) for p in W.pts]; L = W.L
    cand = []
    for j in range(len(S) - 1):
        a = S[j]; b = S[j + 1]
        if a is None or b is None:
            continue
        abx = b[0] - a[0]; aby = b[1] - a[1]; l2 = abx * abx + aby * aby
        if l2 <= 1e-12:                                             # (seen end on: any place of it, the anchor's if it is there)
            dx = a[0] - x; dy = a[1] - y
            sv = L[j] if prefer is None else min(max(prefer, L[j]), L[j + 1])
            cand.append((math.sqrt(dx * dx + dy * dy), sv))
            continue
        f = min(1.0, max(0.0, ((x - a[0]) * abx + (y - a[1]) * aby) / l2))
        dx = a[0] + abx * f - x; dy = a[1] + aby * f - y
        cand.append((math.sqrt(dx * dx + dy * dy), L[j] + f * (L[j + 1] - L[j])))
    if not cand:
        return None
    bd = min(d for d, _s in cand)
    if prefer is None:
        return next(sv for d, sv in cand if d == bd), bd
    return min((sv for d, sv in cand if d <= bd + tie), key=lambda sv: abs(sv - prefer)), bd
