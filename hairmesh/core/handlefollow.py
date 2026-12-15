# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Nemy131 (HairMesh fork)
# Fork (Nemy131/hairmesh): this module is an addition of the fork, not part of HairMesh 1.2.0.
"""Fork.28: turn and stretch frozen handles with an Anchors stroke or move, always from the press.
A welded group takes one rotation. Natural ends read the facing handles after those have followed.
"""
from dataclasses import dataclass, field
from math import dist, sqrt, ulp

from .curves import curveHandles, junctionNeighbours, markAnchorsDirty
from .vec3 import V3


@dataclass(eq=False)
class Follow:
    P: object
    through: dict | None = None
    start: dict = field(default_factory=dict)
    off: dict = field(default_factory=dict)                         # (curve, anchor) -> press offsets
    refs: dict = field(default_factory=dict)                        # anchor -> [(members, T0, sides)]
    special: dict = field(default_factory=dict)                     # curve -> references needing curveHandles
    holders: dict = field(default_factory=dict)                     # anchor -> [(curve, index, prev, next)]
    neighbours: dict = field(default_factory=dict)                  # all holders, including automatic copies
    passes: dict = field(default_factory=dict)                     # valid pass_ pairs
    pass_users: dict = field(default_factory=dict)                  # pass_ can also point outside holders
    frozen: set = field(default_factory=set)
    samples: list = field(default_factory=list)
    touched: set = field(default_factory=set)                       # curves written since press
    went: set = field(default_factory=set)                          # anchors moved, including frame sync


def _xyz(v):
    return v.x, v.y, v.z


def _unit(x, y, z, eps=0):
    d = sqrt(x*x + y*y + z*z)
    return (x/d, y/d, z/d) if d > eps else None


def _bessel(p, a, q):
    x, y, z = a[0]-p[0], a[1]-p[1], a[2]-p[2]
    u, v, w = q[0]-a[0], q[1]-a[1], q[2]-a[2]
    h = sqrt(x*x + y*y + z*z); k = sqrt(u*u + v*v + w*w)
    if not h:
        return _unit(u, v, w)
    if not k:
        return _unit(x, y, z)
    # autoTangent weights, damping the shorter chord's weight quadratically below 2%.
    s, t = k/h, h/k
    eps = 1e-7                                                      # autoTangent's collinear fallback
    if t < .02:
        s *= (t / .02)**2
        eps = 1e-7*h                                                # after damping, both terms can be tiny without cancelling
    elif s < .02:
        t *= (s / .02)**2
        eps = 1e-7*k
    return (_unit(s*x + t*u, s*y + t*v, s*z + t*w, eps)
            or _unit(q[0]-p[0], q[1]-p[1], q[2]-p[2]))


def _tangent(members, pos, start=None):
    # Members are oriented alike when the group is built.
    p, q = members[0]
    own = _bessel(start[p], pos, start[q]) if start is not None else _bessel(_xyz(p.pos), pos, _xyz(q.pos))
    if len(members) == 1:
        return own
    x, y, z = own or (0, 0, 0)
    for p, q in members[1:]:
        t = _bessel(start[p], pos, start[q]) if start is not None else _bessel(_xyz(p.pos), pos, _xyz(q.pos))
        if t:
            x += t[0]; y += t[1]; z += t[2]
    return _unit(x, y, z, 1e-6) or own


def _rotation(t0, t1):
    """Rodrigues coefficients shared by every side in the group."""
    if t0 is None or t1 is None or t0 == t1:
        return None
    x, y, z = t0; u, v, w = t1
    if (u-x)**2 + (v-y)**2 + (w-z)**2 <= 1e-20:
        return None
    c = x*u + y*v + z*w
    if c < -1 + 1e-12:
        # Half turn: choose a fixed perpendicular and use -v + 2 axis (axis.v).
        axis = _unit(-y, x, 0) if abs(x) > abs(z) else _unit(0, -z, y)
        return -1, *axis, 2
    return c, y*w-z*v, z*u-x*w, x*v-y*u, 1/(1+c)


def _offset(off, L, c0, c1, rot):
    if not L:
        return V3(*off)
    x, y, z = off
    if rot is not None:
        c, u, v, w, f = rot
        d = (u*x + v*y + w*z)*f
        if c == -1:
            x, y, z = u*d-x, v*d-y, w*d-z
        else:
            x, y, z = x*c + v*z-w*y + u*d, y*c + w*x-u*z + v*d, z*c + u*y-v*x + w*d
    if abs(c1-c0) <= 1e-10*c0:
        return V3(x, y, z)
    if c1 < c0:
        scale = max(c1/c0, .05)                                    # leave enough to reopen a collapsed segment
    elif L <= c0:
        scale = c1/c0
    else:
        scale = 1 + max(1/3, c0/L)*(c1-c0)/L
    return V3(x*scale, y*scale, z*scale)


def _sides(F, a, h, p, q):
    offsets = F.off.get((h, a))
    if offsets:
        for attr, nb, off in (('in_', p, offsets[0]), ('out', q, offsets[1])):
            if nb is not None and off is not None:
                yield h, attr, nb, off, sqrt(off[0]*off[0] + off[1]*off[1] + off[2]*off[2]), dist(F.start[a], F.start[nb])


def _write(F, a, sides, pos=None, rot=None):
    wrote = False
    for h, attr, nb, off, L, c0 in sides:
        o = h.ovr.get(a.id)
        if o is not None:
            v = V3(*off) if pos is None else _offset(off, L, c0, dist(pos, _xyz(nb.pos)), rot)
            setattr(o, attr, v)
            F.touched.add(h)
            h.dirty = wrote = True
    return wrote


def _groups(F, a, holders):
    """Curve -> oriented group. Follow shared segments transitively, including connectors.
    In a chain weld (p-a-q, p-a-r, s-a-r), HairMesh's own automatic tangents already differ per
    curve, so a frozen and an automatic copy of the same segment may part slightly.
    """
    groups = {}
    if a in F.passes:
        line = [F.passes[a]]
        groups = {h: line for h, i, p, q in holders if not h.closed and not h.ring}
    interior = [(h, p, q) for h, i, p, q in holders if p is not None and q is not None and h not in groups]
    for h, p, q in interior:
        if h in groups:
            continue
        line = groups[h] = [(p, q)]
        for x, y in line:                                           # includes members appended along the way
            for other, u, v in interior:
                if other in groups:
                    continue
                if u is x or v is y:
                    line.append((u, v))
                elif u is y or v is x:
                    line.append((v, u))
                else:
                    continue
                groups[other] = line
    host = next((groups[h] for h, p, q in interior if not h.conn), None)
    for h, i, p, q in holders:
        if h not in groups:
            k = p or q
            # A branch keeps its chosen side of the host even when it crosses 90 degrees.
            groups[h] = next((groups[c] for c, x, y in interior if k is x or k is y), host)
    return groups


def _reference(F, a, h, i, opposite):
    """A round/fair interior's automatic side, or the tip facing a natural end."""
    A = h.anchors; pos = a.pos
    eps = 1e-12 * F.P.S.scale
    if opposite:
        t = curveHandles(F.P, h, i)[opposite]
        aim = _unit(t.x-pos.x, t.y-pos.y, t.z-pos.z, eps)
        if aim:
            return aim
        tangent = _bessel(_xyz(A[i-1].pos), _xyz(pos), _xyz(A[i+1].pos))
        return tuple(-v for v in tangent) if opposite == 'hin' and tangent else tangent
    j = 1 if i == 0 else len(A)-2
    k = A[j]; b = k.pos
    if len(A) > 2:
        o = h.ovr.get(k.id)
        v = (o.in_ if i == 0 else o.out) if o else None
        if v is not None:
            t = b.clone().addScaledVector(v, k.smooth)
        else:
            t = curveHandles(F.P, h, j)['hin' if i == 0 else 'hout']
        aim = _unit(t.x-pos.x, t.y-pos.y, t.z-pos.z, eps)
        if aim:
            return aim
    return _unit(b.x-pos.x, b.y-pos.y, b.z-pos.z)


def _cache(F, a):
    holders = F.holders[a]
    groups = _groups(F, a, holders)
    lines = {}; ends = {}
    for h, i, p, q in holders:
        line = groups[h]
        sides = list(_sides(F, a, h, p, q))
        if line is None:
            # First holder supplies the facing tip, even when only a later copy is frozen.
            end = ends.setdefault(p or q, (h, i, []))
            end[2].extend(sides)
        elif sides:
            if (len(holders) == 1 and p and q and not h.closed and len(sides) == 1
                    and ((h.round or 0) > 0 or (h.fair or 0) > 0)):
                opposite = 'hout' if sides[0][1] == 'in_' else 'hin'
                t0 = _reference(F, a, h, i, opposite)
                F.special.setdefault(h, []).append((a, h, i, opposite, t0, sides))
            else:
                lines.setdefault(id(line), (line, []))[1].extend(sides)
    for h, i, sides in ends.values():
        if sides:
            ref = (a, h, i, None, _reference(F, a, h, i, None), sides)
            for c, *_ in sides:
                F.special.setdefault(c, []).append(ref)
    # Defer even the press tangent until the first non-rigid step.
    F.refs[a] = [(line, None, sides) for line, sides in lines.values()]
    return F.refs[a]


def begin(P, through=None):
    """Read the press before even the first smooth step. Only special references need live handles now."""
    curves = P.curves()
    if not any(h.ovr for h in curves):
        return Follow(P)
    anchors = through if through is not None else (a for h in curves for a in h.anchors)
    F = Follow(P, through, {a: _xyz(a.pos) for a in anchors})
    early = set()
    for h in curves:
        if h.junc or h.path or len(h.anchors) < 2:
            continue
        before = len(F.off)
        A = h.anchors; n = len(A); wrap = h.closed and n > 2
        indices = {}
        for i, a in enumerate(A):
            indices[a] = -1 if a in indices else i
        for a, i in indices.items():
            if i < 0:
                continue
            p = A[i-1] if i or wrap else None
            q = A[(i+1) % n] if i+1 < n or wrap else None
            F.holders.setdefault(a, []).append((h, i, p, q))
            o = h.ovr.get(a.id)
            if o is not None:
                F.off[h, a] = (_xyz(o.in_) if o.in_ is not None else None, _xyz(o.out) if o.out is not None else None)
                F.frozen.add(a)
                if p is None or q is None or ((h.round or h.fair) and (o.in_ is None or o.out is None)):
                    early.add(a)
        if len(F.off) > before:
            F.samples.append((h, h.samples, h.sample_key, h.arc))
    for a, holders in F.holders.items():
        neighbours = dict.fromkeys(b for _, _, p, q in holders for b in (p, q) if b is not None)
        if a.pass_ and len(a.pass_) == 2:
            nb = junctionNeighbours(P, a)
            p, q = (nb.get(i) for i in a.pass_)
            if p is not None and q is not None:
                F.passes[a] = (p, q)
                for b in (p, q):
                    neighbours[b] = None
                    F.pass_users.setdefault(b, []).append(a)
        F.neighbours[a] = tuple(neighbours)
    for a in early:
        _cache(F, a)
    return F


def follow(F, moved):
    """Update the moved anchors and their neighbours, then the affected curves' special references."""
    if not F.off:
        return False
    near = set(moved)
    F.went.update(near)
    for a in tuple(near):
        near.update(F.neighbours.get(a, ()))
        near.update(F.pass_users.get(a, ()))

    shifts = {}

    def shift(a):
        d = shifts.get(a)
        if d is None:
            x, y, z = F.start[a]
            p = a.pos
            # Local transforms and followRoots mix axes. Allow rounding even near zero
            # at the largest coordinate scale of this anchor, from press to live.
            tol = 64 * ulp(max(abs(x), abs(y), abs(z), abs(p.x), abs(p.y), abs(p.z)))
            d = shifts[a] = (p.x-x, p.y-y, p.z-z, tol)
        return d

    def together(a, others):
        x, y, z, tol_a = shift(a)
        for b in others:
            u, v, w, tol_b = shift(b)
            tol = max(tol_a, tol_b)
            if abs(x-u) > tol or abs(y-v) > tol or abs(z-w) > tol:
                return False
        return True

    rigid = {}

    def local(a):
        if a not in rigid:
            rigid[a] = together(a, F.neighbours[a])
        return rigid[a]

    wholes = {}

    def whole(h):
        if h not in wholes:
            wholes[h] = together(h.anchors[0], h.anchors)
        return wholes[h]

    wrote = False
    for a in near & F.frozen:
        refs = F.refs.get(a)
        if refs is None:
            refs = _cache(F, a)
        if not refs:
            continue
        if local(a):
            for _, _, sides in refs:
                wrote |= _write(F, a, sides)
            continue
        pos = _xyz(a.pos)
        for j, (line, t0, sides) in enumerate(refs):
            if t0 is None:
                t0 = _tangent(line, F.start[a], F.start)
                refs[j] = (line, t0, sides)
            rot = _rotation(t0, _tangent(line, pos))
            wrote |= _write(F, a, sides, pos, rot)
    if F.special:
        curves = {h for a in near for h, *_ in F.holders.get(a, ()) if h in F.special}
        ends = {}
        for h in curves:
            for ref in F.special[h]:
                a, c, i, opposite, t0, sides = ref
                if opposite:
                    if whole(c):
                        wrote |= _write(F, a, sides)
                        continue
                    rot = _rotation(t0, _reference(F, a, c, i, opposite))
                    wrote |= _write(F, a, sides, _xyz(a.pos), rot)
                else:
                    ends[id(ref)] = ref
        # A facing frozen side may itself have followed a fair spline above.
        for a, h, i, opposite, t0, sides in ends.values():
            k = sides[0][2]
            # Normally k's neighbourhood already includes a. Repeated anchors skip that holder.
            neighbours = F.neighbours.get(k, ())
            translated = local(k) if a in neighbours else together(k, (a, *neighbours))
            if translated and (h.fair or 0) > 0 and len(F.holders.get(k, ())) == 1:
                translated = whole(h)                                   # k's facing handle is the spline's: every anchor of the curve counts
            if translated:
                wrote |= _write(F, a, sides)
                continue
            rot = _rotation(t0, _reference(F, a, h, i, None))
            wrote |= _write(F, a, sides, _xyz(a.pos), rot)
    return wrote


def restore(F):
    """Undo free steps, including neighbours and roots outside the operator's selection."""
    for a in F.went:
        if a in F.start:
            a.pos.set(*F.start[a])
    if F.went:
        markAnchorsDirty(F.P, F.went)
    for (h, a), (left, right) in F.off.items():
        if h in F.touched:
            o = h.ovr.get(a.id)
            if o is not None:
                o.in_ = V3(*left) if left is not None else None
                o.out = V3(*right) if right is not None else None
    for h, samples, key, arc in F.samples:
        if h in F.touched:
            h.samples, h.sample_key, h.arc = samples, key, arc
            h.dirty = True


class Mover:
    def __init__(self, P):
        self.press = self.now = begin(P)

    def step(self, anchors):
        return follow(self.now, anchors)

    def rebase(self):
        # Ctrl slide changes the reference, but every free step still belongs to one undo.
        self.now = begin(self.press.P)
        self.now.went = self.press.went
        self.now.touched = self.press.touched

    def restore(self):
        restore(self.press)


def mover(P, on):
    return Mover(P) if on else None
