# SPDX-License-Identifier: GPL-3.0-or-later
"""Read-only checks on displayed Live faces and their source boundaries, in project space."""
from collections import defaultdict
from dataclasses import dataclass
from itertools import product
from math import floor, frexp, isfinite

from . import convert as CV, patches as PT
from .surfaces import hasTwin
from .js import to_int32
from .vec3 import Vec3


@dataclass(frozen=True)
class Issue:
    kind: str
    owners: tuple[int, ...]
    points: tuple[Vec3, ...]


@dataclass
class Report:
    issues: list[Issue]
    open_edges: int


_NEIGHBOURS = tuple(product((-1, 0, 1), repeat=3))


class _Index:
    """Use proximity across cell boundaries too. Only store distinct representatives."""
    def __init__(self, eps):
        self.eps = eps
        self.cells = defaultdict(list)
        self.points = []

    def vertex(self, p, insert=False):
        x, y, z = (floor(v / self.eps) for v in (p.x, p.y, p.z))
        for i, j, k in _NEIGHBOURS:
            for v in self.cells.get((x + i, y + j, z + k), ()):
                if self.points[v].distanceToSquared(p) <= self.eps ** 2:
                    return v
        if insert:
            v = len(self.points)
            self.cells[x, y, z].append(v)
            self.points.append(p)
            return v


def _distorted(points):
    # Extreme aspect ratio (>40), a corner under ~3 degrees, or a folded/concave quad.
    edges = [p.clone().sub(points[i - 1]) for i, p in enumerate(points)]
    lengths = [e.lengthSq() for e in edges]
    if min(lengths) * 1600 < max(lengths):
        return True
    normals = [edges[i - 1].clone().cross(e) for i, e in enumerate(edges)]
    return any(n.lengthSq() <= 0.0025 * lengths[i - 1] * lengths[i]
               or n.dot(normals[i - 2]) <= 0 for i, n in enumerate(normals))


def _mirror_axis(P, item):
    # Live does not add reflected copies of crowns, caps or fills.
    if item is None or item.type not in ('surface', 'patch', 'tube'):
        return None
    sym = CV.symOf(P, item)
    if not sym:
        return None
    axis = sym.get('axis') or 'x'
    if item.type == 'surface' and CV.wallOnPlane(P, item, axis):
        return None
    if item.type == 'patch' and item.sides and all(
            CV.curveOnPlane(P, P.items.get(sd['c']), axis) for sd in item.sides):
        return None
    return axis


def _edge(a, b):
    return (a, b) if a < b else (b, a)


def _end_rows(P, sf, grid, T):
    """Orient the grid's end rows by shared anchor IDs, even for reversed row tables."""
    if grid is None or hasTwin(sf):
        return
    ends = []
    for cid in (sf.a, sf.b):
        c = P.items.get(cid)
        if not c or c.closed or len(c.anchors) < 2 or cid not in T:
            return
        rows = T[cid].rows
        if len(rows) < 2 or (ends and len(rows) != len(T[sf.a].rows)):
            return
        a, b = c.anchors[0], c.anchors[-1]
        forward = rows[0].distanceTo(a.pos) + rows[-1].distanceTo(b.pos)
        reverse = rows[-1].distanceTo(a.pos) + rows[0].distanceTo(b.pos)
        if abs(forward - reverse) <= 1e-6 * max(1, P.S.scale or 1):
            return
        ends.append((a.id, b.id) if forward < reverse else (b.id, a.id))
    width = max(1, to_int32(sf.p.get('segs') or 0)) + 1
    for row, (a, b) in zip((0, len(rows) - 1), zip(*ends)):
        path = grid.pos[row * width:(row + 1) * width]
        if a != b and len(path) == width:
            yield (sf.parent, min(a, b), max(a, b)), path if a < b else path[::-1]


def _gaps(P, visible, grids, patches, T, index, issues):
    """Compare only runs with an intended neighbour. Return open edges claimed by gaps."""
    claimed = set()

    def compare(a, b, owners):
        if not a or not b:
            return
        if len(a) == len(b) and all(p.distanceToSquared(q) <= index.eps ** 2 for p, q in zip(a, b)):
            return
        # Mark the discrepant section even on a straight line with different subdivisions.
        for path in (a, b):
            ids = [index.vertex(p) for p in path]
            for u, v in zip(ids, ids[1:]):
                if u is not None and v is not None:
                    claimed.add(_edge(u, v))
        if len(a) != len(b):
            points = tuple(a if len(a) > len(b) else b)
        else:
            points = max(zip(a, b), key=lambda pair: pair[0].distanceToSquared(pair[1]))
        issues.append(Issue('GAP', owners, points))

    def shared(cache, key, iid, path):
        other, ref = cache.setdefault(key, (iid, path))
        if other != iid:
            compare(ref, path, (other, iid))

    columns = defaultdict(list)
    ends = {}
    sides = {}
    for iid in sorted(visible):
        sf = P.items.get(iid)
        if sf is None or sf.type != 'surface' or sf.twin:
            continue
        for key, path in _end_rows(P, sf, grids.get(sf.id), T):
            shared(ends, key, iid, path)
        for cid in (sf.a, sf.b):
            col = PT.wallBorderPoints(P, (sf,), cid, T, grid=lambda wall: grids.get(wall.id))
            if col:
                columns[sf.parent, cid].append((sf, col))
    for neighbours in columns.values():
        sf, ref = neighbours[0]
        for other, col in neighbours[1:]:
            # Both columns follow the shared curve's row table, not the face winding.
            compare(ref, col, (sf.id, other.id))

    for iid, data in patches.items():
        pt = P.items.get(iid)
        if iid not in visible or not getattr(data, 'bmap', None) or pt is None:
            continue
        axis = _mirror_axis(P, pt)
        weld = CV.seamWeldDist(P, CV.symOf(P, pt)) if axis else None
        for i, sd in enumerate(pt.sides):
            cid = sd['c']
            actual = []
            while (i, len(actual)) in data.bmap:
                p = data.pos[data.bmap[i, len(actual)]]
                if weld is not None and abs(getattr(p, axis) - getattr(P.S.center, axis)) < weld:
                    p = CV.onPlane(P, p, axis)
                actual.append(p)
            route = PT._run(P, sd)
            if route:
                # The complementary arc of a closed curve can have the same endpoints.
                ids = PT._runIds(*route)
                if ids[0] > ids[-1]:
                    ids = ids[::-1]
                    path = actual[::-1]
                else:
                    path = actual
                shared(sides, (pt.parent, cid, ids), iid, path)
            adjacent = columns.get((pt.parent, cid), ())
            if len(adjacent) != 1 or hasTwin(adjacent[0][0]):
                continue
            sf, border = adjacent[0]
            source = T[cid].rows if cid in T else None
            near = CV.seamNear(P, border, axis, weld) if weld is not None else None
            run = PT.matchSide(P, sd, border, ordered=True, source=source,
                               is_open=lambda a, b: not near or not (near[a] and near[b]))
            compare(run, actual, (sf.id, iid))
    return claimed


def _half_ulp(x):
    # Half the spacing between float32 values of this magnitude.
    return 2.0 ** max(-150, frexp(x)[1] - 25)


def _reflections(P, axis, faces, index):
    """Quantize only the reflected coordinate more loosely for float32 Live meshes."""
    other = [a for a in 'xyz' if a != axis]
    coords = {v: (getattr(index.points[v], axis), *(getattr(index.points[v], a) for a in other))
              for ring in faces.values() for v in ring}
    eps = index.eps
    step = max(eps, 2 * max(_half_ulp(x) for x, _, _ in coords.values()))
    cells = defaultdict(list)
    for v, (x, y, z) in coords.items():
        cells[floor(x / step), floor(y / eps), floor(z / eps)].append(v)
    result = {}
    center = getattr(P.S.center, axis)
    for v, (x, y, z) in coords.items():
        target = 2 * center - x
        a, b, c = floor(target / step), floor(y / eps), floor(z / eps)
        best = None
        dist = float('inf')
        for i, j, k in _NEIGHBOURS:
            for candidate in cells.get((a + i, b + j, c + k), ()):
                u, s, t = coords[candidate]
                if abs(target - u) > max(eps, _half_ulp(x) + _half_ulp(u)):
                    continue
                if abs(s - y) > eps or abs(t - z) > eps:
                    continue
                d = (target - u) ** 2 + (s - y) ** 2 + (t - z) ** 2
                if d < dist:
                    best, dist = candidate, d
        result[v] = best
    return result


def _same_cycle(a, b):
    start = a.index(b[0])
    return a[start:] + a[:start] == b


def _coplanar_overlap(a, b, eps):
    """Separating axes for convex coplanar polygons. Touching at a vertex or edge is fine."""
    origin = a[0]
    normal = a[1].clone().sub(origin).cross(a[2].clone().sub(origin))
    if not normal.lengthSq():
        return False
    normal.normalize()
    if any(abs(normal.dot(p.clone().sub(origin))) > eps for p in a + b):
        return False
    for face, other in ((a, b), (b, a)):
        winding = 0
        for i, p in enumerate(face):
            axis = p.clone().sub(face[i - 1]).cross(normal).normalize()
            own = [axis.dot(q.clone().sub(p)) for q in face]
            lo, hi = min(own), max(own)
            if (lo < -eps and hi > eps) or hi - lo <= eps:
                return False  # concave or collapsed
            sign = 1 if hi > eps else -1
            if winding and sign != winding:
                return False
            winding = sign
            if not any(sign * axis.dot(q.clone().sub(p)) > eps for q in other):
                return False
    return True


def _partial_overlaps(index, seen, issues):
    """Process large faces first so each AABB touches only a few cells per occupied scale."""
    eps = index.eps
    levels = defaultdict(list)
    for owner, ring in seen.values():
        points = tuple(index.points[v] for v in ring)
        bounds = tuple((min(d), max(d)) for d in zip(*(p.toArray() for p in points)))
        span = max(hi - lo for lo, hi in bounds)
        levels[frexp(span)[1]].append((owner, points, bounds))
    grids = {}
    for level in sorted(levels, reverse=True):
        size = 2.0 ** (level - 1)
        grids[size] = defaultdict(list)
        for owner, points, bounds in levels[level]:
            record = owner, points, bounds
            checked = set()
            found = False
            for step, cells in grids.items():
                # Shrink broad axes by less than the narrow-phase contact tolerance.
                ranges = [range(floor(lo / step), floor((hi - eps if hi - lo > eps else hi) / step) + 1)
                          for lo, hi in bounds]
                for cell in product(*ranges):
                    if not found:
                        for entry in cells.get(cell, ()):
                            if id(entry) in checked:
                                continue
                            checked.add(id(entry))
                            other, poly, box = entry
                            if any(a > d + eps or c > b + eps for (a, b), (c, d) in zip(bounds, box)):
                                continue
                            # A point or line intersection of two boxes cannot enclose face area.
                            if sum(min(b, d) - max(a, c) > eps for (a, b), (c, d) in zip(bounds, box)) < 2:
                                continue
                            if _coplanar_overlap(points, poly, eps):
                                owners = tuple(dict.fromkeys((other, owner)))
                                issues.append(Issue('OVERLAP', owners, points + points[:1]))
                                found = True
                                break
                    if step == size:
                        cells[cell].append(record)


def inspect(P, meshes, grids, patches, T):
    """Inspect visible geometry without touching model or preview caches. open_edges is a count."""
    index = _Index(1e-6 * max(1, P.S.scale or 1))
    issues = []
    edges = defaultdict(list)
    seen = {}
    by_owner = defaultdict(dict)
    for pos, faces, owners in meshes:
        ids = [index.vertex(p, True) if all(map(isfinite, (p.x, p.y, p.z))) else None for p in pos]
        for face, owner in zip(faces, owners):
            ring = tuple(ids[i] for i in face)
            if None in ring or not ring:
                continue
            # Tapered wall tips can legitimately have two coincident consecutive vertices.
            ring = tuple(v for i, v in enumerate(ring) if ring[i - 1] != v)
            if len(ring) < 3:
                points = tuple(pos[i] for i in face)
                issues.append(Issue('QUAD' if len(face) == 4 else 'JOIN', (owner,), points + points[:1]))
                continue
            points = tuple(index.points[v] for v in ring)
            key = tuple(sorted(ring))
            if len(set(key)) < len(key):
                issues.append(Issue('JOIN', (owner,), points + points[:1]))
                continue
            by_owner[owner][key] = ring
            if key in seen:
                owners_pair = tuple(dict.fromkeys((seen[key][0], owner)))
                issues.append(Issue('OVERLAP', owners_pair, points + points[:1]))
            seen[key] = (owner, ring)
            if len(ring) == 4 and _distorted(points):
                issues.append(Issue('QUAD', (owner,), points + points[:1]))
            for i, v in enumerate(ring):
                u = ring[i - 1]
                edges[_edge(u, v)].append((owner, u < v, key))

    _partial_overlaps(index, seen, issues)
    claimed = _gaps(P, by_owner, grids, patches, T or {}, index, issues)
    open_edges = 0
    for edge, uses in edges.items():
        if len(uses) == 1:
            open_edges += edge not in claimed
            continue
        if len(uses) > 2:
            kind = 'JOIN'
        elif uses[0][1] == uses[1][1] and uses[0][2] != uses[1][2]:
            kind = 'FLIP'
        else:
            continue
        owners = tuple(dict.fromkeys(u[0] for u in uses))
        issues.append(Issue(kind, owners, tuple(index.points[v] for v in edge)))

    for owner, faces in by_owner.items():
        axis = _mirror_axis(P, P.items.get(owner))
        if not axis:
            continue
        reflected = _reflections(P, axis, faces, index)
        for ring in faces.values():
            other = tuple(reflected[v] for v in ring)
            if other == ring:  # Live keeps only one face along a welded plane.
                continue
            match = faces.get(tuple(sorted(other))) if None not in other else None
            if not match or not _same_cycle(match, other[::-1]):
                points = tuple(index.points[v] for v in ring)
                issues.append(Issue('MIRROR', (owner,), points + points[:1]))
    return Report(issues, open_edges)
