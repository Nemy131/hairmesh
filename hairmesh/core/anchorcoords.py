# SPDX-License-Identifier: GPL-3.0-or-later
"""Atomic anchor position edits in project coordinates."""
import math

from .curves import markAnchorsDirty


def valid_xyz(xyz):
    """Every component must fit a finite Blender float, including after a group move."""
    return len(xyz) == 3 and all(math.isfinite(v) and abs(v) <= 3.4028234663852886e38 for v in xyz)


def apply_positions(P, edits):
    """Stage (anchor, xyz) pairs before moving any point. Keep shared anchors and position objects intact."""
    pending = {}
    for a, xyz in edits:
        if a.att is not None or a.id in pending:
            continue
        if P.anchors.get(a.id) is not a or not valid_xyz(xyz) or not valid_xyz(a.pos.toArray()):
            return False
        if tuple(a.pos.toArray()) != tuple(xyz):
            pending[a.id] = (a, xyz)
    if not pending:
        return False
    for a, xyz in pending.values():
        a.pos.set(*xyz)
    markAnchorsDirty(P, [a for a, _ in pending.values()])
    P.rev += 1
    return True


def translate(P, anchors, delta):
    """The last anchor leads. An attached leader cannot take an absolute coordinate."""
    if not anchors or anchors[-1].att is not None or not valid_xyz(delta):
        return False
    dx, dy, dz = delta
    return apply_positions(P, ((a, (a.pos.x + dx, a.pos.y + dy, a.pos.z + dz)) for a in anchors))


def alignment_target(values, mode):
    """Selected coordinates in selection order, one value per anchor including attached points."""
    if mode == 'LAST':
        return values[-1]
    if mode == 'AVERAGE':
        return math.fsum(values) / len(values)
    if mode == 'MIN':
        return min(values)
    if mode == 'MAX':
        return max(values)
    raise ValueError('Unknown alignment mode')


def _guide_dependencies(P, guide):
    """Protect the guide, its attachment hosts and neighbours that supply a shared tangent."""
    from . import curves as CM

    protected = set()
    visited = set()
    stack = [guide]
    through = P.anchor_curves()
    while stack:
        c = stack.pop()
        if c in visited:
            continue
        visited.add(c)
        points = set(c.anchors)
        for i, a in enumerate(c.anchors):
            if c.closed or not a.smooth:
                continue
            prev = c.anchors[i - 1] if i else None
            nxt = c.anchors[i + 1] if i + 1 < len(c.anchors) else None
            handles = c.ovr.get(a.id)
            if handles and (not prev or handles.in_ is not None) and (not nxt or handles.out is not None):
                continue
            if a.pass_ and CM.passRule(P, c, i):
                points.update(P.anchors[aid] for aid in a.pass_)
                continue
            # Match junctionTangent (first interior host) and sharedTangent (common segment).
            end = prev is None or nxt is None
            for h in through.get(a.id, ()):
                if h is c or h.junc or (end and h.conn):
                    continue
                j = h.anchors.index(a)
                if 0 < j < len(h.anchors) - 1:
                    pair = h.anchors[j - 1], h.anchors[j + 1]
                    if end or prev in pair or nxt in pair:
                        points.update(pair)
                        if end:
                            break
        protected.update(points)
        for a in points:
            host = P.items.get(a.att.c) if a.att is not None else None
            if host and host.type == 'curve':
                stack.append(host)
    return protected


def alignment_curves(P, sel_items=(), sel_anchors=()):
    """Ordinary curves the viewport offers for the current selection, including Auto groups."""
    from . import groups as G

    items = tuple(sel_items)
    shown = G.shownCurves(P, items, sel_anchors)[0]
    return [c for c in G.visibleCurves(shown, items) if not c.junc and not c.conn]


def align_to_curve(P, anchors, guide_id, mode, sel_items=()):
    """Project in root-local space, or distribute free points in first-selection order by guide arc."""
    from . import curves as CM, edit
    from .geom import polyLen, resample
    from .vec3 import Vec3

    if mode not in ('PROJECT', 'EVEN') or type(guide_id) is not int:
        return False
    guide = P.items.get(guide_id)
    anchors = list(dict.fromkeys(anchors))
    if guide is None or guide not in alignment_curves(P, sel_items, [a.id for a in anchors]):
        return False
    if any(not valid_xyz(a.pos.toArray()) for a in guide.anchors):
        return False
    protected = _guide_dependencies(P, guide)
    protected.update(a for c in P.curves() if c.ring for a in c.anchors)
    targets = [a for a in anchors if a not in protected and a.att is None]
    if len(targets) < (2 if mode == 'EVEN' else 1):
        return False
    if any(P.anchors.get(a.id) is not a or not valid_xyz(a.pos.toArray()) for a in targets):
        return False
    CM.rebuild_dirty(P)
    path = [getattr(sample, 'p', None) for sample in (guide.samples or ())]
    if len(path) < 2 or any(not isinstance(p, Vec3) or not valid_xyz(p.toArray()) for p in path):
        return False
    # Ignore a few ulps of Bézier evaluation noise, including a degenerate curve far from zero.
    tolerances = [8 * math.ulp(max(map(abs, axis))) for axis in zip(*(p.toArray() for p in path))]

    def differs(a, b):
        return any(abs(u - v) > tol for u, v, tol in zip(a.toArray(), b.toArray(), tolerances))

    if not polyLen(path) or not any(differs(p, path[0]) for p in path):
        return False
    if mode == 'EVEN':
        points = resample(path, len(targets) + int(guide.closed))[:len(targets)]
        if not guide.closed:
            points[-1] = path[-1]
    else:
        points = [edit.nearestOnCurve3(guide, a.pos)['point'] for a in targets]
    edits = [(a, p.toArray()) for a, p in zip(targets, points) if differs(a.pos, p)]
    return apply_positions(P, edits)
