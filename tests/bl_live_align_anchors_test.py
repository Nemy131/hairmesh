# SPDX-License-Identifier: GPL-3.0-or-later
"""Align Anchors in Blender 5.3.0. Run through tests/run_live.ps1."""
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy
from mathutils import Vector

from hm_live import check, commit, m, ov, redo, redraw, reopen, run, saved, state, undo


def local(P, aid):
    p = P.anchors[aid].pos
    return Vector((p.x, -p.z, p.y))


def align(axis, mode, expected='FINISHED'):
    with ov():
        result = bpy.ops.hairmesh.align_anchors('EXEC_DEFAULT', True, axis=axis, mode=mode)
    check(f'{axis} {mode} returns {expected}', result == {expected}, result)


def test():
    root, P = state()
    root.location = (1.3, 0.8, -0.75)
    root.rotation_euler = (0.4, -0.63, 0.27)
    root.scale = (1.6, 0.75, 2.2)
    bpy.context.view_layer.update()
    matrix = root.matrix_world.copy()
    edit = m('core.edit')
    V3 = m('core.vec3').V3
    gid = m('core.groups').createGroup(P, None, 'Align').id

    def curve(*pts):
        c = edit.makeCurve(P, gid)
        c.anchors = [edit.newAnchor(P, V3(*p)) if isinstance(p, tuple) else p for p in pts]
        return c

    left = curve((0.1, 0.1, -0.2), (0.45, 0.65, 0.32), (0.28, 1.3, -0.16))
    branch = curve(left.anchors[0], (-0.35, 0.18, 0.21))
    guide = curve((1.1, 0.25, 0.05), (1.1, 1.25, 0.05))
    follower = curve((1.1, 0.5, 0.05), (1.4, 0.4, -0.22))
    m('core.attach').attachTip(P, follower.anchors[0], guide, 0.25)
    shared, other, fixed = [a.id for a in left.anchors]
    attached = follower.anchors[0].id
    left_id, branch_id, guide_id = left.id, branch.id, guide.id
    ids = [shared, other, attached]
    initial = {i: local(P, i) for i in ids + [fixed]}

    def verify(label, project, expected):
        a = project.anchors[attached]
        check(label, all((local(project, i) - xyz).length < 2e-5 for i, xyz in expected.items())
              and project.items[left_id].anchors[0] is project.items[branch_id].anchors[0]
              and a.att and a.att.key() == (guide_id, 0.25),
              {i: tuple(local(project, i)) for i in expected})

    with ov():
        bpy.context.scene.hairmesh.anchor_space = 'LOCAL'
    # Duplicate ID as well as a real junction. Each physical point contributes once.
    commit(root, P, anchors=[shared, other, shared, attached])
    align('X', 'AVERAGE')
    yield from redraw()
    expected = {i: v.copy() for i, v in initial.items()}
    expected[shared].x = expected[other].x = sum(initial[i].x for i in ids) / len(ids)
    verify('Local average includes attached point once, moves only free points', saved(), expected)
    root, P = yield from undo()
    verify('Undo restores all original positions and links', P, initial)
    root, P = yield from redo()
    verify('Redo restores average and links', P, expected)

    commit(root, P, anchors=ids)
    align('Y', 'MIN')
    expected[shared].y = expected[other].y = min(initial[i].y for i in ids)
    verify('Local Y minimum respects Blender axes', saved(), expected)
    align('Y', 'MIN', 'CANCELLED')
    verify('Repeated minimum leaves project unchanged', saved(), expected)

    # Use only the two free anchors here to avoid collapsing a complete segment.
    root, P = state()
    commit(root, P, anchors=[shared, fixed])
    align('Z', 'MAX')
    expected[shared].z = expected[fixed].z = max(initial[i].z for i in (shared, fixed))
    verify('Local Z maximum leaves other coordinates intact', saved(), expected)

    root, P = state()
    with ov():
        bpy.context.scene.hairmesh.anchor_space = 'WORLD'
    commit(root, P, anchors=ids)
    align('X', 'LAST')
    yield from redraw()
    for i in (shared, other):
        world = matrix @ expected[i]
        world.x = (matrix @ initial[attached]).x
        expected[i] = matrix.inverted() @ world
    verify('World X uses last attached point and preserves world YZ', saved(), expected)
    align('X', 'LAST', 'CANCELLED')
    root, P = yield from reopen()
    verify('Reopened project preserves alignment, attachment and junction', P, expected)
    with ov():
        check('Reopen preserves selection order', m('blender.select').load(bpy.context.scene.hairmesh).anchors == ids)

    # A new rounded curve can legitimately acquire a zero-length segment on alignment.
    import math
    rounded = edit.newCurveLook(curve((0, 0, 0), (1, 0, 0), (2, 1, 0)))
    cid = rounded.id
    with ov():
        bpy.context.scene.hairmesh.anchor_space = 'LOCAL'
    commit(root, P, anchors=[a.id for a in rounded.anchors[:2]])
    align('X', 'LAST')
    yield from redraw()
    for label in ('Aligned', 'Reopened'):
        if label == 'Reopened':
            root, P = yield from reopen()
        m('core.curves').rebuild_dirty(P)
        c = P.items[cid]
        check(label + ' coincident rounded anchors keep finite samples and length',
              c.anchors[0].pos.equals(c.anchors[1].pos) and c.arc[-1] > 0
              and all(math.isfinite(d) for d in c.arc)
              and all(math.isfinite(x) for s in c.samples for x in s.p.toArray()))


run(test)
