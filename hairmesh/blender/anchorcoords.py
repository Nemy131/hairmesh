# SPDX-License-Identifier: GPL-3.0-or-later
"""Absolute position fields in Blender axes, independent of the curve gizmo."""
from math import isfinite, ulp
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
    import numpy as np
    # mathutils stores the inverse as float32. Use doubles so a second alignment is a no-op.
    try:
        inverse = np.linalg.inv(np.array([tuple(row)[:3] for row in m][:3], dtype=np.float64)).tolist()
    except np.linalg.LinAlgError as exc:
        raise ValueError('Singular HairMesh root transform') from exc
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


ALIGN_MODES = (
    ('LAST', 'Last Selected', 'Use the last selected anchor, even if attached'),
    ('AVERAGE', 'Average', 'Use the mean of the selected coordinates, counting each anchor once'),
    ('MIN', 'Minimum', 'Use the smallest selected coordinate'),
    ('MAX', 'Maximum', 'Use the largest selected coordinate'),
)


def align(root, P, anchors, space, axis, mode):
    """Align free anchors in one operation. Keep the last occurrence of each selected ID."""
    unique = list({a.id: a for a in reversed(anchors)}.values())[::-1]
    if len(unique) < 2 or not any(a.att is None for a in unique):
        return False
    try:
        inv = local_inverse(root, space)
        coords = [position(root, a, space) for a in unique]
        if any(xyz is None for xyz in coords):
            return False
        values = [xyz[axis] for xyz in coords]
        if min(values) == max(values):
            return False
        target = anchorcoords.alignment_target(values, mode)
        edits = []
        for a, value in zip(unique, values):
            if a.att is not None or value == target:
                continue
            xyz = list(to_blender(a.pos))
            if inv is None:
                xyz[axis] = target
            else:
                # Ignore only floating point noise from the scene transform, never UI display rounding.
                row = root.matrix_world[axis]
                magnitude = max(abs(target), abs(row[3]), *(abs(row[i] * xyz[i]) for i in range(3)))
                if abs(target - value) <= 8 * ulp(magnitude):
                    continue
                xyz = [v + (target - value) * inv[i][axis] for i, v in enumerate(xyz)]
                # Correct cancellation when a long move ends close to the target plane.
                residual = target - (sum(row[i] * xyz[i] for i in range(3)) + row[3])
                xyz = [v + residual * inv[i][axis] for i, v in enumerate(xyz)]
            edits.append((a, from_blender(*xyz)))
    except (ValueError, OverflowError, ReferenceError):
        return False
    return anchorcoords.apply_positions(P, edits)
