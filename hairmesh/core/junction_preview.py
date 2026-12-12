# SPDX-License-Identifier: GPL-3.0-or-later
"""Snapshot the Rotate Junction choices once, before a preview can change their order."""
from . import curves, weld


def _stretches(P, a):
    for c in P.curves():
        if c.ring or c.closed or c.junc or a not in c.anchors:
            continue
        i = c.anchors.index(a)
        for j in (i - 1, i + 1):
            if 0 <= j < len(c.anchors):
                yield c, min(i, j), c.anchors[j].id


def choices(P, a):
    directions = {neighbor for _, _, neighbor in _stretches(P, a)}
    if len(directions) < 2:
        return []
    items = weld.junctionChoices(P, a, preview_directions=directions)
    if not items:
        return []
    first = tuple(a.pass_) if a.pass_ and len(set(a.pass_)) == 2 and set(a.pass_) <= directions else None
    out = [('Current' if first else 'Automatic', first)]
    seen = {frozenset(first or ())}
    for label, pair in items:
        if pair and len(set(pair)) == 2 and frozenset(pair) not in seen:
            seen.add(frozenset(pair))
            out.append((label, tuple(pair)))
    if first:
        out.append(('Automatic', None))
    return out if len(out) > 1 else []


def segments(P, a):
    """The actual sampled stretches next to this junction, including both ends of each."""
    curves.rebuild_dirty(P)
    for c, seg, neighbor in _stretches(P, a):
        points = [s.p for s in c.samples if s.seg == seg]
        end = c.anchors[seg + 1].pos
        if points and points[-1].distanceTo(end) != 0:
            points.append(end)
        yield neighbor, points


def restore(P, a, original, preview):
    """Only roll back the pass we still own. Never resurrect a deleted direction."""
    if P.anchors.get(a.id) is not a or tuple(a.pass_ or ()) != tuple(preview or ()) or original == preview:
        return False
    if original and not set(original).issubset(weld.junctionNeighbours(P, a)):
        original = None
    weld.setPass(P, a, original)
    return True
