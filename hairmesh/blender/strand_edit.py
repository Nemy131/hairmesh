# SPDX-License-Identifier: GPL-3.0-or-later
"""Move strand-curve anchors by drag, G / R / S or the gizmo (spec section 2, class Edit)."""
from math import sqrt

from ..core import edit, tube as TB, tubeanchor as TA, tubesub as SUB
from ..core.mat4 import Mat4, Quat, applyMatrix4
from ..core.vec3 import V3


OFF = "Use the Adjustments is off: switch it on in the Strand Curve block of the modifier's sheet to move the strand curve's anchors"


def target(P, sel):
    s = getattr(sel, 'strand', None)
    if not s or P is None:
        return None
    t = P.items.get(s[0])
    if t is None or t.type != 'tube' or not SUB.has(t.p) or not edit.isVisible(P, t):  # fork.36: ignore hidden modifiers
        return None
    c = P.items.get(t.src)
    if c is None:
        return None
    valid = {r[0] for r in SUB.rows(t.p)}
    ids = [i for i in s[1] if i in valid]
    return (t, c, ids) if ids else None


def is_strand(sel):
    return bool(getattr(sel, 'strand', None))


def still(mode, n):
    m = mode.upper()
    return m if n < 2 and m in ('ROTATE', 'SCALE') else None


def _quat_from_basis(x, y, z):
    """Rotation with columns x, y, z (setFromRotationMatrix)."""
    trace = x.x + y.y + z.z
    if trace > 0:
        s = 2 * sqrt(1 + trace)
        q = Quat((y.z - z.y) / s, (z.x - x.z) / s, (x.y - y.x) / s, s / 4)
    elif x.x > y.y and x.x > z.z:
        s = 2 * sqrt(1 + x.x - y.y - z.z)
        q = Quat(s / 4, (y.x + x.y) / s, (z.x + x.z) / s, (y.z - z.y) / s)
    elif y.y > z.z:
        s = 2 * sqrt(1 + y.y - x.x - z.z)
        q = Quat((y.x + x.y) / s, s / 4, (z.y + y.z) / s, (z.x - x.z) / s)
    else:
        s = 2 * sqrt(1 + z.z - x.x - y.y)
        q = Quat((z.x + x.z) / s, (z.y + y.z) / s, s / 4, (x.y - y.x) / s)
    return q.normalize()


def _rows_moved(before, after):
    # fork.36: a component counts as unchanged when it differs by round-trip noise (relative to the row's length, since
    # the noise comes from turning the whole vector), or when it is the stored value rounded to 9 significant digits as
    # placed() writes it. Any other difference is a real move, however small.
    if len(before) != len(after):
        return True
    for r0, r1 in zip(before, after):
        if r0[0] != r1[0] or r0[1] != r1[1]:
            return True
        noise = 1e-12 * max(1.0, sqrt(sum(x * x for x in r0[2:])))
        for a, b in zip(r0[2:], r1[2:]):
            if abs(a - b) <= noise or float(f'{a:.9g}') == b:
                continue
            return True
    return False


class Edit:
    # fork.36: keep the press independent of the memoised strand and of every preview.
    def __init__(self, P, t, c, ids):
        self.P, self.t, self.c = P, t, c
        self.p0 = t.p
        s = TB.strand(P, t, c)
        if s is None:
            raise ValueError('No strand curve')
        self.ids = [i for i in ids if i in s.at]
        if not self.ids:
            raise ValueError('No strand anchors')
        self.base = {i: s.base[i].clone() for i in self.ids}
        self.frame = {i: tuple(v.clone() for v in s.frame[i]) for i in self.ids}
        self.start = {i: s.at[i].clone() for i in self.ids}
        self.off = not SUB.on(t.p)
        # fork.36: the tip of a closed curve sits on the seam, where the field is 0: an offset there would only lurk
        closed = TA._loops(c.closed, c.anchors)
        self.fixed = {r[0] for r in SUB.rows(t.p) if closed and r[1] == 1}
        self.moved = False
        self.touched = False                                        # fork.36: True once the model differed from p0

    def pivot(self, kind='median'):
        if kind == 'active':
            return self.start[self.ids[-1]].clone()
        p = V3()
        for i in self.ids:
            p.add(self.start[i])
        return p.divideScalar(len(self.ids))

    def quat(self, space):
        if space.lower() != 'local':
            return Quat()
        N, _B, T = self.frame[self.ids[-1]]
        x = N.clone().normalize()
        y = T.clone().addScaledVector(x, -T.dot(x)).normalize()
        # edit.AXIS_LOCAL takes X to N, Z to T and Y to -(N x T).
        return _quat_from_basis(x, y, V3().crossVectors(x, y).normalize())

    def apply(self, M):
        vals = {}
        for i in self.ids:
            if i in self.fixed:
                continue
            d = applyMatrix4(self.start[i].clone(), M).sub(self.base[i])
            N, B, T = self.frame[i]
            vals[i] = (d.dot(N), d.dot(B), d.dot(T))
        self._set(vals)

    def place(self, points, axes=None):
        """fork.39, the Brush: each anchor of `points` ({id: model point}) put at its point, read in `axes` ({id: (base,
        (N, B, T))}: the places the main curve gives now) or in the press's; the fixed tip of a closed curve stays"""
        vals = {}
        for i, q in points.items():
            if i in self.fixed or i not in self.base:
                continue
            base, (N, B, T) = axes[i] if axes is not None else (self.base[i], self.frame[i])
            d = q.clone().sub(base)
            vals[i] = (d.dot(N), d.dot(B), d.dot(T))
        self._set(vals)

    def move(self, delta):
        if not hasattr(delta, 'x'):
            delta = V3(*delta)
        self.apply(Mat4().makeTranslation(delta.x, delta.y, delta.z))

    def _set(self, vals):
        p = SUB.placed(self.p0, vals)
        self.moved = _rows_moved(SUB.rows(self.p0), SUB.rows(p))    # fork.36: ignore round-trip and 9-sigfig rounding noise
        if self.moved:
            self.touched = True
        self.t.p = p if self.moved else self.p0
        self.t.dirty = True
        self.P.rev += 1

    def restore(self):
        self.t.p = self.p0
        self.t.dirty = True
        self.P.rev += 1
        self.moved = False

    def commit(self, context, root):
        from . import live, select, session
        session.save_project(root, self.P)
        live.update(context, root)
        select.redraw(context)

    def cancel_preview(self, context, root):
        from . import live
        self.restore()
        live.update(context, root, commit=False)


def for_selection(P, sel):
    tg = target(P, sel)
    if tg is None:
        return None
    try:
        return Edit(P, *tg)
    except ValueError:
        return None


def gizmo_frame(P, sel, space):
    e = for_selection(P, sel)
    return (e.pivot('median'), e.quat(space)) if e is not None else None
