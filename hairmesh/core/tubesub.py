# SPDX-License-Identifier: GPL-3.0-or-later
"""fork.36: editable strand offsets in the source curve's frame, by arc share."""
import copy
import math

from . import tubeanchor as TA
from .js import js_or
from .vec3 import V3

KEY = 'sub'
GAP = 0.02
CAP = 48
_GAPTOL = GAP - 1e-9
_ID_MAX = (1 << 31) - 1
_IN_MAX = 1e6
_READ_MAX = 1e12
_ZERO = (0.0, 0.0, 0.0)


def _finite(x):
    try:
        return type(x) in (int, float) and math.isfinite(x)
    except OverflowError:                                         # integer outside float range
        return False


def _row(r):
    return (isinstance(r, (list, tuple)) and len(r) == 5
            and type(r[0]) is int and 1 <= r[0] <= _ID_MAX
            and _finite(r[1]) and 0 < r[1] <= 1
            and all(_finite(x) and abs(x) <= _READ_MAX for x in r[2:]))


def _read(p):
    sub = p.get(KEY) if isinstance(p, dict) else None
    if not isinstance(sub, dict) or type(sub.get('v')) is not int or sub['v'] != 1 or not isinstance(sub.get('a'), list):
        return None
    valid = [(r[0], *map(float, r[1:])) for r in sub['a'] if _row(r)]
    out = []; seen = set()
    for r in sorted(valid, key=lambda r: r[1]):
        if r[0] in seen or (out and r[1] - out[-1][1] < 1e-6):
            continue
        out.append(r); seen.add(r[0])
    return tuple(out), sub.get('off') is True


def has(p):
    return _read(p) is not None


def on(p):
    data = _read(p)
    return data is not None and not data[1]


def rows(p):
    data = _read(p)
    return data[0] if data else ()


def _active(p):
    data = _read(p)
    if data and not data[1] and any(r[2:] != _ZERO for r in data[0]):
        return data[0]
    return ()


def moved(p):
    return bool(_active(p))


def key(p):
    R = _active(p)
    return tuple(r[1:] for r in R) if R else None


def _interp(R, closed):
    # A closed curve returns to the fixed root, even with a stored offset at the tip.
    if closed and R and R[-1][1] == 1:
        R = R[:-1]
    x = [0.0] + [r[1] for r in R]
    if x[-1] != 1:
        x.append(1.0)
    h = [b - a for a, b in zip(x, x[1:])]

    def component(i):
        y = [0.0] + [r[i] for r in R]
        if len(y) < len(x):
            y.append(0.0)
        if not any(y):
            return lambda t: 0.0
        m = TA._slopes(h, y) if len(x) > 2 else [0.0, 1.5 * y[1]]
        m[0] = 0.0
        if closed:
            m[-1] = 0.0

        def ev(t):
            lo = 0; hi = len(x) - 1
            if t <= 0:
                return y[0]
            if t >= 1:
                return y[-1]
            while hi - lo > 1:
                mid = (lo + hi) // 2
                if t < x[mid]:
                    hi = mid
                else:
                    lo = mid
            if t == x[lo]:
                return y[lo]
            u = (t - x[lo]) / h[lo]
            w = u * u * (3 - 2 * u); k = h[lo] * u * (1 - u)
            return y[lo] + (y[hi] - y[lo]) * w + k * ((1 - u) * m[lo] - u * m[hi])

        return ev

    fn, fb, fu = map(component, (2, 3, 4))
    return lambda t: (fn(t), fb(t), fu(t))


def field(p, closed=False):
    R = _active(p)
    return _interp(R, closed) if R else None


def suggested(P, t):
    from .tube import activeExtras, curlTurns
    s = f = 0
    for x in activeExtras(P, t):
        if x.kind == 'curl':
            v = curlTurns(x) * 4
            if _finite(v):
                s += v
        elif x.kind == 'noise':
            v = js_or(x.p.get('freq'), 1) * 2
            if _finite(v):
                f = max(f, v)
    return min(32, max(4, math.ceil(s) if _finite(s) else 0, math.ceil(f)))


def _write(p, R):
    # Modifier copies can still share every nested list.
    return {**p, KEY: {**p.get(KEY, {}), 'v': 1, 'a': [list(r) for r in R]}}


def made(P, t, count=None):
    if KEY in t.p and not has(t.p):
        return t.p
    count = max(1, min(CAP, int(suggested(P, t) if count is None else count)))
    out = _write(t.p, ((i, i / count, *_ZERO) for i in range(1, count + 1)))
    if out[KEY].get('off') is not True:
        out[KEY].pop('off', None)
    return out


def _next(R, need=1):
    hi = max((r[0] for r in R), default=0)
    if hi + need <= _ID_MAX:
        return hi + 1
    used = {r[0] for r in R}
    aid = 1
    while any(aid + k in used for k in range(need)):
        aid += 1
    return aid


def _rounded(d):
    return tuple(float(f'{x:.9g}') + 0.0 for x in d)


def _fit_read(d):
    if not all(_finite(x) for x in d):
        return _ZERO
    m = max(abs(x) for x in d)
    if m > _READ_MAX:
        s = _READ_MAX / m
        d = tuple(max(-_READ_MAX, min(_READ_MAX, x * s)) for x in d)
    return _rounded(d)


def resampled(p, count, closed):
    data = _read(p)
    if not data:
        return p
    count = max(1, min(CAP, int(count)))
    f = _interp(data[0], closed); first = _next(data[0], count)
    shares = (i / count for i in range(1, count + 1))
    return _write(p, ((aid, t, *_fit_read(f(t))) for aid, t in enumerate(shares, first)))


def inserted(p, share, closed):
    data = _read(p)
    if not data or not _finite(share) or not _GAPTOL <= share <= 1:
        return p, None
    R = data[0]
    if len(R) >= CAP or any(abs(share - r[1]) < _GAPTOL for r in R):
        return p, None
    aid = _next(R); d = _interp(R, closed)(share)
    return _write(p, sorted((*R, (aid, float(share), *_fit_read(d))), key=lambda r: r[1])), aid


def removed(p, ids):
    data = _read(p)
    if not data:
        return p
    ids = set(ids)
    kept = (r for r in data[0] if r[0] not in ids or r[1] == 1)
    return _write(p, (r if r[0] not in ids else (*r[:2], *_ZERO) for r in kept))


def placed(p, offsets):
    data = _read(p)
    if not data:
        return p
    out = []
    for r in data[0]:
        d = offsets.get(r[0])
        if isinstance(d, (list, tuple)) and len(d) == 3 and all(_finite(x) and abs(x) <= _IN_MAX for x in d):
            r = (*r[:2], *_rounded(d))
        out.append(r)
    return _write(p, out)


def reset(p, ids=None):
    data = _read(p)
    if not data:
        return p
    ids = set(ids) if ids is not None else None
    return _write(p, ((*r[:2], *_ZERO) if ids is None or r[0] in ids else r for r in data[0]))


def switched(p, on):
    data = _read(p)
    if not data:
        return p
    out = _write(p, data[0])
    if on:
        out[KEY].pop('off', None)
    else:
        out[KEY]['off'] = True
    return out


def without(p):
    return {k: v for k, v in p.items() if k != KEY} if has(p) else p


def mirrored(p, turned=False):
    # Apply Symmetry's copy: the reflected B axis needs the opposite sign; where the copy's start normal is the reflected
    # one reversed (turned), N takes the sign instead. Unknown data stays as it is. The values are read ones, so they are
    # written as they are (no input limit).
    data = _read(p)
    if not data:
        return {**p, KEY: copy.deepcopy(p[KEY])} if KEY in p else p
    if turned:
        return _write(p, ((r[0], r[1], -r[2] + 0.0, r[3], r[4]) for r in data[0]))
    return _write(p, ((*r[:3], -r[3] + 0.0, r[4]) for r in data[0]))


# Edits of the source curve: offsets travel as model-space vectors and are read again in the new frames.
def _vec(axes, d):
    if not (d[0] or d[1] or d[2]):
        return V3()
    N, B, T = axes
    return V3().addScaledVector(N, d[0]).addScaledVector(B, d[1]).addScaledVector(T, d[2])


def _snap(u):
    if abs(u) <= 1e-9:
        return 0.0
    if abs(u - 1.0) <= 1e-9:
        return 1.0
    return float(u)


class Captured:
    __slots__ = ('rows', 'closed', '_f', '_E')

    def __init__(self, rows, closed, f, E):
        self.rows = rows
        self.closed = closed
        self._f = f
        self._E = E

    def at(self, share):
        from . import tube
        return _vec(tube._frameAt(self._E, share)[1:], self._f(share))


def capture(P, t):
    data = _read(t.p)
    c = P.items.get(t.src) if data is not None else None
    if c is None or c.type != 'curve' or len(c.anchors) < 2:
        return None
    # The samples on hand are the shape the offsets were placed on: an edit may already have marked the curve dirty.
    if len(c.samples) < 2 or not c.arc:
        from . import curves
        P.gen += 1; curves.rebuildCurve(P, c); c.dirty = True
    if len(c.samples) < 2:
        return None
    from . import tube
    E = tube.editFrames(P, t, c); closed = TA._loops(c.closed, c.anchors)
    R = data[0]
    rows = tuple((aid, s, V3() if closed and s == 1 else _vec(tube._frameAt(E, s)[1:], (n, b, u)))
                 for aid, s, n, b, u in R)
    return Captured(rows, closed, _interp(R, closed), E)


def remap(P, t, cap, a0, a1, b0, b1, more=()):
    if cap is None:
        return
    c = P.items.get(t.src)
    if c is None or c.type != 'curve' or len(c.anchors) < 2:
        return
    from . import curves, tube
    P.gen += 1; curves.rebuildCurve(P, c); c.dirty = True
    E = tube.editFrames(P, t, c)
    ends = []; cand = []
    for x0, x1, y0, y1 in ((a0, a1, b0, b1), *more):
        if x1 == x0:
            continue
        for a, b in ((x0, y0), (x1, y1)):
            u = _snap(b)
            if u > 0:
                ends.append((u, cap.at(a)))
        lo, hi = (x0, x1) if x0 < x1 else (x1, x0)
        for aid, s, v in cap.rows:
            if lo <= s <= hi:
                cand.append((aid, _snap(y0 + (s - x0) * (y1 - y0) / (x1 - x0)), v))
    # fork.36: reserve the tip knot (u=1.0) first, inheriting the closest candidate within GAP.
    tip_aid = None; tip_v = V3(); tip_d = _GAPTOL
    for u, v in ends:
        d = 1.0 - u
        if 0.0 <= d < tip_d:
            tip_d = d; tip_aid = None; tip_v = v
    for aid, u, v in cand:
        d = 1.0 - u
        if 0.0 <= d < tip_d:
            tip_d = d; tip_aid = aid; tip_v = v
    kept = [[tip_aid, 1.0, tip_v]]
    for u, v in sorted(ends, key=lambda e: e[0]):
        if len(kept) < CAP and _GAPTOL <= u <= 1 and not any(abs(u - k[1]) < _GAPTOL for k in kept):
            kept.append([None, u, v])
    used = {tip_aid} if tip_aid is not None else set(); rejected = []
    for aid, u, v in sorted(cand, key=lambda r: (-r[2].length(), r[1])):
        if aid not in used and len(kept) < CAP and _GAPTOL <= u <= 1 and not any(abs(u - k[1]) < _GAPTOL for k in kept):
            kept.append([aid, u, v]); used.add(aid)
        else:
            rejected.append((aid, u))
    nxt = _next(cap.rows, max(1, sum(1 for k in kept if k[0] is None)))
    for k in kept:
        if k[0] is not None:
            continue
        u = k[1]; near = None; best = _GAPTOL
        for aid, ru in rejected:
            d = abs(ru - u)
            if aid not in used and d < best:
                best = d; near = aid
        if near is not None:
            k[0] = near; used.add(near)
        else:
            k[0] = nxt; nxt += 1
    out = []
    for aid, u, v in sorted(kept, key=lambda k: k[1]):
        if not (v.x or v.y or v.z):
            d = _ZERO
        else:
            N, B, T = tube._frameAt(E, u)[1:]
            d = _fit_read((v.dot(N), v.dot(B), v.dot(T)))
        out.append((aid, u, *d))
    t.p = _write(t.p, out); t.dirty = True


def copied(p):
    out = dict(p)
    if KEY in out:
        out[KEY] = copy.deepcopy(out[KEY])
    return out


def scaled(p, k):
    if not isinstance(p, dict) or not _finite(k):
        return p
    sub = p.get(KEY)
    # fork.36: only scale known v==1 sub-curve data
    if not isinstance(sub, dict) or type(sub.get('v')) is not int or sub['v'] != 1 or not isinstance(sub.get('a'), list):
        return p
    out = []
    for r in sub['a']:
        if _row(r):
            try:
                d = (r[2] * k, r[3] * k, r[4] * k)
            except OverflowError:
                return p
            if not all(_finite(x) and abs(x) <= _READ_MAX for x in d):
                return p
            out.append([r[0], r[1], d[0] + 0.0, d[1] + 0.0, d[2] + 0.0])
        else:
            out.append(copy.deepcopy(r))
    return {**p, KEY: {**sub, 'a': out}}
