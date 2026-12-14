# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Riel
# Fork (Nemy131/hairmesh) 1.2.0+fork.13: the Patch item, phase 1 (core only, no bpy).
"""Patch (fork.13): a quad grid filling a region bounded by 3 or 4 runs of curves welded at their corners — e.g. the
hairline on top, a curve down to the ear and a left edge —, with its own rows x cols, a bulge and a flip. Not in the
original app: an item of the fork's own (model.Patch), saved in the project as type 'patch'.

The boundary is the closed loop through the selected curves that Fill Hole finds (walls.findLoop); a run of one curve
is a side. 4 sides: a bilinearly blended Coons patch, opposite sides paired by normalized arc length. 3 sides: all quads,
three Coons blocks meeting at one inner point. Pure Python; selection, undo, preview and Convert are the caller's
(phase 2/3)."""
import math
import weakref

from .curves import rebuildCurve
from .edit import addItem, deleteItem
from .geom import atF, faceNormal, nearestF, polyLen, resample
from .hairmesh_io import defaultStep
from .js import js_max, js_round, nullish, to_int32
from . import model as M
from .vec3 import V3, Vec3
from .walls import NO_LOOP, findLoop

FEW_CURVES = 'Select the curves around the patch (3 or 4 sides, welded at the corners)'
BAD_SIDES = 'A patch needs 3 or 4 sides: the loop through these curves has {n}'
MAX_COUNT = 128
BAD_COUNT = f'Rows and columns must be whole numbers from 1 to {MAX_COUNT}'
BAD_TRI = 'A 3-sided patch needs an even number of columns, at least 2 and fewer than twice the rows'
BULGE_MIN, BULGE_MAX = -1.0, 1.0                                    # fork.23: sheet and Ctrl+Wheel
BAD_BULGE = f'Bulge must be a number from {BULGE_MIN:g} to {BULGE_MAX:g}'
BAD_FLIP = 'Flip must be on or off (True / False, 1 / 0)'
BAD_KEY = 'Unknown patch property: {key}'
JUNCTION_CORNER = 'A curve junction must stay a corner'             # fork.16
CORNER_COUNT = 'A patch needs 3 or 4 corners'                       # fork.16
NOT_ON_LOOP = "Click an anchor on the patch's boundary"             # fork.16
SEAM_RUN = 'A side would go the other way round a closed curve: add a corner on that curve'   # fork.16
MATCH_TOL = 0.25                                                    # fork.18: x loop step; rows sit on chords of the resampled curve (~2e-4 steps off on a bend)
CORNER_GAP = 0.25                                                   # x loop step; leave out a near-corner row to avoid a sliver
COVER = 2.0                                                         # an end gap of up to this many reference spacings still covers the run
MATCH_FIXED = '{what} fixed by the wall beside it — turn off Match Walls to set it'
MATCH_UNEVEN = ('Match Walls: the walls beside sides {a} and {b} have {na} and {nb} faces; '
                'side {s} gets {k} extra points between its wall vertices')
MATCH_TRI = 'Match Walls: side {i} stays unmatched — its wall would break the 3-sided rule (columns even, at least 2 and fewer than twice the rows)'
BAD_MATCH = 'Match Walls must be on or off (True / False, 1 / 0)'
PATCH_KEYS = ('rows', 'cols', 'bulge', 'flip', 'match')
SMOOTH_ITERS = 10                                                   # Jacobi passes over the inner edges of a 3-sided patch
_RUNS = weakref.WeakKeyDictionary()                                 # fork.14: Patch -> [tuple of anchor ids per side]


def _cycle(c):
    """fork.16: n, the number of distinct anchors of a closed curve (its first anchor repeated at the end: anchors[n] is
    anchors[0]), else None"""
    A = c.anchors
    return len(A) - 1 if c.closed and len(A) >= 4 and A[0] is A[len(A) - 1] else None


def _runIds(c, i0, i1):
    """fork.14: tuple of anchor ids along curve c from index i0 to i1 inclusive. fork.16: on a closed curve the indices
    may run past the seam (below 0 or above n, _cycle): index k is anchor k mod n"""
    n = _cycle(c)
    if n is not None and (min(i0, i1) < 0 or max(i0, i1) > n):
        step = 1 if i1 >= i0 else -1
        return tuple(c.anchors[k % n].id for k in range(i0, i1 + step, step))
    if i0 <= i1:
        return tuple(a.id for a in c.anchors[i0:i1 + 1])
    return tuple(a.id for a in c.anchors[i1:i0 + 1][::-1])


def loopInfo(P, curves):
    """fork.16: boundary anchors and curve-junction anchors of the closed loop through `curves` (filtered and found
    exactly as makePatch does). Returns ((loop_ids, junction_ids), None) — tuples of anchor ids in loop order,
    junction_ids being the anchors where the loop changes curve — or (None, message)."""
    cs = [c for c in curves if c is not None and c.type == 'curve' and len(c.anchors) >= 2]
    if len(cs) < 2:
        return None, FEW_CURVES
    loop = findLoop(P, cs)
    if loop is None:
        return None, NO_LOOP
    Pth, V = loop
    n = len(Pth)
    loop_ids = tuple(a.id for a in Pth)
    junction_ids = tuple(Pth[i].id for i in range(n) if V[i] is not V[(i + n - 1) % n])
    return (loop_ids, junction_ids), None


def _patchLoopData(P, pt):
    """fork.16: (loop_ids, via_cids, junction_ids) rebuilt from an existing patch's sides (each side's anchor run
    concatenated via _run / _runIds without repeating the shared corner, and the side's curve id for each step along
    it; a junction is a corner where the sides before and after lie on different curves). None when any side is broken
    or the sides do not form a simple closed loop."""
    if pt is None or len(pt.sides) < 2:
        return None
    n = len(pt.sides)
    loop_ids = []
    via_cids = []
    junction_ids = []
    for i, sd in enumerate(pt.sides):
        r = _run(P, sd)
        if r is None or sd['a1'] != pt.sides[(i + 1) % n]['a0']:
            return None
        ids = _runIds(*r)
        loop_ids.extend(ids[:-1])
        via_cids.extend([sd['c']] * (len(ids) - 1))
        if sd['c'] != pt.sides[(i - 1) % n]['c']:
            junction_ids.append(sd['a0'])
    if len(set(loop_ids)) != len(loop_ids):
        return None
    return tuple(loop_ids), tuple(via_cids), tuple(junction_ids)


def patchLoop(P, pt):
    """fork.16: (loop_ids, junction_ids) rebuilt from an existing patch's sides (each side's anchor run concatenated
    without repeating the shared corners; a junction is a corner where the sides before and after have different curve
    ids). None when a side is broken."""
    data = _patchLoopData(P, pt)
    return None if data is None else (data[0], data[2])


def toggleCornerIds(loop_ids, junction_ids, corners, anchor_id, need=True):
    """fork.16: pure corner-set toggle on a loop's anchor ids. Rejects anchors not on `loop_ids` (NOT_ON_LOOP) and
    removing a curve junction in `junction_ids` (JUNCTION_CORNER). Returns (new_corners_tuple, None) in loop order, or
    (None, message): with need=True the result must have 3 or 4 corners (CORNER_COUNT); with need=False (used while a
    2-curve loop has no patch yet) any count up to 4 is allowed and > 4 gives CORNER_COUNT."""
    loop = tuple(loop_ids)
    if anchor_id not in loop:
        return None, NOT_ON_LOOP
    jset = set(junction_ids)
    cset = set(corners)
    if anchor_id in cset:
        if anchor_id in jset:
            return None, JUNCTION_CORNER
        cset.remove(anchor_id)
    else:
        cset.add(anchor_id)
    out = tuple(aid for aid in loop if aid in cset)
    if need:
        if len(out) not in (3, 4):
            return None, CORNER_COUNT
    elif len(out) > 4:
        return None, CORNER_COUNT
    return out, None


def _followsLoop(P, sides, loop_ids, bind=False):
    """Check each side against the loop. Bind new sides to the selected arc even if it is longer."""
    L = list(loop_ids); n = len(L)
    at = {aid: i for i, aid in enumerate(L)}
    for sd in sides:
        r = _run(P, sd)
        if r is None or sd['a0'] not in at or sd['a1'] not in at:
            return False
        i = at[sd['a0']]; want = [L[i]]
        while L[i] != sd['a1']:
            i = (i + 1) % n; want.append(L[i])
        if bind and _cycle(r[0]) is not None:
            c = r[0]
            for i0, i1 in _cands(c, sd['a0'], sd['a1']):
                if list(_runIds(c, i0, i1)) == want:
                    sd['dir'] = 1 if i1 > i0 else -1
                    break
            else:
                return False
        elif list(_runIds(*r)) != want:
            return False
    return True


def _recordRuns(P, pt):
    """fork.14: record the current anchor-id run of each side of a valid patch pt in _RUNS"""
    runs = []
    for sd in pt.sides:
        r = _run(P, sd)
        if r is None:
            return
        if _cycle(r[0]) is not None:
            sd['dir'] = 1 if r[2] > r[1] else -1
        else:
            sd.pop('dir', None)
        runs.append(_runIds(*r))
    _RUNS[pt] = runs


def countsError(nsides, rows, cols):
    """None when rows x cols suit a patch of `nsides` sides, else the message. 3 sides: the inner edge counts e_i solve
    n_i = e_{i-1} + e_{i+1} with n = [rows, rows, cols], so e = [cols/2, cols/2, rows - cols/2]: all >= 1 iff cols is
    even and 2 <= cols < 2 * rows."""
    for v in (rows, cols):
        if isinstance(v, bool) or not isinstance(v, int) or not 1 <= v <= MAX_COUNT:
            return BAD_COUNT
    if nsides == 3 and (cols % 2 or cols < 2 or cols >= 2 * rows):
        return BAD_TRI
    return None


def sidesOf(P, loop, corners=None):
    """the sides of a closed loop (Pth, V) of walls.findLoop: every run between consecutive corners is a side,
    {'c', 'a0', 'a1'} in loop order (side[i].a1 is side[i + 1].a0). With corners=None (default), corners are the curve
    junctions (BAD_SIDES unless 3 or 4). With `corners` (fork.16, iterable of anchor ids), every id must lie on the
    loop (NOT_ON_LOOP), every junction must stay a corner (JUNCTION_CORNER), and there must be 3 or 4 corners
    (CORNER_COUNT); extra corners split a curve's run into multiple sides."""
    Pth, V = loop
    n = len(Pth)
    junc = [i for i in range(n) if V[i] is not V[(i + n - 1) % n]]
    if corners is None:
        idx = junc
        if len(idx) not in (3, 4):
            return None, BAD_SIDES.format(n=len(idx))
    else:                                                           # fork.16
        cset = set(corners)
        lids = {a.id for a in Pth}
        if not cset.issubset(lids):
            return None, NOT_ON_LOOP
        if any(Pth[i].id not in cset for i in junc):
            return None, JUNCTION_CORNER
        idx = [i for i in range(n) if Pth[i].id in cset]
        if len(idx) not in (3, 4):
            return None, CORNER_COUNT
    sides = []
    for j, u in enumerate(idx):
        w = idx[(j + 1) % len(idx)]
        sides.append({'c': V[u].id, 'a0': Pth[u].id, 'a1': Pth[w].id})
    return sides, None


def _cands(c, a0, a1):
    """fork.16: the ways (i0, i1) along curve c from anchor id a0 to a1, the preferred first. An open curve has one (the
    first index of each). A closed curve (_cycle: anchors[n] is anchors[0]) has two: forward and backward round the
    ring, either of them across the seam (then an index runs below 0 or above n; _runIds and _runPoints read it mod n);
    the one through fewer anchors comes first (a tie: the forward one). [] when an anchor is missing or a0 is a1."""
    n = _cycle(c)
    if n is None:
        i0 = next((i for i, a in enumerate(c.anchors) if a.id == a0), -1)
        i1 = next((i for i, a in enumerate(c.anchors) if a.id == a1), -1)
        return [] if i0 < 0 or i1 < 0 or i0 == i1 else [(i0, i1)]
    p0 = next((i for i in range(n) if c.anchors[i].id == a0), -1)
    p1 = next((i for i in range(n) if c.anchors[i].id == a1), -1)
    if p0 < 0 or p1 < 0 or p0 == p1:
        return []
    fw = (p0, p1 if p1 > p0 else p1 + n)
    bw = (p0, p1 if p1 < p0 else p1 - n)
    if p0 == 0 and p1 > p0:
        bw = (n, p1)                                                # (the seam anchor as the end index: no wrap needed)
    if p1 == 0 and p0 > p1:
        fw = (p0, n)
    return sorted([fw, bw], key=lambda r: abs(r[1] - r[0]))        # (stable: the forward one on a tie)


def _run(P, sd):
    """(curve, i0, i1): the anchor indices of side sd on its curve, or None when the curve or an anchor is gone.
    On a closed curve follow the stored direction. Legacy files start with the shorter arc."""
    c = P.items.get(sd['c'])
    if c is None or c.type != 'curve':
        return None
    cs = _cands(c, sd['a0'], sd['a1'])
    if not cs:
        return None
    if len(cs) == 2 and 'dir' in sd:
        return next(((c, i, j) for i, j in cs if (j - i) * sd['dir'] > 0), None)
    return (c, *cs[0])


def _runPoints(P, sd):
    """the curve's evaluated samples (rebuildCurve / sampleCurve, as surfaces and rows read a curve) along side sd, from
    a0 to a1, both ends exactly the corner anchors' positions; None when the side is broken"""
    r = _run(P, sd)
    if r is None:
        return None
    c, i0, i1 = r
    if c.dirty or len(c.samples) < 2:
        rebuildCurve(P, c)
    lo, hi = min(i0, i1), max(i0, i1)
    last = c.samples[len(c.samples) - 1]                           # (sampleCurve's closing sample: the end anchor again)
    n = _cycle(c)
    if n is not None and (lo < 0 or hi > n):                        # fork.16: across a closed curve's seam, segment k is k mod n
        by = {}
        for s in c.samples:
            if s is not last:
                by.setdefault(s.seg, []).append(s.p)
        pts = [p for k in range(lo, hi) for p in by.get(k % n, ())]
        pts = [c.anchors[lo % n].pos.clone(), *(p.clone() for p in pts[1:]), c.anchors[hi % n].pos.clone()]
    else:
        pts = [s.p for s in c.samples if lo <= s.seg < hi and s is not last]
        pts = [c.anchors[lo].pos.clone(), *(p.clone() for p in pts[1:]), c.anchors[hi].pos.clone()]
    if i0 > i1:
        pts.reverse()
    return pts


def sideLength(P, sd):
    pts = _runPoints(P, sd)
    return polyLen(pts) if pts else 0.0


def sidePoints(P, sd, n):
    """n + 1 points along side sd by arc length on the curve's samples (resample), the ends exactly the corner anchors'
    positions; None when the side is broken"""
    pts = _runPoints(P, sd)
    if pts is None:
        return None
    out = resample(pts, n + 1)
    out[0] = pts[0].clone(); out[n] = pts[len(pts) - 1].clone()
    return out


def _finite(x):
    # Blender mesh coordinates are single precision. This also rejects NaN and huge ints.
    return type(x) in (float, int) and -3.4e38 < x < 3.4e38


def _point(p):
    return isinstance(p, Vec3) and _finite(p.x) and _finite(p.y) and _finite(p.z)


def _validBorder(pts):
    if not isinstance(pts, (tuple, list)) or not 2 <= len(pts) <= MAX_COUNT + 1:
        return False
    return (all(_point(p) for p in pts)
            and len({(p.x, p.y, p.z) for p in pts}) == len(pts)
            and all(a.distanceToSquared(b) > 0 for a, b in zip(pts, pts[1:])))


def wallBorderPoints(P, walls, cid, T, grid=None, cache=None):
    """fork.18: the column on cid of each neighbouring wall's actual grid. Live can append the twin's vertices
    to the grid: the first R rows are the original wall. Convert can share one grid per wall across all patches."""
    from .surfaces import surfaceData
    border = []
    for sf in walls:
        if sf.type != 'surface' or getattr(sf, 'twin', False) or cid not in (sf.a, sf.b):
            continue
        TA = T.get(sf.a)
        if TA is None:
            continue
        R = len(TA.rows)
        Mw = js_max(1, to_int32(nullish(sf.p.get('segs'), 0))) + 1
        if cache is not None and sf.id in cache:
            d = cache[sf.id]
        else:
            d = grid(sf) if grid else surfaceData(P, sf, T)
            if cache is not None:
                cache[sf.id] = d
        if d is not None and len(getattr(d, 'pos', ()) or ()) >= R * Mw:
            j = 0 if cid == sf.a else Mw - 1
            column = [d.pos[k * Mw + j] for k in range(R)]
            if all(_point(p) for p in column):
                border.extend(p.clone() for p in column)
    return border


def _arcLengths(pts):
    lengths = [0.0]
    for a, b in zip(pts, pts[1:]):
        lengths.append(lengths[-1] + a.distanceTo(b))
    return lengths


def borderRun(P, sd, path, positions, is_open):
    """Select the same ordered wall run in Live and Convert. Each path entry
    pairs a source row with its index in the displayed or converted mesh."""
    run = _runPoints(P, sd)
    if not run or len(path) < 2 or not all(_point(p) for p in run) or not all(_point(p) for p, _ in path):
        return None
    c, i, j = _run(P, sd)
    if _cycle(c) is not None:
        # Resolve the wrap direction with the same anchor run as patchData.
        if path[0][1] != path[-1][1]:
            return None
        # Row tables may orient either wall column in reverse.
        source = [p for p, v in path]
        backwards = nearestF(source, c.anchors[1].pos) > nearestF(source, c.anchors[-2].pos)
        if (i > j) != backwards:
            path = path[::-1]
        path = path + path[1:]
        first = nearestF([p for p, v in path], run[0])
        last = nearestF([p for p, v in path], run[-1])
        if last <= first:
            last += (len(path) - 1) // 2
    else:
        a, b = c.anchors[0].pos, c.anchors[-1].pos
        start, end = path[0][0], path[-1][0]
        backwards = start.distanceTo(a) + end.distanceTo(b) > start.distanceTo(b) + end.distanceTo(a)
        if (i > j) != backwards:
            path = path[::-1]
        first, last = 0, len(path) - 1
        if {i, j} != {0, len(c.anchors) - 1}:
            source = [p for p, v in path]
            first, last = nearestF(source, run[0]), nearestF(source, run[-1])
    if abs(first - round(first)) < 1e-9:
        first = round(first)
    if abs(last - round(last)) < 1e-9:
        last = round(last)
    if last <= first:
        return None
    ids = []
    for _, v in path[math.floor(first):math.ceil(last) + 1]:
        if v is None or not _point(positions[v]):
            return None
        if not ids or ids[-1] != v:
            ids.append(v)
    if len(ids) < 2 or len(set(ids)) != len(ids) or any(not is_open(a, b) for a, b in zip(ids, ids[1:])):
        return None
    pts = [positions[v] for v in ids]
    # An intermediate corner can land inside a wall edge. Split that edge
    # only if the patch actually accepts this side.
    for idx, f in ((0, first), (-1, last)):
        if f % 1:
            a, b = path[int(f)][1], path[int(f) + 1][1]
            pts[idx] = positions[a].clone().lerp(positions[b], f % 1)
    return ids, pts


def matchSide(P, sd, border, *, ordered=False, source=None, is_open=None):
    """Read an ordered wall column, or project an unordered point cloud for legacy callers."""
    if not border or not all(_point(p) for p in border):
        return None
    if ordered:
        if source is None:
            source = border
        if len(source) != len(border):
            return None
        path = []
        for i, p in enumerate(source):
            v = path[-1][1] if i and border[i].distanceToSquared(border[i - 1]) == 0 else i
            path.append((p, v))
        run = _run(P, sd)
        if run and _cycle(run[0]) is not None and border[0].distanceToSquared(border[-1]) <= (1e-6 * max(1, P.S.scale or 1)) ** 2:
            path[-1] = (source[-1], 0)
        result = borderRun(P, sd, path, border, is_open or (lambda a, b: True))
        return result[1] if result and _validBorder(result[1]) else None
    run = _runPoints(P, sd)
    if not run or not all(_point(p) for p in run):
        return None
    arc = _arcLengths(run); L = arc[-1]
    step = defaultStep(P)
    if not _finite(step) or step <= 0 or not _finite(L) or L <= 0:
        return None
    eps = 1e-4 * step
    candidates = []; at0 = at1 = False
    for q in border:
        f = nearestF(run, q)
        if q.distanceTo(atF(run, f)) > MATCH_TOL * step:
            continue
        i = min(int(f), len(run) - 2)
        s = arc[i] + (f - i) * (arc[i + 1] - arc[i])
        corner0 = q.distanceTo(run[0]) <= eps; corner1 = q.distanceTo(run[-1]) <= eps
        at0 |= corner0; at1 |= corner1
        if not corner0 and not corner1 and eps < s < L - eps:
            candidates.append((s, q))
    inner = []
    for s, q in sorted(candidates, key=lambda entry: entry[0]):
        if inner and q.distanceTo(inner[-1][1]) < eps:
            continue
        inner.append((s, q))
    inner = [(s, q) for s, q in inner if CORNER_GAP * step <= s <= L - CORNER_GAP * step]
    if inner:
        gaps = [b[0] - a[0] for a, b in zip(inner, inner[1:])]
        reach = COVER * max([step, *gaps])
        if not ((at0 or inner[0][0] <= reach) and (at1 or L - inner[-1][0] <= reach)):
            return None
    elif not (at0 and at1):
        return None
    pts = [run[0].clone(), *(q.clone() for s, q in inner), run[-1].clone()]
    return pts if _validBorder(pts) else None


def sideMatches(P, pt, walls, T, grid=None, cache=None, *, seam=None, source_rows=False):
    """Only open runs match. Two walls on the same edge, a twin or a welded mirror already close it."""
    from .surfaces import hasTwin
    matches = {}
    if not pt.match or T is None:
        return matches

    def edge(a, b):
        return tuple(sorted((tuple(round(x, 10) for x in p.toArray()) for p in (a, b))))

    for i, sd in enumerate(pt.sides):
        cid = sd['c']
        adjacent = [sf for sf in walls if cid in (sf.a, sf.b) and not getattr(sf, 'twin', False)]
        # Live wall columns on a shared row table already have one face on
        # each side, even if a bulge introduces roundoff in their coordinates.
        if source_rows and len(adjacent) > 1:
            continue
        columns = []
        uses = {}
        for sf in adjacent:
            border = wallBorderPoints(P, (sf,), cid, T, grid, cache)
            if not border:
                continue
            if not hasTwin(sf):
                columns.append(border)
            if len(adjacent) > 1:
                for a, b in zip(border, border[1:]):
                    k = edge(a, b)
                    uses[k] = uses.get(k, 0) + 1
        for border in columns:
            def is_open(a, b):
                p, q = border[a], border[b]
                if seam and seam(p) and seam(q):
                    return False
                return not uses or uses.get(edge(p, q), 0) == 1

            source = T[cid].rows if source_rows and cid in T else None
            pts = matchSide(P, sd, border, ordered=True, source=source, is_open=is_open)
            if pts is not None:
                matches[i] = pts
                break

    # A row on a curved wall can miss an intermediate anchor slightly.
    # When its neighbour reaches the same anchor, use that existing vertex
    # on both sides. Do not average the corner away from both walls.
    for i, pts in matches.items():
        j = (i + 1) % len(pt.sides)
        if j not in matches or pt.sides[i]['a1'] != pt.sides[j]['a0']:
            continue
        other = matches[j]
        c, _, k = _run(P, pt.sides[i])
        anchor = c.anchors[k % (_cycle(c) or len(c.anchors))].pos
        corner = min((pts[-1], other[0]), key=anchor.distanceToSquared)
        if corner.distanceTo(anchor) < 1e-6 * max(1, P.S.scale or 1):
            pts[-1] = other[0] = corner
    return matches


def _densify(pts, n):
    """fork.18: split the longest remaining straight edge; every original wall vertex stays in place."""
    pts = [p.clone() for p in pts]
    while len(pts) - 1 < n:
        i = max(range(len(pts) - 1), key=lambda k: pts[k].distanceToSquared(pts[k + 1]))
        pts.insert(i + 1, pts[i].clone().lerp(pts[i + 1], 0.5))
    return pts


def _resampleAt(pts, fracs):
    """fork.18: interpolate at increasing fractions of the run's arc length, preserving both corners exactly."""
    arc = _arcLengths(pts); i = 0
    out = [pts[0].clone()]
    for f in fracs[1:-1]:
        s = f * arc[-1]
        while i < len(pts) - 2 and arc[i + 1] < s:
            i += 1
        span = arc[i + 1] - arc[i]
        out.append(pts[i].clone().lerp(pts[i + 1], (s - arc[i]) / span if span else 0.0))
    return [*out, pts[-1].clone()]


def resolveCounts(pt, side_points):
    """fork.18: effective counts, accepted side points, fixed dimensions and messages. Try the triangular matches
    together first, then each dimension on its own (rows first); only subdivide edges for the winning counts."""
    ns = len(pt.sides)
    stored = (pt.rows, pt.cols, {}, frozenset(), ())
    if not pt.match or not side_points or ns not in (3, 4) or countsError(ns, pt.rows, pt.cols):
        return stored
    if not isinstance(side_points, dict):
        return stored
    side_points = {i: side_points[i] for i in range(ns) if i in side_points and _validBorder(side_points[i])}
    dims = {'cols': (0, 2), 'rows': (1, 3)} if ns == 4 else {'rows': (0, 1), 'cols': (2,)}
    candidates = (('rows', 'cols'),) if ns == 4 else (('rows', 'cols'), ('rows',), ('cols',), ())
    for candidate in candidates:
        counts = {'rows': pt.rows, 'cols': pt.cols}
        fixed = set()
        used = {}
        for dim, pair in dims.items():
            ms = [i for i in pair if i in side_points]
            if dim in candidate and ms:
                fixed.add(dim)
                counts[dim] = max(len(side_points[i]) - 1 for i in ms)
                used.update((i, side_points[i]) for i in ms)
        rows, cols = counts['rows'], counts['cols']
        if countsError(ns, rows, cols):
            continue
        notes = []
        for dim, pair in dims.items():
            for i in pair:
                if i in used and len(used[i]) - 1 < counts[dim]:
                    a, b = pair
                    notes.append(MATCH_UNEVEN.format(a=a, b=b, na=len(side_points[a]) - 1, nb=len(side_points[b]) - 1,
                                                     s=i, k=counts[dim] - (len(used[i]) - 1)))
                    used[i] = _densify(used[i], counts[dim])
        if ns == 3:
            notes.extend(MATCH_TRI.format(i=i) for i in sorted(side_points.keys() - used.keys()))
        return rows, cols, used, frozenset(fixed), tuple(notes)
    return stored


def patchCounts(P, pt, side_points=None):
    """fork.18: sheet and modal header information without building a patch mesh."""
    rows, cols, used, fixed, notes = resolveCounts(pt, side_points)
    return rows, cols, fixed, notes


def defaultCounts(P, sides, rows=None, cols=None):
    """fork.16: default (rows, cols) for `sides` (3 or 4 sides) from their arc lengths over the project loop step
    (hairmesh_io.defaultStep), preserving any given rows or cols. 4 sides: cols from side 0, rows from side 1.
    3 sides: cols from side 2 (even, >= 2, and <= 2 * rows - 2 when rows >= 2 is given); rows from the mean of sides 0
    and 1, raised above cols // 2."""
    L = [sideLength(P, sd) for sd in sides]
    step = defaultStep(P)
    tri = len(sides) == 3

    def estimate(length):
        if not _finite(step) or step <= 0 or not _finite(length):
            return 1
        return max(1, js_round(min(MAX_COUNT, length / step)))

    if cols is None:
        cols = estimate(L[2] if tri else L[0])
        if tri:
            cols = max(2, cols + cols % 2)
            if isinstance(rows, int) and not isinstance(rows, bool) and rows >= 2:
                cols = max(2, min(cols, 2 * rows - 2))              # (a given rows: the columns fit it; rows 1 -> BAD_TRI below)
    if rows is None:
        rows = estimate((L[0] + L[1]) / 2 if tri else L[1])
        if tri and isinstance(cols, int):
            rows = max(rows, cols // 2 + 1)                         # (the rule: cols < 2 * rows)
    return rows, cols


def makePatch(P, curves, rows=None, cols=None, corners=None):
    """A Patch over the loop through `curves` (welded at the corners). Side 0 is the first side whose curve is the first
    selected curve: the selection order picks only that curve (where a 4-sided patch's columns run). Which way the sides
    go — and so a 3-sided patch's apex, the end of side 0 — is the direction of the loop findLoop finds, which starts
    from the first curve's first anchor: in practice the first curve's anchor order (its run's last anchor is the apex),
    not the order of the clicks. Optional `corners` (fork.16, iterable of anchor ids on the loop, containing every curve
    junction) chooses the 3 or 4 corners explicitly. Defaults: defaultCounts(P, sides, rows, cols). Returns (patch, None)
    or (None, message)."""
    cs = [c for c in curves if c is not None and c.type == 'curve' and len(c.anchors) >= 2]
    if len(cs) < 2:
        return None, FEW_CURVES
    loop = findLoop(P, cs)
    if loop is None:
        return None, NO_LOOP
    sides, msg = sidesOf(P, loop, corners=corners)                  # fork.16
    if msg:
        return None, msg
    k = next((i for i, sd in enumerate(sides) if sd['c'] == cs[0].id), 0)
    sides = sides[k:] + sides[:k]
    if not _followsLoop(P, sides, [a.id for a in loop[0]], bind=True):        # fork.16: a closed curve's run the loop's way
        return None, SEAM_RUN
    rows, cols = defaultCounts(P, sides, rows, cols)                # fork.16
    msg = countsError(len(sides), rows, cols)
    if msg:
        return None, msg
    pt = addItem(P, 'patch', cs[0].parent, {'sides': sides, 'rows': rows, 'cols': cols, 'bulge': 0.0, 'flip': False, 'dirty': True})
    if P.head is None:                                              # fork.23: without a head the frame is refitted on load
        pt.orient = [P.S.center.x, P.S.center.y, P.S.center.z]
    _recordRuns(P, pt)
    P.rev += 1
    return pt, None


def toggleCorner(P, pt, anchor_id):
    """fork.16: toggle `anchor_id` as a corner of an existing patch `pt` (adding a middle anchor or removing a
    non-junction corner). Rebuilds `pt.sides` along the patch's loop, rotating side 0 to start at the old side 0's `a0`
    when still a corner (else at the first corner after it in loop order), re-defaults both rows and cols via
    defaultCounts, marks `pt.dirty`, records runs, and bumps `P.rev`. Returns (True, None) on success, or
    (False, message) with nothing changed."""
    data = _patchLoopData(P, pt)
    if data is None:
        return False, NO_LOOP
    loop_ids, via_cids, junction_ids = data
    old_corners = tuple(sd['a0'] for sd in pt.sides)
    new_corners, msg = toggleCornerIds(loop_ids, junction_ids, old_corners, anchor_id, need=True)
    if msg:
        return False, msg
    idx_of = {aid: i for i, aid in enumerate(loop_ids)}
    cidx = [idx_of[aid] for aid in new_corners]
    new_sides = []
    for j, u in enumerate(cidx):
        w = cidx[(j + 1) % len(cidx)]
        new_sides.append({'c': via_cids[u], 'a0': loop_ids[u], 'a1': loop_ids[w]})
    old_i = idx_of[pt.sides[0]['a0']]
    k = next((j for j, u in enumerate(cidx) if u >= old_i), 0)
    new_sides = new_sides[k:] + new_sides[:k]
    if not _followsLoop(P, new_sides, loop_ids, bind=True):
        return False, SEAM_RUN
    rows, cols = defaultCounts(P, new_sides)
    msg = countsError(len(new_sides), rows, cols)
    if msg:
        return False, msg
    pt.sides = new_sides
    pt.rows = rows
    pt.cols = cols
    pt.dirty = True
    _recordRuns(P, pt)
    P.rev += 1
    return True, None


def setPatchProp(P, pt, key, value):
    """A control of the patch: rows / cols (whole numbers >= 1; 3 sides: countsError's rule), bulge, flip or match.
    Returns None when set (the patch dirty), else the message and nothing changes."""
    if key not in PATCH_KEYS:
        return BAD_KEY.format(key=key)
    if key in ('rows', 'cols'):
        if isinstance(value, float) and value.is_integer():
            value = int(value)
        rows = value if key == 'rows' else pt.rows
        cols = value if key == 'cols' else pt.cols
        msg = countsError(len(pt.sides), rows, cols)
        if msg:
            return msg
    elif key == 'bulge':
        if not _finite(value) or not BULGE_MIN <= value <= BULGE_MAX:
            return BAD_BULGE
        value = float(value)
    else:
        if not (isinstance(value, bool) or (isinstance(value, int) and value in (0, 1))):
            return BAD_MATCH if key == 'match' else BAD_FLIP
        value = bool(value)
    setattr(pt, key, value); pt.dirty = True
    P.rev += 1
    return None


def coons(B, R, T, L):
    """bilinearly blended Coons patch from four point rows: B bottom and T top (u = 0..m, left to right), L left and R
    right (v = 0..p, bottom to top); the corners shared (B[0] = L[0], B[m] = R[0], T[0] = L[p], T[m] = R[p]). Returns
    grid[r][s], r = 0..p, s = 0..m (index parameters: the rows come evenly spaced by arc length)"""
    m = len(B) - 1; p = len(L) - 1
    P00 = B[0]; P10 = B[m]; P01 = T[0]; P11 = T[m]
    g = []
    for r in range(p + 1):
        v = r / p; row = []
        for s in range(m + 1):
            u = s / m
            q = B[s].clone().multiplyScalar(1 - v).addScaledVector(T[s], v).addScaledVector(L[r], 1 - u).addScaledVector(R[r], u)
            q.addScaledVector(P00, -(1 - u) * (1 - v)).addScaledVector(P10, -u * (1 - v)).addScaledVector(P01, -(1 - u) * v).addScaledVector(P11, -u * v)
            row.append(q)
        g.append(row)
    return g


def _unfold(pos, faces, boundary, normal):
    """Keep the boundary fixed. Each quad must admit a diagonal with both triangles
    facing the boundary normal. Project violated signed-area constraints onto the
    movable vertices, then recheck their neighbours. Never emit a remaining fold."""
    area = normal.length()
    if not area or not math.isfinite(area):
        return False
    axis = normal.clone().divideScalar(area)
    target = area / len(faces) * 0.005

    def signed(a, b, c):
        return pos[b].clone().sub(pos[a]).cross(pos[c].clone().sub(pos[a])).dot(axis)

    # The ordinary Coons grid exits on the first pass without any modification.
    for _ in range(24):
        changed = False
        for f in faces:
            a, b, c, d = f
            ac = min(signed(a, b, c), signed(c, d, a))
            if ac > 0:
                continue
            bd = min(signed(b, c, d), signed(d, a, b))
            if bd > 0:
                continue
            if bd > ac:
                a, b, c, d = b, c, d, a
            for i, j, k in ((a, b, c), (c, d, a)):
                value = signed(i, j, k)
                if value > 0:
                    continue
                # Gradient at i of ((j - i) x (k - i)) . axis, cyclically.
                grad = [(u, pos[v].clone().sub(pos[w]).cross(axis))
                        for u, v, w in ((i, j, k), (j, k, i), (k, i, j)) if u not in boundary]
                norm2 = sum(g.lengthSq() for _, g in grad)
                if not norm2:
                    return False
                for u, g in grad:
                    pos[u].addScaledVector(g, (target - value) / norm2)
                changed = True
        if not changed:
            return True
    return False


def _quad(rows, cols, sp):
    """4 sides: (pos, faces, w, bmap) on the (rows + 1) x (cols + 1) grid, vertex r * (cols + 1) + s: a Coons patch of
    side 0 (bottom), side 1 (right), side 2 and side 3 reversed (top, left), point k of a side paired with point k of
    the opposite side reversed — the same fraction of their arc lengths (sidePoints spaces them by arc length)"""
    m = cols; p = rows
    if countsError(4, rows, cols) or len(sp) != 4 or any(len(side) != (p if i % 2 else m) + 1 for i, side in enumerate(sp)):
        return None
    B = sp[0]; R = sp[1]; T = sp[2][::-1]; L = sp[3][::-1]          # side 2 runs C2 -> C3 (right to left), side 3 C3 -> C0 (top to bottom)
    g = coons(B, R, T, L)
    for s in range(m + 1):
        g[0][s] = B[s].clone(); g[p][s] = T[s].clone()             # (the boundary exactly the side points)
    for r in range(p + 1):
        g[r][0] = L[r].clone(); g[r][m] = R[r].clone()
    W = m + 1
    pos = [g[r][s] for r in range(p + 1) for s in range(m + 1)]
    w = [16 * (s / m) * (1 - s / m) * (r / p) * (1 - r / p) for r in range(p + 1) for s in range(m + 1)]
    faces = [[r * W + s, r * W + s + 1, (r + 1) * W + s + 1, (r + 1) * W + s] for r in range(p) for s in range(m)]
    bmap = {}
    for k in range(m + 1):
        bmap[(0, k)] = k; bmap[(2, k)] = p * W + (m - k)
    for k in range(p + 1):
        bmap[(1, k)] = k * W + m; bmap[(3, k)] = (p - k) * W
    return pos, faces, w, bmap


def _tri(rows, cols, sp):
    """3 sides, all quads: inner point O, split point S_i on side i, an inner edge S_i -> O of e_i edges (first straight), and a
    block at every corner. With n = [rows, rows, cols] faces per side and e_i = sum(n) / 2 - n_i, side i is split
    a_i = e_{i-1} from its start, b_i = e_{i+1} to its end, so n_i = e_{i-1} + e_{i+1}. Block i sits at the corner
    where side i ends: bottom = side i from S_i to the corner (b_i edges), right = side i + 1 from the corner to S_{i+1}
    (a_{i+1} = e_i), left = inner edge i (S_i -> O, e_i), top = inner edge i + 1 reversed (O -> S_{i+1}, e_{i+1});
    each a Coons patch of its four edges. O: the split points weighted by 1 / e_i, lifted by the sides' rise from their
    chords (an affine point: in the plane on a flat patch). The inner edges and O are then smoothed along their local
    normals (the blocks rebuilt after every pass, SMOOTH_ITERS times). Returns (pos, faces, w, bmap) like _quad; w — the
    bulge weight, from the distance to the boundary."""
    n = [rows, rows, cols]
    if countsError(3, rows, cols) or len(sp) != 3 or any(len(sp[i]) != n[i] + 1 for i in range(3)):
        return None
    E = sum(n) // 2
    e = [E - n[i] for i in range(3)]
    a = [e[(i + 2) % 3] for i in range(3)]

    def bkey(i, k):
        i %= 3
        return ('b', (i + 1) % 3, 0) if k == n[i] else ('b', i, k)

    def ikey(j, t):
        j %= 3
        if t == 0:
            return bkey(j, a[j])
        return ('o',) if t == e[j] else ('i', j, t)

    def dims(i):
        return e[(i + 1) % 3], e[i]                                 # (m columns along side i, p rows up side i + 1)

    def key(i, r, s):
        m, p = dims(i)
        if r == 0:
            return bkey(i, a[i] + s)
        if s == m:
            return bkey(i + 1, r)
        if s == 0:
            return ikey(i, r)
        if r == p:
            return ikey(i + 1, m - s)
        return ('g', i, r, s)

    X = {}                                                          # key -> position
    for i in range(3):
        for k in range(n[i]):
            X[bkey(i, k)] = sp[i][k].clone()
    S = [X[bkey(i, a[i])] for i in range(3)]
    C = [X[('b', i, 0)] for i in range(3)]
    # O: the split points weighted by 1 / e_i (an inner edge of few edges is short: O sits near its split point), each
    # pushed by a third of how far its side runs from the chord there (a curved boundary lifts O as Coons lifts a
    # 4-sided patch's centre: 4/3 of the sides' rise on a dome); the smoothing below finishes it
    lam = [1 / e[i] for i in range(3)]; ls = sum(lam)
    O = V3()
    for i in range(3):
        ch = C[i].clone().lerp(C[(i + 1) % 3], a[i] / n[i])
        O.addScaledVector(S[i], lam[i] / ls * 4 / 3).addScaledVector(ch, -lam[i] / ls / 3)
    X[('o',)] = O
    for j in range(3):
        for t in range(1, e[j]):
            X[('i', j, t)] = S[j].clone().lerp(O, t / e[j])

    def fill():
        for i in range(3):
            m, p = dims(i)
            B = [X[key(i, 0, s)] for s in range(m + 1)]; T = [X[key(i, p, s)] for s in range(m + 1)]
            L = [X[key(i, r, 0)] for r in range(p + 1)]; R = [X[key(i, r, m)] for r in range(p + 1)]
            g = coons(B, R, T, L)
            for r in range(1, p):
                for s in range(1, m):
                    X[('g', i, r, s)] = g[r][s]
    faces_k = []
    for i in range(3):
        m, p = dims(i)
        for r in range(p):
            for s in range(m):
                faces_k.append([key(i, r, s), key(i, r, s + 1), key(i, r + 1, s + 1), key(i, r + 1, s)])
    fill()
    nb = {}                                                         # key -> its neighbours (a dict as an ordered set: the same sums every run)
    for f in faces_k:
        for q in range(4):
            x = f[q]; y = f[(q + 1) % 4]
            nb.setdefault(x, {})[y] = True; nb.setdefault(y, {})[x] = True
    inner = [k for k in X if k[0] == 'i']
    # the smoothing moves an inner-edge vertex only along the local normal (the cross product of the edge's direction
    # and the direction across it): the vertices keep their even spacing along the edge — the plain mean of the four
    # neighbours slides them along it on long thin blocks and folds faces (rows 20, cols 6) — and a flat patch stays as
    # it is, while on a curved one the inner edges rise with the blocks
    for _ in range(SMOOTH_ITERS):
        new = {}
        for k in inner:
            j, t = k[1], k[2]
            a0 = ikey(j, t - 1); a1 = ikey(j, t + 1)
            ac = [y for y in nb[k] if y != a0 and y != a1]
            c = V3()
            for y in nb[k]:
                c.add(X[y])
            c.divideScalar(len(nb[k])).sub(X[k])
            nrm = V3().crossVectors(X[a1].clone().sub(X[a0]), X[ac[1]].clone().sub(X[ac[0]])) if len(ac) == 2 else V3()
            if nrm.lengthSq() > 0:
                nrm.normalize()
                new[k] = X[k].clone().addScaledVector(nrm, c.dot(nrm))
        ko = ('o',); no = list(nb[ko])                              # O likewise, along the normal of its three neighbours' plane
        c = V3()
        for y in no:
            c.add(X[y])
        c.divideScalar(len(no)).sub(X[ko])
        nrm = V3().crossVectors(X[no[1]].clone().sub(X[no[0]]), X[no[2]].clone().sub(X[no[0]]))
        if nrm.lengthSq() > 0:
            nrm.normalize()
            new[ko] = X[ko].clone().addScaledVector(nrm, c.dot(nrm))
        X.update(new)
        fill()
    # vertex order: the boundary in loop order (side 0 from its start), O, the inner edges, the blocks' interiors
    order = [bkey(i, k) for i in range(3) for k in range(n[i])] + [('o',)] + inner + [k for k in X if k[0] == 'g']
    idx = {k: v for v, k in enumerate(order)}
    pos = [X[k] for k in order]
    # bulge weight: by the distance to the boundary (the boundary polyline through its vertices), 0 there and 1 at the
    # vertex farthest in, eased (g (2 - g)). The block parameters would give 0 -> 1 across a block one face wide (rows
    # 8, cols 14: O one face from side 2) and fold the faces there.
    nbound = sum(n)
    segs = []                                                       # the boundary's segments as (ux, uy, uz, dx, dy, dz, |d|^2): plain floats, every interior vertex reads them all
    for q in range(nbound):
        u = X[order[q]]; v = X[order[(q + 1) % nbound]]
        dx = v.x - u.x; dy = v.y - u.y; dz = v.z - u.z
        segs.append((u.x, u.y, u.z, dx, dy, dz, dx * dx + dy * dy + dz * dz))

    def dist(p):
        best = math.inf; px = p.x; py = p.y; pz = p.z
        for ux, uy, uz, dx, dy, dz, L2 in segs:
            wx = px - ux; wy = py - uy; wz = pz - uz
            t = 0.0 if L2 <= 0 else (wx * dx + wy * dy + wz * dz) / L2
            t = 0.0 if t < 0 else 1.0 if t > 1 else t
            ex = wx - t * dx; ey = wy - t * dy; ez = wz - t * dz
            d2 = ex * ex + ey * ey + ez * ez
            if d2 < best:
                best = d2
        return math.sqrt(best)
    D = [0.0 if v < nbound else dist(X[k]) for v, k in enumerate(order)]
    dm = max(D)
    w = [0.0 if dm <= 0 else (d / dm) * (2 - d / dm) for d in D]
    faces = [[idx[k] for k in f] for f in faces_k]
    bmap = {(i, k): idx[bkey(i, k)] for i in range(3) for k in range(n[i] + 1)}
    return pos, faces, w, bmap


def patchData(P, pt, side_points=None):
    """The patch's mesh: MeshData(pos, faces), all quads, with `bmap` set on it — (side index, k) -> the vertex at side
    point k (sidePoints(P, side, n)); a corner is both (i, n_i) and (i + 1, 0). Faces wound outward from orientRef
    (P.S.center, or the patch's stored orient: fork.23) as surfaceData decides "outward" (the patch's centre against
    that point), `flip` the other way. Bulge: every vertex
    along its normal (the mean of its faces' normals) by bulge * size * w, size = the mean side length, w = 16 u(1-u)
    v(1-v) on the 4-sided grid (u = s / cols, v = r / rows); 3 sides: g = the distance to the boundary over the largest,
    w = g (2 - g). Both 0 on the boundary, which stays exactly the side points. None when a side is broken or the counts
    do not suit the patch.

    fork.18: matched sides use the neighbouring wall's border points. A free opposite quad side mirrors their
    spacing. counts, fixed, notes and matched describe this grid; the patch keeps its stored rows and columns."""
    ns = len(pt.sides)
    rows, cols, used, fixed, notes = resolveCounts(pt, side_points)
    if ns not in (3, 4) or countsError(ns, rows, cols) or not _finite(pt.bulge) or not BULGE_MIN <= pt.bulge <= BULGE_MAX:
        return None
    if _patchLoopData(P, pt) is None:                               # fork.23: a pinched boundary (an older file) — no grid,
        return None                                                 # as Convert (validPatch) and Edit Patch (patchLoop) refuse it
    cnt = [cols, rows, cols, rows] if ns == 4 else [rows, rows, cols]
    sp = []; size = 0.0
    for i, sd in enumerate(pt.sides):
        pts = _runPoints(P, sd)
        if not pts or not all(_point(p) for p in pts):
            return None
        size += polyLen(pts)
        j = (i + 2) % 4
        if i in used:
            q = [p.clone() for p in used[i]]
        elif ns == 4 and j in used:
            arc = _arcLengths(used[j])
            fracs = [1 - s / arc[-1] for s in reversed(arc)] if arc[-1] else [k / cnt[i] for k in range(cnt[i] + 1)]
            q = _resampleAt(pts, fracs)
        else:
            q = resample(pts, cnt[i] + 1)
        if i not in used:
            q[0] = pts[0].clone(); q[-1] = pts[-1].clone()
        sp.append(q)
    size /= ns
    for i in range(ns):
        j = (i + 1) % ns
        if i in used and j not in used:
            sp[j][0] = sp[i][-1].clone()
        elif j in used and i not in used:
            sp[i][-1] = sp[j][0].clone()
        elif sp[i][-1].distanceTo(sp[j][0]) > 1e-9 * max(1.0, size):
            return None
    if not all(_validBorder(side) for side in sp):
        return None
    r = _quad(rows, cols, sp) if ns == 4 else _tri(rows, cols, sp)
    if r is None:
        return None
    pos, faces, w, bmap = r
    tot = V3()
    for f in faces:
        tot.add(faceNormal(pos, f))
    # Both patch layouts produce quads. Uneven wall spacing can fold any
    # of the three Coons blocks of a triangular patch, including near its hub.
    # Unmatched legacy triangles can wrap around a closed curve and have
    # no single projection plane. Preserve their original construction.
    boundary = set(bmap.values()) if ns == 4 or used else None
    if boundary is not None and not _unfold(pos, faces, boundary, tot):
        return None
    cen = V3()
    for p in pos:
        cen.add(p)
    cen.divideScalar(len(pos))
    if (tot.dot(cen.sub(orientRef(P, pt))) < 0) != bool(pt.flip):
        for f in faces:
            f.reverse()
        tot.negate()
    if pt.bulge:
        nr = [V3() for _ in pos]
        for f in faces:
            fn = faceNormal(pos, f)
            for v in f:
                nr[v].add(fn)
        k = pt.bulge * size
        pos = [p.clone().addScaledVector(nr[v].normalize(), k * w[v]) if w[v] else p for v, p in enumerate(pos)]
        if not all(_point(p) for p in pos):                        # fork.23: keep overflow out of _unfold too
            return None
        # Bulge can change projected orientation on a curved patch. Face
        # winding may have been reversed for outward orientation or Flip.
        if boundary is not None and not _unfold(pos, faces, boundary, tot):
            return None
    if not all(_point(p) for p in pos):
        return None
    data = M.MeshData(pos=pos, faces=faces)
    data.bmap = bmap
    data.counts = (rows, cols); data.fixed = fixed
    data.notes = notes; data.matched = tuple(sorted(used))
    _recordRuns(P, pt)
    return data


def orientRef(P, pt):
    """fork.23: the point a patch faces away from — its stored orient (a patch made or opened without a head, whose
    frame fit_to_hair refits on every load) or else the scene centre, as surfaceData's walls"""
    o = getattr(pt, 'orient', None)
    if o is not None and len(o) == 3 and all(type(x) in (float, int) and math.isfinite(x) for x in o):   # (as the file allows)
        return V3(*o)
    return P.S.center


def usesCurve(pt, cid):
    """fork.14: whether patch pt uses curve id cid on any side"""
    return any(sd.get('c') == cid for sd in pt.sides)


def patchCurveIds(P, pts=None):
    """fork.14: set of curve ids used by any patch's sides"""
    if pts is None:
        pts = P.patches()
    return {sd['c'] for pt in pts for sd in pt.sides if 'c' in sd}


def validPatch(P, pt):
    """fork.14: True when patch pt has 3 or 4 sides on live curves, distinct corners shared consecutively, valid counts
    and (fork.23) a simple loop round the sides, as patchLoop needs"""
    n = len(pt.sides)
    if n not in (3, 4) or countsError(n, pt.rows, pt.cols) is not None:
        return False
    for i, sd in enumerate(pt.sides):
        if _run(P, sd) is None:
            return False
        if sd['a1'] != pt.sides[(i + 1) % n]['a0']:
            return False
    # fork.23: the sides must run round a simple loop, as patchLoop needs (welding two of its middle anchors pinches it)
    return len({sd['a0'] for sd in pt.sides}) == n and _patchLoopData(P, pt) is not None


def remapSides(P, pt, amap=None, skip=()):
    """fork.14: remap corner anchor ids through `amap` (old -> new) and re-home any side whose curve is broken or in
    `skip` onto another curve holding the same anchor run (or, when no prior run is known, fewest anchor steps apart).
    Marks pt.dirty when anything changes. Returns True when the patch is valid afterwards and uses no curve in `skip`."""
    changed = False
    if amap:
        for sd in pt.sides:
            a0 = amap.get(sd['a0'], sd['a0']); a1 = amap.get(sd['a1'], sd['a1'])
            if a0 != sd['a0'] or a1 != sd['a1']:
                sd['a0'] = a0; sd['a1'] = a1; changed = True
    prev_runs = _RUNS.get(pt)
    if prev_runs is not None and len(prev_runs) != len(pt.sides):
        prev_runs = None
    skip_set = set(skip) if skip else ()
    for idx, sd in enumerate(pt.sides):
        cur = _run(P, sd)
        if sd['c'] not in skip_set and cur is not None:
            continue
        a0 = sd['a0']; a1 = sd['a1']
        if a0 == a1:
            continue
        want = None
        if cur is not None:
            want = _runIds(*cur)
        elif prev_runs is not None:
            want = tuple(amap.get(x, x) for x in prev_runs[idx]) if amap else prev_runs[idx]
        want_rev = want[::-1] if want is not None else None
        best = None; best_span = None
        for c in P.curves():
            if c.id in skip_set:
                continue
            ways = _cands(c, a0, a1)                                # fork.16: both ways round a closed curve
            if want is not None:
                ways = [r for r in ways if _runIds(c, *r) in (want, want_rev)]
            if not ways:
                continue
            i0, i1 = ways[0]
            span = abs(i1 - i0)
            if best_span is None or span < best_span:
                best = c; best_span = span; best_dir = 1 if i1 > i0 else -1
        if best is not None and best.id != sd['c']:
            sd['c'] = best.id; changed = True
            if _cycle(best) is not None:
                sd['dir'] = best_dir
            else:
                sd.pop('dir', None)
    if changed:
        pt.dirty = True
    if skip_set and any(sd.get('c') in skip_set for sd in pt.sides):
        return False
    if validPatch(P, pt):
        _recordRuns(P, pt)
        return True
    return False


def fixPatches(P, amap=None, skip=(), pts=None):
    """fork.14: remapSides on every patch; any patch no longer valid is deleted via edit.deleteItem. Returns the ids of
    deleted patches; idempotent and a fast no-op when P has no patches."""
    if pts is None:
        pts = P.patches()
    if not pts:
        return []
    gone = []
    for pt in pts:
        if pt.id not in P.items:
            continue
        if not remapSides(P, pt, amap=amap, skip=skip):
            deleteItem(P, pt.id)
            gone.append(pt.id)
    return gone


__all__ = ['findLoop', 'sidesOf', 'makePatch', 'setPatchProp', 'sidePoints', 'sideLength', 'patchData', 'countsError', 'coons',
           'usesCurve', 'patchCurveIds', 'validPatch', 'remapSides', 'fixPatches',
           'JUNCTION_CORNER', 'CORNER_COUNT', 'NOT_ON_LOOP', 'SEAM_RUN',                                        # fork.16
           'loopInfo', 'patchLoop', 'toggleCornerIds', 'defaultCounts', 'toggleCorner',             # fork.16
           'wallBorderPoints', 'matchSide', 'sideMatches', '_densify', '_resampleAt', 'resolveCounts', 'patchCounts',
           'MAX_COUNT', 'MATCH_TOL', 'CORNER_GAP', 'COVER', 'MATCH_FIXED', 'MATCH_UNEVEN', 'MATCH_TRI', 'BAD_MATCH']  # fork.18
