# SPDX-License-Identifier: GPL-3.0-or-later
"""Absolute anchor coordinates in Blender 5.3.0. Run through tests/run_live.ps1."""
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy
from mathutils import Vector

from hm_live import check, commit, m, ov, redo, reopen, run, saved, state, undo, wait_settings


def local(P, aid):
    p = P.anchors[aid].pos
    return Vector((p.x, -p.z, p.y))


def near(a, b):
    return (a - b).length < 2e-5


def displayed():
    hm = bpy.context.scene.hairmesh
    return Vector((hm.anchor_x, hm.anchor_y, hm.anchor_z))


def fields(rows):
    for item in rows:
        if isinstance(item, (tuple, list)):
            if len(item) >= 2 and item[0] in ('prop', 'toggle', 'menu'):
                yield item[1]
            yield from fields(item)


def live_vertices(root, gid):
    obj = m('blender.live').live_objects(root).get(gid)
    return [tuple(v.co) for v in obj.data.vertices] if obj else []


def test():
    root, P = state()
    root.location = (2.5, -1.4, 0.7)
    root.rotation_euler = (0.36, -0.48, 0.75)
    root.scale = (1.5, 0.7, 2.0)
    bpy.context.view_layer.update()
    matrix = root.matrix_world.copy()
    edit = m('core.edit')
    V3 = m('core.vec3').V3
    gid = m('core.groups').createGroup(P, None, 'Transform').id

    def curve(*points):
        c = edit.makeCurve(P, gid)
        c.anchors = [edit.newAnchor(P, V3(*p)) if isinstance(p, tuple) else p for p in points]
        return c

    left = curve((0.2, 0.1, 0.3), (0.24, 0.65, 0.35), (0.3, 1.15, 0.4))
    right = curve((0.9, 0.1, 0.3), (0.95, 1.15, 0.4))
    branch = curve(left.anchors[0], (-0.25, 0.15, 0.2))
    follower = curve((0.9, 0.4, 0.3), (1.3, 0.45, 0.28))
    edit.addItem(P, 'surface', gid, {'a': left.id, 'b': right.id, 'dirty': True,
                                     'p': {'segs': 4, 'bulge': 0}})
    m('core.attach').attachTip(P, follower.anchors[0], right, 0.375)
    shared, last, fixed = [a.id for a in left.anchors]
    attached = follower.anchors[0].id
    left_id, branch_id, right_id = left.id, branch.id, right.id
    initial = {i: local(P, i) for i in (shared, last, fixed, attached)}
    commit(root, P, anchors=[shared, last])
    yield from wait_settings()
    before = live_vertices(root, gid)
    check('Live wall created', before)
    with ov():
        context = bpy.context
        hm = context.scene.hairmesh
        rows = m('blender.tool').anchor_rows(context, P, [P.anchors[shared], P.anchors[last]])
        check('Anchors panel exposes space and XYZ', m('blender.ui').HAIRMESH_PT_anchors.poll(context)
              and {'anchor_space', 'anchor_x', 'anchor_y', 'anchor_z'} <= set(fields(rows)))
        hm.anchor_space = 'LOCAL'
        check('Root local XYZ of last selection', near(displayed(), initial[last]), displayed())
        hm.anchor_space = 'WORLD'
        world = matrix @ initial[last]
        check('World XYZ of last selection', near(displayed(), world), displayed())
        target = world + Vector((0.13, -0.09, 0.16))
        hm.anchor_x = target.x
        hm.anchor_y = target.y
        hm.anchor_z = target.z
    yield from wait_settings()
    with ov():
        check('Absolute world input', near(displayed(), target), displayed())
        check('Store RNA edit for Undo', bpy.ops.ed.undo_push(message='Anchor XYZ') == {'FINISHED'})
    delta = matrix.inverted() @ target - initial[last]
    disk = saved()
    check('Shared point moves once with selection', near(local(disk, shared), initial[shared] + delta)
          and disk.items[left_id].anchors[0] is disk.items[branch_id].anchors[0])
    check('Stored last anchor has world target', near(matrix @ local(disk, last), target))
    check('Unselected point stays put', near(local(disk, fixed), initial[fixed]))
    after = live_vertices(root, gid)
    check('Live wall updated', after and after != before)
    root, P = yield from undo()
    check('Undo restores both anchors', all(near(local(P, i), initial[i]) for i in (shared, last)))
    root, P = yield from redo()
    check('Redo restores both anchors', all(near(local(P, i), initial[i] + delta) for i in (shared, last)))

    commit(root, P, anchors=[shared])
    goal = initial[shared] + delta + Vector((-0.12, 0.06, 0.03))
    with ov():
        hm = bpy.context.scene.hairmesh
        hm.anchor_space = 'LOCAL'
        check('Selection change refreshes XYZ', near(displayed(), initial[shared] + delta))
        hm.anchor_x, hm.anchor_y, hm.anchor_z = goal
    yield from wait_settings()
    disk = saved()
    check('Absolute local input changes only selected anchor', near(local(disk, shared), goal)
          and near(local(disk, last), initial[last] + delta))
    root, P = state()
    commit(root, P, anchors=[attached])
    with ov():
        hm = bpy.context.scene.hairmesh
        hm.anchor_x += 0.3
    yield from wait_settings()
    root, P = state()
    a = P.anchors[attached]
    check('Attached endpoint protected', a.att and a.att.key() == (right_id, 0.375)
          and near(local(P, attached), initial[attached]))
    commit(root, P, anchors=[last, shared])
    root, P = yield from reopen()
    with ov():
        hm = bpy.context.scene.hairmesh
        hm.anchor_space = 'WORLD'
        check('Reopen restores ordered selection and transformed XYZ',
              m('blender.select').load(hm).anchors == [last, shared] and near(displayed(), matrix @ goal))
    check('Reopen preserves shared and attached endpoints',
          P.items[left_id].anchors[0] is P.items[branch_id].anchors[0]
          and P.anchors[attached].att and P.anchors[attached].att.key() == (right_id, 0.375)
          and near(local(P, attached), initial[attached]))

    # The six significant digits in a formatted field can hide a real coordinate edit.
    free = curve((100.0004, 0.2, 0.1), (100.0004, 0.9, 0.1)).anchors[0].id
    with ov():
        bpy.context.scene.hairmesh.anchor_space = 'LOCAL'
    commit(root, P, anchors=[free])
    check('Precise local X saved before edit', saved().anchors[free].pos.x == 100.0004)
    with ov():
        bpy.context.scene.hairmesh.anchor_x = 100.0
    yield from wait_settings()
    with ov():
        check('Store small local edit for Undo', bpy.ops.ed.undo_push(message='Anchor precision') == {'FINISHED'})
    check('Local X stores exact input despite display rounding', saved().anchors[free].pos.x == 100.0)
    root, P = yield from undo()
    check('Undo restores precise local X', P.anchors[free].pos.x == 100.0004
          and saved().anchors[free].pos.x == 100.0004)


run(test)
