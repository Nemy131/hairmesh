# SPDX-License-Identifier: GPL-3.0-or-later
"""fork.32: thickness, tilt and share of the Curls' twist at the anchors of a Profile modifier."""
import math

from .js import clamp
from .sections import bCeil, bGe

KEY = 'k'
S_MIN, S_MAX = 0.01, 100.0
R_MAX = 3600.0
DEFAULT = (1.0, 0.0, 1.0)
_LIMITS = ((S_MIN, S_MAX), (-R_MAX, R_MAX), (0.0, 1.0))
_EMPTY = (None, None, None)


def _chords(A, closed=False):
    if not A:
        return []
    d = [0.0]
    for a, b in zip(A, A[1:]):
        d.append(d[-1] + a.pos.distanceTo(b.pos))
    loop = _loops(closed, A)
    length = d[-1] + (A[-1].pos.distanceTo(A[0].pos) if loop else 0)
    if length > 0:
        return [v / length for v in d]
    return [i / max(1, len(A) - 1 + loop) for i in range(len(A))]


def _loops(closed, A):
    return bool(closed) and len(A) > 2                # (as curves.curveSegs: two anchors have no segment back)


def fractions(c) -> list[float]:
    A = c.anchors; arc = c.arc; n = len(A)
    segments = n - 1 + _loops(c.closed, A)
    if arc and len(arc) == segments * 24 + 1 and arc[-1] > 0:
        return [arc[i * 24] / arc[-1] for i in range(n)]
    return _chords(A, c.closed)                         # (just after an insertion the arc still has the old size)


def values(p) -> dict[int, tuple[float | None, float | None, float | None]]:
    table = p.get(KEY); out = {}
    if not isinstance(table, dict):
        return out
    for key, entry in table.items():
        if not isinstance(key, str) or not key.removeprefix('-').isdecimal() or not isinstance(entry, dict):
            continue
        try:
            aid = int(key)
        except ValueError:
            continue
        if all(type(x) is int or (type(x) is float and math.isfinite(x)) for k, x in entry.items() if k in ('s', 'r', 'f')):
            out[aid] = tuple(clamp(entry[k], *limits) if k in entry else None for k, limits in zip('srf', _LIMITS))
    return out


def _merged(rows, closed):
    out = []
    for row in rows:
        if not out or row[0] - out[-1][0] >= 1e-9:
            out.append(tuple(row))
    if closed and len(out) > 1 and out[0][0] + 1 - out[-1][0] < 1e-9:
        out.pop()                                     # (the first anchor may also be the last)
    return tuple(out)


def _rows(A, fr, data, closed, i):
    rows = _merged(((t, v) for a, t in zip(A, fr) if (v := data.get(a.id, _EMPTY)[i]) is not None), closed)
    return rows if any(v != DEFAULT[i] for t, v in rows) else ()


def _known(A, fr, data, closed):
    return closed, *(_rows(A, fr, data, closed, i) for i in range(3))


def knots(c, p) -> tuple | None:
    data = values(p) if c is not None else None
    if not data:
        return None
    known = _known(c.anchors, fractions(c), data, _loops(c.closed, c.anchors))
    return known if any(known[1:]) else None


def _slopes(h, y):
    d = [(b - a) / step for a, b, step in zip(y, y[1:], h)]
    m = [0.0]
    for a, b, u, v in zip(h, h[1:], d, d[1:]):
        if not u or not v or (u > 0) != (v > 0):
            m.append(0.0)
        else:
            slope = (a * v + b * u) / (a + b)
            m.append(math.copysign(min(abs(slope), 3 * min(abs(u), abs(v))), u))
    # Zero second derivative at each end.
    m[0] = 1.5 * d[0] - m[1] / 2
    m.append(1.5 * d[-1] - m[-1] / 2)
    return m


def _pchip(closed, rows, default, linear=False):
    if not rows:
        return lambda t: default
    if len(rows) == 1:
        value = rows[0][1]
        return lambda t: value
    if closed:
        # Two neighbours on each side give the seam interval the same slopes from either side.
        rows = tuple((t - 1, v) for t, v in rows[-2:]) + tuple(rows) + tuple((t + 1, v) for t, v in rows[:2])
    x, y = zip(*rows)
    h = [b - a for a, b in zip(x, x[1:])]
    if not linear and len(rows) > 2:
        m = _slopes(h, y)

    def ev(t):
        if closed:
            t %= 1
        lo = 0; hi = len(x) - 1
        if t <= x[lo]:
            return y[lo]
        if t >= x[hi]:
            return y[hi]
        while hi - lo > 1:
            mid = (lo + hi) // 2
            if t < x[mid]:
                hi = mid
            else:
                lo = mid
        if t == x[lo]:
            return y[lo]
        u = (t - x[lo]) / h[lo]
        if linear or len(x) == 2:
            return y[lo] + (y[hi] - y[lo]) * u
        w = u * u * (3 - 2 * u); k = h[lo] * u * (1 - u)
        return y[lo] + (y[hi] - y[lo]) * w + k * ((1 - u) * m[lo] - u * m[hi])

    return ev


def _channel(closed, rows, i):
    return _pchip(closed, rows, DEFAULT[i], linear=i == 2)


class _Evaluator:
    def __init__(self, closed, sizes, tilts, shares):
        self.s = _channel(closed, sizes, 0)
        self.r = _channel(closed, tilts, 1)
        self.f = _channel(closed, shares, 2)
        self.tilts = bool(tilts)
        self.shares = bool(shares)
        self._breaks = tuple(t for t, v in shares)

    def __call__(self, t):
        return self.s(t), self.r(t), self.f(t)

    def integral(self, lo, hi):
        # Each share interval is straight, including the one across the seam.
        if not self.shares:
            return hi - lo
        f = self.f; total = 0.0
        for t in self._breaks:
            if t >= hi:
                break
            if t > lo:
                total += (t - lo) * (f(lo) + f(t)) / 2
                lo = t
        return total + (hi - lo) * (f(lo) + f(hi)) / 2


def evaluator(c, p):
    known = knots(c, p)
    return _Evaluator(*known) if known else None


def _effective(A, fr, data, ev):
    # Coincident anchors can have different written values even though only the first knot is sampled.
    return [tuple(x if x is not None else y for x, y in zip(data.get(a.id, _EMPTY), ev(t))) for a, t in zip(A, fr)]


def atAnchors(c, p) -> list[tuple[float, float, float]]:
    data = values(p); fr = fractions(c); closed = _loops(c.closed, c.anchors)
    if not data:
        return [DEFAULT] * len(c.anchors)
    return _effective(c.anchors, fr, data, _Evaluator(*_known(c.anchors, fr, data, closed)))


def _table(p, data):
    out = dict(p)
    active = [i for i in range(3) if any(v[i] is not None and v[i] != DEFAULT[i] for v in data.values())]
    table = {}
    for aid, v in data.items():
        entry = {'srf'[i]: v[i] for i in active if v[i] is not None}
        if entry:
            table[str(aid)] = entry
    if table:
        out[KEY] = table
    else:
        out.pop(KEY, None)
    return out


def pruned(c, p) -> dict:
    if KEY not in p or c is None:
        return p
    ids = {a.id for a in c.anchors}
    out = _table(p, {aid: v for aid, v in values(p).items() if aid in ids})
    return p if KEY in out and out[KEY] == p[KEY] else out


def clean(P, c):
    for t in tubesOf(P, c):
        p = pruned(c, t.p)
        if p is not t.p:
            t.p = p; t.dirty = True


def bake(P, c):
    for t in tubesOf(P, c):
        if KEY in t.p:
            p = _table(t.p, {a.id: v for a, v in zip(c.anchors, atAnchors(c, t.p))})
            if p != t.p:
                t.p = p; t.dirty = True


def put(p, aid, value) -> dict:
    data = values(p)
    data[aid] = tuple(x if any(v[i] is not None for v in data.values()) else None for i, x in enumerate(value))
    return _table(p, data)


def edited(c, p, ids, s=None, r=None, f=None, scale=None, turn=None) -> dict:
    A = c.anchors; fr = fractions(c); closed = _loops(c.closed, A)
    before = values(p); data = {a.id: list(before.get(a.id, _EMPTY)) for a in A}
    selected = set(ids).intersection(data)
    for i, target in enumerate((s, r, f)):
        if target is None and not (i == 0 and scale is not None or i == 1 and turn is not None):
            continue
        rows = _rows(A, fr, data, closed, i)
        ev = _channel(closed, rows, i)
        old = {a.id: data[a.id][i] if data[a.id][i] is not None else ev(t) for a, t in zip(A, fr)}
        if not any(v[i] is not None for v in data.values()):
            for v in data.values():
                v[i] = DEFAULT[i]
        for aid in selected:
            x = old[aid] if target is None else target
            if i == 0 and scale is not None:
                x *= scale
            if i == 1 and turn is not None:
                x += turn
            data[aid][i] = clamp(float(f'{x:.7g}'), *_LIMITS[i])
            # Keep an on-line share exact so rounding cannot pin its neighbours.
            if i == 2 and data[aid][i] == float(f'{old[aid]:.7g}'):
                data[aid][i] = old[aid]
        # A new knot changes the slopes next door. Pin only the anchors it would move, then check again.
        missing = [(a.id, t) for a, t in zip(A, fr) if data[a.id][i] is None]
        while missing:
            ev = _channel(closed, _rows(A, fr, data, closed, i), i)
            moved = [aid for aid, t in missing if abs(ev(t) - old[aid]) > 1e-9]
            if not moved:
                break
            for aid in moved:
                data[aid][i] = old[aid]
            missing = [(aid, t) for aid, t in missing if data[aid][i] is None]
    return _table(p, data)


def cleared(c, p, ids=None, s=True, r=True, f=True) -> dict:
    return edited(c, p, ids if ids is not None else (a.id for a in c.anchors),
                  s=1.0 if s else None, r=0.0 if r else None, f=1.0 if f else None)


def tubesOf(P, c) -> list:
    return [t for t in P.tubes() if t.src == c.id]


def tubesAt(P, a) -> list[tuple]:
    return [(t, c) for t in P.tubes() if (c := P.items.get(t.src)) is not None and c.type == 'curve' and any(b is a for b in c.anchors)]


def renamed(p, amap, sign=1) -> dict:
    if KEY not in p:
        return p
    data = values(p)
    # Only stationary destinations have priority. A swap must read both entries before either moves.
    out = {aid: v for aid, v in data.items() if amap.get(aid, aid) == aid}
    for aid, v in data.items():
        dest = amap.get(aid, aid)
        if dest != aid:
            out[dest] = tuple(x if x is not None else y for x, y in zip(out.get(dest, _EMPTY), v))
    if sign != 1:
        out = {aid: (s, r * sign + 0.0 if r is not None else None, f) for aid, (s, r, f) in out.items()}
    return _table(p, out)


def rename(P, c, amap, sign=1):
    for t in tubesOf(P, c):
        if KEY in t.p:
            t.p = pruned(c, renamed(t.p, amap, sign)); t.dirty = True


def _places(old, new, fr, closed):
    # The shared objects pin the ends of each stretch. A wholly replaced end runs to the old end.
    index = {}
    for i, a in enumerate(old):
        index.setdefault(id(a), i)
    pins = [(j, index[id(a)]) for j, a in enumerate(new) if id(a) in index]
    if _loops(closed, old) and _loops(closed, new):
        # Include the closing stretch even when the first anchor occurs only once.
        if old[-1] is not old[0]:
            fr = fr + [1.0]
        if new[-1] is not new[0]:
            new = [*new, new[0]]
        elif pins and pins[-1][0] == len(new) - 1:
            pins.pop()
        pins.append((len(new) - 1, len(fr) - 1))
    if not pins or pins[0][0] > 0:
        pins.insert(0, (0, 0))
    if pins[-1][0] < len(new) - 1:
        pins.append((len(new) - 1, len(fr) - 1))
    places = [fr[pins[0][1]]]
    for (a, i), (b, j) in zip(pins, pins[1:]):
        for u in _chords(new[a:b + 1])[1:-1]:
            places.append(fr[i] + u * (fr[j] - fr[i]))
        places.append(fr[j])
    return places


def carry(P, c, old):
    tubes = [t for t in tubesOf(P, c) if KEY in t.p]
    if not tubes:
        return
    fr = _chords(old, c.closed)
    places = _places(old, c.anchors, fr, c.closed) if old and c.anchors else []
    for t in tubes:
        data = values(t.p); ev = _Evaluator(*_known(old, fr, data, _loops(c.closed, old)))
        kept = {id(a): v for a, v in zip(old, _effective(old, fr, data, ev))}
        out = {a.id: kept[id(a)] if id(a) in kept else ev(u) for a, u in zip(c.anchors, places)}
        t.p = _table(t.p, out); t.dirty = True


def pack(c, p) -> tuple | None:
    return knots(c, p)


def unpack(c, p, packed) -> dict:
    ev = _Evaluator(*packed) if packed else None
    return _table(p, {a.id: ev(t) for a, t in zip(c.anchors, fractions(c))} if ev else {})


def sections(fr, keep, ev, deg=45.0, cap=160, stable=False) -> list[float]:
    """Keep the original sections and split by total tilt. When the cap limits additions, deg is no longer guaranteed."""
    keep = set(keep); gap = (max(fr) - min(fr)) * 0.25 / (len(fr) - 1) if len(fr) > 1 else 0
    if stable:                                                      # fork.37: tolerant gap / ceil and full-precision bisection on Bend > 0
        base = sorted(keep.union(t for t in fr if t in (0, 1) or all(bGe(abs(t - u), gap, 1.0) for u in keep)))
    else:
        base = sorted(keep.union(t for t in fr if t in (0, 1) or all(abs(t - u) >= gap for u in keep)))
    room = cap - len(base)
    if room <= 0 or len(base) < 2:
        return base
    spans = []; counts = []
    for a, b in zip(base, base[1:]):
        ts = [a + (b - a) * i / 64 for i in range(64)] + [b]
        angles = [ev(t)[1] for t in ts]; acc = [0.0]
        for r, s in zip(angles, angles[1:]):
            acc.append(acc[-1] + abs(s - r))
        spans.append((ts, acc))
        counts.append(max(0, (bCeil(acc[-1] / deg) if stable else math.ceil(acc[-1] / deg)) - 1))
    total = sum(counts)
    if total > room:
        # Largest remainders distribute the last few places without exceeding the budget.
        remainders = [n * room % total for n in counts]
        counts = [n * room // total for n in counts]
        for i in sorted(range(len(counts)), key=remainders.__getitem__, reverse=True)[:room - sum(counts)]:
            counts[i] += 1
    out = [base[0]]
    for (ts, acc), n in zip(spans, counts):
        j = 1
        for i in range(1, n + 1):
            target = acc[-1] * i / (n + 1)
            while acc[j] < target:
                j += 1
            # Invert the actual tilt inside this sample (a linear estimate can still turn more than deg).
            lo, hi = ts[j - 1], ts[j]; r = ev(lo)[1]; delta = target - acc[j - 1]
            if stable:
                for _ in range(200):
                    mid = (lo + hi) / 2
                    if not (lo < mid < hi):
                        break
                    if abs(ev(mid)[1] - r) < delta:
                        lo = mid
                    else:
                        hi = mid
            else:
                for _ in range(40):
                    mid = (lo + hi) / 2
                    if abs(ev(mid)[1] - r) < delta:
                        lo = mid
                    else:
                        hi = mid
            out.append(hi)
        out.append(ts[-1])
    return out
