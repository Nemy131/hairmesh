# SPDX-License-Identifier: GPL-3.0-or-later
"""Relax the spacing of existing wall loops without moving any boundary vertices."""
from bisect import bisect_right
from math import isfinite
from types import SimpleNamespace

from .density import MASK_N, evenOf
from .geom import nearestF, polyIndex, segPos


def _weight(value):
    return min(1.0, value) if isinstance(value, (int, float)) and isfinite(value) and value > 0 else 0.0


def _weights(c, rows, mask):
    """paintLockMask samples by original curve arc, not by row index or lock direction."""
    values = mask.get(c.id)
    if not values or not c.arc or not c.arc[-1] or len(c.samples) < 2:
        return [0.0] * len(rows)
    # As in density.dabMask, missing samples in an old mask are zero, not a shorter domain.
    if len(values) < MASK_N:
        values = list(values) + [0.0] * (MASK_N - len(values))
    samples = [s.p for s in c.samples]
    idx = polyIndex(samples)
    out = []
    for p in rows:
        f = nearestF(samples, p, idx)
        i = min(int(f), len(samples) - 2)
        distance = c.arc[i] + (f - i) * (c.arc[i + 1] - c.arc[i])
        t = min(1, max(0, distance / c.arc[-1])) * (MASK_N - 1)
        j = int(t)
        a = _weight(values[j])
        b = _weight(values[min(j + 1, MASK_N - 1)])
        out.append(a + (b - a) * (t - j))
    return out


def _column(path, weights):
    """Zero-mask rows bracket each stretch. Keep a positive gap even under abrupt mask changes."""
    arc = [0.0]
    for i, p in enumerate(path[1:], 1):
        gap = p.distanceTo(path[i - 1])
        if not isfinite(gap):
            return None
        if gap == 0:
            weights[i - 1] = weights[i] = 0.0
        arc.append(arc[-1] + gap)
    delta = [0.0] * len(path)
    start = 0
    for end in range(1, len(path)):
        if weights[end] and end < len(path) - 1:
            continue
        step = (arc[end] - arc[start]) / (end - start)
        for i in range(start + 1, end):
            delta[i] = weights[i] * (arc[start] + (i - start) * step - arc[i])
        start = end
    limit = 1.0
    for i in range(1, len(path)):
        closing = delta[i - 1] - delta[i]
        if closing > 0:
            limit = min(limit, 0.95 * (arc[i] - arc[i - 1]) / closing)
    return arc, [d * limit for d in delta]


def _unfolded(before, after, width):
    # Keep all four corner orientations, including the two not on a chosen triangulation.
    for i in range(len(before) - width):
        if (i + 1) % width == 0:
            continue
        face = (i, i + 1, i + 1 + width, i + width)
        if all(before[j] is after[j] for j in face):
            continue
        corners = []
        for j, v in enumerate(face):
            a, b = face[j - 1], face[(j + 1) % 4]
            old = before[a].clone().sub(before[v]).cross(before[b].clone().sub(before[v]))
            new = after[a].clone().sub(after[v]).cross(after[b].clone().sub(after[v]))
            if old.lengthSq() and new.dot(old) <= 1e-5 * old.lengthSq():
                return False
            if j >= 2:
                opposite, moved = corners[j - 2]
                if old.dot(opposite) > 0 and new.dot(moved) <= 0:
                    return False
            corners.append((old, new))
    return True


def relaxGrid(P, sf, A, B, pos, width):
    """Move only interior points along their original column polylines, also on twin walls."""
    a, b = P.items.get(sf.a), P.items.get(sf.b)
    if not a or not b or width < 3 or len(A) < 3:
        return
    k = evenOf(P, SimpleNamespace(cs=[a, b]))
    if not k or k.p.get('relax') is not True or k.visible is False or not k.mask:
        return
    strength = _weight(k.p.get('str', 1))
    if not strength or k.p.get('off') or getattr(k, 'off', False):
        return
    left, right = _weights(a, A, k.mask), _weights(b, B, k.mask)
    columns = []
    for j in range(1, width - 1):
        s = segPos(j / (width - 1), sf.p, width - 1)
        weights = [strength * ((1 - s) * x + s * y) if u.distanceToSquared(v) > 0 else 0.0
                   for x, y, u, v in zip(left, right, A, B)]
        if not any(weights[1:-1]):
            continue
        path = pos[j::width]
        result = _column(path, weights)
        if result is not None:
            columns.append((j, path, *result))
    if not columns:
        return
    # Re-evaluate on the original path after every backtrack, never cut across bends.
    for attempt in range(10):
        trial = pos.copy()
        factor = 0.5 ** attempt
        for j, path, arc, delta in columns:
            for i, d in enumerate(delta):
                if not d:
                    continue
                target = arc[i] + d * factor
                h = min(len(path) - 2, bisect_right(arc, target) - 1)
                length = arc[h + 1] - arc[h]
                if length > 0:
                    trial[i * width + j] = path[h].clone().lerp(path[h + 1], (target - arc[h]) / length)
        if _unfolded(pos, trial, width):
            pos[:] = trial
            return
