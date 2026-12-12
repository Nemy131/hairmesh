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
