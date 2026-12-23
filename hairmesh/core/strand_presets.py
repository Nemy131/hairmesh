# SPDX-License-Identifier: GPL-3.0-or-later
"""fork.45: strand presets, a whole Profile modifier kept without its curve: the sections, the sizes along the lock, the
rotation, the tip, the values at the anchors and the Extras. Pure Python, no bpy.

    {'v': 1, 'name', 'profs': [the section] or [start, middle, end], 'p': the modifier's settings,
     'k': tubeanchor.pack's knots?, 'x': [{'kind', 'p', 'mask'?, 'off'?}]?}

Lengths are shares of R, half the width of the lock at its widest place (halfWidth); angles, turns and shares stay as they
are. The rotation is counted from the head: surfaceTurn says how far the frames of a curve are turned from the surface below
it, build adds that and capture takes it off. The Strand Curve ('sub') belongs to its curve and is not kept."""
import copy
import math

from . import tubeanchor as TA, tubesub as SUB
from .curves import rebuild_dirty
from .density import MASK_N
from .edit import deleteItem
from .freehand import SURFACE_REACH
from .js import clamp, nullish, truthy
from .tube import (BEND_MAX, CONVERT_NR, DEG2RAD, PAINTED, SIGNED, autoTubeRadius, bendOf, ensureTubeRef, extrasOf, maskAt, modTargets,
                   newExtra, newTube, onlyList, profAt, sweepFrames, tri, tubeProfs, tubeRadius)
from .vec3 import V3

PREFIX = 'builtin:'
DEFAULT = PREFIX + 'Diamond Lock'
KINDS = ('mask', 'thick', 'twist', 'noise', 'curl')

# The settings that are lengths. Any other number is kept as it is, one this version does not know too.
LENGTHS = {'tube': ('r0', 'r1', 'r2', 'rRef', 'step'), 'noise': ('amp', 'ampRef'),
           'curl': ('r0', 'r1', 'r2', 'r3', 'radRef', 'radius')}
WINDOW = 0.05                                                       # the head's normals are averaged over this share of the length on each side
_STRAY = 45                                                         # a normal farther off than this (degrees) is of an ear, an eyelash, a nose: it counts as this far
_LESS_TWIST = 0.1                                                   # what a degree of twist costs, against a degree off the head all along
_CARRIED = 0.25                                                     # what a place away from the head counts, against one near it
_BIG = 1e6
_EPS = 1e-6                                                         # (the sliders write float32)
_FRAMES = CONVERT_NR + 1                                            # (odd: a frame at 0.5)

_LEN = (0, _BIG); _SHARE = (0, 1); _TURN = (-720, 720)
# The sliders' ranges, both ways where Apply Symmetry turns the sign (the angles, the turns, a spread).
_RANGES = {
    'tube': {'r0': _LEN, 'r1': _LEN, 'r2': _LEN, 'rot0': _TURN, 'rot1': _TURN, 'rot2': _TURN, 'tipLen': (0.01, 1), 'bend': (0, BEND_MAX)},
    'mask': {}, 'thick': {}, 'twist': {'deg': _TURN},
    'noise': {'amp': _LEN, 'ampRef': _LEN, 'freq': (0.5, 20), 'pure': _SHARE, 'sx': (-1, 1), 'sy': (-1, 1),
              'rot0': (-180, 180), 'rot1': (-180, 180), 'rot2': (-180, 180), 'seed': (1, 50)},
    'curl': {'r0': _LEN, 'r1': _LEN, 'r2': _LEN, 'r3': _LEN, 'radRef': _LEN, 'radius': _LEN,
             'd0': (-4, 4), 'd1': (-4, 4), 'd2': (-4, 4), 'd3': (-4, 4), 'phase': (-180, 180), 'spin': (-180, 180),
             'thick': (0.1, 3), 'smooth': _SHARE, 'shrink': _SHARE, 'thin': _SHARE, 'followAmt': _SHARE, 'followFrom': _SHARE},
}
_REQUIRED = ('r0', 'r1', 'r2', 'rRef', 'rot0', 'rot1', 'rot2', 'collapse', 'tipLen')
_ROT = ('rot0', 'rot1', 'rot2')
_FLAGS = ('collapse', 'ignore', 'plane', 'follow')


# ---------------- validation ----------------

def _number(v):
    try:
        return type(v) in (int, float) and math.isfinite(v)
    except OverflowError:                                           # (an integer beyond the floats)
        return False


def _need(ok, what):
    if not ok:
        raise ValueError(f'Invalid strand preset: {what}')


def _settings(kind, p, what):
    _need(isinstance(p, dict) and all(isinstance(k, str) for k in p), what)
    out = {}
    for k, v in p.items():
        if k == 'only' and kind == 'mask':
            continue
        if k in _FLAGS:
            _need(type(v) is bool, f'{what} {k}')
        elif k in _RANGES[kind]:
            lo, hi = _RANGES[kind][k]
            _need(_number(v) and lo - _EPS <= v <= hi + _EPS, f'{what} {k}')
        elif k in LENGTHS.get(kind, ()):                            # (rRef and step: never 0)
            _need(_number(v) and 0 < v <= _BIG, f'{what} {k}')
        else:
            _need(v is None or type(v) in (bool, str) or _number(v), f'{what} {k}')
        out[k] = v
    return out


def _knots(k):
    _need(isinstance(k, (list, tuple)) and len(k) == 4 and type(k[0]) is bool, 'values at the anchors')
    out = [k[0]]
    for rows, (lo, hi) in zip(k[1:], ((TA.S_MIN, TA.S_MAX), (-TA.R_MAX, TA.R_MAX), (0, 1))):
        _need(isinstance(rows, (list, tuple)) and all(isinstance(r, (list, tuple)) and len(r) == 2 and all(map(_number, r)) for r in rows), 'values at the anchors')
        _need(all(0 <= t <= 1 and lo <= v <= hi for t, v in rows) and all(a[0] < b[0] for a, b in zip(rows, rows[1:])), 'values at the anchors')
        _need(not (k[0] and rows and rows[-1][0] - rows[0][0] >= 1), 'values at the anchors')   # (around a loop the first follows the last)
        out.append([list(r) for r in rows])
    return out


def validate(preset):
    """a copy of the preset with what this version knows of it, or ValueError"""
    _need(isinstance(preset, dict) and type(preset.get('v')) is int and preset['v'] == 1, 'version')
    name = preset.get('name')
    _need(isinstance(name, str) and name.strip() and not name.startswith(PREFIX), 'name')
    profs = preset.get('profs')
    _need(isinstance(profs, (list, tuple)) and len(profs) in (1, 3), 'sections')
    for Q in profs:
        _need(isinstance(Q, (list, tuple)) and len(Q) >= 3 and len(Q) == len(profs[0]), 'sections')
        _need(all(isinstance(q, (list, tuple)) and len(q) == 2 and all(_number(x) and abs(x) <= _BIG for x in q) for q in Q), 'sections')
    p = _settings('tube', preset.get('p'), 'setting')
    for k in _REQUIRED:
        _need(k in p, f'setting {k} missing')
    _need(TA.KEY not in p and SUB.KEY not in p, 'setting')
    out = {'v': 1, 'name': name, 'profs': [[list(q) for q in Q] for Q in profs], 'p': p}
    if preset.get('k') is not None:
        out['k'] = _knots(preset['k'])
    extras = preset.get('x')
    if extras is not None:
        _need(isinstance(extras, (list, tuple)), 'Extras')
        out['x'] = []
        for x in extras:
            _need(isinstance(x, dict) and x.get('kind') in KINDS, 'kind of an Extra')
            kind = x['kind']; e = {'kind': kind, 'p': _settings(kind, x.get('p'), kind)}
            if kind == 'mask':
                only = x['p'].get('only')
                _need(only is None or (isinstance(only, (list, tuple)) and all(type(i) is int and 0 <= i < len(extras) for i in only)), 'Affects Only')
                e['p']['only'] = None if only is None else list(only)
            if kind in PAINTED:
                W = x.get('mask'); lo = -1 if SIGNED(kind) else 0
                _need(isinstance(W, (list, tuple)) and len(W) == MASK_N and all(_number(w) and lo - _EPS <= w <= 1 + _EPS for w in W), f'{kind} weights')
                e['mask'] = list(W)
            if x.get('off') is not None:
                _need(type(x['off']) is bool, 'Extra')
                if x['off']:
                    e['off'] = True
            out['x'].append(e)
        if not out['x']:
            del out['x']
    w = _widest(out)
    _need(math.isfinite(w) and w > 0, 'no width')
    return out


# ---------------- sizes ----------------

class _Unit:
    """a preset as the modifier the section functions of tube.py read"""
    def __init__(self, preset):
        Q = preset['profs']
        self.profs = Q if len(Q) == 3 else None
        self.profile = Q[0]; self.p = preset['p']


def _packed(preset):
    k = preset.get('k')
    return (k[0], *(tuple(map(tuple, rows)) for rows in k[1:])) if k else None


def _peak(f, ts):
    """the largest f(t) over the lock: at one of `ts`, on an even grid, or between two places of it"""
    ts = sorted({0.0, 0.5, 1.0, *ts, *(i / 192 for i in range(193))})
    vs = [f(t) for t in ts]
    if any(v != v for v in vs):
        return math.nan
    i = max(range(len(ts)), key=vs.__getitem__); best = vs[i]
    lo, hi = ts[max(i - 1, 0)], ts[min(i + 1, len(ts) - 1)]
    for _ in range(40):
        a = lo + (hi - lo) / 3; b = hi - (hi - lo) / 3
        fa, fb = f(a), f(b); best = max(best, fa, fb)
        if fa < fb:
            lo = a
        else:
            hi = b
    return best


def _along(it, knots, size):
    """t -> the radius times size(section, turn in degrees) there, with the values at the anchors (`knots`)"""
    ev = TA._Evaluator(*knots) if knots else lambda t: TA.DEFAULT
    p = it.p

    def f(t):
        s, r, _f = ev(t)
        return tubeRadius(p, t) * s * size(profAt(it, t), tri(p['rot0'], p['rot1'], p['rot2'], t) + r)
    return f


def _over(it, knots, size):
    """the largest value of _along over the lock"""
    return _peak(_along(it, knots, size), [1 - clamp(it.p['tipLen'], 0.01, 1), *(t for rows in (knots or ())[1:] for t, _v in rows)])


def _across(Q, _turn):
    return max(abs(q[0]) for q in Q)


def _inward(Q, turn):
    a = turn * DEG2RAD; ca = math.cos(a); sa = math.sin(a)
    return max(0.0, *(x * sa - y * ca for x, y in Q))


def _widest(preset):
    return _over(_Unit(preset), _packed(preset), _across)


def halfWidth(P, t):
    """R: half the width of the lock at its widest place, the values at the anchors in it, the Extras not; NaN for a
    modifier whose settings give none"""
    if len(t.profile or ()) < 3 or not all(_number(t.p.get(k)) for k in ('r0', 'r1', 'r2')):
        return math.nan
    it = _Unit({'profs': tubeProfs(t), 'p': {**t.p, 'rot0': 0, 'rot1': 0, 'rot2': 0, 'tipLen': nullish(t.p.get('tipLen'), 0.25)}})
    return _over(it, TA.knots(P.items.get(t.src), t.p), _across)


def depth(preset):
    """how far the lock goes to the inner side of its curve, as a share of R (the preset's own rotation in it, the Extras
    not)"""
    return _over(_Unit(preset), _packed(preset), _inward) / _widest(preset)


def depthAt(preset):
    """depth place by place: a function of the share of the length (0 root .. 1 tip)"""
    f = _along(_Unit(preset), _packed(preset), _inward); w = _widest(preset)
    return lambda u: f(clamp(u, 0, 1)) / w


def fractions(preset):
    """where along the lock the preset has values at anchors"""
    k = preset.get('k')
    return sorted({t for rows in k[1:] for t, _v in rows}) if k else []


# ---------------- the turn to the head ----------------

def _settled(a, b, c):
    """the three angles by whole turns together into -180..180, or the middle one alone when they do not fit"""
    fits = lambda v: abs(v) <= 180 + 1e-9                           # noqa: E731
    turns = sorted((round(-v / 360) + k for v in (a, b, c) for k in (-1, 0, 1)), key=abs)
    n = next((n for n in turns if all(fits(v + 360 * n) for v in (a, b, c))), None)
    if n is None:
        n = next(n for n in turns if fits(b + 360 * n))
    return tuple(v + 360 * n for v in (a, b, c))


def _fitted(rows):
    """the turns at the root, the middle and the tip that fit `rows` (place along the curve, degrees, weight) best,
    running evenly between them. A place counts no more than _STRAY wrong, so the ear or the eyelashes a strand passes do
    not turn it; where two answers fit alike the one that twists less is taken"""
    less = _LESS_TWIST * sum(w for _u, _a, w in rows)
    off = lambda a, b: (a - b + 180) % 360 - 180                    # noqa: E731
    halves = [[(abs(1 - 2 * u), a, w) for u, a, w in rows if (u <= 0.5) == first] for first in (True, False)]
    first = rows[0][1]; steps = sorted(range(-12, 13), key=abs); best = None
    for m in (first + 15 * k for k in steps):
        cost = 0; ends = []
        for half in halves:
            c, k = min((round(sum(w * min(abs(off(a, m + 15 * k * x)), _STRAY) for x, a, w in half) + less * 15 * abs(k), 6), i) for i, k in enumerate(steps))
            cost += c; ends.append(m + 15 * steps[k])
        if best is None or cost < best[0] - 1e-5:
            best = cost, ends[0], m, ends[1]
    d = list(best[1:])
    for _ in range(12):                                             # the grid's answer made exact: least squares, weighed towards the least sum
        A = [[0.0] * 4 for _i in range(3)]

        def add(row, v, w):
            for i in range(3):
                for j in range(3):
                    A[i][j] += w * row[i] * row[j]
                A[i][3] += w * row[i] * v
        for end, half in zip((0, 2), halves):
            for x, a, w in half:
                row = [0.0, 1 - x, 0.0]; row[end] = x
                f = d[1] + (d[end] - d[1]) * x; e = off(a, f)
                if abs(e) < _STRAY:
                    add(row, f + e, w / max(abs(e), 1))
            row = [0.0, -1.0, 0.0]; row[end] = 1.0
            add(row, 0.0, less / max(abs(d[end] - d[1]), 1))
        for i in range(3):
            if abs(A[i][i]) < 1e-12:
                return tuple(d)
            for j in range(3):
                if j != i:
                    k = A[j][i] / A[i][i]; A[j] = [p - k * q for p, q in zip(A[j], A[i])]
        d = [A[i][3] / A[i][i] for i in range(3)]
    return tuple(d)


def surfaceTurn(P, c, nearest, R=0):
    """(d0, d1, d2), degrees: how far the outward side of a section with no rotation is turned from the head's normal at
    the root, the middle and the tip of the curve, as they fit the whole way between them best (_fitted). Away from the
    head the turn of the last place near it on the way from the root, before the first one that of the first; no head: 0.
    `nearest`: pick.head_outward(P); `R`: half the width of the lock, a wide one stands farther from the head"""
    if nearest is None or len(c.samples) < 2:
        return 0.0, 0.0, 0.0
    F = sweepFrames(P, c, _FRAMES)
    last = _FRAMES - 1; w = round(WINDOW * last)
    reach = SURFACE_REACH * P.S.scale + R
    hits = [h[1] if h is not None and f.p.distanceTo(h[0]) <= reach else None for f, h in ((f, nearest(f.p)) for f in F)]

    def turn(i):
        if hits[i] is None:
            return None
        n = V3()
        for j in range(max(0, i - w), min(last, i + w) + 1):
            if hits[j] is not None:
                n.add(hits[j])
        n.normalize()
        x = n.dot(F[i].N); y = n.dot(F[i].B)
        return math.degrees(math.atan2(y, x)) if math.hypot(x, y) > 0.2 else None   # (the hair stands on the head: no side is up)

    got = [(i, turn(i)) for i in range(0, last + 1, 4)]
    d = next((a for _i, a in got if a is not None), None)
    if d is None:
        return 0.0, 0.0, 0.0
    rows = []
    for i, a in got:
        d = d if a is None else a
        rows.append((i / last, d, _CARRIED if a is None else 1))
    return _settled(*_fitted(rows))


# ---------------- capture ----------------

def _scaled(kind, p, k):
    return {q: v * k if q in LENGTHS.get(kind, ()) and _number(v) else v for q, v in p.items()}


def _weights(W):
    if not W:
        return [0] * MASK_N
    W = [0 if w is None else w for w in W]
    return W if len(W) == MASK_N else [maskAt(W, i / (MASK_N - 1)) for i in range(MASK_N)]


def _bundle(P, t):
    """the Extras to keep, and what each Mask is limited to: its list without the Extras of other locks. A Mask that
    worked on those alone is left out (with an empty list it would work on all)"""
    xs = [x for x in extrasOf(P, t) if x.mesh is None and x.kind in KINDS]
    only = {x.id: onlyList(P, x) for x in xs if x.kind == 'mask'}
    while True:
        ids = {x.id for x in xs}
        rest = [x for x in xs if x.kind != 'mask' or not only[x.id] or truthy(x.p.get('ignore')) or ids.intersection(only[x.id])]
        if len(rest) == len(xs):
            return xs, only
        xs = rest


def capture(P, t, name, nearest=None):
    """the modifier t as a preset called `name`, or ValueError with the reason"""
    rebuild_dirty(P)
    c = P.items.get(t.src)
    if getattr(c, 'type', None) != 'curve' or len(c.samples) < 2:
        raise ValueError('The source curve is missing')
    ensureTubeRef(P, t)
    R = halfWidth(P, t)
    if not (math.isfinite(R) and R > 0):
        raise ValueError('The strand has no width')
    p = {k: 0 if v is None else v for k, v in t.p.items() if k not in (TA.KEY, SUB.KEY) and (v is not None or k in _ROT)}
    p['collapse'] = truthy(p.get('collapse'))
    p['tipLen'] = clamp(p.get('tipLen', 0.25), 0.01, 1)
    if 'bend' in p:
        p['bend'] = bendOf(p)
    if not truthy(p.get('step')):
        p.pop('step', None)
    p = _scaled('tube', p, 1 / R)
    if all(_number(p.get(k)) for k in _ROT):                       # (else validate says which)
        turn = surfaceTurn(P, c, nearest, R)
        p.update(zip(_ROT, (round(v, 9) + 0.0 for v in _settled(*(p[k] - d for k, d in zip(_ROT, turn))))))
    Q = tubeProfs(t)
    out = {'v': 1, 'name': name, 'profs': [[list(q) for q in S] for S in (Q if t.profs is Q else Q[:1])], 'p': p}
    k = TA.pack(c, t.p)
    if k is not None:
        out['k'] = k
    xs, only = _bundle(P, t); place = {x.id: i for i, x in enumerate(xs)}
    for x in xs:
        q = {a: v for a, v in x.p.items() if v is not None}
        for a in _FLAGS:
            if a in q:
                q[a] = truthy(q[a])
        e = {'kind': x.kind, 'p': _scaled(x.kind, q, 1 / R)}
        if x.kind == 'mask':
            e['p']['only'] = [place[i] for i in only[x.id] if i in place] if x.p.get('only') is not None else None
        if x.kind in PAINTED:
            e['mask'] = _weights(x.mask)
        if x.visible is False:
            e['off'] = True
        out.setdefault('x', []).append(e)
    return validate(out)


# ---------------- build ----------------

def _fill(P, t, c, preset, R, nearest):
    """the preset's sections and settings on the modifier t, 2R wide"""
    Q = [[list(q) for q in S] for S in preset['profs']]
    t.profs = Q if len(Q) == 3 else None
    t.profile = Q[0]
    t.p = TA.unpack(c, dict(preset['p']), _packed(preset))
    size = R / halfWidth(P, t)                                      # (measured here: the values at other anchors can give another width)
    p = _scaled('tube', t.p, size)
    p.update(zip(_ROT, _settled(*(p[k] + d for k, d in zip(_ROT, surfaceTurn(P, c, nearest, R))))))
    t.p = p; t.dirty = True
    return size


def _addExtras(P, t, preset, size):
    made = []
    for e in preset.get('x', ()):
        x = newExtra(P, t, e['kind'])
        x.p = _scaled(e['kind'], e['p'], size)
        if 'mask' in e:
            x.mask = list(e['mask'])
        if e.get('off'):
            x.visible = False
        made.append(x)
    for x in made:
        if x.p.get('only') is not None:
            x.p['only'] = [made[i].id for i in x.p['only']]


def build(P, c, preset, R, nearest=None):
    """a new modifier on the curve c from the preset, 2R wide at its widest place, turned to the head. ValueError with
    nothing touched"""
    preset = validate(preset)
    if not (_number(R) and R > 0):
        raise ValueError('A strand needs a width')
    if len(c.anchors) < 2:
        raise ValueError('The curve needs two anchors or more')
    rebuild_dirty(P)
    t = newTube(P, c, preset['profs'][0])
    _addExtras(P, t, preset, _fill(P, t, c, preset, R, nearest))
    return t


def applyPreset(P, sel_ids, preset, nearest=None):
    """the preset on the selected curves (and the curves of selected modifiers): a curve without a modifier gets one, of
    the automatic radius; a modifier keeps its width, its Strand Curve and, unless the preset has one, its own loop step.
    Extras are replaced only by a preset that has some. Returns (the modifiers, the toast)"""
    preset = validate(preset)
    rebuild_dirty(P)
    cs = [c for c in modTargets(P, sel_ids) if len(c.samples) >= 2]
    if not cs:
        return [], 'Select the curves or strands to apply the preset to'
    made = []; gone = 0
    for c in cs:
        t = next((x for x in P.tubes() if x.src == c.id), None)
        if t is None:
            made.append(build(P, c, preset, autoTubeRadius(P, c), nearest))
            continue
        ensureTubeRef(P, t)
        old = t.p; R = halfWidth(P, t)
        size = _fill(P, t, c, preset, R if math.isfinite(R) and R > 0 else autoTubeRadius(P, c), nearest)
        if SUB.KEY in old:
            t.p[SUB.KEY] = copy.deepcopy(old[SUB.KEY])
        if 'step' in old and 'step' not in t.p:
            t.p['step'] = old['step']
        if preset.get('x'):
            for x in extrasOf(P, t):
                if x.mesh is None:
                    deleteItem(P, x.id); gone += 1
            _addExtras(P, t, preset, size)
        P.gen += 1; P.rev += 1
        made.append(t)
    msg = f'{preset["name"]} applied to {len(made)} strand{"s" if len(made) != 1 else ""}'
    if gone:
        msg += f', {gone} Extra{"s" if gone != 1 else ""} replaced'
    return made, msg


# ---------------- the built-in ones ----------------

def _builtin(name, prof, r0, r1, r2, tip):
    q = {'v': 1, 'name': name, 'profs': [prof],
         'p': {'r0': r0, 'r1': r1, 'r2': r2, 'rRef': 1.0, 'rot0': 0, 'rot1': 0, 'rot2': 0, 'collapse': True, 'tipLen': tip}}
    w = _widest(q)
    q['p'].update({k: q['p'][k] / w for k in ('r0', 'r1', 'r2')})
    return validate(q)


BUILTINS = [
    _builtin('Diamond Lock', [[-1, 0], [0, -0.35], [1, 0], [0, 0.35]], 0.75, 1, 0.7, 0.35),
    _builtin('Ridge Lock', [[-1, -0.2], [1, -0.2], [0, 0.45]], 0.8, 1, 0.6, 0.35),
    _builtin('Bangs', [[-1, 0], [0, -0.22], [1, 0], [0, 0.22]], 0.7, 1, 0.8, 0.3),
    _builtin('Side Lock', [[-1, -0.25], [1, -0.25], [0.55, 0.3], [-0.55, 0.3]], 0.6, 1, 0.5, 0.45),
    _builtin('Twintail', [[-1, 0], [-0.5, -0.45], [0.5, -0.45], [1, 0], [0.5, 0.45], [-0.5, 0.45]], 0.45, 1, 0.6, 0.5),
    _builtin('Wisp', [[-1, -0.2], [1, -0.2], [0, 0.4]], 0.6, 0.8, 0.4, 0.7),
]


def find(key, user=()):
    """the preset of a key: 'builtin:<name>', or the name of one of the user's; the default one when there is none"""
    b = {PREFIX + q['name']: q for q in BUILTINS}
    if key in b:
        return b[key]
    return next((q for q in user if q['name'] == key), b[DEFAULT])
