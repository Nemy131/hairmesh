# SPDX-License-Identifier: GPL-3.0-or-later
"""Absolute position fields in Blender axes, independent of the curve gizmo."""
from math import isfinite
from struct import pack

from ..core import anchorcoords
from .coords import from_blender, to_blender


def position(root, a, space):
    xyz = to_blender(a.pos)
    if space == 'WORLD':
        m = root.matrix_world
        xyz = tuple(sum(row[i] * xyz[i] for i in range(3)) + row[3] for row in list(m)[:3])
    return xyz if anchorcoords.valid_xyz(xyz) else None


def local_inverse(root, space):
    """Use the linear part only for displacements, so even a large origin cancels exactly."""
    if space == 'LOCAL':
        return None
    m = root.matrix_world
    if not all(isfinite(v) for row in m for v in row):
        raise ValueError('Invalid HairMesh root transform')
    inverse = m.to_3x3().inverted()
    if not all(isfinite(v) for row in inverse for v in row):
        raise ValueError('Invalid inverse HairMesh root transform')
    return inverse


def set_axis(root, P, anchors, space, axis, value):
    if not anchors or anchors[-1].att is not None or not isfinite(value):
        return False
    try:
        xyz = position(root, anchors[-1], space)
        # RNA stores float32. The shorter number shown in the UI can hide a real edit.
        if xyz is None or pack('f', xyz[axis]) == pack('f', value):
            return False
        inv = local_inverse(root, space)
        d = value - xyz[axis]
        delta = tuple(d * (inv[i][axis] if inv is not None else int(i == axis)) for i in range(3))
    except (ValueError, OverflowError, ReferenceError):
        return False
    return anchorcoords.translate(P, anchors, from_blender(*delta))
