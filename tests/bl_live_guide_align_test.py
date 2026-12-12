# SPDX-License-Identifier: GPL-3.0-or-later
"""Guide-curve projection and ordered spacing in isolated Blender 5.3.0."""
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy
from mathutils import Vector

from hm_live import check, commit, m, ov, redraw, redo, reopen, run, saved, state, undo


def positions(P):
    return {aid: Vector(a.pos.toArray()) for aid, a in P.anchors.items()}


def align(cid, mode, expected='FINISHED'):
    with ov():
        result = bpy.ops.hairmesh.align_to_curve('EXEC_DEFAULT', True, guide_id=cid, mode=mode)
    check(f'{mode} guide {cid} returns {expected}', result == {expected}, result)


def test():
    root, P = state()
    root.location = (1.5, -0.8, 0.3)
    root.rotation_euler = (0.42, -0.58, 0.25)
    root.scale = (2.4, 0.7, 1.1)
    bpy.context.view_layer.update()
    edit = m('core.edit')
    V3 = m('core.vec3').V3
    ops = m('blender.ops_groups')
    groups = m('core.groups')
    gid = groups.createGroup(P, None, 'Guide alignment').id
    guides = groups.createGroup(P, None, 'Reference curves')
    groups.setGuidesMode(P, P.items[gid], 'show')
    groups.setGuidesMode(P, guides, 'show')

    def curve(*points, parent=gid):
        c = edit.makeCurve(P, parent)
        c.anchors = [edit.newAnchor(P, V3(*p)) if isinstance(p, tuple) else p for p in points]
        return c

    left = curve((0.1, 0.12, -0.07), (0.18, 0.42, 0.13), (0.34, 1.1, 0.09))
    right = curve((1.6, 0, 0), (1.6, 1.4, 0))
    branch = curve(left.anchors[0], (-0.32, 0.12, 0.25))
    edit.addItem(P, 'surface', gid, {'a': left.id, 'b': right.id, 'dirty': True,
                                     'p': {'segs': 4, 'bulge': 0}})
    guide = curve((0.35, 0.0, 0.12), (0.85, 1.4, 0.12), parent=guides.id)
    closed = curve((0.25, 0.2, 0), (0.83, 0.24, 0.1), (0.76, 1.3, 0.27), (0.15, 0.75, 0))
    closed.closed = True
    hidden = curve((0, 0, 0), (1, 0, 0))
    hidden.visible = False
    follower = curve((1.6, 0.4, 0), (1.95, 0.6, 0.25))
    m('core.attach').attachTip(P, follower.anchors[0], right, 0.25)
    disc = m('core.duplicate').makeDisc(P, V3(5, 5, 5), V3(0, 1, 0), 0.4, 0.2)
    ring = P.items[disc.rings[0]]
    first, middle, last = [a.id for a in left.anchors]
    attached = follower.anchors[0].id
    ring_aid = ring.anchors[0].id
    lid, bid, rid = left.id, branch.id, right.id
    line_id, loop_id = guide.id, closed.id
    order = [last, middle, first]
    selected = [last, attached, guide.anchors[0].id, middle, ring_aid, first]
    commit(root, P, anchors=selected)
    yield from redraw()
    initial = positions(P)

    def mesh():
        ob = m('blender.live').live_objects(state()[0])[gid]
        return tuple(tuple(v.co) for v in ob.data.vertices)

    def verify(label, project, targets):
        actual = positions(project)
        expected = {**initial, **targets}
        a = project.anchors[attached]
        check(label, actual.keys() == expected.keys()
              and all((actual[i] - p).length < 2e-5 for i, p in expected.items())
              and project.items[lid].anchors[0] is project.items[bid].anchors[0]
              and a.att and a.att.key() == (rid, 0.25),
              {i: tuple(actual[i]) for i in order})

    baseline = mesh()
    ids = {c.id for c in ops.alignment_curves(P)}
    check('Guide menu includes open and closed curves, excludes hidden and disc rings',
          {line_id, loop_id} <= ids and not ids.intersection([hidden.id, *disc.rings]))
    with ov():
        check('Menu operator picks guide', bpy.ops.hairmesh.pick_alignment_curve(guide_id=line_id) == {'FINISHED'}
              and ops.alignment_curve(root, P) is guide)
        bpy.context.scene.hairmesh.anchor_space = 'WORLD'
    raw = bpy.data.texts[root['hairmesh_text']].as_string()
    groups.setGuidesMode(P, guides, 'hide')
    yield from redraw()
    ids = {c.id for c in ops.alignment_curves(P)}
    check('Group Hide removes only its guide and invalidates the active picker',
          line_id not in ids and loop_id in ids and ops.alignment_curve(root, P) is None)
    with ov():
        check('Group-hidden guide cannot be picked',
              bpy.ops.hairmesh.pick_alignment_curve(guide_id=line_id) == {'CANCELLED'})
    align(line_id, 'PROJECT', 'CANCELLED')
    align(line_id, 'EVEN', 'CANCELLED')
    groups.setGuidesMode(P, guides, 'show')
    yield from redraw()
    with ov():
        check('Group Show restores menu and picker',
              guide in ops.alignment_curves(P)
              and bpy.ops.hairmesh.pick_alignment_curve(guide_id=line_id) == {'FINISHED'}
              and ops.alignment_curve(root, P) is guide)
    for cid in (hidden.id, ring.id, P.uid + 1000):
        align(cid, 'PROJECT', 'CANCELLED')
    check('Rejected guides do not edit the model', raw == bpy.data.texts[root['hairmesh_text']].as_string()
          and positions(P) == initial and mesh() == baseline)

    a, b = [initial[p.id] for p in guide.anchors]
    d = b - a
    projected = {i: a + d * max(0, min(1, (initial[i] - a).dot(d) / d.length_squared)) for i in order}
    align(line_id, 'PROJECT')
    yield from redraw()
    verify('Root-local projection preserves guide, ring, attachment and shared point', saved(), projected)
    moved = mesh()
    check('Projection changes Live wall', moved and moved != baseline)
    root, P = yield from undo()
    verify('Undo restores all original anchors', P, {})
    check('Undo restores Live wall', mesh() == baseline)
    root, P = yield from redo()
    verify('Redo restores projected anchors', P, projected)
    check('Redo restores projected Live wall', mesh() == moved)

    align(line_id, 'EVEN')
    yield from redraw()
    verify('Open guide includes endpoints in reverse selection order', saved(),
           {last: a, middle: (a + b) / 2, first: b})
    root, P = state()
    loop = P.items[loop_id]
    commit(root, P, anchors=[last, attached, loop.anchors[0].id, middle, ring_aid, first])
    point_at = m('core.geom').pointOnCurve
    targets = {i: Vector(point_at(loop, j / len(order)).toArray()) for j, i in enumerate(order)}
    align(loop_id, 'EVEN')
    yield from redraw()
    verify('Closed guide uses distinct arc fractions without repeating the seam', saved(), targets)
    check('Closed placement has three unique positions', len({tuple(positions(saved())[i]) for i in order}) == 3)
    final_mesh = mesh()
    root, P = yield from reopen()
    verify('Reopen keeps placements and protected relationships', P, targets)
    check('Reopen preserves final Live wall', mesh() == final_mesh)


run(test)
